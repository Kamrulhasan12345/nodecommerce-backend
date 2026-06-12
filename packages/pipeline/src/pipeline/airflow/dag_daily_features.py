from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipeline.jobs.daily_features import main as run_job

with DAG(
    "daily_features",
    start_date=datetime(2026, 1, 1),
    schedule="@daily",
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Daily feature refresh — ghost demand + impute + lags + calendar + events + graph",
) as dag:
    feature_task = PythonOperator(task_id="run_daily_features", python_callable=run_job)

    from pipeline.jobs.daily_event_features import main as run_event_features
    from pipeline.jobs.daily_agent_features import main as run_agent_features

    event_task = PythonOperator(task_id="run_event_features", python_callable=run_event_features)
    agent_task = PythonOperator(task_id="run_agent_features", python_callable=run_agent_features)

    feature_task >> event_task
    feature_task >> agent_task
