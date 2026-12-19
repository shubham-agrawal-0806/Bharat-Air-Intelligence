# User Guide — Bharat Air Intelligence

## Getting Started

1. Install the application (see README.md)
2. Configure API keys in .env
3. Run: streamlit run app.py
4. Open http://localhost:8501

## Pages

### 🏠 Overview
- Shows summary metrics and pollution charts
- Click **Collect Fresh Data** to fetch the latest CPCB observations

### 🌬️ Live Air Quality
- Filter by state, city, station, and pollutant
- Shows all current readings with quality flags
- Stale data (older than 2 hours) is highlighted

### 🏙️ City Comparison
- Select multiple cities and a pollutant
- View horizontal bar charts, heat maps, and station rankings

### 📡 Station Analysis
- Select a city and station
- View AQI gauge, pollutant profile, radar chart, and time series

### 🧪 Pollutant Analysis
- Select a pollutant and optional city filter
- View summary stats, bar chart, box plot, trend chart, daily summary

### 🌡️ AQI Analysis
- Select a city to view the calculated AQI gauge
- Shows sub-indices per pollutant and category reference

### 🤖 AI Assistant
- Ask any pollution question in natural language
- Select a city context for location-specific answers
- Use Quick AI Actions for instant city summaries or pollutant explanations

### 🔮 Forecasting
- Train PM2.5 / PM10 models using collected data
- View model metrics (MAE, RMSE, R²)
- Generate a prediction for a selected city and pollutant

### 🔍 Anomaly Detection
- Run Isolation Forest on the collected dataset
- View flagged anomalous observations and scatter plot

### 📄 Reports & Export
- Download CSV or JSON for any filter combination
- Generate and download a PDF city report

### ⚙️ System Health
- Run a full health check on CPCB API, Gemini, and the database
- View recent ingestion log and configuration

## Data Quality Flags
- 🟢 valid — normal reading
- ⚪ zero — zero concentration (may be valid)
- 🟡 suspected_outlier — statistically unusual (preserved, not removed)
- ❌ missing — no value available
- 🔴 negative — invalid negative concentration
