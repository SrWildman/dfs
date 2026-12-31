"""Sam's note (2026-12-12): "I'd love to be able to filter all my visualizations and compare only the
people in my pool." One control in the header (All players | My pool | Cash pool | GPP pool) that every
chart and player list follows, live, remembered per browser and in the URL.

Each mode is set in a real browser (Chromium and Firefox) and every chart's points and every list's rows are
compared with exactly the pooled ids that match: a Both player is in the Cash pool and in the GPP pool, the
labelled dots and each "top N" are the best of the filtered set, a chart with nobody left says so, and a
player's pool tag toggled on the page moves him in or out with no reload.

Skipped where an engine is not installed, as on CI. Nothing here touches a real sheet."""

from __future__ import annotations

import json
import time

import pytest

from tests.test_week_plays import write_csv
from tests.test_week_ui_browser import EDGE, Served, _usage_files, until

pytestmark = [pytest.mark.browser, pytest.mark.slow]

pytest.importorskip("playwright.sync_api")

TAGS = {"all": None, "mine": {"Cash", "GPP", "Both"}, "cash": {"Cash", "Both"}, "gpp": {"GPP", "Both"}}
WORD = {"mine": "your pool", "cash": "your cash pool", "gpp": "your GPP pool"}

# ids of the nodes matching `sel` that are on screen (a hidden ancestor, a closed fold or `pf-off` count out)
VISIBLE = """(sel) => [...document.querySelectorAll(sel)]
  .filter((n) => n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden')
  .map((n) => n.dataset.id)"""
EVERY = "(sel) => [...document.querySelectorAll(sel)].map((n) => n.dataset.id)"
IDLE = "!window.dfsQueue.busy() && !window.dfsLive.refreshing()"


def eventually(fn, timeout_ms: int = 6000):
    """Poll an assertion: the page redraws on the next animation frame after a click."""
    end = time.monotonic() + timeout_ms / 1000
    while True:
        try:
            return fn()
        except AssertionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.05)


def ensure(condition, message: str = ""):
    assert condition, message


@pytest.fixture
def pooled(tmp_path):
    """A slate where every fourth player is Cash, GPP, Both or nothing (QB, RB, WR, TE and DST alike)."""
    s = Served(tmp_path, extra_players=48)
    _usage_files(s, tmp_path)
    # the sources disagree with CalPts, higher for some and lower for others, by more than any top five holds
    for i, r in enumerate(s.rows):
        cal = float(r["CalPts"])
        scale = (0.6 + (i % 7) * 0.05) if i % 2 else (1.2 + (i % 5) * 0.05)
        r["ProjPts"], r["SleeperPts"], r["EspnPts"] = (str(round(cal * scale, 1)) for _ in range(3))
    write_csv(tmp_path / "data" / "current" / "edge.csv", s.rows)
    s.tags = {}
    for i, r in enumerate(s.rows):
        tag = ("Cash", "GPP", "Both", "")[i % 4]
        if tag:
            s.sheet.put(EDGE, s.row_of(r["Name"]), 0, tag)
            s.tags[r["Id"]] = tag
    yield s
    s.close()


def want(s, mode: str) -> set[str]:
    allowed = TAGS[mode]
    return {i for i, t in s.tags.items() if allowed is None or t in allowed}


def open_page(browser, s, query: str = "", width: int = 1440):
    ctx = browser.new_context(viewport={"width": width, "height": 1000})
    pg = ctx.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(s.url + query + "#everything")
    until(pg, "!!(window.dfsPool && window.dfsLive && window.dfsPoolFilter && window.dfsData)")
    until(pg, "!!document.querySelector('#uv-table table')")
    pg.wait_for_timeout(300)
    return ctx, pg, errors


def choose(pg, mode: str):
    pg.click(f".poolf button[data-pool={mode}]")
    until(pg, f"document.body.dataset.pool === '{mode}'")


def chart_ids(pg, key: str) -> set[str]:
    spec = (json.loads(pg.evaluate("document.getElementById('chart-data').textContent")) or {}).get(key)
    return {p["id"] for p in spec["points"]} if spec else set()


def check_board(pg, s, mode):
    every = set(pg.evaluate(EVERY, "#board tr[data-id]"))
    shown = set(pg.evaluate(VISIBLE, "#board tr[data-id]"))
    if mode == "all":
        assert shown == set(pg.evaluate(EVERY, "#board tr[data-id]:not(.more)"))
    else:
        # the board's own top 3 per role is not a cut here: his pooled players are all shown, "more" rows too
        assert shown == want(s, mode) & every, mode
        assert not pg.evaluate(VISIBLE, "#board button.showmore")


