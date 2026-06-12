# ⚠️ BROKEN — do NOT enable until fixed.
# Renames v3 columns to v2 names before passing to monitoring functions:
#   r.upazila_id → "node_id"  (monitoring expects "upazila_id")
#   r.period      → "date"    (monitoring expects "period")
#   features: {}  ← FeatureStore has no features blob
# validate_feature_store() will KeyError on df["upazila_id"].

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator


def run_data_quality() -> None:
    import asyncio

    import pandas as pd
    import structlog
    from core.db import get_session
    from core.models.layer2_forecasting import DemandForecast, FeatureStore, RecsysScore
    from monitoring.data_quality import run_all_suites
    from sqlalchemy import select
    logger = structlog.get_logger(__name__)

    async def _run():
        async with get_session() as session:
            fs_rows = (await session.execute(
                select(FeatureStore)
            )).scalars().all()
            df_rows = (await session.execute(
                select(DemandForecast)
            )).scalars().all()
            rs_rows = (await session.execute(
                select(RecsysScore)
            )).scalars().all()

        fs_df = pd.DataFrame([{
            "node_id": r.upazila_id, "product_id": r.product_id,
            "date": r.period, "features": {},
        } for r in fs_rows])
        df_df = pd.DataFrame([{
            "node_id": r.upazila_id, "product_id": r.product_id,
            "date": r.period, "F_P90": r.F_P90,
        } for r in df_rows])
        rs_df = pd.DataFrame([{
            "node_id": r.node_id, "product_id": r.product_id,
            "affinity_score": r.affinity_score,
        } for r in rs_rows])

        result = run_all_suites(fs_df, df_df, rs_df)
        logger.info("Data quality check complete", overall=result.get("overall"))
        return result

    asyncio.run(_run())


with DAG(
    "daily_data_quality",
    start_date=datetime(2026, 1, 1),
    schedule="@daily",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Daily data quality — validate feature_store, forecasts, recsys",
) as dag:
    PythonOperator(task_id="run_data_quality", python_callable=run_data_quality)
