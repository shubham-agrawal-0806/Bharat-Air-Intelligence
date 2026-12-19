"""
models/training_pipeline.py
Phase 7 — Enhanced ML Training Pipeline.

Implements:
- Lag features, rolling averages, hour/day/month/seasonal features
- Station and geographic features
- Missing-data indicators
- Chronological train/validation/test splits (no leakage)
- Multiple model comparison: RandomForest, GradientBoosting, XGBoost (optional), Baseline
- Global vs station-specific model selection
- Multiple forecast horizons: 1h, 6h, 24h
- Per-city and per-station performance reporting
- Model readiness status
- MAE, RMSE, R2, MAPE with baseline comparison
"""

import json
import logging
import warnings
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor, HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from database.database import db_connection
from database.database_v2 import db_conn, register_model, save_model_evaluation
from models.model_registry import save_model, load_model, model_exists
from utils.date_utils import format_dt, utcnow_naive

logger = logging.getLogger("ml.pipeline")

# ─── Configuration ────────────────────────────────────────────────────────────

# Minimum records needed to attempt training for a station/global model
MIN_RECORDS_GLOBAL = 200
MIN_RECORDS_STATION = 50
MIN_TEST_RECORDS = 20

# Try to import optional dependencies
try:
    import xgboost as xgb
    XGBOOST_AVAILABLE = True
except ImportError:
    XGBOOST_AVAILABLE = False
    logger.info("XGBoost not available. Install xgboost for additional model type.")

try:
    import lightgbm as lgb
    LIGHTGBM_AVAILABLE = True
except ImportError:
    LIGHTGBM_AVAILABLE = False
    logger.info("LightGBM not available. Install lightgbm for additional model type.")


# ─── Feature engineering ──────────────────────────────────────────────────────

