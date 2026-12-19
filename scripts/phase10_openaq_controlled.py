"""
scripts/phase10_openaq_controlled.py
Phase 10 Task 6 — Controlled, resumable OpenAQ v3 ingestion for PM2.5 and PM10
using existing checkpoints, bounded batches, and serialized SQLite writes.
"""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.logging_config import setup_logging
setup_logging()

from database.database_v2 import db_conn
from integrations.openaq_ingestor import ingest_nationwide

REPORT_PATH = Path("reports/phase10_ingestion_progress.json")


def get_openaq_snapshot():
    with db_conn() as conn:
        loc_total = conn.execute("SELECT COUNT(*) FROM openaq_locations").fetchone()[0]
        loc_covered = conn.execute(
            """
            SELECT COUNT(DISTINCT openaq_location_id) FROM openaq_sensors
            WHERE LOWER(pollutant_code) IN ('pm2.5', 'pm10') AND ingestion_status = 'completed'
            """
        ).fetchone()[0]
        sensor_rows = conn.execute(
            """
            SELECT LOWER(pollutant_code) AS pollutant, ingestion_status, COUNT(*) AS cnt
            FROM openaq_sensors
            WHERE LOWER(pollutant_code) IN ('pm2.5', 'pm10')
            GROUP BY LOWER(pollutant_code), ingestion_status
            """
        ).fetchall()
        total_openaq_obs = conn.execute(
            """
            SELECT COUNT(*) FROM air_quality_observations aqo
            JOIN data_sources ds ON ds.id = aqo.data_source_id
            WHERE ds.name = 'OPENAQ_API_V3'
            """
        ).fetchone()[0]

    by_pol = {}
    totals = {"total": 0, "completed": 0, "pending": 0, "failed": 0, "in_progress": 0}
    for pol, status, cnt in sensor_rows:
        by_pol.setdefault(pol, {})[status] = cnt
        totals["total"] += cnt
        if status in totals:
            totals[status] += cnt
        else:
            totals[status] = cnt

    return {
        "locations_total": loc_total,
        "locations_with_completed_pm_sensors": loc_covered,
        "pm25_pm10_sensors": totals,
        "by_pollutant": by_pol,
        "total_openaq_observations_in_db": total_openaq_obs,
    }


def main(max_sensors: int = 25):
    print("=" * 60, flush=True)
    print(f"PHASE 10 TASK 6 — CONTROLLED OPENAQ V3 INGESTION (max_sensors={max_sensors})", flush=True)
    print("=" * 60, flush=True)

    before = get_openaq_snapshot()
    print(f"Before: {before['pm25_pm10_sensors']}, obs={before['total_openaq_observations_in_db']:,}", flush=True)

    batch_result = ingest_nationwide(
        pollutants=("pm2.5", "pm10"),
        start_date="2015-01-01",
        chunk_days=365,
        max_sensors=max_sensors,
    )

    after = get_openaq_snapshot()
    print(f"Batch result: {batch_result}", flush=True)
    print(f"After:  {after['pm25_pm10_sensors']}, obs={after['total_openaq_observations_in_db']:,}", flush=True)

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "batch_config": {
            "pollutants": ["pm2.5", "pm10"],
            "start_date": "2015-01-01",
            "chunk_days": 365,
            "max_sensors": max_sensors,
        },
        "batch_result": {
            "job_id": batch_result.get("job_id"),
            "sensors_processed": batch_result.get("sensors_processed", 0),
            "records_downloaded": batch_result.get("total_fetched", 0),
            "records_inserted": batch_result.get("total_inserted", 0),
            "records_skipped": batch_result.get("total_skipped", 0),
            "records_rejected": 0,
            "failed_chunks": batch_result.get("failed_chunks", 0),
        },
        "before_snapshot": before,
        "after_snapshot": after,
        "nationwide_complete": (
            after["pm25_pm10_sensors"].get("pending", 0) == 0
            and after["pm25_pm10_sensors"].get("failed", 0) == 0
        ),
    }
    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved {REPORT_PATH}", flush=True)


if __name__ == "__main__":
    main(max_sensors=3)
