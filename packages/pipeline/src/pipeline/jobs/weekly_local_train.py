"""Weekly local model retrain — trains all ~495 LightGBM models in parallel."""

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

logger = structlog.get_logger(__name__)
_JOB = "weekly_local_train"


async def _run() -> None:
    from datetime import datetime

    import mlflow
    import pandas as pd
    from core.db import get_session
    from core.models.layer2_forecasting import FeatureStore, LocalModel
    from forecasting.local import LocalForecaster
    from joblib import Parallel, delayed
    from sqlalchemy import select

    logger.info("Fetching training data for local models...")
    async with get_session() as session:
        f_query = select(
            FeatureStore.node_id, FeatureStore.product_id, FeatureStore.date, FeatureStore.features
        )
        f_result = await session.execute(f_query)
        f_rows = f_result.fetchall()

    if not f_rows:
        logger.warning("No feature data found. Skipping local train.")
        return

    horizon = 7

    f_data = []
    for r in f_rows:
        d = {"node_id": r.node_id, "product_id": r.product_id, "date": r.date}
        d.update(r.features)
        f_data.append(d)
    df = pd.DataFrame(f_data)

    df = df.sort_values(["node_id", "product_id", "date"])
    df["qty_target"] = df.groupby(["node_id", "product_id"])["recovered_qty"].transform(
        lambda x: x.shift(-horizon)
    )
    df = df.dropna(subset=["qty_target"])

    mlflow.set_tracking_uri("sqlite:///mlflow.db")

    def train_node(group: pd.DataFrame) -> list[dict]:
        node_id = group["node_id"].iloc[0]
        forecaster = LocalForecaster(node_id)
        ok = forecaster.train(group)
        if not ok:
            return []

        with mlflow.start_run(run_name=f"local_lgbm_{node_id}") as run:
            mlflow.lightgbm.log_model(forecaster.model, artifact_path=f"local_model/{node_id}")
            mlflow.log_params({"n_estimators": 50, "max_depth": 5, "learning_rate": 0.05})

        return [{
            "node_id": node_id,
            "product_id": g,
            "model_artifacts": {"run_id": run.info.run_id, "mlflow_uri": "sqlite:///mlflow.db"},
            "last_trained": datetime.utcnow(),
            "mae_local": 0.0,
        } for g in group["product_id"].unique()]

    node_groups = [g for _, g in df.groupby("node_id")]
    results = Parallel(n_jobs=-1)(delayed(train_node)(g) for g in node_groups)
    flat = [item for sublist in results for item in sublist]

    async with get_session() as session:
        for r in flat:
            await session.merge(LocalModel(**r))

    logger.info(f"Local models trained and saved: {len(flat)} records")


def main() -> None:
    start = time.time()
    logger.info("job.weekly_local_train.start")
    engine.sync_engine.dispose()
    try:
        asyncio.run(_run())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.weekly_local_train.complete")
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
