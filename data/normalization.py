"""
data/normalization.py
Phase 4 — Data Normalization Pipeline.

Provides:
- Pollutant identifier normalization (various API spellings → standard codes)
- Unit normalization (various unit strings → standard units)
- Value unit conversion (with explicit documentation of method)
- Station name normalization
- City/state name normalization
- Timestamp normalization to UTC retaining original timezone
"""

import logging
import re
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger("normalization")

# ─── Pollutant ID normalization ───────────────────────────────────────────────

_POLLUTANT_ALIASES: Dict[str, str] = {
    # PM2.5
    "pm2.5": "pm2.5",
    "pm25": "pm2.5",
    "pm 2.5": "pm2.5",
    "fine particulate matter": "pm2.5",
    "pm2_5": "pm2.5",
    # PM10
    "pm10": "pm10",
    "pm 10": "pm10",
    "coarse particulate matter": "pm10",
    # NO2
    "no2": "no2",
    "nitrogen dioxide": "no2",
    "no₂": "no2",
    "nitrogen_dioxide": "no2",
    # SO2
    "so2": "so2",
    "sulphur dioxide": "so2",
    "sulfur dioxide": "so2",
    "so₂": "so2",
    "sulfur_dioxide": "so2",
    # CO
    "co": "co",
    "carbon monoxide": "co",
    "carbon_monoxide": "co",
    # Ozone
    "ozone": "ozone",
    "o3": "ozone",
    "o₃": "ozone",
    "ground-level ozone": "ozone",
    # NH3
    "nh3": "nh3",
    "nh₃": "nh3",
    "ammonia": "nh3",
    # NO
    "no": "no",
    "nitric oxide": "no",
    "nitric_oxide": "no",
    # NOx
    "nox": "nox",
    "nitrogen oxides": "nox",
    "nitrogen_oxides": "nox",
    # Lead
    "pb": "pb",
    "lead": "pb",
    # Benzene / Toluene / Xylene
    "benzene": "benzene",
    "toluene": "toluene",
    "xylene": "xylene",
}

def normalize_pollutant_id(raw: str) -> Optional[str]:
    """
    Normalize a raw pollutant identifier string to a standard lower-case code.
    Returns None if unrecognized.
    """
    if not raw:
        return None
    cleaned = raw.strip().lower()
    if cleaned in _POLLUTANT_ALIASES:
        return _POLLUTANT_ALIASES[cleaned]
    # Try without whitespace
    no_space = cleaned.replace(" ", "").replace("-", "").replace("_", "")
    for alias, norm in _POLLUTANT_ALIASES.items():
        if alias.replace(" ", "").replace("-", "").replace("_", "") == no_space:
            return norm
    return None


# ─── Unit normalization ───────────────────────────────────────────────────────

_STANDARD_UNITS: Dict[str, str] = {
    "pm2.5":  "µg/m³",
    "pm10":   "µg/m³",
    "no2":    "µg/m³",
    "so2":    "µg/m³",
    "co":     "mg/m³",
    "ozone":  "µg/m³",
    "nh3":    "µg/m³",
    "pb":     "µg/m³",
    "benzene":"µg/m³",
    "toluene":"µg/m³",
    "xylene": "µg/m³",
    "no":     "µg/m³",
    "nox":    "µg/m³",
}

_UNIT_ALIASES: Dict[str, str] = {
    "µg/m³": "µg/m³",
    "ug/m3": "µg/m³",
    "ug/m³": "µg/m³",
    "µg/m3": "µg/m³",
    "micrograms/m3": "µg/m³",
    "micrograms per cubic meter": "µg/m³",
    "µg m-3": "µg/m³",
    "mg/m³": "mg/m³",
    "mg/m3": "mg/m³",
    "milligrams/m3": "mg/m³",
    "ppm": "ppm",
    "ppb": "ppb",
}

def normalize_unit(pollutant_code: Optional[str], raw_unit: Optional[str] = None) -> str:
    """
    Return the standard unit for a pollutant.
    If raw_unit is provided and recognized, it is returned normalized.
    """
    if pollutant_code and pollutant_code in _STANDARD_UNITS:
        return _STANDARD_UNITS[pollutant_code]
    if raw_unit:
        cleaned = str(raw_unit).strip().lower()
        if cleaned in _UNIT_ALIASES:
            return _UNIT_ALIASES[cleaned]
    return raw_unit or "µg/m³"


