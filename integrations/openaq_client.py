"""
integrations/openaq_client.py
OpenAQ API v3 client for Bharat Air Intelligence.

Uses https://api.openaq.org/v3 with X-API-Key header authentication.
Never uses retired OpenAQ v2 endpoints and never falls back to
unauthenticated requests on 401/403.
"""

import logging
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import requests
from requests.exceptions import ConnectionError, ReadTimeout, Timeout

from config.settings import (
    OPENAQ_API_KEY,
    OPENAQ_BASE_URL,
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

logger = logging.getLogger("api.openaq")

INDIA_COUNTRY_ID = 9
MAX_PAGE_LIMIT = 1000


class OpenAQAPIStatus:
    """Result of an OpenAQ v3 health check."""

    def __init__(self):
        self.connected: bool = False
        self.authenticated: bool = False
        self.checked_at: Optional[datetime] = None
        self.error_message: str = ""
        self.response_time_ms: float = 0.0
        self.api_key_masked: str = masked_key(OPENAQ_API_KEY)
        self.rate_limit: Optional[int] = None
        self.rate_remaining: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "connected": self.connected,
            "authenticated": self.authenticated,
            "checked_at": format_dt(self.checked_at),
            "error_message": self.error_message,
            "response_time_ms": round(self.response_time_ms, 1),
            "api_key_masked": self.api_key_masked,
            "rate_limit": self.rate_limit,
            "rate_remaining": self.rate_remaining,
        }


