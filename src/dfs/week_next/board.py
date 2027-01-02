"""The Build views' data: every player, game and stack on the slate, and the week sync by sync.

Pure over what `read` loads from `data/current/` and the week's change log. Nothing is estimated here: a
number that is not in a synced file is None and the page says so. The one fitted number is `flex_line`, the
single salary line for RB, WR and TE together (docs/CALCULATIONS.md, "Flex value")."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from dfs import derived, news_store, week_page
from dfs import practice as practice_reports
from dfs import week_board as wb
from dfs.player_join import normalize_name
from dfs.sources.edge import pool_mark
from dfs.week_inputs import WeekInputs, _read_csv
from dfs.week_next import models, odds, reasons, usage
from dfs.week_plays import num

FLEX = ("RB", "WR", "TE")
POSITIONS = ("QB", *FLEX, "DST")
SHOWN = 5.0  # CalPts from which a player is on the charts (the Table and search have everyone)
MAX_STEPS = 12  # the replay keeps the syncs that moved the most
MARK = {"Cash": "C", "GPP": "G"}
ET = ZoneInfo("America/New_York")
TAGS = {
    "Proj ▼": "Projection likely too high",
    "Proj ▼?": "Projection may be too high",
    "Proj ▲": "Projection likely too low",
    "Proj ▲?": "Projection may be too low",
    "FADE↓": "Scoring above his usage",
    "USAGE↑": "Share of carries up",
    "USAGE↓": "Share of carries down",
    "INJ+": "Gains work from an injury",
    "CHALK": "Chalk",
    "LEVERAGE": "More ceiling than ownership",
    "TFFB↓": "TFFB is well below the other sources",
    "TFFB↑": "TFFB is well above the other sources",
}
# The Numbers tab, and the Table's column sets: group -> (EdgeRaw column, label, format, percentile column).
# Formats: a digit is decimals, P a share shown as %, p already a percent, + signed, r a percentile, n a rank.
NUMBERS: dict[str, tuple[tuple[str, ...], ...]] = {
    "Projection": (
        ("CalPts", "Points", "1", "CalPts%ile"),
        ("ProjPts", "TFFB", "1", "ProjPts%ile"),
        ("SleeperPts", "Sleeper", "1"),
        ("FantasyProsPts", "FantasyPros", "1"),
        ("EspnPts", "ESPN", "1"),
        ("PropPts", "Props", "1"),
        ("AggPts", "Average without ESPN", "1", "AggPts%ile"),
        ("vs Price", "Value", "+"),
        ("Val", "TFFB points per $1K", "2", "Val%ile"),
        ("ValAdj", "Points and value together, rank at position", "r"),
    ),
    "Range": (
        ("Floor", "Floor", "1"),
        ("CeilM", "Ceiling", "1"),
        ("Ceiling", "TFFB ceiling, adjusted", "1", "Ceiling%ile"),
        ("CeilVal", "Adjusted ceiling per $1K", "2", "CeilVal%ile"),
        ("CeilPct", "TFFB ceiling rank", "r"),
        ("Hit3x%", "Reaches 3x salary", "p"),
        ("Boom%", "Boom", "p"),
        ("Bust%", "Bust", "p"),
    ),
    "Ownership": (
        ("CashOwn", "Cash", "P"),
        ("GppOwn", "GPP", "P"),
        ("Own%", "TFFB", "P"),
        ("OurOwn", "Our own model", "P"),
        ("Leverage", "Leverage", "+"),
    ),
    "Role lately": (
        ("Snap%", "Snaps, last game", "P"),
        ("Tgt%", "Team targets", "P", "Tgt%ile"),
        ("Rush%", "Team carries", "P", "Rush%ile"),
        ("WOPR", "WOPR", "2", "WOPR%ile"),
        ("RZ/G", "Red zone chances a game", "1", "RZ/G%ile"),
        ("HVT/G", "High-value touches a game", "1", "HVT/G%ile"),
        ("TPRR~", "Targets per route, est.", "2"),
        ("TPRR~ L3", "Same, last three", "2"),
        ("xFP/G", "Expected points a game", "1", "xFP/G%ile"),
        ("xFP Szn", "Expected points, season", "1"),
        ("xFP trend", "Expected points trend", "+"),
        ("xFP Rec%", "Share from receiving", "P"),
    ),
    "Last five games": (
        ("Snap% L5", "Snaps", "P"),
        ("Tgt L5", "Targets", "1"),
        ("Car L5", "Carries", "1"),
        ("DK L5", "DraftKings points", "1"),
    ),
    "For his price": (
        ("xFP/$", "Expected points per $1K", "2"),
        ("Tgt/$", "Targets per $1K", "2"),
        ("HVT/$", "High-value touches per $1K", "2"),
        ("PriceGap", "Usage against price", "+"),
    ),
    "Game": (
        ("OverUnder", "Game total", "1"),
        ("TotMove", "Total moved", "+"),
        ("Spread", "Spread", "+"),
        ("SpdMove", "Spread moved", "+"),
        ("TmRank", "Salary rank on his team", "n"),
        ("GameEnv", "Game environment", "r"),
        ("Pace", "Seconds per play", "1"),
        ("PROE", "Pass rate over expected", "+"),
        ("Expl%", "Explosive plays", "p"),
        ("OppPosRank", "Matchup rank, 1 is softest", "n"),
        ("OppEPA", "Opponent EPA allowed", "3"),
        ("Wind", "Wind mph", "0"),
    ),
}
COLUMNS = tuple(c for group in NUMBERS.values() for c in group)
# EdgeRaw columns shown somewhere else on the page, or that only name or key a row
ELSEWHERE = frozenset(
    "Name Position Team Opp Salary Avail Flags Flag OwnStatus Edge Kickoff GameStart Stadium Roof Id NameKey"
    " GameID GAME CEIL MOVE ImpliedMove WX USAGE SRC OWN OPP$".split()
)


@dataclass
class Files:
    """The synced files the Build views read beside `edge.csv` (each empty when a sync has not written it)."""

    extra: dict[str, dict] = field(default_factory=dict)  # edge_finder/players.csv by Id
    beneficiaries: list[dict] = field(default_factory=list)
    matchups: list[dict] = field(default_factory=list)
    depth: dict[tuple[str, str, str], int] = field(default_factory=dict)
    log: dict[str, list[dict]] = field(default_factory=dict)  # name key|team -> his games, newest first
    dk_average: dict[str, float | None] = field(default_factory=dict)
    games: dict[str, dict] = field(default_factory=dict)  # by GameId
    weather: dict[str, dict] = field(default_factory=dict)
    pace: dict[str, dict] = field(default_factory=dict)  # TFFB's game pace score by team
    teams: dict[str, dict] = field(default_factory=dict)  # pbp.csv by team
    odds: dict[str, dict] = field(default_factory=dict)
    sos: dict[str, dict[str, dict]] = field(default_factory=dict)  # position -> the team whose matchup it is
    report: list[dict] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)


def read(inp: WeekInputs) -> Files:
    here = inp.data_dir / "current"

    def rows(name: str) -> list[dict]:
        return _read_csv(here / name)

    def by(name: str, key: str) -> dict[str, dict]:
        return {str(r.get(key) or ""): r for r in rows(name)}

    log: dict[str, list[dict]] = defaultdict(list)
    for r in inp.usage_weeks or []:
        log[f"{r.get('NameKey')}|{r.get('Team')}"].append(r)
    for games in log.values():
        games.sort(key=lambda r: -(num(r.get("Wk")) or 0))
    depth = {
        (normalize_name(r["Name"]), r["Team"], r["Position"]): int(float(r["pos_rank"]))
        for r in rows("nflverse_depth.csv")
        if num(r.get("pos_rank")) is not None
    }
    return Files(
        extra=by("edge_finder/players.csv", "Id"),
        beneficiaries=rows("edge_finder/beneficiaries.csv"),
        matchups=rows("edge_finder/matchups.csv"),
        depth=depth,
        log=dict(log),
        dk_average={r.get("ID", ""): num(r.get("AvgPointsPerGame")) for r in rows("draftkings.csv")},
        games=by("nflverse_games.csv", "GameId"),
        weather=by("weather.csv", "GameId"),
        pace=by("tffb_gps.csv", "Team"),
        teams=by("pbp.csv", "Team"),
        odds=by("nfl_odds.csv", "abbr"),
        sos={p: by(f"sos_{p.lower()}.csv", "Team.1") for p in POSITIONS},
        report=[r for r in rows("nflverse_injuries.csv") if str(r.get("week")) == str(inp.week)],
        changes=_changes(inp),
    )


def _changes(inp: WeekInputs) -> list[dict]:
    path: Path = inp.data_dir / news_store.NEWS_SUBDIR / news_store.CHANGES_FILE
    try:
        return news_store.week_changes(inp.season, inp.week, path=path).to_dict("records")
    except Exception:  # noqa: BLE001 - the page never fails over the log
        return []


def _round(value: object, digits: int = 1, scale: float = 1.0) -> float | None:
    found = num(value)
    return None if found is None else round(found * scale, digits)


def _whole(value: object, scale: float = 1.0) -> int | None:
    found = num(value)
    return None if found is None else round(found * scale)


def _game(row: dict) -> list:
    """One past game: week, opponent, DK points, snap %, targets, carries."""
    return [
        _whole(row.get("Wk")),
        str(row.get("Opp") or ""),
        _round(row.get("DK")),
        _whole(row.get("Snap%"), 100),
        _whole(row.get("Tgt")),
        _whole(row.get("Car")),
    ]


def _number(row: dict, column: tuple[str, ...]) -> list | None:
    """`[value, percentile or None]` for one of `NUMBERS`, None when the file has nothing."""
    name, kind = column[0], column[2]
    value = num(row.get(name))
    if value is None:
        return None
    rank = num(row.get(column[3])) if len(column) > 3 else value if kind == "r" else None
    shown = value * 100 if kind == "P" else value
    return [round(shown, 3 if kind == "3" else 2), None if rank is None else round(rank)]


def player(row: dict, pool: dict[str, str], f: Files) -> dict[str, Any]:
    """One player for the charts and the panel. Keys are short because there are hundreds of them; the page's
    script lists what each one is."""
    pid, points = wb.pid(row), num(row.get("CalPts")) or 0.0
    name, mark = str(row.get("Name") or ""), MARK.get(pool_mark(pool.get(pid)), "")
    games = f.log.get(f"{normalize_name(name)}|{row.get('Team')}", [])
    return {
        "id": pid,
        "p": str(row.get("Position") or ""),
        "n": name,
        "sn": name if row.get("Position") == "DST" else reasons.last_name(name),
        "t": str(row.get("Team") or ""),
        "o": str(row.get("Opp") or ""),
        "s": int(num(row.get("Salary")) or 0),
        "c": round(points, 1),
        "v": _round(row.get("vs Price")),
        "own": _whole(row.get("CashOwn"), 100),
        "g": _whole(row.get("GppOwn"), 100),
        "ow": [_round(row.get("CashOwn"), 2, 100), _round(row.get("GppOwn"), 2, 100)],  # a lineup's sum
        "q": wb.avail(row),
        "f": _round(row.get("Floor")),
        "ce": _round(row.get("CeilM")),
        "m": mark,
        "k": int(points >= SHOWN or bool(mark)),
        "i": [
            _whole(row.get("Boom%")),
            _whole(row.get("Bust%")),
            _whole(row.get("Snap% L5"), 100),
            _round(row.get("Tgt L5")),
            _round(row.get("Car L5")),
            _whole(row.get("Tgt%"), 100),
            _whole(row.get("OppPosRank")),
        ],
        "l": [_game(g) for g in games[:5]],
    }


def detail(row: dict, call: dict, f: Files, words: Any = None) -> dict[str, Any]:
    """What the panel's Numbers, Weeks and Model tabs show for him. `words` puts a call in plain words."""
    words = words or _words
    key = (normalize_name(str(row.get("Name") or "")), str(row.get("Team") or ""))
    extra = f.extra.get(wb.pid(row), {})
    found = re.findall(r"Proj [▼▲]\??|FADE↓|USAGE[↑↓]|INJ\+", str(row.get("Edge") or ""))
    found += [t for t in str(row.get("Flags") or "").split() if t in TAGS]
    weeks = [
        [_whole(g.get("Wk")), str(g.get("Opp") or ""), _round(g.get("Snap%"), 0, 100), _whole(g.get("Tgt"))]
        + [_whole(g.get("Car")), _round(g.get("Air%"), 0, 100), _whole(g.get("RZ")), _whole(g.get("HVT"))]
        + [_round(g.get("DK"))]
        for g in f.log.get("|".join(key), [])
    ]
    return {
        "v": [_number(row, c) for c in COLUMNS],
        "tg": [[t, TAGS[t]] for t in dict.fromkeys(found)],
        "dp": f.depth.get((*key, str(row.get("Position")))),
        "lc": extra.get("LowConf") == "True",
        "gm": _whole(extra.get("Games")) or 0,
        "dv": f.dk_average.get(wb.pid(row)),
        "cl": [
            call.get("cash") or "",
            words(call.get("cash_reason")),
            call.get("gpp") or "",
            words(call.get("gpp_reason")),
            call.get("stack") or "",
            call.get("alt") or "",
            _round(call.get("opt_pct"), 1, 100),
            _round(call.get("lev"), 1, 100),
        ],
        "wk": weeks,
    }


