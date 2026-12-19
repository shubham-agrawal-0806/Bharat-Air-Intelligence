# Project Scope — Bharat Air Intelligence

## In Scope
- CPCB real-time air quality data via data.gov.in API
- SQLite-based local data storage and historical accumulation
- CPCB National AQI calculation
- PM2.5 and PM10 machine learning forecasting
- Isolation Forest anomaly detection
- Google Gemini AI conversational assistant
- Streamlit multi-page dashboard
- CSV, JSON, and PDF export
- Python-based local deployment

## Out of Scope
- IMD weather data
- MOSDAC or other government portals
- Real-time streaming (data is polled, not streamed)
- Production cloud deployment
- Mobile application
- User authentication and multi-tenancy
- Multiple language support

## Assumptions
- User has a valid data.gov.in API key
- User has a valid Google Gemini API key
- Application runs locally on a development computer
- Internet connectivity is available for API calls
- Python 3.10+ is installed

## Limitations
- CPCB API provides current readings; historical data builds up over time
- ML forecasting requires at least 60 valid observations
- Gemini assistant limited by API quota and context window
- AQI may be partial if not all standard pollutants are reported
