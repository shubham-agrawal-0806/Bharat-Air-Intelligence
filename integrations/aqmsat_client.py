"""
integrations/aqmsat_client.py
India Air Quality Portal (airquality.aqmsat.com) API client.

Attribution: Central Pollution Control Board (CPCB), National AQI bulletin
and CAAQMS data; analysis by EnviroCatalysts, India Air Quality Portal.
Source: https://airquality.aqmsat.com
Licence: Data from CPCB / data.gov.in (NDSAP); portal analysis by EnviroCatalysts.

Working endpoints (discovered via JS source analysis):
  GET /api/cities                             → list of 342 cities with bulletin dates
  GET /api/city/days?city=NAME                → daily AQI from 2015-05-01
  GET /api/city/monthly?city=NAME&pollutant=P → monthly city-average pollutant values
  GET /api/hourly/stations?state=S&city=C     → list of station names for city
  GET /api/hourly/raw?state=S&city=C&pollutant=P&station=NAME&from=YYYY-MM-DD&to=YYYY-MM-DD
                                              → hourly station readings (up to 1 year)
  GET /api/city/levels?city=X&pollutant=P&window=7d|30d → recent averages

NOT using:
  OpenAQ v2 (retired 2025-01-31, HTTP 410)
  OpenAQ v3 (requires API key — excluded per project constraints)
"""

import json
import logging
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import requests

from config.settings import API_TIMEOUT, API_MAX_RETRIES, API_RETRY_BACKOFF

logger = logging.getLogger("aqmsat")

BASE_URL = "https://airquality.aqmsat.com"
SOURCE_NAME = "AQMSAT_INDIA_AQ_PORTAL"
ATTRIBUTION = (
    "Source: Central Pollution Control Board (CPCB), National AQI bulletin "
    "and CAAQMS data; analysis by EnviroCatalysts, India Air Quality Portal."
)
LICENCE = "CPCB data via NDSAP; portal analysis by EnviroCatalysts"

SUPPORTED_POLLUTANTS = ["PM2.5", "PM10", "NO2", "SO2", "CO", "O3"]

_SESSION: Optional[requests.Session] = None


def _get_session() -> requests.Session:
    global _SESSION
    if _SESSION is None:
        _SESSION = requests.Session()
        _SESSION.headers.update({
            "User-Agent": "BharatAirIntelligence/2.0 (environmental-research; contact via github)",
            "Accept": "application/json",
            "Referer": "https://airquality.aqmsat.com/",
        })
    return _SESSION


def _get(
    path: str,
    params: Optional[Dict] = None,
    timeout: int = API_TIMEOUT,
    max_retries: int = API_MAX_RETRIES,
    backoff: int = API_RETRY_BACKOFF,
) -> Tuple[int, Any, str]:
    """
    GET request with retry and exponential backoff.
    Returns (status_code, parsed_json_or_text, error_message).
    """
    url = BASE_URL + path
    session = _get_session()
    last_error = ""

    for attempt in range(max_retries + 1):
        try:
            resp = session.get(url, params=params or {}, timeout=timeout)
            if resp.status_code == 200:
                try:
                    return 200, resp.json(), ""
                except Exception:
                    return 200, resp.text, ""
            elif resp.status_code in (429, 502, 503, 504, 530):
                wait = backoff * (2 ** attempt)
                last_error = f"HTTP {resp.status_code}"
                logger.warning(
                    "AQMSAT %s → %s, retry in %ds (%d/%d)",
                    path, resp.status_code, wait, attempt + 1, max_retries,
                )
                time.sleep(wait)
            else:
                return resp.status_code, None, f"HTTP {resp.status_code}"
        except requests.exceptions.Timeout:
            wait = backoff * (2 ** attempt)
            last_error = f"Timeout after {timeout}s"
            logger.warning("AQMSAT %s timeout — retry in %ds (%d/%d)", path, wait, attempt + 1, max_retries)
            time.sleep(wait)
        except requests.exceptions.ConnectionError as exc:
            wait = backoff * (2 ** attempt)
            last_error = str(exc)
            logger.warning("AQMSAT %s connection error — retry in %ds", path, wait)
            time.sleep(wait)
        except Exception as exc:
            return 0, None, str(exc)

    return 0, None, f"All {max_retries + 1} attempts failed: {last_error}"


