"""
scripts/probe_aqmsat_full.py
Now that we know /api/city/days works, find all data endpoints.
Probe: daily pollutants, hourly data, station-level data.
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

# 1. Sample /api/city/days for Agra (from 2015)
print("=== Sample: Agra daily AQI from /api/city/days ===")
status, body = get("/api/city/days", {"city": "Agra"})
data = json.loads(body)
days = data.get("days", [])
print(f"City: {data.get('city')}, State: {data.get('state')}")
print(f"Total days: {len(days)}")
print(f"First 5 days: {days[:5]}")
print(f"Last 5 days: {days[-5:]}")
print(f"Day format: [date, aqi, category, dominant_pollutant, ?]")

# 2. Sample /api/city/monthly for Agra PM2.5
print("\n=== /api/city/monthly for Agra PM2.5 ===")
status, body = get("/api/city/monthly", {"city": "Agra", "pollutant": "PM2.5"})
print(f"HTTP {status}, size={len(body)}, preview={body[:400]}")

# 3. Try all SETS from downloads.js: aqi, daily, monthly, hourly, today
print("\n=== Probing download dataset types ===")
# Try what the JS calls for 'aqi' set - appears to be /api/city/days
# Try 'daily' set - daily pollutant averages
for city in ["Agra", "Delhi"]:
    for pol in ["PM2.5", "PM10", "NO2", "SO2", "CO", "O3"]:
        status, body = get("/api/city/daily", {"city": city, "pollutant": pol})
        if status == 200:
            print(f"  FOUND /api/city/daily?city={city}&pollutant={pol}: size={len(body)}, preview={body[:150]}")
        # Also try with underscore
        pol2 = pol.replace(".", "").replace("2.5", "25")
        status2, body2 = get(f"/api/city/daily/{pol2}", {"city": city})
        if status2 == 200:
            print(f"  FOUND /api/city/daily/{pol2}?city={city}: size={len(body2)}, preview={body2[:150]}")

# 4. Scan city-report and hourly JS
print("\n=== Scanning city-report page for JS APIs ===")
pages = ["/city-report", "/hourly", "/national", "/compare"]
for page in pages:
    r_status, r_body = get(page)
    if r_status == 200:
        js_srcs = re.findall(r'<script[^>]+src=["\']([^"\']+\.js[^"\']*)["\']', r_body)
        print(f"\n  {page}: {len(js_srcs)} JS bundles: {js_srcs}")
        for src in js_srcs:
            if src in [
                "/assets/js/theme-init.js?v=ed069b54e6",
                "/assets/js/portal.js?v=ceeede65e9",
                "/assets/js/i18n.js?v=b8b06c8cc6",
            ]:
                continue
            full = src if src.startswith("http") else BASE + src
            js_status, js_body = get(full.replace(BASE, ""))
            if js_status == 200:
                # Find API calls
                api_patterns = re.findall(r'["\`](/api/[a-zA-Z0-9/_?&=.-]{3,80})["\`]', js_body)
                fetch_tmpl = re.findall(r'fetch\(`([^`]+)`', js_body)
                if api_patterns or fetch_tmpl:
                    print(f"    Bundle {src[-40:]}:")
                    for p in set(api_patterns + fetch_tmpl):
                        print(f"      {p}")

# 5. Full city list from API - print states covered
print("\n=== Full city list from /api/cities ===")
status, body = get("/api/cities")
all_cities = json.loads(body).get("cities", [])
states = {}
for c in all_cities:
    state = c.get("state", "Unknown")
    if state not in states:
        states[state] = []
    states[state].append(c.get("city"))
print(f"Total cities: {len(all_cities)}")
print(f"Total states: {len(states)}")
# Cities with data from 2015
old_cities = [c for c in all_cities if c.get("bulletin", {}).get("from", "9999") <= "2015-12-31"]
print(f"Cities with data from 2015 or earlier: {len(old_cities)}")
print("States covered:")
for state, cities in sorted(states.items()):
    print(f"  {state}: {len(cities)} cities")

print("\n=== DONE ===")
