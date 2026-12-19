"""
analytics/station_analysis.py
Station-level deep-dive analytics.
"""

import logging
from typing import Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from config.constants import KNOWN_POLLUTANTS, CHART_HEIGHT

logger = logging.getLogger(__name__)


def station_pollutant_profile(df: pd.DataFrame, station: str) -> pd.DataFrame:
    """Return a summary of all pollutants observed at a given station."""
    if df.empty:
        return pd.DataFrame()

    sdata = df[df["station"] == station].copy()
    if sdata.empty:
        return pd.DataFrame()

    valid = sdata[sdata["quality_flag"].isin(["valid", "zero"])]
    if valid.empty:
        return pd.DataFrame()

    profile = valid.groupby("pollutant_id").agg(
        readings=("pollutant_avg", "count"),
        avg=("pollutant_avg", "mean"),
        min_val=("pollutant_avg", "min"),
        max_val=("pollutant_avg", "max"),
        unit=("pollutant_unit", lambda x: x.mode()[0] if not x.empty else ""),
    ).reset_index()

    profile["display_name"] = profile["pollutant_id"].apply(
        lambda p: KNOWN_POLLUTANTS.get(p, {}).get("name", p.upper())
    )
    profile = profile.sort_values("avg", ascending=False)
    return profile


def plot_station_radar(df: pd.DataFrame, station: str) -> Optional[go.Figure]:
    """Radar chart showing relative pollution levels at a station."""
    profile = station_pollutant_profile(df, station)
    if profile.empty or len(profile) < 3:
        return None

    # Normalise to 0-100 scale for each pollutant across all stations
    fig = go.Figure(
        go.Scatterpolar(
            r=profile["avg"].tolist(),
            theta=profile["display_name"].tolist(),
            fill="toself",
            name=station,
        )
    )
    fig.update_layout(
        polar=dict(radialaxis=dict(visible=True)),
        title=f"Pollutant Profile — {station}",
        height=400,
    )
    return fig


def plot_station_time_series(df: pd.DataFrame, station: str, pollutant: str) -> Optional[go.Figure]:
    """Time series for a specific station and pollutant."""
    if df.empty:
        return None

    pdata = df[
        (df["station"] == station)
        & (df["pollutant_id"] == pollutant)
        & df["pollutant_avg"].notna()
    ].copy()

    if pdata.empty:
        return None

    pdata["source_timestamp"] = pd.to_datetime(pdata["source_timestamp"], errors="coerce")
    pdata = pdata.dropna(subset=["source_timestamp"]).sort_values("source_timestamp")

    display = KNOWN_POLLUTANTS.get(pollutant, {}).get("name", pollutant.upper())
    unit = pdata["pollutant_unit"].mode()[0] if "pollutant_unit" in pdata.columns else "µg/m³"

    fig = px.line(
        pdata,
        x="source_timestamp",
        y="pollutant_avg",
        title=f"{display} at {station}",
        labels={"pollutant_avg": f"{display} ({unit})", "source_timestamp": "Timestamp"},
        markers=True,
        height=CHART_HEIGHT,
    )
    # Colour anomalies red
    if "quality_flag" in pdata.columns:
        anomalies = pdata[pdata["quality_flag"] == "suspected_outlier"]
        if not anomalies.empty:
            fig.add_trace(
                go.Scatter(
                    x=anomalies["source_timestamp"],
                    y=anomalies["pollutant_avg"],
                    mode="markers",
                    name="Flagged",
                    marker=dict(color="red", size=10, symbol="x"),
                )
            )
    return fig
