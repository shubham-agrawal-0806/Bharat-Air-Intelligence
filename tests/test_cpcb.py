"""
tests/test_cpcb.py
Unit tests for CPCB API client using mocked responses.
"""

import pytest
from unittest.mock import patch, MagicMock

from integrations.cpcb_client import CPCBClient
from utils.error_handler import APIAuthError, APIRateLimitError


SAMPLE_RESPONSE = {
    "total": 2,
    "records": [
        {
            "country": "India",
            "state": "Delhi",
            "city": "Delhi",
            "station": "Anand Vihar, Delhi - DPCC",
            "last_update": "15/06/2024 10:30",
            "pollutant_id": "PM2.5",
            "pollutant_min": "45",
            "pollutant_max": "92",
            "pollutant_avg": "68",
            "pollutant_unit": "µg/m³",
        },
        {
            "country": "India",
            "state": "Maharashtra",
            "city": "Mumbai",
            "station": "Bandra, Mumbai - MPCB",
            "last_update": "15/06/2024 10:30",
            "pollutant_id": "PM10",
            "pollutant_min": "55",
            "pollutant_max": "120",
            "pollutant_avg": "88",
            "pollutant_unit": "µg/m³",
        },
    ],
}


class TestCPCBClientHealthCheck:
    def test_successful_health_check(self):
        client = CPCBClient(api_key="test_key_1234")
        with patch.object(client, "_request", return_value={**SAMPLE_RESPONSE, "_response_time_ms": 150.0}):
            status = client.health_check()
        assert status.connected is True
        assert status.authenticated is True
        assert status.records_available == 2

    def test_auth_failure(self):
        client = CPCBClient(api_key="bad_key")
        with patch.object(client, "_request", side_effect=APIAuthError("CPCB", "Invalid key", 401)):
            status = client.health_check()
        assert status.connected is True
        assert status.authenticated is False
        assert "Invalid" in status.error_message or "key" in status.error_message.lower()

    def test_no_api_key(self):
        # Build a client where api_key is explicitly empty to test the guard
        client = CPCBClient.__new__(CPCBClient)
        client.api_key = ""   # bypass __init__ env fallback
        client.base_url = "https://api.data.gov.in/resource/test"
        import requests
        client._session = requests.Session()
        # _request should raise APIAuthError before making any HTTP call
        from utils.error_handler import APIAuthError
        import pytest
        with pytest.raises(APIAuthError):
            client._request({"limit": 1})


class TestCPCBClientFetch:
    def test_fetch_all_records(self):
        client = CPCBClient(api_key="test_key_1234")
        with patch.object(client, "_request", return_value={**SAMPLE_RESPONSE, "_response_time_ms": 100.0}):
            records, error, total = client.fetch_all_records(limit=10, max_pages=1)
        assert len(records) == 2
        assert error == ""
        assert total == 2

    def test_empty_response(self):
        client = CPCBClient(api_key="test_key_1234")
        with patch.object(client, "_request", return_value={"total": 0, "records": [], "_response_time_ms": 50.0}):
            records, error, total = client.fetch_all_records()
        assert records == []
        assert total == 0

    def test_fetch_sample(self):
        client = CPCBClient(api_key="test_key_1234")
        with patch.object(client, "_request", return_value={**SAMPLE_RESPONSE, "_response_time_ms": 80.0}):
            samples, err = client.fetch_sample(2)
        assert len(samples) == 2
        assert err == ""

    def test_rate_limit_propagates(self):
        client = CPCBClient(api_key="test_key")
        with patch.object(client, "_request", side_effect=APIRateLimitError("CPCB", "429", 429)):
            records, error, total = client.fetch_all_records()
        assert "429" in error or "rate" in error.lower()
