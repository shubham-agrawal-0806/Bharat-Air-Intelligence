# Phase 11 — Task 2: Cross-Platform Reconciliation

**Audit Mode:** Read-Only  
**Scope:** Real hourly `PM2.5` (`µg/m³`, 1-hour averaging period) observations across **Delhi, Mumbai, Chennai, Hyderabad, and Lucknow**, comparing local `OPENAQ_API_V3` records in `bharat_air.db` against live `airquality.aqmsat.com/api/hourly/raw` (CPCB CAAQMS via EnviroCatalysts) and `INDIA_AQ_PORTAL` / `AQMSAT_INDIA_AQ_PORTAL` records in `bharat_air.db`.

---

## 1. Critical Finding Before Value Comparison: Timestamp Semantics Mismatch

Cross-platform inspection of identical physical monitoring stations uncovered **two distinct timestamp bugs** in historical ingestion plus a **1-hour period-convention offset** between platforms:

1. **OpenAQ v3 (`OPENAQ_API_V3`)**: Reports `period.datetimeFrom` (**period START** in UTC and IST). Example: `2026-12-16 01:00:00 IST` (`2026-12-15 19:30:00 UTC`) represents the `01:00–02:00 IST` hour.
2. **AQMSAT Raw API (`airquality.aqmsat.com/api/hourly/raw`)**: Returns `dateTime` formatted as `YYYY-MM-DDTHH:00:00.000Z` (**period END in IST**, mislabeled with `.000Z`!). Example: `2026-12-16T02:00:00.000Z` represents the `01:00–02:00 IST` hour.
3. **`AQMSAT_INDIA_AQ_PORTAL` (`10,884,709` rows in DB)**: `integrations/aqmsat_client.py:307` stripped `"Z"` without adding `+05:30` and wrote `obs_timestamp` with `timezone='Asia/Kolkata'` and `obs_timestamp_utc = NULL`. Ironically, stripping `"Z"` preserved the true IST clock hour (period-end IST), though UTC remained missing.
4. **`INDIA_AQ_PORTAL` (`1,711,401` rows in DB)**: Treated AQMSAT's `.000Z` literally as UTC and added `+05:30` (e.g., `01:00:00.000Z` → `06:30:00 IST`), shifting all `1,711,401` observations forward by **+5 hours 30 minutes**!

---

## 2. Compatible Station-by-Station Reconciliation (5 Cities)

All comparisons below match **identical physical station**, **pollutant (`pm2.5`)**, **unit (`µg/m³`)**, **1-hour averaging window** (OpenAQ `t_start IST` matched to AQMSAT `t_end = t_start + 1h`), and **timezone (IST)**.

### A. Delhi — `Anand Vihar, New Delhi - DPCC` vs `Anand Vihar, Delhi - DPCC` (`2026-12-16`)

| Averaging Window (IST) | OpenAQ v3 (`obs_timestamp` IST) | OpenAQ PM2.5 (`µg/m³`) | AQMSAT (`dateTime` raw) | AQMSAT PM2.5 (`µg/m³`) | Difference (OAQ − AQM) | Likely Explanation |
|---|---|---|---|---|---|---|
| `01:00–02:00` | `2026-12-16 01:00:00` | `193.0` | `2026-12-16T02:00:00.000Z` | `192.75` | `+0.25` (`+0.1%`) | Exact match within rounding (AQMSAT averages 4×15-min CPCB blocks; `.75` fractional part) |
| `02:00–03:00` | `2026-12-16 02:00:00` | `199.0` | `2026-12-16T03:00:00.000Z` | `195.50` | `+3.50` (`+1.8%`) | Legitimate source aggregation difference (OpenAQ vs CPCB 15-min valid-count rounding) |
| `03:00–04:00` | `2026-12-16 03:00:00` | `189.0` | `2026-12-16T04:00:00.000Z` | `197.50` | `-8.50` (`-4.3%`) | Sub-hourly QC/interpolation differences across aggregators |
| `04:00–05:00` | `2026-12-16 04:00:00` | `167.0` | `2026-12-16T05:00:00.000Z` | `169.25` | `-2.25` (`-1.3%`) | Close agreement |
| `05:00–06:00` | `2026-12-16 05:00:00` | `143.0` | `2026-12-16T06:00:00.000Z` | `151.75` | `-8.75` (`-5.8%`) | Sub-hourly averaging window boundary |
| `06:00–07:00` | `2026-12-16 06:00:00` | `111.0` | `2026-12-16T07:00:00.000Z` | `117.50` | `-6.50` (`-5.5%`) | Close diurnal trough tracking |
| `07:00–08:00` | `2026-12-16 07:00:00` | `118.0` | `2026-12-16T08:00:00.000Z` | `108.00` | `+10.00` (`+9.3%`) | Legitimate source aggregation difference |

