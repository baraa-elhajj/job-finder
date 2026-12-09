from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime, timezone
from itertools import cycle
from typing import Any

from bs4 import BeautifulSoup
from curl_cffi import CurlOpt
from curl_cffi import requests as curl_requests
from curl_cffi.requests import BrowserTypeLiteral
from curl_cffi.requests.session import HttpMethod
from markdownify import markdownify as md

from job_finder.model import (
    DescriptionFormat,
    JobType,
    ScraperInput,
)

log_handler = logging.StreamHandler()
log_handler.setFormatter(logging.Formatter(logging.BASIC_FORMAT))


def configure_logging(verbose: int | None) -> None:
    """verbose: 0 errors only, 1 adds warnings, 2 all logs, None leaves the level alone"""
    logger = logging.getLogger("job_finder")
    if logging.root.handlers or any(h is not log_handler for h in logger.handlers):
        logger.removeHandler(log_handler)
    else:
        logger.addHandler(log_handler)
    if verbose is not None:
        logger.setLevel([logging.ERROR, logging.WARNING, logging.INFO][verbose])


def format_proxy(proxy: str) -> dict[str, str]:
    """A proxy URL for both schemes; a bare host:port gets http://."""
    if proxy in ("localhost", "http://localhost"):
        proxy = ""
    elif not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*://", proxy):
        proxy = f"http://{proxy}"
    return {"http": proxy, "https": proxy}


class Session(curl_requests.Session[curl_requests.Response]):
    """An HTTP session that takes the next proxy for each request."""

    def __init__(
        self,
        proxies: list[str] | None = None,
        *,
        impersonate: BrowserTypeLiteral | None = "chrome",
        follow_redirects: bool = False,
        clear_cookies: bool = False,
    ) -> None:
        proxies = proxies or []
        super().__init__(
            impersonate=impersonate,
            allow_redirects=follow_redirects,
            timeout=15,
            # A new proxy needs a new TLS session.
            curl_options={CurlOpt.SSL_SESSIONID_CACHE: 0}
            if len(set(proxies)) > 1
            else None,
        )
        self.proxy_cycle = cycle(map(format_proxy, proxies)) if proxies else None
        self.clear_cookies = clear_cookies
        self.ca_cert: str | None = None

    def request(  # type: ignore[override]
        self,
        method: HttpMethod,
        url: str,
        **kwargs: Any,  # noqa: ANN401
    ) -> curl_requests.Response:
        if self.clear_cookies:
            self.cookies.clear()
        if self.proxy_cycle:
            kwargs["proxies"] = next(self.proxy_cycle)
        if self.ca_cert:
            kwargs.setdefault("verify", self.ca_cert)
        return super().request(method, url, **kwargs)


def create_session(
    session: Session, scraper_input: ScraperInput, headers: dict[str, str] | None = None
) -> Session:
    if scraper_input.ca_cert:
        session.ca_cert = str(scraper_input.ca_cert)
    if headers:
        session.headers.update(headers)
    if scraper_input.user_agent:
        session.headers["user-agent"] = scraper_input.user_agent
    return session


def check_status(response: curl_requests.Response) -> None:
    if response.status_code != 200:
        hint = " (blocked: use a proxy)" if response.status_code in (403, 429) else ""
        raise ValueError(f"response status code {response.status_code}{hint}")


def _as_markup(text: str) -> str:
    return text if "<" in text else f"<!---->{text}"


def plain_converter(description_html: str | None) -> str | None:
    if description_html is None:
        return None
    soup = BeautifulSoup(_as_markup(description_html), "html.parser")
    return re.sub(r"\s+", " ", soup.get_text(separator=" ")).strip()


def extract_emails_from_text(text: str | None) -> list[str] | None:
    if not text:
        return None
    email_regex = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
    return list(dict.fromkeys(email_regex.findall(text)))


def description_fields(
    html: str | None, description_format: DescriptionFormat
) -> dict[str, object]:
    """The description in the format asked for, and the emails in it."""
    if html is None:
        return {"description": None, "emails": None}
    description: str | None
    if description_format == DescriptionFormat.MARKDOWN:
        description = md(_as_markup(html)).strip()
    elif description_format == DescriptionFormat.PLAIN:
        description = plain_converter(html)
    else:
        description = html
    return {
        "description": description or None,
        "emails": extract_emails_from_text(html),
    }


def utc_date(epoch: float | None) -> date | None:
    """The UTC date of a Unix time in seconds; None for a missing or zero one."""
    return datetime.fromtimestamp(epoch, timezone.utc).date() if epoch else None


def too_old(posted: float, hours_old: int | None) -> bool:
    return bool(hours_old and posted and posted < time.time() - hours_old * 3600)


def get_enum_from_job_type(job_type_str: str) -> JobType | None:
    try:
        return JobType(job_type_str)
    except ValueError:
        return None
