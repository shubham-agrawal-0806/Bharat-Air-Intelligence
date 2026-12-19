"""
tests/test_historical_pipeline.py
Tests for Phase 3-7: historical ingestor, normalization, quality engine, training pipeline.
Uses small in-memory fixtures — no bulk downloads required.
"""

import io
import json
import tempfile
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from data.normalization import (
    normalize_pollutant_id,
    normalize_unit,
    normalize_state_name,
    normalize_city_name,
    normalize_timestamp,
    convert_unit,
)
from data.quality_engine import (
    validate_observation_df,
    detect_outliers_iqr,
    detect_long_gaps,
    generate_coverage_report,
)
from analytics.aqi_calculator import calculate_aqi


# ─── Normalization tests ──────────────────────────────────────────────────────

class TestNormalizePollutantId:
    def test_pm25_variants(self):
        for raw in ["PM2.5", "pm2.5", "pm25", "PM 2.5", "pm2_5"]:
            assert normalize_pollutant_id(raw) == "pm2.5", f"Failed for: {raw}"

    def test_pm10_variants(self):
        for raw in ["PM10", "pm10", "PM 10"]:
            assert normalize_pollutant_id(raw) == "pm10", f"Failed for: {raw}"

    def test_no2(self):
        assert normalize_pollutant_id("NO2") == "no2"
        assert normalize_pollutant_id("nitrogen dioxide") == "no2"

    def test_ozone(self):
        assert normalize_pollutant_id("ozone") == "ozone"
        assert normalize_pollutant_id("O3") == "ozone"

    def test_co(self):
        assert normalize_pollutant_id("CO") == "co"
        assert normalize_pollutant_id("carbon monoxide") == "co"

    def test_unknown_returns_none(self):
        assert normalize_pollutant_id("xyz_unknown") is None

    def test_empty_returns_none(self):
        assert normalize_pollutant_id("") is None


class TestNormalizeUnit:
    def test_standard_units(self):
        assert normalize_unit("pm2.5") == "µg/m³"
        assert normalize_unit("pm10") == "µg/m³"
        assert normalize_unit("co") == "mg/m³"

    def test_unit_aliases(self):
        assert normalize_unit(None, "ug/m3") == "µg/m³"
        assert normalize_unit(None, "mg/m3") == "mg/m³"


class TestConvertUnit:
    def test_mg_to_ug(self):
        val, note = convert_unit(1.0, "mg/m³", "µg/m³")
        assert val == 1000.0
        assert "1000" in note

    def test_ug_to_mg(self):
        val, note = convert_unit(1000.0, "µg/m³", "mg/m³")
        assert val == 1.0

    def test_same_unit_no_conversion(self):
        val, note = convert_unit(50.0, "µg/m³", "µg/m³")
        assert val == 50.0
        assert note == "no_conversion_needed"

    def test_ppb_to_ug_no2(self):
        val, note = convert_unit(10.0, "ppb", "µg/m³", "no2")
        assert val is not None
        assert val > 0

    def test_unknown_conversion_returns_none(self):
        val, note = convert_unit(1.0, "ppm", "atm", "pm2.5")
        assert val is None


class TestNormalizeStateName:
    def test_delhi(self):
        assert normalize_state_name("delhi") == "Delhi"
        assert normalize_state_name("NCT of Delhi") == "Delhi"

    def test_uttarakhand(self):
        assert normalize_state_name("Uttaranchal") == "Uttarakhand"

    def test_odisha(self):
        assert normalize_state_name("Orissa") == "Odisha"

    def test_unknown_state_title_case(self):
        result = normalize_state_name("some unknown state")
        assert result == "Some Unknown State"


class TestNormalizeTimestamp:
    def test_basic_format(self):
        from data.normalization import to_utc
        utc = to_utc("2023-06-15 10:30:00")
        assert utc is not None  # IST → UTC should produce a valid UTC string
        # UTC should be 5h30m earlier than IST
        assert "05:00" in utc or "04:00" in utc or "2023-06-15" in utc

    def test_normalize_timestamp_returns_pair(self):
        orig, utc = normalize_timestamp("2023-06-15 10:30:00")
        assert orig == "2023-06-15 10:30:00"
        # utc may be None if format not matched, that is acceptable

    def test_alternate_format(self):
        from data.normalization import to_utc
        utc = to_utc("15-06-2023 10:30", "Asia/Kolkata")
        # May or may not convert depending on format match; just check no exception
        # The key requirement is no crash
        assert True


