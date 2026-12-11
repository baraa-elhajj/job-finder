# Daily LinkedIn job alerts on Telegram: tasks

## Goal

Every day, a GitHub Actions workflow searches LinkedIn with the saved filters and sends each new matching job to
Telegram as its own message. Each message has the job's details, a short LLM summary of the description, and an
"Open on LinkedIn" button.

**Decisions so far:**
- **Runs on:** a daily GitHub Actions cron workflow. Nothing to deploy and no always-on bot.
- **Telegram:** receive-only. Sending is one HTTPS call per message, using a bot token from @BotFather and your chat ID.
- **Filters:** a TOML file in the repo, `alerts.toml`. No bot commands.
- **Summaries:** Gemini Flash-Lite first, Groq if Gemini fails, and a trimmed excerpt of the description if both fail.
- **Pacing:** delays between LinkedIn requests and retries on 429 errors. Today, search pages already wait 3–7 s, but
  each job page is fetched with no wait, and that's what got rate-limited before.
- **Boards:** LinkedIn only for now. Each search has a `site`, so other boards can be added later.

---

## Phase 1: LinkedIn scraper (`job_finder/linkedin/`)

- [x] **1.1 Fetch job pages after filtering.** Move the job-page fetch (`_fetch_details`) out of `parse` and into
  `add_details(jobs)`, the hook Glassdoor and SEEK already use. Library behaviour is unchanged: `Scraper.scrape`
  still calls it per page when `fetch_description` is set. It also lets the alerts code fetch descriptions only for
  jobs that are new and pass the filters.
- [x] **1.2 Wait before each job page:** a random 2–5 s delay (`detail_delay` in `constant.py`). The first job page
  has no wait.
- [x] **1.3 Retry 429s.** Add a `_get()` helper for both search pages and job pages. On a 429 it waits for
  `Retry-After`, or 30/60/120 s if there is none, then retries up to 3 times before failing as it does today. This is
  LinkedIn only; other boards are unchanged.
- [x] **1.4 Support `is_remote` and `job_type`** (LinkedIn currently ignores both with a warning):
  - `is_remote` → `f_WT=2`;
  - `job_type` → `f_JT` (F full-time, P part-time, C contract, T temporary, I internship).
  
  Check live that LinkedIn's guest pages honour them; if they don't, keep the warning.

  **Result:** LinkedIn's guest search ignores both. With `f_WT=2` or `f_JT=I`, it returned the same 10 jobs as with
  no filter. So both keep their "isn't supported" warning, and a test checks they aren't sent. Use `exclude_title`
  in `alerts.toml` instead (e.g. `["senior", "intern"]`).
- [x] **1.5 Tests:**
  - a 429 retry with a fake session, honouring `Retry-After`;
  - the delay between job pages;
  - the new `f_WT`/`f_JT` parameters;
  - `fetch_description=True` still returns descriptions.

  14 tests in `tests/test_linkedin.py`; 90 tests pass in total.

  **Live check:** a search for 4 jobs with descriptions got all 4 descriptions, no errors. It took 225 s because
  LinkedIn answered 429 to five job pages; each succeeded after a 30–60 s wait. LinkedIn sends no `Retry-After`, so
  the fallback waits do the work. At this rate, 20 jobs a day could take about 15–20 minutes. Phase 4 should allow
  for that (`timeout-minutes`), or `max_jobs` should be lower.

## Phase 2: the alerts package (`alerts/`, package `job_finder_alerts`, command `job-alerts`)

- [x] **2.1 Package setup,** wired up like `ui/`:
  - an `alerts/pyproject.toml`;
  - in the root `pyproject.toml`: a workspace member and source, an `alerts` dependency group, mypy `files`, and ruff
    `known-first-party`.
  
  No new dependencies: HTTP uses `job_finder.util.Session(impersonate=None)`, TOML uses the standard `tomllib`, and
  checking uses pydantic.
- [x] **2.2 `config.py`:**
  - pydantic models for `alerts.toml`: `[defaults]` plus a list of `[[search]]` entries;
  - `extra="forbid"`, so a typo gives a clear error;
  - search fields keep `ScraperInput`'s names and are checked through `job_finder.search.validate()`;
  - alerts-only fields: `name`, `site` (default `linkedin`), `max_jobs`, `exclude_title`, `exclude_company`.
- [x] **2.3 `state.py`:** the jobs already sent:
  - stored as `{job_id: first_sent_date}` in a JSON file;
  - entries older than 60 days are dropped;
  - saved after every sent message, so a crash halfway doesn't send the same jobs again.
