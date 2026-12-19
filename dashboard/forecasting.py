"""
dashboard/forecasting.py
ML Forecasting dashboard page — timestamp-aligned multi-horizon forecasts,
freshness validation, source provenance, and actual-vs-predicted evaluation.
"""

import streamlit as st
import pandas as pd
import plotly.graph_objects as go

from data.storage import get_historical_observations_df, get_cities, get_stations_for_city
from models.data_preparation import prepare_latest_feature_row
from models.pm25_forecaster import train as train_pm25, predict_next as predict_pm25
from models.pm10_forecaster import train as train_pm10, predict_next as predict_pm10
from models.model_registry import load_metadata, load_model, list_models
from config.constants import MIN_TRAINING_RECORDS

SUPPORTED_HORIZONS = [1, 3, 6]


def _available_horizons_for(pollutant_prefix: str) -> list:
    """Return validated horizons (1h/3h/6h only; 24h excluded) whose model loads and beats persistence."""
    avail = []
    for h in SUPPORTED_HORIZONS:
        mname = pollutant_prefix if h == 1 else f"{pollutant_prefix}_{h}h"
        if load_model(mname) is not None:
            meta = load_metadata(mname) or {}
            if meta.get("beats_persistence", True):
                avail.append(h)
    return avail


def render():
    st.header("🔮 Prediction & Forecasting")
    st.caption(
        "Timestamp-aligned machine learning concentration forecasts (**Forecast PM2.5 / PM10 in µg/m³**, "
        "not official CPCB AQI). Missing hours are never fabricated."
    )

    # ── Training Controls ─────────────────────────────────────────────────────
    st.subheader("⚙️ Model Training")
    horizon_train = st.selectbox(
        "Training Horizon",
        SUPPORTED_HORIZONS,
        format_func=lambda h: f"{h}-hour ahead",
        key="train_horizon",
    )

    col1, col2 = st.columns(2)
    with col1:
        if st.button("🏋️ Train PM2.5 Model", use_container_width=True):
            df = get_historical_observations_df(pollutant="pm2.5", limit=200000)
            with st.spinner(f"Training {horizon_train}h PM2.5 model…"):
                result = train_pm25(df, horizon_hours=horizon_train)
            _show_training_result(result, f"PM2.5 ({horizon_train}h)")

    with col2:
        if st.button("🏋️ Train PM10 Model", use_container_width=True):
            df = get_historical_observations_df(pollutant="pm10", limit=200000)
            with st.spinner(f"Training {horizon_train}h PM10 model…"):
                result = train_pm10(df, horizon_hours=horizon_train)
            _show_training_result(result, f"PM10 ({horizon_train}h)")

    # ── Model Status & Evaluation ─────────────────────────────────────────────
    st.subheader("📋 Model Status & Evaluation")
    models = sorted(list_models())
    if not models:
        st.info(
            f"No trained models found. "
            f"Models require at least **{MIN_TRAINING_RECORDS + 10}** continuous hourly observations. "
            "Click the training buttons above."
        )
    else:
        for m in models:
            meta = load_metadata(m)
            loaded = load_model(m) is not None
            if meta:
                train_n = meta.get("training_records")
                test_n = meta.get("test_records")
                h = meta.get("forecast_horizon_hours", 1)
                with st.expander(f"📦 {m} ({h}h horizon | {'Loaded ✅' if loaded else 'Load Failed ❌'})"):
                    col_a, col_b, col_c, col_d = st.columns(4)
                    col_a.metric("MAE (µg/m³)", f"{meta.get('mae', 'N/A')}")
                    col_b.metric("RMSE (µg/m³)", f"{meta.get('rmse', 'N/A')}")
                    col_c.metric("R²", f"{meta.get('r2', 'N/A')}")
                    col_d.metric("Persistence MAE", f"{meta.get('persistence_mae', 'N/A')}")

                    st.caption(
                        f"Version: v{meta.get('model_version', '?')} | "
                        f"Scope: {meta.get('scope', 'global')} ({meta.get('scope_value', 'all')}) | "
                        f"Stations: {meta.get('n_stations', '?')} | Cities: {meta.get('n_cities', '?')} | "
                        f"Train: {train_n if train_n is not None else 'N/A'} | "
                        f"Test: {test_n if test_n is not None else 'N/A'} | "
                        f"Beats Persistence: {'Yes ✅' if meta.get('beats_persistence') else 'No ⚠️'}"
                    )

                    eval_sample = meta.get("eval_sample") or []
                    if eval_sample:
                        edf = pd.DataFrame(eval_sample)
                        fig = go.Figure()
                        fig.add_trace(go.Scatter(
                            x=edf["timestamp"], y=edf["actual"],
                            mode="lines", name="Measured Concentration (µg/m³)",
                        ))
                        fig.add_trace(go.Scatter(
                            x=edf["timestamp"], y=edf["predicted"],
                            mode="lines", name=f"Forecast ({h}h RF)",
                        ))
                        fig.update_layout(
                            title=f"Actual vs Predicted ({m}, chronological test tail)",
                            xaxis_title="Target Timestamp (IST)",
                            yaxis_title="Concentration (µg/m³)",
                            height=280,
                            margin=dict(l=20, r=20, t=40, b=20),
                        )
                        st.plotly_chart(fig, use_container_width=True)

    # ── Actual vs Predicted Historical Comparison ─────────────────────────────
    st.subheader("📊 Actual vs Predicted (Chronological Test Evaluation)")
    c_p, c_h = st.columns(2)
    with c_p:
        chart_pol = st.selectbox("Comparison Pollutant", ["PM2.5", "PM10"], key="cmp_pol")
    with c_h:
        chart_prefix = "pm25_rf" if chart_pol == "PM2.5" else "pm10_rf"
        chart_horizons = _available_horizons_for(chart_prefix) or [1]
        chart_hor = st.selectbox(
            "Comparison Horizon",
            chart_horizons,
            format_func=lambda h: f"{h}-hour ahead",
            key="cmp_hor",
        )
    chart_mname = chart_prefix if chart_hor == 1 else f"{chart_prefix}_{chart_hor}h"
    chart_meta = load_metadata(chart_mname) or {}
    eval_sample = chart_meta.get("eval_sample") or []
    if eval_sample:
        edf = pd.DataFrame(eval_sample)
        fig_cmp = go.Figure()
        fig_cmp.add_trace(go.Scatter(
            x=edf["timestamp"], y=edf["actual"],
            mode="lines", name="Measured Concentration (µg/m³)",
        ))
        fig_cmp.add_trace(go.Scatter(
            x=edf["timestamp"], y=edf["predicted"],
            mode="lines", name=f"Forecast ({chart_hor}h RF, µg/m³)",
        ))
        fig_cmp.update_layout(
            title=f"{chart_pol} Actual vs Predicted ({chart_mname}, {chart_hor}h horizon)",
            xaxis_title="Target Timestamp (IST)",
            yaxis_title="Concentration (µg/m³)",
            height=340,
            margin=dict(l=20, r=20, t=40, b=20),
        )
        st.plotly_chart(fig_cmp, use_container_width=True)
    else:
        st.info("No chronological evaluation records available for this model yet.")

    # ── Prediction ────────────────────────────────────────────────────────────
    st.subheader("📡 Generate Forecast")
    st.info(
        "Forecasts require continuous recent hourly readings (no fabricated hours) and reject stale observations (>24h old). "
        "24h forecasting is disabled because it does not outperform persistence."
    )

    cities = get_cities()
    if cities:
        default_idx = cities.index("Delhi") if "Delhi" in cities else 0
        col_city, col_st, col_pol, col_hor = st.columns(4)
        with col_city:
            pred_city = st.selectbox("City", cities, index=default_idx, key="pred_city")
        city_stations = get_stations_for_city(pred_city)
        with col_st:
            pred_station = st.selectbox(
                "Monitoring Station",
                ["All (Latest Available)"] + city_stations,
                key="pred_station",
            )
        with col_pol:
            pred_pollutant = st.selectbox("Pollutant", ["PM2.5 (pm2.5)", "PM10 (pm10)"], key="pred_pol")
        pollutant_id = "pm2.5" if "pm2.5" in pred_pollutant.lower() else "pm10"
        prefix = "pm25_rf" if pollutant_id == "pm2.5" else "pm10_rf"
        avail_h = _available_horizons_for(prefix)
        with col_hor:
            if avail_h:
                pred_horizon = st.selectbox(
                    "Forecast Horizon",
                    avail_h,
                    format_func=lambda h: f"{h}-hour ahead",
                    key="pred_horizon",
                )
            else:
                pred_horizon = None
                st.warning("No validated horizon available.")

        if st.button("🔮 Generate Forecast", type="primary") and pred_horizon is not None:
            station_arg = None if pred_station == "All (Latest Available)" else pred_station
            df = get_historical_observations_df(
                city=pred_city, station=station_arg, pollutant=pollutant_id, limit=500
            )

            if df.empty:
                st.warning(f"Missing data: No {pollutant_id.upper()} observations available for {pred_city}" + (f" ({station_arg})" if station_arg else "") + ".")
            else:
                latest_series, prep_err = prepare_latest_feature_row(
                    df, pollutant_id, station=station_arg, horizon_hours=pred_horizon
                )
                if latest_series is None:
                    st.warning(f"Forecast unavailable for {pred_city}: {prep_err}")
                else:
                    if pollutant_id == "pm2.5":
                        pred_result = predict_pm25(latest_series, city=pred_city, station=station_arg, horizon_hours=pred_horizon)
                    else:
                        pred_result = predict_pm10(latest_series, city=pred_city, station=station_arg, horizon_hours=pred_horizon)

                    if pred_result:
                        pval = pred_result.get("predicted_value")
                        mae = pred_result.get("mae")
                        st.success(
                            f"🔮 **[Forecast]** {pollutant_id.upper()} ({pred_horizon}h ahead) for {pred_city}: "
                            f"**{pval:.2f} µg/m³**"
                            + (f" (±{mae:.2f} MAE)" if mae else "")
                        )
                        st.markdown(
                            f"- **Measured Latest ({pollutant_id.upper()}):** `{pred_result.get('latest_value'):.2f} µg/m³` at `{pred_result.get('latest_timestamp')} IST`\n"
                            f"- **Forecast Target Time:** `{pred_result.get('target_timestamp')} IST` (`+{pred_horizon}h`)\n"
                            f"- **Observation Age:** `{pred_result.get('age_hours')} hours` (Fresh ✅)\n"
                            f"- **Station & Source:** `{pred_result.get('station')}` (`{pred_result.get('data_source')}`)\n"
                            f"- **Model:** `{pred_result.get('model_name')}` v{pred_result.get('model_version')} (scope: `{pred_result.get('scope')}`)"
                        )
                        st.caption("⚠️ ML concentration forecast (µg/m³), not an actual measurement or official CPCB AQI.")
                    else:
                        st.warning(
                            f"No validated {pred_horizon}h model available for {pollutant_id.upper()}. "
                            "Train the model first using the buttons above."
                        )


def _show_training_result(result: dict, label: str):
    if result["status"] == "trained":
        metrics = result.get("metrics", {})
        pers = result.get("persistence", {})
        st.success(f"✅ {label} model trained successfully!")
        col_a, col_b, col_c, col_d = st.columns(4)
        col_a.metric("MAE", f"{metrics.get('mae', 'N/A')}")
        col_b.metric("RMSE", f"{metrics.get('rmse', 'N/A')}")
        col_c.metric("R²", f"{metrics.get('r2', 'N/A')}")
        col_d.metric("Persistence MAE", f"{pers.get('mae', 'N/A')}")
        if result.get("beats_persistence"):
            st.info("✅ Model outperforms the persistence baseline.")
        else:
            st.warning("⚠️ Model does not outperform the persistence baseline.")
    elif result["status"] == "insufficient_data":
        st.warning(f"⚠️ Insufficient data for {label}: {result.get('error', '')}")
    else:
        st.error(f"❌ Training failed: {result.get('error', '')}")
