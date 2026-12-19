"""
integrations/cpcb_client.py
CPCB air-quality data client using data.gov.in REST API.
Implements: authentication, pagination, retry with backoff,
            timeout handling, schema discovery, response validation.
"""

import logging
import time
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional, Tuple

import requests
from requests.exceptions import ConnectionError, HTTPError, ReadTimeout, Timeout

from config.settings import (
    CPCB_API_KEY,
    CPCB_BASE_URL,
    CPCB_PAGE_LIMIT,
    CPCB_MAX_PAGES,
    API_TIMEOUT,
    API_MAX_RETRIES,
    API_RETRY_BACKOFF,
    masked_key,
)
from utils.error_handler import (
    APIAuthError,
    APIRateLimitError,
    APITimeoutError,
    APIUnavailableError,
    APIError,
)
from utils.date_utils import utcnow_naive, format_dt

logger = logging.getLogger("api.cpcb")


# ─── Health Check ─────────────────────────────────────────────────────────────

class CPCBAPIStatus:
    """Holds the result of a health check or retrieval attempt."""

    def __init__(self):
        self.connected: bool = False
        self.authenticated: bool = False
        self.records_available: int = 0
        self.checked_at: Optional[datetime] = None
        self.error_message: str = ""
        self.response_time_ms: float = 0.0
        self.api_key_masked: str = masked_key(CPCB_API_KEY)
        self.fields_discovered: List[str] = []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "connected": self.connected,
            "authenticated": self.authenticated,
            "records_available": self.records_available,
            "checked_at": format_dt(self.checked_at),
            "error_message": self.error_message,
            "response_time_ms": round(self.response_time_ms, 1),
            "api_key_masked": self.api_key_masked,
            "fields_discovered": self.fields_discovered,
        }


# ─── Core Client ──────────────────────────────────────────────────────────────

