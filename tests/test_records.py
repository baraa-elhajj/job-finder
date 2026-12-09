from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from job_finder.records import FIELDS, records, save, save_path


@pytest.fixture
def jobs() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "site": "indeed",
                "title": "Engineer",
                "job_url": "https://a",
                "min_amount": 1.0,
            },
            {"site": "linkedin", "title": "Ingénieur", "job_url": "https://b"},
        ],
        columns=FIELDS,
    )


def test_records_leave_out_missing_fields(jobs: pd.DataFrame) -> None:
    assert records(jobs, ["title", "min_amount"]) == [
        {"title": "Engineer", "min_amount": 1.0},
        {"title": "Ingénieur"},
    ]


def test_save_jsonl_and_json(jobs: pd.DataFrame, tmp_path: Path) -> None:
    save(jobs, str(tmp_path / "out" / "jobs.jsonl"))
    lines = (tmp_path / "out" / "jobs.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["title"] for line in lines] == ["Engineer", "Ingénieur"]

    save(jobs, str(tmp_path / "jobs.json"))
    saved = json.loads((tmp_path / "jobs.json").read_text(encoding="utf-8"))
    assert saved == records(jobs, FIELDS)


def test_save_csv(jobs: pd.DataFrame, tmp_path: Path) -> None:
    save(jobs, str(tmp_path / "jobs.CSV"))
    read = pd.read_csv(tmp_path / "jobs.CSV")
    assert list(read.columns) == FIELDS
    assert list(read["title"]) == ["Engineer", "Ingénieur"]


def test_save_path_needs_a_known_extension() -> None:
    assert save_path("a/jobs.jsonl") == "a/jobs.jsonl"
    with pytest.raises(ValueError, match="use .csv, .json or .jsonl"):
        save_path("jobs.txt")
