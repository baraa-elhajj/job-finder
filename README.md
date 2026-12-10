# job-finder

Job scraper for LinkedIn, Indeed, Glassdoor, Bayt, SEEK & Hacker News.

It's managed with [uv](https://docs.astral.sh/uv/), which also fetches a suitable Python (3.11+) if needed. From the repository root:

```bash
uv sync
uv run job-finder "software engineer" --site indeed,linkedin --location Chicago -n 20
```

- `uv run job-finder`: command-line search (`uv run job-finder --help`)
- `uv run job-finder-ui`: local web UI (see [Web app](#web-app))

As a library:

```python
from job_finder import search_jobs

result = search_jobs(
    site_name=["linkedin", "hacker_news"], search_term="python", results_wanted=20
)
for job in result.jobs:  # JobPost models, by board, newest first
    print(job.site, job.title, job.job_url)
print(result.errors)  # why a board failed, by board
jobs = result.frame()  # the same jobs as a pandas DataFrame
```

`scrape_jobs` takes the same arguments and returns the DataFrame directly, with the errors and warnings in its `attrs`.

`uv run python` gives a Python with job-finder installed. To use it in another uv project, run `uv add /path/to/job-finder` there.

## Web app

A local search page in your browser. It also needs Node.js, to build the page. From the repository root:

```bash
cd ui/web && npm install && npm run build && cd ../..   # build the page into ui/job_finder_ui/static
uv sync                                                 # install job-finder and job-finder-ui into .venv
uv run job-finder-ui
```

`ui` is a member of the repository's uv workspace, so `uv sync` installs it along with job-finder, and `uv run` finds `job-finder-ui` from anywhere in the repository without activating `.venv`.

It serves on `http://127.0.0.1:8765` (this machine only) and opens your browser. `--port 9000` picks another port; `--no-browser` skips opening one. Stop it with Ctrl+C.

To work on the page, run the API and Vite's dev server side by side (Vite proxies `/api` to the API and reloads as you edit):

```bash
uv run job-finder-ui --no-browser   # API on 8765
cd ui/web && npm run dev            # page on http://localhost:5173
```

See [ui/README.md](ui/README.md) for what the app does and its API.

## Daily job alerts

Each day, a GitHub Actions workflow ([`.github/workflows/job-alerts.yml`](.github/workflows/job-alerts.yml)) runs the searches in [`alerts.toml`](alerts.toml). It sends each new job to Telegram as its own message: the title, the company, the place, the date, the pay when known, a short summary of the description, and an "Open on LinkedIn" button. A job is sent only once.

The summary is written by Gemini, by Groq if Gemini fails, or is the start of the description if both fail. The code is the `alerts` workspace member (`job-finder-alerts`, command `job-alerts`). For now it searches LinkedIn only.

### Setup (once)

1. **Bot:** in Telegram, message @BotFather, send `/newbot` and copy the token. Send your new bot any message, then get your chat ID:
   ```bash
   TELEGRAM_BOT_TOKEN=… uv run job-alerts --chat-id
   ```
2. **LLM keys (optional):** a Gemini API key from Google AI Studio and a Groq API key from the Groq console. Without them, messages show the start of the description. Google may use free-tier Gemini prompts to improve its models; job descriptions are public.
3. **Secrets:** in the repository's Settings → Secrets and variables → Actions, add `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `GEMINI_API_KEY` and `GROQ_API_KEY`. Add `LINKEDIN_PROXY` (proxies, comma-separated) only if LinkedIn blocks GitHub's servers.
4. **Searches:** edit `alerts.toml`. Each `[[search]]` has its own name, shown as a hashtag, and takes job-finder's search options. `[defaults]` applies to all of them. Put the country in `location`: `location = "LB"` is Lebanon, but `"Lebanon"` is Lebanon, PA.
5. **First run:** in the Actions tab, run "Job alerts" by hand with "dry run" ticked. That prints the messages in the log and sends nothing. Then run it without that box.

### How it works

- **Schedule:** the `cron` line in the workflow, in UTC. GitHub may start it some minutes late, so searches look back 36 hours (`hours_old`). Jobs already sent are skipped.
- **Jobs sent:** for each search, LinkedIn is searched without opening any job pages. Jobs already sent, and titles or companies containing an `exclude_title` or `exclude_company` word, are dropped. Only the newest `max_jobs` have their pages read, summarized and sent.
- **Memory:** the jobs already sent are kept in `.job-alerts/sent.json`, carried from run to run in the Actions cache, and forgotten after 60 days. If the cache is lost (GitHub evicts it after 7 days unused), the next run may repeat a day's jobs.
- **Pacing:** requests are spaced out: 3–7 s between search pages, 2–5 s between job pages and 4 s between LLM calls. A 429 from LinkedIn is retried after 30, 60 and 120 s.
- **When a search fails:** you get a ⚠️ message in Telegram and the run is marked failed. GitHub emails you about failed scheduled runs.

On your machine, with the same environment variables (see `uv run job-alerts --help`):

```bash
uv run job-alerts --dry-run   # print the messages; send and remember nothing
uv run job-alerts             # send, and remember what was sent in .job-alerts/sent.json
```

## Development

`uv sync` also installs the dev tools.

```bash
uv run pytest                                         # tests (offline: boards are faked)
uv run ruff check                                     # lint
uv run ruff format --check                            # formatting, also of the code in this README
uv run mypy                                           # type-check job_finder, the UI server and the alerts
uv build                                              # wheel and sdist into dist/, built with hatchling
```

To add or remove a board, change `Site` in `job_finder/model.py` and `BOARDS` in `job_finder/boards.py`; the CLI help, the web app and the tests follow from them.
