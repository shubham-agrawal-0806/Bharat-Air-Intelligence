"""
integrations/source_discovery.py
Phase 1 — Source Discovery and Feasibility Assessment.

Inspects each data source, documents:
- Available states / cities / stations
- First/last observation dates
- Pollutant availability
- Data frequency and format
- Access restrictions
- Known gaps

Produces a SourceFeasibilityReport WITHOUT downloading bulk data.
"""

import hashlib
import io
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from config.settings import CPCB_API_KEY, API_TIMEOUT, API_MAX_RETRIES, API_RETRY_BACKOFF
from utils.date_utils import utcnow_naive, format_dt

logger = logging.getLogger("source_discovery")


# ─── Report structures ────────────────────────────────────────────────────────

@dataclass
class SourceProbeResult:
    source_name: str
    display_name: str
    source_url: str
    accessible: bool = False
    requires_credentials: bool = False
    credentials_available: bool = False
    first_date: Optional[str] = None
    last_date: Optional[str] = None
    frequency: str = "unknown"
    format: str = "unknown"
    sample_states: List[str] = field(default_factory=list)
    sample_cities: List[str] = field(default_factory=list)
    sample_stations: List[str] = field(default_factory=list)
    sample_pollutants: List[str] = field(default_factory=list)
    total_records_estimate: Optional[int] = None
    access_method: str = "unknown"
    licence: str = ""
    attribution: str = ""
    error_message: str = ""
    notes: str = ""
    assessed_at: str = ""


@dataclass
class SourceFeasibilityReport:
    generated_at: str = ""
    sources: List[SourceProbeResult] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "sources": [vars(s) for s in self.sources],
            "summary": self.summary,
        }


# ─── Probe helpers ────────────────────────────────────────────────────────────

def _safe_get(
    url: str,
    params: Optional[Dict] = None,
    timeout: int = 15,
    headers: Optional[Dict] = None,
) -> Tuple[Optional[requests.Response], str]:
    """GET with timeout; returns (response, error_message)."""
    try:
        resp = requests.get(url, params=params, timeout=timeout, headers=headers or {})
        return resp, ""
    except requests.exceptions.Timeout:
        return None, f"Timeout after {timeout}s"
    except requests.exceptions.ConnectionError as exc:
        return None, f"Connection error: {exc}"
    except Exception as exc:
        return None, f"Unexpected error: {exc}"


# ─── Source probes ────────────────────────────────────────────────────────────

def probe_cpcb_live_api() -> SourceProbeResult:
    """Probe the CPCB data.gov.in real-time API."""
    result = SourceProbeResult(
        source_name="CPCB_LIVE",
        display_name="CPCB Real-Time API (data.gov.in)",
        source_url="https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69",
        requires_credentials=True,
        credentials_available=bool(CPCB_API_KEY),
        access_method="api",
        format="json",
        frequency="hourly",
        licence="NDSAP",
        attribution="Central Pollution Control Board (CPCB), Government of India",
        assessed_at=format_dt(utcnow_naive()),
    )

    if not CPCB_API_KEY:
        result.error_message = "DATA_GOV_API_KEY not configured."
        return result

    resp, err = _safe_get(
        result.source_url,
        params={"api-key": CPCB_API_KEY, "format": "json", "limit": 100, "offset": 0},
        timeout=20,
    )
    if err:
        result.error_message = err
        return result

    if resp.status_code == 401:
        result.error_message = "API key rejected (401)."
        return result
    if resp.status_code != 200:
        result.error_message = f"HTTP {resp.status_code}"
        return result

    try:
        data = resp.json()
    except Exception as exc:
        result.error_message = f"JSON parse error: {exc}"
        return result

    result.accessible = True
    try:
        result.total_records_estimate = int(data.get("total", 0))
    except Exception:
        pass

    records = data.get("records", [])
    states, cities, stations, pollutants = set(), set(), set(), set()
    timestamps = []
    for rec in records[:50]:
        if rec.get("state"):
            states.add(str(rec["state"]).strip())
        if rec.get("city"):
            cities.add(str(rec["city"]).strip())
        if rec.get("station"):
            stations.add(str(rec["station"]).strip())
        if rec.get("pollutant_id"):
            pollutants.add(str(rec["pollutant_id"]).strip().lower())
        if rec.get("last_update"):
            timestamps.append(str(rec["last_update"]))

    result.sample_states = sorted(states)[:20]
    result.sample_cities = sorted(cities)[:20]
    result.sample_stations = sorted(stations)[:20]
    result.sample_pollutants = sorted(pollutants)
    if timestamps:
        result.last_date = max(timestamps)

    result.notes = (
        "Provides only real-time/near-real-time data. No historical date filter supported. "
        f"~{result.total_records_estimate} records available at time of probe."
    )
    return result


