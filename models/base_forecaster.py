"""
models/base_forecaster.py
Shared training, registration, and prediction logic for PM2.5 and PM10 forecasters.
"""

import json
import logging
from typing import Any, Dict, Optional

import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from config.constants import MIN_TRAINING_RECORDS
from database.database import db_connection
from database.database_v2 import db_conn, register_model, save_model_evaluation
from models.data_preparation import (
    FEATURE_COLUMNS,
    chronological_split,
    get_X_y,
    prepare_features,
)
from models.model_evaluation import (
    baseline_mean_prediction,
    baseline_persistence_prediction,
    compare_to_baseline,
    evaluate,
)
from models.model_registry import load_metadata, load_model, model_exists, save_model
from utils.date_utils import format_dt, utcnow_naive

logger = logging.getLogger("ml.forecaster")


def _slug(val: str) -> str:
    return val.strip().lower().replace(" ", "_")


def train_forecaster(
    df: pd.DataFrame,
    pollutant: str,
    model_name: str,
    station: Optional[str] = None,
    city: Optional[str] = None,
    horizon_hours: int = 1,
) -> Dict[str, Any]:
    """
    Train a Random Forest forecaster for `pollutant` at `horizon_hours`,
    evaluate chronologically against persistence & mean baselines,
    save the artifact + metadata, and register it in model_registry.
    """
    scope = "station" if station else ("city" if city else "global")
    scope_value = station or city or "all"
    horizon_suffix = "" if horizon_hours == 1 else f"_{horizon_hours}h"
    effective_name = (
        f"{model_name}_{_slug(city)}{horizon_suffix}"
        if (city and not station)
        else f"{model_name}{horizon_suffix}"
    )

    diagnostics: Dict[str, int] = {}
    result: Dict[str, Any] = {
        "pollutant": pollutant,
        "model_name": effective_name,
        "model_version": "3.0",
        "forecast_horizon_hours": horizon_hours,
        "scope": scope,
        "scope_value": scope_value,
        "status": "not_started",
        "metrics": {},
        "comparison": {},
        "training_records": 0,
        "test_records": 0,
        "diagnostics": diagnostics,
        "artifact_path": "",
        "error": "",
    }

    features_df, prep_error = prepare_features(
        df, pollutant, station=station, horizon_hours=horizon_hours, diagnostics=diagnostics
    )
    if features_df is None:
        result["status"] = "insufficient_data"
        result["error"] = prep_error
        logger.warning("%s training skipped: %s", pollutant.upper(), prep_error)
        _save_training_history(result)
        return result

    train_df, test_df = chronological_split(features_df)
    diagnostics["stage_6_train"] = len(train_df)
    diagnostics["stage_6_test"] = len(test_df)
    result["training_records"] = len(train_df)
    result["test_records"] = len(test_df)

    if len(train_df) < MIN_TRAINING_RECORDS or len(test_df) < 5:
        result["status"] = "insufficient_data"
        result["error"] = f"Train={len(train_df)}, Test={len(test_df)} — not enough for reliable evaluation."
        _save_training_history(result)
        return result

    X_train, y_train = get_X_y(train_df)
    X_test, y_test = get_X_y(test_df)

    model = Pipeline([
        ("scaler", StandardScaler()),
        ("rf", RandomForestRegressor(
            n_estimators=100,
            max_depth=12,
            min_samples_leaf=3,
            random_state=42,
            n_jobs=-1,
        )),
    ])

    try:
        model.fit(X_train, y_train)
        y_pred = model.predict(X_test)

        metrics = evaluate(y_test, y_pred, model_name=effective_name)
        baseline = baseline_mean_prediction(y_train, y_test)
        persistence = baseline_persistence_prediction(y_test, test_df["lag_1"])
        comparison = compare_to_baseline(metrics, baseline)
        pers_comparison = compare_to_baseline(metrics, persistence)

        n_stations = int(features_df["station"].nunique()) if "station" in features_df.columns else 1
        n_cities = int(features_df["city"].nunique()) if "city" in features_df.columns else 0
        source_dist = (
            df["data_source"].value_counts().to_dict()
            if "data_source" in df.columns
            else {}
        )

        result["metrics"] = metrics
        result["comparison"] = comparison
        result["persistence"] = persistence
        result["beats_persistence"] = pers_comparison["beats_baseline"]
        result["status"] = "trained"

        # Save last 120 chronological test points (actual vs predicted) for dashboard inspection
        tail_n = min(120, len(test_df))
        eval_sample = [
            {
                "timestamp": str(ts),
                "actual": round(float(act), 2),
                "predicted": round(max(0.0, float(prd)), 2),
                "persistence": round(float(lag), 2),
                "station": str(st),
            }
            for ts, act, prd, lag, st in zip(
                test_df["source_timestamp"].iloc[-tail_n:],
                y_test.iloc[-tail_n:],
                y_pred[-tail_n:],
                test_df["lag_1"].iloc[-tail_n:],
                test_df["station"].iloc[-tail_n:],
            )
        ]

        meta_payload = {
            "pollutant": pollutant,
            "model_type": "random_forest",
            "model_version": "3.0",
            "scope": scope,
            "scope_value": scope_value,
            "station": station or "all",
            "forecast_horizon_hours": horizon_hours,
            "training_records": len(train_df),
            "test_records": len(test_df),
            "training_start": str(train_df["source_timestamp"].min()),
            "training_end": str(train_df["source_timestamp"].max()),
            "eval_period_start": str(test_df["source_timestamp"].min()),
            "eval_period_end": str(test_df["source_timestamp"].max()),
            "n_stations": n_stations,
            "n_cities": n_cities,
            "source_distribution": source_dist,
            "feature_columns": FEATURE_COLUMNS,
            "status": "trained",
            **metrics,
            "baseline_mae": baseline["mae"],
            "baseline_rmse": baseline["rmse"],
            "persistence_mae": persistence["mae"],
            "persistence_rmse": persistence["rmse"],
            "persistence_r2": persistence["r2"],
            "beats_persistence": pers_comparison["beats_baseline"],
            "eval_sample": eval_sample,
        }
        artifact_path = save_model(model, effective_name, meta_payload)
        result["artifact_path"] = artifact_path

        _register_in_v2_db(
            effective_name, pollutant, scope, scope_value,
            train_df, test_df, metrics, persistence, pers_comparison,
            n_stations=n_stations, n_cities=n_cities, source_dist=source_dist,
            horizon_hours=horizon_hours,
        )
        logger.info(
            "%s model (%s) trained. Train=%d, Test=%d, MAE=%.3f (Persist=%.3f), RMSE=%.3f, R2=%.3f",
            pollutant.upper(), effective_name, len(train_df), len(test_df),
            metrics["mae"], persistence["mae"], metrics["rmse"], metrics["r2"],
        )
    except Exception as exc:
        result["status"] = "failed"
        result["error"] = str(exc)
        logger.error("%s training failed: %s", pollutant.upper(), exc)

    _save_training_history(result)
    return result


