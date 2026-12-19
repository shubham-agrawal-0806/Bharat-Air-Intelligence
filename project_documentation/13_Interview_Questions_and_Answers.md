# 13 — Interview & Viva Questions and Answers (65 Q&As)

## 1. Basic Project Questions
1. **What is Bharat Air Intelligence?**
   - *Beginner:* A web app that tracks, analyzes, and forecasts air pollution across India.
   - *Technical:* A 17-page Streamlit application (`app.py`) backed by a 13.5M-row SQLite database, scikit-learn forecasting/anomaly models, and Google Gemini.
2. **What problem does it solve?**
   - *Beginner:* It brings scattered live and historical Indian air-quality data into one place and explains it simply.
   - *Technical:* Bridges the gap between CPCB's live-only `data.gov.in` API and multi-year historical archives (AQMSAT, OpenAQ v3) with quality auditing and ML forecasting.
3. **Who is the target user?**
   - Citizens checking air quality, researchers/analysts exporting historical data, and engineers evaluating ML forecasts.
4. **How do you run the application?**
   - `.\.venv\Scripts\streamlit run app.py` from the project root.
5. **What happens when `app.py` starts?**
   - It configures Streamlit, initializes logging (`setup_logging()`), runs `init_database()` and `init_database_v2()`, seeds reference tables (`seed_reference_data()`), and renders the 17-page sidebar.
6. **Is this a mobile app or web app?**
   - A local web application built with Streamlit, viewed in a web browser (`localhost:8501`).

## 2. Air Quality & AQI Questions
7. **What is PM2.5?**
   - Fine airborne particles smaller than 2.5 micrometers that can enter deep into lungs and blood.
8. **What is PM10?**
   - Coarse airborne particles smaller than 10 micrometers (dust, pollen, smoke).
9. **What does µg/m³ mean?**
   - Micrograms per cubic meter—a measure of pollutant mass in a volume of air. (CO uses `mg/m³`.)
10. **What is the difference between PM2.5 concentration and AQI?**
    - Concentration is a physical measurement (e.g., `100 µg/m³`). AQI is a 0–500 health index. `PM2.5 = 100 µg/m³` equals an AQI of ~233 (Poor), not 100!
11. **How does India's CPCB AQI work?**
    - Six categories from Good (0–50) to Severe (401–500), defined in `config/constants.py` (`AQI_CATEGORIES`).
12. **How do multiple pollutants affect AQI?**
    - `analytics/aqi_calculator.py` (`calculate_aqi()`) computes a sub-index for each pollutant and takes the **maximum** sub-index as the overall AQI.
13. **Does your app calculate official AQI?**
    - No. `daily_aqi` displays official CPCB AQI ingested from AQMSAT, while `aqi_page.py` computes a **derived** AQI from the latest live snapshot and labels it clearly as derived.

## 3. Data-Source Questions
14. **Where does your data come from?**
    - Three active sources: CPCB live via `data.gov.in`, AQMSAT (`airquality.aqmsat.com`), and OpenAQ v3 (`api.openaq.org/v3`).
15. **Is your data officially verified?**
    - CPCB and AQMSAT daily AQI originate from India's Central Pollution Control Board, but OpenAQ and raw hourly feeds can contain unverified sensor glitches, which our quality engine flags.
16. **Do you have data for every city in India?**
    - No. `cities` has 362 entries (342 cities from AQMSAT), mostly larger urban centers with CAAQMS stations.
17. **Does every station have historical data from 2015?**
    - No! Only 22 cities have daily AQI in 2015, growing to 323 in 2026. Hourly AQMSAT data is mostly 2020–2026.
18. **Why do OpenAQ and AQMSAT have different coverage?**
    - AQMSAT stores mostly city-level averages (`341` city_average rows) from CPCB bulletins; OpenAQ v3 stores physical station sensors (`631` physical stations with coordinates), of which 38 of 7,913 sensors have been ingested so far.
19. **Why not use OpenAQ v2?**
    - OpenAQ v2 was retired (`HTTP 410`), so `openaq_client.py` strictly uses v3 with `X-API-Key`.

## 4. API & Backend Questions
20. **How does the app talk to external APIs?**
    - Using Python `requests.Session` in `integrations/cpcb_client.py`, `aqmsat_client.py`, and `openaq_client.py`.
21. **What happens when an API stops working?**
    - Clients retry with exponential backoff (`API_RETRY_BACKOFF * 2^attempt`), raise typed errors (`APIUnavailableError`, `APITimeoutError`), and the dashboard continues working using local SQLite data.
