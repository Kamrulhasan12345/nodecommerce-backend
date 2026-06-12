"""Daily agent stats — aggregates agent signals for monitoring (no FeatureStore write)."""

import asyncio
import time

import structlog
from core.db import engine
from feature_store.agent_aggregator import compute_agent_stats
from monitoring.metrics import (
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)

logger = structlog.get_logger(__name__)
_JOB = "daily_agent_features"


def main() -> None:
    start = time.time()
    logger.info("job.daily_agent_features.start")
    engine.sync_engine.dispose()
    try:
        stats = asyncio.run(compute_agent_stats())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.daily_agent_features.complete", **stats)
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
