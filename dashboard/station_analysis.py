"""
dashboard/station_analysis.py
Station Analysis dashboard page.
"""

import streamlit as st
import pandas as pd

from data.storage import get_observations_df, get_cities, get_stations
from analytics.station_analysis import (
    station_pollutant_profile,
    plot_station_radar,
    plot_station_time_series,
)
from analytics.aqi_calculator import aqi_for_station_latest
from config.constants import KNOWN_POLLUTANTS, get_aqi_category


def render():
    st.header("📡 Station Analysis")
    st.caption("Deep-dive into individual monitoring station readings.")

    cities = get_cities()
    if not cities:
        st.info("No data available yet.")
        return

    col1, col2 = st.columns(2)
    with col1:
        city = st.selectbox("Select City", cities)
    with col2:
        stations = get_stations(city)
        if not stations:
            st.warning(f"No stations found for {city}.")
            return
        station = st.selectbox("Select Station", stations)

    df = get_observations_df(city=city, station=station, limit=5000)
    if df.empty:
        st.warning("No observations found for the selected station.")
        return

    # AQI
    st.subheader("🌡️ AQI Status")
    aqi_result = aqi_for_station_latest(df)
    aqi_val = aqi_result.get("aqi")
    cat = aqi_result.get("category", "N/A")
    color = aqi_result.get("color", "#808080")
    text_color = aqi_result.get("text_color", "#fff")
    dom = aqi_result.get("dominant_pollutant", "N/A")

    if aqi_val:
        st.markdown(
            f"""<div style="background:{color};color:{text_color};
            padding:16px;border-radius:8px;text-align:center;font-size:1.3em;font-weight:bold;">
            AQI: {aqi_val} — {cat}<br/>
            <span style="font-size:0.8em">Dominant Pollutant: {dom.upper() if dom else 'N/A'}</span>
            </div>""",
            unsafe_allow_html=True,
        )
        st.caption(f"Note: {aqi_result.get('note', '')}")
    else:
        st.info(f"AQI not calculable: {aqi_result.get('note', 'Insufficient data')}")

    # Pollutant profile table
    st.subheader("🧪 Pollutant Profile")
    profile = station_pollutant_profile(df, station)
    if not profile.empty:
        st.dataframe(
            profile[["display_name", "avg", "min_val", "max_val", "readings", "unit"]].rename(
                columns={
                    "display_name": "Pollutant",
                    "avg": "Avg",
                    "min_val": "Min",
                    "max_val": "Max",
                    "readings": "Readings",
                    "unit": "Unit",
                }
            ).round(2),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No valid pollutant profile data.")

    # Radar chart
    fig_radar = plot_station_radar(df, station)
    if fig_radar:
        st.plotly_chart(fig_radar, use_container_width=True)

    # Time series per pollutant
    st.subheader("📈 Time Series")
    pollutants_avail = df["pollutant_id"].unique().tolist() if "pollutant_id" in df.columns else []
    if pollutants_avail:
        sel_pol = st.selectbox(
            "Pollutant for time series",
            pollutants_avail,
            format_func=lambda p: KNOWN_POLLUTANTS.get(p, {}).get("name", p.upper()),
        )
        fig_ts = plot_station_time_series(df, station, sel_pol)
        if fig_ts:
            st.plotly_chart(fig_ts, use_container_width=True)
        else:
            st.info(f"No time-series data for {sel_pol.upper()} at this station.")
    else:
        st.info("No pollutant data available for time series.")
