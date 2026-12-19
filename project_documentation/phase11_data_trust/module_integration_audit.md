# Phase 11 — Task 3: Cross-Module Integration Audit

**Audit Mode:** Read-Only  
**Scope:** All `17` Streamlit dashboard pages in `app.py`, `data/storage.py`, `database/database_v2.py`, `analytics/*.py`, `models/*.py`, and `ai/*.py`.

---

## 1. Module-by-Module Consistency Matrix

| Dashboard Module | Data-Access Function(s) | Table(s) Queried | Units Handling | Station / Granularity Handling | Timestamps & Source Attribution | Key Inconsistencies Found |
|---|---|---|---|---|---|---|
| `national_overview.py` | `get_coverage_summary`, `get_database_stats`, `get_india_station_map_data` | `v2` + `v1` | Displays `pm25_latest` / `pm10_latest` with hardcoded `µg/m³` | Shows `1,452+` stations (includes City Avg & Monthly Avg in `stations` count!) | Uses `obs_timestamp` for freshness | Counts `(Monthly Average)` & `(City Average)` synthetic rows inside total stations; adds `v1 + v2` totals |
| `overview.py` | `get_latest_per_station`, `get_database_stats`, `run_ingestion` | **`v1 observations` ONLY** (`3,939` rows) | Hardcodes `'PM2.5 (µg/m³)'` on bar chart even when `pollutant_unit == 'AQI Sub-Index'` | Uses `v1` physical stations (`~150`) | CPCB live `source_timestamp` | Completely disconnected from `13.98M` `v2` records; mislabels AQI sub-indices as `µg/m³` |
| `live_air_quality.py` | `get_latest_per_station`, `get_states`, `get_cities`, `get_pollutants` | **`v1 observations` ONLY** (filters use `v1+v2`!) | Shows `pollutant_unit` column (`AQI Sub-Index` or `µg/m³`) | `get_cities()` returns `362+` `v1+v2` cities, but `latest_df` only has `v1` cities | Shows `source_timestamp` & CPCB attribution | Selecting most `v2` cities shows `"No observations match the selected filters"` |
| `historical_explorer.py` | Direct SQL on `v2` (`air_quality_observations`), fallback `v1` | `v2` (fallback `v1`) | Reads `unit` from DB (`µg/m³` / `mg/m³` / `AQI`) | Includes `(City Average)` and `(Monthly Average)` without separating granularity! | Shows `obs_timestamp` (IST) & `ds.display_name` | Mixing `monthly_avg`, `daily_aqi` (`aqi`), and `hourly` inside `v2` query; `date_to` string comparison (`BETWEEN '2026-12-01' AND '2026-12-17'`) excludes `'2026-12-17 01:00:00'` onwards! |
| `city_analysis.py` | `get_observations_df`, `get_cities`, `get_pollutants` | **`v1 observations` ONLY** (cities from `v1+v2`) | Chart uses `pollutant_unit.mode()[0]` (`µg/m³` or `AQI Sub-Index`); table omits unit | `v1` stations only | No source attribution shown | Broken for ~300 `v2`-only cities; mixes `µg/m³` & `AQI Sub-Index` in `mean()` |
| `station_analysis.py` | `get_observations_df`, `get_cities`, `get_stations` | **`v1 observations` ONLY** (cities from `v1+v2`) | Table shows `unit`; `aqi_for_station_latest` treats sub-index as concentration | `v1` stations only | No source/freshness banner | Same `v1`-only disconnect + `CO` AQI miscalculation |
| `pollutant_analysis.py` | `get_observations_df`, `get_pollutants`, `get_cities` | **`v1 observations` ONLY** | Banner displays `KNOWN_POLLUTANTS[p]['unit']` (`mg/m³` for CO) while data is `'AQI Sub-Index'`! | `v1` only | No source attribution | Direct unit lie for CO (`mg/m³` banner over `2–149` AQI sub-indices) |
| `aqi_page.py` | `get_latest_per_station`, `aqi_for_station_latest` | **`v1 observations` ONLY** | **CRITICAL:** Passes `v1` `AQI Sub-Index` rows into concentration-based `AQI_BREAKPOINTS` | City-level latest across `v1` stations | No timestamp shown | `CO = 31 AQI Sub-Index` treated as `31 mg/m³` → false `Severe` AQI `>350` |
| `data_coverage.py` | `get_coverage_summary`, `get_station_coverage_df`, `generate_database_quality_report` | `v2` only | N/A | Counts `(Monthly Average)` and `(City Average)` as monitoring stations | Shows `first_obs` → `last_obs` | Does not distinguish `hourly` vs `daily_aqi` vs `monthly_avg` counts; slow full-table scans on `13.98M` rows |
| `data_quality_monitor.py` | `generate_database_quality_report` + direct SQL | `v2` only | Audits `unit` vs `unit_original` | Excludes `monthly_average` in freshness query | Uses `obs_timestamp` for 5-tier freshness | `generate_database_quality_report()` runs 6 full scans on `13.98M` rows (slow UI load) |
| `forecasting.py` | `get_historical_observations_df`, `get_cities`, `get_stations_for_city`, `load_model('pm25_rf*')` | `v2` hourly (excludes `monthly_avg`, `daily_aqi`, `aqi`) | Hardcodes `µg/m³` | Supports station filter | Shows `latest_timestamp`, `age_hours`, `data_source`, `scope` | **Disconnected from `training_pipeline.py`!** Reads `pm25_rf*`/`pm10_rf*` (`SUPPORTED_HORIZONS=[1,3,6]`), ignoring `pm2.5_global_global_6h_gradient_boosting` / `24h` models; exposes `1h` RF over `6h`/`24h` HGB |
| `model_evaluation.py` | `get_model_registry`, `get_model_evaluations`, `v1 model_training_history` | `v2 model_registry` + `v1` | Labels MAE as `µg/m³` | Shows `scope` & `scope_value` | Shows `trained_at`, `evaluated_at` | Displays `baseline_mae = 38.134` from buggy constant `baseline_persistence()` in `model_evaluations`! |
| `ai_assistant.py` | `get_latest_per_station`, `get_observations_df` | **`v1 observations` ONLY** | Passes `pollutant_unit` to Gemini (`AQI Sub-Index` or `µg/m³`) | `v1` stations only | `[Data retrieved: UTC]` + `source_timestamp` | Never accesses `v2` historical/OpenAQ data; `include_ml` never wired from UI |
| `anomaly_detection.py` | `get_observations_df` | **`v1 observations` ONLY** | Shows `pollutant_unit` in table; chart omits unit | `v1` only | Shows `source_timestamp` | Disconnected from `13.98M` `v2` hourly records |
| `reports.py` | `get_observations_df`, `get_cities`, `get_pollutants` | **`v1 observations` ONLY** | Exports `pollutant_unit`; PDF omits unit | `v1` only | Exports `source_timestamp` & `retrieval_timestamp` | Disconnected from `v2` historical data |
| `data_import.py` | `run_ingestion`, `ingest_all_csv_files`, `run_national_*_acquisition` | `v1` (live) + `v2` (CSV/AQMSAT) | Source-dependent | Manages `ingestion_jobs` | Shows `started_at`, `finished_at` | OpenAQ v3 (`openaq_ingestor.py`) not yet wired into tab UI |
| `system_health.py` | `check_all()`, `get_latest_retrieval`, `api_retrieval_log` | **`v1` only** | N/A | Checks CPCB + Gemini + `v1` DB stats | Checks `v1` `last_retrieval` | Does not report `v2` DB count or OpenAQ v3 key/health |

