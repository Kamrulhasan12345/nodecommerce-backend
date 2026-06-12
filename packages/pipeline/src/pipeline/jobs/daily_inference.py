"""Daily inference — runs GlobalLightGBM predict + trust-weighted agent adjustment + q*."""
import asyncio
import time

import structlog
from core.db import engine
from forecasting.inference import daily_infer
from forecasting.trust_update import update_trust_scores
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
        trust_updated = asyncio.run(update_trust_scores())
        logger.info("job.daily_inference.trust_updated", count=trust_updated)
        written = asyncio.run(daily_infer())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.daily_inference.complete", written=written)
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
