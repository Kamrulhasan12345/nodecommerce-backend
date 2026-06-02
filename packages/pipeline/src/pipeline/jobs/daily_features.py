"""Daily feature refresh — runs ghost demand + lag + BD calendar pipeline."""

import asyncio
import time

import structlog
from core.db import engine
from feature_store.pipeline import run_feature_pipeline
from monitoring.metrics import (
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)

logger = structlog.get_logger(__name__)
_JOB = "daily_features"


def main() -> None:
    start = time.time()
    logger.info("job.daily_features.start")
    engine.sync_engine.dispose()
    try:
        asyncio.run(run_feature_pipeline())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.daily_features.complete")
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
