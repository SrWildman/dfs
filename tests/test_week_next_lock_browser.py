"""The new page's Lock view in Chromium and Firefox: a swap is a plan until the sheet has it, and nothing
on the list is a dead end. A fake sheet: nothing here reads or writes a real one."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from test_week_page import write_csv
from test_week_ui_browser import Served, until

from dfs import lock_state

pytestmark = [pytest.mark.browser, pytest.mark.slow]
SLOTS = ("QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "DST")


def nine(rows):
    """A legal nine from the slate, in slot order, healthy players first."""
    out = []
    for slot in SLOTS:
        fits = ("RB", "WR", "TE") if slot == "FLEX" else (slot,)
        out.append(next(r["Name"] for r in rows if r["Position"] in fits and r["Name"] not in out))
    return out


def type_lineups(served, *lineups):
    """What the Lineups tab holds, as the last sync read it: (label, mark, names)."""
    folder = served.tmp_path / "data" / "week" / "inputs"
    folder.mkdir(parents=True, exist_ok=True)
    found = [{"label": a, "marker": m, "names": names} for a, m, names in lineups]
    path = folder / "2026-wk09-sheet_lineups.json"
    path.write_text(json.dumps({"lineups": found, "saved_at": "2026-11-07T12:00:00+00:00"}))
    served.server.ctx.edits._lineups = lambda: found  # and as the page reads it now


@pytest.fixture
def lock_page(browser, tmp_path, request):
    served = Served(tmp_path)
    setup = getattr(request, "param", lambda s: type_lineups(s, ("L1", "Cash", nine(s.rows))))
    after = setup(served) or -3  # hours after the slate's first game: before it, unless a test says otherwise
    first = lock_state.kickoffs(served.rows)[0]
    served.server.ctx.now = lambda: first + timedelta(hours=after)
    pg = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(served.url.replace("/old?t=", "/?t=") + "#lock")
    until(pg, "!!document.querySelector('#lock section')")
    yield pg, served
    pg.context.close()
    served.close()
    assert errors == []


def reread(pg):
    pg.locator('#lock button:text-is("Check the sheet")').click()
    until(pg, "!document.querySelector('[aria-label=\"Planned swaps\"]')")


def test_a_swap_is_a_plan_kept_over_a_reload_and_checked_off_when_the_sheet_has_it(lock_page):
    pg, served = lock_page
    names = nine(served.rows)
    pg.locator("#lock .cell").nth(3).click()  # a receiver
    pg.locator('#panel button:text-is("See who fits instead")').click()
    option = pg.locator('#lock .opt[aria-label^="Swap in"]').first
    into = option.get_attribute("aria-label").removeprefix("Swap in ")
    option.click()
    assert "Not on your Lineups tab yet" in pg.locator("#lock").inner_text()
    pg.reload()
    until(pg, "!!document.querySelector('[aria-label=\"Planned swaps\"]')")
    assert served.sheet.writes == []  # the sheet is his to change
    type_lineups(served, ("L1", "Cash", [into if n == names[3] else n for n in names]))
    reread(pg)
    assert pg.locator('[aria-label="Planned swaps"]').count() == 0
    assert "L1: your swap is on the sheet" in pg.locator("#toast").inner_text()


def test_only_a_change_where_he_planned_a_swap_drops_it_and_says_so(lock_page):
    pg, served = lock_page
    names = nine(served.rows)
    pg.locator("#lock .cell").nth(3).click()
    pg.locator('#panel button:text-is("Take him out")').click()
    assert "L1 Cash needs a WR" in pg.locator("#lock").inner_text()
    type_lineups(served, ("L1", "Cash", [names[0], "Somebody Else", *names[2:]]))
    again(pg)
    assert pg.locator('[aria-label="Planned swaps"]').count() == 1  # another spot: his plan stands
    type_lineups(served, ("L1", "Cash", [*names[:3], "Somebody Else", *names[4:]]))
    reread(pg)
    assert "changed on your sheet where you had planned a swap" in pg.locator("#toast").inner_text()


def test_a_sheet_that_could_not_be_read_once_never_costs_him_a_plan(lock_page):
    pg, served = lock_page
    names = nine(served.rows)
    pg.locator("#lock .cell").nth(3).click()
    pg.locator('#panel button:text-is("Take him out")').click()
    type_lineups(served, ("L1", "Cash", [names[0], "Somebody Else", *names[2:]]))  # an older sync's lineup
    served.server.ctx.edits._lineups = lambda: None
    pg.locator('#lock button:text-is("Check the sheet")').click()
    until(pg, "window.dfsNext.week.lock.live === false")
    assert pg.locator('[aria-label="Planned swaps"]').count() == 1
    type_lineups(served, ("L1", "Cash", names))
    pg.locator('#lock button:text-is("Check the sheet")').click()
    until(pg, "window.dfsNext.week.lock.live === true")
    assert pg.locator('[aria-label="Planned swaps"]').count() == 1
    assert "L1 Cash needs a WR" in pg.locator("#lock").inner_text()


def _choices(served):
    """One receiver to replace and a salary cap with $1,000 to spare; of the better ones only one can play."""
    names = nine(served.rows)
    for r in served.rows:
        if r["Name"] in names:
            r["Salary"] = "5000" if r["Name"] == names[3] else "5500"
    new = {"Wr Extra0": ("6100", "30"), "Wr Extra1": ("6000", "29"), "Wr Extra2": ("4000", "28")}
    new["Wr Extra3"] = ("4000", "27")
    for r in served.rows:
        if r["Name"] in new:
            r["Salary"], r["CalPts"] = new[r["Name"]]
        r["Avail"] = "Q" if r["Name"] == "Wr Extra2" else ""
        r["GameStart"] = "2026-11-08T21:25:00Z"
        if r["Name"] == "Wr Extra3":
            r.update({"Team": "SEA", "Opp": "LAR", "GameStart": "2026-11-08T18:00:00Z"})
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)
    type_lineups(served, ("L1", "Cash", names))
    return 1


@pytest.mark.parametrize("lock_page", [_choices], indirect=True)
def test_who_fits_is_under_the_cap_healthy_and_has_not_started(lock_page):
    pg, served = lock_page
    pg.locator("#lock .cell").nth(3).click()
    pg.locator('#panel button:text-is("See who fits instead")').click()
    found = pg.locator('#lock .opt[aria-label^="Swap in"]')
    names = [b.get_attribute("aria-label").removeprefix("Swap in ") for b in found.all()]
    assert names[0] == "Wr Extra1"  # $6,000 to the dollar; $6,100 is over
    assert not {"Wr Extra0", "Wr Extra2", "Wr Extra3"} & set(names)
    said = found.first.inner_text()
    gain = 29 - float(next(r for r in served.rows if r["Name"] == nine(served.rows)[3])["CalPts"])
    assert f"+{gain:.1f}" in said


def _sunday(after):
    def setup(served):
        names = nine(served.rows)
        for r in served.rows:
            late = r["Name"] in (names[3], "Wr Extra0")
            r["GameStart"] = "2026-11-08T21:25:00Z" if late else "2026-11-08T18:00:00Z"
            if late:
                r.update({"Team": "SEA", "Opp": "LAR"})
            if r["Name"] == names[1]:
                r["Avail"] = "D"
            if r["Name"] == "Wr Extra1":
                r["CashOwn"] = "0.63"
        write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)
        type_lineups(served, ("L1", "Cash", names))
        return after

    return setup


@pytest.mark.parametrize("lock_page", [_sunday(1), _sunday(4)], indirect=True, ids=["early", "late"])
def test_once_games_start_it_never_says_all_is_well_when_it_was_not(lock_page):
    pg, served = lock_page
    said = pg.locator("#lock").inner_text()
    assert "You have all of it" not in said and "Too late to add any. You went without" in said
    assert "nobody out or doubtful" not in said
    all_on = served.server.ctx.now() > lock_state.kickoffs(served.rows)[-1]
    assert ("every lineup is final" in said) is all_on
    assert ("You can swap each one until his own kickoff" in said) is not all_on


def test_undo_and_put_him_back_leave_the_lineup_as_the_sheet_has_it(lock_page):
    pg, _ = lock_page
    before = pg.locator("#lock .cell").all_inner_texts()
    for back in ("Undo", "Put him back"):
        pg.locator("#lock .cell").nth(3).click()
        pg.locator('#panel button:text-is("Take him out")').click()
        pg.locator(f'#lock button:text-is("{back}")').click()
        assert pg.locator("#lock .cell").all_inner_texts() == before, back
        assert pg.locator('[aria-label="Planned swaps"]').count() == 0
        pg.keyboard.press("Escape")


def _hurt(served):
    names = nine(served.rows)
    for r in served.rows:
        if r["Name"] == names[1]:
            r["Avail"] = "D"
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)
    short = [*names[:7], "", names[8]]
    type_lineups(
        served, ("L1", "Cash", names), ("L2", "", [*names[:8], "Nobody Atall"]), ("L3", "GPP", short)
    )


@pytest.mark.parametrize("lock_page", [_hurt], indirect=True)
def test_everything_on_the_list_has_a_button_that_does_something(lock_page):
    pg, _ = lock_page
    text = pg.locator("#lock").inner_text()
    wanted = ("is doubtful", "has an open spot", "is not on this slate", "is not marked Cash or GPP")
    for line in (*wanted, "Record your entries"):
        assert line in text, line
    for bad in ("NaN", "undefined", "null", "[object"):
        assert bad not in text
    todo = pg.locator('#lock section:has(h2:text("Before lock"))')
    assert todo.locator("h2").count() == 1
    assert todo.locator("b").count() == todo.locator("button:not(.nml)").count()  # a name opens him
    pg.locator('#lock button:text-is("Leave him in")').first.click()
    assert "You left" in pg.locator("#lock").inner_text()


@pytest.mark.parametrize("lock_page", [lambda s: type_lineups(s)], indirect=True)
def test_with_no_lineups_it_says_what_fills_the_page(lock_page):
    pg, _ = lock_page
    assert "No lineups yet" in pg.locator("#lock").inner_text()
    pg.locator('#lock button:text-is("Build me lineups")').click()
    until(pg, "document.getElementById('panel').textContent.includes('dfs lineups suggest')")


def enter(served, *nines):
    """What he entered on DraftKings, as `dfs entries record` keeps it."""
    folder = served.tmp_path / "data" / "entered"
    folder.mkdir(parents=True, exist_ok=True)
    contest = {"name": "Double Up", "format": "Double Up"}
    found = {"lineups": [{"label": "", "names": names, "contests": [contest]} for names in nines]}
    (folder / "2026-wk09.json").write_text(json.dumps({**found, "recorded_at": "2026-11-08T15:00:00+00:00"}))


def _entered(served):
    """An hour into the slate, his one lineup entered and recorded, with a late receiver still to play."""
    after = _sunday(1)(served)
    enter(served, nine(served.rows))
    return after


def again(pg):
    """The week read again, as after a file is recorded."""
    pg.reload()
    until(pg, "!!document.querySelector('#lock section')")


@pytest.mark.parametrize("lock_page", [_entered], indirect=True)
def test_a_late_swap_is_checked_off_by_the_entries_file_not_the_tab(lock_page):
    pg, served = lock_page
    names = nine(served.rows)
    swapped = [*names[:3], "Wr Extra0", *names[4:]]
    assert "What you entered on DraftKings" in pg.locator("#lock").inner_text()
    pg.locator("#lock .cell").nth(3).click()
    pg.locator('#panel button:text-is("See who fits instead")').click()
    pg.locator('#lock button[aria-label="Swap in Wr Extra0"]').click()
    pg.keyboard.press("Escape")
    pg.reload()
    until(pg, "!!document.querySelector('[aria-label=\"Planned swaps\"]')")  # never "changed on your sheet"
    plan = pg.locator('[aria-label="Planned swaps"]').inner_text()
    assert "L1" in plan and "Not in your entries yet" in plan and "Choose file" in plan
    type_lineups(served, ("L1", "Cash", swapped))  # the tab alone is not DraftKings
    again(pg)
    until(pg, "document.getElementById('lock').textContent.includes('your tab and your entries differ')")
    assert pg.locator('[aria-label="Planned swaps"]').count() == 1
    enter(served, swapped)
    again(pg)
    until(pg, "document.getElementById('toast').textContent.includes('L1: your swap is in your entries')")
    assert pg.locator('[aria-label="Planned swaps"]').count() == 0
    assert "differ" not in pg.locator("#lock").inner_text()


@pytest.mark.parametrize("lock_page", [_entered], indirect=True)
def test_a_swap_made_on_draftkings_shows_and_is_never_told_to_be_undone(lock_page):
    pg, served = lock_page
    names = nine(served.rows)
    enter(served, [*names[:3], "Wr Extra0", *names[4:]])  # recorded again; the tab still has the old receiver
    again(pg)
    until(pg, "document.getElementById('lock').textContent.includes('your tab and your entries differ')")
    said = pg.locator("#lock").inner_text()
    assert (
        f"The entries you recorded have Wr Extra0, your tab has {names[3]}. If your tab is right, make sure"
        in said
    )
    assert pg.locator("#lock .cell").nth(3).get_attribute("aria-label").startswith("Wr Extra0")


@pytest.mark.parametrize("lock_page", [_entered], indirect=True)
def test_a_plan_outlives_another_swap_and_shows_when_its_lineup_was_not_entered(lock_page):
    pg, served = lock_page
    names = nine(served.rows)
    pg.locator("#lock .cell").nth(3).click()
    pg.locator('#panel button:text-is("See who fits instead")').click()
    pg.locator('#lock button[aria-label="Swap in Wr Extra0"]').click()
    pg.keyboard.press("Escape")
    enter(served, [*names[:4], "Wr Extra1", *names[5:]])  # he changed something else on DraftKings
    again(pg)
    until(pg, "window.dfsNext.week.lock.lineups[0].n[4] === 'Wr Extra1'")
    assert "Extra0 at WR" in pg.locator('[aria-label="Planned swaps"]').inner_text()
    pool = [r["Name"] for r in served.rows if r["Name"] not in names]
    enter(served, [*names[:3], *pool[:6]])  # now an unrelated entry: the plan's own lineup has none
    again(pg)
    until(pg, "window.dfsNext.week.lock.rest.length === 1")
    plan = pg.locator('[aria-label="Planned swaps"]')
    assert "no entry of its own" in plan.inner_text()
    plan.locator('button[aria-label="Drop the plan for L1 Cash"]').click()
    assert plan.count() == 0


def _two_best(served):
    """Extra0 and his own first receiver are the two best, and cheap: each is offered for any receiver."""
    names = nine(served.rows)
    for r in served.rows:
        if r["Name"] in (names[3], "Wr Extra0"):
            r["CalPts"], r["Salary"], r["Avail"] = "40", "4000", ""
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)
    type_lineups(served, ("L1", "Cash", names))


@pytest.mark.parametrize("lock_page", [_two_best], indirect=True)
def test_bringing_a_player_back_for_another_one_reads_as_the_one_swap_it_is(lock_page):
    pg, served = lock_page
    names = nine(served.rows)

    def swap(j, out, to):
        pg.locator("#lock .cell").nth(j).click()
        pg.locator('#panel button:text-is("See who fits instead")').click()
        card = pg.evaluate("(n) => 'fix-p' + window.dfsNext.week.players.find((p) => p.name === n).id", out)
        pg.locator(f'[id="{card}"] button[aria-label="Swap in {to}"]').click()
        pg.keyboard.press("Escape")

    swap(3, names[3], "Wr Extra0")
    assert pg.locator("#lock .cell").nth(3).get_attribute("aria-label").startswith("Wr Extra0")
    swap(4, names[4], names[3])  # the one he had just taken out, now for the next receiver
    cells = [c.get_attribute("aria-label") for c in pg.locator("#lock .cell").all()]
    assert cells[3].startswith(names[3]) and cells[4].startswith("Wr Extra0")
    plan = pg.locator('[aria-label="Planned swaps"]').inner_text()
    assert plan.count(" at WR") == 1 and "Extra0 at WR" in plan


def test_a_player_already_back_in_the_lineup_is_never_offered_again(lock_page):
    pg, served = lock_page
    names = nine(served.rows)

    def take_out(j):
        pg.locator("#lock .cell").nth(j).click()
        pg.locator('#panel button:text-is("Take him out")').click()
        pg.keyboard.press("Escape")

    back = pg.locator('#lock button:text-is("Put him back")')
    take_out(1)
    assert back.count() == 1
    pg.locator("#lock .cell").nth(2).click()
    pg.locator('#panel button:text-is("See who fits instead")').click()
    card = pg.evaluate("(n) => 'fix-p' + window.dfsNext.week.players.find((p) => p.name === n).id", names[2])
    pg.locator(
        f'[id="{card}"] button[aria-label="Swap in {names[1]}"]'
    ).click()  # he comes back for the other one
    assert back.count() == 0
    assert f"{names[1]} is out of this lineup" not in pg.locator("#lock").inner_text()


def _three_healthy(served):
    """His two running backs are the best two: each is offered for the other's spot."""
    names = nine(served.rows)
    for r in served.rows:
        if r["Name"] in names[1:3]:
            r["CalPts"], r["Salary"], r["Avail"] = "40", "4000", ""
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)
    type_lineups(served, ("L1", "Cash", names))


