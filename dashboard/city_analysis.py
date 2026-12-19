"""
dashboard/city_analysis.py
City Comparison dashboard page.
"""

import streamlit as st
import pandas as pd

from data.storage import get_observations_df, get_cities, get_pollutants
from analytics.city_comparison import (
    city_pollution_summary,
    plot_city_comparison_bar,
    plot_heatmap,
    station_ranking,
)
from config.constants import KNOWN_POLLUTANTS


def render():
    st.header("🏙️ City Comparison")
    st.caption("Compare air pollution levels across Indian cities using CPCB observations.")

    cities = get_cities()
    pollutants = get_pollutants()

    if not cities:
        st.info("No data available yet. Use the Overview page to collect data first.")
        return

    # Filters
    col1, col2 = st.columns(2)
    with col1:
        selected_cities = st.multiselect(
            "Filter Cities",
            options=cities,
            default=cities[:10] if len(cities) > 10 else cities,
        )
    with col2:
        selected_pollutant = st.selectbox(
            "Pollutant",
            options=pollutants if pollutants else ["pm2.5"],
            format_func=lambda p: KNOWN_POLLUTANTS.get(p, {}).get("name", p.upper()),
        )

    # Fetch data
    df = get_observations_df(limit=20000)
    if selected_cities:
        df = df[df["city"].isin(selected_cities)]

    if df.empty:
        st.warning("No observations match your filters.")
        return

    # City bar chart
    fig = plot_city_comparison_bar(df, selected_pollutant, top_n=20)
    if fig:
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info(f"No valid {selected_pollutant.upper()} data for the selected cities.")

    # Heat map
    st.subheader("🌡️ Pollution Heat Map (All Pollutants)")
    fig_heat = plot_heatmap(df)
    if fig_heat:
        st.plotly_chart(fig_heat, use_container_width=True)
    else:
        st.info("Insufficient data for heat map (need at least 2 cities with multiple pollutants).")

    # Summary table
    st.subheader("📊 City-Pollutant Summary Table")
    summary = city_pollution_summary(df)
    if not summary.empty:
        st.dataframe(summary, use_container_width=True, hide_index=True)
    else:
        st.info("No summary data available.")

    # Station ranking
    st.subheader(f"📋 Station Ranking by {KNOWN_POLLUTANTS.get(selected_pollutant, {}).get('name', selected_pollutant.upper())}")
    ranking = station_ranking(df, selected_pollutant)
    if not ranking.empty:
        st.dataframe(ranking.head(30), use_container_width=True, hide_index=True)
    else:
        st.info("No station ranking data available for selected pollutant.")