### B. Mumbai — `Vile Parle West, Mumbai - MPCB` (`2026-05-20`, plus sensor fault check `2026-05-29`)

| Averaging Window (IST) | OpenAQ v3 (`obs_timestamp` IST) | OpenAQ PM2.5 (`µg/m³`) | AQMSAT (`dateTime` raw) | AQMSAT PM2.5 (`µg/m³`) | Difference (OAQ − AQM) | Likely Explanation |
|---|---|---|---|---|---|---|
| `17:00–18:00` | `2026-05-20 17:00:00` | `6.80` | `2026-05-20T18:00:00.000Z` | `6.29` | `+0.51` | Close agreement |
| `18:00–19:00` | `2026-05-20 18:00:00` | `6.10` | `2026-05-20T19:00:00.000Z` | `6.35` | `-0.25` | Close agreement |
| `19:00–20:00` | `2026-05-20 19:00:00` | `9.59` | `2026-05-20T20:00:00.000Z` | `8.59` | `+1.00` | Minor sub-hourly aggregation difference |
| `20:00–21:00` | `2026-05-20 20:00:00` | `8.27` | `2026-05-20T21:00:00.000Z` | `8.71` | `-0.44` | Close agreement |
| `21:00–22:00` | `2026-05-20 21:00:00` | `8.00` | `2026-05-20T22:00:00.000Z` | `8.00` | **`0.00`** | Exact match |
| `22:00–23:00` | `2026-05-20 22:00:00` | `8.90` | `2026-05-20T23:00:00.000Z` | `8.64` | `+0.26` | Close agreement |
| `23:00–00:00` | `2026-05-20 23:00:00` | `10.70` | `2026-05-21T00:00:00.000Z` | `10.29` | `+0.41` | Close agreement |
| *Sensor Fault (`2026-05-29`)* | `2026-05-29 00:00..07:00` | **`987.0` (stuck flatline)** | `2026-05-29T01:00..12:00` | **`None` (suppressed)** | `N/A` | Legitimate source QC difference: AQMSAT/CPCB suppressed the stuck `987.0` fault; OpenAQ retained it as `valid` |

### C. Chennai — `Manali, Chennai - CPCB` (`2026-12-14`)

| Averaging Window (IST) | OpenAQ v3 (`obs_timestamp` IST) | OpenAQ PM2.5 (`µg/m³`) | AQMSAT (`dateTime` raw) | AQMSAT PM2.5 (`µg/m³`) | Difference (OAQ − AQM) | Likely Explanation |
|---|---|---|---|---|---|---|
| `10:00–11:00` | `2026-12-14 10:00:00` | `36.50` | `2026-12-14T11:00:00.000Z` | `33.43` | `+3.07` | Sub-hourly QC / partial-hour availability (AQMSAT returned `None` prior to `11:00`) |
| `11:00–12:00` | `2026-12-14 11:00:00` | `48.50` | `2026-12-14T12:00:00.000Z` | `46.44` | `+2.06` (`+4.4%`) | Close agreement |

### D. Hyderabad — `Zoo Park, Hyderabad - TSPCB` (`2026-12-16`)

| Averaging Window (IST) | OpenAQ v3 (`obs_timestamp` IST) | OpenAQ PM2.5 (`µg/m³`) | AQMSAT (`dateTime` raw) | AQMSAT PM2.5 (`µg/m³`) | Difference (OAQ − AQM) | Likely Explanation |
|---|---|---|---|---|---|---|
| `01:00–02:00` | `2026-12-16 01:00:00` | `44.50` | `2026-12-16T02:00:00.000Z` | `46.25` | `-1.75` | Close agreement |
| `02:00–03:00` | `2026-12-16 02:00:00` | `40.50` | `2026-12-16T03:00:00.000Z` | `40.75` | `-0.25` | Exact diurnal match |
| `03:00–04:00` | `2026-12-16 03:00:00` | `39.00` | `2026-12-16T04:00:00.000Z` | `39.50` | `-0.50` | Close agreement |
| `04:00–05:00` | `2026-12-16 04:00:00` | `34.50` | `2026-12-16T05:00:00.000Z` | `36.25` | `-1.75` | Close agreement |
| `05:00–06:00` | `2026-12-16 05:00:00` | `32.50` | `2026-12-16T06:00:00.000Z` | `31.75` | `+0.75` | Close agreement |
| `06:00–07:00` | `2026-12-16 06:00:00` | `37.50` | `2026-12-16T07:00:00.000Z` | `35.75` | `+1.75` | Close agreement |
| `07:00–08:00` | `2026-12-16 07:00:00` | `41.50` | `2026-12-16T08:00:00.000Z` | `41.25` | `+0.25` | Close agreement |

