"""The Close and More views' data (`/api/season`, the Builds tab, the rules lines). The browser half is
`tests/test_week_next_season_browser.py`."""

from __future__ import annotations

import http.client
import json
import threading
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from test_week_plays import row
from test_week_writes import FakeSheet
from week_season_files import RESULTS, entry, save, write_log, write_season

from dfs import field_shape, week_inputs, week_server, week_writes
from dfs import sheet_suggested as ss
from dfs.week_next import builds, color_wars, lineups, season

TOKEN = "tok-" + "x" * 20


@pytest.fixture
def data_dir(tmp_path):
    write_season(tmp_path / "data")
    return tmp_path / "data"


def test_a_closed_week_measures_each_contest_over_a_dollar_and_counts_every_dollar(data_dir):
    w = season.payload(data_dir, 2026, 9)["weeks"]["8"]
    assert (w["net"], w["n"], w["fee"], w["small"]) == (-1.4, 6, 25.0, 1)  # the $1 contest is in the money
    names = ["$10 GIANT Double Up", "$5 Screen Pass", "$4 Turkey", "Showdown $3 (DAL vs PHI)"]
    assert [c["n"] for c in w["c"]] == names  # and not in the results
    assert [c["can"] for c in w["c"]] == [True, True, True, False]  # no standings give a Showdown a line
    assert w["gs"] == {"thu": -4.0}
    assert w["h"] == [1, 0, 0, 1.6]
    double = w["c"][0]
    assert (double["p"], double["line"], double["pap"], double["fin"]) == (150.5, 140.5, 0.8, 0.8)
    assert double["won"] is True and w["c"][1]["won"] is False


def test_who_decided_it_says_whether_he_was_in_the_cash_lineup_only_a_gpp_or_neither(data_dir):
    w = season.payload(data_dir, 2026, 9)["weeks"]["8"]
    assert {d["n"]: d["w"] for d in w["dec"]} == {
        "Lead Back": "cash",
        "Only Gpp": "gpp",
        "Passed Over": "pool",
    }


def test_a_swing_never_names_a_player_already_in_that_lineup(data_dir):
    w = season.payload(data_dir, 2026, 9)["weeks"]["8"]
    assert [(s["a"], s["b"]) for s in w["sw"]] == [("Lead Back", "Passed Over")]  # and none from a GPP


def test_only_his_lineups_over_a_dollar_are_held_against_the_field_the_tool_and_the_winner(data_dir):
    w = season.payload(data_dir, 2026, 9)["weeks"]["8"]
    assert w["ex"] == [{"n": "Big Arm", "m": 1.0, "f": 0.2}]
    assert [(o["k"], o["d"]) for o in w["ov"]] == [("cash", -10.2)]
    # the other slate's 99.0 beats his 90.25, and is not this slate's
    assert [(z["f"], z["me"]) for z in w["won"]] == [("Double-ups", 150.5), ("Multi-entry GPPs", 90.25)]


def test_another_slates_lines_are_read_from_its_own_folder(data_dir):
    here = data_dir / "slates" / "thu" / "contests"
    here.mkdir(parents=True)
    line = "season,week,contest_key,format,fee,line,realized,SlateKey\n2026,8,t8,N-max GPP,4,101.5,99.0,thu\n"
    (here / "edge_at_lock.csv").write_text(line)
    w = season.payload(data_dir, 2026, 9)["weeks"]["8"]
    assert next(c for c in w["c"] if c["sl"] == "thu")["line"] == 101.5


def test_another_slates_page_reads_the_accounts_one_log(data_dir, monkeypatch):
    monkeypatch.setattr(week_server.paths, "DATA_DIR", data_dir)
    monkeypatch.setattr(week_server, "_slate_root", lambda: data_dir / "slates" / "thu")
    ctx = SimpleNamespace(data_dir=None, edits=None, season=2026, week=9)
    got = week_server.season_data(ctx)
    assert sorted(got["weeks"]) == ["7", "8"] and got["bank"]["bankroll"] == 132.6


