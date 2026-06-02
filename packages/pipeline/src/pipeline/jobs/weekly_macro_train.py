"""Weekly macro model retrain — extracts macro training from forecasting pipeline."""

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
_JOB = "weekly_macro_train"


async def _run() -> None:
    from datetime import timedelta

    import pandas as pd
    from core.db import get_session
    from core.models.layer1_raw import Node
    from core.models.layer2_forecasting import FeatureStore
    from forecasting.macro import MacroForecaster
    from sqlalchemy import select

    logger.info("Fetching training data for macro model...")
    async with get_session() as session:
        f_query = select(
            FeatureStore.node_id, FeatureStore.product_id, FeatureStore.date, FeatureStore.features
        )
        f_rows = (await session.execute(f_query)).fetchall()

        n_query = select(Node.node_id, Node.district)
        n_result = await session.execute(n_query)
        n_rows = n_result.fetchall()

    if not f_rows:
        logger.warning("No feature data found. Skipping macro train.")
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

    nodes_df = pd.DataFrame([dict(r._mapping) for r in n_rows]).rename(
        columns={"district": "district_id"}
    )
    df = df.merge(nodes_df, on="node_id", how="left")
    df["district_id"] = df["district_id"].fillna("UNKNOWN")

    numeric_cols = df.select_dtypes(include="number").columns.tolist()
    if "qty_target" in numeric_cols:
        numeric_cols.remove("qty_target")
    group_cols = ["district_id", "product_id", "date"]
    macro_cols = group_cols + numeric_cols + ["qty_target"]
    macro_df = df[macro_cols].groupby(group_cols).mean().reset_index()

    model = MacroForecaster()
    model.train(macro_df)
    logger.info("Macro model trained successfully")

    import mlflow
    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    with mlflow.start_run(run_name="macro_xgboost_weekly") as run:
        mlflow.xgboost.log_model(model.model, artifact_path="macro_model")
        mlflow.log_params({"n_estimators": 100, "max_depth": 6, "learning_rate": 0.1})
        logger.info("Macro model logged to MLflow", run_id=run.info.run_id)

    macro_future = (
        macro_df.sort_values("date").groupby(["district_id", "product_id"]).tail(1).copy()
    )
    macro_future["date"] = macro_future["date"] + timedelta(days=horizon)
    macro_future["p90_macro"] = model.predict(macro_future)

    from core.models.layer2_forecasting import MacroForecast
    async with get_session() as session:
        for _, r in macro_future.iterrows():
            await session.merge(MacroForecast(
                district_id=r["district_id"],
                product_id=r["product_id"],
                forecast_date=r["date"],
                p90_macro=r["p90_macro"],
            ))
    logger.info("Macro forecasts saved to database")


def main() -> None:
    start = time.time()
    logger.info("job.weekly_macro_train.start")
    engine.sync_engine.dispose()
    try:
        asyncio.run(_run())
        pipeline_job_success.labels(job_name=_JOB).inc()
        pipeline_job_last_success.labels(job_name=_JOB).set(time.time())
        logger.info("job.weekly_macro_train.complete")
    except Exception:
        pipeline_job_failure.labels(job_name=_JOB).inc()
        raise
    finally:
        pipeline_job_duration.labels(job_name=_JOB).observe(time.time() - start)


if __name__ == "__main__":
    main()
