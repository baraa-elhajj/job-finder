"""The saved searches in alerts.toml."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from job_finder.model import Country, JobType, ScraperInput, Site
from job_finder.search import validate


class Search(BaseModel):
    """One saved search: what to look for, where, and what to leave out."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^\w+$")
    """Names the search in messages, as a #hashtag: letters, digits and _ only."""
    site: Site = Site.LINKEDIN
    max_jobs: int = Field(20, ge=1)
    """The most jobs sent per day: the newest ones."""
    exclude_title: list[str] = []
    """Leave out a job whose title contains any of these (case-insensitive)."""
    exclude_company: list[str] = []
    """Leave out a job whose company contains any of these (case-insensitive)."""

    search_term: str | None = None
    location: str | None = None
    distance: int | None = Field(None, ge=0)
    country: Country = Country.USA
    is_remote: bool = False
    job_type: JobType | None = None
    easy_apply: bool | None = None
    linkedin_company_ids: list[int] | None = None
    results_wanted: int = Field(50, ge=1)
    """How many search results to look through, before leaving any out."""
    hours_old: int | None = Field(36, ge=1)
    """Only jobs posted this recently. More than 24 h, as a daily run can start late."""

    def scraper_input(self, proxies: list[str] | None = None) -> ScraperInput:
        """The board's search options: cards only (no job pages), plain-text descriptions.

        :raises ValueError: an option is invalid
        """
        options = self.model_dump(
            exclude={"name", "site", "max_jobs", "exclude_title", "exclude_company"}
        )
        return validate(
            {
                **options,
                "site_name": [self.site],
                "description_format": "plain",
                "proxies": proxies,
            }
        )

    def excludes(self, title: str, company: str | None) -> bool:
        title, company = title.casefold(), (company or "").casefold()
        return any(word.casefold() in title for word in self.exclude_title) or any(
            word.casefold() in company for word in self.exclude_company
        )


class LLM(BaseModel):
    """Which models write the summaries; each is tried in turn."""

    model_config = ConfigDict(extra="forbid")

    gemini_model: str = "gemini-3.5-flash-lite"
    groq_model: str = "openai/gpt-oss-20b"


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    search: list[Search] = Field(min_length=1)
    llm: LLM = LLM()


def load(path: Path) -> Config:
    """The searches in a TOML file, each over the file's ``[defaults]``.

    :raises ValueError: the file is missing, isn't TOML, or has an invalid search;
        the message says where
    """
    try:
        data: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise ValueError(f"{path}: {e.strerror}") from None
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"{path}: {e}") from None
    defaults = data.pop("defaults", {})
    searches = data.get("search")
    if isinstance(defaults, dict) and isinstance(searches, list):
        data["search"] = [
            {**defaults, **search} if isinstance(search, dict) else search
            for search in searches
        ]
    try:
        config = Config.model_validate(data)
    except ValidationError as e:
        raise ValueError(f"{path}: {_explain(e, data)}") from None

    names = [search.name for search in config.search]
    if repeated := sorted({name for name in names if names.count(name) > 1}):
        raise ValueError(f"{path}: two searches are named {', '.join(repeated)}")
    for search in config.search:
        try:
            search.scraper_input()
        except ValueError as e:
            raise ValueError(f"{path}: search {search.name}: {e}") from None
    return config


def _explain(error: ValidationError, data: dict[str, Any]) -> str:
    """Each problem as 'search NAME: key: what's wrong'."""
    messages = []
    for problem in error.errors():
        where = list(problem["loc"])
        if where[:1] == ["search"] and len(where) > 1 and isinstance(where[1], int):
            search = data["search"][where[1]]
            name = search.get("name") if isinstance(search, dict) else None
            where = [f"search {name or where[1] + 1}", *where[2:]]
        place = ".".join(map(str, where))
        message = problem["msg"]
        if where[-1:] == ["country"] and problem["type"] == "enum":
            # the 60 countries Indeed has sites for; LinkedIn doesn't use it at all
            message = (
                f"{problem['input']!r} isn't a country Indeed or Glassdoor has a site for."
                " LinkedIn doesn't need it: leave it out and put the country in location"
            )
        messages.append(f"{place}: {message}" if place else message)
    return "; ".join(messages)
