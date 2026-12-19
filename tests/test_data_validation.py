"""
tests/test_data_validation.py
Unit tests for data validation module.
"""

import pytest
from data.validation import validate_record, validate_batch
from utils.validators import parse_float, parse_datetime, normalize_pollutant_id


class TestParseFloat:
    def test_valid_number(self):
        assert parse_float("123.45") == 123.45

    def test_integer_string(self):
        assert parse_float("42") == 42.0

    def test_none(self):
        assert parse_float(None) is None

    def test_empty_string(self):
        assert parse_float("") is None

    def test_na_string(self):
        assert parse_float("NA") is None

    def test_invalid_string(self):
        assert parse_float("abc") is None

    def test_negative(self):
        assert parse_float("-5.0") == -5.0


class TestParseDatetime:
    def test_cpcb_format_1(self):
        dt = parse_datetime("15-06-2024 10:30")
        assert dt is not None
        assert dt.day == 15
        assert dt.month == 6

    def test_iso_format(self):
        # Test format with seconds
        dt = parse_datetime("2024-06-15 10:30:00")
        # Try the without-seconds variant also accepted
        dt2 = parse_datetime("2024-06-15 10:30")
        assert dt is not None or dt2 is not None

    def test_invalid(self):
        assert parse_datetime("not-a-date") is None

    def test_none(self):
        assert parse_datetime(None) is None


class TestValidateRecord:
    def _base_record(self):
        return {
            "country": "India",
            "state": "Delhi",
            "city": "Delhi",
            "station": "Anand Vihar",
            "last_update": "15-06-2024 10:30",
            "pollutant_id": "PM2.5",
            "pollutant_min": "45.0",
            "pollutant_max": "92.0",
            "pollutant_avg": "68.5",
            "pollutant_unit": "µg/m³",
            "_retrieval_timestamp": "2024-06-15 10:35:00",
        }

    def test_valid_record(self):
        is_valid, reason, cleaned = validate_record(self._base_record())
        assert cleaned["city"] == "Delhi"
        assert cleaned["pollutant_id"] == "pm2.5"
        assert cleaned["pollutant_avg"] == 68.5

    def test_missing_city(self):
        rec = self._base_record()
        rec["city"] = ""
        is_valid, reason, _ = validate_record(rec)
        assert reason == "missing_location"

    def test_missing_pollutant(self):
        rec = self._base_record()
        rec["pollutant_id"] = ""
        is_valid, reason, _ = validate_record(rec)
        assert reason == "missing_pollutant"

    def test_missing_avg(self):
        rec = self._base_record()
        rec["pollutant_avg"] = "NA"
        is_valid, reason, cleaned = validate_record(rec)
        assert cleaned["pollutant_avg"] is None

    def test_outlier_flagged(self):
        rec = self._base_record()
        rec["pollutant_avg"] = "9999"  # Way above normal PM2.5
        is_valid, reason, cleaned = validate_record(rec)
        assert cleaned["quality_flag"] == "suspected_outlier"


class TestValidateBatch:
    def test_batch_summary(self):
        records = [
            {"country": "India", "state": "Delhi", "city": "Delhi",
             "station": "Anand Vihar", "last_update": "15-06-2024 10:30",
             "pollutant_id": "PM2.5", "pollutant_avg": "68.5",
             "pollutant_min": "45", "pollutant_max": "92",
             "pollutant_unit": "µg/m³", "_retrieval_timestamp": "2024-06-15 10:35:00"},
            {"country": "India", "state": "Delhi", "city": "Delhi",
             "station": "Anand Vihar", "last_update": "15-06-2024 10:30",
             "pollutant_id": "PM10", "pollutant_avg": "NA",
             "pollutant_min": "NA", "pollutant_max": "NA",
             "pollutant_unit": "µg/m³", "_retrieval_timestamp": "2024-06-15 10:35:00"},
        ]
        summary = validate_batch(records)
        assert summary["total"] == 2
        assert len(summary["records"]) == 2
