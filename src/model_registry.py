"""Поиск рабочей версии модели в реестре MLflow и загрузка модели по номеру версии."""

import mlflow
import mlflow.sklearn
from mlflow.exceptions import MlflowException

MODEL_NAME = "ashby-it-salary-usd"
EXPERIMENT_NAME = "ashby-it-salary-usd"
CHAMPION = "champion"


def champion_version(client):
    try:
        return int(client.get_model_version_by_alias(MODEL_NAME, CHAMPION).version)
    except MlflowException as exc:
        if exc.error_code != "RESOURCE_DOES_NOT_EXIST":
            raise
        return None


def load_version(version):
    return mlflow.sklearn.load_model(f"models:/{MODEL_NAME}/{version}")
