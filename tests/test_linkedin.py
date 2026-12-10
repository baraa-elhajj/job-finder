"""LinkedIn's pacing and retries, against a fake session: no network."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from typing import Any

import pytest

import job_finder.linkedin as linkedin
from job_finder.linkedin import LinkedIn, RateLimited, retry_after
from job_finder.model import JobPost, ScraperInput

SEARCH_URL = "/jobs-guest/jobs/api/seeMoreJobPostings/search"


@dataclass
class Response:
    status_code: int = 200
    text: str = ""
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class FakeSession:
    """Answers each GET with the route's response; records every request."""

    route: Callable[[str, dict[str, Any]], Response]
    headers: dict[str, str] = field(default_factory=dict)
    requests: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def get(self, url: str, params: dict[str, Any] | None = None) -> Response:
        self.requests.append((url, params or {}))
        return self.route(url, params or {})


def card(job_id: str, title: str = "Python Developer") -> str:
    return f"""
    <div class="base-search-card" data-entity-urn="urn:li:jobPosting:{job_id}">
      <h3 class="base-search-card__title">{title}</h3>
      <h4 class="base-search-card__subtitle">
        <a href="https://www.linkedin.com/company/acme?trk=x">Acme</a>
      </h4>
      <span class="job-search-card__location">Berlin, Berlin, Germany</span>
      <time datetime="2026-12-08"></time>
    </div>"""


