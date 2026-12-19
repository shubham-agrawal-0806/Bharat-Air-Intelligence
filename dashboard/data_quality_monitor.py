"""
dashboard/data_quality_monitor.py
Phase 10 — Data Quality Monitoring page.
Displays quality check results, outlier details, gap analysis and source reliability.
"""

import streamlit as st
import pandas as pd
import plotly.express as px

from database.database_v2 import db_conn
from data.quality_engine import generate_database_quality_report


def render():
    st.markdown("## 🔍 Data Quality Monitoring")
    st.caption(
        "Quality flags are applied automatically during ingestion. "
        "Outliers are retained with a flag — not removed."
    )

    with db_conn() as conn:
        report = generate_database_quality_report(conn)
        # Quality results table
        dq_rows = conn.execute(
            """
            SELECT dqr.check_name, dqr.check_category, dqr.result,
                   dqr.description, dqr.original_value, dqr.action_taken,
                   dqr.logged_at,
                   sm.station_name, s.name AS state_name
            FROM data_quality_results dqr
            LEFT JOIN station_master sm ON sm.id = dqr.station_master_id
            LEFT JOIN states s ON s.id = sm.state_id
            ORDER BY dqr.logged_at DESC
            LIMIT 2000
            """
        ).fetchall()

    total_obs = report.get("total_observations", 0)
    if total_obs == 0:
        st.info("No data yet. Import data first.")
        return

    # ── 5-Tier Station Freshness (by latest actual observation, not retrieval) ─
    from datetime import datetime, timedelta, timezone
    with db_conn() as conn:
        fresh_rows = conn.execute(
            """
            SELECT sm.id, sm.station_name, sm.location_category,
                   MAX(CASE WHEN aqo.quality_flag IN ('valid', 'zero') AND aqo.value_avg IS NOT NULL
                            THEN aqo.obs_timestamp END) AS latest_obs
            FROM station_master sm
            LEFT JOIN air_quality_observations aqo ON aqo.station_master_id = sm.id
            WHERE sm.location_category != 'monthly_average'
            GROUP BY sm.id
            """
        ).fetchall()
        unit_rows = conn.execute(
            """
            SELECT pollutant_code, COUNT(DISTINCT unit) AS distinct_norm_units,
                   GROUP_CONCAT(DISTINCT unit) AS norm_units,
                   COUNT(DISTINCT unit_original) AS distinct_orig_units
            FROM air_quality_observations
            GROUP BY pollutant_code
            """
        ).fetchall()
        dup_groups = conn.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT station_master_id, pollutant_code, obs_timestamp, data_source_id, COUNT(*) c
                FROM air_quality_observations
                GROUP BY station_master_id, pollutant_code, obs_timestamp, data_source_id
                HAVING c > 1
            )
            """
        ).fetchone()[0]

    now_ist = datetime.now(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None)
    fresh_counts = {
        "Fresh (<=2h)": 0,
        "Delayed (2-6h)": 0,
        "Stale (6-24h)": 0,
        "Very Stale (>24h)": 0,
        "No Valid Observations": 0,
    }
    for r in fresh_rows:
        ts = pd.to_datetime(r["latest_obs"], errors="coerce")
        if pd.isna(ts):
            fresh_counts["No Valid Observations"] += 1
        else:
            age_h = (now_ist - ts.to_pydatetime()).total_seconds() / 3600.0
            if age_h <= 2.0:
                fresh_counts["Fresh (<=2h)"] += 1
            elif age_h <= 6.0:
                fresh_counts["Delayed (2-6h)"] += 1
            elif age_h <= 24.0:
                fresh_counts["Stale (6-24h)"] += 1
            else:
                fresh_counts["Very Stale (>24h)"] += 1

    st.subheader("⏱️ Station Data Freshness (Latest Observation Timestamp)")
    fc1, fc2, fc3, fc4, fc5 = st.columns(5)
    fc1.metric("Fresh (<=2h)", fresh_counts["Fresh (<=2h)"])
    fc2.metric("Delayed (2-6h)", fresh_counts["Delayed (2-6h)"])
    fc3.metric("Stale (6-24h)", fresh_counts["Stale (6-24h)"])
    fc4.metric("Very Stale (>24h)", fresh_counts["Very Stale (>24h)"])
    fc5.metric("No Valid Obs", fresh_counts["No Valid Observations"])

    with st.expander(f"🧪 Unit Consistency & Duplicate Audit (Duplicate Groups: {dup_groups})"):
        if unit_rows:
            st.dataframe(pd.DataFrame([dict(r) for r in unit_rows]), use_container_width=True, hide_index=True)

    valid_pct = report.get("valid_pct", 0)

    # ── Top metrics ───────────────────────────────────────────────────────────
    flag_breakdown = report.get("flag_breakdown", {})
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Records", f"{total_obs:,}")
    c2.metric("✅ Valid", f"{flag_breakdown.get('valid', 0):,}")
    c3.metric("⚠️ Flagged", f"{sum(v for k, v in flag_breakdown.items() if k != 'valid'):,}")
    c4.metric("Valid %", f"{valid_pct:.1f}%")

    # ── Flag breakdown chart ──────────────────────────────────────────────────
    if flag_breakdown:
        fd = pd.DataFrame(list(flag_breakdown.items()), columns=["flag", "count"])
        fig = px.bar(
            fd.sort_values("count", ascending=False),
            x="flag", y="count",
            title="Records by Quality Flag",
            color="flag",
            color_discrete_map={
                "valid": "#00b050", "zero": "#92d050",
                "suspected_outlier": "#ff7f00", "negative": "#ff0000",
                "missing_value": "#aaaaaa", "duplicate": "#7030a0",
                "missing_timestamp": "#6666aa",
            },
            height=320,
        )
        st.plotly_chart(fig, use_container_width=True)

    # ── Station quality ───────────────────────────────────────────────────────
    station_coverage = report.get("station_coverage", [])
    if station_coverage:
        st.subheader("Station Data Quality")
        sc_df = pd.DataFrame(station_coverage)
        if "valid_obs" in sc_df.columns and "total_obs" in sc_df.columns:
            sc_df["valid_pct"] = (
                sc_df["valid_obs"] / sc_df["total_obs"].replace(0, 1) * 100
            ).round(1)
            sc_df["missing_pct"] = (100 - sc_df["valid_pct"]).round(1)

        display_cols = [c for c in [
            "station_name", "state_name", "city_name",
            "total_obs", "valid_obs", "valid_pct",
            "first_obs", "last_obs", "n_pollutants",
        ] if c in sc_df.columns]
        st.dataframe(sc_df[display_cols].head(100), use_container_width=True, hide_index=True)

        # Completeness bar chart
        if "valid_pct" in sc_df.columns:
            top_sc = sc_df[sc_df["total_obs"] > 50].sort_values("valid_pct").head(20)
            if not top_sc.empty:
                fig_sc = px.bar(
                    top_sc,
                    x="valid_pct", y="station_name", orientation="h",
                    title="Stations with Lowest Data Validity %",
                    labels={"valid_pct": "Valid %", "station_name": "Station"},
                    color="valid_pct",
                    color_continuous_scale="RdYlGn",
                    height=400,
                )
                st.plotly_chart(fig_sc, use_container_width=True)

    # ── Quality check log ─────────────────────────────────────────────────────
    if dq_rows:
        st.subheader("Quality Check Log (latest 2000 entries)")
        dq_df = pd.DataFrame([dict(r) for r in dq_rows])
        st.dataframe(dq_df, use_container_width=True, hide_index=True)
    else:
        st.info("No detailed quality check logs yet. Quality checks are logged during ingestion.")

    # ── Methodology notes ─────────────────────────────────────────────────────
    with st.expander("ℹ️ Quality Check Methodology"):
        st.markdown("""
        **Checks applied during ingestion:**
        - **Missing timestamp**: observation with no time reference
        - **Missing value**: null pollutant measurement
        - **Negative value**: physically impossible (< 0)
        - **Physical bounds**: values outside known plausible range per pollutant
        - **IQR outlier**: value more than 3× IQR above/below Q1/Q3
        - **Duplicate record**: same station + pollutant + timestamp from same source
        - **Sensor discontinuity**: abrupt jumps > 10× previous value

        **Principles:**
        - Outliers are **retained** with `suspected_outlier` flag — not automatically removed
        - Missing gaps are **not filled** with interpolated values
        - Original values are always preserved alongside quality flags
        - Different sources may legitimately provide conflicting observations — both are retained
        """)
