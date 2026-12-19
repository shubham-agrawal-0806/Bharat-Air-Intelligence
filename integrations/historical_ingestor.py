"""
integrations/historical_ingestor.py
Phase 3 — Historical Data Acquisition Infrastructure.

Supports:
- Resumable downloads with job tracking
- Retry with exponential backoff
- Download checksums
- Source-specific adapters for CSV ingestion
- Idempotent imports
- Download failure logs
- Batch / date-chunked processing

Sources handled:
1. CPCB CCR historical CSV files (placed in data/historical_csv/)
2. data.gov.in supplementary CSVs
3. OpenAQ v2 public API (no credentials required)
"""

import csv
import hashlib
import io
import json
import logging
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import pandas as pd
import requests

from config.settings import (
    DATABASE_PATH,
    API_TIMEOUT,
    API_MAX_RETRIES,
    API_RETRY_BACKOFF,
)
from database.database_v2 import (
    db_conn,
    get_data_source_id,
    get_or_create_station_master,
    insert_observation_v2,
    create_ingestion_job,
    finish_ingestion_job,
    update_station_obs_dates,
)
from data.normalization import normalize_pollutant_id, normalize_unit, normalize_value
from utils.date_utils import utcnow_naive, format_dt

logger = logging.getLogger("historical_ingestor")

# Directory where manually exported CPCB historical CSV files are placed
HISTORICAL_CSV_DIR = Path(DATABASE_PATH).parent.parent / "data" / "historical_csv"
HISTORICAL_CSV_DIR.mkdir(parents=True, exist_ok=True)

DOWNLOAD_CACHE_DIR = Path(DATABASE_PATH).parent.parent / "data" / "download_cache"
DOWNLOAD_CACHE_DIR.mkdir(parents=True, exist_ok=True)


# ─── Retry utility ────────────────────────────────────────────────────────────

def _get_with_retry(
    url: str,
    params: Optional[Dict] = None,
    headers: Optional[Dict] = None,
    max_retries: int = API_MAX_RETRIES,
    backoff: int = API_RETRY_BACKOFF,
    timeout: int = API_TIMEOUT,
) -> Tuple[Optional[requests.Response], str]:
    """GET with exponential backoff retry. Returns (response, error_string)."""
    headers = headers or {"User-Agent": "BharatAirIntelligence/2.0 (environmental-monitoring)"}
    for attempt in range(max_retries + 1):
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=timeout)
            if resp.status_code < 500:
                return resp, ""
            # 5xx — retryable
            wait = backoff * (2 ** attempt)
            logger.warning(
                "HTTP %s from %s — retrying in %ds (attempt %d/%d)",
                resp.status_code, url, wait, attempt + 1, max_retries,
            )
            time.sleep(wait)
        except requests.exceptions.Timeout:
            wait = backoff * (2 ** attempt)
            logger.warning("Timeout on %s — retrying in %ds (%d/%d)", url, wait, attempt + 1, max_retries)
            time.sleep(wait)
        except requests.exceptions.ConnectionError as exc:
            wait = backoff * (2 ** attempt)
            logger.warning("Connection error on %s: %s — retrying in %ds (%d/%d)", url, exc, wait, attempt + 1, max_retries)
            time.sleep(wait)
        except Exception as exc:
            return None, str(exc)
    return None, f"All {max_retries + 1} attempts failed"


