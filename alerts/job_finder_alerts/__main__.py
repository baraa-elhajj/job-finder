"""job-alerts: send each saved search's new jobs to Telegram, once a day."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from job_finder.util import configure_logging
from job_finder_alerts.config import load
from job_finder_alerts.run import run
from job_finder_alerts.state import State
from job_finder_alerts.summarize import Summarizer, providers
from job_finder_alerts.telegram import Telegram, TelegramError

EPILOG = """\
environment:
  TELEGRAM_BOT_TOKEN  the bot's token, from @BotFather
  TELEGRAM_CHAT_ID    where to send: your chat with the bot (see --chat-id)
  GEMINI_API_KEY      summaries by Gemini (optional)
  GROQ_API_KEY        summaries by Groq, when Gemini fails (optional)
  LINKEDIN_PROXY      proxies for the searches, comma-separated (optional)

Without either LLM key, each job shows the start of its description."""


def parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="job-alerts",
        description="Send each saved search's new jobs to Telegram, one message per job.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--config", type=Path, default=Path("alerts.toml"), help="the saved searches"
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=Path(".job-alerts/sent.json"),
        help="the jobs already sent",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the messages instead of sending them; remember nothing",
    )
    parser.add_argument(
        "--chat-id",
        action="store_true",
        help="list the chats that messaged the bot lately, to find TELEGRAM_CHAT_ID",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every step")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        level=logging.INFO,
    )
    configure_logging(2 if args.verbose else 1)
    env = os.environ
    token = env.get("TELEGRAM_BOT_TOKEN", "")

    if args.chat_id:
        if not token:
            print("job-alerts: set TELEGRAM_BOT_TOKEN first", file=sys.stderr)
            return 2
        try:
            chats = Telegram(token).chats()
        except TelegramError as e:
            print(f"job-alerts: {e}", file=sys.stderr)
            return 1
        if not chats:
            print("No chats yet: send your bot a message in Telegram, then try again.")
        for chat_id, name in chats:
            print(f"{chat_id}\t{name}")
        return 0

    try:
        config = load(args.config)
    except ValueError as e:
        print(f"job-alerts: {e}", file=sys.stderr)
        return 2

    if args.dry_run:

        def send(html: str, button: tuple[str, str] | None) -> None:
            print(f"\n{html}" + (f"\n[ {button[0]} ] {button[1]}" if button else ""))

    else:
        chat_id = env.get("TELEGRAM_CHAT_ID", "")
        if not token or not chat_id:
            print(
                "job-alerts: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID,"
                " or use --dry-run",
                file=sys.stderr,
            )
            return 2
        telegram = Telegram(token, chat_id)
        try:
            telegram.call("getMe", {})
        except TelegramError as e:
            print(f"job-alerts: the bot token doesn't work: {e}", file=sys.stderr)
            return 1
        send = telegram.send

    summarizer = Summarizer(providers(config.llm, dict(env)))
    if not any(provider.api_key for provider in summarizer.providers):
        logging.warning("no GEMINI_API_KEY or GROQ_API_KEY: sending excerpts")
    proxies = [p.strip() for p in env.get("LINKEDIN_PROXY", "").split(",") if p.strip()]
    state = State(args.state)
    ok = run(config, state, summarizer, send, proxies, remember=not args.dry_run)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