class CPCBClient:
    """
    Client for the CPCB real-time air-quality API (data.gov.in).
    Thread-safe for read-only use in Streamlit.
    """

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or CPCB_API_KEY
        self.base_url = CPCB_BASE_URL
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": "BharatAirIntelligence/1.0 (environmental-monitoring)"
        })

    # ── Internal request method ───────────────────────────────────────────────

    def _request(
        self,
        params: Dict[str, Any],
        attempt: int = 0,
    ) -> Dict[str, Any]:
        """
        Execute a GET request with retry logic.
        Raises specific APIError subclasses for recognised failure modes.
        """
        if not self.api_key:
            raise APIAuthError("CPCB", "DATA_GOV_API_KEY is not configured", 0)

        params["api-key"] = self.api_key
        params["format"] = "json"

        t0 = time.time()
        try:
            response = self._session.get(
                self.base_url,
                params=params,
                timeout=API_TIMEOUT,
            )
        except ReadTimeout:
            raise APITimeoutError("CPCB", f"Request timed out after {API_TIMEOUT}s", 0)
        except (ConnectionError, Timeout) as exc:
            raise APIUnavailableError("CPCB", f"Connection error: {exc}", 0)

        elapsed_ms = (time.time() - t0) * 1000

        # Handle HTTP errors
        if response.status_code == 401:
            raise APIAuthError("CPCB", "Invalid or missing API key (401)", 401)
        if response.status_code == 403:
            raise APIAuthError("CPCB", "Access denied (403) — verify API key permissions", 403)
        if response.status_code == 429:
            raise APIRateLimitError("CPCB", "Rate limit exceeded (429)", 429)
        if response.status_code >= 500:
            if attempt < API_MAX_RETRIES:
                wait = API_RETRY_BACKOFF * (2 ** attempt)
                logger.warning(
                    "CPCB API returned %s — retrying in %ss (attempt %s/%s)",
                    response.status_code, wait, attempt + 1, API_MAX_RETRIES,
                )
                time.sleep(wait)
                return self._request(params, attempt + 1)
            raise APIUnavailableError("CPCB", f"Server error {response.status_code}", response.status_code)

        try:
            response.raise_for_status()
        except HTTPError as exc:
            raise APIError("CPCB", str(exc), response.status_code)

        try:
            data = response.json()
        except ValueError:
            raise APIError("CPCB", "Response is not valid JSON", response.status_code)

        logger.debug(
            "CPCB GET %s → %s in %.0fms",
            self._sanitise_url(response.url),
            response.status_code,
            elapsed_ms,
        )
        data["_response_time_ms"] = elapsed_ms
        return data

    @staticmethod
    def _sanitise_url(url: str) -> str:
        """Remove the api-key from a URL for safe logging."""
        import re
        return re.sub(r"api-key=[^&]+", "api-key=***", url)

    # ── Health Check ──────────────────────────────────────────────────────────

    def health_check(self) -> CPCBAPIStatus:
        """Perform a lightweight health check (fetch 1 record)."""
        status = CPCBAPIStatus()
        status.checked_at = utcnow_naive()

        try:
            data = self._request({"limit": 1, "offset": 0})
            status.connected = True
            status.authenticated = True
            status.response_time_ms = data.get("_response_time_ms", 0)
            total = data.get("total", 0)
            try:
                status.records_available = int(total)
            except (TypeError, ValueError):
                status.records_available = 0

            records = data.get("records", [])
            if records and isinstance(records, list) and records[0]:
                status.fields_discovered = [k for k in records[0].keys() if not k.startswith("_")]

        except APIAuthError as exc:
            status.error_message = str(exc)
            status.connected = True
            status.authenticated = False
        except (APITimeoutError, APIUnavailableError) as exc:
            status.error_message = str(exc)
        except APIError as exc:
            status.error_message = str(exc)
            status.connected = True
        except Exception as exc:
            status.error_message = f"Unexpected error: {exc}"

        return status

    # ── Pagination ────────────────────────────────────────────────────────────

    def _paginate(
        self,
        limit: int = CPCB_PAGE_LIMIT,
        max_pages: int = CPCB_MAX_PAGES,
        state: Optional[str] = None,
        city: Optional[str] = None,
    ) -> Iterator[List[Dict[str, Any]]]:
        """
        Yield pages of raw record dicts until the API is exhausted
        or max_pages is reached.
        """
        offset = 0
        pages_fetched = 0
        total_expected = None

        while True:
            params: Dict[str, Any] = {"limit": limit, "offset": offset}
            if state:
                params["filters[state]"] = state
            if city:
                params["filters[city]"] = city

            try:
                data = self._request(params)
            except (APITimeoutError, APIUnavailableError) as exc:
                logger.error("CPCB pagination stopped at offset %s: %s", offset, exc)
                return

            records = data.get("records", [])
            if total_expected is None:
                try:
                    total_expected = int(data.get("total", 0))
                except (TypeError, ValueError):
                    total_expected = 0

            if not records:
                logger.info(
                    "CPCB pagination complete: no more records at offset %s", offset
                )
                return

            yield records
            pages_fetched += 1
            offset += len(records)

            if max_pages and pages_fetched >= max_pages:
                logger.info(
                    "CPCB pagination: reached max_pages=%s, stopping at offset=%s",
                    max_pages, offset,
                )
                return

            if total_expected and offset >= total_expected:
                logger.info(
                    "CPCB pagination: fetched all %s records", total_expected
                )
                return

    # ── Public Fetch ──────────────────────────────────────────────────────────

    def fetch_all_records(
        self,
        limit: int = CPCB_PAGE_LIMIT,
        max_pages: int = CPCB_MAX_PAGES,
        state: Optional[str] = None,
        city: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], str, int]:
        """
        Fetch all available records (up to max_pages pages).
        Returns (records_list, error_message, total_fetched).
        """
        all_records: List[Dict[str, Any]] = []
        retrieval_ts = format_dt(utcnow_naive())

        try:
            for page in self._paginate(limit, max_pages, state, city):
                for rec in page:
                    rec["_retrieval_timestamp"] = retrieval_ts
                all_records.extend(page)
                logger.info(
                    "CPCB: fetched page → cumulative %s records", len(all_records)
                )
        except APIAuthError as exc:
            return all_records, str(exc), len(all_records)
        except APIError as exc:
            return all_records, str(exc), len(all_records)
        except Exception as exc:
            logger.exception("Unexpected error during CPCB fetch")
            return all_records, str(exc), len(all_records)

        return all_records, "", len(all_records)

    def fetch_sample(self, n: int = 10) -> Tuple[List[Dict[str, Any]], str]:
        """Fetch a small sample; useful for schema discovery."""
        try:
            data = self._request({"limit": n, "offset": 0})
            return data.get("records", []), ""
        except APIError as exc:
            return [], str(exc)
        except Exception as exc:
            return [], str(exc)

    def close(self):
        self._session.close()
