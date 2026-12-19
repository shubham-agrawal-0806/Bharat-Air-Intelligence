"""
integrations/openaq_ingestor.py
Resumable historical air-quality ingestion pipeline for OpenAQ API v3.

Features:
- Discovers and persists all Indian OpenAQ v3 locations & sensors
- Parses Indian city/state metadata while preserving original OpenAQ identifiers
- Checkpointed, date-chunked hourly ingestion from 2015-01-01 onwards
- Strict unit & timezone normalization (Asia/Kolkata + UTC)
- Full source provenance (openaq_location_id, openaq_sensor_id, original value & unit)
- Batch inserts with exact duplicate tracking
"""

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from database.database_v2 import (
    db_conn,
    get_data_source_id,
    get_or_create_state,
    get_or_create_city,
    get_or_create_station_master,
    create_ingestion_job,
    finish_ingestion_job,
    update_station_obs_dates,
)
from integrations.openaq_client import OpenAQClient
from data.normalization import (
    normalize_pollutant_id,
    normalize_state_name,
    normalize_city_name,
    normalize_value,
)
from utils.date_utils import utcnow_naive, format_dt

logger = logging.getLogger("ingestor.openaq")

SOURCE_NAME = "OPENAQ_API_V3"
IST_OFFSET = timedelta(hours=5, minutes=30)

# Deterministic city -> state mapping for major Indian cities appearing in OpenAQ names
CITY_TO_STATE: Dict[str, str] = {
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "mumbai": "Maharashtra",
    "navi mumbai": "Maharashtra",
    "pune": "Maharashtra",
    "nagpur": "Maharashtra",
    "nashik": "Maharashtra",
    "thane": "Maharashtra",
    "aurangabad": "Maharashtra",
    "solapur": "Maharashtra",
    "bengaluru": "Karnataka",
    "bangalore": "Karnataka",
    "mysuru": "Karnataka",
    "mysore": "Karnataka",
    "hubballi": "Karnataka",
    "mangaluru": "Karnataka",
    "chennai": "Tamil Nadu",
    "coimbatore": "Tamil Nadu",
    "madurai": "Tamil Nadu",
    "tiruchirappalli": "Tamil Nadu",
    "salem": "Tamil Nadu",
    "kolkata": "West Bengal",
    "howrah": "West Bengal",
    "durgapur": "West Bengal",
    "siliguri": "West Bengal",
    "asansol": "West Bengal",
    "hyderabad": "Telangana",
    "warangal": "Telangana",
    "ahmedabad": "Gujarat",
    "surat": "Gujarat",
    "vadodara": "Gujarat",
    "rajkot": "Gujarat",
    "gandhinagar": "Gujarat",
    "jaipur": "Rajasthan",
    "jodhpur": "Rajasthan",
    "udaipur": "Rajasthan",
    "kota": "Rajasthan",
    "ajmer": "Rajasthan",
    "lucknow": "Uttar Pradesh",
    "kanpur": "Uttar Pradesh",
    "agra": "Uttar Pradesh",
    "varanasi": "Uttar Pradesh",
    "noida": "Uttar Pradesh",
    "greater noida": "Uttar Pradesh",
    "ghaziabad": "Uttar Pradesh",
    "meerut": "Uttar Pradesh",
    "prayagraj": "Uttar Pradesh",
    "allahabad": "Uttar Pradesh",
    "patna": "Bihar",
    "muzaffarpur": "Bihar",
    "gaya": "Bihar",
    "bhagalpur": "Bihar",
    "gurugram": "Haryana",
    "gurgaon": "Haryana",
    "faridabad": "Haryana",
    "rohtak": "Haryana",
    "panipat": "Haryana",
    "hisar": "Haryana",
    "chandigarh": "Chandigarh",
    "bhopal": "Madhya Pradesh",
    "indore": "Madhya Pradesh",
    "gwalior": "Madhya Pradesh",
    "jabalpur": "Madhya Pradesh",
    "ujjain": "Madhya Pradesh",
    "raipur": "Chhattisgarh",
    "bhilai": "Chhattisgarh",
    "bhubaneswar": "Odisha",
    "cuttack": "Odisha",
    "rourkela": "Odisha",
    "thiruvananthapuram": "Kerala",
    "kochi": "Kerala",
    "kozhikode": "Kerala",
    "thrissur": "Kerala",
    "visakhapatnam": "Andhra Pradesh",
    "vijayawada": "Andhra Pradesh",
    "tirupati": "Andhra Pradesh",
    "amaravati": "Andhra Pradesh",
    "amritsar": "Punjab",
    "ludhiana": "Punjab",
    "jalandhar": "Punjab",
    "patiala": "Punjab",
    "dehradun": "Uttarakhand",
    "haridwar": "Uttarakhand",
    "guwahati": "Assam",
    "ranchi": "Jharkhand",
    "jamshedpur": "Jharkhand",
    "dhanbad": "Jharkhand",
    "srinagar": "Jammu and Kashmir",
    "jammu": "Jammu and Kashmir",
    "shimla": "Himachal Pradesh",
    "panaji": "Goa",
    "puducherry": "Puducherry",
    "shillong": "Meghalaya",
    "imphal": "Manipur",
    "aizawl": "Mizoram",
    "kohima": "Nagaland",
    "agartala": "Tripura",
    "gangtok": "Sikkim",
    "itanagar": "Arunachal Pradesh",
}