def predict_next_for_pollutant(
    latest_obs: pd.Series,
    pollutant: str,
    default_model_name: str,
    city: Optional[str] = None,
    station: Optional[str] = None,
    horizon_hours: int = 1,
) -> Optional[Dict[str, Any]]:
    """
    Resolve the best available trained model for `horizon_hours`
    (city-specific -> global -> registry fallback), verify the artifact loads,
    and predict with full freshness & provenance metadata.
    """
    h_suf = "" if horizon_hours == 1 else f"_{horizon_hours}h"
    candidates = []
    if city:
        candidates.append(f"{default_model_name}_{_slug(city)}{h_suf}")
    candidates.append(f"{default_model_name}{h_suf}")

    try:
        with db_conn() as conn:
            rows = conn.execute(
                """
                SELECT file_path FROM model_registry
                WHERE pollutant = ? AND status = 'trained'
                  AND COALESCE(forecast_horizon_hours, 1) = ?
                  AND file_path IS NOT NULL
                ORDER BY CASE WHEN scope = 'city' AND scope_value = ? THEN 0
                              WHEN scope = 'global' THEN 1
                              ELSE 2 END,
                         id DESC
                """,
                (pollutant.lower(), int(horizon_hours), city or ""),
            ).fetchall()
            for r in rows:
                fp = r["file_path"]
                if fp and fp not in candidates:
                    candidates.append(fp)
    except Exception as exc:
        logger.debug("Registry lookup skipped: %s", exc)

    for cand in candidates:
        if not model_exists(cand):
            continue
        model = load_model(cand)
        if model is None:
            continue
        meta = load_metadata(cand) or {}
        req_cols = meta.get("feature_columns") or meta.get("features") or FEATURE_COLUMNS
        if not all(c in latest_obs.index for c in req_cols):
            logger.debug("Model %s requires columns %s not in input", cand, req_cols)
            continue
        X = pd.DataFrame([{c: latest_obs.get(c, 0) for c in req_cols}])
        try:
            pred = max(0.0, float(model.predict(X)[0]))
        except Exception as exc:
            logger.warning("Prediction with %s failed: %s", cand, exc)
            continue
        return {
            "pollutant": pollutant,
            "model_name": cand,
            "model_version": meta.get("model_version", "3.0"),
            "forecast_horizon_hours": horizon_hours,
            "scope": meta.get("scope", "global"),
            "scope_value": meta.get("scope_value", "all"),
            "predicted_value": round(pred, 2),
            "unit": "µg/m³",
            "mae": meta.get("mae"),
            "rmse": meta.get("rmse"),
            "r2": meta.get("r2"),
            "persistence_mae": meta.get("persistence_mae"),
            "station": latest_obs.get("_station"),
            "data_source": latest_obs.get("_data_source"),
            "latest_timestamp": latest_obs.get("_latest_timestamp"),
            "target_timestamp": latest_obs.get("_target_timestamp"),
            "age_hours": latest_obs.get("_age_hours"),
            "latest_value": latest_obs.get("_latest_value"),
            "model_status": meta.get("status", "trained"),
            "generated_at": format_dt(utcnow_naive()),
        }

    return None


