"""A save must not move anything a person can click (Sam's note: "saving…" pushed the Cash / GPP / Both / none
buttons left while his mouse stayed put, so the next click in a run of rows hit the wrong button).

On the served page and a fake sheet that answers slowly (a write takes about a second, as Google's do), each
kind of save indicator is read before the click and while the write is in flight: the control's buttons, the
pool square and the name beside it, the pool value text, a decision's buttons. Their left edge and width must
not change by a pixel. Then three rows are clicked in a row, and each gets the value that was clicked.

Skipped where an engine is not installed, as on CI. Nothing here touches a real sheet."""

from __future__ import annotations

import pytest

from tests.test_week_actions_browser import JOB, STATE, open_page
from tests.test_week_ui_browser import Served, until

pytestmark = [pytest.mark.browser, pytest.mark.slow]

pytest.importorskip("playwright.sync_api")

# left edge, top and width of every element a selector matches, the way a mouse would meet them
BOXES = """(sel) => [...document.querySelectorAll(sel)].map((n) => {
  const r = n.getBoundingClientRect(); return [Math.round(r.left * 10) / 10, Math.round(r.top * 10) / 10,
  Math.round(r.width * 10) / 10]; })"""


def moved(before, during):
    return [(a, b) for a, b in zip(before, during, strict=True) if a != b] or (
        [] if len(before) == len(during) else ["a different number of elements"]
    )


@pytest.fixture
def slow(tmp_path):
    s = Served(tmp_path, latency=0.4, job_script=JOB)
    yield s
    s.close()


def first_seg(pg, scope="#board"):
    return pg.evaluate(f"document.querySelector('{scope} .seg[data-id]:not(.saving)').dataset.id")


def test_the_segmented_control_does_not_move_while_it_saves(browser, slow):
    ctx, pg, errors = open_page(browser, slow, "#players")
    pid = first_seg(pg)
    seg = f'#board .seg[data-id="{pid}"]'
    row = f"#board tr:has({seg}) :is(td, th)"  # its whole row: the next column must not move either
    before_seg, before_row = pg.evaluate(BOXES, seg + " button"), pg.evaluate(BOXES, row)
    value = pg.evaluate(f"document.querySelector('{seg} button:not(.on)').dataset.v")
    pg.locator(f"{seg} button[data-v={value}]").first.click()
    until(pg, f"!!document.querySelector('{seg}.saving')")
    assert pg.evaluate(f"getComputedStyle(document.querySelector('{seg}'), '::after').position") == "absolute"
    assert moved(before_seg, pg.evaluate(BOXES, seg + " button")) == []
    assert moved(before_row, pg.evaluate(BOXES, row)) == []
    until(pg, f"!document.querySelector('{seg}.saving')", timeout_ms=20000)
    assert moved(before_seg, pg.evaluate(BOXES, seg + " button")) == []
    ctx.close()
    assert errors == []


def test_the_pool_square_the_name_and_the_popup_do_not_move_while_a_write_runs(browser, slow):
    ctx, pg, errors = open_page(browser, slow, "#everything")
    pid = pg.evaluate(
        "[...document.querySelectorAll('.pchip[data-id]')].find((c) => c.getClientRects().length).dataset.id"
    )
    chip = f'.pchip[data-id="{pid}"]'
    pg.locator(chip).first.click()
    until(pg, "!!document.querySelector('#pool-pop .seg')")
    near = f"{chip}, {chip} + *, #pool-pop, #pool-pop .seg button"  # the square, the name after it, the popup
    before = pg.evaluate(BOXES, near)
    value = pg.evaluate("document.querySelector('#pool-pop .seg button:not(.on)').dataset.v")
    pg.locator(f"#pool-pop .seg button[data-v={value}]").first.click()
    until(
        pg, f"document.querySelector('{chip}').textContent === '…' || !!document.querySelector('.seg.saving')"
    )
    assert moved(before, pg.evaluate(BOXES, near)) == []
    until(pg, "!window.dfsQueue.busy()", timeout_ms=20000)
    ctx.close()
    assert errors == []


