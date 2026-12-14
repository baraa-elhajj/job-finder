"""The text of each Telegram message, in Telegram's HTML."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape

from job_finder.model import JobPost
from job_finder_alerts.telegram import MAX_LENGTH

INTERVALS = {
    "yearly": "yr",
    "monthly": "mo",
    "weekly": "wk",
    "daily": "day",
    "hourly": "hr",
}


def pay(job: JobPost) -> str | None:
    """ "EUR 60,000–75,000/yr", or None when the job gives no pay."""
    amounts = [f"{a:,.0f}" for a in (job.min_amount, job.max_amount) if a]
    if not amounts:
        return None
    text = "–".join(dict.fromkeys(amounts))
    if job.currency:
        text = f"{job.currency} {text}"
    if job.interval and (unit := INTERVALS.get(job.interval.value)):
        text += f"/{unit}"
    return text


def place(job: JobPost) -> str | None:
    """The job's location without repeats: "Berlin, Germany", not "Berlin, Berlin, Germany"."""
    if not job.location:
        return None
    return ", ".join(dict.fromkeys(job.location.display_location().split(", "))) or None


def job_message(job: JobPost, summary: str, search: str) -> str:
    """Title, company, place and date, pay when known, the summary, and #search."""
    facts = [
        f"🏢 {job.company}" if job.company else None,
        f"📍 {where}" if (where := place(job)) else None,
        f"📅 posted {job.date_posted.isoformat()}" if job.date_posted else None,
    ]
    head = [f"💼 <b>{escape(job.title)}</b>", escape(" · ".join(filter(None, facts)))]
    if salary := pay(job):
        head.append(escape(f"💰 {salary}"))
    tail = f"#{search}"
    room = MAX_LENGTH - len("\n".join(head)) - len(tail) - 2
    body = escape(summary)
    if len(body) > room:
        # Cut the text, not the HTML: an entity such as &amp; stays whole.
        pieces: list[str] = []
        used = 1  # the …
        for character in summary:
            piece = escape(character)
            if used + len(piece) > room:
                break
            pieces.append(piece)
            used += len(piece)
        body = "".join(pieces).rstrip() + "…"
    return "\n".join([*filter(None, head), body, tail])


def error_message(search: str, board: str, error: str) -> str:
    return f"⚠️ <b>{escape(board)} search failed</b>\n{escape(error)}\n#{escape(search)}"


@dataclass
class Tally:
    """What one search did, for the digest."""

    search: str
    found: int = 0
    """Every job the search returned, before leaving out the excluded and the sent."""
    new: int = 0
    """The jobs to send: new, not excluded, at most max_jobs."""
    unsent: int = 0
    """New jobs whose message couldn't be sent."""
    failed: bool = False
    """The search reported an error (its jobs, if any, are still counted)."""


def digest_message(tallies: list[Tally]) -> str:
    """The run's last message, one line: how many jobs the searches found and how many were new.

    It also says how many messages couldn't be sent and how many searches failed, when any did.
    """
    found = sum(t.found for t in tallies)
    new = sum(t.new for t in tallies)
    unsent = sum(t.unsent for t in tallies)
    failed = sum(t.failed for t in tallies)
    text = f"📋 <b>{found} job{'s' * (found != 1)} found, {new} new</b>"
    if unsent:
        text += f" · {unsent} not sent"
    if failed:
        text += f" · ⚠️ {failed} search{'es' * (failed != 1)} failed"
    return text
