"""
analytics/pollutant_analysis.py
Pollutant-level analysis functions returning DataFrames and Plotly figures.
"""

import logging
from typing import Optional, List

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from data.storage import get_observations_df, get_trend_data
from config.constants import KNOWN_POLLUTANTS, CHART_HEIGHT

logger = logging.getLogger(__name__)


def get_pollutant_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Return summary stats per pollutant from an observations DataFrame."""
    if df.empty or "pollutant_avg" not in df.columns:
        return pd.DataFrame()

    valid = df[df["quality_flag"].isin(["valid", "zero"])].copy()
    if valid.empty:
        return pd.DataFrame()

    summary = valid.groupby("pollutant_id")["pollutant_avg"].agg(
        count="count",
        mean="mean",
        median="median",
        std="std",
        min="min",
        max="max",
    ).reset_index()

    # Add display name
    summary["display_name"] = summary["pollutant_id"].apply(
        lambda p: KNOWN_POLLUTANTS.get(p, {}).get("name", p.upper())
    )
    summary = summary.sort_values("mean", ascending=False)
    return summary


def plot_pollutant_distribution(df: pd.DataFrame, pollutant: str) -> Optional[go.Figure]:
    """Box plot of pollutant distribution across cities."""
    if df.empty:
        return None

    pdata = df[
        (df["pollutant_id"] == pollutant)
        & df["pollutant_avg"].notna()
        & (df["quality_flag"] == "valid")
    ]
    if pdata.empty:
        return None

    display = KNOWN_POLLUTANTS.get(pollutant, {}).get("name", pollutant.upper())
    unit = pdata["pollutant_unit"].mode()[0] if "pollutant_unit" in pdata.columns else "µg/m³"

    fig = px.box(
        pdata,
        x="city",
        y="pollutant_avg",
        title=f"{display} Distribution by City",
        labels={"pollutant_avg": f"{display} ({unit})", "city": "City"},
        color="city",
        height=CHART_HEIGHT,
    )
    fig.update_layout(showlegend=False)
    return fig


def plot_pollutant_trend(
    pollutant: str,
    city: Optional[str] = None,
    station: Optional[str] = None,
) -> Optional[go.Figure]:
    """Line chart of pollutant average over available timestamps."""
    df = get_trend_data(pollutant, city=city, station=station)
    if df.empty or "pollutant_avg" not in df.columns:
        return None

    df["source_timestamp"] = pd.to_datetime(df["source_timestamp"], errors="coerce")
    df = df.dropna(subset=["source_timestamp", "pollutant_avg"])
    if df.empty:
        return None

    display = KNOWN_POLLUTANTS.get(pollutant, {}).get("name", pollutant.upper())
    unit = df["pollutant_unit"].mode()[0] if "pollutant_unit" in df.columns else "µg/m³"
    title = f"{display} Trend"
    if city:
        title += f" — {city}"
    if station:
        title += f" ({station})"

    color_col = "station" if "station" in df.columns else None
    fig = px.line(
        df.sort_values("source_timestamp"),
        x="source_timestamp",
        y="pollutant_avg",
        color=color_col,
        title=title,
        labels={"pollutant_avg": f"{display} ({unit})", "source_timestamp": "Timestamp"},
        height=CHART_HEIGHT,
        markers=True,
    )
    return fig


def plot_top_cities_bar(df: pd.DataFrame, pollutant: str) -> Optional[go.Figure]:
    """Bar chart: average pollutant concentration per city."""
    if df.empty:
        return None

    pdata = df[
        (df["pollutant_id"] == pollutant)
        & df["pollutant_avg"].notna()
        & (df["quality_flag"].isin(["valid", "zero"]))
    ]
    if pdata.empty:
        return None

    city_avg = (
        pdata.groupby("city")["pollutant_avg"]
        .mean()
        .sort_values(ascending=False)
        .reset_index()
    )
    display = KNOWN_POLLUTANTS.get(pollutant, {}).get("name", pollutant.upper())
    unit = pdata["pollutant_unit"].mode()[0] if "pollutant_unit" in pdata.columns else "µg/m³"

    fig = px.bar(
        city_avg,
        x="city",
        y="pollutant_avg",
        title=f"Average {display} by City",
        labels={"pollutant_avg": f"Avg {display} ({unit})", "city": "City"},
        color="pollutant_avg",
        color_continuous_scale="RdYlGn_r",
        height=CHART_HEIGHT,
    )
    fig.update_layout(coloraxis_showscale=False)
    return fig
