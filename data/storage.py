"""
data/storage.py
Query helpers that expose the database content as pandas DataFrames.
Used by all analytics and dashboard modules.
"""

import logging
from typing import List, Optional

import pandas as pd

from database.database import get_connection

logger = logging.getLogger(__name__)


def _conn():
    return get_connection()


def get_observations_df(
    state: Optional[str] = None,
    city: Optional[str] = None,
    station: Optional[str] = None,
    pollutant: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 50000,
    quality_flags: Optional[List[str]] = None,
) -> pd.DataFrame:
    """
    Return a DataFrame of observations joined with location and station info.
    Applies optional filters.
    """
    conn = _conn()
    try:
        sql = """
            SELECT
                o.id,
                l.country,
                l.state,
                l.city,
                s.station_name  AS station,
                o.pollutant_id,
                o.pollutant_raw,
                o.pollutant_min,
                o.pollutant_max,
                o.pollutant_avg,
                o.pollutant_unit,
                o.source_timestamp,
                o.retrieval_timestamp,
                o.quality_flag,
                o.batch_id
            FROM observations o
            JOIN stations s ON s.id = o.station_id
            JOIN locations l ON l.id = s.location_id
            WHERE 1=1
        """
        params = []

        if state:
            sql += " AND l.state = ?"
            params.append(state)
        if city:
            sql += " AND l.city = ?"
            params.append(city)
        if station:
            sql += " AND s.station_name = ?"
            params.append(station)
        if pollutant:
            sql += " AND o.pollutant_id = ?"
            params.append(pollutant)
        if start_date:
            sql += " AND o.source_timestamp >= ?"
            params.append(start_date)
        if end_date:
            sql += " AND o.source_timestamp <= ?"
            params.append(end_date)
        if quality_flags:
            placeholders = ",".join("?" * len(quality_flags))
            sql += f" AND o.quality_flag IN ({placeholders})"
            params.extend(quality_flags)

        sql += " ORDER BY o.source_timestamp DESC LIMIT ?"
        params.append(limit)

        df = pd.read_sql_query(sql, conn, params=params)
        return df
    except Exception as exc:
        logger.error("Error fetching observations: %s", exc)
        return pd.DataFrame()
    finally:
        conn.close()


def get_historical_observations_df(
    state: Optional[str] = None,
    city: Optional[str] = None,
    station: Optional[str] = None,
    pollutant: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 200000,
    quality_flags: Optional[List[str]] = None,
) -> pd.DataFrame:
    """
    Return historical hourly observations from the v2 air_quality_observations table
    (OpenAQ v3 + AQMSAT hourly, excluding daily AQI and monthly averages).
    Falls back to legacy observations if v2 has no matching rows.
    """
    conn = _conn()
    try:
        flags = quality_flags or ["valid", "zero"]
        placeholders = ",".join("?" * len(flags))
        sql = f"""
            SELECT
                aqo.id,
                'India' AS country,
                COALESCE(s.name, 'Unknown') AS state,
                COALESCE(c.name, 'Unknown') AS city,
                COALESCE(sm.station_name, 'Unknown') AS station,
                aqo.pollutant_code AS pollutant_id,
                aqo.pollutant_code,
                aqo.pollutant_raw,
                aqo.value_min AS pollutant_min,
                aqo.value_max AS pollutant_max,
                aqo.value_avg AS pollutant_avg,
                aqo.value_avg,
                aqo.unit AS pollutant_unit,
                aqo.obs_timestamp AS source_timestamp,
                aqo.obs_timestamp,
                aqo.obs_timestamp_utc,
                aqo.timezone,
                aqo.retrieval_timestamp,
                aqo.quality_flag,
                aqo.source_type,
                ds.name AS data_source
            FROM air_quality_observations aqo
            LEFT JOIN station_master sm ON sm.id = aqo.station_master_id
            LEFT JOIN cities c ON c.id = sm.city_id
            LEFT JOIN states s ON s.id = sm.state_id
            LEFT JOIN data_sources ds ON ds.id = aqo.data_source_id
            LEFT JOIN ingestion_jobs ij ON ij.id = aqo.ingestion_job_id
            WHERE aqo.value_avg IS NOT NULL
              AND aqo.pollutant_code != 'aqi'
              AND aqo.source_type IN ('historical', 'live')
              AND (ij.job_type IS NULL OR ij.job_type NOT IN ('monthly_avg', 'daily_aqi'))
              AND (sm.station_name IS NULL OR sm.station_name NOT LIKE '%(Monthly Average)%')
              AND aqo.quality_flag IN ({placeholders})
        """
        params: List = list(flags)
        if state:
            sql += " AND s.name = ?"
            params.append(state)
        if city:
            sql += " AND c.name = ?"
            params.append(city)
        if station:
            sql += " AND sm.station_name = ?"
            params.append(station)
        if pollutant:
            sql += " AND aqo.pollutant_code = ?"
            params.append(pollutant)
        if start_date:
            sql += " AND aqo.obs_timestamp >= ?"
            params.append(start_date)
        if end_date:
            sql += " AND aqo.obs_timestamp <= ?"
            params.append(end_date)

        # Prefer OpenAQ v3 hourly over AQMSAT when both exist, ordered most-recent first for limit,
        # then callers sort chronologically.
        sql += " ORDER BY aqo.obs_timestamp DESC LIMIT ?"
        params.append(limit)

        df = pd.read_sql_query(sql, conn, params=params)
        if not df.empty:
            return df
    except Exception as exc:
        logger.warning("v2 historical query failed, falling back to v1: %s", exc)
    finally:
        conn.close()

    return get_observations_df(
        state=state,
        city=city,
        station=station,
        pollutant=pollutant,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        quality_flags=quality_flags,
    )


