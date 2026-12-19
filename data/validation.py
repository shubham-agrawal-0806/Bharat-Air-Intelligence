"""
data/validation.py
Validates raw CPCB API records before ingestion.
"""

import logging
from typing import Any, Dict, Optional, Tuple

from config.constants import CPCB_EXPECTED_FIELDS, DQ_VALID, DQ_MISSING, DQ_INVALID
from utils.validators import (
    parse_float,
    parse_datetime,
    normalize_pollutant_id,
    normalize_station_name,
    normalize_city,
    normalize_state,
    validate_pollutant_value,
)

logger = logging.getLogger("data_quality.validation")


def validate_record(raw: Dict[str, Any]) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Validate a single raw CPCB record.

    Returns:
        (is_valid: bool, reason: str, cleaned_record: dict)

    The cleaned_record always contains normalised fields.
    is_valid=False means the record should be stored with a quality flag but
    not used in AQI calculations.
    """
    cleaned: Dict[str, Any] = {}

    # ── Required string fields ─────────────────────────────────────────────
    state = normalize_state(raw.get("state", ""))
    city = normalize_city(raw.get("city", ""))
    station = normalize_station_name(raw.get("station", ""))
    pollutant_raw = str(raw.get("pollutant_id", "")).strip()
    pollutant_id = normalize_pollutant_id(pollutant_raw)

    if not state or not city:
        logger.warning("Record missing state/city: %s", raw)
        return False, "missing_location", raw

    if not station:
        logger.warning("Record missing station: %s", raw)
        return False, "missing_station", raw

    if not pollutant_id:
        logger.warning("Record missing pollutant_id: %s", raw)
        return False, "missing_pollutant", raw

    # ── Parse numeric values ───────────────────────────────────────────────
    # Support both old API names (pollutant_avg) and new names (avg_value)
    avg = parse_float(raw.get("avg_value") or raw.get("pollutant_avg"))
    low = parse_float(raw.get("min_value") or raw.get("pollutant_min"))
    high = parse_float(raw.get("max_value") or raw.get("pollutant_max"))
    # CPCB data.gov.in API returns AQI sub-index values (0-500) without a unit field
    raw_unit = raw.get("pollutant_unit")
    unit = str(raw_unit).strip() if raw_unit else "AQI Sub-Index"
    if not unit:
        unit = "AQI Sub-Index"

    # ── Parse timestamp ────────────────────────────────────────────────────
    source_ts = raw.get("last_update", "")
    parsed_ts = parse_datetime(source_ts)

    # ── Build quality flag ─────────────────────────────────────────────────
    quality_flag = validate_pollutant_value(pollutant_id, avg)

    # ── Build cleaned record ───────────────────────────────────────────────
    cleaned = {
        "state": state,
        "city": city,
        "station": station,
        "pollutant_id": pollutant_id,
        "pollutant_raw": pollutant_raw,
        "pollutant_avg": avg,
        "pollutant_min": low,
        "pollutant_max": high,
        "pollutant_unit": unit,
        "source_timestamp": parsed_ts.strftime("%Y-%m-%d %H:%M:%S") if parsed_ts else str(source_ts),
        "retrieval_timestamp": raw.get("_retrieval_timestamp", ""),
        "quality_flag": quality_flag,
        "country": str(raw.get("country", "India")).strip() or "India",
    }

    # A record is "valid" for analysis when avg is present and clean
    is_valid = quality_flag in (DQ_VALID, "zero")
    reason = quality_flag if not is_valid else "ok"

    return is_valid, reason, cleaned


def validate_batch(records: list) -> Dict[str, Any]:
    """
    Validate a list of raw CPCB records.
    Returns a summary dict and a list of validated records.
    """
    results = {
        "total": len(records),
        "valid": 0,
        "invalid": 0,
        "missing_value": 0,
        "outlier": 0,
        "zero": 0,
        "records": [],
    }

    for raw in records:
        is_valid, reason, cleaned = validate_record(raw)
        cleaned["_validation_passed"] = is_valid
        cleaned["_validation_reason"] = reason
        results["records"].append(cleaned)

        if reason == "ok":
            results["valid"] += 1
        elif reason in ("missing", "missing_value"):
            results["missing_value"] += 1
        elif reason == "suspected_outlier":
            results["outlier"] += 1
        elif reason == "zero":
            results["zero"] += 1
        else:
            results["invalid"] += 1

    return results
