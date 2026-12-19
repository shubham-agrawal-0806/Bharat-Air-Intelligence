# Phase 11 — Task 5: Data Trust UI Specification

**Objective:** Ensure every reading, chart, KPI card, and forecast displayed in Bharat Air Intelligence carries explicit provenance, measurement nature, unit clarity, freshness, and quality transparency—preventing synthetic city averages or ML forecasts from ever being mistaken for physical sensor measurements.

---

## 1. Mandatory Trust Metadata Schema per Displayed Reading

Every UI card, table row, chart tooltip/subtitle, and AI context block MUST surface these 8 trust attributes:

| Trust Attribute | Format / Allowed Values | Visual Presentation Rule |
|---|---|---|
| **1. Source Provider** | `CPCB Live (data.gov.in)`, `CPCB CAAQMS via AQMSAT`, `OpenAQ v3 (CPCB / State PCB)` | Shown as subtle pill/caption beneath card or `Source` column in tables |
| **2. Monitoring Station & Type** | `<Station Name>` + badge: `📡 Physical Station` \| `🏙️ City Average (Aggregate)` \| `📅 Monthly City Average` | **Never** render `(City Average)` or `(Monthly Average)` inside physical station tables or maps without an explicit aggregate badge |
| **3. Measurement Time** | `YYYY-MM-DD HH:MM IST` (with UTC tooltip or subtitle) | Always display the **observation timestamp**, never the ingestion retrieval timestamp disguised as measurement time |
| **4. Unit** | `µg/m³`, `mg/m³` (CO), `ppb` (NOx), `AQI` / `AQI Sub-Index` | Every metric value, axis label, and hover tooltip must show the exact unit from the Canonical Data Contract—never hardcode `µg/m³` |
| **5. Averaging Period** | `1-hour avg`, `24-hour daily AQI`, `Monthly avg`, `Live snapshot` | Shown in chart subtitle and table metadata (prevents comparing 1h spikes to 24h/monthly means) |
| **6. Data Freshness** | 5-tier badge by observation age vs current IST:<br>🟢 `Fresh (<=2h)` \| 🟡 `Delayed (2–6h)` \| 🟠 `Stale (6–24h)` \| 🔴 `Very Stale (>24h)` \| ⚪ `No Valid Obs` | Computed strictly from `obs_timestamp` (observation time), **not** `retrieval_timestamp` |
| **7. Quality Status** | 🟢 `Valid` \| ⚪ `Zero` \| 🟡 `Suspected Outlier (Retained)` \| 🔴 `Negative (Flagged)` \| 🟠 `Flagged by Source` \| ❌ `Missing` | Flagged outliers remain visible with warning badges and are excluded from default averages unless user toggles "Include Flagged" |
| **8. Classification (Nature)** | `● Measured` (raw sensor reading)<br>`◐ Calculated` (app-computed AQI / city mean)<br>`◇ Predicted (ML Forecast)` | **Forecasts** must show `[ML Forecast — Not a Measurement]` + model name, horizon, and out-of-sample MAE error band (`±MAE`) |

---

## 2. Standard UI Component Templates

### A. Station Reading Card (Live / Latest Conditions)
> **Anand Vihar, New Delhi - DPCC** `📡 Physical Station` · `🟢 Fresh (1h ago)`  
> **PM2.5:** `153.0 µg/m³` `● Measured` · `1-hour avg`  
> *Measured: `2026-12-17 13:00 IST` (`07:30 UTC`) · Source: `OpenAQ v3 (DPCC)` · Quality: `🟢 Valid`*

### B. City Aggregate Banner (When Physical Stations Are Aggregated or City Average Is Used)
> **Delhi — City Overview** `🏙️ City Average (Calculated from 38 Physical Stations)` · `◐ Calculated`  
> **Daily AQI:** `221 (Poor)` · *Dominant: O₃ · Date: `2026-12-16` (`24-hour`)*  
> *Source: `CPCB National AQI Bulletin via AQMSAT` · Note: City averages smooth local hotspots; inspect individual stations below.*

### C. ML Forecast Card (`🔮 Forecast`)
> **Lucknow (City Average)** `◇ Predicted (ML Forecast — Not a Measurement)`  
> **6-Hour Ahead PM2.5 Forecast:** `118.4 µg/m³` *(Expected error: `±14.2 µg/m³` MAE)*  
> *Based on latest measured PM2.5 (`96.8 µg/m³` at `2026-12-16 06:00 IST`) → Target: `2026-12-16 12:00 IST` (`+6h`)*  
> *Model: `HistGradientBoosting v2` · Out-of-sample `R² = 0.68` · Beats persistence baseline (`18.5 µg/m³` MAE)*

---

## 3. Hard Guardrails

1. **No City Average as Physical Station**: Any row with `location_category != 'physical_station'` is excluded from station-ranking tables and geo-coordinate maps, and explicitly labeled `City Aggregate`.
2. **No Sub-Index as Concentration**: `CPCB_LIVE` rows with `unit == 'AQI Sub-Index'` are labeled `CPCB Sub-Index (0–500)` and blocked from concentration-based AQI breakpoint calculators and `µg/m³` city mean charts.
3. **No Unvalidated Horizons**: Forecast horizons that do not beat true persistence $\hat{y}(t+h)=y(t)$ (currently `1h` for `FEATURE_COLUMNS_V2` models) remain disabled with an explicit explanation rather than showing misleading ML accuracy.
