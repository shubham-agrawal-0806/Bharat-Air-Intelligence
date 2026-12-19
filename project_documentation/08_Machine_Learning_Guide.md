# 08 — Machine Learning Guide & Critical Model Audit

## Machine Learning From Zero

- **What is Machine Learning (ML)?** Teaching a computer to spot patterns in past numbers so it can guess future numbers, without writing manual `if/else` rules for every city.
- **Measurement vs. Prediction:** A **measurement** comes from a physical sensor (`PM2.5 = 100 µg/m³` at 2:00 PM). A **prediction** is an educated guess by an ML model (`PM2.5 ≈ 96 µg/m³` at 3:00 PM).
- **Forecast Horizons:**
  - **1-hour forecast:** Predicts concentration 1 hour from now (`t + 1h`).
  - **3-hour / 6-hour / 24-hour forecast:** Predicts `t + 3h`, `t + 6h`, or `t + 24h`.

---

## How Your Forecasting Model Works (`models/data_preparation.py` + `models/base_forecaster.py`)

Suppose `PM2.5 = 100 µg/m³` right now (`t`). To predict `t + 1h`, `prepare_features()` builds **11 features** using **strict exact-timestamp lookup** (if any required hour is missing, that row is excluded—missing hours are never fabricated):

- **Calendar features:** `hour`, `day_of_week`, `day_of_month`, `month`, `is_weekend`
- **Lag features (recent past):** `lag_1` (value at `t`, e.g. `100`), `lag_2` (`t - 1h`), `lag_3` (`t - 2h`)
- **Rolling stats (recent trend & volatility):** `rolling_mean_3`, `rolling_std_3` (over `t, t-1h, t-2h`), `rolling_mean_6` (over last 6 continuous hours)

It splits data **chronologically** (e.g., first 80% of time for training, last 20% for testing—never random shuffling, which would leak future information) and trains a **Random Forest Regressor** (an ensemble of decision trees).

### Evaluation Metrics Explained Simply
- **MAE (Mean Absolute Error):** Average error in `µg/m³`. If MAE is `7.2`, predictions are off by ~7.2 µg/m³ on average.
- **RMSE (Root Mean Squared Error):** Like MAE, but penalizes large mistakes much more heavily.
- **R² (Coefficient of Determination):** Score up to `1.0` showing how much variation the model explains. **Warning:** For 1-hour air quality, `PM2.5` barely changes in 1 hour, so even a dumb guess ("next hour = this hour", called **Persistence**) gets `R² ≈ 0.75–0.90`!
- **Persistence Baseline (`y_hat(t+h) = y(t)`):** Always predicts that future pollution equals the current reading. An ML model is only useful if it **beats persistence**.

---

## CRITICAL MODEL AUDIT (Verified Against Saved Artifacts & `reports/phase10_model_comparison.json`)

Your workspace actually contains **two different sets of models**:

### 1. Production UI Models (`models/saved_models/pm25_rf*.joblib` & `pm10_rf*.joblib`)
Used by `dashboard/forecasting.py` (`base_forecaster.py`, trained on ~141k–148k Oct–Dec 2026 rows across 127–161 stations):

| Model | Horizon | MAE (µg/m³) | Persistence MAE | R² | Beats Persistence? | Shown in UI? |
|---|---|---:|---:|---:|---|---|
| `pm25_rf` | 1h | **7.22** | 7.55 | 0.756 | **Yes** (+4.4%) | **Yes** |
| `pm25_rf_3h` | 3h | **15.30** | 16.42 | 0.523 | **Yes** | **Yes** |
| `pm25_rf_6h` | 6h | **20.14** | 22.41 | 0.267 | **Yes** | **Yes** |
| `pm25_rf_24h` | 24h | 21.86 | **19.51** | 0.159 | **NO** | **Excluded** |
| `pm10_rf` | 1h | **16.03** | 17.39 | 0.815 | **Yes** | **Yes** |
| `pm10_rf_3h` | 3h | **29.38** | 34.90 | 0.554 | **Yes** | **Yes** |
| `pm10_rf_6h` | 6h | **37.34** | 46.75 | 0.368 | **Yes** | **Yes** |
| `pm10_rf_24h` | 24h | 37.75 | **36.64** | 0.315 | **NO** | **Excluded** |

### 2. Phase 7 Batch Models (`models/training_pipeline.py` & `reports/phase10_model_comparison.json`)
- **Why older Gradient Boosting / Station RF results looked "amazing" (`imp_pct = 77%–85%`, `R² = 0.93`):**
  1. `models/training_pipeline.py` had a **persistence baseline bug**: `baseline_persistence(y_train, test_len)` returned a constant `y_train[-1]` for the entire test set instead of `y(t)`, inflating persistence MAE to `38.1–79.9`!
  2. When re-evaluated fairly against **true persistence** `y(t)` in `reports/phase10_model_comparison.json` (473k train / 101k test / 186k unseen stations):
     - **1h Global RF & HistGradientBoosting FAILED to beat true persistence** (PM2.5 1h: True Persistence MAE `6.52` vs RF `9.29` vs HGB `9.14`; PM10 1h: Persistence `13.38` vs RF `18.88` vs HGB `18.40`).
     - **6h Global models DID beat true persistence** on both test and **unseen stations** (PM2.5 6h unseen stations: Persistence `18.24` vs HGB `14.31`).
     - **24h Global models** beat persistence in the multi-year 473k-row experiment, but **failed** in the 2-month `pm25_rf_24h` UI model.
  3. Also note: `training_pipeline.py` uses `grp.shift(lag)` (row-index shift), which can jump across missing-hour gaps, whereas `data_preparation.py` uses exact timestamp lookup.

### Verdict: Is It Ready for Real-World Deployment?
**Not as a standalone public warning system.** Only 1h/3h/6h `pm25_rf` and `pm10_rf` are exposed in `dashboard/forecasting.py`, and they lack weather features (wind speed, humidity, temperature, boundary layer height) which drive sudden pollution spikes.
