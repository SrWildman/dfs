"""The new page's Close and More in Chromium and Firefox, on a small made-up season and a fake sheet."""

from __future__ import annotations

import time
from datetime import timedelta

import pytest
from test_week_ui_browser import Served, until
from week_season_files import RESULTS, write_season

from dfs import lock_state
from dfs import sheet_suggested as ss

pytestmark = [pytest.mark.browser, pytest.mark.slow]
TABS = ("Builds", "Contests", "Bankroll", "Leagues", "Usage", "Sources", "Glossary", "Run")
BAD = ("NaN", "undefined", "null", "[object", "Infinity", "{{")


@pytest.fixture
def season_page(browser, tmp_path, request):
    hours, saved = getattr(
        request, "param", (3, True)
    )  # before the first kickoff, and whether a season is on disk
    served = Served(tmp_path)
    if saved:
        write_season(tmp_path / "data")
        for i, line in enumerate(RESULTS, start=1):
            for c, v in enumerate(line):
                served.sheet.put("Results", i, c, v)
    served.server.ctx.now = lambda: lock_state.kickoffs(served.rows)[0] - timedelta(hours=hours)
    pg = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(served.url.replace("/old?t=", "/?t=") + "#close")
    until(pg, "!!document.querySelector('#season section')")
    yield pg, served
    pg.context.close()
    served.close()
    assert errors == []


def text(pg):
    found = pg.locator("#season").inner_text()
    for bad in BAD:
        assert bad not in found
    return found


def tab(pg, name):
    pg.locator(f'#season .seg button:text-is("{name}")').click()
    assert pg.locator("#season .seg button[aria-pressed=true]").inner_text() == name


def test_close_opens_on_the_last_closed_week_and_every_week_opens(season_page):
    pg, _ = season_page
    said = text(pg)
    for line in (
        "\u2212$1.40",
        "Your double-up cashed",
        "You scored 150.5",
        "GIANT Double Up",
        "You had him",
    ):
        assert line in said, line
    assert "1 entry of $1 or less left out here" in said
    pg.locator('#season button[aria-label^="Week 7,"]').click()
    assert "Your double-up missed" in text(pg) and "No cash line is saved" in text(pg)
    pg.locator('#season button[aria-label^="Week 6,"]').click()
    assert "No entries from Week 6" in text(pg)
    pg.locator('#season button:text-is("Read it in")').click()
    until(pg, "document.getElementById('panel').textContent.includes('dfs contests update')")
    pg.keyboard.press("Escape")
    pg.locator('#season button[aria-label^="Week 9,"]').click()
    assert "Download two things from DraftKings" in text(pg)
    pg.locator('#season button:text-is("Close the week")').click()
    until(pg, "document.getElementById('panel').textContent.includes('dfs week close')")


def test_every_number_on_a_closed_week_says_what_it_is(season_page):
    pg, _ = season_page
    said = text(pg)
    assert "The Thursday slate" in said and "\u2212$4.00" in said
    assert "Not measured" in said  # a Showdown: never asked for standings that would not help
    assert "2 entries have no cash line" not in said and "1 entry has no cash line" in said
    assert "No quarterback stack. One player from the other team" in said
    assert "Your changes" not in said and "your changes gained 0 points and lost 10" in said
    tool = pg.locator('#season section:has(h2:text("You against the tool"))').last.inner_text()
    assert tool.count("\u221210.2") == 3 and "+40" not in tool  # his lineup's, and the average of the one
    assert "Your Bankroll tab has +$5.60, $7.00 more than DraftKings" in said


def test_a_season_that_cannot_be_read_again_says_so_and_offers_another_try(season_page):
    pg, _ = season_page
    pg.route("**/api/season*", lambda r: r.fulfill(status=500, json={"error": "disk trouble"}))
    pg.evaluate("window.dfsNext.week.stamp = 'later'")
    pg.locator('#season button[aria-label^="Week 7,"]').click()
    until(pg, "document.getElementById('season').textContent.includes('could not be read again')")
    assert "disk trouble" in text(pg)
    pg.unroute("**/api/season*")
    pg.locator('#season button:text-is("Try again")').click()
    until(pg, "!document.getElementById('season').innerText.includes('could not be read again')")


