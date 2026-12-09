"""Jobs posted to Hacker News' monthly "Ask HN: Who is hiring?" threads.

Each top-level comment in a thread is one post, by convention headed
"Company | Role | Location | REMOTE | Pay | URL" in no fixed order. The posts
come from HN's search API (Algolia), which searches every thread at once.
"""

from __future__ import annotations

import html
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

from bs4 import BeautifulSoup

from job_finder.hacker_news.constant import (
    amount_pattern,
    api_url,
    apply_link,
    bare_link,
    currency_code,
    currency_codes,
    dash,
    fields,
    hiring,
    item_url,
    job_type_patterns,
    link_only,
    max_hits_per_page,
    min_hits_per_page,
    not_place,
    not_remote_pattern,
    not_salary,
    on_site_pattern,
    pay_hint,
    pay_intervals,
    pipe,
    place_aliases,
    range_join,
    remote_pattern,
    role_pattern,
    seeker,
    thread_author,
    thread_title,
    threads_per_request,
)
from job_finder.model import (
    Compensation,
    CompensationInterval,
    JobPost,
    JobType,
    Location,
    Page,
    Scraper,
    ScraperInput,
    Site,
)
from job_finder.util import (
    Session,
    check_status,
    create_session,
    description_fields,
    utc_date,
)

# Longest header field taken as a company, role or place; longer ones are prose.
max_field = 90


@dataclass
class Header:
    """What a post's first line says about the job."""

    text: str
    company: str | None = None
    title: str | None = None
    places: list[str] = field(default_factory=list)
    pay: str | None = None
    link: str | None = None