# a name and his salary: every gap in cash chance below is after paying for the salary
PRICED = r"(.+? \(\$[\d,]+\))"
PLAIN = (  # the plays model's phrases, in words that need no glossary
    (
        r"FADE↓ \([^)]*?-?([\d.]+) pts\) applied; now (?:costs )?([\d.]+) points of Cash % "
        r"(?:behind|against) " + PRICED,
        r"Less \1 points for scoring above his usage. For the price, \3 has a cash chance \2 points better",
    ),
    (r"FADE↓ \([^)]*?-?([\d.]+) pts\) applied", r"Less \1 points for scoring above his usage"),
    (
        r"Costs ([\d.]+) points of Cash % against " + PRICED + " at the same price",
        r"For the price, \2 has a cash chance \1 points better",
    ),
    (r"Low Cash % for his price", "A low cash chance for his price"),
    (r"([\d.]+) more points of Cash % at the price", r"\1 points of cash chance for the price"),
    (r"Among the best Cash % at", "Among the best cash chances at"),
    (r"Best Cash % for his price", "Cash chance for his price"),
    (r"matches his best price alternative on Cash %", "as good as anyone at his price for cash"),
    (
        r"still beats his price alternatives by ([\d.]+) points of Cash %",
        r"still \1 points of cash chance better than anyone at his price",
    ),
    (r"points of Cash %", "points of cash chance"),
    # the chalk's gaps are in the double-up's cash chance, not in points he scores
    (r"(is only|by) ([\d.]+) points( better)?\)", r"\1 \2 points of cash chance\3)"),
    (r"is within -?([\d.]+) points\)", r"is within \1 points of cash chance)"),
    (r"How much of the double-up plays him", "Cash ownership"),
    (r"simulated top-1% lineups", "the best lineups we simulated"),
    (r"a 10th percentile of ([\d.]+) points", r"a bad day is about \1 points"),
    (r": NEUTRAL on what is left", ": neither a core play nor a fade"),
    (r": (?:CORE|PLAY) on what is left", ": still a play"),
    (r" points applied \(R\d+[^)]*\)", " points for it"),
)


