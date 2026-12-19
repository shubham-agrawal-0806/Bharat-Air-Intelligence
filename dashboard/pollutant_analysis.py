"""
dashboard/pollutant_analysis.py
Pollutant Analysis dashboard page.
"""

import streamlit as st

from data.storage import get_observations_df, get_pollutants, get_cities
from analytics.pollutant_analysis import (
    get_pollutant_summary,
    plot_pollutant_distribution,
    plot_pollutant_trend,
    plot_top_cities_bar,
)
from analytics.trend_analysis import plot_trend_with_rolling, compute_daily_summary
from config.constants import KNOWN_POLLUTANTS


def render():
    st.header("🧪 Pollutant Analysis")
    st.caption("Detailed analysis of individual pollutant concentrations.")

    pollutants = get_pollutants()
    cities = get_cities()

    if not pollutants:
        st.info("No pollutant data available yet.")
        return

    # Filters
    col1, col2 = st.columns(2)
    with col1:
        selected_pollutant = st.selectbox(
            "Select Pollutant",
            pollutants,
            format_func=lambda p: KNOWN_POLLUTANTS.get(p, {}).get("name", p.upper()),
        )
    with col2:
        city_filter = st.selectbox("Filter by City (optional)", ["All Cities"] + cities)
        city_filter = None if city_filter == "All Cities" else city_filter

    df = get_observations_df(city=city_filter, limit=20000)

    if df.empty:
        st.warning("No data for the selected filters.")
        return

    # Pollutant info
    pol_info = KNOWN_POLLUTANTS.get(selected_pollutant, {})
    if pol_info:
        st.info(
            f"**{pol_info.get('name', selected_pollutant.upper())}** — "
            f"{pol_info.get('description', '')} | "
            f"Unit: {pol_info.get('unit', '')}"
        )

    # Summary stats
    st.subheader("📊 Summary Statistics")
    summary = get_pollutant_summary(df)
    if not summary.empty:
        row = summary[summary["pollutant_id"] == selected_pollutant]
        if not row.empty:
            r = row.iloc[0]
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Mean", f"{r['mean']:.2f}")
            m2.metric("Median", f"{r['median']:.2f}")
            m3.metric("Max", f"{r['max']:.2f}")
            m4.metric("Readings", int(r["count"]))

    # City bar chart
    fig_bar = plot_top_cities_bar(df, selected_pollutant)
    if fig_bar:
        st.plotly_chart(fig_bar, use_container_width=True)
    else:
        st.info(f"No city data available for {selected_pollutant.upper()}.")

    # Distribution box plot
    fig_box = plot_pollutant_distribution(df, selected_pollutant)
    if fig_box:
        st.plotly_chart(fig_box, use_container_width=True)

    # Trend chart
    st.subheader("📈 Trend Over Time")
    fig_trend = plot_trend_with_rolling(df, selected_pollutant, city=city_filter)
    if fig_trend:
        st.plotly_chart(fig_trend, use_container_width=True)
    else:
        st.info(
            "Trend chart requires multiple observations collected over time. "
            "Run data collection periodically to build a time series."
        )

    # Daily summary
    daily = compute_daily_summary(df, selected_pollutant)
    if not daily.empty:
        st.subheader("📅 Daily Summary")
        st.dataframe(daily.tail(30), use_container_width=True, hide_index=True)
