"""Where each typed lineup stands (`lineup_state`), against Week 13's Lineups tab at 12:46 pm ET on Sunday."""

import json
from pathlib import Path

from dfs import lineup_state as ls

FIX = Path(__file__).parent / "fixtures" / "week13_sunday" / "lineups_1246.json"
LINEUPS = json.loads(FIX.read_text())


def test_week_13_at_lock():
    found = ls.states(LINEUPS, [])
    assert [s.label for s in ls.unfinished(found)] == ["L5", "L6", "L8"]
    assert [s.label for s in ls.unmarked(found)] == ["L5", "L6", "L7", "L8"]
    assert [s.label for s in ls.cash(found)] == ["L2", "L3"]  # marked ones only, once any is marked
    assert [s.label for s in ls.gpp(found)] == ["L5", "L6", "L7", "L8"]
    assert next(s for s in found if s.label == "L8").text == "7 of 9, WR and FLEX empty"
    assert ls.summary(found) == "Finish L5, L6 and L8; mark L5, L6, L7 and L8"
    assert not ls.ready(found)


def test_blank_marks_count_as_cash_only_while_none_is_marked():
    blank = [{**lu, "marker": ""} for lu in LINEUPS]
    assert {s.kind for s in ls.states(blank, [])} == {"cash"}
    gpp_only = [{**lu, "marker": "GPP" if lu["label"] == "L7" else ""} for lu in LINEUPS]
    assert [s.label for s in ls.gpp(ls.states(gpp_only, []))] == ["L7"]


def test_salary_stack_and_points_come_from_the_edge():
    cols = ("Name", "Position", "Team", "Opp", "Salary", "CalPts")
    rows = (
        ("Josh Allen", "QB", "BUF", "NE", "8000", "24"),
        ("Khalil Shakir", "WR", "BUF", "NE", "5000", "12"),
        ("Stefon Diggs", "WR", "NE", "BUF", "5200", "11"),
    )
    edge = [dict(zip(cols, r, strict=True)) for r in rows]
    names = ["Josh Allen", "", "", "Khalil Shakir", "Stefon Diggs", "", "", "", ""]
    (one,) = ls.states([{"label": "L1", "marker": "GPP", "names": names}], edge)
    assert (one.qb, one.mates, one.bring_back) == ("Josh Allen", ("Khalil Shakir",), ("Stefon Diggs",))
    assert one.left == 50000 - 18200 and one.calpts is None
    assert ls.states([], edge) == [] and not ls.ready([])


def test_chalk_words():
    assert [ls.chalk_word(x) for x in (0.45, 0.44, 0.30, 0.29, 0.19, None)] == [
        "chalk",
        "likely",
        "likely",
        "maybe",
        "",
        "",
    ]
