"""The jobs already sent, so a job is sent once."""

from __future__ import annotations

import json
import os
from datetime import date, timedelta
from pathlib import Path

KEEP_DAYS = 60
"""Forget a job this many days after sending it; no search looks back that far."""


class State:
    """Job keys with the day each was first sent, kept in a JSON file."""

    def __init__(self, path: Path, today: date | None = None) -> None:
        self.path = path
        self.today = today or date.today()
        try:
            sent = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            sent = {}
        self.sent: dict[str, str] = {
            key: day
            for key, day in sent.items()
            if date.fromisoformat(day) > self.today - timedelta(days=KEEP_DAYS)
        }

    def __contains__(self, key: str) -> bool:
        return key in self.sent

    def __len__(self) -> int:
        return len(self.sent)

    def add(self, key: str) -> None:
        """Remember a sent job, and save at once: a crash later won't send it again."""
        self.sent.setdefault(key, self.today.isoformat())
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f".{self.path.name}.tmp")
        temporary.write_text(json.dumps(self.sent, indent=0, sort_keys=True), "utf-8")
        os.replace(temporary, self.path)
