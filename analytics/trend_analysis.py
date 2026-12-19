"""
analytics/trend_analysis.py
Historical trend analysis across available observations.
"""

import logging
from typing import Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from config.constants import KNOWN_POLLUTANTS, CHART_HEIGHT

logger = logging.getLogger(__name__)


def compute_rolling_mean(df: pd.DataFrame, pollutant: str, window: int = 3) -> pd.DataFrame:
    """
    Returns a time-indexed DataFrame with rolling-mean for a pollutant.
    Requires source_timestamp and pollutant_avg columns.
    """
    if df.empty:
        return pd.DataFrame()

    pdata = df[
        (df["pollutant_id"] == pollutant)
        & df["pollutant_avg"].notna()
    ].copy()

    if pdata.empty:
        return pd.DataFrame()

    pdata["source_timestamp"] = pd.to_datetime(pdata["source_timestamp"], errors="coerce")
    pdata = pdata.dropna(subset=["source_timestamp"]).sort_values("source_timestamp")
    pdata = pdata.set_index("source_timestamp")
    pdata[f"rolling_avg"] = pdata["pollutant_avg"].rolling(window=window, min_periods=1).mean()
    return pdata.reset_index()


def plot_trend_with_rolling(
    df: pd.DataFrame,
    pollutant: str,
    window: int = 3,
    city: Optional[str] = None,
) -> Optional[go.Figure]:
    """Line chart with rolling mean overlay."""
    tdf = compute_rolling_mean(df, pollutant, window)
    if tdf.empty:
        return None

    display = KNOWN_POLLUTANTS.get(pollutant, {}).get("name", pollutant.upper())
    unit = df["pollutant_unit"].mode()[0] if "pollutant_unit" in df.columns else "µg/m³"
    title = f"{display} Trend" + (f" — {city}" if city else "")

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=tdf["source_timestamp"],
            y=tdf["pollutant_avg"],
            mode="markers",
            name="Observed",
            marker=dict(size=5, opacity=0.5),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=tdf["source_timestamp"],
            y=tdf["rolling_avg"],
            mode="lines",
            name=f"Rolling Mean ({window})",
            line=dict(width=2),
        )
    )
    fig.update_layout(
        title=title,
        xaxis_title="Timestamp",
        yaxis_title=f"{display} ({unit})",
        height=CHART_HEIGHT,
        hovermode="x unified",
    )
    return fig


def compute_daily_summary(df: pd.DataFrame, pollutant: str) -> pd.DataFrame:
    """Group observations by date and compute daily stats."""
    if df.empty:
        return pd.DataFrame()

    pdata = df[(df["pollutant_id"] == pollutant) & df["pollutant_avg"].notna()].copy()
    if pdata.empty:
        return pd.DataFrame()

    pdata["date"] = pd.to_datetime(pdata["source_timestamp"], errors="coerce").dt.date
    daily = (
        pdata.groupby("date")["pollutant_avg"]
        .agg(mean="mean", min="min", max="max", count="count")
        .reset_index()
    )
    return daily
