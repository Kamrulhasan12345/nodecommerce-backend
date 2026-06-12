import pickle
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import structlog
from core.config import settings
from core.db import get_session
from core.models.layer1_raw import Product
from core.models.layer2_forecasting import (
    AgentSignal,
    DemandForecast,
    FeatureStore,
    LgbModel,
    PipelineCheckpoint,
    ResellerTrust,
)
from sqlalchemy import func, select

from forecasting.fetch import fetch_nodes, fetch_training_data

logger = structlog.get_logger()

_JOB = "daily_infer"
_HORIZON = 7
_BATCH_SIZE = 5000
_BACKGROUND_SIZE = 200


def _load_model_safe(models: list[LgbModel]) -> tuple | None:
    for v in models:
        try:
            model = pickle.loads(v.model_blob)
            if hasattr(model, "predict") and hasattr(model, "feature_names"):
                feature_names = v.feature_names
                return model, feature_names
        except (pickle.UnpicklingError, EOFError, AttributeError, KeyError) as e:
            logger.warning("infer.model_corrupt", model_id=v.model_id, error=str(e))
            continue
    return None


def _predict_quantiles(F_P50: float, cv_error: float, obs_count: int) -> tuple[float, float, float]:
    cold_penalty = max(0, 1 - obs_count / 52)
    effective_cv = cv_error * (1 + cold_penalty)
    F_P75 = F_P50 * (1 + effective_cv)
    F_P90 = F_P50 * (1 + 1.5 * effective_cv)
    IW = (F_P90 - F_P50) / max(F_P50, 1.0)
    return F_P75, F_P90, IW


def _compute_shap(model, X_row: pd.DataFrame, background: pd.DataFrame, feature_names: list[str]) -> dict[str, float]:
    try:
        import shap
        explainer = shap.TreeExplainer(
            model,
            feature_perturbation="interventional",
            data=background,
        )
        shap_values = explainer.shap_values(X_row)[0]
    except Exception:
        return {}

    groups = {}
    for name, val in zip(feature_names, shap_values):
        parts = name.split("_", 2)
        prefix = parts[1] if len(parts) > 1 else "other"
        if prefix in ("weather", "supply", "economic", "social"):
            prefix = "event"
        groups[prefix] = groups.get(prefix, 0) + val

    baseline = float(explainer.expected_value)
    return {
        "baseline": baseline,
        "ts": groups.get("ts", 0),
        "upazila": groups.get("upz", 0) + groups.get("prd", 0),
        "holiday": groups.get("holiday", 0),
        "event": groups.get("event", 0),
        "agent": 0.0,  # always 0 — f_agent_* removed; post-model adjustment in agent_adjustment
        "affinity": groups.get("graph", 0),
        "calendar": groups.get("cal", 0),
    }


