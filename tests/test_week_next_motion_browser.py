"""The redesigned page's motion and its side-by-side panel, in both browsers."""

from __future__ import annotations

import pytest
from test_week_next_browser import _named_for_find, next_page, still, valued  # noqa: F401
from test_week_ui_browser import until

pytestmark = [pytest.mark.browser, pytest.mark.slow]

RUNNING = "document.getAnimations().filter((a) => a.playState === 'running').length"
named = pytest.mark.parametrize("next_page", [_named_for_find], indirect=True)
# every row on screen: where its bar starts, and the price line it starts from
BARS = """() => [...document.querySelectorAll('.rw[id^=r-]')]
  .filter((r) => r.getBoundingClientRect().top < innerHeight)
  .map((r) => r.querySelector('[data-mv=bar]').getBoundingClientRect())
  .filter((b) => b.width > 1).map((b) => [b.left, b.right])"""
LINES = """() => [...document.querySelectorAll('.pl')].map((l) => l.getBoundingClientRect())
  .filter((l) => l.height).map((l) => l.left + l.width / 2)"""
BLURRED = """[...document.querySelectorAll('body *')]
  .filter((e) => e.offsetHeight && (getComputedStyle(e).backdropFilter || 'none') !== 'none').length"""


@valued
def test_nothing_moves_while_nobody_touches_the_page(next_page):  # noqa: F811
    """What heated his Mac: something always animating, and a blur the browser redrew on every frame."""
    pg, _ = next_page
    still(pg)
    pg.wait_for_timeout(500)
    assert pg.evaluate(RUNNING) == 0
    assert pg.evaluate(BLURRED) == 0


@valued
def test_bars_stay_on_the_price_line_while_the_panel_opens(next_page):  # noqa: F811
    pg, _ = next_page
    still(pg)
    pg.locator(".rw button[aria-expanded]:visible").first.click()
    for _ in range(4):
        bars, lines = pg.evaluate(f"() => [({BARS})(), ({LINES})()]")
        assert bars and lines
        for left, right in bars:
            assert min(min(abs(left - x), abs(right - x)) for x in lines) < 4, (left, right, lines)
        pg.wait_for_timeout(50)
    still(pg)


@valued
def test_the_numbers_travel_with_their_bars(next_page):  # noqa: F811
    """They sat in an inline box, which ignores a transform, and jumped over the bars instead."""
    pg, _ = next_page
    assert pg.evaluate(
        "[...document.querySelectorAll('[data-mv]')].every((e) => getComputedStyle(e).display === 'block')"
    )


@valued
def test_a_hidden_header_link_fades_in_and_never_flies_across(next_page):  # noqa: F811
    pg, _ = next_page
    pg.locator(".rw button[aria-expanded]:visible").first.click()
    still(pg)
    assert not pg.locator("#old").is_visible()
    pg.keyboard.press("Escape")
    ask, old = (
        pg.evaluate(f"document.getElementById('{i}').getBoundingClientRect().x") for i in ("ask-open", "old")
    )
    assert old > ask


@named
def test_two_names_open_side_by_side_and_the_way_back_returns_there(next_page):  # noqa: F811
    pg, _ = next_page
    pg.fill("#q", "bijan vs gibbs")
    pg.keyboard.press("Enter")
    until(pg, "document.querySelector('#panel .vs')")
    panel = pg.locator("#panel")
    assert panel.locator(".vs-who .nml").all_inner_texts() == ["Robinson", "Gibbs"]
    assert "[object" not in panel.inner_text()
    assert {"Points", "Salary", "Cash own"} <= set(panel.locator(".vs-t").all_inner_texts())
    panel.locator(".vs-who .nml").first.click()
    until(pg, "document.querySelector('#panel h2').textContent.includes('Bijan')")
    pg.click("#back")
    until(pg, "document.querySelector('#panel .vs')")


@named
def test_pool_buttons_work_in_the_side_by_side_panel(next_page):  # noqa: F811
    pg, served = next_page
    pg.fill("#q", "bijan vs gibbs")
    pg.keyboard.press("Enter")
    button = pg.locator("#panel .vs-who .cg").nth(1)
    was = button.get_attribute("aria-pressed")
    button.click()
    until(pg, f"document.querySelectorAll('#panel .vs-who .cg')[1].getAttribute('aria-pressed') !== '{was}'")


@named
@pytest.mark.parametrize("said", ["dal vs phi", "rb vs wr", "cash or gpp", "bijan vs nobody"])
def test_what_is_not_two_players_is_never_compared(next_page, said):  # noqa: F811
    pg, _ = next_page
    pg.fill("#q", said)
    assert all(
        " and " not in t or "Side by side" not in t for t in pg.locator("#hits .hit").all_inner_texts()
    )
    assert "Side by side" not in pg.locator("#hits").inner_text()