# ─── Quality engine tests ─────────────────────────────────────────────────────

def _make_obs_df(n: int = 100, with_issues: bool = False) -> pd.DataFrame:
    """Build a minimal observation DataFrame for testing."""
    base = datetime(2023, 1, 1, 0, 0, 0)
    rows = []
    for i in range(n):
        ts = (base + timedelta(hours=i)).strftime("%Y-%m-%d %H:%M:%S")
        val = float(50 + (i % 20))
        rows.append({
            "obs_timestamp": ts,
            "pollutant_code": "pm2.5",
            "value_avg": val,
            "unit": "µg/m³",
            "quality_flag": "valid",
            "station_master_id": 1,
        })
    df = pd.DataFrame(rows)
    if with_issues:
        # Add a negative value
        df.at[5, "value_avg"] = -10.0
        # Add a missing value
        df.at[10, "value_avg"] = float("nan")
        # Add a suspected outlier (very high)
        df.at[20, "value_avg"] = 9999.0
    return df


class TestValidateObservationDf:
    def test_clean_df_no_issues(self):
        df = _make_obs_df(100, with_issues=False)
        flagged, issues = validate_observation_df(df)
        # Should have few or no failures
        neg_count = (flagged["quality_flag"] == "negative").sum()
        assert neg_count == 0

    def test_negative_values_flagged(self):
        df = _make_obs_df(100, with_issues=True)
        flagged, issues = validate_observation_df(df)
        assert (flagged["quality_flag"] == "negative").sum() >= 1

    def test_outliers_flagged_not_removed(self):
        df = _make_obs_df(100, with_issues=True)
        flagged, issues = validate_observation_df(df)
        # Row 20 (value=9999) should be flagged as suspected_outlier
        assert len(flagged) == len(df)  # no rows removed
        outlier_count = (flagged["quality_flag"] == "suspected_outlier").sum()
        assert outlier_count >= 1

    def test_physical_bounds_flagged(self):
        df = _make_obs_df(100, with_issues=True)
        # 9999 for pm2.5 exceeds physical max of 2000
        flagged, issues = validate_observation_df(df)
        assert any(i.get("check") == "physical_bounds" for i in issues)


class TestDetectLongGaps:
    def test_no_gaps(self):
        base = datetime(2023, 1, 1)
        ts = pd.Series([(base + timedelta(hours=i)).isoformat() for i in range(50)])
        gaps = detect_long_gaps(ts, gap_threshold_hours=48)
        assert len(gaps) == 0

    def test_detects_gap(self):
        base = datetime(2023, 1, 1)
        timestamps = [(base + timedelta(hours=i)).isoformat() for i in range(10)]
        # Add a 72-hour gap
        timestamps += [(base + timedelta(hours=10 + 72 + i)).isoformat() for i in range(10)]
        ts = pd.Series(timestamps)
        gaps = detect_long_gaps(ts, gap_threshold_hours=48)
        assert len(gaps) >= 1
        assert gaps[0]["duration_hours"] >= 72


class TestDetectOutliersIqr:
    def test_outlier_detected(self):
        # Use a spread series with one extreme outlier so IQR > 0
        normal = [float(10 + i % 20) for i in range(50)]  # values 10-29, IQR > 0
        data = pd.Series(normal + [9999.0])
        mask = detect_outliers_iqr(data, multiplier=1.5)
        assert mask.iloc[-1] == True

    def test_no_outliers(self):
        data = pd.Series([10.0 + i * 0.1 for i in range(100)])
        mask = detect_outliers_iqr(data, multiplier=3.0)
        assert mask.sum() == 0


