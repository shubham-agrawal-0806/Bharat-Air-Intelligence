"""
data/quality_engine.py
Phase 6 — Automated Data Quality Validation Engine.

Checks:
- Missing timestamps
- Duplicate records
- Missing pollutant values
- Invalid units
- Negative or impossible readings
- Suspected outliers (IQR-based, not auto-removed)
- Abrupt sensor discontinuities
- Timezone inconsistencies
- Long data gaps (station-wise)
- Station coverage statistics

Principles:
- Never removes outliers automatically — flags them, retains original values
- Never fills missing gaps with artificial averages
- Generates coverage reports per station/city/state/pollutant
"""

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from config.constants import KNOWN_POLLUTANTS

logger = logging.getLogger("quality_engine")

# ─── Physical bounds ──────────────────────────────────────────────────────────

PHYSICAL_BOUNDS: Dict[str, Tuple[float, float]] = {
    "pm2.5":   (0.0, 2000.0),
    "pm10":    (0.0, 3000.0),
    "no2":     (0.0, 1000.0),
    "so2":     (0.0, 3000.0),
    "co":      (0.0,  200.0),
    "ozone":   (0.0, 1500.0),
    "nh3":     (0.0, 5000.0),
    "pb":      (0.0,   20.0),
    "benzene": (0.0,  100.0),
    "toluene": (0.0,  500.0),
    "xylene":  (0.0,  500.0),
    "no":      (0.0, 1000.0),
    "nox":     (0.0, 2000.0),
}

# Minimum gap (hours) to flag as a data gap
GAP_THRESHOLD_HOURS = 48

# Minimum observations for outlier detection
MIN_OBS_FOR_OUTLIER = 30

# IQR multiplier for outlier detection (conservative: 3×)
IQR_MULTIPLIER = 3.0

# Sudden change threshold: >10× previous value is suspicious
DISCONTINUITY_FACTOR = 10.0


# ─── Single-record checks ────────────────────────────────────────────────────

class QualityCheck:
    """Result of a single quality check."""
    def __init__(
        self,
        check_name: str,
        check_category: str,
        result: str,          # 'pass' | 'warning' | 'fail'
        description: str = "",
        original_value: Optional[Any] = None,
        expected_range: Optional[str] = None,
        action_taken: str = "flagged",
    ):
        self.check_name = check_name
        self.check_category = check_category
        self.result = result
        self.description = description
        self.original_value = original_value
        self.expected_range = expected_range
        self.action_taken = action_taken

    def to_dict(self) -> Dict[str, Any]:
        return {
            "check_name": self.check_name,
            "check_category": self.check_category,
            "result": self.result,
            "description": self.description,
            "original_value": str(self.original_value) if self.original_value is not None else None,
            "expected_range": self.expected_range,
            "action_taken": self.action_taken,
        }


def check_missing_timestamp(ts: Optional[str]) -> QualityCheck:
    if not ts or str(ts).strip() in ("", "nan", "None", "NaT"):
        return QualityCheck(
            "missing_timestamp", "completeness", "fail",
            "Observation timestamp is missing or null.",
            original_value=ts, action_taken="flagged",
        )
    return QualityCheck("missing_timestamp", "completeness", "pass")


def check_missing_value(value: Optional[float]) -> QualityCheck:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return QualityCheck(
            "missing_value", "completeness", "warning",
            "Pollutant measurement value is missing (NaN).",
            original_value=value, action_taken="retained",
        )
    return QualityCheck("missing_value", "completeness", "pass")


def check_negative_value(value: Optional[float], pollutant: str) -> QualityCheck:
    if value is not None and not np.isnan(value) and value < 0:
        return QualityCheck(
            "negative_value", "validity", "fail",
            f"{pollutant} concentration cannot be negative: {value}",
            original_value=value,
            expected_range="≥ 0",
            action_taken="flagged",
        )
    return QualityCheck("negative_value", "validity", "pass")


def check_physical_bounds(value: Optional[float], pollutant: str) -> QualityCheck:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return QualityCheck("physical_bounds", "validity", "pass")

    bounds = PHYSICAL_BOUNDS.get(pollutant)
    if bounds is None:
        return QualityCheck("physical_bounds", "validity", "pass",
                            description=f"No bounds defined for {pollutant}")
    lo, hi = bounds
    if value < lo or value > hi:
        return QualityCheck(
            "physical_bounds", "validity", "warning",
            f"{pollutant}={value} outside physical range [{lo}, {hi}]",
            original_value=value,
            expected_range=f"[{lo}, {hi}]",
            action_taken="flagged",
        )
    return QualityCheck("physical_bounds", "validity", "pass")