def _file_checksum(path: Path) -> str:
    """SHA-256 checksum of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ─── CPCB Historical CSV Adapter ──────────────────────────────────────────────

CPCB_CSV_COLUMN_MAP = {
    # Maps CPCB CSV column headers → normalised field names
    "From Date": "from_date",
    "To Date": "to_date",
    "PM2.5": "pm2.5",
    "PM10": "pm10",
    "NO2": "no2",
    "SO2": "so2",
    "CO": "co",
    "Ozone": "ozone",
    "NH3": "nh3",
    "NO": "no",
    "NOx": "nox",
    "Benzene": "benzene",
    "Toluene": "toluene",
    "Xylene": "xylene",
    "Lead": "pb",
    "AT": "at",    # Ambient temperature
    "BP": "bp",    # Barometric pressure
    "SR": "sr",    # Solar radiation
    "RH": "rh",    # Relative humidity
    "WS": "ws",    # Wind speed
    "WD": "wd",    # Wind direction
    "VWS": "vws",
}


def parse_cpcb_csv(
    filepath: Path,
    station_name: str,
    state_name: str,
    city_name: str,
    source_name: str = "CPCB_HISTORICAL_CSV",
) -> Tuple[pd.DataFrame, List[str]]:
    """
    Parse a CPCB CCR historical CSV file.
    Returns (dataframe, warnings_list).
    The CSV format from CPCB CCR portal has:
      From Date | To Date | Pollutant columns...
    or a "Data" sheet format with headers.
    """
    warnings: List[str] = []

    try:
        # Try to detect encoding
        for encoding in ("utf-8", "latin-1", "cp1252"):
            try:
                df = pd.read_csv(filepath, encoding=encoding, skip_blank_lines=True)
                break
            except UnicodeDecodeError:
                continue
        else:
            return pd.DataFrame(), ["Could not decode CSV file with supported encodings."]
    except Exception as exc:
        return pd.DataFrame(), [f"CSV read error: {exc}"]

    # Strip whitespace from column names
    df.columns = [str(c).strip() for c in df.columns]
    warnings_found = []

    # Detect timestamp columns
    ts_col = None
    for candidate in ["From Date", "Sampling Date", "Date", "Timestamp", "Date Time", "DateTime"]:
        if candidate in df.columns:
            ts_col = candidate
            break

    if ts_col is None:
        # Try first column
        ts_col = df.columns[0]
        warnings_found.append(f"Timestamp column auto-detected as '{ts_col}'")

    # Detect pollutant columns (anything in CPCB_CSV_COLUMN_MAP except date cols)
    pollutant_cols = []
    for col in df.columns:
        col_norm = CPCB_CSV_COLUMN_MAP.get(col, col.lower().strip())
        if col_norm in [
            "pm2.5", "pm10", "no2", "so2", "co", "ozone", "nh3",
            "no", "nox", "benzene", "toluene", "xylene", "pb",
        ]:
            pollutant_cols.append((col, col_norm))

    if not pollutant_cols:
        warnings_found.append("No recognised pollutant columns found in CSV.")
        return pd.DataFrame(), warnings_found

    # Build long-format dataframe
    rows = []
    parse_errors = 0
    for _, row in df.iterrows():
        ts_raw = str(row.get(ts_col, "")).strip()
        if not ts_raw or ts_raw.lower() in ("nan", "na", "none", ""):
            continue

        # Parse timestamp
        ts = None
        for fmt in [
            "%d-%m-%Y %H:%M", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M",
            "%Y-%m-%dT%H:%M:%S", "%d-%m-%Y", "%Y-%m-%d",
            "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y %H:%M:%S",
        ]:
            try:
                ts = datetime.strptime(ts_raw, fmt)
                break
            except ValueError:
                continue
        if ts is None:
            parse_errors += 1
            if parse_errors <= 3:
                warnings_found.append(f"Could not parse timestamp: '{ts_raw}'")
            continue

        for orig_col, pollutant_norm in pollutant_cols:
            raw_val = row.get(orig_col)
            if pd.isna(raw_val) or str(raw_val).strip() in ("", "NA", "N/A", "---", "None"):
                continue
            try:
                val = float(str(raw_val).replace(",", "").strip())
            except ValueError:
                continue

            rows.append({
                "station_name": station_name,
                "state_name": state_name,
                "city_name": city_name,
                "obs_timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "pollutant_code": pollutant_norm,
                "pollutant_raw": orig_col,
                "value_avg": val,
                "unit": normalize_unit(pollutant_norm),
                "source_name": source_name,
                "source_type": "historical",
            })

    if parse_errors > 3:
        warnings_found.append(f"...and {parse_errors - 3} more timestamp parse errors.")

    return pd.DataFrame(rows), warnings_found


def ingest_cpcb_csv_file(
    filepath: Path,
    station_name: str,
    state_name: str,
    city_name: str,
    station_code: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Ingest a single CPCB historical CSV file into the v2 database.
    Returns a summary dict.
    """
    result = {
        "file": str(filepath),
        "station": station_name,
        "state": state_name,
        "city": city_name,
        "status": "not_started",
        "total_rows": 0,
        "new_records": 0,
        "duplicate_records": 0,
        "invalid_records": 0,
        "pollutants": [],
        "date_range": {},
        "warnings": [],
        "error": "",
    }

    if not filepath.exists():
        result["status"] = "failed"
        result["error"] = f"File not found: {filepath}"
        return result

    checksum = _file_checksum(filepath)
    logger.info("Ingesting CSV: %s (SHA256: %s...)", filepath.name, checksum[:12])

    df, warnings = parse_cpcb_csv(filepath, station_name, state_name, city_name)
    result["warnings"] = warnings

    if df.empty:
        result["status"] = "failed"
        result["error"] = "No parseable records in CSV."
        logger.warning("No records parsed from %s: %s", filepath.name, warnings)
        return result

    result["total_rows"] = len(df)
    result["pollutants"] = sorted(df["pollutant_code"].unique().tolist())
    if "obs_timestamp" in df.columns:
        result["date_range"] = {
            "first": df["obs_timestamp"].min(),
            "last": df["obs_timestamp"].max(),
        }

    # Apply data quality flags
    df = _apply_quality_flags(df)

    new_count = dup_count = invalid_count = 0

    with db_conn() as conn:
        source_id = get_data_source_id(conn, "CPCB_HISTORICAL_CSV") or 1
        job_id = create_ingestion_job(
            conn,
            source_id=source_id,
            job_type="backfill",
            station_filter=station_name,
            date_from=result["date_range"].get("first"),
            date_to=result["date_range"].get("last"),
        )

        station_master_id = get_or_create_station_master(
            conn,
            station_name=station_name,
            state_name=state_name,
            city_name=city_name,
            station_code=station_code,
            source_name="CPCB_HISTORICAL_CSV",
        )

        for _, row in df.iterrows():
            if row.get("quality_flag") == "invalid":
                invalid_count += 1
                continue
            inserted, is_dup = insert_observation_v2(
                conn,
                station_master_id=station_master_id,
                data_source_id=source_id,
                pollutant_code=str(row["pollutant_code"]),
                obs_timestamp=str(row["obs_timestamp"]),
                value_avg=row.get("value_avg"),
                unit=row.get("unit"),
                unit_original=row.get("unit"),
                timezone="Asia/Kolkata",
                source_type="historical",
                ingestion_job_id=job_id,
                pollutant_raw=row.get("pollutant_raw"),
                quality_flag=row.get("quality_flag", "valid"),
            )
            if inserted:
                new_count += 1
            elif is_dup:
                dup_count += 1

        # Update station date range
        update_station_obs_dates(conn, station_master_id)

        finish_ingestion_job(
            conn,
            job_id=job_id,
            status="success",
            total_fetched=len(df),
            new_records=new_count,
            duplicate_records=dup_count,
            invalid_records=invalid_count,
            checksum=checksum,
            file_path=str(filepath),
        )

    result["new_records"] = new_count
    result["duplicate_records"] = dup_count
    result["invalid_records"] = invalid_count
    result["status"] = "success"
    logger.info(
        "CSV ingestion complete: %s → new=%d, dup=%d, invalid=%d",
        filepath.name, new_count, dup_count, invalid_count,
    )
    return result


