"""
analytics/aqi_calculator.py
CPCB National AQI calculation using official breakpoints.
Only calculates AQI when sufficient valid data is available.
"""

import logging
from typing import Dict, List, Optional, Tuple, Any

from config.constants import AQI_BREAKPOINTS, AQI_CATEGORIES, get_aqi_category

logger = logging.getLogger(__name__)


def _sub_index(pollutant_id: str, concentration: float) -> Optional[float]:
    """
    Calculate the AQI sub-index for a given pollutant and concentration.
    Returns None if the concentration is outside all defined breakpoints.
    """
    pid = pollutant_id.lower().strip()
    breakpoints = AQI_BREAKPOINTS.get(pid)
    if not breakpoints:
        return None

    for (c_lo, c_hi, i_lo, i_hi) in breakpoints:
        if c_lo <= concentration <= c_hi:
            # Linear interpolation
            si = ((i_hi - i_lo) / (c_hi - c_lo)) * (concentration - c_lo) + i_lo
            return round(si, 1)

    # Above the highest breakpoint
    if concentration > breakpoints[-1][1]:
        return 500.0

    return None


def calculate_aqi(
    readings: Dict[str, Optional[float]],
) -> Dict[str, Any]:
    """
    Calculate composite AQI from a dict of {pollutant_id: avg_concentration}.

    Returns:
        {
          "aqi": float | None,
          "category": str,
          "color": str,
          "dominant_pollutant": str | None,
          "sub_indices": {pollutant: sub_index},
          "missing_pollutants": [pollutant names with no data],
          "status": "calculated" | "insufficient_data" | "partial",
          "note": str,
        }
    """
    sub_indices: Dict[str, float] = {}
    missing: List[str] = []
    skipped: List[str] = []

    for pid, conc in readings.items():
        if conc is None:
            missing.append(pid)
            continue
        if conc < 0:
            skipped.append(pid)
            continue
        si = _sub_index(pid, conc)
        if si is not None:
            sub_indices[pid] = si
        else:
            skipped.append(pid)

    if not sub_indices:
        return {
            "aqi": None,
            "category": "Unknown",
            "color": "#808080",
            "dominant_pollutant": None,
            "sub_indices": {},
            "missing_pollutants": missing,
            "status": "insufficient_data",
            "note": "No valid pollutant readings available for AQI calculation.",
        }

    # AQI = maximum sub-index across all available pollutants
    dominant = max(sub_indices, key=lambda k: sub_indices[k])
    aqi_value = sub_indices[dominant]
    cat = get_aqi_category(aqi_value)

    status = "calculated" if not missing else "partial"
    note_parts = []
    if missing:
        note_parts.append(f"Missing data for: {', '.join(missing)}")
    if skipped:
        note_parts.append(f"Skipped invalid readings for: {', '.join(skipped)}")

    return {
        "aqi": round(aqi_value),
        "category": cat["label"],
        "color": cat["color"],
        "text_color": cat.get("text_color", "#ffffff"),
        "dominant_pollutant": dominant,
        "sub_indices": sub_indices,
        "missing_pollutants": missing,
        "status": status,
        "note": "; ".join(note_parts) if note_parts else "AQI calculated from available pollutants.",
    }


def aqi_for_station_latest(latest_df) -> Dict[str, Any]:
    """
    Given a DataFrame of latest observations for one station,
    build an AQI result.
    """
    if latest_df is None or latest_df.empty:
        return calculate_aqi({})

    readings: Dict[str, Optional[float]] = {}
    for _, row in latest_df.iterrows():
        pid = str(row.get("pollutant_id", "")).lower()
        avg = row.get("pollutant_avg")
        if pid:
            import pandas as pd
            readings[pid] = float(avg) if (avg is not None and pd.notna(avg)) else None

    return calculate_aqi(readings)
