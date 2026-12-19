"""
utils/error_handler.py
Centralised error handling for Bharat Air Intelligence.
"""

import functools
import logging
import traceback
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


class BhaiError(Exception):
    """Base application exception."""
    pass


class APIError(BhaiError):
    """Raised when an external API call fails."""
    def __init__(self, service: str, message: str, status_code: int = 0):
        self.service = service
        self.status_code = status_code
        super().__init__(f"[{service}] {message} (HTTP {status_code})")


class APIAuthError(APIError):
    """Raised when API authentication fails (401 / 403)."""
    pass


class APIRateLimitError(APIError):
    """Raised when an API rate limit is exceeded (429)."""
    pass


class APITimeoutError(APIError):
    """Raised when an API request times out."""
    pass


class APIUnavailableError(APIError):
    """Raised when the external service is unreachable."""
    pass


class DataError(BhaiError):
    """Raised when data validation or cleaning fails."""
    pass


class DatabaseError(BhaiError):
    """Raised for database-related failures."""
    pass


class ModelError(BhaiError):
    """Raised for machine-learning failures."""
    pass


class ConfigurationError(BhaiError):
    """Raised when required configuration is missing or invalid."""
    pass


# ─── Decorator ───────────────────────────────────────────────────────────────

def handle_errors(
    default: Any = None,
    reraise: bool = False,
    log_level: int = logging.ERROR,
) -> Callable:
    """
    Decorator that catches all exceptions, logs them, and returns `default`.
    If `reraise=True`, the exception is re-raised after logging.
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except BhaiError as exc:
                logger.log(log_level, "Application error in %s: %s", func.__qualname__, exc)
                if reraise:
                    raise
                return default
            except Exception as exc:
                logger.log(
                    log_level,
                    "Unexpected error in %s: %s\n%s",
                    func.__qualname__,
                    exc,
                    traceback.format_exc(),
                )
                if reraise:
                    raise
                return default
        return wrapper
    return decorator


# ─── User-facing message helpers ──────────────────────────────────────────────

def friendly_message(exc: Exception) -> str:
    """Convert a technical exception to a short user-friendly message."""
    if isinstance(exc, APIAuthError):
        return "API authentication failed. Please verify your API key in the .env file."
    if isinstance(exc, APIRateLimitError):
        return "API rate limit reached. Please wait a moment before retrying."
    if isinstance(exc, APITimeoutError):
        return "The API request timed out. Check your network connection and try again."
    if isinstance(exc, APIUnavailableError):
        return "The external API is currently unavailable. Using cached data where available."
    if isinstance(exc, ConfigurationError):
        return f"Configuration issue: {exc}"
    if isinstance(exc, DatabaseError):
        return "A database error occurred. The application log contains details."
    if isinstance(exc, ModelError):
        return f"Machine-learning error: {exc}"
    return "An unexpected error occurred. See the application log for details."
