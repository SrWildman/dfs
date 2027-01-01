"""Who gets the ball on each slate team: each player's share of its targets and carries, over three windows.

Pure over the two weekly files a full sync saves (`usage_weeks.csv`, `team_weeks.csv`). A window is the
TEAM's last games, so a player who missed some of them has a smaller share, which is what happened. His
per-game numbers are over the games he played. A player counts for the team he was on that week."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from dfs.player_join import normalize_name
from dfs.week_plays import num

WINDOWS = {"3": 3, "5": 5, "all": 99}  # the last three games, the last five, the season
LEAST = 0.02  # a smaller share of both is part of "everyone else"


def _mean(rows: list[dict], column: str, scale: float = 1.0, digits: int = 1) -> float | None:
    found = [v * scale for r in rows if (v := num(r.get(column))) is not None]
    return round(sum(found) / len(found), digits) if found else None


def _window(team_rows: list[dict], player_rows: list[dict], who: dict[tuple[str, str], dict]) -> dict:
    weeks = {num(r.get("Wk")) for r in team_rows}
    total = {k: sum(num(r.get(k)) or 0 for r in team_rows) for k in ("Tgt", "Car")}
    his: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in player_rows:
        if num(r.get("Wk")) in weeks:
            his[str(r.get("NameKey") or ""), str(r.get("Position") or "")].append(r)
    players = []
    for (name, pos), rows in his.items():
        share = {k: sum(num(r.get(k)) or 0 for r in rows) / total[k] if total[k] else 0.0 for k in total}
        if max(share.values()) < LEAST:
            continue
        players.append(
            {
                "id": who.get((name, pos), {}).get("id", ""),
                "to": who.get((name, pos), {}).get("to", "-"),
                "n": str(rows[-1].get("Name") or ""),
                "p": pos,
                "g": len(rows),
                "sn": _mean(rows, "Snap%", 100, 0),
                "t": [round(share["Tgt"] * 100, 1), _mean(rows, "Tgt")],
                "c": [round(share["Car"] * 100, 1), _mean(rows, "Car")],
                "rz": _mean(rows, "RZ"),
            }
        )
    players.sort(key=lambda p: (-(p["t"][0] + p["c"][0]), p["n"]))
    return {
        "g": len(team_rows),
        "plays": _mean(team_rows, "Plays"),
        "pass": _mean(team_rows, "Pass%", 100, 0),
        "proe": _mean(team_rows, "PROE"),
        "pace": _mean(team_rows, "Pace"),
        "rz": _mean(team_rows, "RZTrips"),
        "tgt": _mean(team_rows, "Tgt"),
        "car": _mean(team_rows, "Car"),
        "l": players,
    }


def teams(edge: list[dict], player_weeks: list[dict], team_weeks: list[dict]) -> dict[str, dict[str, Any]]:
    """Slate team -> each window's averages and players, and its games, newest first. Empty before a
    full sync."""
    slate = {str(r.get("Team")) for r in edge if r.get("Team")}
    priced: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in edge:
        priced[normalize_name(str(r.get("Name") or "")), str(r.get("Position") or "")].append(r)
    games, people = defaultdict(list), defaultdict(list)
    for r in team_weeks:
        games[str(r.get("Team"))].append(r)
    last: dict[tuple[str, str], str] = {}  # the team he last played for
    for r in sorted(player_weeks, key=lambda r: num(r.get("Wk")) or 0):
        people[str(r.get("Team"))].append(r)
        last[str(r.get("NameKey") or ""), str(r.get("Position") or "")] = str(r.get("Team"))

    def now(team: str) -> dict[tuple[str, str], dict]:
        """Who played for `team` -> his Id ("" when he has no salary on this slate) and where he is now: ""
        when still there, another team, or "-" when he has no salary and no later team."""
        out = {}
        for key in {(str(r.get("NameKey") or ""), str(r.get("Position") or "")) for r in people[team]}:
            rows = priced.get(key, [])
            row = next((r for r in rows if r.get("Team") == team), rows[0] if len(rows) == 1 else None)
            at = str(row.get("Team")) if row else last.get(key, team)
            there = at == team
            out[key] = {
                "id": str(row.get("Id") or "") if row else "",
                "to": ("" if row else "-") if there else at,
            }
        return out

    out = {}
    for team in sorted(slate & set(games)):
        who = now(team)
        rows = sorted(games[team], key=lambda r: num(r.get("Wk")) or 0)
        out[team] = {
            "w": {k: _window(rows[-n:], people[team], who) for k, n in WINDOWS.items()},
            "games": [
                [
                    int(num(r.get("Wk")) or 0),
                    str(r.get("Opp") or ""),
                    _mean([r], "Plays", 1, 0),
                    _mean([r], "Pass%", 100, 0),
                    _mean([r], "PROE"),
                    _mean([r], "Pace"),
                    _mean([r], "RZTrips", 1, 0),
                ]
                for r in reversed(rows)
            ],
        }
    return out
