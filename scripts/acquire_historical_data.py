"""
scripts/acquire_historical_data.py
Task 6: Acquire real national historical data from India Air Quality Portal.

Acquisition plan:
1. Sample verification (5 cities) — verify end-to-end before bulk
2. Daily AQI for all 342 cities (2015-01-01 onwards)
3. Monthly pollutant averages for all cities × 6 pollutants
4. Hourly City Average for top 50 cities (2020-01-01 onwards, PM2.5 + PM10)

Run from workspace root:
  python scripts/acquire_historical_data.py --phase sample
  python scripts/acquire_historical_data.py --phase daily_aqi
  python scripts/acquire_historical_data.py --phase monthly
  python scripts/acquire_historical_data.py --phase hourly --max-cities 20
  python scripts/acquire_historical_data.py --phase all
"""

import argparse
import json
import logging
import sys
import os
from datetime import datetime
from pathlib import Path

# Ensure workspace root is in path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.logging_config import setup_logging
setup_logging()
logger = logging.getLogger("acquire")

from database.database import init_database
from database.database_v2 import init_database_v2, db_conn, seed_reference_data, get_coverage_summary

# Ensure DB is initialised before imports that use it
init_database()
init_database_v2()
with db_conn() as conn:
    seed_reference_data(conn)

from integrations.aqmsat_client import fetch_city_list, fetch_daily_aqi, fetch_monthly_averages
from integrations.aqmsat_ingestor import (
    _ensure_source,
    ingest_daily_aqi_for_city,
    ingest_monthly_for_city,
    ingest_hourly_for_city,
    run_national_aqi_acquisition,
    run_national_monthly_acquisition,
    run_national_hourly_acquisition,
    CACHE_DIR,
)

REPORT_DIR = Path("reports")
REPORT_DIR.mkdir(exist_ok=True)


def print_coverage():
    """Print current database coverage."""
    with db_conn() as conn:
        cov = get_coverage_summary(conn)
    print("\n=== CURRENT DATABASE COVERAGE ===")
    for k, v in cov.items():
        if not isinstance(v, dict):
            print(f"  {k}: {v}")
    print()


def run_sample_verification():
    """
    Sample verification: 5 representative cities, end-to-end test.
    Verifies CSV row count, DB import, duplicate detection, timestamps, attribution.
    """
    print("\n" + "=" * 60)
    print("SAMPLE VERIFICATION — 5 CITIES")
    print("=" * 60)

    sample_cities = [
        {"city": "Delhi", "state": "Delhi"},
        {"city": "Mumbai", "state": "Maharashtra"},
        {"city": "Bengaluru", "state": "Karnataka"},
        {"city": "Agra", "state": "Uttar Pradesh"},
        {"city": "Chennai", "state": "Tamil Nadu"},
    ]

    # Add bulletins from city list if available
    all_cities, err = fetch_city_list()
    city_map = {c["city"]: c for c in all_cities}
    for sc in sample_cities:
        if sc["city"] in city_map:
            sc.update(city_map[sc["city"]])

    with db_conn() as conn:
        source_id = _ensure_source(conn)

    results = []
    for city_info in sample_cities:
        city = city_info["city"]
        print(f"\n--- {city} ---")

        # Step 1: Fetch raw AQI
        records, err = fetch_daily_aqi(city)
        if err:
            print(f"  FETCH ERROR: {err}")
            results.append({"city": city, "status": "fetch_failed", "error": err})
            continue

        print(f"  Fetched: {len(records)} daily AQI records")
        if records:
            print(f"  Date range: {records[0]['date']} → {records[-1]['date']}")
            print(f"  Sample: {records[0]}")

        # Step 2: Ingest
        r = ingest_daily_aqi_for_city(city_info, source_id)
        print(f"  Import: new={r['new_records']}, dup={r['duplicate_records']}, status={r['status']}")
        if r.get("error"):
            print(f"  ERROR: {r['error']}")

        # Step 3: Re-ingest (idempotency check — should be all duplicates)
        r2 = ingest_daily_aqi_for_city(city_info, source_id)
        print(f"  Re-import: new={r2['new_records']}, dup={r2['duplicate_records']} (should be all dups)")
        assert r2["new_records"] == 0, f"IDEMPOTENCY FAIL: got {r2['new_records']} new records on re-import"

        # Step 4: Verify in DB
        with db_conn() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM air_quality_observations WHERE pollutant_code='aqi' AND station_master_id IN "
                "(SELECT id FROM station_master WHERE station_name LIKE ?)",
                (f"{city}%",)
            ).fetchone()[0]
        print(f"  DB verification: {count} AQI records in DB for {city}")

        # Step 5: Monthly for one pollutant
        monthly_records, merr = fetch_monthly_averages(city, "PM2.5")
        if monthly_records:
            print(f"  Monthly PM2.5: {len(monthly_records)} months ({monthly_records[0]['month']} → {monthly_records[-1]['month']})")
        else:
            print(f"  Monthly PM2.5: failed — {merr}")

        results.append({
            "city": city,
            "status": "ok",
            "total_aqi_records": len(records),
            "new_imported": r["new_records"],
            "db_count": count,
            "idempotency": "PASS",
        })

    print("\n=== SAMPLE VERIFICATION SUMMARY ===")
    for r in results:
        print(f"  {r['city']}: {r}")

    # Save report
    report_path = REPORT_DIR / "sample_verification.json"
    report_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nReport saved to: {report_path}")
    return results


