# Requirements — Bharat Air Intelligence

## Functional Requirements

### FR-1: Data Collection
- FR-1.1: Connect to CPCB real-time AQI API (data.gov.in)
- FR-1.2: Support pagination for full dataset retrieval
- FR-1.3: Store observations in a persistent local database
- FR-1.4: Detect and skip duplicate records
- FR-1.5: Record source timestamp and retrieval timestamp separately

### FR-2: Data Quality
- FR-2.1: Validate all numeric fields
- FR-2.2: Flag missing, zero, negative, and outlier values
- FR-2.3: Normalise station and pollutant names
- FR-2.4: Preserve original source data alongside quality flags

### FR-3: AQI Calculation
- FR-3.1: Implement CPCB National AQI methodology
- FR-3.2: Calculate sub-indices for available pollutants
- FR-3.3: Identify dominant pollutant
- FR-3.4: Clearly distinguish application-calculated AQI from official CPCB AQI

### FR-4: Analytics
- FR-4.1: City-wise pollution comparison
- FR-4.2: Station-wise detailed analysis
- FR-4.3: Pollutant trend analysis over time
- FR-4.4: Interactive Plotly charts with filters

### FR-5: Machine Learning
- FR-5.1: PM2.5 forecasting using Random Forest
- FR-5.2: PM10 forecasting using Random Forest
- FR-5.3: Anomaly detection using Isolation Forest
- FR-5.4: Chronological train/test splitting
- FR-5.5: Baseline comparison (mean predictor)
- FR-5.6: Clear communication when data is insufficient

### FR-6: Generative AI
- FR-6.1: Gemini-powered conversational pollution assistant
- FR-6.2: Context built from actual collected data
- FR-6.3: City summaries and pollutant explanations
- FR-6.4: Gemini must not invent pollutant readings

### FR-7: User Interface
- FR-7.1: 11-page Streamlit dashboard
- FR-7.2: State/city/station/pollutant filters
- FR-7.3: Downloadable CSV, JSON, and PDF reports
- FR-7.4: System health monitoring

## Non-Functional Requirements
- NFR-1: Application starts in under 10 seconds
- NFR-2: API requests time out in 30 seconds
- NFR-3: No API keys in source code or logs
- NFR-4: Application remains usable when one external API is down
- NFR-5: SQLite database file persists between application restarts
