"""
ai/pollution_assistant.py
High-level Bharat Air AI Assistant interface.
Builds context from application data and delegates to Gemini.
"""

import logging
from typing import Any, Dict, Optional

import pandas as pd

from integrations.gemini_client import GeminiClient
from ai.prompt_templates import (
    SYSTEM_INSTRUCTION,
    context_from_latest,
    context_from_city,
    context_from_ml,
)
from data.storage import get_latest_per_station, get_observations_df
from analytics.aqi_calculator import aqi_for_station_latest
from utils.date_utils import format_dt, utcnow_naive

logger = logging.getLogger(__name__)

_gemini_client: Optional[GeminiClient] = None


def _get_client() -> GeminiClient:
    global _gemini_client
    if _gemini_client is None:
        _gemini_client = GeminiClient()
    return _gemini_client


def ask(
    question: str,
    city_filter: Optional[str] = None,
    include_ml: bool = False,
    forecast_result: Optional[Dict] = None,
    anomaly_summary: Optional[Dict] = None,
) -> str:
    """
    Main entry point: answer a pollution-related question using real data context.
    Returns a formatted string answer.
    """
    if not question or not question.strip():
        return "Please enter a question."

    # Build data context
    latest_df = get_latest_per_station()

    if city_filter:
        context = context_from_city(city_filter, latest_df)
    else:
        context = context_from_latest(latest_df)

    if include_ml and (forecast_result or anomaly_summary):
        context += "\n\n" + context_from_ml(forecast_result, anomaly_summary)

    # Add a data-timestamp note
    context += f"\n\n[Data retrieved: {format_dt(utcnow_naive())} UTC]"

    client = _get_client()
    response = client.generate(
        prompt=question,
        context=context,
        system_instruction=SYSTEM_INSTRUCTION,
    )
    return response


def summarise_city(city: str) -> str:
    """Generate an AI summary for a specific city."""
    df = get_observations_df(city=city, limit=200)
    if df.empty:
        return f"No data is currently available for {city} in the database."

    aqi_result = aqi_for_station_latest(df[df["city"] == city])
    context = context_from_city(city, df, aqi_result)

    prompt = (
        f"Provide a brief pollution summary for {city} based on the available data. "
        f"Mention: 1) overall air quality status, 2) key pollutants of concern, "
        f"3) which stations are reporting the highest levels, "
        f"4) any notable patterns. Keep it under 200 words."
    )

    client = _get_client()
    return client.generate(prompt, context=context, system_instruction=SYSTEM_INSTRUCTION)


def explain_pollutant(pollutant_id: str) -> str:
    """Ask Gemini to explain a pollutant in simple language."""
    prompt = (
        f"Explain what {pollutant_id.upper()} is in simple language for a general audience. "
        f"Cover: what it is, main sources, health effects at different concentrations, "
        f"and what CPCB National AQI categories mean for this pollutant. "
        f"Keep it under 150 words. Do not invent specific readings."
    )
    client = _get_client()
    return client.generate(prompt, system_instruction=SYSTEM_INSTRUCTION)
