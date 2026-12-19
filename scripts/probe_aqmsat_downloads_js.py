"""
scripts/probe_aqmsat_downloads_js.py
Read the actual downloads.js content to discover endpoint patterns.
Also probe micrograam data.html for download links.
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

def get(url):
    try:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        return r.status_code, r.text
    except Exception as e:
        return 0, str(e)

# 1. Read downloads.js fully
print("=== downloads.js content ===")
status, body = get(f"{BASE}/assets/js/downloads.js?v=70969afad8")
print(f"HTTP {status}, size={len(body)}")
if status == 200:
    # Print first 5000 chars
    print(body[:5000])
    print("...")
    # Find any URL patterns
    urls = re.findall(r'["\`](https?://[^"\'`\s]{5,100})["\`]', body)
    paths = re.findall(r'["\`](/[a-zA-Z][^"\'`\s]{3,80})["\`]', body)
    print(f"\nURLs: {urls}")
    print(f"\nPaths: {paths[:20]}")

# 2. Read portal.js
print("\n\n=== portal.js content (first 3000 chars) ===")
status, body = get(f"{BASE}/assets/js/portal.js?v=ceeede65e9")
print(f"HTTP {status}, size={len(body)}")
if status == 200:
    print(body[:3000])

# 3. Try the downloads page with curl-style full HTML extraction
print("\n\n=== Full downloads page HTML ===")
status, body = get(f"{BASE}/downloads")
print(f"HTTP {status}, size={len(body)}")
print(body)  # Print full page

# 4. Micrograam data.html
print("\n\n=== micrograam.in/data.html ===")
status, body = get("https://micrograam.in/data.html")
print(f"HTTP {status}, size={len(body)}")
if status == 200:
    print(body[:6000])
    # Find download links
    links = re.findall(r'href=["\']([^"\']+)["\']', body)
    print(f"\nAll links: {links}")

print("\n=== DONE ===")