def test_field_sizes_split_where_the_page_says_they_do(tmp_path):
    rows = [
        entry(3, f"k{i}", "NFL $5 GPP", "SE GPP", 5, 0, 1.0, 9, n)
        for i, n in enumerate((999, 1000, 2999, 3000))
    ]
    write_log(tmp_path, rows)
    got = season.payload(tmp_path, 2026, 3)["record"]["sz"]
    assert [(z["f"], z["s"]["n"]) for z in got] == [
        (f, n) for (_, _, f), n in zip(season.FIELD_SIZES, (1, 2, 1), strict=True)
    ]


def test_two_players_with_one_name_keep_the_first_as_the_injury_check_does():
    rows = [{"Name": "Same Name", "Id": "1"}, {"Name": "Same Name", "Id": "2"}]
    assert list(lineups.ids_by_name(rows).values()) == ["1"]


def test_the_fields_ownership_is_in_percent(monkeypatch):
    band = field_shape.Band(1.0, 1.25, 1.5)
    shape = SimpleNamespace(points=field_shape.Band(100.0, 120.0, 140.0), own=band, rough=False)
    monkeypatch.setattr(lineups.field_shape, "forecast", lambda *a: shape)
    monkeypatch.setattr(lineups.week_cash, "default_total", lambda inp: None)
    got = lineups.field(SimpleNamespace(edge=[]), None, None)
    assert got["cash"] == {"points": [100.0, 120.0, 140.0], "own": [100.0, 125.0, 150.0], "rough": False}


def test_a_week_with_only_its_log_still_shows_and_an_unplayed_one_does_not(data_dir):
    weeks = season.payload(data_dir, 2026, 9)["weeks"]
    assert sorted(weeks) == ["7", "8"]
    assert weeks["7"]["closed"] is False and weeks["7"]["c"][0]["line"] is None


def test_no_opponent_is_named_anywhere(data_dir):
    assert "RivalName" not in json.dumps(season.payload(data_dir, 2026, 9))


def test_the_money_and_the_leagues_come_apart_into_their_parts(data_dir):
    got = season.payload(data_dir, 2026, 9)
    assert got["bank"]["cur"][1] == ["8", 5.6, 12.0, None, 132.6]
    (lg,) = got["leagues"]["l"]
    assert (lg["team"], lg["odds"], lg["needs"]) == ("My Team", "playoffs 60%, bye 3%", "TE -2.2/wk (#10)")
    assert lg["trade"][0] == "give One Man"
    assert [y[0] for y in got["record"]["yr"]] == [2025, 2026]


def test_the_payload_is_read_again_when_a_file_changes(data_dir):
    assert season.payload(data_dir, 2026, 9)["bank"]["bankroll"] == 132.6
    path = data_dir / "week" / "inputs" / "2026-wk09-bankroll.json"
    path.write_text(path.read_text().replace('"bankroll": 132.6', '"bankroll": 150.0'))
    assert season.payload(data_dir, 2026, 9)["bank"]["bankroll"] == 150.0


def test_an_empty_season_is_empty_and_never_an_error(tmp_path):
    got = season.payload(tmp_path, 2026, 1)
    assert got["weeks"] == {} and got["bank"] is None and got["leagues"] is None


# -- Color Wars ----------------------------------------------------------------------------------------------


def test_color_scores_count_once_all_three_are_typed_and_find_their_nine(data_dir):
    got = color_wars.payload(RESULTS, [], data_dir, 2026)
    assert got["weeks"] == {"8": {"Red": 99.5, "Blue": 120.0, "Black": 88.1}}  # the average row is not a week
    assert got["names"]["Blue"] == "Blue/Green"
    (nine,) = got["nines"]["8"]
    assert nine["c"] == "Blue" and nine["fin"] == 0.6
    assert nine["l"] == [["Big Arm", "DET", 31.0], ["Lead Back", "SF", None]]


def test_an_unread_results_tab_is_not_an_empty_one(data_dir):
    assert color_wars.payload(None, [], data_dir, 2026)["read"] is False
    assert color_wars.payload([], [], data_dir, 2026)["read"] is True


