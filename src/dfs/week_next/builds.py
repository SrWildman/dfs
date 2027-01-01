"""The Builds tab of More: his rules, the last build, the tool's cash lineup and the field's likely nine."""

from __future__ import annotations

from typing import Any

from dfs import consensus, kickoff
from dfs import week_board as wb
from dfs.player_join import normalize_name
from dfs.suggest_state import RULE_LABELS
from dfs.week_inputs import WeekInputs, parse_time
from dfs.week_next import lineups
from dfs.week_plays import num


def _round(value: object) -> float | None:
    found = num(value)
    return None if found is None else round(found, 1)


def last_build(inp: WeekInputs, ids: dict[str, str]) -> dict[str, Any] | None:
    """The latest round of `dfs lineups suggest`, its lineups as player Ids (a name the slate lost stays a
    name), and when it ran."""
    found = inp.suggest or {}
    if not found.get("builds"):
        return None
    at = parse_time(found.get("at"))
    return {
        "round": found.get("round"),
        "at": kickoff.format_et(at) if at else "",
        "l": [
            {
                "n": b.get("number"),
                "cash": b.get("kind") == "cash",
                "t": str(b.get("title") or "").split("  ·  ")[0],
                "k": [ids.get(normalize_name(n), "") for n in b.get("names") or []],
                "names": list(b.get("names") or []),
                "p": _round((b.get("metrics") or {}).get("projection")),
                "s": (b.get("metrics") or {}).get("salary"),
            }
            for b in found["builds"]
        ],
    }


def cash_lineup(inp: WeekInputs) -> dict[str, Any] | None:
    nine = (inp.cash_core or {}).get("default") or {}
    if not nine.get("names"):
        return None
    return {
        "k": list(nine.get("ids") or []),
        "names": list(nine["names"]),
        "slots": list(nine.get("slots") or []),
        "p": _round(nine.get("projection")),
    }


def likely(edge: list[dict], ids: dict[str, str]) -> dict[str, Any]:
    """The most-owned legal nine in double-ups and in GPPs, None while that ownership is not out."""
    out: dict[str, Any] = {}
    frame = consensus.edge_frame(edge) if edge else None
    for kind in (consensus.CASH, consensus.GPP):
        own = consensus.own_map(edge, kind) if edge else {}
        names = consensus.consensus_from_frame(frame, consensus.OWN_COLUMN[kind]) if own else None
        out[kind] = names and [
            [slot, ids.get(normalize_name(n), ""), n, round((own.get(normalize_name(n)) or 0) * 100)]
            for slot, n in consensus.dk_order(names, edge)
        ]
    return out


def payload(inp: WeekInputs, sheet=None) -> dict[str, Any]:  # noqa: ANN001 - LiveSheet
    edge = [r for r in inp.edge or [] if wb.pid(r)]
    ids = lineups.ids_by_name(edge)
    found = sheet is not None and sheet.ok and sheet.rules_found
    return {
        "rules": {label: sheet.rules.get(label, "") for label in RULE_LABELS} if found else None,
        "last": last_build(inp, ids),
        "cash": cash_lineup(inp),
        "field": likely(edge, ids),
    }
