"""
dashboard/model_evaluation.py
Phase 10 — Model Evaluation page.
Shows training results, metric comparisons, per-station performance,
model readiness status and baseline comparisons.
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import json

from database.database_v2 import db_conn, get_model_registry, get_model_evaluations
from models.model_registry import list_models, load_metadata, load_model


def render():
    st.markdown("## 📈 Model Evaluation")
    st.caption(
        "All metrics computed on held-out chronological test sets. "
        "No training-set accuracy reported. Only out-of-sample results."
    )

    # ── Artifact & Persistence Summary ────────────────────────────────────────
    artifact_names = sorted(list_models())
    if artifact_names:
        st.subheader("Validated Model Artifacts vs Persistence Baseline")
        rows_art = []
        disclosures = []
        for mname in artifact_names:
            meta = load_metadata(mname) or {}
            loaded = load_model(mname) is not None
            mae = meta.get("mae")
            rmse = meta.get("rmse")
            r2 = meta.get("r2")
            p_mae = meta.get("persistence_mae")
            p_rmse = meta.get("persistence_rmse")
            p_r2 = meta.get("persistence_r2")
            if mae is not None and p_mae is not None and mae < p_mae:
                if (rmse is not None and p_rmse is not None and rmse > p_rmse) or (r2 is not None and p_r2 is not None and r2 < p_r2):
                    disclosures.append(
                        f"**{mname}** improves MAE (`{mae}` vs `{p_mae}`) but does **not** improve RMSE (`{rmse}` vs `{p_rmse}`) or R² (`{r2}` vs `{p_r2}`)."
                    )
            rows_art.append({
                "Model": mname,
                "Pollutant": meta.get("pollutant", "?"),
                "Horizon (h)": meta.get("forecast_horizon_hours", 1),
                "Artifact": "Loaded ✅" if loaded else "Failed ❌",
                "MAE": mae,
                "Persistence MAE": p_mae,
                "RMSE": rmse,
                "Persistence RMSE": p_rmse,
                "R²": r2,
                "Persistence R²": p_r2,
                "Train Rows": meta.get("training_records"),
                "Test Rows": meta.get("test_records"),
                "Stations": meta.get("n_stations"),
                "Cities": meta.get("n_cities"),
                "Train Range": f"{str(meta.get('training_start',''))[:10]} → {str(meta.get('training_end',''))[:10]}",
                "Eval Range": f"{str(meta.get('eval_period_start',''))[:10]} → {str(meta.get('eval_period_end',''))[:10]}",
                "Beats Persistence": bool(meta.get("beats_persistence", False)),
            })
        st.dataframe(pd.DataFrame(rows_art), use_container_width=True, hide_index=True)
        for d in disclosures:
            st.info(f"ℹ️ **Metric Disclosure:** {d}")

    with db_conn() as conn:
        registry = get_model_registry(conn)
        evaluations = get_model_evaluations(conn)

    # Also check v1 model training history
    v1_history = []
    try:
        from database.database import db_connection
        with db_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM model_training_history ORDER BY trained_at DESC"
            ).fetchall()
            v1_history = [dict(r) for r in rows]
    except Exception:
        pass

    if not registry and not v1_history:
        st.info(
            "No trained models yet.\n\n"
            "Go to **Forecasting** page and click **Train Models** to train pollution forecasters."
        )
        _show_training_requirements()
        return

    # ── Model registry table ──────────────────────────────────────────────────
    if registry:
        st.subheader("Trained Models")
        reg_df = pd.DataFrame(registry)
        if "status" in reg_df.columns:
            reg_df = reg_df[reg_df["status"] != "deprecated"]
        display_cols = [c for c in [
            "model_name", "model_type", "pollutant", "scope", "scope_value",
            "forecast_horizon_hours", "training_records", "test_records",
            "status", "trained_at", "version",
        ] if c in reg_df.columns]
        st.dataframe(reg_df[display_cols], use_container_width=True, hide_index=True)

    # ── Evaluation metrics ────────────────────────────────────────────────────
    if evaluations:
        st.subheader("Test-Set Evaluation Metrics")
        eval_df = pd.DataFrame(evaluations)

        # Merge with registry for context
        if registry and "model_id" in eval_df.columns:
            reg_df2 = pd.DataFrame(registry)[["id", "pollutant", "forecast_horizon_hours", "scope", "model_type"]]
            reg_df2 = reg_df2.rename(columns={"id": "model_id"})
            eval_df = eval_df.merge(reg_df2, on="model_id", how="left")

        display_eval_cols = [c for c in [
            "pollutant", "model_type", "forecast_horizon_hours", "scope",
            "n_records", "mae", "rmse", "r2", "mape",
            "baseline_mae", "improvement_pct", "evaluated_at",
        ] if c in eval_df.columns]
        st.dataframe(eval_df[display_eval_cols], use_container_width=True, hide_index=True)

        # ── MAE comparison chart ──────────────────────────────────────────────
        if "mae" in eval_df.columns and "pollutant" in eval_df.columns:
            metric_df = eval_df[eval_df["mae"].notna()].copy()
            if not metric_df.empty:
                label_col = "model_type" if "model_type" in metric_df.columns else "model_id"
                fig_mae = px.bar(
                    metric_df,
                    x=label_col, y="mae",
                    color="pollutant",
                    barmode="group",
                    title="MAE by Model and Pollutant (lower is better)",
                    labels={"mae": "MAE (µg/m³)", label_col: "Model"},
                    height=380,
                )
                st.plotly_chart(fig_mae, use_container_width=True)

        # ── Baseline comparison ───────────────────────────────────────────────
        if "baseline_mae" in eval_df.columns and "mae" in eval_df.columns:
            baseline_comp = eval_df[eval_df["baseline_mae"].notna() & eval_df["mae"].notna()].copy()
            if not baseline_comp.empty:
                baseline_comp["model_mae"] = baseline_comp["mae"]
                label_col = "model_type" if "model_type" in baseline_comp.columns else "model_id"

                fig_cmp = go.Figure()
                for _, row in baseline_comp.iterrows():
                    name = f"{row.get('pollutant', '')} {row.get(label_col, '')}"
                    fig_cmp.add_trace(go.Bar(
                        name=f"{name} (Model)",
                        x=[name], y=[row["model_mae"]],
                        marker_color="#3b82d4",
                    ))
                    fig_cmp.add_trace(go.Bar(
                        name=f"{name} (Baseline)",
                        x=[name], y=[row["baseline_mae"]],
                        marker_color="#e5e7eb",
                    ))
                fig_cmp.update_layout(
                    barmode="group",
                    title="Model vs Persistence Baseline MAE",
                    height=380,
                    showlegend=False,
                )
                st.plotly_chart(fig_cmp, use_container_width=True)

        # ── Per-station performance ───────────────────────────────────────────
        st.subheader("Per-Station & Per-City Performance")
        for _, row in eval_df.iterrows():
            per_station = row.get("per_station_metrics")
            per_city = row.get("per_city_metrics")
            if not per_station and not per_city:
                continue

            pollutant = row.get("pollutant", "")
            model_type = row.get("model_type", row.get("model_id", ""))
            with st.expander(f"📍 {pollutant} — {model_type}"):
                col_l, col_r = st.columns(2)
                with col_l:
                    if per_station:
                        try:
                            ps = json.loads(per_station) if isinstance(per_station, str) else per_station
                            if ps:
                                ps_df = pd.DataFrame(ps).T.reset_index().rename(columns={"index": "station"})
                                st.markdown("**Per-Station MAE**")
                                st.dataframe(ps_df, use_container_width=True, hide_index=True)
                        except Exception:
                            pass
                with col_r:
                    if per_city:
                        try:
                            pc = json.loads(per_city) if isinstance(per_city, str) else per_city
                            if pc:
                                pc_df = pd.DataFrame(pc).T.reset_index().rename(columns={"index": "city"})
                                st.markdown("**Per-City MAE**")
                                st.dataframe(pc_df, use_container_width=True, hide_index=True)
                        except Exception:
                            pass

    # ── v1 fallback: model_training_history ──────────────────────────────────
    if v1_history and not registry:
        st.subheader("Model Training History (v1)")
        v1_df = pd.DataFrame(v1_history)
        display_cols = [c for c in [
            "model_name", "pollutant_id", "trained_at", "training_records",
            "test_records", "mae", "rmse", "r2", "baseline_mae", "status", "notes",
        ] if c in v1_df.columns]
        st.dataframe(v1_df[display_cols], use_container_width=True, hide_index=True)


def _show_training_requirements():
    with st.expander("ℹ️ Model Training Requirements"):
        st.markdown("""
        **Minimum data requirements:**
        | Model type | Min. records |
        |---|---|
        | Global (all stations) | 200 valid observations per pollutant |
        | Station-specific | 50 valid observations per pollutant |

        **Forecast horizons:** 1h, 6h, 24h (all require at least 24 historical hourly observations)

        **Features used:**
        - Time: hour, day, month, year, season, cyclical encodings
        - Lag: 1h, 2h, 3h, 6h, 12h, 24h prior values
        - Rolling: mean and std over 3h, 6h, 12h, 24h windows
        - Station: encoded station ID and state
        - Missing-data indicators

        **Model selection:** Best out-of-sample MAE on chronological test set.
        """)