def test_contests_and_bankroll_say_which_way_it_went(season_page):
    pg, _ = season_page
    pg.locator('#days button:text-is("More")').click()
    tab(pg, "Bankroll")
    assert "You have 73% of your season budget left." in text(pg)
    pg.evaluate("window.dfsNext.season.bank.budget_left = -10")
    tab(pg, "Contests")
    said = text(pg)
    assert "Showdown" in said and "Too few to say" in said  # every kind he entered, however few
    sure = {"n": 40, "weeks": 8, "net": -200, "roi": -50, "se": 10, "fees": 400}
    pg.evaluate("(q) => { window.dfsNext.season.record.ct.forEach((r) => { r.s = q; }); }", sure)
    tab(pg, "Bankroll")
    assert "That is $10.00 over your weekly budget. You have 73%" in text(pg)
    tab(pg, "Contests")
    assert "Losing, more than bad luck" in text(pg) and "Winning" not in text(pg)


def test_color_wars_shows_the_scores_the_nine_and_stays_apart(season_page):
    pg, _ = season_page
    wars = pg.locator('#season section:has(h2:text("Color Wars"))').last
    assert "Blue/Green" in wars.inner_text() and "Won the week" in wars.inner_text()
    wars.locator('button:text-is("See all nine")').click()
    assert "Lead Back" in wars.inner_text()


def test_every_tab_of_more_draws_and_bankroll_opens_a_week(season_page):
    pg, _ = season_page
    pg.locator('#days button:text-is("More")').click()
    wanted = ("Your rules", "Which contests pay you", "Where it came from", "My Team")
    for name, line in zip(
        TABS, (*wanted, "No usage yet", "Player props", "Value", "Every week"), strict=True
    ):
        tab(pg, name)
        assert line in text(pg) or name == "Sources", (name, line)
    tab(pg, "Bankroll")
    pg.locator('#season button[aria-label="Open Week 8"]').click()
    assert "Your double-up cashed" in text(pg)


def test_a_rule_saves_one_line_and_a_change_on_the_sheet_is_shown_not_lost(season_page):
    pg, served = season_page
    pg.locator('#days button:text-is("More")').click()
    box = pg.locator('#season label:has-text("Never use") input')
    box.fill("Big Arm")
    pg.locator('#season button:text-is("Save rules")').click()
    until(pg, "document.getElementById('toast').textContent.includes('Saved on your Suggested tab')")
    assert served.sheet.get(ss.TAB, 3, ss.NAME_INDEX) == "Big Arm"
    assert box.input_value() == "Big Arm"
    served.sheet.put(ss.TAB, 3, ss.NAME_INDEX, "Somebody Else")
    box.fill("Lead Back")
    pg.locator('#season button:text-is("Save rules")').click()
    until(pg, "document.getElementById('season').textContent.includes('Your sheet now says')")
    assert served.sheet.get(ss.TAB, 3, ss.NAME_INDEX) == "Somebody Else" and box.input_value() == "Lead Back"


def test_a_rule_typed_before_the_sheet_changed_never_replaces_the_newer_one(season_page):
    pg, served = season_page
    pg.locator('#days button:text-is("More")').click()
    box = pg.locator('#season label:has-text("Never use") input')
    box.fill("Big Arm")
    served.sheet.put(ss.TAB, 3, ss.NAME_INDEX, "My Sheet Edit")
    pg.evaluate(
        "const now = Date.now; Date.now = () => now() + 60000; window.dispatchEvent(new Event('focus'))"
    )
    until(pg, "window.dfsNext.week.builds.rules['Never use'] === 'My Sheet Edit'")
    assert box.input_value() == "Big Arm"
    pg.locator('#season button:text-is("Save rules")').click()
    until(pg, "document.getElementById('season').textContent.includes('Your sheet now says')")
    assert served.sheet.get(ss.TAB, 3, ss.NAME_INDEX) == "My Sheet Edit"


