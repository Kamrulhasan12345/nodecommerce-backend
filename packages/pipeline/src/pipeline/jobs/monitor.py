"""Monitoring — data quality, pipeline staleness, model freshness, Prometheus metrics."""

import asyncio
import time
from datetime import UTC, date, datetime
from typing import Any

import pandas as pd
import structlog
from core.config import settings
from core.db import engine, get_session
from core.models.layer2_forecasting import (
    LgbModel,
    MonitoringImputationStats,
    PipelineCheckpoint,
)
from monitoring.data_quality import run_all_suites
from monitoring.metrics import (
    feature_store_row_count,
    forecast_coverage_pct,
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)
from sqlalchemy import select, text

logger = structlog.get_logger(__name__)
_JOB = "monitor"


async def _check_pipeline_staleness(session) -> list[str]:
    warnings: list[str] = []
    now = datetime.now(UTC)
    jobs = ["daily_features", "daily_infer", "weekly_train", "hourly_graphrag"]
    for job in jobs:
        result = await session.execute(
            select(PipelineCheckpoint)
            .where(PipelineCheckpoint.job_name == job)
            .order_by(PipelineCheckpoint.checkpoint_date.desc())
            .limit(1)
        )
        cp = result.scalar_one_or_none()
        if cp is None:
            warnings.append(f"{job}: never run")
        elif cp.status != "completed":
            warnings.append(f"{job}: last run status={cp.status}")
        elif cp.completed_at and (now - cp.completed_at).days > settings.TRAINING_STALE_DAYS:
            days = (now - cp.completed_at).days
            warnings.append(f"{job}: stale ({days}d)")
    return warnings


async def _check_feature_store_freshness(session) -> dict[str, Any]:
    result = await session.execute(
        text("SELECT MAX(period) AS max_date, COUNT(*) AS total FROM feature_store")
    )
    row = result.one()
    max_date = row[0]
    total = row[1] or 0
    feature_store_row_count.set(total)
    today = date.today()
    if max_date:
        gap = (today - max_date).days
        stale = gap > settings.FEATURE_STALE_DAYS
        return {"max_date": str(max_date), "total_rows": total, "gap_days": gap, "stale": stale}
    return {"max_date": None, "total_rows": 0, "gap_days": None, "stale": True}


async def _check_imputation_ratio(session) -> list[str]:
    warnings: list[str] = []
    result = await session.execute(
        select(MonitoringImputationStats)
        .order_by(MonitoringImputationStats.run_date.desc())
        .limit(20)
    )
    for stat in result.scalars().all():
        if stat.imputation_ratio > settings.IMPUTATION_RATIO_ALERT:
            warnings.append(
                f"imputation_ratio={stat.imputation_ratio:.2f} for "
                f"product={stat.product_id} on {stat.run_date}"
            )
    return warnings


async def _check_model_freshness(session) -> dict[str, Any]:
    result = await session.execute(
        select(LgbModel).order_by(LgbModel.trained_date.desc()).limit(1)
    )
    model = result.scalar_one_or_none()
    if model is None:
        return {"latest_trained": None, "age_days": None, "cv_mae": None}
    age = (date.today() - model.trained_date).days
    return {
        "latest_trained": str(model.trained_date),
        "age_days": age,
        "cv_mae": round(model.cv_mae_mean, 4) if model.cv_mae_mean else None,
    }


async def _check_demand_coverage(session) -> dict[str, Any]:
    result = await session.execute(
        text("""
            SELECT COUNT(DISTINCT (upazila_id, product_id))
            FROM demand_forecasts
            WHERE period = (SELECT MAX(period) FROM demand_forecasts)
        """)
    )
    covered = result.scalar() or 0
    result = await session.execute(text("SELECT COUNT(*) AS total FROM recsys_scores"))
    total_pairs = result.scalar() or 1
    pct = round(covered / max(total_pairs, 1) * 100, 1)
    forecast_coverage_pct.set(pct)
    return {"covered_pairs": covered, "total_pairs": total_pairs, "coverage_pct": pct}


async def _run() -> dict[str, Any]:
    async with get_session() as session:
        stale_warnings = await _check_pipeline_staleness(session)
        fs_stats = await _check_feature_store_freshness(session)
        imp_warnings = await _check_imputation_ratio(session)
        model_stats = await _check_model_freshness(session)
        coverage = await _check_demand_coverage(session)

        try:
            dq = await _run_data_quality(session)
        except Exception:
            logger.exception("monitor.data_quality_failed")
            dq = {"overall": "ERROR"}

    report = {
        "feature_store": fs_stats,
        "model": model_stats,
        "coverage": coverage,
        "warnings": stale_warnings + imp_warnings,
        "data_quality": dq,
        "passed": len(stale_warnings) == 0 and len(imp_warnings) == 0 and not fs_stats["stale"],
    }
    if report["passed"]:
        logger.info("monitor.passed", **report)
    else:
        logger.warning("monitor.issues_found", warnings=report["warnings"], **report)
    return report


async def _run_data_quality(session) -> dict[str, Any]:
    result = await session.execute(
        text("SELECT * FROM feature_store ORDER BY period DESC LIMIT 10000")
    )
    fs_df = pd.DataFrame(result.mappings().all())
    result = await session.execute(
        text("SELECT * FROM demand_forecasts ORDER BY period DESC LIMIT 10000")
    )
    df_df = pd.DataFrame(result.mappings().all())
    result = await session.execute(
        text("SELECT * FROM recsys_scores ORDER BY score_date DESC LIMIT 10000")
    )
    rs_df = pd.DataFrame(result.mappings().all())
    return run_all_suites(
        feature_store_df=fs_df if not fs_df.empty else None,
        demand_forecasts_df=df_df if not df_df.empty else None,
        recsys_scores_df=rs_df if not rs_df.empty else None,
    )


def main() -> None:
    start = time.time()
    logger.info("job.monitor.start")
    engine.sync_engine.dispose()
    try:
        report = asyncio.run(_run())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.monitor.complete", passed=report["passed"])
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
