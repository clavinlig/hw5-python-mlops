"""DAG Airflow для сбора вакансий и проверки модели зарплат каждые пять минут."""

from datetime import timedelta

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG


with DAG(
    dag_id="ashby_it_salary",
    start_date=pendulum.datetime(2026, 1, 1, tz="UTC"),
    schedule="*/5 * * * *",
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=1)},
    tags=["mlops", "ashby"],
):
    collect = BashOperator(
        task_id="collect_vacancies", cwd="/opt/mlops",
        bash_command="/opt/mlops/.venv/bin/python -m src.pipeline collect",
        env={"PIPELINE_RUN_ID": "{{ run_id }}"}, append_env=True,
    )
    evaluate = BashOperator(
        task_id="train_and_compare", cwd="/opt/mlops",
        bash_command="/opt/mlops/.venv/bin/python -m src.pipeline evaluate",
        env={"PIPELINE_RUN_ID": "{{ run_id }}"}, append_env=True,
    )
    publish = BashOperator(
        task_id="publish_model", cwd="/opt/mlops",
        bash_command="/opt/mlops/.venv/bin/python -m src.pipeline publish",
        env={"PIPELINE_RUN_ID": "{{ run_id }}"}, append_env=True,
    )

    collect >> evaluate >> publish
