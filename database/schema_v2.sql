-- database/schema_v2.sql
-- Bharat Air Intelligence v2 — Extended SQLite schema
-- Adds: states, cities, stations (extended), pollutants, air_quality_observations,
--       daily_aqi, data_sources, ingestion_jobs, data_quality_results,
--       model_registry, model_evaluations
-- Safe to run on a database already initialised with schema.sql (uses CREATE IF NOT EXISTS).

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ─── States / Union Territories ───────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS states (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    code        TEXT,               -- e.g. 'DL', 'MH'
    is_ut       INTEGER NOT NULL DEFAULT 0,  -- 1 = Union Territory
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now'))
);

-- ─── Cities ───────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS cities (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    state_id    INTEGER NOT NULL REFERENCES states(id),
    name        TEXT    NOT NULL,
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now')),
    UNIQUE (state_id, name)
);

-- ─── Monitoring Stations (extended) ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS station_master (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    state_id            INTEGER REFERENCES states(id),
    city_id             INTEGER REFERENCES cities(id),
    station_name        TEXT    NOT NULL,
    station_code        TEXT,               -- official CPCB station code if available
    station_raw         TEXT,               -- original string from source
    operating_agency    TEXT DEFAULT 'CPCB',
    latitude            REAL,
    longitude           REAL,
    coordinate_source   TEXT,
    coordinate_retrieved_at TEXT,
    coordinate_confidence TEXT DEFAULT 'none',
    provider_location_id TEXT,
    location_category   TEXT DEFAULT 'physical_station',
    first_obs_date      TEXT,
    last_obs_date       TEXT,
    status              TEXT NOT NULL DEFAULT 'unknown',  -- active|inactive|unknown
    source_name         TEXT,               -- which data_sources entry it came from
    created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now')),
    updated_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now')),
    UNIQUE (station_code, source_name),
    UNIQUE (station_name, state_id, city_id)
);

-- ─── Pollutants reference ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS pollutants (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    code            TEXT    NOT NULL UNIQUE,  -- normalised lower-case e.g. 'pm2.5'
    display_name    TEXT    NOT NULL,
    standard_unit   TEXT    NOT NULL,
    description     TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now'))
);

-- ─── Data Sources ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS data_sources (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL UNIQUE,  -- e.g. 'CPCB_LIVE', 'CPCB_HISTORICAL_CSV'
    display_name    TEXT    NOT NULL,
    source_url      TEXT,
    licence         TEXT,
    attribution     TEXT,
    description     TEXT,
    first_available TEXT,
    last_available  TEXT,
    frequency       TEXT,   -- hourly|daily|monthly|realtime
    format          TEXT,   -- json|csv|xlsx
    access_method   TEXT,   -- api|csv_download|public_archive
    is_active       INTEGER NOT NULL DEFAULT 1,
    notes           TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now'))
);

-- ─── Ingestion Jobs ───────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ingestion_jobs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id       INTEGER REFERENCES data_sources(id),
    job_type        TEXT    NOT NULL,   -- full|incremental|backfill|station_specific
    state_filter    TEXT,
    city_filter     TEXT,
    station_filter  TEXT,
    date_from       TEXT,
    date_to         TEXT,
    status          TEXT    NOT NULL DEFAULT 'pending',  -- pending|running|success|partial|failed|skipped
    started_at      TEXT,
    finished_at     TEXT,
    total_fetched   INTEGER DEFAULT 0,
    new_records     INTEGER DEFAULT 0,
    duplicate_records INTEGER DEFAULT 0,
    invalid_records INTEGER DEFAULT 0,
    error_message   TEXT,
    checksum        TEXT,   -- optional checksum of downloaded file
    file_path       TEXT,   -- local path of downloaded file if applicable
    retry_count     INTEGER DEFAULT 0,
    max_retries     INTEGER DEFAULT 3,
    notes           TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now'))
);

-- ─── Air Quality Observations (extended) ─────────────────────────────────────
-- Keeps both historical imported data and live API data.
-- source_type distinguishes them: 'historical'|'live'
CREATE TABLE IF NOT EXISTS air_quality_observations (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    station_master_id       INTEGER REFERENCES station_master(id),
    -- Fallback for legacy rows using old stations table
    legacy_station_id       INTEGER REFERENCES stations(id),
    data_source_id          INTEGER REFERENCES data_sources(id),
    pollutant_code          TEXT    NOT NULL,   -- normalised, e.g. 'pm2.5'
    pollutant_raw           TEXT,
    value_min               REAL,
    value_max               REAL,
    value_avg               REAL,
    value_original          REAL,               -- raw value before any unit conversion
    unit                    TEXT,
    unit_original           TEXT,               -- original unit from source
    obs_timestamp           TEXT    NOT NULL,   -- observation time (source tz)
    obs_timestamp_utc       TEXT,               -- UTC normalized
    timezone                TEXT,               -- source timezone string e.g. 'Asia/Kolkata'
    retrieval_timestamp     TEXT    NOT NULL,   -- when we stored this record (UTC)
    source_record_id        TEXT,               -- source-specific record identifier
    source_type             TEXT    NOT NULL DEFAULT 'live',  -- historical|live
    ingestion_job_id        INTEGER REFERENCES ingestion_jobs(id),
    quality_flag            TEXT    NOT NULL DEFAULT 'valid',
    created_at              TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now')),
    UNIQUE (station_master_id, pollutant_code, obs_timestamp, data_source_id)
);

