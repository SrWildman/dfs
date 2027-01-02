"""The redesigned page's shell in a real browser: search, the one panel, focus, and picking up a new sync."""

from __future__ import annotations

import json
import os
import re
import time

import pytest
from test_week_plays import write_csv
from test_week_ui_browser import EDGE, Served, before_kickoff, until

from dfs import week_page

pytestmark = [pytest.mark.browser, pytest.mark.slow]


@pytest.fixture
def next_page(browser, tmp_path, request):
    served = Served(tmp_path)
    getattr(request, "param", lambda s: None)(served)
    pg = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(served.url.replace("/old?t=", "/?t="))
    until(pg, "!!(window.dfsNext && window.dfsNext.week)")
    pg.click('#days button:text-is("Build")')  # the test week is over, so the page opens on Close
    until(pg, "!!document.querySelector('.rw[id^=r-]')")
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
    assert pg.evaluate("document.activeElement.id") == "panel"  # focus goes into the panel
    pg.keyboard.press("Escape")
    assert pg.evaluate("document.getElementById('panel').inert") is True
    assert pg.evaluate("document.activeElement.id") == "q"  # and back to where he was


def press(pg, selector):
    """A click where the button is, as a mouse does it: Playwright's own click scrolls its target into view
    first, and in Firefox that moves the page by itself."""
    box = pg.locator(selector).bounding_box()
    pg.mouse.click(box["x"] + 12, box["y"] + box["height"] / 2)


def test_everything_opens_in_the_same_panel_and_the_page_never_scrolls(next_page):
    pg, _ = next_page
    press(pg, "#out")
    assert pg.locator("#panel h2").inner_text() == "Who is out"
    press(pg, "#health")
    assert pg.locator("#panel h2").inner_text() == "Is the data fresh?"
    assert pg.locator("#body > *").count() == 1 and pg.evaluate("scrollY") == 0
    pg.click("#health")  # the same button closes it
    assert pg.evaluate("document.body.classList.contains('open')") is False


def test_what_find_cannot_place_goes_to_claude_never_a_dead_end(next_page):
    pg, _ = next_page
    pg.fill("#q", "zzzz")
    assert pg.locator("#hits .hit").count() == 1
    assert pg.locator("#hits .hit").inner_text().split() == ["Ask", "Claude", "\u201czzzz\u201d"]
    pg.fill("#q", "zzz")  # too short to be a question
    assert "No player, team or page" in pg.locator("#hits").inner_text()


def test_every_view_has_somewhere_to_go_and_is_kept_in_the_address(next_page):
    pg, _ = next_page
    for view in ("Lock", "Close", "More", "Build"):
        pg.click(f'#days button:text-is("{view}")')
        assert pg.evaluate("location.hash") == "#" + view.lower()
        assert pg.locator("#main button, #main a").count() >= 1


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


def edit_rows(change):
    """A `Served` whose edge.csv was changed by `change(rows)` before the page opened."""

    def apply(served):
        change(served.rows)
        write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)

    return apply


def _hostile(rows):
    rows[0].update(
        {"Name": "<img src=x onerror=alert(1)>", "CalPts": "40", "CashOwn": "0.31", "GppOwn": "0.07"}
    )
    rows[0].update({"Floor": "9", "CeilM": "44", "vs Price": "-2.5"})


@pytest.mark.parametrize("next_page", [edit_rows(_hostile)], indirect=True)
def test_the_panel_shows_his_own_numbers_and_a_name_is_only_ever_text(next_page):
    pg, _ = next_page
    pg.fill("#q", "img")
    pg.keyboard.press("Enter")
    assert pg.locator("#panel h2").inner_text() == "<img src=x onerror=alert(1)>"
    assert pg.locator("#panel img").count() == 0
    box = pg.locator("#panel dl").first
    numbers = dict(zip(box.locator("dt").all_inner_texts(), box.locator("dd").all_inner_texts(), strict=True))
    assert numbers == {"Points": "40.0", "Range": "9 to 44", "Cash own": "31%", "GPP own": "7%"}
    assert "2.5\npoints below his price" in pg.locator("#panel").inner_text()


def _no_value(rows):
    rows[0].update({"Name": "No Value", "CalPts": "25", "vs Price": ""})
    rows[1].update({"Name": "Amon-Ra Test", "CalPts": "24"})
    rows[2].update({"Name": "Jalen Hurts", "CalPts": "23"})


@pytest.mark.parametrize("next_page", [edit_rows(_no_value)], indirect=True)
def test_a_missing_value_is_not_called_a_missing_projection_and_hyphens_do_not_matter(next_page):
    pg, _ = next_page
    pg.fill("#q", "no value")
    pg.keyboard.press("Enter")
    said = pg.locator("#panel").inner_text()
    assert "This sync has no value for him" in said and "No projection" not in said
    pg.fill("#q", "amon ra")
    assert pg.locator("#hits .hit:not(:has(.to))").count() == 1
    pg.fill("#q", "hurts")  # a player's own name comes before the list it could also mean
    assert pg.locator("#hits .hit b").first.inner_text() == "Jalen Hurts"
    assert "Who is out" in pg.locator("#hits").inner_text()


def test_a_pool_change_made_in_the_sheet_shows_when_he_comes_back(next_page):
    pg, served = next_page
    served.sheet.put("EdgeRaw", 2, 0, "Cash")
    pg.fill("#q", str(served.rows[0]["Name"]))
    pg.keyboard.press("Enter")
    cash = pg.locator('#panel button[aria-pressed]:text-is("Cash")')
    assert cash.get_attribute("aria-pressed") == "false"
    pg.evaluate(
        "const now = Date.now; Date.now = () => now() + 60000; window.dispatchEvent(new Event('focus'))"
    )
    until(pg, "document.querySelector('#panel button[aria-pressed=true]').textContent === 'Cash'")


