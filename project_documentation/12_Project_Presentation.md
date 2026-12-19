# 12 — Project Presentation Guide

## 1. 30-Second Introduction
> "Bharat Air Intelligence is a Python and Streamlit air-quality platform for India. It combines live CPCB government readings with over 13.5 million historical records from 2015 to 2026 in a local SQLite database. Beyond visualizing pollution and calculating CPCB-standard AQI, it audits data quality, runs short-term Random Forest forecasts for PM2.5 and PM10, and includes a Google Gemini assistant that explains readings in plain English."

## 2. 1-Minute Explanation
> "Air-quality data in India is fragmented—the live government API has no history, while historical portals mix daily AQI, monthly averages, and raw hourly readings with sensor glitches. Bharat Air Intelligence solves this by ingesting three sources—CPCB live (`data.gov.in`), AQMSAT (342 Indian cities, 2015–2026), and OpenAQ v3—into a unified SQLite database. It flags bad readings without deleting them, calculates CPCB sub-index AQI transparently, evaluates 1-hour, 3-hour, and 6-hour ML forecasts strictly against a persistence baseline, and provides a 17-page Streamlit dashboard with a Gemini AI explainer."

## 3. 3-Minute Detailed Presentation
Cover these 5 points in order:
1. **The Problem:** Fragmented live vs. historical Indian air-quality data and unverified sensor noise.
2. **Data & Database:** 13,515,825 observations + 557,110 daily AQI rows in SQLite (`bharat_air.db`), with `UNIQUE` constraints and quality flags.
3. **Dashboard (17 Pages):** National Overview map, Historical Explorer, Data Coverage & Quality Monitor, AQI Analysis, Forecasting, Model Evaluation, and AI Assistant.
4. **Honest ML Forecasting:** Exact-timestamp lag features, chronological split, and strict persistence-baseline gating (24h models that failed to beat persistence are excluded from the UI).
5. **AI & Transparency:** Gemini explains live data without inventing numbers; limitations (missing weather data, partial station coordinates) are openly documented.

## 4. 5-Minute Technical Explanation
Walk through the architecture (`integrations/` → `data/` → `database/` → `models/` & `ai/` → `dashboard/`):
- Explain the v1 (`observations`, 15.7k live rows) vs. v2 (`air_quality_observations`, 13.5M rows) split.
- Explain `openaq_ingestion_checkpoints` for resumable rate-limited ingestion.
- Explain the Critical Model Audit: why `training_pipeline.py` had a persistence bug (`y_train[-1]`), and how `base_forecaster.py` + `data_preparation.py` enforce exact-hour lookups and true persistence `y(t)`.

## 5. Tailored Explanations by Audience

- **For a Non-Technical Person:** "It's like a weather app for air pollution across India, except it also keeps 11 years of history, double-checks if sensors are glitching, predicts pollution a few hours ahead, and has an AI helper that explains what the numbers mean for your health."
- **For a Software Engineer:** "It's a modular Python/Streamlit monolith backed by SQLite in WAL mode, with retry/backoff HTTP clients, idempotent `INSERT OR IGNORE` ingestion, checkpointed OpenAQ v3 syncing, and `joblib`-serialized scikit-learn pipelines."
- **For a Data Scientist:** "It's a 13.5M-row air-quality time-series platform with non-destructive IQR/bounds quality flagging, exact-timestamp lag engineering (`lag_1..3`, `rolling_mean_3/6`), chronological train/test splits, and out-of-sample evaluation against true persistence `y(t)`."
- **For a Project Evaluator / Judge:** "What sets this project apart is engineering honesty: instead of hiding behind inflated R² scores, we audited our own persistence baseline, excluded 24h models that didn't beat persistence, separated measured concentrations from derived AQI, and documented every data gap."

---

## Key Talking Points
- **Why multiple data sources?** CPCB `data.gov.in` only gives live snapshots; AQMSAT provides 2015–2026 city/hourly history; OpenAQ v3 provides GPS-located physical sensor data.
- **What makes it different from a normal AQI app?** Data quality auditing, source provenance tracking, baseline-gated ML forecasting, and transparent separation of measured vs. calculated vs. predicted values.
- **Current real-world limitations:** No meteorological (weather) inputs in ML models, no automated background scheduler, and v1/v2 table split across older vs. newer dashboard pages.