# ─── City list ────────────────────────────────────────────────────────────────

def fetch_city_list() -> Tuple[List[Dict[str, Any]], str]:
    """
    Fetch the full list of 342 Indian cities with bulletin date ranges.
    Returns (city_list, error_message).
    
    Each city dict:
      {"city": "Agra", "state": "Uttar Pradesh",
       "bulletin": {"from": "2015-05-01", "to": "2026-12-16"},
       "pollutants": ["PM2.5", "PM10", "NO2", "SO2", "CO", "O3"],
       "hourly": {"state": "...", "city": "..."}}
    """
    status, data, err = _get("/api/cities")
    if err or status != 200:
        return [], err or f"HTTP {status}"
    if not isinstance(data, dict):
        return [], "Unexpected response format"
    return data.get("cities", []), ""


# ─── Daily AQI ────────────────────────────────────────────────────────────────

def fetch_daily_aqi(city: str) -> Tuple[List[Dict[str, Any]], str]:
    """
    Fetch complete daily AQI series for a city (from 2015-05-01 for most cities).
    Returns (records_list, error_message).
    
    Each record: {"date": "YYYY-MM-DD", "aqi": int, "category": str,
                  "dominant_pollutant": str, "station_fraction": str_or_null}
    """
    status, data, err = _get("/api/city/days", {"city": city})
    if err or status != 200:
        return [], err or f"HTTP {status}"
    if not isinstance(data, dict):
        return [], "Unexpected response"

    raw_days = data.get("days", [])
    state = data.get("state", "")
    records = []
    for d in raw_days:
        if not isinstance(d, list) or len(d) < 4:
            continue
        records.append({
            "date": str(d[0]),
            "aqi": d[1],
            "category": str(d[2]) if d[2] else None,
            "dominant_pollutant": str(d[3]) if d[3] else None,
            "station_fraction": str(d[4]) if len(d) > 4 and d[4] else None,
            "city": city,
            "state": state,
        })
    return records, ""


# ─── Monthly pollutant averages ───────────────────────────────────────────────

def fetch_monthly_averages(city: str, pollutant: str) -> Tuple[List[Dict[str, Any]], str]:
    """
    Fetch monthly city-average pollutant concentrations.
    Returns (records_list, error_message).

    Each record: {"month": "YYYY-MM", "value": float, "pollutant": str,
                  "unit": str, "city": str, "state": str}
    """
    status, data, err = _get("/api/city/monthly", {"city": city, "pollutant": pollutant})
    if err or status != 200:
        return [], err or f"HTTP {status}"
    if not isinstance(data, dict):
        return [], "Unexpected response"

    months = data.get("months", [])
    values = data.get("mean", data.get("avg", data.get("values", [])))
    n_stations = data.get("stationCount", data.get("n", data.get("stations", [])))
    unit = data.get("unit", "µg/m³")
    state = data.get("state", "")

    # Find the correct values key if 'avg' didn't work
    if not values:
        for k in data:
            if isinstance(data[k], list) and len(data[k]) == len(months) and k not in ("months",):
                # Check if it looks like numeric data
                sample = [x for x in data[k][:3] if x is not None]
                if sample and all(isinstance(v, (int, float)) for v in sample):
                    values = data[k]
                    logger.info("Monthly values found under key '%s' for %s %s", k, city, pollutant)
                    break

    records = []
    for i, month in enumerate(months):
        val = values[i] if i < len(values) else None
        if val is None:
            continue
        try:
            val = float(val)
        except (TypeError, ValueError):
            continue
        n = n_stations[i] if isinstance(n_stations, list) and i < len(n_stations) else None
        records.append({
            "month": str(month),
            "value": val,
            "pollutant": pollutant,
            "unit": unit,
            "city": city,
            "state": state,
            "n_stations": n,
        })
    return records, ""


