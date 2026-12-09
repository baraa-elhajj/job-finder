# job-finder UI

A local web page for [job-finder](../README.md): search LinkedIn, Indeed, Glassdoor, the regional boards and Hacker News' "Who is hiring?" threads from your browser, watch each board answer, sort and filter the jobs, read them in full and export them.

Everything runs on your machine. The server listens on `127.0.0.1` only.

## Run it

From the repository root, with [uv](https://docs.astral.sh/uv/) and Node.js:

```
cd ui/web && npm install && npm run build && cd ../..
uv sync
uv run job-finder-ui
```

This package is a member of the repository's uv workspace, so `uv sync` installs it with job-finder. `job-finder-ui` opens `http://127.0.0.1:8765`. Use `--port` to pick another port and `--no-browser` to skip opening a browser.

## Develop

Run the API and Vite's dev server side by side; Vite proxies `/api` to the API.

```
uv run job-finder-ui --no-browser   # API on 8765
cd ui/web && npm run dev            # page on 5173, reloads as you edit
```

## What it does

- **Search** with every option `job-finder` takes. The common ones sit under the search line; distance, country, offset, easy apply, LinkedIn company ids, fetching descriptions, description format, yearly pay, proxies, CA certificate and user agent are under *More options*.
- **Board by board**: each board runs on its own and its jobs appear as soon as it answers. The bar above the results shows what each board found, which boards were blocked and which ignored an option.
- **Sort and filter** the jobs by title, company, place, pay, date or board; filter by words, board, remote only and pay given.
- **Read a job** in the side panel: its description, pay and where it came from, company details and links.
- **Export** the jobs you see as `.csv`, `.json` or `.jsonl`, written by the same code as `job-finder -o`.
- **Recent searches** are kept in your browser so you can run one again.

## API

| Method | Path | |
|---|---|---|
| GET | `/api/options` | boards, job types, countries, description formats |
| POST | `/api/search` | JSON body with `boards` and `scrape_jobs` options; streams JSON Lines: `start`, one `board` event per board, then `done` (or `invalid`) |
| POST | `/api/searches/{id}/export` | `{"format": "csv" \| "json" \| "jsonl", "urls": [...]}`; returns the file, with only those jobs if `urls` is given |

The server keeps the last 20 searches in memory for export.
