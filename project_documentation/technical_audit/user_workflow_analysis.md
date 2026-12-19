# 7. User Workflow Analysis & Ideal UX

## Why the Current 17-Page Workflow Is Confusing
A first-time user currently sees **17 technical pages** in the sidebar (`National Overview`, `Overview (Live)`, `Live Air Quality`, `Historical Data`, `City Comparison`, `Data Coverage`, `Data Quality`, `Forecasting`, `Model Evaluation`, `Data Import`, `System Health`, etc.) with no clear starting path, overlapping names (`National Overview` vs `Overview (Live)`), and v1 pages that fail silently on v2 cities.

---

## Designed Simple User Journey (6 Steps)

| Step | What the User Sees | What the User Needs to Understand | Backend Module | Required Data & Disclosures | If Data Is Unavailable |
|---|---|---|---|---|---|
| **1. Select a Location** | Simple State → City → Station selector (auto-defaulting to a major city like Delhi). | Whether they are viewing a **physical sensor** or a **city-wide average**. | `data/storage.py` (`get_cities`, `get_stations_for_city`) | Verified station list + coordinate status. | Show nearest city-level average or clear message. |
| **2. Understand Current Air Quality** | Official CPCB AQI badge (0–500) + latest hourly PM2.5/PM10 in `µg/m³` + timestamp age ("Updated 2h ago"). | Difference between **AQI (health score)** and **PM2.5 (µg/m³)**, and how old the reading is. | `v1 observations` (once fixed to label AQI Sub-Index properly) + `v2 air_quality_observations` | Explicit label: *"Official CPCB Sub-Index"* vs *"Hourly Sensor (µg/m³)"*. | Display last known timestamp with a *"Stale (>24h)"* badge. |
| **3. Explore Historical Trends** | Clean Daily AQI chart (2015–2026) and Hourly concentration chart (selectable granularity). | Never mix monthly averages with hourly readings on one line. | `database_v2.py` (`daily_aqi`, `air_quality_observations` filtered by `source_type`) | Date range actually available for that city (e.g., 2020–2026). | State exact earliest/latest date for that city. |
| **4. Compare Locations** | Side-by-side comparison of 2–5 cities using the **same metric and averaging period** (e.g., Daily AQI or 24h PM2.5). | Apples-to-apples comparison only. | Unified `storage_v2` query over `daily_aqi` / `air_quality_observations` | Disclose if one city is `City Average` and another is a `Physical Station`. | Exclude cities lacking data in that date window. |
| **5. Understand Future Forecasts** | 1h, 3h, 6h PM2.5/PM10 forecast in `µg/m³` with `±MAE` error band. | It is an **ML estimate in µg/m³**, not a guarantee or official AQI. | `dashboard/forecasting.py` + `models/base_forecaster.py` | Show latest measured value, forecast time, and MAE margin. | Refuse forecast if data is >24h stale or missing continuous lags. |
| **6. Ask the AI Assistant** | Chat box pre-loaded with the user's selected city's live + historical summary + active forecast. | AI **explains** the data; it does not invent numbers. | `ai/pollution_assistant.py` + `integrations/gemini_client.py` | Grounded in both v2 recent/historical stats and active ML forecast. | Show clear notice if `GEMINI_API_KEY` is missing; keep other pages working. |

*(Admin/Engineering pages like `Data Import`, `Data Coverage`, `Data Quality`, `Model Evaluation`, and `System Health` should be grouped under an **"Advanced / Engineering Tools"** section in the sidebar so normal users aren't overwhelmed.)*
