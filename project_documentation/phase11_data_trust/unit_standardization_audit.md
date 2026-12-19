# Phase 11 — Task 1: Pollutant Unit Standardization Audit

**Audit Mode:** Read-Only (no database, code, or model modifications performed)  
**Database Audited:** `data/datasets/bharat_air.db` (`v1 observations`: `3,939` rows; `v2 air_quality_observations`: `13,987,347` rows)

---

## 1. End-to-End Unit Traceability Matrix

| Pollutant | Source Integration | Original Unit (Source) | Stored Unit (DB) | Conversion Formula & Location | Conversion Count | Displayed Unit (UI / ML / Gemini) |
|---|---|---|---|---|---|---|
| **PM2.5** | `CPCB_LIVE` (`v1 observations`) | None returned by API (`CPCB_EXPECTED_FIELDS` has no unit); values are AQI sub-indices `0–500` | Mixed: `2,246` rows `'µg/m³'`, `5` rows `'AQI Sub-Index'` (`70.0`–`368.0`) | `data/validation.py:61-64` defaults missing unit to `'AQI Sub-Index'`; earlier runs stored `'µg/m³'` | 0 (no conversion; mislabeled) | UI (`live_air_quality.py`) shows `pollutant_unit`; `overview.py` hardcodes `'PM2.5 (µg/m³)'`; `aqi_page.py` feeds values into `AQI_BREAKPOINTS` (`µg/m³`) |
| **PM2.5** | `AQMSAT_INDIA_AQ_PORTAL` / `INDIA_AQ_PORTAL` (`v2`) | `µg/m³` (`aqmsat_client.py:283` default `'µg/m³'`) | `'µg/m³'` (`unit_original = NULL`, `value_original = NULL`) | None (`aqmsat_ingestor.py` does not call `normalize_value()`) | 0 | `historical_explorer.py` uses DB `unit`; ML (`training_pipeline.py`, `pm25_forecaster.py`) assumes `µg/m³`; Gemini `context_from_ml` defaults `'µg/m³'` |
| **PM2.5** | `OPENAQ_API_V3` (`v2`) | `µg/m³` (`778/778` sensors) | `'µg/m³'` (`unit_original = 'µg/m³'`, `value_original` preserved) | `openaq_ingestor.py:580` calls `normalize_value()` → `no_conversion_needed` | 0 (pass-through verified) | `historical_explorer.py` & ML consume `value_avg` (`µg/m³`) |
| **PM10** | `CPCB_LIVE` (`v1 observations`) | None (CPCB API sub-index) | Mixed: `2,253` `'µg/m³'`, `4` `'AQI Sub-Index'` (`107.0`–`229.0`) | `data/validation.py:61-64` | 0 | Same mixed display & AQI-breakpoint bug as PM2.5 |
| **PM10** | `AQMSAT` / `INDIA_AQ_PORTAL` (`v2`) | `µg/m³` | `'µg/m³'` (`unit_original = NULL`) | None | 0 | `µg/m³` across explorer and ML (`pm10_forecaster.py`, `training_pipeline.py`) |
| **PM10** | `OPENAQ_API_V3` (`v2`) | `µg/m³` (`680/680` sensors) | `'µg/m³'` (`unit_original = 'µg/m³'`) | `normalize_value()` → pass-through | 0 | `µg/m³` |
| **NO2** | `CPCB_LIVE` (`v1`) | None (sub-index) | Mixed: `2,250` `'µg/m³'`, `6` `'AQI Sub-Index'` | `data/validation.py:61-64` | 0 | `aqi_calculator.py` treats sub-index as `µg/m³`; `pollutant_analysis.py` displays `KNOWN_POLLUTANTS['no2']['unit']` (`µg/m³`) |
| **NO2** | `AQMSAT` (`v2` monthly) | `µg/m³` | `'µg/m³'` (`unit_original = NULL`) | None | 0 | `µg/m³` |
| **NO2** | `OPENAQ_API_V3` (`openaq_sensors`) | `µg/m³` (`696/696` sensors; none ingested yet) | `normalize_value()` supports `ppb → µg/m³ × 1.88` (`25°C, 1 atm`) | `data/normalization.py:178` | 1 (when `ppb`) | `µg/m³` |
| **SO2** | `CPCB_LIVE` (`v1`) | None (sub-index) | Mixed: `2,258` `'µg/m³'`, `1` `'AQI Sub-Index'` | `data/validation.py:61-64` | 0 | Same mixed v1 bug |
| **SO2** | `AQMSAT` (`v2` monthly) | `µg/m³` | `'µg/m³'` (`unit_original = NULL`) | None | 0 | `µg/m³` |
| **SO2** | `OPENAQ_API_V3` (`openaq_sensors`) | `µg/m³` (`671/671` sensors; none ingested yet) | `normalize_value()` supports `ppb → µg/m³ × 2.62` (`25°C, 1 atm`) | `data/normalization.py:178` | 1 (when `ppb`) | `µg/m³` |
| **CO** | `CPCB_LIVE` (`v1`) | None (sub-index) | **`2,259/2,259` rows `'AQI Sub-Index'` (`2.0`–`149.0`)** | `data/validation.py:61-64` | 0 | **CRITICAL:** `aqi_calculator.py` reads `2.0–149.0` as **`mg/m³`** against CPCB breakpoints `0–50 mg/m³`, falsely producing AQI `400–500 (Severe)`! `pollutant_analysis.py` displays `Unit: mg/m³` over `'AQI Sub-Index'` values |
| **CO** | `AQMSAT` (`v2` monthly) | `mg/m³` (`0.0`–`38.4`) | `'mg/m³'` (`unit_original = NULL`) | None | 0 | `mg/m³` |
| **CO** | `OPENAQ_API_V3` (`openaq_sensors`) | **`690` sensors `'µg/m³'`, `1` sensor `'ppb'`** | Standard target in `_STANDARD_UNITS['co']` is `'mg/m³'` | `data/normalization.py:174,178`: `µg/m³ → mg/m³ ÷ 1000`; `ppb → mg/m³ × 1.145 / 1000` (`25°C, 1 atm`) | 1 (on ingestion when `openaq_ingestor` runs CO) | `mg/m³` |
| **O3 (Ozone)** | `CPCB_LIVE` (`v1`) | None (sub-index) | Mixed: `2,255` `'µg/m³'`, `7` `'AQI Sub-Index'` | `data/validation.py:61-64` | 0 | Same mixed v1 bug |
| **O3 (Ozone)** | `AQMSAT` (`v2` monthly) | `µg/m³` | `'µg/m³'` (`unit_original = NULL`) | None | 0 | `µg/m³` |
| **O3 (Ozone)** | `OPENAQ_API_V3` (`openaq_sensors`) | `µg/m³` (`670/670` sensors) | `normalize_value()` supports `ppb → µg/m³ × 1.96` (`25°C, 1 atm`) | `data/normalization.py:178` | 1 (when `ppb`) | `µg/m³` |
| **NH3** | `CPCB_LIVE` (`v1`) | None (sub-index) | Mixed: `2,247` `'µg/m³'`, `3` `'AQI Sub-Index'` | `data/validation.py:61-64` | 0 | `µg/m³` / sub-index mix |
| **NO** | `OPENAQ_API_V3` (`openaq_sensors`) | `µg/m³` (`589` sensors; not yet ingested) | Standard `'µg/m³'` | `data/normalization.py:177-178` (`ppm × 1230`, `ppb × 1.23` at `25°C, 1 atm`) | 1 (when `ppm`/`ppb`) | `µg/m³` |
| **NOx** | `OPENAQ_API_V3` (`openaq_sensors`) | **`ppb` (`589/589` sensors; not yet ingested)** | Standard `'µg/m³'` (`_STANDARD_UNITS['nox']`) | `data/normalization.py:178`: `ppb → µg/m³ × 1.91` (`25°C, 1 atm`, assuming 100% NO₂ molar mass) | 1 (approximate) | **Scientifically ambiguous** unless documented as `µg/m³ as NO₂` |
| **PM1, UM003, Temp, RH, Wind, Pressure** | `OPENAQ_API_V3` (`openaq_sensors`) | `pm1` (`µg/m³`, 70), `um003` (`particles/cm³`, 69), `temperature` (`c`, 634), `relativehumidity` (`%`, 636), `wind_speed` (`m/s`, 567), `wind_direction` (`deg`, 570), `pressure` (`hpa`, 3) | Not in `_STANDARD_UNITS` or `KNOWN_POLLUTANTS` | `normalize_unit()` falls back to `raw_unit` | 0 | Not supported in UI or `aqi_calculator.py` |
| **AQI** | `AQMSAT` (`v2` daily) | Dimensionless CPCB AQI (`3–500`) | `'AQI'` in `air_quality_observations` & `daily_aqi` (`557,110` rows) | None | 0 | Excluded from concentration charts when `pollutant_code != 'aqi'` |

