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

result = search_jobs(site_name=["linkedin", "hacker_news"], search_term="python", results_wanted=20)
for job in result.jobs:          # JobPost models, by board, newest first
    print(job.site, job.title, job.job_url)
print(result.errors)             # why a board failed, by board
jobs = result.frame()            # the same jobs as a pandas DataFrame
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

## Development

`uv sync` also installs the dev tools.

```bash
uv run pytest                                         # tests (offline: boards are faked)
uv run ruff check job_finder ui/job_finder_ui tests   # lint
uv run mypy                                           # type-check job_finder and the UI server
uv build                                              # wheel and sdist into dist/, built with hatchling
```

To add or remove a board, change `Site` in `job_finder/model.py` and `BOARDS` in `job_finder/boards.py`; the CLI help, the web app and the tests follow from them.
