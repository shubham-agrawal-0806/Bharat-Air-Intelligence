"""
dashboard/overview.py
Home / Overview Dashboard page for Bharat Air Intelligence.
"""

import streamlit as st
import pandas as pd
import plotly.express as px

from data.storage import get_latest_per_station, get_cities, get_states, get_pollutants
from data.ingestion import run_ingestion
from analytics.aqi_calculator import calculate_aqi
from database.database import get_connection, get_database_stats
from utils.date_utils import human_age, is_stale, format_dt
from config.constants import APP_NAME, APP_TAGLINE, KNOWN_POLLUTANTS


def _aqi_color(aqi):
    from config.constants import get_aqi_category
    if aqi is None:
        return "#808080"
    return get_aqi_category(aqi)["color"]


def render():
    st.markdown(f"## 🌿 {APP_NAME}")
    st.caption(APP_TAGLINE)
    st.divider()

    # ── Ingestion Controls ───────────────────────────────────────────────────
    col_refresh, col_status = st.columns([1, 3])
    with col_refresh:
        if st.button("🔄 Collect Fresh Data", use_container_width=True, type="primary"):
            with st.spinner("Fetching from CPCB API…"):
                result = run_ingestion()
            if result.status in ("success", "partial"):
                st.success(
                    f"✅ Collected {result.new_records} new records "
                    f"({result.duplicate_records} duplicates skipped)."
                )
                if result.error:
                    st.warning(f"Partial: {result.error}")
            else:
                st.error(f"❌ Ingestion failed: {result.error}")

    # ── Database Stats ───────────────────────────────────────────────────────
    conn = get_connection()
    db_stats = get_database_stats(conn)
    conn.close()

    cities_count = db_stats.get("total_cities", 0)
    stations_count = db_stats.get("total_stations", 0)
    obs_count = db_stats.get("total_observations", 0)
    pollutants_count = db_stats.get("distinct_pollutants", 0)
    last_retrieval = db_stats.get("last_retrieval", None)

    with col_status:
        age_str = human_age(
            pd.to_datetime(last_retrieval) if last_retrieval else None
        ) if last_retrieval else "No data yet"
        stale = is_stale(pd.to_datetime(last_retrieval) if last_retrieval else None)
        status_color = "🟡" if stale else "🟢"
        st.markdown(f"{status_color} Last data retrieval: **{age_str}**")

    # ── Metric Cards ──────────────────────────────────────────────────────────
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("🏙️ Cities", cities_count)
    m2.metric("📡 Stations", stations_count)
    m3.metric("🧪 Pollutants", pollutants_count)
    m4.metric("📊 Total Records", f"{obs_count:,}")

    st.divider()

    # ── Latest Observations ───────────────────────────────────────────────────
    latest_df = get_latest_per_station()

    if latest_df.empty:
        st.info(
            "📭 No data in the database yet. "
            "Click **Collect Fresh Data** to fetch observations from the CPCB API."
        )
        _show_getting_started()
        return

    # ── Overview Charts ───────────────────────────────────────────────────────
    st.subheader("📊 Pollution Overview")

    # PM2.5 city comparison
    pm25_df = latest_df[
        (latest_df["pollutant_id"] == "pm2.5")
        & latest_df["pollutant_avg"].notna()
    ]
    if not pm25_df.empty:
        city_avg = (
            pm25_df.groupby("city")["pollutant_avg"]
            .mean()
            .sort_values(ascending=False)
            .head(20)
            .reset_index()
        )
        fig = px.bar(
            city_avg,
            x="city",
            y="pollutant_avg",
            title="PM2.5 Average by City (Latest Data)",
            labels={"pollutant_avg": "PM2.5 (µg/m³)", "city": "City"},
            color="pollutant_avg",
            color_continuous_scale="RdYlGn_r",
            height=400,
        )
        fig.update_layout(coloraxis_showscale=False, xaxis_tickangle=-45)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No PM2.5 data available yet.")

    # Pollutant distribution
    col_l, col_r = st.columns(2)
    with col_l:
        pollutant_counts = (
            latest_df.groupby("pollutant_id")
            .size()
            .reset_index(name="count")
            .sort_values("count", ascending=False)
        )
        if not pollutant_counts.empty:
            fig2 = px.pie(
                pollutant_counts,
                names="pollutant_id",
                values="count",
                title="Readings by Pollutant",
                height=350,
            )
            st.plotly_chart(fig2, use_container_width=True)

    with col_r:
        # State coverage
        if "state" in latest_df.columns:
            state_counts = (
                latest_df.groupby("state")["city"]
                .nunique()
                .reset_index()
                .rename(columns={"city": "cities"})
                .sort_values("cities", ascending=False)
                .head(15)
            )
            if not state_counts.empty:
                fig3 = px.bar(
                    state_counts,
                    x="cities",
                    y="state",
                    orientation="h",
                    title="Cities per State",
                    labels={"cities": "No. of Cities", "state": "State"},
                    height=350,
                )
                st.plotly_chart(fig3, use_container_width=True)

    # ── Latest Readings Table ─────────────────────────────────────────────────
    st.subheader("📋 Latest Observations")
    display_df = latest_df[
        ["city", "station", "pollutant_id", "pollutant_avg", "pollutant_unit", "source_timestamp", "quality_flag"]
    ].rename(columns={
        "city": "City",
        "station": "Station",
        "pollutant_id": "Pollutant",
        "pollutant_avg": "Avg",
        "pollutant_unit": "Unit",
        "source_timestamp": "Timestamp",
        "quality_flag": "Quality",
    })
    st.dataframe(display_df, use_container_width=True, hide_index=True)


def _show_getting_started():
    with st.expander("ℹ️ Getting Started"):
        st.markdown("""
        **Bharat Air Intelligence** pulls real-time air quality data from the
        **CPCB (Central Pollution Control Board)** via the **data.gov.in** API.

        **To get started:**
        1. Ensure your `.env` file contains `DATA_GOV_API_KEY` and `GEMINI_API_KEY`.
        2. Click the **Collect Fresh Data** button above.
        3. Data will be stored locally and updated each time you collect.

        **Pollutants tracked:**
        PM2.5, PM10, NO₂, SO₂, CO, Ozone, NH₃, and more.
        """)