---

## 2. End-to-End Trace of 5 Real Database Readings to the User Interface

1. **Reading #1 — `v1 observations` `id = 15784` (`Chennai`, `Perungudi, Chennai - TNPCB`, `co = 31.0`, `pollutant_unit = 'AQI Sub-Index'`, `2026-12-17 22:00:00`, `valid`)**
   - **UI (`live_air_quality.py`)**: Displays `31.0` with `Unit = AQI Sub-Index`.
   - **UI (`pollutant_analysis.py`)**: Displays info banner `Unit: mg/m³` (from `KNOWN_POLLUTANTS['co']`), then plots `31.0` in `CO` summary/charts.
   - **UI (`aqi_page.py`)**: `aqi_for_station_latest` passes `co = 31.0` into `AQI_BREAKPOINTS['co']` (`17.1–34.0 mg/m³` → `301–400` **Very Poor**), inflating Chennai's calculated AQI!

2. **Reading #2 — `v1 observations` `id = 15782` (`Chennai`, `Manali, Chennai - CPCB`, `pm2.5 = 70.0`, `pollutant_unit = 'AQI Sub-Index'`, `2026-12-17 22:00:00`, `valid`)**
   - **UI (`overview.py`)**: Included in `pm25_df.groupby('city')['pollutant_avg'].mean()` and plotted on a chart labeled `"PM2.5 (µg/m³)"`, even though `70.0` is an AQI sub-index (corresponding to `~42 µg/m³`), not `70 µg/m³`.