@valued
def test_closing_the_panel_while_it_is_still_opening_carries_on_from_where_things_are(next_page):  # noqa: F811
    """An interrupted move used to start again from the old resting place: a jump, then a slide back."""
    pg, _ = next_page
    still(pg)
    jumps = pg.evaluate("""async () => {
      const wait = (ms) => new Promise((r) => setTimeout(r, ms)), x = (e) => e.getBoundingClientRect().left;
      const row = [...document.querySelectorAll('.rw[id^=r-]')].find((r) => x(r) > innerWidth / 3) ||
        document.querySelector('.rw[id^=r-]');
      const ask = document.getElementById('ask-open'), nums = row.querySelector('[data-mv=nums] span');
      const bar = row.querySelector('[data-mv=bar]'), off = () => [x(ask), x(nums) - x(row), x(bar) - x(row)];
      const out = [];
      document.querySelector('.rw button[aria-expanded]').click(); await wait(90);
      for (let i = 0; i < 3; i++) {
        const a = off();
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        const b = off(); out.push(a.map((v, j) => Math.abs(v - b[j]))); await wait(60);
        document.querySelector('.rw button[aria-expanded]').click(); await wait(60);
      }
      return out;
    }""")
    assert max(max(j) for j in jumps) < 12, jumps
    still(pg)


FREEZE = """async ([tab, name]) => {
  const seen = (kind) => [...document.querySelectorAll(`.rw[id^=${kind}-]`)].filter((r) => r.offsetParent);
  const says = (r) => r.querySelector('[data-mv=nums]').textContent + r.style.width;
  const box = (r, part) => r.querySelector(part).getBoundingClientRect();
  const old = Object.fromEntries(seen('r').map((r) => [r.id.slice(2), says(r)]));
  const cards = () => [...document.querySelectorAll('.card[id^=cd-]')].filter((c) => c.offsetParent)
    .map((c) => Math.round(c.getBoundingClientRect().left));
  const places = cards();
  [...document.querySelectorAll(tab)].find((b) => b.textContent.trim() === name).click();
  for (let i = 0; i < 5; i++) await Promise.resolve(); // the page redraws right after the press
  document.getAnimations().forEach((a) => { a.pause(); a.currentTime = 90; });
  return { places, cards: cards(),
    leaving: [...document.querySelectorAll('.ghosts .rw')].map(says), old: Object.values(old),
    parts: seen('r').filter((r) => +r.querySelector('[data-mv=bar2]').style.opacity)
      .map((r) => box(r, '[data-mv=bar2]').left - box(r, '[data-mv=bar]').right) };
}"""


@valued
def test_a_card_that_changes_column_never_slides_across_another(next_page):  # noqa: F811
    pg, _ = next_page
    still(pg)
    now = pg.evaluate(FREEZE, ["#sub .seg button", "Workload"])
    assert len(set(now["places"])) == 2 and set(now["cards"]) <= set(now["places"]), now["cards"]
    # carries and targets grow as one bar
    assert now["parts"] and all(abs(gap) < 1.5 for gap in now["parts"]), now["parts"]


@valued
def test_whoever_leaves_fades_out_as_he_was(next_page):  # noqa: F811
    pg, _ = next_page
    still(pg)
    now = pg.evaluate(FREEZE, ["#sub .seg button", "RB"])
    assert now["leaving"] and set(now["leaving"]) <= set(now["old"]), now["leaving"][:3]
    assert pg.evaluate("document.querySelectorAll('.ghosts .card').length") > 1  # his card goes with him
    pg.evaluate("document.getAnimations().forEach((a) => a.play())")
    until(pg, "!document.querySelector('.ghosts')")


@valued
def test_switching_back_leaves_nothing_of_the_other_view(next_page):  # noqa: F811
    """A card below the screen used to stay for good: pieces of Games behind Value."""
    pg, _ = next_page
    still(pg)
    cards = """[...document.querySelectorAll('.card[id^=cd-]')].filter((c) => c.offsetParent)
      .map((c) => c.id).sort().join()"""
    first = pg.evaluate(cards)
    for view in ("Games", "Value"):
        pg.evaluate(FREEZE, ["#sub .seg button", view])
        pg.evaluate("document.getAnimations().forEach((a) => a.finish())")
        pg.wait_for_timeout(350)
    assert pg.evaluate(cards) == first


@valued
def test_the_list_is_never_empty_when_he_presses_twice_quickly(next_page):  # noqa: F811
    pg, _ = next_page
    still(pg)
    pg.evaluate(FREEZE, ["#sub .seg button", "RB"])
    pg.evaluate(FREEZE, ["#sub .seg button", "All"])
    shown = pg.evaluate("""[...document.querySelectorAll('.rw[id^=r-]')].filter((r) => r.offsetParent)
      .map((r) => +getComputedStyle(r).opacity)""")
    assert shown and min(shown) == 1
