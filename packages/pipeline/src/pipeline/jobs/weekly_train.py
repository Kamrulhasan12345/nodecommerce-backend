"""Weekly global model retrain — trains GlobalLightGBM, calc q*, save to lgb_model."""

import asyncio
import time

import structlog
from core.db import engine
from forecasting.trainer import weekly_train
from monitoring.metrics import (
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)

logger = structlog.get_logger(__name__)
_JOB = "weekly_train"


def main() -> None:
    start = time.time()
    logger.info("job.weekly_train.start")
    engine.sync_engine.dispose()
    try:
        run_id = asyncio.run(weekly_train())
        if run_id:
            pipeline_job_success.labels(job_name=_JOB).inc()
            pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
            logger.info("job.weekly_train.complete", run_id=run_id)
        else:
            logger.info("job.weekly_train.skipped")
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
