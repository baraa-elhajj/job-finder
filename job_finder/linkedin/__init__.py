from __future__ import annotations

import random
import re
import time
from collections.abc import Iterator
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from bs4.element import Tag
from curl_cffi import requests as curl_requests

from job_finder.linkedin.constant import (
    currencies,
    detail_delay,
    empty_page,
    headers,
    hourly_threshold,
    jobs_per_page,
    lower_limit,
    max_results,
    max_retry_after,
    monthly_threshold,
    pay_intervals,
    retry_waits,
    salary_range,
    search_delay,
    upper_limit,
)
from job_finder.linkedin.util import criteria, is_job_remote, parse_location
from job_finder.model import (
    Compensation,
    CompensationInterval,
    Country,
    JobPost,
    Page,
    Scraper,
    ScraperInput,
    Site,
    annual_factor,
)
from job_finder.util import (
    Session,
    check_status,
    create_session,
    description_fields,
    get_enum_from_job_type,
    plain_converter,
)


class RateLimited(ValueError):
    """LinkedIn still answers 429 (too many requests) after every retry."""


def retry_after(response: curl_requests.Response) -> float | None:
    """The seconds a 429's Retry-After asks for (a number or an HTTP date), at most
    ``max_retry_after``; None when there is none."""
    value = response.headers.get("retry-after")
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        seconds = (when - datetime.now(timezone.utc)).total_seconds()
    return min(max(seconds, 0), max_retry_after) or None


