from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipeline.jobs.weekly_train import main as run_job

with DAG(
    "weekly_global_train",
    start_date=datetime(2026, 1, 1),
    schedule="@weekly",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Weekly global LightGBM retrain (v1 — replaces 495 local models)",
) as dag:
    PythonOperator(task_id="run_weekly_global_train", python_callable=run_job)
