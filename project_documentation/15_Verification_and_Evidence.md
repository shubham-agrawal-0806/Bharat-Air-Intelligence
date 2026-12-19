# 15 — Verification & Evidence Log

Every claim in this documentation was verified directly against the current workspace files and `data/datasets/bharat_air.db` (read-only queries).

---

## 1. Database Counts (Verified Directly via SQLite)
- `air_quality_observations`: **13,515,825** rows
  - `AQMSAT_INDIA_AQ_PORTAL` (`id=156`): `2015-01-01 00:00:00` → `2026-12-17 17:00:00`
  - `INDIA_AQ_PORTAL` (`id=3`): `2020-01-01 06:30:00` → `2026-12-17 22:30:00`
  - `OPENAQ_API_V3` (`id=197`): `2016-02-05 19:00:00` → `2026-12-17 19:00:00`
- `daily_aqi`: **557,110** rows (`2015-05-01` → `2026-12-16`, `128` NULL values flagged)
- `observations` (v1): **15,794** rows (`CPCB`, `2026-12-17 13:00:00` → `2026-12-17 22:00:00`)
- `station_master`: **1,452** rows (`714` with coordinates: `631` OpenAQ physical + `67` OpenAQ sensor_network + `16` AQMSAT physical)
- `states`: **38** | `cities`: **362** | `pollutants`: **13** | `data_sources`: **7**
- `ingestion_jobs`: **2,741** | `openaq_locations`: **788** | `openaq_sensors`: **7,913** (`38` completed, `1` failed, `7,874` pending) | `openaq_ingestion_checkpoints`: **313**
- `model_registry`: **45** | `model_evaluations`: **45** | `model_training_history`: **28**
- `data_quality_results`: **6** | `api_retrieval_log`: **6** | `forecast_results`: **0** | `app_events`: **0** | `data_quality_log`: **0**

---

## 2. Feature Verification Matrix

| Feature / Claim | Status | Evidence (File / Function / Table) |
|---|---|---|
| 17-page Streamlit UI | **VERIFIED** | `app.py` (lines 86–148) |
| Live CPCB API ingestion | **VERIFIED** | `integrations/cpcb_client.py`, `data/ingestion.py` (`run_ingestion`) |
| AQMSAT & OpenAQ v3 ingestion | **VERIFIED** | `integrations/aqmsat_ingestor.py`, `integrations/openaq_ingestor.py` |
| CPCB AQI calculation | **VERIFIED** | `analytics/aqi_calculator.py` (`calculate_aqi`), `config/constants.py` |
| Short-term RF Forecasting (1h/3h/6h) | **VERIFIED** | `dashboard/forecasting.py`, `models/base_forecaster.py`, `models/saved_models/pm*_rf*.joblib` |
| 24h RF models excluded from UI | **VERIFIED** | `dashboard/forecasting.py` (`SUPPORTED_HORIZONS = [1, 3, 6]`, `beats_persistence=False` in `_meta.json`) |
| Anomaly detection (Isolation Forest) | **VERIFIED** | `models/anomaly_detector.py`, `dashboard/anomaly_detection.py` |
| Gemini AI Assistant | **IMPLEMENTED — NOT VERIFIED LIVE** | `integrations/gemini_client.py`, `ai/pollution_assistant.py` (depends on `GEMINI_API_KEY` at runtime) |
| v1 Dashboard pages reading v2 historical data | **NOT IMPLEMENTED** | `data/storage.py` queries v1 `observations` only |
| Automated background data collection | **NOT IMPLEMENTED** | No scheduler daemon in `app.py`; manual UI buttons or `scripts/collect_data.py` |
| Weather variables in ML forecasting | **NOT IMPLEMENTED** | `models/data_preparation.py` (`FEATURE_COLUMNS` has only calendar + lag/rolling features) |