@pytest.mark.parametrize("lock_page", [_three_healthy], indirect=True)
def test_with_two_out_bringing_one_back_still_offers_the_other(lock_page):
    pg, served = lock_page
    names = nine(served.rows)
    for j in (1, 2):
        pg.locator("#lock .cell").nth(j).click()
        pg.locator('#panel button:text-is("Take him out")').click()
        pg.keyboard.press("Escape")
    pg.locator(f'#lock button[aria-label="Put in {names[2]}"]').first.click()  # in the first one's card
    assert pg.locator("#lock .cell").nth(2).get_attribute("aria-label").startswith(names[2])
    assert f"{names[1]} is out of this lineup" in pg.locator("#lock").inner_text()
    pg.locator('#lock button:text-is("Put him back")').click()
    assert pg.locator('[aria-label="Planned swaps"]').count() == 0


def _staggered(served):
    """His doubtful receiver and Extra2 play last; Extra0 kicks off before them. He entered the lineup."""
    names = nine(served.rows)
    for r in served.rows:
        r["GameStart"] = "2026-11-08T18:00:00Z"
        if r["Name"] in (names[3], "Wr Extra2"):
            r.update({"Team": "SEA", "Opp": "LAR", "GameStart": "2026-11-08T21:25:00Z"})
        if r["Name"] == "Wr Extra0":
            r.update({"Team": "ARI", "Opp": "SF", "GameStart": "2026-11-08T21:05:00Z"})
        if r["Name"] == names[3]:
            r["Avail"] = "D"
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)
    type_lineups(served, ("L1", "Cash", names))
    enter(served, names)
    return 1