---

## 2. Temperature & Pressure Assumptions for Gaseous Conversions

In `data/normalization.py` (lines 176–195), volumetric-to-mass conversions use ideal-gas molar volume at **$T = 25^\circ\text{C}\;(298.15\;\text{K}),\; P = 1\;\text{atm}\;(101.325\;\text{kPa})$**, i.e., $V_m \approx 24.465\;\text{L/mol}$:
$$\text{Concentration}\;(\mu\text{g/m}^3) = \text{Concentration}\;(\text{ppb}) \times \frac{M_w}{24.45}$$

- **CPCB / EU / WHO comparison**: CPCB ambient air quality standards and EU directives frequently reference **$293.15\;\text{K}\;(20^\circ\text{C})$** or **$273.15\;\text{K}\;(0^\circ\text{C})$**, whereas US EPA uses **$298.15\;\text{K}\;(25^\circ\text{C})$**. Using $25^\circ\text{C}$ vs $0^\circ\text{C}$ creates an **$8.4\%$** difference in mass concentration ($\frac{298.15}{273.15} = 1.0915$).
- **NOx caveat**: $\text{NO}_x = \text{NO} + \text{NO}_2$ has variable molecular weight depending on the ambient $\text{NO}/\text{NO}_2$ ratio. Converting `ppb` using `1.91` (`~46.01 / 24.1` or `NO2`-equivalent) is only valid if explicitly labeled **`µg/m³ (as NO₂)`** — or better, retained in `ppb` as its canonical unit until `NO` and `NO2` are measured separately.
- **Double conversion check**: Currently, **no pollutant is converted twice** because:
  1. `v1` does no conversion.
  2. `aqmsat_ingestor.py` does no conversion.
  3. `openaq_ingestor.py` converts once at ingestion time (`normalize_value`) and stores both `value_original`/`unit_original` and `value_avg`/`unit`.