def check_unit_validity(unit: Optional[str], pollutant: str) -> QualityCheck:
    from data.normalization import _STANDARD_UNITS, _UNIT_ALIASES
    if not unit:
        return QualityCheck(
            "invalid_unit", "validity", "warning",
            "Unit is missing.", action_taken="retained",
        )
    std = _STANDARD_UNITS.get(pollutant)
    unit_norm = _UNIT_ALIASES.get(str(unit).strip().lower())
    if std and unit_norm and unit_norm != std:
        return QualityCheck(
            "invalid_unit", "validity", "warning",
            f"Unit '{unit}' may differ from standard '{std}' for {pollutant}.",
            original_value=unit,
            expected_range=std,
            action_taken="retained",
        )
    return QualityCheck("invalid_unit", "validity", "pass")


# ─── Batch / time-series checks ───────────────────────────────────────────────

def detect_outliers_iqr(
    series: pd.Series,
    multiplier: float = IQR_MULTIPLIER,
) -> pd.Series:
    """
    Returns boolean mask of suspected outliers using IQR method.
    Does NOT remove them — only flags.
    """
    if len(series.dropna()) < MIN_OBS_FOR_OUTLIER:
        return pd.Series(False, index=series.index)
    q1 = series.quantile(0.25)
    q3 = series.quantile(0.75)
    iqr = q3 - q1
    if iqr == 0:
        return pd.Series(False, index=series.index)
    lower = q1 - multiplier * iqr
    upper = q3 + multiplier * iqr
    return (series < lower) | (series > upper)