def probe_cpcb_portal() -> SourceProbeResult:
    """Probe the CPCB CCR portal (historical CSV downloads)."""
    result = SourceProbeResult(
        source_name="CPCB_HISTORICAL_CSV",
        display_name="CPCB CAAQMS Historical Portal",
        source_url="https://app.cpcbccr.com/ccr/#/caaqm-dashboard-all/caaqm-landing",
        requires_credentials=False,
        credentials_available=True,
        access_method="csv_download",
        format="csv",
        frequency="hourly",
        licence="CPCB Public Data",
        attribution="Central Pollution Control Board (CPCB), Government of India",
        first_date="2015-01-01",
        last_date="present",
        assessed_at=format_dt(utcnow_naive()),
    )

    # The CCR portal is a React SPA — direct HTTP probe of the UI URL only checks availability
    resp, err = _safe_get("https://app.cpcbccr.com", timeout=15)
    if err:
        result.error_message = f"Portal unreachable: {err}"
        result.accessible = False
        result.notes = (
            "Portal unreachable from this environment. "
            "Historical CSVs can be downloaded manually from app.cpcbccr.com. "
            "Machine-readable bulk API not available; portal uses React SPA."
        )
        return result

    result.accessible = resp.status_code < 500
    result.notes = (
        "Portal is a React SPA. Historical data downloadable per-station per-date-range via UI. "
        "No unauthenticated bulk API. Data available from ~2015 for CAAQMS stations. "
        "Coverage: 24+ states, 100+ cities, 800+ CAAQMS stations. "
        "Automated download would require browser automation — out of scope. "
        "CSVs manually exported and placed in data/historical_csv/ will be ingested automatically."
    )
    result.sample_states = [
        "Delhi", "Maharashtra", "Uttar Pradesh", "West Bengal", "Karnataka",
        "Rajasthan", "Tamil Nadu", "Gujarat", "Telangana", "Haryana",
    ]
    result.sample_pollutants = ["pm2.5", "pm10", "no2", "so2", "co", "ozone", "nh3"]
    return result


def probe_india_aq_portal() -> SourceProbeResult:
    """Probe India Air Quality Portal (AQMSat) JSON API."""
    result = SourceProbeResult(
        source_name="AQMSAT_INDIA_AQ_PORTAL",
        display_name="India Air Quality Portal (airquality.aqmsat.com)",
        source_url="https://airquality.aqmsat.com/api/cities",
        requires_credentials=False,
        credentials_available=True,
        access_method="public_api",
        format="json",
        frequency="hourly",
        licence="CPCB data via NDSAP; portal analysis by EnviroCatalysts",
        attribution="Central Pollution Control Board (CPCB); analysis by EnviroCatalysts, India Air Quality Portal",
        first_date="2015-05-01",
        last_date="present",
        assessed_at=format_dt(utcnow_naive()),
    )

    resp, err = _safe_get("https://airquality.aqmsat.com/api/cities", timeout=15)
    if err:
        result.error_message = f"API unreachable: {err}"
        result.accessible = False
        result.notes = "India Air Quality Portal API unreachable from this environment."
        return result

    if resp.status_code == 200:
        try:
            data = resp.json()
            cities = data.get("cities", [])
            result.accessible = True
            result.sample_cities = [c.get("city", "") for c in cities[:15] if c.get("city")]
            result.sample_states = sorted({c.get("state", "") for c in cities if c.get("state")})[:15]
            result.sample_pollutants = ["pm2.5", "pm10", "no2", "so2", "co", "ozone"]
            result.total_records_estimate = len(cities)
            result.notes = (
                f"Public JSON API accessible ({len(cities)} Indian cities). "
                "Provides daily AQI (from 2015-05-01), monthly pollutant averages, "
                "and hourly station observations without credentials."
            )
        except Exception as exc:
            result.accessible = False
            result.error_message = f"JSON parse error: {exc}"
    else:
        result.accessible = False
        result.error_message = f"HTTP {resp.status_code}"

    return result