def get_cities() -> List[str]:
    conn = _conn()
    try:
        v1 = {r[0] for r in conn.execute("SELECT DISTINCT city FROM locations WHERE city IS NOT NULL").fetchall()}
        try:
            v2 = {r[0] for r in conn.execute("SELECT DISTINCT name FROM cities WHERE name IS NOT NULL AND name != 'Unknown'").fetchall()}
        except Exception:
            v2 = set()
        return sorted(v1 | v2)
    finally:
        conn.close()


def get_stations_for_city(city: str) -> List[str]:
    """Return all monitoring station names for a city across v2 station_master and v1 stations."""
    conn = _conn()
    try:
        v1 = {
            r[0]
            for r in conn.execute(
                """SELECT DISTINCT s.station_name
                   FROM stations s JOIN locations l ON l.id = s.location_id
                   WHERE l.city = ?""",
                (city,),
            ).fetchall()
        }
        try:
            v2 = {
                r[0]
                for r in conn.execute(
                    """SELECT DISTINCT sm.station_name
                       FROM station_master sm
                       JOIN cities c ON c.id = sm.city_id
                       WHERE c.name = ? AND sm.station_name NOT LIKE '%(Monthly Average)%'""",
                    (city,),
                ).fetchall()
            }
        except Exception:
            v2 = set()
        return sorted(v1 | v2)
    finally:
        conn.close()