22. **How do you handle API rate limits?**
    - `OpenAQClient._respect_rate_limit()` reads `X-Ratelimit-Remaining` and pauses before hitting 0, plus sleeps on HTTP `429`.
23. **How do you handle pagination?**
    - `CPCBClient.fetch_all_records()` loops with `offset` and `limit` (`CPCB_PAGE_LIMIT=500`, up to `CPCB_MAX_PAGES=10`).
24. **How does `System Health` check APIs without leaking keys?**
    - `integrations/api_health.py` calls `health_check()` and returns `masked_key()` (first 4 chars + `****`).

## 5. Database Questions
25. **Why did you choose SQLite?**
    - Zero-configuration, single-file storage (`bharat_air.db`), fast indexed reads, and easy local deployment.
26. **How many records are in the database?**
    - Verified: **13,515,825** in `air_quality_observations`, **557,110** in `daily_aqi`, and **15,794** in v1 `observations`.
27. **Why are there both v1 (`observations`) and v2 (`air_quality_observations`) tables?**
    - The project started as a live CPCB app (v1) and was expanded to a multi-source national historical platform (v2) while keeping backward compatibility.
28. **How do you prevent duplicate records?**
    - `UNIQUE (station_master_id, pollutant_code, obs_timestamp, data_source_id)` in `schema_v2.sql` + `INSERT OR IGNORE`.
29. **What are primary keys and foreign keys?**
    - Primary key (`id`) uniquely identifies a row; foreign key (`station_master_id`) links an observation to its station in `station_master`.
30. **Why use indexes?**
    - Indexes like `idx_aqo_station` and `idx_aqo_obs_ts` let SQLite find station/date slices without scanning all 13.5M rows.
31. **What is WAL mode?**
    - Write-Ahead Logging (`PRAGMA journal_mode = WAL`) lets Streamlit read the database while an ingestion script writes to it.

## 6. Data Engineering Questions
32. **How do you handle missing data?**
    - Missing hours are **never** filled with fake averages. Null readings are kept or flagged `missing_value`.
33. **How do you handle negative or extreme readings?**
    - `data/quality_engine.py` checks `PHYSICAL_BOUNDS` and flags them (`suspect_negative`, `suspected_outlier`) while retaining original values.
34. **How do you handle units across sources?**
    - `data/normalization.py` converts units to standard `µg/m³` (or `mg/m³` for CO) and stores `value_original` + `unit_original` for provenance.
35. **How do you handle timezones?**
    - `obs_timestamp` stores local IST (`Asia/Kolkata`) and `obs_timestamp_utc` stores UTC (though ~10.8M AQMSAT rows have `obs_timestamp_utc=NULL`).
36. **What happens if OpenAQ ingestion crashes halfway?**
    - `openaq_ingestion_checkpoints` tracks completed date chunks so the script resumes from the next pending chunk.
37. **Why does `daily_aqi` appear in both `daily_aqi` and `air_quality_observations`?**
    - `daily_aqi` is canonical; `air_quality_observations` keeps a `pollutant_code='aqi'` mirror for unified time-series queries.

## 7. Machine Learning Questions
38. **Why is machine learning included?**
    - To forecast short-term PM2.5 and PM10 concentrations (1h, 3h, 6h ahead) from recent hourly patterns.
39. **What is the model actually predicting?**
    - Future pollutant concentration in `µg/m³`, NOT AQI.
40. **What features does the UI model use?**
    - 11 features in `models/data_preparation.py`: `hour`, `day_of_week`, `day_of_month`, `month`, `is_weekend`, `lag_1`, `lag_2`, `lag_3`, `rolling_mean_3`, `rolling_std_3`, `rolling_mean_6`.
41. **What algorithm does the UI model use?**
    - `RandomForestRegressor` inside a `scikit-learn` `Pipeline` with `StandardScaler` (`models/base_forecaster.py`).
42. **What is a chronological train/test split?**
    - Training on earlier dates (first 80%) and testing on later dates (last 20%) so future data never leaks into training.
43. **Why is `lag_1` important?**
    - Air pollution changes gradually hour-to-hour, so the current hour (`lag_1`) is the strongest predictor of the next hour.
44. **How does Anomaly Detection work?**
    - `models/anomaly_detector.py` uses `IsolationForest` (`contamination=0.05`) to flag unusual pollutant readings.

## 8. Forecasting & Accuracy Questions
45. **How do you know your forecast is correct?**
    - We evaluate on a held-out chronological test set using MAE, RMSE, R², and compare against a **Persistence Baseline** (`y_hat(t+h) = y(t)`).
