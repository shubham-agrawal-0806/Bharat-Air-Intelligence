# 07 — Air Quality and AQI Concepts

## Plain-English Basics

- **PM2.5 (Fine Particulate Matter):** Tiny airborne particles smaller than 2.5 micrometers (about 30× thinner than a human hair). They penetrate deep into lungs and the bloodstream.
- **PM10 (Coarse Particulate Matter):** Slightly larger particles smaller than 10 micrometers (dust, pollen, construction debris) that irritate airways.
- **µg/m³ (Micrograms per cubic meter):** A weight-per-volume unit measuring how many millionths of a gram of a pollutant exist in one cubic meter of air. *(Note: Carbon Monoxide `CO` is measured in `mg/m³`, milligrams per cubic meter.)*
- **Concentration vs. AQI:**
  - **Concentration** is a raw physical measurement (e.g., `PM2.5 = 90 µg/m³`).
  - **AQI (Air Quality Index)** is a standardized 0–500 health score calculated from multiple pollutant concentrations. **Never confuse `PM2.5 = 100 µg/m³` with `AQI = 100`!** Under India's CPCB scale, `PM2.5 = 100 µg/m³` corresponds to an AQI around **233 (Poor)**.

---

## India's CPCB National AQI Categories (`config/constants.py`)

| AQI Range | Category | Color |
|---|---|---|
| 0 – 50 | Good | Green (`#00b050`) |
| 51 – 100 | Satisfactory | Light Green (`#92d050`) |
| 101 – 200 | Moderate | Yellow (`#ffff00`) |
| 201 – 300 | Poor | Orange (`#ff7f00`) |
| 301 – 400 | Very Poor | Red (`#ff0000`) |
| 401 – 500 | Severe | Purple (`#7030a0`) |

---

## How Multiple Pollutants Influence AQI (`analytics/aqi_calculator.py`)

Your project implements CPCB's sub-index linear interpolation formula in `_sub_index(pollutant_id, concentration)` and `calculate_aqi(readings)`:
1. Each available pollutant (`pm2.5`, `pm10`, `no2`, `so2`, `co`, `ozone`, `nh3`, `pb`) is converted into its own **sub-index** using `AQI_BREAKPOINTS` in `config/constants.py`.
2. The overall **AQI = the MAXIMUM sub-index** among available pollutants (`dominant = max(sub_indices, ...)`). That worst pollutant is the **dominant pollutant**.

---

## What Your App Calculates vs. What It Displays From External Sources

| AQI / Metric | Source in Your Project | Official or Derived? |
|---|---|---|
| `daily_aqi` table (`557,110` rows) | Ingested from AQMSAT (`aqi_source='cpcb_official'`) | **Official CPCB National AQI Bulletin** (external source) |
| **🌡️ AQI Analysis** (`dashboard/aqi_page.py`) & **Station Analysis** | Computed by `analytics/aqi_calculator.py` from latest live `observations` | **Derived Calculation** (uses latest snapshot, not 24h official averaging, and marks `partial` if pollutants are missing) |
| **🔮 Forecasting** (`dashboard/forecasting.py`) | Output of Random Forest models | **ML Prediction in µg/m³** (NOT AQI) |