def fetch_all_monthly_for_city(city: str) -> Dict[str, List[Dict[str, Any]]]:
    """Fetch monthly averages for all supported pollutants for one city."""
    result = {}
    for pol in SUPPORTED_POLLUTANTS:
        records, err = fetch_monthly_averages(city, pol)
        if err:
            logger.debug("Monthly %s %s: %s", city, pol, err)
        result[pol] = records
        time.sleep(0.3)  # polite rate limit
    return result


# ─── Hourly station data ──────────────────────────────────────────────────────

def fetch_hourly_stations(state: str, city: str) -> Tuple[List[str], str]:
    """
    Fetch list of station names for which hourly data is available.
    Returns (station_names_list, error_message).
    """
    status, data, err = _get("/api/hourly/stations", {"state": state, "city": city})
    if err or status != 200:
        return [], err or f"HTTP {status}"
    if not isinstance(data, dict):
        return [], "Unexpected response"
    stations = data.get("stations", [])
    return [str(s) for s in stations], ""


def fetch_hourly_raw(
    state: str,
    city: str,
    pollutant: str,
    station: str = "City Average",
    date_from: str = "",
    date_to: str = "",
) -> Tuple[List[Dict[str, Any]], str]:
    """
    Fetch hourly observations for one station/city-average.
    Returns (records_list, error_message).

    Max range ~1 year per request.
    Each record: {"datetime": str, "value": float, "pollutant": str,
                  "station": str, "city": str, "state": str, "unit": str}
    """
    params: Dict[str, Any] = {
        "state": state,
        "city": city,
        "pollutant": pollutant,
        "station": station,
    }
    if date_from:
        params["from"] = date_from
    if date_to:
        params["to"] = date_to

    status, data, err = _get("/api/hourly/raw", params, timeout=60)
    if err or status != 200:
        return [], err or f"HTTP {status}"
    if not isinstance(data, dict):
        return [], "Unexpected response"

    rows = data.get("rows", [])
    unit = data.get("unit", "µg/m³")
    station_key = station.replace(" ", "_")
    records = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        dt = row.get("dateTime") or row.get("datetime") or row.get("date")
        if not dt:
            continue
        # Value might be under station_key or first numeric key
        val = row.get(station_key)
        if val is None:
            # Try any key that isn't 'dateTime'
            for k, v in row.items():
                if k not in ("dateTime", "datetime", "date") and v is not None:
                    val = v
                    break
        if val is None:
            continue
        try:
            val = float(val)
        except (TypeError, ValueError):
            continue
        records.append({
            "datetime": str(dt)[:19].replace("T", " ").replace("Z", ""),
            "value": val,
            "pollutant": pollutant,
            "station": station,
            "city": city,
            "state": state,
            "unit": unit,
        })
    return records, ""


def fetch_hourly_raw_chunked(
    state: str,
    city: str,
    pollutant: str,
    station: str,
    date_from: str,
    date_to: str,
    chunk_days: int = 365,
) -> Iterator[Tuple[List[Dict[str, Any]], str, str]]:
    """
    Yield hourly data in chunks to handle multi-year ranges.
    Yields (records, chunk_from, chunk_to) for each chunk.
    """
    start = date.fromisoformat(date_from)
    end = date.fromisoformat(date_to)

    current = start
    while current < end:
        chunk_end = min(current + timedelta(days=chunk_days - 1), end)
        records, err = fetch_hourly_raw(
            state, city, pollutant, station,
            date_from=str(current),
            date_to=str(chunk_end),
        )
        yield records, str(current), str(chunk_end), err
        current = chunk_end + timedelta(days=1)
        time.sleep(0.5)  # polite rate limit
