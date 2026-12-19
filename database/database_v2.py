"""
database/database_v2.py
Extended SQLite access layer for Bharat Air Intelligence v2.
Provides v2 CRUD helpers for the extended schema (station_master, air_quality_observations,
ingestion_jobs, data_sources, model_registry, model_evaluations, daily_aqi, etc.).
Backward-compatible: all v1 functions remain in database.py.
"""

import json
import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Tuple

from config.settings import DATABASE_PATH
from utils.date_utils import utcnow_naive, format_dt

logger = logging.getLogger(__name__)

_SCHEMA_V2_PATH = Path(__file__).parent / "schema_v2.sql"


# ─── Shared connection (re-uses v1 settings) ──────────────────────────────────

def get_connection_v2(db_path: Optional[Path] = None) -> sqlite3.Connection:
    from database.database import get_connection
    return get_connection(db_path)


@contextmanager
def db_conn(db_path: Optional[Path] = None) -> Generator[sqlite3.Connection, None, None]:
    from database.database import db_connection
    with db_connection(db_path) as conn:
        yield conn


def init_database_v2(db_path: Optional[Path] = None) -> bool:
    """Apply the v2 schema (safe to call multiple times)."""
    path = db_path or DATABASE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)

    if not _SCHEMA_V2_PATH.exists():
        logger.error("Schema v2 file not found: %s", _SCHEMA_V2_PATH)
        return False

    schema_sql = _SCHEMA_V2_PATH.read_text(encoding="utf-8")
    try:
        with db_conn(path) as conn:
            conn.executescript(schema_sql)
            # Non-destructive column migrations for OpenAQ provenance
            existing_cols = {
                r[1] for r in conn.execute("PRAGMA table_info(air_quality_observations)").fetchall()
            }
            if "openaq_location_id" not in existing_cols:
                conn.execute("ALTER TABLE air_quality_observations ADD COLUMN openaq_location_id INTEGER")
            if "openaq_sensor_id" not in existing_cols:
                conn.execute("ALTER TABLE air_quality_observations ADD COLUMN openaq_sensor_id INTEGER")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_aqo_oaq_loc ON air_quality_observations(openaq_location_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_aqo_oaq_sen ON air_quality_observations(openaq_sensor_id)"
            )
            ckpt_cols = {
                r[1] for r in conn.execute("PRAGMA table_info(openaq_ingestion_checkpoints)").fetchall()
            }
            if ckpt_cols and "invalid_records" not in ckpt_cols:
                conn.execute("ALTER TABLE openaq_ingestion_checkpoints ADD COLUMN invalid_records INTEGER DEFAULT 0")
            sm_cols = {
                r[1] for r in conn.execute("PRAGMA table_info(station_master)").fetchall()
            }
            for col_name, col_def in [
                ("coordinate_source", "TEXT"),
                ("coordinate_retrieved_at", "TEXT"),
                ("coordinate_confidence", "TEXT DEFAULT 'none'"),
                ("provider_location_id", "TEXT"),
                ("location_category", "TEXT DEFAULT 'physical_station'"),
            ]:
                if sm_cols and col_name not in sm_cols:
                    conn.execute(f"ALTER TABLE station_master ADD COLUMN {col_name} {col_def}")
        logger.info("Database v2 schema applied at %s", path)
        return True
    except sqlite3.Error as exc:
        logger.error("Database v2 initialisation failed: %s", exc)
        return False


# ─── Seed reference data ──────────────────────────────────────────────────────

