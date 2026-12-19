"""
data/export.py
CSV, JSON and other export helpers.
"""

import io
import json
import logging
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    """Return a UTF-8 BOM CSV for download."""
    return df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")


def to_json_bytes(df: pd.DataFrame) -> bytes:
    """Return JSON bytes (orient=records)."""
    return df.to_json(orient="records", date_format="iso", force_ascii=False).encode("utf-8")


def build_export_filename(prefix: str, ext: str) -> str:
    from utils.date_utils import utcnow_naive
    ts = utcnow_naive().strftime("%Y%m%d_%H%M")
    return f"{prefix}_{ts}.{ext}"