class OpenAQClient:
    """Client for OpenAQ API v3 (https://api.openaq.org/v3)."""

    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None):
        raw_key = OPENAQ_API_KEY if api_key is None else api_key
        self.api_key = raw_key.strip()
        self.base_url = (base_url or OPENAQ_BASE_URL).rstrip("/")
        self._session = requests.Session()
        self._session.headers.update({
            "Accept": "application/json",
            "User-Agent": "BharatAirIntelligence/2.0 (environmental-monitoring)",
        })
        if self.api_key:
            self._session.headers["X-API-Key"] = self.api_key
        self.last_rate_limit: Optional[int] = None
        self.last_rate_remaining: Optional[int] = None
        self.last_rate_reset: Optional[int] = None

    def _update_rate_limits(self, headers: Any) -> None:
        try:
            if "X-Ratelimit-Limit" in headers:
                self.last_rate_limit = int(headers["X-Ratelimit-Limit"])
            if "X-Ratelimit-Remaining" in headers:
                self.last_rate_remaining = int(headers["X-Ratelimit-Remaining"])
            if "X-Ratelimit-Reset" in headers:
                self.last_rate_reset = int(headers["X-Ratelimit-Reset"])
        except (TypeError, ValueError):
            pass

    def _respect_rate_limit(self) -> None:
        """Pause briefly if we are about to exhaust the per-minute quota."""
        if self.last_rate_remaining is not None and self.last_rate_remaining <= 2:
            wait = max(1, min(self.last_rate_reset or 15, 65))
            logger.info("OpenAQ rate limit nearly exhausted (remaining=%s) — sleeping %ds",
                        self.last_rate_remaining, wait)
            time.sleep(wait)

    def _request(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        timeout: int = API_TIMEOUT,
        max_retries: int = API_MAX_RETRIES,
    ) -> Dict[str, Any]:
        """Execute GET request to OpenAQ v3 with retries, rate-limit handling, and strict auth."""
        if not self.api_key:
            raise APIAuthError("OpenAQ", "OPENAQ_API_KEY is not configured in .env", 0)

        url = f"{self.base_url}/{path.lstrip('/')}"
        last_exc: Optional[Exception] = None

        for attempt in range(max_retries + 1):
            self._respect_rate_limit()
            try:
                resp = self._session.get(url, params=params or {}, timeout=timeout)
                self._update_rate_limits(resp.headers)

                if resp.status_code == 200:
                    return resp.json()

                if resp.status_code == 401:
                    raise APIAuthError("OpenAQ", "Invalid or missing X-API-Key (HTTP 401)", 401)
                if resp.status_code == 403:
                    raise APIAuthError("OpenAQ", "Access denied for X-API-Key (HTTP 403)", 403)
                if resp.status_code == 404:
                    raise APIError("OpenAQ", f"Resource not found: {path} (HTTP 404)", 404)

                if resp.status_code == 429:
                    reset_s = self.last_rate_reset or (API_RETRY_BACKOFF * (2 ** attempt))
                    wait = max(2, min(int(reset_s) + 1, 65))
                    logger.warning("OpenAQ 429 rate limit on %s — sleeping %ds (attempt %d/%d)",
                                   path, wait, attempt + 1, max_retries)
                    last_exc = APIRateLimitError("OpenAQ", f"Rate limit exceeded (429) on {path}", 429)
                    time.sleep(wait)
                    continue

                if resp.status_code == 408 or resp.status_code >= 500:
                    wait = API_RETRY_BACKOFF * (2 ** attempt)
                    logger.warning("OpenAQ %d on %s — retrying in %ds (attempt %d/%d)",
                                   resp.status_code, path, wait, attempt + 1, max_retries)
                    last_exc = APIUnavailableError("OpenAQ", f"Server error HTTP {resp.status_code}", resp.status_code)
                    time.sleep(wait)
                    continue

                raise APIError("OpenAQ", f"HTTP {resp.status_code}: {resp.text[:200]}", resp.status_code)

            except APIAuthError:
                raise
            except (ReadTimeout, Timeout) as exc:
                wait = API_RETRY_BACKOFF * (2 ** attempt)
                logger.warning("OpenAQ timeout on %s — retrying in %ds (%d/%d)", path, wait, attempt + 1, max_retries)
                last_exc = APITimeoutError("OpenAQ", f"Request timed out after {timeout}s: {exc}", 0)
                time.sleep(wait)
            except ConnectionError as exc:
                wait = API_RETRY_BACKOFF * (2 ** attempt)
                logger.warning("OpenAQ connection error on %s — retrying in %ds (%d/%d)", path, wait, attempt + 1, max_retries)
                last_exc = APIUnavailableError("OpenAQ", f"Connection error: {exc}", 0)
                time.sleep(wait)

        if last_exc:
            raise last_exc
        raise APIUnavailableError("OpenAQ", f"All {max_retries + 1} attempts failed for {path}", 0)

    def health_check(self) -> OpenAQAPIStatus:
        """Verify OpenAQ v3 connectivity and X-API-Key authentication."""
        status = OpenAQAPIStatus()
        status.checked_at = utcnow_naive()
        t0 = time.time()
        try:
            self._request("/countries", params={"limit": 1})
            status.connected = True
            status.authenticated = True
            status.response_time_ms = (time.time() - t0) * 1000
            status.rate_limit = self.last_rate_limit
            status.rate_remaining = self.last_rate_remaining
        except APIAuthError as exc:
            status.connected = True
            status.authenticated = False
            status.error_message = str(exc)
        except Exception as exc:
            status.connected = False
            status.error_message = str(exc)
        return status

    def fetch_india_locations(self, limit: int = MAX_PAGE_LIMIT) -> List[Dict[str, Any]]:
        """Discover all Indian monitoring locations from OpenAQ v3."""
        limit = min(max(1, limit), MAX_PAGE_LIMIT)
        all_locations: List[Dict[str, Any]] = []
        page = 1
        while True:
            data = self._request(
                "/locations",
                params={"countries_id": INDIA_COUNTRY_ID, "limit": limit, "page": page},
            )
            results = data.get("results", [])
            all_locations.extend(results)
            if len(results) < limit:
                break
            page += 1
        return all_locations

    def fetch_sensor_detail(self, sensor_id: int) -> Optional[Dict[str, Any]]:
        """Fetch metadata (including datetimeFirst/datetimeLast/coverage) for one sensor."""
        data = self._request(f"/sensors/{int(sensor_id)}")
        results = data.get("results", [])
        return results[0] if results else None

    def fetch_sensor_hours(
        self,
        sensor_id: int,
        datetime_from: str,
        datetime_to: str,
        limit: int = MAX_PAGE_LIMIT,
    ) -> List[Dict[str, Any]]:
        """Fetch all precomputed hourly observations for a sensor in [datetime_from, datetime_to]."""
        return self._fetch_sensor_series(
            f"/sensors/{int(sensor_id)}/hours",
            datetime_from=datetime_from,
            datetime_to=datetime_to,
            limit=limit,
        )

    def fetch_sensor_days(
        self,
        sensor_id: int,
        datetime_from: str,
        datetime_to: str,
        limit: int = MAX_PAGE_LIMIT,
    ) -> List[Dict[str, Any]]:
        """Fetch all precomputed daily observations for a sensor in [datetime_from, datetime_to]."""
        return self._fetch_sensor_series(
            f"/sensors/{int(sensor_id)}/days",
            datetime_from=datetime_from,
            datetime_to=datetime_to,
            limit=limit,
        )

    def _fetch_sensor_series(
        self,
        path: str,
        datetime_from: str,
        datetime_to: str,
        limit: int = MAX_PAGE_LIMIT,
    ) -> List[Dict[str, Any]]:
        limit = min(max(1, limit), MAX_PAGE_LIMIT)
        rows: List[Dict[str, Any]] = []
        page = 1
        while True:
            data = self._request(
                path,
                params={
                    "datetime_from": datetime_from,
                    "datetime_to": datetime_to,
                    "limit": limit,
                    "page": page,
                },
            )
            results = data.get("results", [])
            rows.extend(results)
            if len(results) < limit:
                break
            page += 1
        return rows