@pytest.mark.parametrize("lock_page", [_staggered], indirect=True)
def test_a_planned_swap_whose_game_has_started_gives_the_hurt_player_back(lock_page):
    pg, served = lock_page
    names = nine(served.rows)
    lock = pg.locator("#lock")
    plan = pg.locator('[aria-label="Planned swaps"]')
    lock.locator('button[aria-label="Swap in Wr Extra0"]').first.click()
    assert "Not in your entries yet" in plan.inner_text()
    assert "is doubtful" not in lock.inner_text()
    first = lock_state.kickoffs(served.rows)[0]
    served.server.ctx.now = lambda: first + timedelta(hours=3, minutes=10)
    again(pg)
    said = plan.inner_text()
    assert "Did you make these swaps?" in said and "too late to make now" in said and "Choose file" in said
    assert "pick someone else for" in said
    assert lock.locator(".cell").nth(3).get_attribute("aria-label").startswith(names[3])  # what he entered
    assert "is doubtful" in lock.inner_text()
    lock.locator('button[aria-label="Swap in Wr Extra2"]').first.click()
    said = plan.inner_text()
    assert "Extra2 at WR" in said and "Extra0" not in said and "Not in your entries yet" in said
    served.server.ctx.now = lambda: first + timedelta(hours=5)
    again(pg)
    said = plan.inner_text()
    assert "your lineup stands" in said and "Make them on DraftKings" not in said
    row = lock.locator('section:has(h2:text("Still swappable after lock"))').inner_text()
    assert "Nobody" in row and "Nobody, it all locks at once" not in row
    enter(served, [*names[:3], "Wr Extra2", *names[4:]])  # he had made it after all
    again(pg)
    until(pg, "document.getElementById('toast').textContent.includes('L1: your swap is in your entries')")
    assert plan.count() == 0


