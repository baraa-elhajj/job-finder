# job-finder

Job search for LinkedIn, Indeed, Glassdoor, Bayt, SEEK & Hacker News: a local web app, plus daily job alerts on Telegram.

Needs [uv](https://docs.astral.sh/uv/) and, for the web app, Node.js.

## Web app

```bash
cd ui/web && npm install && npm run build && cd ../..
uv sync
uv run job-finder-ui
```

Opens `http://127.0.0.1:8765`. Use `--port` to pick another port and `--no-browser` to skip opening one. See [ui/README.md](ui/README.md) for details.

## Daily job alerts

A GitHub Actions workflow ([`.github/workflows/job-alerts.yml`](.github/workflows/job-alerts.yml)) runs the searches in [`alerts.toml`](alerts.toml) each day and sends every new LinkedIn job to Telegram, with a short summary written by Gemini (or Groq as a fallback). A job is sent only once.

### Setup

1. **Bot:** in Telegram, message @BotFather, send `/newbot` and copy the token. Send your bot any message, then get your chat ID:
   ```bash
   TELEGRAM_BOT_TOKEN=… uv run job-alerts --chat-id
   ```
2. **Secrets:** in the repository's Settings → Secrets and variables → Actions, add `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, and optionally `GEMINI_API_KEY`, `GROQ_API_KEY` and `LINKEDIN_PROXY` (comma-separated). Without the LLM keys, messages show the start of the description.
3. **Searches:** edit `alerts.toml`. Each `[[search]]` has a name, shown as a hashtag; `[defaults]` applies to all. Put the country in `location`: `"LB"` is Lebanon, `"Lebanon"` is Lebanon, PA.
4. **First run:** in the Actions tab, run "Job alerts" with "dry run" ticked to print the messages without sending them.

The schedule is the `cron` line in the workflow (UTC). Sent jobs are remembered for 60 days in the Actions cache.

To run it locally (see `uv run job-alerts --help`):

```bash
uv run job-alerts --dry-run
```

## Development

```bash
uv run pytest
uv run ruff check && uv run ruff format --check
uv run mypy
```
