"""Shared fixtures. Every board is replaced by a fake, so no test touches the network."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import pytest

from job_finder.boards import BOARDS
from job_finder.model import JobPost, Scraper, ScraperInput, Site


@dataclass
class Plan:
    """What a fake board does when it's asked to scrape."""

    jobs: list[JobPost] = field(default_factory=list)
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    raises: Exception | None = None
    inputs: list[ScraperInput] = field(default_factory=list)


def job(**fields: object) -> JobPost:
    """A job with just enough fields; override any of them."""
    values: dict[str, object] = {
        "title": "Engineer",
        "job_url": "https://example.com/1",
    }
    values.update(fields)
    return JobPost.model_validate(values)


def fake_scraper(board: type[Scraper], plan: Plan) -> type[Scraper]:
    """The board, with its name and region, but scraping by the plan."""

    class Fake(board):  # type: ignore[valid-type,misc]
        def scrape(self, scraper_input: ScraperInput) -> list[JobPost]:
            plan.inputs.append(scraper_input)
            if plan.raises:
                raise plan.raises
            for warning in plan.warnings:
                self.warn(warning)
            if plan.error:
                self.fail(plan.error)
            return list(plan.jobs)

    return Fake


Boards = Callable[..., Plan]


@pytest.fixture(autouse=True)
def boards(monkeypatch: pytest.MonkeyPatch) -> Boards:
    """Replace every board with a fake that finds nothing.

    Call the fixture to set what one board does:
    ``boards("indeed", jobs=[job()], error="blocked")``.
    """
    real = dict(BOARDS)
    for site, board in real.items():
        monkeypatch.setitem(BOARDS, site, fake_scraper(board, Plan()))

    def set_board(
        site: str,
        jobs: Iterable[JobPost] = (),
        error: str | None = None,
        warnings: Iterable[str] = (),
        raises: Exception | None = None,
    ) -> Plan:
        plan = Plan(list(jobs), error, list(warnings), raises)
        monkeypatch.setitem(BOARDS, Site(site), fake_scraper(real[Site(site)], plan))
        return plan

    return set_board
