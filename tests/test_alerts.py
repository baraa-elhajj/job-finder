"""The daily alerts: config, state, summaries, messages, Telegram and a whole run. No network."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

import job_finder_alerts.run as alerts_run
from job_finder.linkedin import LinkedIn
from job_finder.model import CompensationInterval, JobPost, Location
from job_finder_alerts.__main__ import main
from job_finder_alerts.config import LLM, Config, Search, load
from job_finder_alerts.message import (
    Tally,
    digest_message,
    error_message,
    job_message,
    pay,
    place,
)
from job_finder_alerts.run import run
from job_finder_alerts.state import State
from job_finder_alerts.summarize import (
    Provider,
    Summarizer,
    bullets,
    excerpt,
    providers,
)
from job_finder_alerts.telegram import MAX_LENGTH, Telegram, TelegramError
from tests.conftest import Boards


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(alerts_run.time, "sleep", lambda _: None)


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "alerts.toml"
    path.write_text(text, encoding="utf-8")
    return path


def li_job(n: int, days_ago: int = 0, **fields: Any) -> JobPost:  # noqa: ANN401
    values: dict[str, Any] = {
        "id": f"li-{n}",
        "title": f"Python Developer {n}",
        "company": "Acme",
        "job_url": f"https://www.linkedin.com/jobs/view/{n}",
        "date_posted": date(2026, 12, 9) - timedelta(days=days_ago),
    }
    return JobPost.model_validate({**values, **fields})


# config


def test_load_applies_defaults_under_each_search(tmp_path: Path) -> None:
    config = load(
        write(
            tmp_path,
            """
            [defaults]
            hours_old = 48
            max_jobs = 5
            exclude_title = ["senior"]

            [[search]]
            name = "python_berlin"
            search_term = "python"
            location = "Berlin, Germany"

            [[search]]
            name = "remote"
            search_term = "go"
            max_jobs = 2

            [llm]
            gemini_model = "gemini-x"
            """,
        )
    )
    first, second = config.search
    assert (first.hours_old, first.max_jobs, first.exclude_title) == (48, 5, ["senior"])
    assert (second.max_jobs, second.site.value) == (2, "linkedin")
    assert config.llm.gemini_model == "gemini-x"
    assert config.llm.groq_model == LLM().groq_model


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            '[[search]]\nname = "a"\nlocaton = "Berlin"',
            "search a.locaton: Extra inputs are not permitted",
        ),
        ('[[search]]\nname = "a b"', "search a b.name: String should match pattern"),
        (
            '[[search]]\nname = "a"\ncountry = "LB"',
            "search a.country: 'LB' isn't a country Indeed or Glassdoor has a site for.",
        ),
        ('[[search]]\nname = "a"\n[[search]]\nname = "a"', "two searches are named a"),
        ("[defaults]\nhours_old = 24", "search: Field required"),
        ('[[search]]\nname = "a"\nsite = "monster"', "search a.site: Input should be"),
        ("[[search]\n", "alerts.toml: "),
    ],
)
def test_load_explains_mistakes(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ValueError, match="alerts.toml") as error:
        load(write(tmp_path, text))
    assert message in str(error.value)


def test_load_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="No such file"):
        load(tmp_path / "missing.toml")


def test_the_repo_alerts_toml_is_valid() -> None:
    config = load(Path(__file__).parent.parent / "alerts.toml")
    for search in config.search:
        search.scraper_input()


def test_search_options_for_the_board() -> None:
    search = Search(name="a", search_term="python", max_jobs=3, exclude_title=["x"])
    scraper_input = search.scraper_input(["http://proxy:8080"])
    assert scraper_input.search_term == "python"
    assert scraper_input.hours_old == 36
    assert scraper_input.results_wanted == 50
    assert scraper_input.description_format.value == "plain"
    assert scraper_input.proxies == ["http://proxy:8080"]
    assert not scraper_input.fetch_description


def test_excludes_title_and_company_words() -> None:
    search = Search(name="a", exclude_title=["Senior"], exclude_company=["agency"])
    assert search.excludes("SENIOR Python Developer", "Acme")
    assert search.excludes("Python Developer", "Best Recruiting Agency Ltd")
    assert not search.excludes("Python Developer", None)


# state


def test_state_remembers_and_forgets_after_60_days(tmp_path: Path) -> None:
    path = tmp_path / "state" / "sent.json"
    today = date(2026, 12, 10)
    path.parent.mkdir()
    path.write_text(json.dumps({"old": "2026-10-01", "recent": "2026-12-01"}))
    state = State(path, today)
    assert "recent" in state and "old" not in state
    state.add("li-1")
    assert json.loads(path.read_text()) == {
        "li-1": "2026-12-10",
        "recent": "2026-12-01",
    }


def test_state_starts_empty_and_saves_on_add(tmp_path: Path) -> None:
    path = tmp_path / "new" / "sent.json"
    state = State(path)
    assert len(state) == 0 and not path.exists()
    state.add("li-1")
    assert "li-1" in State(path)


# summaries


@dataclass
class Answer:
    status_code: int = 200
    body: Any = None
    text: str = ""

    def json(self) -> Any:  # noqa: ANN401
        return self.body


@dataclass
class FakeClient:
    """Answers POSTs in order; records each URL and JSON body."""

    answers: list[Answer | Exception]
    calls: list[tuple[str, Any]] = field(default_factory=list)

    def post(self, url: str, **kwargs: Any) -> Answer:  # noqa: ANN401
        self.calls.append((url, kwargs.get("json")))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def chat_answer(content: str) -> Answer:
    return Answer(body={"choices": [{"message": {"content": content}}]})


def summarizer(
    *answers: Answer | Exception, keys: tuple[str, ...] = ("g", "q")
) -> Summarizer:
    environ = dict(zip(("GEMINI_API_KEY", "GROQ_API_KEY"), keys, strict=False))
    return Summarizer(providers(LLM(), environ), FakeClient(list(answers)), pause=0)


def test_gemini_summarizes_first() -> None:
    s = summarizer(chat_answer("- **Backend** role\n\n* Python, AWS\n"))
    summary = s.summarize("Dev", "We need a backend developer.")
    assert (summary.text, summary.source) == ("• Backend role\n• Python, AWS", "gemini")
    url, body = s.client.calls[0]  # type: ignore[attr-defined]
    assert url == (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    )
    assert body["model"] == LLM().gemini_model
    assert "We need a backend developer." in body["messages"][1]["content"]


def test_groq_when_gemini_fails() -> None:
    s = summarizer(Answer(429, text="quota"), chat_answer("- Remote"))
    summary = s.summarize("Dev", "text")
    assert (summary.text, summary.source) == ("• Remote", "groq")
    assert s.client.calls[1][0] == "https://api.groq.com/openai/v1/chat/completions"  # type: ignore[attr-defined]


def test_excerpt_when_every_provider_fails() -> None:
    s = summarizer(ConnectionError("down"), chat_answer("   "))
    summary = s.summarize("Dev", "word " * 200)
    assert summary.source == "excerpt"
    assert summary.text.endswith("…") and len(summary.text) <= 501


def test_providers_without_a_key_are_skipped() -> None:
    s = summarizer(chat_answer("- Groq"), keys=("", "q"))
    assert s.summarize("Dev", "text").source == "groq"
    assert len(s.client.calls) == 1  # type: ignore[attr-defined]


def test_no_description_needs_no_model() -> None:
    s = summarizer()
    assert s.summarize("Dev", None).source == "none"


def test_long_descriptions_are_cut_before_sending() -> None:
    s = summarizer(chat_answer("- ok"))
    s.summarize("Dev", "x" * 20000)
    content = s.client.calls[0][1]["messages"][1]["content"]  # type: ignore[attr-defined]
    assert len(content) < 8100


def test_bullets_and_excerpt() -> None:
    assert bullets("1. One\n2) Two\n• Three") == "• One\n• Two\n• Three"
    assert excerpt("short   text") == "short text"


def test_provider_order() -> None:
    names = [p.name for p in providers(LLM(), {})]
    assert names == ["gemini", "groq"]
    assert all(
        isinstance(p, Provider) and p.api_key is None for p in providers(LLM(), {})
    )


# messages


def test_job_message_escapes_and_shows_pay() -> None:
    job = li_job(
        1,
        title="C++ <Dev> & Co",
        location=Location(city="Berlin", country="Germany"),
        min_amount=60000,
        max_amount=75000,
        currency="EUR",
        interval=CompensationInterval.YEARLY,
    )
    text = job_message(job, "• Uses <templates> & more", "python_berlin")
    assert text == (
        "<b>C++ &lt;Dev&gt; &amp; Co</b>\n"
        "Acme · Berlin, Germany · posted 2026-12-09\n"
        "EUR 60,000–75,000/yr\n"
        "• Uses &lt;templates&gt; &amp; more\n"
        "#python_berlin"
    )


def test_place_drops_repeated_names() -> None:
    berlin = Location(city="Berlin", state="Berlin", country="Germany")
    assert place(li_job(1, location=berlin)) == "Berlin, Germany"
    assert place(li_job(1)) is None


def test_pay_is_left_out_when_unknown() -> None:
    assert pay(li_job(1)) is None
    assert (
        pay(li_job(1, min_amount=50.0, interval=CompensationInterval.HOURLY)) == "50/hr"
    )


def test_job_message_fits_telegram() -> None:
    text = job_message(li_job(1), "&" * 5000, "a")
    assert len(text) <= MAX_LENGTH
    assert text.endswith("…\n#a")
    assert "&amp;&amp;" in text and not text.split("\n")[-2].endswith("&amp")


def test_digest_message_totals_every_search() -> None:
    assert digest_message(
        [Tally("a", found=12, new=3), Tally("b", failed=True), Tally("c", 4, 2, 1)]
    ) == (
        "📋 <b>16 jobs found, 5 new</b>\n"
        "#a: 12 found, 3 new\n"
        "#b: 0 found, 0 new · ⚠️ search failed\n"
        "#c: 4 found, 2 new, 1 not sent"
    )


def test_error_message() -> None:
    assert error_message("a", "LinkedIn", "status <429>") == (
        "⚠️ <b>LinkedIn search failed</b>\nstatus &lt;429&gt;\n#a"
    )


# Telegram


def test_send_posts_html_with_a_button(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient([Answer(body={"ok": True, "result": {}})])
    Telegram("TOKEN", "42", client, pause=0).send("<b>hi</b>", ("Open", "https://x"))
    url, body = client.calls[0]
    assert url == "https://api.telegram.org/botTOKEN/sendMessage"
    assert body == {
        "chat_id": "42",
        "text": "<b>hi</b>",
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
        "reply_markup": {"inline_keyboard": [[{"text": "Open", "url": "https://x"}]]},
    }


def test_telegram_waits_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    import job_finder_alerts.telegram as telegram

    waits: list[float] = []
    monkeypatch.setattr(telegram.time, "sleep", waits.append)
    client = FakeClient(
        [
            Answer(body={"ok": False, "parameters": {"retry_after": 3}}),
            Answer(body={"ok": True, "result": True}),
        ]
    )
    assert Telegram("T", "1", client).call("sendMessage", {}) is True
    assert waits == [3]


def test_telegram_errors_never_show_the_token() -> None:
    client = FakeClient(
        [
            Answer(body={"ok": False, "description": "Bad Request: chat not found"}),
            ConnectionError("https://api.telegram.org/botSECRET/sendMessage failed"),
        ]
    )
    bot = Telegram("SECRET", "1", client, pause=0)
    with pytest.raises(TelegramError, match="chat not found"):
        bot.send("x")
    with pytest.raises(TelegramError) as error:
        bot.send("x")
    assert "SECRET" not in str(error.value)


def test_chats_lists_who_messaged_the_bot() -> None:
    updates = [
        {"message": {"chat": {"id": 42, "first_name": "Sam", "last_name": "Lee"}}},
        {"message": {"chat": {"id": 42, "first_name": "Sam", "last_name": "Lee"}}},
        {"channel_post": {"chat": {"id": -100, "title": "Jobs"}}},
    ]
    client = FakeClient([Answer(body={"ok": True, "result": updates})])
    assert Telegram("T", client=client).chats() == [("42", "Sam Lee"), ("-100", "Jobs")]


# a whole run


@dataclass
class Outbox:
    messages: list[tuple[str, tuple[str, str] | None]] = field(default_factory=list)
    fail_on: str | None = None

    def __call__(self, html: str, button: tuple[str, str] | None) -> None:
        if self.fail_on and self.fail_on in html:
            raise TelegramError("sendMessage: Bad Request")
        self.messages.append((html, button))

    @property
    def jobs(self) -> list[tuple[str, tuple[str, str] | None]]:
        """The job messages: the ones with a button."""
        return [m for m in self.messages if m[1]]

    @property
    def digest(self) -> str:
        """The run's last message."""
        return self.messages[-1][0]


