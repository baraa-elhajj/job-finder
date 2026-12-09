from __future__ import annotations

import json
from pathlib import Path

import pytest

from job_finder import cli
from job_finder.model import Site
from tests.conftest import Boards, job


@pytest.fixture(autouse=True)
def keep_sigint(monkeypatch: pytest.MonkeyPatch) -> None:
    # main() restores the default Ctrl+C handler; keep pytest's.
    monkeypatch.setattr(cli.signal, "signal", lambda *_: None)


def run(
    capsys: pytest.CaptureFixture[str], *argv: str
) -> tuple[int, list[dict[str, object]], str]:
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, [json.loads(line) for line in out.splitlines()], err


def test_prints_jsonl_with_preview_fields(
    boards: Boards, capsys: pytest.CaptureFixture[str]
) -> None:
    boards("indeed", jobs=[job(company="Acme", description="long text")])
    code, rows, _ = run(capsys, "engineer", "--site", "indeed")
    assert code == 0
    assert rows == [
        {
            "site": "indeed",
            "title": "Engineer",
            "company": "Acme",
            "job_url": "https://example.com/1",
        }
    ]


def test_default_boards(boards: Boards, capsys: pytest.CaptureFixture[str]) -> None:
    plans = {site: boards(site) for site in ("indeed", "linkedin", "glassdoor", "seek")}
    run(capsys, "engineer")
    assert {site for site, plan in plans.items() if plan.inputs} == {
        "indeed",
        "linkedin",
        "glassdoor",
    }
    assert plans["indeed"].inputs[0].results_wanted == 5


def test_fields_and_output_file(
    boards: Boards, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    boards("bayt", jobs=[job(company="Acme")])
    out = tmp_path / "jobs.json"
    code, rows, err = run(
        capsys, "x", "--site", "bayt", "--fields", "title,company", "-o", str(out)
    )
    assert code == 0
    assert rows == [{"title": "Engineer", "company": "Acme"}]
    assert "saved 1 jobs" in err
    assert json.loads(out.read_text())[0]["site"] == "bayt"


def test_exit_1_when_every_board_fails(
    boards: Boards, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    boards("indeed", error="blocked")
    boards("linkedin", error="blocked")
    out = tmp_path / "jobs.csv"
    code, rows, _ = run(capsys, "x", "--site", "indeed,linkedin", "-o", str(out))
    assert (code, rows) == (1, [])
    assert not out.exists()


def test_exit_0_when_one_board_answers(
    boards: Boards, capsys: pytest.CaptureFixture[str]
) -> None:
    boards("indeed", error="blocked")
    code, rows, _ = run(capsys, "x", "--site", "indeed,linkedin")
    assert (code, rows) == (0, [])


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["x", "--site", "nope"], "Invalid site_name"),
        (["x", "--fields", "title,nope"], "unknown nope"),
        (["x", "-o", "jobs.txt"], "use .csv, .json or .jsonl"),
        (["x", "-n", "0"], "Invalid results_wanted"),
    ],
)
def test_usage_errors_exit_2(
    argv: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit:
        cli.main(argv)
    assert exit.value.code == 2
    assert message in capsys.readouterr().err


def test_help_lists_every_board(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([]) == 0
    help = capsys.readouterr().out
    for site in Site:
        assert site.value in help
