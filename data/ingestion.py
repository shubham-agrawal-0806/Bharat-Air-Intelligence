"""
data/ingestion.py
Orchestrates the full data collection pipeline:
  CPCB API → validation → cleaning → database storage.
"""

import logging
from datetime import datetime
from typing import Dict, Any, Optional

from integrations.cpcb_client import CPCBClient
from data.validation import validate_batch
from data.cleaning import clean_dataframe, remove_duplicates_df
from database.database import (
    db_connection,
    get_or_create_location,
    get_or_create_station,
    insert_observation,
    log_retrieval_start,
    log_retrieval_finish,
)
from config.settings import masked_key, CPCB_API_KEY
from utils.date_utils import utcnow_naive, format_dt
import pandas as pd

logger = logging.getLogger(__name__)


class IngestionResult:
    """Holds the outcome of one ingestion run."""

    def __init__(self):
        self.started_at: Optional[datetime] = None
        self.finished_at: Optional[datetime] = None
        self.total_fetched: int = 0
        self.total_validated: int = 0
        self.new_records: int = 0
        self.duplicate_records: int = 0
        self.invalid_records: int = 0
        self.error: str = ""
        self.batch_id: Optional[int] = None
        self.status: str = "not_started"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "started_at": format_dt(self.started_at),
            "finished_at": format_dt(self.finished_at),
            "total_fetched": self.total_fetched,
            "total_validated": self.total_validated,
            "new_records": self.new_records,
            "duplicate_records": self.duplicate_records,
            "invalid_records": self.invalid_records,
            "error": self.error,
            "status": self.status,
            "batch_id": self.batch_id,
        }


def run_ingestion(
    state: Optional[str] = None,
    city: Optional[str] = None,
) -> IngestionResult:
    """
    Run one full ingestion cycle.
    Fetches from CPCB API, validates, cleans, and stores in SQLite.
    Returns an IngestionResult with detailed counts.
    """
    result = IngestionResult()
    result.started_at = utcnow_naive()
    result.status = "running"

    logger.info("Starting CPCB ingestion run (state=%s, city=%s)", state, city)

    # ── 1. Fetch from API ──────────────────────────────────────────────────
    client = CPCBClient()
    raw_records, fetch_error, total_fetched = client.fetch_all_records(state=state, city=city)
    client.close()

    result.total_fetched = total_fetched

    if fetch_error and not raw_records:
        result.error = fetch_error
        result.status = "failed"
        result.finished_at = utcnow_naive()
        logger.error("Ingestion failed: %s", fetch_error)
        _log_retrieval(result)
        return result

    if fetch_error:
        result.error = fetch_error  # partial — some records fetched
        logger.warning("Partial fetch: %s", fetch_error)

    # ── 2. Validate ────────────────────────────────────────────────────────
    validation_summary = validate_batch(raw_records)
    cleaned_records = validation_summary["records"]
    result.total_validated = validation_summary["valid"]
    result.invalid_records = (
        validation_summary["invalid"]
        + validation_summary["missing_value"]
    )

    # ── 3. Convert to DataFrame and clean ─────────────────────────────────
    df = pd.DataFrame(cleaned_records)
    if df.empty:
        result.status = "success" if not fetch_error else "partial"
        result.finished_at = utcnow_naive()
        logger.info("No records to store after validation.")
        _log_retrieval(result)
        return result

    df = clean_dataframe(df)
    df = remove_duplicates_df(df)

    # ── 4. Store in database ───────────────────────────────────────────────
    new_count = 0
    dup_count = 0

    with db_connection() as conn:
        # Create a batch log entry
        batch_id = log_retrieval_start(
            conn,
            format_dt(result.started_at),
            masked_key(CPCB_API_KEY),
        )
        result.batch_id = batch_id

        for _, row in df.iterrows():
            try:
                loc_id = get_or_create_location(
                    conn,
                    state=str(row.get("state", "")),
                    city=str(row.get("city", "")),
                    country=str(row.get("country", "India")),
                )
                station_id = get_or_create_station(
                    conn,
                    location_id=loc_id,
                    station_name=str(row.get("station", "")),
                    station_raw=str(row.get("station", "")),
                )
                inserted, is_dup = insert_observation(
                    conn,
                    station_id=station_id,
                    pollutant_id=str(row.get("pollutant_id", "")),
                    pollutant_raw=str(row.get("pollutant_raw", "")),
                    pollutant_avg=row.get("pollutant_avg") if pd.notna(row.get("pollutant_avg")) else None,
                    pollutant_min=row.get("pollutant_min") if pd.notna(row.get("pollutant_min")) else None,
                    pollutant_max=row.get("pollutant_max") if pd.notna(row.get("pollutant_max")) else None,
                    pollutant_unit=str(row.get("pollutant_unit", "")),
                    source_timestamp=str(row.get("source_timestamp", "")),
                    retrieval_timestamp=str(row.get("retrieval_timestamp", format_dt(result.started_at))),
                    quality_flag=str(row.get("quality_flag", "valid")),
                    batch_id=batch_id,
                )
                if inserted:
                    new_count += 1
                elif is_dup:
                    dup_count += 1
            except Exception as exc:
                logger.error("Failed to store record: %s | Error: %s", dict(row), exc)

        result.new_records = new_count
        result.duplicate_records = dup_count

        # Update the batch log
        status = "success" if not fetch_error else "partial"
        log_retrieval_finish(
            conn,
            batch_id,
            format_dt(utcnow_naive()),
            status,
            total_fetched,
            new_count,
            dup_count,
            result.error,
        )

    result.status = "success" if not fetch_error else "partial"
    result.finished_at = utcnow_naive()

    logger.info(
        "Ingestion complete: fetched=%d, new=%d, duplicates=%d, invalid=%d",
        total_fetched, new_count, dup_count, result.invalid_records,
    )
    return result


def _log_retrieval(result: IngestionResult):
    """Log a failed/empty retrieval batch."""
    try:
        with db_connection() as conn:
            bid = log_retrieval_start(
                conn,
                format_dt(result.started_at),
                masked_key(CPCB_API_KEY),
            )
            log_retrieval_finish(
                conn,
                bid,
                format_dt(result.finished_at or utcnow_naive()),
                result.status,
                result.total_fetched,
                result.new_records,
                result.duplicate_records,
                result.error,
            )
            result.batch_id = bid
    except Exception as exc:
        logger.error("Could not log retrieval batch: %s", exc)