def _in_two_kinds_of_spot(served):
    """A doubtful back, an RB in one lineup and the FLEX of another, and a receiver better than any back."""
    names = nine(served.rows)
    back = names[1]
    for r in served.rows:
        if r["Name"] == back:
            r["Avail"] = "D"
        if r["Name"] == "Wr Extra1":
            r["Salary"], r["CalPts"], r["Avail"] = "3000", "30", ""
    write_csv(served.tmp_path / "data" / "current" / "edge.csv", served.rows)
    flexed = [names[0], names[7], names[2], *names[3:7], back, names[8]]
    type_lineups(served, ("L1", "Cash", names), ("L2", "GPP", flexed))


@pytest.mark.parametrize("lock_page", [_in_two_kinds_of_spot], indirect=True)
def test_a_flex_replacement_is_never_hidden_by_a_lineup_that_has_him_at_his_position(lock_page):
    pg, served = lock_page
    back = nine(served.rows)[1]
    cards = pg.locator("#lock section", has=pg.locator('button:text-is("Take him out")'))
    cards = cards.filter(has_text=back)
    assert cards.count() == 2, cards.all_inner_texts()
    flex = cards.filter(has_text=f"{back}, FLEX")
    assert flex.locator('.opt[aria-label="Swap in Wr Extra1"]').count() == 1
    assert cards.filter(has_text=f"{back}, RB").locator('.opt[aria-label="Swap in Wr Extra1"]').count() == 0
    flex.locator('.opt[aria-label="Swap in Wr Extra1"]').click()
    plan = pg.locator('[aria-label="Planned swaps"]').inner_text()
    assert "L2 GPP" in plan and "L1 Cash" not in plan


