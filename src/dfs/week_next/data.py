"""The new page's data: one payload from the week's saved files and what the server just read from the sheet.

Pure: `payload` takes the inputs the current page is drawn from (`week_inputs.WeekInputs`,
`week_writes.LiveSheet`) and returns plain JSON. Every sentence and count comes from the module that already
owns it (the status facts, the stale notes, the teammate news), so the two pages can never disagree.
"""

from __future__ import annotations

from typing import Any

from dfs import closed_week, kickoff, week_page, week_playbook, week_shell, week_today
from dfs import week_board as wb
from dfs.week_inputs import WeekInputs, parse_time
from dfs.week_next import teams
from dfs.week_plays import num

OUT = ("OUT", "IR", "D")  # will not, or likely will not, play
OWNERSHIP = {"all": "Own%", "cash": "CashOwn", "gpp": "GppOwn"}


def _round(value: object, digits: int = 1) -> float | None:
    found = num(value)
    return None if found is None else round(found, digits)


def _percent(value: object) -> float | None:
    """EdgeRaw keeps ownership as a share (0.24): the page shows 24.4."""
    found = num(value)
    return None if found is None else round(found * 100, 1)


def player(row: dict, pool: dict[str, str], news: dict[str, list]) -> dict[str, Any]:
    pid = wb.pid(row)
    salary = num(row.get("Salary"))
    return {
        "id": pid,
        "name": str(row.get("Name") or ""),
        "pos": str(row.get("Position") or ""),
        "team": str(row.get("Team") or ""),
        "opp": str(row.get("Opp") or ""),
        "salary": None if salary is None else int(salary),
        "points": _round(row.get("CalPts")),
        "value": _round(row.get("vs Price")),
        "floor": _round(row.get("Floor")),
        "ceiling": _round(row.get("CeilM")),
        "own": {kind: _percent(row.get(column)) for kind, column in OWNERSHIP.items()},
        "status": wb.avail(row),
        "kickoff": str(row.get("Kickoff") or ""),
        "pool": pool.get(pid, ""),
        "why": [{"text": f.text, "tone": f.tone} for f in news.get(pid, [])],
    }


def _line_tone(text: str) -> str:
    """A team's news line, as the page colours it: a maybe, something lost, or who gains."""
    if "may miss" in text:
        return "warn"
    return "up" if "Lead target" in text else "down"


def who_is_out(inp: WeekInputs, players: list[dict]) -> dict[str, Any]:
    """His pooled players with a status first (they are his to act on), then each team's news."""
    mine = [p for p in players if p["pool"] and p["status"]]
    mine.sort(key=lambda p: (p["status"] not in OUT, -(p["points"] or 0), p["name"]))
    on_slate = {p["team"] for p in players}
    by_team = [
        {"team": team, "lines": [{"text": t, "tone": _line_tone(t)} for t in lines]}
        for team, lines in sorted((inp.team_news or {}).items())
        if team in on_slate
    ]
    return {"mine": [p["id"] for p in mine], "teams": by_team, "known": inp.team_news is not None}


def facts(inp: WeekInputs, lock, by_id: dict[str, str]) -> dict[str, list[dict]]:  # noqa: ANN001
    """The three days' status facts, as the current page's status lines hold them."""
    days = {
        "build": week_shell.saturday_facts(inp, lock, by_id),
        "lock": week_shell.sunday_facts(inp, lock),
        "close": week_shell.tuesday_facts(inp),
    }
    return {
        day: [{"label": f.label, "value": f.value, "note": f.note, "tone": f.tone} for f in items]
        for day, items in days.items()
    }


def sources(inp: WeekInputs) -> list[dict]:
    """Every source with when it was read and how it went, the ones with a problem first."""
    out = []
    for name, entry in inp.manifest.items():
        error, pending = str(entry.get("error") or ""), bool(entry.get("pending"))
        at = parse_time(entry.get("synced_at"))
        state = "failed" if error else "pending" if pending else "ok"
        out.append({"name": name, "state": state, "at": kickoff.format_et(at) if at else "", "error": error})
    order = {"failed": 0, "pending": 1, "ok": 2}
    return sorted(out, key=lambda s: (order[s["state"]], s["name"]))


def stale(inp: WeekInputs) -> list[dict]:
    notes = week_today.stale_notes(
        now=inp.now,
        manifest=inp.manifest,
        late_swap_at=parse_time((inp.late_swap or {}).get("saved_at")),
        season_at=parse_time((inp.season_long or {}).get("saved_at")),
        day=inp.now.astimezone().weekday(),
        played=week_playbook.phase(inp) in (week_playbook.CLOSE, week_playbook.REST, week_playbook.OVER),
    )
    return [{"short": n.short, "fix": n.fix, "text": n.text} for n in notes]


def payload(inp: WeekInputs, sheet=None, *, stamp: float = 0.0) -> dict[str, Any]:  # noqa: ANN001 - LiveSheet
    live = sheet is not None and sheet.ok
    by_id = wb.pool_by_id(inp, sheet.pool if live else None)
    lock = week_page.lock_view(inp, sheet)
    players = [player(row, by_id, inp.news or {}) for row in inp.edge or [] if wb.pid(row)]
    players.sort(key=lambda p: (-(p["points"] or 0), p["name"]))
    title = (sheet.title if sheet is not None else "") or inp.sheet_title
    first, synced = week_playbook.first_kickoff(inp), week_playbook.last_sync(inp)
    shown = {p["team"] for p in players}
    return {
        "week": inp.week,
        "stamp": stamp,
        "now": lock.state if lock is not None else "build",
        "sheet": {
            "title": title,
            "closed": closed_week.sheet_week(title) in inp.closed_weeks,
            "read": live,
            "error": "" if live or sheet is None else sheet.error,
        },
        "synced": kickoff.format_et(synced) if synced else "",
        "locks": kickoff.format_et(first) if first else "",
        "facts": facts(inp, lock, by_id),
        "stale": stale(inp),
        "sources": sources(inp),
        "players": players,
        "out": who_is_out(inp, players),
        "colors": {t: c for t, c in teams.COLORS.items() if t in shown},
        "more": [
            {"title": title_, "links": [{"view": k, "label": label} for k, label in group]}
            for title_, group in zip(week_shell.MORE_TITLES, week_shell.MORE, strict=True)
        ],
    }
