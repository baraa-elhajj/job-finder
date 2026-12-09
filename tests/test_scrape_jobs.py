from __future__ import annotations

import inspect
from datetime import date

import pytest

from job_finder import scrape_jobs, search_jobs
from job_finder.model import CompensationInterval, Site
from job_finder.records import FIELDS
from tests.conftest import Boards, job


def test_no_jobs_gives_typed_empty_frame() -> None:
    jobs = scrape_jobs(site_name="indeed")
    assert jobs.empty
    assert list(jobs.columns) == FIELDS
    assert jobs["min_amount"].dtype == "float64"
    assert jobs.attrs == {"errors": {}, "warnings": {}}


def test_jobs_are_sorted_by_board_then_newest(boards: Boards) -> None:
    boards(
        "linkedin",
        jobs=[
            job(title="old", date_posted=date(2026, 1, 1)),
            job(title="new", date_posted=date(2026, 6, 1)),
        ],
    )
    boards("indeed", jobs=[job(title="indeed")])
    jobs = scrape_jobs(site_name=["linkedin", "indeed"])
    assert list(jobs["title"]) == ["indeed", "new", "old"]
    assert list(jobs["site"]) == ["indeed", "linkedin", "linkedin"]


def test_errors_and_warnings_per_board(boards: Boards) -> None:
    boards("indeed", error="blocked")
    boards("linkedin", jobs=[job()], warnings=["is_remote isn't supported"])
    jobs = scrape_jobs(site_name=["indeed", "linkedin"])
    assert jobs.attrs == {
        "errors": {"indeed": "blocked"},
        "warnings": {"linkedin": ["is_remote isn't supported"]},
    }


def test_enforce_annual_salary(boards: Boards) -> None:
    boards(
        "indeed",
        jobs=[job(interval=CompensationInterval.MONTHLY, min_amount=1000)],
    )
    jobs = scrape_jobs(site_name="indeed", enforce_annual_salary=True)
    assert (jobs.at[0, "interval"], jobs.at[0, "min_amount"]) == ("yearly", 12000)


def test_options_reach_the_board(boards: Boards) -> None:
    plan = boards("seek")
    scrape_jobs(
        site_name="seek",
        search_term="nurse",
        location="",
        country="Australia",
        job_type="fulltime",
        hours_old=24,
    )
    (given,) = plan.inputs
    assert given.search_term == "nurse"
    assert given.location is None
    assert given.country.value == "australia"
    assert given.hours_old == 24


def test_each_board_runs_once(boards: Boards) -> None:
    plan = boards("bayt")
    scrape_jobs(site_name=["bayt", Site.BAYT, "bayt"])
    assert len(plan.inputs) == 1


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"site_name": "nope"}, "Invalid site_name: 'nope'"),
        ({"results_wanted": 0}, "Invalid results_wanted: 0"),
        ({"country": "atlantis"}, "Invalid country: 'atlantis'"),
        ({"proxies": 5}, "Invalid proxies: int"),
    ],
)
def test_invalid_options(options: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        scrape_jobs(**options)  # type: ignore[arg-type]


def test_a_crashing_board_fails_alone(boards: Boards) -> None:
    boards("indeed", raises=KeyError("data"))
    boards("linkedin", jobs=[job()])
    jobs = scrape_jobs(site_name=["indeed", "linkedin"])
    assert list(jobs["site"]) == ["linkedin"]
    assert jobs.attrs["errors"] == {"indeed": "unexpected error: 'data'"}


def test_search_jobs_gives_a_typed_result(boards: Boards) -> None:
    boards("indeed", error="blocked")
    boards("bayt", jobs=[job(date_posted=date(2026, 1, 1)), job(title="undated")])
    result = search_jobs(site_name=["indeed", "bayt"])
    assert [j.title for j in result.jobs] == ["Engineer", "undated"]
    assert {j.site for j in result.jobs} == {"bayt"}
    assert result.errors == {"indeed": "blocked"}
    assert list(result.frame()["title"]) == ["Engineer", "undated"]


def test_scrape_jobs_takes_the_same_arguments_as_search_jobs() -> None:
    def parameters(function: object) -> list[tuple[str, object]]:
        signature = inspect.signature(function)  # type: ignore[arg-type]
        return [(p.name, p.default) for p in signature.parameters.values()]

    assert parameters(scrape_jobs) == parameters(search_jobs)
