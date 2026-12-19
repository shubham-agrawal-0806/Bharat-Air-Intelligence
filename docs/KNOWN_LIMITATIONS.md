# Known Limitations — Bharat Air Intelligence

## Data Limitations
1. **No historical archive from CPCB API:** The data.gov.in API provides only the current snapshot of readings. Historical time series must be accumulated by running the application's ingestion process periodically.
2. **Station coverage varies:** Not all Indian cities or stations report all pollutants. AQI calculations may be partial.
3. **Timestamp formats vary:** CPCB source timestamps use multiple formats; the application handles known formats but may mark unrecognised ones.

## ML Limitations
1. **Minimum data requirement:** Forecasting models require at least 60 valid observations. Anomaly detection requires at least 50 observations.
2. **Short time series:** With only a few snapshots, lag features and rolling averages are limited.
3. **Single-step forecasting:** Models predict one reading ahead based on recent features.

## API Limitations
1. **Rate limits:** data.gov.in and Gemini both apply rate limits. The application implements retry with backoff.
2. **Gemini context window:** Very large datasets are summarised before being passed to Gemini.

## AQI Limitations
1. **Partial AQI:** Standard CPCB AQI requires 8 pollutants; many stations report fewer.
2. **Application-calculated vs official:** This AQI is derived by the application and is not the official CPCB-published AQI.
