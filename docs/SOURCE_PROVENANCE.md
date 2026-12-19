# Source Feasibility & Data Provenance Report
## Bharat Air Intelligence v2

**Generated:** See ingestion job timestamps in database

---

## Source Assessment Summary

| Source | Status | Historical Available | Access Method | Credentials |
|---|---|---|---|---|
| CPCB Real-Time API (data.gov.in) | ✅ Active | No (real-time only) | REST API | `DATA_GOV_API_KEY` |
| CPCB CAAQMS Historical Portal | ✅ Active | Yes (2015–present) | Manual CSV download | None |
| OpenAQ v2 Public API | ✅ Active (assessed) | Yes (partial) | Public REST API | None |
| data.gov.in Historical Datasets | ✅ Active | Annual averages only | CSV download | Optional |
| MOSDAC / IMD | ⛔ Skipped | N/A | Requires new credentials | Not in scope |
| Micrograam | ⛔ Skipped | Unknown | Requires assessment | Not in scope |

---

## Source 1: CPCB Real-Time API (data.gov.in)

**URL:** https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69  
**Resource ID:** `3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69`  
**Licence:** National Data Sharing and Accessibility Policy (NDSAP)  
**Attribution:** Central Pollution Control Board (CPCB), Government of India  

**What it provides:**
- Real-time (near-real-time) AQI readings from CPCB CAAQMS network
- Fields: `country`, `state`, `city`, `station`, `last_update`, `pollutant_id`, `pollutant_min`, `pollutant_max`, `pollutant_avg`, `pollutant_unit`
- Approximately 2,000–5,000 records per API call covering nationwide stations
- Pagination supported via `limit` and `offset` parameters
- No date range filter — returns current readings only

**Limitations:**
- No historical archive accessible via this endpoint
- Cannot request data for a specific past date
- Station count varies depending on CPCB data upload schedule

**Coverage (observed):**
- States/UTs: Up to 36 (varies)
- Cities: Up to 300+
- Pollutants: PM2.5, PM10, NO₂, SO₂, CO, Ozone, NH₃ (varies by station)
- Frequency: Updated hourly (approximate)

---

## Source 2: CPCB CAAQMS Historical Portal

**URL:** https://app.cpcbccr.com/ccr/#/caaqm-dashboard-all/caaqm-landing  
**Licence:** CPCB Public Data — attribution required  
**Attribution:** Central Pollution Control Board (CPCB), Government of India  

**What it provides:**
- Historical hourly data from all CAAQMS (Continuous Ambient Air Quality Monitoring Stations)
- Station-wise time-series from approximately January 2015 to present
- Multiple pollutants: PM2.5, PM10, NO₂, SO₂, CO, Ozone, NH₃, NO, NOx, Benzene, Toluene, Xylene, Lead
- CSV format, downloadable per station per date range

**Access method:**
- The portal is a React Single-Page Application
- No machine-readable bulk API is publicly available
- CSVs are downloaded manually: Select station → Select date range → Download
- Automated bulk download would require browser automation (out of scope per task constraints)

**How to use with this platform:**
1. Visit https://app.cpcbccr.com
2. Select a monitoring station and date range
3. Download the CSV
4. Create a `.meta.json` sidecar with station metadata
5. Place both in `data/historical_csv/`
6. Run ingestion from the Data Import page

**Coverage:**
- 24+ states and union territories
- 100–300+ cities
- 800+ CAAQMS stations (as of 2024)
- Historical depth: January 2015 to present
- Frequency: Hourly

**Known gaps:**
- Not all stations have continuous records from 2015
- Some stations were installed after 2015
- Some stations have extended maintenance gaps
- COVID-19 period (March–June 2020) has reduced coverage at some stations

---

## Source 3: OpenAQ v2 Public API

**URL:** https://api.openaq.org/v2/  
**Licence:** Creative Commons Attribution 4.0 International (CC BY 4.0)  
**Attribution:** OpenAQ (https://openaq.org)  

**What it provides:**
- Aggregates air quality data from public sources worldwide including CPCB data for India
- Historical measurements accessible without credentials via v2 API
- Geographic coordinates for many stations

**Access restrictions:**
- OpenAQ API v3 requires account registration — NOT used in this project
- OpenAQ API v2 is publicly accessible without credentials
- Rate limiting applies; polite delays are implemented in the ingestion code

**Coverage for India (assessed):**
- Locations available: 200–500+ India locations
- Historical depth: ~2015 to present (partial)
- Pollutants: PM2.5, PM10, NO₂, SO₂, CO, Ozone (varies by location)
- Note: Coverage is a subset of all CPCB stations; not all stations are mirrored

**How to use:**
- Run the OpenAQ backfill from the Data Import page → OpenAQ Archive tab
- Select a start date and maximum number of locations to process
- Respects rate limits automatically

---

## Source 4: data.gov.in Historical Datasets

**URL:** https://data.gov.in  
**Licence:** NDSAP  
**Attribution:** Government of India / CPCB  

**What it provides:**
- Several supplementary historical AQ datasets as downloadable CSV/XLSX
- Annual mean concentration data for select cities
- Some daily/monthly aggregates

**Limitations:**
- Coverage is annual/monthly aggregates — not hourly
- Dataset list varies; not all cities have dedicated resources
- Useful for annual trend context but not for ML training (not hourly)

---

## Skipped Sources

### MOSDAC / India Meteorological Department (IMD)
**Reason:** Requires new institutional registration/credentials. Excluded per task constraints.

### Micrograam
**URL:** https://micrograam.in/data  
**Reason:** Site availability and access method not assessed. Would require new account registration.

### OpenAQ API v3 / Bulk Archive
**Reason:** API v3 requires new account registration. S3 bulk archive requires AWS CLI credentials. Excluded per task constraints.

---

## Data Provenance Requirements

All ingested records include:
- `data_source_id` → links to `data_sources` table (name, URL, licence, attribution)
- `ingestion_job_id` → links to `ingestion_jobs` table (started_at, finished_at, file_path, checksum)
- `source_type` → `'historical'` or `'live'`
- `retrieval_timestamp` → when the record was stored (UTC)
- `obs_timestamp` → original observation time (source timezone)
- `obs_timestamp_utc` → UTC-normalized timestamp
- `source_record_id` → source-specific record identifier when available

---

## Unit Conversion Documentation

Conversions applied during normalization (documented in `data/normalization.py`):

| From | To | Factor | Conditions |
|---|---|---|---|
| mg/m³ | µg/m³ | × 1000 | All pollutants |
| µg/m³ | mg/m³ | ÷ 1000 | All pollutants |
| ppm | µg/m³ | × 1145 | CO only, 25°C 1 atm |
| ppb | µg/m³ | × 1.88 | NO₂, 25°C 1 atm |
| ppb | µg/m³ | × 2.62 | SO₂, 25°C 1 atm |
| ppb | µg/m³ | × 1.96 | Ozone, 25°C 1 atm |

If a conversion is unknown or incompatible, the original value is retained with the original unit. No silent or incompatible conversions.

---

## Timezone Policy

- All source timestamps from CPCB are in IST (UTC+5:30)
- Original timestamp is always retained unchanged in `obs_timestamp`
- UTC-normalized timestamp stored in `obs_timestamp_utc`
- `timezone` column records the source timezone string (`Asia/Kolkata`)
