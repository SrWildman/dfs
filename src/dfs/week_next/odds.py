"""The newest lines for the new Week page, all from one feed.

EdgeRaw's total and spread are TFFB's, and its moves are the odds feed's (`line_movement.diff_odds`). When
TFFB does not load, the first stand still while the second go on, so one cannot be taken from the other.
The page's own copy of the slate gets the odds feed's line now, and how far that line has moved this week.
Nothing saved, built or written to the sheet reads this copy."""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from dfs import kickoff
from dfs.nfl_calendar import week_start_date
from dfs.week_inputs import WeekInputs, _read_csv, parse_time
from dfs.week_plays import num

SAME_GAME = timedelta(days=3)  # a game moved to another day is still that game; last week's is further off
FIELDS = (("total", "OverUnder", "TotMove"), ("spread", "Spread", "SpdMove"))


def stamp(path: Path) -> datetime | None:
    """When a raw snapshot was saved, from its file name."""
    try:
        return datetime.strptime(path.stem + "+0000", "%Y%m%dT%H%M%SZ%z")
    except ValueError:
        return None


def snapshots(data_dir: Path, source: str) -> list[tuple[datetime, Path]]:
    found = [(at, p) for p in (data_dir / "raw" / source).glob("*.csv") if (at := stamp(p))]
    return sorted(found)


@lru_cache(maxsize=256)
def _saved(path: Path, size: int) -> dict[str, dict]:
    """A raw snapshot by team, read once. `size` is part of the key: one caught half written is read again."""
    return {str(r.get("abbr") or ""): r for r in _read_csv(path)}


def _when(row: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(row.get("date") or ""))
    except ValueError:
        return None


def history(inp: WeekInputs) -> dict[str, dict[str, list]]:
    """Team -> `total` and `spread`, each `[[when, line], ...]` this week, only where it changed."""
    newest = {str(r.get("abbr") or ""): r for r in _read_csv(inp.data_dir / "current" / "nfl_odds.csv")}
    if not newest or not inp.week:
        return {}
    since = week_start_date(inp.week, inp.season)
    seen = [
        (at, _saved(p, p.stat().st_size))
        for at, p in snapshots(inp.data_dir, "nfl_odds")
        if at.date() >= since
    ]
    read = parse_time((inp.manifest.get("nfl_odds") or {}).get("synced_at"))
    out: dict[str, dict[str, list]] = {}
    for team, row in newest.items():
        game, mine = _when(row), {"total": [], "spread": []}
        for at, rows in [*seen, (read or inp.now, newest)]:
            then = rows.get(team) or {}
            day = _when(then)
            if game is None or day is None or abs(day - game) > SAME_GAME:
                continue
            for field, steps in mine.items():
                line = num(str(then.get(field) or "").replace("PK", "0").replace("+", ""))
                if line is not None and (not steps or steps[-1][1] != line):
                    steps.append([at, line])
        out[team] = mine
    return out


def newest(edge: list[dict], lines: dict[str, dict[str, list]]) -> list[dict]:
    """The slate with each team's line now and its move this week. A team the feed does not have keeps
    TFFB's line, with no move: there is nothing of its own to measure one from."""
    out = []
    for row in edge:
        mine, fixed = lines.get(str(row.get("Team") or ""), {}), dict(row)
        for field, now, moved in FIELDS:
            steps = mine.get(field) or []
            fixed[moved] = round(steps[-1][1] - steps[0][1], 1) if steps else None
            if steps:
                fixed[now] = steps[-1][1]
        out.append(fixed)
    return out


def moves(home: str, lines: dict[str, dict[str, list]]) -> list[list[Any]]:
    """A game's moves this week, oldest first: [when, "total" or "spread", before, after], the home spread."""
    found = []
    for field in ("total", "spread"):
        steps = lines.get(home, {}).get(field) or []
        found += [[b[0], field, a[1], b[1]] for a, b in zip(steps, steps[1:], strict=False)]
    found.sort(key=lambda m: m[0])
    return [[kickoff.format_et(at).removesuffix(" ET"), *rest] for at, *rest in found]