class HackerNews(Scraper[dict[str, object]]):
    site = Site.HACKER_NEWS
    label = "Hacker News"
    region = "Who is hiring?"

    def pages(self, scraper_input: ScraperInput) -> Iterator[Page[dict[str, object]]]:
        self.session = create_session(
            Session(scraper_input.proxies, follow_redirects=True), scraper_input
        )
        if scraper_input.easy_apply:
            self.warn("easy_apply isn't supported, ignoring it")
        self.places = self._place_patterns(scraper_input.location)
        # Filters dropping posts here need more hits per request.
        wanted = scraper_input.results_wanted + scraper_input.offset
        filtered = self.places or scraper_input.is_remote or scraper_input.job_type
        self.page_size = (
            max_hits_per_page
            if filtered
            else min(max_hits_per_page, max(min_hits_per_page, 3 * wanted))
        )
        cutoff = (
            int(time.time()) - scraper_input.hours_old * 3600
            if scraper_input.hours_old
            else None
        )
        threads = self._threads(cutoff)
        if not threads:
            raise ValueError("no 'Who is hiring?' thread found")
        before: int | None = None
        while True:
            hits = self._comments(threads, cutoff, before)
            yield [(str(hit.get("objectID")), hit) for hit in hits]
            if len(hits) < self.page_size:
                return
            # Algolia pages stop at 1000 hits, so page by time instead.
            before = min(int(str(hit.get("created_at_i", 0))) for hit in hits)

    def _get(self, params: dict[str, str | int]) -> list[dict[str, object]]:
        response = self.session.get(api_url, params=params)
        check_status(response)
        hits = response.json().get("hits")
        return hits if isinstance(hits, list) else []

    def _threads(self, cutoff: int | None) -> list[str]:
        """The thread ids to search: the latest, and any open since the cutoff."""
        stories = self._get(
            {
                "tags": f"story,author_{thread_author}",
                "hitsPerPage": threads_per_request,
                "attributesToRetrieve": "title,created_at_i",
                "attributesToHighlight": "",
            }
        )
        threads = [
            (int(str(story.get("created_at_i"))), str(story.get("objectID")))
            for story in stories
            if str(story.get("title", "")).startswith(thread_title)
        ]
        threads.sort(reverse=True)
        chosen: list[str] = []
        for opened, thread in threads:
            chosen.append(thread)
            # Posts since the cutoff can be in the last thread opened before it.
            if cutoff is None or opened <= cutoff:
                break
        return chosen

    def _comments(
        self, threads: list[str], cutoff: int | None, before: int | None
    ) -> list[dict[str, object]]:
        filters = []
        if cutoff is not None:
            filters.append(f"created_at_i>={cutoff}")
        if before is not None:
            filters.append(f"created_at_i<={before}")
        stories = ",".join(f"story_{thread}" for thread in threads)
        params: dict[str, str | int] = {
            "tags": f"comment,({stories})",
            "hitsPerPage": self.page_size,
            "attributesToRetrieve": fields,
            "attributesToHighlight": "",
            "typoTolerance": "false",
        }
        if self.scraper_input.search_term:
            params["query"] = self.scraper_input.search_term
        if filters:
            params["numericFilters"] = ",".join(filters)
        self.log.info(f"search posts in {len(threads)} thread(s)")
        return self._get(params)

    def parse(self, hit: dict[str, object]) -> JobPost | None:
        if hit.get("parent_id") != hit.get("story_id"):
            return None  # a reply to a post, not a post
        body = hit.get("comment_text")
        if not isinstance(body, str) or not body.strip():
            return None  # deleted or flagged
        header = self._parse_header(body)
        if not header or not self._wanted(header.text):
            return None
        post_id = str(hit.get("objectID"))
        job_types = self._job_types(header.text)
        remote = bool(remote_pattern.search(header.text)) and not (
            not_remote_pattern.search(header.text)
        )
        on_site = bool(on_site_pattern.search(header.text))
        return JobPost(
            id=f"hn-{post_id}",
            title=header.title or "Open roles",
            company=header.company,
            company_url_direct=header.link,
            location=Location(country="; ".join(header.places))
            if header.places
            else None,
            job_url=f"{item_url}{post_id}",
            job_url_direct=self._apply_link(body),
            date_posted=utc_date(float(str(hit.get("created_at_i") or 0))),
            job_type=job_types or None,
            is_remote=True if remote else False if on_site else None,
            work_from_home_type="Hybrid"
            if re.search(r"\bhybrid\b", header.text, re.IGNORECASE)
            else None,
            **self._parse_pay(header.pay).model_dump(),
        ).model_copy(
            update=description_fields(body, self.scraper_input.description_format)
        )

    def _wanted(self, header: str) -> bool:
        """Whether a post's header matches the location, remote and job type asked for."""
        if self.places and not any(place.search(header) for place in self.places):
            return False
        if self.scraper_input.is_remote and (
            not remote_pattern.search(header) or not_remote_pattern.search(header)
        ):
            return False
        job_type = self.scraper_input.job_type
        return not job_type or job_type in self._job_types(header)

    @staticmethod
    def _place_patterns(location: str | None) -> list[re.Pattern[str]]:
        """Patterns for the location, each part of it and their other spellings."""
        if not location or not location.strip():
            return []
        whole = location.strip().lower()
        names = {whole, *(part.strip() for part in whole.split(",") if part.strip())}
        for name in list(names):
            names.update(place_aliases.get(name, []))
        patterns = []
        for name in sorted(names):
            # Short names like "US" or "SF" only match in capitals, not "us".
            short = len(name.replace(".", "")) <= 3
            words = r"\s+".join(
                map(re.escape, (name.upper() if short else name).split())
            )
            flags = 0 if short else re.IGNORECASE
            patterns.append(re.compile(rf"(?<![\w.]){words}(?![\w])", flags))
        return patterns

    @staticmethod
    def _job_types(text: str) -> list[JobType]:
        return [
            kind for kind, pattern in job_type_patterns.items() if pattern.search(text)
        ]

    @staticmethod
    def _parse_header(body: str) -> Header | None:
        """The post's first line, or None for a comment that isn't a job post."""
        first = re.split(r"<p>", body, maxsplit=1)[0]
        soup = BeautifulSoup(first, "html.parser")
        link = next((str(a["href"]) for a in soup.find_all("a", href=True)), None)
        text = html.unescape(re.sub(r"\s+", " ", soup.get_text(" "))).strip(" *")
        if seeker.match(text):
            return None
        parts = (pipe if "|" in text else dash).split(text)
        parts = [part.strip(" ,;*[]") for part in parts]
        parts = [part for part in parts if part]
        if len(parts) < 2 and not hiring.search(text):
            return None  # a remark, not a post
        header = Header(
            text=text, link=None if link and apply_link.search(link) else link
        )
        if len(parts) < 2:
            return header  # prose: everything is in the description
        company = bare_link.sub("", parts[0]).strip(" ,;-")
        if link_only.fullmatch(parts[0]):
            company = re.sub(r"^(?:https?://)?(?:www\.)?", "", parts[0]).rstrip("/")
            header.link = header.link or f"https://{company}"
        header.company = company if 0 < len(company) <= max_field else None
        for part in parts[1:]:
            if len(part) > max_field or link_only.fullmatch(part):
                continue
            place = bool(remote_pattern.search(part) or on_site_pattern.search(part))
            role = bool(role_pattern.search(part)) and not place
            if pay_hint.search(part) and amount_pattern.search(part):
                header.pay = header.pay or part
                if not role or header.title:
                    continue
            if role:
                header.title = header.title or part
            elif (
                place
                or not (
                    not_place.search(part)
                    or any(
                        pattern.search(part) for pattern in job_type_patterns.values()
                    )
                )
                and part.lower() != (header.company or "").lower()
            ):
                header.places.append(part)
        return header

    @staticmethod
    def _parse_pay(text: str | None) -> Compensation:
        if not text:
            return Compensation()
        if not_salary.search(text):
            return Compensation()
        matches = list(amount_pattern.finditer(text))
        first = next(
            (i for i, m in enumerate(matches) if m["symbol"] or m["code"] or m["k"]),
            None,
        )
        if first is None:
            return Compensation()
        amounts = matches[first : first + 1]
        if first + 1 < len(matches):
            after = matches[first + 1]
            if range_join.fullmatch(text[matches[first].end() : after.start()]):
                amounts.append(after)
        interval = next(
            (kind for kind, pattern in pay_intervals.items() if pattern.search(text)),
            CompensationInterval.YEARLY,
        )
        # "$80-100k": a k on the second amount counts for the first.
        thousands = interval == CompensationInterval.YEARLY and any(
            match["k"] for match in amounts[:2]
        )

        def value(match: re.Match[str]) -> float:
            number = float(match["number"].replace(",", ""))
            return number * 1000 if match["k"] or thousands else number

        low = value(amounts[0])
        high = value(amounts[1]) if len(amounts) > 1 else low
        if not low <= high <= low * 4:
            high = low
        if interval == CompensationInterval.YEARLY and low < 1000:
            return Compensation()  # not a salary
        code = currency_code.search(text)
        symbol = next((m["symbol"] for m in amounts[:2] if m["symbol"]), None)
        currency = (
            code[1].upper() if code else currency_codes.get(symbol) if symbol else None
        )
        if not currency:
            return Compensation()
        return Compensation(
            interval=interval, min_amount=low, max_amount=high, currency=currency
        )

    @staticmethod
    def _apply_link(body: str) -> str | None:
        """The first link in the post that looks like a jobs page."""
        soup = BeautifulSoup(body, "html.parser")
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"])
            if apply_link.search(href):
                return href
        return None
