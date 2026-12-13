"""One daily run: each search's new jobs, summarized and sent."""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable

from job_finder.boards import BOARDS
from job_finder.model import JobPost, Scraper
from job_finder.search import newest_first, scrape_board
from job_finder_alerts.config import Config, Search
from job_finder_alerts.message import Tally, digest_message, error_message, job_message
from job_finder_alerts.state import State
from job_finder_alerts.summarize import Summarizer
from job_finder_alerts.telegram import TelegramError

log = logging.getLogger(__name__)

Send = Callable[[str, "tuple[str, str] | None"], None]
"""Sends one message: its HTML and an optional (label, URL) button."""

BETWEEN_SEARCHES = (5, 10)
"""Seconds to wait between two searches: a random number in this range."""


def key(job: JobPost) -> str:
    return job.id or job.job_url


def run(
    config: Config,
    state: State,
    summarizer: Summarizer,
    send: Send,
    proxies: list[str] | None = None,
    remember: bool = True,
) -> bool:
    """Send every search's new jobs, then a digest; True when every search and message worked.

    remember: record sent jobs in the state (off for a dry run)
    """
    seen: set[str] = set()
    tallies: list[Tally] = []
    for number, search in enumerate(config.search):
        if number:
            time.sleep(random.uniform(*BETWEEN_SEARCHES))
        tallies.append(
            run_search(search, state, summarizer, send, proxies, remember, seen)
        )
    ok = not any(t.failed or t.unsent for t in tallies)
    try:
        send(digest_message(tallies), None)
    except TelegramError as e:
        ok = False
        log.error(f"couldn't send the digest: {e}")
    return ok


def run_search(
    search: Search,
    state: State,
    summarizer: Summarizer,
    send: Send,
    proxies: list[str] | None,
    remember: bool,
    seen: set[str],
) -> Tally:
    """Send one search's new jobs; what it found and sent."""
    board = BOARDS[search.site]
    # Boards that fetch job pages separately do it only for the jobs kept below.
    later = board.add_details is not Scraper.add_details
    scraper_input = search.scraper_input(proxies).model_copy(
        update={"fetch_description": not later}
    )
    log.info(f"{search.name}: searching {board.label}")
    scraper, jobs = scrape_board(search.site, scraper_input)
    tally = Tally(search.name, found=len(jobs))
    if scraper.error:
        tally.failed = True
        log.error(f"{search.name}: {scraper.error}")
        try:
            send(error_message(search.name, board.label, scraper.error), None)
        except TelegramError as e:
            log.error(f"{search.name}: couldn't report the error: {e}")

    new = [
        job
        for job in sorted(jobs, key=newest_first)
        if key(job) not in state
        and key(job) not in seen
        and not search.excludes(job.title, job.company)
    ][: search.max_jobs]
    tally.new = len(new)
    log.info(
        f"{search.name}: {len(jobs)} found, {len(new)} new to send"
        f" (at most {search.max_jobs})"
    )
    if later and new:
        try:
            new = scraper.add_details(new)
        except Exception as e:
            log.warning(f"{search.name}: no job pages: {e}")

    for job in new:
        summary = summarizer.summarize(job.title, job.description)
        try:
            send(
                job_message(job, summary.text, search.name),
                (f"Open on {board.label}", job.job_url),
            )
        except TelegramError as e:
            tally.unsent += 1
            log.error(f"{search.name}: couldn't send {job.job_url}: {e}")
            continue
        seen.add(key(job))
        if remember:
            state.add(key(job))
        log.info(f"{search.name}: sent {job.title!r} (summary: {summary.source})")
    return tally
