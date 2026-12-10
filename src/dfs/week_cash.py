"""The cash card's facts: the Default across this week's builds, and how Sam's own cash edits have done.

Read from what the tool already saved; nothing here is typed in by hand. `same_nine` compares the Default
(each saved round's first cash build) with the round before it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path

from dfs import nfl_calendar
from dfs.week_inputs import WeekInputs, parse_time, read_json


@dataclass(frozen=True)
class CashRound:
    number: int
    at: datetime
    names: tuple[str, ...]


def cash_rounds(data_dir: Path, week: int) -> list[CashRound]:
    """Each saved round's Default (its first cash build), oldest first."""
    out = []
    for r in (read_json(data_dir / "suggest_state" / f"{week}.json") or {}).get("rounds") or []:
        at = parse_time(r.get("at"))
        cash = next((b for b in r.get("builds") or [] if b.get("kind") == "cash"), None)
        if at is not None and cash and cash.get("names"):
            out.append(CashRound(int(r.get("round") or 0), at, tuple(str(n) for n in cash["names"])))
    return sorted(out, key=lambda r: r.at)


@dataclass(frozen=True)
class SameNine:
    rounds: int  # this week's rounds with a cash build
    same: bool  # the same nine in every one
    out: tuple[str, ...] = ()  # the newest round against the one before it, when they differ
    into: tuple[str, ...] = ()


def same_nine(inp: WeekInputs) -> SameNine:
    start = datetime.combine(nfl_calendar.week_start_date(inp.week, inp.season), time.min).astimezone()
    rounds = [r for r in cash_rounds(inp.data_dir, inp.week) if start <= r.at <= inp.now]
    if len(rounds) < 2:
        return SameNine(len(rounds), True)
    now, was = set(rounds[-1].names), set(rounds[-2].names)
    return SameNine(
        len(rounds),
        all(set(r.names) == now for r in rounds),
        tuple(n for n in rounds[-2].names if n not in now),
        tuple(n for n in rounds[-1].names if n not in was),
    )