def get_india_station_map_data() -> pd.DataFrame:
    """
    Return station metadata (including actual coordinates where available) and
    latest valid PM2.5 / PM10 measurements for the India monitoring map.
    Never invents coordinates or measurements.
    """
    conn = _conn()
    try:
        sql = """
            SELECT
                sm.id AS station_master_id,
                sm.station_name,
                COALESCE(c.name, 'Unknown') AS city,
                COALESCE(s.name, 'Unknown') AS state,
                sm.latitude,
                sm.longitude,
                sm.source_name,
                MAX(CASE WHEN aqo.pollutant_code = 'pm2.5' THEN aqo.obs_timestamp END) AS pm25_ts,
                MAX(CASE WHEN aqo.pollutant_code = 'pm10' THEN aqo.obs_timestamp END) AS pm10_ts
            FROM station_master sm
            LEFT JOIN cities c ON c.id = sm.city_id
            LEFT JOIN states s ON s.id = sm.state_id
            LEFT JOIN air_quality_observations aqo
              ON aqo.station_master_id = sm.id
             AND aqo.pollutant_code IN ('pm2.5', 'pm10')
             AND aqo.quality_flag IN ('valid', 'zero')
             AND aqo.value_avg IS NOT NULL
            WHERE sm.station_name NOT LIKE '%(Monthly Average)%'
            GROUP BY sm.id
        """
        st_df = pd.read_sql_query(sql, conn)
        if st_df.empty:
            return st_df

        # Fetch actual latest values for those (station_master_id, timestamp) pairs
        pm25_vals = pd.read_sql_query(
            """
            SELECT a.station_master_id, a.obs_timestamp AS pm25_ts, a.value_avg AS pm25_latest,
                   ds.name AS pm25_source
            FROM air_quality_observations a
            JOIN data_sources ds ON ds.id = a.data_source_id
            WHERE a.pollutant_code = 'pm2.5' AND a.quality_flag IN ('valid', 'zero')
            """,
            conn,
        ) if False else None  # Avoid full scan; use targeted lookup below

        latest_rows = conn.execute(
            """
            SELECT a.station_master_id, a.pollutant_code, a.value_avg, a.obs_timestamp, ds.name AS src
            FROM air_quality_observations a
            JOIN data_sources ds ON ds.id = a.data_source_id
            WHERE a.id IN (
                SELECT MAX(id)
                FROM air_quality_observations
                WHERE pollutant_code IN ('pm2.5', 'pm10')
                  AND quality_flag IN ('valid', 'zero')
                  AND value_avg IS NOT NULL
                GROUP BY station_master_id, pollutant_code
            )
            """
        ).fetchall()
        pm25_map = {}
        pm10_map = {}
        for r in latest_rows:
            if r["pollutant_code"] == "pm2.5":
                pm25_map[r["station_master_id"]] = (r["value_avg"], r["obs_timestamp"], r["src"])
            else:
                pm10_map[r["station_master_id"]] = (r["value_avg"], r["obs_timestamp"], r["src"])

        st_df["pm25_latest"] = st_df["station_master_id"].map(lambda i: pm25_map.get(i, (None, None, None))[0])
        st_df["pm25_ts"] = st_df["station_master_id"].map(lambda i: pm25_map.get(i, (None, None, None))[1])
        st_df["pm10_latest"] = st_df["station_master_id"].map(lambda i: pm10_map.get(i, (None, None, None))[0])
        st_df["pm10_ts"] = st_df["station_master_id"].map(lambda i: pm10_map.get(i, (None, None, None))[1])
        st_df["latest_ts"] = st_df[["pm25_ts", "pm10_ts"]].max(axis=1)
        st_df["has_coordinates"] = (
            st_df["latitude"].notna()
            & st_df["longitude"].notna()
            & (st_df["latitude"] != 0)
            & (st_df["longitude"] != 0)
        )
        return st_df
    except Exception as exc:
        logger.error("Error building India station map data: %s", exc)
        return pd.DataFrame()
    finally:
        conn.close()


def get_states() -> List[str]:
    conn = _conn()
    try:
        rows = conn.execute("SELECT DISTINCT state FROM locations ORDER BY state").fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


def get_stations(city: Optional[str] = None) -> List[str]:
    conn = _conn()
    try:
        if city:
            rows = conn.execute(
                """SELECT DISTINCT s.station_name
                   FROM stations s JOIN locations l ON l.id=s.location_id
                   WHERE l.city=? ORDER BY s.station_name""",
                (city,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT DISTINCT station_name FROM stations ORDER BY station_name"
            ).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


def get_pollutants() -> List[str]:
    conn = _conn()
    try:
        rows = conn.execute(
            "SELECT DISTINCT pollutant_id FROM observations ORDER BY pollutant_id"
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


def get_latest_per_station() -> pd.DataFrame:
    """Return the most recent observation per (station, pollutant)."""
    conn = _conn()
    try:
        sql = """
            SELECT
                l.state, l.city,
                s.station_name AS station,
                o.pollutant_id,
                o.pollutant_avg,
                o.pollutant_unit,
                o.quality_flag,
                o.source_timestamp,
                o.retrieval_timestamp
            FROM observations o
            JOIN stations s ON s.id = o.station_id
            JOIN locations l ON l.id = s.location_id
            WHERE o.id IN (
                SELECT MAX(id)
                FROM observations
                GROUP BY station_id, pollutant_id
            )
            ORDER BY l.city, s.station_name, o.pollutant_id
        """
        return pd.read_sql_query(sql, conn)
    except Exception as exc:
        logger.error("Error fetching latest per station: %s", exc)
        return pd.DataFrame()
    finally:
        conn.close()


def get_trend_data(
    pollutant: str,
    city: Optional[str] = None,
    station: Optional[str] = None,
    limit: int = 500,
) -> pd.DataFrame:
    """Return time-series observations for trend analysis."""
    return get_observations_df(
        city=city,
        station=station,
        pollutant=pollutant,
        quality_flags=["valid", "zero", "suspected_outlier"],
        limit=limit,
    ).sort_values("source_timestamp")
