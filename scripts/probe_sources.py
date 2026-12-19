"""
scripts/probe_sources.py
Live probe of all external data sources — run before bulk acquisition.
"""
import requests
import json
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import CPCB_API_KEY

HEADERS = {"User-Agent": "BharatAirIntelligence/2.0 (environmental-research)"}
TIMEOUT = 20

def probe(label, url, params=None, headers=None):
    h = dict(HEADERS)
    if headers:
        h.update(headers)
    try:
        r = requests.get(url, params=params or {}, headers=h, timeout=TIMEOUT)
        body = r.text[:400].replace("\n", " ")
        ct = r.headers.get("Content-Type", "")
        print(f"  [{r.status_code}] {label}")
        print(f"    Content-Type: {ct}")
        print(f"    Body: {body}")
        return r.status_code, r.text
    except Exception as e:
        print(f"  [ERR] {label}: {e}")
        return 0, str(e)

print("=" * 60)
print("SOURCE PROBE RESULTS")
print("=" * 60)

# 1. OpenAQ v2 (should be 410 - retired)
print("\n--- OpenAQ v2 (should be 410 retired) ---")
probe("v2 /countries", "https://api.openaq.org/v2/countries", {"limit": 1})
probe("v2 /locations India", "https://api.openaq.org/v2/locations", {"country_id": "IN", "limit": 1})

# 2. OpenAQ v3 (needs API key)
print("\n--- OpenAQ v3 ---")
probe("v3 /countries (no key)", "https://api.openaq.org/v3/countries", {"limit": 1})
probe("v3 /locations (no key)", "https://api.openaq.org/v3/locations", {"countries_id": "IN", "limit": 1})

# 3. India AQ Portal
print("\n--- India Air Quality Portal (airquality.aqmsat.com) ---")
probe("root", "https://airquality.aqmsat.com/")
probe("downloads page", "https://airquality.aqmsat.com/downloads")

# 4. CPCB CCR Portal
print("\n--- CPCB CCR Portal ---")
probe("root", "https://app.cpcbccr.com/")
probe("CAAQMS data API (undocumented attempt)", "https://app.cpcbccr.com/ccr/api/caaqm/data")

# 5. data.gov.in historical AQ
print("\n--- data.gov.in Historical AQ ---")
probe(
    "Historical daily ambient AQ CSV",
    "https://api.data.gov.in/resource/b4f6395e-2a30-4327-b9f9-9867e5e34a8e",
    {"format": "json", "limit": 2, "api-key": CPCB_API_KEY} if CPCB_API_KEY else {"format": "json", "limit": 2}
)
probe(
    "CPCB live resource (existing)",
    "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69",
    {"format": "json", "limit": 2, "api-key": CPCB_API_KEY} if CPCB_API_KEY else {"format": "json", "limit": 2}
)

# 6. Micrograam
print("\n--- Micrograam ---")
probe("root", "https://micrograam.in/")
probe("data page", "https://micrograam.in/data")

# 7. Known data.gov.in catalog search for historical AQ
print("\n--- data.gov.in catalog search ---")
probe(
    "catalog search historical AQ",
    "https://data.gov.in/api/datastore/resource/d9e2f3a4-b5c6-4789-abcd-ef0123456789",
    {"format": "json", "limit": 1}
)
# Try the known data.gov.in catalog endpoint
probe(
    "Known historical daily ambient AQ resource",
    "https://data.gov.in/resource/b4f6395e-2a30-4327-b9f9-9867e5e34a8e",
    {}
)

print("\n" + "=" * 60)
print("PROBE COMPLETE")
