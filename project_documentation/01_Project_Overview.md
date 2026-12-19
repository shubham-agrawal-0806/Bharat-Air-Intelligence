# 01 — Project Overview

## What Is Bharat Air Intelligence?

**Bharat Air Intelligence** is a Python-based web application (a website that runs locally on your computer using **Streamlit**) for monitoring, exploring, analyzing, and short-term forecasting of air pollution across India.

Think of it as an **air-quality control center** that combines:
1. **Live pollution readings** from Indian government monitoring stations (CPCB via `data.gov.in`).
2. **Over a decade of historical air-quality records** (2015–2026) from the India Air Quality Portal (`airquality.aqmsat.com`) and OpenAQ v3 (`api.openaq.org/v3`).
3. **A local database** (`data/datasets/bharat_air.db`) holding over **13.5 million** air-quality measurements.
4. **Interactive charts and maps** so users can compare cities, inspect stations, and check data quality.
5. **Machine learning (ML) models** that predict PM2.5 and PM10 concentrations 1, 3, and 6 hours into the future.
6. **An AI Assistant (Google Gemini)** that explains pollution numbers in plain English using the app's own database records.

---

## What Problem Does It Solve?

Air-quality data in India is scattered and hard to use:
- The official `data.gov.in` CPCB API only gives **current/recent snapshots**, not multi-year history.
- Historical data on portals is split across hundreds of cities, different formats (hourly readings, daily AQI, monthly averages), and different measurement units.
- Raw sensor feeds contain **missing hours, negative glitches, extreme spikes, and missing GPS coordinates**.
- Normal dashboards only show *what the air is right now*—they do not audit data quality, separate measured values from calculated AQI, or forecast the next few hours.

**Bharat Air Intelligence** solves this by collecting these sources into one structured SQLite database, flagging bad readings without deleting them, calculating CPCB-style AQI transparently, and running validated short-term forecasts.

---

## Who Would Use It?

- **Citizens & Researchers:** To check live air quality, explore historical trends (2015–2026), and ask the AI assistant what pollution numbers mean for health.
- **Data Analysts & Students:** To compare cities/stations, export clean CSV/JSON datasets, and study data coverage and gaps across India.
- **Environmental / ML Engineers:** To inspect data quality flags, evaluate forecasting models against simple baselines, and detect sensor anomalies.

---

## What Happens Internally When Someone Opens the Application?

When you run `streamlit run app.py`:

1. **Page Setup (`app.py`, lines 10–24):** Streamlit sets the browser tab title (`Bharat Air Intelligence`), icon (`🌿`), and wide layout.
2. **Logging Setup (`utils/logging_config.py`, `setup_logging()`):** Creates log files in `logs/` so errors and API calls are recorded.
3. **Database Initialization (`database/database.py` → `init_database()`, and `database/database_v2.py` → `init_database_v2()`):** Checks that `data/datasets/bharat_air.db` exists and creates any missing v1 or v2 tables (safe to run every time because it uses `CREATE TABLE IF NOT EXISTS`).
4. **Reference Data Seeding (`database/database_v2.py` → `seed_reference_data()`):** Ensures the 36+ Indian states/UTs, 13 known pollutants, and default data sources exist in the database.
5. **Sidebar Navigation (`app.py`, lines 72–112):** Draws a 17-page menu on the left side of the screen.
6. **Page Rendering (`app.py`, lines 114–159):** Runs the Python `render()` function for whichever page you clicked, wrapped in a `try/except` error handler so a bug on one page does not crash the whole app.

---

## Key Capabilities vs. Current Reality

| Capability | Status in Codebase |
|---|---|
| Interactive 17-page Streamlit dashboard | **VERIFIED** (`app.py`, `dashboard/*.py`) |
| Historical database (13.5M+ observations, 2015–2026) | **VERIFIED** (`data/datasets/bharat_air.db`) |
| Live CPCB API ingestion (`data.gov.in`) | **VERIFIED** (`integrations/cpcb_client.py`, `data/ingestion.py`) |
| AQMSAT & OpenAQ v3 historical ingestion | **VERIFIED** (`integrations/aqmsat_ingestor.py`, `integrations/openaq_ingestor.py`) |
| CPCB National AQI calculation | **VERIFIED** (`analytics/aqi_calculator.py`) |
| Short-term ML forecasting (PM2.5 & PM10: 1h, 3h, 6h) | **VERIFIED** (`dashboard/forecasting.py`, `models/base_forecaster.py`) |
| Anomaly detection (Isolation Forest) | **VERIFIED** (`models/anomaly_detector.py`) |
| Gemini AI Assistant | **IMPLEMENTED — DEPENDS ON API KEY** (`integrations/gemini_client.py`) |
| Automated background scheduler | **NOT IMPLEMENTED** (collection is manual via UI buttons or CLI scripts in `scripts/`) |
