# 11 — Technology Stack

## Core Technologies Used in Bharat Air Intelligence

| Technology | What It Is | Why It Is Used | Where Used in Your Project |
|---|---|---|---|
| **Python 3.10+** | General-purpose programming language | Rich ecosystem for data science, APIs, and ML | Entire codebase (`.venv\Scripts\python.exe`) |
| **Streamlit (`>=1.35.0`)** | Python framework that turns scripts into interactive web apps | Builds the 17-page UI without writing HTML/CSS/JS from scratch | `app.py`, `dashboard/*.py` |
| **SQLite (`sqlite3`)** | Serverless, single-file relational SQL database | Stores 13.5M+ rows locally with zero database server setup | `data/datasets/bharat_air.db`, `database/database.py`, `database_v2.py` |
| **Pandas (`>=2.1.0`)** | Table/DataFrame manipulation library | Cleans, filters, groups, and aligns time-series data | `data/cleaning.py`, `data/storage.py`, `models/data_preparation.py` |
| **NumPy (`>=1.26.0`)** | Fast numerical array math library | Powers cyclical time features (`sin`/`cos`) and array operations | `models/training_pipeline.py`, `data/quality_engine.py` |
| **Scikit-learn (`>=1.4.0`)** | Machine learning library | Trains Random Forest, HistGradientBoosting, and Isolation Forest models | `models/base_forecaster.py`, `training_pipeline.py`, `anomaly_detector.py` |
| **Joblib (`>=1.3.0`)** | Fast Python object serializer | Saves and loads trained `.joblib` ML models to/from disk | `models/model_registry.py`, `models/saved_models/*.joblib` |
| **Plotly (`>=5.20.0`)** | Interactive charting and mapping library | Renders India station maps, line charts, heatmaps, and AQI gauges | `dashboard/*.py`, `analytics/*.py` |
| **Requests (`>=2.31.0`)** | HTTP client library | Fetches JSON data from CPCB, AQMSAT, and OpenAQ APIs | `integrations/cpcb_client.py`, `aqmsat_client.py`, `openaq_client.py` |
| **Google Gemini (`google-generativeai>=0.7.0`)** | Large Language Model (LLM) SDK | Powers the plain-English AI Assistant and city summaries | `integrations/gemini_client.py`, `ai/pollution_assistant.py` |
| **python-dotenv (`>=1.0.0`)** | Environment variable loader | Reads API keys safely from `.env` | `config/settings.py` |
| **ReportLab (`>=4.1.0`)** | PDF generation library | Creates downloadable PDF city pollution reports | `dashboard/reports.py` |
| **Pytest (`>=8.0.0`)** | Automated testing framework | Verifies AQI math, DB ops, validation, and ML pipelines | `tests/test_*.py` |

---

## How to Install & Start the Project

1. **Install dependencies (inside virtual environment):**
   ```powershell
   .\.venv\Scripts\pip install -r requirements.txt
   ```
2. **Configure `.env`:** Copy `.env.example` to `.env` and add `DATA_GOV_API_KEY`, `OPENAQ_API_KEY`, and `GEMINI_API_KEY`.
3. **Start the dashboard:**
   ```powershell
   .\.venv\Scripts\streamlit run app.py
   ```
   This opens `http://localhost:8501` in your browser.
