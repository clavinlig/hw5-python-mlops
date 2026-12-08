"""Сбор ИТ-вакансий с публичных досок Ashby и обновление общего CSV-файла."""

import argparse
import csv
import fcntl
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .vacancy_data import FIELDS, normalize


API_URL = "https://api.ashbyhq.com/posting-api/job-board"
DEFAULT_BOARDS = "openai,ramp,notion,linear,plaid,harvey,replit,vanta"


def configured_boards():
    boards = list(dict.fromkeys(
        name.strip() for name in os.getenv("ASHBY_BOARDS", DEFAULT_BOARDS).split(",") if name.strip()
    ))
    if not boards or not all(re.fullmatch(r"[\w-]+", name) for name in boards):
        raise ValueError("ASHBY_BOARDS должен содержать имена досок через запятую")
    return boards


def create_session():
    session = requests.Session()
    retry = Retry(total=2, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504))
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def collect(directory, session, boards):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".collect.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = directory / "current"
        rows = {}
        if current.exists():
            with (current / "vacancies.csv").open(encoding="utf-8", newline="") as f:
                rows = {r["id"]: r for r in csv.DictReader(f)}
        previous_count = len(rows)
        changed = False
        observed_at = datetime.now(timezone.utc).isoformat()
        raw_count = 0
        for board in boards:
            response = session.get(f"{API_URL}/{board}", params={"includeCompensation": "true"}, timeout=(10, 45))
            response.raise_for_status()
            jobs = response.json()["jobs"]
            if not isinstance(jobs, list):
                raise ValueError(f"Ashby вернул некорректную доску {board}")
            raw_count += len(jobs)
            for job in jobs:
                row = normalize(job, board, observed_at)
                if row is None:
                    continue
                previous = rows.get(row["id"])
                if previous:
                    row["first_seen_at"] = previous["first_seen_at"]
                if row != previous:
                    rows[row["id"]] = row
                    changed = True

        if changed or not current.exists():
            runs = directory / "runs"
            runs.mkdir(exist_ok=True)
            run_id = uuid4().hex
            with TemporaryDirectory(dir=runs) as tmp:
                csv_path = Path(tmp) / "vacancies.csv"
                with csv_path.open("w", encoding="utf-8", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=FIELDS)
                    writer.writeheader()
                    writer.writerows(rows.values())
                Path(tmp).rename(runs / run_id)
            link = directory / f".current-{run_id}"
            link.symlink_to(Path("runs") / run_id, target_is_directory=True)
            link.replace(current)

        return {
            "run_id": current.resolve(strict=True).name, "raw_vacancies": raw_count,
            "new_it_vacancies": len(rows) - previous_count, "dataset_size": len(rows),
            "annual_ranges": sum(bool(r["salary_min"]) for r in rows.values()),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path(os.getenv("PIPELINE_DATA_DIR", "data/ashby")))
    args = parser.parse_args()
    with create_session() as session:
        print(json.dumps(collect(args.data_dir, session, configured_boards()), indent=2))


if __name__ == "__main__":
    main()
