"""
tests/conftest.py
Shared pytest fixtures.
"""

import os
import sys
import pytest
from pathlib import Path

# Ensure the project root is on the import path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Point the application to a temporary test database
@pytest.fixture(autouse=True, scope="session")
def test_db_env(tmp_path_factory):
    """Override DATABASE_PATH to use a temp DB during tests."""
    tmp_dir = tmp_path_factory.mktemp("testdb")
    db_path = tmp_dir / "test_bharat_air.db"
    os.environ["DATABASE_PATH"] = str(db_path)
    yield db_path
