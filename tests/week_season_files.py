"""A small season on disk for the new page's Close and More tests: two closed weeks, one open one, no real
name or money. Column names are the real files'."""

from __future__ import annotations

import csv
import json

LOG = (
    "Sport,Game_Type,Entry_Key,Entry,Contest_Key,Contest_Date_EST,Place,Points,Winnings_Non_Ticket,"
    "Winnings_Ticket,Contest_Entries,Entry_Fee,Prize_Pool,Places_Paid,SlateKey,Season,Week,Slate,Series,Format,"
    "Matchup,Opponent,Entry_No,Entry_Max,Bankroll_Class,Format_Class,Multiple"
).split(",")
AT_LOCK = "season,week,contest_key,format,fee,line,realized,pct_calpts,finish,nine".split(",")
SWINGS = "season,week,contest_id,series,player,player_own,player_pts,alt,alt_own,alt_pts,swing".split(",")
CASH_NINE = ["Big Arm", "Lead Back", "Next Up"]


def entry(week, key, name, fmt, fee, won, points, place, size, cls="gpp", opponent="", season=2026):
    return {
        "Sport": "NFL",
        "Game_Type": "Classic",
        "Entry_Key": f"{season}{week}{key}",
        "Entry": name,
        "Contest_Key": key,
        "Contest_Date_EST": f"{season}-10-0{week % 9 + 1} 13:00:00",
        "Place": place,
        "Points": points,
        "Winnings_Non_Ticket": f"${won:.2f}",
        "Winnings_Ticket": "$0.00",
        "Contest_Entries": size,
        "Entry_Fee": f"${fee:.2f}",
        "Prize_Pool": f"${fee * size * 0.9:.2f}",
        "Season": season,
        "Week": week,
        "Slate": "main",
        "SlateKey": "main",
        "Series": name,
        "Format": fmt,
        "Opponent": opponent,
        "Format_Class": cls,
    }


