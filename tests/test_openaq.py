"""
tests/test_openaq.py
Unit tests for OpenAQ v3 client and resumable historical ingestor (mocked, no live API calls).
"""

import sqlite3
from unittest.mock import MagicMock, patch

import pytest

from database.database import init_database
from database.database_v2 import init_database_v2, db_conn, create_ingestion_job
from integrations.openaq_client import OpenAQClient
from integrations.openaq_ingestor import (
    parse_city_state,
    _parse_openaq_timestamps,
    sync_india_inventory,
    ingest_sensor_hours,
    ensure_openaq_source,
    _link_station_master,
)
from utils.error_handler import APIAuthError, APIRateLimitError


class TestOpenAQClientAuthAndRetry:
    def test_missing_api_key_raises_auth_error(self):
        client = OpenAQClient(api_key="")
        with pytest.raises(APIAuthError):
            client._request("/countries")

    def test_401_raises_auth_error_no_fallback(self):
        client = OpenAQClient(api_key="bad-key")
        mock_resp = MagicMock(status_code=401, headers={})
        with patch.object(client._session, "get", return_value=mock_resp):
            with pytest.raises(APIAuthError):
                client._request("/countries")

    def test_403_raises_auth_error(self):
        client = OpenAQClient(api_key="forbidden-key")
        mock_resp = MagicMock(status_code=403, headers={})
        with patch.object(client._session, "get", return_value=mock_resp):
            with pytest.raises(APIAuthError):
                client._request("/locations")

    def test_429_retries_and_succeeds(self):
        client = OpenAQClient(api_key="valid-key")
        r429 = MagicMock(status_code=429, headers={"X-Ratelimit-Reset": "1"})
        r200 = MagicMock(status_code=200, headers={"X-Ratelimit-Remaining": "59"})
        r200.json.return_value = {"results": [{"id": 9}]}
        with patch.object(client._session, "get", side_effect=[r429, r200]), \
             patch("integrations.openaq_client.time.sleep"):
            data = client._request("/countries", max_retries=2)
        assert data["results"][0]["id"] == 9

    def test_429_exhausted_raises_rate_limit_error(self):
        client = OpenAQClient(api_key="valid-key")
        r429 = MagicMock(status_code=429, headers={"X-Ratelimit-Reset": "1"})
        with patch.object(client._session, "get", return_value=r429), \
             patch("integrations.openaq_client.time.sleep"):
            with pytest.raises(APIRateLimitError):
                client._request("/countries", max_retries=1)

    def test_pagination_fetches_all_pages(self):
        client = OpenAQClient(api_key="valid-key")
        p1 = [{"id": i} for i in range(2)]
        p2 = [{"id": 2}]
        with patch.object(client, "_request", side_effect=[{"results": p1}, {"results": p2}]):
            locs = client.fetch_india_locations(limit=2)
        assert len(locs) == 3


class TestOpenAQParsingAndNormalization:
    def test_parse_city_state_cpcb_names(self):
        assert parse_city_state("Anand Vihar, New Delhi - DPCC") == ("Delhi", "Delhi")
        assert parse_city_state("Zoo Park, Hyderabad - TSPCB") == ("Hyderabad", "Telangana")
        assert parse_city_state("Vile Parle West, Mumbai - MPCB") == ("Mumbai", "Maharashtra")
        assert parse_city_state("BTM Layout, Bengaluru - KSPCB") == ("Bengaluru", "Karnataka")

    def test_parse_city_state_agency_fallback(self):
        city, state = parse_city_state("Some Industrial Estate - RSPCB")
        assert state == "Rajasthan"

    def test_parse_openaq_timestamps_ist_and_utc(self):
        ist, utc = _parse_openaq_timestamps({
            "datetimeFrom": {
                "utc": "2016-02-05T13:30:00Z",
                "local": "2016-02-05T19:00:00+05:30",
            }
        })
        assert utc == "2016-02-05 13:30:00"
        assert ist == "2016-02-05 19:00:00"


