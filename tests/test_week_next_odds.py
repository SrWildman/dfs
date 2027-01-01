"""The page's lines all come from the odds feed: the line now, and its own move, with or without TFFB."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from dfs import week_inputs
from dfs.week_next import board, data, lineups, odds, reasons
from tests.test_week_next_board import change, edge_row

NOW = datetime(2026, 12, 18, 16, tzinfo=UTC)
GAME = "2026-12-20 13:00:00"


@pytest.fixture
def inp(tmp_path, monkeypatch):
    monkeypatch.setattr(odds, "week_start_date", lambda week, season: date(2026, 12, 15))

    def save(path, total, spread, day=GAME):
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [f"SF,{day},{spread},{total}", f"PHI,{day},{spread.replace('-', '+')},{total}"]
        path.write_text("\n".join(["abbr,date,spread,total", *rows]))

    raw = tmp_path / "raw" / "nfl_odds"
    save(raw / "20261213T120000Z.csv", "50.5", "-9.5")  # before this week
    save(raw / "20261215T120000Z.csv", "47.5", "-1.5", "2026-12-14 20:15:00")  # last week's game
    save(raw / "20261216T120000Z.csv", "41.5", "-17.5")
    save(raw / "20261217T120000Z.csv", "40.5", "")  # the feed had no spread for a while
    save(raw / "20261218T120000Z.csv", "40.5", "-15.5")
    save(tmp_path / "current" / "nfl_odds.csv", "38.5", "-15.5")
    edge = [
        edge_row("A", team="SF", OverUnder="41.5", Spread="-16.5", TotMove="-3", SpdMove="2", Home="1"),
        edge_row("B", team="PHI", OverUnder="41.5", Spread="16.5", TotMove="-3", SpdMove="-2", Opp="SF"),
        edge_row("C", team="KC", OverUnder="44.5", Spread="3", TotMove="1", Opp="LV"),
    ]
    manifest = {
        "nfl_odds": {"synced_at": "2026-12-18T15:30:00+00:00"},
        "edge": {"synced_at": "2026-12-18T15:31:00+00:00"},
        "projections": {"synced_at": "2026-12-18T15:30:00+00:00", "error": "never responded at https://x"},
    }
    return week_inputs.WeekInputs(
        season=2026, week=16, now=NOW, data_dir=tmp_path, edge=edge, manifest=manifest
    )


def test_a_line_and_its_move_are_the_odds_feeds_this_week(inp):
    lines = odds.history(inp)
    assert [v for _, v in lines["SF"]["total"]] == [41.5, 40.5, 38.5]
    assert [v for _, v in lines["SF"]["spread"]] == [-17.5, -15.5]  # a blank is not a move
    sf, phi, kc = odds.newest(inp.edge, lines)
    assert (sf["OverUnder"], sf["TotMove"], sf["Spread"], sf["SpdMove"]) == (38.5, -3.0, -15.5, 2.0)
    assert (phi["Spread"], phi["SpdMove"]) == (15.5, -2.0)
    # the feed does not have this one: TFFB's line stays, and no move is claimed for it
    assert (kc["OverUnder"], kc["TotMove"], kc["SpdMove"]) == ("44.5", None, None)
    assert inp.edge[0]["OverUnder"] == "41.5"  # the slate itself is never changed


def test_the_moves_a_game_lists_lead_to_the_line_it_shows(inp):
    lines = odds.history(inp)
    edge = odds.newest(inp.edge[:2], lines)
    game = next(iter(board.games(edge, board.Files(), [], lines).values()))
    totals = [m[2:] for m in game["mv"] if m[1] == "total"]
    assert totals == [[41.5, 40.5], [40.5, 38.5]] and totals[-1][1] == game["ou"]
    assert game["mv"][-1][0] == "Fri 10:30 am"
    assert (game["ih"], game["ia"]) in {(27.0, 11.5), (11.5, 27.0)}


def _why(row, **more):
    args = {"news": {}, "report": [], "beneficiaries": [], "matchups": [], "changes": [], "depth": {}} | more
    return [z[1] for z in reasons.players([row], **args)[row["Id"]]["w"]]


def test_matchup_is_said_only_when_the_defense_and_his_rank_say_it():
    spot = {"Position": "TE", "Team": "SF", "Group": "top"}
    defense = spot | {"Reasons": "PHI allow +3.0 pts/g to TE above average"}
    assert any(
        t.startswith("Soft matchup") for t in _why(edge_row(pos="TE", OppPosRank=3), matchups=[defense])
    )
    for row, m in (
        (edge_row(pos="TE", OppPosRank=31), defense),
        (edge_row(pos="TE", OppPosRank=3), spot | {"Reasons": "implied total 29.0"}),
    ):
        said = _why(row, matchups=[m])
        assert not any("matchup" in t for t in said) and any(t.startswith("Good scoring spot") for t in said)


def test_a_teams_expected_points_in_a_reason_are_the_newest_lines():
    spot = {"Position": "TE", "Team": "SF", "Group": "top", "Reasons": "implied total 29.0"}
    row = edge_row(pos="TE", OverUnder=38.5, Spread=-15.5)
    assert "Good scoring spot: team expected to score 27.0" in _why(row, matchups=[spot])


def test_a_jump_ownership_has_not_followed_is_said_until_it_does():
    jump = change("2026-12-18T10:00:00Z", "Ann Back", "calpts", "6.9", "15.3")
    moved = change("2026-12-18T11:00:00Z", "Ann Back", "cash_own", "0", "0.2")
    row = edge_row(CashOwn="0.0")
    assert any("has not moved" in t for t in _why(row, changes=[jump]))
    assert not any("has not moved" in t for t in _why(row, changes=[jump, moved]))
    assert not any("has not moved" in t for t in _why(row | {"Avail": "D"}, changes=[jump]))


def test_a_source_that_failed_says_when_it_last_loaded_and_what_to_do(inp):
    good = inp.data_dir / "raw" / "projections" / "20261218T052813Z.csv"
    good.parent.mkdir(parents=True)
    good.write_text("x\n")
    (inp.data_dir / "current" / "projections.csv").write_text("x\n")
    failed = next(s for s in data.sources(inp) if s["name"] == "projections")
    assert failed["state"] == "failed" and failed["at"] == "Fri 12:28 am ET"
    assert "http" not in failed["error"] and "dfs auth tffb" in failed["error"]


def test_an_old_read_is_a_date_and_one_not_in_use_is_not_claimed(inp):
    inp.manifest["odds_props"] = {"synced_at": "2026-12-18T15:30:00+00:00", "error": "no"}
    good = inp.data_dir / "raw" / "odds_props" / "20261205T204453Z.csv"
    good.parent.mkdir(parents=True)
    good.write_text("x\n")

    def at():
        return next(s for s in data.sources(inp) if s["name"] == "odds_props")["at"]

    assert at() == ""  # the new week emptied `current/`: nothing of it is on the page
    (inp.data_dir / "current" / "odds_props.csv").write_text("x\n")
    assert at() == "Dec 5"


def test_the_page_says_when_its_numbers_were_put_together(inp):
    assert lineups.last_read(inp) == datetime(2026, 12, 18, 15, 31, tzinfo=UTC)
    inp.manifest["edge"]["error"] = "broke"
    assert lineups.last_read(inp) is None


def test_recent_form_says_how_many_games_it_is_from():
    row = edge_row(pos="QB")
    assert board._games(row, [{"Wk": "16"}]) == "from 1 game"
    assert board._games(row, [{"Wk": str(w)} for w in (16, 8, 5, 4, 3)]) == "over five games back to Week 3"
    assert board._games(row, [{"Wk": str(w)} for w in (16, 15, 14, 13, 12, 11)]) == ""
