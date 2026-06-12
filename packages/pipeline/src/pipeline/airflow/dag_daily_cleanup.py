# ⚠️ BROKEN — do NOT enable until fixed.
# Import error: `core.models.layer6_execution` doesn't exist (should be layer6_aco).
# Even if fixed, this cleans up v2 ACO tables (FulfillmentQueue, InventoryReservation)
# which v3 pipeline never writes to. v3 cleanup of stale forecasts/features not implemented.

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator


def run_cleanup() -> None:
    import asyncio

    import structlog
    from core.db import get_session
    from core.models.layer6_execution import FulfillmentQueue, InventoryReservation
    from sqlalchemy import select
    logger = structlog.get_logger(__name__)

    async def _run():
        cutoff = datetime.utcnow() - timedelta(days=90)
        async with get_session() as session:
            expired = (await session.execute(
                select(InventoryReservation).where(InventoryReservation.expires_at < cutoff)
            )).scalars().all()
            for r in expired:
                await session.delete(r)
            stale = (await session.execute(
                select(FulfillmentQueue).where(
                    FulfillmentQueue.status.in_(["fulfilled", "cancelled"])
                )
            )).scalars().all()
            logger.info(
                "Cleanup complete",
                expired_reservations=len(expired),
                stale_queue_items=len(stale),
            )

    asyncio.run(_run())


with DAG(
    "daily_cleanup",
    start_date=datetime(2026, 1, 1),
    schedule="@daily",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Daily cleanup — expired reservations, stale queue items",
) as dag:
    PythonOperator(task_id="run_cleanup", python_callable=run_cleanup)
