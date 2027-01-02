"""Build's Models view: every list the tool makes itself, in one place. The last build's cash core and its
open spots, the field's chalk, GPP upside, the plays model's calls, and the signals. Nothing is worked out
here: the board's roles (`week_board`), the last build (`cash_core` input), the week's calls (`calls` input)
and the tags on EdgeRaw are only sorted into lists, each player with why he is on it."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from dfs import salary_watch
from dfs import week_board as wb
from dfs.week_inputs import WeekInputs
from dfs.week_plays import num

ET = ZoneInfo("America/New_York")
CALLS = {  # the plays model's word -> (list, title, what it means, his label on the list)
    "cash": (
        ("CORE", "plays", "Cash plays", "strongest"),
        ("PLAY", "plays", "Cash plays", "Play"),
        ("AVOID", "avoid", "Stay away in cash", ""),
    ),
    "gpp": (
        ("TARGET", "target", "GPP targets", ""),
        ("LEVERAGE", "leverage", "Under-owned in GPPs", ""),
        ("FADE", "fade", "Over-owned in GPPs", ""),
    ),
}
SAYS = {
    "plays": "The plays model\u2019s best cash chances for the price.",
    "avoid": "A better player costs about the same.",
    "target": "Big ceiling at fair ownership.",
    "leverage": "In more winning lineups than the field has him in.",
    "fade": "The field has him in more lineups than win with him.",
}
SIGNALS = (  # the tag on EdgeRaw -> the list's title, and what it means
    (
        "Proj ▲",
        "Projection likely too low",
        "In past seasons, players used like this did better than our research expected.",
    ),
    (
        "Proj ▼",
        "Projection likely too high",
        "In past seasons, players used like this fell short of what our research expected.",
    ),
    ("USAGE↑", "Share of carries up", "Up 10 points or more over his last two games."),
    ("USAGE↓", "Share of carries down", "Down 5 points or more over his last two games."),
    (
        "INJ+",
        "Gains work from an injury",
        "A back on his team is out. Worth a point or more of carries to him.",
    ),
    (
        "FADE↓",
        "Scoring above his usage",
        "Tight ends only. Recent points are ahead of his chances, and that tends to fade.",
    ),
)
MATTERS = 5.0  # CalPts from which a signal on him is worth listing


def _when(text: object) -> str:
    try:
        at = datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(ET)
    except ValueError:
        return ""
    return f"{at:%a} {at.hour % 12 or 12}:{at:%M} {'am' if at.hour < 12 else 'pm'} ET"


def _list(key: str, title: str, says: str, rows: list[list[str]], *, proven: bool = True) -> dict[str, Any]:
    return {"k": key, "t": title, "s": says, "rows": rows, "np": not proven}


def _spot(slot: object, position: str, first: bool) -> str:
    """Which spot he is up for, said only when his position does not already say it."""
    name = re.sub(r"\d+$", "", str(slot or ""))
    return ", ".join(x for x in ("" if name == position else name, "the build’s pick" if first else "") if x)


def _core(inp: WeekInputs, board: wb.Board) -> list[dict]:
    """The last build's core and the spots it left open; before a build, the board's guess at the core."""
    saved = inp.cash_core or {}
    core = [c for c in saved.get("core") or [] if not c.get("faded")]
    if not core:
        rows = [
            [r.id, "", r.why]
            for r in sorted(board.rows(), key=lambda r: -r.calpts)
            if wb.CASH in r.roles and r.shown
        ]
        says = "Best floor for the price. Build cash lineups to get the real one."
        return [_list("core", "Cash core, a first guess", says, [[i, a, ""] for i, a, _ in rows])]
    when = _when(saved.get("at"))
    of = int(saved.get("near") or 0)
    share = num(saved.get("core_share")) or 0.7
    core.sort(key=lambda c: -(num(c.get("in")) or 0))
    found = [
        _list(
            "core",
            "Cash core",
            f"In {share:.0%} or more of the {of} best cash lineups from your pool."
            + (f" Last build {when}." if when else ""),
            [[str(c.get("id")), f"in {c.get('in')} of {c.get('of')}", ""] for c in core],
        )
    ]
    rows, at = [], {wb.pid(r): str(r.get("Position") or "") for r in inp.edge or []}
    for spot in saved.get("open") or []:
        for i, c in enumerate([spot.get("default") or {}, *(spot.get("alternatives") or [])]):
            if c.get("id"):
                rows.append([str(c["id"]), _spot(spot.get("slot"), at.get(str(c["id"]), ""), not i), ""])
    if rows:
        found.append(
            _list("open", "Cash spots still open", "Close calls the build left to you, by lineup spot.", rows)
        )
    return found


def _calls(inp: WeekInputs, ids: dict[tuple[str, str], str], kind: str, words: Any) -> list[dict]:
    calls = (inp.calls or {}).get("calls") or []
    proven = str((inp.calls or {}).get("trust") or "") == "Proven"
    lists: dict[str, dict] = {}
    for word, key, title, label in CALLS[kind]:
        at = [c for c in calls if c.get(kind) == word and (c.get("name"), c.get("team")) in ids]
        at.sort(key=lambda c: -abs(num(c.get(f"{kind}_score")) or 0.0))
        part = lists.setdefault(key, _list(key, title, SAYS[key], [], proven=proven))
        part["rows"] += [[ids[c["name"], c["team"]], label, words(c.get(f"{kind}_reason"))] for c in at]
    return [part for part in lists.values() if part["rows"]]


def payload(inp: WeekInputs, edge: list[dict], words: Any) -> dict[str, Any]:
    """`{"cash": [...], "gpp": [...], "signals": [...], "was": whether last week's salaries were saved}`, each
    a list of `{k, t, s, rows, np}`: a key, its title, what puts a player on it, `[Id, short note, why]` per
    player, and `np` when it is not proven.
    `words` puts a call's reason in the page's words (`board._words`)."""
    if not edge:
        return {"cash": [], "gpp": [], "signals": [], "was": False}
    board = wb.board(inp)
    ids = {(str(r.get("Name") or ""), str(r.get("Team") or "")): wb.pid(r) for r in edge}
    rows = board.rows()
    cash, gpp = _core(inp, board), []
    chalk = sorted(
        (r for r in rows if wb.CHALK_CORE in r.roles), key=lambda r: -(num(r.row.get("CashOwn")) or 0)
    )
    if chalk:
        says = f"{board.chalk:.0%} or more of the field will have him in cash. Play him or pass on purpose."
        own = [[r.id, "", ""] for r in chalk]
        cash.insert(1, _list("chalk", "Cash chalk", says, own))
    upside = sorted(
        (r for r in rows if wb.UPSIDE in r.roles and r.shown), key=lambda r: -(num(r.row.get("Boom%")) or 0)
    )
    if upside:
        says = (
            "The best chance of a big game at each position."
            if board.gpp_pending
            else "Low owned for his chance of a big game, at each position."
        )
        boom = [[r.id, f"{num(r.row.get('Boom%')) or 0:.0f}% boom", ""] for r in upside]
        gpp.append(_list("upside", "GPP upside", says, boom))
    cash += _calls(inp, ids, "cash", words)
    gpp += _calls(inp, ids, "gpp", words)
    tagged: dict[str, list[list[str]]] = defaultdict(list)
    for r in sorted(edge, key=lambda r: -(num(r.get("CalPts")) or 0)):
        if (num(r.get("CalPts")) or 0) < MATTERS:
            continue
        said = f"{r.get('Edge') or ''} {r.get('Flags') or ''}"
        for tag, _, _ in SIGNALS:
            if (
                tag in said
            ):  # `Proj ▲?` rests on the weaker evidence only: listed after the firm ones, and said
                tagged[tag].append([wb.pid(r), "weaker sign" if f"{tag}?" in said else "", ""])
    signals = [
        _list(tag, title, says, sorted(tagged[tag], key=lambda row: row[1] != ""))
        for tag, title, says in SIGNALS
        if tagged[tag]
    ]
    drops = salary_watch.watch(edge, inp.salary_prev, {})
    fell = sorted(drops["flagged"] + drops["other_drops"], key=lambda m: m["change"])
    if fell:
        says = "Cheaper than last week, biggest drop first."
        signals.append(
            _list("salary", "Salary dropped", says, [[m["id"], f"was ${m['before']:,.0f}", ""] for m in fell])
        )
    return {"cash": cash, "gpp": gpp, "signals": signals, "was": bool(inp.salary_prev)}
