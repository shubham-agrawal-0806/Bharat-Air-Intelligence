# 05 — Database Guide (`bharat_air.db`)

## How Your Project Stores Information

Bharat Air Intelligence uses **SQLite** (a lightweight, serverless database stored in a single file on your hard drive) at:
`data/datasets/bharat_air.db`

It runs in **WAL mode** (`PRAGMA journal_mode = WAL;` — Write-Ahead Logging, which allows the dashboard to read data while an ingestion script is writing) with **Foreign Keys enabled** (`PRAGMA foreign_keys = ON;`).

---

## Actual Table Counts (Verified Directly From `bharat_air.db`)

| Table Name | Schema Version | Exact Row Count | Purpose |
|---|---:|---:|---|
| `air_quality_observations` | v2 | **13,515,825** | Unified historical & hourly/monthly/daily-AQI observations |
| `daily_aqi` | v2 | **557,110** | Canonical daily official CPCB AQI values (`2015-05-01` to `2026-12-16`) |
| `observations` | v1 | **15,794** | Live CPCB API snapshots (`2026-12-17`) |
| `openaq_sensors` | v2 | **7,913** | Discovered OpenAQ v3 sensors in India (38 completed, 7,874 pending) |
| `ingestion_jobs` | v2 | **2,741** | Audit log of every batch/city ingestion job |
| `station_master` | v2 | **1,452** | Master list of physical stations, city averages, and monthly averages |
| `openaq_locations` | v2 | **788** | Discovered OpenAQ v3 monitoring locations in India |
| `source_coverage` | v2 | **782** | Coverage summary per station/source |
| `stations` | v1 | **573** | v1 CPCB live station names |
| `cities` | v2 | **362** | Normalized Indian cities |
| `openaq_ingestion_checkpoints` | v2 | **313** | Date-chunk checkpoints for resumable OpenAQ ingestion |
| `locations` | v1 | **294** | v1 state/city pairs |
| `model_registry` | v2 | **45** | Metadata for trained ML models |
| `model_evaluations` | v2 | **45** | Out-of-sample ML evaluation metrics |
| `states` | v2 | **38** | Indian States and Union Territories |
| `model_training_history` | v1 | **28** | v1 training log |
| `pollutants` | v2 | **13** | Reference table of pollutants and standard units |
| `data_sources` | v2 | **7** | Registered data providers (CPCB, AQMSAT, OpenAQ, etc.) |
| `api_retrieval_log` | v1 | **6** | Live CPCB API fetch logs |
| `data_quality_results` | v2 | **6** | Summary audit records from quality verification |
| `app_events`, `data_quality_log`, `forecast_results` | v1 | **0** | Unused / empty legacy tables |

---

## Key Concepts Explained Simply

- **Primary Key (`id`):** A unique ID number (like a roll number) automatically assigned to every row (`INTEGER PRIMARY KEY AUTOINCREMENT`).
- **Foreign Key (`REFERENCES ...`):** A link pointing to a row in another table. For example, `air_quality_observations.station_master_id` points to `station_master.id` so we don't repeat the station name and city 13.5 million times.
- **Unique Constraint (`UNIQUE (...)`):** A rule enforced by SQLite that blocks duplicate rows.
- **Index (`CREATE INDEX ...`):** Like the index at the back of a textbook—lets SQLite jump directly to a station, pollutant, or timestamp without scanning all 13.5 million rows.

---

## Important Tables Explained (with Real Examples)

### 1. `states` & `cities`
- **What they store:** Normalized state/UT names (38 rows, e.g. `Delhi`, `Maharashtra`) and city names linked to `state_id` (362 rows).
- **Why required:** Prevents typos like `"New Delhi"` vs `"Delhi"` from splitting one city into two.

### 2. `station_master`
- **What it stores:** Every monitoring station or city-level aggregate (`1,452` rows), linked to `state_id` and `city_id`, plus `latitude`, `longitude`, `location_category` (`physical_station`, `city_average`, `monthly_average`, `sensor_network`), and `source_name`.
- **Example record:** `id=1`, `station_name="Delhi (City Average)"`, `location_category="city_average"`, `source_name="AQMSAT_INDIA_AQ_PORTAL"`, `latitude=None`.

### 3. `pollutants`
- **What it stores:** The 13 tracked pollutants (`pm2.5`, `pm10`, `no2`, `so2`, `co`, `ozone`, `nh3`, `pb`, `benzene`, `toluene`, `xylene`, `no`, `nox`) and their `standard_unit` (`µg/m³`, or `mg/m³` for `co`).

### 4. `air_quality_observations` (v2)
- **What it stores:** **13,515,825** pollutant readings across all v2 sources.
- **Key columns:** `station_master_id`, `data_source_id`, `pollutant_code`, `value_avg`, `value_original`, `unit`, `unit_original`, `obs_timestamp` (local IST), `obs_timestamp_utc`, `source_type` (`historical`, `monthly_avg`, `daily_aqi`), `quality_flag` (`valid`, `missing_value`, `suspect_negative`, `suspected_outlier`, `flagged_by_source`).
- **Duplicate prevention:** `UNIQUE (station_master_id, pollutant_code, obs_timestamp, data_source_id)` ensures re-running an import never creates duplicate rows.

### 5. `daily_aqi`
- **What it stores:** **557,110** daily official CPCB AQI rows (`obs_date`, `aqi_value`, `aqi_category`, `dominant_pollutant`, `aqi_source='cpcb_official'`).
- **Important note:** `air_quality_observations` also holds a 1:1 mirror of these 557,110 rows with `pollutant_code='aqi'` for unified queries, so queries summing pollutant measurements filter out `pollutant_code='aqi'` to avoid double-counting.

### 6. `data_sources` & `ingestion_jobs`
- **What they store:** `data_sources` (7 rows) describes each provider; `ingestion_jobs` (2,741 rows) tracks every import run's `status` (`success`, `partial`, `failed`, `running`), `new_records`, and `duplicate_records`.

### 7. `model_registry` & `model_evaluations`
- **What they store:** 45 registered ML models (`model_name`, `model_type`, `pollutant`, `scope`, `forecast_horizon_hours`) and 45 evaluation records (`mae`, `rmse`, `r2`, `baseline_mae`).

### 8. OpenAQ Tables (`openaq_locations`, `openaq_sensors`, `openaq_ingestion_checkpoints`)
- **What they store:** Inventory of 788 Indian OpenAQ locations and 7,913 sensors, plus 313 date-chunk checkpoints so interrupted OpenAQ downloads can resume without starting over.

---

## Backups & Data Separation

- **Historical vs. Live Separation:** Live CPCB snapshots go into v1 `observations` (15,794 rows), while v2 `air_quality_observations` uses `source_type` (`historical`, `monthly_avg`, `daily_aqi`).
- **Missing Values:** Missing hours are **never filled** with fake averages. Null values in AQMSAT daily AQI (128 rows) are stored with `quality_flag='missing_value'`.
- **Database Backups:** Three manual backup files exist in `data/datasets/`: `bharat_air.db.bak_20261217_153555`, `bharat_air.db.bak_20261217_201405`, and `bharat_air.db.bak_phase10`. (There is no automated backup scheduler in the code.)
