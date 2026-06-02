"""Weekly RecSys retrain — retrains LightFM, writes affinity scores."""

import asyncio
import time

import structlog
from core.db import engine
from monitoring.metrics import (
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)
from recsys.pipeline import run_recsys_pipeline

logger = structlog.get_logger(__name__)
_JOB = "weekly_recsys"


def main() -> None:
    start = time.time()
    logger.info("job.weekly_recsys.start")
    engine.sync_engine.dispose()
    try:
        asyncio.run(run_recsys_pipeline())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.weekly_recsys.complete")
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
