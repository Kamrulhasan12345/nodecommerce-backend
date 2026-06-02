from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator


def warm_cache() -> None:
    import structlog
    from core.redis_client import redis_client
    logger = structlog.get_logger(__name__)
    keys = redis_client.keys("forecast:*") or []
    if keys:
        for key in keys:
            redis_client.expire(key, 3600)
    logger.info("Cache warmed", count=len(keys))

with DAG(
    "hourly_cache_warm",
    start_date=datetime(2026, 1, 1),
    schedule="@hourly",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=2)},
    description="Hourly cache warm — refresh TTL on forecast keys",
) as dag:
    PythonOperator(task_id="warm_cache", python_callable=warm_cache)
