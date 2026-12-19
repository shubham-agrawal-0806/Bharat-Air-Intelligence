# Project Demonstration Guide — Bharat Air Intelligence

## Demonstration Workflow

### Step 1: Start the Application
`
streamlit run app.py
`
Open http://localhost:8501

### Step 2: Check System Health
- Navigate to **⚙️ System Health**
- Click **Run Full Health Check**
- Verify CPCB API and Gemini API connectivity

### Step 3: Collect Real Data
- Navigate to **🏠 Overview**
- Click **Collect Fresh Data**
- Observe: records fetched, new records stored, duplicate count

### Step 4: Explore Live Air Quality
- Navigate to **🌬️ Live Air Quality**
- Filter by a state (e.g., Delhi)
- Observe readings per station with quality flags

### Step 5: AQI Analysis
- Navigate to **🌡️ AQI Analysis**
- Select a city with available data
- Show AQI gauge, category, and sub-indices

### Step 6: City Comparison
- Navigate to **🏙️ City Comparison**
- Select multiple cities
- Show the city comparison bar chart and heat map

### Step 7: Station Analysis
- Navigate to **📡 Station Analysis**
- Select a city and station
- Show pollutant profile and time series

### Step 8: AI Assistant
- Navigate to **🤖 AI Assistant**
- Ask: "What is the current air quality in Delhi?"
- Ask: "Explain PM2.5 in simple language"
- Use Quick Actions to generate a city summary

### Step 9: Anomaly Detection
- Navigate to **🔍 Anomaly Detection**
- Select a pollutant
- Click **Run Anomaly Detection**
- Show flagged observations

### Step 10: Forecasting
- Navigate to **🔮 Forecasting**
- Attempt to train PM2.5 model
- If data is insufficient, observe the informative message
- If sufficient, show MAE/RMSE/R² metrics

### Step 11: Reports
- Navigate to **📄 Reports & Export**
- Download a CSV export
- Generate a PDF city report
- Download and open the PDF

## Notes
- ML forecasting requires at least 60 valid observations of the target pollutant.
- Run data collection periodically to build historical time series.
