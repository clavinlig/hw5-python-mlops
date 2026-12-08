ARG AIRFLOW_IMAGE_NAME=apache/airflow:3.4.0-python3.12
FROM ghcr.io/astral-sh/uv:0.8.19 AS uv
FROM ${AIRFLOW_IMAGE_NAME}
USER root
COPY --from=uv /uv /usr/local/bin/uv
RUN mkdir -p /opt/mlops /var/lib/mlops /var/lib/mlflow/artifacts \
    && chown -R 50000:0 /opt/mlops /var/lib/mlops /var/lib/mlflow
WORKDIR /opt/mlops
ENV UV_PROJECT_ENVIRONMENT=/opt/mlops/.venv UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --chown=50000:0 pyproject.toml uv.lock .python-version ./
USER airflow
RUN uv sync --locked --no-dev --no-install-project --python "$(command -v python)"
COPY --chown=50000:0 src src
COPY --chown=50000:0 api api
COPY --chown=50000:0 docker/db_url.py docker/db_url.py
COPY --chown=50000:0 dags /opt/airflow/dags
