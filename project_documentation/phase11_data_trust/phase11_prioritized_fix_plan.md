# Phase 11 — Prioritized Fix Plan & Audit Findings Summary

**Audit Status:** Complete (Read-Only — awaiting user approval before modifying database, code, or models)

---

## 1. Summary of Findings

### Confirmed Defects
1. **AQI Sub-Index vs. Concentration Mixing in `v1 observations` (Critical):**
   - `CPCB_LIVE` (`v1 observations`, `3,939` rows) stores `2,259/2,259` `co` rows as `'AQI Sub-Index'` (`2.0–149.0`) and mixes `'µg/m³'` with `'AQI Sub-Index'` across `pm2.5`, `pm10`, `no2`, `so2`, `ozone`, `nh3`.
   - `analytics/aqi_calculator.py` (`aqi_for_station_latest`) feeds these sub-indices directly into concentration-based `AQI_BREAKPOINTS` (`co` in `mg/m³`), falsely inflating AQI (e.g., `CO = 31` sub-index treated as `31 mg/m³` → `Severe`).
   - `dashboard/overview.py` hardcodes `'PM2.5 (µg/m³)'` and `dashboard/pollutant_analysis.py` displays `'Unit: mg/m³'` over `AQI Sub-Index` values.
2. **`INDIA_AQ_PORTAL` `+5h30m` Timestamp Shift (`1,711,401` rows in `v2`):**
   - AQMSAT `/api/hourly/raw` returns IST period-end timestamps with a misleading `.000Z` suffix (proven across Delhi, Mumbai, Chennai, Hyderabad, and Lucknow against OpenAQ v3).
   - `INDIA_AQ_PORTAL` parsed `.000Z` as UTC and added `+05:30`, shifting `1,711,401` rows forward by `5.5` hours.
3. **`AQMSAT_INDIA_AQ_PORTAL` Missing UTC & Period-End vs. Period-Start Offset (`10,884,709` rows):**
   - `integrations/aqmsat_client.py:307` stripped `"Z"` without shifting, keeping IST clock time (period-end `01:00..24:00`), which differs by `+1h` from OpenAQ's period-start (`00:00..23:00`), and left `10,826,906` rows with `obs_timestamp_utc = NULL` plus `value_original = NULL` / `unit_original = NULL`.
4. **Disconnected `v1` vs. `v2` Dashboard Queries (`9` pages blind to `13.98M` rows):**
   - `overview.py`, `live_air_quality.py`, `city_analysis.py`, `station_analysis.py`, `pollutant_analysis.py`, `aqi_page.py`, `anomaly_detection.py`, `reports.py`, and `ai_assistant.py` read only `v1 observations` while calling `get_cities()` (`v1+v2`), causing `~300` cities to show empty results.
5. **Disconnected ML Training & Forecasting UI + `1h` Persistence Loss:**
   - `dashboard/forecasting.py` reads `pm25_rf*` / `pm10_rf*` (`200k`-row winter slice, `SUPPORTED_HORIZONS=[1,3,6]`) and ignores `models/training_pipeline.py` models (`pm2.5_global_global_6h_gradient_boosting` / `24h`).
   - `models/training_pipeline.py` `baseline_persistence()` returned constant `y_train[-1]` (`MAE=38.13` instead of `6.52`), masking that `FEATURE_COLUMNS_V2` (`lag_1h = shift(1)`) loses to true persistence at `1h` (`9.14` vs `6.52` MAE).
6. **Historical Explorer Date Filter & Granularity Mixing (`dashboard/historical_explorer.py`):**
   - `obs_timestamp BETWEEN ? AND ?` with `'2026-12-17'` drops `'2026-12-17 00:00:01'` onwards; `v2` query mixes `hourly`, `daily_aqi`, and `monthly_avg` when `aqi` or overlapping pollutants are queried.
7. **OpenAQ City Parser Gaps (`integrations/openaq_ingestor.py`):**
   - `CITY_TO_STATE` (~85 cities) misses smaller CPCB cities (e.g., `Indira Colony Vistar, Pali - RSPCB` stored as `city='Unknown'`), and `dashboard/data_import.py` has no OpenAQ v3 UI tab.

### Suspected Defects
1. **Row-shift gap bridging in `training_pipeline.py:engineer_features()`**: Using `grp.shift(k)` instead of timestamp-aligned lookup bridges multi-day sensor outages into fake consecutive hourly lags.
2. **Synthetic station inflation in coverage metrics**: `get_coverage_summary()` and `data_coverage.py` count `(City Average)` and `(Monthly Average)` entries inside `total_stations` (`1,452+`), inflating physical station counts.
3. **Slow full-table UI scans**: `generate_database_quality_report()` runs 6 full scans across `13.98M` rows on page load in `data_coverage.py` and `data_quality_monitor.py`.

### Correctly Functioning Components
1. **OpenAQ v3 Client & Checkpointed Ingestor (`openaq_client.py`, `openaq_ingestor.py`)**: Safe `408`/`429`/`5xx` retries, rate-limit backoff, preserves `value_original` + `unit_original`, accurately parses UTC→IST timestamps, and resumes cleanly across restarts (`1,391,237` rows stored).
2. **AQMSAT Client & Resumable Ingestor (`aqmsat_client.py`, `aqmsat_ingestor.py`)**: Monthly JSON parsing (`mean`, `stationCount`), isolated `(Monthly Average)` stations, and resumable `ingestion_jobs` work reliably.
3. **Daily AQI Mirror Integrity**: `daily_aqi` (`557,110`) and `air_quality_observations WHERE pollutant_code='aqi'` (`557,110`) match `1:1` with `0` value discrepancies.
4. **Data Quality Flag Retention**: Out-of-bounds (`574`), negative (`548`), source-flagged (`933`), and missing (`128`) rows are preserved in-place without silent deletion or interpolation.
5. **6h & 24h ML Skill (Clean Unshifted Data)**: Verified across Summer, Monsoon, and Winter 2026 holdouts + unseen stations (`HistGradientBoosting` beats true persistence in `12/12` seen holdouts and `11/12` unseen-station tests).
6. **Test Suite**: All `117` existing pytest tests pass.

