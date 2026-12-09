from __future__ import annotations

import csv
import io
import json

import pytest
from starlette.testclient import TestClient

from job_finder.model import Site
from job_finder_ui.server import app
from tests.conftest import Boards, job


@pytest.fixture
def client() -> TestClient:
    return TestClient(app(), base_url="http://127.0.0.1")


def events(client: TestClient, body: dict[str, object]) -> list[dict[str, object]]:
    response = client.post("/api/search", json=body)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/x-ndjson"
    return [json.loads(line) for line in response.text.splitlines()]


def test_options(client: TestClient) -> None:
    options = client.get("/api/options").json()
    assert {b["id"] for b in options["boards"]} == {site.value for site in Site}
    assert options["default_boards"] == ["linkedin", "hacker_news"]
    assert "usa" in options["countries"]
    assert options["description_formats"] == ["markdown", "html", "plain"]


def test_search_streams_each_board(client: TestClient, boards: Boards) -> None:
    boards("indeed", jobs=[job(title="A", job_url="https://a")])
    boards("linkedin", error="blocked", warnings=["easy_apply ignored"])
    got = events(client, {"boards": ["indeed", "linkedin"], "search_term": "x"})
    assert got[0]["type"] == "start"
    assert got[0]["boards"] == ["indeed", "linkedin"]
    by_board = {e["board"]: e for e in got[1:-1]}
    assert by_board["indeed"]["jobs"] == [
        {"site": "indeed", "title": "A", "job_url": "https://a"}
    ]
    assert by_board["linkedin"]["error"] == "blocked"
    assert by_board["linkedin"]["warnings"] == ["easy_apply ignored"]
    assert got[-1] == {"type": "done", "search_id": got[0]["search_id"]}


def test_only_known_options_are_passed(client: TestClient, boards: Boards) -> None:
    plan = boards("seek")
    events(
        client,
        {"boards": ["seek"], "search_term": "nurse", "location": "", "verbose": 2},
    )
    (given,) = plan.inputs
    assert given.search_term == "nurse"
    assert given.location is None
    assert given.verbose == 1


def test_invalid_options_end_the_search(client: TestClient, boards: Boards) -> None:
    plan = boards("indeed")
    got = events(client, {"boards": ["indeed"], "results_wanted": 0})
    assert got[-1]["type"] == "invalid"
    assert "results_wanted" in str(got[-1]["message"])
    assert not plan.inputs


@pytest.mark.parametrize("error", [RuntimeError("boom"), ValueError("boom")])
def test_a_crashing_board_only_fails_itself(
    client: TestClient, boards: Boards, error: Exception
) -> None:
    boards("indeed", raises=error)
    boards("linkedin", jobs=[job()])
    got = events(client, {"boards": ["indeed", "linkedin"]})
    by_board = {e["board"]: e for e in got if e["type"] == "board"}
    assert "boom" in str(by_board["indeed"]["error"])
    assert len(by_board["linkedin"]["jobs"]) == 1  # type: ignore[arg-type]
    assert got[-1]["type"] == "done"


@pytest.mark.parametrize(
    ("body", "status", "error"),
    [
        ({"boards": []}, 400, "pick at least one board"),
        ({"boards": ["zip_recruiter"]}, 400, "unknown board zip_recruiter"),
        ([1, 2], 400, "send a JSON object"),
    ],
)
def test_bad_search_requests(
    client: TestClient, body: object, status: int, error: str
) -> None:
    response = client.post("/api/search", json=body)
    assert (response.status_code, response.json()) == (status, {"error": error})


def test_search_needs_json(client: TestClient) -> None:
    response = client.post("/api/search", content="boards=indeed")
    assert response.status_code == 415


def test_other_host_names_are_refused(client: TestClient) -> None:
    response = client.get("/api/options", headers={"host": "evil.example"})
    assert response.status_code == 400


def search_id(client: TestClient, boards: Boards) -> str:
    boards(
        "indeed",
        jobs=[
            job(title="A", job_url="https://a"),
            job(title="B", job_url="https://b"),
            job(title="C", job_url="https://c"),
        ],
    )
    return str(events(client, {"boards": ["indeed"]})[-1]["search_id"])


def test_export_csv_with_chosen_jobs_in_order(
    client: TestClient, boards: Boards
) -> None:
    found = search_id(client, boards)
    response = client.post(
        f"/api/searches/{found}/export",
        json={"format": "csv", "urls": ["https://c", "https://a"]},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert 'filename="jobs.csv"' in response.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert [row["title"] for row in rows] == ["C", "A"]


@pytest.mark.parametrize("kind", ["json", "jsonl"])
def test_export_json_kinds(client: TestClient, boards: Boards, kind: str) -> None:
    found = search_id(client, boards)
    response = client.post(f"/api/searches/{found}/export", json={"format": kind})
    assert response.status_code == 200
    text = response.text
    titles = (
        [r["title"] for r in json.loads(text)]
        if kind == "json"
        else [json.loads(line)["title"] for line in text.splitlines()]
    )
    assert titles == ["A", "B", "C"]


def test_export_errors(client: TestClient, boards: Boards) -> None:
    gone = client.post("/api/searches/nope/export", json={"format": "csv"})
    assert gone.status_code == 404
    found = search_id(client, boards)
    bad = client.post(f"/api/searches/{found}/export", json={"format": "xlsx"})
    assert bad.status_code == 400
    empty = str(events(client, {"boards": ["bayt"]})[-1]["search_id"])
    nothing = client.post(f"/api/searches/{empty}/export", json={"format": "csv"})
    assert (nothing.status_code, nothing.json()) == (
        400,
        {"error": "no jobs to export"},
    )
