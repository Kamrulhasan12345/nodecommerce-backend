from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipeline.jobs.on_spike_retrigger import main as run_job

with DAG(
    "on_spike_retrigger",
    start_date=datetime(2026, 1, 1),
    schedule=None,
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    description="On-demand spike retrigger — reruns inference for affected nodes/products",
) as dag:
    PythonOperator(task_id="run_on_spike_retrigger", python_callable=run_job)