def test_the_page_says_it_lost_its_server_and_only_then(next_page):
    pg, served = next_page
    pg.evaluate(
        "location.hash = '#constructor'"
    )  # not a view: nothing breaks, nothing is blamed on the server
    assert pg.locator("#days [aria-current]").count() == 1
    served.server.shutdown()
    served.server.server_close()
    pg.evaluate("window.dispatchEvent(new Event('focus'))")
    until(pg, "document.getElementById('health').textContent.includes('lost its server')")
    assert pg.evaluate("document.getElementById('health').className").endswith("bad")


def test_a_closed_weeks_sheet_says_so_in_the_header(next_page):
    pg, _ = next_page
    pg.evaluate(
        "Object.assign(window.dfsNext.week.sheet, { closed: true, title: 'Week 9', says: 'It is closed.' })"
    )
    pg.click("#health")
    assert pg.locator("#health").inner_text() == "Week 9 is closed"
    assert pg.locator("#panel .go").count() == 0  # no Sync button: nothing may be written


def test_the_keyboard_keeps_its_place(next_page):
    pg, _ = next_page
    pg.focus('#days button:text-is("Lock")')
    pg.keyboard.press("Enter")
    assert pg.evaluate("document.activeElement.textContent") == "Lock"


def test_the_open_panel_never_covers_the_header(next_page):
    pg, _ = next_page
    pg.set_viewport_size({"width": 1280, "height": 800})
    pg.click("#out")
    pg.wait_for_timeout(650)
    edge = pg.evaluate("document.getElementById('panel').getBoundingClientRect().left")
    rights = (
        "[...document.querySelectorAll('#top button, #top input, #top a')].filter((b) => b.offsetWidth).map("
    )
    assert max(pg.evaluate(rights + "(b) => b.getBoundingClientRect().right)")) <= edge


# -- the Build views


def still(pg):
    """Wait for the dots to land, however slow the machine is."""
    pg.wait_for_timeout(300)
    moving = "(a) => a.playState === 'running' && a.effect.getTiming().iterations < 99"
    until(pg, f"!document.getAnimations().some({moving})")


def _valued(rows):
    for i, r in enumerate(rows):
        r.update({"vs Price": str(6 - i % 9), "CashOwn": "0.2", "GppOwn": "0.1"})


valued = pytest.mark.parametrize("next_page", [edit_rows(_valued)], indirect=True)


def c_button(pg, index=0):
    return pg.locator('.rw[id^=r-] button[aria-label$="cash pool"]').nth(index)


def his_id(button):
    return button.evaluate("(b) => b.closest('.rw').id.slice(3)")


@valued
def test_every_view_draws_and_a_player_keeps_his_element(next_page):
    pg, _ = next_page
    pg.evaluate("window.his = document.querySelector('.rw[id^=r-]')")
    for view in ("Map", "Ownership", "Workload", "Games", "Value"):
        pg.click(f'#sub button:text-is("{view}")')
        assert pg.locator(".rw[id^=r-]").count() > 0, view
    assert pg.evaluate("window.his.isConnected && window.his.id.startsWith('r-')")
    for view in ("Stacks", "Table"):
        pg.click(f'#sub button:text-is("{view}")')
        assert pg.locator("#build button").count() > 0, view
    assert "NaN" not in pg.locator("body").inner_text() and "undefined" not in pg.locator("body").inner_text()


@valued
def test_one_press_puts_him_in_the_pool_at_once_and_then_on_the_sheet(next_page):
    pg, served = next_page
    button = c_button(pg)
    pid = his_id(button)
    button.click()
    assert button.get_attribute("aria-pressed") == "true"  # before the sheet has answered
    row = next(i for i, r in enumerate(served.rows, start=2) if r["Id"] == pid)
    until(pg, f"!!window.dfsNext.week.players.find((p) => p.id === '{pid}').pool")
    assert served.sheet.get("EdgeRaw", row, 0) == "Cash"
    assert "Cash pool 1" in pg.locator("#sub").inner_text()


@valued
def test_a_cell_changed_in_the_sheet_is_never_overwritten_and_the_page_says_what_it_holds(next_page):
    pg, served = next_page
    button = c_button(pg)
    pid = his_id(button)
    row = next(i for i, r in enumerate(served.rows, start=2) if r["Id"] == pid)
    served.sheet.put("EdgeRaw", row, 0, "GPP")
    button.click()
    until(pg, "document.getElementById('toast').textContent.includes('in your GPP pool on your sheet')")
    assert served.sheet.get("EdgeRaw", row, 0) == "GPP" and button.get_attribute("aria-pressed") == "false"


@valued
def test_a_press_while_the_server_is_gone_is_taken_back_and_said(next_page):
    pg, served = next_page
    served.server.shutdown()
    served.server.server_close()
    button = c_button(pg)
    button.click()
    until(pg, "document.getElementById('toast').textContent.startsWith('Not saved')")
    assert button.get_attribute("aria-pressed") == "false"


@valued
def test_arrows_walk_the_players_and_escape_closes(next_page):
    pg, _ = next_page
    pg.locator(".rw[id^=r-] button[aria-expanded]").first.click()
    first = pg.locator("#panel h2").inner_text()
    pg.keyboard.press("ArrowDown")
    assert pg.locator("#panel h2").inner_text() != first
    pg.keyboard.press("ArrowUp")
    assert pg.locator("#panel h2").inner_text() == first
    pg.keyboard.press("Escape")
    assert pg.evaluate("document.body.classList.contains('open')") is False


def _out(rows):
    _valued(rows)
    rows[0]["Avail"], rows[1]["Avail"] = "Q", "OUT"


@pytest.mark.parametrize("next_page", [edit_rows(_out)], indirect=True)
def test_a_player_opened_from_who_is_out_has_a_way_back(next_page):
    pg, _ = next_page
    pg.click("#out")
    pg.locator('#panel button:has-text("Everyone with a status")').click()
    pg.locator("#panel .row").first.click()
    assert pg.locator("#back").inner_text() == "Back to everyone with a status"
    pg.keyboard.press("ArrowDown")  # on to the next player: the way back stays
    assert pg.locator("#back").inner_text() == "Back to everyone with a status"
    pg.click("#back")
    assert pg.locator("#panel h2").inner_text() == "Everyone with a status"
    pg.locator(
        ".rw[id^=r-] button[aria-expanded]"
    ).first.click()  # from the board there is nowhere to go back to
    assert pg.locator("#back").is_hidden()


