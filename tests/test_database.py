"""
tests/test_database.py
Unit tests for database module.
Uses an in-memory SQLite database to avoid touching the real database.
"""

import pytest
import sqlite3
from pathlib import Path
import tempfile

from database.database import (
    init_database,
    get_connection,
    get_or_create_location,
    get_or_create_station,
    insert_observation,
    get_database_stats,
    db_connection,
)


@pytest.fixture
def tmp_db(tmp_path):
    """Create a temporary database for each test."""
    db_path = tmp_path / "test_bharat_air.db"
    init_database(db_path)
    return db_path


class TestInitDatabase:
    def test_creates_tables(self, tmp_db):
        conn = get_connection(tmp_db)
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        conn.close()
        assert "locations" in tables
        assert "stations" in tables
        assert "observations" in tables
        assert "api_retrieval_log" in tables
        assert "model_training_history" in tables

    def test_idempotent(self, tmp_db):
        """Running init twice should not raise."""
        init_database(tmp_db)
        init_database(tmp_db)


class TestLocationStation:
    def test_create_location(self, tmp_db):
        with db_connection(tmp_db) as conn:
            loc_id = get_or_create_location(conn, "Delhi", "Delhi")
            assert loc_id > 0

    def test_get_existing_location(self, tmp_db):
        with db_connection(tmp_db) as conn:
            id1 = get_or_create_location(conn, "Delhi", "Delhi")
            id2 = get_or_create_location(conn, "Delhi", "Delhi")
            assert id1 == id2

    def test_create_station(self, tmp_db):
        with db_connection(tmp_db) as conn:
            loc_id = get_or_create_location(conn, "Delhi", "Delhi")
            st_id = get_or_create_station(conn, loc_id, "Anand Vihar")
            assert st_id > 0


class TestInsertObservation:
    def test_insert_new(self, tmp_db):
        with db_connection(tmp_db) as conn:
            loc_id = get_or_create_location(conn, "Delhi", "Delhi")
            st_id = get_or_create_station(conn, loc_id, "Anand Vihar")
            inserted, is_dup = insert_observation(
                conn, st_id, "pm2.5", "PM2.5",
                68.5, 45.0, 92.0, "µg/m³",
                "2024-06-15 10:30:00", "2024-06-15 10:35:00",
            )
            assert inserted is True
            assert is_dup is False

    def test_duplicate_detection(self, tmp_db):
        with db_connection(tmp_db) as conn:
            loc_id = get_or_create_location(conn, "Delhi", "Delhi")
            st_id = get_or_create_station(conn, loc_id, "Anand Vihar")
            insert_observation(
                conn, st_id, "pm2.5", "PM2.5",
                68.5, 45.0, 92.0, "µg/m³",
                "2024-06-15 10:30:00", "2024-06-15 10:35:00",
            )
            inserted, is_dup = insert_observation(
                conn, st_id, "pm2.5", "PM2.5",
                68.5, 45.0, 92.0, "µg/m³",
                "2024-06-15 10:30:00", "2024-06-15 10:40:00",  # same source ts
            )
            assert inserted is False
            assert is_dup is True


class TestDatabaseStats:
    def test_stats_empty(self, tmp_db):
        conn = get_connection(tmp_db)
        stats = get_database_stats(conn)
        conn.close()
        assert stats["total_observations"] == 0
        assert stats["total_stations"] == 0

    def test_stats_with_data(self, tmp_db):
        with db_connection(tmp_db) as conn:
            loc_id = get_or_create_location(conn, "Maharashtra", "Mumbai")
            st_id = get_or_create_station(conn, loc_id, "Bandra")
            insert_observation(
                conn, st_id, "pm2.5", "PM2.5",
                45.0, 30.0, 60.0, "µg/m³",
                "2024-06-15 10:30:00", "2024-06-15 10:35:00",
            )
        conn = get_connection(tmp_db)
        stats = get_database_stats(conn)
        conn.close()
        assert stats["total_observations"] == 1
        assert stats["total_stations"] == 1
        assert stats["total_cities"] == 1
