"""
models/data_preparation.py
Timestamp-aligned feature engineering for ML forecasting.

Strict temporal correctness:
- Groups strictly by station (no cross-station mixing).
- Missing hours remain missing (no interpolation or fabricated readings).
- Training pairs (t -> t + horizon_hours) are constructed by exact timestamp lookup;
  pairs with missing target or missing required hourly lags are excluded.
- Rolling averages (3h, 6h) use only continuous preceding hourly observations.
- Freshness checks flag or refuse stale observations.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd

from config.constants import MIN_TRAINING_RECORDS, MIN_TEST_RECORDS

logger = logging.getLogger("ml.data_prep")

IST_TZ = timezone(timedelta(hours=5, minutes=30))

FEATURE_COLUMNS = [
    "hour",
    "day_of_week",
    "day_of_month",
    "month",
    "is_weekend",
    "lag_1",
    "lag_2",
    "lag_3",
    "rolling_mean_3",
    "rolling_std_3",
    "rolling_mean_6",
]
TARGET_COLUMN = "pollutant_avg"


def _resolve_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize v2 or v1 DataFrame column names to canonical internal names."""
    out = df.copy()
    if "pollutant_id" not in out.columns and "pollutant_code" in out.columns:
        out["pollutant_id"] = out["pollutant_code"]
    if "pollutant_avg" not in out.columns and "value_avg" in out.columns:
        out["pollutant_avg"] = out["value_avg"]
    if "source_timestamp" not in out.columns and "obs_timestamp" in out.columns:
        out["source_timestamp"] = out["obs_timestamp"]
    if "station" not in out.columns and "station_name" in out.columns:
        out["station"] = out["station_name"]
    if "station" not in out.columns:
        out["station"] = "default_station"
    if "quality_flag" not in out.columns:
        out["quality_flag"] = "valid"
    if "data_source" not in out.columns:
        out["data_source"] = "unknown"
    return out


