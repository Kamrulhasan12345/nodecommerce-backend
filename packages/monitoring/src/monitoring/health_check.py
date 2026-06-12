"""5-min health check — 9 checks from v2 architecture."""

from datetime import UTC, date, datetime, timedelta

import structlog
from core.config import settings
from core.db import get_session
from core.models.layer2_forecasting import FeatureStore
from core.models.layer2_forecasting import (
    AgentSignal,
    DemandForecast,
    GraphRagCache,
    LgbModel,
    MonitoringImputationStats,
    PipelineCheckpoint,
    DeadLetterQueue,
)
from core.models.layer4_agentic import LocalSignal
from sqlalchemy import func, select

logger = structlog.get_logger(__name__)


def _age_hours(dt: datetime) -> float:
    now = datetime.now(UTC)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return (now - dt).total_seconds() / 3600.0


async def check_feature_freshness() -> dict:
    async with get_session() as session:
        result = await session.execute(
            select(func.max(FeatureStore.period))
        )
        max_period = result.scalar()
    if max_period is None:
        return {"check": "feature_freshness", "status": "FAIL", "detail": "No features found"}
    days_old = (date.today() - max_period).days
    ok = days_old < settings.FEATURE_STALE_DAYS
    return {
        "check": "feature_freshness",
        "status": "PASS" if ok else "FAIL",
        "detail": f"max_feature_period={max_period}, days_old={days_old}, threshold={settings.FEATURE_STALE_DAYS}d",
    }


async def check_checkpoint_completed() -> dict:
    today = date.today()
    async with get_session() as session:
        daily_cp = await session.get(PipelineCheckpoint, ("daily_infer", today, 7))
        weekly_cp = await session.get(PipelineCheckpoint, ("weekly_train", today, 7))
    daily_ok = daily_cp is not None and daily_cp.status == "completed"
    weekly_ok = weekly_cp is not None and weekly_cp.status == "completed"
    all_ok = daily_ok and weekly_ok
    return {
        "check": "checkpoint_completed",
        "status": "PASS" if all_ok else "WARN",
        "detail": f"daily_infer={'completed' if daily_ok else 'pending'}, "
                  f"weekly_train={'completed' if weekly_ok else 'pending'}",
    }


async def check_forecast_produced() -> dict:
    today = date.today()
    async with get_session() as session:
        result = await session.execute(
            select(func.count()).select_from(DemandForecast).where(
                DemandForecast.period >= today
            )
        )
        count = result.scalar() or 0
    ok = count > 0
    return {
        "check": "forecast_produced",
        "status": "PASS" if ok else "FAIL",
        "detail": f"forecasts_today={count}, min_required=1",
    }


async def check_model_freshness() -> dict:
    async with get_session() as session:
        result = await session.execute(
            select(LgbModel).order_by(LgbModel.trained_date.desc()).limit(1)
        )
        model = result.scalar_one_or_none()
    if model is None:
        return {"check": "model_freshness", "status": "FAIL", "detail": "No trained model found"}
    days_old = (date.today() - model.trained_date).days
    ok = days_old < settings.TRAINING_STALE_DAYS
    return {
        "check": "model_freshness",
        "status": "PASS" if ok else "FAIL",
        "detail": f"trained_date={model.trained_date}, days_old={days_old}, "
                  f"threshold={settings.TRAINING_STALE_DAYS}d, cv_mae={model.cv_mae_mean:.2f}",
    }


async def check_graphrag_freshness() -> dict:
    async with get_session() as session:
        result = await session.execute(
            select(func.max(GraphRagCache.materialized_at))
        )
        max_ts = result.scalar()
    if max_ts is None:
        return {"check": "graphrag_freshness", "status": "FAIL", "detail": "No GraphRAG cache entries"}
    hours_old = _age_hours(max_ts)
    ok = hours_old < settings.GRAPHRAG_CACHE_TTL_HOURS
    return {
        "check": "graphrag_freshness",
        "status": "PASS" if ok else "FAIL",
        "detail": f"last_materialized={max_ts.isoformat()}, hours_old={hours_old:.1f}, "
                  f"threshold={settings.GRAPHRAG_CACHE_TTL_HOURS}h",
    }


async def check_agent_signals_freshness() -> dict:
    async with get_session() as session:
        result = await session.execute(
            select(func.max(AgentSignal.logged_at))
        )
        max_ts = result.scalar()
    if max_ts is None:
        return {"check": "agent_signals_freshness", "status": "PASS", "detail": "No agent signals yet"}
    hours_old = _age_hours(max_ts)
    ok = hours_old < 48
    return {
        "check": "agent_signals_freshness",
        "status": "PASS" if ok else "WARN",
        "detail": f"last_signal={max_ts.isoformat()}, hours_old={hours_old:.1f}, threshold=48h",
    }


async def check_local_signals_freshness() -> dict:
    async with get_session() as session:
        result = await session.execute(
            select(func.max(LocalSignal.logged_at))
        )
        max_ts = result.scalar()
    if max_ts is None:
        return {"check": "local_signals_freshness", "status": "PASS", "detail": "No local signals yet"}
    hours_old = _age_hours(max_ts)
    ok = hours_old < 48
    return {
        "check": "local_signals_freshness",
        "status": "PASS" if ok else "WARN",
        "detail": f"last_signal={max_ts.isoformat()}, hours_old={hours_old:.1f}, threshold=48h",
    }


async def check_imputation_ratio() -> dict:
    today = date.today()
    async with get_session() as session:
        result = await session.execute(
            select(func.max(MonitoringImputationStats.imputation_ratio)).where(
                MonitoringImputationStats.run_date >= today - timedelta(days=1)
            )
        )
        max_ratio = result.scalar()
    if max_ratio is None:
        return {"check": "imputation_ratio", "status": "PASS", "detail": "No imputation stats yet"}
    ok = max_ratio < settings.IMPUTATION_RATIO_ALERT
    return {
        "check": "imputation_ratio",
        "status": "PASS" if ok else "FAIL",
        "detail": f"max_imputation_ratio={max_ratio:.3f}, threshold={settings.IMPUTATION_RATIO_ALERT}",
    }


async def check_dead_letter_queue() -> dict:
    since = datetime.now(UTC) - timedelta(hours=1)
    async with get_session() as session:
        result = await session.execute(
            select(func.count()).select_from(DeadLetterQueue).where(
                DeadLetterQueue.created_at >= since
            )
        )
        count = result.scalar() or 0
    ok = count == 0
    return {
        "check": "dead_letter_queue",
        "status": "PASS" if ok else "WARN",
        "detail": f"entries_last_hour={count}",
    }


async def run_all_health_checks() -> dict[str, dict]:
    checks = {
        "feature_freshness": await check_feature_freshness(),
        "checkpoint_completed": await check_checkpoint_completed(),
        "forecast_produced": await check_forecast_produced(),
        "model_freshness": await check_model_freshness(),
        "graphrag_freshness": await check_graphrag_freshness(),
        "agent_signals_freshness": await check_agent_signals_freshness(),
        "local_signals_freshness": await check_local_signals_freshness(),
        "imputation_ratio": await check_imputation_ratio(),
        "dead_letter_queue": await check_dead_letter_queue(),
    }
    all_pass = all(c["status"] == "PASS" for c in checks.values())
    failures = {k: v for k, v in checks.items() if v["status"] != "PASS"}
    if failures:
        logger.warning("health_check.failures", failures=failures)
    return {
        "overall": "PASS" if all_pass else "DEGRADED",
        "checked_at": datetime.now(UTC).isoformat(),
        "checks": checks,
    }