INDIAN_STATES_UTS = [
    ("Andaman and Nicobar Islands", "AN", 1),
    ("Andhra Pradesh", "AP", 0),
    ("Arunachal Pradesh", "AR", 0),
    ("Assam", "AS", 0),
    ("Bihar", "BR", 0),
    ("Chandigarh", "CH", 1),
    ("Chhattisgarh", "CG", 0),
    ("Dadra and Nagar Haveli and Daman and Diu", "DN", 1),
    ("Delhi", "DL", 1),
    ("Goa", "GA", 0),
    ("Gujarat", "GJ", 0),
    ("Haryana", "HR", 0),
    ("Himachal Pradesh", "HP", 0),
    ("Jammu and Kashmir", "JK", 1),
    ("Jharkhand", "JH", 0),
    ("Karnataka", "KA", 0),
    ("Kerala", "KL", 0),
    ("Ladakh", "LA", 1),
    ("Lakshadweep", "LD", 1),
    ("Madhya Pradesh", "MP", 0),
    ("Maharashtra", "MH", 0),
    ("Manipur", "MN", 0),
    ("Meghalaya", "ML", 0),
    ("Mizoram", "MZ", 0),
    ("Nagaland", "NL", 0),
    ("Odisha", "OD", 0),
    ("Puducherry", "PY", 1),
    ("Punjab", "PB", 0),
    ("Rajasthan", "RJ", 0),
    ("Sikkim", "SK", 0),
    ("Tamil Nadu", "TN", 0),
    ("Telangana", "TS", 0),
    ("Tripura", "TR", 0),
    ("Uttar Pradesh", "UP", 0),
    ("Uttarakhand", "UK", 0),
    ("West Bengal", "WB", 0),
]

STANDARD_POLLUTANTS = [
    ("pm2.5",   "PM2.5",   "µg/m³", "Fine particulate matter < 2.5 µm diameter"),
    ("pm10",    "PM10",    "µg/m³", "Coarse particulate matter < 10 µm diameter"),
    ("no2",     "NO₂",     "µg/m³", "Nitrogen dioxide"),
    ("so2",     "SO₂",     "µg/m³", "Sulphur dioxide"),
    ("co",      "CO",      "mg/m³", "Carbon monoxide"),
    ("ozone",   "Ozone",   "µg/m³", "Ground-level ozone (O₃)"),
    ("nh3",     "NH₃",     "µg/m³", "Ammonia"),
    ("pb",      "Lead",    "µg/m³", "Lead (Pb)"),
    ("benzene", "Benzene", "µg/m³", "Benzene"),
    ("toluene", "Toluene", "µg/m³", "Toluene"),
    ("xylene",  "Xylene",  "µg/m³", "Xylene"),
    ("no",      "NO",      "µg/m³", "Nitric oxide"),
    ("nox",     "NOx",     "µg/m³", "Nitrogen oxides (combined)"),
]

