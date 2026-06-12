"""Daily cold-start index rebuild — builds similarity index from known upazila demographics."""

import asyncio
import pickle
import time

import numpy as np
import structlog
from core.config import settings
from core.db import engine
from core.models.layer2_forecasting import FeatureStore
from monitoring.metrics import (
    pipeline_job_duration,
    pipeline_job_failure,
    pipeline_job_last_success,
    pipeline_job_success,
)
from sqlalchemy import select

logger = structlog.get_logger(__name__)
_JOB = "daily_cold_start"


async def _run() -> None:
    from feature_store.cold_start import ColdStartIndex

    logger.info("cold_start.rebuild.start")

    async with get_session() as session:
        rows = await session.execute(
            select(
                FeatureStore.upazila_id,
                FeatureStore.f_upz_demand_index,
                FeatureStore.f_upz_urban_score,
                FeatureStore.f_upz_log_population,
                FeatureStore.f_upz_log_income,
                FeatureStore.f_upz_connectivity,
                FeatureStore.f_upz_cluster_id,
            ).distinct(FeatureStore.upazila_id)
        )
        data = rows.all()

    if not data:
        logger.warning("cold_start.no_demographic_data")
        return

    idx = ColdStartIndex()
    upazila_ids = []
    demand_indices = []
    urban_scores = []
    populations = []
    incomes = []
    connectivity_scores = []
    seasonality_clusters = []

    for r in data:
        upazila_ids.append(r.upazila_id)
        demand_indices.append(r.f_upz_demand_index or 0.0)
        urban_scores.append(r.f_upz_urban_score or 0.0)
        populations.append(int(np.exp(r.f_upz_log_population)) if r.f_upz_log_population else 0)
        incomes.append(float(np.exp(r.f_upz_log_income)) if r.f_upz_log_income else 0.0)
        connectivity_scores.append(r.f_upz_connectivity or 0.0)
        seasonality_clusters.append(r.f_upz_cluster_id or 0)

    idx.add_upazilas(upazila_ids, demand_indices, urban_scores, populations, incomes, connectivity_scores, seasonality_clusters)
    idx.build()

    path = settings.COLD_START_INDEX_PATH
    with open(path, "wb") as f:
        pickle.dump(idx, f)

    logger.info("cold_start.rebuild.complete", upazilas=idx.size, path=path)


from core.db import get_session


def main() -> None:
    start = time.time()
    logger.info("job.daily_cold_start.start")
    engine.sync_engine.dispose()
    try:
        asyncio.run(_run())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.daily_cold_start.complete")
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
