"""
ai/insights_generator.py
Generates automated pollution insights for the Overview dashboard.
"""

import logging
from typing import Dict, Any, List, Optional

import pandas as pd

from integrations.gemini_client import GeminiClient
from ai.prompt_templates import SYSTEM_INSTRUCTION
from config.constants import KNOWN_POLLUTANTS

logger = logging.getLogger(__name__)


def generate_overview_insights(
    latest_df: pd.DataFrame,
    top_n_cities: int = 5,
) -> str:
    """
    Generate a short AI-written overview of current pollution conditions
    across the top N cities by PM2.5.
    """
    if latest_df is None or latest_df.empty:
        return "No data available to generate insights."

    # Build a brief text summary of top-polluted cities
    summary_lines = ["Current air quality snapshot from CPCB data:"]

    pm25 = latest_df[latest_df["pollutant_id"] == "pm2.5"].copy()
    if not pm25.empty:
        city_avg = pm25.groupby("city")["pollutant_avg"].mean().sort_values(ascending=False)
        top = city_avg.head(top_n_cities)
        summary_lines.append(f"\nTop cities by PM2.5 (µg/m³):")
        for city, val in top.items():
            summary_lines.append(f"  - {city}: {val:.1f}")

    context = "\n".join(summary_lines)
    prompt = (
        "Based on the current CPCB air quality data provided, write a brief 3-sentence "
        "overview of the pollution situation. Mention the most affected cities and what "
        "the dominant pollutant readings indicate. Be factual and reference only data provided."
    )

    client = GeminiClient()
    return client.generate(prompt, context=context, system_instruction=SYSTEM_INSTRUCTION)
