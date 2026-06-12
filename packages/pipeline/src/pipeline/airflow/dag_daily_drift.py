# ⚠️ BROKEN — do NOT enable until fixed.
# Uses r.node_id / r.date / r.features which don't exist on v3 FeatureStore.
# v3 FeatureStore has upazila_id, period, and 94 typed columns (f_ts_lag_*, f_prd_*, etc.).
# Need rewrite to: read typed columns → group into 10 feature groups per ARCHITECTURE.md §22
# → run KS test per group, not on raw blob.

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator


def run_drift_detection() -> None:
    import asyncio

    import pandas as pd
    import structlog
    from core.db import get_session
    from core.models.layer2_forecasting import FeatureStore
    from monitoring.drift import run_drift_report
    from sqlalchemy import select
    logger = structlog.get_logger(__name__)

    async def _run():
        async with get_session() as session:
            rows = (await session.execute(select(FeatureStore))).scalars().all()

        if not rows:
            logger.warning("No feature data for drift detection")
            return

        df = pd.DataFrame([{
            "node_id": r.node_id, "product_id": r.product_id,
            "date": r.date, **(r.features or {}),
        } for r in rows])

        mid = len(df) // 2
        ref_df = df.iloc[:mid]
        cur_df = df.iloc[mid:]

        result = run_drift_report({"features": ref_df}, {"features": cur_df})
        drifted = sum(1 for r in result["feature_drift"] if r["drifted"])
        logger.info("Drift detection complete", drifted_count=drifted)

    asyncio.run(_run())


with DAG(
    "daily_drift_detection",
    start_date=datetime(2026, 1, 1),
    schedule="@daily",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Daily drift detection — KS test on feature distributions",
) as dag:
    PythonOperator(task_id="run_drift_detection", python_callable=run_drift_detection)