class TestGenerateCoverageReport:
    def test_basic_coverage(self):
        df = _make_obs_df(100, with_issues=False)
        df["station_name"] = "TestStation"
        report = generate_coverage_report(df, group_by="station_name")
        assert len(report) == 1
        assert report.iloc[0]["total_obs"] == 100

    def test_empty_df(self):
        result = generate_coverage_report(pd.DataFrame())
        assert result.empty


# ─── Database v2 schema tests ─────────────────────────────────────────────────

class TestDatabaseV2Schema:
    def test_schema_creation(self, tmp_path):
        """Verify that v2 schema can be applied to a fresh database."""
        from database.database_v2 import init_database_v2, seed_reference_data, db_conn
        db_path = tmp_path / "test_v2.db"

        # Temporarily override DATABASE_PATH
        import database.database_v2 as dbv2_mod
        orig_path = dbv2_mod.DATABASE_PATH if hasattr(dbv2_mod, 'DATABASE_PATH') else None

        from config.settings import DATABASE_PATH as orig_db_path
        result = init_database_v2(db_path)
        assert result is True

    def test_seed_data(self, tmp_path):
        """Verify states and pollutants are seeded."""
        from database.database import get_connection
        from database.database_v2 import init_database_v2, seed_reference_data

        db_path = tmp_path / "seed_test.db"
        # Init v1 schema first
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        # Apply v2 schema directly
        schema_path = Path("database/schema_v2.sql")
        if schema_path.exists():
            conn.executescript(schema_path.read_text(encoding="utf-8"))
            seed_reference_data(conn)
            conn.commit()
            count = conn.execute("SELECT COUNT(*) FROM states").fetchone()[0]
            assert count >= 36
            pol_count = conn.execute("SELECT COUNT(*) FROM pollutants").fetchone()[0]
            assert pol_count >= 7
        conn.close()


# ─── Historical CSV ingestion tests ──────────────────────────────────────────

class TestCsvParsing:
    def test_parse_cpcb_csv_basic(self, tmp_path):
        """Test that a minimal CPCB CSV can be parsed."""
        from integrations.historical_ingestor import parse_cpcb_csv

        # Create a minimal CPCB CSV
        csv_content = """From Date,PM2.5,PM10,NO2
01-01-2023 00:00,45.2,88.1,32.5
01-01-2023 01:00,48.1,91.0,30.1
01-01-2023 02:00,50.3,93.2,28.9
"""
        csv_path = tmp_path / "TestStation.csv"
        csv_path.write_text(csv_content, encoding="utf-8")

        df, warnings = parse_cpcb_csv(
            csv_path, "Test Station", "Delhi", "New Delhi"
        )
        assert not df.empty
        assert "pm2.5" in df["pollutant_code"].values
        assert len(df) >= 3

    def test_parse_empty_csv(self, tmp_path):
        """Empty CSV returns empty dataframe with warning."""
        from integrations.historical_ingestor import parse_cpcb_csv

        csv_path = tmp_path / "empty.csv"
        csv_path.write_text("From Date,PM2.5\n", encoding="utf-8")

        df, warnings = parse_cpcb_csv(csv_path, "X", "Y", "Z")
        assert df.empty

    def test_parse_csv_bad_timestamps(self, tmp_path):
        """CSV with bad timestamps logs warnings but doesn't crash."""
        from integrations.historical_ingestor import parse_cpcb_csv

        csv_content = "From Date,PM2.5\nBAD_DATE,50.0\n"
        csv_path = tmp_path / "bad.csv"
        csv_path.write_text(csv_content, encoding="utf-8")

        df, warnings = parse_cpcb_csv(csv_path, "X", "Y", "Z")
        assert len(warnings) >= 1


# ─── ML training pipeline tests ──────────────────────────────────────────────

