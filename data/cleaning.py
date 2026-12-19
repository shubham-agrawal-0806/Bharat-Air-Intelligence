"""
data/cleaning.py
Data cleaning and normalisation for raw CPCB observations.
Flags suspicious readings; never silently converts missing to zero.
"""

import logging
from typing import Any, Dict, List

import pandas as pd
import numpy as np

from config.constants import KNOWN_POLLUTANTS, DQ_VALID, DQ_OUTLIER, DQ_MISSING

logger = logging.getLogger("data_quality.cleaning")

# Reasonable upper percentile threshold for outlier detection
_OUTLIER_MULTIPLIER = 5.0  # > 5× the 95th-percentile value is flagged


def clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Apply standard cleaning steps to a DataFrame of observations.
    Preserves original data; adds _cleaned_* columns where values were modified.
    """
    if df.empty:
        return df

    df = df.copy()

    # 1. Strip leading/trailing whitespace from string columns
    str_cols = df.select_dtypes(include="object").columns
    for col in str_cols:
        df[col] = df[col].str.strip() if hasattr(df[col], "str") else df[col]

    # 2. Ensure numeric columns are numeric (coerce errors to NaN)
    for col in ("pollutant_avg", "pollutant_min", "pollutant_max"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # 3. Normalise timestamps (use dayfirst=True for CPCB format dd-mm-yyyy)
    if "source_timestamp" in df.columns:
        df["source_timestamp"] = pd.to_datetime(
            df["source_timestamp"], errors="coerce", dayfirst=True
        ).dt.strftime("%Y-%m-%d %H:%M:%S")

    # 4. Consistency check: min <= avg <= max (flag inconsistent rows)
    if all(c in df.columns for c in ("pollutant_min", "pollutant_avg", "pollutant_max")):
        inconsistent = (
            df["pollutant_min"].notna()
            & df["pollutant_max"].notna()
            & df["pollutant_avg"].notna()
            & (
                (df["pollutant_min"] > df["pollutant_avg"])
                | (df["pollutant_avg"] > df["pollutant_max"])
            )
        )
        if inconsistent.any():
            n = inconsistent.sum()
            logger.warning("Found %d rows where min/avg/max are inconsistent", n)
            df.loc[inconsistent, "quality_flag"] = "inconsistent"

    # 5. Per-pollutant outlier detection using IQR within the DataFrame
    if "pollutant_id" in df.columns and "pollutant_avg" in df.columns:
        for pid, grp in df.groupby("pollutant_id"):
            vals = grp["pollutant_avg"].dropna()
            if len(vals) < 10:
                continue
            q95 = vals.quantile(0.95)
            upper_fence = q95 * _OUTLIER_MULTIPLIER
            outlier_mask = (df["pollutant_id"] == pid) & (df["pollutant_avg"] > upper_fence)
            n_outliers = outlier_mask.sum()
            if n_outliers:
                logger.info(
                    "Flagging %d outliers for pollutant=%s (threshold=%.2f)",
                    n_outliers, pid, upper_fence,
                )
                df.loc[
                    outlier_mask & (df["quality_flag"] == DQ_VALID),
                    "quality_flag",
                ] = DQ_OUTLIER

    return df


def remove_duplicates_df(df: pd.DataFrame) -> pd.DataFrame:
    """
    Remove duplicate rows based on station, pollutant, and source timestamp.
    Returns the deduplicated DataFrame.
    """
    before = len(df)
    key_cols = ["station", "pollutant_id", "source_timestamp"]
    available_keys = [c for c in key_cols if c in df.columns]
    if not available_keys:
        return df
    df = df.drop_duplicates(subset=available_keys, keep="first")
    removed = before - len(df)
    if removed:
        logger.info("Removed %d duplicate rows", removed)
    return df


def summarise_quality(df: pd.DataFrame) -> Dict[str, Any]:
    """Return a data-quality summary dictionary for display."""
    if df.empty:
        return {"total": 0, "valid": 0, "issues": {}}

    total = len(df)
    summary: Dict[str, Any] = {"total": total}

    if "quality_flag" in df.columns:
        counts = df["quality_flag"].value_counts().to_dict()
        summary["flag_counts"] = counts
        summary["valid"] = counts.get(DQ_VALID, 0)
        summary["valid_pct"] = round(100 * summary["valid"] / total, 1) if total else 0
    else:
        summary["valid"] = total

    if "pollutant_avg" in df.columns:
        summary["missing_avg"] = int(df["pollutant_avg"].isna().sum())
        summary["missing_avg_pct"] = round(
            100 * summary["missing_avg"] / total, 1
        )

    if "source_timestamp" in df.columns:
        summary["missing_ts"] = int(df["source_timestamp"].isna().sum())

    return summary