def job_page(job_id: str) -> Response:
    return Response(
        text=f'<div class="show-more-less-html__markup"><p>About job {job_id}</p></div>',
        url=f"https://www.linkedin.com/jobs/view/{job_id}",
    )


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Every wait the scraper asks for, without waiting."""
    waited: list[float] = []
    monkeypatch.setattr(linkedin.time, "sleep", waited.append)
    return waited


def board(route: Callable[[str, dict[str, Any]], Response]) -> LinkedIn:
    """A LinkedIn board with a fake session and fixed delays."""
    scraper = LinkedIn()
    scraper.search_delay = (5, 5)
    scraper.detail_delay = (2, 2)
    scraper.session = FakeSession(route)  # type: ignore[assignment]
    scraper.scraper_input = ScraperInput(site_name="linkedin")
    scraper.fetched_details = False
    return scraper


def use_session(
    monkeypatch: pytest.MonkeyPatch, route: Callable[[str, dict[str, Any]], Response]
) -> FakeSession:
    """Make ``scrape`` use a fake session."""
    session = FakeSession(route)
    monkeypatch.setattr(linkedin, "Session", lambda *_, **__: session)
    monkeypatch.setattr(LinkedIn, "search_delay", (5, 5))
    monkeypatch.setattr(LinkedIn, "detail_delay", (2, 2))
    return session


def test_retry_after_reads_seconds_and_dates() -> None:
    assert retry_after(Response(headers={"retry-after": "12"})) == 12  # type: ignore[arg-type]
    later = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=90))
    seconds = retry_after(Response(headers={"retry-after": later}))  # type: ignore[arg-type]
    assert seconds is not None and 80 < seconds <= 90


def test_retry_after_is_capped_or_none() -> None:
    assert retry_after(Response(headers={"retry-after": "86400"})) == 300  # type: ignore[arg-type]
    assert retry_after(Response()) is None  # type: ignore[arg-type]
    assert retry_after(Response(headers={"retry-after": "0"})) is None  # type: ignore[arg-type]
    assert retry_after(Response(headers={"retry-after": "soon"})) is None  # type: ignore[arg-type]


def test_get_retries_429_after_waiting(sleeps: list[float]) -> None:
    answers = [Response(429), Response(429, headers={"retry-after": "7"}), Response()]
    scraper = board(lambda *_: answers.pop(0))
    assert scraper._get("https://www.linkedin.com/x").status_code == 200
    assert sleeps == [30, 7]


def test_get_gives_up_after_every_retry(sleeps: list[float]) -> None:
    scraper = board(lambda *_: Response(429))
    with pytest.raises(RateLimited, match="429 after 3 retries"):
        scraper._get("https://www.linkedin.com/x")
    assert sleeps == [30, 60, 120]
    assert len(scraper.session.requests) == 4  # type: ignore[attr-defined]


def test_get_does_not_retry_other_errors(sleeps: list[float]) -> None:
    scraper = board(lambda *_: Response(500))
    with pytest.raises(ValueError, match="500"):
        scraper._get("https://www.linkedin.com/x")
    assert sleeps == []


def test_add_details_waits_between_job_pages(sleeps: list[float]) -> None:
    scraper = board(lambda url, _: job_page(url.rsplit("/", 1)[1]))
    jobs = [
        JobPost(
            id=f"li-{n}", title="x", job_url=f"https://www.linkedin.com/jobs/view/{n}"
        )
        for n in (1, 2, 3)
    ]
    detailed = scraper.add_details(jobs)
    assert sleeps == [2, 2]
    assert [job.description for job in detailed] == [
        f"About job {n}" for n in (1, 2, 3)
    ]
    assert [url for url, _ in scraper.session.requests] == [  # type: ignore[attr-defined]
        f"https://www.linkedin.com/jobs/view/{n}" for n in (1, 2, 3)
    ]


def test_add_details_stops_when_rate_limited(sleeps: list[float]) -> None:
    def route(url: str, _: dict[str, Any]) -> Response:
        job_id = url.rsplit("/", 1)[1]
        return job_page(job_id) if job_id == "1" else Response(429)

    scraper = board(route)
    jobs = [
        JobPost(
            id=f"li-{n}", title="x", job_url=f"https://www.linkedin.com/jobs/view/{n}"
        )
        for n in (1, 2, 3)
    ]
    detailed = scraper.add_details(jobs)
    assert [job.description for job in detailed] == ["About job 1", None, None]
    assert scraper.warnings == [
        "no job pages for the last 2 jobs: response status code 429 after 3 retries"
        " (blocked: use a proxy)"
    ]
    # job 2 was tried with every retry; job 3 was not tried at all
    assert len(scraper.session.requests) == 1 + 4  # type: ignore[attr-defined]
    assert sleeps == [2, 30, 60, 120]


def test_add_details_keeps_job_when_its_page_fails(sleeps: list[float]) -> None:
    scraper = board(lambda *_: Response(404))
    job = JobPost(id="li-1", title="x", job_url="https://www.linkedin.com/jobs/view/1")
    assert scraper.add_details([job]) == [job]
    assert scraper.warnings == ["job 1: response status code 404"]


def test_scrape_fetches_descriptions_per_page(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
) -> None:
    def route(url: str, params: dict[str, Any]) -> Response:
        if url.endswith(SEARCH_URL):
            return Response(text=card("1") + card("2") + card("3"))
        return job_page(url.rsplit("/", 1)[1])

    session = use_session(monkeypatch, route)
    jobs = LinkedIn().scrape(
        ScraperInput(site_name="linkedin", fetch_description=True, results_wanted=2)
    )
    assert [job.id for job in jobs] == ["li-1", "li-2"]
    assert [job.description for job in jobs] == ["About job 1", "About job 2"]
    # one search page, then the two wanted job pages only, one delay apart
    assert len(session.requests) == 3
    assert sleeps == [2]


def test_scrape_without_descriptions_fetches_no_job_pages(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
) -> None:
    session = use_session(monkeypatch, lambda *_: Response(text=card("1") + card("2")))
    jobs = LinkedIn().scrape(ScraperInput(site_name="linkedin"))
    assert [(job.id, job.description) for job in jobs] == [
        ("li-1", None),
        ("li-2", None),
    ]
    assert [url for url, _ in session.requests] == [
        f"https://www.linkedin.com{SEARCH_URL}"
    ]


def test_add_details_after_scrape(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
) -> None:
    """Search first, keep some jobs, then fetch only their job pages."""

    def route(url: str, params: dict[str, Any]) -> Response:
        if url.endswith(SEARCH_URL):
            return Response(text=card("1") + card("2") + card("3"))
        return job_page(url.rsplit("/", 1)[1])

    session = use_session(monkeypatch, route)
    scraper = LinkedIn()
    jobs = scraper.scrape(ScraperInput(site_name="linkedin"))
    detailed = scraper.add_details([jobs[1]])
    assert [(job.id, job.description) for job in detailed] == [("li-2", "About job 2")]
    assert len(session.requests) == 2


def test_search_pages_retry_429(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
) -> None:
    answers = [Response(429), Response(text=card("1"))]
    use_session(monkeypatch, lambda *_: answers.pop(0))
    scraper = LinkedIn()
    jobs = scraper.scrape(ScraperInput(site_name="linkedin"))
    assert [job.id for job in jobs] == ["li-1"]
    assert scraper.error is None
    assert sleeps == [30]


def test_search_fails_when_still_rate_limited(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
) -> None:
    use_session(monkeypatch, lambda *_: Response(429))
    scraper = LinkedIn()
    assert scraper.scrape(ScraperInput(site_name="linkedin")) == []
    assert scraper.error == (
        "response status code 429 after 3 retries (blocked: use a proxy)"
    )


def test_remote_and_job_type_are_ignored_with_a_warning(
    monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
) -> None:
    """LinkedIn's guest search gives the same jobs with f_WT and f_JT (checked live)."""
    session = use_session(monkeypatch, lambda *_: Response(text=card("1")))
    scraper = LinkedIn()
    scraper.scrape(
        ScraperInput(site_name="linkedin", is_remote=True, job_type="internship")
    )
    assert scraper.warnings == [
        "is_remote isn't supported, ignoring it",
        "job_type isn't supported, ignoring it",
    ]
    _, params = session.requests[0]
    assert "f_WT" not in params and "f_JT" not in params
