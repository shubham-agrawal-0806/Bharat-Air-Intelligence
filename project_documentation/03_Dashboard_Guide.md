# 03 — Dashboard Guide (All 17 Pages)

When you run `streamlit run app.py`, the sidebar shows **17 pages**. An important architectural detail discovered during our code audit is that **9 pages read from the v1 `observations` table** (15,794 live CPCB rows), while **7 pages read from the v2 `air_quality_observations` / `daily_aqi` tables** (13.5M+ rows), and **1 page (`System Health`) checks APIs + v1 logs**.

---

## Summary Table of All 17 Pages

| # | Sidebar Label | File (`dashboard/`) | Data Type | Primary DB Tables |
|---|---|---|---|---|
| 1 | 🗺️ National Overview | `national_overview.py` | Historical + Live + Map | `air_quality_observations`, `station_master`, `states`, `cities`, `observations` |
| 2 | 🏠 Overview (Live) | `overview.py` | Live + Calculated AQI | `observations`, `stations`, `locations`, `api_retrieval_log` |
| 3 | 🌬️ Live Air Quality | `live_air_quality.py` | Live (Measured) | `observations`, `stations`, `locations` |
| 4 | 📅 Historical Data | `historical_explorer.py` | Historical + Live | `air_quality_observations`, `station_master`, `states`, `cities` (v1 fallback) |
| 5 | 🏙️ City Comparison | `city_analysis.py` | Live + Calculated Averages | `observations`, `stations`, `locations` |
| 6 | 📡 Station Analysis | `station_analysis.py` | Live + Calculated AQI | `observations`, `stations`, `locations` |
| 7 | 🧪 Pollutant Analysis | `pollutant_analysis.py` | Live + Calculated Stats | `observations`, `stations`, `locations` |
| 8 | 🌡️ AQI Analysis | `aqi_page.py` | Calculated AQI (from Live) | `observations`, `stations`, `locations` |
| 9 | 📊 Data Coverage | `data_coverage.py` | Historical + Audit Stats | `air_quality_observations`, `station_master`, `openaq_locations` |
| 10 | 🔍 Data Quality | `data_quality_monitor.py` | Quality Audit + Freshness | `air_quality_observations`, `data_quality_results`, `station_master` |
| 11 | 🔮 Forecasting | `forecasting.py` | ML Predicted (RF) + Historical | `air_quality_observations`, `station_master`, `saved_models/*.joblib` |
| 12 | 📈 Model Evaluation | `model_evaluation.py` | ML Test Metrics | `model_registry`, `model_evaluations`, `saved_models/*_meta.json` |
| 13 | 🤖 AI Assistant | `ai_assistant.py` | AI Text (grounded in Live DB) | `observations` (via `data/storage.py`) + Gemini API |
| 14 | ⚠️ Anomaly Detection | `anomaly_detection.py` | ML Flagged (Isolation Forest) | `observations` (via `data/storage.py`) |
| 15 | 📄 Reports & Export | `reports.py` | Live Export (CSV/JSON/PDF) | `observations` (via `data/storage.py`) |
| 16 | 📥 Data Import | `data_import.py` | Ingestion Controls + Logs | `data_sources`, `ingestion_jobs`, `observations`, `air_quality_observations` |
| 17 | ⚙️ System Health | `system_health.py` | Live API & DB Diagnostics | `api_retrieval_log`, `observations` |

---

## Detailed Page-by-Page Breakdown

### 1. 🗺️ National Overview (`dashboard/national_overview.py` → `render()`)
- **What it is:** The pan-India summary and station map.
- **Problem it solves:** Gives a single national snapshot of how many states, cities, stations, and records exist across all sources.
- **Information displayed:** Total states/UTs, cities, stations, pollutants, total records, historical vs. live counts, and an interactive Plotly `scatter_geo` **India Monitoring Stations Map** colored by data freshness (`Fresh <=2h`, `Delayed 2-6h`, `Stale 6-24h`, `Very Stale >24h`, `No Valid Observations`). Stations without coordinates are listed separately in an expander ("coordinates not invented").
- **Data type:** Combined historical + live counts; map freshness is calculated from latest observation timestamp.
- **Limitations:** Only stations with verified latitude/longitude (714 out of 1,452 in `station_master`) appear on the map; city-average and monthly-average rows have no coordinates.

