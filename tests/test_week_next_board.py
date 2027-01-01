"""The Build views' data: nothing invented, every EdgeRaw column has a home, the week replays as it was."""

from __future__ import annotations

import json

from dfs import derived
from dfs.news_context import Fact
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
    row = edge_row(**{"Snap% L5": "0.2", "ProjPts": "12", "SleeperPts": "12.1"})
    assert said(row) == ["Played 20% of snaps over his last five games"]


def test_split_sources_are_said_with_who_is_low_and_who_is_high():
    row = edge_row(**{"Snap% L5": "0.9"})
    for column, value in (
        ("ProjPts", "8"),
        ("SleeperPts", "15"),
        ("FantasyProsPts", "12"),
        ("EspnPts", "12"),
    ):
        row[column] = value
    assert said(row) == ["Sources disagree: TFFB 8.0, Sleeper 15.0"]


def test_only_the_last_syncs_moves_are_called_the_last_sync():
    old = change(FRI, "Ann Back", "calpts", "5", "12")
    assert said(edge_row(), changes=[old, change(SAT, "Else", "calpts", "3", "4")]) == []
    assert said(edge_row(), changes=[old]) == ["Projection 5.0 to 12.0 in the last sync"]


def test_the_work_he_gains_says_who_is_out_and_how_sure_it_is():
    gain = {"Name": "Ann Back", "Team": "SF", "OutPlayers": "Bo Lead", "car_gain": "6.2", "xfp_gain": "5"}
    gain |= {"n": "3", "Method": "with-or-without"}
    edge = [edge_row(), edge_row("Bo Lead", Avail="D")]
    empty = {"news": {}, "report": [], "matchups": [], "changes": [], "depth": {}}
    told = lambda status: reasons.players(edge, beneficiaries=[gain | {"OutStatus": status}], **empty)  # noqa: E731
    assert told("out")["Ann Back"]["w"] == [
        ["u", "About 6 more carries a game, from 3 games without Lead", "Lead doubtful"]
    ]
    assert told("q")["Ann Back"]["w"][0][:2] == [
        "q",
        "If Lead sits: about 6 more carries a game, from 3 games without Lead",
    ]


def test_matchups_and_lines_keep_their_direction():
    row = edge_row(OverUnder="41.5", TotMove="-3", Spread="-3", SpdMove="-6.5")
    assert said(row) == ["Game total 44.5 to 41.5 this week", "SF favored by 3, was underdog by 3.5"]
    match = {"Position": "RB", "Team": "SF", "Reasons": "PHI allow +4.1 pts/g to RB above average"}
    soft, tough = (said(edge_row(), matchups=[match | {"Group": g}]) for g in ("top", "bottom"))
    assert soft == ["Soft matchup: PHI allows 4.1 more points a game to RBs than most"]
    assert tough[0].startswith("Tough matchup")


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


def test_doubtful_is_a_players_own_not_every_namesakes():
    edge = [edge_row("Al Smith", team="KC", Avail="D"), edge_row("Bo Smith", Avail="OUT"), edge_row()]
    lines = reasons.teams({"SF": ["Smith out (WR1, 30% of SF's targets)"], "KC": ["Smith out (RB1)"]}, edge)
    assert lines == {"SF": ["Smith out (WR1, 30% of SF's targets)"], "KC": ["Smith doubtful (RB1)"]}


def test_a_stop_that_covers_several_syncs_says_each_player_once():
    rows = [
        change(FRI, "Ann", "calpts", "20.3", "18.6"),
        change(SAT, "Ann", "calpts", "18.6", "20.2"),
        change(FRI, "Bo", "calpts", "9", "11"),
        change(SAT, "Bo", "calpts", "11", "14"),
    ]
    netted = [(r["name"], r["before"], r["after"]) for r in board._netted(rows)]
    assert netted == [("Ann", "20.3", "20.2"), ("Bo", "9", "14")]
    assert board._caption(board._netted(rows), {"Ann": 20.3, "Bo": 14}) == "Bo 9.0 to 14.0."


def test_the_replay_tells_a_skipped_sync_at_the_next_stop_and_what_came_back_not_at_all(monkeypatch):
    monkeypatch.setattr(board, "MAX_STEPS", 1)
    rows = [
        change(FRI, "Ann", "calpts", "20", "12"),
        change(SAT, "Ann", "calpts", "12", "20"),
        change(FRI, "Bo", "calpts", "9", "11"),
        change(SAT, "Bo", "calpts", "11", "14"),
        change(FRI, "Ann", "status", "Q", "D"),
        change(SAT, "Ann", "status", "D", "Q"),
    ]
    assert [c[1] for c in board.replay([], rows)["cap"]][1:] == ["Bo 9.0 to 14.0."]


def _game(**weather):
    away = edge_row("A", team="SF", OverUnder="45", Spread="3", Implied="21", Home="0")
    home = edge_row("B", team="PHI", OverUnder="45", Spread="-3", Implied="24", TotMove="1.5", SpdMove="-1")
    home["Opp"] = "SF"
    log = [
        change(FRI, "", "total", "44", "44.5") | {"team": "SF"},
        change(SAT, "", "total", "44.5", "45") | {"team": "SF"},
    ]
    files = board.Files(changes=log, games={"2026_17_SF_PHI": {}}, weather={"2026_17_SF_PHI": weather})
    return board.games([away, home], files, [])


def test_a_game_gives_each_team_its_own_points_and_its_line_from_the_weeks_first_odds():
    g = next(iter(_game(Temp="30").values()))
    points = {g["a"]: g["ia"], g["h"]: g["ih"]}
    assert points == {"SF": 21.0, "PHI": 24.0}
    assert g["op"] == ([43.5, -2.0] if g["h"] == "PHI" else [None, None])
    assert g["t"]["SF"]["to"] == [[1, 44.0, 44.5], [2, 44.5, 45.0]]


def test_weather_that_was_not_read_is_never_a_calm_dry_day():
    g = next(iter(_game(Temp="30", Wind="", Gust="", Precip="").values()))
    assert g["wx"] == [30, None, None, None]


def test_a_players_news_calls_his_own_teams_doubtful_man_doubtful_and_no_other():
    edge = [edge_row("Al Smith", team="KC", Avail="D"), edge_row("Bo Smith", Avail="OUT"), edge_row()]
    fact = [Fact("mate_out", "Smith out (WR1)", "up", short="Smith out")]
    got = reasons.players(
        edge,
        news={"Ann Back": fact, "Al Smith": fact},
        report=[],
        beneficiaries=[],
        matchups=[],
        changes=[],
        depth={},
    )
    texts = {r["Name"]: str(got[r["Id"]]["w"]) for r in edge}
    assert "Smith out (WR1)" in texts["Ann Back"] and "Smith doubtful (WR1)" in texts["Al Smith"]
