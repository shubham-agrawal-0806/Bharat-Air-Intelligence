-- database/schema.sql
-- Bharat Air Intelligence — SQLite database schema
-- Run this once via database/database.py to initialise the database.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ─── Locations ───────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS locations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    country     TEXT    NOT NULL DEFAULT 'India',
    state       TEXT    NOT NULL,
    city        TEXT    NOT NULL,
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now')),
    UNIQUE (state, city)
);

-- ─── Monitoring Stations ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS stations (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    location_id     INTEGER NOT NULL REFERENCES locations(id),
    station_name    TEXT    NOT NULL,
    station_raw     TEXT,       -- original API string before normalisation
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now')),
    UNIQUE (location_id, station_name)
);

-- ─── Pollutant Observations ──────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS observations (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    station_id      INTEGER NOT NULL REFERENCES stations(id),
    pollutant_id    TEXT    NOT NULL,   -- normalised, e.g. 'pm2.5'
    pollutant_raw   TEXT,               -- raw API value, e.g. 'PM2.5'
    pollutant_min   REAL,
    pollutant_max   REAL,
    pollutant_avg   REAL,
    pollutant_unit  TEXT,
    source_timestamp    TEXT,           -- timestamp from the CPCB source
    retrieval_timestamp TEXT NOT NULL,  -- when we fetched this record (UTC)
    data_source     TEXT NOT NULL DEFAULT 'CPCB',
    quality_flag    TEXT NOT NULL DEFAULT 'valid',
    batch_id        INTEGER,            -- links back to api_retrieval_log
    UNIQUE (station_id, pollutant_id, source_timestamp)
);

-- ─── API Retrieval Log ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS api_retrieval_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at      TEXT    NOT NULL,
    finished_at     TEXT,
    status          TEXT    NOT NULL DEFAULT 'running', -- running|success|partial|failed
    total_records   INTEGER DEFAULT 0,
    new_records     INTEGER DEFAULT 0,
    duplicate_records INTEGER DEFAULT 0,
    error_message   TEXT,
    api_key_masked  TEXT    -- first 4 chars + *** — never the full key
);

-- ─── Data Quality Log ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS data_quality_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id        INTEGER,
    logged_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now')),
    record_ref      TEXT,   -- e.g. 'station_id:pollutant:timestamp'
    issue_type      TEXT    NOT NULL,
    original_value  TEXT,
    corrected_value TEXT,
    action_taken    TEXT
);

-- ─── Forecast Results ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS forecast_results (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    model_name      TEXT    NOT NULL,
    pollutant_id    TEXT    NOT NULL,
    station_id      INTEGER REFERENCES stations(id),
    location_id     INTEGER REFERENCES locations(id),
    forecast_dt     TEXT    NOT NULL,
    predicted_value REAL    NOT NULL,
    lower_bound     REAL,
    upper_bound     REAL,
    generated_at    TEXT    NOT NULL,
    model_version   TEXT
);

-- ─── Model Training History ──────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS model_training_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    model_name      TEXT    NOT NULL,
    pollutant_id    TEXT    NOT NULL,
    trained_at      TEXT    NOT NULL,
    training_records INTEGER,
    test_records    INTEGER,
    mae             REAL,
    rmse            REAL,
    r2              REAL,
    baseline_mae    REAL,
    model_path      TEXT,
    status          TEXT    NOT NULL DEFAULT 'trained', -- trained|failed|insufficient_data
    notes           TEXT
);

-- ─── Application Events ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS app_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type  TEXT NOT NULL,
    description TEXT,
    logged_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now'))
);

-- ─── Indices ─────────────────────────────────────────────────────────────────
CREATE INDEX IF NOT EXISTS idx_obs_station       ON observations(station_id);
CREATE INDEX IF NOT EXISTS idx_obs_pollutant     ON observations(pollutant_id);
CREATE INDEX IF NOT EXISTS idx_obs_source_ts     ON observations(source_timestamp);
CREATE INDEX IF NOT EXISTS idx_obs_retrieval_ts  ON observations(retrieval_timestamp);
CREATE INDEX IF NOT EXISTS idx_obs_quality       ON observations(quality_flag);
CREATE INDEX IF NOT EXISTS idx_stations_loc      ON stations(location_id);
CREATE INDEX IF NOT EXISTS idx_forecast_model    ON forecast_results(model_name, pollutant_id);
CREATE INDEX IF NOT EXISTS idx_forecast_dt       ON forecast_results(forecast_dt);