def check_charts(pg, s, mode):
    for key in ("value", "leverage"):
        ids = chart_ids(pg, key)
        if not ids:
            continue
        dots = set(pg.evaluate(VISIBLE, f"#{key}-map circle[data-id]"))
        labels = pg.evaluate(VISIBLE, f"#{key}-map text.lbl[data-id]")
        if mode == "all":
            assert dots == ids
            continue
        exp = ids & want(s, mode)
        assert dots == exp, (key, mode)
        assert set(labels) <= exp  # the named dots are the best of HIS players
        if exp:
            assert labels
        else:
            assert pg.locator(f"#{key}-map .pf-empty").is_visible()
            assert pg.locator(f"#{key}-map .pf-empty").inner_text() == f"Nobody in {WORD[mode]} here."


def check_viewer(pg, s, mode):
    """The full-screen viewer draws the same points the filter keeps."""
    ids = chart_ids(pg, "value")
    exp = ids if mode == "all" else ids & want(s, mode)
    pg.click("#value-map button.expand")
    until(pg, "!document.getElementById('viewer').hidden")
    pg.wait_for_timeout(250)
    got = set(
        pg.evaluate("[...document.querySelectorAll('#viewer circle[data-vid]')].map((n) => n.dataset.vid)")
    )
    assert got == exp  # (the whole slate fits the window here)
    pg.keyboard.press("Escape")
    until(pg, "document.getElementById('viewer').hidden")


def check_explorer(pg, s, mode):
    pg.click("#explorer [data-show=all]")
    pg.click("#explorer [data-per=all]")
    pg.click("#ex-lenses button[data-lens=projections]")
    every = set(pg.evaluate("window.dfsData.D.ids"))
    rows = set(pg.evaluate(VISIBLE, "#ex-table tbody tr[data-id]"))
    assert rows == (every if mode == "all" else every & want(s, mode)), mode
    pg.click("#ex-lenses button[data-lens=value]")
    dots = set(pg.evaluate(VISIBLE, "#ex-chart circle[data-id]"))
    assert dots <= (every if mode == "all" else want(s, mode))
    assert not pg.locator("#ex-pool").count()  # one pool filter on the page: the header's


def check_model(pg, s, mode):
    pg.evaluate("document.querySelector('.mvs-all').open = true")
    every = set(pg.evaluate(EVERY, "#mvs-all tr[data-id]"))
    assert every
    shown = set(pg.evaluate(VISIBLE, "#mvs-all tr[data-id]"))
    if mode != "all":
        assert shown == every & want(s, mode), mode
    # each disagreements table shows its top five of whoever passes, from the longer list behind it
    tables = pg.evaluate(
        "[...document.querySelectorAll('#model-card table.dis')].map((t) => "
        "[...t.querySelectorAll('tr[data-id]')].map((r) => [r.dataset.id, r.getClientRects().length > 0]))"
    )
    assert tables
    for rows in tables:
        passing = [i for i, _ in rows if mode == "all" or i in want(s, mode)]
        assert [i for i, vis in rows if vis] == passing[:5], mode
    # the plays calls: the same rule, by the name's own id
    calls = pg.evaluate(
        "[...document.querySelectorAll('#model-card table.calls')].map((t) => "
        "[...t.tBodies[0].rows].map((r) => { const a = r.querySelector('a.pl'); "
        "return [a ? a.dataset.id : '', r.getClientRects().length > 0]; }))"
    )
    assert calls
    for rows in calls:
        passing = [i for i, _ in rows if mode == "all" or i in want(s, mode)]
        assert [i for i, vis in rows if vis] == passing[:12], mode


def check_games(pg, s, mode):
    games = json.loads(pg.evaluate("document.getElementById('game-data').textContent"))
    pids = {k: {p["id"] for t in g["teams"].values() for _, ps in t for p in ps} for k, g in games.items()}
    cards = pg.evaluate(
        "[...document.querySelectorAll('#games .game[data-game]')]"
        ".filter((n) => n.getClientRects().length > 0).map((n) => n.dataset.game)"
    )
    exp = [k for k, ids in pids.items() if mode == "all" or ids & want(s, mode)]
    assert sorted(cards) == sorted(exp), mode
    if exp:
        pg.click(f'#games .game[data-game="{exp[0]}"]')
        until(pg, "!!document.querySelector('#gameview tr[data-id]')")
        shown = set(pg.evaluate(VISIBLE, "#gameview tr[data-id]"))
        assert shown == (pids[exp[0]] if mode == "all" else pids[exp[0]] & want(s, mode)), mode
        pg.keyboard.press("Escape")
        until(pg, "document.getElementById('gameview').hidden")