@valued
def test_filters_that_match_nobody_offer_everyone(next_page):
    pg, _ = next_page
    pg.locator('#build button:text-is("everyone")').click()
    pg.locator('.pop button:text-is("my GPP pool")').click()
    pg.locator('#build button:text-is("Show everyone")').click()
    assert pg.locator(".rw[id^=r-]").count() > 0


@pytest.mark.parametrize(
    ("typed", "found"),
    [("alpha, qb", "Qb Alpha"), ("  QB   alpha ", "Qb Alpha"), ("dallas qb", "Qb Alpha")],
)
def test_search_takes_any_order_and_a_city(next_page, typed, found):
    pg, _ = next_page
    pg.fill("#q", typed)
    assert found in pg.locator("#hits").inner_text()


def test_the_page_fits_the_window_it_opens_in(browser, tmp_path):
    served = Served(tmp_path)
    for width in (1280, 1728):
        pg = browser.new_context(viewport={"width": width, "height": 900}).new_page()
        pg.goto(served.url.replace("/old?t=", "/?t=") + "#build")
        until(pg, "!!document.querySelector('.rw[id^=r-]')")
        assert pg.evaluate("document.documentElement.scrollWidth") <= width
        assert pg.evaluate("document.getElementById('build').firstElementChild.offsetWidth") == width - 88
        pg.context.close()
    served.close()


def _no_line(rows):
    _valued(rows)
    for r in rows:
        r.update({"OverUnder": "", "Spread": "", "Implied": ""})
    rows[0]["CalPts"] = rows[0]["vs Price"] = ""  # searchable, but on no chart
    rows[1].update({"CalPts": "", "vs Price": "-2.5"})


@pytest.mark.parametrize("next_page", [edit_rows(_no_line)], indirect=True)
def test_a_missing_line_or_projection_is_said_never_guessed(next_page):
    pg, served = next_page
    pg.click('#sub button:text-is("Table")')
    assert "Team pts" in pg.locator("#build").inner_text()
    pg.click('#sub button:text-is("Games")')
    board = pg.locator("#build").inner_text()
    assert "Even" not in board and "0.0 of 5" not in board and "null" not in board
    pg.fill("#q", served.rows[0]["Name"])
    pg.keyboard.press("Enter")
    assert pg.locator("#panel h2").inner_text() == served.rows[0]["Name"]
    assert "No projection" in pg.locator("#panel").inner_text()
    pg.fill("#q", served.rows[1]["Name"])
    pg.keyboard.press("Enter")
    said = pg.locator("#panel").inner_text()
    assert "2.5\npoints below his price" in said and "\u22122.5" not in said  # never "minus 2.5 below"


@valued
def test_the_numbers_tab_has_his_numbers_and_back_never_loops(next_page):
    pg, _ = next_page
    pg.locator(".rw[id^=r-] button[aria-expanded]").first.click()
    pg.click('#panel button:text-is("Numbers")')
    assert pg.locator("#panel").inner_text().count("\n") > 30
    pg.evaluate("window.dfsNext.panel = null")
    pg.click("#out")
    pg.locator("#panel button:has-text('Everyone with a status')").click()
    pg.click("#back")
    assert pg.locator("#back").is_hidden()


def _stacked(served):
    edit_rows(_valued)(served)
    import json

    qb = next(r for r in served.rows if r["Position"] == "QB")
    mate = next(r for r in served.rows if r["Team"] == qb["Team"] and r["Position"] in ("WR", "TE"))
    folder = served.tmp_path / "data" / "week" / "inputs"
    folder.mkdir(parents=True, exist_ok=True)
    row = {"qb": qb["Name"], "mates": mate["Name"], "salary": 12000, "top1": 0.01, "lift": 1.3, "lev": 0.002}
    (folder / "2026-wk09-stacks.json").write_text(json.dumps({"rows": [row], "stacks": [row]}))
    served.pair = (qb["Name"], mate["Name"])


def _not_started(pg):
    """The same week a year before its games: a started player cannot be added to anything."""
    pg.route("**/api/week*", before_kickoff)
    pg.reload()
    until(pg, "!!(window.dfsNext && window.dfsNext.week) && !!document.querySelector('.rw[id^=r-]')")


@pytest.mark.parametrize("next_page", [_stacked], indirect=True)
def test_a_stack_goes_to_the_gpp_pool_and_its_button_says_what_a_press_does(next_page):
    pg, served = next_page
    _not_started(pg)
    pg.click('#sub button:text-is("Stacks")')
    pg.locator('#build button:text-is("Add to GPP")').first.click()
    until(pg, "window.dfsNext.week.players.filter((p) => p.pool === 'GPP').length === 2")
    assert [served.pool(n) for n in served.pair] == ["GPP", "GPP"]
    pg.locator('#build button:text-is("Take out of GPP")').first.click()
    until(pg, "window.dfsNext.week.players.filter((p) => p.pool).length === 0")


def _two_stacks_each(served):
    _stacked(served)
    qb, mate = served.pair
    other = next(r["Name"] for r in served.rows if r["Position"] == "QB" and r["Name"] != qb)
    rows = [
        {"qb": q, "mates": m, "salary": 12000, "top1": 0.01, "lift": lift, "lev": 0.002}
        for q, m, lift in ((qb, mate, 1.5), (qb, f"{mate}, {other}", 1.4), (other, mate, 1.3))
    ]
    path = served.tmp_path / "data" / "week" / "inputs" / "2026-wk09-stacks.json"
    path.write_text(json.dumps({"rows": rows, "stacks": rows}))


