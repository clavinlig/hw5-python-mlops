"""Подготовка признаков, обучение модели и прогноз границ зарплатной вилки."""

import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

CATEGORIES = ("company", "location")
TARGETS = ("salary_min", "salary_max")


def feature_frame(rows):
    return rows.reindex(columns=["title", *CATEGORIES]).astype("string").fillna("")


def fit_model(features, targets, training_ids, *, baseline=False):
    if baseline:
        model = DummyRegressor(strategy="median")
    else:
        columns = ColumnTransformer([
            ("text", TfidfVectorizer(ngram_range=(1, 2), max_features=20_000, sublinear_tf=True), "title"),
            ("categories", OneHotEncoder(handle_unknown="ignore"), list(CATEGORIES)),
        ])
        model = Pipeline([("features", columns), ("ridge", Ridge(alpha=10.0, solver="lsqr"))])
    model.fit(features, targets)
    model.training_vacancy_ids_ = set(training_ids)
    return model


def predict_bounds(model, features):
    return np.sort(np.maximum(model.predict(features), 0), axis=1)


def salary_metrics(model, features, targets):
    errors = np.abs(predict_bounds(model, features) - np.asarray(targets)).mean(axis=0)
    return {"lower_mae": float(errors[0]), "upper_mae": float(errors[1]), "mean_mae": float(errors.mean())}
