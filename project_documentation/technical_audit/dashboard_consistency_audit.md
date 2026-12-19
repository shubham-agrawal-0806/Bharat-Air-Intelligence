# 6. Dashboard Consistency Audit

## Module-by-Module Consistency Matrix

| Dashboard Module | Data-Access Function(s) | DB Table(s) Queried | Station ID Rules | Unit Displayed | Hist vs Live | Calc/Pred Labeled? |
|---|---|---|---|---|---|---|
| `national_overview.py` | `get_coverage_summary()`, `get_database_stats()`, `get_india_station_map_data()` | v2 `air_quality_observations`, `station_master` + v1 `observations` | `station_master.id` (uses `MAX(id)` for latest map point!) | `µg/m³` | Combined | Yes |
| `historical_explorer.py` | Inline SQL via `db_conn()` | v2 `air_quality_observations` (v1 fallback) | `station_master.id` | Raw `value_avg` (no `monthly_avg` filter when `All` chosen) | Radio filter | Measured |
| `data_coverage.py` | `get_coverage_summary()`, `get_station_coverage_df()`, inline SQL | v2 `air_quality_observations`, `station_master`, `openaq_locations` | `location_category` | Counts only | Historical + Live | N/A |
| `data_quality_monitor.py` | `generate_database_quality_report()`, inline SQL | v2 `air_quality_observations`, `data_quality_results` | `station_master.id` | Counts / flags | Excludes `monthly_average` | N/A |
| `forecasting.py` | `get_historical_observations_df()`, `get_cities()`, `get_stations_for_city()` | v2 `air_quality_observations` (excludes `monthly_avg` & `aqi`) | `station_name` | `µg/m³` | Historical hourly only | **Yes** (`[Forecast]`) |
| `model_evaluation.py` | `load_metadata()`, `get_model_registry()`, `get_model_evaluations()` | `saved_models/*_meta.json`, `model_registry`, `model_evaluations` | N/A | `µg/m³` | Test-set only | **Mixed:** SQLite has old Phase 7 persistence-bugged rows |
| `overview.py`, `live_air_quality.py`, `city_analysis.py`, `station_analysis.py`, `pollutant_analysis.py`, `aqi_page.py`, `anomaly_detection.py`, `reports.py` | `get_observations_df()`, `get_latest_per_station()`, `get_cities()`, `get_pollutants()` | **v1 `observations` ONLY** (while `get_cities()` returns v1+v2!) | v1 `stations.id` | **Mixed** (`µg/m³` & `AQI Sub-Index`!) | Live only (1 day) | **NO** (`aqi_page` double-interpolates sub-indices) |
| `ai_assistant.py` | `ask()` → `get_latest_per_station()` | **v1 `observations` ONLY** (first 10 cities if no filter!) | v1 `station` string | Whatever is in `pollutant_unit` | Live only | Yes (via prompt) |

---

## High-Priority Cross-Module Mismatches
1. **Historical Explorer vs. National Overview:** `National Overview` map calls `get_india_station_map_data()` which picks `MAX(id)` rather than `MAX(obs_timestamp)`, while `Historical Explorer` orders by `obs_timestamp`.
2. **National Overview vs. Forecasting:** `National Overview` shows OpenAQ + AQMSAT + v1 CPCB counts; `Forecasting` uses `get_historical_observations_df()` which correctly excludes `monthly_avg` and `daily_aqi`—good, except `get_cities()` offers 362 cities even though only ~138 cities have hourly data.
3. **Forecasting vs. Model Evaluation:** `Forecasting` only exposes 1h/3h/6h `pm25_rf` and `pm10_rf` that beat persistence (`_available_horizons_for()`). `Model Evaluation` shows both those clean `.joblib` artifacts AND older Phase 7 SQLite `model_evaluations` rows that used the buggy constant-baseline.
4. **Dashboard vs. Gemini Assistant:** `Historical Data` has 13.5M rows (2015–2026), but `AI Assistant` only sees v1 `observations` (15,794 rows from Dec 17, 2026)—and if no city is selected, `context_from_latest()` slices `[:10]` cities!
