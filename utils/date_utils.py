"""
utils/date_utils.py
Date and time helpers for Bharat Air Intelligence.
"""

from datetime import datetime, timezone
from typing import Optional

from config.constants import DATETIME_FORMAT, DATE_FORMAT


def utcnow() -> datetime:
    """Return the current UTC time (timezone-aware)."""
    return datetime.now(timezone.utc)


def utcnow_naive() -> datetime:
    """Return the current UTC time without tzinfo (for SQLite compatibility)."""
    return datetime.utcnow()


def format_dt(dt: Optional[datetime]) -> str:
    """Format a datetime to our standard string; return 'N/A' if None."""
    if dt is None:
        return "N/A"
    return dt.strftime(DATETIME_FORMAT)


def format_date(dt: Optional[datetime]) -> str:
    if dt is None:
        return "N/A"
    return dt.strftime(DATE_FORMAT)


def age_minutes(dt: Optional[datetime]) -> Optional[float]:
    """Return how many minutes ago `dt` was (UTC), or None if dt is None."""
    if dt is None:
        return None
    now = datetime.utcnow()
    # Handle both aware and naive datetimes
    if dt.tzinfo is not None:
        now = datetime.now(timezone.utc)
    delta = now - dt
    return delta.total_seconds() / 60


def is_stale(dt: Optional[datetime], threshold_minutes: int = 120) -> bool:
    """Return True if `dt` is older than `threshold_minutes` ago."""
    minutes = age_minutes(dt)
    if minutes is None:
        return True
    return minutes > threshold_minutes


def human_age(dt: Optional[datetime]) -> str:
    """Return a human-readable relative time string."""
    minutes = age_minutes(dt)
    if minutes is None:
        return "unknown"
    minutes = int(minutes)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = hours // 24
    return f"{days} day{'s' if days != 1 else ''} ago"