@pytest.mark.parametrize("next_page", [_two_stacks_each], indirect=True)
def test_taking_out_a_stack_keeps_who_was_there_and_the_arrows_pass_a_repeated_quarterback(next_page):
    pg, served = next_page
    _not_started(pg)
    qb, mate = served.pair
    in_gpp = "window.dfsNext.week.players.filter((p) => p.pool === 'GPP').map((p) => p.name).sort().join()"
    pg.click('#sub button:text-is("Stacks")')
    adds = pg.locator('#build button:text-is("Add to GPP")')
    assert adds.count() == 3
    adds.first.click()
    until(pg, in_gpp + " === " + json.dumps(",".join(sorted((qb, mate)))))
    pg.locator('#build button:text-is("Add to GPP")').first.click()  # the longer stack
    until(pg, in_gpp + ".split(',').length === 3")
    pg.locator('#build button:text-is("Take out of GPP")').nth(1).click()
    until(pg, in_gpp + " === " + json.dumps(",".join(sorted((qb, mate)))))
    pg.locator(f'#build button[aria-label="Open {qb}"]').first.click()
    first = pg.evaluate("window.dfsNext.panel.id")
    pg.keyboard.press("ArrowDown")
    assert pg.evaluate("window.dfsNext.panel.id") != first
    pg.keyboard.press("ArrowUp")
    assert pg.evaluate("window.dfsNext.panel.id") == first


@pytest.mark.parametrize("next_page", [_two_stacks_each], indirect=True)
def test_a_refused_take_out_still_knows_who_was_there_before(next_page):
    pg, served = next_page
    _not_started(pg)
    qb, mate = served.pair
    in_gpp = "window.dfsNext.week.players.filter((p) => p.pool === 'GPP').map((p) => p.name).sort().join()"
    pg.keyboard.press("/")
    pg.keyboard.type(qb)
    pg.keyboard.press("Enter")
    pg.locator('#panel button[aria-pressed]:text-is("GPP")').click()  # his own, before any stack
    until(pg, in_gpp + " === " + json.dumps(qb))
    pg.click('#sub button:text-is("Stacks")')
    button = pg.locator(f'#build .st:has(button[aria-label="Open {qb}"]) button.cg').first
    button.click()
    until(pg, in_gpp + " === " + json.dumps(",".join(sorted((qb, mate)))))
    busy = {"error": "A sync is running."}
    pg.route("**/api/pool*", lambda r: r.fulfill(status=409, json=busy))
    button.click()
    until(pg, "document.getElementById('toast').textContent.includes('Not saved')")
    pg.unroute("**/api/pool*")
    until(pg, "window.dfsNext.week.players.filter((p) => p.pool === 'GPP').length === 2")
    button.click()
    until(pg, in_gpp + " === " + json.dumps(qb))


@pytest.mark.parametrize("next_page", [_two_stacks_each], indirect=True)
def test_a_stack_taken_out_after_a_reload_leaves_what_another_one_needs(next_page):
    pg, served = next_page
    _not_started(pg)
    qb, mate = served.pair
    third = next(r["Name"] for r in served.rows if r["Position"] == "QB" and r["Name"] != qb)
    in_gpp = "window.dfsNext.week.players.filter((p) => p.pool === 'GPP').map((p) => p.name).sort().join()"

    def now(*names):
        until(pg, in_gpp + " === " + json.dumps(",".join(sorted(names))))

    def stack(top):
        return pg.locator(f'#build .st:has(button[aria-label="Open {top}"]) button.cg').first

    pg.click('#sub button:text-is("Stacks")')
    stack(qb).click()
    now(qb, mate)
    stack(third).click()  # the same receiver with another quarterback
    now(qb, mate, third)
    pg.reload()
    until(pg, "!!document.querySelector('#build .st')")  # the address keeps him on Stacks
    stack(qb).click()
    now(mate, third)  # he stays: the other stack still needs him
    stack(third).click()
    now()
    stack(qb).click()
    now(qb, mate)
    pg.keyboard.press("/")  # he breaks it up by hand, from the panel
    pg.keyboard.type(mate)
    pg.keyboard.press("Enter")
    pg.locator('#panel button[aria-pressed]:text-is("GPP")').click()
    now(qb)
    stack(third).click()
    now(qb, mate, third)
    stack(third).click()
    now(qb)  # the broken one no longer holds him


@valued
def test_on_the_map_a_crowd_of_unowned_players_never_reads_as_a_few_percent(next_page):
    pg, served = next_page
    for r in served.rows:
        r["CashOwn"] = "0.01" if r["Name"][-1] in "012" else "0"
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)
    pg.reload()
    until(pg, "!!document.querySelector('.rw[id^=r-]')")
    pg.click('#sub button:text-is("Map")')
    still(pg)
    zero, one = pg.evaluate("""() => { const at = [[], []];
      for (const d of document.querySelectorAll('.rw.dot[id^=r-]')) {
        const p = window.dfsNext.week.players.find((z) => 'r-p' + z.id === d.id);
        at[p.own.cash ? 1 : 0].push(d.getBoundingClientRect().left); }
      return at; }""")
    assert len(zero) > 5 and len(one) > 1 and max(zero) < min(one)
    wrong = pg.evaluate("""() => {
      const said = [...document.querySelectorAll('#build span')]
        .find((e) => e.textContent === 'What his salary buys');
      const line = said.getBoundingClientRect().top - 6; // the words sit 6 px under it
      return [...document.querySelectorAll('.rw.dot[id^=r-]')].filter((d) => {
        const v = window.dfsNext.week.players.find((z) => 'r-p' + z.id === d.id).value;
        const y = d.getBoundingClientRect().top + 6;
        return Math.abs(v) >= 0.1 && (v > 0 ? y > line + 2 : y < line - 2); }).length; }""")
    assert wrong == 0  # nobody worth more than his salary is drawn under the line, nor the other way


