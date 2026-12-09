from __future__ import annotations

from job_finder.boards import BOARDS, DEFAULT_SITES
from job_finder.model import Site


def test_every_site_has_one_board() -> None:
    assert set(BOARDS) == set(Site)
    for site, board in BOARDS.items():
        assert board.site is site
        assert board.label


def test_default_sites_are_boards() -> None:
    assert {Site(site) for site in DEFAULT_SITES} <= set(BOARDS)
