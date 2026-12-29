"""Real kickoff instants from TFFB's `GameStart`.

TFFB writes `GameStart` as **Eastern wall-clock time with a trailing "Z"**: `2026-09-20T16:05:00Z` is the
4:05 pm ET kickoff, not 4:05 pm UTC. Checked against nflverse's own kickoff times, which are published in
Eastern: 13:00, 16:05 and 16:25 match TFFB's strings exactly. Reading the "Z" literally puts every kickoff
four hours too early in the season's EDT weeks (five in EST, after the clocks change).

Everything that asks "has this game started?" must go through here: the late-swap check (`late_swap.py`),
the launcher's started/finished state (`cli.collect_launcher_state`) and the results loop's snapshot
selection (`results_loop.py`). Reading the column as UTC anywhere else reintroduces the bug.
"""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache

import pandas as pd

KICKOFF_TIMEZONE = "America/New_York"
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def kickoff_utc(values: pd.Series) -> pd.Series:
    """TFFB's `GameStart` strings as real UTC instants (NaT where blank or unparseable).

    The "Z" is dropped and the time localised to Eastern (DST-aware), then converted to UTC. The one
    hour a year that does not exist (spring forward) or occurs twice (fall back) becomes NaT; no game
    kicks off then."""
    naive = pd.to_datetime(values.astype(str).str.replace("Z", "", regex=False), errors="coerce")
    return naive.dt.tz_localize(KICKOFF_TIMEZONE, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")


def parse_kickoff(value: object) -> datetime | None:
    """One `GameStart` value as a timezone-aware UTC datetime, or None when it is blank or unparseable.

    A string is parsed once and remembered: a slate has a dozen kickoffs, and one draw of the Week page asks
    for them about 7,000 times (most of its time, before this)."""
    if isinstance(value, str):
        return _parse_text(value)
    if value is None or (isinstance(value, float) and pd.isna(value)) or not str(value).strip():
        return None
    return _parse(value)


@lru_cache(maxsize=4096)
def _parse_text(value: str) -> datetime | None:
    return _parse(value) if value.strip() else None


def _parse(value: object) -> datetime | None:
    parsed = kickoff_utc(pd.Series([value])).iloc[0]
    return None if pd.isna(parsed) else parsed.to_pydatetime()


def games_state(game_starts: pd.Series, now: datetime, finished_after_hours: float) -> tuple[bool, bool]:
    """`(any game has started, the last game has had `finished_after_hours` to finish)` at `now`.

    Both are False when no kickoff parses (nothing synced yet): never guess a state from missing data."""
    starts = kickoff_utc(game_starts).dropna()
    if starts.empty:
        return (False, False)
    stamp = pd.Timestamp(now)
    stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")
    started = bool((starts <= stamp).any())
    finished = started and (stamp - starts.max()).total_seconds() / 3600 >= finished_after_hours
    return (started, finished)


def _clock(moment: datetime) -> str:
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d} {'am' if moment.hour < 12 else 'pm'}"


def format_et(instant: datetime, *, suffix: bool = True) -> str:
    """A real instant as Eastern wall-clock text, e.g. `Wed 10:46 pm ET` (`Wed 10:46 pm` without the suffix).
    Naive datetimes are taken as UTC."""
    stamp = pd.Timestamp(instant)
    stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp
    local = stamp.tz_convert(KICKOFF_TIMEZONE).to_pydatetime()
    return f"{_DAYS[local.weekday()]} {_clock(local)}" + (" ET" if suffix else "")


def kickoff_label(value: object) -> str:
    """TFFB's `GameStart` string as the kickoff Sam reads, e.g. `Sun 1:00 pm`. The string is already Eastern
    wall-clock time (see the module docstring), so it is formatted as written, never converted. Blank for a
    blank or unparseable value."""
    parsed = parse_kickoff(value)
    if parsed is None:
        return ""
    return format_et(parsed, suffix=False)


def with_et(text: object) -> str:
    """A kickoff as the sheet writes it (`Sun 1:00 pm`) with its zone, for the page: every clock time there
    says ET (Sam reads it in Central). Anything that is not a time is returned as it is."""
    text = str(text or "")
    return f"{text} ET" if text.endswith((" am", " pm")) else text
