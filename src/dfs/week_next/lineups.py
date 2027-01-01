"""The Lock view's data: his lineups as the sheet holds them, the field on paper, what changed, what to check.

Pure, and read only: a swap on the page is a plan kept in the browser until he types it on the Lineups tab.
The page works out everything that depends on the plan (salary, open spots, who fits); this hands it what only
the server knows. Everything comes from the module that owns it (`lock_state`, `field_shape`, `inactives`)."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any

from dfs import field_shape, kickoff, lock_state, week_cash
from dfs import week_board as wb
from dfs.player_join import normalize_name
from dfs.week_inputs import WeekInputs, parse_time

INACTIVES = timedelta(minutes=90)  # teams name their inactives an hour and a half before kickoff
SLOTS = ("QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "DST")
CHECKS = ("entries", "pair", "wind")  # the ones his plan cannot change; the page works out the rest itself
KINDS = ("cash", "gpp")


def _ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def _band(band: field_shape.Band | None, scale: float = 1.0) -> list[float] | None:
    return None if band is None else [round(v * scale, 1) for v in (band.lo, band.mid, band.hi)]


def games(edge: Sequence[dict]) -> dict[str, dict]:
    """Team -> when its game starts and when its inactives are out, as an instant and in words."""
    out: dict[str, dict] = {}
    for row in edge:
        team, start = str(row.get("Team") or ""), kickoff.parse_kickoff(row.get("GameStart"))
        if team and start is not None and team not in out:
            out[team] = {
                "at": _ms(start),
                "t": kickoff.format_et(start, suffix=False),
                "w": kickoff.format_et(start - INACTIVES),
            }
    return out


def ids_by_name(edge: Sequence[dict]) -> dict[str, str]:
    """Name -> Id; of two players with one name, the first, as `inactives.check` has it."""
    out: dict[str, str] = {}
    for r in edge:
        if wb.pid(r):
            out.setdefault(normalize_name(r.get("Name")), wb.pid(r))
    return out


SAME_LINEUP = 6  # of nine: an entered lineup goes by the Lineups tab's name when they share this many players
GROUPS = ((0,), (1, 2), (3, 4, 5), (6,), (7,), (8,))  # the slots one position fills


def _nine(names: Sequence[str | None]) -> list[str]:
    return [str(n or "").strip() for n in (*names, *[""] * len(SLOTS))][: len(SLOTS)]


def pair_up(entered: Sequence[list[str]], tab: Sequence[list[str]]) -> dict[int, int]:
    """Entered lineup -> the tab's finished lineup it goes by, the closest pairs first and each used once."""
    sets = [[{normalize_name(n) for n in nine if n} for nine in side] for side in (entered, tab)]
    close = sorted(
        ((len(a & b), -i, -j) for i, a in enumerate(sets[0]) for j, b in enumerate(sets[1]) if all(tab[j])),
        reverse=True,
    )
    out: dict[int, int] = {}
    for n, i, j in close:
        if n >= SAME_LINEUP and -i not in out and -j not in out.values():
            out[-i] = -j
    return out


def in_order(nine: list[str], like: list[str]) -> list[str]:
    """`nine` with each position's players in the slots `like` has them: DraftKings' file has its own order,
    and a planned swap is kept by slot."""
    out = list(nine)
    for slots in GROUPS:
        here = [nine[j] for j in slots]
        names = [normalize_name(n) for n in here]
        placed = {j: here[names.index(k)] for j in slots if (k := normalize_name(like[j])) and k in names}
        rest = iter([n for n in here if n not in placed.values()])
        for j in slots:
            out[j] = placed[j] if j in placed else next(rest, "")
    return out


def has_started(lock: lock_state.LockView) -> bool:
    """Whether the lineups shown are the ones he entered: a game has started and his entries are recorded."""
    return bool(lock.sources) and not lock.where