@valued
def test_before_ownership_is_out_the_map_goes_by_salary_and_says_so(next_page):
    pg, served = next_page
    for r in served.rows:
        r["CashOwn"] = r["GppOwn"] = r["Own%"] = ""
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)
    pg.reload()
    until(pg, "!!document.querySelector('.rw[id^=r-]')")
    pg.click('#sub button:text-is("Map")')
    still(pg)
    near = pg.evaluate("""() => { const at = [...document.querySelectorAll('.rw.dot[id^=r-]')]
        .map((d) => d.getBoundingClientRect());
      const far = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
      return Math.min(...at.flatMap((a, i) => at.slice(i + 1).map((b) => far(a, b)))); }""")
    said = pg.locator("#build").inner_text()
    assert near >= 12 and "Salary, until ownership is out" in said and "Worth more, popular" not in said


def read_again(pg):
    pg.evaluate(
        "const now = Date.now; Date.now = () => now() + 60000; window.dispatchEvent(new Event('focus'))"
    )


def open_game(pg):
    """Opens the first game on the Games view, and says which two teams play it."""
    button = pg.locator("#build button", has_text=re.compile(r"^\s*[A-Z]+ at [A-Z]+")).first
    teams = re.findall(r"[A-Z]{2,3}", button.inner_text())[:2]
    button.click()
    return teams


def drop_game(served, teams):
    left = [r for r in served.rows if r["Team"] not in teams]
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", left)


@pytest.mark.parametrize("shut_first", [False, True])
@valued
def test_a_game_the_sync_dropped_leaves_the_page_working(next_page, shut_first):
    pg, served = next_page
    pg.click('#sub button:text-is("Games")')
    teams = open_game(pg)
    if shut_first:
        pg.keyboard.press("Escape")
    drop_game(served, teams)
    read_again(pg)
    until(pg, f"!window.dfsNext.week.players.some((p) => p.team === '{teams[0]}')")
    if not shut_first:
        assert "Not on this slate" in pg.locator("#panel").inner_text()
    for view in ("Map", "Table", "Games"):
        pg.click(f'#sub button:text-is("{view}")')
        assert pg.locator(f'#sub button[aria-pressed=true]:text-is("{view}")').count() == 1


@valued
def test_a_read_that_raced_his_press_is_thrown_away(next_page):
    pg, _ = next_page
    pg.evaluate("""() => { const real = window.fetch; window.reads = 0;
      window.fetch = async (u, o) => { const r = await real(u, o);
        if (!String(u).includes('/api/week') || window.reads++) return r;
        await new Promise((ok) => { window.letGo = ok; });
        return r; }; }""")
    read_again(pg)
    until(pg, "!!window.letGo")  # the week was read, and has not reached the page
    button = c_button(pg)
    pid = his_id(button)
    button.click()
    until(pg, f"!!window.dfsNext.week.players.find((p) => p.id === '{pid}').pool")
    pg.evaluate("window.letGo()")
    until(pg, "window.reads > 1")
    assert button.get_attribute("aria-pressed") == "true"


def _roofs(served):
    """No sync log and no team news yet."""
    _valued(served.rows)
    for r in served.rows:
        r["CashOwn"] = "0.02"
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)


@pytest.mark.parametrize("next_page", [_roofs], indirect=True)
def test_before_the_first_log_a_game_still_says_how_its_line_moved_and_what_is_not_known(next_page):
    pg, served = next_page
    pg.evaluate("window.dfsNext.week.out.known = false")
    pg.evaluate(
        "for (const g of Object.values(window.dfsNext.week.board.games)) "
        "{ g.rf = 'retractable roof'; g.wx = null; g.mv = [['Tue 9:00 am', 'total', 47.5, 45]]; }"
    )
    pg.click('#sub button:text-is("Games")')
    open_game(pg)
    said = pg.locator("#panel").inner_text()
    assert "Tue 9:00 am" in said and "Total 47.5 to 45" in said
    assert "The roof can open. No forecast here." in said
    pg.evaluate("for (const w of Object.values(window.dfsNext.week.board.why)) w.w = []")
    pg.fill("#q", served.rows[0]["Name"])
    pg.keyboard.press("Enter")
    assert "Team news needs a sync first." in pg.locator("#panel").inner_text()


@valued
def test_a_dot_on_the_map_opens_the_player_it_is(next_page):
    pg, _ = next_page
    pg.click('#sub button:text-is("Map")')
    still(pg)
    wrong = pg.evaluate("""() => [...document.querySelectorAll('.rw.dot[id^=r-]')].filter((d) => {
      const r = d.getBoundingClientRect();
      return !d.contains(document.elementFromPoint(r.left + 6, r.top + 6)); }).map((d) => d.id)""")
    assert wrong == [] and pg.locator(".rw.dot[id^=r-]").count() > 10


@valued
def test_leaving_a_long_view_never_leaves_the_page_longer_or_wider_than_what_is_on_it(next_page):
    pg, _ = next_page
    for view in ("Games", "Value", "QB", "Map", "All", "Value"):
        pg.click(f'#sub button:text-is("{view}")')
        pg.wait_for_timeout(50)
        below, aside = pg.evaluate("""() => { const d = document.documentElement;
          const end = document.getElementById('main').getBoundingClientRect().bottom + scrollY;
          return [d.scrollHeight - Math.max(end, innerHeight), d.scrollWidth - innerWidth]; }""")
        assert below <= 1 and aside <= 0, view


@valued
def test_the_arrow_keys_follow_the_table_as_it_is_sorted(next_page):
    pg, _ = next_page
    pg.click('#sub button:text-is("Table")')
    pg.click('#build [role=columnheader]:has-text("Salary")')
    rows = pg.evaluate("[...document.querySelectorAll('#build [role=row][id]')].map((r) => r.id)")
    pg.locator(f'[id="{rows[0]}"] button[aria-expanded]').click()
    pg.keyboard.press("ArrowDown")
    assert "r-p" + pg.evaluate("window.dfsNext.panel.id") == rows[1]


@valued
def test_a_table_nobody_fits_offers_everyone_back(next_page):
    pg, _ = next_page
    pg.click('#sub button:text-is("Table")')
    pg.locator('#build button[aria-expanded]:text-is("everyone")').click()
    pg.locator('#build .pop button:text-is("my GPP pool")').click()
    assert "Nobody fits those filters" in pg.locator("#build").inner_text()
    pg.click('#build button:text-is("Show everyone")')
    assert pg.locator("#build [role=row][id]").count() > 5


