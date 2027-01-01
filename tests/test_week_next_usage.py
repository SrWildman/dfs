"""Who gets the ball, the practice sentence and the suggested starting pool: the data behind them."""

from __future__ import annotations

from test_week_next import inputs

from dfs import practice
from dfs import week_board as wb
from dfs.week_next import board, data, reasons, usage

EDGE = [
    {"Id": "1", "Name": "Ann Back", "Position": "RB", "Team": "SF"},
    {"Id": "2", "Name": "Cal Wide", "Position": "WR", "Team": "SF"},
]


def team(wk, tgt=30, car=20):
    return {"Team": "SF", "Wk": str(wk), "Opp": "PHI", "Plays": "60", "Pass%": "0.6", "PROE": "1.5"} | {
        "Pace": "30",
        "RZTrips": "3",
        "Tgt": str(tgt),
        "Car": str(car),
    }


def his(name, pos, wk, tgt="", car="", team="SF", snap="0.5"):
    return {"NameKey": name.lower(), "Name": name, "Team": team, "Position": pos, "Wk": str(wk)} | {
        "Snap%": snap,
        "Tgt": str(tgt),
        "Car": str(car),
        "RZ": "1",
    }


def test_a_missed_game_lowers_his_share_and_not_his_average():
    rows = [his("Ann Back", "RB", 1, 3, 10), his("Ann Back", "RB", 2, 3, 10), his("Cal Wide", "WR", 1, 9, 0)]
    w = usage.teams(EDGE, rows, [team(1), team(2)])["SF"]["w"]["5"]
    ann, cal = w["l"]
    assert (ann["id"], ann["g"], ann["t"], ann["c"]) == ("1", 2, [10.0, 3.0], [50.0, 10.0])
    assert (cal["g"], cal["t"]) == (1, [15.0, 9.0])  # nine of the sixty, and nine a game
    assert (w["g"], w["plays"], w["pass"], w["tgt"]) == (2, 60.0, 60.0, 30.0)


def test_a_window_is_the_teams_last_games_and_the_games_are_newest_first():
    weeks = [1, 2, 3, 5, 6]
    out = usage.teams(EDGE, [his("Ann Back", "RB", 2, 3, 10)], [team(w) for w in weeks])["SF"]
    assert out["w"]["3"]["l"] == [] and out["w"]["3"]["g"] == 3  # he last played before the last three
    assert out["w"]["5"]["l"][0]["g"] == 1
    assert [g[0] for g in out["games"]] == [6, 5, 3, 2, 1]


def test_a_quarterbacks_targets_are_blank_not_zero_and_a_trade_counts_only_his_games_here():
    rows = [his("Bo Arm", "QB", 1, "", 5), his("Cal Wide", "WR", 1, 6, 0, team="NYJ")]
    l1 = usage.teams(EDGE, rows, [team(1)])["SF"]["w"]["all"]["l"]
    assert [(p["n"], p["t"], p["id"]) for p in l1] == [("Bo Arm", [0.0, None], "")]
    assert l1[0]["to"] == "-"


def test_someone_who_left_says_where_he_is_now():
    rows = [
        his("Ann Back", "RB", 1, 3, 10),
        his("Old Hand", "WR", 1, 6, 0),
        his("Old Hand", "WR", 2, 6, 0, team="ATL"),
    ]
    moved = [{**EDGE[0], "Team": "NYJ"}, EDGE[1]]  # Ann has a salary with another team, Old Hand has none
    out = usage.teams(moved, rows, [team(1)])["SF"]["w"]["all"]["l"]
    assert {p["n"]: (p["id"], p["to"]) for p in out} == {"Ann Back": ("1", "NYJ"), "Old Hand": ("", "ATL")}
    assert usage.teams(EDGE, rows, [team(1)])["SF"]["w"]["all"]["l"][0]["to"] == ""


def test_no_weekly_file_is_no_team():
    assert usage.teams(EDGE, [], []) == {}


def test_the_practice_sentence_gives_each_day_a_sync_saw():
    steps = [("Wed", "DNP"), ("Thu", "Limited"), ("Fri", "Full")]
    said = "did not practice in the report read Wed, limited in practice in the one read Thu, "
    said += "practiced in full in the one read Fri"
    assert reasons.practice_text(steps) == said and reasons.practice_text([], "Fri", "Fri 9:00 am ET") == ""
    once = "did not practice in the report read Wed"
    assert reasons.practice_text(steps[:1], "Wed", "Wed 9:00 pm ET") == once
    # the same report read again after midnight is not a second missed practice
    assert (
        reasons.practice_text(steps[:1], "Fri", "Fri 12:28 am ET") == once + ". Last checked Fri 12:28 am ET"
    )


def why(avail, seen, said="Full Participation", missed=()):
    row = {**EDGE[0], "Avail": avail, "CalPts": "12"}
    found = reasons.players(
        [row],
        news={},
        report=[
            {
                "Name": "Ann Back",
                "Team": "SF",
                "practice_status": said,
                "report_primary_injury": "Ankle",
            }
        ],
        beneficiaries=[],
        matchups=[],
        changes=[],
        depth={},
        practice={"1": seen} if seen else {"2": "limited in practice in the report read Thu"},
        missed=missed,
    )
    return found["1"]["w"]


def test_the_trend_replaces_the_last_status_and_someone_with_no_status_is_told_too():
    assert why("Q", "limited in practice as of Thu") == [
        ["q", "Questionable (ankle), limited in practice as of Thu", ""]
    ]
    assert why("Q", "") == [["q", "Questionable (ankle), practiced in full", ""]]
    assert why("Q", "", said="") == [["q", "Questionable (ankle), no practice report read yet", ""]]
    assert why("", "did not practice", missed={"1"})[0][0] == "q"  # the amber of Who is out
    assert why("", "practiced in full as of Thu") == [
        [
            "n",
            "On the injury report (ankle) with no game status: practiced in full as of Thu",
            "",
        ]
    ]
    assert why("", "") == []


def test_a_practice_day_with_no_sync_is_said(tmp_path):
    inp = inputs(tmp_path)
    inp.practice = practice.WeekPractice({}, 2, ["Thu"])
    assert "No sync ran on Thu" in data.practice_note(inp)
    inp.practice = None
    assert data.practice_note(inp) == ""


def test_the_suggested_pool_is_the_old_pages_list(tmp_path):
    inp = inputs(tmp_path)
    first = board.start(inp)
    want = [(wb.pid(r), board.MARK[kind]) for r, kind in wb.starting_pool(wb.board(inp), {})]
    assert first and [(z["id"], z["m"]) for z in first] == want
    assert all(z["r"] for z in first)


def test_the_boards_facts_read_as_words():
    said = board._plain_facts("RB4: 1 carries + 1 targets a game · soft matchup (7 of 32 vs RB) · 21 carries")
    assert said == "RB4: 1 carry + 1 target a game, soft matchup, 21 carries"
    assert board._plain_facts("4.1 targets a game") == "4.1 targets a game"
    assert board._plain_facts("DAL implied 28.0") == "DAL is expected to score 28.0"
