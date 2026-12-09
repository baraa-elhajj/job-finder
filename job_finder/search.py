"""Checking search options, and running a search on the boards."""

from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from typing import Any, get_args

import pandas as pd
from pydantic import ValidationError

from job_finder.boards import BOARDS
from job_finder.model import JobPost, Scraper, ScraperInput, Site

column_types = {
    name: {
        str: "str",
        float: "float64",
        int: "int64",
        bool: "bool",
        date: "object",
    }.get((get_args(field.annotation) or (field.annotation,))[0], "str")
    for name, field in JobPost.model_fields.items()
}


def validate(options: Mapping[str, object]) -> ScraperInput:
    """The options as a ScraperInput; None and empty text count as not given.

    :raises ValueError: an option is invalid, with a message for people
    """
    try:
        return ScraperInput.model_validate(
            {
                name: value
                for name, value in options.items()
                if not (value is None or isinstance(value, str) and not value)
            }
        )
    except ValidationError as e:
        messages = []
        for error in e.errors():
            name, value = error["loc"][0], error["input"]
            shown = type(value).__name__ if name == "proxies" else repr(value)
            messages.append(f"Invalid {name}: {shown}. {error['msg']}")
        raise ValueError("; ".join(messages)) from None


def scrape_board(
    site: Site, scraper_input: ScraperInput
) -> tuple[Scraper[Any], list[JobPost]]:
    scraper = BOARDS[site]()
    try:
        jobs = scraper.scrape(scraper_input)
    except Exception as e:  # a board fails alone; the others carry on
        scraper.log.info("traceback", exc_info=True)  # shown with -v
        scraper.fail(f"unexpected error: {e}")
        return scraper, []
    scraper.log.info("finished scraping")
    return scraper, jobs


@dataclass
class SearchResult:
    """What a search found, board by board."""

    jobs: list[JobPost]
    """Every board's jobs, each with its ``site``: by board, then newest first."""
    errors: dict[str, str] = field(default_factory=dict)
    """Why a board failed, by board; a failed board gives no jobs."""
    warnings: dict[str, list[str]] = field(default_factory=dict)
    """Options a board ignored, and other things worth knowing, by board."""

    def frame(self) -> pd.DataFrame:
        """The jobs as a table, one row per job and a column per field; ``attrs``
        holds ``errors`` and ``warnings``."""
        jobs = pd.DataFrame(
            [job.model_dump() for job in self.jobs], columns=list(JobPost.model_fields)
        )
        if not self.jobs:
            jobs = jobs.astype(column_types)
        jobs.attrs = {"errors": self.errors, "warnings": self.warnings}
        return jobs


def newest_first(job: JobPost) -> tuple[str, bool, int]:
    posted = job.date_posted
    return job.site or "", posted is None, -posted.toordinal() if posted else 0


def run(scraper_input: ScraperInput) -> SearchResult:
    """Search every board in scraper_input.site_name at once."""
    sites = list(dict.fromkeys(scraper_input.site_name))
    with ThreadPoolExecutor() as executor:
        found = executor.map(scrape_board, sites, [scraper_input] * len(sites))
        results = {
            site.value: result for site, result in zip(sites, found, strict=True)
        }
    jobs = [
        (job.annualised() if scraper_input.enforce_annual_salary else job).model_copy(
            update={"site": site}
        )
        for site, (_, board_jobs) in results.items()
        for job in board_jobs
    ]
    return SearchResult(
        sorted(jobs, key=newest_first),
        {site: s.error for site, (s, _) in results.items() if s.error},
        {site: s.warnings for site, (s, _) in results.items() if s.warnings},
    )
