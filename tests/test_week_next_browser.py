"""The redesigned page's shell in a real browser: search, the one panel, focus, and picking up a new sync."""

from __future__ import annotations

import os
import time

import pytest
from test_week_ui_browser import Served, until

from dfs import week_page


@pytest.fixture
def next_page(browser, tmp_path):
    served = Served(tmp_path)
    pg = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(served.url.replace("/?t=", "/next?t="))
    until(pg, "!!(window.dfsNext && window.dfsNext.week && document.querySelector('.fact'))")
    yield pg, served
    pg.context.close()
    served.close()
    assert errors == []


def name_of(pg, index):
    return pg.evaluate(f"window.dfsNext.week.players[{index}].name")


def test_slash_finds_a_player_and_enter_opens_him_in_the_panel(next_page):
    pg, _ = next_page
    name = name_of(pg, 0)
    pg.keyboard.press("/")
    pg.keyboard.type(name.lower())
    assert pg.locator("#hits .hit").first.inner_text().startswith(name)
    pg.keyboard.press("Enter")
    assert pg.locator("#panel h2").inner_text() == name
    assert pg.evaluate("document.activeElement.id") == "shut"  # focus goes into the panel
    pg.keyboard.press("Escape")
    assert pg.evaluate("document.getElementById('panel').inert") is True
    assert pg.evaluate("document.activeElement.id") == "q"  # and back to where he was


def test_everything_opens_in_the_same_panel_and_the_page_never_scrolls(next_page):
    pg, _ = next_page
    pg.click("#out")
    assert pg.locator("#panel h2").inner_text() == "Who is out"
    pg.click("#health")
    assert pg.locator("#panel h2").inner_text() == "Is the data fresh?"
    assert pg.locator("#panel .sheet").count() == 1 and pg.evaluate("scrollY") == 0
    pg.click("#health")  # the same button closes it
    assert pg.evaluate("document.body.classList.contains('open')") is False


def test_a_name_that_matches_nobody_says_what_to_try(next_page):
    pg, _ = next_page
    pg.fill("#q", "zzzz")
    assert "Try his last name" in pg.locator("#hits").inner_text()


def test_every_view_has_somewhere_to_go_and_is_kept_in_the_address(next_page):
    pg, _ = next_page
    for view in ("Lock", "Close", "More", "Build"):
        pg.click(f'#days button:text-is("{view}")')
        assert pg.evaluate("location.hash") == "#" + view.lower()
        assert pg.locator('#main a[href^="/?t="]').count() >= 1


def test_a_finished_command_updates_the_page_without_closing_the_panel(next_page):
    pg, served = next_page
    pg.click("#out")
    before = pg.evaluate("window.dfsNext.week.stamp")
    built = week_page.page_path(2026, 9, served.tmp_path / "data")
    built.parent.mkdir(parents=True, exist_ok=True)
    built.write_text("rebuilt")
    os.utime(built, (time.time() + 5, time.time() + 5))
    pg.evaluate("window.dispatchEvent(new Event('focus'))")  # back to the tab: it asks at once
    until(pg, f"window.dfsNext.week.stamp !== {before}")
    assert pg.locator("#panel h2").inner_text() == "Who is out"