KNOWN_DATA_SOURCES = [
    {
        "name": "CPCB_LIVE",
        "display_name": "CPCB Real-Time API (data.gov.in)",
        "source_url": "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69",
        "licence": "National Data Sharing and Accessibility Policy (NDSAP)",
        "attribution": "Central Pollution Control Board (CPCB), Government of India",
        "description": "Real-time AQI readings from CPCB CAAQMS network via data.gov.in API.",
        "frequency": "hourly",
        "format": "json",
        "access_method": "api",
        "is_active": 1,
        "notes": "Requires DATA_GOV_API_KEY. Provides current/recent readings only — not historical.",
    },
    {
        "name": "CPCB_HISTORICAL_CSV",
        "display_name": "CPCB CAAQMS Historical Data (Portal Download)",
        "source_url": "https://app.cpcbccr.com/ccr/#/caaqm-dashboard-all/caaqm-landing",
        "licence": "CPCB Public Data — attribution required",
        "attribution": "Central Pollution Control Board (CPCB), Government of India",
        "description": (
            "Historical hourly data from CPCB Continuous Ambient Air Quality Monitoring Stations (CAAQMS). "
            "Downloadable as CSV from the official CPCB CCR portal per station per time range."
        ),
        "frequency": "hourly",
        "format": "csv",
        "access_method": "csv_download",
        "is_active": 1,
        "notes": (
            "Portal at app.cpcbccr.com. No machine-readable bulk API; "
            "CSVs must be downloaded per-station via portal UI. "
            "Automated bulk download requires browser automation which is outside scope. "
            "Manual or semi-automated download supported via ingestion pipeline."
        ),
    },
    {
        "name": "INDIA_AQ_PORTAL",
        "display_name": "India Air Quality Portal (AQMSat)",
        "source_url": "https://airquality.aqmsat.com/downloads",
        "licence": "Public — attribution required",
        "attribution": "AQMSat / India Air Quality Portal",
        "description": "Compiled historical air quality datasets for Indian cities, downloadable as CSV.",
        "frequency": "daily",
        "format": "csv",
        "access_method": "csv_download",
        "is_active": 1,
        "notes": "Access assessed at source discovery phase. Availability may vary by city.",
    },
    {
        "name": "OPENAQ_ARCHIVE",
        "display_name": "OpenAQ Public Archive",
        "source_url": "https://openaq.org",
        "licence": "CC BY 4.0",
        "attribution": "OpenAQ",
        "description": (
            "OpenAQ aggregates real-time and historical air quality data from public sources worldwide, "
            "including CPCB data for India. Bulk archive available via S3 or API v3."
        ),
        "frequency": "hourly",
        "format": "csv",
        "access_method": "public_archive",
        "is_active": 1,
        "notes": (
            "API v3 requires registration. Public S3 archive at s3://openaq-fetches/ "
            "and openaq-data-archive are accessible without credentials. "
            "Data for India spans ~2015-present but coverage varies by city."
        ),
    },
    {
        "name": "DATA_GOV_IN_HISTORICAL",
        "display_name": "data.gov.in Historical AQ Resources",
        "source_url": "https://data.gov.in",
        "licence": "NDSAP",
        "attribution": "Various — CPCB, Ministry of Environment, Government of India",
        "description": (
            "data.gov.in hosts several supplementary historical air quality datasets "
            "as downloadable CSV/XLSX resources."
        ),
        "frequency": "daily",
        "format": "csv",
        "access_method": "csv_download",
        "is_active": 1,
        "notes": "No additional API key required for public CSV downloads from data.gov.in.",
    },
]