### Unknowns Requiring Investigation
1. Whether any `v1 observations` rows (`~2,250` per pollutant labeled `'µg/m³'`) actually contain raw CPCB sub-indices or genuine concentrations from an earlier API schema (verify against live `data.gov.in` payload fields).
2. Exact distribution of `unit_original` for OpenAQ `co` (`1` `ppb` sensor) and `nox` (`589` `ppb` sensors) once ingested—confirm whether `ppb → µg/m³ (as NO₂)` or retaining `ppb` is preferred by end users.
3. Whether `data/datasets/bharat_air.db` should add a covering index on `(pollutant_code, station_master_id, quality_flag)` or cached summary table (`source_coverage`) to keep Streamlit load times `< 2s`.

---

## 2. Prioritized Fix Plan (Execute Only After Approval)

| Priority | Fix Item | Risk / Impact | Files / Tables Affected |
|---|---|---|---|
| **P0 (Critical)** | **Fix `CPCB_LIVE` (`v1`) AQI Sub-Index Isolation**: Stop feeding `'AQI Sub-Index'` rows into `aqi_calculator.py` concentration breakpoints; route `v1` sub-index rows into canonical `aqi_sub_index` or display as official sub-index; fix `overview.py` & `pollutant_analysis.py` hardcoded unit labels. | Fixes false `Severe` AQI & wrong `mg/m³`/`µg/m³` labels shown to users right now. | `data/validation.py`, `analytics/aqi_calculator.py`, `dashboard/overview.py`, `dashboard/aqi_page.py`, `dashboard/pollutant_analysis.py`, `dashboard/station_analysis.py` |
| **P0 (Critical)** | **Fix AQMSAT Timestamp Semantics (`+5h30m` & `1h` period alignment)**: Fix `aqmsat_client.py` to treat `.000Z` as IST period-end, convert to period-start IST (`-1h`) + valid UTC (`-05:30`), repair `INDIA_AQ_PORTAL` (`-5h30m` shift on `1,711,401` rows) and backfill `AQMSAT_INDIA_AQ_PORTAL` UTC timestamps safely from backup. | Eliminates `5.5h` and `1h` time shifts across `12.59M` hourly rows before any ML retrain or cross-source join. | `integrations/aqmsat_client.py`, `integrations/aqmsat_ingestor.py`, migration script on `air_quality_observations` (post-backup) |
| **P1 (High)** | **Implement `CanonicalObservation` Unified Query Layer**: Point `overview`, `live_air_quality`, `city_analysis`, `station_analysis`, `pollutant_analysis`, `aqi_page`, `anomaly_detection`, `reports`, and `ai_assistant` to unified `v2+v1` queries; fix `historical_explorer.py` `date_to` (`23:59:59`) and granularity filtering; separate `physical_station` from `city_average`/`monthly_average`. | Connects all `14M+` records across `340+` cities to every dashboard page and prevents synthetic aggregates from posing as sensors. | `data/storage.py`, `database/database_v2.py`, `dashboard/*.py`, `ai/pollution_assistant.py` |
| **P1 (High)** | **Unify ML Pipeline & Forecasting UI (`6h`/`24h` + Trust Gates)**: Fix `baseline_persistence()` in `training_pipeline.py`, switch `engineer_features()` to exact timestamp-aligned lags (no gap-bridging), retrain `6h` and `24h` `HistGradientBoosting` models on timestamp-repaired data, wire them into `dashboard/forecasting.py`, and keep `1h` ML gated until revalidated with `y(t)`. | Ensures UI exposes the best validated `6h`/`24h` models with honest true-persistence baselines and `±MAE` bands. | `models/training_pipeline.py`, `models/data_preparation.py`, `dashboard/forecasting.py`, `dashboard/model_evaluation.py` |
| **P2 (Medium)** | **Apply Data Trust Badges & Simplify Navigation**: Implement `data_trust_ui_specification.md` badges (Measured / Calculated / Predicted, 5-tier freshness, unit + averaging period) and consolidate `17` sidebar tabs into `6` intuitive user workflows. | Prevents misinterpretation by non-technical users and highlights stale/flagged sensors clearly. | `app.py`, `dashboard/*.py` |
| **P2 (Medium)** | **Expand OpenAQ City Parser & Resume `PM2.5`/`PM10` Ingestion**: Seed `CITY_TO_STATE` from the `342` AQMSAT cities to eliminate `city='Unknown'` (e.g. `Pali`), add OpenAQ v3 status/control to `data_import.py`, and resume remaining `1,400` pending `PM2.5`/`PM10` sensors in bounded chunks (`chunk_days=180`). | Completes nationwide physical-station coverage with full coordinate and city metadata. | `integrations/openaq_ingestor.py`, `dashboard/data_import.py` |
| **P3 (Low)** | **Performance & Caching for `14M+` Row Audits**: Pre-compute or cache `source_coverage` / quality summaries so `data_coverage.py` and `data_quality_monitor.py` render in `< 2s`. | Eliminates multi-minute dashboard waits. | `database/database_v2.py`, `data/quality_engine.py` |

---

**STOPPED FOR APPROVAL:** No database rows, source files, or model artifacts were modified during this Phase 11 audit. Please confirm which priority items (`P0`–`P3`) you approve to implement next.