# ─── Unit conversion ──────────────────────────────────────────────────────────

def convert_unit(
    value: float,
    from_unit: str,
    to_unit: str,
    pollutant: Optional[str] = None,
) -> Tuple[Optional[float], str]:
    """
    Convert a pollutant value between units where the conversion is known.
    Returns (converted_value, conversion_note).
    Returns (None, error_note) if conversion is unknown or unsafe.

    Currently supported:
    - ppm → µg/m³ for CO (1 ppm CO ≈ 1145 µg/m³ at 25°C, 1 atm)
    - ppb → µg/m³ for NO2 (1 ppb NO2 ≈ 1.88 µg/m³ at 25°C, 1 atm)
    - ppb → µg/m³ for SO2 (1 ppb SO2 ≈ 2.62 µg/m³ at 25°C, 1 atm)
    - ppb → µg/m³ for O3  (1 ppb O3  ≈ 1.96 µg/m³ at 25°C, 1 atm)
    - mg/m³ → µg/m³ (multiply by 1000)
    - µg/m³ → mg/m³ (divide by 1000)
    """
    from_u = str(from_unit).strip().lower()
    to_u = str(to_unit).strip().lower()

    if from_u == to_u:
        return value, "no_conversion_needed"

    # mg/m³ ↔ µg/m³
    from_norm = _UNIT_ALIASES.get(from_u, from_u)
    to_norm = _UNIT_ALIASES.get(to_u, to_u)

    if from_norm == "mg/m³" and to_norm == "µg/m³":
        return value * 1000.0, "mg/m³→µg/m³ ×1000"
    if from_norm == "µg/m³" and to_norm == "mg/m³":
        return value / 1000.0, "µg/m³→mg/m³ ÷1000"

    # ppm / ppb conversions (25°C, 1 atm approximations)
    _PPM_TO_UGM3 = {"co": 1145.0, "no": 1230.0}
    _PPB_TO_UGM3 = {"co": 1.145, "no2": 1.88, "so2": 2.62, "ozone": 1.96, "nh3": 0.70, "no": 1.23, "nox": 1.91}

    if from_norm == "ppm" and pollutant in _PPM_TO_UGM3:
        factor = _PPM_TO_UGM3[pollutant]
        ugm3_val = value * factor
        if to_norm == "µg/m³":
            return ugm3_val, f"ppm→µg/m³ ×{factor} (25°C,1atm,{pollutant})"
        if to_norm == "mg/m³":
            return ugm3_val / 1000.0, f"ppm→mg/m³ ×{factor}/1000 (25°C,1atm,{pollutant})"

    if from_norm == "ppb" and pollutant in _PPB_TO_UGM3:
        factor = _PPB_TO_UGM3[pollutant]
        ugm3_val = value * factor
        if to_norm == "µg/m³":
            return ugm3_val, f"ppb→µg/m³ ×{factor} (25°C,1atm,{pollutant})"
        if to_norm == "mg/m³":
            return ugm3_val / 1000.0, f"ppb→mg/m³ ×{factor}/1000 (25°C,1atm,{pollutant})"

    return None, f"Unknown conversion: {from_unit} → {to_unit} for {pollutant}"


def normalize_value(
    value: float,
    from_unit: Optional[str],
    pollutant_code: Optional[str],
) -> Tuple[float, str]:
    """
    Convert value to the standard unit for the pollutant.
    Returns (normalized_value, standard_unit).
    If conversion is unknown, returns original value with original unit.
    """
    std_unit = normalize_unit(pollutant_code, from_unit)
    if from_unit is None:
        return value, std_unit

    from_norm = _UNIT_ALIASES.get(str(from_unit).strip().lower(), str(from_unit).strip().lower())
    to_norm = _UNIT_ALIASES.get(std_unit, std_unit)

    if from_norm == to_norm:
        return value, std_unit

    converted, note = convert_unit(value, from_norm, to_norm, pollutant_code)
    if converted is not None:
        return converted, std_unit

    # Cannot convert — return as-is with original unit (do not silently convert)
    logger.warning(
        "Cannot convert unit for %s: %s → %s. Returning original value.",
        pollutant_code, from_unit, std_unit,
    )
    return value, str(from_unit)