async def daily_infer(horizon: int = _HORIZON, force: bool = False) -> int:
    today = date.today()
    forecast_date = today + timedelta(days=horizon)

    async with get_session() as session:
        cp = await session.get(PipelineCheckpoint, (_JOB, today, horizon))
        if cp and cp.status == "completed" and not force:
            logger.info("infer.checkpoint_skip", date=today)
            return 0
        await session.merge(PipelineCheckpoint(
            job_name=_JOB,
            checkpoint_date=today,
            horizon=horizon,
            status="running",
            started_at=datetime.now(UTC),
        ))

    async with get_session() as session:
        result = await session.execute(
            select(LgbModel).order_by(LgbModel.trained_date.desc()).limit(settings.LGB_MODEL_VERSIONS)
        )
        model_rows = result.scalars().all()

        product_result = await session.execute(select(Product.product_id, Product.cv_error))
        cv_map = {r.product_id: r.cv_error for r in product_result.all()}

    loaded = _load_model_safe(model_rows) if model_rows else None
    if loaded is None:
        logger.warning("infer.no_valid_model_fallback_historical_avg")
        return 0

    model, feature_names = loaded
    freshness = (today - model_rows[0].trained_date).days
    if freshness > settings.TRAINING_STALE_DAYS:
        logger.warning("infer.model_stale", days=freshness)

    training_data = await fetch_training_data(horizon=horizon)
    if training_data.inference.empty:
        logger.warning("infer.no_inference_data")
        return 0

    infer_df = training_data.inference
    nodes_df = await fetch_nodes()
    infer_df = infer_df.merge(nodes_df, on="node_id", how="left")
    infer_df["district_id"] = infer_df["district_id"].fillna("UNKNOWN")

    preds = model.predict(infer_df)

    background = training_data.train.sample(min(_BACKGROUND_SIZE, len(training_data.train)))

    # ── trust-weighted agent adjustment ──────────────────────────
    async with get_session() as session:
        agent_signals = await session.execute(
            select(AgentSignal).where(AgentSignal.period <= forecast_date)
        )
        all_signals = agent_signals.scalars().all()

        trust_rows = await session.execute(select(ResellerTrust))
        trust_map: dict[str, ResellerTrust] = {}
        for tr in trust_rows.scalars().all():
            trust_map[tr.reseller_id] = tr

        # Weight by upazila for normalization
        upazila_weight_total: dict[str, float] = defaultdict(float)
        tr_weight_total: dict[str, float] = {}
        for tr in trust_map.values():
            upazila_weight_total[tr.upazila_id] += tr.weight
        for uid, total in upazila_weight_total.items():
            tr_weight_total[uid] = total

    # Group signals by (upazila_id, product_id)
    signal_groups: dict[tuple[str, str], list[AgentSignal]] = defaultdict(list)
    for sig in all_signals:
        signal_groups[(sig.upazila_id, sig.product_id)].append(sig)

    # Pre-compute adjustments
    adjustments: dict[tuple[str, str], float] = {}
    for (upz, pid), sigs in signal_groups.items():
        total_adj = 0.0
        for s in sigs:
            tr = trust_map.get(s.reseller_id)
            if tr is None:
                continue
            weight_total = tr_weight_total.get(upz, 1.0)
            norm_weight = tr.weight / max(weight_total, 0.01)
            total_adj += s.requested_qty * tr.trust_score * norm_weight
        adjustments[(upz, pid)] = total_adj

    async with get_session() as session:
        agent_counts: dict[tuple[str, str], int] = {}
        agent_result = await session.execute(
            select(AgentSignal.upazila_id, AgentSignal.product_id, func.count().label("n"))
            .where(AgentSignal.period <= forecast_date)
            .group_by(AgentSignal.upazila_id, AgentSignal.product_id)
        )
        for row in agent_result.all():
            agent_counts[(row.upazila_id, row.product_id)] = row.n

    written = 0
    async with get_session() as session:
        for i in range(0, len(infer_df), _BATCH_SIZE):
            batch = infer_df.iloc[i:i + _BATCH_SIZE]
            batch_shap_idx = 0
            for idx, (_, row) in enumerate(batch.iterrows()):
                F_P50 = max(float(preds[written]), 0.0)
                product_id = row["product_id"]
                cv_error = cv_map.get(product_id, 0.3) or 0.3
                obs_count = row.get("f_ts_obs_count", 0) or 0

                # Apply trust-weighted agent adjustment
                np_key = (row["node_id"], row["product_id"])
                adj = adjustments.get(np_key, 0.0)
                F_P50_adj = max(F_P50 + adj, 0.0)

                F_P75, F_P90, IW = _predict_quantiles(F_P50_adj, cv_error, obs_count)

                agent_n = agent_counts.get(np_key, 0)

                shap_decomp = {}
                if batch_shap_idx == 0 and idx < _BACKGROUND_SIZE:
                    X_row = pd.DataFrame([row])
                    for col in feature_names:
                        if col not in X_row.columns:
                            X_row[col] = 0
                    X_row = X_row[feature_names]
                    shap_decomp = _compute_shap(model, X_row, background, feature_names)

                session.add(DemandForecast(
                    upazila_id=row["node_id"],
                    product_id=product_id,
                    period=forecast_date,
                    horizon_days=horizon,
                    created_at=datetime.now(UTC),
                    F_P50=F_P50_adj,
                    F_P75=F_P75,
                    F_P90=F_P90,
                    IW=IW,
                    delta_baseline=shap_decomp.get("baseline"),
                    delta_ts=shap_decomp.get("ts"),
                    delta_upazila=shap_decomp.get("upazila"),
                    delta_holiday=shap_decomp.get("holiday"),
                    delta_event=shap_decomp.get("event"),
                    delta_affinity=shap_decomp.get("affinity"),
                    delta_calendar=shap_decomp.get("calendar"),
                    agent_adjustment=adj if adj != 0.0 else None,
                    agent_participation=min(agent_n / 10.0, 1.0) if agent_n > 0 else None,
                    agent_surge_ratio=None,
                    agent_days_of_cover=None,
                    obs_count=obs_count,
                    is_cold_start=obs_count < 26,
                    model_version=model_rows[0].trained_date.isoformat() if model_rows else "unknown",
                    generated_at=datetime.now(UTC),
                    reconciled=False,
                ))
                written += 1
                batch_shap_idx += 1

        await session.merge(PipelineCheckpoint(
            job_name=_JOB, checkpoint_date=today, horizon=horizon,
            status="completed",
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
        ))
        logger.info("infer.complete", written=written)
        return written
