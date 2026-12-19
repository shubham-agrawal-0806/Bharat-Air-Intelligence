"""
models/model_evaluation.py
Evaluation metrics and baseline comparisons.
"""

import logging
import math
from typing import Dict, Any, Optional

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

logger = logging.getLogger("ml.evaluation")


def evaluate(
    y_true: pd.Series,
    y_pred: np.ndarray,
    model_name: str = "model",
) -> Dict[str, Any]:
    """Compute MAE, RMSE, R²."""
    y_true_arr = np.array(y_true)
    mae  = mean_absolute_error(y_true_arr, y_pred)
    rmse = math.sqrt(mean_squared_error(y_true_arr, y_pred))
    r2   = r2_score(y_true_arr, y_pred)
    return {
        "model_name": model_name,
        "mae":  round(mae, 4),
        "rmse": round(rmse, 4),
        "r2":   round(r2, 4),
        "n_test": len(y_true_arr),
    }


def baseline_mean_prediction(y_train: pd.Series, y_test: pd.Series) -> Dict[str, Any]:
    """Predict the training mean for all test samples (simplest baseline)."""
    baseline_val = float(y_train.mean())
    pred = np.full(len(y_test), baseline_val)
    result = evaluate(y_test, pred, model_name="baseline_mean")
    result["baseline_value"] = round(baseline_val, 4)
    return result


def baseline_persistence_prediction(y_test: pd.Series, y_lag1: pd.Series) -> Dict[str, Any]:
    """One-hour-ahead persistence baseline: next-hour prediction = latest valid observation (lag_1)."""
    return evaluate(y_test, np.array(y_lag1, dtype=float), model_name="baseline_persistence")


def compare_to_baseline(
    model_metrics: Dict[str, Any],
    baseline_metrics: Dict[str, Any],
) -> Dict[str, Any]:
    """Return a comparison dict showing improvement over baseline."""
    mae_improvement = baseline_metrics["mae"] - model_metrics["mae"]
    rmse_improvement = baseline_metrics["rmse"] - model_metrics["rmse"]
    return {
        "model_mae": model_metrics["mae"],
        "model_rmse": model_metrics["rmse"],
        "model_r2": model_metrics.get("r2"),
        "baseline_mae": baseline_metrics["mae"],
        "baseline_rmse": baseline_metrics["rmse"],
        "mae_improvement": round(mae_improvement, 4),
        "rmse_improvement": round(rmse_improvement, 4),
        "beats_baseline": mae_improvement > 0,
    }