def _hour_before(served):
    type_lineups(served, ("L1", "Cash", nine(served.rows)))
    return -1


def look_again(pg):
    for view in ("Build", "Lock"):
        pg.click(f'#days button:text-is("{view}")')


@pytest.mark.parametrize("lock_page", [_hour_before], indirect=True)
def test_after_inactives_an_older_sync_is_the_first_thing_to_do(lock_page):
    pg, _ = lock_page
    said = "Your last sync was Fri 10:44 am ET"
    when = "{ const l = window.dfsNext.week.lock; l.syncedAt = 'Fri 10:44 am ET'; l.synced = l.now - %s; }"
    pg.evaluate(when % "864e5")
    look_again(pg)
    todo = pg.locator("#lock section", has_text="Before lock")
    assert said in todo.locator(".dv").first.inner_text()
    assert "Sync first: inactives are out" in pg.locator("#lock").inner_text()
    pg.locator("#lock button:text-is('Sync')").first.click()  # right beside the headline
    until(pg, "window.dfsNext.panel && window.dfsNext.panel.kind === 'run'")
    pg.keyboard.press("Escape")
    todo.locator('.dv >> button:text-is("Sync")').first.click()
    assert "sync" in pg.locator("#panel").inner_text().lower()
    pg.keyboard.press("Escape")
    # the late games' inactives are not out yet, but this morning's sync is still old
    pg.evaluate(
        "{ const l = window.dfsNext.week.lock; for (const g of Object.values(l.games)) g.at = l.now + 9e6; }"
    )
    look_again(pg)
    assert "injuries and projections here are from then" in todo.locator(".dv").first.inner_text()
    pg.evaluate(when % "1000")  # one since then: nothing to say
    look_again(pg)
    assert said not in pg.locator("#lock").inner_text()