class TestOpenAQIngestorDatabase:
    def test_inventory_and_checkpointed_ingestion(self, tmp_path, monkeypatch):
        db_file = tmp_path / "test_oaq.db"
        monkeypatch.setattr("database.database.DATABASE_PATH", db_file)
        monkeypatch.setattr("database.database_v2.DATABASE_PATH", db_file)
        init_database(db_file)
        init_database_v2(db_file)

        mock_client = MagicMock(spec=OpenAQClient)
        mock_client.fetch_india_locations.return_value = [
            {
                "id": 999,
                "name": "Test Station, Jaipur - RSPCB",
                "locality": None,
                "timezone": "Asia/Kolkata",
                "country": {"code": "IN"},
                "provider": {"name": "CPCB"},
                "owner": {"name": "RSPCB"},
                "coordinates": {"latitude": 26.9, "longitude": 75.8},
                "datetimeFirst": {"utc": "2024-01-01T00:00:00Z"},
                "datetimeLast": {"utc": "2024-01-02T00:00:00Z"},
                "sensors": [
                    {
                        "id": 5555,
                        "name": "co µg/m³",
                        "parameter": {"id": 4, "name": "co", "units": "µg/m³", "displayName": "CO"},
                    }
                ],
            }
        ]

        with patch("integrations.openaq_ingestor.db_conn", lambda: db_conn(db_file)):
            inv = sync_india_inventory(client=mock_client)
            assert inv["locations_discovered"] == 1
            assert inv["sensors_discovered"] == 1

            mock_client.fetch_sensor_detail.return_value = {
                "datetimeFirst": {"utc": "2024-01-01T00:00:00Z"},
                "datetimeLast": {"utc": "2024-01-01T23:00:00Z"},
                "coverage": {"observedCount": 2},
            }
            mock_client.fetch_sensor_hours.return_value = [
                {
                    "value": 1500.0,
                    "flagInfo": {"hasFlags": False},
                    "parameter": {"name": "co", "units": "µg/m³"},
                    "period": {"datetimeFrom": {"utc": "2024-01-01T00:30:00Z", "local": "2024-01-01T06:00:00+05:30"}},
                    "summary": {"min": 1400.0, "max": 1600.0},
                },
                {
                    "value": None,
                    "flagInfo": {"hasFlags": True},
                    "parameter": {"name": "co", "units": "µg/m³"},
                    "period": {"datetimeFrom": {"utc": "2024-01-01T01:30:00Z", "local": "2024-01-01T07:00:00+05:30"}},
                    "summary": {},
                },
            ]

            with db_conn(db_file) as conn:
                src_id = ensure_openaq_source(conn)
                loc_row = dict(conn.execute("SELECT * FROM openaq_locations WHERE openaq_location_id = 999").fetchone())
                sm_id = _link_station_master(conn, loc_row)
                job_id = create_ingestion_job(conn, source_id=src_id, job_type="test")

            res1 = ingest_sensor_hours(
                client=mock_client,
                sensor_id=5555,
                openaq_location_id=999,
                station_master_id=sm_id,
                pollutant_raw="co",
                pollutant_code="co",
                raw_unit="µg/m³",
                source_id=src_id,
                job_id=job_id,
                start_date="2024-01-01",
                end_date="2024-01-02",
            )
            assert res1["fetched"] == 2
            assert res1["inserted"] == 1

            # Verify CO unit conversion (µg/m³ -> mg/m³) and provenance
            with db_conn(db_file) as conn:
                row = conn.execute("SELECT * FROM air_quality_observations WHERE openaq_sensor_id = 5555").fetchone()
                assert row["value_original"] == 1500.0
                assert row["unit_original"] == "µg/m³"
                assert row["value_avg"] == pytest.approx(1.5)
                assert row["unit"] == "mg/m³"
                assert row["obs_timestamp"] == "2024-01-01 06:00:00"
                assert row["obs_timestamp_utc"] == "2024-01-01 00:30:00"

            # Re-running must skip completed checkpoint without calling fetch_sensor_hours again
            mock_client.fetch_sensor_hours.reset_mock()
            res2 = ingest_sensor_hours(
                client=mock_client,
                sensor_id=5555,
                openaq_location_id=999,
                station_master_id=1,
                pollutant_raw="co",
                pollutant_code="co",
                raw_unit="µg/m³",
                source_id=src_id,
                job_id=2,
                start_date="2024-01-01",
                end_date="2024-01-02",
            )
            assert res2["fetched"] == 0
            mock_client.fetch_sensor_hours.assert_not_called()
