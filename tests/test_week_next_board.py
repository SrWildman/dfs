"""The Build views' data: nothing invented, every EdgeRaw column has a home, the week replays as it was."""

from __future__ import annotations

import json

from dfs import derived
from dfs.week_next import board, reasons


def edge_row(name="Ann Back", pos="RB", team="SF", **more):
    base = {
        "Id": name,
        "Name": name,
        "Position": pos,
        "Team": team,
        "Opp": "PHI",
        "Salary": "5000",
        "CalPts": "12",
    }
    return {**base, **{k: str(v) for k, v in more.items()}}


def change(at, pid, field, before, after, **more):
    return {
        "at": at,
        "player_id": pid,
        "name": pid,
        "team": "SF",
        "field": field,
        "before": before,
        "after": after,
        **more,
    }


FRI, SAT = "2026-12-18T15:00:00+00:00", "2026-12-19T15:00:00+00:00"


def test_every_edge_column_has_a_home_on_the_page():
    shown = {c[0] for c in board.COLUMNS} | {c[3] for c in board.COLUMNS if len(c) > 3}
    assert set(derived.EDGE_COLUMNS) - shown - board.ELSEWHERE == set()


def test_a_missing_number_is_none_and_ownership_is_rounded_once():
    p = board.player(edge_row(CashOwn="0.5348", GppOwn=""), {"Ann Back": "Both"}, board.Files())
    assert (p["own"], p["g"], p["v"], p["m"]) == (53, None, None, "B")


def test_a_pooled_player_is_on_the_charts_whatever_he_projects():
    low = edge_row(CalPts="2")
    assert board.player(low, {}, board.Files())["k"] == 0
    assert board.player(low, {"Ann Back": "GPP"}, board.Files())["k"] == 1


def test_the_flex_line_is_one_straight_line_through_rb_wr_and_te():
    rows = [
        edge_row(f"P{i}", pos, Salary=4000 + 1000 * i, CalPts=2 * (4 + i) - 1, ProjPts=9)
        for i, pos in enumerate(("RB", "WR", "TE", "RB", "WR"))
    ]
    rows.append(edge_row("Q", "QB", Salary=8000, CalPts=99, ProjPts=99))  # a quarterback is not part of it
    assert board.flex_line(rows) == [2.0, -1.0]
    assert board.flex_line(rows[:1]) is None and board.flex_line([]) is None


def test_the_replay_ends_where_the_week_stands_and_starts_where_the_log_starts():
    edge = [edge_row("Ann", CalPts="14", CashOwn="0.3", Avail="Q"), edge_row("Gone", CalPts="0")]
    log = [
        change(FRI, "Ann", "calpts", "6.9", "12.0"),
        change(SAT, "Ann", "calpts", "12.0", "14.0"),
        change(SAT, "Ann", "cash_own", "", "0.3"),
        change(SAT, "Ann", "status", "", "Q"),
        change(SAT, "Gone", "calpts", "15.0", "0"),
    ]
    out = board.replay(edge, log)
    assert [c[0] for c in out["cap"]] == ["Start of the week", "Fri 10:00 am", "Sat 10:00 am"]
    assert out["t"]["Ann"] == [[6.9, 12.0, 14.0], [None, None, 30], [None, None, None], ["", "", "Q"]]
    assert out["gone"] == ["Gone"]
    assert "Ann questionable" in out["cap"][2][1] and "Ownership arrives" in out["cap"][2][1]


def test_a_week_with_no_log_has_nothing_to_replay():
    assert board.replay([edge_row()], []) == {"cap": [["Now", ""]], "t": {}, "gone": []}


def test_a_long_week_keeps_the_syncs_that_moved_the_most_and_always_the_last():
    log = [
        change(f"2026-12-{d:02d}T15:00:00+00:00", "Ann", "calpts", "10", str(10 + d)) for d in range(1, 21)
    ]
    steps = board._steps(log)
    assert len(steps) == board.MAX_STEPS and steps[-1].startswith("2026-12-20") and steps == sorted(steps)


def said(row, **more):
    empty = {"news": {}, "report": [], "beneficiaries": [], "matchups": [], "changes": [], "depth": {}}
    return [w[1] for w in reasons.players([row], **{**empty, **more})[row["Id"]]["w"]]


def test_low_snaps_are_said_even_when_his_sources_agree():
    row = edge_row(**{"Snap% L5": "0.2", "TFFB Pts": "12", "SleeperPts": "12.1"})
    assert said(row) == ["Played 20% of snaps over his last five games"]


def test_a_regular_with_split_sources_is_not_called_a_part_timer():
    row = edge_row(**{"Snap% L5": "0.9"})
    for column, value in zip(
        ("ProjPts", "SleeperPts", "FPPts", "EspnPts"), ("8", "15", "12", "12"), strict=True
    ):
        row[column] = value
    lines = said(row)
    assert not any("of snaps" in t for t in lines)


def test_a_doubtful_back_is_never_called_out():
    edge = [edge_row("Bo Lead", Avail="D"), edge_row("Ann Back")]
    lines = reasons.teams(
        {"SF": ["Lead back Lead out (78% of snaps)", "Lead out (RB1, 20% of SF's targets)"]}, edge
    )
    assert lines["SF"] == ["Lead back Lead doubtful (78% of snaps)"]


def test_a_stack_with_no_simulation_yet_is_still_valid_json():
    out = board.stacks(
        [{"qb": "A", "mates": "B, C", "salary": "", "top1": "", "lift": None, "lev": ""}, {"qb": ""}]
    )
    assert out == [{"qb": "A", "m": ["B", "C"], "s": 0, "top": None, "lift": None, "lev": None}]
    json.dumps(out, allow_nan=False)
