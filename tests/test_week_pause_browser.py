"""Expert review item 15 (U6, U7), in a real browser on a fake sheet: after pool clicks the page draws its
sections again only once Sam pauses (an added row stays where it is, greyed); Play / Fade records at once and
leaves one "Rebuild cash" button instead of starting a rebuild each time; a click made while a command is
writing is kept and lands when it ends. Skipped where an engine is not installed, as on CI."""

from __future__ import annotations

import contextlib

import pytest

from dfs import run_lock, week_server
from dfs import sheet_suggested as ss
from tests.test_week_ui_browser import EDGE, Served, until

pytestmark = [pytest.mark.browser, pytest.mark.slow]

pytest.importorskip("playwright.sync_api")

BAR = "(document.querySelector('#cashbar:not([hidden])') || {innerText: ''}).innerText"
OPTS = """[...new Set([...document.querySelectorAll('.dec button.opt[data-opt="play"]')]
  .filter((b) => !b.disabled).map((b) => b.dataset.key))]"""


@contextlib.contextmanager
def opened(browser, tmp_path, **kw):
    s = Served(tmp_path, **kw)
    ctx = browser.new_context(viewport={"width": 1190, "height": 900})
    pg = ctx.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    draws: list[str] = []
    pg.on("request", lambda r: draws.append(r.url) if "fragment=1" in r.url else None)
    try:
        pg.goto(s.url + "#everything")
        until(pg, "!!(window.dfsPool && window.dfsLive && document.querySelector('#cashbar'))")
        yield s, pg, draws
        assert errors == []
    finally:
        ctx.close()
        s.close()


def idle(pg):
    until(pg, "!window.dfsQueue.busy() && !window.dfsLive.refreshing()", timeout_ms=20000)


def rules(s) -> str:
    """Always use, as the fake sheet holds it."""
    return next(
        (str(s.sheet.get(ss.TAB, r, c)) for r in range(2, 8) for c in range(1, 4)
         if str(s.sheet.get(ss.TAB, r, 0)) == "Always use" and s.sheet.get(ss.TAB, r, c)),
        "",
    )  # fmt: skip


def test_pool_clicks_draw_the_page_again_only_once_you_pause(browser, tmp_path):
    with opened(browser, tmp_path) as (s, pg, draws):
        ids = pg.evaluate(
            "[...document.querySelectorAll('table.likes tr[data-id]')].map((r) => r.dataset.id).slice(0, 2)"
        )
        assert ids
        before = pg.evaluate("document.querySelector('table.likes').innerHTML.length")
        for pid in ids:
            pg.evaluate(f"window.dfsPool.request([{{id: {pid!r}, value: 'Both'}}])")
            until(pg, f"window.dfsPool.get({pid!r}) === 'Both' && !window.dfsQueue.busy()")
        name = next(r["Name"] for r in s.rows if r["Id"] == ids[0])
        assert s.pool(name) == "Both"  # written at once
        pg.wait_for_timeout(400)
        assert draws == [] and before and pg.evaluate("window.dfsLive.pausing()")
        row = f"document.querySelector('table.likes tr[data-id=\"{ids[0]}\"]')"
        assert pg.evaluate(f"!!{row}")  # still in his place...
        assert pg.evaluate(f"getComputedStyle({row}.querySelector('td.who')).opacity") == "0.45"  # ...greyed
        # a command ending waits for the pause too
        pg.evaluate("window.dfsLive.refresh()")
        pg.wait_for_timeout(200)
        assert draws == []
        # each click starts the wait again; then one draw, and he leaves the list
        pg.evaluate("window.dfsLive.setPause(500)")
        third = pg.evaluate("document.querySelector('#board .seg[data-id]').dataset.id")
        pg.evaluate(f"window.dfsPool.request([{{id: {third!r}, value: 'GPP'}}])")
        until(pg, f"!{row}")
        idle(pg)
        assert len(draws) == 1 and not pg.evaluate("window.dfsLive.pausing()")


def test_the_real_pause_is_twenty_seconds():
    from dfs import week_live

    assert "const POOL_PAUSE = 20000;" in week_live.JS


def test_going_to_another_view_draws_the_new_pool_at_once(browser, tmp_path):
    with opened(browser, tmp_path) as (_, pg, draws):
        pid = pg.evaluate("document.querySelector('#board .seg[data-id]').dataset.id")
        pg.evaluate(f"window.dfsPool.request([{{id: {pid!r}, value: 'GPP'}}])")
        until(pg, f"window.dfsPool.get({pid!r}) === 'GPP' && !window.dfsQueue.busy()")
        assert draws == []
        pg.evaluate("window.dfsViews.show('lock')")
        for _ in range(60):
            if draws:
                break
            pg.wait_for_timeout(50)
        idle(pg)
        assert len(draws) == 1


