"""
utils/logging_config.py
Structured logging setup for Bharat Air Intelligence.
Produces separate log files for application, API, and data-quality events.
API keys are never logged.
"""

import logging
import logging.handlers
import sys
from pathlib import Path

from config.settings import LOG_DIR, LOG_LEVEL


# ─── Formatters ──────────────────────────────────────────────────────────────
_CONSOLE_FMT = logging.Formatter(
    "[%(asctime)s] %(levelname)-8s %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
_FILE_FMT = logging.Formatter(
    "%(asctime)s | %(levelname)-8s | %(name)s | %(funcName)s:%(lineno)d | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


def _file_handler(filename: str, level: int = logging.DEBUG) -> logging.Handler:
    path = LOG_DIR / filename
    handler = logging.handlers.RotatingFileHandler(
        path,
        maxBytes=5 * 1024 * 1024,  # 5 MB
        backupCount=3,
        encoding="utf-8",
    )
    handler.setLevel(level)
    handler.setFormatter(_FILE_FMT)
    return handler


def _console_handler(level: int = logging.INFO) -> logging.Handler:
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.setFormatter(_CONSOLE_FMT)
    return handler


def setup_logging() -> None:
    """
    Configure the root logger and named child loggers.
    Call once at application startup.
    """
    numeric_level = getattr(logging, LOG_LEVEL.upper(), logging.INFO)

    # Root logger — catches everything not handled by named loggers
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    if not root.handlers:
        root.addHandler(_console_handler(numeric_level))
        root.addHandler(_file_handler("app.log"))

    # API logger — for all external API calls
    api_logger = logging.getLogger("api")
    if not api_logger.handlers:
        api_logger.addHandler(_file_handler("api.log"))
    api_logger.propagate = True

    # Data-quality logger — for validation and cleaning events
    dq_logger = logging.getLogger("data_quality")
    if not dq_logger.handlers:
        dq_logger.addHandler(_file_handler("data_quality.log"))
    dq_logger.propagate = True

    # ML logger
    ml_logger = logging.getLogger("ml")
    if not ml_logger.handlers:
        ml_logger.addHandler(_file_handler("ml.log"))
    ml_logger.propagate = True


def get_logger(name: str) -> logging.Logger:
    """Return a named logger.  Call setup_logging() first."""
    return logging.getLogger(name)
