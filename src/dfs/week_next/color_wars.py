"""Color Wars: Sam's three cheap lineups by jersey color, for fun, kept apart from every real result.

He types each week's three scores on the Results tab (the columns whose headers hold "/", like "Red/Orange");
the tool never writes them. The nine behind a score are found by matching it to his $1 entries that week."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from dfs.player_join import normalize_name
from dfs.week_next.season import FUN_FEE, _n, _rows, _whole
from dfs.week_plays import num

# the teams in each color, from the lineups he has entered (a team can wear two)
TEAMS = {
    "Red": frozenset("KC SF TB ATL ARI WAS DEN CLE CHI".split()),
    "Blue": frozenset("DET IND NYG BUF LAC LAR LA TEN SEA NE CHI HOU MIA JAX JAC NYJ PHI GB".split()),
    "Black": frozenset("LV NO CAR PIT BAL CIN JAX JAC MIN DAL NYG".split()),
}
TAB, RANGE = "Results", "A1:J40"
GONE = ("OUT", "IR", "D")
SPOTS = (("QB", 1, 1), ("RB", 2, 3), ("WR", 3, 4), ("TE", 1, 2), ("DST", 1, 1))
CAP = 50000


def scores(grid: list[list[Any]]) -> dict[str, Any]:
    """`{"names": {color: header}, "weeks": {week: {color: score}}}` from the Results tab: a week counts once
    all three scores are in."""
    if not grid:
        return {"names": {}, "weeks": {}}
    head = [str(c or "").strip() for c in grid[0]]
    at = {c: next((i for i, h in enumerate(head) if h.lower().startswith(c.lower())), None) for c in TEAMS}
    if any(i is None for i in at.values()):
        return {"names": {}, "weeks": {}}
    weeks = {}
    for row in grid[1:]:
        label = str(row[0]).strip() if row else ""
        got = {c: num(row[i]) if i < len(row) else None for c, i in at.items()}
        if label.isdigit() and all(got.values()):
            weeks[label] = {c: round(v, 2) for c, v in got.items()}
    return {"names": {c: head[i] for c, i in at.items()}, "weeks": weeks}


def nines(data_dir: Path, season: int, weeks: dict[str, dict[str, float]]) -> dict[str, list[dict]]:
    """Week -> each color's nine (`[name, team, points]`, best first) and how much of its contest it beat."""
    entered: dict[int, list[dict]] = {}
    for r in _rows(data_dir / "contests" / "edge_at_lock.csv"):
        if _whole(r["season"]) == season and (num(r.get("fee")) or 0) <= FUN_FEE:
            entered.setdefault(_whole(r["week"]) or 0, []).append(r)
    out = {}
    for week, by_color in weeks.items():
        mine = entered.get(int(week), [])
        scored = {
            normalize_name(r["Name"]): r
            for r in (_rows(data_dir / "results" / f"scored_{season}_w{int(week):02d}.csv") if mine else [])
        }
        found = []
        for color, score in by_color.items():
            r = next((r for r in mine if abs((num(r.get("realized")) or 0) - score) < 0.15), None)
            if r is None:
                continue
            nine = []
            for key in str(r.get("nine") or "").split("|"):
                p = scored.get(key, {})
                nine.append([p.get("Name") or key.title(), p.get("Team") or "", _n(p.get("DkActual"), 1)])
            nine.sort(key=lambda p: -(p[2] if p[2] is not None else -99))
            found.append({"c": color, "fin": _n(r.get("finish"), 3), "l": nine})
        if found:
            out[week] = found
    return out


def best(edge: list[dict]) -> dict[str, list[str]]:
    """Color -> the Ids of the highest projected legal nine from its teams this week ([] when none fits)."""
    from scipy.optimize import Bounds, LinearConstraint, milp

    out = {}
    for color, teams in TEAMS.items():
        pool = [
            r
            for r in edge
            if r.get("Team") in teams
            and r.get("Avail") not in GONE
            and (num(r.get("CalPts")) or 0) > 0
            and num(r.get("Salary"))
        ]
        order = {p: i for i, (p, _, _) in enumerate(SPOTS)}
        pool = [r for r in pool if r.get("Position") in order]
        out[color] = []
        if len(pool) < 9:
            continue
        rows = [[num(r["Salary"]) for r in pool], [1] * len(pool)]
        rows += [[float(r["Position"] == p) for r in pool] for p, _, _ in SPOTS]
        low, high = [0, 9, *(a for _, a, _ in SPOTS)], [CAP, 9, *(b for _, _, b in SPOTS)]
        solved = milp(
            -np.array([num(r["CalPts"]) for r in pool]),
            constraints=LinearConstraint(np.array(rows, float), low, high),
            integrality=np.ones(len(pool)),
            bounds=Bounds(0, 1),
        )
        if solved.x is None:
            continue
        nine = [r for r, x in zip(pool, solved.x, strict=True) if x > 0.5]
        nine.sort(key=lambda r: (order[r["Position"]], -(num(r["Salary"]) or 0)))
        out[color] = [str(r["Id"]) for r in nine]
    return out


def payload(grid: list[list[Any]] | None, edge: list[dict], data_dir: Path, season: int) -> dict[str, Any]:
    """`read` is False when the Results tab could not be read; then only this week's best nines are known."""
    found = scores(grid or [])
    return {
        "read": grid is not None,
        "names": found["names"],
        "weeks": found["weeks"],
        "nines": nines(data_dir, season, found["weeks"]),
        "best": best(edge),
    }