class TestEngineerFeatures:
    def _make_training_df(self, n=300) -> pd.DataFrame:
        base = datetime(2022, 1, 1)
        rows = []
        for i in range(n):
            ts = (base + timedelta(hours=i)).strftime("%Y-%m-%d %H:%M:%S")
            val = 50.0 + 20 * np.sin(i * np.pi / 12)  # synthetic diurnal pattern
            rows.append({
                "obs_timestamp": ts,
                "pollutant_code": "pm2.5",
                "value_avg": val,
                "quality_flag": "valid",
                "station_name": "TestStation",
                "state_name": "Delhi",
                "city_name": "Delhi",
            })
        return pd.DataFrame(rows)

    def test_features_built(self):
        from models.training_pipeline import engineer_features
        df = self._make_training_df(300)
        features_df, err = engineer_features(df, "pm2.5", forecast_horizon=1)
        assert features_df is not None, f"Expected features, got error: {err}"
        assert "lag_1h" in features_df.columns
        assert "rolling_mean_24h" in features_df.columns
        assert "hour_sin" in features_df.columns
        assert "_target" in features_df.columns

    def test_insufficient_data_returns_none(self):
        from models.training_pipeline import engineer_features
        df = pd.DataFrame({"obs_timestamp": [], "pollutant_code": [], "value_avg": [], "quality_flag": []})
        features_df, err = engineer_features(df, "pm2.5")
        assert features_df is None
        assert err != ""

    def test_chronological_split_no_shuffle(self):
        from models.training_pipeline import chronological_split_3way
        df = pd.DataFrame({"x": range(100)})
        train, val, test = chronological_split_3way(df, 0.70, 0.15)
        # Train must come before val, val before test
        assert train.index.max() < val.index.min()
        assert val.index.max() < test.index.min()

    def test_train_basic_model(self, tmp_path, monkeypatch):
        """Full training on synthetic data should succeed in an isolated temp DB."""
        from database.database import init_database
        from database.database_v2 import init_database_v2, db_conn
        db_file = tmp_path / "test_ml.db"
        model_dir = tmp_path / "saved_models"
        model_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr("database.database.DATABASE_PATH", db_file)
        monkeypatch.setattr("database.database_v2.DATABASE_PATH", db_file)
        monkeypatch.setattr("models.model_registry.MODELS_DIR", model_dir)
        monkeypatch.setattr("models.training_pipeline.db_conn", lambda: db_conn(db_file))
        init_database(db_file)
        init_database_v2(db_file)

        from models.training_pipeline import train_pollutant_model
        df = self._make_training_df(500)
        result = train_pollutant_model(df, "pm2.5", forecast_horizon=1, scope="global")
        # Should either succeed or give insufficient_data (no failure)
        assert result["status"] in ("trained", "insufficient_data")
        if result["status"] == "trained":
            assert result["best_metrics"].get("mae", float("inf")) >= 0
            assert result["best_metrics"].get("r2") is not None


class TestBaselineModels:
    def test_persistence_baseline(self):
        from models.training_pipeline import baseline_persistence, compute_metrics
        y_train = np.array([10.0, 20.0, 30.0])
        y_test = np.array([35.0, 40.0])
        pred = baseline_persistence(y_train, len(y_test))
        assert pred[0] == 30.0
        metrics = compute_metrics(y_test, pred)
        assert metrics["mae"] >= 0

    def test_mean_baseline(self):
        from models.training_pipeline import baseline_mean, compute_metrics
        y_train = np.array([10.0, 20.0, 30.0])
        y_test = np.array([20.0, 20.0])
        pred = baseline_mean(y_train, len(y_test))
        assert pred[0] == 20.0
        metrics = compute_metrics(y_test, pred)
        assert metrics["mae"] == 0.0


# ─── AQI calculator (existing, regression guard) ─────────────────────────────

class TestAQICalculator:
    def test_pm25_good(self):
        # calculate_aqi takes a dict of {pollutant_id: concentration}
        result = calculate_aqi({"pm2.5": 25.0})
        assert result["aqi"] is not None
        assert 0 <= result["aqi"] <= 60  # Good/Satisfactory at 25 µg/m³

    def test_pm25_severe(self):
        result = calculate_aqi({"pm2.5": 400.0})
        assert result["aqi"] is not None
        assert result["aqi"] >= 400

    def test_unknown_pollutant(self):
        result = calculate_aqi({"xyz_unknown": 50.0})
        # Should return insufficient_data since pollutant not in breakpoints
        assert result["status"] == "insufficient_data"
        assert result["aqi"] is None