def test_a_player_who_missed_practice_with_no_status_is_on_the_list(lock_page):
    pg, served = lock_page
    name = nine(served.rows)[3]
    pg.evaluate("(n) => { window.dfsNext.week.players.find((p) => p.name === n).missed = true; }", name)
    look_again(pg)
    row = pg.locator("#lock .dv", has_text=f"{name} missed practice")
    assert "with no game status yet" in row.inner_text()
    row.locator('button:text-is("Plan a swap")').click()
    assert "Missed practice, no game status yet" in pg.locator("#lock").inner_text()


def test_checking_the_sheet_says_what_is_there_what_is_not_and_when_it_could_not_look(lock_page):
    pg, served = lock_page
    names = nine(served.rows)
    pg.locator("#lock .cell").nth(3).click()
    pg.locator('#panel button:text-is("Take him out")').click()
    check = pg.locator('#lock button:text-is("Check the sheet")')
    toast = "document.querySelector('#toast').innerText.includes('{}')"
    check.click()
    until(pg, toast.format("L1: not on your sheet yet"))
    served.server.ctx.edits._lineups = lambda: None
    check.click()
    until(pg, toast.format("could not be read, so nothing was checked"))
    assert "not on your sheet" not in pg.locator("#toast").inner_text()
    type_lineups(served, ("L1", "Cash", names))
