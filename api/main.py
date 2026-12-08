"""HTTP-сервис для прогноза зарплаты по рабочей версии модели из MLflow."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from threading import Lock

import pandas as pd
from fastapi import FastAPI, HTTPException
from mlflow.tracking import MlflowClient
from pydantic import BaseModel, Field

from src.model_registry import champion_version, load_version
from src.salary_model import feature_frame, predict_bounds


LOGGER = logging.getLogger(__name__)


class Vacancy(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    company: str = Field(default="", max_length=200)
    location: str = Field(default="", max_length=300)



class Prediction(BaseModel):
    salary_min: int
    salary_max: int
    currency: str = "USD"
    period: str = "year"
    model_version: int


class ModelCache:
    def __init__(self):
        self._lock = Lock()
        self._current = None

    def get(self):
        with self._lock:
            return self._current

    def refresh(self):
        version = champion_version(MlflowClient())
        current = self.get()
        if version is None or (current and current[0] == version):
            return
        model = load_version(version)
        predict_bounds(model, feature_frame(pd.DataFrame([{"title": "Software Engineer"}])))
        with self._lock:
            self._current = version, model
        LOGGER.info("Loaded model version %s", version)


async def refresh_models(cache):
    while True:
        try:
            await asyncio.to_thread(cache.refresh)
        except Exception:
            LOGGER.exception("Unable to refresh the model")
        await asyncio.sleep(max(1, int(os.getenv("MODEL_POLL_SECONDS", "15"))))


@asynccontextmanager
async def lifespan(app):
    app.state.models = ModelCache()
    task = asyncio.create_task(refresh_models(app.state.models))
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Ashby · годовая зарплатная вилка ИТ-вакансии", lifespan=lifespan)


@app.get("/health")
def health():
    current = app.state.models.get()
    return {"status": "ready" if current else "warming_up", "model_version": current[0] if current else None}


@app.post("/predict")
def predict(vacancy: Vacancy) -> Prediction:
    current = app.state.models.get()
    if current is None:
        raise HTTPException(503, "Рабочая версия модели ещё загружается")
    version, model = current
    low, high = predict_bounds(model, feature_frame(pd.DataFrame([vacancy.model_dump()])))[0]
    return Prediction(salary_min=round(low), salary_max=round(high), model_version=version)