46. **What are MAE, RMSE, and R²?**
    - MAE = average error (`µg/m³`); RMSE = error penalizing big misses; R² = variance explained (up to 1.0).
47. **Why can a high R² (like 0.90) be misleading?**
    - Because PM2.5 is strongly autocorrelated over 1 hour, even a trivial persistence guess gets `R² ≈ 0.75–0.90`.
48. **Does your model beat the persistence baseline?**
    - In `dashboard/forecasting.py`, 1h/3h/6h `pm25_rf` and `pm10_rf` beat persistence on the Oct–Dec 2026 test set; 24h models failed and are excluded. In the larger 473k-row audit (`phase10_model_comparison.json`), 6h models beat persistence (including on unseen stations), while 1h global models did not.
49. **What happens when the model gives a wrong prediction?**
    - There is no automated alert; users see the out-of-sample MAE/RMSE on the Evaluation page so they know the expected error margin (e.g., ±7.2 µg/m³ for 1h PM2.5).
50. **Why shouldn't someone blindly trust 24-hour forecasts?**
    - Without weather data (wind, rain, temperature), 24h concentration forecasts are unreliable (`pm25_rf_24h` performed worse than persistence).
51. **How do you distinguish measured and predicted values?**
    - Measured values come from SQLite (`value_avg`); predicted values are labeled `Forecast (µg/m³)` in `dashboard/forecasting.py` and plotted as separate traces.

## 9. Dashboard & AI Questions
52. **Why are there 17 pages in the sidebar?**
    - It combines v1 live monitoring pages (`Overview`, `Live Air Quality`, `City Comparison`, etc.) with v2 national/historical/ML pages (`National Overview`, `Historical Data`, `Data Coverage`, `Model Evaluation`).
53. **Why don't City Comparison and AI Assistant show 2015–2026 data?**
    - Because they call `data/storage.py` (`get_observations_df()`), which queries the v1 `observations` table instead of v2 `air_quality_observations`.
54. **Can Gemini access live data?**
    - Yes, `ai/pollution_assistant.py` injects `get_latest_per_station()` (from v1 `observations`) into the prompt context.
55. **Can Gemini invent readings?**
    - `SYSTEM_INSTRUCTION` instructs it not to, and `temperature=0.3` keeps it factual, though like any LLM it should be verified against the charts.

## 10. Security & Deployment Questions
56. **Where are API keys stored?**
    - In `.env`, loaded by `config/settings.py`, and ignored by `.gitignore`.
57. **Are there any security risks?**
    - Streamlit has no login screen, so deploying it on a public IP would let anyone trigger data imports or model training. Also `app.py` shows stack traces in an expander on errors.
58. **Can this system scale to all Indian monitoring stations?**
    - Storage-wise, SQLite already holds 13.5M rows, but for multi-user web traffic or 100M+ rows, migrating to PostgreSQL/TimescaleDB and caching dashboard queries would be needed.

## 11. Limitations & Future Scope Questions
59. **What is the biggest weakness of your project?**
    - Two-fold: (1) ML models lack meteorological (weather) features, and (2) v1 dashboard pages (`AI Assistant`, `City Comparison`, `Reports`) still query the small v1 `observations` table instead of the 13.5M v2 table.
60. **What is the most important next fix?**
    - Pointing `data/storage.py` (or adding v2 support) to `air_quality_observations` and adding weather features (wind, temperature, humidity) to the forecasting pipeline.
61. **Why is `forecast_results` empty in the database?**
    - `dashboard/forecasting.py` computes predictions on-the-fly with `predict_next()` and displays them directly without writing them to `forecast_results`.
62. **How do you test the codebase?**
    - Using `pytest` on the test suite in `tests/` (`test_aqi.py`, `test_cpcb.py`, `test_database.py`, `test_data_validation.py`, `test_gemini.py`, `test_historical_pipeline.py`, `test_models.py`, `test_openaq.py`).
63. **What is `station_master` `location_category`?**
    - Separates `physical_station` (actual sensors), `city_average` (AQMSAT city-wide daily/hourly), `monthly_average`, and `sensor_network` (OpenAQ).
64. **Why are ~738 stations missing from the India map?**
    - Because city-average and monthly-average aggregates (and some AQMSAT stations) have no GPS coordinates, and the app refuses to invent fake coordinates.
65. **What happens if `GEMINI_API_KEY` is removed?**
    - Only the AI Assistant page shows a configuration notice; the other 16 pages work normally.
