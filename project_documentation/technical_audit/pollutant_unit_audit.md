# 3. Complete Pollutant Unit Audit

## Pollutant Unit Dictionary (Verified Across Code & Database)

| Pollutant | Source | Original Unit in Source | DB Stored Unit | Dashboard Unit | ML Training & Forecast Unit | Conversion Function & Factor | Applied |
|---|---|---|---|---|---|---|---|
| **PM2.5** | `OPENAQ_API_V3` | `µg/m³` | `µg/m³` | `µg/m³` | `µg/m³` | `normalize_value()` (1:1) | Once |
| **PM2.5** | `AQMSAT` (hourly & monthly) | `µg/m³` | `µg/m³` | `µg/m³` | `µg/m³` | None (passed directly) | None needed |
| **PM2.5** | `CPCB` v1 (`data.gov.in`) | **AQI Sub-Index (0–500)** (no unit field) | Mixed: `µg/m³` (2,246 rows) & `AQI Sub-Index` (5 rows) | Labeled `µg/m³` or `AQI Sub-Index` | **Not used** (v2 only) | None | **DEFECT: Mislabeled** |
| **PM10** | `OPENAQ_API_V3` | `µg/m³` | `µg/m³` | `µg/m³` | `µg/m³` | `normalize_value()` (1:1) | Once |
| **PM10** | `AQMSAT` | `µg/m³` | `µg/m³` | `µg/m³` | `µg/m³` | None | None needed |
| **PM10** | `CPCB` v1 (`data.gov.in`) | **AQI Sub-Index (0–500)** | Mixed: `µg/m³` (2,253 rows) & `AQI Sub-Index` (4 rows) | Labeled `µg/m³` or `AQI Sub-Index` | **Not used** | None | **DEFECT: Mislabeled** |
| **CO** | `AQMSAT` (monthly) | `mg/m³` | `mg/m³` | `mg/m³` (in `historical_explorer` if shown) | Not trained | None | Kept in `mg/m³` |
| **CO** | `CPCB` v1 (`data.gov.in`) | **AQI Sub-Index (0–500)** | `AQI Sub-Index` (2,259 rows, max 149.0) | `AQI Sub-Index` (or `mg/m³` in `KNOWN_POLLUTANTS`) | Not trained | None | **DEFECT in `aqi_calculator` (`mg/m³` expected)** |
| **NO2, SO2, O3, NH3** | `AQMSAT` (monthly) | `µg/m³` | `µg/m³` | `µg/m³` | Not trained | None | None needed |
| **NO2, SO2, O3, NH3** | `CPCB` v1 (`data.gov.in`) | **AQI Sub-Index (0–500)** | Mixed: `µg/m³` (~2,250 rows each) & `AQI Sub-Index` (1–7 rows) | Mixed | Not trained | None | **DEFECT: Mislabeled** |

---

## Audit of `data/normalization.py` Conversion Logic
- `convert_unit()` (lines 142–197) implements:
  - `mg/m³ ↔ µg/m³` (`× 1000` / `÷ 1000`) — **exact**.
  - `ppm → µg/m³` for `CO` (`× 1145.0` at 25°C, 1 atm), `NO` (`× 1230.0`) — **valid standard STP approximation**.
  - `ppb → µg/m³` for `NO2` (`1.88`), `SO2` (`2.62`), `O3` (`1.96`), `NH3` (`0.70`), `NO` (`1.23`), `NOx` (`1.91`) — **valid standard 25°C, 1 atm approximations**.
- **No double conversions** were found in `openaq_ingestor.py` or `aqmsat_ingestor.py`.
- **No mixed units in ML training:** `models/base_forecaster.py` and `models/training_pipeline.py` train only on v2 `pm2.5` and `pm10` (`air_quality_observations`), where 100% of rows are verified in `µg/m³` (confirmed by `data_quality_results` check #5: `audit_unit_consistency`).

---

## Identified Unit Defects
1. **CRITICAL — v1 `observations` Unit Mismatch:** `data.gov.in` returns AQI Sub-Indices (0–500), NOT concentrations. Earlier ingestion runs saved `pollutant_unit = 'µg/m³'` (~2,250 rows per pollutant), while the latest run saved `'AQI Sub-Index'` (~1–7 rows per pollutant, and all 2,259 `co` rows).
2. **HIGH — `analytics/aqi_calculator.py` Receives Sub-Indices:** On `aqi_page.py` and `station_analysis.py`, `aqi_for_station_latest()` feeds `observations.pollutant_avg` (which are AQI Sub-Indices!) into `AQI_BREAKPOINTS` expecting concentrations (`µg/m³` / `mg/m³`), producing **double-indexed, inflated AQI values**.
3. **MEDIUM — CO Canonical Unit:** `_STANDARD_UNITS` in `data/normalization.py` keeps `co` in `mg/m³` (matching CPCB AQI breakpoints `0–50 mg/m³`), whereas `air_quality_observations` has `co` only in `AQMSAT` monthly averages (`mg/m³`). Converting `CO` to `µg/m³` without updating `AQI_BREAKPOINTS["co"]` would break AQI math—so keeping `CO` in `mg/m³` is safer unless both are updated together.