def slow_writes(served, seconds=0.8):
    """Writes as slow as Google's. Returns how many the sheet has had."""
    write, had = served.sheet.update_ranges, []

    def later(*a):
        time.sleep(seconds)
        had.append(a)
        return write(*a)

    served.sheet.update_ranges = later
    return had


def settled(pg, ids, value):
    """The page is done saving and shows every one of them in this pool, and still does after a reload."""
    for _ in range(2):
        until(pg, "!!(window.dfsNext && window.dfsNext.week)")
        until(
            pg,
            json.dumps(ids)
            + f".every((id) => window.dfsNext.week.players.find((p) => p.id === id).pool === '{value}')",
        )
        until(pg, "!document.getElementById('sub').innerText.includes('Saving')")
        pg.reload()


@valued
def test_presses_still_on_their_way_survive_a_reload(next_page):
    pg, served = next_page
    slow_writes(served)
    buttons = [c_button(pg, i) for i in range(4)]
    ids = [his_id(b) for b in buttons]
    for b in buttons:
        b.click()
    assert "Saving" in pg.locator("#sub").inner_text()
    pg.reload()
    settled(pg, ids, "Cash")
    assert pg.evaluate("Object.keys(sessionStorage).filter((k) => k.startsWith('dfs-pool-')).length") == 0


@valued
@pytest.mark.parametrize("wait", [0, 1000], ids=["before it lands", "after it lands"])
@pytest.mark.parametrize("then, ends", [("cash", ""), ("GPP", "GPP")])
def test_a_second_press_on_one_player_survives_a_reload(next_page, then, ends, wait):
    pg, served = next_page
    slow_writes(served)
    first = c_button(pg)
    who = his_id(first)
    first.click()
    pg.wait_for_timeout(100)
    pg.locator(f'[id="r-{"p" + who}"] button[aria-label$="{then} pool"]').click()
    url = pg.url
    pg.goto("about:blank")
    pg.wait_for_timeout(wait)
    pg.goto(url)
    settled(pg, [who], ends)
    assert pg.locator("#toast").inner_text() == ""


@valued
def test_a_press_that_landed_and_was_undone_on_the_sheet_stays_undone(next_page):
    pg, served = next_page
    slow_writes(served)
    who = his_id(c_button(pg))
    name = pg.evaluate(f"window.dfsNext.week.players.find((p) => p.id === {json.dumps(who)}).name")
    c_button(pg).click()
    url = pg.url
    pg.goto("about:blank")
    deadline = time.monotonic() + 10
    while served.pool(name) != "Cash" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert served.pool(name) == "Cash"  # the press landed after he left, then he cleared it on the sheet
    served.sheet.put(EDGE, served.row_of(name), 0, "")
    pg.goto(url)
    until(
        pg, "document.getElementById('toast').textContent.includes('changed there since this page read it')"
    )
    settled(pg, [who], "")
    assert served.pool(name) == ""


@valued
def test_two_reloads_in_a_row_end_on_what_he_pressed(next_page):
    pg, served = next_page
    slow_writes(served)
    first = c_button(pg)
    who = his_id(first)
    name = pg.evaluate(f"window.dfsNext.week.players.find((p) => p.id === {json.dumps(who)}).name")
    first.click()
    pg.wait_for_timeout(100)
    pg.locator(f'[id="r-{"p" + who}"] button[aria-label$="GPP pool"]').click()
    for _ in range(2):
        pg.reload()
        until(pg, "!!document.querySelector('.rw[id^=r-]')")
        deadline = time.monotonic() + 10
        while not served.pool(name) and time.monotonic() < deadline:
            time.sleep(0.02)  # the second one reads what the first press left on the sheet
    settled(pg, [who], "GPP")


@valued
def test_a_kept_press_never_goes_over_a_change_he_made_on_the_sheet(next_page):
    pg, served = next_page
    had = slow_writes(served, 0)
    who = his_id(c_button(pg))
    name = pg.evaluate(f"window.dfsNext.week.players.find((p) => p.id === {json.dumps(who)}).name")
    c_button(pg).click()
    settled(pg, [who], "Cash")
    writes = len(had)
    key = "`dfs-pool-${dfsNext.week.season}-${dfsNext.week.week}-${dfsNext.week.slate}`"
    for kept_at, value, on_page in (("Date.now()", "G", ""), ("Date.now() - 60000", "G", "C")):
        until(pg, "!!(window.dfsNext && window.dfsNext.week)")
        row = json.dumps(["p" + who, value, on_page, None])
        pg.evaluate(f"sessionStorage.setItem({key}, JSON.stringify({{ at: {kept_at}, left: [{row}] }}))")
        # leaving rewrites what is kept, so this copy has to be the last word
        pg.evaluate("sessionStorage.setItem = () => {}; Storage.prototype.setItem = () => {}")
        pg.evaluate("Storage.prototype.removeItem = () => {}")
        pg.reload()
        until(pg, "!!document.querySelector('.rw[id^=r-]')")
        pg.wait_for_timeout(400)
        assert served.pool(name) == "Cash" and len(had) == writes


@valued
def test_a_press_cut_off_by_a_leave_that_never_happened_is_sent_again(next_page):
    pg, served = next_page
    who = his_id(c_button(pg))
    pg.route("**/api/pool*", lambda r: r.abort())
    pg.evaluate("window.dispatchEvent(new Event('beforeunload'))")
    c_button(pg).click()
    pg.wait_for_timeout(300)
    assert "Saving" in pg.locator("#sub").inner_text()
    pg.unroute("**/api/pool*")
    settled(pg, [who], "Cash")


def _stacked_and_unowned(served):
    _stacked(served)
    for r in served.rows:
        r["CashOwn"] = "0.02"
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)


