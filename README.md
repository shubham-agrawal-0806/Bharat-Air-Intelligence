# Bharat Air Intelligence v2

**AI-Based National Air Pollution Monitoring, Analysis and Prediction Platform for India**

---

## Overview

Bharat Air Intelligence is a Streamlit dashboard that collects, validates, and analyses air quality data from Indian monitoring stations. It supports historical data ingestion (from 2015 onwards), real-time live API data, automated quality checks, ML-based pollution forecasting, and AI-powered explanations via Google Gemini.

**Version 2.0** extends the original platform with:
- Extended national database schema (states, cities, station master, historical observations)
- Historical CSV ingestion pipeline for CPCB CAAQMS data
- OpenAQ v2 public API adapter
- Comprehensive data normalization
- Automated data quality validation engine
- Enhanced ML training pipeline (Random Forest, Gradient Boosting, XGBoost, LightGBM)
- 17-page dashboard covering national overview, historical explorer, data coverage, quality monitoring, model evaluation and import management

---

## Quick Start

### 1. Prerequisites

```
Python 3.10+
pip install -r requirements.txt
```

### 2. Configuration

```bash
cp .env.example .env
# Edit .env and set:
#   DATA_GOV_API_KEY=your_key_from_data.gov.in
#   GEMINI_API_KEY=your_gemini_key
```

### 3. Launch

```bash
streamlit run app.py
```

---

## Data Sources

| Source | Access Method | Coverage | Credentials |
|---|---|---|---|
| CPCB Real-Time API (data.gov.in) | REST API | Current readings, nationwide | `DATA_GOV_API_KEY` required |
| CPCB CAAQMS Historical Portal | CSV download (manual/semi-auto) | 2015–present, 800+ stations | None required |
| OpenAQ v2 Public API | Public REST API | 2015–present, India | None required |
| data.gov.in Historical Datasets | CSV download | Annual aggregates | Optional (`DATA_GOV_API_KEY`) |

### Adding Historical Data

