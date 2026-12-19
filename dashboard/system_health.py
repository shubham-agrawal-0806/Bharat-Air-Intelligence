"""
dashboard/system_health.py
System Health dashboard page.
Never exposes API keys.
"""

import streamlit as st

from integrations.api_health import check_all
from database.database import get_connection
from database.database import get_latest_retrieval
from config.settings import has_cpcb_key, has_gemini_key, GEMINI_MODEL
from config.constants import APP_VERSION


def _status_icon(ok: bool) -> str:
    return "🟢" if ok else "🔴"


def render():
    st.header("⚙️ System Health")
    st.caption("Monitor the status of all external services, database, and data collection.")

    # ── Quick Status ──────────────────────────────────────────────────────────
    col1, col2, col3 = st.columns(3)
    col1.metric("App Version", APP_VERSION)
    col2.metric("CPCB Key", "✅ Configured" if has_cpcb_key() else "❌ Missing")
    col3.metric("Gemini Key", "✅ Configured" if has_gemini_key() else "❌ Missing")

    # ── Full Check ────────────────────────────────────────────────────────────
    if st.button("🔍 Run Full Health Check", type="primary"):
        with st.spinner("Checking all services…"):
            health = check_all()

        st.caption(f"Checked at: {health.get('checked_at', 'N/A')}")

        # CPCB
        st.subheader(f"{_status_icon(health['cpcb'].get('connected', False))} CPCB API (data.gov.in)")
        cpcb = health["cpcb"]
        col_a, col_b, col_c = st.columns(3)
        col_a.metric("Connected", "Yes" if cpcb.get("connected") else "No")
        col_b.metric("Authenticated", "Yes" if cpcb.get("authenticated") else "No")
        col_c.metric("Response Time", f"{cpcb.get('response_time_ms', 0):.0f}ms")

        if cpcb.get("records_available"):
            st.info(f"Records available in API: {cpcb['records_available']:,}")
        if cpcb.get("fields_discovered"):
            st.info(f"API fields: {', '.join(cpcb['fields_discovered'])}")
        if cpcb.get("error_message"):
            st.error(f"CPCB Error: {cpcb['error_message']}")
        st.caption(f"API key: {cpcb.get('api_key_masked', '(not set)')}")

        # Gemini
        st.subheader(f"{_status_icon(health['gemini'].get('connected', False))} Google Gemini API")
        gem = health["gemini"]
        col_d, col_e, col_f = st.columns(3)
        col_d.metric("Connected", "Yes" if gem.get("connected") else "No")
        col_e.metric("Authenticated", "Yes" if gem.get("authenticated") else "No")
        col_f.metric("Model", gem.get("model_name", GEMINI_MODEL))
        if gem.get("error_message"):
            st.error(f"Gemini Error: {gem['error_message']}")
        st.caption(f"API key: {gem.get('api_key_masked', '(not set)')}")

        # Database
        st.subheader(f"{_status_icon(health['database'].get('status') == 'ok')} Database (SQLite)")
        db = health["database"]
        col_g, col_h, col_i = st.columns(3)
        col_g.metric("Observations", f"{db.get('total_observations', 0):,}")
        col_h.metric("Stations", db.get("total_stations", 0))
        col_i.metric("Cities", db.get("total_cities", 0))
        if db.get("last_retrieval"):
            st.info(f"Last data retrieval: {db['last_retrieval']}")
        if db.get("error"):
            st.error(f"DB Error: {db['error']}")
        st.caption(f"Database path: {db.get('db_path', 'N/A')}")

    # ── Recent Ingestion Log ──────────────────────────────────────────────────
    st.divider()
    st.subheader("📋 Recent Data Ingestion Log")
    try:
        conn = get_connection()
        import pandas as pd
        log_df = pd.read_sql_query(
            """
            SELECT started_at, finished_at, status,
                   total_records, new_records, duplicate_records,
                   SUBSTR(error_message, 1, 80) AS error_summary
            FROM api_retrieval_log
            ORDER BY id DESC LIMIT 20
            """,
            conn,
        )
        conn.close()
        if log_df.empty:
            st.info("No ingestion log entries yet.")
        else:
            st.dataframe(log_df, use_container_width=True, hide_index=True)
    except Exception as exc:
        st.error(f"Could not read ingestion log: {exc}")

    # ── Configuration Summary ─────────────────────────────────────────────────
    st.divider()
    st.subheader("🔧 Configuration")
    from config.settings import (
        CPCB_PAGE_LIMIT, CPCB_MAX_PAGES, API_TIMEOUT,
        API_MAX_RETRIES, COLLECTION_INTERVAL_MINUTES
    )
    st.json({
        "cpcb_page_limit": CPCB_PAGE_LIMIT,
        "cpcb_max_pages": CPCB_MAX_PAGES,
        "api_timeout_seconds": API_TIMEOUT,
        "api_max_retries": API_MAX_RETRIES,
        "collection_interval_minutes": COLLECTION_INTERVAL_MINUTES,
        "gemini_model": GEMINI_MODEL,
    })
    st.caption("⚠️ API keys are never displayed here.")
