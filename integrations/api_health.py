"""
integrations/api_health.py
Aggregated API health monitor for the System Health dashboard page.
"""

import logging
from typing import Dict, Any

from integrations.cpcb_client import CPCBClient
from integrations.gemini_client import GeminiClient
from database.database import get_connection, get_database_stats
from utils.date_utils import format_dt, utcnow_naive

logger = logging.getLogger(__name__)


def check_all() -> Dict[str, Any]:
    """
    Run health checks on all external services and the database.
    Returns a dict suitable for the System Health page.
    Never raises — returns error strings instead.
    """
    result: Dict[str, Any] = {
        "checked_at": format_dt(utcnow_naive()),
        "cpcb": {},
        "gemini": {},
        "database": {},
    }

    # CPCB
    try:
        cpcb = CPCBClient()
        result["cpcb"] = cpcb.health_check().to_dict()
        cpcb.close()
    except Exception as exc:
        result["cpcb"] = {"error": str(exc), "connected": False}

    # Gemini
    try:
        gemini = GeminiClient()
        result["gemini"] = gemini.health_check().to_dict()
    except Exception as exc:
        result["gemini"] = {"error": str(exc), "connected": False}

    # Database
    try:
        conn = get_connection()
        result["database"] = get_database_stats(conn)
        result["database"]["status"] = "ok"
        conn.close()
    except Exception as exc:
        result["database"] = {"status": "error", "error": str(exc)}

    return result
