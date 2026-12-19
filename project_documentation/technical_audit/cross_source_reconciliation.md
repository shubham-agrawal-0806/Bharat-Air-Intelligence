# 4. Cross-Source Reconciliation (Why Values Differ From Other Websites)

## Systematic Root Causes Found
When a user compares Bharat Air Intelligence against CPCB's website, IQAir, AQICN, or OpenAQ, differences arise from **five verified causes**:
1. **AQI Sub-Index vs. Concentration Confusion (v1 vs. v2):** `data.gov.in` (`observations` v1) reports 24-hour rolling **AQI Sub-Indices** (0–500), whereas OpenAQ v3 and AQMSAT hourly (`air_quality_observations` v2) report **1-hour concentrations in `µg/m³`**.
2. **Station-Level vs. City-Average Aggregation:** AQMSAT hourly data is mostly `City Average` (e.g., `Chennai (City Average)`), whereas OpenAQ v3 is a single physical sensor (e.g., `Manali, Chennai - CPCB`).
3. **Different Stations Within the Same City:** In `Delhi`, `Anand Vihar` (traffic hotspot) vs. `Aya Nagar` (rural/suburban) at the exact same hour (`2026-12-17 13:00:00`) differ by `153` vs `135 µg/m³` (and `North Campus DU` is `192 µg/m³`).
4. **Hourly Concentration vs. Daily AQI Bulletin:** `daily_aqi` shows one 24h official CPCB AQI for the whole city (e.g., `Mumbai: 56 Satisfactory` on `2026-05-30`), while an hourly sensor can spike briefly (`Vile Parle West: 987 µg/m³` at `14:00`).
5. **Stale / Incomplete OpenAQ Coverage:** Only 38 of 7,913 OpenAQ sensors are ingested, so some cities (e.g., Mumbai) have no `2026-12-17` OpenAQ rows yet.

---

## Cross-Source Reconciliation Table (5 Verified Indian Cities)

| Location | Source A | Source B | Pollutant | Original Unit (A / B) | Value A vs. Value B | Timestamp (IST) | Averaging Period | Difference | Classification |
|---|---|---|---|---|---|---|---|---|---|
| **Chennai** (`Manali` vs `City Avg` vs `V1 CPCB`) | `OPENAQ_API_V3` (`Manali, Chennai - CPCB`) | `AQMSAT_INDIA_AQ_PORTAL` (`Chennai City Avg`) & `V1 CPCB` (`Manali`) | `pm2.5` | `µg/m³` / `µg/m³` / `µg/m³` *(mislabeled AQI sub-index)* | `46.6` vs `58.82` vs `60.0` | `2026-12-17 13:00:00` | 1h sensor vs 1h city avg vs 24h rolling sub-index | `+12.22` (AQMSAT) / `+13.4` (V1) | **Different Station/Agg (`AQMSAT`) + Unit/Metric Mismatch (`V1 CPCB` sub-index)** |
| **Delhi** (`Anand Vihar` vs `Chhawla`) | `OPENAQ_API_V3` (`Anand Vihar`) | `V1 CPCB` (`Chhawla, Delhi-DPCC`) | `pm2.5` | `µg/m³` / `µg/m³` *(mislabeled sub-index)* | `153.0` vs `311.0` | `2026-12-17 13:00:00` | 1h concentration vs 24h rolling sub-index | `+158.0` | **Different Station + Unit/Metric Mismatch (Sub-Index vs µg/m³)** |
| **Hyderabad** (`Zoo Park` vs `Nacharam`) | `OPENAQ_API_V3` (`Zoo Park`) | `V1 CPCB` (`Nacharam_TSIIC`) | `pm2.5` | `µg/m³` / `µg/m³` *(mislabeled sub-index)* | `32.5` vs `42.0` | `2026-12-17 13:00:00` | 1h concentration vs 24h rolling sub-index | `+9.5` | **Different Station + Unit/Metric Mismatch** |
| **Lucknow** (`Talkatora` vs `B R Ambedkar Univ`) | `OPENAQ_API_V3` (`Talkatora`) | `V1 CPCB` (`B R Ambedkar Univ`) | `pm2.5` | `µg/m³` / `µg/m³` *(mislabeled sub-index)* | `112.0` vs `138.0` | `2026-12-17 13:00:00` | 1h concentration vs 24h rolling sub-index | `+26.0` | **Different Station + Unit/Metric Mismatch** |
| **Mumbai** (`Vile Parle` vs `Daily AQI`) | `OPENAQ_API_V3` (`Vile Parle West`) | `daily_aqi` (`Mumbai City Avg`) | `pm2.5` vs `aqi` | `µg/m³` vs `AQI (0–500)` | `987.0 µg/m³` vs `AQI 56` | `2026-05-30 14:00` vs `2026-05-30` | 1h single-sensor spike vs 24h city-wide bulletin | Not directly comparable | **Different Averaging Period + Different Metric (Concentration vs Daily AQI)** |