def lineups(lock: lock_state.LockView, edge: Sequence[dict]) -> tuple[list[dict], list[dict]]:
    """(the lineups shown, the tab's other ones), each name as the slate's player Id; `n` keeps the name as
    typed: one the slate does not have still shows, and says so. Until a game starts they are the Lineups
    tab's. After, they are the nines he entered, whatever the tab says by then: `t` the tab's name for each,
    `tab` what the tab has for it. The tab's others come second: a swap may be planned on one."""
    ids = ids_by_name(edge)

    def keys(nine: list[str]) -> list[str]:
        return [ids.get(normalize_name(n), "") if n else "" for n in nine]

    def row(label: str, kind: str, mark: str, nine: list[str], contests: int = 0) -> dict:
        return {"t": label, "cash": kind == "cash", "mark": mark, "k": keys(nine), "n": nine, "x": contests}

    tab = [(s.label, s.kind, s.mark, _nine(s.names)) for s in lock.lineups]
    if not has_started(lock):
        return [row(*t) for t in tab], []
    entered = [_nine(s.names) for s in lock.sources]
    pairs, out = pair_up(entered, [t[3] for t in tab]), []
    for i, s in enumerate(lock.sources):
        if i not in pairs:
            out.append(row(s.label, s.kind, "", entered[i], len(s.contests)))
            continue
        label, _, mark, typed = tab[pairs[i]]
        r = row(label, s.kind, mark, in_order(entered[i], typed), len(s.contests))
        out.append({**r, "tab": {"k": keys(typed), "n": typed}})
    return out, [row(*t) for j, t in enumerate(tab) if j not in pairs.values()]


def renamed(lock: lock_state.LockView, shown: Sequence[dict]) -> Callable[[str], str]:
    """Text from `lock_state`, which names an entered lineup its own way, with the names the page shows."""
    names = {s.label: z["t"] for s, z in zip(lock.sources, shown, strict=False)} if has_started(lock) else {}
    if not names:
        return lambda text: text
    any_of = re.compile("|".join(rf"\b{re.escape(n)}(?!\d)" for n in sorted(names, key=len, reverse=True)))
    return lambda text: any_of.sub(lambda m: names[m[0]], text)


def field(inp: WeekInputs, now: datetime, first: datetime | None) -> dict[str, dict]:
    """The middle half of the field's points and ownership, for cash and for GPP; absent when it cannot be
    guessed yet. `rough` is the guess from the Default lineup, before ownership settles."""
    default, out = week_cash.default_total(inp), {}
    for kind in KINDS:
        f = field_shape.forecast(inp.edge, kind, default, first - now if first is not None else None)
        if f is not None:
            out[kind] = {"points": _band(f.points), "own": _band(f.own, 100), "rough": f.rough}
    return out


def moved(lock: lock_state.LockView, name: Callable[[str], str] = str) -> list[dict]:
    """What changed for players in his lineups or his pool, the ones with something better to play first."""
    return [
        {
            "id": r.player_id,
            "row": r.key,
            "what": r.what.removeprefix(f"{r.name}: ").removeprefix(f"{r.name} "),
            "at": "since " + kickoff.format_et(r.seen).removesuffix(" ET")
            if r.kind == "status" and r.seen
            else "",
            "d": None if r.d_points is None else round(r.d_points, 1),
            "in": [name(t) for t in r.touches],
            "pool": r.pooled,
        }
        for r in lock.changes.all
        if r.player_id
    ]


def last_read(inp: WeekInputs) -> datetime | None:
    """When the newest sync put the slate together, whether or not every source answered."""
    entry = inp.manifest.get("edge") or {}
    return None if entry.get("error") else parse_time(entry.get("synced_at"))


def payload(inp: WeekInputs, sheet, lock: lock_state.LockView | None) -> dict[str, Any] | None:  # noqa: ANN001
    if lock is None:
        return None
    edge = inp.edge or []
    starts = lock_state.kickoffs(edge)
    first = starts[0] if starts else None
    shown, rest = lineups(lock, edge)
    name = renamed(lock, shown)
    return {
        "now": _ms(inp.now),
        "state": lock.state,
        "synced": _ms(read) if (read := last_read(inp)) else None,
        "syncedAt": kickoff.format_et(read) if read else "",
        "first": _ms(first) if first else None,
        "firstAt": kickoff.format_et(first) if first else "",
        "lineups": shown,
        "rest": rest,
        "entered": has_started(lock),
        "readAt": lock.lineups_at.replace("as of the last sync", "as last read"),
        # False when the tab could not be read and these are an older sync's: no reason to drop his plan
        "live": lock.lineups_at == "read now",
        "games": games(edge),
        "field": field(inp, inp.now, first),
        "since": lock.base.since if lock.base.at <= inp.now else "",  # "" before the night it counts from
        "moved": moved(lock, name),
        "checks": [
            {"key": c.key, "ok": c.ok, "text": name(c.text), "detail": name(c.detail)}
            for c in lock.checks
            if c.key in CHECKS
        ],
        "sheet": getattr(sheet, "url", "") or "",
    }