def test_two_quick_choices_both_land_and_one_button_rebuilds_cash(browser, tmp_path):
    with opened(browser, tmp_path, latency=0.1, job_script="sleep 1; echo Built the cash lineup") as (
        s,
        pg,
        _,
    ):
        keys = pg.evaluate(OPTS)
        assert len(keys) >= 2, "the fixture has two chalk players to play or fade"
        assert pg.evaluate(BAR) == ""
        for k in keys[:2]:  # the second while the first is still being written
            pg.locator(f'.dec button.opt[data-key="{k}"][data-opt="play"]:visible').first.click()
        until(pg, f"({BAR}).includes('2 cash choices not in your cash lineups yet')", timeout_ms=20000)
        idle(pg)
        assert rules(s).count("cash:") == 2, rules(s)
        assert pg.locator(".toast.bad").count() == 0
        assert s.server.ctx.jobs.current is None  # nothing was rebuilt by itself
        # taking one back leaves one to rebuild
        pg.locator(f'.dec button.undo[data-key="{keys[0]}"]:visible').first.click()
        until(pg, f"({BAR}).includes('1 cash choice not in your cash lineups yet')", timeout_ms=20000)
        idle(pg)
        assert pg.locator("#cashbar button").count() == 1
        # it is there after a reload
        pg.reload()
        until(pg, f"({BAR}).includes('1 cash choice not')")
        pg.locator("#cashbar button").click()
        until(pg, f"({BAR}).includes('Rebuilding your cash lineups')")
        until(pg, f"({BAR}).includes('Cash lineups rebuilt')", timeout_ms=20000)
        job = s.server.ctx.jobs.current
        assert job.argv[:2] == ["lineups", "suggest"] and "--iterate" in job.argv and "cash" in job.argv
        assert pg.locator("#cashbar button").count() == 0


def test_a_rebuild_that_fails_keeps_the_choice_and_its_button(browser, tmp_path):
    with opened(browser, tmp_path, job_script="echo no slate synced; exit 1") as (_, pg, _d):
        key = pg.evaluate(OPTS)[0]
        pg.locator(f'.dec button.opt[data-key="{key}"][data-opt="fade"]:visible').first.click()
        until(pg, f"({BAR}).includes('1 cash choice')")
        idle(pg)
        pg.locator("#cashbar button").click()
        until(pg, f"({BAR}).includes('did not finish: no slate synced')", timeout_ms=20000)
        assert "1 cash choice not in your cash lineups yet" in pg.evaluate(BAR)
        assert pg.locator("#cashbar button").count() == 1


def test_clicks_during_a_rebuild_are_kept_and_land_when_it_ends(browser, tmp_path):
    with opened(browser, tmp_path) as (s, pg, _):
        held = [True]
        free = s.server.ctx.edits.lock

        @contextlib.contextmanager
        def lock():
            if held[0]:
                raise run_lock.LockHeld(None)
            with free():
                yield

        s.server.ctx.edits.lock = lock
        key = pg.evaluate(OPTS)[0]
        pid = pg.evaluate("document.querySelector('#board .seg[data-id]').dataset.id")
        pg.locator(f'.dec button.opt[data-key="{key}"][data-opt="play"]:visible').first.click()
        pg.evaluate(f"window.dfsPool.request([{{id: {pid!r}, value: 'GPP'}}])")
        until(pg, "[...document.querySelectorAll('.toast')].some((t) => t.textContent.includes('is kept'))")
        pg.wait_for_timeout(1800)  # tried again and still refused: still waiting, nothing written or lost
        assert rules(s) == "" and pg.evaluate(f"window.dfsPool.saving({pid!r})")
        assert pg.locator(".toast.bad").count() == 0
        held[0] = False
        until(
            pg, f"!window.dfsPool.saving({pid!r}) && window.dfsPool.get({pid!r}) === 'GPP'", timeout_ms=20000
        )
        assert rules(s).startswith("cash: ")
        name = next(r["Name"] for r in s.rows if r["Id"] == pid)
        assert s.pool(name) == "GPP"


def test_a_write_refused_for_the_lock_says_so_to_the_page(tmp_path):
    s = Served(tmp_path)
    try:

        @contextlib.contextmanager
        def lock():
            raise run_lock.LockHeld(None)
            yield

        s.server.ctx.edits.lock = lock
        one = [{"id": s.rows[0]["Id"], "value": "GPP", "was": ""}]
        with pytest.raises(week_server.HttpError) as err:
            week_server.sheet_write(s.server.ctx, lambda edits, inp: edits.set_pool(one))
        assert err.value.status == 409 and err.value.extra == {"locked": True}
        assert s.sheet.get(EDGE, 2, 0) in ("", None)
    finally:
        s.close()
