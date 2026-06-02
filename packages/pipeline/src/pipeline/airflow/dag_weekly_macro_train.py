from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipeline.jobs.weekly_macro_train import main as run_job

with DAG(
    "weekly_macro_train",
    start_date=datetime(2026, 1, 1),
    schedule="@weekly",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Weekly macro model retrain — XGBoost district-level",
) as dag:
    PythonOperator(task_id="run_weekly_macro_train", python_callable=run_job)
