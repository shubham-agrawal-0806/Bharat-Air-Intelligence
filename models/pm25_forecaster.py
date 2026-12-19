"""
models/pm25_forecaster.py
PM2.5 forecasting model (Random Forest, chronological split).
"""

from typing import Any, Dict, Optional
import pandas as pd

from models.base_forecaster import train_forecaster, predict_next_for_pollutant

MODEL_NAME = "pm25_rf"
POLLUTANT = "pm2.5"


def train(
    df: pd.DataFrame,
    station: Optional[str] = None,
    city: Optional[str] = None,
    horizon_hours: int = 1,
) -> Dict[str, Any]:
    return train_forecaster(df, POLLUTANT, MODEL_NAME, station=station, city=city, horizon_hours=horizon_hours)


def predict_next(
    latest_obs: pd.Series,
    n_steps: int = 1,
    city: Optional[str] = None,
    station: Optional[str] = None,
    horizon_hours: int = 1,
) -> Optional[Dict[str, Any]]:
    return predict_next_for_pollutant(
        latest_obs, POLLUTANT, MODEL_NAME, city=city, station=station, horizon_hours=horizon_hours
    )