@pytest.fixture
def job_pages(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """LinkedIn's job pages, faked: each job's description is its title."""
    fetched: list[str] = []

    def add_details(self: LinkedIn, jobs: list[JobPost]) -> list[JobPost]:
        fetched.extend(job.id or "" for job in jobs)
        return [job.model_copy(update={"description": job.title}) for job in jobs]

    monkeypatch.setattr(LinkedIn, "add_details", add_details)
    return fetched


def config(**search: Any) -> Config:  # noqa: ANN401
    return Config(search=[Search(name="py", **search)])


def test_run_sends_new_jobs_newest_first(
    tmp_path: Path, boards: Boards, job_pages: list[str]
) -> None:
    plan = boards(
        "linkedin",
        jobs=[
            li_job(1, 3),
            li_job(2, 0),
            li_job(3, 1, title="Senior Dev"),
            li_job(4, 2),
        ],
    )
    state = State(tmp_path / "sent.json")
    state.add("li-4")
    outbox = Outbox()
    assert run(
        config(max_jobs=5, exclude_title=["senior"]), state, summarizer(), outbox
    )

    assert [button for _, button in outbox.jobs] == [
        ("Open on LinkedIn", "https://www.linkedin.com/jobs/view/2"),
        ("Open on LinkedIn", "https://www.linkedin.com/jobs/view/1"),
    ]
    assert job_pages == ["li-2", "li-1"]  # only the jobs sent
    assert "Python Developer 2" in outbox.jobs[0][0]
    assert outbox.digest == "📋 <b>4 jobs found, 2 new</b>\n#py: 4 found, 2 new"
    assert {"li-1", "li-2", "li-4"} == set(state.sent)
    # the search asked for cards only: job pages come after filtering
    assert not plan.inputs[0].fetch_description


def test_run_caps_jobs_and_sends_each_once(
    tmp_path: Path, boards: Boards, job_pages: list[str]
) -> None:
    boards("linkedin", jobs=[li_job(n, n) for n in range(1, 6)])
    state = State(tmp_path / "sent.json")
    first, second = Outbox(), Outbox()
    run(config(max_jobs=2), state, summarizer(), first)
    run(config(max_jobs=2), state, summarizer(), second)
    assert ["view/1", "view/2"] == [m[1][1][-6:] for m in first.jobs]  # type: ignore[index]
    assert ["view/3", "view/4"] == [m[1][1][-6:] for m in second.jobs]  # type: ignore[index]


def test_dry_run_remembers_nothing(
    tmp_path: Path, boards: Boards, job_pages: list[str]
) -> None:
    boards("linkedin", jobs=[li_job(1)])
    state = State(tmp_path / "sent.json")
    outbox = Outbox()
    run(config(), state, summarizer(), outbox, remember=False)
    assert len(outbox.jobs) == 1
    assert outbox.digest == "📋 <b>1 job found, 1 new</b>\n#py: 1 found, 1 new"
    assert len(state) == 0 and not (tmp_path / "sent.json").exists()


def test_failed_search_is_reported_and_its_jobs_still_sent(
    tmp_path: Path, boards: Boards, job_pages: list[str]
) -> None:
    boards("linkedin", jobs=[li_job(1)], error="response status code 429")
    outbox = Outbox()
    assert not run(config(), State(tmp_path / "s.json"), summarizer(), outbox)
    assert outbox.messages[0] == (
        "⚠️ <b>LinkedIn search failed</b>\nresponse status code 429\n#py",
        None,
    )
    assert len(outbox.jobs) == 1
    assert outbox.digest.endswith("#py: 1 found, 1 new · ⚠️ search failed")


def test_unsent_job_is_not_remembered(
    tmp_path: Path, boards: Boards, job_pages: list[str]
) -> None:
    boards("linkedin", jobs=[li_job(1), li_job(2, 1)])
    state = State(tmp_path / "s.json")
    outbox = Outbox(fail_on="Developer 1")
    assert not run(config(), state, summarizer(), outbox)
    assert set(state.sent) == {"li-2"}
    assert outbox.digest.endswith("#py: 2 found, 2 new, 1 not sent")


def test_digest_is_sent_when_nothing_is_new(
    tmp_path: Path, boards: Boards, job_pages: list[str]
) -> None:
    boards("linkedin", jobs=[li_job(1)])
    state = State(tmp_path / "s.json")
    state.add("li-1")
    outbox = Outbox()
    assert run(config(), state, summarizer(), outbox)
    assert outbox.messages == [
        ("📋 <b>1 job found, 0 new</b>\n#py: 1 found, 0 new", None)
    ]


def test_unsent_digest_fails_the_run(
    tmp_path: Path, boards: Boards, job_pages: list[str]
) -> None:
    boards("linkedin", jobs=[li_job(1)])
    outbox = Outbox(fail_on="📋")
    assert not run(config(), State(tmp_path / "s.json"), summarizer(), outbox)
    assert len(outbox.jobs) == 1


def test_a_job_in_two_searches_is_sent_once(
    tmp_path: Path, boards: Boards, job_pages: list[str]
) -> None:
    boards("linkedin", jobs=[li_job(1)])
    outbox = Outbox()
    two = Config(search=[Search(name="a"), Search(name="b")])
    run(two, State(tmp_path / "s.json"), summarizer(), outbox, remember=False)
    assert len(outbox.jobs) == 1
    assert outbox.digest.endswith("#a: 1 found, 1 new\n#b: 1 found, 0 new")


# the command


def test_main_dry_run_prints_messages(
    tmp_path: Path,
    boards: Boards,
    job_pages: list[str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("GEMINI_API_KEY", "GROQ_API_KEY", "TELEGRAM_BOT_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    boards("linkedin", jobs=[li_job(1)])
    path = write(tmp_path, '[[search]]\nname = "py"\nsearch_term = "python"')
    state = tmp_path / "sent.json"
    assert main(["--config", str(path), "--state", str(state), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "<b>Python Developer 1</b>" in out
    assert "[ Open on LinkedIn ] https://www.linkedin.com/jobs/view/1" in out
    assert out.endswith("📋 <b>1 job found, 1 new</b>\n#py: 1 found, 1 new\n")
    assert not state.exists()


def test_main_rejects_a_bad_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(tmp_path, '[[search]]\nname = "py"\nnope = 1')
    assert main(["--config", str(path), "--dry-run"]) == 2
    assert "search py.nope" in capsys.readouterr().err


def test_main_needs_telegram_settings_to_send(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    path = write(tmp_path, '[[search]]\nname = "py"')
    assert main(["--config", str(path)]) == 2
    assert "TELEGRAM_BOT_TOKEN" in capsys.readouterr().err