def _words(text: object, doubtful: Iterable[str] = ()) -> str:
    """A call's reason in plain words. The plays model calls a doubtful player OUT (it treats both alike):
    `doubtful` names the ones the rest of the page calls doubtful."""
    out = str(text or "")
    for name in doubtful:
        out = out.replace(f"{name} OUT", f"{name} doubtful")
    for code, plain in (("CalPts", "points"), ("CashOwn", "cash ownership"), ("GppOwn", "GPP ownership")):
        out = out.replace(code, plain)
    for said, plain in PLAIN:
        out = re.sub(said, plain, out)
    return re.sub(r" \(R\d+[^)]*\)", "", out).replace(" -", " \u2212")


def flex_line(edge: list[dict]) -> list[float] | None:
    """`[points per $1,000, intercept]`: CalPts on salary, one straight line through RB, WR and TE together,
    fitted on the same rosterable players `vs Price` uses. None when there are too few to fit one."""
    frame = pd.DataFrame(edge)
    if frame.empty or not {"CalPts", "ProjPts", "Salary", "Position"} <= set(frame.columns):
        return None
    pool = derived.calpts_pool(frame) & frame["Position"].isin(FLEX)
    points = pd.to_numeric(frame.loc[pool, "CalPts"], errors="coerce")
    salary = pd.to_numeric(frame.loc[pool, "Salary"], errors="coerce") / 1000
    usable = points.notna() & salary.notna()
    if usable.sum() < 3 or salary[usable].nunique() < 2:
        return None
    slope, intercept = np.polyfit(salary[usable], points[usable], 1)
    return [round(float(slope), 4), round(float(intercept), 4)]