def engineer_features(
    df: pd.DataFrame,
    pollutant: str,
    forecast_horizon: int = 1,
    value_col: str = "value_avg",
    ts_col: str = "obs_timestamp",
) -> Tuple[Optional[pd.DataFrame], str]:
    """
    Build a feature matrix for a single pollutant with the given forecast horizon.
    
    Features:
    - Time: hour, day_of_week, day_of_month, month, year, is_weekend, season
    - Lag: lag_1h, lag_2h, lag_3h, lag_6h, lag_12h, lag_24h
    - Rolling: rolling_mean_3h, rolling_mean_6h, rolling_mean_24h
    - Rolling: rolling_std_3h, rolling_std_24h
    - Rolling: rolling_min_24h, rolling_max_24h
    - Missing-data indicator: lag_1h_missing, lag_6h_missing
    - Station: station_encoded (integer), state_encoded (integer)

    Target = pollutant value at t + forecast_horizon.
    """
    if df.empty:
        return None, "Empty DataFrame."

    # Filter to this pollutant only
    pdata = df[
        (df["pollutant_code"] == pollutant)
        & df[value_col].notna()
        & (df["quality_flag"].isin(["valid", "zero"]))  # include zeros
    ].copy()

    if len(pdata) < MIN_RECORDS_STATION:
        return None, f"Insufficient data: {len(pdata)} records for {pollutant}."

    # Parse timestamp
    pdata[ts_col] = pd.to_datetime(pdata[ts_col], errors="coerce")
    pdata = pdata.dropna(subset=[ts_col]).copy()
    if "station_name" not in pdata.columns:
        pdata["station_name"] = "default_station"
    pdata = pdata.sort_values(["station_name", ts_col]).reset_index(drop=True)
    pdata = pdata.drop_duplicates(subset=["station_name", ts_col], keep="last")

    ts = pdata[ts_col]

    # ── Time features ──────────────────────────────────────────────────────────
    pdata["hour"]          = ts.dt.hour
    pdata["day_of_week"]   = ts.dt.day_of_week
    pdata["day_of_month"]  = ts.dt.day
    pdata["month"]         = ts.dt.month
    pdata["year"]          = ts.dt.year
    pdata["is_weekend"]    = (ts.dt.day_of_week >= 5).astype(int)
    pdata["season"]        = ts.dt.month.map(_month_to_season)
    pdata["hour_sin"]      = np.sin(2 * np.pi * ts.dt.hour / 24)
    pdata["hour_cos"]      = np.cos(2 * np.pi * ts.dt.hour / 24)
    pdata["month_sin"]     = np.sin(2 * np.pi * ts.dt.month / 12)
    pdata["month_cos"]     = np.cos(2 * np.pi * ts.dt.month / 12)
    pdata["day_of_year"]   = ts.dt.day_of_year

    # ── Lag features (computed strictly per station, no future median leakage) ─
    grp = pdata.groupby("station_name")[value_col]
    for lag in [1, 2, 3, 6, 12, 24]:
        col = f"lag_{lag}h"
        pdata[col] = grp.shift(lag)
        pdata[f"lag_{lag}h_missing"] = pdata[col].isna().astype(int)
        pdata[col] = pdata[col].fillna(0.0)

    # ── Rolling features (computed strictly per station) ──────────────────────
    for window in [3, 6, 12, 24]:
        pdata[f"rolling_mean_{window}h"] = grp.transform(
            lambda s: s.shift(1).rolling(window, min_periods=1).mean()
        ).fillna(0.0)
        pdata[f"rolling_std_{window}h"] = grp.transform(
            lambda s: s.shift(1).rolling(window, min_periods=1).std()
        ).fillna(0.0)
    pdata["rolling_min_24h"] = grp.transform(
        lambda s: s.shift(1).rolling(24, min_periods=1).min()
    ).fillna(0.0)
    pdata["rolling_max_24h"] = grp.transform(
        lambda s: s.shift(1).rolling(24, min_periods=1).max()
    ).fillna(0.0)
    pdata["rolling_range_24h"] = pdata["rolling_max_24h"] - pdata["rolling_min_24h"]

    # ── Station / geographic features ─────────────────────────────────────────
    station_map = {v: i for i, v in enumerate(pdata["station_name"].unique())}
    pdata["station_encoded"] = pdata["station_name"].map(station_map).fillna(-1).astype(int)

    if "state_name" in pdata.columns:
        state_map = {v: i for i, v in enumerate(pdata["state_name"].unique())}
        pdata["state_encoded"] = pdata["state_name"].map(state_map).fillna(-1).astype(int)
    else:
        pdata["state_encoded"] = 0

    # ── Target variable (computed strictly per station, then sorted globally) ───
    target_col = f"target_{forecast_horizon}h"
    pdata[target_col] = grp.shift(-forecast_horizon)

    # Drop rows where target is NaN (end of each station's series)
    pdata = pdata.dropna(subset=[target_col]).sort_values(ts_col).reset_index(drop=True)

    if len(pdata) < MIN_RECORDS_STATION:
        return None, f"Insufficient data after feature engineering: {len(pdata)} rows."

    pdata["_target"] = pdata[target_col]
    return pdata, ""


def _month_to_season(month: int) -> int:
    """Map month to season code (India): 1=Winter, 2=Pre-monsoon, 3=Monsoon, 4=Post-monsoon."""
    if month in (12, 1, 2):
        return 1
    elif month in (3, 4, 5):
        return 2
    elif month in (6, 7, 8, 9):
        return 3
    else:
        return 4


FEATURE_COLUMNS_V2 = [
    "hour", "day_of_week", "day_of_month", "month", "year",
    "is_weekend", "season", "hour_sin", "hour_cos",
    "month_sin", "month_cos", "day_of_year",
    "lag_1h", "lag_2h", "lag_3h", "lag_6h", "lag_12h", "lag_24h",
    "lag_1h_missing", "lag_6h_missing",
    "rolling_mean_3h", "rolling_mean_6h", "rolling_mean_12h", "rolling_mean_24h",
    "rolling_std_3h", "rolling_std_24h",
    "rolling_min_24h", "rolling_max_24h", "rolling_range_24h",
    "station_encoded", "state_encoded",
]


# ─── Chronological split ──────────────────────────────────────────────────────

