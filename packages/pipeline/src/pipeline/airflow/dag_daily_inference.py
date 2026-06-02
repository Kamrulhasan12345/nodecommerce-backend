from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipeline.jobs.daily_inference import main as run_job

with DAG(
    "daily_inference",
    start_date=datetime(2026, 1, 1),
    schedule="@daily",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Daily inference — macro + local predict, hybrid merge",
) as dag:
    PythonOperator(task_id="run_daily_inference", python_callable=run_job)
