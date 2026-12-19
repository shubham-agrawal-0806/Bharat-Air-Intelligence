"""
config/settings.py
Centralised, environment-driven configuration for Bharat Air Intelligence.
All secrets are read from environment variables — never hard-coded.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Resolve the project root (parent of the config/ directory)
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load .env from the project root (if it exists)
load_dotenv(PROJECT_ROOT / ".env")


def _require(key: str) -> str:
    """Return an env-var value; raise a clear error if it is missing."""
    value = os.getenv(key)
    if not value:
        raise EnvironmentError(
            f"Required environment variable '{key}' is not set. "
            f"Please copy .env.example to .env and fill in your credentials."
        )
    return value


def _get(key: str, default: str = "") -> str:
    return os.getenv(key, default)


# ─── CPCB / data.gov.in ──────────────────────────────────────────────────────
CPCB_API_KEY: str = _get("DATA_GOV_API_KEY", "")
CPCB_BASE_URL: str = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
CPCB_RESOURCE_ID: str = "3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
CPCB_PAGE_LIMIT: int = int(_get("CPCB_PAGE_LIMIT", "500"))
CPCB_MAX_PAGES: int = int(_get("CPCB_MAX_PAGES", "10"))

# ─── OpenAQ v3 ───────────────────────────────────────────────────────────────
OPENAQ_API_KEY: str = _get("OPENAQ_API_KEY", "")
OPENAQ_BASE_URL: str = "https://api.openaq.org/v3"

# ─── Google Gemini ───────────────────────────────────────────────────────────
GEMINI_API_KEY: str = _get("GEMINI_API_KEY", "")
GEMINI_MODEL: str = _get("GEMINI_MODEL", "gemini-1.5-flash")
GEMINI_TIMEOUT: int = int(_get("GEMINI_TIMEOUT_SECONDS", "60"))
GEMINI_MAX_OUTPUT_TOKENS: int = int(_get("GEMINI_MAX_OUTPUT_TOKENS", "2048"))

# ─── Database ────────────────────────────────────────────────────────────────
_db_path = _get("DATABASE_PATH", "data/datasets/bharat_air.db")
DATABASE_PATH: Path = (
    PROJECT_ROOT / _db_path if not Path(_db_path).is_absolute() else Path(_db_path)
)
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

# ─── Networking ──────────────────────────────────────────────────────────────
API_TIMEOUT: int = int(_get("API_TIMEOUT_SECONDS", "30"))
API_MAX_RETRIES: int = int(_get("API_MAX_RETRIES", "3"))
API_RETRY_BACKOFF: int = int(_get("API_RETRY_BACKOFF_SECONDS", "5"))

# ─── Scheduling ──────────────────────────────────────────────────────────────
COLLECTION_INTERVAL_MINUTES: int = int(_get("COLLECTION_INTERVAL_MINUTES", "30"))

# ─── Application ─────────────────────────────────────────────────────────────
APP_ENV: str = _get("APP_ENV", "development")
LOG_LEVEL: str = _get("LOG_LEVEL", "INFO")
LOG_DIR: Path = PROJECT_ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

# ─── Helpers ─────────────────────────────────────────────────────────────────

def has_cpcb_key() -> bool:
    """Return True if the CPCB API key is configured."""
    return bool(CPCB_API_KEY)


def has_openaq_key() -> bool:
    """Return True if the OpenAQ v3 API key is configured."""
    return bool(OPENAQ_API_KEY)


def has_gemini_key() -> bool:
    """Return True if the Gemini API key is configured."""
    return bool(GEMINI_API_KEY)


def masked_key(key: str, visible: int = 4) -> str:
    """Return a masked version of an API key safe for logging/display."""
    if not key:
        return "(not set)"
    return key[:visible] + "*" * (len(key) - visible)
