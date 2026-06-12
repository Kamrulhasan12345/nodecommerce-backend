"""Hourly GraphRAG materialization."""

import asyncio
import time
from datetime import UTC, date, datetime

import structlog
from core.config import settings
from core.db import engine, get_session
from core.models.layer2_forecasting import PipelineCheckpoint
from knowledge_graph.materialize import materialize_all
from monitoring.metrics import (
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)

logger = structlog.get_logger(__name__)
_JOB = "hourly_graphrag"


async def _should_run(session) -> bool:
    result = await session.get(PipelineCheckpoint, (_JOB, date.today(), 0))
    if result and result.status == "completed" and result.completed_at:
        elapsed = (datetime.now(UTC) - result.completed_at).total_seconds() / 3600
        if elapsed < settings.GRAPHRAG_CACHE_TTL_HOURS:
            logger.info("hourly_graphrag.skipped_recent", elapsed_h=round(elapsed, 1))
            return False
    return True


async def _run() -> dict[str, int]:
    async with get_session() as session:
        if not await _should_run(session):
            return {}
        await session.merge(
            PipelineCheckpoint(
                job_name=_JOB,
                checkpoint_date=date.today(),
                horizon=0,
                status="running",
                started_at=datetime.now(UTC),
            )
        )
    mat_stats = await materialize_all()
    async with get_session() as session:
        await session.merge(
            PipelineCheckpoint(
                job_name=_JOB,
                checkpoint_date=date.today(),
                horizon=0,
                status="completed",
                started_at=datetime.now(UTC),
                completed_at=datetime.now(UTC),
            )
        )
    logger.info("hourly_graphrag.done", **mat_stats)
    return mat_stats


def main() -> None:
    start = time.time()
    logger.info("job.hourly_graphrag.start")
    engine.sync_engine.dispose()
    try:
        stats = asyncio.run(_run())
        if stats:
            pipeline_job_success.labels(job_name=_JOB).inc()
            pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
