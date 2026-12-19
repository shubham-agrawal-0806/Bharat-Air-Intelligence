# 5. AQI & Concentration Logic Audit

## Verification of Formulas & Display Logic

### 1. Official Daily AQI (`daily_aqi` table — `557,110` rows)
- **Source:** Ingested from `AQMSAT_INDIA_AQ_PORTAL` (`/api/city/days`), marked `aqi_source = 'cpcb_official'`.
- **Verdict:** **TRUSTWORTHY.** These are externally published CPCB National AQI Bulletin values (`2015-05-01` to `2026-12-16`), with `128` NULL rows properly flagged as `missing_value`.

### 2. Calculated AQI (`analytics/aqi_calculator.py`)
- **Formula (`_sub_index()`, `calculate_aqi()`):** Implements CPCB's official linear interpolation over `AQI_BREAKPOINTS` (`config/constants.py`) and takes `max(sub_indices)` as the composite AQI. The math itself is **correct** (tested in `tests/test_aqi.py`) *if and only if* the inputs are true pollutant concentrations (`µg/m³`, or `mg/m³` for `CO`).
- **CRITICAL DEFECT IN USAGE (`dashboard/aqi_page.py` & `dashboard/station_analysis.py`):**
  - Both pages call `aqi_for_station_latest(df)` on data from `data/storage.py` (`observations` v1 table).
  - As proven in `data/validation.py` line 60 (`# CPCB data.gov.in API returns AQI sub-index values (0-500)`), the v1 `observations` table contains **AQI sub-indices**, NOT concentrations!
  - Feeding an AQI sub-index (e.g. `160` for PM2.5) into `calculate_aqi()` re-interpolates `160` as if it were `160 µg/m³`, outputting a **doubly-transformed, inflated AQI of `331` (Very Poor)**!

### 3. Monthly Averages & Daily Averages (`air_quality_observations`)
- `air_quality_observations` stores hourly readings (`source_type='historical'`), monthly city averages (`source_type='monthly_avg'`, `125,300` rows), and mirrored daily AQI (`pollutant_code='aqi'`, `557,110` rows).
- **DEFECT IN `dashboard/historical_explorer.py`:** Queries `air_quality_observations` filtering only by `pollutant_code` and `source_type` (`All`, `Historical`, `Live`), without excluding `monthly_avg` when `All` is selected. If `aqi` is selected, it plots AQI alongside `µg/m³` expectations if not careful.

### 4. Forecast Concentration (`dashboard/forecasting.py`)
- **Verdict:** **CLEARLY LABELED & SAFE.** Explicitly states: *"Forecast PM2.5 / PM10 in µg/m³, not official CPCB AQI."* Never mixes forecasts with measured values or AQI.