def seed_reference_data(conn: sqlite3.Connection) -> None:
    """Populate states, pollutants and data_sources reference tables."""
    # States
    for name, code, is_ut in INDIAN_STATES_UTS:
        conn.execute(
            "INSERT OR IGNORE INTO states (name, code, is_ut) VALUES (?,?,?)",
            (name, code, is_ut),
        )

    # Pollutants
    for code, display, unit, desc in STANDARD_POLLUTANTS:
        conn.execute(
            "INSERT OR IGNORE INTO pollutants (code, display_name, standard_unit, description) VALUES (?,?,?,?)",
            (code, display, unit, desc),
        )

    # Data sources
    now = format_dt(utcnow_naive())
    for ds in KNOWN_DATA_SOURCES:
        conn.execute(
            """
            INSERT OR IGNORE INTO data_sources
              (name, display_name, source_url, licence, attribution, description,
               frequency, format, access_method, is_active, notes, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                ds["name"], ds["display_name"], ds.get("source_url", ""),
                ds.get("licence", ""), ds.get("attribution", ""),
                ds.get("description", ""), ds.get("frequency", ""),
                ds.get("format", ""), ds.get("access_method", ""),
                ds.get("is_active", 1), ds.get("notes", ""),
                now, now,
            ),
        )
    logger.info("Reference data seeded (states, pollutants, data_sources).")


# ─── State / City helpers ──────────────────────────────────────────────────────

def get_or_create_state(conn: sqlite3.Connection, name: str) -> int:
    row = conn.execute("SELECT id FROM states WHERE name=?", (name,)).fetchone()
    if row:
        return row["id"]
    cur = conn.execute("INSERT INTO states (name) VALUES (?)", (name,))
    return cur.lastrowid


def get_or_create_city(conn: sqlite3.Connection, state_id: int, city_name: str) -> int:
    row = conn.execute(
        "SELECT id FROM cities WHERE state_id=? AND name=?", (state_id, city_name)
    ).fetchone()
    if row:
        return row["id"]
    cur = conn.execute(
        "INSERT INTO cities (state_id, name) VALUES (?,?)", (state_id, city_name)
    )
    return cur.lastrowid


# ─── Station master helpers ────────────────────────────────────────────────────

def get_or_create_station_master(
    conn: sqlite3.Connection,
    station_name: str,
    state_name: str,
    city_name: str,
    station_code: Optional[str] = None,
    operating_agency: str = "CPCB",
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    source_name: Optional[str] = None,
    station_raw: Optional[str] = None,
) -> int:
    """Return station_master.id, creating if needed."""
    state_id = get_or_create_state(conn, state_name)
    city_id = get_or_create_city(conn, state_id, city_name)

    # Try to find by code first (most reliable)
    if station_code:
        row = conn.execute(
            "SELECT id FROM station_master WHERE station_code=? AND source_name=?",
            (station_code, source_name or ""),
        ).fetchone()
        if row:
            return row["id"]

    # Fallback: match by name + state + city
    row = conn.execute(
        "SELECT id FROM station_master WHERE station_name=? AND state_id=? AND city_id=?",
        (station_name, state_id, city_id),
    ).fetchone()
    if row:
        return row["id"]

    cur = conn.execute(
        """
        INSERT INTO station_master
          (state_id, city_id, station_name, station_code, station_raw,
           operating_agency, latitude, longitude, source_name)
        VALUES (?,?,?,?,?,?,?,?,?)
        """,
        (state_id, city_id, station_name, station_code, station_raw or station_name,
         operating_agency, latitude, longitude, source_name),
    )
    return cur.lastrowid


def update_station_obs_dates(conn: sqlite3.Connection, station_master_id: int) -> None:
    """Recompute first/last obs dates for a station from air_quality_observations."""
    row = conn.execute(
        """
        SELECT MIN(obs_timestamp) AS first_dt, MAX(obs_timestamp) AS last_dt
        FROM air_quality_observations
        WHERE station_master_id=?
        """,
        (station_master_id,),
    ).fetchone()
    if row and row["first_dt"]:
        conn.execute(
            "UPDATE station_master SET first_obs_date=?, last_obs_date=?, updated_at=? WHERE id=?",
            (row["first_dt"], row["last_dt"], format_dt(utcnow_naive()), station_master_id),
        )


# ─── Data source helpers ───────────────────────────────────────────────────────

def get_data_source_id(conn: sqlite3.Connection, name: str) -> Optional[int]:
    row = conn.execute("SELECT id FROM data_sources WHERE name=?", (name,)).fetchone()
    return row["id"] if row else None


def get_all_data_sources(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT * FROM data_sources ORDER BY name").fetchall()
    return [dict(r) for r in rows]


# ─── Ingestion job helpers ────────────────────────────────────────────────────

def create_ingestion_job(
    conn: sqlite3.Connection,
    source_id: Optional[int],
    job_type: str,
    state_filter: Optional[str] = None,
    city_filter: Optional[str] = None,
    station_filter: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> int:
    """Create an ingestion job record and return its id."""
    cur = conn.execute(
        """
        INSERT INTO ingestion_jobs
          (source_id, job_type, state_filter, city_filter, station_filter,
           date_from, date_to, status, started_at)
        VALUES (?,?,?,?,?,?,?,'running',?)
        """,
        (source_id, job_type, state_filter, city_filter, station_filter,
         date_from, date_to, format_dt(utcnow_naive())),
    )
    conn.commit()
    return cur.lastrowid


def finish_ingestion_job(
    conn: sqlite3.Connection,
    job_id: int,
    status: str,
    total_fetched: int,
    new_records: int,
    duplicate_records: int,
    invalid_records: int,
    error_message: str = "",
    checksum: Optional[str] = None,
    file_path: Optional[str] = None,
) -> None:
    conn.execute(
        """
        UPDATE ingestion_jobs
        SET status=?, finished_at=?, total_fetched=?, new_records=?,
            duplicate_records=?, invalid_records=?, error_message=?,
            checksum=?, file_path=?
        WHERE id=?
        """,
        (status, format_dt(utcnow_naive()), total_fetched, new_records,
         duplicate_records, invalid_records, error_message, checksum, file_path, job_id),
    )
    conn.commit()


def get_ingestion_jobs(
    conn: sqlite3.Connection,
    limit: int = 50,
    source_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    if source_id:
        rows = conn.execute(
            "SELECT * FROM ingestion_jobs WHERE source_id=? ORDER BY created_at DESC LIMIT ?",
            (source_id, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM ingestion_jobs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


# ─── Observation helpers (v2) ─────────────────────────────────────────────────

def insert_observation_v2(
    conn: sqlite3.Connection,
    station_master_id: int,
    data_source_id: int,
    pollutant_code: str,
    obs_timestamp: str,
    value_avg: Optional[float],
    value_min: Optional[float] = None,
    value_max: Optional[float] = None,
    value_original: Optional[float] = None,
    unit: Optional[str] = None,
    unit_original: Optional[str] = None,
    obs_timestamp_utc: Optional[str] = None,
    timezone: Optional[str] = "Asia/Kolkata",
    source_type: str = "live",
    ingestion_job_id: Optional[int] = None,
    source_record_id: Optional[str] = None,
    pollutant_raw: Optional[str] = None,
    quality_flag: str = "valid",
) -> Tuple[bool, bool]:
    """
    Insert one v2 observation.
    Returns (inserted: bool, duplicate: bool).
    """
    retrieval_ts = format_dt(utcnow_naive())
    try:
        conn.execute(
            """
            INSERT INTO air_quality_observations
              (station_master_id, data_source_id, pollutant_code, pollutant_raw,
               value_min, value_max, value_avg, value_original,
               unit, unit_original, obs_timestamp, obs_timestamp_utc, timezone,
               retrieval_timestamp, source_record_id, source_type,
               ingestion_job_id, quality_flag)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                station_master_id, data_source_id, pollutant_code, pollutant_raw,
                value_min, value_max, value_avg, value_original,
                unit, unit_original, obs_timestamp, obs_timestamp_utc, timezone,
                retrieval_ts, source_record_id, source_type,
                ingestion_job_id, quality_flag,
            ),
        )
        return True, False
    except sqlite3.IntegrityError:
        return False, True