def prepare_features(
    df: pd.DataFrame,
    pollutant: str,
    station: Optional[str] = None,
    horizon_hours: int = 1,
    diagnostics: Optional[Dict[str, int]] = None,
) -> Tuple[Optional[pd.DataFrame], str]:
    """
    Build a strictly timestamp-aligned feature DataFrame for `horizon_hours`-ahead
    forecasting.

    For each valid hourly observation at origin timestamp `t`:
    - Target = exact observation at `t + horizon_hours`
    - lag_1  = observation at `t`
    - lag_2  = exact observation at `t - 1h`
    - lag_3  = exact observation at `t - 2h`
    - rolling_mean_3 / rolling_std_3 = stats over exact `{t, t-1h, t-2h}`
    - rolling_mean_6 = mean over exact `{t, t-1h, t-2h, t-3h, t-4h, t-5h}`
    Pairs missing any required exact hourly timestamp are excluded.
    """
    diag = diagnostics if diagnostics is not None else {}

    if df.empty:
        diag["stage_1_raw"] = 0
        return None, "No data available."

    work = _resolve_columns(df)
    diag["stage_1_raw"] = len(work)

    pol_norm = pollutant.strip().lower()
    pdata = work[
        (work["pollutant_id"].astype(str).str.strip().str.lower() == pol_norm)
        & work["pollutant_avg"].notna()
        & work["quality_flag"].isin(["valid", "zero"])
    ].copy()

    if station:
        pdata = pdata[pdata["station"] == station]

    diag["stage_2_valid"] = len(pdata)
    if len(pdata) < MIN_TRAINING_RECORDS + MIN_TEST_RECORDS:
        return None, (
            f"Insufficient data: {len(pdata)} valid records found for {pollutant}. "
            f"Need at least {MIN_TRAINING_RECORDS + MIN_TEST_RECORDS}."
        )

    pdata["source_timestamp"] = pd.to_datetime(pdata["source_timestamp"], errors="coerce")
    pdata = pdata.dropna(subset=["source_timestamp"])
    pdata = pdata.sort_values(["station", "source_timestamp"]).reset_index(drop=True)
    pdata = pdata.drop_duplicates(subset=["station", "source_timestamp"], keep="last")
    diag["stage_3_timestamped"] = len(pdata)

    # Align to hourly buckets without fabricating missing hours
    pdata["_hour_ts"] = pdata["source_timestamp"].dt.floor("h")
    agg_cols: Dict[str, Any] = {"pollutant_avg": "mean", "data_source": "first"}
    for extra in ("city", "state"):
        if extra in pdata.columns:
            agg_cols[extra] = "first"
    hourly = (
        pdata.groupby(["station", "_hour_ts"], as_index=False)
        .agg(agg_cols)
        .rename(columns={"_hour_ts": "obs_ts"})
        .sort_values(["station", "obs_ts"])
        .reset_index(drop=True)
    )
    diag["stage_4_hourly_aligned"] = len(hourly)

    # Exact timestamp lookup indexed by (station, obs_ts)
    val_lookup = hourly.set_index(["station", "obs_ts"])["pollutant_avg"]

    base = hourly.copy()
    st_idx = base["station"]
    ts_idx = base["obs_ts"]

    def _lookup(offset_hours: int) -> pd.Series:
        shifted_ts = ts_idx + pd.Timedelta(hours=offset_hours)
        keys = pd.MultiIndex.from_arrays([st_idx, shifted_ts])
        return pd.Series(val_lookup.reindex(keys).to_numpy(), index=base.index)

    base["target_ts"] = ts_idx + pd.Timedelta(hours=horizon_hours)
    base["target_val"] = _lookup(horizon_hours)
    base["lag_1"] = base["pollutant_avg"]
    base["lag_2"] = _lookup(-1)
    base["lag_3"] = _lookup(-2)
    lag_4 = _lookup(-3)
    lag_5 = _lookup(-4)
    lag_6 = _lookup(-5)

    # Require continuous 6-hour window + exact target at t + horizon_hours
    valid_mask = (
        base["target_val"].notna()
        & base["lag_1"].notna()
        & base["lag_2"].notna()
        & base["lag_3"].notna()
        & lag_4.notna()
        & lag_5.notna()
        & lag_6.notna()
    )
    aligned = base.loc[valid_mask].copy()
    if aligned.empty:
        diag["stage_5_features"] = 0
        return None, (
            f"Insufficient continuous hourly data for {pollutant} at {horizon_hours}h horizon: 0 aligned pairs."
        )

    l3_arr = aligned[["lag_1", "lag_2", "lag_3"]].to_numpy(dtype=float)
    l6_arr = pd.concat(
        [aligned[["lag_1", "lag_2", "lag_3"]], lag_4.loc[aligned.index], lag_5.loc[aligned.index], lag_6.loc[aligned.index]],
        axis=1,
    ).to_numpy(dtype=float)

    aligned["rolling_mean_3"] = l3_arr.mean(axis=1)
    aligned["rolling_std_3"] = l3_arr.std(axis=1, ddof=1)
    aligned["rolling_mean_6"] = l6_arr.mean(axis=1)

    t_tgt = aligned["target_ts"]
    aligned["hour"] = t_tgt.dt.hour
    aligned["day_of_week"] = t_tgt.dt.dayofweek
    aligned["day_of_month"] = t_tgt.dt.day
    aligned["month"] = t_tgt.dt.month
    aligned["is_weekend"] = (t_tgt.dt.dayofweek >= 5).astype(int)

    aligned["origin_timestamp"] = aligned["obs_ts"]
    aligned["source_timestamp"] = aligned["target_ts"]
    aligned["pollutant_avg"] = aligned["target_val"]

    aligned = aligned.sort_values("source_timestamp").reset_index(drop=True)
    diag["stage_5_features"] = len(aligned)
    logger.info(
        "[ML Prep %s %dh] raw=%d valid=%d ts=%d hourly=%d aligned_pairs=%d",
        pollutant, horizon_hours,
        diag["stage_1_raw"], diag["stage_2_valid"], diag["stage_3_timestamped"],
        diag["stage_4_hourly_aligned"], diag["stage_5_features"],
    )

    if len(aligned) < MIN_TRAINING_RECORDS + MIN_TEST_RECORDS:
        return None, (
            f"Insufficient data after exact {horizon_hours}h timestamp alignment: {len(aligned)} rows. "
            f"Need at least {MIN_TRAINING_RECORDS + MIN_TEST_RECORDS}."
        )

    return aligned, ""


