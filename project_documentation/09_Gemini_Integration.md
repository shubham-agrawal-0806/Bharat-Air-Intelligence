# 09 — Gemini AI Integration

## What Gemini Does in This Application

**Google Gemini** (`google-generativeai` SDK, configured with `GEMINI_MODEL="gemini-1.5-flash"` by default) acts as a **plain-English explainer and Q&A assistant** on the **🤖 AI Assistant** page (`dashboard/ai_assistant.py`).

**Crucial Distinction:**
- Gemini **does NOT measure** air quality.
- Gemini **does NOT generate** forecasts or sensor readings.
- It **reads a text summary** of your database's latest readings and translates them into human-friendly explanations and health advice.

---

## How the Integration Works (`integrations/gemini_client.py` + `ai/pollution_assistant.py`)

1. **User asks a question** on `dashboard/ai_assistant.py` (or clicks **Generate City Summary** / **Explain Pollutant**).
2. **Context Building (`ai/pollution_assistant.py` → `ask()`):**
   - Calls `get_latest_per_station()` from `data/storage.py` (which queries the **v1 `observations` table**, not the 13.5M v2 table).
   - Formats the latest city/station readings into a text block using `ai/prompt_templates.py` (`context_from_city()` or `context_from_latest()`).
   - Attaches `SYSTEM_INSTRUCTION` telling Gemini to use only the provided facts and never invent readings.
3. **API Call (`integrations/gemini_client.py` → `GeminiClient.generate()`):**
   - Sends the prompt + context to Google's Gemini API with `temperature=0.3` (low creativity, more factual) and `max_output_tokens=2048`.
   - Retries up to 3 times on transient errors.

---

## What It Can and Cannot Answer

| Question Type | Can Answer Reliably? | Why |
|---|---|---|
| "What is the latest air quality in Delhi?" | **Yes** (if v1 `observations` has recent Delhi data) | Grounded in `get_latest_per_station()` |
| "Explain what PM2.5 is and health precautions" | **Yes** | General scientific knowledge + `SYSTEM_INSTRUCTION` |
| "What was Delhi's PM2.5 in November 2019?" | **NO** | `ask()` only sends **latest v1 snapshots**, not the 13.5M v2 historical table |
| "What will PM2.5 be in 3 hours?" | **Only if `forecast_result` is passed** | In `dashboard/ai_assistant.py`, `ask(prompt, city_filter=city_filter)` does **not** pass `include_ml=True` |

---

## What Happens If the Gemini API Fails?

- If `GEMINI_API_KEY` is missing, `dashboard/ai_assistant.py` displays a clear warning and disables chat, while the rest of the 16 dashboard pages continue working normally.
- If Google's API times out or hits a quota limit, `GeminiClient.generate()` catches the exception and returns a safe user-friendly error string instead of crashing Streamlit.