-- ─── Daily AQI summary ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS daily_aqi (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    station_master_id   INTEGER REFERENCES station_master(id),
    obs_date            TEXT    NOT NULL,   -- YYYY-MM-DD
    aqi_value           REAL,
    aqi_category        TEXT,
    dominant_pollutant  TEXT,
    aqi_source          TEXT NOT NULL DEFAULT 'calculated',  -- cpcb_official|third_party|calculated
    pm25_avg            REAL,
    pm10_avg            REAL,
    no2_avg             REAL,
    so2_avg             REAL,
    co_avg              REAL,
    ozone_avg           REAL,
    nh3_avg             REAL,
    hourly_completeness REAL,  -- fraction of hours with valid data
    data_source_id      INTEGER REFERENCES data_sources(id),
    created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now')),
    UNIQUE (station_master_id, obs_date, aqi_source)
);

-- ─── Data Quality Results ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS data_quality_results (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    observation_id      INTEGER REFERENCES air_quality_observations(id),
    ingestion_job_id    INTEGER REFERENCES ingestion_jobs(id),
    station_master_id   INTEGER REFERENCES station_master(id),
    check_name          TEXT    NOT NULL,
    check_category      TEXT    NOT NULL,  -- completeness|validity|consistency|outlier|duplicate
    result              TEXT    NOT NULL,  -- pass|warning|fail
    original_value      TEXT,
    expected_range      TEXT,
    description         TEXT,
    action_taken        TEXT,              -- flagged|retained|excluded|corrected
    logged_at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now'))
);

-- ─── Model Registry ───────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS model_registry (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    model_name      TEXT    NOT NULL,
    model_type      TEXT    NOT NULL,   -- random_forest|gradient_boosting|xgboost|lightgbm|baseline_mean|baseline_persistence
    pollutant       TEXT    NOT NULL,
    scope           TEXT    NOT NULL DEFAULT 'global',  -- global|state|city|station
    scope_value     TEXT,               -- e.g. station name when scope=station
    version         TEXT,
    file_path       TEXT,
    forecast_horizon_hours INTEGER,
    training_start  TEXT,
    training_end    TEXT,
    training_records INTEGER,
    test_records    INTEGER,
    feature_list    TEXT,               -- JSON array of feature names
    hyperparams     TEXT,               -- JSON
    status          TEXT NOT NULL DEFAULT 'trained',  -- trained|failed|insufficient_data|deprecated
    notes           TEXT,
    trained_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now'))
);

-- ─── Model Evaluations ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS model_evaluations (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    model_id        INTEGER REFERENCES model_registry(id),
    eval_type       TEXT    NOT NULL,  -- test|validation|live_backtest
    eval_period_start TEXT,
    eval_period_end   TEXT,
    n_records       INTEGER,
    mae             REAL,
    rmse            REAL,
    r2              REAL,
    mape            REAL,
    baseline_mae    REAL,
    baseline_rmse   REAL,
    improvement_pct REAL,
    per_station_metrics TEXT,  -- JSON
    per_city_metrics    TEXT,  -- JSON
    evaluated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now'))
);

-- ─── Source Coverage Report ───────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS source_coverage (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    data_source_id  INTEGER REFERENCES data_sources(id),
    state           TEXT,
    city            TEXT,
    station_name    TEXT,
    station_code    TEXT,
    pollutants_available TEXT,  -- comma-separated
    first_date      TEXT,
    last_date       TEXT,
    frequency       TEXT,
    total_records   INTEGER,
    gap_pct         REAL,       -- percentage of missing expected readings
    assessed_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now'))
);

