import asyncio

import structlog

from forecasting.inference import daily_infer
from forecasting.trainer import weekly_train

logger = structlog.get_logger()


async def run_forecasting_pipeline(horizon: int = 7, force: bool = False):
    logger.info("pipeline.start", horizon=horizon, force=force)

    run_id = await weekly_train(horizon=horizon, force=force)
    if run_id is None:
        logger.info("pipeline.train_skipped")
    else:
        logger.info("pipeline.train_done", run_id=run_id)

    written = await daily_infer(horizon=horizon, force=force)
    logger.info("pipeline.infer_done", written=written)

    logger.info("pipeline.complete")


def main():
    asyncio.run(run_forecasting_pipeline())
