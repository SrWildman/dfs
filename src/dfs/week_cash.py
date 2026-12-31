"""The cash card's facts: the Default across this week's builds, and how Sam's own cash edits have done.

Read from what the tool already saved; nothing here is typed in by hand. `same_nine` compares the Default
(each saved round's first cash build) with the rounds before it; `own_edits` is his double-up lineup's score
minus the Default's, week by week, from the contest record and the scored weeks; `card_html` is the card
(expert review, item 5): the Default alone until a lineup is marked Cash, then his beside it.
"""

from __future__ import annotations

import csv
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from functools import lru_cache
from html import escape as e
from itertools import zip_longest
from pathlib import Path

from dfs import kickoff, lineup_state, nfl_calendar, week_playbook
from dfs.player_join import normalize_name
from dfs.week_board import last_name
from dfs.week_inputs import WeekInputs, parse_time, read_json
from dfs.week_plays import num


def _and(names: Sequence[str]) -> str:
    return lineup_state.and_list([last_name(n) for n in names])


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
    run: int  # how many of them, up to the newest, had its nine
    out: tuple[str, ...] = ()  # the newest round against the one before it, when they differ
    into: tuple[str, ...] = ()

    @property
    def same(self) -> bool:
        return self.run == self.rounds

    @property
    def text(self) -> str:
        """ "Same nine in all 3 builds." / "Changed: X out, Y in." / "" with one build."""
        if self.rounds < 2:
            return ""
        if self.run > 1:
            return f"Same nine in {'all' if self.same else 'the last'} {self.run} builds."
        return f"Changed: {_and(self.out)} out, {_and(self.into)} in."


def same_nine(inp: WeekInputs) -> SameNine:
    start = datetime.combine(nfl_calendar.week_start_date(inp.week, inp.season), time.min).astimezone()
    rounds = [r for r in cash_rounds(inp.data_dir, inp.week) if start <= r.at <= inp.now]
    if len(rounds) < 2:
        return SameNine(len(rounds), len(rounds))
    now, was = set(rounds[-1].names), set(rounds[-2].names)
    run = 0
    for r in reversed(rounds):
        if set(r.names) != now:
            break
        run += 1
    return SameNine(
        len(rounds),
        run,
        tuple(n for n in rounds[-2].names if n not in now),
        tuple(n for n in rounds[-1].names if n not in was),
    )


# -- his edits against the Default ---------------------------------------------------------------------------

CALL_AFTER = 10  # weeks before the average is anything but "too few to call"


def own_edits(data_dir: Path, season: int, before: int) -> dict[int, float]:
    """Week -> his double-up lineup's points minus the Default's (the last build's), for every week before
    `before` with both on file."""
    record = data_dir / "contests" / "decisions.csv"
    scored = [data_dir / "results" / f"scored_{season}_w{w:02d}.csv" for w in range(1, before)]
    builds = [data_dir / "suggest_state" / f"{w}.json" for w in range(1, before)]
    stamps = tuple(_stamp(p) for p in (record, *scored, *builds))
    return dict(_own_edits(str(data_dir), season, before, stamps))