@pytest.mark.parametrize("season_page", [(-72, True)], indirect=True)
def test_once_the_games_are_over_close_opens_on_the_week_to_close(season_page):
    pg, _ = season_page
    said = text(pg)
    assert "The games are over. Close the week." in said and "Until then" not in said


@pytest.mark.parametrize("season_page", [(3, False)], indirect=True)
def test_with_nothing_saved_every_page_says_what_to_do(season_page):
    pg, _ = season_page
    assert "Download two things from DraftKings" in text(pg)
    pg.locator('#days button:text-is("More")').click()
    for name in TABS:
        tab(pg, name)
        text(pg)
    tab(pg, "Leagues")
    assert pg.locator('#season button:text-is("Sync my leagues")').count() == 1


def test_a_trade_says_who_is_out_and_who_else_it_needs(season_page):
    pg, _ = season_page
    pg.evaluate(
        "window.dfsNext.week.players[0].name = 'Five Man'; window.dfsNext.week.players[0].status = 'OUT'"
    )
    pg.locator('#days button:text-is("More")').click()
    tab(pg, "Leagues")
    said = pg.locator("#season").inner_text()
    assert "get Five Man, with Fool Proof, and you add Six Man." in said
    assert "Five Man is out this week." in said


def test_a_reload_keeps_the_week_and_back_undoes_a_move(season_page):
    pg, _ = season_page
    pg.locator('#season button[aria-label^="Week 7,"]').click()
    assert pg.evaluate("location.hash") == "#close/7"
    pg.locator('#days button:text-is("More")').click()
    tab(pg, "Bankroll")
    pg.reload()
    until(
        pg, "(document.querySelector('#season') || {innerText: ''}).innerText.includes('Where it came from')"
    )
    pg.go_back()
    pg.go_back()
    until(pg, "document.querySelector('#season').innerText.includes('Your double-up missed')")


def test_a_row_with_no_line_keeps_its_numbers_under_their_headings(season_page):
    pg, _ = season_page
    counts = pg.evaluate("""() => [...document.querySelectorAll('#season .pick')]
      .filter((r) => getComputedStyle(r).gridTemplateColumns.split(' ').length === 7)
      .map((r) => [...r.children].filter((c) => getComputedStyle(c).display !== 'none'
        && getComputedStyle(c).display !== 'contents').length)""")
    assert len(counts) > 3 and set(counts) == {7}


def test_rules_typed_while_a_save_runs_or_before_a_reload_are_kept(season_page):
    pg, _ = season_page
    pg.locator('#days button:text-is("More")').click()
    box = pg.locator('#season label:has-text("Never use") input')
    held = []
    pg.route("**/api/rules*", lambda r: held.append(r))
    box.fill("Big Arm")
    save = pg.locator('#season button:text-is("Save rules")')
    save.click()
    until(pg, "document.getElementById('season').innerText.includes('Saving')")
    pg.locator('#season button:text-is("Saving")').click()  # a second press while it saves does nothing
    box.fill("Big Arm, Lead Back")
    held[0].continue_()
    until(pg, "document.getElementById('toast').textContent.includes('Saved on your Suggested tab')")
    assert box.input_value() == "Big Arm, Lead Back" and len(held) == 1
    pg.reload()
    until(pg, "!!document.querySelector('#season label input')")
    assert pg.locator('#season label:has-text("Never use") input').input_value() == "Big Arm, Lead Back"
    assert "Not saved yet. Your sheet has \u201cBig Arm\u201d." in text(pg)


def test_back_undoes_the_very_first_move(season_page):
    pg, _ = season_page
    pg.evaluate("location.hash = ''")
    pg.reload()
    until(pg, "!!(window.dfsNext && window.dfsNext.week && window.dfsNext.view)")
    opened = pg.evaluate("window.dfsNext.view")
    pg.locator('#days button:text-is("Build")').click()
    pg.go_back()
    until(pg, f"window.dfsNext.view === '{opened}'")