@pytest.mark.parametrize("next_page", [_stacked_and_unowned], indirect=True)
def test_once_his_game_starts_a_stack_cannot_be_added_and_the_map_stops_suggesting_him(next_page):
    pg, served = next_page
    _not_started(pg)
    pg.click('#sub button:text-is("Map")')
    low = pg.locator('#build h2:has-text("Worth more")').locator("xpath=..").locator("button")
    until(pg, "document.querySelector('#build').innerText.includes('Worth more')")
    assert low.count() > 1
    pg.evaluate("for (const g of Object.values(window.dfsNext.week.lock.games)) g.at = 1")
    pg.click('#sub button:text-is("Stacks")')
    assert pg.locator('#build button:text-is("Add to GPP")').count() == 0
    pg.locator('#build button:text-is("Started")').first.click()
    until(pg, "document.querySelector('#toast').innerText.includes('this stack is locked')")
    assert served.pool(served.pair[0]) == ""
    pg.click('#sub button:text-is("Map")')
    until(pg, "document.querySelector('#build').innerText.includes('has started')")
    assert low.count() == 0


@valued
def test_opening_who_is_out_never_says_ownership_is_missing_and_the_map_has_a_true_scale(next_page):
    pg, _ = next_page
    pg.click('button:text-is("Who is out")')
    until(pg, "window.dfsNext.panel && window.dfsNext.panel.kind === 'out'")
    pg.keyboard.press("Escape")
    until(pg, "!window.dfsNext.panel")
    assert "Ownership not out yet" not in pg.locator("#build").inner_text()
    pg.click('#sub button:text-is("Map")')
    still(pg)
    for pos in ("All", "QB", "WR"):
        pg.click(f'#sub button:text-is("{pos}")')
        still(pg)
        marks = pg.evaluate("""() => [...document.querySelectorAll('#build span')]
          .filter((e) => !e.children.length && /^[+\\u2212]\\d+$/.test(e.textContent) && e.offsetParent)
          .map((e) => [Number(e.textContent.replace('\\u2212', '-')), e.getBoundingClientRect().top])
          .sort((a, b) => a[0] - b[0])""")
        assert len(marks) > 1, pos
        each = [(a[1] - b[1]) / (b[0] - a[0]) for a, b in zip(marks, marks[1:], strict=False)]
        assert max(each) - min(each) < 1, (pos, marks)  # every point of value is the same height


@valued
def test_a_filter_nobody_fits_takes_the_map_away_and_leaves_a_way_back(next_page):
    pg, _ = next_page
    pg.click('#sub button:text-is("Map")')
    still(pg)
    pg.click('#build button:text-is("everyone")')
    pg.click('#build button:text-is("who moved in the last sync")')
    until(pg, "document.querySelector('#build').innerText.includes('Nobody fits those filters')")
    assert "has started" not in pg.locator("#build").inner_text()
    pg.locator('#build button:text-is("Show everyone")').click(timeout=4000)  # nothing is lying over it
    until(pg, "document.querySelectorAll('.rw.dot[id^=r-]').length > 10")


@valued
def test_cash_and_gpp_are_one_choice_so_a_press_on_the_other_one_switches_him(next_page):
    pg, served = next_page
    button = c_button(pg)
    pid = his_id(button)
    row = next(i for i, r in enumerate(served.rows, start=2) if r["Id"] == pid)
    gpp = button.locator("xpath=following-sibling::button[1]")
    mark = f"window.dfsNext.week.players.find((p) => p.id === '{pid}').pool"
    for pressed, other, held in ((button, gpp, "Cash"), (gpp, button, "GPP"), (button, gpp, "Cash")):
        pressed.click()
        assert (pressed.get_attribute("aria-pressed"), other.get_attribute("aria-pressed")) == (
            "true",
            "false",
        )
        until(pg, f"{mark} === '{held}'")
        assert served.sheet.get("EdgeRaw", row, 0) == held
    button.click()
    until(pg, f"{mark} === ''")
    assert served.sheet.get("EdgeRaw", row, 0) == ""


@valued
def test_find_goes_to_a_page_as_well_as_a_player(next_page):
    pg, _ = next_page
    pg.fill("#q", "cash core")
    pg.keyboard.press("Enter")
    until(pg, "location.hash === '#build/Models'")
    assert pg.locator("#panel").evaluate("(e) => e.inert") is True  # it went there, it opened nobody
    assert pg.locator("#build h3").filter(has_text="Cash core").count() == 1
    for typed, place in (("glossary", "#more/Glossary"), ("stacks", "#build/Stacks"), ("lock", "#lock")):
        pg.fill("#q", typed)
        pg.locator("#hits .hit:has(.to)").first.click()
        until(pg, f"location.hash === '{place}'")


@valued
def test_a_list_asked_for_in_words_shows_exactly_those_players(next_page):
    pg, _ = next_page
    pg.fill("#q", "receivers under 6k")
    pg.keyboard.press("Enter")
    until(pg, "document.body.innerText.includes('under $6,000')")
    fits = "window.dfsNext.week.board.players.filter((p) => p.p === 'WR' && p.s < 6000 && p.c >= 1)"
    rows = "[...document.querySelectorAll('.rw[id^=r-]')].filter((r) => r.offsetHeight)"
    shown = f"{rows}.map((r) => r.id.slice(3))"
    for _ in range(pg.locator("#build button", has_text="Show all").count()):
        pg.locator("#build button", has_text="Show all").first.click()
    until(pg, f"{fits}.length > 0 && {shown}.sort().join() === {fits}.map((p) => p.id).sort().join()")


@valued
def test_a_page_asked_for_by_name_drops_the_filters_of_the_last_question(next_page):
    pg, _ = next_page
    pg.fill("#q", "receivers under 6k")
    pg.keyboard.press("Enter")
    until(pg, "document.body.innerText.includes('under $6,000')")
    pg.fill("#q", "every number table")
    pg.keyboard.press("Enter")
    until(pg, "location.hash === '#build/Table' && !document.body.innerText.includes('under $6,000')")


