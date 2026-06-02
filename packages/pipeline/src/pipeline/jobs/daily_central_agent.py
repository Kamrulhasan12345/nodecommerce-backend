"""Daily Central Research Agent run — scrapes, processes, writes CM and EKG."""

import asyncio
import time

import structlog
from core.db import engine
from agents.central.agent import run_central_agent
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
