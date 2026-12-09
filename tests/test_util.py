from __future__ import annotations

import time
from datetime import date

import pytest

from job_finder.model import DescriptionFormat
from job_finder.util import (
    description_fields,
    extract_emails_from_text,
    format_proxy,
    plain_converter,
    too_old,
    utc_date,
)


@pytest.mark.parametrize(
    ("proxy", "url"),
    [
        ("1.2.3.4:8080", "http://1.2.3.4:8080"),
        ("user:pw@host:1", "http://user:pw@host:1"),
        ("socks5://host:1080", "socks5://host:1080"),
        ("https://host:443", "https://host:443"),
        ("localhost", ""),
    ],
)
def test_format_proxy(proxy: str, url: str) -> None:
    assert format_proxy(proxy) == {"http": url, "https": url}


HTML = "<p>Write to <b>jobs@example.com</b></p><ul><li>Python</li></ul>"


def test_description_markdown() -> None:
    fields = description_fields(HTML, DescriptionFormat.MARKDOWN)
    assert fields["description"] == "Write to **jobs@example.com**\n\n* Python"
    assert fields["emails"] == ["jobs@example.com"]


def test_description_plain_and_html() -> None:
    plain = description_fields(HTML, DescriptionFormat.PLAIN)
    assert plain["description"] == "Write to jobs@example.com Python"
    assert description_fields(HTML, DescriptionFormat.HTML)["description"] == HTML


def test_description_missing_or_empty() -> None:
    assert description_fields(None, DescriptionFormat.MARKDOWN) == {
        "description": None,
        "emails": None,
    }
    assert description_fields("", DescriptionFormat.PLAIN)["description"] is None


def test_plain_text_is_not_parsed_as_a_file_name() -> None:
    assert plain_converter("notes.html") == "notes.html"


def test_emails_are_unique_and_ordered() -> None:
    text = "b@x.io, a@y.org and b@x.io again"
    assert extract_emails_from_text(text) == ["b@x.io", "a@y.org"]
    assert extract_emails_from_text("") is None


def test_dates() -> None:
    assert utc_date(0) is None
    assert utc_date(None) is None
    assert utc_date(1_765_000_000) == date(2025, 12, 6)
    now = time.time()
    assert too_old(now - 7200, 1)
    assert not too_old(now - 1800, 1)
    assert not too_old(now - 7200, None)


def test_session_rotates_proxies_and_sends_the_ca_bundle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from curl_cffi import requests as curl_requests

    from job_finder.model import ScraperInput
    from job_finder.util import Session, create_session

    sent: list[dict[str, object]] = []
    monkeypatch.setattr(
        curl_requests.Session,
        "request",
        lambda self, method, url, **kwargs: sent.append(kwargs),
    )
    scraper_input = ScraperInput(ca_cert=__file__, user_agent="tests")  # type: ignore[arg-type]
    session = create_session(
        Session(["a:1", "b:2"], clear_cookies=True), scraper_input, {"x-board": "1"}
    )
    session.cookies.set("seen", "yes")
    for _ in range(3):
        session.get("https://example.com")
    assert [kwargs["proxies"]["https"] for kwargs in sent] == [  # type: ignore[index]
        "http://a:1",
        "http://b:2",
        "http://a:1",
    ]
    assert {kwargs["verify"] for kwargs in sent} == {__file__}
    assert not session.cookies
    assert session.headers["user-agent"] == "tests"
    assert session.headers["x-board"] == "1"
