# 02 — System Architecture

## High-Level Architecture Diagram

Because your project evolved from **v1** (live CPCB monitoring) to **v2** (national historical platform with multiple sources and ML), the actual architecture has **two connected database layers** inside the same SQLite file (`data/datasets/bharat_air.db`):

```mermaid
flowchart TD
    subgraph Sources["1. External Data Sources"]
        CPCB["CPCB Live API\n(data.gov.in)"]
        AQMSAT["AQMSAT Portal\n(airquality.aqmsat.com)"]
        OPENAQ["OpenAQ v3 API\n(api.openaq.org/v3)"]
        CSV["Manual CPCB CSVs\n(data/data/historical_csv)"]
    end

    subgraph Collection["2. Data Collection & Ingestion"]
        C_CLI["integrations/cpcb_client.py\n+ data/ingestion.py"]
        A_CLI["integrations/aqmsat_client.py\n+ aqmsat_ingestor.py"]
        O_CLI["integrations/openaq_client.py\n+ openaq_ingestor.py"]
        H_CLI["integrations/historical_ingestor.py"]
    end

    subgraph Processing["3. Validation, Cleaning & Quality"]
        VAL["data/validation.py\n& data/cleaning.py"]
        NORM["data/normalization.py\n(units, states, cities, pollutants)"]
        QE["data/quality_engine.py\n(flags outliers/negatives, never deletes)"]
    end

    subgraph DB["4. SQLite Database (data/datasets/bharat_air.db)"]
        V1["v1 Tables\n(observations: 15,794 rows\nstations, locations)"]
        V2["v2 Tables\n(air_quality_observations: 13.5M rows\ndaily_aqi: 557k rows, station_master)"]
        META["Audit & ML Tables\n(ingestion_jobs, model_registry\nmodel_evaluations, openaq_*)"]
    end

    subgraph ML["5. Analytics, ML & AI"]
        AQI["analytics/aqi_calculator.py\n(CPCB Sub-Index AQI)"]
        ML_UI["models/base_forecaster.py\n(RF 1h/3h/6h used by UI)"]
        ML_P7["models/training_pipeline.py\n(Batch RF/GB experiments)"]
        ANOM["models/anomaly_detector.py\n(Isolation Forest)"]
        GEM["ai/pollution_assistant.py\n+ integrations/gemini_client.py"]
    end

    subgraph UI["6. Streamlit Dashboard (app.py — 17 Pages)"]
        V1_PAGES["v1 Live Pages\n(Overview, Live AQ, City/Station,\nAQI, Anomaly, Reports, AI)"]
        V2_PAGES["v2 National Pages\n(National Overview, Historical,\nCoverage, Quality, Forecasting, Eval)"]
    end

    CPCB --> C_CLI --> VAL --> V1
    AQMSAT --> A_CLI --> NORM --> V2
    OPENAQ --> O_CLI --> NORM --> V2
    CSV --> H_CLI --> NORM --> V2
    V2 --> QE --> META

    V1 --> V1_PAGES
    V1 --> AQI --> V1_PAGES
    V1 --> ANOM --> V1_PAGES
    V1 --> GEM --> V1_PAGES

    V2 --> V2_PAGES
    V2 --> ML_UI --> V2_PAGES
    V2 --> ML_P7 --> META
```

---

## Component-by-Component Breakdown

### 1. Configuration (`config/`)
- **What it is:** Central settings and scientific reference tables.
- **Why it exists:** Keeps API keys out of code and stores CPCB AQI formulas in one place.
- **Input:** Environment variables from `.env` (loaded via `python-dotenv`).
- **Output:** Python constants (`CPCB_API_KEY`, `OPENAQ_API_KEY`, `GEMINI_API_KEY`, `DATABASE_PATH`, `AQI_BREAKPOINTS`).
- **Files:** `config/settings.py`, `config/constants.py`.

### 2. Integrations (`integrations/`)
- **What it is:** Connectors that talk to external websites/APIs over HTTPS.
- **Why it exists:** Each external provider has different URLs, authentication headers, pagination rules, and rate limits.
- **Input:** API keys, city/state filters, date ranges.
- **Output:** Raw JSON dictionaries or lists of records, plus health-check status objects.
- **Files:** `cpcb_client.py`, `aqmsat_client.py`, `aqmsat_ingestor.py`, `openaq_client.py`, `openaq_ingestor.py`, `historical_ingestor.py`, `gemini_client.py`, `api_health.py`.

### 3. Data Processing (`data/`)
- **What it is:** The cleaning, normalization, validation, and query layer.
- **Why it exists:** Raw API data has inconsistent pollutant names (`PM2.5` vs `pm25`), mixed units (`mg/m³` vs `µg/m³`), and occasional impossible values (like `-999`).
- **Input:** Raw records from `integrations/`.
- **Output:** Cleaned, normalized records written to SQLite, and Pandas DataFrames (tables in memory) for the dashboard.
- **Files:** `ingestion.py`, `validation.py`, `cleaning.py`, `normalization.py`, `quality_engine.py`, `storage.py`, `export.py`.

### 4. Database (`database/`)
- **What it is:** A single-file SQLite database (`data/datasets/bharat_air.db`) managed by Python's `sqlite3` library.
- **Why it exists:** Stores millions of observations locally on disk so the dashboard works offline and does not re-download data every time you click a button.
- **Input:** SQL `INSERT` and `SELECT` queries.
- **Output:** Persistent rows and query results.
- **Files:** `database/schema.sql` (v1), `database/database.py` (v1), `database/schema_v2.sql` (v2), `database/database_v2.py` (v2).

### 5. Analytics & Machine Learning (`analytics/`, `models/`)
- **What it is:** Math and ML modules for AQI calculation, city comparisons, forecasting, and anomaly detection.
- **Why it exists:** Turns raw concentrations into human-friendly AQI categories, short-term forecasts, and outlier alerts.
- **Input:** Historical DataFrames from SQLite.
- **Output:** AQI scores, trained `.joblib` model files in `models/saved_models/`, evaluation metrics in `model_evaluations`, and predictions.
- **Files:** `analytics/aqi_calculator.py`, `models/data_preparation.py`, `models/base_forecaster.py`, `models/training_pipeline.py`, `models/anomaly_detector.py`, `models/model_registry.py`.

### 6. Gemini AI Layer (`ai/`)
- **What it is:** A prompt builder that packages real database summaries and sends them to Google Gemini.
- **Why it exists:** Translates technical numbers into plain-English explanations and health precautions.
- **Input:** User's question + latest database snapshot (`get_latest_per_station()`).
- **Output:** Natural-language answer string.
- **Files:** `ai/pollution_assistant.py`, `ai/prompt_templates.py`, `ai/insights_generator.py`.

### 7. Dashboard (`app.py`, `dashboard/`)
- **What it is:** A 17-page Streamlit web interface.
- **Why it exists:** Gives non-programmers buttons, dropdowns, maps, and Plotly charts to interact with the entire system.
- **Input:** User clicks, dropdown selections, and date filters.
- **Output:** Rendered HTML, interactive Plotly charts, tables, and downloadable CSV/JSON/PDF files.
- **Files:** `app.py` and 17 modules inside `dashboard/`.