CPCB historical CSVs (exported from [app.cpcbccr.com](https://app.cpcbccr.com)) can be ingested automatically:

1. Export CSV for a station from the CPCB CCR portal
2. Create a metadata sidecar file: `<filename>.meta.json`
   ```json
   {
     "station_name": "Punjabi Bagh, Delhi",
     "state": "Delhi",
     "city": "Delhi",
     "station_code": "DPCC_001"
   }
   ```
3. Place both files in `data/historical_csv/`
4. Open the **Data Import** page in the dashboard and click **Ingest All Historical CSVs**

Alternatively, use the filename convention: `STATE_CITY_STATION.csv` (e.g., `Delhi_Delhi_PunjabiBagh.csv`)

---

## Architecture

```
app.py                          # Streamlit entry point (17 pages)
├── dashboard/
│   ├── national_overview.py    # National stats map
│   ├── historical_explorer.py  # Time-series explorer with filters
│   ├── data_coverage.py        # Station/pollutant/source coverage
│   ├── data_quality_monitor.py # Quality flags, outlier analysis
│   ├── model_evaluation.py     # Test-set metrics, baseline comparison
│   ├── data_import.py          # Import management, job history
│   └── [11 existing pages]
├── integrations/
│   ├── cpcb_client.py          # CPCB data.gov.in live API
│   ├── historical_ingestor.py  # CSV + OpenAQ historical ingestion
│   └── source_discovery.py     # Source feasibility assessment
├── data/
│   ├── normalization.py        # Pollutant/unit/state/timestamp normalizer
│   ├── quality_engine.py       # Automated validation pipeline
│   └── [ingestion, validation, cleaning, storage, export]
├── database/
│   ├── schema.sql              # v1 schema (original)
│   ├── schema_v2.sql           # v2 schema (extended)
│   ├── database.py             # v1 CRUD helpers
│   └── database_v2.py         # v2 CRUD + reference data seeding
├── models/
│   ├── training_pipeline.py    # Full ML pipeline (multi-model, multi-horizon)
│   ├── pm25_forecaster.py      # PM2.5 Random Forest model
│   ├── pm10_forecaster.py      # PM10 Random Forest model
│   └── [data_preparation, evaluation, registry, anomaly detector]
├── analytics/                  # AQI, city, pollutant, trend analytics
├── ai/                         # Gemini integration
└── tests/
    ├── test_historical_pipeline.py  # 45 new tests (all pass)
    └── [6 existing test files]
```

---

## Database Schema (v2)

| Table | Purpose |
|---|---|
| `states` | 36 Indian states and UTs reference table |
| `cities` | City master, linked to states |
| `station_master` | National station master (name, code, lat/lon, agency) |
| `pollutants` | Pollutant reference (code, unit, description) |
| `air_quality_observations` | All observations (historical + live), source-stamped |
| `daily_aqi` | Computed daily AQI summaries |
| `data_sources` | Source registry (URL, licence, access method) |
| `ingestion_jobs` | Resumable job tracking with checksums |
| `data_quality_results` | Per-observation quality check log |
| `model_registry` | Trained model inventory |
| `model_evaluations` | Out-of-sample test metrics per model |
| `source_coverage` | Source × station coverage assessment |

Backward-compatible with v1 (`observations`, `stations`, `locations`, `api_retrieval_log`).

---

## Data Quality Policy

- **No fabrication**: only records actually downloaded are stored
- **Outliers flagged, not removed**: IQR-based flagging with `suspected_outlier` quality flag
- **No gap-filling**: missing intervals are reported but not interpolated
- **Source provenance preserved**: every observation records its data source, ingestion job ID, and original timestamp
- **Historical vs live strictly separated**: `source_type` column on every observation

Quality flags: `valid` | `zero` | `negative` | `suspected_outlier` | `missing_value` | `missing_timestamp` | `duplicate` | `invalid`

---

## ML Models

### Forecast Horizons
- 1-hour, 6-hour, 24-hour (requires sufficient hourly historical data)

### Models compared per pollutant × horizon
1. Random Forest (default)
2. Gradient Boosting
3. XGBoost (if installed: `pip install xgboost`)
4. LightGBM (if installed: `pip install lightgbm`)
5. Persistence baseline (last known value)
6. Mean baseline (training set mean)

### Features
| Category | Features |
|---|---|
| Time | hour, day_of_week, day_of_month, month, year, season |
| Cyclical | hour_sin, hour_cos, month_sin, month_cos, day_of_year |
| Lag | lag_1h, lag_2h, lag_3h, lag_6h, lag_12h, lag_24h |
| Rolling | rolling_mean_3h/6h/12h/24h, rolling_std, rolling_min/max |
| Missing-data | lag_1h_missing, lag_6h_missing |
| Station | station_encoded, state_encoded |

### Split method
Chronological 70/15/15 (train/val/test). No random shuffling. No target leakage.

### Minimum data requirements
| Model scope | Min. valid records |
|---|---|
| Global (all stations) | 200 |
| Station-specific | 50 |

---

## Running Tests

```bash
pytest tests/ -v
# Expected: 106/107 pass
# 1 pre-existing failure: test_no_api_key (test expects no key; .env has one configured)
```

New test file: [`tests/test_historical_pipeline.py`](tests/test_historical_pipeline.py) — 45 tests covering normalization, quality engine, database schema, CSV parsing, feature engineering, and model training.

---

## Source Provenance and Licensing

| Source | Licence | Attribution |
|---|---|---|
| CPCB (data.gov.in) | NDSAP | Central Pollution Control Board, Govt of India |
| CPCB CAAQMS Portal | CPCB Public Data | Central Pollution Control Board, Govt of India |
| OpenAQ | CC BY 4.0 | OpenAQ (openaq.org) |
| data.gov.in historical | NDSAP | Government of India |

---

## Known Limitations

1. **Historical data requires manual export**: CPCB CCR portal (app.cpcbccr.com) is a React SPA without a machine-readable bulk API. Historical CSVs must be exported manually per-station per-date-range.

2. **OpenAQ coverage is partial**: Not all Indian CPCB stations are in OpenAQ. Data quality and coverage varies by city.

3. **ML models require data first**: Models show `insufficient_data` status until at least 200 valid hourly observations are stored.

4. **No automatic nationwide 2015–present download**: This is a constraint of the available data sources — only the CPCB CCR portal has authoritative historical data, and it requires per-station export.

5. **XGBoost/LightGBM are optional**: Install separately for improved model performance.

---

## Minimum Actual Coverage Report

This report reflects what has actually been imported, not theoretical estimates.

| Metric | Current Value | Source |
|---|---|---|
| States/UTs covered | Depends on API response | CPCB Live API |
| Cities covered | Depends on API response | CPCB Live API |
| Stations | Depends on API response | CPCB Live API |
| Historical observations | 0 (requires CSV import) | CPCB Historical CSV |
| Live observations | Grows with each API collection | CPCB Live API |
| OpenAQ observations | 0 (requires running backfill) | OpenAQ v2 |

**To populate the database with historical data:**
1. Export CPCB CSVs from app.cpcbccr.com
2. Place in `data/historical_csv/` with `.meta.json` sidecars
3. Run ingestion from the Data Import page

**For live data:**
1. Configure `DATA_GOV_API_KEY` in `.env`
2. Click "Collect Fresh Data" on the Overview page

---

## Project Structure

```
bharat-air-intelligence/
├── app.py                  Main entry point
├── requirements.txt        Python dependencies
├── .env.example            Environment template
├── config/                 Settings and constants
├── dashboard/              17 Streamlit page modules
├── data/                   Ingestion, validation, normalization, quality, storage
├── database/               SQLite schema (v1+v2) and access layer
├── integrations/           CPCB API, Gemini, historical ingestion, source discovery
├── models/                 ML training pipeline, forecasters, registry
├── analytics/              AQI, city, pollutant, trend analytics
├── ai/                     Gemini prompt templates and assistant
├── utils/                  Date utilities, error handling, logging
├── scripts/                Collection and verification scripts
├── tests/                  107 unit tests (106 pass)
├── docs/                   API reference, data dictionary, known limitations
├── data/historical_csv/    Drop CPCB CSV exports here for ingestion
└── data/download_cache/    Cached downloads
```