- [x] **2.4 `summarize.py`:**
  - One OpenAI-compatible `chat/completions` call, set up per provider:
    - Gemini: `https://generativelanguage.googleapis.com/v1beta/openai/`, default model `gemini-3.5-flash-lite`;
    - Groq: `https://api.groq.com/openai/v1/`, default model `openai/gpt-oss-20b`.
    
    **Changed from the plan:** `gemini-2.5-flash-lite` is reportedly being retired and Llama 3.1 8B is reportedly
    gone from Groq's free tier, so the defaults changed. These names come from third-party reports, not Google's or
    Groq's own pages. Confirm them with real keys in 5.3. Either model can be changed in `alerts.toml` under `[llm]`.
  - Tries providers in order and skips any without an API key. If all fail, it uses the first ~500 characters of the
    plain-text description.
  - The prompt asks for 4–6 short plain-text bullets:
    - role and seniority;
    - must-have skills;
    - remote, hybrid or on-site;
    - salary, if stated;
    - visa or language requirements.
    
    The description is capped at about 8,000 characters going in.
  - Waits about 4 s between calls, to stay under Gemini's free per-minute limit.
- [x] **2.5 `telegram.py`:**
  - `sendMessage` with `parse_mode=HTML`, link previews off, and an inline "Open on LinkedIn" URL button;
  - every field is HTML-escaped, and each message is kept under Telegram's 4,096-character limit;
  - about 1 message per second, honouring Telegram's `retry_after` on 429;
  - also used to report a failed search.
- [x] **2.6 `__main__.py`:** `job-alerts [--config alerts.toml] [--state PATH] [--dry-run] [--chat-id]`
  - For each search, in order:
    1. Search LinkedIn without descriptions, getting cards only.
    2. Drop jobs already sent.
    3. Drop jobs whose title or company matches an exclude word (case-insensitive).
    4. Keep the newest `max_jobs`.
    5. Fetch details for those with `add_details()`.
    6. Summarize each job, send it, and record it in the state.
  - `--dry-run` prints the messages instead of sending them.
  - `--chat-id` prints the chat IDs from the bot's `getUpdates`, for the one-time setup.
  - If a search fails (blocked, for example), you get a Telegram message and the command exits 1, so GitHub marks the
    run as failed.
  - If nothing is new, nothing is sent.

  **Built as:** the command line is in `__main__.py`, the run is in `run.py`, and the message text is in
  `message.py`. A job page is fetched only for jobs that will be sent.

  **Live dry run** (one Berlin search, `max_jobs = 2`, no LLM keys, so excerpts):
  - it scanned 20 jobs, dropped "senior" and "lead" titles, fetched 2 job pages and printed 2 messages;
  - it saved no state;
  - it took 3 min 48 s because LinkedIn answered 429 five times, and every retry worked.
  
  It also showed "Berlin, Berlin, Germany" as a location, so repeated place names are now dropped. The real LLM
  calls and a real Telegram send are still untested (no keys yet): 5.3 and 5.4.
- [x] **2.7 Tests:**
  - config errors;
  - exclude filters and the `max_jobs` cap;
  - state pruning and saving after each send;
  - the summary fallback (Gemini fails → Groq → excerpt) with a fake HTTP layer;
  - HTML escaping and the message length limit;
  - a whole run with the existing fake-board fixture (`tests/conftest.py`) and a fake Telegram.

  39 tests in `tests/test_alerts.py`, 129 tests in total; ruff and mypy pass.

**Message layout:**
```
Backend Engineer (Python)                          ← bold
Acme GmbH · Berlin, Germany · posted 2026-12-08
€60k–75k/yr                                         ← only when known
• Mid-level backend role on the payments team
• Must have: Python, PostgreSQL, AWS
• Hybrid, 2 days in office
• German not required; visa sponsorship offered
#python_berlin                                      ← the search's name
[ Open on LinkedIn ]                                ← button to the job page
```

## Phase 3: filters file (`alerts.toml`, repo root)

- [x] **3.1 Write an example file** for you to edit:

```toml
[defaults]                # applies to every search; a search can override any of them
country = "usa"
hours_old = 36            # more than 24 h, because GitHub's cron can start late; the state stops repeats
results_wanted = 50       # cards scanned per search (10 per page, 3–7 s apart)
max_jobs = 20             # most jobs sent per search per day (limits job-page fetches and LLM calls)

[[search]]
name = "python_berlin"
search_term = "python developer"
location = "Berlin, Germany"
distance = 25
is_remote = false
job_type = "fulltime"
exclude_title = ["senior", "lead", "intern"]
exclude_company = ["Some Agency"]
```

  Done: `alerts.toml`, with comments on every option. Changes from the sketch above:
  - `country = "germany"`, as the example search is in Berlin. With `usa`, LinkedIn would guess a US salary from the
    description.
  - No `is_remote` or `job_type`: LinkedIn ignores them (checked in 1.4), and they'd log a warning every day.
  - A second search and the `[llm]` models are shown commented out.
  - A new test loads the repo's `alerts.toml`, so a broken edit fails `pytest` (130 tests).