def slate(team, **kw):
    spots = ["QB", "RB", "RB", "RB", "WR", "WR", "WR", "WR", "TE", "DST"]
    return [row(f"{team} {p}{i}", p, team, "NYJ", 5000, 20.0 - i, **kw) for i, p in enumerate(spots)]


def test_the_best_nine_is_legal_healthy_and_from_its_own_teams():
    edge = slate("KC") + slate("DET")
    edge[1]["Avail"] = "OUT"
    got = color_wars.best(edge)
    by_id = {r["Id"]: r for r in edge}
    red = [by_id[i] for i in got["Red"]]
    assert len(red) == 9 and {r["Team"] for r in red} == {"KC"}
    assert "KC RB1" not in [r["Name"] for r in red]
    assert sum(float(r["Salary"]) for r in red) <= color_wars.CAP
    assert got["Black"] == []  # nobody in those teams plays on this slate


# -- the Builds tab and the rules ---------------------------------------------------------------------------


def test_the_builds_tab_names_the_last_round_and_keeps_a_player_the_slate_lost(tmp_path):
    edge = [row("Big Arm", "QB", "DET", "CHI", 6300, 19.6)]
    build = {"number": 1, "kind": "cash", "title": "Cash  ·  150.1", "names": ["Big Arm", "Gone Man"]}
    inp = week_inputs.WeekInputs(
        season=2026,
        week=9,
        now=None,
        data_dir=tmp_path,
        edge=edge,
        suggest={"round": 2, "builds": [{**build, "metrics": {"projection": 150.12, "salary": 49900}}]},
    )
    got = builds.payload(inp)
    (one,) = got["last"]["l"]
    assert (one["t"], one["p"], one["k"]) == ("Cash", 150.1, [edge[0]["Id"], ""])
    assert got["rules"] is None and got["cash"] is None
    sheet = week_writes.LiveSheet(title="Week 9", rules={"Always use": "Big Arm"}, rules_found=True)
    assert builds.payload(inp, sheet)["rules"]["Always use"] == "Big Arm"


