"""Формирование строк подключения к PostgreSQL из переменных окружения."""

import os
import sys
from urllib.parse import quote


def database_url(database, driver):
    user = quote(os.environ["POSTGRES_USER"], safe="")
    password = quote(os.environ["POSTGRES_PASSWORD"], safe="")
    return f"postgresql+{driver}://{user}:{password}@postgres:5432/{database}"


if __name__ == "__main__":
    if sys.argv[1] == "airflow":
        print(database_url("airflow", "psycopg2"), end="")
    else:
        os.execv(sys.executable, [
            sys.executable, "-m", "mlflow", "server",
            "--host", "0.0.0.0", "--port", "5000", "--workers", "1",
            "--backend-store-uri", database_url("mlflow", "psycopg"),
            "--artifacts-destination", "/var/lib/mlflow/artifacts",
            "--allowed-hosts", "mlflow:5000,localhost,localhost:*,127.0.0.1,127.0.0.1:*",
        ])
