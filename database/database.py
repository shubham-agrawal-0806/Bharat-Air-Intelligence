"""
database/database.py
SQLite database access layer for Bharat Air Intelligence.
Provides connection management, schema initialisation, and core CRUD helpers.
"""

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Tuple

from config.settings import DATABASE_PATH

logger = logging.getLogger(__name__)

_SCHEMA_PATH = Path(__file__).parent / "schema.sql"


# ─── Connection Management ────────────────────────────────────────────────────

def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Return a new SQLite connection with row-factory and pragmas set."""
    path = str(db_path or DATABASE_PATH)
    conn = sqlite3.connect(path, timeout=60, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 60000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_connection(db_path: Optional[Path] = None) -> Generator[sqlite3.Connection, None, None]:
    """Context manager that opens, yields, and cleanly closes a connection."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ─── Schema Initialisation ────────────────────────────────────────────────────

def init_database(db_path: Optional[Path] = None) -> bool:
    """
    Create all tables and indices from schema.sql.
    Safe to call multiple times — uses CREATE IF NOT EXISTS.
    Returns True on success.
    """
    path = db_path or DATABASE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)

    if not _SCHEMA_PATH.exists():
        logger.error("Schema file not found: %s", _SCHEMA_PATH)
        return False

    schema_sql = _SCHEMA_PATH.read_text(encoding="utf-8")

    try:
        with db_connection(path) as conn:
            conn.executescript(schema_sql)
        logger.info("Database initialised at %s", path)
        return True
    except sqlite3.Error as exc:
        logger.error("Database initialisation failed: %s", exc)
        return False


# ─── Location helpers ─────────────────────────────────────────────────────────

def get_or_create_location(
    conn: sqlite3.Connection,
    state: str,
    city: str,
    country: str = "India",
) -> int:
    """Return the location id, inserting a new row if needed."""
    row = conn.execute(
        "SELECT id FROM locations WHERE state=? AND city=?", (state, city)
    ).fetchone()
    if row:
        return row["id"]
    cur = conn.execute(
        "INSERT INTO locations (country, state, city) VALUES (?,?,?)",
        (country, state, city),
    )
    return cur.lastrowid


def get_or_create_station(
    conn: sqlite3.Connection,
    location_id: int,
    station_name: str,
    station_raw: str = "",
) -> int:
    """Return the station id, inserting a new row if needed."""
    row = conn.execute(
        "SELECT id FROM stations WHERE location_id=? AND station_name=?",
        (location_id, station_name),
    ).fetchone()
    if row:
        return row["id"]
    cur = conn.execute(
        "INSERT INTO stations (location_id, station_name, station_raw) VALUES (?,?,?)",
        (location_id, station_name, station_raw),
    )
    return cur.lastrowid


# ─── Observation helpers ──────────────────────────────────────────────────────

def insert_observation(
    conn: sqlite3.Connection,
    station_id: int,
    pollutant_id: str,
    pollutant_raw: str,
    pollutant_avg: Optional[float],
    pollutant_min: Optional[float],
    pollutant_max: Optional[float],
    pollutant_unit: str,
    source_timestamp: str,
    retrieval_timestamp: str,
    quality_flag: str = "valid",
    batch_id: Optional[int] = None,
) -> Tuple[bool, bool]:
    """
    Insert one observation.  Silently ignores duplicates (same station,
    pollutant, source_timestamp).
    Returns (inserted: bool, duplicate: bool).
    """
    try:
        conn.execute(
            """
            INSERT INTO observations
              (station_id, pollutant_id, pollutant_raw,
               pollutant_min, pollutant_max, pollutant_avg,
               pollutant_unit, source_timestamp, retrieval_timestamp,
               quality_flag, batch_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                station_id, pollutant_id, pollutant_raw,
                pollutant_min, pollutant_max, pollutant_avg,
                pollutant_unit, source_timestamp, retrieval_timestamp,
                quality_flag, batch_id,
            ),
        )
        return True, False
    except sqlite3.IntegrityError:
        return False, True


# ─── Query helpers ────────────────────────────────────────────────────────────

def fetch_all(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> List[sqlite3.Row]:
    return conn.execute(sql, params).fetchall()


def fetch_one(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> Optional[sqlite3.Row]:
    return conn.execute(sql, params).fetchone()


def get_database_stats(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Return summary statistics for the System Health page."""
    stats: Dict[str, Any] = {}
    try:
        stats["total_observations"] = conn.execute(
            "SELECT COUNT(*) FROM observations"
        ).fetchone()[0]
        stats["total_stations"] = conn.execute(
            "SELECT COUNT(*) FROM stations"
        ).fetchone()[0]
        stats["total_cities"] = conn.execute(
            "SELECT COUNT(DISTINCT city) FROM locations"
        ).fetchone()[0]
        stats["total_states"] = conn.execute(
            "SELECT COUNT(DISTINCT state) FROM locations"
        ).fetchone()[0]
        stats["distinct_pollutants"] = conn.execute(
            "SELECT COUNT(DISTINCT pollutant_id) FROM observations"
        ).fetchone()[0]
        row = conn.execute(
            "SELECT MAX(retrieval_timestamp) FROM observations"
        ).fetchone()
        stats["last_retrieval"] = row[0] if row else None
        row = conn.execute(
            "SELECT MAX(source_timestamp) FROM observations"
        ).fetchone()
        stats["latest_source_ts"] = row[0] if row else None
        stats["db_path"] = str(DATABASE_PATH)
    except sqlite3.Error as exc:
        logger.error("Error fetching DB stats: %s", exc)
        stats["error"] = str(exc)
    return stats


# ─── API Retrieval Log helpers ────────────────────────────────────────────────

def log_retrieval_start(conn: sqlite3.Connection, started_at: str, api_key_masked: str) -> int:
    cur = conn.execute(
        "INSERT INTO api_retrieval_log (started_at, status, api_key_masked) VALUES (?,?,?)",
        (started_at, "running", api_key_masked),
    )
    conn.commit()
    return cur.lastrowid


def log_retrieval_finish(
    conn: sqlite3.Connection,
    batch_id: int,
    finished_at: str,
    status: str,
    total: int,
    new: int,
    duplicates: int,
    error_msg: str = "",
) -> None:
    conn.execute(
        """
        UPDATE api_retrieval_log
        SET finished_at=?, status=?, total_records=?, new_records=?,
            duplicate_records=?, error_message=?
        WHERE id=?
        """,
        (finished_at, status, total, new, duplicates, error_msg, batch_id),
    )
    conn.commit()


def get_latest_retrieval(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    return conn.execute(
        """
        SELECT * FROM api_retrieval_log
        WHERE status IN ('success','partial')
        ORDER BY finished_at DESC LIMIT 1
        """
    ).fetchone()
