"""The GPP section (expert review, item 3): his own GPP lineups, what each contest has paid him, the tool's
builds folded."""

from datetime import UTC, datetime

import pytest

from dfs import lineup_state, week_gpp, week_page
from dfs.week_inputs import WeekInputs

NOW = datetime(2026, 12, 12, 16, 0, tzinfo=UTC)
SLOTS = ("QB", "RB", "RB", "WR", "WR", "WR", "TE", "WR", "DST")


def player(name, pos, team, opp, pts=10.0, own=0.10):
    return {
        "Id": name,
        "Name": name,
        "Position": pos,
        "Team": team,
        "Opp": opp,
        "Salary": "5000",
        "CalPts": str(pts),
        "GppOwn": "" if own is None else str(own),
    }


def edge(own=True):
    rows = [
        player("Jared Goff", "QB", "DET", "@ ATL", 22),
        player("Amon-Ra St. Brown", "WR", "DET", "@ ATL", 20),
        player("Sam LaPorta", "TE", "DET", "@ ATL", 12),
        player("Jahmyr Gibbs", "RB", "DET", "@ ATL", 20),
        player("Drake London", "WR", "ATL", "DET", 18, 0.03),
        player("Josh Allen", "QB", "BUF", "NE", 24),
        player("Khalil Shakir", "WR", "BUF", "NE", 11, 0.04),
        player("Rb One", "RB", "TB", "CAR", 14),
        player("Wr One", "WR", "TB", "CAR", 9, 0.01),
        player("Wr Two", "WR", "NO", "CHI", 8),
        player("Te One", "TE", "NO", "CHI", 7),
        player("Packers", "DST", "GB", "MIN", 6),
    ]
    if not own:
        for r in rows:
            r["GppOwn"] = ""
    return rows


# "QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "DST"
GOFF = ["Jared Goff", "Jahmyr Gibbs", "Rb One", "Amon-Ra St. Brown", "Drake London", "Wr One", "Sam LaPorta",
        "Wr Two", "Packers"]  # fmt: skip
ALLEN = ["Josh Allen", "Jahmyr Gibbs", "Rb One", "Khalil Shakir", "Wr One", "Wr Two", "Te One",
         "Drake London", "Packers"]  # fmt: skip
CASH = ["Josh Allen", "Jahmyr Gibbs", "Rb One", "Amon-Ra St. Brown", "Drake London", "Wr Two", "Sam LaPorta",
        "Te One", "Packers"]  # fmt: skip


def inputs(**kw):
    return WeekInputs(season=2026, week=14, now=NOW, data_dir=None, **{"edge": edge(), **kw})


def tab(*rows, data=None):
    return lineup_state.states(
        [{"label": label, "marker": mark, "names": names} for label, mark, names in rows], data or edge()
    )


def view(inp, states):
    class View:
        lineups, lineups_at = states, "read now"

    return week_gpp.section(inp, "", View)


def test_his_lineups_come_from_the_lineups_tab_best_first():
    states = tab(("L2", "Cash", CASH), ("L3", "GPP", ALLEN), ("L4", "GPP", GOFF))
    found = week_gpp.lineups(inputs(), states, "read now")
    assert [m.state.label for m in found.gpp] == ["L4", "L3"]  # 129 over 117
    assert found.source == "from the Lineups tab, read now" and found.cash.label == "L2"
    goff, allen = found.gpp
    assert goff.low == ("Drake London", "Wr One") and allen.low == ("Khalil Shakir", "Wr One", "Drake London")
    assert goff.shared == 7 and not goff.contest
    body = week_gpp.lineups_html(inputs(), found)
    assert ">Goff</a></b>" in body and ">LaPorta</a>" in body
    assert "bring-back: " in body and ">London</a>" in body and "no bring-back" in body
    assert "best</span>" in body and "−12</span>" in body
    assert "shared with L2" in body and "Contest</th>" not in body  # no entries record yet
    # his own back is not a pass catcher, so he is not in the stack
    assert body.count(">Gibbs</a>") == 0


def test_an_unfinished_or_unmarked_lineup_says_so_and_sorts_last():
    short = [*ALLEN[:7], "", "Packers"]
    states = tab(("L2", "Cash", CASH), ("L5", "", short), ("L4", "GPP", GOFF))
    body = week_gpp.lineups_html(inputs(), week_gpp.lineups(inputs(), states))
    assert body.index(">Goff</a>") < body.index("8 of 9, FLEX empty")
    assert "not marked Cash or GPP" in body
    section = view(inputs(), states)
    line, urgent = week_page.fold_line("gpp", inputs(), {"gpp": section})
    assert line == "2 GPP lineups, best 129 CalPts; 1 not finished" and not urgent


@pytest.mark.parametrize(
    ("rows", "said"),
    [
        ([], "No lineup on the Lineups tab yet."),
        ([("L1", "", GOFF)], "The one lineup on the Lineups tab is not marked GPP."),
        (
            [("L2", "Cash", CASH)],
            "The one lineup on the Lineups tab is not marked GPP.",
        ),
        ([("L1", "", GOFF), ("L2", "", CASH)], "No lineup on the Lineups tab is marked GPP (2 started)."),
    ],
)
def test_no_gpp_lineup_is_one_line(rows, said):
    body = week_gpp.lineups_html(inputs(), week_gpp.lineups(inputs(), tab(*rows)))
    assert said in body and "<table" not in body