def _register_in_v2_db(
    model_name: str,
    pollutant: str,
    scope: str,
    scope_value: str,
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    metrics: Dict[str, Any],
    baseline: Dict[str, Any],
    comparison: Dict[str, Any],
    n_stations: int = 1,
    n_cities: int = 0,
    source_dist: Optional[Dict[str, int]] = None,
    horizon_hours: int = 1,
) -> None:
    try:
        with db_conn() as conn:
            mid = register_model(
                conn,
                model_name=model_name,
                model_type="random_forest",
                pollutant=pollutant,
                scope=scope,
                scope_value=scope_value,
                version="3.0",
                file_path=model_name,
                forecast_horizon_hours=horizon_hours,
                training_start=str(train_df["source_timestamp"].min()),
                training_end=str(train_df["source_timestamp"].max()),
                training_records=len(train_df),
                test_records=len(test_df),
                feature_list=FEATURE_COLUMNS,
                hyperparams={"n_estimators": 100, "max_depth": 12, "min_samples_leaf": 3},
                status="trained",
                notes=json.dumps({
                    "n_stations": n_stations,
                    "n_cities": n_cities,
                    "source_distribution": source_dist or {},
                }),
            )
            save_model_evaluation(
                conn,
                model_id=mid,
                eval_type="test",
                eval_period_start=str(test_df["source_timestamp"].min()),
                eval_period_end=str(test_df["source_timestamp"].max()),
                n_records=len(test_df),
                mae=metrics.get("mae"),
                rmse=metrics.get("rmse"),
                r2=metrics.get("r2"),
                mape=metrics.get("mape"),
                baseline_mae=baseline.get("mae"),
                baseline_rmse=baseline.get("rmse"),
                improvement_pct=round(
                    (comparison.get("mae_improvement", 0) / baseline["mae"]) * 100, 2
                ) if baseline.get("mae") else None,
            )
    except Exception as exc:
        logger.warning("Could not register model in v2 DB: %s", exc)


def _save_training_history(result: Dict[str, Any]) -> None:
    try:
        metrics = result.get("metrics", {})
        with db_connection() as conn:
            conn.execute(
                """
                INSERT INTO model_training_history
                  (model_name, pollutant_id, trained_at, training_records,
                   test_records, mae, rmse, r2, baseline_mae, status, notes)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    result["model_name"],
                    result["pollutant"],
                    format_dt(utcnow_naive()),
                    result.get("training_records", 0),
                    result.get("test_records", 0),
                    metrics.get("mae"),
                    metrics.get("rmse"),
                    metrics.get("r2"),
                    result.get("comparison", {}).get("baseline_mae"),
                    result.get("status", "unknown"),
                    result.get("error", ""),
                ),
            )
    except Exception as exc:
        logger.error("Could not save training history: %s", exc)
