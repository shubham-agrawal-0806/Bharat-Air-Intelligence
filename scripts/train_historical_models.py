"""
scripts/train_historical_models.py
Step 8 — Train & evaluate PM2.5 and PM10 forecasting models on genuine historical hourly data.

Uses chronological train/validation/test splits, excludes monthly/daily aggregates,
compares RandomForest, GradientBoosting, and Persistence/Mean baselines across 1h, 6h, 24h horizons,
and reports MAE, RMSE, R2, and per-city / per-station metrics.
"""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.logging_config import setup_logging
setup_logging()

from database.database_v2 import db_conn
from models.training_pipeline import train_pollutant_model

REPORT_PATH = Path("reports/ml_evaluation_report.json")

REPRESENTATIVE_CITIES = [
    "Delhi", "Mumbai", "Bengaluru", "Chennai", "Kolkata",
    "Hyderabad", "Pune", "Jaipur", "Lucknow", "Patna",
    "Ahmedabad", "Agra", "Chandigarh", "Bhopal", "Bhubaneswar",
    "Amritsar", "Asansol", "Bhiwadi", "Bulandshahr", "Chandrapur",
]


def load_representative_hourly_data(date_from: str = "2022-01-01") -> pd.DataFrame:
    """
    Load genuine hourly PM2.5 and PM10 observations for representative cities.
    Excludes monthly_avg, daily_aqi, and aqi records.
    """
    placeholders = ",".join("?" for _ in REPRESENTATIVE_CITIES)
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
    params = [date_from] + REPRESENTATIVE_CITIES
    with db_conn() as conn:
        conn.execute("PRAGMA cache_size = -128000")
        rows = conn.execute(query, params).fetchall()
    return pd.DataFrame([dict(r) for r in rows])


def main():
    print("=" * 60, flush=True)
    print("ML TRAINING & EVALUATION — HISTORICAL HOURLY DATA", flush=True)
    print("=" * 60, flush=True)

    print("Loading genuine hourly PM2.5 & PM10 observations...", flush=True)
    df = load_representative_hourly_data(date_from="2024-06-01")
    print(f"Loaded {len(df):,} hourly rows across {df['city_name'].nunique()} cities, {df['station_name'].nunique()} stations.", flush=True)

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "dataset": {
            "total_hourly_rows": int(len(df)),
            "cities": int(df["city_name"].nunique()),
            "stations": int(df["station_name"].nunique()),
            "date_from": str(df["obs_timestamp"].min()),
            "date_to": str(df["obs_timestamp"].max()),
        },
        "global_models": [],
        "station_models": [],
    }

    # 1. Global models: PM2.5 and PM10 × 1h, 6h, 24h
    for pol in ["pm2.5", "pm10"]:
        for h in [1, 6, 24]:
            print(f"\nTraining global {pol} (horizon={h}h)...", flush=True)
            res = train_pollutant_model(df, pol, forecast_horizon=h, scope="global")
            summary = {
                "pollutant": pol,
                "horizon_hours": h,
                "status": res["status"],
                "best_model": res.get("best_model_name"),
                "training_records": res.get("training_records"),
                "test_records": res.get("test_records"),
                "best_metrics": res.get("best_metrics"),
                "all_metrics": res.get("all_metrics"),
                "baseline_metrics": res.get("baseline_metrics"),
                "per_city_metrics_count": len(res.get("per_city_metrics", {})),
                "per_station_metrics_count": len(res.get("per_station_metrics", {})),
                "per_city_sample": dict(list(res.get("per_city_metrics", {}).items())[:10]),
            }
            report["global_models"].append(summary)
            print(
                f"  -> status={res['status']} best={res.get('best_model_name')} "
                f"metrics={res.get('best_metrics')} baseline_persist={res.get('baseline_metrics', {}).get('persistence')}",
                flush=True,
            )

    # 2. Station-specific 1h models for 8 major metro stations
    metro_targets = [
        "Delhi (City Average)", "Mumbai (City Average)", "Bengaluru (City Average)",
        "Chennai (City Average)", "Kolkata (City Average)", "Hyderabad (City Average)",
        "Jaipur (City Average)", "Lucknow (City Average)",
    ]
    for st_name in metro_targets:
        st_df = df[df["station_name"] == st_name]
        if len(st_df) < 200:
            continue
        for pol in ["pm2.5", "pm10"]:
            pol_df = st_df[st_df["pollutant_code"] == pol]
            if len(pol_df) < 200:
                continue
            print(f"Training station {st_name} | {pol} (1h)...", flush=True)
            res = train_pollutant_model(pol_df, pol, forecast_horizon=1, scope="station", scope_value=st_name)
            report["station_models"].append({
                "station": st_name,
                "pollutant": pol,
                "horizon_hours": 1,
                "status": res["status"],
                "best_model": res.get("best_model_name"),
                "training_records": res.get("training_records"),
                "test_records": res.get("test_records"),
                "best_metrics": res.get("best_metrics"),
                "baseline_persistence": res.get("baseline_metrics", {}).get("persistence"),
            })

    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved ML evaluation report to: {REPORT_PATH}", flush=True)


if __name__ == "__main__":
    main()
