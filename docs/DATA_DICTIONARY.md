# Data Dictionary — Bharat Air Intelligence

## Table: observations
| Column | Type | Description |
|---|---|---|
| id | INTEGER | Primary key |
| station_id | INTEGER | FK to stations |
| pollutant_id | TEXT | Normalised pollutant ID (e.g. 'pm2.5') |
| pollutant_raw | TEXT | Original pollutant identifier from API |
| pollutant_min | REAL | Minimum observed concentration |
| pollutant_max | REAL | Maximum observed concentration |
| pollutant_avg | REAL | Average observed concentration |
| pollutant_unit | TEXT | Unit of measurement (e.g. 'µg/m³') |
| source_timestamp | TEXT | Timestamp from CPCB source |
| retrieval_timestamp | TEXT | UTC timestamp when our app fetched the record |
| data_source | TEXT | Always 'CPCB' |
| quality_flag | TEXT | valid / missing / zero / suspected_outlier / negative / invalid |
| batch_id | INTEGER | FK to api_retrieval_log |

## Table: stations
| Column | Type | Description |
|---|---|---|
| id | INTEGER | Primary key |
| location_id | INTEGER | FK to locations |
| station_name | TEXT | Normalised station name |
| station_raw | TEXT | Original station name from API |

## Table: locations
| Column | Type | Description |
|---|---|---|
| id | INTEGER | Primary key |
| country | TEXT | Always 'India' |
| state | TEXT | State name (title-cased) |
| city | TEXT | City name (title-cased) |

## Quality Flags
| Flag | Meaning |
|---|---|
| valid | Numeric, in expected range |
| missing | No value provided |
| zero | Zero concentration |
| negative | Negative value (physically impossible) |
| suspected_outlier | Statistically extreme value (> 5× 95th percentile) |
| invalid | Could not be parsed |
| inconsistent | min > avg or avg > max |
