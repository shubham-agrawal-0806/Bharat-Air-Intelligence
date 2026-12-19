# 14 — Future Roadmap

Realistic improvements classified by priority, each tied to the specific problem it solves.

---

## 1. Essential Fixes (Solve Current Gaps)
- **Unify v1 & v2 Dashboard Queries (`data/storage.py`):** Update `get_observations_df()` and `get_latest_per_station()` (or migrate v1 pages) to read from `air_quality_observations` + `station_master` so `City Comparison`, `AI Assistant`, `AQI Analysis`, and `Reports` can access all 13.5M historical records.
- **Reconcile the Two ML Pipelines:** Remove or clearly archive the older Phase 7 `training_pipeline.py` persistence-bugged entries in `model_evaluations` so `Model Evaluation` shows only apples-to-apples, true-persistence-verified metrics.
- **Cache Heavy SQLite Aggregations:** Add `@st.cache_data(ttl=300)` on `data_coverage.py` and `data_quality_monitor.py` queries so 13.5M-row scans don't re-run on every widget click.

## 2. Short-Term Improvements (1–4 Weeks)
- **Backfill `obs_timestamp_utc` for AQMSAT:** Populate the missing UTC timestamps on the 10.8M AQMSAT rows so all sources have consistent UTC + IST timestamps.
- **Automated Background Ingestion:** Add a lightweight scheduled task (e.g., Windows Task Scheduler / cron running `scripts/collect_data.py`) so live CPCB data stays fresh without manual button clicks.
- **Connect ML Forecasts to Gemini AI:** Pass `include_ml=True` and active forecast results into `ai/pollution_assistant.py` so users can ask Gemini to explain predicted 3h/6h trends.
- **Hide Raw Stack Traces in Production:** Gate the `st.code(traceback.format_exc())` expander in `app.py` behind `APP_ENV == "development"`.

## 3. Medium-Term Improvements (1–3 Months)
- **Add Meteorological (Weather) Features:** Integrate wind speed, wind direction, temperature, relative humidity, and rainfall (e.g., from Open-Meteo) into `models/data_preparation.py` to improve 6h and 24h forecast accuracy.
- **Complete OpenAQ v3 Sensor Ingestion & Coordinates:** Resume `scripts/phase10_openaq_controlled.py` for priority cities and geocode missing physical AQMSAT stations so the India map has denser, verified station coverage.
- **Automated Data Quality & Model Drift Monitoring:** Persist per-run quality summaries to `data_quality_results` and track rolling weekly MAE of live predictions vs. actuals.

## 4. Advanced Research Opportunities (3+ Months)
- **PostgreSQL + TimescaleDB Migration:** Move from single-file SQLite to TimescaleDB for concurrent multi-user web hosting and faster time-bucketed queries.
- **Spatiotemporal / Graph Neural Networks:** Model how pollution blows from upwind cities (e.g., Punjab/Haryana crop burning → Delhi) using station coordinates and wind vectors.
- **Threshold Alerts & Mobile PWA:** Email/Telegram alerts when predicted PM2.5 crosses Poor/Very Poor thresholds, plus responsive mobile layouts.