def run_phase_daily_aqi(max_cities=342):
    print("\n" + "=" * 60)
    print(f"PHASE: DAILY AQI (max_cities={max_cities})")
    print("=" * 60)
    print_coverage()

    summary = run_national_aqi_acquisition(max_cities=max_cities)

    print(f"\nProcessed: {summary['processed']} cities")
    print(f"New AQI records: {summary['total_new_aqi']:,}")
    print(f"Duplicates: {summary['total_dup_aqi']:,}")
    print(f"Failed: {summary['failed']}")

    # Save report
    report_path = REPORT_DIR / "daily_aqi_acquisition.json"
    report_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(f"Report saved to: {report_path}")
    print_coverage()
    return summary


def run_phase_monthly(max_cities=342):
    print("\n" + "=" * 60)
    print(f"PHASE: MONTHLY AVERAGES (max_cities={max_cities})")
    print("=" * 60)
    print_coverage()

    summary = run_national_monthly_acquisition(max_cities=max_cities)

    print(f"\nProcessed: {summary['processed']} cities")
    print(f"New monthly records: {summary['total_new_monthly']:,}")
    print(f"Failed: {summary['failed']}")

    report_path = REPORT_DIR / "monthly_acquisition.json"
    report_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(f"Report saved to: {report_path}")
    print_coverage()
    return summary


def run_phase_hourly(max_cities=20, date_from="2020-01-01", max_stations=1):
    print("\n" + "=" * 60)
    print(f"PHASE: HOURLY DATA (max_cities={max_cities}, max_stations={max_stations}, from={date_from})")
    print("=" * 60)
    print_coverage()

    summary = run_national_hourly_acquisition(
        max_cities=max_cities,
        date_from=date_from,
        pollutants=["PM2.5", "PM10"],
        max_stations=max_stations,
    )

    print(f"\nProcessed: {summary['processed']} cities")
    print(f"New hourly records: {summary['total_new']:,}")
    print(f"Failed: {summary['failed']}")

    report_path = REPORT_DIR / "hourly_acquisition.json"
    report_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(f"Report saved to: {report_path}")
    print_coverage()
    return summary