# ─── Model registry helpers ───────────────────────────────────────────────────

def register_model(
    conn: sqlite3.Connection,
    model_name: str,
    model_type: str,
    pollutant: str,
    scope: str = "global",
    scope_value: Optional[str] = None,
    version: Optional[str] = None,
    file_path: Optional[str] = None,
    forecast_horizon_hours: Optional[int] = None,
    training_start: Optional[str] = None,
    training_end: Optional[str] = None,
    training_records: int = 0,
    test_records: int = 0,
    feature_list: Optional[List[str]] = None,
    hyperparams: Optional[Dict] = None,
    status: str = "trained",
    notes: str = "",
) -> int:
    cur = conn.execute(
        """
        INSERT INTO model_registry
          (model_name, model_type, pollutant, scope, scope_value, version,
           file_path, forecast_horizon_hours, training_start, training_end,
           training_records, test_records, feature_list, hyperparams, status, notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            model_name, model_type, pollutant, scope, scope_value, version,
            file_path, forecast_horizon_hours, training_start, training_end,
            training_records, test_records,
            json.dumps(feature_list or []),
            json.dumps(hyperparams or {}),
            status, notes,
        ),
    )
    return cur.lastrowid


def save_model_evaluation(
    conn: sqlite3.Connection,
    model_id: int,
    eval_type: str,
    n_records: int,
    mae: Optional[float],
    rmse: Optional[float],
    r2: Optional[float],
    mape: Optional[float] = None,
    baseline_mae: Optional[float] = None,
    baseline_rmse: Optional[float] = None,
    improvement_pct: Optional[float] = None,
    eval_period_start: Optional[str] = None,
    eval_period_end: Optional[str] = None,
    per_station_metrics: Optional[Dict] = None,
    per_city_metrics: Optional[Dict] = None,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO model_evaluations
          (model_id, eval_type, eval_period_start, eval_period_end, n_records,
           mae, rmse, r2, mape, baseline_mae, baseline_rmse, improvement_pct,
           per_station_metrics, per_city_metrics)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            model_id, eval_type, eval_period_start, eval_period_end, n_records,
            mae, rmse, r2, mape, baseline_mae, baseline_rmse, improvement_pct,
            json.dumps(per_station_metrics or {}),
            json.dumps(per_city_metrics or {}),
        ),
    )
    return cur.lastrowid


def get_model_registry(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM model_registry ORDER BY trained_at DESC"
    ).fetchall()
    return [dict(r) for r in rows]


def get_model_evaluations(
    conn: sqlite3.Connection, model_id: Optional[int] = None
) -> List[Dict[str, Any]]:
    if model_id:
        rows = conn.execute(
            "SELECT * FROM model_evaluations WHERE model_id=? ORDER BY evaluated_at DESC",
            (model_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM model_evaluations ORDER BY evaluated_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


# ─── Coverage / quality stats ─────────────────────────────────────────────────

def get_coverage_summary(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Return a high-level coverage summary across all v2 observations."""
    summary: Dict[str, Any] = {}
    try:
        summary["total_observations"] = conn.execute(
            "SELECT COUNT(*) FROM air_quality_observations"
        ).fetchone()[0]
        summary["historical_observations"] = conn.execute(
            "SELECT COUNT(*) FROM air_quality_observations WHERE source_type='historical'"
        ).fetchone()[0]
        summary["live_observations"] = conn.execute(
            "SELECT COUNT(*) FROM air_quality_observations WHERE source_type='live'"
        ).fetchone()[0]
        summary["total_stations"] = conn.execute(
            "SELECT COUNT(*) FROM station_master"
        ).fetchone()[0]
        summary["total_cities"] = conn.execute(
            "SELECT COUNT(*) FROM cities"
        ).fetchone()[0]
        summary["total_states"] = conn.execute(
            "SELECT COUNT(*) FROM states WHERE id IN (SELECT state_id FROM cities)"
        ).fetchone()[0]
        summary["distinct_pollutants"] = conn.execute(
            "SELECT COUNT(DISTINCT pollutant_code) FROM air_quality_observations"
        ).fetchone()[0]
        row = conn.execute(
            "SELECT MIN(obs_timestamp), MAX(obs_timestamp) FROM air_quality_observations"
        ).fetchone()
        summary["earliest_obs"] = row[0]
        summary["latest_obs"] = row[1]
        summary["flagged_records"] = conn.execute(
            "SELECT COUNT(*) FROM air_quality_observations WHERE quality_flag != 'valid'"
        ).fetchone()[0]
    except sqlite3.Error as exc:
        logger.error("Coverage summary error: %s", exc)
        summary["error"] = str(exc)
    return summary


def get_station_coverage_df(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Per-station observation counts, date range, pollutant list."""
    rows = conn.execute(
        """
        SELECT
            sm.id AS station_id,
            sm.station_name,
            sm.station_code,
            sm.operating_agency,
            sm.latitude,
            sm.longitude,
            sm.status,
            s.name  AS state_name,
            c.name  AS city_name,
            COUNT(aqo.id)              AS total_obs,
            MIN(aqo.obs_timestamp)     AS first_obs,
            MAX(aqo.obs_timestamp)     AS last_obs,
            GROUP_CONCAT(DISTINCT aqo.pollutant_code) AS pollutants_available
        FROM station_master sm
        LEFT JOIN states  s ON s.id = sm.state_id
        LEFT JOIN cities  c ON c.id = sm.city_id
        LEFT JOIN air_quality_observations aqo ON aqo.station_master_id = sm.id
        GROUP BY sm.id
        ORDER BY total_obs DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def get_data_quality_summary(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Aggregated data quality results by check_category."""
    rows = conn.execute(
        """
        SELECT check_category, result, COUNT(*) AS cnt
        FROM data_quality_results
        GROUP BY check_category, result
        ORDER BY check_category, result
        """
    ).fetchall()
    return [dict(r) for r in rows]