AGENCY_TO_STATE: Dict[str, str] = {
    "DPCC": "Delhi",
    "MPCB": "Maharashtra",
    "KSPCB": "Karnataka",
    "TNPCB": "Tamil Nadu",
    "WBPCB": "West Bengal",
    "TSPCB": "Telangana",
    "APPCB": "Andhra Pradesh",
    "GPCB": "Gujarat",
    "RSPCB": "Rajasthan",
    "UPPCB": "Uttar Pradesh",
    "BSPCB": "Bihar",
    "HSPCB": "Haryana",
    "MPPCB": "Madhya Pradesh",
    "CECB": "Chhattisgarh",
    "OSPCB": "Odisha",
    "PPCB": "Punjab",
    "KERALAPCB": "Kerala",
    "KSPCB": "Karnataka",
    "JSPCB": "Jharkhand",
    "PCBA": "Assam",
    "UEPPCB": "Uttarakhand",
    "UKPCB": "Uttarakhand",
    "CPCC": "Chandigarh",
}


def ensure_openaq_source(conn) -> int:
    """Ensure OPENAQ_API_V3 exists in data_sources and return its id."""
    sid = get_data_source_id(conn, SOURCE_NAME)
    if sid:
        return sid
    now = format_dt(utcnow_naive())
    conn.execute(
        """
        INSERT OR IGNORE INTO data_sources
          (name, display_name, source_url, licence, attribution, description,
           frequency, format, access_method, is_active, notes, created_at, updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            SOURCE_NAME,
            "OpenAQ API v3 (Public Archive)",
            "https://api.openaq.org/v3",
            "CC BY 4.0 / Source-specific public licenses",
            "OpenAQ (https://openaq.org) aggregating CPCB, State PCBs, AirNow & public monitors",
            "Historical and real-time Indian air-quality observations retrieved via OpenAQ API v3.",
            "hourly",
            "json",
            "api",
            1,
            "Requires OPENAQ_API_KEY via X-API-Key header.",
            now,
            now,
        ),
    )
    conn.commit()
    return get_data_source_id(conn, SOURCE_NAME) or 1


def _extract_dt_str(dt_obj: Any) -> Optional[str]:
    if not dt_obj:
        return None
    if isinstance(dt_obj, dict):
        return dt_obj.get("utc") or dt_obj.get("local")
    return str(dt_obj)


def parse_city_state(name: str, locality: Optional[str] = None) -> Tuple[str, str]:
    """Deterministically extract Indian city and state from OpenAQ location name/locality."""
    text = f"{locality or ''} {name or ''}".strip()
    lower = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    tokens_str = " " + re.sub(r"\s+", " ", lower).strip() + " "

    found_city = "Unknown"
    found_state = "Unknown"

    # Match longest city name first (e.g., "new delhi" before "delhi", "navi mumbai" before "mumbai")
    for city_key in sorted(CITY_TO_STATE.keys(), key=len, reverse=True):
        if f" {city_key} " in tokens_str:
            found_city = normalize_city_name(city_key.title())
            if found_city.lower() in ("new delhi", "delhi"):
                found_city = "Delhi"
            elif found_city.lower() == "bangalore":
                found_city = "Bengaluru"
            elif found_city.lower() == "gurgaon":
                found_city = "Gurugram"
            found_state = CITY_TO_STATE[city_key]
            break

    if found_state == "Unknown":
        upper_tokens = re.findall(r"\b[A-Z]{3,10}\b", name or "")
        for tok in upper_tokens:
            if tok in AGENCY_TO_STATE:
                found_state = AGENCY_TO_STATE[tok]
                break

    if found_city == "Unknown" and locality and locality.lower() not in ("india", "none", "null"):
        found_city = normalize_city_name(locality)

    return found_city, normalize_state_name(found_state) if found_state != "Unknown" else "Unknown"


def sync_india_inventory(client: Optional[OpenAQClient] = None) -> Dict[str, Any]:
    """
    Fetch all Indian locations and sensors from OpenAQ v3 and persist into
    openaq_locations and openaq_sensors.
    """
    client = client or OpenAQClient()
    locations = client.fetch_india_locations()
    now = format_dt(utcnow_naive())

    loc_count = 0
    sensor_count = 0
    earliest: Optional[str] = None
    latest: Optional[str] = None
    providers: Dict[str, int] = {}
    pollutants: Dict[str, int] = {}

    with db_conn() as conn:
        for loc in locations:
            loc_id = int(loc["id"])
            name = str(loc.get("name") or f"OpenAQ-{loc_id}")
            locality = loc.get("locality")
            city_parsed, state_parsed = parse_city_state(name, locality)
            prov = (loc.get("provider") or {}).get("name") or "Unknown"
            owner = (loc.get("owner") or {}).get("name") or "Unknown"
            coords = loc.get("coordinates") or {}
            lat = coords.get("latitude")
            lon = coords.get("longitude")
            dt_first = _extract_dt_str(loc.get("datetimeFirst"))
            dt_last = _extract_dt_str(loc.get("datetimeLast"))

            providers[prov] = providers.get(prov, 0) + 1
            if dt_first and (earliest is None or dt_first < earliest):
                earliest = dt_first
            if dt_last and (latest is None or dt_last > latest):
                latest = dt_last

            conn.execute(
                """
                INSERT INTO openaq_locations (
                    openaq_location_id, name, locality, city_parsed, state_parsed,
                    country_code, timezone, provider_name, owner_name,
                    is_mobile, is_monitor, latitude, longitude,
                    datetime_first, datetime_last, raw_json, discovered_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(openaq_location_id) DO UPDATE SET
                    name=excluded.name,
                    locality=excluded.locality,
                    city_parsed=excluded.city_parsed,
                    state_parsed=excluded.state_parsed,
                    timezone=excluded.timezone,
                    provider_name=excluded.provider_name,
                    owner_name=excluded.owner_name,
                    latitude=excluded.latitude,
                    longitude=excluded.longitude,
                    datetime_first=excluded.datetime_first,
                    datetime_last=excluded.datetime_last,
                    raw_json=excluded.raw_json,
                    updated_at=excluded.updated_at
                """,
                (
                    loc_id,
                    name,
                    locality,
                    city_parsed,
                    state_parsed,
                    (loc.get("country") or {}).get("code", "IN"),
                    loc.get("timezone") or "Asia/Kolkata",
                    prov,
                    owner,
                    1 if loc.get("isMobile") else 0,
                    1 if loc.get("isMonitor", True) else 0,
                    lat,
                    lon,
                    dt_first,
                    dt_last,
                    json.dumps(loc),
                    now,
                    now,
                ),
            )
            loc_count += 1

            for s in loc.get("sensors", []):
                s_id = int(s["id"])
                param = s.get("parameter") or {}
                p_name = str(param.get("name") or "")
                p_code = normalize_pollutant_id(p_name) or p_name.lower()
                units = param.get("units") or ""
                display_name = param.get("displayName") or p_name
                pollutants[p_code] = pollutants.get(p_code, 0) + 1

                conn.execute(
                    """
                    INSERT INTO openaq_sensors (
                        openaq_sensor_id, openaq_location_id, parameter_id,
                        parameter_name, pollutant_code, units, display_name, updated_at
                    ) VALUES (?,?,?,?,?,?,?,?)
                    ON CONFLICT(openaq_sensor_id) DO UPDATE SET
                        openaq_location_id=excluded.openaq_location_id,
                        parameter_id=excluded.parameter_id,
                        parameter_name=excluded.parameter_name,
                        pollutant_code=excluded.pollutant_code,
                        units=excluded.units,
                        display_name=excluded.display_name,
                        updated_at=excluded.updated_at
                    """,
                    (
                        s_id,
                        loc_id,
                        param.get("id"),
                        p_name,
                        p_code,
                        units,
                        display_name,
                        now,
                    ),
                )
                sensor_count += 1
        conn.commit()

    return {
        "locations_discovered": loc_count,
        "sensors_discovered": sensor_count,
        "earliest_date": earliest,
        "latest_date": latest,
        "providers": providers,
        "pollutants": pollutants,
    }


def _link_station_master(conn, loc_row: Dict[str, Any]) -> int:
    """Create or retrieve a station_master row for an OpenAQ location and link it."""
    if loc_row.get("station_master_id"):
        return int(loc_row["station_master_id"])

    state_name = loc_row.get("state_parsed") or "Unknown"
    city_name = loc_row.get("city_parsed") or "Unknown"

    station_code = f"OPENAQ_{loc_row['openaq_location_id']}"
    sm_id = get_or_create_station_master(
        conn,
        station_name=loc_row["name"],
        state_name=state_name,
        city_name=city_name,
        station_code=station_code,
        station_raw=loc_row["name"],
        operating_agency=loc_row.get("provider_name") or "OpenAQ",
        latitude=loc_row.get("latitude"),
        longitude=loc_row.get("longitude"),
        source_name=SOURCE_NAME,
    )
    conn.execute(
        "UPDATE openaq_locations SET station_master_id = ? WHERE openaq_location_id = ?",
        (sm_id, loc_row["openaq_location_id"]),
    )
    return sm_id


def _parse_openaq_timestamps(period: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """
    Parse OpenAQ period.datetimeFrom into (obs_timestamp_ist, obs_timestamp_utc).
    Format: 'YYYY-MM-DD HH:MM:SS'.
    """
    dt_from = (period or {}).get("datetimeFrom") or {}
    utc_str = dt_from.get("utc")
    local_str = dt_from.get("local")

    utc_fmt: Optional[str] = None
    ist_fmt: Optional[str] = None

    if utc_str:
        try:
            dt_u = datetime.fromisoformat(utc_str.replace("Z", "+00:00"))
            utc_fmt = dt_u.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            ist_fmt = (dt_u.astimezone(timezone.utc) + IST_OFFSET).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass

    if local_str and not ist_fmt:
        try:
            dt_l = datetime.fromisoformat(local_str)
            ist_fmt = dt_l.strftime("%Y-%m-%d %H:%M:%S")
            if not utc_fmt and dt_l.tzinfo:
                utc_fmt = dt_l.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass

    return ist_fmt, utc_fmt


def _date_chunks(start_dt: datetime, end_dt: datetime, chunk_days: int = 180) -> List[Tuple[str, str]]:
    """Generate ISO-8601 UTC date chunks [start, end]."""
    chunks: List[Tuple[str, str]] = []
    cur = start_dt
    while cur < end_dt:
        nxt = min(cur + timedelta(days=chunk_days), end_dt)
        chunks.append((
            cur.strftime("%Y-%m-%dT%H:%M:%SZ"),
            nxt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        ))
        cur = nxt + timedelta(seconds=1)
    return chunks


def ingest_sensor_hours(
    client: OpenAQClient,
    sensor_id: int,
    openaq_location_id: int,
    station_master_id: int,
    pollutant_raw: str,
    pollutant_code: str,
    raw_unit: str,
    source_id: int,
    job_id: int,
    start_date: str = "2015-01-01",
    end_date: Optional[str] = None,
    chunk_days: int = 180,
) -> Dict[str, Any]:
    """
    Ingest hourly observations for one OpenAQ sensor using checkpointed date chunks.
    """
    start_dt = datetime.strptime(start_date[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    if end_date:
        end_dt = datetime.strptime(end_date[:10], "%Y-%m-%d").replace(
            hour=23, minute=59, second=59, tzinfo=timezone.utc
        )
    else:
        end_dt = datetime.now(timezone.utc)

    # Narrow start/end using sensor metadata if available
    try:
        detail = client.fetch_sensor_detail(sensor_id)
        if detail:
            df_str = _extract_dt_str(detail.get("datetimeFirst"))
            dl_str = _extract_dt_str(detail.get("datetimeLast"))
            obs_cnt = (detail.get("coverage") or {}).get("observedCount")
            with db_conn() as conn:
                conn.execute(
                    """
                    UPDATE openaq_sensors
                    SET datetime_first = ?, datetime_last = ?, observed_count = ?, updated_at = ?
                    WHERE openaq_sensor_id = ?
                    """,
                    (df_str, dl_str, obs_cnt, format_dt(utcnow_naive()), sensor_id),
                )
            if df_str:
                df_dt = datetime.fromisoformat(df_str.replace("Z", "+00:00"))
                if df_dt > start_dt:
                    start_dt = df_dt.replace(hour=0, minute=0, second=0, microsecond=0)
            if dl_str:
                dl_dt = datetime.fromisoformat(dl_str.replace("Z", "+00:00"))
                if dl_dt < end_dt:
                    end_dt = dl_dt.replace(hour=23, minute=59, second=59, microsecond=0)
    except Exception as exc:
        logger.warning("Could not fetch sensor detail for %s: %s", sensor_id, exc)

    if start_dt >= end_dt:
        return {"sensor_id": sensor_id, "fetched": 0, "inserted": 0, "skipped": 0, "failed_chunks": 0}

    chunks = _date_chunks(start_dt, end_dt, chunk_days=chunk_days)
    total_fetched = 0
    total_inserted = 0
    total_skipped = 0
    failed_chunks = 0
    min_ts: Optional[str] = None
    max_ts: Optional[str] = None

    for c_start, c_end in chunks:
        with db_conn() as conn:
            ckpt = conn.execute(
                """
                SELECT status FROM openaq_ingestion_checkpoints
                WHERE openaq_sensor_id = ? AND chunk_start_utc = ? AND chunk_end_utc = ?
                """,
                (sensor_id, c_start, c_end),
            ).fetchone()
            if ckpt and ckpt["status"] in ("completed", "empty"):
                continue

        try:
            records = client.fetch_sensor_hours(sensor_id, c_start, c_end)
        except Exception as exc:
            failed_chunks += 1
            logger.error("Failed chunk %s..%s for sensor %s: %s", c_start, c_end, sensor_id, exc)
            with db_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO openaq_ingestion_checkpoints
                      (openaq_sensor_id, chunk_start_utc, chunk_end_utc, status, error_message, updated_at)
                    VALUES (?,?,?,?,?,?)
                    ON CONFLICT(openaq_sensor_id, chunk_start_utc, chunk_end_utc) DO UPDATE SET
                      status='failed', error_message=excluded.error_message, updated_at=excluded.updated_at
                    """,
                    (sensor_id, c_start, c_end, "failed", str(exc)[:500], format_dt(utcnow_naive())),
                )
            continue

        fetched = len(records)
        total_fetched += fetched
        if fetched == 0:
            with db_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO openaq_ingestion_checkpoints
                      (openaq_sensor_id, chunk_start_utc, chunk_end_utc, status, records_fetched, updated_at)
                    VALUES (?,?,?,?,?,?)
                    ON CONFLICT(openaq_sensor_id, chunk_start_utc, chunk_end_utc) DO UPDATE SET
                      status='empty', records_fetched=0, updated_at=excluded.updated_at
                    """,
                    (sensor_id, c_start, c_end, "empty", 0, format_dt(utcnow_naive())),
                )
            continue

        retrieval_ts = format_dt(utcnow_naive())
        batch_rows: List[Tuple[Any, ...]] = []
        invalid_in_chunk = 0

        for rec in records:
            val_raw = rec.get("value")
            if val_raw is None:
                invalid_in_chunk += 1
                continue
            try:
                val_orig = float(val_raw)
            except (TypeError, ValueError):
                invalid_in_chunk += 1
                continue

            param_info = rec.get("parameter") or {}
            unit_orig = str(param_info.get("units") or raw_unit or "µg/m³")
            val_norm, unit_norm = normalize_value(val_orig, unit_orig, pollutant_code)

            summary = rec.get("summary") or {}
            val_min = summary.get("min")
            val_max = summary.get("max")
            if val_min is not None:
                val_min, _ = normalize_value(float(val_min), unit_orig, pollutant_code)
            if val_max is not None:
                val_max, _ = normalize_value(float(val_max), unit_orig, pollutant_code)

            ist_ts, utc_ts = _parse_openaq_timestamps(rec.get("period") or {})
            if not ist_ts:
                invalid_in_chunk += 1
                continue

            if min_ts is None or ist_ts < min_ts:
                min_ts = ist_ts
            if max_ts is None or ist_ts > max_ts:
                max_ts = ist_ts

            q_flag = "valid"
            if val_orig < 0:
                q_flag = "suspect_negative"
            elif (rec.get("flagInfo") or {}).get("hasFlags"):
                q_flag = "flagged_by_source"

            src_rec_id = f"oaq_s{sensor_id}_{utc_ts or ist_ts}"
            batch_rows.append((
                station_master_id,
                source_id,
                pollutant_code,
                pollutant_raw,
                val_min,
                val_max,
                val_norm,
                val_orig,
                unit_norm,
                unit_orig,
                ist_ts,
                utc_ts,
                "Asia/Kolkata",
                retrieval_ts,
                src_rec_id,
                "historical",
                job_id,
                q_flag,
                openaq_location_id,
                sensor_id,
            ))

        inserted = 0
        skipped = 0
        if batch_rows:
            with db_conn() as conn:
                before = conn.total_changes
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO air_quality_observations (
                        station_master_id, data_source_id,
                        pollutant_code, pollutant_raw,
                        value_min, value_max, value_avg, value_original,
                        unit, unit_original,
                        obs_timestamp, obs_timestamp_utc, timezone,
                        retrieval_timestamp, source_record_id, source_type,
                        ingestion_job_id, quality_flag,
                        openaq_location_id, openaq_sensor_id
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    batch_rows,
                )
                inserted = conn.total_changes - before
                skipped = len(batch_rows) - inserted
                conn.execute(
                    """
                    INSERT INTO openaq_ingestion_checkpoints
                      (openaq_sensor_id, chunk_start_utc, chunk_end_utc, status,
                       records_fetched, records_inserted, records_skipped, invalid_records, updated_at)
                    VALUES (?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(openaq_sensor_id, chunk_start_utc, chunk_end_utc) DO UPDATE SET
                      status='completed',
                      records_fetched=excluded.records_fetched,
                      records_inserted=excluded.records_inserted,
                      records_skipped=excluded.records_skipped,
                      invalid_records=excluded.invalid_records,
                      updated_at=excluded.updated_at
                    """,
                    (sensor_id, c_start, c_end, "completed", fetched, inserted, skipped, invalid_in_chunk, format_dt(utcnow_naive())),
                )

        total_inserted += inserted
        total_skipped += skipped

    with db_conn() as conn:
        status_str = "failed" if failed_chunks and total_inserted == 0 else "completed"
        conn.execute(
            """
            UPDATE openaq_sensors
            SET ingestion_status = ?, last_ingested_utc = ?,
                records_inserted = COALESCE(records_inserted, 0) + ?,
                updated_at = ?
            WHERE openaq_sensor_id = ?
            """,
            (status_str, format_dt(utcnow_naive()), total_inserted, format_dt(utcnow_naive()), sensor_id),
        )
        if min_ts and max_ts:
            update_station_obs_dates(conn, station_master_id)

    return {
        "sensor_id": sensor_id,
        "fetched": total_fetched,
        "inserted": total_inserted,
        "skipped": total_skipped,
        "failed_chunks": failed_chunks,
    }


def ingest_sample_locations(
    location_ids: Sequence[int],
    pollutants: Sequence[str] = ("pm2.5", "pm10", "no2", "so2", "co", "ozone"),
    start_date: str = "2015-01-01",
    client: Optional[OpenAQClient] = None,
) -> Dict[str, Any]:
    """
    Ingest historical hourly data for a small list of verified OpenAQ location IDs
    (used for Phase 3 five-city sample validation).
    """
    client = client or OpenAQClient()
    target_pols = {p.lower() for p in pollutants}

    with db_conn() as conn:
        source_id = ensure_openaq_source(conn)
        job_id = create_ingestion_job(
            conn,
            source_id=source_id,
            job_type="openaq_sample_5cities",
            station_filter=f"openaq_locs:{list(location_ids)}",
            date_from=start_date,
            date_to=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        )

    results_per_loc: List[Dict[str, Any]] = []
    grand_fetched = 0
    grand_inserted = 0
    grand_skipped = 0
    grand_failed = 0

    for loc_id in location_ids:
        with db_conn() as conn:
            loc_row = conn.execute(
                "SELECT * FROM openaq_locations WHERE openaq_location_id = ?",
                (int(loc_id),),
            ).fetchone()
            if not loc_row:
                continue
            loc_dict = dict(loc_row)
            sm_id = _link_station_master(conn, loc_dict)
            sensors = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM openaq_sensors WHERE openaq_location_id = ?",
                    (int(loc_id),),
                ).fetchall()
            ]

        loc_summary = {
            "openaq_location_id": loc_id,
            "name": loc_dict["name"],
            "city": loc_dict["city_parsed"],
            "state": loc_dict["state_parsed"],
            "station_master_id": sm_id,
            "sensors_processed": 0,
            "fetched": 0,
            "inserted": 0,
            "skipped": 0,
            "failed_chunks": 0,
        }

        for sen in sensors:
            p_code = (sen.get("pollutant_code") or "").lower()
            if p_code not in target_pols:
                continue
            res = ingest_sensor_hours(
                client=client,
                sensor_id=int(sen["openaq_sensor_id"]),
                openaq_location_id=int(loc_id),
                station_master_id=sm_id,
                pollutant_raw=sen["parameter_name"],
                pollutant_code=p_code,
                raw_unit=sen.get("units") or "µg/m³",
                source_id=source_id,
                job_id=job_id,
                start_date=start_date,
            )
            loc_summary["sensors_processed"] += 1
            loc_summary["fetched"] += res["fetched"]
            loc_summary["inserted"] += res["inserted"]
            loc_summary["skipped"] += res["skipped"]
            loc_summary["failed_chunks"] += res["failed_chunks"]

        grand_fetched += loc_summary["fetched"]
        grand_inserted += loc_summary["inserted"]
        grand_skipped += loc_summary["skipped"]
        grand_failed += loc_summary["failed_chunks"]
        results_per_loc.append(loc_summary)

    with db_conn() as conn:
        finish_ingestion_job(
            conn,
            job_id,
            status="partial" if grand_failed else "success",
            total_fetched=grand_fetched,
            new_records=grand_inserted,
            duplicate_records=grand_skipped,
            invalid_records=0,
            error_message=f"{grand_failed} failed chunks" if grand_failed else "",
        )

    return {
        "job_id": job_id,
        "total_fetched": grand_fetched,
        "total_inserted": grand_inserted,
        "total_skipped": grand_skipped,
        "failed_chunks": grand_failed,
        "locations": results_per_loc,
    }


def sync_openaq_stations_to_master() -> Dict[str, int]:
    """
    Ensure all discovered openaq_locations are registered in station_master with
    verified geographic provenance (latitude, longitude, coordinate_source,
    coordinate_retrieved_at, coordinate_confidence, provider_location_id, location_category),
    and classify existing AQMSAT station_master rows without inventing coordinates.
    """
    reference_providers = {
        "CPCB", "caaqm", "AirNow", "data.gov.in",
        "StateAir Hyderabad", "StateAir Kolkata", "StateAir Chennai", "StateAir NewDelhi",
    }
    sensor_network_providers = {"AirGradient", "Clarity", "HabitatMap", "Clean Air Catalyst"}

    linked = 0
    coords_updated = 0
    with db_conn() as conn:
        locs = [dict(r) for r in conn.execute("SELECT * FROM openaq_locations").fetchall()]
        for loc in locs:
            sm_id = _link_station_master(conn, loc)
            prov = loc.get("provider_name") or "Unknown"
            has_coords = (
                loc.get("latitude") is not None
                and loc.get("longitude") is not None
                and float(loc["latitude"]) != 0.0
                and float(loc["longitude"]) != 0.0
            )
            conf = (
                ("high" if prov in reference_providers else "medium")
                if has_coords else "none"
            )
            if loc.get("is_mobile"):
                cat = "mobile_station"
            elif prov in sensor_network_providers:
                cat = "sensor_network"
            else:
                cat = "physical_station"

            conn.execute(
                """
                UPDATE station_master
                SET latitude = COALESCE(?, latitude),
                    longitude = COALESCE(?, longitude),
                    coordinate_source = CASE WHEN ? THEN 'OPENAQ_API_V3' ELSE coordinate_source END,
                    coordinate_retrieved_at = CASE WHEN ? THEN ? ELSE coordinate_retrieved_at END,
                    coordinate_confidence = ?,
                    provider_location_id = ?,
                    location_category = ?
                WHERE id = ?
                """,
                (
                    loc.get("latitude"),
                    loc.get("longitude"),
                    1 if has_coords else 0,
                    1 if has_coords else 0,
                    loc.get("discovered_at"),
                    conf,
                    str(loc["openaq_location_id"]),
                    cat,
                    sm_id,
                ),
            )
            linked += 1
            if has_coords:
                coords_updated += 1

        # Classify AQMSAT rows cleanly without inventing coordinates
        conn.execute(
            """
            UPDATE station_master
            SET location_category = 'city_average',
                coordinate_confidence = 'none'
            WHERE station_name LIKE '%(City Average)%'
            """
        )
        conn.execute(
            """
            UPDATE station_master
            SET location_category = 'monthly_average',
                coordinate_confidence = 'none'
            WHERE station_name LIKE '%(Monthly Average)%'
            """
        )
        conn.commit()
    return {"openaq_linked": linked, "verified_coords_synced": coords_updated}


def ingest_nationwide(
    pollutants: Sequence[str] = ("pm2.5", "pm10", "no2", "so2", "co", "ozone"),
    start_date: str = "2015-01-01",
    chunk_days: int = 365,
    max_sensors: Optional[int] = None,
    client: Optional[OpenAQClient] = None,
) -> Dict[str, Any]:
    """
    Resumable nationwide OpenAQ v3 hourly ingestion across all discovered Indian sensors.
    Processes pollutants in priority order (default: pm2.5 first, then pm10, then others).
    Prevents duplicate concurrent national jobs and skips already-completed sensors/chunks.
    """
    client = client or OpenAQClient()
    priority_list = [p.lower() for p in pollutants]

    with db_conn() as conn:
        source_id = ensure_openaq_source(conn)
        running = conn.execute(
            """
            SELECT id, started_at FROM ingestion_jobs
            WHERE source_id = ? AND job_type = 'openaq_nationwide' AND status = 'running'
            ORDER BY id DESC LIMIT 1
            """,
            (source_id,),
        ).fetchone()
        if running:
            raise RuntimeError(
                f"A nationwide OpenAQ job (id={running['id']}, started={running['started_at']}) is already running."
            )
        job_id = create_ingestion_job(
            conn,
            source_id=source_id,
            job_type="openaq_nationwide",
            station_filter="ALL_INDIA",
            date_from=start_date,
            date_to=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        )

    grand_fetched = 0
    grand_inserted = 0
    grand_skipped = 0
    grand_failed = 0
    sensors_processed = 0
    stop_early = False

    try:
        for pol in priority_list:
            if stop_early:
                break
            with db_conn() as conn:
                sensor_rows = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT s.*, l.name as loc_name, l.city_parsed, l.state_parsed,
                               l.provider_name, l.latitude, l.longitude, l.station_master_id
                        FROM openaq_sensors s
                        JOIN openaq_locations l ON s.openaq_location_id = l.openaq_location_id
                        WHERE LOWER(s.pollutant_code) = ?
                          AND s.ingestion_status != 'completed'
                        ORDER BY
                          CASE WHEN l.provider_name = 'CPCB' THEN 0 ELSE 1 END,
                          l.datetime_first ASC,
                          s.openaq_sensor_id ASC
                        """,
                        (pol,),
                    ).fetchall()
                ]

            logger.info("Nationwide OpenAQ: %d pending sensors for %s", len(sensor_rows), pol)
            for srow in sensor_rows:
                if max_sensors is not None and sensors_processed >= max_sensors:
                    stop_early = True
                    break

                with db_conn() as conn:
                    sm_id = _link_station_master(
                        conn,
                        {
                            "openaq_location_id": srow["openaq_location_id"],
                            "name": srow["loc_name"],
                            "city_parsed": srow["city_parsed"],
                            "state_parsed": srow["state_parsed"],
                            "provider_name": srow["provider_name"],
                            "latitude": srow["latitude"],
                            "longitude": srow["longitude"],
                            "station_master_id": srow["station_master_id"],
                        },
                    )

                res = ingest_sensor_hours(
                    client=client,
                    sensor_id=int(srow["openaq_sensor_id"]),
                    openaq_location_id=int(srow["openaq_location_id"]),
                    station_master_id=sm_id,
                    pollutant_raw=srow["parameter_name"],
                    pollutant_code=pol,
                    raw_unit=srow.get("units") or "µg/m³",
                    source_id=source_id,
                    job_id=job_id,
                    start_date=start_date,
                    chunk_days=chunk_days,
                )
                sensors_processed += 1
                grand_fetched += res["fetched"]
                grand_inserted += res["inserted"]
                grand_skipped += res["skipped"]
                grand_failed += res["failed_chunks"]
                if sensors_processed % 10 == 0:
                    logger.info(
                        "Nationwide progress: %d sensors | fetched=%d inserted=%d failed_chunks=%d",
                        sensors_processed, grand_fetched, grand_inserted, grand_failed,
                    )
    finally:
        with db_conn() as conn:
            finish_ingestion_job(
                conn,
                job_id,
                status="partial" if grand_failed else "success",
                total_fetched=grand_fetched,
                new_records=grand_inserted,
                duplicate_records=grand_skipped,
                invalid_records=0,
                error_message=f"{grand_failed} failed chunks" if grand_failed else "",
            )

    return {
        "job_id": job_id,
        "sensors_processed": sensors_processed,
        "total_fetched": grand_fetched,
        "total_inserted": grand_inserted,
        "total_skipped": grand_skipped,
        "failed_chunks": grand_failed,
    }
