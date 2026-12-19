"""
scripts/probe_aqmsat_confirmed.py
Probe all confirmed working endpoints and extract sample data.

Confirmed working:
- /api/cities               → list of 342 cities with bulletin dates
- /api/city/days?city=X     → daily AQI from 2015-05-01
- /api/city/monthly?city=X&pollutant=P → monthly pollutant averages
- /api/city/levels?city=X&pollutant=P&window=W → pollutant level stats
- /api/hourly/raw?state=S&city=C&pollutant=P&station=...&from=&to= → hourly station data
- /api/city/stations?city=X&from=&to= → station data for a date range
- /api/hourly/stations?state=S&city=C → hourly stations list
- /api/hourly/meta          → metadata
"""
import requests, json, re
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Referer": "https://airquality.aqmsat.com/",
}
BASE = "https://airquality.aqmsat.com"
TIMEOUT = 30

def get(path, params=None):
    try:
        r = requests.get(BASE + path, params=params or {}, headers=HEADERS, timeout=TIMEOUT)
        return r.status_code, r.text
    except Exception as e:
        return 0, str(e)

# 1. /api/city/monthly - sample all pollutants for Agra
print("=== /api/city/monthly (all pollutants) ===")
for pol in ["PM2.5", "PM10", "NO2", "SO2", "CO", "O3"]:
    status, body = get("/api/city/monthly", {"city": "Agra", "pollutant": pol})
    if status == 200:
        d = json.loads(body)
        months = d.get("months", [])
        vals = d.get("values", [])
        print(f"  {pol}: {len(months)} months, from={months[0] if months else '?'} to={months[-1] if months else '?'}")
        print(f"    Sample months/values: {list(zip(months[:3], vals[:3]))}")
    else:
        print(f"  {pol}: HTTP {status}")

# 2. /api/city/levels - what does this return?
print("\n=== /api/city/levels ===")
for win in ["1d", "7d", "30d", "1y", "all"]:
    status, body = get("/api/city/levels", {"city": "Delhi", "pollutant": "PM2.5", "window": win})
    if status == 200:
        print(f"  window={win}: HTTP {status}, size={len(body)}, preview={body[:200]}")
    else:
        print(f"  window={win}: HTTP {status}")

# 3. /api/hourly/raw - KEY endpoint for station-level hourly data
print("\n=== /api/hourly/raw (station-level hourly data) ===")
# Need: state, city, pollutant, station, from, to
# First get stations list
status, body = get("/api/hourly/stations", {"state": "Delhi", "city": "Delhi"})
print(f"  /api/hourly/stations?state=Delhi&city=Delhi: HTTP {status}, size={len(body)}, preview={body[:400]}")

# Try with just city
status, body = get("/api/hourly/stations", {"city": "Delhi"})
print(f"  /api/hourly/stations?city=Delhi: HTTP {status}, size={len(body)}, preview={body[:400]}")

# Try the raw endpoint
for station in ["City Average", "Anand Vihar, Delhi", "ITO, Delhi"]:
    status, body = get("/api/hourly/raw", {
        "state": "Delhi",
        "city": "Delhi",
        "pollutant": "PM2.5",
        "station": station,
        "from": "2024-01-01",
        "to": "2024-01-07",
    })
    print(f"  station={station}: HTTP {status}, size={len(body)}, preview={body[:300]}")

# 4. /api/city/stations (city-stations.js endpoint)
print("\n=== /api/city/stations ===")
for city in ["Delhi", "Agra", "Mumbai"]:
    status, body = get("/api/city/stations", {
        "city": city,
        "from": "2024-01-01",
        "to": "2024-01-31",
    })
    print(f"  city={city}: HTTP {status}, size={len(body)}, preview={body[:300]}")

# 5. /api/hourly/meta
print("\n=== /api/hourly/meta ===")
status, body = get("/api/hourly/meta")
print(f"  HTTP {status}, size={len(body)}, preview={body[:400]}")

# 6. /api/fest (festival data - not needed but interesting)
print("\n=== /api/fest ===")
status, body = get("/api/fest")
print(f"  HTTP {status}, size={len(body)}, preview={body[:200]}")

print("\n=== DONE ===")