def prepare_latest_feature_row(
    df: pd.DataFrame,
    pollutant: str,
    station: Optional[str] = None,
    horizon_hours: int = 1,
    max_age_hours: float = 24.0,
    reference_now: Optional[datetime] = None,
) -> Tuple[Optional[pd.Series], str]:
    """
    Build a strictly timestamp-aligned feature vector from the latest continuous
    hourly observations for a city/station, with freshness validation.
    """
    if df.empty:
        return None, "No observations available."

    work = _resolve_columns(df)
    pol_norm = pollutant.strip().lower()
    pdata = work[
        (work["pollutant_id"].astype(str).str.strip().str.lower() == pol_norm)
        & work["pollutant_avg"].notna()
        & work["quality_flag"].isin(["valid", "zero"])
    ].copy()

    if station:
        pdata = pdata[pdata["station"] == station]

    if pdata.empty:
        return None, f"No valid {pollutant.upper()} observations found."

    pdata["source_timestamp"] = pd.to_datetime(pdata["source_timestamp"], errors="coerce")
    pdata = pdata.dropna(subset=["source_timestamp"]).sort_values("source_timestamp")

    latest_station = str(pdata.iloc[-1]["station"])
    st_df = pdata[pdata["station"] == latest_station].copy()
    st_df["_hour_ts"] = st_df["source_timestamp"].dt.floor("h")
    st_df = (
        st_df.groupby("_hour_ts", as_index=False)
        .agg({"pollutant_avg": "mean", "data_source": "first"})
        .rename(columns={"_hour_ts": "obs_ts"})
        .sort_values("obs_ts")
        .reset_index(drop=True)
    )

    latest_row = st_df.iloc[-1]
    t_latest: pd.Timestamp = latest_row["obs_ts"]
    data_source = str(latest_row["data_source"])

    # Freshness check against current IST time
    now_ist = reference_now or datetime.now(IST_TZ).replace(tzinfo=None)
    age_hours = max(0.0, (now_ist - t_latest.to_pydatetime()).total_seconds() / 3600.0)
    is_stale = age_hours > max_age_hours
    if is_stale:
        return None, (
            f"Latest observation for {latest_station} is stale ({age_hours:.1f}h old, "
            f"recorded at {t_latest}). Refusing to generate a misleading {horizon_hours}h-ahead forecast."
        )

    # Require exact continuous hourly readings at t, t-1h, t-2h (and t-3h..t-5h for 6h rolling)
    ts_map = dict(zip(st_df["obs_ts"], st_df["pollutant_avg"].astype(float)))
    required_offsets = [0, -1, -2, -3, -4, -5]
    missing = [off for off in required_offsets if (t_latest + pd.Timedelta(hours=off)) not in ts_map]
    if missing:
        return None, (
            f"Missing continuous hourly observations for {latest_station} near {t_latest} "
            f"(missing hour offsets: {missing}). Cannot compute exact rolling features without fabricating data."
        )

    l1 = ts_map[t_latest]
    l2 = ts_map[t_latest - pd.Timedelta(hours=1)]
    l3 = ts_map[t_latest - pd.Timedelta(hours=2)]
    l6_vals = [ts_map[t_latest - pd.Timedelta(hours=i)] for i in range(6)]

    target_ts = t_latest + pd.Timedelta(hours=horizon_hours)
    row = pd.Series({
        "hour": int(target_ts.hour),
        "day_of_week": int(target_ts.dayofweek),
        "day_of_month": int(target_ts.day),
        "month": int(target_ts.month),
        "is_weekend": int(target_ts.dayofweek >= 5),
        "lag_1": float(l1),
        "lag_2": float(l2),
        "lag_3": float(l3),
        "rolling_mean_3": float(np.mean([l1, l2, l3])),
        "rolling_std_3": float(np.std([l1, l2, l3], ddof=1)),
        "rolling_mean_6": float(np.mean(l6_vals)),
        "_station": latest_station,
        "_data_source": data_source,
        "_latest_timestamp": str(t_latest),
        "_target_timestamp": str(target_ts),
        "_age_hours": round(age_hours, 2),
        "_latest_value": float(l1),
    })
    return row, ""


def chronological_split(
    df: pd.DataFrame,
    test_fraction: float = 0.2,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Split time-ordered DataFrame chronologically (no shuffling)."""
    n = len(df)
    split_idx = int(n * (1 - test_fraction))
    return df.iloc[:split_idx].copy(), df.iloc[split_idx:].copy()


def get_X_y(
    df: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.Series]:
    """Extract feature matrix X and target vector y."""
    available = [c for c in FEATURE_COLUMNS if c in df.columns]
    return df[available], df[TARGET_COLUMN]
