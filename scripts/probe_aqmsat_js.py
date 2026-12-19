"""
scripts/probe_aqmsat_js.py
Scan JS bundles for API endpoint patterns in airquality.aqmsat.com
and probe Agra (data from 2015-05-01) with correct city-name format.
"""
import requests, json, re
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "*/*",
    "Referer": "https://airquality.aqmsat.com/",
}
BASE = "https://airquality.aqmsat.com"
TIMEOUT = 30

def get(url, headers=None):
    h = dict(HEADERS)
    if headers:
        h.update(headers)
    try:
        r = requests.get(url, headers=h, timeout=TIMEOUT)
        return r.status_code, r.text
    except Exception as e:
        return 0, str(e)

# Scan downloads JS
r = requests.get(BASE + "/downloads", headers=HEADERS, timeout=TIMEOUT)
js_srcs = re.findall(r'<script[^>]+src=["\']([^"\']+\.js[^"\']*)["\']', r.text)
print(f"Found {len(js_srcs)} JS bundles on /downloads")

all_api_patterns = set()
for src in js_srcs:
    full = src if src.startswith("http") else BASE + src
    print(f"\nScanning: {src[-60:]}")
    status, js_body = get(full)
    if status != 200:
        print(f"  Failed: HTTP {status}")
        continue
    
    # Extract string literals that look like API paths
    patterns = re.findall(r'["\`](/[a-zA-Z][a-zA-Z0-9/_.-]{2,60})["\`]', js_body)
    api_like = [p for p in patterns if any(kw in p.lower() for kw in
                ['api', 'data', 'download', 'export', 'csv', 'bulletin',
                 'station', 'city', 'report', 'aqi', 'pollutant', 'hourly', 'daily'])]
    for p in sorted(set(api_like)):
        all_api_patterns.add(p)
    print(f"  API-like patterns ({len(api_like)}): {list(set(api_like))[:10]}")

print(f"\n\nAll API patterns found ({len(all_api_patterns)}):")
for p in sorted(all_api_patterns):
    print(f"  {p}")

# Try each discovered pattern
print("\n\nProbing discovered patterns:")
for path in sorted(all_api_patterns):
    if '{' in path or '$' in path:
        continue  # skip template literals
    status, body = get(BASE + path)
    if status == 200 and len(body) > 50:
        print(f"  FOUND {path}: HTTP {status}, size={len(body)}, preview={body[:120]}")

# Try city-specific with exact city name from API
print("\n\nProbing with exact city names from /api/cities:")
cities_to_test = ["Agra", "Delhi", "Mumbai", "Bangalore", "Chennai"]
patterns_to_try = [
    "/api/bulletin/{city}",
    "/api/aqi/{city}",
    "/api/hourly/{city}",
    "/api/daily/{city}",
    "/api/report/{city}",
    "/bulletin/{city}",
    "/downloads/{city}",
    "/api/city/{city}/data",
    "/api/city/{city}/download",
    "/api/city/{city}/daily",
    "/api/city/{city}/hourly",
    "/api/city/{city}/bulletin",
    "/api/{city}/data",
    "/api/{city}/daily",
    "/api/{city}/hourly",
    "/api/{city}/aqi",
]
for city in cities_to_test[:2]:
    for pat in patterns_to_try:
        path = pat.replace("{city}", city).replace("{city}", city.lower())
        status, body = get(BASE + path)
        if status == 200:
            print(f"  FOUND {path}: HTTP {status}, size={len(body)}, preview={body[:150]}")
        else:
            pass  # don't print 404s

# Also try with query params
print("\n\nProbing /api/cities with more params:")
for city in ["Agra", "Delhi"]:
    for endpoint in ["/api/cities", "/api/data"]:
        for city_param in ["city", "name", "q"]:
            status, body = get(f"{BASE}{endpoint}?{city_param}={city}")
            if status == 200 and body != "[]" and "error" not in body[:50].lower():
                print(f"  FOUND {endpoint}?{city_param}={city}: HTTP {status}, size={len(body)}, preview={body[:200]}")

print("\n=== DONE ===")
