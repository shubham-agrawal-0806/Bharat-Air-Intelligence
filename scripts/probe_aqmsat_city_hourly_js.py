"""
scripts/probe_aqmsat_city_hourly_js.py
Scan city.js, hourly.js, city-stations.js for API endpoint patterns.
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

def get(path):
    try:
        r = requests.get(BASE + path, headers=HEADERS, timeout=TIMEOUT)
        return r.status_code, r.text
    except Exception as e:
        return 0, str(e)

bundles_to_scan = [
    "/assets/js/city.js?v=4e85a749c0",
    "/assets/js/city-stations.js?v=a74ba1a39e",
    "/assets/js/hourly.js?v=c040309c48",
    "/assets/js/national.js?v=8aa1cd0d3b",
    "/assets/js/compare.js?v=93d073f437",
]

for bundle in bundles_to_scan:
    print(f"\n{'='*60}")
    print(f"Bundle: {bundle}")
    status, body = get(bundle)
    print(f"HTTP {status}, size={len(body)}")
    if status != 200:
        continue

    # Find API patterns
    patterns = set()
    # Template literals
    tmpl = re.findall(r'`([^`]*\/api\/[^`]*)`', body)
    for t in tmpl:
        patterns.add(t)
    # String literals
    strs = re.findall(r'["\']([^"\']*\/api\/[^"\']{3,80})["\']', body)
    for s in strs:
        patterns.add(s)
    # fetch() calls
    fetches = re.findall(r'fetch\((`[^`]+`|["\'][^"\']+["\'])', body)
    for f in fetches:
        patterns.add(f.strip('`\'"'))

    print(f"API patterns found ({len(patterns)}):")
    for p in sorted(patterns):
        print(f"  {p}")

    # Also print any URLs with 'download', 'csv', 'export'
    dl_patterns = [p for p in patterns if any(k in p.lower() for k in ['download', 'csv', 'export', 'hourly', 'station', 'pollutant'])]
    if dl_patterns:
        print(f"\nDownload/data patterns:")
        for p in dl_patterns:
            print(f"  {p}")

# Now probe the most promising patterns
print("\n\n=== Probing city-related endpoints ===")
city_endpoints = [
    ("/api/city", {"city": "Delhi"}),
    ("/api/city/Delhi", {}),
    ("/api/city/data", {"city": "Delhi"}),
    ("/api/city/pollutants", {"city": "Delhi"}),
    ("/api/city/stations", {"city": "Delhi"}),
    ("/api/stations", {"city": "Delhi"}),
    ("/api/city/days", {"city": "Delhi"}),  # already confirmed
    ("/api/city/months", {"city": "Delhi", "pollutant": "PM2.5"}),
    ("/api/city/months", {"city": "Delhi"}),
    ("/api/city/pollutant/daily", {"city": "Delhi", "pollutant": "PM2.5"}),
    ("/api/city/pollutant/daily", {"city": "Delhi", "pollutant": "PM2.5", "from": "2015-01-01", "to": "2015-12-31"}),
    ("/api/data/daily", {"city": "Delhi", "pollutant": "PM2.5"}),
    ("/api/data/daily", {"city": "Delhi", "pollutant": "PM2.5", "from": "2015-01-01", "to": "2015-12-31"}),
    ("/api/hourly", {"city": "Delhi"}),
    ("/api/hourly/stations", {"city": "Delhi"}),
]
for ep, params in city_endpoints:
    try:
        r = requests.get(BASE + ep, params=params, headers=HEADERS, timeout=15)
        if r.status_code == 200 and len(r.text) > 50:
            print(f"  FOUND {ep}?{params}: HTTP {r.status_code}, size={len(r.text)}, preview={r.text[:200]}")
        else:
            print(f"  {ep}?{params}: HTTP {r.status_code}")
    except Exception as e:
        print(f"  {ep}: ERROR {e}")

print("\n=== DONE ===")