---

## 3. Recommended Canonical Unit Policy

| Pollutant Code | Canonical Display & Storage Unit | Allowed Input Units & Policy |
|---|---|---|
| `pm2.5`, `pm10`, `pm1` | **`µg/m³`** | `µg/m³` only (gravimetric/optical mass concentration; never mix with `AQI Sub-Index`) |
| `no2`, `so2`, `ozone`, `nh3`, `no`, `pb`, `benzene`, `toluene`, `xylene` | **`µg/m³`** | Convert `ppb`/`ppm` once at ingestion using documented `25°C, 1 atm` (`24.45 L/mol`) metadata recorded in `conversion_basis`, always retaining `value_original` + `unit_original` |
| `co` | **`mg/m³`** (matches CPCB NAAQS & AQMSAT) | Convert `µg/m³ ÷ 1000` (exact); convert `ppb`/`ppm` using `25°C, 1 atm` with original preserved |
| `nox` | **`ppb`** (recommended) or **`µg/m³ (as NO₂)`** | Do **not** silently convert `ppb` to mass without labeling `(as NO₂)` and `25°C, 1 atm` |
| `aqi`, `aqi_sub_index` | **`AQI`** (dimensionless `0–500`) | **Never** store in concentration columns alongside `µg/m³` or `mg/m³`; route CPCB `data.gov.in` sub-index values to a dedicated `aqi_sub_index` field/metric and exclude them from `aqi_calculator.py` concentration breakpoints |
