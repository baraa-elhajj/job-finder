"""Local web server for the job-finder UI.

Serves the built React app and a small JSON API around ``scrape_jobs``. A search
streams one JSON line per event, so the page can show each board as it answers.
"""

from __future__ import annotations

import secrets
import threading
from collections import OrderedDict
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from importlib.metadata import version
from pathlib import Path

import pandas as pd
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from job_finder.boards import BOARDS
from job_finder.model import Country, DescriptionFormat, JobType
from job_finder.records import FIELDS, dump, dumps, records
from job_finder.search import SearchResult, run, validate
from job_finder.util import configure_logging

STATIC = Path(__file__).parent / "static"
BOARD_IDS = {site.value for site in BOARDS}
# Boards selected when the page opens; the others start unselected.
DEFAULT_BOARDS = ["linkedin", "hacker_news"]
# Options the page may pass through to scrape_jobs, besides site_name.
OPTIONS = {
    "search_term",
    "location",
    "distance",
    "is_remote",
    "job_type",
    "easy_apply",
    "results_wanted",
    "country",
    "proxies",
    "ca_cert",
    "description_format",
    "linkedin_company_ids",
    "offset",
    "hours_old",
    "enforce_annual_salary",
    "user_agent",
    "fetch_description",
}
EXPORTS = {
    "csv": "text/csv",
    "json": "application/json",
    "jsonl": "application/jsonl",
}
KEPT_SEARCHES = 20
searches: OrderedDict[str, dict[str, pd.DataFrame]] = OrderedDict()
searches_lock = threading.Lock()  # searches run on worker threads


async def json_body(request: Request) -> dict[str, object]:
    # A JSON content type can't be sent cross-site without a CORS preflight,
    # which this server never grants, so other sites can't start searches.
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "send JSON")
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "send a JSON object")
    return body


async def options(_: Request) -> JSONResponse:
    return JSONResponse(
        {
            "version": version("job-finder"),
            "boards": [
                {"id": site.value, "name": board.label, "region": board.region}
                for site, board in BOARDS.items()
            ],
            "default_boards": DEFAULT_BOARDS,
            "job_types": [t.value for t in JobType],
            "countries": sorted(c.value for c in Country),
            "description_formats": [f.value for f in DescriptionFormat],
        }
    )


def search_args(body: dict[str, object]) -> tuple[list[str], dict[str, object]]:
    boards = body.get("boards")
    if not isinstance(boards, list) or not boards:
        raise HTTPException(400, "pick at least one board")
    if unknown := [b for b in boards if b not in BOARD_IDS]:
        raise HTTPException(400, f"unknown board {', '.join(map(str, unknown))}")
    args = {
        name: value
        for name, value in body.items()
        if name in OPTIONS and value not in (None, "", [])
    }
    return list(dict.fromkeys(map(str, boards))), args


def line(event: dict[str, object]) -> str:
    return dumps(event) + "\n"


def events(boards: list[str], args: dict[str, object]) -> Iterator[str]:
    # Check the options once, so a board's own failure is never taken for them.
    try:
        scraper_input = validate({**args, "site_name": boards, "verbose": 1})
    except ValueError as error:
        yield line({"type": "invalid", "message": str(error)})
        return
    search_id = secrets.token_urlsafe(8)
    frames: dict[str, pd.DataFrame] = {}
    yield line({"type": "start", "search_id": search_id, "boards": boards})
    with ThreadPoolExecutor(len(boards)) as pool:
        futures: dict[Future[SearchResult], str] = {
            pool.submit(
                run, scraper_input.model_copy(update={"site_name": [site]})
            ): site.value
            for site in scraper_input.site_name
        }
        for future in as_completed(futures):
            board = futures[future]
            # run() reports a board's failure in the result, so this doesn't raise.
            result = future.result()
            jobs = frames[board] = result.frame()
            yield line(
                {
                    "type": "board",
                    "board": board,
                    "jobs": records(jobs, FIELDS),
                    "error": result.errors.get(board),
                    "warnings": result.warnings.get(board, []),
                }
            )
    with searches_lock:
        searches[search_id] = frames
        while len(searches) > KEPT_SEARCHES:
            searches.popitem(last=False)
    yield line({"type": "done", "search_id": search_id})


async def search(request: Request) -> StreamingResponse:
    boards, args = search_args(await json_body(request))
    return StreamingResponse(
        events(boards, args),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store"},
    )


async def export(request: Request) -> Response:
    with searches_lock:
        frames = searches.get(request.path_params["search_id"])
    if frames is None:
        raise HTTPException(404, "this search has expired; search again to export")
    body = await json_body(request)
    kind = body.get("format")
    if kind not in EXPORTS:
        raise HTTPException(400, f"format must be one of {', '.join(EXPORTS)}")
    jobs = pd.concat(frames.values(), ignore_index=True) if frames else pd.DataFrame()
    if jobs.empty:
        raise HTTPException(400, "no jobs to export")
    # Not every board gives jobs an id, so the page picks jobs by URL, in the
    # order it shows them.
    urls = body.get("urls")
    if isinstance(urls, list):
        order = {url: n for n, url in enumerate(urls)}
        jobs = jobs[jobs["job_url"].isin(order)]
        jobs = jobs.iloc[jobs["job_url"].map(order).argsort()].reset_index(drop=True)
    return Response(
        dump(jobs, str(kind)),
        media_type=EXPORTS[str(kind)],
        headers={"Content-Disposition": f'attachment; filename="jobs.{kind}"'},
    )


async def http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


def app(hosts: list[str] | None = None) -> Starlette:
    configure_logging(1)  # boards' warnings and errors show in the terminal
    routes: list[Route | Mount] = [
        Route("/api/options", options),
        Route("/api/search", search, methods=["POST"]),
        Route("/api/searches/{search_id}/export", export, methods=["POST"]),
    ]
    if STATIC.is_dir():
        routes.append(Mount("/", StaticFiles(directory=STATIC, html=True)))
    return Starlette(
        routes=routes,
        exception_handlers={HTTPException: http_error},
        # Refuse other host names, so a web page can't reach this server
        # through DNS rebinding.
        middleware=[
            Middleware(
                TrustedHostMiddleware,
                allowed_hosts=hosts or ["127.0.0.1", "localhost", "[::1]"],
            )
        ],
    )