### E. Lucknow — `Talkatora District Industries Center, Lucknow - CPCB` (`2026-12-16`)

| Averaging Window (IST) | OpenAQ v3 (`obs_timestamp` IST) | OpenAQ PM2.5 (`µg/m³`) | AQMSAT (`dateTime` raw) | AQMSAT PM2.5 (`µg/m³`) | Difference (OAQ − AQM) | Likely Explanation |
|---|---|---|---|---|---|---|
| `01:00–02:00` | `2026-12-16 01:00:00` | `92.60` | `2026-12-16T02:00:00.000Z` | `93.95` | `-1.35` | Close agreement |
| `02:00–03:00` | `2026-12-16 02:00:00` | `103.00` | `2026-12-16T03:00:00.000Z` | `98.63` | `+4.37` | Sub-hourly QC / averaging boundary |
| `03:00–04:00` | `2026-12-16 03:00:00` | `101.00` | `2026-12-16T04:00:00.000Z` | `104.23` | `-3.23` | Sub-hourly QC / averaging boundary |
| `04:00–05:00` | `2026-12-16 04:00:00` | `92.90` | `2026-12-16T05:00:00.000Z` | `95.27` | `-2.37` | Close agreement |
| `05:00–06:00` | `2026-12-16 05:00:00` | `94.70` | `2026-12-16T06:00:00.000Z` | `93.15` | `+1.55` | Close agreement |
| `06:00–07:00` | `2026-12-16 06:00:00` | `96.80` | `2026-12-16T07:00:00.000Z` | `96.73` | **`+0.07`** | Near-exact match |
| `07:00–08:00` | `2026-12-16 07:00:00` | `108.00` | `2026-12-16T08:00:00.000Z` | `103.83` | `+4.17` | Minor sub-hourly aggregation difference |

---

## 3. Application Errors vs. Legitimate Source Differences

### Confirmed Application Errors
1. **`INDIA_AQ_PORTAL` `+5h30m` timestamp shift (`1,711,401` rows)**: Added `+05:30` to AQMSAT's `.000Z` timestamps that were already IST, shifting diurnal peaks by `5.5` hours.
2. **1-hour period-start vs. period-end misalignment**: `OPENAQ_API_V3` (`period.datetimeFrom`) uses period-start IST, while `AQMSAT_INDIA_AQ_PORTAL` uses period-end IST (`+1h`). Merging both into `air_quality_observations` without normalizing to period-start creates a `1h` lag shift between sources at the same station/city.
3. **CPCB Live (`v1`) sub-index vs. concentration conflation**: `v1 observations` stores CPCB AQI sub-indices (`0–500`), not raw `µg/m³`/`mg/m³` concentrations; comparing `v1` values directly against `v2` OpenAQ/AQMSAT concentrations is apples-to-oranges.
4. **Station naming mismatch across platforms**: E.g. `Anand Vihar, New Delhi - DPCC` (OpenAQ) vs `Anand Vihar, Delhi - DPCC` (AQMSAT); `Indira Colony Vistar, Pali - RSPCB` parsed as `city='Unknown'` in OpenAQ because `Pali` is absent from `CITY_TO_STATE`.

### Legitimate Source Differences
1. **Sub-hourly aggregation & rounding (`±0.1%` to `±5%`)**: CPCB CCR computes 4×15-minute block averages (seen in AQMSAT `.25`/`.50`/`.75` values), whereas OpenAQ aggregates incoming feed points per `datetimeFrom` hour.
2. **Sensor fault suppression**: AQMSAT/CPCB suppressed stuck readings (e.g., Mumbai `Vile Parle West` `987.0` flatline on `2026-05-29` → `None`), whereas OpenAQ preserved raw `987.0` values.
3. **AQMSAT concentration ceiling**: AQMSAT hourly `pm2.5` and `pm10` cap at `1000.0 µg/m³`, while OpenAQ passes uncapped values (`-10000.0` to `10000.0`).
