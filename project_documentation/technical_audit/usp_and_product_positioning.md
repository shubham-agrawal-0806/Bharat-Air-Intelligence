# 8. USP & Product Positioning Audit

## Honest Evaluation of Proposed Differentiators

| Proposed USP | Status | Evidence in Code & Database |
|---|---|---|
| **Multi-source data integration** | **Proven** | Combines CPCB live (`data.gov.in`), AQMSAT (`10.88M` + `1.71M` rows), and OpenAQ v3 (`904k` rows) in `bharat_air.db`. |
| **Historical coverage (2015–2026)** | **Partially Proven** | `daily_aqi` spans `2015-05-01` to `2026-12-16` (`557k` rows across 22→323 cities), but hourly data is mostly `2020–2026` and OpenAQ is only `38/7,913` sensors. |
| **Station-level analysis** | **Partially Proven** | OpenAQ (`631` stations) and AQMSAT (`74` stations) exist, but `station_analysis.py` queries only v1 `observations` (1 day of data), and `680` AQMSAT entries are city/monthly averages. |
| **Transparent provenance & data-quality indicators** | **Proven** | `quality_flag` (`suspect_negative`, `suspected_outlier`, `missing_value`), `value_original`/`unit_original` (OpenAQ), non-invented coordinates, and `Data Coverage` / `Data Quality` pages. |
| **Location comparisons** | **Not Yet Validated / Broken Across v1-v2** | `city_analysis.py` only reads v1 `observations` (with mislabeled AQI sub-indices), even though `get_cities()` lists 362 v2 cities. |
| **Validated short-term forecasting** | **Partially Proven** | `dashboard/forecasting.py` enforces strict exact-hour lags, excludes 24h models that fail persistence, and validates 1h/3h/6h RF models—but lacks weather features and `phase10_model_comparison.json` showed 1h global models failing true persistence on the 473k-row dataset. |
| **AI-based explanations (Gemini)** | **Partially Proven / Needs Wiring** | Works structurally (`gemini_client.py`), but reads only v1 `observations` (first 10 cities if unfiltered) and does not receive ML forecasts from the UI. |

---

## Recommended Clear & Honest Product Positioning Statement

> **"Bharat Air Intelligence is a transparent Indian air-quality data & short-term forecasting workbench that unifies 11+ years of official CPCB daily AQI bulletins (2015–2026) with multi-source hourly station data, non-destructive quality auditing, and baseline-verified 1–6 hour PM2.5/PM10 forecasts."**
