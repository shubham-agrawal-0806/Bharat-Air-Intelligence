"""
integrations/aqmsat_ingestor.py
Acquisition and ingestion pipeline for India Air Quality Portal data.

Fetches and stores:
1. Daily AQI for all 342 cities (from 2015-05-01 where available)
2. Monthly pollutant averages for all cities × pollutants
3. Hourly station readings (chunked by year, City Average first)

Data is stored in:
- air_quality_observations (hourly / monthly as obs_timestamp)
- daily_aqi table

Attribution:
  Central Pollution Control Board (CPCB), National AQI bulletin and CAAQMS data;
  analysis by EnviroCatalysts, India Air Quality Portal.
  Source: https://airquality.aqmsat.com
"""

import json
import logging
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from database.database_v2 import (
    db_conn,
    get_data_source_id,
    get_or_create_station_master,
    get_or_create_state,
    get_or_create_city,
    insert_observation_v2,
    create_ingestion_job,
    finish_ingestion_job,
    update_station_obs_dates,
)
from integrations.aqmsat_client import (
    fetch_city_list,
    fetch_daily_aqi,
    fetch_monthly_averages,
    fetch_hourly_stations,
    fetch_hourly_raw_chunked,
    SUPPORTED_POLLUTANTS,
    ATTRIBUTION,
    SOURCE_NAME,
)
from data.normalization import normalize_pollutant_id, normalize_state_name, normalize_city_name
from utils.date_utils import utcnow_naive, format_dt

logger = logging.getLogger("aqmsat_ingestor")

# Cache path for the city list
CACHE_DIR = Path("data/download_cache/aqmsat")
CACHE_DIR.mkdir(parents=True, exist_ok=True)


# ─── Database helpers ─────────────────────────────────────────────────────────

def _ensure_source(conn) -> int:
    """Ensure AQMSAT_INDIA_AQ_PORTAL data source exists and return its id."""
    sid = get_data_source_id(conn, SOURCE_NAME)
    if sid:
        return sid
    # Insert if missing
    now = format_dt(utcnow_naive())
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO data_sources
          (name, display_name, source_url, licence, attribution, description,
           frequency, format, access_method, is_active, notes, created_at, updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            SOURCE_NAME,
            "India Air Quality Portal (airquality.aqmsat.com)",
            "https://airquality.aqmsat.com",
            "CPCB data via NDSAP; portal analysis by EnviroCatalysts",
            ATTRIBUTION,
            "Daily AQI, monthly pollutant averages, hourly station readings for 342 Indian cities (2015–present). Source: CPCB CAAQMS via EnviroCatalysts.",
            "hourly",
            "json",
            "public_api",
            1,
            "Public API, no credentials required. Rate-limited with polite delays.",
            now, now,
        ),
    )
    conn.commit()
    return get_data_source_id(conn, SOURCE_NAME) or 1


# ─── Daily AQI ingestion ──────────────────────────────────────────────────────

