# 2. End-to-End Data Trace (Actual Database Records)

Every trace below uses **real rows** queried directly from `data/datasets/bharat_air.db`.

---

## Trace 1: PM2.5 — OpenAQ v3 (`air_quality_observations`, `id=648057`)
- **Source:** OpenAQ v3 (`OPENAQ_API_V3`, `openaq_location_id=235`, `openaq_sensor_id=12235610`).
- **Ingestion:** `integrations/openaq_ingestor.py` → `ingest_sensor_hours()` → `normalize_value(153.0, "µg/m³", "pm2.5")` → `(153.0, "µg/m³")`.
- **Timestamp:** `_parse_openaq_timestamps()` → `obs_timestamp_utc = "2026-12-17 07:30:00"`, `obs_timestamp = "2026-12-17 13:00:00"` (IST).
- **Database Record:** `station_master_id=385` (`Anand Vihar, New Delhi - DPCC`), `pollutant_code='pm2.5'`, `pollutant_raw='pm25'`, `value_avg=153.0`, `value_original=153.0`, `unit='µg/m³'`, `unit_original='µg/m³'`, `quality_flag='valid'`.
- **Dashboard Query & Display:** `Historical Data` (`historical_explorer.py`) and `Forecasting` (`get_historical_observations_df()`) display **`153.0 µg/m³`** at `2026-12-17 13:00:00`.
- **Verdict:** **EXACT MATCH.**

---

## Trace 2: PM10 — OpenAQ v3 (`air_quality_observations`, `id=609533`)
- **Source:** OpenAQ v3 (`openaq_location_id=235`, `openaq_sensor_id=12235609`).
- **Ingestion:** `normalize_value(245.0, "µg/m³", "pm10")` → `(245.0, "µg/m³")`.
- **Database Record:** `station_master_id=385` (`Anand Vihar, New Delhi - DPCC`), `pollutant_code='pm10'`, `value_avg=245.0`, `unit='µg/m³'`, `obs_timestamp='2026-12-17 13:00:00'`, `quality_flag='valid'`.
- **Dashboard Display:** `Historical Data` and `Forecasting` display **`245.0 µg/m³`**.
- **Verdict:** **EXACT MATCH.**

---

## Trace 3: CO — AQMSAT Monthly Average (`air_quality_observations`, `id=654936`)
- **Source:** AQMSAT (`/api/city/monthly?city=Delhi&pollutant=CO`).
- **Ingestion:** `integrations/aqmsat_ingestor.py` → `ingest_monthly_for_city()` → `insert_observation_v2(..., value_avg=1.6, unit=rec.get("unit", "µg/m³"), source_type="monthly_avg")`.
- **Database Record:** `station_master_id=436` (`Delhi (Monthly Average)`), `pollutant_code='co'`, `pollutant_raw='CO'`, `value_avg=1.6`, `value_original=None`, `unit='mg/m³'`, `unit_original=None`, `obs_timestamp='2026-12-01 00:00:00'`, `source_type='monthly_avg'`.
- **Dashboard Display:**
  - `Historical Data` (`historical_explorer.py`) queries `air_quality_observations` **without filtering out `source_type='monthly_avg'`**! So `1.6 mg/m³` (a 30-day average) can appear in the same time-series chart alongside hourly or daily values.
  - Note: `get_historical_observations_df()` (used by Forecasting) *does* filter out `monthly_avg`.
- **Verdict:** **UNIT VALID (`1.6 mg/m³`), PROVENANCE INCOMPLETE (`value_original=None`), MIXED GRANULARITY IN `historical_explorer.py`.**

---

## Trace 4: NO2 — AQMSAT Monthly Average (`air_quality_observations`, `id=654649`)
- **Database Record:** `station_master_id=436` (`Delhi (Monthly Average)`), `pollutant_code='no2'`, `value_avg=46.8`, `unit='µg/m³'`, `obs_timestamp='2026-12-01 00:00:00'`, `source_type='monthly_avg'`.
- **Verdict:** **UNIT VALID (`46.8 µg/m³`), SAME `monthly_avg` MIXING RISK IN `historical_explorer.py`.**

---

## Trace 5: PM2.5 & CO — CPCB Live API (`observations` v1, `id=15793` & `id=15792`)
- **Source:** `data.gov.in` resource `3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69`.
- **Ingestion:** `data/ingestion.py` → `validate_record()` in `data/validation.py`:
  - `Knowledge Park-III, Greater Noida - UPPCB`: `pollutant_id='pm2.5'`, `pollutant_avg=160.0`, `pollutant_unit='AQI Sub-Index'`, `source_timestamp='2026-12-17 22:00:00'`.
  - `Knowledge Park - V, Greater Noida - UPPCB`: `pollutant_id='co'`, `pollutant_avg=68.0`, `pollutant_unit='AQI Sub-Index'`, `source_timestamp='2026-12-17 22:00:00'`.
- **Earlier v1 Rows Defect:** In the **same** `observations` table from earlier on `2026-12-17`, **2,246** `pm2.5` rows and **2,250** `no2` rows have `pollutant_unit='µg/m³'` even though `data.gov.in` returned AQI sub-indices!
- **Dashboard Display Defect:**
  - `dashboard/aqi_page.py` passes `160.0` (`AQI Sub-Index`) into `analytics/aqi_calculator.py` (`calculate_aqi()`), which treats `160.0` as **160.0 µg/m³ of PM2.5** and interpolates it into **AQI = 331 (Very Poor)**!
  - `dashboard/city_analysis.py` and `pollutant_analysis.py` average `160.0` across rows that mix `'µg/m³'` and `'AQI Sub-Index'` labels.
- **Verdict:** **CRITICAL DEFECT — AQI Sub-Index values from `data.gov.in` are treated as raw concentrations.**