# ─── Timestamp normalization ──────────────────────────────────────────────────

_IST_OFFSET = timedelta(hours=5, minutes=30)

def to_utc(ts_str: str, source_tz: str = "Asia/Kolkata") -> Optional[str]:
    """
    Convert a timestamp string to UTC ISO format.
    Assumes IST (UTC+5:30) if source_tz is 'Asia/Kolkata' and no pytz available.
    Returns None on parse failure.
    """
    if not ts_str:
        return None

    cleaned_ts = str(ts_str).strip()

    # Parse in common formats (try the full cleaned string directly)
    for fmt in [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%Y-%m-%d %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S+05:30",
    ]:
        try:
            dt = datetime.strptime(cleaned_ts, fmt)
            # Apply IST offset
            if source_tz == "Asia/Kolkata":
                dt_utc = dt - _IST_OFFSET
            else:
                dt_utc = dt  # treat as UTC if unknown
            return dt_utc.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return None


def normalize_timestamp(
    ts_str: str,
    source_tz: str = "Asia/Kolkata",
) -> Tuple[str, Optional[str]]:
    """
    Returns (original_ts_cleaned, utc_ts).
    Retains original timestamp in its original timezone.
    """
    cleaned = str(ts_str).strip()
    utc = to_utc(cleaned, source_tz)
    return cleaned, utc


# ─── City / State name normalization ─────────────────────────────────────────

_STATE_ALIASES: Dict[str, str] = {
    "uttarakhand": "Uttarakhand",
    "uttaranchal": "Uttarakhand",
    "jammu & kashmir": "Jammu and Kashmir",
    "jammu and kashmir": "Jammu and Kashmir",
    "j&k": "Jammu and Kashmir",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "nct of delhi": "Delhi",
    "andaman & nicobar islands": "Andaman and Nicobar Islands",
    "andaman and nicobar islands": "Andaman and Nicobar Islands",
    "dadra & nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",
    "daman & diu": "Dadra and Nagar Haveli and Daman and Diu",
    "dadra and nagar haveli and daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
    "orissa": "Odisha",
    "odisha": "Odisha",
    "pondicherry": "Puducherry",
    "puducherry": "Puducherry",
    "telangana": "Telangana",
    "andhra pradesh": "Andhra Pradesh",
    "arunachal pradesh": "Arunachal Pradesh",
    "assam": "Assam",
    "bihar": "Bihar",
    "chandigarh": "Chandigarh",
    "chhattisgarh": "Chhattisgarh",
    "goa": "Goa",
    "gujarat": "Gujarat",
    "haryana": "Haryana",
    "himachal pradesh": "Himachal Pradesh",
    "jharkhand": "Jharkhand",
    "karnataka": "Karnataka",
    "kerala": "Kerala",
    "ladakh": "Ladakh",
    "lakshadweep": "Lakshadweep",
    "madhya pradesh": "Madhya Pradesh",
    "maharashtra": "Maharashtra",
    "manipur": "Manipur",
    "meghalaya": "Meghalaya",
    "mizoram": "Mizoram",
    "nagaland": "Nagaland",
    "punjab": "Punjab",
    "rajasthan": "Rajasthan",
    "sikkim": "Sikkim",
    "tamil nadu": "Tamil Nadu",
    "tripura": "Tripura",
    "uttar pradesh": "Uttar Pradesh",
    "west bengal": "West Bengal",
}


def normalize_state_name(raw: str) -> str:
    """Return canonical state/UT name, or title-cased raw value as fallback."""
    if not raw:
        return "Unknown"
    lower = raw.strip().lower()
    return _STATE_ALIASES.get(lower, raw.strip().title())


def normalize_city_name(raw: str) -> str:
    """Return title-cased city name with basic cleanup."""
    if not raw:
        return "Unknown"
    return re.sub(r"\s+", " ", raw.strip()).title()


def normalize_station_name(raw: str) -> str:
    """Return cleaned station name, preserving meaningful capitalization."""
    if not raw:
        return "Unknown Station"
    # Remove excess whitespace, strip
    cleaned = re.sub(r"\s+", " ", raw.strip())
    return cleaned
