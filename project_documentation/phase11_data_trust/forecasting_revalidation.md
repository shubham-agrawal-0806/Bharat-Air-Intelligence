# Phase 11 — Task 6: Forecasting Revalidation Report

**Audit Mode:** Read-Only (no production model artifacts modified or replaced)  
**Dataset Used:** Clean `AQMSAT_INDIA_AQ_PORTAL` hourly observations (`2024-06-01` to `2026-12-17`), excluding `+5h30m`-shifted `INDIA_AQ_PORTAL`, `monthly_avg`, `daily_aqi`, and `aqi` rows (`782,016` rows across `16` training-pool cities; `84,985` rows across `4` unseen holdout cities: `Jaipur`, `Lucknow`, `Patna`, `Bhopal`).

---

## 1. Reconciliation of Existing Production Artifacts

Two incompatible sets of model artifacts currently exist in `models/saved_models/`:

| Aspect | `pm25_rf*` / `pm10_rf*` (`models/pm25_forecaster.py`, `data_preparation.py`) | `pm2.5_global_global_*` / `pm10_global_global_*` (`models/training_pipeline.py`) |
|---|---|---|
| **Consumed by UI?** | **Yes** (`dashboard/forecasting.py` reads `pm25_rf*` & `pm10_rf*`, `SUPPORTED_HORIZONS=[1,3,6]`) | **No** (saved in `model_registry`, shown in `model_evaluation.py`, never loaded by `forecasting.py`) |
| **Training Window** | Last `200,000` rows only (`2026-10-06` to `2026-12-17`, ~2 months of winter) | `1,662,723` rows (`2024-06-01` to `2026-12-17`, 2.5 years across all seasons) |
| **Features** | `11` features (`lag_1 = y(t)` at forecast time, strict exact-hour timestamp join) | `31` features (`lag_1h = shift(1) = y(t-1)`, omits current `y(t)`, bridges gaps via row shift) |
| **Source Mixing** | Mixed `AQMSAT_INDIA_AQ_PORTAL` + `INDIA_AQ_PORTAL` (`+5h30m` shifted) + `OPENAQ_API_V3` | Mixed `AQMSAT_INDIA_AQ_PORTAL` + `INDIA_AQ_PORTAL` + `OPENAQ_API_V3` |
| **Persistence Bug** | Used true persistence `y(t)`: `pm25_rf_24h` **lost** (`21.86` vs `19.51`, `beats_persistence=false`) | `baseline_persistence()` returned constant `y_train[-1]` (`MAE=38.13` at `1h`, `79.85` at `6h`) |
| **1h Status** | `pm25_rf` barely beat persistence (`7.22` vs `7.55` MAE) on 2 months of mixed-shift winter data | **Lost** to true persistence (`9.14` vs `6.52` MAE) because current `y(t)` was omitted from `FEATURE_COLUMNS_V2` |

**Decision:** Keep `1h` ML forecasting **disabled** as a claimed ML advantage until a clean timestamp-aligned feature set including `y(t)` is trained on unshifted data and revalidated without leakage.

---

## 2. Multi-Season Chronological Holdout & Unseen-Station Revalidation (`6h` and `24h`)

Using identical test samples per holdout period (`Summer_2026`: `2026-04-01..2026-05-31`, `Monsoon_2026`: `2026-07-01..2026-08-31`, `Winter_2026`: `2026-10-15..2026-12-17`; training strictly on `< holdout_start`), **True Persistence** ($\hat{y}(t+h)=y(t)$), **Random Forest**, and **HistGradientBoosting** were evaluated on both **seen-city chronological test sets** (`16` cities) and **4 completely unseen cities** (`Jaipur`, `Lucknow`, `Patna`, `Bhopal`).

### A. PM2.5 (`µg/m³`) — Seen Chronological Holdouts & Unseen Stations

