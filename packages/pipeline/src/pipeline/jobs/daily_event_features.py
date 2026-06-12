"""Daily event feature refresh — reads central findings, writes typed event features."""

import asyncio
import time

import structlog
from core.db import engine
from feature_store.event_features import compute_event_features
from monitoring.metrics import (
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)

logger = structlog.get_logger(__name__)
_JOB = "daily_event_features"


def main() -> None:
    start = time.time()
    logger.info("job.daily_event_features.start")
    engine.sync_engine.dispose()
    try:
        written = asyncio.run(compute_event_features())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.daily_event_features.complete", written=written)
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
