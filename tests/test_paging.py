"""The paging loop every board shares (Scraper.scrape), on a board made up here."""

from __future__ import annotations

from collections.abc import Iterator

from job_finder.model import JobPost, Page, Scraper, ScraperInput, Site
from tests.conftest import job


class Board(Scraper[str]):
    """Pages of item names. "bad" fails to parse; "skip" is left out."""

    site = Site.INDEED
    label = "Test"

    def __init__(self, pages: list[list[str] | Exception]) -> None:
        super().__init__()
        self.given = pages
        self.asked = 0
        self.kept: list[int] = []

    def pages(self, scraper_input: ScraperInput) -> Iterator[Page[str]]:
        for page in self.given:
            self.asked += 1
            if isinstance(page, Exception):
                raise page
            yield [(name, name) for name in page]
            self.kept.append(self.kept_on_page)

    def parse(self, item: str) -> JobPost | None:
        if item == "bad":
            raise ValueError("no title")
        if item == "skip":
            return None
        return job(title=item, job_url=f"https://x/{item}")

    def add_details(self, jobs: list[JobPost]) -> list[JobPost]:
        return [j.model_copy(update={"description": "details"}) for j in jobs]


def titles(board: Board, **options: object) -> list[str]:
    scraper_input = ScraperInput.model_validate({"results_wanted": 10, **options})
    return [j.title for j in board.scrape(scraper_input)]


def test_pages_until_the_board_runs_out() -> None:
    board = Board([["a", "b"], ["c"]])
    assert titles(board) == ["a", "b", "c"]
    assert board.kept == [2, 1]


def test_stops_at_results_wanted_without_asking_for_more() -> None:
    board = Board([["a", "b"], ["c", "d"], ["e"]])
    assert titles(board, results_wanted=3) == ["a", "b", "c"]
    assert board.asked == 2


def test_repeats_are_dropped_and_a_page_of_repeats_ends_the_search() -> None:
    board = Board([["a", "b", "a"], ["b", "c"], ["a", "c"], ["d"]])
    assert titles(board) == ["a", "b", "c"]
    assert board.asked == 3


def test_unparsable_and_left_out_items() -> None:
    assert titles(Board([["a", "bad", "skip", "b"]])) == ["a", "b"]


def test_offset_skips_jobs_not_items() -> None:
    board = Board([["skip", "a", "bad", "b"], ["c", "d"]])
    assert titles(board, offset=2) == ["c", "d"]


def test_a_board_that_pages_from_the_offset_skips_nothing() -> None:
    board = Board([["c", "d"]])
    board.pages_from_offset = True  # type: ignore[misc]
    assert titles(board, offset=2) == ["c", "d"]


def test_a_failing_page_keeps_earlier_jobs_and_reports() -> None:
    board = Board([["a"], ValueError("response status code 429")])
    assert titles(board) == ["a"]
    assert board.error == "response status code 429"


def test_details_are_added_per_page_only_when_asked() -> None:
    board = Board([["a"]])
    scraper_input = ScraperInput(fetch_description=True)
    assert board.scrape(scraper_input)[0].description == "details"
    assert Board([["a"]]).scrape(ScraperInput())[0].description is None