## Phase 4: GitHub Actions workflow (`.github/workflows/job-alerts.yml`)

- [x] **4.1 Triggers:** `schedule: cron "0 6 * * *"`, in UTC (you pick the time), and a manual
  `workflow_dispatch` with a `dry_run` input.
- [x] **4.2 Run settings:** `concurrency: job-alerts`, `timeout-minutes: 30`, `permissions: contents: read`.
- [x] **4.3 Steps:**
  1. Check out the repo.
  2. Set up uv with `astral-sh/setup-uv`, using the action's current major version.
  3. Restore the state with `actions/cache/restore`, key prefix `job-alerts-state-`.
  4. Run `job-alerts`, installing only what the alerts package needs.
  5. Save the state with `actions/cache/save`, key `job-alerts-state-${{ github.run_id }}`, and `if: always()`, so
     it's kept even when a search failed.
- [x] **4.4 Secrets:** `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `GEMINI_API_KEY`, `GROQ_API_KEY`, and an optional
  `LINKEDIN_PROXY` passed as `proxies`.
- [x] **4.5 Lint the workflow** with `actionlint`, if it's available.

  Done in `.github/workflows/job-alerts.yml`. Details:
  - Action versions are the current majors: `actions/checkout@v7` and `actions/cache@v6`. `astral-sh/setup-uv` is pinned
    to `v10.4.2`: it has no major-version tags after v7, and `@v10` failed the first run on GitHub.
    Python 3.12 is pinned.
  - The run is `uv run --locked --no-default-groups --package job-finder-alerts job-alerts`. That installs only the
    library and the alerts package, as locked in `uv.lock` (checked: no UI or dev tools).
  - The cache key also has `github.run_attempt`, so re-running a failed run can still save its state.
  - A dry run doesn't save the state, since it remembers nothing.
  - On a schedule `dry_run` is empty, which counts as a real run.

If the cache is ever lost (GitHub evicts it after 7 days unused; daily runs keep it alive), the worst case is one
day of repeats within the `hours_old` window.

## Phase 5: docs and checks

- [x] **5.1 README:** add a "Daily job alerts" section with the setup steps below. Add the local state file to
  `.gitignore`.

  Done: the section covers setup, how it works and local use, and `/.job-alerts/` is ignored. The Development
  commands now lint and type-check everything, and the Python example is formatted, as ruff 0.16 also checks it.
- [x] **5.2 Checks:** `uv run ruff check`, `ruff format --check`, `mypy` and `pytest`, all passing.

  Done: all pass, with 130 tests.
- [x] **5.3 Live check on this machine:** `uv run job-alerts --dry-run` with one small search (`max_jobs = 3`):
  real summaries and links, and no 429s.

  Changed: the LLM keys are only in GitHub's secrets, so this was checked on GitHub instead. The first run failed at
  setup (`setup-uv@v10` doesn't exist; fixed).

  Done, in GitHub run 48665208219 on 2026-12-10, which ran as a real run (`DRY_RUN: false`), not a dry run. Results:
  - 13 jobs found, and all 13 summaries came from Gemini, with no fallback.
  - LinkedIn didn't block GitHub's servers, but it answered 429 11 times. Every retry worked, and the run took
    12½ minutes, about 9½ of them waiting.
  - At about 1 job page a minute through the 429s, 20 jobs or a second search could reach the 30-minute
    `timeout-minutes`. If a run times out, the state is still saved, so nothing is sent twice.
- [x] **5.4 One real send** to your Telegram, once you've given a bot token and chat ID.

  Done in the same run: 13 messages were sent to Telegram with no errors, and the state was saved to the Actions
  cache (`job-alerts-state-48665208219-1`). The next run won't send those jobs again.

## What you do (one-time setup)

1. ~~Put this project on GitHub as a private repo.~~ Done: `baraa-elhajj/job-finder` is private. The workflow lives
   in this repo next to the scrapers. Private repos get 2,000 free Actions minutes a month, and a run should take
   about 5–10 minutes.
2. In Telegram, message @BotFather, send `/newbot`, and copy the token. Send your new bot any message, then run
   `TELEGRAM_BOT_TOKEN=… uv run job-alerts --chat-id` to get your chat ID.
3. Get a Gemini API key from Google AI Studio and a Groq API key from the Groq console. Google may use free-tier
   Gemini prompts to improve its models; job descriptions are public, so that's fine here.
4. Add the secrets in the repo settings and edit `alerts.toml`.
5. Run the workflow once by hand with `dry_run`, then for real.

## Main risk

LinkedIn may block GitHub's datacenter IPs. The first manual run will show whether it does. If it does, add a
`LINKEDIN_PROXY` secret (a residential proxy); nothing else changes.
