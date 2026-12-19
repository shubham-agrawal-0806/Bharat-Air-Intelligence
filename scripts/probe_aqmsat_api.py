"""
scripts/probe_aqmsat_api.py
Probe the actual /api/city/days and download endpoints for airquality.aqmsat.com.
Found in downloads.js: '/api/city/days?city=${encodeURIComponent(c.city)}'
"""
import requests, json, re
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Referer": "https://airquality.aqmsat.com/downloads",
}
BASE = "https://airquality.aqmsat.com"
TIMEOUT = 30

def get(path, params=None):
    try:
        r = requests.get(BASE + path, params=params or {}, headers=HEADERS, timeout=TIMEOUT)
        return r.status_code, r.text, r.headers
    except Exception as e:
        return 0, str(e), {}

# 1. Try the discovered /api/city/days endpoint
print("=== /api/city/days ===")
for city in ["Agra", "Delhi", "Mumbai"]:
    status, body, hdrs = get("/api/city/days", {"city": city})
    ct = hdrs.get("Content-Type", "") if isinstance(hdrs, dict) else str(hdrs.get("Content-Type", ""))
    print(f"  city={city}: HTTP {status}, CT={ct[:50]}, size={len(body)}, preview={body[:200]}")

# 2. Try other API endpoints from the portal.js
print("\n=== Additional portal API endpoints ===")
more_endpoints = [
    ("/api/city/aqi", {"city": "Agra"}),
    ("/api/city/daily", {"city": "Agra", "pollutant": "PM2.5"}),
    ("/api/city/monthly", {"city": "Agra", "pollutant": "PM2.5"}),
    ("/api/city/hourly", {"city": "Agra"}),
    ("/api/city/today", {}),
    ("/api/today", {}),
    ("/api/aqi", {"city": "Agra"}),
    ("/api/aqi/Agra", {}),
    ("/api/bulletin", {"city": "Agra"}),
    ("/api/city/bulletin", {"city": "Agra"}),
    ("/api/city/bulletin", {"city": "Agra", "from": "2015-01-01", "to": "2015-12-31"}),
]
for ep, params in more_endpoints:
    status, body, hdrs = get(ep, params)
    ct = hdrs.get("Content-Type", "") if isinstance(hdrs, dict) else ""
    if status == 200:
        print(f"  FOUND {ep}?{params}: HTTP {status}, CT={ct[:40]}, size={len(body)}, preview={body[:200]}")
    else:
        print(f"  {ep}?{params}: HTTP {status}")

# 3. Now scan portal.js for more API patterns
print("\n=== Scanning portal.js for API calls ===")
status, portal_js, _ = get("/assets/js/portal.js?v=ceeede65e9")
if status == 200:
    # Find all fetch/XMLHttpRequest patterns
    fetches = re.findall(r'fetch\([`"\']([^`"\']+)[`"\']', portal_js)
    urls_in_strings = re.findall(r'["\`]/api/[a-zA-Z0-9/_?&=-]{3,80}["\`]', portal_js)
    xhr_opens = re.findall(r'\.open\(["\']GET["\'],\s*["\`]([^"\'`]+)["\`]', portal_js)
    print(f"fetch() calls: {fetches}")
    print(f"API URL strings: {urls_in_strings}")
    print(f"XHR opens: {xhr_opens}")

# Also scan downloads.js more carefully
print("\n=== Scanning downloads.js for fetch/API calls ===")
status, dl_js, _ = get("/assets/js/downloads.js?v=70969afad8")
if status == 200:
    fetches = re.findall(r'fetch\([`"\']([^`"\']+)[`"\']', dl_js)
    fetches_tmpl = re.findall(r'fetch\(`([^`]+)`', dl_js)
    all_api = re.findall(r'["\`](\/?api\/[a-zA-Z0-9/_?&=.-]{3,100})["\`]', dl_js)
    print(f"fetch() literal: {fetches}")
    print(f"fetch() template: {fetches_tmpl}")
    print(f"API patterns: {all_api}")
    # Print relevant section
    api_sections = [(m.start(), m.end()) for m in re.finditer(r'fetch\(', dl_js)]
    for start, end in api_sections[:5]:
        print(f"\n  fetch context: ...{dl_js[max(0,start-20):start+200]}...")

print("\n=== DONE ===")