def check_usage(pg, s, mode):
    pg.click('#uv-pos button[data-v="WR"]')
    on_usage = set(json.loads(pg.evaluate("document.getElementById('usage-data').textContent"))["players"])
    priced = set(
        pg.evaluate("window.dfsData.D.ids")
    )  # (the view lists the Explorer's players: an OUT one is not)
    wrs = {r["Id"] for r in s.rows if r["Position"] == "WR"} & on_usage & priced
    exp = wrs if mode == "all" else wrs & want(s, mode)
    assert len(wrs) > 15  # more than a top 15 holds
    pg.select_option("#uv-show", "999")
    assert set(pg.evaluate(VISIBLE, "#uv-table tr[data-id]")) == exp, mode
    assert set(pg.evaluate(VISIBLE, "#uv-charts circle[data-id]")) <= exp
    # the top 15 is the top 15 of whoever passes: as many as there are, up to 15, never fewer
    pg.select_option("#uv-show", "15")
    top = pg.evaluate(VISIBLE, "#uv-table tr[data-id]")
    assert set(top) <= exp and len(top) == min(15, len(exp)), mode


@pytest.mark.parametrize("mode", ["mine", "cash", "gpp", "all"])
def test_every_chart_and_list_shows_exactly_the_pooled_players_the_filter_names(browser, pooled, mode):
    ctx, pg, errors = open_page(browser, pooled)
    # a Both player is in the Cash pool and the GPP pool, a Cash one only in the Cash pool
    both = next(i for i, t in pooled.tags.items() if t == "Both")
    assert both in want(pooled, "cash") and both in want(pooled, "gpp")
    if mode != "all":
        choose(pg, "gpp" if mode == "mine" else "mine")  # the filter follows every change, not only the first
        choose(pg, mode)
    for check in (
        check_board,
        check_charts,
        check_viewer,
        check_explorer,
        check_model,
        check_games,
        check_usage,
    ):
        eventually(lambda check=check: check(pg, pooled, mode))
    ctx.close()
    assert errors == []


def test_a_chart_with_nobody_left_says_so(browser, tmp_path):
    s = Served(tmp_path)
    _usage_files(s, tmp_path)
    ctx, pg, errors = open_page(browser, s)
    choose(pg, "gpp")
    eventually(lambda: ensure(pg.locator("#value-map .pf-empty").count() == 1, "no note yet"))
    assert pg.locator("#value-map .pf-empty").inner_text() == "Nobody in your GPP pool here."
    assert pg.locator("#board .pf-empty").inner_text() == "Nobody in your GPP pool here."
    assert pg.locator("#ex-count").inner_text() == "Nobody in your GPP pool here."
    assert not pg.evaluate(VISIBLE, "#board tr[data-id]")
    ctx.close()
    s.close()
    assert errors == []


