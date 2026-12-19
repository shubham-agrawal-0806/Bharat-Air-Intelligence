# 04 — Data Sources

## Overview of Integrated Data Sources

Your database (`data_sources` table) lists 7 registered entries, of which **4 sources actually have ingested data** in `bharat_air.db`:

| Source Name | Organization / Platform | Access Method | API Key Required? | Actual Records in DB | Verified Date Range |
|---|---|---|---|---|---|
| `AQMSAT_INDIA_AQ_PORTAL` | EnviroCatalysts / India AQ Portal (republishing CPCB data) | Public JSON API (`airquality.aqmsat.com`) | No | **10,884,709** (`air_quality_observations`) + **557,110** (`daily_aqi`) | `2015-05-01` to `2026-12-17` |
| `INDIA_AQ_PORTAL` | Same AQMSAT portal (earlier ingestion job_type) | Public JSON API | No | **1,711,401** (`air_quality_observations`) | `2020-01-01` to `2026-12-17` |
| `OPENAQ_API_V3` | OpenAQ (global open air-quality platform) | REST API v3 (`api.openaq.org/v3`) | Yes (`OPENAQ_API_KEY`) | **904,217** (`air_quality_observations`) | `2016` to `2026` (with gaps) |
| `CPCB` (v1 `observations`) | Central Pollution Control Board via `data.gov.in` | REST API (`api.data.gov.in`) | Yes (`DATA_GOV_API_KEY`) | **15,794** (`observations` v1 table) | `2026-12-17 13:00` to `22:00` |

*(Note: `CPCB_HISTORICAL_CSV`, `OPENAQ_ARCHIVE`, and `DATA_GOV_IN_HISTORICAL` are registered in `data_sources` for manual/archive workflows, with 0 rows currently ingested.)*

---

## Deep Dive Into Each Source

### 1. CPCB / data.gov.in (`integrations/cpcb_client.py`)
- **What it is:** India's official Central Pollution Control Board real-time air-quality feed, published on the Government of India's Open Government Data platform (`data.gov.in`).
- **Endpoint:** `https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69`
- **API Key:** `DATA_GOV_API_KEY` (passed as `?api-key=...`).
- **Data available:** Current/recent station snapshots (`min_value`, `max_value`, `avg_value`, `pollutant_id`, `last_update`, `latitude`, `longitude`).
- **Update frequency:** Typically hourly/near-real-time.
- **Historical coverage:** **None.** `data.gov.in` only returns the latest snapshot; it does not serve multi-year history.
- **If unavailable:** `CPCBClient._request()` raises `APIAuthError` (401/403), `APIRateLimitError` (429), `APITimeoutError`, or `APIUnavailableError` (5xx after exponential backoff retries). The dashboard continues working with existing SQLite data.

### 2. AQMSAT / India Air Quality Portal (`integrations/aqmsat_client.py`, `aqmsat_ingestor.py`)
- **What it is:** A public portal (`https://airquality.aqmsat.com`) run by EnviroCatalysts that compiles CPCB National AQI bulletins and CAAQMS data for **342 Indian cities**.
- **Endpoints used:**
  - `GET /api/cities` — list of 342 cities and bulletin date ranges
  - `GET /api/city/days?city=NAME` — daily official AQI (from `2015-05-01` for early cities)
  - `GET /api/city/monthly?city=NAME&pollutant=P` — monthly city-average concentrations
  - `GET /api/hourly/stations?state=S&city=C` — station names for a city
  - `GET /api/hourly/raw?state=S&city=C&pollutant=P&station=NAME&from=...&to=...` — hourly readings (chunked up to 1 year)
- **API Key:** None required (public API with polite delays).
- **Limitations:** Many entries are **City Average** or **Monthly Average** aggregates (`location_category = 'city_average'` or `'monthly_average'`) rather than physical GPS-located sensors. Out of 754 AQMSAT `station_master` entries, only **16** have coordinates.

### 3. OpenAQ v3 (`integrations/openaq_client.py`, `openaq_ingestor.py`)
- **What it is:** An open-source global air-quality aggregator. Note that OpenAQ v2 was retired (`HTTP 410`), so your project strictly uses **API v3** (`https://api.openaq.org/v3`) with `X-API-Key` header authentication (`OPENAQ_API_KEY`).
- **Endpoints used:** `/v3/locations?countries_id=9` (India), `/v3/locations/{id}/sensors`, `/v3/sensors/{id}/hours` (hourly measurements).
- **Historical coverage:** Discovered **788 locations** and **7,913 sensors** in India, but **only 38 sensors** have been fully ingested so far (`875,946` sensor records + checkpoints), covering `2016–2022` and `2025–2026` (missing 2023–2024 in the ingested sample).
- **Strengths:** Every OpenAQ physical station (`631`) and sensor network (`67`) has verified latitude/longitude coordinates.
- **Limitations:** Strict per-minute rate limits (`X-Ratelimit-Remaining` monitored in `_respect_rate_limit()`), and raw data contained 548 negative values and 32 extreme values >2000 µg/m³ (all flagged, not deleted).

---

## Important Data Distinctions

| Data Type | Meaning | Example in Your Project |
|---|---|---|
| **Live air-quality data** | Most recent snapshot from CPCB API | `observations` table (15,794 rows, Dec 17, 2026) |
| **Historical hourly observations** | Past hourly measurements at a station or city average | `air_quality_observations` where `source_type='historical'` (12.82M hourly rows) |
| **Daily AQI** | Official CPCB daily index (0–500) per city | `daily_aqi` table (557,110 rows from AQMSAT, `2015-05-01` to `2026-12-16`) |
| **Monthly averages** | One average value per city/pollutant/month | `air_quality_observations` where `source_type='monthly_avg'` (125,300 rows) |
| **Calculated averages / AQI** | Computed on-the-fly by Python from raw readings | `analytics/aqi_calculator.py` (`calculate_aqi()`), `city_comparison.py` |
| **Machine-learning forecasts** | Predicted future PM2.5 / PM10 in µg/m³ | `models/base_forecaster.py` (`predict_next()`) |

---

## Why Do Not All Indian Stations Have Data Since 2015?

1. **Network Expansion:** India's CPCB CAAQMS network grew gradually—only **22 cities** had daily AQI in 2015 (`2,869` rows), growing to **323 cities** in 2026 (`86,969` rows).
2. **AQMSAT vs. OpenAQ Coverage:** AQMSAT compiles CPCB daily bulletins back to 2015 and hourly city-averages mostly from 2020–2026 (only 4–5 stations in 2015–2016). OpenAQ v3 has physical sensor data from 2016 onward, but your controlled ingestion only completed 38 of 7,913 sensors to respect API rate limits.
