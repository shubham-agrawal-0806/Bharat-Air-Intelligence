# Phase 11 — Task 4: Canonical Data Contract Specification

**Status:** Proposed Design (No schema changes made; awaits user approval)

---

## 1. Canonical Internal Observation Contract (`CanonicalObservation`)

Every data-access helper (`get_observations_df`, `get_historical_observations_df`, `get_latest_per_station`, analytics, ML, and Gemini context builders) should return rows conforming to a single unified contract:

| Field Name | Type | Nullable | Definition & Semantics |
|---|---|---|---|
| `observation_id` | `int` | No | Primary key (`air_quality_observations.id` or `v1` migrated ID) |
| `source_id` | `int` | No | Foreign key to `data_sources.id` (with `source_name` / `source_display_name` joined) |
| `source_station_id` | `str` | Yes | Native upstream station/location identifier (e.g. `openaq_location_id`, `AQMSAT_*`, or raw CPCB station string) |
| `internal_station_id` | `int` | No | Canonical `station_master.id` |
| `station_name` | `str` | No | Normalized station name (`station_master.station_name`) |
| `location_category` | `str` | No | `physical_station` \| `city_average` \| `monthly_average` (prevents synthetic aggregates from posing as sensors) |
| `city` | `str` | No | Normalized city (`cities.name`, never `'Unknown'` when parseable from station name) |
| `state` | `str` | No | Normalized Indian State/UT (`states.name`) |
| `pollutant` | `str` | No | Canonical lowercase pollutant code (`pm2.5`, `pm10`, `no2`, `so2`, `co`, `ozone`, `nh3`, `no`, `nox`, `pb`, `aqi`, `aqi_sub_index`) |
| `original_value` | `float` | Yes | Exact unmodified numeric value from source (`value_original`); never overwritten |
| `original_unit` | `str` | Yes | Exact unit string reported by source (`unit_original`, or `'unknown_sub_index'` if CPCB API omits unit) |
| `normalized_value` | `float` | Yes | Standardized numeric value in `canonical_unit` (or `NULL` if raw value cannot be safely converted, e.g. `AQI Sub-Index` vs concentration) |
| `canonical_unit` | `str` | No | Policy unit (`µg/m³`, `mg/m³` for `co`, `ppb` for `nox`, `AQI` for AQI/sub-index) |
| `local_timestamp` | `str` | No | `YYYY-MM-DD HH:MM:SS` in `Asia/Kolkata` (IST), standardized to **period-start** for interval averages |
| `utc_timestamp` | `str` | Yes | `YYYY-MM-DD HH:MM:SS` in UTC (`obs_timestamp_utc`); converted only from valid local/source timestamps with verified timezone |
| `averaging_period` | `str` | No | `instantaneous` \| `1h` \| `24h` \| `1m` (1 month) |
| `data_granularity` | `str` | No | `hourly` \| `daily_aqi` \| `monthly_avg` \| `live_snapshot` |
| `quality_flag` | `str` | No | `valid` \| `zero` \| `suspected_outlier` \| `suspect_negative` \| `flagged_by_source` \| `missing_value` \| `missing_timestamp` \| `inconsistent` |
| `source_type` | `str` | No | `live` \| `historical` |
| `measurement_nature` | `str` | No | `measured` \| `calculated` \| `predicted` |

---

## 2. How All Modules Must Consume This Contract

1. **Single Unified Query Layer (`data/storage.py`)**:
   - Deprecate direct `v1 observations` queries inside dashboard pages (`overview`, `live_air_quality`, `city_analysis`, `station_analysis`, `pollutant_analysis`, `aqi_page`, `anomaly_detection`, `reports`, `ai_assistant`).
   - Provide `query_observations(granularity=..., location_category=..., pollutants=..., ...)` returning DataFrames matching `CanonicalObservation`.
2. **Strict Separation of Granularity & Measurement Nature**:
   - **Live / Physical Station Views**: Filter `location_category == 'physical_station'` and `data_granularity IN ('hourly', 'live_snapshot')`. Never mix `monthly_avg` or `city_average` into physical station tables.
   - **AQI Calculations (`analytics/aqi_calculator.py`)**: Require `measurement_nature == 'measured'`, `pollutant != 'aqi_sub_index'`, and `canonical_unit` matching `AQI_BREAKPOINTS` (`mg/m³` for `co`, `µg/m³` for all others). If only `aqi_sub_index` rows exist (from `CPCB_LIVE`), display them explicitly as *"Official CPCB Sub-Index"* rather than feeding them into concentration breakpoints.
   - **ML Training & Inference (`models/*.py`)**: Require `data_granularity == 'hourly'`, `measurement_nature == 'measured'`, `quality_flag IN ('valid', 'zero')`, and `local_timestamp` standardized to period-start IST (excluding `INDIA_AQ_PORTAL` rows until their `+5h30m` shift is repaired).
   - **Gemini AI Assistant (`ai/pollution_assistant.py`)**: Build context from `CanonicalObservation` fields (`canonical_unit`, `local_timestamp`, `location_category`, `measurement_nature`, `source_name`) so Gemini never confuses sub-indices with concentrations or forecasts with measurements.

---

## 3. Non-Destructive Schema Additions (Pending Approval)

Once approved, additive `ALTER TABLE` columns (preserving all `13.98M+` existing rows without rebuild):
- `air_quality_observations`: add `averaging_period TEXT`, `data_granularity TEXT`, `measurement_nature TEXT DEFAULT 'measured'`, `unit_conversion_note TEXT`.
- Backfill `v1 observations` (`3,939` rows) into `air_quality_observations` with `data_source = 'CPCB_LIVE'`, `data_granularity = 'live_snapshot'`, and `pollutant_code = 'aqi_sub_index'` (or preserved `original_unit = 'AQI Sub-Index'`), keeping `v1` intact for backward compatibility.
