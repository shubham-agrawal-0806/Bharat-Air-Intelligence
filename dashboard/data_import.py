"""
dashboard/data_import.py
Phase 10 — Data Import and Ingestion Management page.
Provides controls for all ingestion sources, job tracking and status.
"""

import streamlit as st
import pandas as pd
import plotly.express as px
from pathlib import Path

from database.database_v2 import db_conn, get_ingestion_jobs, get_all_data_sources
from integrations.source_discovery import run_source_discovery
from integrations.historical_ingestor import (
    ingest_all_csv_files,
    HISTORICAL_CSV_DIR,
)
from integrations.aqmsat_ingestor import (
    run_national_aqi_acquisition,
    run_national_monthly_acquisition,
    run_national_hourly_acquisition,
)
from data.ingestion import run_ingestion


def render():
    st.markdown("## 📥 Data Import & Ingestion Management")
    st.caption(
        "Manage data collection from all configured sources. "
        "All imports are idempotent — re-running will skip already-ingested records."
    )

    tabs = st.tabs([
        "🔴 Live API",
        "📂 Historical CSV",
        "🌐 India AQ Portal (AQMSAT)",
        "🔎 Source Discovery",
        "📋 Job History",
    ])

    # ── Tab 1: Live CPCB API ──────────────────────────────────────────────────
    with tabs[0]:
        st.subheader("🔴 CPCB Real-Time API (data.gov.in)")
        st.markdown(
            "Fetches current/near-real-time readings from CPCB CAAQMS network. "
            "Requires `DATA_GOV_API_KEY` in `.env`."
        )

        col1, col2 = st.columns(2)
        with col1:
            state_filter = st.text_input("Filter by state (optional)", placeholder="e.g. Delhi")
        with col2:
            city_filter = st.text_input("Filter by city (optional)", placeholder="e.g. Mumbai")

        if st.button("▶ Run Live Ingestion", type="primary"):
            with st.spinner("Fetching from CPCB API…"):
                result = run_ingestion(
                    state=state_filter or None,
                    city=city_filter or None,
                )
            if result.status in ("success", "partial"):
                st.success(
                    f"✅ Fetched: {result.total_fetched} | "
                    f"New: {result.new_records} | "
                    f"Duplicates: {result.duplicate_records} | "
                    f"Invalid: {result.invalid_records}"
                )
                if result.error:
                    st.warning(f"Partial run: {result.error}")
            else:
                st.error(f"❌ Ingestion failed: {result.error}")

    # ── Tab 2: Historical CSV ─────────────────────────────────────────────────
    with tabs[1]:
        st.subheader("📂 CPCB Historical CSV Files")
        st.markdown(f"""
        Place CPCB historical CSV files in:
        ```
        {HISTORICAL_CSV_DIR}
        ```

        **Filename convention:**
        - `STATE_CITY_STATION.csv` — auto-parsed from filename
        - Or provide a sidecar file: `station_name.meta.json` with:
          ```json
          {{"station_name": "...", "state": "...", "city": "...", "station_code": "..."}}
          ```

        **How to get historical CSVs from CPCB:**
        1. Visit [app.cpcbccr.com](https://app.cpcbccr.com)
        2. Select station → date range → Download CSV
        3. Place the CSV in the directory above
        """)

        # Show existing CSV files
        csv_files = list(HISTORICAL_CSV_DIR.glob("*.csv")) + list(HISTORICAL_CSV_DIR.glob("**/*.csv"))
        if csv_files:
            st.info(f"📂 Found **{len(csv_files)}** CSV file(s) ready to import:")
            file_list = [f"- `{fp.name}`" for fp in sorted(csv_files)[:20]]
            st.markdown("\n".join(file_list))
            if len(csv_files) > 20:
                st.caption(f"...and {len(csv_files) - 20} more.")
        else:
            st.warning("No CSV files found in the historical_csv directory yet.")

        if st.button("▶ Ingest All Historical CSVs", type="primary", disabled=not csv_files):
            with st.spinner(f"Ingesting {len(csv_files)} CSV file(s)…"):
                results = ingest_all_csv_files()
            if results:
                total_new = sum(r.get("new_records", 0) for r in results)
                total_dup = sum(r.get("duplicate_records", 0) for r in results)
                total_inv = sum(r.get("invalid_records", 0) for r in results)
                success_count = sum(1 for r in results if r.get("status") == "success")
                st.success(
                    f"✅ Processed {success_count}/{len(results)} files. "
                    f"New: {total_new:,} | Duplicates: {total_dup:,} | Invalid: {total_inv:,}"
                )
                with st.expander("Per-file results"):
                    result_df = pd.DataFrame(results)
                    st.dataframe(
                        result_df[["file", "station", "status", "new_records", "duplicate_records", "error"]].assign(
                            file=lambda df: df["file"].apply(lambda x: Path(x).name)
                        ),
                        use_container_width=True, hide_index=True,
                    )
            else:
                st.info("No CSV files were processed.")

    # ── Tab 3: India AQ Portal (AQMSAT) ───────────────────────────────────────
    with tabs[2]:
        st.subheader("🌐 India Air Quality Portal (airquality.aqmsat.com)")
        st.markdown(
            "Acquires genuine historical CPCB/CAAQMS data (from 2015 onwards) via the "
            "public India Air Quality Portal API. No extra API key required."
        )
        col1, col2, col3 = st.columns(3)
        with col1:
            aqmsat_phase = st.selectbox(
                "Acquisition Type",
                ["Daily AQI", "Monthly Pollutant Averages", "Hourly Observations"],
                key="aqmsat_phase",
            )
        with col2:
            aqmsat_max_cities = st.number_input(
                "Max cities to process", min_value=1, max_value=342, value=20,
                key="aqmsat_max_cities",
            )
        with col3:
            aqmsat_date_from = st.date_input(
                "Hourly start date",
                value=pd.Timestamp("2020-01-01").date(),
                key="aqmsat_from",
            )

        st.info(
            "ℹ️ Monthly averages are stored separately and excluded from hourly ML training. "
            "All imports are resumable and idempotent."
        )

        if st.button("▶ Run AQMSAT Acquisition", type="primary"):
            progress = st.progress(0, text="Starting AQMSAT acquisition…")
            with st.spinner(f"Running {aqmsat_phase} acquisition…"):
                if aqmsat_phase == "Daily AQI":
                    result = run_national_aqi_acquisition(max_cities=int(aqmsat_max_cities))
                    new_key = "total_new_aqi"
                elif aqmsat_phase == "Monthly Pollutant Averages":
                    result = run_national_monthly_acquisition(max_cities=int(aqmsat_max_cities))
                    new_key = "total_new_monthly"
                else:
                    result = run_national_hourly_acquisition(
                        max_cities=int(aqmsat_max_cities),
                        date_from=str(aqmsat_date_from),
                    )
                    new_key = "total_new"
            progress.progress(100, text="Done.")
            if result.get("status") == "failed":
                st.error(f"❌ Acquisition failed: {result.get('error', 'Unknown error')}")
            else:
                st.success(
                    f"✅ Processed {result.get('processed', 0)} cities. "
                    f"New records: {result.get(new_key, 0):,} | "
                    f"Failed: {result.get('failed', 0)}"
                )

    # ── Tab 4: Source Discovery ───────────────────────────────────────────────
    with tabs[3]:
        st.subheader("🔎 Source Discovery & Feasibility")
        st.markdown(
            "Run source discovery to assess what data is accessible from each source "
            "without downloading bulk data."
        )

        if st.button("▶ Run Source Discovery"):
            with st.spinner("Probing all configured sources…"):
                report = run_source_discovery()

            st.success(
                f"Discovery complete: "
                f"{report.summary.get('accessible_sources', 0)}/{report.summary.get('total_sources_probed', 0)} "
                "sources accessible."
            )

            for source in report.sources:
                icon = "✅" if source.accessible else "❌"
                with st.expander(f"{icon} {source.display_name}"):
                    col1, col2 = st.columns(2)
                    with col1:
                        st.markdown(f"**URL:** {source.source_url}")
                        st.markdown(f"**Accessible:** {'Yes' if source.accessible else 'No'}")
                        st.markdown(f"**Access method:** {source.access_method}")
                        st.markdown(f"**Format:** {source.format}")
                        st.markdown(f"**Frequency:** {source.frequency}")
                        st.markdown(f"**Requires credentials:** {'Yes' if source.requires_credentials else 'No'}")
                        st.markdown(f"**Credentials available:** {'Yes' if source.credentials_available else 'No'}")
                    with col2:
                        if source.first_date:
                            st.markdown(f"**Data from:** {source.first_date}")
                        if source.last_date:
                            st.markdown(f"**Data to:** {source.last_date}")
                        if source.sample_states:
                            st.markdown(f"**Sample states:** {', '.join(source.sample_states[:5])}")
                        if source.sample_pollutants:
                            st.markdown(f"**Pollutants:** {', '.join(source.sample_pollutants)}")
                        if source.total_records_estimate:
                            st.markdown(f"**Records available:** {source.total_records_estimate:,}")
                    if source.error_message:
                        st.error(f"Error: {source.error_message}")
                    if source.notes:
                        st.info(source.notes)
                    st.markdown(f"**Licence:** {source.licence}")
                    st.markdown(f"**Attribution:** {source.attribution}")

    # ── Tab 5: Job History ────────────────────────────────────────────────────
    with tabs[4]:
        st.subheader("📋 Ingestion Job History")

        with db_conn() as conn:
            jobs = get_ingestion_jobs(conn, limit=100)
            sources = get_all_data_sources(conn)

        if not jobs:
            # Try v1 api_retrieval_log
            try:
                from database.database import get_connection
                conn_v1 = get_connection()
                rows = conn_v1.execute(
                    "SELECT * FROM api_retrieval_log ORDER BY started_at DESC LIMIT 50"
                ).fetchall()
                conn_v1.close()
                if rows:
                    v1_df = pd.DataFrame([dict(r) for r in rows])
                    st.dataframe(v1_df, use_container_width=True, hide_index=True)
                else:
                    st.info("No ingestion jobs have run yet.")
            except Exception:
                st.info("No ingestion jobs have run yet.")
            return

        jobs_df = pd.DataFrame(jobs)

        # Merge source names
        if sources:
            src_map = {s["id"]: s["display_name"] for s in sources}
            jobs_df["source_display"] = jobs_df.get("source_id", pd.Series()).map(src_map)

        display_cols = [c for c in [
            "id", "source_display", "job_type", "status",
            "started_at", "finished_at",
            "total_fetched", "new_records", "duplicate_records", "invalid_records",
            "station_filter", "date_from", "date_to",
            "error_message",
        ] if c in jobs_df.columns]
        st.dataframe(jobs_df[display_cols], use_container_width=True, hide_index=True)

        # Status chart
        status_counts = jobs_df["status"].value_counts().reset_index()
        status_counts.columns = ["status", "count"]
        fig_status = px.pie(
            status_counts, names="status", values="count",
            title="Ingestion Jobs by Status",
            height=300,
            color_discrete_map={
                "success": "#00b050", "partial": "#ff7f00",
                "failed": "#ff0000", "running": "#3b82d4",
                "pending": "#aaaaaa",
            },
        )
        st.plotly_chart(fig_status, use_container_width=True)