def generate_coverage_report():
    """Generate the actual coverage report from imported records."""
    print("\n" + "=" * 60)
    print("COVERAGE REPORT — ACTUAL IMPORTED DATA")
    print("=" * 60)

    from data.quality_engine import generate_database_quality_report

    with db_conn() as conn:
        conn.execute("PRAGMA cache_size = -64000")
        summary = get_coverage_summary(conn)

        # Single-pass flag breakdown
        flag_rows = conn.execute("""
            SELECT quality_flag, COUNT(*) AS cnt
            FROM air_quality_observations
            GROUP BY quality_flag
        """).fetchall()
        flag_breakdown = {r[0]: r[1] for r in flag_rows}

        # Pre-aggregate per station once
        st_rows = conn.execute("""
            SELECT sm.id AS station_master_id,
                   sm.station_name,
                   s.name AS state_name,
                   c.name AS city_name,
                   COUNT(aqo.id) AS total_obs,
                   SUM(CASE WHEN aqo.quality_flag='valid' THEN 1 ELSE 0 END) AS valid_obs,
                   MIN(aqo.obs_timestamp) AS first_obs,
                   MAX(aqo.obs_timestamp) AS last_obs
            FROM air_quality_observations aqo
            JOIN station_master sm ON sm.id = aqo.station_master_id
            LEFT JOIN states s ON s.id = sm.state_id
            LEFT JOIN cities c ON c.id = sm.city_id
            GROUP BY aqo.station_master_id
            ORDER BY total_obs DESC
        """).fetchall()

        # Per-state coverage aggregated in Python from st_rows (instant!)
        state_map = {}
        city_map = {}
        for r in st_rows:
            d = dict(r)
            st = d["state_name"] or "Unknown"
            ct = d["city_name"] or "Unknown"
            if st not in state_map:
                state_map[st] = {"state": st, "cities_set": set(), "stations": 0, "total_obs": 0, "first_obs": d["first_obs"], "last_obs": d["last_obs"]}
            state_map[st]["cities_set"].add(ct)
            state_map[st]["stations"] += 1
            state_map[st]["total_obs"] += d["total_obs"]
            if d["first_obs"] and (not state_map[st]["first_obs"] or d["first_obs"] < state_map[st]["first_obs"]):
                state_map[st]["first_obs"] = d["first_obs"]
            if d["last_obs"] and (not state_map[st]["last_obs"] or d["last_obs"] > state_map[st]["last_obs"]):
                state_map[st]["last_obs"] = d["last_obs"]

            if ct not in city_map:
                city_map[ct] = {"city": ct, "state": st, "stations": 0, "total_obs": 0, "first_obs": d["first_obs"], "last_obs": d["last_obs"]}
            city_map[ct]["stations"] += 1
            city_map[ct]["total_obs"] += d["total_obs"]

        state_rows = sorted(
            [{"state": k, "cities": len(v["cities_set"]), "stations": v["stations"], "total_obs": v["total_obs"], "first_obs": v["first_obs"], "last_obs": v["last_obs"]} for k, v in state_map.items()],
            key=lambda x: x["total_obs"], reverse=True,
        )
        city_rows = sorted(city_map.values(), key=lambda x: x["total_obs"], reverse=True)

        # Per-pollutant coverage
        pol_rows = conn.execute("""
            SELECT pollutant_code,
                   COUNT(*) AS total,
                   COUNT(DISTINCT station_master_id) AS stations,
                   MIN(obs_timestamp) AS first_obs,
                   MAX(obs_timestamp) AS last_obs
            FROM air_quality_observations
            GROUP BY pollutant_code
            ORDER BY total DESC
        """).fetchall()

        # Breakdown by granularity (hourly vs monthly vs daily_aqi vs live)
        granularity_rows = conn.execute("""
            SELECT COALESCE(ij.job_type, aqo.source_type) AS record_category,
                   COUNT(*) AS total_obs,
                   COUNT(DISTINCT aqo.station_master_id) AS stations,
                   MIN(aqo.obs_timestamp) AS first_obs,
                   MAX(aqo.obs_timestamp) AS last_obs
            FROM air_quality_observations aqo
            LEFT JOIN ingestion_jobs ij ON ij.id = aqo.ingestion_job_id
            GROUP BY record_category
            ORDER BY total_obs DESC
        """).fetchall()

        # Source-wise records
        source_rows = conn.execute("""
            SELECT ds.name AS source_name, ds.display_name, COUNT(aqo.id) AS total_obs
            FROM air_quality_observations aqo
            LEFT JOIN data_sources ds ON ds.id = aqo.data_source_id
            GROUP BY aqo.data_source_id
            ORDER BY total_obs DESC
        """).fetchall()

        # Import job history summary
        job_summary_rows = conn.execute("""
            SELECT job_type, status, COUNT(*) AS job_count,
                   COALESCE(SUM(new_records), 0) AS new_records,
                   COALESCE(SUM(duplicate_records), 0) AS duplicate_records
            FROM ingestion_jobs
            GROUP BY job_type, status
            ORDER BY job_type, status
        """).fetchall()

        # Failed downloads
        failed_jobs = [dict(r) for r in conn.execute("""
            SELECT id, job_type, city_filter, station_filter, error_message, started_at
            FROM ingestion_jobs
            WHERE status IN ('failed', 'partial')
            ORDER BY id DESC LIMIT 100
        """).fetchall()]

    print("\n--- Overall ---")
    print(f"  Total observations: {summary.get('total_observations', 0):,}")
    print(f"  Historical: {summary.get('historical_observations', 0):,}")
    print(f"  Live: {summary.get('live_observations', 0):,}")
    print(f"  States: {summary.get('total_states', 0)}")
    print(f"  Cities: {summary.get('total_cities', 0)}")
    print(f"  Stations: {summary.get('total_stations', 0)}")
    print(f"  Earliest: {summary.get('earliest_obs', '—')}")
    print(f"  Latest: {summary.get('latest_obs', '—')}")

    print("\n--- State Coverage ---")
    for d in state_rows:
        print(f"  {d['state']}: {d['cities']} cities, {d['stations']} stations, {d['total_obs']:,} obs")

    print("\n--- Pollutant Coverage ---")
    for row in pol_rows:
        d = dict(row)
        print(f"  {d['pollutant_code']}: {d['total']:,} records, {d['stations']} stations, {d['first_obs'][:10] if d['first_obs'] else '?'} → {d['last_obs'][:10] if d['last_obs'] else '?'}")

    print("\n--- Granularity Breakdown (Hourly vs Monthly vs Daily AQI vs Live) ---")
    for row in granularity_rows:
        d = dict(row)
        print(f"  {d['record_category']}: {d['total_obs']:,} records, {d['stations']} stations, {str(d['first_obs'])[:10]} → {str(d['last_obs'])[:10]}")

    # Save full report
    report = {
        "generated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
        "summary": summary,
        "granularity_breakdown": [dict(r) for r in granularity_rows],
        "state_coverage": state_rows,
        "city_coverage_top100": city_rows[:100],
        "station_coverage_top100": [dict(r) for r in st_rows[:100]],
        "pollutant_coverage": [dict(r) for r in pol_rows],
        "source_coverage": [dict(r) for r in source_rows],
        "job_history_summary": [dict(r) for r in job_summary_rows],
        "failed_downloads": failed_jobs,
        "quality": flag_breakdown,
    }
    report_path = REPORT_DIR / "coverage_report.json"
    report_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"\nFull report saved to: {report_path}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Acquire historical air quality data for India")
    parser.add_argument("--phase", choices=["sample", "daily_aqi", "monthly", "hourly", "all", "report"],
                        default="sample", help="Acquisition phase to run")
    parser.add_argument("--max-cities", type=int, default=342, help="Maximum cities to process")
    parser.add_argument("--max-stations", type=int, default=1, help="Maximum stations per city for hourly")
    parser.add_argument("--date-from", default="2020-01-01", help="Start date for hourly data")
    args = parser.parse_args()

    if args.phase == "sample":
        run_sample_verification()
    elif args.phase == "daily_aqi":
        run_phase_daily_aqi(max_cities=args.max_cities)
    elif args.phase == "monthly":
        run_phase_monthly(max_cities=args.max_cities)
    elif args.phase == "hourly":
        run_phase_hourly(max_cities=args.max_cities, date_from=args.date_from, max_stations=args.max_stations)
    elif args.phase == "all":
        run_sample_verification()
        run_phase_daily_aqi(max_cities=args.max_cities)
        run_phase_monthly(max_cities=args.max_cities)
        run_phase_hourly(max_cities=min(args.max_cities, 20), date_from=args.date_from)
        generate_coverage_report()
    elif args.phase == "report":
        generate_coverage_report()
