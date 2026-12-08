"""Этапы пайплайна Airflow для сбора вакансий, сравнения моделей и публикации рабочей версии."""

import argparse
import logging
import os
from pathlib import Path

import mlflow
import mlflow.sklearn
import pandas as pd
from mlflow.tracking import MlflowClient

from .collect_vacancies import collect, configured_boards, create_session
from .model_registry import CHAMPION, EXPERIMENT_NAME, MODEL_NAME, champion_version, load_version
from .run_store import Base, evaluated_vacancies, get_run, stats_engine, update_run, utc_now
from .salary_model import TARGETS, feature_frame, fit_model, salary_metrics


LOGGER = logging.getLogger(__name__)
DATA_DIR = Path(os.getenv("PIPELINE_DATA_DIR", "data/ashby"))
TERMINAL = {"promoted", "kept", "skipped"}


def collect_data(engine, run_key):
    existing = get_run(engine, run_key)
    if existing and existing.dataset_run:
        return
    update_run(engine, run_key, status="collecting", message=None, finished_at=None)
    try:
        with create_session() as session:
            state = collect(DATA_DIR, session, configured_boards())
    except Exception as exc:
        update_run(engine, run_key, status="collect_failed", message=str(exc)[:2000], finished_at=utc_now())
        raise
    update_run(
        engine, run_key, status="collected", dataset_run=state["run_id"],
        raw_rows=state["raw_vacancies"], new_rows=state["new_it_vacancies"],
        dataset_rows=state["dataset_size"], candidate_rows=state["annual_ranges"],
    )


def split_for_evaluation(dataset, seen, min_train, min_fresh):
    ordered = dataset.sort_values(["first_seen_at", "published", "id"]).reset_index(drop=True)
    seen_positions = ordered.index[ordered.id.isin(seen)]
    after_previous_check = seen_positions[-1] + 1 if len(seen_positions) else 0
    available = min(len(ordered) - after_previous_check, len(ordered) - min_train)
    if available < min_fresh:
        return None
    evaluation_size = min(available, max(min_fresh, min(100, len(ordered) // 5)))
    return ordered.iloc[:-evaluation_size], ordered.tail(evaluation_size)



def register_model(model, kind, run_key):
    info = mlflow.sklearn.log_model(model, name=kind)
    version = mlflow.register_model(info.model_uri, MODEL_NAME, tags={
        "kind": kind, "pipeline_run_key": run_key,
    })
    return int(version.version)


def evaluate(engine, run_key):
    job = get_run(engine, run_key)
    if job is None or not job.dataset_run:
        raise ValueError("Сначала требуется завершённая выгрузка для этого запуска")
    if job.status in TERMINAL | {"evaluated"}:
        return
    try:
        evaluate_dataset(engine, job)
    except Exception as exc:
        update_run(engine, run_key, status="evaluate_failed", message=str(exc)[:2000], finished_at=utc_now())
        raise


def evaluate_dataset(engine, job):
    run_key = job.run_key
    update_run(engine, run_key, status="evaluating", message=None, finished_at=None)
    dataset = pd.read_csv(DATA_DIR / "runs" / job.dataset_run / "vacancies.csv", dtype={"id": str})
    dataset = dataset.dropna(subset=list(TARGETS))

    client = MlflowClient()
    incumbent_version = champion_version(client)
    incumbent = load_version(incumbent_version) if incumbent_version is not None else None
    seen = evaluated_vacancies(engine)
    if incumbent is not None:
        seen.update(incumbent.training_vacancy_ids_)

    split = split_for_evaluation(
        dataset, seen, int(os.getenv("PIPELINE_MIN_TRAIN", "40")),
        int(os.getenv("PIPELINE_MIN_FRESH", "5")),
    )
    if split is None:
        update_run(engine, run_key, status="skipped", message="Недостаточно данных для свежей проверки",
                   production_version=incumbent_version, finished_at=utc_now())
        return

    training, evaluation = split
    x_train, x_eval = feature_frame(training), feature_frame(evaluation)
    y_train, y_eval = training[list(TARGETS)], evaluation[list(TARGETS)]
    candidate = fit_model(x_train, y_train, training.id)
    if incumbent is None:
        incumbent = fit_model(x_train, y_train, training.id, baseline=True)
    candidate_metrics = salary_metrics(candidate, x_eval, y_eval)
    incumbent_metrics = salary_metrics(incumbent, x_eval, y_eval)
    improvement = incumbent_metrics["mean_mae"] - candidate_metrics["mean_mae"]
    replace = improvement > 0

    mlflow.set_experiment(EXPERIMENT_NAME)
    metrics = {f"{kind}_{metric}": value for kind, results in (
        ("candidate", candidate_metrics), ("champion", incumbent_metrics),
    ) for metric, value in results.items()}
    with mlflow.start_run(run_name=run_key) as run:
        mlflow.log_params({
            "dataset_run": job.dataset_run, "train_rows": len(training),
            "validation_rows": len(evaluation), "target": "annual_base_salary_usd",
            "reference": incumbent_version if incumbent_version is not None else "median",
            "candidate": "tfidf_ridge", "ridge_alpha": 10.0,
        })
        mlflow.log_metrics({**metrics, "improvement_mae": improvement})
        candidate_version = register_model(candidate, "candidate", run_key)
        promote_version = candidate_version if replace else None
        if incumbent_version is None and not replace:
            promote_version = register_model(incumbent, "baseline", run_key)
        update_run(
            engine, run_key, status="evaluated", training_rows=len(training),
            validation_rows=len(evaluation), evaluated_ids=evaluation.id.tolist(),
            champion_version=incumbent_version, candidate_version=candidate_version,
            promote_version=promote_version, mlflow_run=run.info.run_id,
            improvement_mae=improvement, **metrics,
        )


def publish(engine, run_key):
    job = get_run(engine, run_key)
    if job and job.status in TERMINAL:
        return
    if job is None or job.status not in {"evaluated", "publish_failed"}:
        raise ValueError("Сначала требуется завершённое сравнение моделей")
    try:
        client = MlflowClient()
        if job.promote_version is not None:
            client.set_registered_model_alias(MODEL_NAME, CHAMPION, str(job.promote_version))
        production = champion_version(client)
    except Exception as exc:
        update_run(engine, run_key, status="publish_failed", message=str(exc)[:2000], finished_at=utc_now())
        raise
    update_run(
        engine, run_key, status="promoted" if job.promote_version is not None else "kept",
        production_version=production, message=None, finished_at=utc_now(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["collect", "evaluate", "publish", "init-db"])
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    engine = stats_engine()
    try:
        if args.stage == "init-db":
            Base.metadata.create_all(engine)
        else:
            actions = {"collect": collect_data, "evaluate": evaluate, "publish": publish}
            actions[args.stage](engine, os.environ["PIPELINE_RUN_ID"])
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
