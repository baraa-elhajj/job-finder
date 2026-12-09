"""The job boards job-finder searches: add or remove a board here and in ``Site``."""

from __future__ import annotations

from typing import Any

from job_finder.bayt import Bayt
from job_finder.glassdoor import Glassdoor
from job_finder.hacker_news import HackerNews
from job_finder.indeed import Indeed
from job_finder.linkedin import LinkedIn
from job_finder.model import Scraper, Site
from job_finder.seek import Seek

BOARDS: dict[Site, type[Scraper[Any]]] = {
    board.site: board for board in (Indeed, LinkedIn, Glassdoor, HackerNews, Seek, Bayt)
}
"""Each board's scraper, in the order boards are listed."""

DEFAULT_SITES = ["indeed", "linkedin", "glassdoor"]
"""The boards the command line searches when --site isn't given."""