# -- the week, sync by sync


def _label(at: str) -> str:
    stamp = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(ET)
    return f"{stamp:%a} {stamp.hour % 12 or 12}:{stamp:%M} {'am' if stamp.hour < 12 else 'pm'}"


def _size(rows: list[dict]) -> float:
    """How much one sync changed, to choose which ones the replay keeps."""
    total = 0.0
    for r in rows:
        if r["field"] == "calpts":
            total += abs((num(r["after"]) or 0) - (num(r["before"]) or 0))
        elif r["field"] == "status":
            total += 5
        elif r["field"] == "cash_own" and num(r["before"]) is None:
            total += 1  # ownership arrives for everyone at once
    return total


def _steps(changes: list[dict]) -> list[str]:
    """The syncs to stop at, oldest first: the last one always, then the ones that moved the most."""
    by_sync: dict[str, list[dict]] = defaultdict(list)
    for r in changes:
        by_sync[r["at"]].append(r)
    every = sorted(by_sync)
    if len(every) <= MAX_STEPS:
        return every
    kept = sorted(every[:-1], key=lambda a: -_size(by_sync[a]))[: MAX_STEPS - 1]
    return sorted([*kept, every[-1]])


def _netted(rows: list[dict]) -> list[dict]:
    """One row per player and field, from the first `before` to the last `after`: a stop can cover several
    syncs, and what moved and moved back did not move."""
    out: dict[tuple, dict] = {}
    for r in sorted(rows, key=lambda r: r["at"]):
        key = (r["player_id"], r.get("team") if not r["player_id"] else "", r["field"])
        out[key] = {**r, "before": out[key]["before"] if key in out else r["before"]}
    return [r for r in out.values() if r["before"] != r["after"]]


