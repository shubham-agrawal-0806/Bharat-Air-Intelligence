"""
models/anomaly_detector.py
Isolation Forest anomaly detection on pollutant observations.
"""

import logging
from typing import Dict, Any, List, Optional

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from config.constants import ANOMALY_CONTAMINATION, MIN_TRAINING_RECORDS
from models.model_registry import save_model, load_model, load_metadata

logger = logging.getLogger("ml.anomaly")

MODEL_NAME = "anomaly_isolation_forest"


def detect_anomalies(
    df: pd.DataFrame,
    pollutant: Optional[str] = None,
    contamination: float = ANOMALY_CONTAMINATION,
    retrain: bool = True,
) -> pd.DataFrame:
    """
    Run Isolation Forest on the DataFrame to detect anomalous readings.
    Adds an 'anomaly' column: True = anomalous observation.
    Returns the DataFrame with 'anomaly' and 'anomaly_score' columns added.
    """
    if df.empty:
        return df

    work = df.copy()

    if pollutant:
        work = work[work["pollutant_id"] == pollutant]

    # Only use valid numeric rows
    numeric_df = work[work["pollutant_avg"].notna()].copy()

    if len(numeric_df) < MIN_TRAINING_RECORDS:
        logger.warning(
            "Anomaly detection skipped: only %d valid records (need %d).",
            len(numeric_df), MIN_TRAINING_RECORDS,
        )
        df["anomaly"] = False
        df["anomaly_score"] = np.nan
        return df

    # Features: pollutant_avg (and min/max if available)
    feature_cols = ["pollutant_avg"]
    for col in ("pollutant_min", "pollutant_max"):
        if col in numeric_df.columns and numeric_df[col].notna().sum() > MIN_TRAINING_RECORDS // 2:
            feature_cols.append(col)

    X = numeric_df[feature_cols].fillna(numeric_df[feature_cols].median())

    if retrain:
        iso = IsolationForest(
            n_estimators=100,
            contamination=contamination,
            random_state=42,
        )
        iso.fit(X)
        save_model(iso, MODEL_NAME, {
            "features": feature_cols,
            "contamination": contamination,
            "n_training": len(X),
            "pollutant": pollutant or "all",
        })
    else:
        iso = load_model(MODEL_NAME)
        if iso is None:
            logger.warning("Anomaly model not found — retraining.")
            return detect_anomalies(df, pollutant, contamination, retrain=True)

    preds = iso.predict(X)         # -1 = anomaly, 1 = normal
    scores = iso.score_samples(X)  # negative unbounded; more negative = more anomalous

    numeric_df["anomaly"] = preds == -1
    numeric_df["anomaly_score"] = scores

    # Merge back
    df = df.merge(
        numeric_df[["anomaly", "anomaly_score"]],
        left_index=True,
        right_index=True,
        how="left",
    )
    df["anomaly"] = df["anomaly"].fillna(False)

    n_anomalies = int(df["anomaly"].sum())
    logger.info("Anomaly detection complete: %d / %d flagged.", n_anomalies, len(df))
    return df


def get_anomaly_summary(df: pd.DataFrame) -> Dict[str, Any]:
    """Return a summary of flagged anomalies."""
    if "anomaly" not in df.columns:
        return {"total": 0, "anomalies": 0, "anomaly_rate_pct": 0.0, "top_cities": []}

    total = len(df)
    anomalies_df = df[df["anomaly"] == True]
    n = len(anomalies_df)

    top_cities: List[str] = []
    if "city" in anomalies_df.columns and not anomalies_df.empty:
        top_cities = (
            anomalies_df["city"].value_counts().head(5).index.tolist()
        )

    return {
        "total": total,
        "anomalies": n,
        "anomaly_rate_pct": round(100 * n / total, 1) if total else 0.0,
        "top_cities": top_cities,
    }
