"""Practice, team usage and the suggested starting pool on the redesigned page: one press away, in the one
panel, with a way back."""

from __future__ import annotations

import csv
from datetime import UTC, datetime

import pytest
from test_week_ui_browser import EDGE, Served, before_kickoff, until
from week_season_files import write_season

from dfs import practice

pytestmark = [pytest.mark.browser, pytest.mark.slow]

# who is suggested and not in his pool yet: the week sends both
OPEN = (
    "window.dfsNext.week.board.start.filter("
    "(z) => !window.dfsNext.week.board.players.find((p) => p.id === z.id).m)"
)


def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        out = csv.DictWriter(fh, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def usage_files(folder, rows):
    """Six games for every team, with each player on it getting the same work every week."""
    mine = [r for r in rows if r["Position"] != "DST"]
    weeks = [
        {"NameKey": r["Name"].lower(), "Name": r["Name"], "Team": r["Team"], "Position": r["Position"]}
        | {"Wk": w, "Opp": "XX", "Snap%": 0.6, "Tgt": 4, "Car": 2, "RZ": 1, "HVT": 0, "DK": 9}
        for w in range(1, 7)
        for r in mine
    ]
    write_rows(folder / "current" / "usage_weeks.csv", weeks)
    teams = sorted({r["Team"] for r in rows})
    write_rows(
        folder / "current" / "team_weeks.csv",
        [
            {"Team": t, "Wk": w, "Opp": "XX", "Plays": 55 + i, "Pass%": 0.5, "PROE": 1, "Pace": 30}
            | {"RZTrips": 3, "Tgt": 40, "Car": 25}
            for i, t in enumerate(teams)
            for w in range(1, 7)
        ],
    )


@pytest.fixture
def extras(browser, tmp_path):
    served = Served(tmp_path)
    write_season(tmp_path / "data")
    closed = [*(tmp_path / "data").rglob("*.json"), *(tmp_path / "data").rglob("decision_swings.csv")]
    for path in closed:  # the closed week names someone on this slate
        path.write_text(path.read_text().replace("Lead Back", "Rb Fine"))
    usage_files(tmp_path / "data", served.rows)
    hurt = next(r for r in served.rows if r["Avail"] == "Q")
    start = practice.week_window(2026, 9)[0]
    for day, said in ((1, "Did Not Participate In Practice"), (2, "Limited Participation in Practice")):
        at = datetime(start.year, start.month, start.day + day, 22, tzinfo=UTC)
        write_rows(
            tmp_path / "data" / practice.SNAPSHOT_SUBDIR / at.strftime(f"{practice.SNAPSHOT_STAMP}.csv"),
            [
                {"season": 2026, "week": 9, "Team": hurt["Team"], "GsisId": "1", "Name": hurt["Name"]}
                | {"Position": hurt["Position"], "report_status": "", "practice_status": said}
            ],
        )
    pg = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    pg.route("**/api/week*", before_kickoff)
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(served.url.replace("/old?t=", "/?t=") + "#build")
    until(pg, "!!document.querySelector('.rw[id^=r-]')")
    yield pg, served, hurt
    pg.unroute_all(behavior="ignoreErrors")
    pg.context.close()
    served.close()
    assert errors == []


def said(pg):
    found = pg.locator("#panel").inner_text()
    for bad in ("NaN", "undefined", "null", "[object", "{{"):
        assert bad not in found
    return found


def find(pg, name):
    pg.fill("#q", name)
    pg.keyboard.press("Enter")


def test_practice_shows_on_the_player_and_in_everyone_with_a_status(extras):
    pg, _, hurt = extras
    trend = "did not practice in the report read Wed, limited in practice in the one read Thu"
    find(pg, hurt["Name"])
    assert trend in said(pg)
    pg.click("#out")
    pg.click("#panel button:has-text('Everyone with a status')")
    row = pg.locator(f'#panel .row[data-player="{hurt["Id"]}"]').inner_text()
    assert trend in row.lower().replace("wed", "Wed").replace("thu", "Thu")


def test_team_usage_opens_from_a_player_and_walks_all_the_way_back(extras):
    pg, _, hurt = extras
    pg.click("#out")
    pg.click("#panel button:has-text('Everyone with a status')")
    pg.click(f'#panel .row[data-player="{hurt["Id"]}"]')
    pg.click('#panel button:text-is("Weeks")')
    pg.click("#panel button:has-text('See who gets the ball')")
    assert pg.locator("#panel h2").inner_text() == f"Who gets the ball for {hurt['Team']}"
    found = said(pg)
    assert "Targets, 40.0 a game" in found and "Carries, 25.0 a game" in found and "10%" in found
    pg.click('#panel button:text-is("Season")')
    assert pg.locator('#panel .seg button[aria-pressed="true"]').inner_text() == "Season"
    assert pg.locator("#panel .wks tbody tr").count() == 6
    for heading in (hurt["Name"], "Everyone with a status", "Who is out"):
        pg.click("#back")
        assert pg.locator("#panel h2").inner_text() == heading
    assert pg.locator("#back").is_hidden()


def test_mores_usage_tab_has_every_team_sorts_and_opens_one(extras):
    pg, served, _ = extras
    pg.click('#days button:text-is("More")')
    pg.click('#season .seg button:text-is("Usage")')
    teams = sorted({r["Team"] for r in served.rows})
    names = pg.locator(".ut.tp > b")
    assert names.all_inner_texts() == teams
    pg.click('.ut button:text-is("Plays")')
    assert names.all_inner_texts() == teams[::-1]  # the most plays first
    pg.click(".ut.tp >> nth=0")
    assert pg.locator("#panel h2").inner_text() == f"Who gets the ball for {teams[-1]}"
    pg.click("#panel button:text-is('See the game')")
    assert teams[-1] in pg.locator("#panel").inner_text()
    pg.click(f"#panel button:text-is('{teams[-1]} usage')")  # and the game has both teams
    assert pg.locator("#back").inner_text() == "Back to the game"
    pg.reload()
    until(pg, "!!document.querySelector('.ut.tp')")  # a reload stays on the tab


def test_the_suggested_pool_adds_everyone_and_takes_only_those_back_out(extras):
    pg, served, _ = extras
    link = pg.locator("#sub button:has-text('suggested')")
    count = int(link.inner_text().split()[0])
    words = "{C: 'Cash', G: 'GPP'}"
    want = pg.evaluate(f"{OPEN}.map((z) => [z.id, {words}[z.m]])")
    assert count == len(want) > 2
    names = {r["Id"]: r["Name"] for r in served.rows}

    def pools():
        return [served.pool(names[i]) for i, _ in want]

    def settled():
        until(pg, "!document.querySelector('#sub [role=status]')")

    link.click()
    first, kind = want[0]
    letter = "G" if kind == "Cash" else "C"
    pg.locator(f"#panel .sug:has-text('{names[first]}') .mini:text-is('{letter}')").click()  # his own choice
    settled()
    own = served.pool(names[first])
    assert own == {"G": "GPP", "C": "Cash"}[letter]
    pg.click(f"#panel button:text-is('Add all {count - 1}')")
    settled()
    assert pools() == [own, *(k for _, k in want[1:])]
    pg.keyboard.press("Escape")
    assert link.inner_text() == f"{count - 1} suggested, all added"  # the way back stays, closed or reloaded
    pg.reload()
    until(pg, "!!document.querySelector('.rw[id^=r-]')")
    link.click()
    pg.click("#panel button:has-text('back out')")
    settled()
    assert pools() == [own, *("" for _ in want[1:])]
    pg.keyboard.press("Escape")
    assert link.inner_text().startswith(str(count - 1))


def test_the_arrows_stay_put_on_a_player_opened_from_team_usage(extras):
    pg, _, _ = extras
    pg.click('#days button:text-is("More")')
    pg.click('#season .seg button:text-is("Usage")')
    pg.click(".ut.tp >> nth=0")
    pg.click("#panel button.use >> nth=0")
    who = pg.locator("#panel h2").inner_text()
    pg.keyboard.press("ArrowDown")
    assert pg.locator("#panel h2").inner_text() == who  # the board's list is not on the screen


def test_someone_in_his_pool_who_missed_practice_is_in_who_is_out(extras):
    pg, _, _ = extras
    name = pg.evaluate("""() => { const b = window.dfsNext.week, p = b.players.find((x) => !x.status);
        p.missed = true; b.board.players.find((x) => x.id === p.id).m = 'C'; return p.name; }""")
    pg.click("#out")
    assert f"{name} Missed practice" in " ".join(said(pg).split())
    pg.click("#panel button:has-text('or a missed practice')")
    assert "Missed practice, no status yet, 1" in said(pg)


def start_ids(pg):
    return pg.evaluate(f"{OPEN}.map((z) => z.id)")


def saved(pg):
    until(pg, "!document.querySelector('#sub [role=status]')")


def test_add_all_never_takes_out_someone_he_added_on_the_sheet_himself(extras):
    pg, served, _ = extras
    names = {r["Id"]: r["Name"] for r in served.rows}
    first = pg.evaluate(f"{OPEN}[0]")
    his = {"C": "Cash", "G": "GPP"}[first["m"]]
    served.sheet.put(EDGE, served.row_of(names[first["id"]]), 0, his)  # on the sheet, after the page read it
    count = len(start_ids(pg))
    pg.click("#sub button:has-text('suggested')")
    pg.click(f"#panel button:text-is('Add all {count}')")
    saved(pg)
    pg.click(f"#panel button:text-is('Take those {count - 1} back out')")
    saved(pg)
    assert served.pool(names[first["id"]]) == his
    assert all(served.pool(names[i]) == "" for i in start_ids(pg) if i != first["id"])


def test_a_save_that_fails_leaves_the_suggestions_as_they_were(extras):
    pg, _, _ = extras
    count = len(start_ids(pg))
    pg.route(
        "**/api/pool?*", lambda r: r.fulfill(status=409, json={"error": "dfs sync is writing the sheet"})
    )
    pg.click("#sub button:has-text('suggested')")
    pg.click(f"#panel button:text-is('Add all {count}')")
    until(pg, "document.getElementById('toast').textContent.includes('Not saved')")
    assert pg.locator(f"#panel button:text-is('Add all {count}')").count() == 1
    assert pg.locator("#panel .mini[aria-pressed=true]").count() == 0
    assert pg.locator("#panel button:has-text('back out')").count() == 0


def test_an_undo_that_fails_can_be_pressed_again(extras):
    pg, served, _ = extras
    ids, names = start_ids(pg), {r["Id"]: r["Name"] for r in served.rows}
    pg.click("#sub button:has-text('suggested')")
    pg.click(f"#panel button:text-is('Add all {len(ids)}')")
    saved(pg)
    busy = lambda r: r.fulfill(status=409, json={"error": "dfs sync is writing the sheet"})  # noqa: E731
    pg.route("**/api/pool?*", busy)
    back = pg.locator(f"#panel button:text-is('Take those {len(ids)} back out')")
    back.click()
    until(pg, "document.getElementById('toast').textContent.includes('Not saved')")
    pg.unroute("**/api/pool?*", busy)
    back.click()
    saved(pg)
    assert all(served.pool(names[i]) == "" for i in ids)


def test_a_reload_while_add_all_saves_never_claims_his_own_pick(extras):
    pg, served, _ = extras
    first = pg.evaluate(f"{OPEN}[0]")
    name = next(r["Name"] for r in served.rows if r["Id"] == first["id"])
    his = {"C": "Cash", "G": "GPP"}[first["m"]]
    served.sheet.put(EDGE, served.row_of(name), 0, his)
    count = len(start_ids(pg))
    pg.click("#sub button:has-text('suggested')")
    pg.click(f"#panel button:text-is('Add all {count}')")
    pg.reload()
    until(pg, "!!document.querySelector('.rw[id^=r-]')")
    saved(pg)
    link = pg.locator("#sub button:has-text('suggested')")
    if link.count():
        link.click()
    undo = pg.locator("#panel button:has-text('back out')")
    if undo.count():
        undo.click()
        saved(pg)
    assert served.pool(name) == his


def test_someone_ruled_out_while_the_suggestions_are_open_leaves_them(extras):
    pg, _, _ = extras
    ids = start_ids(pg)
    pg.click("#sub button:has-text('suggested')")
    pg.evaluate(
        "(id) => { const b = window.dfsNext.week.board; b.start = b.start.filter((z) => z.id !== id); }",
        ids[0],
    )
    pg.click("#panel .sug >> nth=1 >> .mini >> nth=0")  # anything that draws the panel again
    saved(pg)
    name = pg.evaluate(f"window.dfsNext.week.players.find((p) => p.id === '{ids[0]}').name")
    assert name not in pg.locator("#panel").inner_text()


def test_a_player_opens_as_he_is_this_week_from_a_list_in_the_panel(extras):
    pg, _, _ = extras
    pg.click('#days button:text-is("Close")')
    pg.click('#season button[aria-label^="Week 8,"]')
    pg.click('#season button[title="Open his card for this week"] >> nth=0')
    assert "Week 8" in pg.locator("#panel").inner_text()
    pg.click("#panel button:has-text('See who gets the ball')")
    pg.click("#panel button.use >> nth=0")
    assert pg.locator("#panel button:text-is('Cash')").count() == 1  # this week, where he can be picked
    pg.click("#back")
    pg.click("#back")
    assert "Week 8" in pg.locator("#panel").inner_text()  # and the way back is the week he was looking at


def test_a_player_whose_game_has_started_is_never_suggested(extras):
    pg, *_ = extras
    link = pg.locator("#sub button:has-text('suggested')")
    before = int(link.inner_text().split()[0])
    gone = pg.evaluate(
        f"""() => {{ const w = window.dfsNext.week, p = w.players.find((z) => z.id === {OPEN}[0].id);
        w.lock.games[p.team].at = w.lock.now - 1; return p.name; }}"""
    )
    pg.click('#sub button:text-is("Table")')
    left = link.inner_text() if link.count() else "0"
    assert int(left.split()[0]) < before
    if link.count():
        link.click()
        assert gone not in pg.locator("#panel").inner_text()


def test_a_save_never_makes_the_open_panel_fade_in_again(extras):
    """It is drawn again under him, in place: only a panel he opened arrives (Sam saw it flash)."""
    pg, _, _ = extras
    pg.locator("#sub button", has_text="suggested").click()
    pg.wait_for_timeout(400)
    pg.evaluate(
        "window.ran = []; document.addEventListener('animationstart',"
        " (e) => { if (e.target.closest('#panel')) window.ran.push(e.animationName); }, true)"
    )
    pg.locator("#panel button.cg.mini").first.click()
    until(pg, "window.dfsNext.week.players.some((p) => p.pool)")
    pg.wait_for_timeout(300)
    assert pg.evaluate("window.ran") == []


def test_a_players_name_inside_a_sentence_opens_him(extras):
    """Anywhere on the page: here in Close, on that week's card."""
    pg, _, _ = extras
    pg.evaluate("location.hash = '#close/8'")
    until(pg, "!!document.querySelector('#season .nml')")
    name = pg.locator("#season .nml").first
    who = name.inner_text()
    name.click()
    assert pg.locator("#panel h2").inner_text() == who
