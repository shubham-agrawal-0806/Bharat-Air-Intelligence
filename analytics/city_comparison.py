"""
analytics/city_comparison.py
City and station comparison analytics.
"""

import logging
from typing import List, Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from config.constants import KNOWN_POLLUTANTS, CHART_HEIGHT

logger = logging.getLogger(__name__)


def city_pollution_summary(df: pd.DataFrame) -> pd.DataFrame:
    """
    Pivot table: cities × pollutants with mean concentrations.
    Returns an empty DataFrame if data is insufficient.
    """
    if df.empty:
        return pd.DataFrame()

    valid = df[df["quality_flag"].isin(["valid", "zero"])].copy()
    if valid.empty:
        return pd.DataFrame()

    pivot = valid.pivot_table(
        index="city",
        columns="pollutant_id",
        values="pollutant_avg",
        aggfunc="mean",
    ).round(2)
    pivot.columns = [
        KNOWN_POLLUTANTS.get(c, {}).get("name", c.upper()) for c in pivot.columns
    ]
    return pivot.reset_index()


def plot_city_comparison_bar(
    df: pd.DataFrame,
    pollutant: str,
    top_n: int = 20,
) -> Optional[go.Figure]:
    """Horizontal bar chart comparing cities for a given pollutant."""
    if df.empty:
        return None

    pdata = df[
        (df["pollutant_id"] == pollutant)
        & df["pollutant_avg"].notna()
        & df["quality_flag"].isin(["valid", "zero"])
    ]
    if pdata.empty:
        return None

    city_avg = (
        pdata.groupby("city")["pollutant_avg"]
        .mean()
        .sort_values(ascending=False)
        .head(top_n)
        .reset_index()
    )

    display = KNOWN_POLLUTANTS.get(pollutant, {}).get("name", pollutant.upper())
    unit = pdata["pollutant_unit"].mode()[0] if "pollutant_unit" in pdata.columns else "µg/m³"

    fig = px.bar(
        city_avg.sort_values("pollutant_avg"),
        x="pollutant_avg",
        y="city",
        orientation="h",
        title=f"City Comparison — {display}",
        labels={"pollutant_avg": f"{display} ({unit})", "city": "City"},
        color="pollutant_avg",
        color_continuous_scale="RdYlGn_r",
        height=max(CHART_HEIGHT, 50 * len(city_avg)),
    )
    fig.update_layout(coloraxis_showscale=False)
    return fig


def plot_heatmap(df: pd.DataFrame) -> Optional[go.Figure]:
    """Heat map of average pollutant concentrations per city (normalised)."""
    if df.empty:
        return None

    pivot = city_pollution_summary(df)
    if pivot.empty or len(pivot) < 2:
        return None

    cities = pivot["city"].tolist()
    pollutants = [c for c in pivot.columns if c != "city"]
    z_data = pivot[pollutants].values.tolist()

    fig = go.Figure(
        data=go.Heatmap(
            z=z_data,
            x=pollutants,
            y=cities,
            colorscale="RdYlGn_r",
            hoverongaps=False,
            hovertemplate="%{y} — %{x}: %{z:.1f}<extra></extra>",
        )
    )
    fig.update_layout(
        title="City × Pollutant Concentration Heat Map",
        xaxis_title="Pollutant",
        yaxis_title="City",
        height=max(CHART_HEIGHT, 30 * len(cities)),
    )
    return fig


def station_ranking(df: pd.DataFrame, pollutant: str) -> pd.DataFrame:
    """Rank stations by mean pollutant concentration."""
    if df.empty:
        return pd.DataFrame()

    pdata = df[
        (df["pollutant_id"] == pollutant)
        & df["pollutant_avg"].notna()
        & df["quality_flag"].isin(["valid", "zero"])
    ]
    if pdata.empty:
        return pd.DataFrame()

    display = KNOWN_POLLUTANTS.get(pollutant, {}).get("name", pollutant.upper())
    ranking = (
        pdata.groupby(["city", "station"])["pollutant_avg"]
        .agg(["mean", "count", "max"])
        .reset_index()
        .rename(columns={"mean": f"Avg {display}", "count": "Readings", "max": f"Max {display}"})
        .sort_values(f"Avg {display}", ascending=False)
    )
    ranking[f"Avg {display}"] = ranking[f"Avg {display}"].round(2)
    ranking[f"Max {display}"] = ranking[f"Max {display}"].round(2)
    return ranking