def _named_for_find(served):
    rows = served.rows
    for row, name in zip(rows, ("Jahmyr Gibbs", "Bijan Robinson", "Tim Patrick"), strict=False):
        row.update({"Name": name, "CalPts": "20", "CashOwn": "0.2", "GppOwn": "0.1"})
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", rows)


@pytest.mark.parametrize("next_page", [_named_for_find], indirect=True)
@pytest.mark.parametrize(
    ("said", "first"),
    [
        ("is gibbs playing", ["Jahmyr Gibbs"]),
        ("bijan vs gibbs", ["Bijan Robinson and Jahmyr Gibbs", "Bijan Robinson", "Jahmyr Gibbs"]),
        ("compare bijan gibbs", ["Bijan Robinson and Jahmyr Gibbs"]),
        ("is gibbs better than bijan", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("gibbs, bijan for flex", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("gibbs vs bijan vs mahomes", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("gibbs projected more than bijan", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("stack gibbs with bijan", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("which rb is better, gibbs or bijan", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("gibbs with a knee injury", ["Jahmyr Gibbs"]),
        ("gibbs, jahmyr", ["Jahmyr Gibbs"]),
        ("gibbs vs bijan week 17 value", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("jahmyr gibbs bijan robinson", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("gibbs instead of bijan", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("should i fade gibbs or bijan", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("gibbs cowboys or bijan", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("is gibbs limping or should i play bijan", ["Jahmyr Gibbs", "Bijan Robinson"]),
        ("who gets more yards, gibbs or bijan", ["Jahmyr Gibbs and Bijan Robinson"]),
        ("gibbs vs mahomes", ["Jahmyr Gibbs", "Ask Claude"]),  # and the list says who is not here
        ("patrick mahomes", ["Ask Claude"]),  # Tim Patrick is not who he asked for
        ("most owned rbs", ["Running backs, most owned first"]),
        ("my lineups", ["Lock and your lineups"]),
        ("whos injured", ["Who is out"]),
        ("week 3", ["Week 3"]),
    ],
)
def test_the_first_answer_is_the_one_he_meant(next_page, said, first):
    pg, _ = next_page
    pg.fill("#q", said)
    assert pg.locator("#hits .hit b").all_inner_texts()[: len(first)] == first
    missing = " ".join(t for t in pg.locator("#hits .hint").all_inner_texts() if "not on this slate" in t)
    assert ("mahomes" in missing) == ("vs mahomes" in said) and not (missing and "vs mahomes" not in said)


ALLENS = ("Josh Allen", "Keenan Allen", "Kyle Allen", "Braelon Allen", "Davis Allen")


def _allens(served):
    for n, (row, name) in enumerate(zip(served.rows, ALLENS, strict=False)):
        row.update({"Name": name, "CalPts": str(25 - n * 3)})
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)


@pytest.mark.parametrize("next_page", [_allens], indirect=True)
def test_a_shared_last_name_lists_them_all_when_the_other_side_is_not_here(next_page):
    pg, served = next_page
    here = [n for n in ALLENS if n in {r["Name"] for r in served.rows}]
    assert len(here) > 3
    pg.fill("#q", "mahomes or allen")
    got = pg.locator("#hits .hit b").all_inner_texts()
    assert sorted(got[: len(here)]) == sorted(here) and got[0] == "Josh Allen"


@valued
def test_what_a_number_means_lands_on_the_meanings(next_page):
    pg, _ = next_page
    pg.fill("#q", "what does wopr mean")
    assert "lead receiver" in pg.locator("#hits .hit").first.inner_text()  # answered where he typed it
    pg.keyboard.press("Enter")
    top = "document.getElementById('number-words').getBoundingClientRect().top"
    until(pg, f"{top} > 0 && {top} < 300")


@valued
def test_every_place_named_in_where_everything_is_opens(next_page):
    pg, _ = next_page
    pg.evaluate("location.hash = '#more/Glossary'")
    box = pg.locator("section", has_text="Where everything is").last.locator("button")
    until(pg, "document.body.innerText.includes('Where everything is')")
    for i in range(box.count()):
        name = box.nth(i).locator("b").inner_text()
        box.nth(i).click()
        moved = "!location.hash.startsWith('#more/Glossary') || document.body.classList.contains('open')"
        if name != "What each number means":
            until(pg, moved)
        pg.keyboard.press("Escape")
        pg.evaluate("location.hash = '#more/Glossary'")
        until(pg, "document.body.innerText.includes('Where everything is')")


@valued
def test_the_scale_runs_green_to_red_and_green_is_the_good_end_of_every_choice(next_page):
    """The sheet's own idea (Sam, 2027-01-01): green good, yellow middle, red bad. For ownership green is
    hardly owned; more boom is good, so its high end is the green one."""
    pg, _ = next_page

    def ends():
        line = pg.locator("#build [style*=linear-gradient]").first.evaluate(
            "(e) => e.style.background || e.style.backgroundImage"
        )
        return re.search(r"([\d.]+)deg", line)[1]

    assert ends() == "90"
    pg.get_by_role("button", name="ownership", exact=True).click()
    pg.get_by_text("boom", exact=True).first.click()
    until(pg, "document.body.innerText.includes('Rarely booms')")
    assert ends() == "270"


def _crowd(rows):
    for i, r in enumerate(rows):
        r.update({"CalPts": str(3 + i % 3), "vs Price": "0.5", "Salary": "4000"})
    rows[0].update({"CalPts": "20", "vs Price": "4"})


@pytest.mark.parametrize("next_page", [edit_rows(_crowd)], indirect=True)
def test_show_all_lists_everyone_projected_a_point_or_more(next_page):
    pg, _ = next_page
    shown = pg.locator(".rw[id^=r-]").count()
    more = pg.locator("#build button", has_text="Show all")
    assert more.count() > 0
    for _ in range(more.count()):
        more.first.click()
    many = pg.evaluate("window.dfsNext.week.board.players.filter((p) => p.c >= 1).length")
    assert shown < many
    until(pg, f"document.querySelectorAll('.rw[id^=r-]').length === {many}")