def test_before_ownership_the_low_owned_count_is_a_dash():
    inp = inputs(edge=edge(own=False))
    found = week_gpp.lineups(inp, tab(("L4", "GPP", GOFF)))
    assert found.gpp[0].low is None and found.gpp[0].shared is None  # and no cash lineup to share with


def contest(name, fee, fmt, n=1):
    return {"name": name, "entry_fee": fee, "format": fmt, "entry_ids": [str(i) for i in range(n)]}


def test_recorded_entries_win_and_name_the_contest():
    free = contest("Freeroll", "$0", "Freeroll")
    se = contest("NFL $3K Huddle [Single Entry]", "$5", "SE GPP")
    du = contest("Double Up", "$25", "Double Up")
    three = contest("NFL $500 Singleback [3 Entry Max]", "$1", "N-max GPP", n=2)
    record = {
        "recorded_at": NOW.isoformat(),
        "lineups": [
            {"names": ALLEN, "contests": [free, se, three]},
            {"names": CASH, "contests": [du, se]},  # any cash contest makes it cash
            {"names": GOFF, "contests": [contest("Daily Dollar", "$1", "SE GPP")]},
        ],
    }
    # the Goff lineup is marked Cash on the Lineups tab, so it is a cash lineup entered in a GPP
    saved = {"lineups": [{"label": "L2", "marker": "Cash", "names": GOFF}]}
    inp = inputs(entered=record, sheet_lineups=saved)
    found = week_gpp.lineups(inp, tab(("L9", "GPP", GOFF)))
    assert [m.state.qb for m in found.gpp] == ["Josh Allen"]
    assert found.gpp[0].contest == "$5 single, $1 3-max x2"
    assert found.copies == (("Josh Allen", "$5 single"), ("Jared Goff", "$1 single"))
    body = week_gpp.lineups_html(inp, found)
    assert "as you entered them" in body and "Contest</th>" in body
    assert "Your cash lineups are in GPPs too: Allen ($5 single); Goff ($1 single)." in body


def row(fmt, n, roi, se, season_n, net):
    return {
        "format": fmt,
        "group": "x",
        "all": {"n": n, "roi": roi, "se": se},
        "season": {"n": season_n, "net": net},
    }


LEDGER = {
    "through": {"season": 2026, "week": 13},
    "seasons": [2022, 2023, 2024, 2025, 2026],
    "rows": [
        row("H2H", 828, -5.6, 7.0, 235, -59.4),
        row("Double-up", 172, 3.7, 13.2, 50, -163.66),
        row("SE GPP", 243, 8.3, 30.0, 42, 45.0),
        row("3-max/5-max", 334, -39.1, 14.5, 98, -235.5),
        row("20-max and up", 140, -43.5, 12.3, 0, 0.0),
        row("N-max, max not in name", 392, -12.2, 19.5, 20, -1.0),
        row("Showdown", 746, -37.1, 13.2, 98, -29.42),
        row("Free", 351, None, None, 26, 3.0),
    ],
}


def test_the_record_table_is_the_ledgers_own_rows():
    rows = week_gpp.record_rows(LEDGER)
    assert [r["label"] for r in rows] == [
        "Single-entry GPP",
        "3-max and 5-max GPP",
        "Other multi-entry GPP",  # played this season; 20-max and up is not
        "Showdown",
        "Double-up",
        "H2H",
    ]
    assert [r["words"] for r in rows] == ["too close to call", "losing", "too close to call", "losing",
                                          "too close to call", "too close to call"]  # fmt: skip
    body = week_gpp.record_html(inputs(ledger=LEDGER))
    assert "2022-26" in body and "through Week 13" in body
    assert '−39% <span class="dim">(SE 15)</span>' in body and "−$236" in body and "+$45" in body


def test_the_words_need_two_standard_errors():
    assert week_gpp.words(-20.0, 10.0) == "too close to call"
    assert week_gpp.words(-20.1, 10.0) == "losing"
    assert week_gpp.words(25.0, 10.0) == "winning"
    assert week_gpp.words(5.0, None) == week_gpp.words(None, None) == "too few weeks"


def test_the_contest_plan_shows_the_same_record_table():
    inp = inputs(ledger=LEDGER)
    table = week_gpp.record_html(inp)
    assert table in week_page.gpp_section(inp).body
    assert table in week_page.contest_plan_section(inp, None).body
    missing = week_gpp.record_html(inputs())
    assert "Not run yet" in missing


def test_the_section_leads_with_his_lineups_and_folds_the_tools_builds():
    body = view(inputs(ledger=LEDGER), tab(("L2", "Cash", CASH), ("L4", "GPP", GOFF))).body
    at = [body.index(x) for x in ("Your GPP lineups", "What each contest has paid you", "Stacking",
                                  "The tool's GPP builds")]  # fmt: skip
    assert at == sorted(at)
    assert '<details class="toolbuilds"><summary>' in body
    assert "<b>12.0%</b> of the time, the rest <b>9.1%</b>" in body and "leans, not proven" in body


def test_the_stacks_are_one_a_game_with_two_pass_catchers_first():
    goff, alone = (
        {"qb": "G", "mates": "A, L", "game": "x", "lift": 0.01},
        {"qb": "G", "mates": "A", "game": "x"},
    )
    other = {"qb": "S", "mates": "N", "game": "y", "lift": 0.02}
    assert week_gpp.one_per_game([alone | {"lift": 0.09}, goff, other]) == [goff, other]
    assert week_gpp.one_per_game(None) == []
    assert week_gpp.stack_label(["Jared Goff", "Amon-Ra St. Brown"]) == "Goff + St. Brown"
