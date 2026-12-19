"""
app.py
Bharat Air Intelligence — Main Streamlit Application Entry Point.
Version 2.0 — National historical data platform.
"""

import streamlit as st

# ── Page config must be the first Streamlit call ─────────────────────────────
st.set_page_config(
    page_title="Bharat Air Intelligence",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        "About": (
            "**Bharat Air Intelligence v2**\n"
            "AI-Based Air Pollution Monitoring, Analysis and Prediction Platform for India.\n\n"
            "Data sources: CPCB (data.gov.in), CPCB Historical CSV, India AQ Portal (AQMSAT)\n"
            "AI: Google Gemini\n"
            "Coverage: National | Historical from 2015 | 36 States/UTs"
        )
    },
)

# ── Initialise logging and database ──────────────────────────────────────────
from utils.logging_config import setup_logging, get_logger
setup_logging()
logger = get_logger("app")

from database.database import init_database
from database.database_v2 import init_database_v2, db_conn, seed_reference_data

init_database()
init_database_v2()

# Seed reference data (idempotent)
try:
    with db_conn() as conn:
        seed_reference_data(conn)
except Exception as e:
    logger.warning("Reference data seeding failed (may already exist): %s", e)

# ── Import dashboard pages ────────────────────────────────────────────────────
from dashboard import (
    overview,
    live_air_quality,
    city_analysis,
    station_analysis,
    pollutant_analysis,
    aqi_page,
    ai_assistant,
    forecasting,
    anomaly_detection,
    reports,
    system_health,
)

# New v2 pages
from dashboard import (
    national_overview,
    historical_explorer,
    data_coverage,
    data_quality_monitor,
    model_evaluation,
    data_import,
)

from config.constants import APP_NAME, APP_TAGLINE, APP_VERSION

# ── Sidebar Navigation ────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown(
        f"""
        <div style="text-align:center;padding:8px 0 4px 0;">
            <span style="font-size:2.2em">🌿</span><br/>
            <span style="font-size:1.1em;font-weight:700;color:#1f2328;">{APP_NAME}</span><br/>
            <span style="font-size:0.75em;color:#57606a;">{APP_TAGLINE}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.divider()

    st.caption("**National Platform**")
    page = st.radio(
        "Navigation",
        [
            "🗺️ National Overview",
            "🏠 Overview (Live)",
            "🌬️ Live Air Quality",
            "📅 Historical Data",
            "🏙️ City Comparison",
            "📡 Station Analysis",
            "🧪 Pollutant Analysis",
            "🌡️ AQI Analysis",
            "📊 Data Coverage",
            "🔍 Data Quality",
            "🔮 Forecasting",
            "📈 Model Evaluation",
            "🤖 AI Assistant",
            "⚠️ Anomaly Detection",
            "📄 Reports & Export",
            "📥 Data Import",
            "⚙️ System Health",
        ],
        label_visibility="collapsed",
    )

    st.divider()
    st.caption(f"v2.0 • CPCB/data.gov.in • AQMSAT • Gemini")

# ── Page Router ───────────────────────────────────────────────────────────────
try:
    if page == "🗺️ National Overview":
        national_overview.render()
    elif page == "🏠 Overview (Live)":
        overview.render()
    elif page == "🌬️ Live Air Quality":
        live_air_quality.render()
    elif page == "📅 Historical Data":
        historical_explorer.render()
    elif page == "🏙️ City Comparison":
        city_analysis.render()
    elif page == "📡 Station Analysis":
        station_analysis.render()
    elif page == "🧪 Pollutant Analysis":
        pollutant_analysis.render()
    elif page == "🌡️ AQI Analysis":
        aqi_page.render()
    elif page == "📊 Data Coverage":
        data_coverage.render()
    elif page == "🔍 Data Quality":
        data_quality_monitor.render()
    elif page == "🔮 Forecasting":
        forecasting.render()
    elif page == "📈 Model Evaluation":
        model_evaluation.render()
    elif page == "🤖 AI Assistant":
        ai_assistant.render()
    elif page == "⚠️ Anomaly Detection":
        anomaly_detection.render()
    elif page == "📄 Reports & Export":
        reports.render()
    elif page == "📥 Data Import":
        data_import.render()
    elif page == "⚙️ System Health":
        system_health.render()

except Exception as exc:
    import traceback
    logger.exception("Unhandled exception on page '%s'", page)
    st.error(
        f"An unexpected error occurred on this page. "
        f"Check the application logs for details.\n\n"
        f"**Error:** `{exc}`"
    )
    with st.expander("🔍 Technical Details"):
        st.code(traceback.format_exc())
