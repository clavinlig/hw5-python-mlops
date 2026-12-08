"""Хранение истории запусков и метрик моделей в отдельной базе статистики."""

import os
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, Integer, String, Text, create_engine, select
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


def utc_now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"

    run_key: Mapped[str] = mapped_column(String(250), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), default="collecting")
    message: Mapped[str | None] = mapped_column(Text)
    dataset_run: Mapped[str | None] = mapped_column(String(64))
    raw_rows: Mapped[int | None] = mapped_column(Integer)
    new_rows: Mapped[int | None] = mapped_column(Integer)
    dataset_rows: Mapped[int | None] = mapped_column(Integer)
    candidate_rows: Mapped[int | None] = mapped_column(Integer)
    training_rows: Mapped[int | None] = mapped_column(Integer)
    validation_rows: Mapped[int | None] = mapped_column(Integer)
    evaluated_ids: Mapped[list | None] = mapped_column(JSON)
    mlflow_run: Mapped[str | None] = mapped_column(String(64))
    champion_version: Mapped[int | None] = mapped_column(Integer)
    candidate_version: Mapped[int | None] = mapped_column(Integer)
    promote_version: Mapped[int | None] = mapped_column(Integer)
    production_version: Mapped[int | None] = mapped_column(Integer)
    candidate_lower_mae: Mapped[float | None] = mapped_column(Float)
    candidate_upper_mae: Mapped[float | None] = mapped_column(Float)
    candidate_mean_mae: Mapped[float | None] = mapped_column(Float)
    champion_lower_mae: Mapped[float | None] = mapped_column(Float)
    champion_upper_mae: Mapped[float | None] = mapped_column(Float)
    champion_mean_mae: Mapped[float | None] = mapped_column(Float)
    improvement_mae: Mapped[float | None] = mapped_column(Float)


def stats_engine():
    override = os.getenv("STATS_DATABASE_URL")
    url = override or URL.create(
        "postgresql+psycopg", username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"], host="postgres", database="pipeline_stats",
    )
    return create_engine(url, pool_pre_ping=True)


@contextmanager
def transaction(engine):
    with Session(engine, expire_on_commit=False) as session, session.begin():
        yield session


def update_run(engine, run_key, **values):
    with transaction(engine) as session:
        run = session.get(PipelineRun, run_key)
        if run is None:
            run = PipelineRun(run_key=run_key)
            session.add(run)
        for key, value in values.items():
            setattr(run, key, value)


def get_run(engine, run_key):
    with transaction(engine) as session:
        return session.get(PipelineRun, run_key)


def evaluated_vacancies(engine):
    with transaction(engine) as session:
        results = session.scalars(select(PipelineRun.evaluated_ids).where(PipelineRun.evaluated_ids.is_not(None)))
        return {vacancy_id for ids in results if ids for vacancy_id in ids}