def _short(name: str) -> str:
    """`C. McCaffrey`: a last name alone could be two people on one slate."""
    last = reasons.last_name(name)
    return f"{name[0]}. {last}" if name and last != name else name


def _caption(rows: list[dict], best: dict[str, float]) -> str:
    """One sync in a sentence: who was ruled out or is in doubt, whether ownership came, who moved most."""
    words = {"Q": "questionable", "D": "doubtful", "OUT": "out"}
    status = [
        r for r in rows if r["field"] == "status" and r["after"] in words and best.get(r["player_id"], 0) >= 6
    ]
    status.sort(key=lambda r: (r["after"] == "Q", -best[r["player_id"]]))
    status = status[:3]
    named = {r["name"] for r in status}
    moved = []
    for r in rows:
        before, after = num(r["before"]), num(r["after"])
        if r["field"] != "calpts" or before is None or after is None or r["name"] in named:
            continue
        if max(before, after) >= 7 and abs(after - before) >= 1:
            moved.append((abs(after - before), f"{_short(r['name'])} {before:.1f} to {after:.1f}"))
    moved.sort(key=lambda m: -m[0])
    parts = []
    if status:
        parts.append(", ".join(f"{_short(r['name'])} {words[r['after']]}" for r in status))
    if any(r["field"] == "cash_own" and num(r["before"]) is None and num(r["after"]) for r in rows):
        parts.append("Ownership arrives")
    if moved:
        parts.append(", ".join(text for _, text in moved[: 3 if len(status) < 2 else 2]))
    return ". ".join(parts) + "." if parts else "Small moves only."


