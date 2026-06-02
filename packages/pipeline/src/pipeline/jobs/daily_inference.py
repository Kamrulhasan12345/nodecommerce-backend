"""Daily inference — runs macro + local predict, hybrid merge, writes demand_forecasts."""

import asyncio
import time

import structlog
from core.db import engine
from forecasting.pipeline import run_forecasting_pipeline
from monitoring.metrics import (
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)

logger = structlog.get_logger(__name__)
_JOB = "daily_inference"


def main() -> None:
    start = time.time()
    logger.info("job.daily_inference.start")
    engine.sync_engine.dispose()
    try:
        asyncio.run(run_forecasting_pipeline())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.daily_inference.complete")
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
