"""
scripts/phase10_task4_ml_reconciliation.py
Phase 10 Task 4 — Reproducible ML evaluation comparing RandomForest, HistGradientBoosting,
and TRUE Persistence Baseline (y_hat(t+h) = y(t)) on identical chronological test samples
and unseen held-out stations. Does NOT overwrite production model artifacts.
"""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor, HistGradientBoostingRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.database_v2 import db_conn
from models.training_pipeline import (
    engineer_features,
    chronological_split_3way,
    compute_metrics,
    FEATURE_COLUMNS_V2,
)

REPORT_PATH = Path("reports/phase10_model_comparison.json")

TRAIN_CITIES = [
    "Delhi", "Mumbai", "Bengaluru", "Chennai", "Kolkata",
    "Hyderabad", "Pune", "Ahmedabad", "Agra", "Chandigarh",
    "Bhubaneswar", "Amritsar", "Asansol", "Bhiwadi", "Bulandshahr", "Chandrapur",
]
UNSEEN_CITIES = ["Jaipur", "Lucknow", "Patna", "Bhopal"]


def load_hourly(cities, date_from="2024-06-01"):
    placeholders = ",".join("?" for _ in cities)
    query = f"""
        SELECT
            aqo.obs_timestamp,
            aqo.pollutant_code,
            aqo.value_avg,
            aqo.quality_flag,
            aqo.source_type,
            sm.station_name,
            s.name AS state_name,
            c.name AS city_name
        FROM air_quality_observations aqo
        JOIN station_master sm ON sm.id = aqo.station_master_id
        LEFT JOIN states s ON s.id = sm.state_id
        LEFT JOIN cities c ON c.id = sm.city_id
        LEFT JOIN ingestion_jobs ij ON ij.id = aqo.ingestion_job_id
        WHERE aqo.pollutant_code IN ('pm2.5', 'pm10')
          AND aqo.quality_flag IN ('valid', 'zero')
          AND aqo.value_avg IS NOT NULL
          AND aqo.obs_timestamp >= ?
          AND c.name IN ({placeholders})
          AND (ij.job_type IS NULL OR ij.job_type NOT IN ('monthly_avg', 'daily_aqi'))
          AND sm.station_name NOT LIKE '%(Monthly Average)%'
        ORDER BY aqo.obs_timestamp
    """
    with db_conn() as conn:
        conn.execute("PRAGMA cache_size = -128000")
        rows = conn.execute(query, [date_from] + cities).fetchall()
    return pd.DataFrame([dict(r) for r in rows])


def main():
    print("=" * 60, flush=True)
    print("PHASE 10 TASK 4 — ML & TRUE PERSISTENCE RECONCILIATION", flush=True)
    print("=" * 60, flush=True)

    train_raw = load_hourly(TRAIN_CITIES)
    unseen_raw = load_hourly(UNSEEN_CITIES)
    print(f"Train-pool rows: {len(train_raw):,} | Unseen-station rows: {len(unseen_raw):,}", flush=True)

    comparisons = []
    exposed_horizons = {}

    for pol in ["pm2.5", "pm10"]:
        exposed_horizons[pol] = []
        for h in [1, 6, 24]:
            print(f"\nEvaluating {pol} | horizon={h}h...", flush=True)
            feat_df, err = engineer_features(train_raw, pol, forecast_horizon=h)
            unseen_df, _ = engineer_features(unseen_raw, pol, forecast_horizon=h)

            avail = [c for c in FEATURE_COLUMNS_V2 if c in feat_df.columns]
            tr_df, val_df, te_df = chronological_split_3way(feat_df)

            X_tr, y_tr = tr_df[avail].values, tr_df["_target"].values
            X_te, y_te = te_df[avail].values, te_df["_target"].values
            # True persistence: y_hat(t+h) = y(t) = value_avg at time t
            y_persist_te = te_df["value_avg"].values

            X_un = unseen_df[avail].values if unseen_df is not None else None
            y_un = unseen_df["_target"].values if unseen_df is not None else None
            y_persist_un = unseen_df["value_avg"].values if unseen_df is not None else None

            persist_te_m = compute_metrics(y_te, y_persist_te, "true_persistence")
            persist_un_m = compute_metrics(y_un, y_persist_un, "true_persistence_unseen") if y_un is not None else {}

            rf = Pipeline([
                ("scaler", StandardScaler()),
                ("model", RandomForestRegressor(n_estimators=60, max_depth=12, random_state=42, n_jobs=-1, min_samples_leaf=5)),
            ])
            hgb = Pipeline([
                ("scaler", StandardScaler()),
                ("model", HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, max_depth=6, random_state=42)),
            ])

            rf.fit(X_tr, y_tr)
            rf_pred_te = np.maximum(rf.predict(X_te), 0.0)
            rf_te_m = compute_metrics(y_te, rf_pred_te, "random_forest")
            rf_un_m = compute_metrics(y_un, np.maximum(rf.predict(X_un), 0.0), "rf_unseen") if X_un is not None else {}

            hgb.fit(X_tr, y_tr)
            hgb_pred_te = np.maximum(hgb.predict(X_te), 0.0)
            hgb_te_m = compute_metrics(y_te, hgb_pred_te, "hist_gradient_boosting")
            hgb_un_m = compute_metrics(y_un, np.maximum(hgb.predict(X_un), 0.0), "hgb_unseen") if X_un is not None else {}

            best_mae = min(rf_te_m["mae"], hgb_te_m["mae"])
            beats_persist = best_mae < persist_te_m["mae"]
            if beats_persist:
                exposed_horizons[pol].append(h)

            entry = {
                "pollutant": pol,
                "horizon_hours": h,
                "train_samples": int(len(tr_df)),
                "test_samples": int(len(te_df)),
                "unseen_samples": int(len(unseen_df)) if unseen_df is not None else 0,
                "test_set_metrics": {
                    "true_persistence": persist_te_m,
                    "random_forest": rf_te_m,
                    "hist_gradient_boosting": hgb_te_m,
                },
                "unseen_stations_metrics": {
                    "true_persistence": persist_un_m,
                    "random_forest": rf_un_m,
                    "hist_gradient_boosting": hgb_un_m,
                },
                "beats_true_persistence_on_test": bool(beats_persist),
            }
            comparisons.append(entry)
            print(
                f"  Test MAE -> TruePersist={persist_te_m['mae']}, RF={rf_te_m['mae']}, HGB={hgb_te_m['mae']} | "
                f"BeatsPersist={beats_persist}",
                flush=True,
            )

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "root_cause_findings": {
            "persistence_bug_in_training_pipeline": (
                "models/training_pipeline.py baseline_persistence(y_train, test_len) returned a constant "
                "np.full(test_len, y_train[-1]) instead of y(t) predicting y(t+h), inflating persistence MAE "
                "to 38.134 (1h), 79.853 (6h), 41.669 (24h). True persistence y_hat(t+h)=y(t) is evaluated here."
            ),
            "high_station_r2_explanation": (
                "Hourly PM2.5/PM10 exhibits strong 1h autocorrelation (lag_1h / current value_avg), "
                "so single-station 1h R2 >= 0.90 reflects strong short-term persistence rather than long-range skill."
            ),
        },
        "exposed_horizons_beating_baseline": exposed_horizons,
        "comparisons": comparisons,
    }
    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved {REPORT_PATH}", flush=True)


if __name__ == "__main__":
    main()