def test_a_pool_click_moves_a_player_in_or_out_without_a_reload(browser, pooled):
    ctx, pg, errors = open_page(browser, pooled)
    pg.evaluate("window.__same_page = 1")
    choose(pg, "gpp")
    board = set(pg.evaluate(EVERY, "#board tr[data-id]"))
    x = sorted(i for i, t in pooled.tags.items() if t == "GPP" and i in board)[0]
    assert x in pg.evaluate(VISIBLE, "#board tr[data-id]")
    # none: he leaves the board, the Explorer and every chart at once
    pg.locator(f'#board .seg[data-id="{x}"] button[data-v=""]').click()
    eventually(lambda: ensure(x not in pg.evaluate(VISIBLE, "#board tr[data-id]"), "still on the board"))
    assert x not in pg.evaluate(VISIBLE, "#ex-table tbody tr[data-id]")
    assert x not in pg.evaluate(VISIBLE, "#value-map circle[data-id]")
    until(pg, IDLE)
    pg.wait_for_timeout(300)
    assert x not in pg.evaluate(VISIBLE, "#board tr[data-id]")  # the sheet's read-back agrees
    # a player not in the pool at all comes in when he is made GPP, and a Both player is in the cash pool too
    other = next(i for i in sorted(board) if i not in pooled.tags)
    pg.evaluate("(id) => window.dfsPool.request([{id, value: 'GPP'}], 'test')", other)
    eventually(lambda: ensure(other in pg.evaluate(VISIBLE, "#board tr[data-id]"), "not in"))
    assert other in pg.evaluate(VISIBLE, "#ex-table tbody tr[data-id]")
    until(pg, IDLE)
    choose(pg, "cash")
    eventually(
        lambda: ensure(other not in pg.evaluate(VISIBLE, "#board tr[data-id]"), "still in the cash pool")
    )
    pg.evaluate("(id) => window.dfsPool.request([{id, value: 'Both'}], 'test')", other)
    eventually(
        lambda: ensure(other in pg.evaluate(VISIBLE, "#board tr[data-id]"), "Both is in the cash pool")
    )
    until(pg, IDLE)
    assert pg.evaluate("window.__same_page") == 1  # no reload happened
    assert pooled.pool(next(r["Name"] for r in pooled.rows if r["Id"] == other)) == "Both"
    ctx.close()
    assert errors == []


def test_the_choice_is_remembered_in_the_url_and_in_the_browser(browser, pooled):
    ctx, pg, errors = open_page(browser, pooled, query="&pool=gpp")
    assert pg.evaluate("document.body.dataset.pool") == "gpp"  # a link opens the same view
    assert pg.locator(".poolf button[data-pool=gpp]").get_attribute("aria-pressed") == "true"
    assert "pool=gpp" in pg.url
    choose(pg, "mine")
    assert "pool=mine" in pg.url
    pg.goto(pooled.url + "#everything")  # no ?pool: the browser remembers the last choice
    until(pg, "!!window.dfsPoolFilter")
    assert pg.evaluate("document.body.dataset.pool") == "mine"
    choose(pg, "all")
    assert "pool=" not in pg.url
    pg.goto(pooled.url + "#everything")
    until(pg, "!!window.dfsPoolFilter")
    assert pg.evaluate("document.body.dataset.pool") == "all"  # the default
    ctx.close()
    # a fresh browser with nothing remembered opens on All players
    ctx2 = browser.new_context(viewport={"width": 1440, "height": 1000})
    pg2 = ctx2.new_page()
    pg2.goto(pooled.url + "#everything")
    until(pg2, "!!window.dfsPoolFilter")
    assert pg2.evaluate("document.body.dataset.pool") == "all"
    ctx2.close()
    assert errors == []


def test_best_plays_show_more_is_kept_and_the_filter_shows_every_pooled_player(browser, pooled):
    """The grid shows three a cell, Show more adds the rest and survives a reload; with a pool filter on it is
    the pooled players, top three or not; the square on a name adds him."""
    s = pooled
    ctx, pg, errors = open_page(browser, s)
    pg.click('#views a[data-view="best"]')
    until(pg, "window.dfsViews.current() === 'best'")
    three = pg.evaluate(VISIBLE, "#plays .bp")
    everyone = set(pg.evaluate(EVERY, "#plays .bp"))
    assert 0 < len(three) < len(everyone)
    pg.click("#plays .bpmore")
    assert len(pg.evaluate(VISIBLE, "#plays .bp")) > len(three)
    pg.reload()
    until(pg, "!!(window.dfsViews && window.dfsPool)")
    eventually(lambda: ensure(len(pg.evaluate(VISIBLE, "#plays .bp")) > len(three)))
    pg.click("#plays .bpmore")
    assert pg.evaluate(VISIBLE, "#plays .bp") == three
    choose(pg, "gpp")
    eventually(
        lambda: ensure(set(pg.evaluate(VISIBLE, "#plays .bp")) == everyone & want(s, "gpp"), "the GPP pool")
    )
    choose(pg, "all")
    eventually(lambda: ensure(pg.evaluate(VISIBLE, "#plays .bp") == three))
    new = next(i for i in three if i not in s.tags)
    pg.click(f'#plays .pchip[data-id="{new}"]')
    pg.click('#pool-pop button[data-v="Both"]')
    until(pg, IDLE)
    row = next(r for r in s.rows if r["Id"] == new)
    assert s.sheet.get(EDGE, s.row_of(row["Name"]), 0) == "Both"
    ctx.close()
    assert errors == []