def replay(edge: list[dict], changes: list[dict]) -> dict[str, Any]:
    """`cap`: each stop's `[when, what happened]`, the first being where the week started. `t`: player Id ->
    `[points, cash own, GPP own, status]`, each one value a stop (status None when it never changed). `gone`:
    players the field lost this week (a projection of 10 or more, now none), so the replay can show them."""
    steps = _steps(changes)
    if not steps:
        return {"cap": [["Now", ""]], "t": {}, "gone": []}
    best: dict[str, float] = defaultdict(float)
    mine: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in changes:
        mine[str(r["player_id"]), r["field"]].append(r)
        if r["field"] == "calpts":
            best[r["player_id"]] = max(best[r["player_id"]], num(r["before"]) or 0, num(r["after"]) or 0)
    caption_rows: dict[str, list[dict]] = defaultdict(list)
    for r in changes:  # a sync the replay skips is told at the next stop
        caption_rows[next(a for a in steps if a >= r["at"])].append(r)
    cap = [["Start of the week", "Where the week started, before the first sync in the log."]]
    cap += [[_label(a), _caption(_netted(caption_rows[a]), best)] for a in steps]

    def chain(pid: str, name: str, now: float | None, scale: int) -> list:
        rows = mine.get((pid, name))
        if not rows:
            return [now] * (len(steps) + 1)
        out = []
        for at in ("", *steps):
            past = [r for r in rows if r["at"] <= at]
            out.append(
                _round(past[-1]["after"] if past else rows[0]["before"], 1 if scale == 1 else 0, scale)
            )
        return [*out[:-1], now]

    def states(pid: str, now: str) -> list[str] | None:
        rows = mine.get((pid, "status"))
        if not rows:
            return None
        out = []
        for at in ("", *steps):
            past = [r for r in rows if r["at"] <= at]
            out.append(str((past[-1]["after"] if past else rows[0]["before"]) or ""))
        return [*out[:-1], now]

    out, gone = {}, []
    for row in edge:
        pid, points = wb.pid(row), num(row.get("CalPts")) or 0.0
        lost = best.get(pid, 0) >= 10 and points < 1
        if not pid or (points < 1 and not lost):
            continue
        out[pid] = [
            chain(pid, "calpts", round(points, 1), 1),
            chain(pid, "cash_own", _whole(row.get("CashOwn"), 100), 100),
            chain(pid, "gpp_own", _whole(row.get("GppOwn"), 100), 100),
            states(pid, wb.avail(row)),
        ]
        if lost:
            gone.append(pid)
    return {"cap": cap, "t": out, "gone": gone}


# -- the games


def _nflverse(team: str) -> str:
    return {"LAR": "LA", "JAC": "JAX"}.get(team, team)


def _averages(rows: list[dict]) -> list:
    """Plays and red-zone trips a game and pass rate, over a team's last five games."""
    last = sorted(rows, key=lambda r: num(r.get("Wk")) or 0)[-5:]
    if not last:
        return [None, None, None]

    def mean(name: str, scale: float = 1.0) -> float:
        return sum((num(r.get(name)) or 0) * scale for r in last) / len(last)

    return [round(mean("Plays"), 1), round(mean("RZTrips"), 1), round(mean("Pass%", 100))]


PER_PLAY = ("Pace", "PROE", "Expl%", "OffEPA/Pass", "OffEPA/Rush", "DefEPA/Pass", "DefEPA/Rush", "DefSucc%")


