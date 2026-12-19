"""
utils/validators.py
Input and data validation helpers for Bharat Air Intelligence.
"""

import re
from datetime import datetime
from typing import Any, Optional

from config.constants import KNOWN_POLLUTANTS, CPCB_DATE_FORMATS


def is_valid_float(value: Any) -> bool:
    """Return True if value can be parsed as a finite float."""
    try:
        f = float(value)
        import math
        return not (math.isnan(f) or math.isinf(f))
    except (TypeError, ValueError):
        return False


def parse_float(value: Any) -> Optional[float]:
    """Parse a value to float; return None if not parseable or not finite."""
    if value is None or str(value).strip() in ("", "NA", "N/A", "null", "None", "-"):
        return None
    try:
        f = float(str(value).strip())
        import math
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except (TypeError, ValueError):
        return None


def parse_datetime(value: Any) -> Optional[datetime]:
    """Parse a date/time string using known CPCB formats; return None on failure."""
    if not value:
        return None
    text = str(value).strip()
    for fmt in CPCB_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def normalize_pollutant_id(raw_id: Any) -> str:
    """Lowercase and strip whitespace from a pollutant identifier."""
    if not raw_id:
        return ""
    return str(raw_id).strip().lower()


def normalize_station_name(name: Any) -> str:
    """Clean up a station name string."""
    if not name:
        return ""
    cleaned = re.sub(r"\s+", " ", str(name).strip())
    return cleaned


def normalize_city(name: Any) -> str:
    """Title-case a city name and strip excess whitespace."""
    if not name:
        return ""
    return re.sub(r"\s+", " ", str(name).strip()).title()


def normalize_state(name: Any) -> str:
    """Title-case a state name."""
    if not name:
        return ""
    return re.sub(r"\s+", " ", str(name).strip()).title()


def is_known_pollutant(pollutant_id: str) -> bool:
    """Return True if the pollutant_id matches a known CPCB pollutant."""
    return normalize_pollutant_id(pollutant_id) in KNOWN_POLLUTANTS


def validate_pollutant_value(
    pollutant_id: str, value: Optional[float]
) -> str:
    """
    Return a data-quality flag for the pollutant value.
    Returns one of: 'valid', 'missing', 'zero', 'negative', 'invalid', 'suspected_outlier'
    """
    from config.constants import DQ_VALID, DQ_MISSING, DQ_ZERO, DQ_NEGATIVE, DQ_OUTLIER, DQ_INVALID

    if value is None:
        return DQ_MISSING
    if value < 0:
        return DQ_NEGATIVE
    if value == 0:
        return DQ_ZERO

    # Simple upper-bound sanity checks
    upper_limits = {
        "pm2.5": 1000,
        "pm10": 1500,
        "no2": 2000,
        "so2": 5000,
        "co": 150,
        "ozone": 2000,
        "nh3": 5000,
        "pb": 20,
    }
    pid = normalize_pollutant_id(pollutant_id)
    limit = upper_limits.get(pid)
    if limit and value > limit:
        return DQ_OUTLIER

    return DQ_VALID
