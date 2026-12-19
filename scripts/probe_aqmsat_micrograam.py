"""
scripts/probe_aqmsat_micrograam.py
Deep probe of airquality.aqmsat.com (India AQ Portal) and micrograam.in
to find actual downloadable data endpoints.
"""
import requests
import re
import json
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}
TIMEOUT = 20

def get(url, params=None, accept_json=False):
    h = dict(HEADERS)
    if accept_json:
        h["Accept"] = "application/json, text/plain, */*"
    try:
        r = requests.get(url, params=params or {}, headers=h, timeout=TIMEOUT)
        return r.status_code, r.text, r.headers
    except Exception as e:
        return 0, str(e), {}

print("=" * 70)
print("DEEP PROBE: airquality.aqmsat.com")
print("=" * 70)

# Get the downloads page and extract links / API endpoints
status, body, hdrs = get("https://airquality.aqmsat.com/downloads")
print(f"Downloads page: HTTP {status}, size={len(body)}")

# Look for city links, download patterns, API URLs
city_links = re.findall(r'href=["\']([^"\']*city[^"\']*)["\']', body, re.I)
print(f"City links found: {len(city_links)}")
for lnk in city_links[:10]:
    print(f"  {lnk}")

# Look for download/CSV links
csv_links = re.findall(r'href=["\']([^"\']*\.csv[^"\']*)["\']', body, re.I)
dl_links = re.findall(r'href=["\']([^"\']*download[^"\']*)["\']', body, re.I)
print(f"CSV links: {csv_links[:5]}")
print(f"Download links: {dl_links[:5]}")

# Look for JavaScript API URLs in the page
api_patterns = re.findall(r'(?:fetch|axios|url|endpoint|href)\s*[=:]\s*["\']([^"\']*api[^"\']*)["\']', body, re.I)
print(f"API patterns: {api_patterns[:5]}")

# Try to fetch city-level data
print("\n--- Trying city-level endpoints ---")
cities = ["delhi", "mumbai", "bangalore", "kolkata", "chennai"]
for city in cities[:3]:
    status, body2, _ = get(f"https://airquality.aqmsat.com/{city}")
    print(f"  /{city}: HTTP {status}, size={len(body2)}")
    
    # Look for download links on city page
    dl = re.findall(r'href=["\']([^"\']*(?:csv|download|export)[^"\']*)["\']', body2, re.I)
    if dl:
        print(f"    Download links: {dl[:3]}")

# Try some common API endpoint patterns
print("\n--- API endpoint attempts ---")
api_endpoints = [
    "/api/cities",
    "/api/stations",
    "/api/data/delhi",
    "/api/download",
    "/downloads/delhi",
    "/city/delhi/download",
    "/static/data",
    "/data/india",
]
for ep in api_endpoints:
    status, body3, hdrs3 = get(f"https://airquality.aqmsat.com{ep}", accept_json=True)
    ct = hdrs3.get("Content-Type", "") if hdrs3 else ""
    print(f"  {ep}: HTTP {status}, CT={ct[:40]}, size={len(body3)}, preview={body3[:80]}")

print("\n" + "=" * 70)
print("DEEP PROBE: micrograam.in")
print("=" * 70)

status, body, _ = get("https://micrograam.in/data")
print(f"Data page: HTTP {status}, size={len(body)}")

# Find download links
dl_links = re.findall(r'href=["\']([^"\']*(?:csv|download|export|data)[^"\']*)["\']', body, re.I)
print(f"Download/data links: {dl_links[:10]}")

# Find licensing info
licence_text = re.findall(r'(?:licen[cs]e|attribution|credit|source).*?</[^>]+>', body[:3000], re.I | re.S)
for lt in licence_text[:3]:
    print(f"  Licence text: {lt[:200]}")

# Try API
api_endpoints_mg = [
    "/api/data",
    "/api/stations",
    "/static/data.csv",
    "/data/india.csv",
    "/releases",
    "/api/releases",
]
for ep in api_endpoints_mg:
    status, body3, hdrs3 = get(f"https://micrograam.in{ep}", accept_json=True)
    ct = hdrs3.get("Content-Type", "") if isinstance(hdrs3, dict) else ""
    print(f"  {ep}: HTTP {status}, CT={ct[:40]}, size={len(body3)}, preview={body3[:100]}")

print("\n" + "=" * 70)
print("PROBE COMPLETE")
