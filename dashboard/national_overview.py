"""
dashboard/national_overview.py
Phase 10 — National Air Quality Overview page.
Shows pan-India stats, state-wise map, top/bottom cities.
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from database.database import get_connection, get_database_stats
from database.database_v2 import db_conn, get_coverage_summary
from config.constants import APP_NAME


def render():
    st.markdown("## 🗺️ National Air Quality Overview")
    st.caption("Pan-India coverage from all ingested sources — CPCB and supplementary datasets.")

    # ── Coverage summary ──────────────────────────────────────────────────────
    with db_conn() as conn:
        cov = get_coverage_summary(conn)
        v1_stats = get_database_stats(conn)

    total_obs = cov.get("total_observations", 0) + v1_stats.get("total_observations", 0)
    hist_obs = cov.get("historical_observations", 0)
    live_obs = cov.get("live_observations", 0) + v1_stats.get("total_observations", 0)
    stations = max(cov.get("total_stations", 0), v1_stats.get("total_stations", 0))
    cities   = max(cov.get("total_cities", 0), v1_stats.get("total_cities", 0))
    states   = max(cov.get("total_states", 0), v1_stats.get("total_states", 0))
    pollutants = max(cov.get("distinct_pollutants", 0), v1_stats.get("distinct_pollutants", 0))

    earliest = cov.get("earliest_obs", "—")
    latest   = cov.get("latest_obs", "—")

    # ── Metric row ────────────────────────────────────────────────────────────
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("🗾 States/UTs", states or "—")
    c2.metric("🏙️ Cities", cities or "—")
    c3.metric("📡 Stations", stations or "—")
    c4.metric("🧪 Pollutants", pollutants or "—")
    c5.metric("📊 Total Records", f"{total_obs:,}" if total_obs else "—")
    c6.metric("📅 Historical", f"{hist_obs:,}" if hist_obs else "—")

    if earliest and earliest != "—":
        st.info(
            f"📅 Data range: **{str(earliest)[:10]}** → **{str(latest)[:10]}** "
            f"| Historical: {hist_obs:,} records | Live: {live_obs:,} records"
        )

    # ── Interactive India Monitoring Map ──────────────────────────────────────
    try:
        from datetime import datetime, timedelta, timezone
        from data.storage import get_india_station_map_data
        map_df = get_india_station_map_data()
        if not map_df.empty:
            st.subheader("📍 India Monitoring Stations Map")
            with_coords = map_df[map_df["has_coordinates"]].copy()
            without_coords = map_df[~map_df["has_coordinates"]].copy()

            if not with_coords.empty:
                now_ist = datetime.now(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None)
                ts_parsed = pd.to_datetime(with_coords["latest_ts"], errors="coerce")
                age_h = (now_ist - ts_parsed).dt.total_seconds() / 3600.0
                with_coords["freshness"] = age_h.apply(
                    lambda x: "No Valid Observations" if pd.isna(x) else (
                        "Fresh (<=2h)" if x <= 2.0 else (
                            "Delayed (2-6h)" if x <= 6.0 else (
                                "Stale (6-24h)" if x <= 24.0 else "Very Stale (>24h)"
                            )
                        )
                    )
                )
                with_coords["pm25_display"] = with_coords["pm25_latest"].apply(lambda v: f"{v:.1f} µg/m³" if pd.notna(v) else "N/A")
                with_coords["pm10_display"] = with_coords["pm10_latest"].apply(lambda v: f"{v:.1f} µg/m³" if pd.notna(v) else "N/A")

                fig_map = px.scatter_geo(
                    with_coords,
                    lat="latitude",
                    lon="longitude",
                    color="freshness",
                    hover_name="station_name",
                    hover_data={
                        "city": True,
                        "state": True,
                        "pm25_display": True,
                        "pm10_display": True,
                        "latest_ts": True,
                        "source_name": True,
                        "latitude": False,
                        "longitude": False,
                    },
                    scope="asia",
                    center={"lat": 22.5, "lon": 79.0},
                    title=f"Monitoring Stations with Verified Coordinates ({len(with_coords)} stations)",
                    height=460,
                )
                fig_map.update_geos(
                    fitbounds="locations",
                    showcountries=True,
                    countrycolor="#cbd5e1",
                    showland=True,
                    landcolor="#f8fafc",
                )
                st.plotly_chart(fig_map, use_container_width=True)
            else:
                st.info("No stations with verified coordinates available for map plotting.")

            if not without_coords.empty:
                with st.expander(f"📋 Stations Without Coordinates ({len(without_coords)} stations — coordinates not invented)"):
                    st.dataframe(
                        without_coords[["station_name", "city", "state", "source_name", "pm25_latest", "pm10_latest", "latest_ts"]],
                        use_container_width=True,
                        hide_index=True,
                    )
    except Exception:
        pass

    if total_obs == 0:
        st.warning(
            "⚠️ No data in the database yet.\n\n"
            "**To add data:**\n"
            "1. Configure your `.env` with `DATA_GOV_API_KEY`\n"
            "2. Use **Data Import** page to run ingestion\n"
            "3. Place CPCB historical CSVs in `data/historical_csv/`"
        )
        _show_coverage_map_placeholder()
        return

    # ── Load latest per-station data ──────────────────────────────────────────
    try:
        with db_conn() as conn:
            rows = conn.execute(
                """
                SELECT
                    s.name  AS state,
                    c.name  AS city,
                    sm.station_name AS station,
                    sm.latitude, sm.longitude,
                    aqo.pollutant_code,
                    aqo.value_avg,
                    aqo.obs_timestamp
                FROM air_quality_observations aqo
                JOIN station_master sm ON sm.id = aqo.station_master_id
                LEFT JOIN states s ON s.id = sm.state_id
                LEFT JOIN cities c ON c.id = sm.city_id
                WHERE aqo.quality_flag IN ('valid', 'zero')
                  AND aqo.value_avg IS NOT NULL
                ORDER BY aqo.obs_timestamp DESC
                LIMIT 50000
                """
            ).fetchall()
        df = pd.DataFrame([dict(r) for r in rows]) if rows else pd.DataFrame()
    except Exception:
        df = pd.DataFrame()

    # Fallback to v1 data
    if df.empty:
        try:
            from data.storage import get_latest_per_station
            df_v1 = get_latest_per_station()
            if not df_v1.empty:
                df_v1 = df_v1.rename(columns={
                    "pollutant_id": "pollutant_code",
                    "pollutant_avg": "value_avg",
                    "source_timestamp": "obs_timestamp",
                })
                df = df_v1
        except Exception:
            pass

    if df.empty:
        st.info("No observation data found. Collect data using the Data Import page.")
        return

    # ── PM2.5 state overview ──────────────────────────────────────────────────
    pm25 = df[df["pollutant_code"] == "pm2.5"][["state", "city", "value_avg"]].copy()
    if not pm25.empty and "state" in pm25.columns:
        state_avg = (
            pm25.groupby("state")["value_avg"]
            .mean()
            .reset_index()
            .rename(columns={"value_avg": "pm25_avg"})
            .sort_values("pm25_avg", ascending=False)
        )

        fig_state = px.bar(
            state_avg,
            x="state", y="pm25_avg",
            title="Average PM2.5 by State/UT",
            labels={"pm25_avg": "PM2.5 (µg/m³)", "state": "State/UT"},
            color="pm25_avg",
            color_continuous_scale="RdYlGn_r",
            height=420,
        )
        fig_state.update_layout(
            xaxis_tickangle=-45, coloraxis_showscale=False,
            margin=dict(b=120),
        )
        st.plotly_chart(fig_state, use_container_width=True)

    # ── Top/Bottom cities ─────────────────────────────────────────────────────
    if not pm25.empty and "city" in pm25.columns:
        city_avg = (
            pm25.groupby("city")["value_avg"]
            .mean()
            .reset_index()
            .rename(columns={"value_avg": "pm25_avg"})
        )

        col_l, col_r = st.columns(2)
        with col_l:
            top10 = city_avg.nlargest(10, "pm25_avg")
            fig_top = px.bar(
                top10, x="pm25_avg", y="city", orientation="h",
                title="🔴 Most Polluted Cities (PM2.5)",
                labels={"pm25_avg": "PM2.5 (µg/m³)", "city": "City"},
                color="pm25_avg", color_continuous_scale="Reds",
                height=350,
            )
            fig_top.update_layout(coloraxis_showscale=False)
            st.plotly_chart(fig_top, use_container_width=True)

        with col_r:
            bot10 = city_avg.nsmallest(10, "pm25_avg")
            fig_bot = px.bar(
                bot10, x="pm25_avg", y="city", orientation="h",
                title="🟢 Cleanest Cities (PM2.5)",
                labels={"pm25_avg": "PM2.5 (µg/m³)", "city": "City"},
                color="pm25_avg", color_continuous_scale="Greens_r",
                height=350,
            )
            fig_bot.update_layout(coloraxis_showscale=False)
            st.plotly_chart(fig_bot, use_container_width=True)

    # ── Pollutant breakdown ───────────────────────────────────────────────────
    pol_counts = (
        df.groupby("pollutant_code").size()
        .reset_index(name="records")
        .sort_values("records", ascending=False)
    )
    if not pol_counts.empty:
        fig_pol = px.pie(
            pol_counts, names="pollutant_code", values="records",
            title="Records by Pollutant",
            height=350,
        )
        st.plotly_chart(fig_pol, use_container_width=True)

    # ── Station map (if lat/lon available) ────────────────────────────────────
    if "latitude" in df.columns and "longitude" in df.columns:
        map_df = df[
            df["latitude"].notna() & df["longitude"].notna()
            & (df["pollutant_code"] == "pm2.5")
        ].copy()
        if not map_df.empty:
            map_df = (
                map_df.groupby(["station", "latitude", "longitude"])["value_avg"]
                .mean()
                .reset_index()
                .rename(columns={"value_avg": "pm25_avg"})
            )
            fig_map = px.scatter_mapbox(
                map_df,
                lat="latitude", lon="longitude",
                color="pm25_avg",
                size="pm25_avg",
                hover_name="station",
                color_continuous_scale="RdYlGn_r",
                mapbox_style="carto-positron",
                zoom=4,
                center={"lat": 20.5, "lon": 78.9},
                title="Station Map — Average PM2.5",
                height=500,
            )
            st.plotly_chart(fig_map, use_container_width=True)


def _show_coverage_map_placeholder():
    st.markdown("""
    **Data Coverage will be shown here once records are imported.**
    
    Expected coverage (once CPCB data is collected):
    - **States/UTs**: up to 36
    - **Cities**: up to 300+
    - **Stations**: up to 800+ CAAQMS stations
    - **Pollutants**: PM2.5, PM10, NO₂, SO₂, CO, Ozone, NH₃
    - **Historical depth**: 2015 – present (from CPCB CSV exports)
    """)
