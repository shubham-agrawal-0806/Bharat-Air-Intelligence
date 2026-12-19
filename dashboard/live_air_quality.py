"""
dashboard/live_air_quality.py
Live Air Quality page — shows latest CPCB observations with filters.
"""

import streamlit as st
import pandas as pd

from data.storage import get_latest_per_station, get_states, get_cities, get_stations, get_pollutants
from data.ingestion import run_ingestion
from utils.date_utils import is_stale, human_age
from config.constants import KNOWN_POLLUTANTS, get_aqi_category


def _quality_badge(flag: str) -> str:
    colors = {
        "valid": "🟢",
        "zero": "⚪",
        "suspected_outlier": "🟡",
        "missing": "❌",
        "invalid": "❌",
        "negative": "🔴",
        "inconsistent": "🟠",
    }
    return colors.get(flag, "⚪")


def render():
    st.header("🌬️ Live Air Quality")
    st.caption("Current CPCB observations from monitoring stations across India.")

    # Quick refresh
    col1, col2 = st.columns([1, 4])
    with col1:
        if st.button("🔄 Refresh Data"):
            with st.spinner("Fetching…"):
                result = run_ingestion()
            if result.status in ("success", "partial"):
                st.success(f"✅ {result.new_records} new records collected.")
            else:
                st.error(f"❌ {result.error}")

    # Filters
    st.subheader("🔽 Filters")
    states = get_states()
    cities = get_cities()
    pollutants = get_pollutants()

    col_s, col_c, col_p = st.columns(3)
    with col_s:
        state_filter = st.selectbox("State", ["All States"] + states)
    with col_c:
        city_filter = st.selectbox("City", ["All Cities"] + cities)
    with col_p:
        pol_filter = st.selectbox(
            "Pollutant",
            ["All Pollutants"] + pollutants,
            format_func=lambda p: p if p == "All Pollutants"
            else KNOWN_POLLUTANTS.get(p, {}).get("name", p.upper()),
        )

    latest_df = get_latest_per_station()

    if latest_df.empty:
        st.info("No data available. Use the Overview page to collect data.")
        return

    # Apply filters
    filtered = latest_df.copy()
    if state_filter != "All States" and "state" in filtered.columns:
        filtered = filtered[filtered["state"] == state_filter]
    if city_filter != "All Cities" and "city" in filtered.columns:
        filtered = filtered[filtered["city"] == city_filter]
    if pol_filter != "All Pollutants" and "pollutant_id" in filtered.columns:
        filtered = filtered[filtered["pollutant_id"] == pol_filter]

    if filtered.empty:
        st.warning("No observations match the selected filters.")
        return

    # Stale data warning
    if "retrieval_timestamp" in filtered.columns:
        latest_ts = filtered["retrieval_timestamp"].max()
        if latest_ts and is_stale(pd.to_datetime(latest_ts, errors="coerce")):
            st.warning(
                f"⚠️ The displayed data was last retrieved {human_age(pd.to_datetime(latest_ts, errors='coerce'))}. "
                f"Click Refresh Data for the latest readings."
            )

    # Summary metrics
    col_m1, col_m2, col_m3 = st.columns(3)
    col_m1.metric("Stations Shown", filtered["station"].nunique() if "station" in filtered.columns else "N/A")
    col_m2.metric("Cities Shown", filtered["city"].nunique() if "city" in filtered.columns else "N/A")
    col_m3.metric("Readings Shown", len(filtered))

    # Table
    display_cols = [c for c in [
        "state", "city", "station", "pollutant_id", "pollutant_avg",
        "pollutant_unit", "source_timestamp", "quality_flag"
    ] if c in filtered.columns]

    display_df = filtered[display_cols].copy()
    display_df["quality_flag"] = display_df["quality_flag"].apply(
        lambda f: f"{_quality_badge(f)} {f}" if f else "N/A"
    )

    st.dataframe(
        display_df.rename(columns={
            "state": "State",
            "city": "City",
            "station": "Station",
            "pollutant_id": "Pollutant",
            "pollutant_avg": "Avg",
            "pollutant_unit": "Unit",
            "source_timestamp": "Source Timestamp",
            "quality_flag": "Quality",
        }),
        use_container_width=True,
        hide_index=True,
    )

    st.caption(
        "**Source:** Central Pollution Control Board (CPCB) via data.gov.in. "
        "Timestamps shown are from the original CPCB source."
    )