def _csv(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        out = csv.DictWriter(fh, columns, restval="")
        out.writeheader()
        out.writerows(rows)


def write_log(data_dir, rows):
    _csv(data_dir / "contests" / "contest_log.csv", LOG, rows)


def save(data_dir, name, week, found, season=2026):
    path = data_dir / "week" / "inputs" / f"{season}-wk{week:02d}-{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(found))


def write_season(data_dir):
    """Week 7: no close, only the log. Week 8: closed, everything saved. Week 9 is the live week."""
    here = data_dir / "contests"
    _csv(
        here / "contest_log.csv",
        LOG,
        [
            entry(7, "a7", "NFL $5 Double Up", "Double Up", 5, 0, 101.0, 80, 100, "cash"),
            entry(
                8, "a8", "NFL $10 GIANT Double Up [Single Entry]", "Double Up", 10, 20, 150.5, 20, 100, "cash"
            ),
            entry(8, "b8", "NFL $5 Screen Pass", "N-max GPP", 5, 0, 90.25, 900, 1000),
            entry(8, "c8", "NFL $2 Head to Head", "H2H", 2, 3.6, 150.5, 1, 2, "cash", "RivalName"),
            entry(8, "s8", "NFL Showdown $3 (DAL vs PHI)", "Showdown", 3, 0, 60.0, 90, 100)
            | {"Game_Type": "Showdown Captain Mode"},
            entry(8, "t8", "NFL $4 Turkey", "N-max GPP", 4, 0, 99.0, 90, 100)
            | {"Slate": "other", "SlateKey": "thu"},
            entry(8, "d8", "NFL $1 Colors", "N-max GPP", 1, 0, 120.0, 400, 1000),
            entry(5, "z5", "NFL $5 Double Up", "Double Up", 5, 10, 160.0, 10, 100, "cash", season=2025),
        ],
    )
    lock = {"season": 2026, "week": 8}
    _csv(
        here / "edge_at_lock.csv",
        AT_LOCK,
        [
            {**lock, "contest_key": "a8", "format": "Double Up", "fee": 10, "line": 140.5, "realized": 150.5}
            | {"pct_calpts": 0.8, "finish": 0.8, "nine": "|".join(n.lower() for n in CASH_NINE)},
            {**lock, "contest_key": "b8", "format": "N-max GPP", "fee": 5, "line": 130.25, "realized": 90.25}
            | {"pct_calpts": 0.5, "finish": 0.1, "nine": "big arm|only gpp"},
            {**lock, "contest_key": "d8", "format": "N-max GPP", "fee": 1, "line": 130, "realized": 120.0}
            | {"finish": 0.6, "nine": "big arm|lead back"},
        ],
    )
    swing = {"season": 2026, "week": 8, "contest_id": "a8", "player_pts": 4.0, "alt_pts": 20.0, "swing": -6.0}
    _csv(
        here / "decision_swings.csv",
        SWINGS,
        [
            {**swing, "player": "Lead Back", "alt": "Passed Over"},
            {**swing, "player": "Big Arm", "alt": "Next Up"},
            {**swing, "contest_id": "b8", "player": "Only Gpp", "alt": "Gpp Miss", "swing": -30.0},
        ],
    )
    _csv(
        data_dir / "results" / "scored_2026_w08.csv",
        ["Name", "Team", "DkActual"],
        [{"Name": "Big Arm", "Team": "DET", "DkActual": 31.0}, {"Name": "Lead Back", "Team": "SF"}],
    )
    decided = {"position": "RB", "in_cashers": 0.47, "in_non_cashers": 0.03}
    save(
        data_dir,
        "close",
        8,
        {
            "percentile": {"8": 0.72},
            "decided": [
                {**decided, "name": "Lead Back", "tag": "you had him"},
                {**decided, "name": "Only Gpp", "tag": "a choice"},
                {**decided, "name": "Passed Over", "tag": "a choice"},
            ],
            "by_group": {"cash": 11.6, "fun": -6.0},
            "edge": {"weeks": {"8": {"edge": 4.0, "realized": 19.9}}},
            "scorecards": [
                {
                    "model": "Projection (CalPts vs TFFB)",
                    "status": "Proven",
                    "baseline": "the average: better 7 of 8 weeks",
                }
            ],
            "vs_default": {"season": {"lineups": 3, "overrides": 2, "gain": 9.0, "loss": -12.0, "weeks": 1}},
        },
    )
    save(
        data_dir,
        "scorecard",
        8,
        {
            "overrides": [
                {
                    "kind": "cash",
                    "entries": 1,
                    "delta": -10.2,
                    "into": [["Lead Back", 4.0]],
                    "out": [["Next Up", None]],
                    "points": 150.5,
                },
                {"kind": "gpp", "entries": 1, "delta": 40.0, "into": [], "out": [], "points": 120.0},
            ]
        },
    )
    save(
        data_dir,
        "field_review",
        8,
        {
            "formats": [
                {
                    "format": "Double Up",
                    "winner": {"points": 212.8, "names": ["Big Arm"], "shape": "DET QB + 1 WR/TE"},
                    "cash_line": {"points": 140.5},
                },
                {
                    "format": "N-max GPP",
                    "winner": {"points": 220.0, "names": ["Big Arm"], "shape": "no QB stack, bring-back"},
                    "cash_line": {"points": 130.0},
                },
                {
                    "format": "SE GPP",  # only a $1 one of his
                    "winner": {"points": 200.0, "names": ["Big Arm"], "shape": ""},
                    "cash_line": {"points": 130.0},
                },
            ]
        },
    )
    save(
        data_dir,
        "exposure_close",
        8,
        {
            "actual": {
                "rows": [
                    {"name": "Big Arm", "mine": 1.0, "field": 0.2},
                    {"name": "Lead Back", "mine": 0.5, "field": 0.9},  # only in his $1 lineup
                    {"name": "Never Had", "mine": 0.0, "field": 0.7},
                ]
            }
        },
    )
    save(
        data_dir,
        "numbers",
        8,
        {
            "week": 8,
            "projection": [{"week": 8, "calpts": 4.9, "tffb": 5.1}],
            "signals": [{"signal": "Proj ▼", "n": 40, "vs_cal": -0.1, "trust": "Not proven"}],
            "cash": {"all": {"n": 12, "shown": 0.7, "cashed": 0.5}},
        },
    )
    nets = [{"label": "7", "net": {"dfs": -5.0}, "ending": 95.0}]
    nets += [{"label": "8", "net": {"dfs": 5.6, "betting": 12.0}, "ending": 132.6}]
    save(
        data_dir,
        "bankroll",
        9,
        {
            "bankroll": 132.6,
            "budget": 250.0,
            "cost": 45.0,
            "budget_left": 205.0,
            "season_left": 0.73,
            "curve": nets,
        },
    )
    league = {
        "headline": [
            "Bourbon (Some League): My Team; playoffs 60%, bye 3%; needs TE -2.2/wk (#10), QB -0.1/wk (#8)"
        ],
        "alerts": ["SWAP WR One Man: Out -> start Two Man (bench, 9.5)"],
        "pickups": [
            "add Three Man (TE), drop Four Man | +17.0 value | $11-11 to win (1 similar claims); worth it"
        ],
        "ideas": ["[RB] give One Man | get Five Man (you add Six Man) | with Fool Proof | +30.1 value"],
    }
    (data_dir / "week" / "inputs" / "season_long.json").write_text(
        json.dumps({"saved_at": "2026-10-01T12:00:00+00:00", "leagues": {"Bourbon": league}})
    )


RESULTS = [["Week", "Total", "Red/Orange", "Blue/Green", "Black/White"], ["7", "", "", "", ""]]
RESULTS += [["8", "", "99.5", "120.0", "88.1"], ["Avg", "", "99.5", "120.0", "88.1"]]
