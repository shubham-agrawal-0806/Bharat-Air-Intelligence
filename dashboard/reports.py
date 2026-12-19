"""
dashboard/reports.py
Reports and Data Export dashboard page.
"""

import io
import logging
from datetime import datetime

import streamlit as st
import pandas as pd

from data.storage import get_observations_df, get_cities, get_pollutants
from data.export import to_csv_bytes, to_json_bytes, build_export_filename
from analytics.aqi_calculator import aqi_for_station_latest
from config.constants import APP_NAME, APP_TAGLINE

logger = logging.getLogger(__name__)


def render():
    st.header("📄 Reports & Data Export")
    st.caption("Download collected data and generate pollution analysis reports.")

    cities = get_cities()
    pollutants = get_pollutants()

    # ── Data Export ───────────────────────────────────────────────────────────
    st.subheader("💾 Download Data")

    col1, col2 = st.columns(2)
    with col1:
        city_filter = st.selectbox("City (optional)", ["All Cities"] + cities, key="exp_city")
        city_filter = None if city_filter == "All Cities" else city_filter

    with col2:
        pol_filter = st.selectbox("Pollutant (optional)", ["All Pollutants"] + pollutants, key="exp_pol")
        pol_filter = None if pol_filter == "All Pollutants" else pol_filter

    df = get_observations_df(city=city_filter, pollutant=pol_filter, limit=100000)

    if df.empty:
        st.info("No data matches the selected filters.")
    else:
        st.info(f"**{len(df):,}** records match the current filters.")

        col_csv, col_json = st.columns(2)
        with col_csv:
            csv_bytes = to_csv_bytes(df)
            st.download_button(
                label="⬇️ Download CSV",
                data=csv_bytes,
                file_name=build_export_filename("bharat_air_data", "csv"),
                mime="text/csv",
                use_container_width=True,
            )

        with col_json:
            json_bytes = to_json_bytes(df)
            st.download_button(
                label="⬇️ Download JSON",
                data=json_bytes,
                file_name=build_export_filename("bharat_air_data", "json"),
                mime="application/json",
                use_container_width=True,
            )

    st.divider()

    # ── City Report ───────────────────────────────────────────────────────────
    st.subheader("🏙️ City Pollution Report (PDF)")
    st.info("PDF report generation requires ReportLab.")

    if cities:
        report_city = st.selectbox("Select City for Report", cities, key="rpt_city")
        if st.button("📄 Generate City Report"):
            report_df = get_observations_df(city=report_city, limit=5000)
            if report_df.empty:
                st.warning(f"No data available for {report_city}.")
            else:
                try:
                    pdf_bytes = _generate_city_pdf(report_city, report_df)
                    st.download_button(
                        label=f"⬇️ Download {report_city} Report (PDF)",
                        data=pdf_bytes,
                        file_name=f"bharat_air_{report_city.lower().replace(' ', '_')}_report.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                    )
                except ImportError:
                    st.error("ReportLab is not installed. Run: pip install reportlab")
                except Exception as exc:
                    st.error(f"Report generation failed: {exc}")
    else:
        st.info("No cities available. Collect data first.")

    st.divider()

    # ── Preview ───────────────────────────────────────────────────────────────
    st.subheader("🔍 Data Preview")
    if not df.empty:
        st.dataframe(df.head(100), use_container_width=True, hide_index=True)


def _generate_city_pdf(city: str, df: pd.DataFrame) -> bytes:
    """Generate a simple PDF city report using ReportLab."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    )
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2*cm, rightMargin=2*cm,
                            topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    elements = []

    # Title
    title_style = ParagraphStyle("title", parent=styles["Heading1"], alignment=TA_CENTER)
    elements.append(Paragraph(APP_NAME, title_style))
    elements.append(Paragraph(APP_TAGLINE, ParagraphStyle("sub", parent=styles["Normal"], alignment=TA_CENTER)))
    elements.append(Spacer(1, 0.4*cm))
    elements.append(Paragraph(f"City Pollution Report: {city}", styles["Heading2"]))
    elements.append(Paragraph(f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}", styles["Normal"]))
    elements.append(Spacer(1, 0.4*cm))

    # AQI summary
    aqi_result = aqi_for_station_latest(df)
    aqi_val = aqi_result.get("aqi")
    if aqi_val:
        elements.append(Paragraph(
            f"Calculated AQI: {aqi_val} ({aqi_result.get('category', 'N/A')}) | "
            f"Dominant: {aqi_result.get('dominant_pollutant', 'N/A').upper()}",
            styles["Normal"],
        ))

    elements.append(Spacer(1, 0.4*cm))

    # Pollutant summary table
    valid = df[df["quality_flag"].isin(["valid", "zero"])].copy()
    if not valid.empty:
        summary = valid.groupby("pollutant_id")["pollutant_avg"].agg(
            Count="count", Mean="mean", Max="max"
        ).reset_index().round(2)

        table_data = [["Pollutant", "Readings", "Avg", "Max"]]
        for _, row in summary.iterrows():
            table_data.append([
                row["pollutant_id"].upper(),
                str(int(row["Count"])),
                str(row["Mean"]),
                str(row["Max"]),
            ])

        t = Table(table_data, colWidths=[4*cm, 3*cm, 3*cm, 3*cm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3b82d4")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f7f8fa")]),
        ]))
        elements.append(Paragraph("Pollutant Summary", styles["Heading3"]))
        elements.append(t)

    elements.append(Spacer(1, 0.4*cm))
    elements.append(Paragraph(
        "Data Source: CPCB via data.gov.in. "
        "This report is generated by Bharat Air Intelligence.",
        styles["Italic"],
    ))

    doc.build(elements)
    return buf.getvalue()
