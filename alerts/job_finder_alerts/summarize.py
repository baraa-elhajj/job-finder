"""Short summaries of job descriptions, from the first LLM that answers."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from job_finder.util import Session
from job_finder_alerts.config import LLM

log = logging.getLogger(__name__)

PROMPT = """\
Summarize this job posting for a job seeker in 4 to 6 short bullet points, one per \
line, each starting with "- ". Cover, when the posting says so:
- the role and its seniority;
- the must-have skills and experience;
- remote, hybrid or on-site;
- the salary;
- visa sponsorship, relocation or language requirements.
Plain text only: no headings, no bold, no introduction. Leave out anything the \
posting doesn't say; never guess."""

MAX_INPUT = 8000
"""Characters of description sent to the model; the start says the most."""
MAX_SUMMARY = 1200
EXCERPT = 500
"""Characters of description shown when no model answers."""


class Response(Protocol):
    @property
    def status_code(self) -> int: ...
    @property
    def text(self) -> str: ...
    def json(self) -> Any: ...  # noqa: ANN401


class Client(Protocol):
    """What the summarizer and Telegram need of an HTTP session."""

    def post(
        self,
        url: str,
        *,
        json: dict[str, Any] = ...,
        headers: dict[str, str] = ...,
        timeout: float = ...,
    ) -> Response: ...


@dataclass
class Provider:
    """An OpenAI-compatible chat API."""

    name: str
    base_url: str
    model: str
    api_key: str | None


def providers(llm: LLM, environ: dict[str, str]) -> list[Provider]:
    """Gemini, then Groq; their keys come from GEMINI_API_KEY and GROQ_API_KEY."""
    return [
        Provider(
            "gemini",
            "https://generativelanguage.googleapis.com/v1beta/openai/",
            llm.gemini_model,
            environ.get("GEMINI_API_KEY") or None,
        ),
        Provider(
            "groq",
            "https://api.groq.com/openai/v1/",
            llm.groq_model,
            environ.get("GROQ_API_KEY") or None,
        ),
    ]


@dataclass
class Summary:
    text: str
    source: str
    """The provider that wrote it, "excerpt" or "none"."""


@dataclass
class Summarizer:
    providers: list[Provider]
    client: Client = field(default_factory=lambda: Session(impersonate=None))
    pause: float = 4.0
    """Seconds between two calls to one provider: Gemini's free tier allows ~15 a minute."""
    last_call: dict[str, float] = field(default_factory=dict)

    def summarize(self, title: str, description: str | None) -> Summary:
        """The first provider's summary; an excerpt when none answers."""
        if not description or not description.strip():
            return Summary("No description: the job page couldn't be read.", "none")
        for provider in self.providers:
            if not provider.api_key:
                continue
            try:
                return Summary(self._ask(provider, title, description), provider.name)
            except Exception as e:
                log.warning(f"{provider.name} gave no summary: {e}")
        return Summary(excerpt(description), "excerpt")

    def _ask(self, provider: Provider, title: str, description: str) -> str:
        if waited := self.last_call.get(provider.name):
            time.sleep(max(0.0, waited + self.pause - time.monotonic()))
        self.last_call[provider.name] = time.monotonic()
        response = self.client.post(
            f"{provider.base_url}chat/completions",
            headers={"Authorization": f"Bearer {provider.api_key}"},
            json={
                "model": provider.model,
                "messages": [
                    {"role": "system", "content": PROMPT},
                    {
                        "role": "user",
                        "content": f"Job title: {title}\n\n{description[:MAX_INPUT]}",
                    },
                ],
                "temperature": 0.2,
                # Reasoning models spend part of this before they answer.
                "max_tokens": 2000,
            },
            timeout=60,
        )
        if response.status_code != 200:
            raise ValueError(f"status {response.status_code}: {response.text[:200]}")
        content = response.json()["choices"][0]["message"].get("content") or ""
        text = bullets(content)
        if not text:
            raise ValueError("empty answer")
        return text


def bullets(text: str) -> str:
    """The model's answer as "• " lines, without markdown emphasis or blank lines."""
    lines = []
    for line in text.splitlines():
        line = re.sub(r"\*\*|__|`", "", line).strip()
        line = re.sub(r"^(?:[-*•]|\d+[.)])\s*", "", line)
        if line:
            lines.append(f"• {line}")
    summary = "\n".join(lines)
    if len(summary) > MAX_SUMMARY:
        summary = summary[:MAX_SUMMARY].rsplit("\n", 1)[0]
    return summary


def excerpt(description: str) -> str:
    """The start of the description, cut at a word."""
    text = " ".join(description.split())
    if len(text) <= EXCERPT:
        return text
    return text[:EXCERPT].rsplit(" ", 1)[0] + "…"
