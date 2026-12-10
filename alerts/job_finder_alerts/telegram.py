"""Sending messages with a Telegram bot: one HTTPS call per message, nothing to host."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from job_finder.util import Session
from job_finder_alerts.summarize import Client

log = logging.getLogger(__name__)

MAX_LENGTH = 4096
"""Telegram's limit for one message's text."""


class TelegramError(Exception):
    pass


@dataclass
class Telegram:
    token: str
    chat_id: str = ""
    client: Client = field(default_factory=lambda: Session(impersonate=None))
    pause: float = 1.0
    """Seconds between messages: Telegram allows about one a second in a chat."""
    retries: int = 3
    last_sent: float | None = None

    def call(self, method: str, payload: dict[str, Any]) -> Any:  # noqa: ANN401
        """A Bot API method's result; waits and retries when Telegram asks to.

        :raises TelegramError: Telegram refused, with its reason (never the token)
        """
        for attempt in range(self.retries + 1):
            try:
                response = self.client.post(
                    f"https://api.telegram.org/bot{self.token}/{method}",
                    json=payload,
                    timeout=30,
                )
                answer = response.json()
            except Exception as e:
                raise TelegramError(
                    f"{method}: {type(e).__name__}".replace(self.token, "…")
                ) from None
            if answer.get("ok"):
                return answer.get("result")
            retry_after = (answer.get("parameters") or {}).get("retry_after")
            if retry_after and attempt < self.retries:
                log.warning(f"Telegram asks to wait {retry_after}s")
                time.sleep(retry_after)
                continue
            raise TelegramError(f"{method}: {answer.get('description', 'refused')}")
        raise AssertionError("unreachable")

    def send(self, html: str, button: tuple[str, str] | None = None) -> None:
        """Send an HTML message to the chat, with a link button under it."""
        if self.last_sent is not None:
            time.sleep(max(0.0, self.last_sent + self.pause - time.monotonic()))
        payload: dict[str, Any] = {
            "chat_id": self.chat_id,
            "text": html,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if button:
            label, url = button
            payload["reply_markup"] = {
                "inline_keyboard": [[{"text": label, "url": url}]]
            }
        try:
            self.call("sendMessage", payload)
        finally:
            self.last_sent = time.monotonic()

    def chats(self) -> list[tuple[str, str]]:
        """The chats that messaged the bot lately: (chat ID, name)."""
        found: dict[str, str] = {}
        for update in self.call("getUpdates", {}) or []:
            message = update.get("message") or update.get("channel_post") or {}
            chat = message.get("chat")
            if chat:
                name = chat.get("title") or " ".join(
                    filter(None, [chat.get("first_name"), chat.get("last_name")])
                )
                found[str(chat["id"])] = name or chat.get("username") or ""
        return list(found.items())