### 2. 🏠 Overview (Live) (`dashboard/overview.py` → `render()`)
- **What it is:** The original v1 live CPCB home page.
- **What a user can do:** Click **🔄 Collect Fresh Data** (`run_ingestion()`) to fetch the latest CPCB snapshot from `data.gov.in`, view city/station counts, and see latest observations.
- **Limitations:** Reads only from the v1 `observations` table (15,794 rows from Dec 17, 2026), not the 13.5M v2 historical table.

### 3. 🌬️ Live Air Quality (`dashboard/live_air_quality.py` → `render()`)
- **What it is:** Filterable table of the latest CPCB readings per station.
- **What a user can do:** Filter by State, City, and Pollutant; see color-coded quality badges (`🟢 valid`, `🟡 suspected_outlier`, etc.).
- **Limitations:** Shows only v1 `observations`; requires clicking **🔄 Refresh Data** to update.

### 4. 📅 Historical Data (`dashboard/historical_explorer.py` → `render()`)
- **What it is:** Time-series explorer for 2015–2026 data.
- **What a user can do:** Filter by State/UT, Pollutant, Date Range, and Data Source Type (`All`, `Historical`, `Live`), and inspect interactive time-series charts.
- **Limitations:** Queries are capped at `LIMIT 100000` rows to prevent browser memory crashes on the 13.5M-row database.

### 5. 🏙️ City Comparison (`dashboard/city_analysis.py` → `render()`)
- **What it is:** Side-by-side city bar charts, multi-pollutant heatmaps, and station rankings.
- **Data type:** Calculated averages from v1 `observations` (`limit=20000`).
- **Limitations:** Only compares cities present in the v1 live `observations` table, not the 342 cities in v2 `daily_aqi`.

### 6. 📡 Station Analysis (`dashboard/station_analysis.py` → `render()`)
- **What it is:** Deep-dive into a single monitoring station's latest calculated AQI, pollutant profile table, radar chart, and time series.
- **Data type:** Measured pollutant values + **calculated** CPCB AQI (`aqi_for_station_latest()`).
- **Limitations:** Reads from v1 `observations` (`limit=5000`).

### 7. 🧪 Pollutant Analysis (`dashboard/pollutant_analysis.py` → `render()`)
- **What it is:** Distribution box plots, summary statistics (mean, median, max), and top-cities bar charts for a chosen pollutant.
- **Limitations:** Reads from v1 `observations` (`limit=20000`).

### 8. 🌡️ AQI Analysis (`dashboard/aqi_page.py` → `render()`)
- **What it is:** Interactive AQI gauge (0–500) and pollutant sub-index breakdown for a selected city.
- **Important distinction:** The page explicitly states: *"This is a **derived calculation** based on collected pollutant readings — not the official AQI published by CPCB."*
- **Limitations:** Uses v1 `get_latest_per_station()`, so if a station only reported PM2.5 and not PM10, AQI is marked `partial`.

### 9. 📊 Data Coverage (`dashboard/data_coverage.py` → `render()`)
- **What it is:** Transparency dashboard showing what data is *actually* in `bharat_air.db`.
- **Information displayed:** Station inventory by `location_category` (`physical_station`, `city_average`, `monthly_average`, `sensor_network`), OpenAQ provider breakdown, and a **Historical Coverage Matrix (2015–2026)** grouped in 3-year windows.
- **Limitations:** Queries 13.5M rows directly, which can take several seconds to load.

