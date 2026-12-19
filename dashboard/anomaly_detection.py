"""
dashboard/anomaly_detection.py
Anomaly Detection dashboard page.
"""

import streamlit as st
import pandas as pd
import plotly.express as px

from data.storage import get_observations_df, get_cities, get_pollutants
from models.anomaly_detector import detect_anomalies, get_anomaly_summary
from config.constants import KNOWN_POLLUTANTS, MIN_TRAINING_RECORDS


def render():
    st.header("🔍 Anomaly Detection")
    st.caption(
        "Uses Isolation Forest to identify unusual pollutant readings. "
        "Flags observations that deviate significantly from normal patterns."
    )

    cities = get_cities()
    pollutants = get_pollutants()

    if not pollutants:
        st.info("No data available yet.")
        return

    col1, col2 = st.columns(2)
    with col1:
        city_filter = st.selectbox("City (optional)", ["All Cities"] + cities)
        city_filter = None if city_filter == "All Cities" else city_filter
    with col2:
        pol_filter = st.selectbox(
            "Pollutant (optional)",
            ["All Pollutants"] + pollutants,
            format_func=lambda p: p if p == "All Pollutants"
            else KNOWN_POLLUTANTS.get(p, {}).get("name", p.upper()),
        )
        pol_filter = None if pol_filter == "All Pollutants" else pol_filter

    df = get_observations_df(city=city_filter, limit=20000)
    if df.empty:
        st.warning("No data available for the selected filters.")
        return

    if len(df) < MIN_TRAINING_RECORDS:
        st.warning(
            f"Only {len(df)} records available. "
            f"Anomaly detection requires at least {MIN_TRAINING_RECORDS} records."
        )
        return

    if st.button("🔍 Run Anomaly Detection", type="primary"):
        with st.spinner("Running Isolation Forest…"):
            result_df = detect_anomalies(df, pollutant=pol_filter)

        if "anomaly" not in result_df.columns:
            st.error("Anomaly detection failed. Check the application log.")
            return

        summary = get_anomaly_summary(result_df)

        # Summary metrics
        col_a, col_b, col_c = st.columns(3)
        col_a.metric("Total Records", summary["total"])
        col_b.metric("Anomalies Detected", summary["anomalies"])
        col_c.metric("Anomaly Rate", f"{summary['anomaly_rate_pct']}%")

        if summary["top_cities"]:
            st.info(f"Cities with most anomalies: {', '.join(summary['top_cities'])}")

        # Anomaly scatter
        anomalies_df = result_df[result_df["anomaly"] == True]
        normal_df = result_df[result_df["anomaly"] == False]

        if anomalies_df.empty:
            st.success("✅ No anomalies detected in the current dataset.")
        else:
            st.subheader("🔴 Flagged Anomalous Observations")

            display_cols = [c for c in [
                "city", "station", "pollutant_id", "pollutant_avg",
                "pollutant_unit", "source_timestamp", "quality_flag"
            ] if c in anomalies_df.columns]

            st.dataframe(
                anomalies_df[display_cols].rename(columns={
                    "city": "City",
                    "station": "Station",
                    "pollutant_id": "Pollutant",
                    "pollutant_avg": "Avg Value",
                    "pollutant_unit": "Unit",
                    "source_timestamp": "Timestamp",
                    "quality_flag": "Quality Flag",
                }),
                use_container_width=True,
                hide_index=True,
            )

            # Scatter: normal vs anomalous
            if "pollutant_avg" in result_df.columns and "pollutant_id" in result_df.columns:
                result_df["Type"] = result_df["anomaly"].map(
                    {True: "Anomaly", False: "Normal"}
                )
                fig = px.scatter(
                    result_df[result_df["pollutant_avg"].notna()],
                    x="source_timestamp",
                    y="pollutant_avg",
                    color="Type",
                    color_discrete_map={"Normal": "#3b82d4", "Anomaly": "#ef4444"},
                    facet_row="pollutant_id" if pol_filter is None else None,
                    title="Normal vs Anomalous Observations",
                    labels={"pollutant_avg": "Avg Concentration", "source_timestamp": "Timestamp"},
                    height=450,
                )
                st.plotly_chart(fig, use_container_width=True)

        with st.expander("ℹ️ How anomaly detection works"):
            st.markdown("""
            **Isolation Forest** is an unsupervised machine learning algorithm that detects
            anomalies by randomly isolating observations.

            - Anomalies are few and different — they require fewer splits to isolate.
            - The `contamination` parameter (default 5%) controls the expected fraction of anomalies.
            - Flagged observations may represent: equipment malfunctions, genuine pollution events,
              data entry errors, or unusual atmospheric conditions.
            - The original data is preserved; only the `anomaly` label is added.
            """)