def ingest_all_csv_files(csv_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """
    Scan HISTORICAL_CSV_DIR for CSV files and ingest each one.
    
    Expected filename convention:
      <STATE>_<CITY>_<STATION>.csv  or
      <STATION_CODE>_<STATION_NAME>.csv  or
      any CSV with a companion metadata JSON file:
        <filename>.meta.json containing:
          {"station_name": "...", "state": "...", "city": "...", "station_code": "..."}
    """
    scan_dir = csv_dir or HISTORICAL_CSV_DIR
    csv_files = list(scan_dir.glob("*.csv")) + list(scan_dir.glob("**/*.csv"))

    if not csv_files:
        logger.info("No CSV files found in %s", scan_dir)
        return []

    results = []
    for fp in sorted(csv_files):
        # Look for metadata sidecar
        meta_path = fp.with_suffix(".csv.meta.json")
        if not meta_path.exists():
            meta_path = fp.parent / (fp.stem + ".meta.json")

        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                station_name = meta.get("station_name", fp.stem)
                state_name = meta.get("state", "Unknown")
                city_name = meta.get("city", "Unknown")
                station_code = meta.get("station_code")
            except Exception:
                station_name, state_name, city_name, station_code = fp.stem, "Unknown", "Unknown", None
        else:
            # Try to parse from filename: STATE_CITY_STATION.csv
            parts = fp.stem.split("_")
            if len(parts) >= 3:
                state_name = parts[0]
                city_name = parts[1]
                station_name = "_".join(parts[2:])
            elif len(parts) == 2:
                state_name = "Unknown"
                city_name = parts[0]
                station_name = parts[1]
            else:
                state_name = "Unknown"
                city_name = "Unknown"
                station_name = fp.stem
            station_code = None

        logger.info("Processing CSV: %s → %s / %s / %s", fp.name, state_name, city_name, station_name)
        r = ingest_cpcb_csv_file(fp, station_name, state_name, city_name, station_code)
        results.append(r)

    return results


# ─── OpenAQ Adapter — DISABLED ───────────────────────────────────────────────
#
# OpenAQ v1 and v2 API endpoints were RETIRED on 2025-01-31.
# All requests to https://api.openaq.org/v2/* return HTTP 410 Gone.
#
# OpenAQ v3 (https://api.openaq.org/v3/*) requires an API key passed via
# the X-API-Key header. Registering for a new API key is EXCLUDED per
# project constraints. Therefore this adapter is disabled.
#
# Any code that previously called these endpoints will now receive an empty
# result with a clear error message rather than making HTTP calls to retired
# or restricted endpoints.

OPENAQ_ADAPTER_DISABLED = True
OPENAQ_DISABLED_REASON = (
    "OpenAQ v2 API was retired 2025-01-31 (HTTP 410). "
    "OpenAQ v3 requires a new API key (HTTP 401, excluded per project constraints). "
    "Use AQMSAT India Air Quality Portal as the alternative historical source."
)


def fetch_openaq_locations_india(limit: int = 500) -> List[Dict[str, Any]]:
    """DISABLED — OpenAQ v2 retired 2025-01-31, v3 requires credentials."""
    logger.error("OpenAQ adapter is disabled: %s", OPENAQ_DISABLED_REASON)
    return []


def fetch_openaq_measurements(
    location_id: int,
    date_from: str,
    date_to: str,
    parameter: Optional[str] = None,
    limit: int = 1000,
) -> Tuple[List[Dict[str, Any]], str]:
    """DISABLED — OpenAQ v2 retired 2025-01-31, v3 requires credentials."""
    logger.error("OpenAQ adapter is disabled: %s", OPENAQ_DISABLED_REASON)
    return [], OPENAQ_DISABLED_REASON


def ingest_openaq_location(
    location: Dict[str, Any],
    date_from: str = "2015-01-01",
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    """DISABLED — OpenAQ v2 retired 2025-01-31, v3 requires credentials."""
    logger.error("OpenAQ adapter is disabled: %s", OPENAQ_DISABLED_REASON)
    return {"status": "disabled", "error": OPENAQ_DISABLED_REASON, "new_records": 0, "duplicate_records": 0}


def run_openaq_national_backfill(
    date_from: str = "2015-01-01",
    max_locations: int = 200,
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    """
    DISABLED — OpenAQ v2 retired 2025-01-31, v3 requires new API key.
    Use integrations.aqmsat_ingestor.run_national_hourly_acquisition() instead.
    """
    return {
        "status": "disabled",
        "error": OPENAQ_DISABLED_REASON,
        "total_locations": 0,
        "processed": 0,
        "total_new": 0,
        "total_duplicates": 0,
        "failed": 0,
        "results": [],
        "alternative": "Use AQMSAT India Air Quality Portal: integrations.aqmsat_ingestor",
    }


# ─── Quality flags ────────────────────────────────────────────────────────────

_POLLUTANT_PHYSICAL_MAX = {
    "pm2.5": 2000.0,
    "pm10": 3000.0,
    "no2": 1000.0,
    "so2": 3000.0,
    "co": 200.0,
    "ozone": 1500.0,
    "nh3": 5000.0,
    "pb": 20.0,
    "benzene": 100.0,
    "toluene": 500.0,
    "xylene": 500.0,
    "no": 1000.0,
    "nox": 2000.0,
}


def _apply_quality_flags(df: pd.DataFrame) -> pd.DataFrame:
    """
    Apply data quality flags to a normalised observation DataFrame.
    Does NOT remove records — only sets the quality_flag column.
    """
    if df.empty:
        return df

    df = df.copy()
    df["quality_flag"] = "valid"

    if "value_avg" not in df.columns:
        return df

    # Negative values
    mask_neg = df["value_avg"] < 0
    df.loc[mask_neg, "quality_flag"] = "negative"

    # Zero values (flag but don't invalidate — CO and ozone can be ~0)
    mask_zero = df["value_avg"] == 0.0
    df.loc[mask_zero & (df["quality_flag"] == "valid"), "quality_flag"] = "zero"

    # Physical upper bounds
    for pollutant, max_val in _POLLUTANT_PHYSICAL_MAX.items():
        mask = (df["pollutant_code"] == pollutant) & (df["value_avg"] > max_val)
        df.loc[mask & (df["quality_flag"] == "valid"), "quality_flag"] = "suspected_outlier"

    # Mark invalid if still negative after all checks
    df.loc[df["value_avg"] < 0, "quality_flag"] = "invalid"

    return df
