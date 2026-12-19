# 1. Module Connection Audit

## Module Dependency Diagram

```mermaid
flowchart TD
    APP["app.py (17-page Router)"] --> V1_UI["v1 Dashboard Pages (8 pages)\noverview, live_air_quality, city_analysis,\nstation_analysis, pollutant_analysis, aqi_page,\nanomaly_detection, reports"]
    APP --> V2_UI["v2 Dashboard Pages (7 pages)\nnational_overview, historical_explorer,\ndata_coverage, data_quality_monitor,\nforecasting, model_evaluation, data_import"]
    APP --> AI_UI["dashboard/ai_assistant.py"]
    APP --> SYS_UI["dashboard/system_health.py"]

    V1_UI --> STORAGE["data/storage.py"]
    AI_UI --> PA["ai/pollution_assistant.py"] --> STORAGE
    PA --> GEM["integrations/gemini_client.py"]
    V1_UI --> AQI["analytics/aqi_calculator.py"]
    V1_UI --> ANOM["models/anomaly_detector.py"]

    STORAGE -->|"v1 queries (observations)"| DB_V1["database/database.py (v1 tables)"]
    STORAGE -->|"get_historical_observations_df\nget_india_station_map_data\nget_cities, get_stations_for_city"| DB_V2["database/database_v2.py (v2 tables)"]

    V2_UI -->|"Direct SQL (bypassing storage.py!)"| DB_V2
    V2_UI -->|"forecasting.py"| STORAGE
    V2_UI -->|"forecasting.py"| ML_UI["models/pm25_forecaster.py / pm10_forecaster.py\n→ base_forecaster.py → data_preparation.py"]

    ING_V1["data/ingestion.py"] --> CPCB["integrations/cpcb_client.py"]
    ING_V1 --> VAL["data/validation.py + cleaning.py"] --> DB_V1

    AQM_ING["integrations/aqmsat_ingestor.py"] --> AQM_CLI["integrations/aqmsat_client.py"]
    AQM_ING --> NORM["data/normalization.py"]
    AQM_ING --> DB_V2

    OAQ_ING["integrations/openaq_ingestor.py"] --> OAQ_CLI["integrations/openaq_client.py"]
    OAQ_ING --> NORM
    OAQ_ING --> DB_V2
```

---

## Connection Matrix & Findings

| Source Module | Target Module | Connecting Function(s) | Data & Format Transferred | Status / Defects Found |
|---|---|---|---|---|
| `app.py` | `database.py`, `database_v2.py` | `init_database()`, `init_database_v2()`, `seed_reference_data()` | Schema DDL & seed data | **WORKS** |
| `data/ingestion.py` | `cpcb_client.py` → `validation.py` → `database.py` | `run_ingestion()` → `fetch_all_records()` → `validate_batch()` → `insert_observation()` | Raw CPCB JSON → validated dicts → SQLite `observations` | **DEFECT:** Stores `data.gov.in` AQI sub-indices in `observations`; historical rows labeled `µg/m³`, newer rows labeled `AQI Sub-Index`. |
| `integrations/aqmsat_ingestor.py` | `aqmsat_client.py` → `normalization.py` → `database_v2.py` | `ingest_daily_aqi_for_city()`, `ingest_monthly_for_city()`, `ingest_hourly_for_station()` | JSON → normalized dict → `air_quality_observations` & `daily_aqi` | **PARTIAL:** Hourly/monthly do not populate `value_original`/`unit_original`; ~10.8M rows have `obs_timestamp_utc = NULL`. |
| `integrations/openaq_ingestor.py` | `openaq_client.py` → `normalization.py` → `database_v2.py` | `ingest_sensor_hours()` → `normalize_value()` | OpenAQ JSON → `(val_norm, unit_norm)` + `val_orig, unit_orig` | **WORKS** (preserves full provenance; 38/7,913 sensors completed). |
| `dashboard/overview.py`, `live_air_quality.py`, `city_analysis.py`, `station_analysis.py`, `pollutant_analysis.py`, `aqi_page.py`, `anomaly_detection.py`, `reports.py` | `data/storage.py` | `get_observations_df()`, `get_latest_per_station()`, `get_cities()`, `get_pollutants()` | SQL → Pandas DataFrame | **BROKEN/MISMATCH:** `get_cities()` returns v1+v2 (362+ cities), while `get_observations_df()` and `get_latest_per_station()` query **only v1 `observations`**. Selecting a v2-only city returns empty! |
| `dashboard/historical_explorer.py`, `data_coverage.py`, `data_quality_monitor.py`, `model_evaluation.py` | `database/database_v2.py` | `db_conn()` + inline SQL queries | Direct SQLite queries | **BYPASSES `data/storage.py`:** Each page writes its own SQL against `air_quality_observations`. |
| `dashboard/forecasting.py` | `data/storage.py` → `models/base_forecaster.py` | `get_historical_observations_df()` → `prepare_latest_feature_row()` → `predict_pm25/pm10()` | v2 hourly DataFrame (`limit=200000` for train, `500` for predict) | **WORKS** for 1h/3h/6h RF models. |
| `models/training_pipeline.py` vs `models/base_forecaster.py` | `models/saved_models/` & `model_evaluations` | `engineer_features()` vs `prepare_features()` | Feature matrices | **DUPLICATED & INCONSISTENT:** Two separate ML pipelines exist. `training_pipeline.py` had a persistence baseline bug (`y_train[-1]`) and row-index `shift()`, whereas `base_forecaster.py` uses exact timestamp lookup. |
| `dashboard/ai_assistant.py` | `ai/pollution_assistant.py` → `data/storage.py` & `gemini_client.py` | `ask()` → `get_latest_per_station()` + `context_from_latest()` | v1 DataFrame → text prompt → Gemini response | **DEFECT:** Grounded only in v1 `observations`; `context_from_latest()` truncates to first 10 cities (`[:10]`); `context_from_city()` builds lines and discards them; `include_ml=True` is never passed from UI. |
| `data/storage.py` (`get_india_station_map_data`) | `database_v2.py` (`air_quality_observations`) | `SELECT MAX(id) ... GROUP BY station_master_id, pollutant_code` | Latest PM2.5/PM10 per station | **SUSPECTED DEFECT:** Uses `MAX(id)` instead of `MAX(obs_timestamp)`, which can pick an older observation if historical chunks were inserted out of chronological order. |

**Circular Dependencies:** None found.
