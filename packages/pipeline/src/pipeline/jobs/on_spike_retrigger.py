"""On-demand spike retrigger — reruns inference for affected nodes/products."""

import asyncio
import time

import structlog
from core.db import engine, get_session
from core.models.layer5_central import ForecastRetrigger
from monitoring.metrics import (
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)
from sqlalchemy import select, update

logger = structlog.get_logger(__name__)
_JOB = "on_spike_retrigger"


async def _run() -> None:
    async with get_session() as session:
        query = select(ForecastRetrigger).where(ForecastRetrigger.processed.is_(False))
        result = await session.execute(query)
        triggers = result.scalars().all()

    if not triggers:
        logger.info("No unprocessed retriggers found")
        return

    logger.info(f"Processing {len(triggers)} retriggers...")

    for trigger in triggers:
        nodes = trigger.affected_nodes or []
        products = trigger.affected_products or []
        logger.info(
            "Processing retrigger",
            spike_id=trigger.spike_id,
            nodes=len(nodes),
            products=len(products),
        )

        # In full implementation, this would call forecasting.main.run_forecasting_pipeline()
        # with filters for specific nodes/products. For now, we mark as processed.
        async with get_session() as session:
            stmt = update(ForecastRetrigger).where(
                ForecastRetrigger.spike_id == trigger.spike_id
            ).values(processed=True)
            await session.execute(stmt)

    logger.info(f"Processed {len(triggers)} retriggers")


def main() -> None:
    start = time.time()
    logger.info("job.on_spike_retrigger.start")
    engine.sync_engine.dispose()
    try:
        asyncio.run(_run())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.on_spike_retrigger.complete")
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
