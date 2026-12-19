# 🌿 Learn My Project — Bharat Air Intelligence

Welcome! This learning guide was created by inspecting the actual source code, SQLite database (`data/datasets/bharat_air.db`), trained ML model files (`models/saved_models/`), and verification reports in your **Bharat Air Intelligence** workspace.

It is written for an absolute beginner—every technical term is explained in plain English in parentheses, and every claim is tied to the exact file, function, or database table that implements it.

---

## 📚 Recommended Reading Order

Read these documents in order from **01** to **15**:

| # | Document | What You Will Learn |
|---|---|---|
| 1 | [01_Project_Overview.md](01_Project_Overview.md) | What Bharat Air Intelligence is, what problem it solves, who uses it, and what happens when you open it. |
| 2 | [02_System_Architecture.md](02_System_Architecture.md) | The big-picture blueprint: how Data Sources, Pipelines, SQLite Database, ML Models, Gemini AI, and Streamlit Dashboard connect. |
| 3 | [03_Dashboard_Guide.md](03_Dashboard_Guide.md) | A complete tour of all **17 pages** in `app.py`, what each page shows, and whether its data is live, historical, calculated, or predicted. |
| 4 | [04_Data_Sources.md](04_Data_Sources.md) | Every external data source (CPCB/data.gov.in, AQMSAT, OpenAQ v3), API endpoints, keys, actual date ranges, and why coverage differs. |
| 5 | [05_Database_Guide.md](05_Database_Guide.md) | How `bharat_air.db` stores **13,515,825** observations across v1 and v2 tables, primary/foreign keys, duplicate prevention, and backups. |
| 6 | [06_Data_Pipeline.md](06_Data_Pipeline.md) | The step-by-step journey of an air-quality reading from a monitoring station to your screen, including retries, checkpoints, and SQLite locking. |
| 7 | [07_Air_Quality_and_AQI.md](07_Air_Quality_and_AQI.md) | Plain-English guide to PM2.5, PM10, µg/m³, AQI breakpoints, and what your app calculates vs. what it displays from CPCB/AQMSAT. |
| 8 | [08_Machine_Learning_Guide.md](08_Machine_Learning_Guide.md) | ML from zero + a **Critical Model Audit** comparing Random Forest, Gradient Boosting, and the persistence baseline bug/fix. |
| 9 | [09_Gemini_Integration.md](09_Gemini_Integration.md) | How the Google Gemini AI Assistant works, what data it sees, what it can/cannot answer, and how it fails safely. |
| 10 | [10_Strengths_Weaknesses_Limitations.md](10_Strengths_Weaknesses_Limitations.md) | An honest engineering assessment of strengths, technical weaknesses, data gaps, ML limits, and security risks (rated Critical–Low). |
| 11 | [11_Technology_Stack.md](11_Technology_Stack.md) | Every library and tool in `requirements.txt`, what it does, where it is used, and how to install and start the app. |
| 12 | [12_Project_Presentation.md](12_Project_Presentation.md) | Ready-to-use pitches (30s, 1m, 3m, 5m) and tailored explanations for non-technical, engineering, data science, and judge audiences. |
| 13 | [13_Interview_Questions_and_Answers.md](13_Interview_Questions_and_Answers.md) | 60+ Q&As across 11 categories, from beginner basics to tough technical defense questions. |
| 14 | [14_Future_Roadmap.md](14_Future_Roadmap.md) | Realistic next steps organized into Essential Fixes, Short-Term, Medium-Term, and Advanced Research. |
| 15 | [15_Verification_and_Evidence.md](15_Verification_and_Evidence.md) | Exact database counts, file paths, and audit findings proving what is Verified, Partially Implemented, or Not Implemented. |

---

## ⚡ Quick Facts Verified in Your Workspace

- **Entry Point:** `app.py` (Streamlit web application with **17 sidebar pages**).
- **Database:** `data/datasets/bharat_air.db` (SQLite in WAL mode) containing:
  - **13,515,825** rows in `air_quality_observations` (v2 historical/unified table)
  - **557,110** rows in `daily_aqi` (official CPCB daily AQI via AQMSAT, `2015-05-01` to `2026-12-16`)
  - **15,794** rows in `observations` (v1 live CPCB table, `2026-12-17`)
  - **1,452** station/aggregate entries in `station_master` across **38** `states` and **362** `cities`
- **Machine Learning:** Two pipelines exist (`models/base_forecaster.py` used by the live UI, and `models/training_pipeline.py` used for batch experiments), plus `models/anomaly_detector.py` (Isolation Forest).
- **AI Assistant:** `integrations/gemini_client.py` + `ai/pollution_assistant.py` using Google Gemini (`gemini-1.5-flash` default).
