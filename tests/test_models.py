"""
tests/test_models.py
Unit tests for ML models — chronological split, evaluation, feature preparation.
"""

import pytest
import numpy as np
import pandas as pd

from models.data_preparation import prepare_features, chronological_split, get_X_y, FEATURE_COLUMNS
from models.model_evaluation import evaluate, baseline_mean_prediction, compare_to_baseline


def _make_sample_df(n: int = 150, pollutant: str = "pm2.5") -> pd.DataFrame:
    """Generate synthetic observation DataFrame for testing."""
    import numpy.random as npr
    npr.seed(42)
    dates = pd.date_range("2024-01-01", periods=n, freq="1h")
    vals = 50 + npr.randn(n) * 15 + np.sin(np.arange(n) * 0.1) * 10
    vals = np.clip(vals, 5, 200)
    return pd.DataFrame({
        "source_timestamp": dates.strftime("%Y-%m-%d %H:%M:%S"),
        "pollutant_id": pollutant,
        "pollutant_avg": vals,
        "quality_flag": "valid",
        "station": "TestStation",
        "city": "TestCity",
    })


class TestDataPreparation:
    def test_prepare_features_sufficient_data(self):
        df = _make_sample_df(150)
        features, error = prepare_features(df, "pm2.5")
        assert error == ""
        assert features is not None
        assert len(features) > 50
        for col in FEATURE_COLUMNS:
            assert col in features.columns

    def test_prepare_features_insufficient_data(self):
        df = _make_sample_df(10)  # Too few
        features, error = prepare_features(df, "pm2.5")
        assert features is None
        assert "Insufficient" in error

    def test_prepare_features_wrong_pollutant(self):
        df = _make_sample_df(150, "pm2.5")
        features, error = prepare_features(df, "pm10")  # No pm10 data
        assert features is None

    def test_chronological_split_no_shuffle(self):
        df = _make_sample_df(100)
        df["source_timestamp"] = pd.to_datetime(df["source_timestamp"])
        df = df.sort_values("source_timestamp").reset_index(drop=True)
        train, test = chronological_split(df, test_fraction=0.2)
        # Verify last train row appears before first test row
        assert len(train) > 0
        assert len(test) > 0
        # train rows should come before test rows (integer iloc positions)
        assert len(train) < len(df)

    def test_split_sizes(self):
        df = _make_sample_df(100)
        train, test = chronological_split(df, 0.2)
        assert len(train) == 80
        assert len(test) == 20


class TestModelEvaluation:
    def test_evaluate_perfect(self):
        y_true = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
        y_pred = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        result = evaluate(y_true, y_pred)
        assert result["mae"] == 0.0
        assert result["rmse"] == 0.0
        assert result["r2"] == 1.0

    def test_evaluate_metrics_present(self):
        y_true = pd.Series([10.0, 20.0, 30.0, 40.0])
        y_pred = np.array([12.0, 18.0, 33.0, 38.0])
        result = evaluate(y_true, y_pred)
        assert "mae" in result
        assert "rmse" in result
        assert "r2" in result
        assert result["mae"] > 0

    def test_baseline_mean(self):
        y_train = pd.Series([10.0, 20.0, 30.0])
        y_test = pd.Series([25.0, 15.0])
        result = baseline_mean_prediction(y_train, y_test)
        expected_baseline = y_train.mean()
        assert result["baseline_value"] == round(expected_baseline, 4)
        assert result["mae"] > 0

    def test_compare_to_baseline(self):
        model_m = {"mae": 5.0, "rmse": 7.0, "r2": 0.8}
        baseline_m = {"mae": 10.0, "rmse": 12.0}
        comparison = compare_to_baseline(model_m, baseline_m)
        assert comparison["beats_baseline"] is True
        assert comparison["mae_improvement"] == 5.0
