from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from job_finder.model import (
    CompensationInterval,
    Country,
    JobType,
    Location,
    ScraperInput,
    Site,
)
from tests.conftest import job


def test_row_flattens_location_lists_and_enums() -> None:
    row = job(
        location=Location(city="Chicago", state="IL", country=Country.USA),
        job_type=[JobType.FULL_TIME, JobType.CONTRACT],
        emails=["a@example.com", "b@example.com"],
        interval=CompensationInterval.YEARLY,
        date_posted=date(2026, 12, 1),
    ).model_dump()
    assert row["location"] == "Chicago, IL, USA"
    assert row["job_type"] == "fulltime, contract"
    assert row["emails"] == "a@example.com, b@example.com"
    assert row["interval"] == "yearly"
    assert row["date_posted"] == date(2026, 12, 1)


def test_row_has_every_field() -> None:
    assert list(job().model_dump()) == list(type(job()).model_fields)


def test_salary_source_only_with_pay() -> None:
    assert job().model_dump()["salary_source"] is None
    assert job(min_amount=10).model_dump()["salary_source"] == "direct_data"
    assert (
        job(max_amount=10, salary_source="description").model_dump()["salary_source"]
        == "description"
    )


def test_location_keeps_unknown_country_text() -> None:
    assert Location(city="Paris", country="Narnia").display_location() == (
        "Paris, Narnia"
    )
    assert Location(country=Country.UK).display_location() == "UK"
    assert Location(country="germany").display_location() == "Germany"


@pytest.mark.parametrize(
    ("text", "country"),
    [
        ("UAE", Country.UNITEDARABEMIRATES),
        (" United States ", Country.USA),
        ("turkey", Country.TURKEY),
        ("Czechia", Country.CZECHREPUBLIC),
    ],
)
def test_country_aliases(text: str, country: Country) -> None:
    assert Country(text) is country


def test_annualised_converts_hourly_pay() -> None:
    hourly = job(interval=CompensationInterval.HOURLY, min_amount=20, max_amount=30)
    yearly = hourly.annualised()
    assert yearly.interval is CompensationInterval.YEARLY
    assert (yearly.min_amount, yearly.max_amount) == (41600, 62400)


def test_annualised_leaves_yearly_and_missing_pay() -> None:
    yearly = job(interval=CompensationInterval.YEARLY, min_amount=1)
    assert yearly.annualised() is yearly
    unknown = job(min_amount=1)
    assert unknown.annualised() is unknown


def test_scraper_input_takes_one_or_several_sites() -> None:
    assert ScraperInput(site_name="indeed").site_name == [Site.INDEED]  # type: ignore[arg-type]
    assert ScraperInput(proxies="http://p:1").proxies == ["http://p:1"]  # type: ignore[arg-type]
    assert ScraperInput().site_name == list(Site)


def test_scraper_input_rejects_unknown_site_and_bad_counts() -> None:
    with pytest.raises(ValidationError):
        ScraperInput(site_name=["nope"])  # type: ignore[list-item]
    with pytest.raises(ValidationError):
        ScraperInput(results_wanted=0)
