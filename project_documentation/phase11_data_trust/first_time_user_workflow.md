# Phase 11 — Task 7: First-Time User Workflow & Simplified Navigation

**Design Goal:** Allow a non-technical user (citizen, researcher, or policymaker) to go from landing on the app to understanding local air quality, historical context, validated forecasts, and plain-language AI guidance without encountering broken filters, mixed units, or 17 confusing sidebar tabs.

---

## 1. Six-Step First-Time User Journey

| Step | User Goal | Responsible Module (Target Architecture) | Data Source & Granularity | Plain-Language UX & Trust Elements |
|---|---|---|---|---|
| **1. Choose Location** | Pick a State/UT, City, and optionally a physical station near them | Shared Location Selector in `app.py` / `National Overview` (`national_overview.py`) | Unified `cities` + `station_master` (`physical_station` prioritized over `city_average`) | Auto-defaults to major metro (`Delhi`) or user-selected city, persisting across pages via `st.session_state`; separates physical stations from city averages |
| **2. Understand Current Conditions** | See "How is the air right now and is it safe?" | `Current Air Quality` (merged `overview.py` + `live_air_quality.py` + `aqi_page.py`) | `CPCB_LIVE` (`aqi_sub_index`) + latest `OPENAQ_API_V3` / `AQMSAT` `1h` readings (`<=6h` fresh preferred) | Shows plain-language AQI badge (`Good`..`Severe`), dominant pollutant, exact `obs_timestamp (IST)`, freshness pill (`Fresh <=2h`), and health guidance—never feeds sub-indices into concentration breakpoints |
| **3. Explore Historical Pollution** | See "How has pollution changed over days, months, or years since 2015?" | `Historical Explorer` (`historical_explorer.py`) | `daily_aqi` (canonical 2015–present), `hourly` (`1h`), and `monthly_avg` (`1m`)—strictly separated by user view toggle | Clear radio selector: *Daily AQI Trend (2015+)* vs *Hourly Measurements* vs *Monthly Averages*, with explicit averaging period and unit labels |
| **4. Compare Locations** | Compare their city/station against other Indian cities or stations | `City & Station Comparison` (merged `city_analysis.py` + `station_analysis.py` + `pollutant_analysis.py`) | Unified `v2` + `v1` `CanonicalObservation` query (`1h` concentrations in canonical units only) | Ensures all 340+ cities actually return data; displays unit per pollutant (`µg/m³` vs `mg/m³` for CO) and flags stale/partial stations |
| **5. View Validated Forecasts** | See "What is expected in the next 6–24 hours?" | `Forecasting` (`forecasting.py`) | Clean `1h` series (`OPENAQ_API_V3` + unshifted `AQMSAT`) + validated `6h` & `24h` `HistGradientBoosting` / `RF` models | Clearly labeled **`◇ Predicted (ML Forecast — Not a Measurement)`**, displays expected error (`±MAE`), disables unvalidated horizons (`1h`), and refuses forecasts when latest data is `>24h` stale |
| **6. Ask the AI Assistant** | Ask plain-language questions about what the numbers mean | `AI Assistant` (`ai_assistant.py` + `pollution_assistant.py`) | `CanonicalObservation` context (live + historical + validated `6h`/`24h` forecast summary) | Pre-fills selected city context; Gemini explicitly cites measurement timestamps, units, and distinguishes measured values from forecasts |

---

## 2. Recommended Navigation Simplification (17 Pages → 6 Clear Sections)

Currently, `app.py` presents **17 flat sidebar items**, overlapping (`National Overview` vs `Overview (Live)`, `City Comparison` vs `Pollutant Analysis`, `Data Coverage` vs `Data Quality` vs `System Health`). Grouping into **6 intuitive user-facing pages** (plus an expandable **Admin / Data Ops** section for technical users) dramatically improves clarity:

1. **🏠 Air Quality Today** *(replaces `National Overview`, `Overview (Live)`, `Live Air Quality`, `AQI Analysis`)* — India map + city/station current status + official/calculated AQI + freshness.
2. **📅 Historical Trends (2015–Present)** *(replaces `Historical Data`, `Pollutant Analysis`)* — Daily AQI, hourly raw, and monthly averages for any city/station.
3. **🏙️ Compare Cities & Stations** *(replaces `City Comparison`, `Station Analysis`)* — Side-by-side city & station rankings using unified `v2` data.
4. **🔮 Air Quality Forecast** *(replaces `Forecasting`, `Model Evaluation`)* — Validated 6h/24h predictions with honest `±MAE` bands and model accuracy vs persistence baseline.
5. **🤖 Ask Bharat Air AI** *(`ai_assistant.py`)* — Context-aware Q&A grounded in live, historical, and forecast data.
6. **🛠️ Data & Platform Ops (Advanced)** *(collapsible/tabbed: `Data Coverage`, `Data Quality`, `Anomaly Detection`, `Data Import`, `Reports & Export`, `System Health`)* — Keeps technical ingestion/audit tools accessible without overwhelming first-time visitors.