| Horizon | Holdout Period | `n_train` / `n_test` / `n_unseen` | True Persist MAE / R² (Test) | RF MAE / RMSE / R² (Test) | HGB MAE / RMSE / R² (Test) | Unseen Persist MAE | Unseen HGB MAE / R² | Beats Persist? |
|---|---|---|---|---|---|---|---|---|
| **6h** | `Summer_2026` | `292,550 / 25,258 / 2,797` | `14.320 / -0.0455` | `11.053 / 18.872 / 0.4119` | **`10.920 / 18.445 / 0.4381`** | `15.531` | **`11.303 / 0.2946`** | **Yes (Seen & Unseen)** |
| **6h** | `Monsoon_2026` | `330,945 / 25,078 / 2,710` | `8.850 / 0.1545` | `7.573 / 12.376 / 0.4603` | **`7.426 / 12.006 / 0.4921`** | `5.200` | **`4.816 / 0.1990`** | **Yes (Seen & Unseen)** |
| **6h** | `Winter_2026` | `374,472 / 26,655 / 2,955` | `22.190 / 0.0839` | `15.659 / 28.842 / 0.5589` | **`15.649 / 28.382 / 0.5728`** | `34.800` | **`20.253 / 0.2690`** | **Yes (Seen & Unseen)** |
| **24h** | `Summer_2026` | `292,532 / 25,258 / 2,797` | `12.728 / 0.1054` | `11.821 / 19.406 / 0.3784` | **`11.384 / 18.944 / 0.4076`** | `12.465` | **`11.170 / 0.2692`** | **Yes (Seen & Unseen)** |
| **24h** | `Monsoon_2026` | `330,927 / 25,078 / 2,710` | `9.134 / 0.1813` | `8.311 / 12.979 / 0.4075` | **`8.034 / 12.531 / 0.4477`** | `5.504` | **`5.207 / 0.0694`** | **Yes (Seen & Unseen)** |
| **24h** | `Winter_2026` | `374,454 / 26,514 / 2,941` | `18.998 / 0.3544` | **`18.134`** `/ 31.014 / 0.4904` | `18.227 / 30.699 / 0.5007` | `25.399` | **`21.678 / 0.2393`** | **Yes (Seen & Unseen)** |

### B. PM10 (`µg/m³`) — Seen Chronological Holdouts & Unseen Stations

| Horizon | Holdout Period | `n_train` / `n_test` / `n_unseen` | True Persist MAE / R² (Test) | RF MAE / RMSE / R² (Test) | HGB MAE / RMSE / R² (Test) | Unseen Persist MAE | Unseen RF / HGB MAE | Beats Persist? |
|---|---|---|---|---|---|---|---|---|
| **6h** | `Summer_2026` | `277,894 / 23,860 / 2,805` | `39.030 / 0.1831` | `29.302 / 53.046 / 0.5422` | **`28.569 / 51.750 / 0.5643`** | `35.856` | `26.436` / **`25.298`** | **Yes (Seen & Unseen)** |
| **6h** | `Monsoon_2026` | `314,229 / 23,675 / 2,707` | `23.111 / 0.2152` | `19.697 / 35.647 / 0.4453` | **`19.144 / 34.458 / 0.4817`** | `17.504` | `16.912` / **`16.504`** | **Yes (Seen & Unseen)** |
| **6h** | `Winter_2026` | `355,327 / 24,985 / 2,995` | `50.239 / 0.1752` | `33.413 / 53.657 / 0.6516` | **`32.278 / 51.788 / 0.6755`** | `70.784` | `38.951` / **`37.162`** | **Yes (Seen & Unseen)** |
| **24h** | `Summer_2026` | `277,876 / 23,860 / 2,805` | `36.152 / 0.2347` | `32.238 / 56.642 / 0.4785` | **`31.522 / 56.121 / 0.4881`** | `32.508` | `28.542` / **`27.897`** | **Yes (Seen & Unseen)** |
| **24h** | `Monsoon_2026` | `314,211 / 23,675 / 2,707` | `23.284 / 0.2264` | `22.089 / 37.846 / 0.3928` | **`21.499 / 37.533 / 0.4028`** | `20.899` | **`20.013`** / `21.256` | **Seen: Yes; Unseen: RF Yes, HGB Marginally Below** |
| **24h** | `Winter_2026` | `355,309 / 24,851 / 2,981` | `39.428 / 0.4841` | `37.647 / 59.004 / 0.5791` | **`37.502 / 58.076 / 0.5922`** | `44.086` | **`38.667`** / `40.376` | **Yes (Seen & Unseen)** |

---

## 3. Uncertainty, Limitations & Horizon Policy

1. **Why 6h outperforms persistence strongly (`24–42%` MAE reduction in Winter)** while **24h shows modest gains (`5–11%` MAE reduction)**: At 6 hours, diurnal boundary-layer cycles (`hour_sin`, `hour_cos`) + recent 24h trajectory strongly predict morning/evening dispersion; at 24 hours, synoptic weather changes (wind, rain, western disturbances) dominate and no meteorological inputs are currently included.
2. **Row-shift gap sensitivity in `training_pipeline.py`**: `engineer_features()` uses `grp.shift(k)` rather than timestamp-indexed lookup (`t - k hours`). If a station has a multi-day gap, `shift(1)` bridges the gap during training/evaluation. Rebuilding production models should align features strictly by exact hourly timestamp (as `data_preparation.py` already does).
3. **Unseen-station Monsoon PM10 24h caveat**: `HistGradientBoosting` slightly trailed persistence (`21.26` vs `20.90` MAE) on unseen monsoon PM10, whereas `RandomForest` (`20.01`) beat it—demonstrating that unseen-station generalization weakens when weather/dust events are absent from features.
4. **Recommended exposed horizons**: Expose **6-hour** (primary, validated across all seasons and unseen stations) and **24-hour** (with explicit uncertainty band `±MAE` and seasonal caveat), and keep **1-hour ML** disabled until retrained with `y(t)` and exact timestamp alignment.
