# 10. Overall Project Trust Report

## Executive Verdict

**Bharat Air Intelligence** has a **strong, genuine data foundation** (`13,515,825` v2 observations + `557,110` official CPCB daily AQI rows in SQLite) and **honest ML safeguards** in its Forecasting page (`dashboard/forecasting.py`), **BUT** it currently suffers from **two critical/high-severity consistency bugs** in its v1 legacy pages:
1. `data.gov.in` AQI Sub-Indices (`0–500`) in v1 `observations` are partially mislabeled as `µg/m³` and **double-interpolated** by `analytics/aqi_calculator.py` on the AQI Analysis and Station Analysis pages.
2. Eight older dashboard pages (`City Comparison`, `Station Analysis`, `AQI Analysis`, `AI Assistant`, `Reports`, etc.) still read only the 15.7k-row v1 `observations` table while their dropdowns list 362 v2 cities.

---

## What You Can Trust Today vs. What You Cannot

| Component / Data | Trust Level | Notes |
|---|---|---|
| **Official Daily AQI (`daily_aqi`, 557k rows, 2015–2026)** | **HIGH — TRUSTWORTHY** | Verified 1:1 against AQMSAT CPCB bulletins; 128 NULLs properly flagged. |
| **v2 Hourly PM2.5 & PM10 (`air_quality_observations`, OpenAQ & AQMSAT)** | **HIGH — TRUSTWORTHY** | Verified 100% in `µg/m³`; 548 negative & 32 >2000 values in OpenAQ flagged, not deleted. |
| **Forecasting Page (`dashboard/forecasting.py`, 1h/3h/6h RF)** | **MODERATE-HIGH — HONEST** | Strictly aligned timestamps, excludes 24h models that fail persistence, clearly labeled `µg/m³`. Limited by lack of weather features. |
| **v1 Live Pages (`AQI Analysis`, `City Comparison`, `Station Analysis`, `Pollutant Analysis`)** | **LOW — DO NOT TRUST NUMBERS AS CONCENTRATIONS** | Reads v1 `observations` where `data.gov.in` AQI Sub-Indices are mixed with `µg/m³` labels and double-interpolated into inflated AQI. |
| **AI Assistant (`dashboard/ai_assistant.py`)** | **LOW-MODERATE** | Grounded only in v1 `observations` (first 10 cities if unfiltered) and disconnected from v2 history and ML forecasts. |
| **Model Evaluation SQLite Table (`model_evaluations`)** | **LOW (for old Phase 7 rows) / HIGH (for `.joblib` artifact table)** | Look only at the top **Validated Model Artifacts vs Persistence Baseline** table on `Model Evaluation`, not the older Phase 7 SQLite rows. |

---

## Next Step
This completes the read-only technical audit. **No code, database records, or models have been modified.** Once you review and approve these findings, we can fix `DEF-01` through `DEF-07` in priority order.
