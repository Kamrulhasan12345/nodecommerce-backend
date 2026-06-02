from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipeline.jobs.weekly_local_train import main as run_local
from pipeline.jobs.weekly_macro_train import main as run_macro


def full_retrain() -> None:
    run_macro()
    run_local()

with DAG(
    "weekly_full_retrain",
    start_date=datetime(2026, 1, 1),
    schedule="@weekly",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=10)},
    description="Weekly full retrain — macro XGBoost then local LightGBM",
) as dag:
    PythonOperator(task_id="run_full_retrain", python_callable=full_retrain)
