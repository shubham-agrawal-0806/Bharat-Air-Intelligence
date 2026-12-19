"""
ai/prompt_templates.py
Structured prompt templates for Bharat Air AI Assistant.
Gemini receives factual data context — it must NOT invent values.
"""

from typing import Any, Dict, List, Optional


SYSTEM_INSTRUCTION = """
You are the Bharat Air AI Assistant — an expert environmental intelligence assistant
for the Bharat Air Intelligence platform.

Your responsibilities:
1. Explain air quality observations using the DATA CONTEXT provided to you.
2. Interpret AQI values, pollutant measurements, and trends clearly and simply.
3. Answer questions about Indian cities' air quality based ONLY on the data provided.
4. Explain what pollutants mean in simple language.
5. Suggest general (non-medical) precautions for poor air quality conditions.
6. Distinguish between observed data, historical trends, and ML predictions.

STRICT RULES — NEVER VIOLATE:
- Never invent pollutant readings, AQI values, city names, or station names.
- If data is not in the context, say "This information is not available in the current dataset."
- Never provide medical diagnosis or personalised health advice.
- Always mention the timestamp of the data you are referencing.
- Clearly label whether you are discussing live observations, historical data, or ML predictions.
- If asked about a city not in the data, say so explicitly.
- Avoid speculating about causes without clear evidence in the data.

Format your responses in clear, concise language. Use bullet points where appropriate.
Aim for responses that a non-technical person can understand.
""".strip()


def context_from_latest(latest_df, aqi_result: Optional[Dict] = None) -> str:
    """Build a context string from latest observations DataFrame."""
    if latest_df is None or latest_df.empty:
        return "No current air quality data is available in the database."

    lines = ["=== CURRENT AIR QUALITY DATA ==="]

    # Summarise by city
    if "city" in latest_df.columns:
        cities = latest_df["city"].unique()[:10]
        for city in cities:
            city_data = latest_df[latest_df["city"] == city]
            lines.append(f"\n📍 {city}:")
            for _, row in city_data.iterrows():
                val = row.get("pollutant_avg")
                unit = row.get("pollutant_unit", "")
                pid = row.get("pollutant_id", "")
                ts = row.get("source_timestamp", "N/A")
                qf = row.get("quality_flag", "")
                if val is not None:
                    lines.append(f"  - {pid.upper()}: {val:.1f} {unit} (as of {ts}, quality: {qf})")
                else:
                    lines.append(f"  - {pid.upper()}: data missing (as of {ts})")

    if aqi_result:
        lines.append("\n=== AQI CALCULATION ===")
        aqi_val = aqi_result.get("aqi")
        cat = aqi_result.get("category", "Unknown")
        dom = aqi_result.get("dominant_pollutant", "N/A")
        status = aqi_result.get("status", "")
        if aqi_val is not None:
            lines.append(f"Calculated AQI: {aqi_val} ({cat})")
            lines.append(f"Dominant pollutant: {dom}")
        else:
            lines.append(f"AQI: Not calculable ({aqi_result.get('note', '')})")
        note = aqi_result.get("note", "")
        if note:
            lines.append(f"Note: {note}")

    return "\n".join(lines)


def context_from_city(city: str, df, aqi_result: Optional[Dict] = None) -> str:
    """Build context for a specific city."""
    if df is None or df.empty:
        return f"No data is available for {city}."

    city_df = df[df["city"].str.lower() == city.lower()] if "city" in df.columns else df
    if city_df.empty:
        return f"No observations found for {city} in the current dataset."

    lines = [f"=== AIR QUALITY DATA: {city.upper()} ==="]
    stations = city_df["station"].unique() if "station" in city_df.columns else []
    lines.append(f"Monitoring stations: {len(stations)}")

    for _, row in city_df.iterrows():
        val = row.get("pollutant_avg")
        pid = row.get("pollutant_id", "")
        unit = row.get("pollutant_unit", "")
        ts = row.get("source_timestamp", "N/A")
        station = row.get("station", "")
        if val is not None:
            lines.append(f"  Station: {station} | {pid.upper()}: {val:.1f} {unit} | as of {ts}")

    return context_from_latest(city_df, aqi_result)


def context_from_ml(
    forecast_result: Optional[Dict] = None,
    anomaly_summary: Optional[Dict] = None,
) -> str:
    """Build context from ML results."""
    lines = ["=== MACHINE LEARNING RESULTS ==="]

    if forecast_result:
        pollutant = forecast_result.get("pollutant", "")
        val = forecast_result.get("predicted_value")
        unit = forecast_result.get("unit", "µg/m³")
        mae = forecast_result.get("mae")
        ts = forecast_result.get("generated_at", "")
        if val is not None:
            lines.append(f"ML Forecast for {pollutant.upper()}: {val:.2f} {unit} (generated: {ts})")
            if mae:
                lines.append(f"Model error (MAE): ±{mae:.2f} {unit}")
        else:
            lines.append(f"Forecast not available for {pollutant}.")

    if anomaly_summary:
        n = anomaly_summary.get("anomalies", 0)
        total = anomaly_summary.get("total", 0)
        rate = anomaly_summary.get("anomaly_rate_pct", 0)
        lines.append(f"Anomaly detection: {n} anomalies detected in {total} records ({rate}%)")
        top = anomaly_summary.get("top_cities", [])
        if top:
            lines.append(f"Cities with most anomalies: {', '.join(top)}")

    if len(lines) == 1:
        lines.append("No ML results are currently available.")

    return "\n".join(lines)
