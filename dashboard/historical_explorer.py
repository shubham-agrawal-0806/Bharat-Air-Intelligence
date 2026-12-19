"""
dashboard/historical_explorer.py
Phase 10 — Historical Data Explorer page.
Allows exploring time-series data by station, city, pollutant and date range.
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from database.database_v2 import db_conn


def render():
    st.markdown("## 📅 Historical Data Explorer")
    st.caption("Explore air quality time-series from all ingested historical and live sources.")

    # ── Load filter options ───────────────────────────────────────────────────
    with db_conn() as conn:
        states = [r[0] for r in conn.execute(
            "SELECT DISTINCT name FROM states WHERE id IN (SELECT state_id FROM station_master) ORDER BY name"
        ).fetchall()]
        all_pollutants = [r[0] for r in conn.execute(
            "SELECT DISTINCT pollutant_code FROM air_quality_observations ORDER BY pollutant_code"
        ).fetchall()]

    # Fallback to v1 data sources if v2 tables empty
    if not states or not all_pollutants:
        try:
            from data.storage import get_states, get_pollutants
            states = get_states()
            all_pollutants = get_pollutants()
        except Exception:
            pass

    if not states and not all_pollutants:
        st.info("📭 No historical data available yet. Import data using the **Data Import** page.")
        return

    # ── Filters ───────────────────────────────────────────────────────────────
    with st.sidebar:
        st.markdown("### 🔍 Filters")
        selected_state = st.selectbox("State/UT", ["All"] + sorted(states))
        selected_pollutant = st.selectbox("Pollutant", all_pollutants or ["pm2.5"])
        date_from = st.date_input("From date", value=pd.Timestamp("2020-01-01").date())
        date_to = st.date_input("To date", value=pd.Timestamp.today().date())
        source_type = st.radio("Data source type", ["All", "Historical", "Live"])

    source_filter = ""
    if source_type == "Historical":
        source_filter = "AND aqo.source_type = 'historical'"
    elif source_type == "Live":
        source_filter = "AND aqo.source_type = 'live'"

    state_filter_sql = ""
    state_params = []
    if selected_state != "All":
        state_filter_sql = "AND s.name = ?"
        state_params = [selected_state]

    # ── Load data ─────────────────────────────────────────────────────────────
    with db_conn() as conn:
        query = f"""
        SELECT
            aqo.obs_timestamp,
            aqo.value_avg,
            aqo.quality_flag,
            aqo.source_type,
            sm.station_name,
            s.name  AS state_name,
            c.name  AS city_name,
            ds.display_name AS source_display
        FROM air_quality_observations aqo
        JOIN station_master sm ON sm.id = aqo.station_master_id
        LEFT JOIN states s ON s.id = sm.state_id
        LEFT JOIN cities c ON c.id = sm.city_id
        LEFT JOIN data_sources ds ON ds.id = aqo.data_source_id
        WHERE aqo.pollutant_code = ?
          AND aqo.obs_timestamp BETWEEN ? AND ?
          AND aqo.quality_flag IN ('valid', 'zero', 'suspected_outlier')
          {source_filter}
          {state_filter_sql}
        ORDER BY aqo.obs_timestamp
        LIMIT 100000
        """
        params = [selected_pollutant, str(date_from), str(date_to)] + state_params
        rows = conn.execute(query, params).fetchall()

    df = pd.DataFrame([dict(r) for r in rows]) if rows else pd.DataFrame()

    # Fallback to v1
    if df.empty:
        try:
            from database.database import get_connection
            conn_v1 = get_connection()
            q = """
            SELECT o.source_timestamp AS obs_timestamp,
                   o.pollutant_avg AS value_avg,
                   o.quality_flag,
                   'live' AS source_type,
                   s.station_name, l.state AS state_name, l.city AS city_name,
                   'CPCB Live API' AS source_display
            FROM observations o
            JOIN stations s ON s.id = o.station_id
            JOIN locations l ON l.id = s.location_id
            WHERE o.pollutant_id = ? AND o.source_timestamp BETWEEN ? AND ?
            ORDER BY o.source_timestamp LIMIT 50000
            """
            rows_v1 = conn_v1.execute(q, (selected_pollutant, str(date_from), str(date_to))).fetchall()
            conn_v1.close()
            if rows_v1:
                df = pd.DataFrame([dict(r) for r in rows_v1])
        except Exception:
            pass

    if df.empty:
        st.warning(f"No data found for **{selected_pollutant}** in the selected date range and filters.")
        return

    df["obs_timestamp"] = pd.to_datetime(df["obs_timestamp"], errors="coerce")
    df = df.dropna(subset=["obs_timestamp"])

    total_records = len(df)
    valid_records = int((df["quality_flag"] == "valid").sum())
    outlier_records = int((df["quality_flag"] == "suspected_outlier").sum())

    # ── Summary metrics ───────────────────────────────────────────────────────
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Records", f"{total_records:,}")
    col2.metric("Valid", f"{valid_records:,}")
    col3.metric("Flagged Outliers", f"{outlier_records:,}")
    col4.metric("Stations", df["station_name"].nunique() if "station_name" in df.columns else "—")

    # ── City selector for drill-down ──────────────────────────────────────────
    if "city_name" in df.columns:
        cities = sorted(df["city_name"].dropna().unique().tolist())
        selected_city = st.selectbox("Filter by city (optional)", ["All"] + cities)
        if selected_city != "All":
            df = df[df["city_name"] == selected_city]

    # ── Time series & aggregation views ──────────────────────────────────────
    if "station_name" in df.columns:
        view_mode = st.radio(
            "Analysis View",
            [
                "Hourly Measurements (Raw)",
                "Daily Calculated Average",
                "Monthly Calculated Average",
                "City Comparison",
                "Station Comparison",
            ],
            horizontal=True,
        )

        valid_only = df[df["quality_flag"].isin(["valid", "zero"])].copy()
        top_stations = valid_only["station_name"].value_counts().head(10).index.tolist()
        if "unit" in valid_only.columns and not valid_only["unit"].dropna().empty:
            unit_label = str(valid_only["unit"].dropna().iloc[0])
        elif selected_pollutant == "aqi":
            unit_label = "AQI"
        else:
            unit_label = KNOWN_POLLUTANTS.get(selected_pollutant, {}).get("unit", "µg/m³")

        if view_mode == "Hourly Measurements (Raw)":
            st.caption("📡 **[Historical / Live Raw Hourly Measurements]** — no interpolation or aggregation.")
            chart_df = valid_only[valid_only["station_name"].isin(top_stations)].tail(10000)
            if not chart_df.empty:
                fig = px.line(
                    chart_df, x="obs_timestamp", y="value_avg", color="station_name",
                    title=f"{selected_pollutant.upper()} — Raw Hourly Measurements ({unit_label})",
                    labels={"value_avg": f"{selected_pollutant.upper()} ({unit_label})", "obs_timestamp": "Time (IST)", "station_name": "Station"},
                    height=440,
                )
                fig.update_traces(line_width=1)
                st.plotly_chart(fig, use_container_width=True)

        elif view_mode == "Daily Calculated Average":
            st.caption("📊 **[Calculated Aggregate]** — daily mean computed from valid hourly observations.")
            valid_only["date"] = valid_only["obs_timestamp"].dt.date
            daily_df = (
                valid_only[valid_only["station_name"].isin(top_stations)]
                .groupby(["date", "station_name"], as_index=False)["value_avg"]
                .mean()
            )
            if not daily_df.empty:
                fig = px.line(
                    daily_df, x="date", y="value_avg", color="station_name",
                    title=f"{selected_pollutant.upper()} — Daily Calculated Average ({unit_label})",
                    labels={"value_avg": f"Daily Mean {selected_pollutant.upper()} ({unit_label})", "date": "Date"},
                    height=440,
                )
                st.plotly_chart(fig, use_container_width=True)

        elif view_mode == "Monthly Calculated Average":
            st.caption("📊 **[Calculated Aggregate]** — monthly mean computed from valid observations.")
            valid_only["month"] = valid_only["obs_timestamp"].dt.to_period("M").astype(str)
            monthly_df = (
                valid_only[valid_only["station_name"].isin(top_stations)]
                .groupby(["month", "station_name"], as_index=False)["value_avg"]
                .mean()
            )
            if not monthly_df.empty:
                fig = px.line(
                    monthly_df, x="month", y="value_avg", color="station_name",
                    title=f"{selected_pollutant.upper()} — Monthly Calculated Average ({unit_label})",
                    labels={"value_avg": f"Monthly Mean {selected_pollutant.upper()} ({unit_label})", "month": "Month"},
                    height=440,
                )
                st.plotly_chart(fig, use_container_width=True)

        elif view_mode == "City Comparison" and "city_name" in valid_only.columns:
            st.caption("📊 **[Calculated Aggregate]** — mean concentration across cities in selected period.")
            city_cmp = (
                valid_only.groupby("city_name", as_index=False)["value_avg"]
                .agg(["mean", "count"])
                .reset_index()
                .sort_values("mean", ascending=False)
                .head(20)
            )
            if not city_cmp.empty:
                fig = px.bar(
                    city_cmp, x="city_name", y="mean",
                    title=f"Top 20 Cities by Mean {selected_pollutant.upper()} ({unit_label})",
                    labels={"mean": f"Mean {selected_pollutant.upper()} ({unit_label})", "city_name": "City"},
                    height=420,
                )
                st.plotly_chart(fig, use_container_width=True)

        elif view_mode == "Station Comparison":
            st.caption("📊 **[Calculated Aggregate]** — mean concentration across stations in selected period.")
            st_cmp = (
                valid_only.groupby("station_name", as_index=False)["value_avg"]
                .agg(["mean", "count"])
                .reset_index()
                .sort_values("mean", ascending=False)
                .head(20)
            )
            if not st_cmp.empty:
                fig = px.bar(
                    st_cmp, x="station_name", y="mean",
                    title=f"Top 20 Stations by Mean {selected_pollutant.upper()} ({unit_label})",
                    labels={"mean": f"Mean {selected_pollutant.upper()} ({unit_label})", "station_name": "Station"},
                    height=420,
                )
                st.plotly_chart(fig, use_container_width=True)

    # ── Descriptive statistics ────────────────────────────────────────────────
    with st.expander("📊 Descriptive Statistics"):
        valid_df = df[df["quality_flag"] == "valid"]["value_avg"]
        if not valid_df.empty:
            stats = valid_df.describe()
            st.dataframe(stats.to_frame().T, use_container_width=True)

    # ── Data table ────────────────────────────────────────────────────────────
    with st.expander("📋 Raw Data (first 500 rows)"):
        display_cols = [c for c in [
            "obs_timestamp", "state_name", "city_name", "station_name",
            "value_avg", "quality_flag", "source_type", "source_display",
        ] if c in df.columns]
        st.dataframe(df[display_cols].head(500), use_container_width=True, hide_index=True)

    # ── Export ────────────────────────────────────────────────────────────────
    csv_data = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        "⬇️ Download as CSV",
        csv_data,
        file_name=f"bharat_air_{selected_pollutant}_{date_from}_{date_to}.csv",
        mime="text/csv",
    )