### 10. 🔍 Data Quality (`dashboard/data_quality_monitor.py` → `render()`)
- **What it is:** Automated audit dashboard for freshness, unit consistency, duplicates, and quality flags.
- **Information displayed:** 5-tier station freshness buckets, unit consistency table, duplicate group count (`0` verified), and `data_quality_results` log entries.
- **Limitations:** `data_quality_results` currently holds 6 summary audit records rather than millions of per-row entries.

### 11. 🔮 Forecasting (`dashboard/forecasting.py` → `render()`)
- **What it is:** Short-term PM2.5 and PM10 forecasting interface.
- **What a user can do:** Train 1h/3h/6h Random Forest models, inspect chronological test-set Actual-vs-Predicted charts, and generate next-hour/3h/6h forecasts for a selected city/station.
- **Important safeguards verified in code:**
  - `SUPPORTED_HORIZONS = [1, 3, 6]` — **24h models are excluded** because they failed to beat the persistence baseline.
  - Explicitly labels outputs as **Forecast PM2.5 / PM10 in µg/m³**, NOT official AQI.
  - Requires fresh continuous hourly lags (`prepare_latest_feature_row()`).

### 12. 📈 Model Evaluation (`dashboard/model_evaluation.py` → `render()`)
- **What it is:** Out-of-sample model scoreboard.
- **Information displayed:** Two sections: (1) Validated `.joblib` artifacts vs. Persistence Baseline (`MAE`, `RMSE`, `R²`, `Beats Persistence`), and (2) `model_registry` + `model_evaluations` from SQLite.
- **Limitations:** The SQLite `model_evaluations` table still contains older Phase 7 rows alongside newer runs, so users must check `Beats Persistence` and `eval_type` carefully.

### 13. 🤖 AI Assistant (`dashboard/ai_assistant.py` → `render()`)
- **What it is:** Chat interface powered by Google Gemini (`ai/pollution_assistant.py`).
- **What a user can do:** Ask free-text questions, click example questions, generate a City Summary, or ask for a plain-English pollutant explanation.
- **Limitations:** Grounded in v1 `get_latest_per_station()` (not the 13.5M v2 historical table) and requires `GEMINI_API_KEY` in `.env`.

### 14. ⚠️ Anomaly Detection (`dashboard/anomaly_detection.py` → `render()`)
- **What it is:** Unsupervised outlier detector using `IsolationForest` (`models/anomaly_detector.py`).
- **What a user can do:** Filter by city/pollutant and click **Run Anomaly Detection** to highlight unusual readings in red on a scatter plot.
- **Limitations:** Reads from v1 `observations` (`limit=20000`) and flags a fixed ~5% contamination rate (`ANOMALY_CONTAMINATION = 0.05`), meaning it will flag ~5% of points even in relatively normal periods.

### 15. 📄 Reports & Export (`dashboard/reports.py` → `render()`)
- **What it is:** Data export (CSV/JSON) and PDF city report generator (using `reportlab`).
- **Limitations:** Exports from v1 `observations` (`limit=100000`), not the v2 historical database.

### 16. 📥 Data Import (`dashboard/data_import.py` → `render()`)
- **What it is:** Control panel with 5 tabs: Live CPCB API, Historical CSV (`data/data/historical_csv`), India AQ Portal (AQMSAT), Source Discovery, and Job History (`ingestion_jobs`).
- **Limitations:** Running national AQMSAT hourly acquisition from the UI can take a long time; OpenAQ v3 ingestion is run via CLI script (`scripts/phase10_openaq_controlled.py`), not a UI tab.

### 17. ⚙️ System Health (`dashboard/system_health.py` → `render()`)
- **What it is:** Diagnostics page checking CPCB API connectivity, Gemini API connectivity, SQLite stats, and `api_retrieval_log`.
- **Security verified:** Masks all API keys using `masked_key()` (shows only first 4 characters + `****`).
