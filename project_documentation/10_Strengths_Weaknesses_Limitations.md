# 10 — Strengths, Weaknesses & Limitations

An honest, evidence-based engineering assessment of Bharat Air Intelligence.

---

## A. Actual Strengths (Verified in Code & DB)
1. **Substantial Verified Historical Database:** `data/datasets/bharat_air.db` holds **13,515,825** observations across 38 states/UTs and 362 cities (`2015–2026`), plus **557,110** official CPCB `daily_aqi` rows.
2. **Non-Destructive Quality Auditing:** `data/quality_engine.py` flags negative values (`548` in OpenAQ) and extreme spikes (`>2000 µg/m³`, `32` rows) with `quality_flag` rather than silently deleting them.
3. **Strict Temporal ML Hygiene in UI Pipeline:** `models/data_preparation.py` uses exact timestamp lookup, refuses to fabricate missing hours, splits chronologically, and `dashboard/forecasting.py` hides 24h models that fail to beat persistence.
4. **Resumable, Idempotent Ingestion:** Unique constraints in `schema_v2.sql` + `openaq_ingestion_checkpoints` prevent duplicate rows and allow interrupted downloads to resume.
5. **Safe Credential Handling:** `config/settings.py` reads keys from `.env` (which is in `.gitignore`), and `masked_key()` prevents keys from appearing in UI or logs.

---

## B. Technical Weaknesses

| Severity | Area | Issue Found in Codebase | Why It Matters |
|---|---|---|---|
| **High** | **Architecture** | **Split v1 vs. v2 Data Layer:** `data/storage.py` queries v1 `observations` (15,794 rows), so 9 dashboard pages (`AI Assistant`, `City Comparison`, `AQI Analysis`, `Anomaly Detection`, `Reports`) cannot see the 13.5M v2 historical rows. | Users think they are analyzing national history on those pages, but only see 1 day of live CPCB data. |
| **High** | **ML Pipeline** | **Two Divergent ML Pipelines:** `models/training_pipeline.py` had a persistence-baseline bug (constant `y_train[-1]`) and uses row-index `shift()` instead of exact timestamp lookup, while `models/base_forecaster.py` uses exact lookup. | `model_evaluations` in SQLite contains inflated Phase 7 metrics alongside corrected ones. |
| **Medium** | **Performance** | **Full-Table Queries in UI:** `dashboard/data_coverage.py` and `data_quality_monitor.py` run uncached `GROUP BY` scans over 13.5M rows on page load. | Slow page loads (10–30+ seconds) in Streamlit. |
| **Medium** | **Database** | **Duplicate Representation of Daily AQI:** `daily_aqi` (557,110 rows) is mirrored 1:1 inside `air_quality_observations` (`pollutant_code='aqi'`). | Any SQL query forgetting `WHERE pollutant_code != 'aqi'` will double-count or mix AQI with concentrations. |
| **Medium** | **Ingestion** | **No Automated Scheduler:** `COLLECTION_INTERVAL_MINUTES` exists in `config/settings.py`, but no background scheduler runs automatically. | Live data becomes stale unless a user manually clicks **Collect Fresh Data** or runs `scripts/collect_data.py`. |
| **Low** | **Database** | **Unused Legacy Tables:** `app_events`, `data_quality_log`, `forecast_results` have 0 rows. | Clutters schema understanding. |

---

## C. Data Limitations
- **Missing Coordinates (`High`):** Only **714 of 1,452** `station_master` entries have latitude/longitude. AQMSAT city/monthly averages (`680` entries) and `58` of `74` AQMSAT physical stations lack coordinates, so they cannot be plotted on the India map.
- **Uneven Geographic & Temporal Coverage (`High`):** Not all cities have data since 2015 (22 cities in 2015 vs. 323 in 2026). OpenAQ v3 has **7,913** discovered sensors, but only **38** are ingested (`7,874` pending).
- **AQMSAT UTC Timestamp Gap (`Medium`):** In `reports/phase10_tasks1_2_3_5.json`, `10,826,906` AQMSAT rows have `obs_timestamp` (IST) populated but `obs_timestamp_utc` is `NULL`.
- **Sensor Glitches (`Medium`):** `OPENAQ_API_V3` contains 548 negative values and 32 readings `>2000 µg/m³` (flagged, not removed).

---

## D. Machine Learning Limitations
- **No Weather Features (`High`):** Models only use past pollutant lags and calendar time—no wind speed, temperature, humidity, or rainfall—so they cannot anticipate sudden weather-driven spikes or dust storms.
- **1-Hour Global Accuracy vs. Persistence (`High`):** In `reports/phase10_model_comparison.json`, 1-hour global RF and HistGradientBoosting **failed** to beat true persistence `y(t)` on the 473k-row dataset (only beating it slightly in the 2-month `pm25_rf` UI slice).
- **Training Data Cap in UI (`Medium`):** `dashboard/forecasting.py` passes `limit=200000` to `get_historical_observations_df()`, so UI-trained models only see the most recent ~2 months rather than all 13.5M rows.
- **Anomaly Detection Fixed Rate (`Low`):** `IsolationForest` uses `contamination=0.05`, forcing ~5% of points to be flagged as anomalies regardless of actual air quality.

---

## E. User-Facing Limitations
- Users may confuse **Forecast PM2.5 (µg/m³)** with **AQI (0–500)**.
- Users on **AI Assistant** or **City Comparison** may assume Gemini/charts cover 2015–2026 history, when those pages actually query only v1 live `observations`.
- Users may assume **AQI Analysis** shows official CPCB 24-hour AQI, whereas it is a derived calculation from the latest snapshot.

---

## F. Security Limitations
- **API Keys & `.env` (`Low` — Good):** `.env` is excluded in `.gitignore`, keys are loaded via `python-dotenv`, and `masked_key()` hides secrets in UI/logs.
- **Public/Localhost Binding (`Medium`):** Streamlit has no built-in login/authentication; if exposed on a public network, anyone could trigger `Data Import` jobs or `Model Training` CPU spikes.
- **Exception Tracebacks in UI (`Low`):** `app.py` (line 158) has an expandable `🔍 Technical Details` box showing `traceback.format_exc()` to users on unhandled errors.
