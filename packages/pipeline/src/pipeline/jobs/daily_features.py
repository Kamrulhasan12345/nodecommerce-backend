"""Daily feature refresh — runs ghost demand + EM imputation + lag + BD calendar pipeline."""

import asyncio
import time

import pandas as pd
import structlog
from core.db import engine
from core.models.layer2_forecasting import MonitoringImputationStats
from forecasting.impute import impute_censored_demand
from monitoring.metrics import (
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)

logger = structlog.get_logger(__name__)
_JOB = "daily_features"


async def _run() -> None:

    logger.info("Running base feature pipeline...")
    from feature_store.calendar import get_bd_calendar_features
    from feature_store.ghost import recover_ghost_demand
    from feature_store.lags import generate_lag_features
    from feature_store.pipeline import fetch_transactions, save_features

    df = await fetch_transactions()
    if df.empty:
        logger.warning("No transactions found.")
        return

    df["date"] = pd.to_datetime(df["date"]).dt.date

    df = recover_ghost_demand(df)

    logger.info("Running EM censored demand imputation...")
    before = (df["qty"] <= 0).sum()
    df = impute_censored_demand(df, qty_col="qty")
    imputed = int(df["_imputed"].sum())
    total = len(df)

    ratio = imputed / total if total > 0 else 0
    if ratio > 0.3:
        logger.warning("imputation.high_ratio", ratio=ratio)

    logger.info("Generating lag features...")
    df = generate_lag_features(df)

    logger.info("Applying BD calendar mappings...")
    calendar_df = pd.DataFrame(list(df["date"].apply(get_bd_calendar_features)))
    df = pd.concat([df.reset_index(drop=True), calendar_df.reset_index(drop=True)], axis=1)

    logger.info("Saving features to database...")
    await save_features(df)

    logger.info("Recording imputation stats...")
    from datetime import date

    from core.db import get_session
    async with get_session() as session:
        stat = MonitoringImputationStats(
            run_date=date.today(),
            product_id="all",
            imputation_ratio=ratio,
            n_obs=total,
        )
        await session.merge(stat)

    logger.info("Enhanced feature pipeline complete")


def main() -> None:
    start = time.time()
    logger.info("job.daily_features.start")
    engine.sync_engine.dispose()
    try:
        asyncio.run(_run())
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