def games(edge: list[dict], f: Files, team_weeks: list[dict], lines: dict | None = None) -> dict[str, dict]:
    """Every game on the slate, highest total first: the line, where it is played, and each team's side."""
    from dfs import week_plays

    weeks: dict[str, list[dict]] = defaultdict(list)
    for r in team_weeks:
        weeks[str(r.get("Team"))].append(r)
    out = {}
    for g in week_plays.slate(edge):
        if not (g.away and g.home):
            continue
        ends = f"_{_nflverse(g.away)}_{_nflverse(g.home)}"
        gid = next((i for i in f.games if i.endswith(ends)), "")
        place, sky = f.games.get(gid, {}), f.weather.get(gid)
        home = next((r for r in edge if r.get("Team") == g.home), {})
        sides = {}
        for team in (g.away, g.home):
            feed, per_play = f.odds.get(team, {}), f.teams.get(team, {})
            sides[team] = {
                "gps": num(f.pace.get(team, {}).get("GPS")),
                "ml": str(feed.get("moneyline") or ""),
                "pb": [num(per_play.get(c)) for c in PER_PLAY],
                "wk": _averages(weeks.get(team, [])),
                "sos": {
                    p: [_whole(rows[team].get("Rank")), _round(rows[team].get("FPA"))]
                    for p, rows in f.sos.items()
                    if team in rows and num(rows[team].get("Rank")) is not None
                },
            }
        out[g.away + g.home] = {
            "a": g.away,
            "h": g.home,
            "ou": g.total,
            "sp": num(home.get("Spread")),
            "mv": odds.moves(g.home, lines or {}),
            "ia": _round(g.implied.get(g.away)),
            "ih": _round(g.implied.get(g.home)),
            "ko": g.kickoff or "",
            "st": str(place.get("Stadium") or ""),
            "rf": str(place.get("Roof") or ("retractable roof" if place else "")),
            "sf": str(place.get("Surface") or ""),
            "rest": [_whole(place.get("AwayRest")), _whole(place.get("HomeRest"))],
            "div": str(place.get("DivGame")) in ("1", "1.0", "True"),
            "wx": [_whole(sky.get(c)) for c in ("Temp", "Wind", "Gust")] + [num(sky.get("Precip"))]
            if sky and num(sky.get("Temp")) is not None
            else None,
            "t": sides,
        }
    return dict(sorted(out.items(), key=lambda kv: -(kv[1]["ou"] or 0)))


def stacks(rows: list[dict]) -> list[dict]:
    return [
        {
            "qb": r.get("qb", ""),
            "m": [m.strip() for m in str(r.get("mates") or "").split(",") if m.strip()],
            "s": int(num(r.get("salary")) or 0),
            "top": _round(r.get("top1"), 2, 100),
            "lift": _round(r.get("lift"), 2),
            "lev": _round(r.get("lev"), 2, 100),
        }
        for r in rows
        if r.get("qb")
    ]


def _day(at: datetime | None) -> str:
    return f"{at.astimezone(ET):%a}" if at else ""


def _at(at: datetime | None) -> str:
    return f"{at.astimezone(ET):%a %-I:%M %p} ET".replace("AM", "am").replace("PM", "pm") if at else ""


def missed(inp: WeekInputs) -> set[str]:
    """Everyone whose newest practice report this week says he did not practice."""
    trends = practice_reports.by_edge_id(inp.practice, inp.edge or [])
    return {pid for pid, t in trends.items() if t.latest == practice_reports.DNP}


def practice(inp: WeekInputs) -> dict[str, str]:
    """EdgeRaw Id -> his practice reports this week in words, for everyone a report named."""
    trends = practice_reports.by_edge_id(inp.practice, inp.edge or [])
    return {
        pid: text
        for pid, t in trends.items()
        if (text := reasons.practice_text(t.steps, _day(t.last_seen), _at(t.last_seen)))
    }


GOOD_OFFENSE = 24.0  # expected points at which the offense a defense faces counts against it
ROLE = {
    wb.VALUE: "good price",
    wb.CASH: "steady floor",
    wb.CHALK_CORE: "many will have him",
    wb.UPSIDE: "big-game chance",
}


def _plain_facts(why: str) -> str:
    """The board's facts line in the page's words: no matchup codes, "1 carry"."""
    out = re.sub(r" \(\d+ of 32 vs \w+\)", "", why).replace(" · ", ", ").replace("DK pts", "points")
    out = out.replace("a regular teammate is out", "a regular teammate is out or doubtful")
    out = re.sub(r"^(\w+) implied ([\d.]+)", r"\1 is expected to score \2", out)
    return re.sub(
        r"(?<![\d.])1 (carrie|target)s\b", lambda m: "1 carry" if m[1] == "carrie" else "1 target", out
    )


def _games(row: dict, log: list[dict]) -> str:
    """How many games his recent use is from, when that is not his last five weeks or so."""
    weeks = sorted((w for g in log if (w := _whole(g.get("Wk")))), reverse=True)[:5]
    if row.get("Position") == "DST" or not weeks:
        return ""
    if len(weeks) < 5:
        return f"from {len(weeks)} game{'s' if len(weeks) > 1 else ''}"
    return f"over five games back to Week {weeks[-1]}" if weeks[0] - weeks[-1] >= 7 else ""