def test_the_pool_value_text_keeps_its_width_while_it_saves(browser, slow):
    ctx, pg, errors = open_page(browser, slow, "#everything")
    pid = pg.evaluate(
        """(() => { for (const s of document.querySelectorAll('.poolval[data-id]')) {
          const id = s.dataset.id, q = CSS.escape(id);
          if (document.querySelector('.seg[data-id="' + q + '"]') && s.offsetParent) return id;
        } return null; })()"""
    )
    assert pid, "the fixture shows a pool value beside a control for the same player"
    q = pid.replace('"', '\\"')
    text, seg = f'.poolval[data-id="{q}"]', f'.seg[data-id="{q}"]'
    before = pg.evaluate(BOXES, text)
    shown = f"[...document.querySelectorAll('{seg}')].find((s) => s.offsetParent)"  # the one on the page now
    value = pg.evaluate(f"{shown}.querySelector('button:not(.on)').dataset.v")
    pg.evaluate(f"{shown}.querySelector('button[data-v={value}]').click()")
    until(pg, f"!!document.querySelector('{text}.saving')")
    assert pg.evaluate(f"document.querySelector('{text}').textContent") == value
    assert moved(before, pg.evaluate(BOXES, text)) == []
    until(pg, "!window.dfsQueue.busy()", timeout_ms=20000)
    assert moved(before, pg.evaluate(BOXES, text)) == []
    ctx.close()
    assert errors == []


def test_a_decision_button_keeps_its_label_and_its_neighbours_while_it_saves(browser, slow):
    ctx, pg, errors = open_page(browser, slow, "#everything")
    opt = pg.evaluate(
        """(() => { const b = [...document.querySelectorAll('.dec button.opt')]
          .find((x) => x.dataset.opt !== 'pivot' && x.offsetParent);
          return b && [b.dataset.key, b.dataset.opt]; })()"""
    )
    assert opt
    key, value = opt
    sel = f'.dec button.opt[data-key="{key}"][data-opt="{value}"]'
    row = f".dec:has({sel}) button"
    before, label = pg.evaluate(BOXES, row), pg.evaluate(f"document.querySelector({sel!r}).textContent")
    pg.locator(sel).first.click()
    st = pg.evaluate(STATE, sel)
    assert st["disabled"] and st["working"] and st["spin"] and st["text"] == label
    assert moved(before, pg.evaluate(BOXES, row)) == []
    until(pg, f"!document.querySelector({sel!r}).classList.contains('working')", timeout_ms=20000)
    assert pg.evaluate(f"document.querySelector({sel!r}).textContent") == label
    assert moved(before, pg.evaluate(BOXES, row)) == []
    ctx.close()
    assert errors == []


def test_three_rows_clicked_in_a_row_each_get_the_value_clicked(browser, slow):
    ctx, pg, errors = open_page(browser, slow, "#players")
    ids = pg.evaluate(
        "[...new Set([...document.querySelectorAll('#board .seg[data-id]')].map(s => s.dataset.id))]"
    )[:3]
    assert len(ids) == 3
    want = {ids[0]: "Cash", ids[1]: "GPP", ids[2]: "Both"}
    for pid, v in want.items():
        # aim at the button where the row stood before any click: if a save moved it, this lands elsewhere
        pg.locator(f'#board .seg[data-id="{pid}"] button[data-v={v}]').first.click()
        pg.wait_for_timeout(60)
    until(pg, "!window.dfsQueue.busy() && !document.querySelector('.seg.saving')", timeout_ms=30000)
    names = {r["Id"]: r["Name"] for r in slow.rows}
    assert {pid: slow.pool(names[pid]) for pid in want} == want
    for pid, v in want.items():
        assert (
            pg.evaluate(f"document.querySelector('#board .seg[data-id=\"{pid}\"] button.on')?.dataset.v") == v
        )
    ctx.close()
    assert errors == []
