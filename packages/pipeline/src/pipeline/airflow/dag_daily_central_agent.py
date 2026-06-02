from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipeline.jobs.daily_central_agent import main as run_job

with DAG(
    "daily_central_agent",
    start_date=datetime(2026, 1, 1),
    schedule="@daily",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Daily Central Research Agent run",
) as dag:
    PythonOperator(task_id="run_daily_central_agent", python_callable=run_job)