def probe_data_gov_in_historical() -> SourceProbeResult:
    """Probe data.gov.in for supplementary historical AQ datasets."""
    result = SourceProbeResult(
        source_name="DATA_GOV_IN_HISTORICAL",
        display_name="data.gov.in Historical AQ Resources",
        source_url="https://data.gov.in/search?title=air+quality",
        requires_credentials=False,
        credentials_available=True,
        access_method="csv_download",
        format="csv",
        frequency="daily",
        licence="NDSAP",
        attribution="Government of India / CPCB",
        assessed_at=format_dt(utcnow_naive()),
    )

    # Known public resource IDs on data.gov.in (no API key needed for CSV download)
    known_resources = [
        {
            "resource_id": "b4f6395e-2a30-4327-b9f9-9867e5e34a8e",
            "title": "Annual Mean Concentration of PM2.5 in Indian Cities",
            "note": "Annual averages; historical coverage",
        },
        {
            "resource_id": "9ef84268-d588-465a-a308-a864a43d0070",
            "title": "Real Time Air Quality Index from Various Locations (primary)",
            "note": "Real-time; this is the same as CPCB_LIVE",
        },
    ]

    # Try to verify one known resource
    test_url = "https://api.data.gov.in/resource/b4f6395e-2a30-4327-b9f9-9867e5e34a8e"
    resp, err = _safe_get(
        test_url,
        params={"format": "json", "limit": 1, "api-key": CPCB_API_KEY} if CPCB_API_KEY else {"format": "json", "limit": 1},
        timeout=15,
    )
    if not err and resp and resp.status_code == 200:
        result.accessible = True
        result.notes = (
            "data.gov.in hosts several historical AQ CSV resources. "
            "Public CSV download available without additional credentials for most datasets. "
            "Annual aggregates available; daily/hourly historical data limited."
        )
    else:
        result.accessible = False
        result.error_message = err or f"HTTP {resp.status_code if resp else 'N/A'}"
        result.notes = "data.gov.in historical resources not reachable or require API key."

    result.sample_pollutants = ["pm2.5", "pm10", "no2", "so2", "co"]
    return result


def probe_openaq_archive() -> SourceProbeResult:
    """OpenAQ v2 is retired (HTTP 410) and OpenAQ v3 is excluded per project constraints."""
    return SourceProbeResult(
        source_name="OPENAQ_ARCHIVE",
        display_name="OpenAQ Public Archive (Disabled)",
        source_url="https://openaq.org",
        accessible=False,
        requires_credentials=True,
        credentials_available=False,
        access_method="disabled",
        format="json",
        frequency="hourly",
        licence="CC BY 4.0",
        attribution="OpenAQ",
        error_message="Disabled: OpenAQ v2 retired (HTTP 410); OpenAQ v3 API key not used.",
        notes="OpenAQ v2 endpoint is retired and no longer probed.",
        assessed_at=format_dt(utcnow_naive()),
    )


# ─── Main discovery runner ────────────────────────────────────────────────────

def run_source_discovery() -> SourceFeasibilityReport:
    """
    Run all source probes and produce a SourceFeasibilityReport.
    Does NOT download bulk data.
    """
    report = SourceFeasibilityReport(generated_at=format_dt(utcnow_naive()))

    probes = [
        ("CPCB Live API", probe_cpcb_live_api),
        ("CPCB Historical Portal", probe_cpcb_portal),
        ("India AQ Portal (AQMSAT)", probe_india_aq_portal),
        ("data.gov.in Historical", probe_data_gov_in_historical),
    ]

    for name, fn in probes:
        logger.info("Probing source: %s", name)
        try:
            result = fn()
        except Exception as exc:
            logger.exception("Source probe failed for %s", name)
            result = SourceProbeResult(
                source_name=name.upper().replace(" ", "_"),
                display_name=name,
                source_url="",
                accessible=False,
                error_message=str(exc),
                assessed_at=format_dt(utcnow_naive()),
            )
        report.sources.append(result)

    # Build summary
    accessible = [s for s in report.sources if s.accessible]
    report.summary = {
        "total_sources_probed": len(report.sources),
        "accessible_sources": len(accessible),
        "inaccessible_sources": len(report.sources) - len(accessible),
        "sources_with_historical_data": [
            s.source_name for s in report.sources
            if s.accessible and s.first_date
        ],
        "sources_requiring_credentials": [
            s.source_name for s in report.sources if s.requires_credentials
        ],
        "recommended_primary_source": "CPCB_LIVE" if any(s.source_name == "CPCB_LIVE" and s.accessible for s in report.sources) else "unavailable",
        "recommended_historical_source": "CPCB_HISTORICAL_CSV",
        "note": (
            "CPCB_HISTORICAL_CSV (app.cpcbccr.com) is the authoritative historical source "
            "but requires per-station manual or semi-automated CSV export. "
            "CSVs placed in data/historical_csv/ will be automatically ingested."
        ),
    }

    logger.info(
        "Source discovery complete. %d/%d sources accessible.",
        len(accessible), len(report.sources),
    )
    return report