@pytest.fixture
def served(data_dir, tmp_path):
    sheet = FakeSheet()
    for i, label in enumerate(["Always use", "Never use"], start=2):
        sheet.put(ss.TAB, i, 0, label)
    for i, line in enumerate(RESULTS, start=1):
        for c, v in enumerate(line):
            sheet.put("Results", i, c, v)
    s = week_server.make_server(
        season=2026,
        week=9,
        token=TOKEN,
        read_only=False,
        data_dir=data_dir,
        log_path=tmp_path / "serve.log",
        edits=week_writes.SheetEdits(
            sheet, edge_tab="EdgeRaw", log_path=tmp_path / "edits.log", title="Week 9"
        ),
    )
    s.sheet = sheet
    threading.Thread(target=lambda: s.serve_forever(poll_interval=0.02), daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def ask(server, path, data=None, token=TOKEN):
    conn = http.client.HTTPConnection("127.0.0.1", server.ctx.port, timeout=5)
    body = None if data is None else json.dumps(data)
    headers = {"Host": f"127.0.0.1:{server.ctx.port}", "Content-Type": "application/json"}
    conn.request("GET" if data is None else "POST", f"{path}?t={token}", body, headers)
    r = conn.getresponse()
    return r.status, json.loads(r.read().decode() or "{}")


def test_the_season_route_needs_the_token_and_reads_the_results_tab(served):
    assert ask(served, "/api/season", token="wrong")[0] == 403
    status, got = ask(served, "/api/season")
    assert status == 200 and got["wars"]["weeks"]["8"]["Blue"] == 120.0 and "8" in got["weeks"]


def test_a_rules_line_is_written_only_over_what_the_page_showed(served):
    first = {"label": "Always use", "was": "", "text": "  Big   Arm "}
    assert ask(served, "/api/rules", first, token="wrong")[0] == 403
    assert ask(served, "/api/rules", first) == (200, {"label": "Always use", "text": "Big Arm"})
    status, said = ask(served, "/api/rules", {**first, "text": "Somebody"})
    assert status == 409 and said["current"] == {"Always use": "Big Arm"}


@pytest.mark.parametrize("text", ["=1+1", "+Nabers", "-Nabers", "@x", "x" * 501])
def test_a_rules_line_is_never_a_formula_or_an_essay(served, text):
    before = list(served.sheet.writes)
    assert ask(served, "/api/rules", {"label": "Always use", "was": "", "text": text})[0] == 400
    assert served.sheet.writes == before


def test_a_closed_week_keeps_its_rules(served):
    served.ctx.read_only = True
    status, _ = ask(served, "/api/rules", {"label": "Always use", "was": "", "text": "Big Arm"})
    assert status == 403 and served.sheet.writes == []


def test_a_tied_head_to_head_is_neither_won_nor_lost(tmp_path):
    rows = [
        entry(3, f"h{i}", "NFL $2 Head to Head", "H2H", 2, won, 100.0, 1, 2, "cash", f"R{i}")
        for i, won in enumerate((3.6, 1.8, 0))
    ]
    write_log(tmp_path, rows)
    assert season.payload(tmp_path, 2026, 3)["weeks"]["3"]["h"][:3] == [1, 1, 1]


def test_a_slate_of_its_own_is_never_counted_twice(tmp_path):
    thu = {"Slate": "other", "SlateKey": "thu"}
    write_log(
        tmp_path,
        [
            entry(3, "m1", "NFL $5 GPP", "N-max GPP", 5, 0, 90.0, 90, 100),
            entry(3, "t1", "NFL $4 Turkey", "N-max GPP", 4, 0, 90.0, 90, 100) | thu,
            entry(3, "t2", "NFL Showdown $3 (DAL vs PHI)", "N-max GPP", 3, 0, 60.0, 90, 100)
            | {"Game_Type": "Showdown Captain Mode", **thu},
        ],
    )
    log = season.Files(tmp_path, 2026).log.set_index("Contest_Key")
    for held, left in ((["m1"], {"thu": -7.0}), (["m1", "t2"], {"thu": -4.0}), (["m1", "t1", "t2"], {})):
        saved = log.loc[held].groupby("group")["net"].sum().to_dict()
        save(tmp_path, "close", 3, {"week": 3, "by_group": saved})
        got = season.payload(tmp_path, 2026, 4)["weeks"]["3"]
        assert got["gs"] == left and round(sum(saved.values()) + sum(left.values()), 2) == got["net"]


def _source(label, names, contests=()):
    return SimpleNamespace(label=label, kind="cash", names=tuple(names), contests=contests)


def _tab(label, names):
    return SimpleNamespace(label=label, kind="cash", mark="Cash", names=list(names))


EDGE = [{"Name": n, "Id": n.upper()} for n in "abcdefghijklmnopqrxyzuvw"]


def test_once_games_start_the_lineups_are_the_nines_he_entered_by_the_tabs_names():
    entered = [
        _source("Entered lineup 1", "jklmnopqr"),
        _source("Entered lineup 2", "acbfexghi", ("c", "d")),  # DraftKings' order, and a late swap: x for d
        _source("Entered lineup 3", "xyzabcjkl"),
    ]
    tab = [_tab("L1", "abcdefghi"), _tab("L2", "jklmnopqr"), _tab("L3", "uvwuvwuvw")]
    lock = SimpleNamespace(sources=entered, where="", lineups=tab)
    got, rest = lineups.lineups(lock, EDGE)
    assert [(z["t"], z["x"]) for z in got] == [("L2", 0), ("L1", 2), ("Entered lineup 3", 0)]
    assert "".join(got[1]["n"]) == "abcxefghi" and "".join(got[1]["k"]) == "ABCXEFGHI"  # never the tab's d
    assert "".join(got[1]["tab"]["n"]) == "abcdefghi" and "tab" not in got[2]
    assert [z["t"] for z in rest] == ["L3"]
    name = lineups.renamed(lock, got)
    assert name("In Entered lineup 2 and Entered lineup 3") == "In L1 and Entered lineup 3"
    assert name("Entered lineup 12") == "Entered lineup 12"
    lock.where = "the Lineups tab, read now"  # before the first kickoff
    assert [z["t"] for z in lineups.lineups(lock, EDGE)[0]] == ["L1", "L2", "L3"]


@pytest.mark.parametrize("typed", ["abcdeuvw-", "abcdeuvwx", "abcdefgh-"])
def test_a_draft_or_a_lineup_that_only_shares_a_few_is_not_the_one_he_entered(typed):
    tab = [_tab("L1", typed.replace("-", "")) if "-" not in typed else _tab("L1", [*typed[:8], ""])]
    lock = SimpleNamespace(sources=[_source("Entered lineup 1", "abcdefghi")], where="", lineups=tab)
    got, rest = lineups.lineups(lock, EDGE)
    assert [z["t"] for z in got] == ["Entered lineup 1"] and [z["t"] for z in rest] == ["L1"]


@pytest.mark.parametrize(("read", "live"), [("read now", True), ("as of the last sync", False)])
def test_his_plan_is_only_settled_by_a_tab_read_now(tmp_path, read, live):
    now = datetime(2026, 11, 8, 20, tzinfo=UTC)
    change = SimpleNamespace(
        player_id="7",
        key="k",
        name="A",
        kind="projection",
        seen=None,
        what="A: 10.0 to 8.5",
        d_points=-1.5,
        touches=("Entered lineup 1",),
        pooled=False,
    )
    lock = SimpleNamespace(
        state="lock",
        sources=(_source("Entered lineup 1", "abcdefghi"),),
        where="",
        lineups=[_tab("L1", "abcdefghi")],
        lineups_at=read,
        changes=SimpleNamespace(all=[change]),
        checks=[],
        base=SimpleNamespace(since="since Sat", at=now),
    )
    inp = week_inputs.WeekInputs(season=2026, week=9, now=now, data_dir=tmp_path, edge=[])
    got = lineups.payload(inp, None, lock)
    assert got["live"] is live and got["entered"] is True and got["lineups"][0]["t"] == "L1"
    assert got["moved"][0]["d"] == -1.5 and got["moved"][0]["what"] == "10.0 to 8.5"
    assert got["moved"][0]["in"] == ["L1"]  # by the name the page shows


def test_what_wins_and_how_his_pool_did_are_read_from_the_close(data_dir):
    here = data_dir / "contests"
    (here / "winners.csv").write_text(
        "measure,kind,top1,field,diff,n_top1,n_field,contests\n"
        "Stack + a bring-back,share,0.55,0.44,0.11,170,16800,39\n"
        "Salary left ($),mean,113.951,129.581,-15.6,170,16800,39\n"
    )
    (here / "h2h_bands.csv").write_text(
        "band,n,wins,losses,ties,win_rate\n<100,58,6,52,0,0.1034\n100-120,175,63,112,0,0.36\n"
    )
    (here / "pool_hits.csv").write_text(
        "season,week,pooled,pooled_hits,likes,likes_hits\n2026,8,56,28,13,3\n2026,7,0,0,0,0\n"
    )
    got = season.payload(data_dir, 2026, 9)
    assert got["wins"]["contests"] == 39
    assert got["wins"]["rows"] == [
        ["A stack and someone from the other team", 0.55, 0.44, "share"],
        ["Salary left over", 113.951, 129.581, "money"],
    ]
    assert got["wins"]["bands"] == [["Under 100", 58, 0.103], ["100 to 120", 175, 0.36]]
    assert got["weeks"]["8"]["pool"] == [56, 28, 13, 3]
    assert got["weeks"]["7"]["pool"] is None  # closed after the pool was cleared: nothing to say


def test_with_no_contest_files_there_is_nothing_to_show_and_no_error(data_dir):
    assert season.payload(data_dir, 2026, 9)["wins"] == {"contests": 0, "rows": [], "bands": []}