def _stamp(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


@lru_cache(maxsize=4)
def _own_edits(data_dir: str, season: int, before: int, stamps: tuple) -> tuple[tuple[int, float], ...]:
    """`own_edits`, read once for each set of files (`stamps`: their times)."""
    d = Path(data_dir)
    his: dict[int, list[float]] = {}
    for r in _rows(d / "contests" / "decisions.csv"):
        points = num(r.get("points"))
        if r.get("format") == "Double Up" and r.get("season") == str(season) and points is not None:
            his.setdefault(int(r["week"]), []).append(points)
    out = []
    for week, points in sorted(his.items()):
        if week >= before:
            continue
        start = datetime.combine(nfl_calendar.week_start_date(week, season), time.min).astimezone()
        rounds = [r for r in cash_rounds(d, week) if start <= r.at < start + timedelta(days=7)]
        scored = {
            normalize_name(r.get("Name")): num(r.get("DkActual"))
            for r in _rows(d / "results" / f"scored_{season}_w{week:02d}.csv")
        }
        nine = [scored.get(normalize_name(n)) for n in rounds[-1].names] if rounds else []
        if nine and all(x is not None for x in nine):
            out.append((week, sum(points) / len(points) - sum(nine)))
    return tuple(out)


def _rows(path: Path) -> list[dict]:
    try:
        with path.open(newline="") as fh:
            return list(csv.DictReader(fh))
    except OSError:
        return []


def edits_text(gaps: dict[int, float]) -> str:
    """ "+2.5 points a week over the Default in 6 weeks. Too few to call.", "" with none."""
    if not gaps:
        return ""
    mean, n = statistics.mean(gaps.values()), len(gaps)
    side = "over" if mean >= 0 else "under"
    text = f"{mean:+.1f} points a week {side} the Default in {n} week{'s' if n != 1 else ''}."
    if n < CALL_AFTER:
        return text + " Too few to call."
    se = statistics.stdev(gaps.values()) / n**0.5
    return text if abs(mean) >= 2 * se else text + " Too close to call."


def doubles_text(ledger: dict | None) -> str:
    """ "22 of 50 cashed.": his own double-ups this season, from the ledger; "" when there are none."""
    row = next((r for r in (ledger or {}).get("rows") or [] if r.get("format") == "Double-up"), None)
    season = (row or {}).get("season") or {}
    n, share = num(season.get("n")), num(season.get("cash"))
    return f"{round(n * share / 100)} of {n:.0f} cashed." if n and share is not None else ""


# -- the card ------------------------------------------------------------------------------------------------

CARD_ID = "cash-lineup"
POSITIONS = ("QB", "RB", "WR", "TE", "DST")


def card_html(inp: WeekInputs, lineups: list[dict] | None) -> str:
    """The cash card; "" before a build has saved a Default. `lineups` is the Lineups tab's."""
    d = (inp.cash_core or {}).get("default") or {}
    if not d.get("names"):
        return ""
    mine = [s for s in lineup_state.states(lineups, inp.edge) if s.mark == "Cash"]
    nine = {normalize_name(n) for n in d["names"]}
    differ = [s for s in mine if {normalize_name(n) for n in s.names if n} != nine]
    same = [s for s in mine if s not in differ]
    rows = {normalize_name(r.get("Name")): r for r in inp.edge or []}
    parts = [_against(s, d, rows) for s in differ] if differ else [_nine(d)]
    if differ and same:
        are = "is" if len(same) == 1 else "are"
        parts.append(f"<p>{e(lineup_state.and_list([s.label for s in same]))} {are} the Default.</p>")
    nines = same_nine(inp).text
    if mine:
        edits = edits_text(own_edits(inp.data_dir, inp.season, inp.week))
        parts.append(f"<p><b>Your edits so far:</b> {e(edits)}</p>" if edits else "")
        parts.append(f"<p><b>Default:</b> {e(nines[:1].lower() + nines[1:])}</p>" if nines else "")
    elif nines:
        parts.append(f"<p>{e(nines)}{' Rebuild only for news.' if nines.startswith('Same') else ''}</p>")
    record = doubles_text(inp.ledger)
    parts.append(f"<p><b>Your double-ups this season:</b> {e(record)}</p>" if record else "")
    if not (inp.cash_core or {}).get("complete", True):
        parts.append('<p class="warn">The search was cut short: a better build may exist.</p>')
    stale, button = _from(inp, d)
    parts.append(f"<p>{button}</p>" if button else "")
    if differ:
        who = f"yours ({lineup_state.and_list([s.label for s in differ])}) and the Default"
    elif mine:
        who = f"yours ({lineup_state.and_list([s.label for s in mine])}) is the Default"
    else:
        who = "" if stale else "the Default"
    sub = " · ".join(x for x in (who, stale) if x)
    return (
        f'<section class="card cashcard" id="{CARD_ID}"><div class="card-head"><h2>Cash lineup</h2>'
        f'<span class="dim">{e(sub)}</span></div>{"".join(parts)}</section>'
    )


def _from(inp: WeekInputs, default: dict) -> tuple[str, str]:
    """("from Tue 9:09 pm ET, before ownership", the Build again button) when the numbers have moved on since
    the Default was built; ("", "") when it is up to date."""
    from dfs.week_page import BUILD_BUTTON, run_button

    at = parse_time((inp.cash_core or {}).get("at"))
    if at is None:
        return "", ""
    when = kickoff.format_et(at)
    button = run_button(BUILD_BUTTON[0], "Build again")
    if all(p.get("cash_own") is None for p in default.get("players") or []):
        return f"from {when}, before ownership", button
    synced = week_playbook.last_sync(inp)
    return (f"from {when}", button) if synced is not None and at < synced else ("", "")


def _points(name: str, rows: dict[str, dict], saved: dict[str, float | None]) -> float | None:
    """His CalPts now; what the build saved when the slate file has no number for him."""
    key = normalize_name(name)
    now = num((rows.get(key) or {}).get("CalPts"))
    return now if now is not None else saved.get(key)


def _whole(x: float | None) -> str:
    return "-" if x is None else f"{x:.0f}"


def _total(names: Sequence[str], rows: dict[str, dict], saved: dict[str, float | None]) -> float | None:
    points = [_points(n, rows, saved) for n in names]
    return sum(p or 0 for p in points) if names and all(p is not None for p in points) else None


def default_total(inp: WeekInputs) -> float | None:
    """The Default's nine in today's CalPts (`card_html`'s total beside his own); None before a build."""
    d = (inp.cash_core or {}).get("default") or {}
    rows = {normalize_name(r.get("Name")): r for r in inp.edge or []}
    return _total(d.get("names") or [], rows, _saved(d))


def _saved(default: dict) -> dict[str, float | None]:
    return {normalize_name(p.get("name")): num(p.get("projection")) for p in default.get("players") or []}


def _nine(default: dict) -> str:
    """The Default's nine, in DraftKings' slots, with the points its build gave it."""
    from dfs import cash_core as cc

    out = []
    for slot, p in zip(default.get("slots") or cc.SLOT_LABELS, default.get("players") or [], strict=False):
        salary = num(p.get("salary"))
        out.append(
            f'<div class="slotrow"><span class="sl">{e(slot)}</span><span><b>{e(p.get("name", ""))}</b> '
            f'<span class="tm">{e(p.get("team", ""))}</span></span>'
            f'<span class="num">{"-" if salary is None else f"${salary:,.0f}"}</span></div>'
        )
    total = num(default.get("projection"))
    left = num(default.get("left"))
    over = f" · ${left:,.0f} left" if left is not None else ""
    return f'{"".join(out)}<p class="tot"><b>{_whole(total)} points</b>{over}</p>'


def _against(state: lineup_state.LineupState, default: dict, rows: dict[str, dict]) -> str:
    """His lineup beside the Default: who differs, position by position, and both totals."""
    saved = _saved(default)
    place = {normalize_name(p.get("name")): p.get("position") for p in default.get("players") or []}

    def position(name: str) -> str:
        key = normalize_name(name)
        return str((rows.get(key) or {}).get("Position") or place.get(key) or "")

    yours = [n for n in state.names if n]
    keys = {normalize_name(n) for n in yours}
    theirs = {normalize_name(n) for n in default["names"]}
    body = []
    for pos in (*POSITIONS, ""):  # "" is a player of his the slate file does not have
        left = [n for n in yours if normalize_name(n) not in theirs and position(n) == pos]
        right = [n for n in default["names"] if normalize_name(n) not in keys and position(n) == pos]
        for mine, his in zip_longest(left, right, fillvalue=""):
            cells = "".join(
                f'<td title="{e(n)}">{e(last_name(n)) if n else ""}</td>'
                f'<td class="n">{_whole(_points(n, rows, saved)) if n else ""}</td>'
                for n in (mine, his)
            )
            body.append(f'<tr><td class="sl">{e(pos)}</td>{cells}</tr>')
    total = _whole(state.calpts) if state.finished else ""
    word = "All nine" if state.finished else e(state.text)
    both = [last_name(n) for n in yours if normalize_name(n) in theirs]
    return (
        f'<table class="vs"><tr><th></th><th>Yours, {e(state.label)}</th><th></th><th>Default</th><th></th>'
        "</tr>"
        f'{"".join(body)}<tr class="tot"><td></td><td>{word}</td><td class="n">{total}</td><td></td>'
        f'<td class="n">{_whole(_total(default["names"], rows, saved))}</td></tr></table>'
        + (f"<p><b>In both:</b> {e(', '.join(both))}.</p>" if both else "")
    )


CSS = """
.cashcard p{margin:0;padding:8px 0 0;font-size:13px;color:var(--ink-2)}
.cashcard p b{color:var(--ink);font-weight:600}.cashcard p.tot{font-size:14px;color:var(--ink)}
.cashcard .card-head{flex-wrap:wrap;gap:0 8px}.cashcard .dim{font-size:13px}
.cashcard .slotrow{grid-template-columns:40px minmax(0,1fr) auto;padding:5px 0}
.cashcard .runbtn{margin-left:0}.cashcard .slotrow .num{font-variant-numeric:tabular-nums}
table.vs{width:100%;border-collapse:collapse;font-size:14px}
table.vs th{font-weight:500;font-size:12px;color:var(--ink-3);text-align:left;padding:4px 6px}
table.vs td{padding:5px 6px;vertical-align:baseline}
table.vs .n{text-align:right;font-variant-numeric:tabular-nums;width:1%;white-space:nowrap}
table.vs .sl{font-size:11px;font-weight:600;color:var(--ink-2);width:1%;padding-left:0}
table.vs tr.tot td{font-weight:600;border-bottom:0;border-top:1px solid var(--line-2)}
"""
