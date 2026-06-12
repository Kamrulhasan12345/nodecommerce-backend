"""Daily Central Research Agent run — scrapes, processes, writes CM and EKG,
then triggers event feature computation from central findings."""

import asyncio
import time

import structlog
from agents.central.agent import run_central_agent
from core.db import engine
from feature_store.event_features import compute_event_features
from monitoring.metrics import (
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)

logger = structlog.get_logger(__name__)
_JOB = "daily_central_agent"


def main() -> None:
    start = time.time()
    logger.info("job.daily_central_agent.start")
    engine.sync_engine.dispose()
    try:
        asyncio.run(run_central_agent(trigger_type="scheduled"))
        asyncio.run(compute_event_features())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.daily_central_agent.complete")
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