class LinkedIn(Scraper[tuple[str, Tag]]):
    site = Site.LINKEDIN
    label = "LinkedIn"

    base_url = "https://www.linkedin.com"
    search_delay = search_delay
    detail_delay = detail_delay
    retry_waits = retry_waits
    pages_from_offset = True

    def pages(self, scraper_input: ScraperInput) -> Iterator[Page[tuple[str, Tag]]]:
        self.session = create_session(
            Session(scraper_input.proxies, follow_redirects=True, clear_cookies=True),
            scraper_input,
            headers,
        )
        self.fetched_details = False
        for name in ("is_remote", "job_type"):
            if getattr(scraper_input, name):
                self.warn(f"{name} isn't supported, ignoring it")
        params = self._search_params()
        start = scraper_input.offset
        while start < max_results:
            if start > scraper_input.offset:
                time.sleep(random.uniform(*self.search_delay))
            response = self._get(
                f"{self.base_url}/jobs-guest/jobs/api/seeMoreJobPostings/search",
                params={**params, "start": start},
            )
            soup = BeautifulSoup(response.text, "html.parser")
            job_cards = soup.find_all(class_="base-search-card")
            if not job_cards:
                if response.text.strip() != empty_page:
                    raise ValueError("unexpected page with no jobs (blocked?)")
                if start:
                    self.log.warning(
                        f"empty page at start={start} (the end of the results, or throttled)"
                    )
                return
            cards = [
                (str(card.get("data-entity-urn", "")).split(":")[-1], card)
                for card in job_cards
            ]
            yield [(job_id, (job_id, card)) for job_id, card in cards if job_id]
            if len(job_cards) < jobs_per_page:
                return
            start += jobs_per_page

    def _get(self, url: str, **kwargs: Any) -> curl_requests.Response:  # noqa: ANN401
        """GET, waiting and retrying while LinkedIn answers 429 (too many requests).

        :raises RateLimited: still 429 after every wait in ``retry_waits``
        :raises ValueError: any other status but 200
        """
        for wait in (*self.retry_waits, None):
            response = self.session.get(url, **kwargs)
            if response.status_code != 429:
                break
            if wait is None:
                raise RateLimited(
                    f"response status code 429 after {len(self.retry_waits)} retries"
                    " (blocked: use a proxy)"
                )
            seconds = retry_after(response) or wait
            self.log.warning(f"rate limited (429), retrying in {seconds:g}s")
            time.sleep(seconds)
        check_status(response)
        return response

    def _search_params(self) -> dict[str, str | int]:
        scraper_input = self.scraper_input
        params: dict[str, str | int | None] = {
            "keywords": scraper_input.search_term,
            "location": scraper_input.location,
            "distance": scraper_input.distance,
        }
        if scraper_input.easy_apply:
            params["f_AL"] = "true"
        if scraper_input.linkedin_company_ids:
            params["f_C"] = ",".join(map(str, scraper_input.linkedin_company_ids))
        if scraper_input.hours_old:
            params["f_TPR"] = f"r{scraper_input.hours_old * 3600}"
        return {name: value for name, value in params.items() if value is not None}

    def parse(self, item: tuple[str, Tag]) -> JobPost:
        job_id, job_card = item
        title_tag = job_card.find("h3", class_="base-search-card__title")
        if title_tag is None:
            raise ValueError("no title")
        title = title_tag.get_text(strip=True)

        company_tag = job_card.find("h4", class_="base-search-card__subtitle")
        if company_tag is None:
            raise ValueError("no company")
        company_link = company_tag.find("a", href=True)
        location_tag = job_card.find("span", class_="job-search-card__location")
        if location_tag is None:
            raise ValueError("no location")
        location = parse_location(location_tag.text.strip())
        time_tag = job_card.find("time")
        try:
            date_posted = (
                date.fromisoformat(str(time_tag["datetime"])) if time_tag else None
            )
        except (TypeError, KeyError, ValueError):
            date_posted = None

        return JobPost(
            id=f"li-{job_id}",
            title=title,
            company=company_tag.get_text(strip=True),
            company_url=str(company_link["href"]).split("?")[0]
            if company_link
            else None,
            location=location,
            is_remote=is_job_remote(title, location),
            date_posted=date_posted,
            job_url=f"{self.base_url}/jobs/view/{job_id}",
        )

    def add_details(self, jobs: list[JobPost]) -> list[JobPost]:
        """The jobs with what their job pages add: description, pay, logo and criteria.

        Waits ``detail_delay`` before each job page but the first. When LinkedIn keeps
        answering 429, the jobs left keep only what the search gave.
        """
        detailed: list[JobPost] = []
        for index, job in enumerate(jobs):
            if self.fetched_details:
                time.sleep(random.uniform(*self.detail_delay))
            self.fetched_details = True
            try:
                details = self._fetch_details((job.id or "").removeprefix("li-"))
            except RateLimited as e:
                self.warn(f"no job pages for the last {len(jobs) - index} jobs: {e}")
                return detailed + jobs[index:]
            detailed.append(job.model_copy(update=details))
        return detailed

    @staticmethod
    def _parse_salary(text: str) -> Compensation:
        """ "$117,000.00/yr - $234,000.00/yr" """
        match = re.fullmatch(
            r"([^\d\s]+) ?([\d,]+\.\d\d)(/\w+) - [^\d\s]+ ?([\d,]+\.\d\d)/\w+",
            " ".join(text.split()),
        )
        if not match:
            return Compensation()
        currency, low, interval, high = match.groups()
        return Compensation(
            interval=pay_intervals.get(interval),
            min_amount=float(low.replace(",", "")),
            max_amount=float(high.replace(",", "")),
            currency=currencies.get(currency, currency),
        )

    @staticmethod
    def _guess_salary(description: str | None) -> Compensation:
        """The first "$min - $max" of the text; the interval from the size of the amounts"""
        match = salary_range.search(description or "")
        if not match:
            return Compensation()
        low, high = (float(match[i].replace(",", "")) for i in (1, 3))
        if match[2] or match[4]:
            low, high = (round(x * 1000, 2) if x < 1000 else x for x in (low, high))
        if low < 1:
            return Compensation()
        if low < hourly_threshold:
            interval, below = CompensationInterval.HOURLY, hourly_threshold
        elif low < monthly_threshold:
            interval, below = CompensationInterval.MONTHLY, monthly_threshold
        else:
            interval, below = CompensationInterval.YEARLY, upper_limit + 1
        factor = annual_factor[interval.value]
        if high >= below or not (
            lower_limit <= low * factor < high * factor <= upper_limit
        ):
            return Compensation()
        return Compensation(
            interval=interval, min_amount=low, max_amount=high, currency="USD"
        )

    def _fetch_details(self, job_id: str) -> dict[str, object]:
        """
        The job page's description, pay, logo and criteria; empty when the page can't be read

        :raises RateLimited: LinkedIn still answers 429 after every retry
        """
        try:
            response = self._get(f"{self.base_url}/jobs/view/{job_id}")
        except RateLimited:
            raise
        except Exception as e:
            self.warn(f"job {job_id}: {e}")
            return {}
        path = urlparse(response.url).path
        if not path.startswith("/jobs/view/"):
            self.warn(f"job {job_id}: redirected to {path}")
            return {}

        soup = BeautifulSoup(response.text, "html.parser")
        div_content = soup.find("div", class_="show-more-less-html__markup")
        if div_content:
            div_content.attrs.clear()
        html = div_content.prettify(formatter="html") if div_content else None
        fields = description_fields(html, self.scraper_input.description_format)
        logo_image = soup.find("img", class_="artdeco-entity-image")
        salary_tag = soup.find("div", class_="compensation__salary")
        employment_type = criteria(soup, "Employment type")
        job_type = (
            get_enum_from_job_type(employment_type.lower().replace("-", ""))
            if employment_type
            else None
        )
        job_level = criteria(soup, "Seniority level")
        pay = self._parse_salary(salary_tag.get_text() if salary_tag else "")
        source = None
        if pay == Compensation() and self.scraper_input.country == Country.USA:
            pay, source = self._guess_salary(plain_converter(html)), "description"
        return {
            **fields,
            **pay.model_dump(),
            "salary_source": source,
            "job_type": [job_type] if job_type else None,
            "job_level": job_level.lower() if job_level else None,
            "job_function": criteria(soup, "Job function"),
            "company_industry": criteria(soup, "Industries"),
            "company_logo": logo_image.get("data-delayed-url") if logo_image else None,
        }
