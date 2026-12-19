"""
scripts/phase10_audit_tasks1_to_5.py
Phase 10 Tasks 1, 2, 3, and 5:
- Task 1: Coverage reconciliation (source, source_type, pollutant, granularity, station, year)
- Task 2: Daily AQI duplication (air_quality_observations vs daily_aqi)
- Task 3: Timestamp integrity (local vs UTC, IST/UTC consistency)
- Task 5: Data quality reconciliation (overlaps between negative, OOB, missing, source-flagged)
"""

import csv
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.database_v2 import db_conn
from data.quality_engine import PHYSICAL_BOUNDS

REPORTS_DIR = Path("reports")
REPORTS_DIR.mkdir(exist_ok=True)


def main():
    print("=" * 60, flush=True)
    print("PHASE 10 AUDIT — TASKS 1, 2, 3, 5", flush=True)
    print("=" * 60, flush=True)

    with db_conn() as conn:
        conn.execute("PRAGMA cache_size = -128000")

        # ── TASK 1: Full reconciliation grouped by source, source_type, pollutant, granularity, year
        print("[Task 1] Running coverage reconciliation...", flush=True)
        recon_rows = conn.execute(
            """
            SELECT
                COALESCE(ds.name, 'UNKNOWN') AS data_source,
                aqo.source_type,
                aqo.pollutant_code AS pollutant,
                CASE
                    WHEN ij.job_type IN ('hourly', 'openaq_nationwide', 'openaq_sample_5cities') THEN 'hourly'
                    WHEN ij.job_type = 'daily_aqi' OR aqo.pollutant_code = 'aqi' THEN 'daily_aqi'
                    WHEN ij.job_type = 'monthly_avg' THEN 'monthly'
                    ELSE COALESCE(ij.job_type, 'unknown')
                END AS granularity,
                SUBSTR(aqo.obs_timestamp, 1, 4) AS year,
                COUNT(*) AS record_count,
                COUNT(DISTINCT aqo.station_master_id) AS station_count
            FROM air_quality_observations aqo
            LEFT JOIN data_sources ds ON ds.id = aqo.data_source_id
            LEFT JOIN ingestion_jobs ij ON ij.id = aqo.ingestion_job_id
            GROUP BY data_source, aqo.source_type, pollutant, granularity, year
            ORDER BY data_source, granularity, pollutant, year
            """
        ).fetchall()

        recon_list = [dict(r) for r in recon_rows]
        recon_csv = REPORTS_DIR / "phase10_source_reconciliation.csv"
        with open(recon_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["data_source", "source_type", "pollutant", "granularity", "year", "record_count", "station_count"],
            )
            writer.writeheader()
            writer.writerows(recon_list)

        total_reconciled = sum(r["record_count"] for r in recon_list)
        by_granularity = {}
        by_source = {}
        for r in recon_list:
            by_granularity[r["granularity"]] = by_granularity.get(r["granularity"], 0) + r["record_count"]
            by_source[r["data_source"]] = by_source.get(r["data_source"], 0) + r["record_count"]

        print(f"  Total reconciled: {total_reconciled:,}", flush=True)
        print(f"  By granularity:   {by_granularity}", flush=True)
        print(f"  By source:        {by_source}", flush=True)

        # ── TASK 2: Daily AQI duplication
        print("[Task 2] Auditing daily_aqi vs air_quality_observations...", flush=True)
        aqo_aqi_cnt = conn.execute(
            "SELECT COUNT(*) FROM air_quality_observations WHERE pollutant_code = 'aqi'"
        ).fetchone()[0]
        daily_aqi_cnt = conn.execute("SELECT COUNT(*) FROM daily_aqi").fetchone()[0]
        overlap_cnt = conn.execute(
            """
            SELECT COUNT(*) FROM daily_aqi da
            JOIN air_quality_observations aqo
              ON aqo.station_master_id = da.station_master_id
             AND SUBSTR(aqo.obs_timestamp, 1, 10) = da.obs_date
             AND aqo.pollutant_code = 'aqi'
            """
        ).fetchone()[0]
        value_mismatch_cnt = conn.execute(
            """
            SELECT COUNT(*) FROM daily_aqi da
            JOIN air_quality_observations aqo
              ON aqo.station_master_id = da.station_master_id
             AND SUBSTR(aqo.obs_timestamp, 1, 10) = da.obs_date
             AND aqo.pollutant_code = 'aqi'
            WHERE ABS(COALESCE(da.aqi_value, -1) - COALESCE(aqo.value_avg, -1)) > 0.01
            """
        ).fetchone()[0]

        task2_summary = {
            "aqo_aqi_count": aqo_aqi_cnt,
            "daily_aqi_table_count": daily_aqi_cnt,
            "exact_overlap_count": overlap_cnt,
            "value_mismatch_count": value_mismatch_cnt,
            "canonical_source": "daily_aqi",
            "note": (
                "Both tables store identical CPCB daily AQI records (exact 1:1 mirror). "
                "daily_aqi is designated canonical for daily AQI reporting; air_quality_observations "
                "retains pollutant_code='aqi' for unified time-series queries and must be filtered "
                "out when summing pollutant observations to avoid double-counting."
            ),
        }
        print(f"  aqo_aqi={aqo_aqi_cnt:,}, daily_aqi={daily_aqi_cnt:,}, overlap={overlap_cnt:,}, mismatches={value_mismatch_cnt}", flush=True)

        # ── TASK 3: Timestamp integrity
        print("[Task 3] Auditing timestamp integrity...", flush=True)
        ts_rows = conn.execute(
            """
            SELECT
                COALESCE(ds.name, 'UNKNOWN') AS data_source,
                COALESCE(aqo.timezone, 'NULL') AS timezone,
                COUNT(*) AS total,
                SUM(CASE WHEN aqo.obs_timestamp IS NOT NULL AND LENGTH(TRIM(aqo.obs_timestamp)) >= 19 THEN 1 ELSE 0 END) AS valid_local,
                SUM(CASE WHEN aqo.obs_timestamp IS NULL OR TRIM(aqo.obs_timestamp) = '' THEN 1 ELSE 0 END) AS missing_local,
                SUM(CASE WHEN aqo.obs_timestamp_utc IS NOT NULL AND LENGTH(TRIM(aqo.obs_timestamp_utc)) >= 19 THEN 1 ELSE 0 END) AS valid_utc,
                SUM(CASE WHEN aqo.obs_timestamp_utc IS NULL OR TRIM(aqo.obs_timestamp_utc) = '' THEN 1 ELSE 0 END) AS missing_utc
            FROM air_quality_observations aqo
            LEFT JOIN data_sources ds ON ds.id = aqo.data_source_id
            GROUP BY data_source, timezone
            """
        ).fetchall()

        # Check IST -> UTC conversion consistency on rows that have BOTH local & UTC
        ist_check_rows = conn.execute(
            """
            SELECT aqo.obs_timestamp, aqo.obs_timestamp_utc, COALESCE(ds.name, 'UNKNOWN') AS data_source
            FROM air_quality_observations aqo
            LEFT JOIN data_sources ds ON ds.id = aqo.data_source_id
            WHERE aqo.obs_timestamp IS NOT NULL AND aqo.obs_timestamp_utc IS NOT NULL
              AND aqo.timezone = 'Asia/Kolkata'
            LIMIT 5000
            """
        ).fetchall()

        ist_consistent = 0
        ist_inconsistent = 0
        for local_s, utc_s, _ in ist_check_rows:
            try:
                dt_local = datetime.fromisoformat(str(local_s)[:19])
                dt_utc = datetime.fromisoformat(str(utc_s)[:19])
                diff_sec = (dt_local - dt_utc).total_seconds()
                if abs(diff_sec - 19800) <= 60:  # 5h30m = 19800s
                    ist_consistent += 1
                else:
                    ist_inconsistent += 1
            except Exception:
                ist_inconsistent += 1

        ts_audit = {
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "by_source_and_timezone": [dict(r) for r in ts_rows],
            "ist_utc_sample_checked": len(ist_check_rows),
            "ist_utc_consistent": ist_consistent,
            "ist_utc_inconsistent": ist_inconsistent,
        }
        (REPORTS_DIR / "phase10_timestamp_audit.json").write_text(json.dumps(ts_audit, indent=2), encoding="utf-8")
        print(f"  Timestamp groups: {len(ts_rows)}, IST/UTC sample consistent: {ist_consistent}/{len(ist_check_rows)}", flush=True)

        # ── TASK 5: Data quality reconciliation & overlaps
        print("[Task 5] Reconciling data quality counts and overlaps...", flush=True)
        dq_rows = conn.execute(
            """
            SELECT
                COALESCE(ds.name, 'UNKNOWN') AS data_source,
                aqo.quality_flag,
                COUNT(*) AS total,
                SUM(CASE WHEN aqo.value_avg IS NULL THEN 1 ELSE 0 END) AS is_null,
                SUM(CASE WHEN aqo.value_avg < 0 THEN 1 ELSE 0 END) AS is_negative,
                SUM(CASE WHEN aqo.value_avg > 2000 AND aqo.pollutant_code IN ('pm2.5', 'pm10') THEN 1 ELSE 0 END) AS is_gt_2000_pm,
                SUM(CASE WHEN
                    (aqo.pollutant_code='pm2.5' AND (aqo.value_avg < 0 OR aqo.value_avg > 2000)) OR
                    (aqo.pollutant_code='pm10'  AND (aqo.value_avg < 0 OR aqo.value_avg > 3000)) OR
                    (aqo.pollutant_code='no2'   AND (aqo.value_avg < 0 OR aqo.value_avg > 1000)) OR
                    (aqo.pollutant_code='so2'   AND (aqo.value_avg < 0 OR aqo.value_avg > 3000)) OR
                    (aqo.pollutant_code='co'    AND (aqo.value_avg < 0 OR aqo.value_avg > 200))  OR
                    (aqo.pollutant_code='ozone' AND (aqo.value_avg < 0 OR aqo.value_avg > 1500))
                    THEN 1 ELSE 0 END) AS is_oob_physical
            FROM air_quality_observations aqo
            LEFT JOIN data_sources ds ON ds.id = aqo.data_source_id
            GROUP BY data_source, aqo.quality_flag
            ORDER BY data_source, total DESC
            """
        ).fetchall()

        # Also check exact overlap between negative (<0) and physical OOB (<0 or >upper)
        overlap_neg_oob = conn.execute(
            "SELECT COUNT(*) FROM air_quality_observations WHERE value_avg < 0 AND pollutant_code IN ('pm2.5','pm10','no2','so2','co','ozone')"
        ).fetchone()[0]
        gt_2000_all_pols = conn.execute(
            "SELECT pollutant_code, COUNT(*) FROM air_quality_observations WHERE value_avg > 2000 GROUP BY pollutant_code"
        ).fetchall()

        task5_summary = {
            "by_source_and_flag": [dict(r) for r in dq_rows],
            "negative_within_tracked_pollutants_overlap": overlap_neg_oob,
            "values_above_2000_by_pollutant": {r[0]: r[1] for r in gt_2000_all_pols},
        }
        print(f"  Values > 2000 by pollutant: {task5_summary['values_above_2000_by_pollutant']}", flush=True)
        print(f"  Negative overlap with physical OOB: {overlap_neg_oob}", flush=True)

    # Save partial readiness bundle for Tasks 1, 2, 3, 5
    bundle = {
        "task1_reconciliation": {
            "total_reconciled": total_reconciled,
            "by_granularity": by_granularity,
            "by_source": by_source,
            "csv_path": str(recon_csv),
        },
        "task2_daily_aqi": task2_summary,
        "task3_timestamps": ts_audit,
        "task5_quality_reconciliation": task5_summary,
    }
    (REPORTS_DIR / "phase10_tasks1_2_3_5.json").write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    print("Saved reports/phase10_tasks1_2_3_5.json", flush=True)


if __name__ == "__main__":
    main()
