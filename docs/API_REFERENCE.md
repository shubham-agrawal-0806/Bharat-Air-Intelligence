# API Reference — Bharat Air Intelligence

## CPCB Data Source

**Base URL:** https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69

**Parameters:**
| Parameter | Description |
|---|---|
| api-key | Your data.gov.in API key |
| format | Always 'json' |
| limit | Records per page (max ~500) |
| offset | Pagination offset |
| filters[state] | Optional state filter |
| filters[city] | Optional city filter |

**Response fields:**
- country, state, city, station
- last_update (source timestamp)
- pollutant_id, pollutant_min, pollutant_max, pollutant_avg, pollutant_unit

## Google Gemini API

**SDK:** google-generativeai  
**Configuration:** GEMINI_API_KEY, GEMINI_MODEL environment variables  
**Default model:** gemini-1.5-flash

The application sends structured prompts containing:
1. System instruction defining the assistant's role and constraints
2. Data context built from actual CPCB observations
3. User question

Gemini is not permitted to invent observations, readings, or station information.
