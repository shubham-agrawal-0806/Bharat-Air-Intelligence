"""
scripts/run_quality_validation.py
Step 7 — Comprehensive Data Quality Validation on the historical database.
Flags issues in-place without deleting or fabricating any records.
"""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.database_v2 import db_conn
from data.quality_engine import PHYSICAL_BOUNDS, GAP_THRESHOLD_HOURS

REPORT_PATH = Path("reports/data_quality_report.json")


def run_quality_validation():
    print("=" * 60, flush=True)
    print("DATA QUALITY VALIDATION — HISTORICAL DATABASE", flush=True)
    print("=" * 60, flush=True)

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "checks": {},
    }

    with db_conn() as conn:
        conn.execute("PRAGMA cache_size = -128000")

        # 1. Single-pass scan for missing/negative/OOB/unit/flag counts
        print("[1/4] Running single-pass completeness & bounds scan...", flush=True)
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN obs_timestamp IS NULL OR TRIM(obs_timestamp) = '' THEN 1 ELSE 0 END) AS missing_ts,
                SUM(CASE WHEN value_avg IS NULL THEN 1 ELSE 0 END) AS missing_val,
                SUM(CASE WHEN value_avg < 0 THEN 1 ELSE 0 END) AS neg_val,
                SUM(CASE WHEN pollutant_code='pm2.5' AND value_avg IS NOT NULL AND (value_avg < 0 OR value_avg > 2000) THEN 1 ELSE 0 END) AS oob_pm25,
                SUM(CASE WHEN pollutant_code='pm10'  AND value_avg IS NOT NULL AND (value_avg < 0 OR value_avg > 3000) THEN 1 ELSE 0 END) AS oob_pm10,
                SUM(CASE WHEN pollutant_code='no2'   AND value_avg IS NOT NULL AND (value_avg < 0 OR value_avg > 1000) THEN 1 ELSE 0 END) AS oob_no2,
                SUM(CASE WHEN pollutant_code='so2'   AND value_avg IS NOT NULL AND (value_avg < 0 OR value_avg > 3000) THEN 1 ELSE 0 END) AS oob_so2,
                SUM(CASE WHEN pollutant_code='co'    AND value_avg IS NOT NULL AND (value_avg < 0 OR value_avg > 200)  THEN 1 ELSE 0 END) AS oob_co,
                SUM(CASE WHEN pollutant_code='ozone' AND value_avg IS NOT NULL AND (value_avg < 0 OR value_avg > 1500) THEN 1 ELSE 0 END) AS oob_ozone
            FROM air_quality_observations
            """
        ).fetchone()
        total, missing_ts, missing_val, neg_count = row[0], row[1] or 0, row[2] or 0, row[3] or 0
        oob_by_pollutant = {
            pol: cnt for pol, cnt in [
                ("pm2.5", row[4] or 0), ("pm10", row[5] or 0), ("no2", row[6] or 0),
                ("so2", row[7] or 0), ("co", row[8] or 0), ("ozone", row[9] or 0),
            ] if cnt > 0
        }
        total_oob = sum(oob_by_pollutant.values())

        report["total_observations"] = total
        report["checks"]["missing_timestamps"] = missing_ts
        report["checks"]["missing_values"] = missing_val
        report["checks"]["negative_values"] = neg_count
        report["checks"]["physical_bounds_outliers"] = {
            "total": total_oob,
            "by_pollutant": oob_by_pollutant,
        }

        # Flag any unflagged negative or OOB rows in-place (never delete)
        if neg_count > 0 or total_oob > 0:
            print("[2/4] Flagging negative / out-of-bounds records in-place...", flush=True)
            if neg_count > 0:
                conn.execute(
                    "UPDATE air_quality_observations SET quality_flag = 'negative' "
                    "WHERE value_avg < 0 AND quality_flag IN ('valid', 'zero')"
                )
            for pol, cnt in oob_by_pollutant.items():
                lo, hi = PHYSICAL_BOUNDS[pol]
                conn.execute(
                    "UPDATE air_quality_observations SET quality_flag = 'suspected_outlier' "
                    "WHERE pollutant_code = ? AND value_avg IS NOT NULL AND (value_avg < ? OR value_avg > ?) "
                    "AND quality_flag = 'valid'",
                    (pol, lo, hi),
                )
            conn.commit()
        else:
            print("[2/4] No new negative or out-of-bounds records to flag.", flush=True)

        # 3. Unit distribution + quality_flag breakdown + cross-source check
        print("[3/4] Checking units, flags, and station/source consistency...", flush=True)
        unit_rows = conn.execute(
            "SELECT pollutant_code, COALESCE(unit, 'NULL') AS unit, COUNT(*) AS cnt "
            "FROM air_quality_observations GROUP BY pollutant_code, unit ORDER BY pollutant_code, cnt DESC"
        ).fetchall()
        report["checks"]["unit_distribution"] = [dict(r) for r in unit_rows]

        unmapped_stations = conn.execute(
            "SELECT COUNT(*) FROM station_master WHERE state_id IS NULL OR city_id IS NULL"
        ).fetchone()[0]
        report["checks"]["station_identity_mismatches"] = unmapped_stations

        multi_source_stations = conn.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT station_master_id
                FROM air_quality_observations
                GROUP BY station_master_id
                HAVING COUNT(DISTINCT data_source_id) > 1
            )
            """
        ).fetchone()[0]
        report["checks"]["cross_source_conflict_stations"] = multi_source_stations

        flag_rows = conn.execute(
            "SELECT quality_flag, COUNT(*) AS cnt FROM air_quality_observations GROUP BY quality_flag"
        ).fetchall()
        report["flag_breakdown"] = {r[0]: r[1] for r in flag_rows}

        # 4. Long gaps (>48h) on top 15 hourly PM2.5 stations (using pollutant_code index!)
        print("[4/4] Checking long gaps (>48h) on top hourly PM2.5 stations...", flush=True)
        top_stations = conn.execute(
            """
            SELECT aqo.station_master_id, sm.station_name, COUNT(*) AS cnt
            FROM air_quality_observations aqo
            JOIN station_master sm ON sm.id = aqo.station_master_id
            WHERE aqo.pollutant_code = 'pm2.5'
              AND sm.station_name NOT LIKE '%(Monthly Average)%'
            GROUP BY aqo.station_master_id
            ORDER BY cnt DESC
            LIMIT 15
            """
        ).fetchall()

        gap_summary = []
        for st_id, st_name, cnt in top_stations:
            ts_rows = conn.execute(
                "SELECT obs_timestamp FROM air_quality_observations "
                "WHERE station_master_id = ? AND pollutant_code = 'pm2.5' "
                "ORDER BY obs_timestamp",
                (st_id,),
            ).fetchall()
            long_gaps = 0
            max_gap_hours = 0.0
            prev_dt = None
            for (ts_str,) in ts_rows:
                try:
                    dt = datetime.fromisoformat(str(ts_str)[:19])
                except Exception:
                    continue
                if prev_dt is not None:
                    diff_h = (dt - prev_dt).total_seconds() / 3600.0
                    if diff_h > GAP_THRESHOLD_HOURS:
                        long_gaps += 1
                        if diff_h > max_gap_hours:
                            max_gap_hours = diff_h
                prev_dt = dt
            gap_summary.append({
                "station": st_name,
                "pm25_records": cnt,
                "gaps_over_48h": long_gaps,
                "max_gap_hours": round(max_gap_hours, 1),
            })
        report["checks"]["long_gaps_top15_pm25_stations"] = gap_summary

    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"Total observations:     {total:,}", flush=True)
    print(f"Missing timestamps:     {missing_ts:,}", flush=True)
    print(f"Missing values:         {missing_val:,}", flush=True)
    print(f"Negative values:        {neg_count:,}", flush=True)
    print(f"Physical OOB:           {total_oob:,} {oob_by_pollutant}", flush=True)
    print(f"Cross-source conflicts: {multi_source_stations:,} stations", flush=True)
    print(f"Unmapped stations:      {unmapped_stations:,}", flush=True)
    print(f"Flag breakdown:         {report['flag_breakdown']}", flush=True)
    print(f"Top station gaps:       {len(gap_summary)} stations checked", flush=True)
    print(f"Saved report to:        {REPORT_PATH}", flush=True)


if __name__ == "__main__":
    run_quality_validation()
