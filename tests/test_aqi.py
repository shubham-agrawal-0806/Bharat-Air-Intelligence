"""
tests/test_aqi.py
Unit tests for AQI calculation module.
"""

import pytest
from analytics.aqi_calculator import calculate_aqi, _sub_index


class TestSubIndex:
    def test_pm25_good(self):
        si = _sub_index("pm2.5", 20.0)
        assert 0 <= si <= 50

    def test_pm25_moderate(self):
        si = _sub_index("pm2.5", 75.0)
        assert 101 <= si <= 200

    def test_pm25_above_scale(self):
        si = _sub_index("pm2.5", 600.0)
        assert si == 500.0

    def test_pm10_good(self):
        si = _sub_index("pm10", 30.0)
        assert 0 <= si <= 50

    def test_unknown_pollutant(self):
        si = _sub_index("unknown_gas", 100.0)
        assert si is None

    def test_zero_concentration(self):
        si = _sub_index("pm2.5", 0.0)
        assert si == 0.0


class TestCalculateAQI:
    def test_full_calculation(self):
        readings = {"pm2.5": 55.0, "pm10": 80.0, "no2": 50.0}
        result = calculate_aqi(readings)
        assert result["aqi"] is not None
        assert result["status"] in ("calculated", "partial")
        assert result["dominant_pollutant"] is not None

    def test_empty_readings(self):
        result = calculate_aqi({})
        assert result["aqi"] is None
        assert result["status"] == "insufficient_data"

    def test_all_missing(self):
        result = calculate_aqi({"pm2.5": None, "pm10": None})
        assert result["aqi"] is None
        assert result["status"] == "insufficient_data"

    def test_partial_data(self):
        result = calculate_aqi({"pm2.5": 100.0, "pm10": None})
        assert result["aqi"] is not None
        assert result["status"] == "partial"
        assert "pm10" in result["missing_pollutants"]

    def test_severe_category(self):
        result = calculate_aqi({"pm2.5": 400.0})
        assert result["aqi"] is not None
        assert result["aqi"] > 400
        assert "Very Poor" in result["category"] or "Severe" in result["category"]

    def test_negative_concentration_skipped(self):
        result = calculate_aqi({"pm2.5": -10.0})
        assert result["aqi"] is None

    def test_dominant_pollutant(self):
        result = calculate_aqi({"pm2.5": 200.0, "pm10": 50.0, "no2": 30.0})
        assert result["dominant_pollutant"] == "pm2.5"