def _against(said: str, row: dict) -> str:
    """Every fact is listed, so one that argues against him says so: a tough matchup, or a defense facing a
    good offense."""
    parts, low = [], []
    for part in said.split(", "):
        faces = re.search(r"^\w+ is expected to score ([\d.]+)$", part)
        bad = part == "tough matchup" or (faces and float(faces[1]) >= GOOD_OFFENSE)
        (low if bad else parts).append(part)
    return ", ".join(
        [
            *parts,
            *(f"against him: {p}" if row.get("Position") != "DST" else f"against them: {p}" for p in low),
        ]
    )


def start(inp: WeekInputs, lines: dict | None = None) -> list[dict]:
    """The suggested starting pool (`week_board.starting_pool`, the same list as the old page's button): who,
    for which pool, and why. Those already in his pool are on it too: the
    page leaves them out, and can list one again when he takes him out."""
    if not inp.edge:
        return []
    found = wb.board(inp)
    # the same players as the button's, told with the newest lines
    told = replace(inp, edge=odds.newest(inp.edge, lines or {}))
    about = {r.id: r for r in wb.board(told).rows()}
    log: dict[str, list[dict]] = defaultdict(list)
    for g in inp.usage_weeks or []:
        log[f"{g.get('NameKey')}|{g.get('Team')}"].append(g)

    def why(row: dict) -> str:
        said = _plain_facts(about[wb.pid(row)].why)
        said = _against(said, row)
        few = _games(row, log[f"{normalize_name(str(row.get('Name') or ''))}|{row.get('Team')}"])
        return re.sub(r" a game( lately)?", rf"\g<0>, {few}", said, count=1) if few else said

    return [
        {
            "id": wb.pid(row),
            "m": MARK[kind],
            "r": [ROLE[r] for r in about[wb.pid(row)].roles if r in ROLE],
            "y": why(row),
        }
        for row, kind in wb.starting_pool(found, {})
    ]


def payload(inp: WeekInputs, pool: dict[str, str], files: Files | None = None) -> dict[str, Any]:
    f = files if files is not None else read(inp)
    lines = odds.history(inp)
    edge = odds.newest([r for r in inp.edge or [] if wb.pid(r)], lines)
    past = replay(edge, f.changes)
    gone = set(past["gone"])
    calls = {(c.get("name"), c.get("team")): c for c in (inp.calls or {}).get("calls") or []}
    doubtful = [str(r.get("Name")) for r in edge if wb.avail(r) == "D"]

    def words(text: object) -> str:
        return _words(text, doubtful)

    shown = [r for r in edge if (num(r.get("CalPts")) or 0) >= 1 or pool.get(wb.pid(r)) or wb.pid(r) in gone]
    players = []
    for r in shown:
        p = player(r, pool, f)
        players.append({**p, "gone": 1, "k": 1} if p["id"] in gone else p)
    players.sort(key=lambda p: (-p["c"], p["n"]))
    return {
        "players": players,
        "why": reasons.players(
            shown,
            news=inp.news or {},
            report=f.report,
            beneficiaries=f.beneficiaries,
            matchups=f.matchups,
            changes=f.changes,
            depth=f.depth,
            practice=practice(inp),
            missed=missed(inp),
        ),
        "news": reasons.teams(inp.team_news or {}, edge),
        "columns": [[g, [[c[0], c[1], c[2]] for c in cols]] for g, cols in NUMBERS.items()],
        "detail": {
            wb.pid(r): detail(r, calls.get((r.get("Name"), r.get("Team")), {}), f, words) for r in shown
        },
        "replay": {"cap": past["cap"], "t": past["t"]},
        "games": games(edge, f, inp.team_weeks or [], lines),
        "stacks": stacks((inp.stacks or {}).get("rows") or []),
        "start": start(inp, lines),
        "models": models.payload(inp, edge, words),
        "props": dict(zip(("l", "note"), week_page.prop_lines(inp), strict=True)),
        "usage": usage.teams(edge, inp.usage_weeks or [], inp.team_weeks or []),
        "flex": flex_line(edge),
        "owned": any(num(r.get("CashOwn")) for r in edge) or any(num(r.get("GppOwn")) for r in edge),
    }