3. **Reading #3 — `v2 air_quality_observations` `id = 11714314` (`AQMSAT_INDIA_AQ_PORTAL`, `Chikkamagaluru`, `Kalyana Nagara, Chikkamagaluru - KSPCB`, `pm10 = 63.51`, `value_original = NULL`, `unit = 'µg/m³'`, `obs_timestamp = '2026-12-17 17:00:00'`, `obs_timestamp_utc = NULL`, `valid`)**
   - **UI (`city_analysis.py` / `station_analysis.py` / `pollutant_analysis.py` / `reports.py`)**: **Invisible** (queries only `v1 observations`).
   - **UI (`historical_explorer.py`)**: Visible if `date_to >= 2026-12-18` (because `BETWEEN '2026-12-01' AND '2026-12-17'` truncates `'2026-12-17 17:00:00'`!).
   - **UI (`forecasting.py`)**: Visible via `get_historical_observations_df()`.

4. **Reading #4 — `v2 air_quality_observations` `id = 13500327` (`INDIA_AQ_PORTAL`, `Pune`, `Alandi, Pune - IITM`, `pm10 = 281.0`, `unit = 'µg/m³'`, `obs_timestamp = '2025-01-28 17:30:00'`, `obs_timestamp_utc = '2025-01-28 12:00:00'`, `valid`)**
   - **UI (`historical_explorer.py` / `forecasting.py`)**: Displayed as `17:30:00 IST`, even though the underlying AQMSAT value was `12:00` IST (shifted by `+5h30m` during earlier ingestion). Also mixed into `pm25_rf` training (`19,524` rows) alongside unshifted `AQMSAT_INDIA_AQ_PORTAL` rows!

5. **Reading #5 — `v2 air_quality_observations` `id = 13987347` (`OPENAQ_API_V3`, `city = 'Unknown'`, `state = 'Rajasthan'`, `station_name = 'Indira Colony Vistar, Pali - RSPCB'`, `pm2.5 = 87.4`, `value_original = 87.4`, `unit = 'µg/m³'`, `unit_original = 'µg/m³'`, `obs_timestamp = '2026-12-17 21:00:00'`, `obs_timestamp_utc = '2026-12-17 15:30:00'`, `valid`)**
   - **UI (`historical_explorer.py` / `forecasting.py`)**: Appears under `Rajasthan` with `city_name = 'Unknown'` (invisible when filtering by city `'Pali'`) because `parse_city_state()` did not recognize `'Pali'` in `CITY_TO_STATE`.
