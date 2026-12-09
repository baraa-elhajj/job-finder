from __future__ import annotations

import math
from collections.abc import Iterator

from job_finder.model import (
    Compensation,
    Country,
    JobPost,
    Location,
    Page,
    Scraper,
    ScraperInput,
    Site,
)
from job_finder.seek.constant import (
    details_alias,
    job_type_codes,
    job_type_labels,
    jobs_per_page,
    km_per_mile,
    markets,
    max_distance_km,
    pay_intervals,
    private_advertiser,
    rate_limited,
    remote_arrangement,
    salary_pattern,
    thousands_separator,
)
from job_finder.seek.model import Job, JobDetails, JobSearch, Market
from job_finder.util import (
    Session,
    check_status,
    create_session,
    description_fields,
    too_old,
)


class Seek(Scraper[dict[str, object]]):
    site = Site.SEEK
    label = "SEEK"
    region = "Australia & Asia"

    base_url = "https://au.seek.com"
    search_url = f"{base_url}/api/jobsearch/v5/search"
    graphql_url = f"{base_url}/graphql"
    pages_from_offset = True

    def pages(self, scraper_input: ScraperInput) -> Iterator[Page[dict[str, object]]]:
        self.country = scraper_input.country
        if self.country not in markets:
            self.warn(f"country {self.country.value} isn't supported, skipping it")
            return
        self.market = markets[self.country]
        self.session = create_session(Session(scraper_input.proxies), scraper_input)
        params = self._search_params()
        page = scraper_input.offset // jobs_per_page + 1
        skip = scraper_input.offset % jobs_per_page
        while True:
            response = self.session.get(self.search_url, params=params | {"page": page})
            check_status(response)
            search = JobSearch.model_validate(response.json())
            place = scraper_input.location
            if page == 1 and place and not search.location:
                if place.strip().lower() != self.country.value:
                    self.warn(f"location '{place}' not found")
            yield [(row.get("id"), row) for row in search.data][skip:]
            skip = 0
            # Jobs come newest first: a page of only old ones ends the search.
            stale = self.dropped_on_page and not self.kept_on_page
            if stale or page >= math.ceil(search.totalCount / jobs_per_page):
                return
            page += 1

    def add_details(self, jobs: list[JobPost]) -> list[JobPost]:
        details = self._fetch_details([job.id for job in jobs if job.id])
        return [job.model_copy(update=details.get(job.id or "", {})) for job in jobs]

    def _search_params(self) -> dict[str, str | int]:
        params: dict[str, str | int | None] = {
            "siteKey": self.market.site_key,
            "pageSize": jobs_per_page,
            "keywords": self.scraper_input.search_term,
            "where": self.scraper_input.location,
        }
        distance = self.scraper_input.distance
        if self.scraper_input.location and distance is not None:
            params["distance"] = min(round(distance * km_per_mile), max_distance_km)
        if hours_old := self.scraper_input.hours_old:
            params["daterange"] = max(2, math.ceil(hours_old / 24))
            params["sortmode"] = "ListedDate"
        job_type = self.scraper_input.job_type
        if job_type in job_type_codes:
            params["worktype"] = job_type_codes[job_type]
        elif job_type:
            self.warn(f"job_type {job_type.value} isn't supported, ignoring it")
        if self.scraper_input.is_remote:
            params["workarrangement"] = remote_arrangement
        if self.scraper_input.easy_apply:
            self.warn("easy_apply isn't supported, ignoring it")
        return {name: value for name, value in params.items() if value is not None}

    def parse(self, raw: dict[str, object]) -> JobPost | None:
        job = Job.model_validate(raw)
        if too_old(job.listingDate.timestamp(), self.scraper_input.hours_old):
            return None
        job_types = [
            job_type
            for label in job.workTypes
            for job_type in job_type_labels.get(label, [])
        ]
        company = job.companyName or job.advertiser
        return JobPost(
            id=f"seek-{job.id}",
            title=job.title,
            company=None if company == private_advertiser else company,
            company_url=job.companyUrl,
            company_logo=job.serpLogoUrl,
            location=self._parse_location(job.location, self.country),
            job_url=f"https://{self.market.domain}/job/{job.id}",
            date_posted=job.listingDate.date(),
            job_type=job_types or None,
            is_remote=any(a.id == remote_arrangement for a in job.arrangements),
            **self._parse_salary(job, self.market).model_dump(),
            listing_type=job.jobAdType.lower() if job.jobAdType else None,
            job_function=job.classification,
        )

    @staticmethod
    def _parse_location(label: str | None, country: Country) -> Location:
        """label is "Suburb, Area", an area alone ("Sydney NSW") or the country."""
        if not label or label.lower() == country.value:
            return Location(country=country)
        city, comma, state = label.partition(", ")
        if not comma:
            return Location(state=label, country=country)
        return Location(city=city, state=state, country=country)

    @staticmethod
    def _parse_salary(job: Job, market: Market) -> Compensation:
        match = salary_pattern.fullmatch(job.salaryLabel or "")
        if not match:
            return Compensation()
        if not job.currencyLabel and match["symbol"] != market.currency_symbol:
            return Compensation()
        low, high = (
            float(thousands_separator.sub("", amount).replace(",", "."))
            for amount in (match["low"], match["high"] or match["low"])
        )
        return Compensation(
            interval=pay_intervals[match["unit"]],
            min_amount=low,
            max_amount=high,
            currency=job.currencyLabel or market.currency,
        )

    def _fetch_details(self, job_ids: list[str]) -> dict[str, dict[str, object]]:
        """The description and company details by job id, in one request."""
        details: dict[str, dict[str, object]] = {}
        try:
            aliases = "".join(
                details_alias % (job_id[5:], job_id[5:]) for job_id in job_ids
            )
            response = self.session.post(
                self.graphql_url,
                json={
                    "query": f"query($zone: Zone!) {{{aliases}}}",
                    "variables": {"zone": self.market.zone},
                },
            )
            check_status(response)
            answer = response.json()
            errors = answer.get("errors") or []
            codes = [(error.get("extensions") or {}).get("code") for error in errors]
            warning = "job details rate limited: use proxies"
            if rate_limited in codes:
                if warning not in self.warnings:
                    self.warn(warning)
            elif errors:
                self.warn(f"job details: {errors[0].get('message')}")
            for alias, raw in (answer.get("data") or {}).items():
                job = JobDetails.model_validate(raw or {})
                details[f"seek-{alias[1:]}"] = {
                    **description_fields(
                        job.content, self.scraper_input.description_format
                    ),
                    "company_industry": job.industry,
                    "company_url_direct": job.website,
                    "company_addresses": job.primaryLocation,
                    "company_num_employees": job.size,
                    "company_description": job.description,
                    "company_rating": job.rating,
                    "company_reviews_count": job.reviews,
                }
        except Exception as e:
            self.warn(f"job details: {e}")
        return details
