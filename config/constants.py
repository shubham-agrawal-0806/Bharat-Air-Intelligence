"""
config/constants.py
Application-wide constants for Bharat Air Intelligence.
No secrets — only fixed reference values.
"""

# ─── Project Identity ────────────────────────────────────────────────────────
APP_NAME = "Bharat Air Intelligence"
APP_TAGLINE = "Turning Air Quality Data into Actionable Intelligence."
APP_VERSION = "1.0.0"
DATA_SOURCE = "CPCB via data.gov.in"

# ─── CPCB API ────────────────────────────────────────────────────────────────
CPCB_RESOURCE_URL = (
    "https://data.gov.in/resource/real-time-air-quality-index-various-locations"
)

# Expected fields in the CPCB API response record
# The API returns: min_value, max_value, avg_value (not pollutant_min/max/avg)
CPCB_EXPECTED_FIELDS = [
    "country",
    "state",
    "city",
    "station",
    "last_update",
    "pollutant_id",
    "min_value",
    "max_value",
    "avg_value",
    "latitude",
    "longitude",
]

# ─── Pollutants ───────────────────────────────────────────────────────────────
# Official CPCB pollutant identifiers (lowercase for normalisation)
KNOWN_POLLUTANTS = {
    "pm2.5":  {"name": "PM2.5",   "unit": "µg/m³", "description": "Fine particulate matter (< 2.5 µm)"},
    "pm10":   {"name": "PM10",    "unit": "µg/m³", "description": "Coarse particulate matter (< 10 µm)"},
    "no2":    {"name": "NO₂",     "unit": "µg/m³", "description": "Nitrogen dioxide"},
    "so2":    {"name": "SO₂",     "unit": "µg/m³", "description": "Sulphur dioxide"},
    "co":     {"name": "CO",      "unit": "mg/m³",  "description": "Carbon monoxide"},
    "ozone":  {"name": "Ozone",   "unit": "µg/m³", "description": "Ground-level ozone"},
    "nh3":    {"name": "NH₃",     "unit": "µg/m³", "description": "Ammonia"},
    "pb":     {"name": "Lead",    "unit": "µg/m³", "description": "Lead"},
    "benzene":{"name": "Benzene", "unit": "µg/m³", "description": "Benzene"},
    "toluene":{"name": "Toluene", "unit": "µg/m³", "description": "Toluene"},
    "xylene": {"name": "Xylene",  "unit": "µg/m³", "description": "Xylene"},
    "no":     {"name": "NO",      "unit": "µg/m³", "description": "Nitric oxide"},
    "nox":    {"name": "NOx",     "unit": "µg/m³", "description": "Nitrogen oxides"},
}

# ─── CPCB National AQI Breakpoints ───────────────────────────────────────────
# Source: CPCB National AQI methodology
# Format: pollutant → list of (C_low, C_high, I_low, I_high) tuples

AQI_BREAKPOINTS = {
    "pm2.5": [
        (0.0,   30.0,   0,  50),
        (30.1,  60.0,  51, 100),
        (60.1,  90.0, 101, 200),
        (90.1, 120.0, 201, 300),
        (120.1,250.0, 301, 400),
        (250.1,500.0, 401, 500),
    ],
    "pm10": [
        (0.0,   50.0,   0,  50),
        (50.1,  100.0,  51, 100),
        (100.1, 250.0, 101, 200),
        (250.1, 350.0, 201, 300),
        (350.1, 430.0, 301, 400),
        (430.1, 600.0, 401, 500),
    ],
    "no2": [
        (0.0,   40.0,   0,  50),
        (40.1,   80.0,  51, 100),
        (80.1,  180.0, 101, 200),
        (180.1, 280.0, 201, 300),
        (280.1, 400.0, 301, 400),
        (400.1, 800.0, 401, 500),
    ],
    "so2": [
        (0.0,   40.0,   0,  50),
        (40.1,   80.0,  51, 100),
        (80.1,  380.0, 101, 200),
        (380.1, 800.0, 201, 300),
        (800.1,1600.0, 301, 400),
        (1600.1,2100.0,401, 500),
    ],
    "co": [
        (0.0,   1.0,   0,  50),
        (1.1,   2.0,  51, 100),
        (2.1,  10.0, 101, 200),
        (10.1,  17.0, 201, 300),
        (17.1,  34.0, 301, 400),
        (34.1,  50.0, 401, 500),
    ],
    "ozone": [
        (0.0,   50.0,   0,  50),
        (50.1,  100.0,  51, 100),
        (100.1, 168.0, 101, 200),
        (168.1, 208.0, 201, 300),
        (208.1, 748.0, 301, 400),
        (748.1,1200.0, 401, 500),
    ],
    "nh3": [
        (0.0,   200.0,   0,  50),
        (200.1,  400.0,  51, 100),
        (400.1,  800.0, 101, 200),
        (800.1, 1200.0, 201, 300),
        (1200.1,1800.0, 301, 400),
        (1800.1,2400.0, 401, 500),
    ],
    "pb": [
        (0.0,   0.5,   0,  50),
        (0.5,   1.0,  51, 100),
        (1.1,   2.0, 101, 200),
        (2.1,   3.0, 201, 300),
        (3.1,   3.5, 301, 400),
        (3.6,   5.0, 401, 500),
    ],
}

# ─── AQI Categories ──────────────────────────────────────────────────────────
AQI_CATEGORIES = [
    {"range": (0,   50),  "label": "Good",          "color": "#00b050", "text_color": "#ffffff"},
    {"range": (51,  100), "label": "Satisfactory",  "color": "#92d050", "text_color": "#000000"},
    {"range": (101, 200), "label": "Moderate",      "color": "#ffff00", "text_color": "#000000"},
    {"range": (201, 300), "label": "Poor",           "color": "#ff7f00", "text_color": "#ffffff"},
    {"range": (301, 400), "label": "Very Poor",      "color": "#ff0000", "text_color": "#ffffff"},
    {"range": (401, 500), "label": "Severe",         "color": "#7030a0", "text_color": "#ffffff"},
]

def get_aqi_category(aqi: float) -> dict:
    """Return category dict for a given AQI value."""
    for cat in AQI_CATEGORIES:
        lo, hi = cat["range"]
        if lo <= aqi <= hi:
            return cat
    if aqi > 500:
        return {"label": "Beyond AQI Scale", "color": "#7030a0", "text_color": "#ffffff"}
    return {"label": "Unknown", "color": "#808080", "text_color": "#ffffff"}

# ─── Data Quality Flags ──────────────────────────────────────────────────────
DQ_VALID        = "valid"
DQ_MISSING      = "missing"
DQ_ZERO         = "zero"
DQ_INVALID      = "invalid"
DQ_OUTLIER      = "suspected_outlier"
DQ_NEGATIVE     = "negative"

# ─── UI ──────────────────────────────────────────────────────────────────────
PAGE_SIZE_DEFAULT   = 100
CHART_HEIGHT        = 450
SIDEBAR_LOGO_WIDTH  = 60

# ─── ML ──────────────────────────────────────────────────────────────────────
MIN_TRAINING_RECORDS  = 50   # minimum records to attempt model training
MIN_TEST_RECORDS      = 10   # minimum records for a meaningful evaluation
ANOMALY_CONTAMINATION = 0.05 # expected fraction of anomalies (IsolationForest)

# ─── Date/Time ───────────────────────────────────────────────────────────────
DATETIME_FORMAT       = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT           = "%Y-%m-%d"
CPCB_DATE_FORMATS     = [
    "%d-%m-%Y %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%d/%m/%Y %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%d-%m-%Y",
    "%Y-%m-%d",
]