def test_the_buttons_that_run_something_send_what_they_say(season_page):
    pg, _ = season_page
    pg.locator('#days button:text-is("More")').click()
    tab(pg, "Run")
    for press, runs in (
        ("I fixed a bet", "dfs week close --money-only"),
        ("Find me trades", "dfs season trades --all"),
        ("Final sync", "dfs sync --live"),
    ):
        pg.locator(f'#season button[aria-label="Run {press}"]').click()
        until(pg, "!!document.querySelector('#panel .will code')")
        assert pg.locator("#panel .will code").inner_text() == runs
        assert pg.locator("#panel h2").inner_text() == press
        pg.keyboard.press("Escape")


def test_opening_the_panel_leaves_what_he_pressed_where_it_was(season_page):
    pg, _ = season_page
    pg.locator('#days button:text-is("More")').click()
    tab(pg, "Run")
    row = pg.locator('#season button[aria-label="Run Find me trades"]')
    row.scroll_into_view_if_needed()
    before = row.bounding_box()["y"]
    row.click()
    pg.wait_for_timeout(900)
    assert abs(row.bounding_box()["y"] - before) < 3


def test_a_save_whose_answer_a_reload_lost_does_not_block_the_next_one(season_page):
    pg, served = season_page
    pg.locator('#days button:text-is("More")').click()
    pg.route("**/api/rules*", lambda r: r.fetch())  # it reaches the sheet; the page never hears back
    pg.locator('#season label:has-text("Never use") input').fill("Big Arm")
    pg.locator('#season button:text-is("Save rules")').click()
    deadline = time.monotonic() + 10
    while served.sheet.get(ss.TAB, 3, ss.NAME_INDEX) != "Big Arm" and time.monotonic() < deadline:
        pg.wait_for_timeout(50)
    pg.unroute("**/api/rules*")
    pg.reload()
    until(pg, "!!document.querySelector('#season label input')")
    pg.locator('#season label:has-text("Never use") input').fill("Big Arm, Lead Back")
    pg.locator('#season button:text-is("Save rules")').click()
    until(pg, "document.getElementById('toast').textContent.includes('Saved on your Suggested tab')")
    assert served.sheet.get(ss.TAB, 3, ss.NAME_INDEX) == "Big Arm, Lead Back"


def test_back_returns_to_where_on_the_page_he_was(season_page):
    pg, _ = season_page
    pg.set_viewport_size({"width": 1440, "height": 500})
    pg.locator('#season button:text-is("Which contests pay")').scroll_into_view_if_needed()
    was = pg.evaluate("window.scrollY")
    assert was > 200
    pg.locator('#season button:text-is("Which contests pay")').click()
    until(pg, "window.dfsNext.view === 'more' && window.scrollY === 0")
    pg.go_back()
    until(pg, f"window.dfsNext.view === 'close' && Math.abs(window.scrollY - {was}) < 3")
    pg.evaluate("window.scrollTo(0, 120)")
    pg.wait_for_timeout(100)
    pg.go_forward()
    until(pg, "window.dfsNext.view === 'more' && window.scrollY === 0")
    pg.go_back()  # and each step keeps its own place, whichever way he came
    until(pg, "window.dfsNext.view === 'close' && Math.abs(window.scrollY - 120) < 3")


def test_a_rule_that_landed_just_before_a_reload_never_blocks_the_next_edit(season_page):
    pg, served = season_page
    pg.locator('#days button:text-is("More")').click()

    def box(label):
        return pg.locator(f'#season label:has-text("{label}") input')

    save = pg.locator('#season button:text-is("Save rules")')
    box("Always use").fill("Big Arm")
    box("Never use").fill("Lead Back")
    sent = []

    def hold_the_second(route):
        sent.append(route)
        if len(sent) != 2:  # the second save never gets through: he reloads first
            route.continue_()

    pg.route("**/api/rules*", hold_the_second)
    save.click()
    until(pg, "window.dfsNext.week.builds.rules['Always use'] === 'Big Arm'")
    pg.reload()
    until(pg, "!!document.querySelector('#season label input')")
    save.click()
    until(pg, "document.getElementById('toast').textContent.includes('Saved on your Suggested tab')")
    box("Always use").fill("Big Arm, Lead Back")
    save.click()
    until(pg, "window.dfsNext.week.builds.rules['Always use'] === 'Big Arm, Lead Back'")
    assert "were not saved" not in text(pg)
