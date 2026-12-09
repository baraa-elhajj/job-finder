from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import pandas as pd

from job_finder.model import Country, DescriptionFormat, JobType, Site
from job_finder.search import SearchResult, run, validate
from job_finder.util import configure_logging

__all__ = ["SearchResult", "scrape_jobs", "search_jobs"]


def search_jobs(
    site_name: str | Site | Iterable[str | Site] | None = None,
    search_term: str | None = None,
    location: str | None = None,
    distance: int | None = 50,
    is_remote: bool | None = False,
    job_type: str | JobType | None = None,
    easy_apply: bool | None = None,
    results_wanted: int | None = 15,
    country: str | Country | None = "usa",
    proxies: str | Iterable[str] | None = None,
    ca_cert: str | Path | None = None,
    description_format: str | DescriptionFormat | None = "markdown",
    linkedin_company_ids: Iterable[int] | None = None,
    offset: int | None = 0,
    hours_old: int | None = None,
    enforce_annual_salary: bool | None = False,
    verbose: int | None = 1,
    user_agent: str | None = None,
    fetch_description: bool | None = False,
) -> SearchResult:
    """Search job boards at once.

    A board that fails gives no jobs; the result says why in ``errors``, and lists
    what each board ignored or noticed in ``warnings``.

    :raises ValueError: an argument is invalid
    """
    scraper_input = validate(locals())
    configure_logging(None if verbose is None else scraper_input.verbose)
    return run(scraper_input)


def scrape_jobs(
    site_name: str | Site | Iterable[str | Site] | None = None,
    search_term: str | None = None,
    location: str | None = None,
    distance: int | None = 50,
    is_remote: bool | None = False,
    job_type: str | JobType | None = None,
    easy_apply: bool | None = None,
    results_wanted: int | None = 15,
    country: str | Country | None = "usa",
    proxies: str | Iterable[str] | None = None,
    ca_cert: str | Path | None = None,
    description_format: str | DescriptionFormat | None = "markdown",
    linkedin_company_ids: Iterable[int] | None = None,
    offset: int | None = 0,
    hours_old: int | None = None,
    enforce_annual_salary: bool | None = False,
    verbose: int | None = 1,
    user_agent: str | None = None,
    fetch_description: bool | None = False,
) -> pd.DataFrame:
    """Search job boards at once: ``search_jobs``, as a table with one row per job.

    ``attrs["errors"]`` and ``attrs["warnings"]`` hold what ``search_jobs`` gives
    as ``errors`` and ``warnings``; most pandas operations drop ``attrs``, so keep
    them before changing the table, or use ``search_jobs``.

    :raises ValueError: an argument is invalid
    """
    return search_jobs(**locals()).frame()