def ingest_daily_aqi_for_city(
    city_info: Dict[str, Any],
    source_id: int,
) -> Dict[str, Any]:
    """
    Fetch and store daily AQI for one city.
    Returns summary dict.
    """
    city = city_info.get("city", "")
    state_raw = city_info.get("state", "Unknown")
    state = normalize_state_name(state_raw)
    city_norm = normalize_city_name(city)

    result = {
        "city": city,
        "state": state,
        "type": "daily_aqi",
        "status": "not_started",
        "total_rows": 0,
        "new_records": 0,
        "duplicate_records": 0,
        "error": "",
    }

    records, err = fetch_daily_aqi(city)
    if err:
        result["status"] = "failed"
        result["error"] = err
        logger.warning("Daily AQI fetch failed for %s: %s", city, err)
        return result

    if not records:
        result["status"] = "empty"
        return result

    result["total_rows"] = len(records)
    new_count = dup_count = 0

    with db_conn() as conn:
        job_id = create_ingestion_job(
            conn, source_id=source_id, job_type="daily_aqi",
            city_filter=city,
            date_from=records[0]["date"] if records else None,
            date_to=records[-1]["date"] if records else None,
        )

        station_master_id = get_or_create_station_master(
            conn,
            station_name=f"{city} (City Average)",
            state_name=state,
            city_name=city_norm,
            station_code=f"AQMSAT_{city.upper().replace(' ', '_')}_AVG",
            source_name=SOURCE_NAME,
        )

        for rec in records:
            # Store daily AQI as observation with obs_timestamp = YYYY-MM-DD 00:00:00
            obs_ts = rec["date"] + " 00:00:00"
            inserted, is_dup = insert_observation_v2(
                conn,
                station_master_id=station_master_id,
                data_source_id=source_id,
                pollutant_code="aqi",
                obs_timestamp=obs_ts,
                value_avg=float(rec["aqi"]) if rec.get("aqi") is not None else None,
                unit="AQI",
                timezone="Asia/Kolkata",
                source_type="historical",
                ingestion_job_id=job_id,
                pollutant_raw="AQI_CPCB",
                quality_flag="valid",
            )
            if inserted:
                new_count += 1
            elif is_dup:
                dup_count += 1

            # Also store in daily_aqi table
            try:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO daily_aqi
                      (station_master_id, obs_date, aqi_value, aqi_category,
                       dominant_pollutant, aqi_source, data_source_id)
                    VALUES (?,?,?,?,?,?,?)
                    """,
                    (
                        station_master_id, rec["date"],
                        float(rec["aqi"]) if rec.get("aqi") is not None else None,
                        rec.get("category"),
                        rec.get("dominant_pollutant"),
                        "cpcb_official",
                        source_id,
                    ),
                )
            except Exception:
                pass

        update_station_obs_dates(conn, station_master_id)
        finish_ingestion_job(
            conn, job_id, "success",
            len(records), new_count, dup_count, 0,
        )

    result["new_records"] = new_count
    result["duplicate_records"] = dup_count
    result["status"] = "success"
    return result


# ─── Monthly pollutant ingestion ──────────────────────────────────────────────

def _completed_cities(conn, source_id: int, job_type: str) -> set:
    """Return set of city_filter names that already completed successfully."""
    rows = conn.execute(
        """
        SELECT DISTINCT city_filter FROM ingestion_jobs
        WHERE source_id = ? AND job_type = ? AND status = 'success' AND city_filter IS NOT NULL
        """,
        (source_id, job_type),
    ).fetchall()
    return {r[0] for r in rows}


def ingest_monthly_for_city(
    city_info: Dict[str, Any],
    source_id: int,
) -> Dict[str, Any]:
    """
    Fetch and store monthly pollutant averages for one city × all pollutants.
    """
    city = city_info.get("city", "")
    state_raw = city_info.get("state", "Unknown")
    state = normalize_state_name(state_raw)
    city_norm = normalize_city_name(city)
    supported = city_info.get("pollutants", SUPPORTED_POLLUTANTS)

    result = {
        "city": city,
        "state": state,
        "type": "monthly",
        "status": "not_started",
        "total_rows": 0,
        "new_records": 0,
        "duplicate_records": 0,
        "error": "",
    }

    total_new = total_dup = total_rows = 0

    with db_conn() as conn:
        station_master_id = get_or_create_station_master(
            conn,
            station_name=f"{city} (Monthly Average)",
            state_name=state,
            city_name=city_norm,
            station_code=f"AQMSAT_{city.upper().replace(' ', '_')}_MONTHLY",
            source_name=SOURCE_NAME,
        )

        for pol in supported:
            if pol not in SUPPORTED_POLLUTANTS:
                continue
            records, err = fetch_monthly_averages(city, pol)
            if err:
                logger.debug("Monthly %s %s: %s", city, pol, err)
                continue
            if not records:
                continue

            pol_norm = normalize_pollutant_id(pol) or pol.lower()
            job_id = create_ingestion_job(
                conn, source_id=source_id, job_type="monthly_avg",
                city_filter=city,
                date_from=records[0]["month"] + "-01" if records else None,
                date_to=records[-1]["month"] + "-01" if records else None,
            )

            new_count = dup_count = 0
            for rec in records:
                # Use first day of month as obs_timestamp
                obs_ts = rec["month"] + "-01 00:00:00"
                inserted, is_dup = insert_observation_v2(
                    conn,
                    station_master_id=station_master_id,
                    data_source_id=source_id,
                    pollutant_code=pol_norm,
                    obs_timestamp=obs_ts,
                    value_avg=float(rec["value"]),
                    unit=rec.get("unit", "µg/m³"),
                    timezone="Asia/Kolkata",
                    source_type="monthly_avg",
                    ingestion_job_id=job_id,
                    pollutant_raw=pol,
                    quality_flag="valid",
                )
                if inserted:
                    new_count += 1
                elif is_dup:
                    dup_count += 1
                total_rows += 1

            finish_ingestion_job(
                conn, job_id, "success",
                len(records), new_count, dup_count, 0,
            )
            total_new += new_count
            total_dup += dup_count
            time.sleep(0.3)

        update_station_obs_dates(conn, station_master_id)

    result["total_rows"] = total_rows
    result["new_records"] = total_new
    result["duplicate_records"] = total_dup
    result["status"] = "success"
    return result


# ─── Hourly station data ingestion ───────────────────────────────────────────

def ingest_hourly_for_city(
    city_info: Dict[str, Any],
    source_id: int,
    date_from: str = "2015-01-01",
    date_to: Optional[str] = None,
    max_stations: int = 1,  # default: City Average only
    pollutants: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Fetch and store hourly observations for one city.
    By default fetches City Average only (max_stations=1).
    """
    if date_to is None:
        date_to = str(date.today())

    city = city_info.get("city", "")
    state_raw = city_info.get("state", "Unknown")
    state = normalize_state_name(state_raw)
    city_norm = normalize_city_name(city)
    hourly_state = city_info.get("hourly", {}).get("state", state_raw)
    hourly_city = city_info.get("hourly", {}).get("city", city)
    pols = pollutants or ["PM2.5", "PM10"]

    result = {
        "city": city,
        "state": state,
        "type": "hourly",
        "status": "not_started",
        "total_rows": 0,
        "new_records": 0,
        "duplicate_records": 0,
        "error": "",
    }

    # Determine stations to fetch
    if max_stations <= 1:
        stations = ["City Average"]
    else:
        station_list, err = fetch_hourly_stations(hourly_state, hourly_city)
        if err or not station_list:
            stations = ["City Average"]
        else:
            stations = ["City Average"] + station_list[:max_stations - 1]

    total_new = total_dup = total_rows = 0

    with db_conn() as conn:
        for station in stations:
            station_code = f"AQMSAT_{city.upper().replace(' ', '_')}_{station.replace(' ', '_').replace(',', '')[:20]}"
            station_master_id = get_or_create_station_master(
                conn,
                station_name=station if station != "City Average" else f"{city} (City Average)",
                state_name=state,
                city_name=city_norm,
                station_code=station_code,
                source_name=SOURCE_NAME,
            )

            for pol in pols:
                pol_norm = normalize_pollutant_id(pol) or pol.lower()
                job_id = create_ingestion_job(
                    conn, source_id=source_id, job_type="hourly",
                    city_filter=city,
                    station_filter=station,
                    date_from=date_from,
                    date_to=date_to,
                )

                new_count = dup_count = chunk_errors = 0
                for chunk_records, chunk_from, chunk_to, chunk_err in fetch_hourly_raw_chunked(
                    state=hourly_state,
                    city=hourly_city,
                    pollutant=pol,
                    station=station,
                    date_from=date_from,
                    date_to=date_to,
                    chunk_days=365,
                ):
                    if chunk_err:
                        chunk_errors += 1
                        logger.warning(
                            "Hourly chunk error %s %s %s %s→%s: %s",
                            city, station, pol, chunk_from, chunk_to, chunk_err,
                        )
                        continue

                    for rec in chunk_records:
                        dt_raw = str(rec["datetime"])
                        obs_ts_ist = dt_raw[:19].replace("T", " ")
                        obs_ts_utc = None
                        try:
                            dt_parsed = datetime.fromisoformat(dt_raw.replace("Z", "+00:00"))
                            obs_ts_utc = dt_parsed.strftime("%Y-%m-%d %H:%M:%S")
                            obs_ts_ist = (dt_parsed + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
                        except ValueError:
                            pass
                        inserted, is_dup = insert_observation_v2(
                            conn,
                            station_master_id=station_master_id,
                            data_source_id=source_id,
                            pollutant_code=pol_norm,
                            obs_timestamp=obs_ts_ist,
                            obs_timestamp_utc=obs_ts_utc,
                            value_avg=float(rec["value"]),
                            unit=rec.get("unit", "µg/m³"),
                            timezone="Asia/Kolkata",
                            source_type="historical",
                            ingestion_job_id=job_id,
                            pollutant_raw=pol,
                            quality_flag="valid",
                        )
                        if inserted:
                            new_count += 1
                        elif is_dup:
                            dup_count += 1
                        total_rows += 1

                job_status = "success"
                if chunk_errors > 0 and (new_count + dup_count) == 0:
                    job_status = "failed"
                elif chunk_errors > 0:
                    job_status = "partial"
                finish_ingestion_job(
                    conn, job_id, job_status,
                    new_count + dup_count, new_count, dup_count, 0,
                    error_message=f"{chunk_errors} chunk(s) failed" if chunk_errors else None,
                )
                total_new += new_count
                total_dup += dup_count

        update_station_obs_dates(conn, station_master_id)

    result["total_rows"] = total_rows
    result["new_records"] = total_new
    result["duplicate_records"] = total_dup
    result["status"] = "success"
    return result


# ─── Full national acquisition ────────────────────────────────────────────────

def run_national_aqi_acquisition(
    max_cities: int = 342,
    date_from: str = "2015-01-01",
    resume: bool = True,
) -> Dict[str, Any]:
    """
    Acquire daily AQI for all available Indian cities.
    This is the fastest acquisition path — daily AQI only.
    Returns summary with per-city results.
    """
    logger.info("Starting national daily AQI acquisition (max_cities=%d)", max_cities)

    # Fetch city list
    cities, err = fetch_city_list()
    if err or not cities:
        return {"status": "failed", "error": err or "No cities returned"}

    # Cache city list
    cache_path = CACHE_DIR / "cities.json"
    cache_path.write_text(json.dumps(cities, indent=2), encoding="utf-8")
    logger.info("City list: %d cities, cached to %s", len(cities), cache_path)

    # Sort by bulletin.from to prioritize older data
    cities_sorted = sorted(
        cities,
        key=lambda c: c.get("bulletin", {}).get("from", "9999"),
    )

    summary: Dict[str, Any] = {
        "started_at": format_dt(utcnow_naive()),
        "total_cities": len(cities),
        "processed": 0,
        "total_new_aqi": 0,
        "total_dup_aqi": 0,
        "failed": 0,
        "results": [],
    }

    with db_conn() as conn:
        source_id = _ensure_source(conn)
        done_cities = _completed_cities(conn, source_id, "daily_aqi") if resume else set()

    for city_info in cities_sorted[:max_cities]:
        city_name = city_info.get("city", "?")
        if resume and city_name in done_cities:
            summary["processed"] += 1
            summary["results"].append({"city": city_name, "status": "skipped_resumed", "new": 0, "dup": 0})
            continue
        try:
            r = ingest_daily_aqi_for_city(city_info, source_id)
            summary["processed"] += 1
            summary["total_new_aqi"] += r.get("new_records", 0)
            summary["total_dup_aqi"] += r.get("duplicate_records", 0)
            if r["status"] == "failed":
                summary["failed"] += 1
            summary["results"].append({
                "city": city_name,
                "state": r.get("state"),
                "status": r["status"],
                "new": r.get("new_records", 0),
                "dup": r.get("duplicate_records", 0),
                "error": r.get("error", ""),
            })
            logger.info(
                "Daily AQI: %s/%s — %s: new=%d dup=%d",
                summary["processed"], min(max_cities, len(cities)),
                city_name, r.get("new_records", 0), r.get("duplicate_records", 0),
            )
        except Exception as exc:
            logger.exception("Error ingesting daily AQI for %s", city_name)
            summary["failed"] += 1
            summary["results"].append({"city": city_name, "status": "error", "error": str(exc)})

        time.sleep(0.4)  # polite rate limit

    summary["finished_at"] = format_dt(utcnow_naive())
    logger.info(
        "Daily AQI acquisition complete: processed=%d, new=%d, dup=%d, failed=%d",
        summary["processed"], summary["total_new_aqi"],
        summary["total_dup_aqi"], summary["failed"],
    )
    return summary


def run_national_monthly_acquisition(
    max_cities: int = 342,
    resume: bool = True,
) -> Dict[str, Any]:
    """
    Acquire monthly pollutant averages for all available Indian cities.
    Returns summary.
    """
    logger.info("Starting national monthly pollutant acquisition (max_cities=%d)", max_cities)

    # Load cached city list if available
    cache_path = CACHE_DIR / "cities.json"
    if cache_path.exists():
        try:
            cities = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            cities, err = fetch_city_list()
    else:
        cities, err = fetch_city_list()
        if err or not cities:
            return {"status": "failed", "error": err or "No cities returned"}

    summary: Dict[str, Any] = {
        "started_at": format_dt(utcnow_naive()),
        "total_cities": len(cities),
        "processed": 0,
        "total_new_monthly": 0,
        "failed": 0,
        "results": [],
    }

    with db_conn() as conn:
        source_id = _ensure_source(conn)
        done_cities = _completed_cities(conn, source_id, "monthly_avg") if resume else set()

    for city_info in cities[:max_cities]:
        city_name = city_info.get("city", "?")
        # Only process cities that have pollutant data
        if not city_info.get("pollutants"):
            continue
        if resume and city_name in done_cities:
            summary["processed"] += 1
            summary["results"].append({"city": city_name, "status": "skipped_resumed", "new": 0})
            continue
        try:
            r = ingest_monthly_for_city(city_info, source_id)
            summary["processed"] += 1
            summary["total_new_monthly"] += r.get("new_records", 0)
            if r["status"] == "failed":
                summary["failed"] += 1
            summary["results"].append({
                "city": city_name, "status": r["status"],
                "new": r.get("new_records", 0), "error": r.get("error", ""),
            })
        except Exception as exc:
            logger.exception("Error ingesting monthly for %s", city_name)
            summary["failed"] += 1

        time.sleep(0.5)

    summary["finished_at"] = format_dt(utcnow_naive())
    return summary


def run_national_hourly_acquisition(
    max_cities: int = 50,
    date_from: str = "2020-01-01",
    date_to: Optional[str] = None,
    pollutants: Optional[List[str]] = None,
    max_stations: int = 1,
    resume: bool = True,
) -> Dict[str, Any]:
    """
    Acquire hourly City Average data for top cities.
    Limited by default (hourly data is large).
    """
    if pollutants is None:
        pollutants = ["PM2.5", "PM10"]

    cache_path = CACHE_DIR / "cities.json"
    if cache_path.exists():
        try:
            cities = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            cities, _ = fetch_city_list()
    else:
        cities, err = fetch_city_list()
        if err or not cities:
            return {"status": "failed", "error": err or "No cities"}

    # Only cities with hourly data available
    hourly_cities = [c for c in cities if c.get("hourly")]

    summary: Dict[str, Any] = {
        "started_at": format_dt(utcnow_naive()),
        "total_hourly_cities": len(hourly_cities),
        "max_cities": max_cities,
        "processed": 0,
        "total_new": 0,
        "failed": 0,
        "results": [],
    }

    with db_conn() as conn:
        source_id = _ensure_source(conn)
        done_cities = _completed_cities(conn, source_id, "hourly") if resume else set()

    for city_info in hourly_cities[:max_cities]:
        city_name = city_info.get("city", "?")
        if resume and city_name in done_cities:
            summary["processed"] += 1
            summary["results"].append({"city": city_name, "status": "skipped_resumed", "new": 0})
            continue
        try:
            r = ingest_hourly_for_city(
                city_info, source_id,
                date_from=date_from,
                date_to=date_to,
                max_stations=max_stations,
                pollutants=pollutants,
            )
            summary["processed"] += 1
            summary["total_new"] += r.get("new_records", 0)
            if r["status"] == "failed":
                summary["failed"] += 1
            summary["results"].append({
                "city": city_name, "status": r["status"],
                "new": r.get("new_records", 0), "error": r.get("error", ""),
            })
            logger.info(
                "Hourly: %s/%s — %s: new=%d",
                summary["processed"], max_cities, city_name, r.get("new_records", 0),
            )
        except Exception as exc:
            logger.exception("Error ingesting hourly for %s", city_name)
            summary["failed"] += 1

    summary["finished_at"] = format_dt(utcnow_naive())
    return summary
