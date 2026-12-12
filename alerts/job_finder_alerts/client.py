"""What the summarizer and Telegram need of an HTTP session, so tests can fake it."""

from __future__ import annotations

from typing import Any, Protocol

from job_finder.util import Session


class Response(Protocol):
    @property
    def status_code(self) -> int: ...
    @property
    def text(self) -> str: ...
    def json(self) -> Any: ...  # noqa: ANN401


class Client(Protocol):
    def post(
        self,
        url: str,
        *,
        json: dict[str, Any] = ...,
        headers: dict[str, str] = ...,
        timeout: float = ...,
    ) -> Response: ...


def session() -> Client:
    """A plain HTTPS session: APIs need no browser impersonation."""
    return Session(impersonate=None)
