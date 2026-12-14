from __future__ import annotations

import io
import json

import pandas as pd
import pytest

from job_finder.records import FIELDS, dump, records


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


def test_dump_jsonl_and_json(jobs: pd.DataFrame) -> None:
    lines = dump(jobs, "jsonl").splitlines()
    assert [json.loads(line)["title"] for line in lines] == ["Engineer", "Ingénieur"]
    assert json.loads(dump(jobs, "json")) == records(jobs, FIELDS)


def test_dump_csv(jobs: pd.DataFrame) -> None:
    read = pd.read_csv(io.StringIO(dump(jobs, "csv")))
    assert list(read.columns) == FIELDS
    assert list(read["title"]) == ["Engineer", "Ingénieur"]


def test_dump_needs_a_known_format(jobs: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="use csv, json or jsonl"):
        dump(jobs, "txt")
