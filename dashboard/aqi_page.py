"""
dashboard/aqi_page.py
AQI Analysis dashboard page.
"""

import streamlit as st
import pandas as pd
import plotly.graph_objects as go

from data.storage import get_latest_per_station, get_cities
from analytics.aqi_calculator import calculate_aqi, aqi_for_station_latest
from config.constants import AQI_CATEGORIES, get_aqi_category, KNOWN_POLLUTANTS


def _aqi_gauge(aqi_value: int, label: str, color: str) -> go.Figure:
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=aqi_value,
        title={"text": label},
        gauge={
            "axis": {"range": [0, 500]},
            "bar": {"color": color},
            "steps": [
                {"range": [0, 50],   "color": "#00b050"},
                {"range": [51, 100], "color": "#92d050"},
                {"range": [101, 200],"color": "#ffff00"},
                {"range": [201, 300],"color": "#ff7f00"},
                {"range": [301, 400],"color": "#ff0000"},
                {"range": [401, 500],"color": "#7030a0"},
            ],
        },
    ))
    fig.update_layout(height=250, margin=dict(t=40, b=0))
    return fig


def render():
    st.header("🌡️ AQI Analysis")
    st.caption(
        "Air Quality Index calculated using CPCB National AQI methodology. "
        "This is a **derived calculation** based on collected pollutant readings — "
        "not the official AQI published by CPCB."
    )

    latest_df = get_latest_per_station()

    if latest_df.empty:
        st.info("No data available yet. Collect data from the Overview page first.")
        return

    cities = latest_df["city"].unique().tolist() if "city" in latest_df.columns else []
    if not cities:
        st.info("No city data available.")
        return

    selected_city = st.selectbox("Select City", sorted(cities))

    city_df = latest_df[latest_df["city"] == selected_city]

    if city_df.empty:
        st.warning(f"No data for {selected_city}.")
        return

    aqi_result = aqi_for_station_latest(city_df)
    aqi_val = aqi_result.get("aqi")

    # AQI display
    col_gauge, col_detail = st.columns([1, 2])
    with col_gauge:
        if aqi_val:
            cat = aqi_result.get("category", "N/A")
            color = aqi_result.get("color", "#808080")
            fig_gauge = _aqi_gauge(aqi_val, f"AQI — {selected_city}", color)
            st.plotly_chart(fig_gauge, use_container_width=True)
        else:
            st.info("AQI cannot be calculated — insufficient pollutant data.")

    with col_detail:
        st.markdown(f"#### {selected_city} — AQI Details")
        if aqi_val:
            cat = aqi_result.get("category")
            dom = aqi_result.get("dominant_pollutant", "N/A")
            color = aqi_result.get("color", "#808080")
            text_color = aqi_result.get("text_color", "#fff")
            st.markdown(
                f"""<div style="background:{color};color:{text_color};padding:10px;
                border-radius:6px;font-weight:bold;text-align:center;">
                {cat}</div>""",
                unsafe_allow_html=True,
            )
            st.markdown(f"**AQI Value:** {aqi_val}")
            st.markdown(f"**Dominant Pollutant:** {dom.upper() if dom else 'N/A'}")
            st.markdown(f"**Calculation Status:** {aqi_result.get('status', 'N/A')}")
            st.caption(aqi_result.get("note", ""))

        # Sub-indices
        sub = aqi_result.get("sub_indices", {})
        if sub:
            sub_df = pd.DataFrame(
                [(k.upper(), round(v, 1)) for k, v in sub.items()],
                columns=["Pollutant", "Sub-Index"],
            ).sort_values("Sub-Index", ascending=False)
            st.dataframe(sub_df, use_container_width=True, hide_index=True)

    # AQI Legend
    st.subheader("📖 AQI Categories Reference")
    for cat in AQI_CATEGORIES:
        lo, hi = cat["range"]
        st.markdown(
            f"""<div style="display:inline-block;background:{cat['color']};
            color:{cat['text_color']};padding:4px 12px;margin:2px;border-radius:4px;
            font-size:0.9em;">{lo}–{hi}: {cat['label']}</div>""",
            unsafe_allow_html=True,
        )

    # Methodology note
    with st.expander("📐 AQI Calculation Methodology"):
        st.markdown("""
        **AQI calculation follows the CPCB National AQI methodology:**
        - Sub-indices are calculated for each available pollutant using official breakpoints.
        - The final AQI is the **maximum sub-index** across all available pollutants.
        - The pollutant contributing the highest sub-index is the **dominant pollutant**.
        - AQI is only calculated when at least one pollutant has a valid average reading.
        - Partial AQI (not all standard pollutants available) is clearly marked.
        - This application calculates AQI from collected observations — it is **not** the
          official AQI published by CPCB.
        """)
