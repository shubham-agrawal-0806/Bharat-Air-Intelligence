"""
dashboard/data_coverage.py
Phase 10 — Data Availability and Coverage page.
Shows station-wise, city-wise, state-wise, pollutant-wise coverage and gaps.
"""

import streamlit as st
import pandas as pd
import plotly.express as px

from database.database_v2 import db_conn, get_coverage_summary, get_station_coverage_df
from data.quality_engine import generate_database_quality_report


def render():
    st.markdown("## 📊 Data Availability & Coverage")
    st.caption("Actual coverage of imported data — not estimates.")

    with db_conn() as conn:
        summary = get_coverage_summary(conn)
        station_rows = get_station_coverage_df(conn)
        quality_report = generate_database_quality_report(conn)

    total_obs = summary.get("total_observations", 0)

    if total_obs == 0:
        st.warning("No data available. Import data first using the **Data Import** page.")
        _show_expected_coverage()
        return

    # ── Overall summary ───────────────────────────────────────────────────────
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total Observations", f"{total_obs:,}")
    c2.metric("Historical", f"{summary.get('historical_observations', 0):,}")
    c3.metric("Live", f"{summary.get('live_observations', 0):,}")
    c4.metric("States Covered", summary.get("total_states", 0))
    c5.metric("Stations", summary.get("total_stations", 0))

    earliest = summary.get("earliest_obs", "—")
    latest   = summary.get("latest_obs", "—")
    if earliest and earliest != "—":
        st.info(f"📅 Data range: **{str(earliest)[:10]}** → **{str(latest)[:10]}**")

    # ── Station & Location Category Breakdown ────────────────────────────────
    with db_conn() as conn:
        cat_rows = conn.execute(
            """
            SELECT COALESCE(location_category, 'physical_station') AS category,
                   COUNT(*) AS stations,
                   SUM(CASE WHEN latitude IS NOT NULL AND longitude IS NOT NULL AND latitude != 0 THEN 1 ELSE 0 END) AS with_coords
            FROM station_master
            GROUP BY category
            """
        ).fetchall()
        prov_rows = conn.execute(
            """
            SELECT COALESCE(provider_name, 'Unknown') AS provider,
                   COUNT(*) AS locations,
                   SUM(CASE WHEN is_mobile = 1 THEN 1 ELSE 0 END) AS mobile_count,
                   MIN(datetime_first) AS earliest,
                   MAX(datetime_last) AS latest
            FROM openaq_locations
            GROUP BY provider
            ORDER BY locations DESC
            """
        ).fetchall()
        pm_avail_rows = conn.execute(
            """
            SELECT sm.location_category AS category,
                   COUNT(DISTINCT CASE WHEN aqo.pollutant_code = 'pm2.5' THEN sm.id END) AS pm25_stations,
                   COUNT(DISTINCT CASE WHEN aqo.pollutant_code = 'pm10' THEN sm.id END) AS pm10_stations,
                   MIN(aqo.obs_timestamp) AS first_obs,
                   MAX(aqo.obs_timestamp) AS last_obs
            FROM station_master sm
            LEFT JOIN air_quality_observations aqo ON aqo.station_master_id = sm.id
            GROUP BY sm.location_category
            """
        ).fetchall()
        matrix_rows = conn.execute(
            """
            SELECT aqo.pollutant_code,
                   CASE
                     WHEN substr(aqo.obs_timestamp, 1, 4) BETWEEN '2015' AND '2017' THEN '2015-2017'
                     WHEN substr(aqo.obs_timestamp, 1, 4) BETWEEN '2018' AND '2020' THEN '2018-2020'
                     WHEN substr(aqo.obs_timestamp, 1, 4) BETWEEN '2021' AND '2023' THEN '2021-2023'
                     WHEN substr(aqo.obs_timestamp, 1, 4) BETWEEN '2024' AND '2026' THEN '2024-2026'
                     ELSE 'Other'
                   END AS period,
                   COUNT(*) AS observations,
                   COUNT(DISTINCT aqo.station_master_id) AS active_stations
            FROM air_quality_observations aqo
            WHERE aqo.pollutant_code IN ('pm2.5', 'pm10', 'no2', 'so2', 'co', 'ozone')
              AND aqo.quality_flag IN ('valid', 'zero')
            GROUP BY aqo.pollutant_code, period
            ORDER BY aqo.pollutant_code, period
            """
        ).fetchall()

    if cat_rows:
        st.subheader("Station Inventory by Category & Verified Coordinates")
        cat_df = pd.DataFrame([dict(r) for r in cat_rows])
        if pm_avail_rows:
            pm_df = pd.DataFrame([dict(r) for r in pm_avail_rows])
            cat_df = cat_df.merge(pm_df, on="category", how="left")
        st.dataframe(cat_df, use_container_width=True, hide_index=True)

    if prov_rows:
        st.subheader("OpenAQ Provider-wise Location Counts")
        st.dataframe(pd.DataFrame([dict(r) for r in prov_rows]), use_container_width=True, hide_index=True)

    if matrix_rows:
        st.subheader("Historical Coverage Matrix (2015–2026)")
        st.caption("⚠️ Actual observation counts and active stations per 3-year window. Earliest-to-latest span does not imply continuous hourly coverage.")
        m_df = pd.DataFrame([dict(r) for r in matrix_rows])
        m_df["avg_obs_per_station"] = (m_df["observations"] / m_df["active_stations"].replace(0, 1)).round(1)
        st.dataframe(m_df, use_container_width=True, hide_index=True)

    # ── Validity breakdown ────────────────────────────────────────────────────
    flag_breakdown = quality_report.get("flag_breakdown", {})
    if flag_breakdown:
        flag_df = pd.DataFrame(list(flag_breakdown.items()), columns=["flag", "count"])
        fig_flags = px.pie(
            flag_df, names="flag", values="count",
            title="Observations by Quality Flag",
            height=320,
            color_discrete_map={
                "valid": "#00b050", "zero": "#92d050",
                "suspected_outlier": "#ff7f00", "negative": "#ff0000",
                "missing_value": "#aaaaaa", "duplicate": "#7030a0",
            },
        )
        st.plotly_chart(fig_flags, use_container_width=True)

    # ── Pollutant coverage ────────────────────────────────────────────────────
    pol_coverage = quality_report.get("pollutant_coverage", [])
    if pol_coverage:
        pol_df = pd.DataFrame(pol_coverage)
        pol_df["valid_pct"] = (pol_df["valid_obs"] / pol_df["total_obs"] * 100).round(1)
        st.subheader("Pollutant Coverage")
        display_cols = [c for c in [
            "pollutant_code", "total_obs", "valid_obs", "valid_pct",
            "station_count", "first_obs", "last_obs",
        ] if c in pol_df.columns]
        st.dataframe(pol_df[display_cols], use_container_width=True, hide_index=True)

        fig_pol = px.bar(
            pol_df.sort_values("total_obs", ascending=False),
            x="pollutant_code", y="total_obs",
            title="Records by Pollutant",
            labels={"total_obs": "Total Records", "pollutant_code": "Pollutant"},
            color="valid_pct",
            color_continuous_scale="RdYlGn",
            height=350,
        )
        st.plotly_chart(fig_pol, use_container_width=True)

    # ── Station coverage table ─────────────────────────────────────────────────
    if station_rows:
        st.subheader("Station Coverage")
        st_df = pd.DataFrame(station_rows)
        display_cols = [c for c in [
            "station_name", "state_name", "city_name",
            "total_obs", "first_obs", "last_obs",
            "pollutants_available", "status",
        ] if c in st_df.columns]
        st.dataframe(
            st_df[display_cols].head(200),
            use_container_width=True, hide_index=True,
        )

        # Station count by state
        if "state_name" in st_df.columns:
            by_state = (
                st_df.groupby("state_name")
                .agg(stations=("station_name", "count"), total_obs=("total_obs", "sum"))
                .reset_index()
                .sort_values("total_obs", ascending=False)
                .head(30)
            )
            fig_state = px.bar(
                by_state, x="state_name", y="stations",
                title="Monitoring Stations per State",
                labels={"stations": "No. of Stations", "state_name": "State"},
                height=380,
            )
            fig_state.update_layout(xaxis_tickangle=-45)
            st.plotly_chart(fig_state, use_container_width=True)

    # ── Source breakdown ──────────────────────────────────────────────────────
    source_coverage = quality_report.get("source_coverage", [])
    if source_coverage:
        st.subheader("Source-wise Data Quality")
        sc_df = pd.DataFrame(source_coverage)
        if "valid_obs" in sc_df.columns and "total_obs" in sc_df.columns:
            sc_df["valid_pct"] = (sc_df["valid_obs"] / sc_df["total_obs"].replace(0, 1) * 100).round(1)
        st.dataframe(sc_df, use_container_width=True, hide_index=True)

    # ── Type split ────────────────────────────────────────────────────────────
    type_split = quality_report.get("source_type_split", {})
    if type_split:
        type_df = pd.DataFrame(list(type_split.items()), columns=["type", "count"])
        fig_type = px.pie(
            type_df, names="type", values="count",
            title="Historical vs Live Data Split",
            height=300,
        )
        st.plotly_chart(fig_type, use_container_width=True)


def _show_expected_coverage():
    st.markdown("""
    ### Expected Coverage (once data is imported)

    | Category | Expected Coverage |
    |---|---|
    | States/UTs | Up to 36 |
    | Cities | 100–300+ |
    | Stations (CAAQMS) | 500–800+ |
    | Historical depth | 2015 – present |
    | Pollutants | PM2.5, PM10, NO₂, SO₂, CO, Ozone, NH₃ |
    | Frequency | Hourly (CPCB CAAQMS) |

    **To add historical data:**
    1. Export CSV files from [CPCB CCR Portal](https://app.cpcbccr.com)
    2. Create a metadata sidecar `.meta.json` for each file
    3. Place both in `data/historical_csv/`
    4. Run ingestion from the **Data Import** page
    """)
