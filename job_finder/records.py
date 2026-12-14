from __future__ import annotations

import json

import pandas as pd

from job_finder.model import JobPost

FIELDS = list(JobPost.model_fields)


def records(jobs: pd.DataFrame, names: list[str]) -> list[dict[str, object]]:
    return [
        {name: rec[name] for name in names if not pd.isna(rec[name])}
        for rec in jobs[names].to_dict("records")
    ]


def dumps(value: object) -> str:
    return json.dumps(value, default=str, ensure_ascii=False, separators=(",", ":"))


def lines(jobs: pd.DataFrame, names: list[str]) -> list[str]:
    return [dumps(rec) + "\n" for rec in records(jobs, names)]


def dump(jobs: pd.DataFrame, kind: str) -> str:
    """Every field of the jobs as csv, json or jsonl text."""
    if kind == "csv":
        return jobs.to_csv(index=False)
    if kind == "json":
        return dumps(records(jobs, FIELDS))
    if kind == "jsonl":
        return "".join(lines(jobs, FIELDS))
    raise ValueError(f"{kind}: use csv, json or jsonl")