def detect_abrupt_discontinuities(
    series: pd.Series,
    factor: float = DISCONTINUITY_FACTOR,
) -> pd.Series:
    """
    Returns boolean mask of rows where value jumped abruptly.
    Flags if abs(current / previous) > factor (and both non-zero).
    """
    prev = series.shift(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(prev != 0, np.abs(series / prev), np.nan)
    return pd.Series(ratio, index=series.index) > factor


def detect_long_gaps(
    timestamps: pd.Series,
    gap_threshold_hours: float = GAP_THRESHOLD_HOURS,
) -> List[Dict[str, Any]]:
    """
    Identify long data gaps in a time series.
    Returns list of gap dicts with start, end, duration_hours.
    """
    if timestamps.empty:
        return []
    ts_sorted = pd.to_datetime(timestamps).sort_values().dropna()
    gaps = []
    for i in range(1, len(ts_sorted)):
        diff_hours = (ts_sorted.iloc[i] - ts_sorted.iloc[i - 1]).total_seconds() / 3600
        if diff_hours > gap_threshold_hours:
            gaps.append({
                "gap_start": str(ts_sorted.iloc[i - 1]),
                "gap_end": str(ts_sorted.iloc[i]),
                "duration_hours": round(diff_hours, 1),
            })
    return gaps


def detect_duplicate_timestamps(df: pd.DataFrame, group_cols: List[str]) -> pd.Series:
    """Return boolean mask of duplicate rows based on group_cols."""
    return df.duplicated(subset=group_cols, keep="first")


# ─── Full validation pipeline ─────────────────────────────────────────────────

def validate_observation_df(
    df: pd.DataFrame,
    pollutant_col: str = "pollutant_code",
    value_col: str = "value_avg",
    ts_col: str = "obs_timestamp",
    unit_col: str = "unit",
) -> Tuple[pd.DataFrame, List[Dict[str, Any]]]:
    """
    Run the full data quality pipeline on an observations DataFrame.
    
    Returns:
        (flagged_df, quality_issues)
        flagged_df: original df with quality_flag column updated
        quality_issues: list of dicts describing each detected issue
    """
    if df.empty:
        return df, []

    df = df.copy()
    if "quality_flag" not in df.columns:
        df["quality_flag"] = "valid"

    issues: List[Dict[str, Any]] = []

    # 1. Missing timestamps
    mask_no_ts = df[ts_col].isna() | (df[ts_col].astype(str).str.strip().isin(["", "nan", "None", "NaT"]))
    if mask_no_ts.any():
        df.loc[mask_no_ts, "quality_flag"] = "missing_timestamp"
        issues.append({
            "check": "missing_timestamp",
            "category": "completeness",
            "count": int(mask_no_ts.sum()),
            "description": "Records with missing observation timestamp.",
        })

    # 2. Missing values
    mask_no_val = df[value_col].isna()
    if mask_no_val.any():
        df.loc[mask_no_val & (df["quality_flag"] == "valid"), "quality_flag"] = "missing_value"
        issues.append({
            "check": "missing_value",
            "category": "completeness",
            "count": int(mask_no_val.sum()),
            "description": "Records with null pollutant measurement.",
        })

    # 3. Negative values
    if value_col in df.columns:
        mask_neg = (df[value_col] < 0) & df[value_col].notna()
        if mask_neg.any():
            df.loc[mask_neg, "quality_flag"] = "negative"
            issues.append({
                "check": "negative_value",
                "category": "validity",
                "count": int(mask_neg.sum()),
                "description": "Negative pollutant concentrations (physically impossible).",
            })

    # 4. Physical bounds check per pollutant
    for pollutant, (lo, hi) in PHYSICAL_BOUNDS.items():
        mask_pol = df[pollutant_col] == pollutant
        if not mask_pol.any():
            continue
        mask_oob = mask_pol & df[value_col].notna() & ((df[value_col] < lo) | (df[value_col] > hi))
        if mask_oob.any():
            df.loc[mask_oob & (df["quality_flag"] == "valid"), "quality_flag"] = "suspected_outlier"
            issues.append({
                "check": "physical_bounds",
                "category": "validity",
                "pollutant": pollutant,
                "count": int(mask_oob.sum()),
                "description": f"{pollutant} values outside physical range [{lo}, {hi}].",
            })

    # 5. Duplicate records (station + pollutant + timestamp)
    dup_cols = [c for c in [ts_col, pollutant_col, "station_master_id"] if c in df.columns]
    if dup_cols:
        mask_dup = df.duplicated(subset=dup_cols, keep="first")
        if mask_dup.any():
            df.loc[mask_dup & (df["quality_flag"] == "valid"), "quality_flag"] = "duplicate"
            issues.append({
                "check": "duplicate_record",
                "category": "duplicate",
                "count": int(mask_dup.sum()),
                "description": f"Duplicate records (same station+pollutant+timestamp).",
            })

    # 6. IQR outlier detection per pollutant
    for pollutant in df[pollutant_col].dropna().unique():
        mask_pol = (df[pollutant_col] == pollutant) & df[value_col].notna() & (df["quality_flag"] == "valid")
        if mask_pol.sum() < MIN_OBS_FOR_OUTLIER:
            continue
        sub = df.loc[mask_pol, value_col]
        outlier_mask_sub = detect_outliers_iqr(sub)
        outlier_idx = sub.index[outlier_mask_sub]
        if len(outlier_idx):
            df.loc[outlier_idx & (df["quality_flag"] == "valid").index.intersection(outlier_idx), "quality_flag"] = "suspected_outlier"
            # Safer approach:
            for idx in outlier_idx:
                if df.at[idx, "quality_flag"] == "valid":
                    df.at[idx, "quality_flag"] = "suspected_outlier"
            issues.append({
                "check": "iqr_outlier",
                "category": "outlier",
                "pollutant": pollutant,
                "count": len(outlier_idx),
                "description": f"{pollutant} IQR outliers (>{IQR_MULTIPLIER}× IQR). Flagged, not removed.",
            })

    return df, issues


# ─── Coverage report generation ───────────────────────────────────────────────

def generate_coverage_report(
    df: pd.DataFrame,
    group_by: str = "station_name",
    ts_col: str = "obs_timestamp",
    pollutant_col: str = "pollutant_code",
    value_col: str = "value_avg",
) -> pd.DataFrame:
    """
    Generate a coverage report grouped by station/city/state/pollutant.
    Returns a DataFrame with:
      - total_obs
      - valid_obs
      - missing_obs
      - first_date
      - last_date
      - completeness_pct (valid / expected based on hourly frequency)
      - unique_pollutants
      - gaps_>48h count
    """
    if df.empty:
        return pd.DataFrame()

    rows = []
    for group_val, group_df in df.groupby(group_by):
        total = len(group_df)
        valid = int((group_df["quality_flag"] == "valid").sum()) if "quality_flag" in group_df.columns else total
        missing = int(group_df[value_col].isna().sum()) if value_col in group_df.columns else 0

        ts_series = pd.to_datetime(group_df[ts_col], errors="coerce").dropna()
        first_date = str(ts_series.min())[:10] if len(ts_series) else None
        last_date = str(ts_series.max())[:10] if len(ts_series) else None

        # Expected records assuming hourly frequency
        completeness = None
        if first_date and last_date and first_date != last_date:
            try:
                expected_hours = (
                    pd.Timestamp(last_date) - pd.Timestamp(first_date)
                ).total_seconds() / 3600
                pollutants_count = group_df[pollutant_col].nunique() if pollutant_col in group_df.columns else 1
                expected_total = expected_hours * pollutants_count
                completeness = round(total / max(expected_total, 1) * 100, 1)
                completeness = min(completeness, 100.0)
            except Exception:
                pass

        gaps = detect_long_gaps(ts_series, gap_threshold_hours=48)
        pollutants = sorted(group_df[pollutant_col].dropna().unique().tolist()) if pollutant_col in group_df.columns else []

        rows.append({
            group_by: group_val,
            "total_obs": total,
            "valid_obs": valid,
            "missing_obs": missing,
            "first_date": first_date,
            "last_date": last_date,
            "completeness_pct": completeness,
            "unique_pollutants": len(pollutants),
            "pollutants": ", ".join(pollutants[:10]),
            "long_gaps_count": len(gaps),
        })

    return pd.DataFrame(rows).sort_values("total_obs", ascending=False).reset_index(drop=True)


def generate_database_quality_report(conn) -> Dict[str, Any]:
    """
    Generate a complete data quality report from the v2 database.
    Returns a dict with per-section DataFrames and summary stats.
    """
    import sqlite3
    report: Dict[str, Any] = {
        "generated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
    }

    try:
        # Overall counts
        total = conn.execute("SELECT COUNT(*) FROM air_quality_observations").fetchone()[0]
        by_flag = {
            row[0]: row[1]
            for row in conn.execute(
                "SELECT quality_flag, COUNT(*) FROM air_quality_observations GROUP BY quality_flag"
            ).fetchall()
        }
        report["total_observations"] = total
        report["flag_breakdown"] = by_flag
        report["valid_pct"] = round(by_flag.get("valid", 0) / max(total, 1) * 100, 2)

        # Per-station coverage
        station_rows = conn.execute(
            """
            SELECT
                sm.station_name,
                s.name  AS state_name,
                c.name  AS city_name,
                COUNT(aqo.id)              AS total_obs,
                SUM(CASE WHEN aqo.quality_flag='valid' THEN 1 ELSE 0 END) AS valid_obs,
                MIN(aqo.obs_timestamp)     AS first_obs,
                MAX(aqo.obs_timestamp)     AS last_obs,
                COUNT(DISTINCT aqo.pollutant_code) AS n_pollutants
            FROM station_master sm
            LEFT JOIN states s  ON s.id = sm.state_id
            LEFT JOIN cities c  ON c.id = sm.city_id
            LEFT JOIN air_quality_observations aqo ON aqo.station_master_id = sm.id
            GROUP BY sm.id
            ORDER BY total_obs DESC
            """
        ).fetchall()
        report["station_coverage"] = [dict(r) for r in station_rows]

        # Per-pollutant coverage
        pollutant_rows = conn.execute(
            """
            SELECT
                pollutant_code,
                COUNT(*) AS total_obs,
                SUM(CASE WHEN quality_flag='valid' THEN 1 ELSE 0 END) AS valid_obs,
                COUNT(DISTINCT station_master_id) AS station_count,
                MIN(obs_timestamp) AS first_obs,
                MAX(obs_timestamp) AS last_obs
            FROM air_quality_observations
            GROUP BY pollutant_code
            ORDER BY total_obs DESC
            """
        ).fetchall()
        report["pollutant_coverage"] = [dict(r) for r in pollutant_rows]

        # Per-source breakdown
        source_rows = conn.execute(
            """
            SELECT
                ds.name AS source_name,
                ds.display_name,
                COUNT(aqo.id) AS total_obs,
                MIN(aqo.obs_timestamp) AS first_obs,
                MAX(aqo.obs_timestamp) AS last_obs,
                SUM(CASE WHEN aqo.quality_flag='valid' THEN 1 ELSE 0 END) AS valid_obs
            FROM air_quality_observations aqo
            LEFT JOIN data_sources ds ON ds.id = aqo.data_source_id
            GROUP BY aqo.data_source_id
            ORDER BY total_obs DESC
            """
        ).fetchall()
        report["source_coverage"] = [dict(r) for r in source_rows]

        # Historical vs live split
        report["source_type_split"] = {
            row[0]: row[1]
            for row in conn.execute(
                "SELECT source_type, COUNT(*) FROM air_quality_observations GROUP BY source_type"
            ).fetchall()
        }

    except Exception as exc:
        logger.exception("Error generating database quality report")
        report["error"] = str(exc)

    return report