def chronological_split_3way(
    df: pd.DataFrame,
    train_frac: float = 0.70,
    val_frac: float = 0.15,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Split a time-ordered DataFrame into train / validation / test sets.
    Uses chronological order — no random shuffling (prevents leakage).
    """
    n = len(df)
    train_end = int(n * train_frac)
    val_end = int(n * (train_frac + val_frac))
    return (
        df.iloc[:train_end].copy(),
        df.iloc[train_end:val_end].copy(),
        df.iloc[val_end:].copy(),
    )


# ─── Metrics ─────────────────────────────────────────────────────────────────

def compute_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    model_name: str = "",
) -> Dict[str, float]:
    """Compute MAE, RMSE, R2, MAPE."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        mae = float(mean_absolute_error(y_true, y_pred))
        rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
        r2 = float(r2_score(y_true, y_pred))
        # MAPE: exclude near-zero actuals to avoid division explosion
        nonzero = np.abs(y_true) > 1.0
        if nonzero.sum() > 0:
            mape = float(np.mean(np.abs((y_true[nonzero] - y_pred[nonzero]) / y_true[nonzero])) * 100)
        else:
            mape = float("nan")
    return {"mae": round(mae, 3), "rmse": round(rmse, 3), "r2": round(r2, 4), "mape": round(mape, 2)}


def baseline_persistence(y_train: np.ndarray, test_len: int) -> np.ndarray:
    """Persistence baseline: predict the last training value for all test points."""
    return np.full(test_len, y_train[-1])


def baseline_mean(y_train: np.ndarray, test_len: int) -> np.ndarray:
    """Mean baseline: predict training mean for all test points."""
    return np.full(test_len, np.mean(y_train))


# ─── Model builders ───────────────────────────────────────────────────────────

def _build_rf(n_estimators: int = 100, max_depth: int = 12) -> Pipeline:
    return Pipeline([
        ("scaler", StandardScaler()),
        ("model", RandomForestRegressor(
            n_estimators=n_estimators,
            max_depth=max_depth,
            random_state=42,
            n_jobs=-1,
            min_samples_leaf=5,
        )),
    ])


def _build_gb(n_estimators: int = 200, learning_rate: float = 0.05, max_depth: int = 6) -> Pipeline:
    return Pipeline([
        ("scaler", StandardScaler()),
        ("model", HistGradientBoostingRegressor(
            max_iter=n_estimators,
            learning_rate=learning_rate,
            max_depth=max_depth,
            random_state=42,
        )),
    ])


def _build_xgb() -> Optional[Any]:
    if not XGBOOST_AVAILABLE:
        return None
    return Pipeline([
        ("scaler", StandardScaler()),
        ("model", xgb.XGBRegressor(
            n_estimators=200,
            learning_rate=0.05,
            max_depth=6,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            verbosity=0,
        )),
    ])


def _build_lgb() -> Optional[Any]:
    if not LIGHTGBM_AVAILABLE:
        return None
    return Pipeline([
        ("scaler", StandardScaler()),
        ("model", lgb.LGBMRegressor(
            n_estimators=200,
            learning_rate=0.05,
            max_depth=6,
            subsample=0.8,
            random_state=42,
            verbose=-1,
        )),
    ])


# ─── Main training function ───────────────────────────────────────────────────

def train_pollutant_model(
    df: pd.DataFrame,
    pollutant: str,
    forecast_horizon: int = 1,
    scope: str = "global",
    scope_value: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Train and evaluate models for a single pollutant at a given forecast horizon.
    
    Returns a result dict with:
    - best_model_name
    - all_metrics (per model)
    - best_metrics
    - baseline_metrics
    - training_records, test_records
    - status
    - error
    """
    result: Dict[str, Any] = {
        "pollutant": pollutant,
        "forecast_horizon_hours": forecast_horizon,
        "scope": scope,
        "scope_value": scope_value,
        "status": "not_started",
        "best_model_name": None,
        "best_metrics": {},
        "all_metrics": {},
        "baseline_metrics": {},
        "training_records": 0,
        "test_records": 0,
        "error": "",
    }

    # Feature engineering
    features_df, err = engineer_features(df, pollutant, forecast_horizon)
    if features_df is None:
        result["status"] = "insufficient_data"
        result["error"] = err
        logger.warning("Training skipped (%s, h=%d): %s", pollutant, forecast_horizon, err)
        _save_to_registry(result)
        return result

    min_req = MIN_RECORDS_GLOBAL if scope == "global" else MIN_RECORDS_STATION
    if len(features_df) < min_req:
        result["status"] = "insufficient_data"
        result["error"] = f"Only {len(features_df)} records (need {min_req} for {scope} model)."
        _save_to_registry(result)
        return result

    # Available feature columns
    available_features = [c for c in FEATURE_COLUMNS_V2 if c in features_df.columns]

    # 3-way chronological split
    train_df, val_df, test_df = chronological_split_3way(features_df)
    if len(test_df) < MIN_TEST_RECORDS:
        result["status"] = "insufficient_data"
        result["error"] = f"Test set too small: {len(test_df)} records."
        _save_to_registry(result)
        return result

    X_train = train_df[available_features].values
    y_train = train_df["_target"].values
    X_val   = val_df[available_features].values if len(val_df) > 0 else X_train[:5]
    y_val   = val_df["_target"].values if len(val_df) > 0 else y_train[:5]
    X_test  = test_df[available_features].values
    y_test  = test_df["_target"].values

    result["training_records"] = len(train_df)
    result["test_records"] = len(test_df)

    # Baselines
    base_persist = baseline_persistence(y_train, len(y_test))
    base_mean    = baseline_mean(y_train, len(y_test))
    result["baseline_metrics"] = {
        "persistence": compute_metrics(y_test, base_persist, "persistence"),
        "mean": compute_metrics(y_test, base_mean, "mean"),
    }

    # Candidates
    candidates = [
        ("random_forest", _build_rf()),
        ("gradient_boosting", _build_gb()),
    ]
    if XGBOOST_AVAILABLE:
        candidates.append(("xgboost", _build_xgb()))
    if LIGHTGBM_AVAILABLE:
        candidates.append(("lightgbm", _build_lgb()))

    best_mae = float("inf")
    best_name = None
    best_model = None

    for model_type, pipeline in candidates:
        if pipeline is None:
            continue
        try:
            pipeline.fit(X_train, y_train)
            y_pred = pipeline.predict(X_test)
            y_pred = np.maximum(y_pred, 0.0)  # concentrations ≥ 0
            metrics = compute_metrics(y_test, y_pred, model_type)
            result["all_metrics"][model_type] = metrics

            if metrics["mae"] < best_mae:
                best_mae = metrics["mae"]
                best_name = model_type
                best_model = pipeline

            logger.info(
                "%s | %s | h=%d | %s — MAE=%.3f RMSE=%.3f R2=%.4f",
                scope, pollutant, forecast_horizon, model_type,
                metrics["mae"], metrics["rmse"], metrics["r2"],
            )
        except Exception as exc:
            logger.error("Model %s training failed: %s", model_type, exc)
            result["all_metrics"][model_type] = {"error": str(exc)}

    if best_name is None or best_model is None:
        result["status"] = "failed"
        result["error"] = "All model candidates failed to train."
        _save_to_registry(result)
        return result

    result["best_model_name"] = best_name
    result["best_metrics"] = result["all_metrics"][best_name]
    result["status"] = "trained"

    # Save best model
    model_key = f"{pollutant}_{scope}_{scope_value or 'global'}_{forecast_horizon}h_{best_name}"
    save_model(best_model, model_key, {
        "pollutant": pollutant,
        "forecast_horizon_hours": forecast_horizon,
        "scope": scope,
        "scope_value": scope_value,
        "features": available_features,
        **result["best_metrics"],
    })

    # Per-city / per-station breakdown
    result["per_station_metrics"] = _per_group_metrics(
        test_df, best_model, available_features, "station_name"
    )
    result["per_city_metrics"] = _per_group_metrics(
        test_df, best_model, available_features, "city_name"
    )

    # Persist to model_registry
    _save_to_registry(result, model_path=model_key, features=available_features)

    return result


def _per_group_metrics(
    test_df: pd.DataFrame,
    model: Any,
    features: List[str],
    group_col: str,
) -> Dict[str, Any]:
    """Compute per-group metrics on test set."""
    if group_col not in test_df.columns:
        return {}
    out = {}
    for group_val, group_df in test_df.groupby(group_col):
        if len(group_df) < 5:
            continue
        X = group_df[features].values
        y = group_df["_target"].values
        try:
            pred = np.maximum(model.predict(X), 0.0)
            out[str(group_val)] = compute_metrics(y, pred)
        except Exception:
            pass
    return out


def _save_to_registry(result: Dict[str, Any], model_path: Optional[str] = None, features: Optional[List[str]] = None):
    """Persist model run to model_registry and model_evaluations tables."""
    try:
        with db_conn() as conn:
            model_id = register_model(
                conn,
                model_name=result.get("best_model_name") or "none",
                model_type=result.get("best_model_name") or "none",
                pollutant=result.get("pollutant", ""),
                scope=result.get("scope", "global"),
                scope_value=result.get("scope_value"),
                file_path=model_path,
                forecast_horizon_hours=result.get("forecast_horizon_hours"),
                training_records=result.get("training_records", 0),
                test_records=result.get("test_records", 0),
                feature_list=features or [],
                status=result.get("status", "failed"),
                notes=result.get("error", ""),
            )
            if result.get("status") == "trained" and result.get("best_metrics"):
                m = result["best_metrics"]
                bm = result.get("baseline_metrics", {}).get("persistence", {})
                improvement_pct = None
                if bm.get("mae") and m.get("mae"):
                    improvement_pct = round((bm["mae"] - m["mae"]) / bm["mae"] * 100, 2)
                save_model_evaluation(
                    conn,
                    model_id=model_id,
                    eval_type="test",
                    n_records=result.get("test_records", 0),
                    mae=m.get("mae"),
                    rmse=m.get("rmse"),
                    r2=m.get("r2"),
                    mape=m.get("mape"),
                    baseline_mae=bm.get("mae"),
                    baseline_rmse=bm.get("rmse"),
                    improvement_pct=improvement_pct,
                    per_station_metrics=result.get("per_station_metrics", {}),
                    per_city_metrics=result.get("per_city_metrics", {}),
                )
    except Exception as exc:
        logger.error("Could not persist model to registry: %s", exc)


# ─── Full pipeline runner ─────────────────────────────────────────────────────

def run_full_training_pipeline(
    df: Optional[pd.DataFrame] = None,
    pollutants: Optional[List[str]] = None,
    horizons: Optional[List[int]] = None,
    include_station_models: bool = True,
    min_station_records: int = MIN_RECORDS_STATION,
) -> Dict[str, Any]:
    """
    Run the full ML training pipeline.
    
    1. Loads observations from v2 database if df is None.
    2. Trains global models for each pollutant × horizon.
    3. Optionally trains per-station models where data is sufficient.
    4. Returns comprehensive results dict.
    """
    if pollutants is None:
        pollutants = ["pm2.5", "pm10"]
    if horizons is None:
        horizons = [1, 6, 24]

    summary: Dict[str, Any] = {
        "started_at": format_dt(utcnow_naive()),
        "pollutants": pollutants,
        "horizons": horizons,
        "global_results": [],
        "station_results": [],
        "model_readiness": {},
        "total_trained": 0,
        "total_insufficient": 0,
        "total_failed": 0,
    }

    # Load data from v2 database
    if df is None:
        df = _load_observations_for_training()

    if df is None or df.empty:
        summary["error"] = "No observations available for training. Run data collection first."
        return summary

    logger.info(
        "Training pipeline started: %d records, pollutants=%s, horizons=%s",
        len(df), pollutants, horizons,
    )

    # ── Global models ─────────────────────────────────────────────────────────
    for pollutant in pollutants:
        for horizon in horizons:
            r = train_pollutant_model(
                df, pollutant, forecast_horizon=horizon, scope="global"
            )
            summary["global_results"].append(r)
            if r["status"] == "trained":
                summary["total_trained"] += 1
            elif r["status"] == "insufficient_data":
                summary["total_insufficient"] += 1
            else:
                summary["total_failed"] += 1

    # ── Station-specific models ───────────────────────────────────────────────
    if include_station_models and "station_name" in df.columns:
        for station_name, station_df in df.groupby("station_name"):
            # Only try stations with enough data
            if len(station_df[df["quality_flag"].isin(["valid", "zero"])]) < min_station_records:
                continue
            for pollutant in pollutants:
                pol_data = station_df[station_df["pollutant_code"] == pollutant]
                if len(pol_data) < min_station_records:
                    continue
                r = train_pollutant_model(
                    pol_data, pollutant,
                    forecast_horizon=1,  # 1h only for station-specific
                    scope="station",
                    scope_value=str(station_name),
                )
                summary["station_results"].append(r)
                if r["status"] == "trained":
                    summary["total_trained"] += 1

    # ── Model readiness summary ───────────────────────────────────────────────
    for pollutant in pollutants:
        for horizon in horizons:
            key = f"{pollutant}_{horizon}h"
            matching = [
                r for r in summary["global_results"]
                if r["pollutant"] == pollutant and r["forecast_horizon_hours"] == horizon
            ]
            if matching and matching[0]["status"] == "trained":
                summary["model_readiness"][key] = {
                    "ready": True,
                    "model": matching[0]["best_model_name"],
                    "mae": matching[0]["best_metrics"].get("mae"),
                    "r2": matching[0]["best_metrics"].get("r2"),
                }
            else:
                summary["model_readiness"][key] = {
                    "ready": False,
                    "reason": matching[0]["error"] if matching else "Not attempted",
                }

    summary["finished_at"] = format_dt(utcnow_naive())
    logger.info(
        "Training complete: trained=%d, insufficient=%d, failed=%d",
        summary["total_trained"], summary["total_insufficient"], summary["total_failed"],
    )
    return summary


def _load_observations_for_training() -> Optional[pd.DataFrame]:
    """Load all valid observations from v2 database for ML training."""
    try:
        with db_conn() as conn:
            rows = conn.execute(
                """
                SELECT
                    aqo.obs_timestamp,
                    aqo.pollutant_code,
                    aqo.value_avg,
                    aqo.quality_flag,
                    aqo.source_type,
                    sm.station_name,
                    sm.latitude,
                    sm.longitude,
                    s.name AS state_name,
                    c.name AS city_name
                FROM air_quality_observations aqo
                LEFT JOIN station_master sm ON sm.id = aqo.station_master_id
                LEFT JOIN states s ON s.id = sm.state_id
                LEFT JOIN cities c ON c.id = sm.city_id
                LEFT JOIN ingestion_jobs ij ON ij.id = aqo.ingestion_job_id
                WHERE aqo.quality_flag IN ('valid', 'zero')
                  AND aqo.value_avg IS NOT NULL
                  AND aqo.pollutant_code != 'aqi'
                  AND (ij.job_type IS NULL OR ij.job_type NOT IN ('monthly_avg', 'daily_aqi'))
                  AND (sm.station_name IS NULL OR sm.station_name NOT LIKE '%(Monthly Average)%')
                ORDER BY aqo.obs_timestamp
                """
            ).fetchall()
            if not rows:
                return None
            return pd.DataFrame([dict(r) for r in rows])
    except Exception as exc:
        logger.error("Could not load training data from v2 DB: %s", exc)
        # Fallback: try v1 observations table
        try:
            with db_connection() as conn:
                rows = conn.execute(
                    """
                    SELECT
                        o.source_timestamp AS obs_timestamp,
                        o.pollutant_id AS pollutant_code,
                        o.pollutant_avg AS value_avg,
                        o.quality_flag,
                        'live' AS source_type,
                        s.station_name,
                        l.state AS state_name,
                        l.city AS city_name
                    FROM observations o
                    JOIN stations s ON s.id = o.station_id
                    JOIN locations l ON l.id = s.location_id
                    WHERE o.quality_flag IN ('valid')
                      AND o.pollutant_avg IS NOT NULL
                    ORDER BY o.source_timestamp
                    """
                ).fetchall()
                if rows:
                    return pd.DataFrame([dict(r) for r in rows])
        except Exception as exc2:
            logger.error("Fallback v1 DB load also failed: %s", exc2)
        return None
