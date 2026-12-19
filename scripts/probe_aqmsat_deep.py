"""
scripts/probe_aqmsat_deep.py
Deep exploration of airquality.aqmsat.com API endpoints.
Found: /api/cities returns city list with bulletin dates.
"""
import requests, json, re
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Referer": "https://airquality.aqmsat.com/",
}
TIMEOUT = 20
BASE = "https://airquality.aqmsat.com"

def get(path, params=None):
    try:
        r = requests.get(BASE + path, params=params or {}, headers=HEADERS, timeout=TIMEOUT)
        return r.status_code, r.text
    except Exception as e:
        return 0, str(e)

# 1. Get full city list
print("=== /api/cities ===")
status, body = get("/api/cities")
print(f"HTTP {status}, size={len(body)}")
if status == 200:
    data = json.loads(body)
    cities = data.get("cities", [])
    print(f"Total cities: {len(cities)}")
    for c in cities[:5]:
        print(f"  {c}")
    # Save first city name for further probing
    if cities:
        sample_city = cities[0].get("city", "").lower().replace(" ", "-")
        sample_city_raw = cities[0].get("city", "")
        bulletin_from = cities[0].get("bulletin", {}).get("from", "")
        bulletin_to = cities[0].get("bulletin", {}).get("to", "")
        print(f"\nSample city: {sample_city_raw} (bulletin: {bulletin_from} → {bulletin_to})")

# 2. Try city-specific endpoints
print("\n=== City-specific endpoint attempts ===")
city_slugs = ["delhi", "mumbai", "new-delhi", "agartala"]
for slug in city_slugs:
    for ep in [f"/api/city/{slug}", f"/api/{slug}", f"/city/{slug}/data", f"/api/data/{slug}"]:
        status, body = get(ep)
        if status == 200:
            print(f"  FOUND: {ep} → HTTP {status}, size={len(body)}, preview={body[:120]}")
        else:
            print(f"  {ep}: HTTP {status}")

# 3. Try the downloads page as JSON/API
print("\n=== Downloads endpoint attempts ===")
for ep in [
    "/api/downloads",
    "/api/download/delhi",
    "/api/report/delhi",
    "/api/aqi/delhi",
    "/api/pollutants",
    "/api/pollutants/delhi",
    "/api/city/agartala",
    "/api/city/Delhi",
    "/api/city/delhi",
    "/api/bulletin/delhi",
    "/api/data",
    "/api/historical",
    "/api/stations",
]:
    status, body = get(ep)
    ct_indicator = "json" if body.strip().startswith("{") or body.strip().startswith("[") else "html"
    if status == 200:
        print(f"  FOUND {ep}: HTTP {status} ({ct_indicator}), preview={body[:150]}")
    else:
        print(f"  {ep}: HTTP {status}")

# 4. Inspect the downloads page HTML for JS bundle URLs with API calls
print("\n=== Downloads page JS bundle scan ===")
r = requests.get(BASE + "/downloads", headers=HEADERS, timeout=TIMEOUT)
# Find all JS bundle references
js_urls = re.findall(r'src=["\']([^"\']*\.js[^"\']*)["\']', r.text)
print(f"JS bundles: {len(js_urls)}")
for js_url in js_urls[:5]:
    full = js_url if js_url.startswith("http") else BASE + js_url
    try:
        jr = requests.get(full, headers=HEADERS, timeout=15)
        # Search for API endpoint patterns in the bundle
        api_hits = re.findall(r'["\`]/api/[a-zA-Z0-9/_-]{3,50}["\`]', jr.text)
        fetch_hits = re.findall(r'fetch\(["\`]([^"\'`]+)["\`]', jr.text)
        if api_hits or fetch_hits:
            print(f"  Bundle {js_url[-40:]}:")
            for h in set(api_hits + fetch_hits)[:8]:
                print(f"    {h}")
    except Exception as e:
        print(f"  JS fetch error: {e}")

print("\n=== DONE ===")
