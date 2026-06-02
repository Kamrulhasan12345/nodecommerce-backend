from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator


def generate_weekly_report() -> None:
    import structlog
    logger = structlog.get_logger(__name__)
    logger.info("Weekly report generation — stub: would aggregate and email metrics summary")

with DAG(
    "weekly_report",
    start_date=datetime(2026, 1, 1),
    schedule="@weekly",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Weekly report — aggregate metrics summary",
) as dag:
    PythonOperator(task_id="generate_weekly_report", python_callable=generate_weekly_report)