-- ─── Indices ──────────────────────────────────────────────────────────────────
CREATE INDEX IF NOT EXISTS idx_aqo_station       ON air_quality_observations(station_master_id);
CREATE INDEX IF NOT EXISTS idx_aqo_pollutant     ON air_quality_observations(pollutant_code);
CREATE INDEX IF NOT EXISTS idx_aqo_obs_ts        ON air_quality_observations(obs_timestamp);
CREATE INDEX IF NOT EXISTS idx_aqo_obs_ts_utc    ON air_quality_observations(obs_timestamp_utc);
CREATE INDEX IF NOT EXISTS idx_aqo_source_type   ON air_quality_observations(source_type);
CREATE INDEX IF NOT EXISTS idx_aqo_quality       ON air_quality_observations(quality_flag);
CREATE INDEX IF NOT EXISTS idx_aqo_ds            ON air_quality_observations(data_source_id);
CREATE INDEX IF NOT EXISTS idx_aqo_job           ON air_quality_observations(ingestion_job_id);
CREATE INDEX IF NOT EXISTS idx_daily_aqi_station ON daily_aqi(station_master_id);
CREATE INDEX IF NOT EXISTS idx_daily_aqi_date    ON daily_aqi(obs_date);
CREATE INDEX IF NOT EXISTS idx_sm_state          ON station_master(state_id);
CREATE INDEX IF NOT EXISTS idx_sm_city           ON station_master(city_id);
CREATE INDEX IF NOT EXISTS idx_sm_code           ON station_master(station_code);
CREATE INDEX IF NOT EXISTS idx_cities_state      ON cities(state_id);
CREATE INDEX IF NOT EXISTS idx_ij_source         ON ingestion_jobs(source_id);
CREATE INDEX IF NOT EXISTS idx_ij_status         ON ingestion_jobs(status);
CREATE INDEX IF NOT EXISTS idx_dqr_obs           ON data_quality_results(observation_id);
CREATE INDEX IF NOT EXISTS idx_dqr_station       ON data_quality_results(station_master_id);
CREATE INDEX IF NOT EXISTS idx_mr_pollutant      ON model_registry(pollutant, scope);
CREATE INDEX IF NOT EXISTS idx_me_model          ON model_evaluations(model_id);
CREATE INDEX IF NOT EXISTS idx_sc_source         ON source_coverage(data_source_id);

-- ─── OpenAQ v3 Inventory & Checkpointing ──────────────────────────────────────
CREATE TABLE IF NOT EXISTS openaq_locations (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    openaq_location_id  INTEGER NOT NULL UNIQUE,
    name                TEXT    NOT NULL,
    locality            TEXT,
    city_parsed         TEXT,
    state_parsed        TEXT,
    country_code        TEXT    NOT NULL DEFAULT 'IN',
    timezone            TEXT    DEFAULT 'Asia/Kolkata',
    provider_name       TEXT,
    owner_name          TEXT,
    is_mobile           INTEGER DEFAULT 0,
    is_monitor          INTEGER DEFAULT 1,
    latitude            REAL,
    longitude           REAL,
    datetime_first      TEXT,
    datetime_last       TEXT,
    station_master_id   INTEGER REFERENCES station_master(id),
    raw_json            TEXT,
    discovered_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now')),
    updated_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now'))
);

CREATE TABLE IF NOT EXISTS openaq_sensors (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    openaq_sensor_id    INTEGER NOT NULL UNIQUE,
    openaq_location_id  INTEGER NOT NULL REFERENCES openaq_locations(openaq_location_id),
    parameter_id        INTEGER,
    parameter_name      TEXT    NOT NULL,
    pollutant_code      TEXT,
    units               TEXT,
    display_name        TEXT,
    datetime_first      TEXT,
    datetime_last       TEXT,
    observed_count      INTEGER,
    ingestion_status    TEXT    NOT NULL DEFAULT 'pending', -- pending|in_progress|completed|empty|failed
    last_ingested_utc   TEXT,
    records_inserted    INTEGER DEFAULT 0,
    error_message       TEXT,
    updated_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now'))
);

CREATE TABLE IF NOT EXISTS openaq_ingestion_checkpoints (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    openaq_sensor_id    INTEGER NOT NULL REFERENCES openaq_sensors(openaq_sensor_id),
    chunk_start_utc     TEXT    NOT NULL,
    chunk_end_utc       TEXT    NOT NULL,
    status              TEXT    NOT NULL DEFAULT 'pending', -- pending|completed|empty|failed
    records_fetched     INTEGER DEFAULT 0,
    records_inserted    INTEGER DEFAULT 0,
    records_skipped     INTEGER DEFAULT 0,
    invalid_records     INTEGER DEFAULT 0,
    error_message       TEXT,
    updated_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now')),
    UNIQUE (openaq_sensor_id, chunk_start_utc, chunk_end_utc)
);

CREATE INDEX IF NOT EXISTS idx_oaq_loc_city      ON openaq_locations(city_parsed);
CREATE INDEX IF NOT EXISTS idx_oaq_loc_state     ON openaq_locations(state_parsed);
CREATE INDEX IF NOT EXISTS idx_oaq_loc_prov      ON openaq_locations(provider_name);
CREATE INDEX IF NOT EXISTS idx_oaq_sen_loc       ON openaq_sensors(openaq_location_id);
CREATE INDEX IF NOT EXISTS idx_oaq_sen_pol       ON openaq_sensors(pollutant_code);
CREATE INDEX IF NOT EXISTS idx_oaq_ckpt_sen      ON openaq_ingestion_checkpoints(openaq_sensor_id);
