# 06 — Data Pipeline

## The Complete Journey of an Air-Quality Reading

Here is how a single PM2.5 reading travels from a physical sensor in India to your Streamlit screen:

```mermaid
flowchart LR
    S["1. Monitoring Station\nMeasures PM2.5 (µg/m³)"] --> P["2. Data Provider\nCPCB / AQMSAT / OpenAQ"]
    P --> API["3. API Client\n(cpcb_client / aqmsat_client / openaq_client)\nPagination + Retries + Rate-Limit"]
    API --> VAL["4. Validation & Cleaning\n(validation.py / cleaning.py / normalization.py)\nUnits + IST/UTC Timestamps + Bounds"]
    VAL --> ID["5. Station & Pollutant Lookup\n(get_or_create_station_master)"]
    ID --> DB["6. SQLite Storage\n(INSERT OR IGNORE)\nUnique Key blocks duplicates"]
    DB --> QE["7. Quality Engine\n(quality_engine.py)\nFlags negatives/outliers"]
    QE --> UI["8. Dashboard\n(storage.py / database_v2.py)\nCharts, Maps & Forecasts"]
```

---

## Step-by-Step Code Walkthrough

### Live CPCB Pipeline (`data/ingestion.py` → `run_ingestion()`)
1. **Fetch (`integrations/cpcb_client.py` → `CPCBClient.fetch_all_records()`):** Calls `api.data.gov.in` in pages (`CPCB_PAGE_LIMIT=500`, up to `CPCB_MAX_PAGES=10`).
2. **Validate (`data/validation.py` → `validate_batch()`):** Checks required fields, parses timestamps using `CPCB_DATE_FORMATS`, normalizes pollutant names (`PM2.5` → `pm2.5`).
3. **Clean (`data/cleaning.py` → `clean_dataframe()`, `remove_duplicates_df()`):** Drops malformed rows and in-memory duplicates.
4. **Store (`database/database.py` → `get_or_create_location()`, `get_or_create_station()`, `insert_observation()`):** Writes to v1 `observations` inside a `db_connection()` transaction and logs counts to `api_retrieval_log`.

### Historical AQMSAT Pipeline (`integrations/aqmsat_ingestor.py`)
- `ingest_daily_aqi_for_city()` fetches `/api/city/days`, creates an `ingestion_jobs` row, resolves `station_master_id`, and inserts into both `daily_aqi` and `air_quality_observations`.
- `ingest_monthly_for_city()` and `ingest_hourly_for_station()` chunk requests by year (`from=YYYY-01-01&to=YYYY-12-31`), normalize units via `data/normalization.py`, and use `insert_observation_v2()`.

### Resumable OpenAQ v3 Pipeline (`integrations/openaq_ingestor.py`)
1. **Discovery:** Fetches Indian locations (`countries_id=9`) and sensors, saving them in `openaq_locations` and `openaq_sensors`.
2. **Checkpointing:** Splits each sensor's history into date chunks stored in `openaq_ingestion_checkpoints` (`pending` → `completed` / `empty` / `failed`).
3. **Rate-Limit Protection (`openaq_client.py` → `_respect_rate_limit()`):** Reads `X-Ratelimit-Remaining` and `X-Ratelimit-Reset` headers; if `<= 2` requests remain, sleeps before continuing. On HTTP `429` or `5xx`, retries with exponential backoff (`API_RETRY_BACKOFF * 2^attempt`).

---

## What Happens If the App Stops Mid-Ingestion?

- **SQLite Atomicity:** Each batch commits inside `with db_conn() as conn:`. Uncommitted rows roll back cleanly so the database is never corrupted.
- **Idempotency (Safe Re-runs):** Because `air_quality_observations` has `UNIQUE (station_master_id, pollutant_code, obs_timestamp, data_source_id)` and `observations` has `UNIQUE (station_id, pollutant_id, source_timestamp)`, re-running an interrupted job skips already-saved rows as duplicates.
- **OpenAQ Resumption:** Completed date chunks in `openaq_ingestion_checkpoints` are marked `completed`, so resuming skips finished chunks.
- **SQLite Locking:** `WAL` mode + connection `timeout` in `database/database.py` prevents most read/write blocks, though two heavy write scripts running simultaneously can still hit a lock.
