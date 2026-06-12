from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipeline.jobs.daily_cold_start import main as run_job

with DAG(
    "daily_cold_start",
    start_date=datetime(2026, 1, 1),
    schedule="@daily",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Daily cold-start index rebuild — builds FAISS/sklearn similarity index from known upazila demographics",
) as dag:
    PythonOperator(task_id="build_cold_start_index", python_callable=run_job)
