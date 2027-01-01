"""The new page's data: one payload from the week's saved files and what the server just read from the sheet.

Pure: `payload` takes the inputs the current page is drawn from (`week_inputs.WeekInputs`,
`week_writes.LiveSheet`) and returns plain JSON. Every sentence and count comes from the module that already
owns it (the stale notes, the teammate news), so the two pages can never disagree.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from dfs import closed_week, kickoff, slate, week_page, week_playbook, week_shell, week_today
from dfs import week_board as wb
from dfs.week_inputs import WeekInputs, parse_time
from dfs.week_next import board, builds, lineups, odds, teams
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


def player(
    row: dict, pool: dict[str, str], news: dict[str, list], practice: dict[str, str] | None = None
) -> dict[str, Any]:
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
        "practice": (practice or {}).get(pid, ""),
        "why": [{"text": f.text, "tone": f.tone} for f in news.get(pid, [])],
    }


def _line_tone(text: str) -> str:
    """A team's news line, as the page colours it: a maybe, something lost, or who gains."""
    if "may miss" in text:
        return "warn"
    return "up" if "Lead target" in text else "down"


def practice_note(inp: WeekInputs) -> str:
    """What the practice days mean, and the practice days no sync ran on. "" when no report was seen."""
    if inp.practice is None:
        return ""
    text = "The day is when a sync first read that report. Teams post one the afternoon they practice."
    if inp.practice.gaps:
        text += f" No sync ran on {' or '.join(inp.practice.gaps)}, so a change then shows a day later."
    return text


def injuries_read(inp: WeekInputs) -> str:
    """When the newest injury file was read. "" when none was."""
    at = parse_time((inp.manifest.get("nflverse_injuries") or {}).get("synced_at"))
    return kickoff.format_et(at) if at else ""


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
    return {
        "mine": [p["id"] for p in mine],
        "teams": by_team,
        "known": inp.team_news is not None,
        "practice": practice_note(inp),
        "read": injuries_read(inp),
    }


def _read_at(at: datetime, now: datetime) -> str:
    """A weekday and time this week, a date before that: "Sat" two weeks ago would read as this one."""
    if now - at < timedelta(days=6):
        return kickoff.format_et(at)
    day = at.astimezone(board.ET)
    return f"{day:%b} {day.day}"


def plain_error(name: str, error: str) -> str:
    """Why a source failed, in a sentence he can act on. The full text is in the sync's own log."""
    if not error:
        return ""
    if name.startswith("sos_") or name in ("projections", "tffb_gps"):
        return (
            "TFFB did not answer. Sync again. If it fails twice, run dfs auth tffb in a terminal, then sync."
        )
    if name == "fantasypros":
        return (
            "FantasyPros did not answer. Sync again. If it fails twice, run dfs auth fantasypros, then sync."
        )
    return "It did not answer. The next sync tries again."


def sources(inp: WeekInputs) -> list[dict]:
    """Every source with when it was read and how it went, the ones with a problem first."""
    out, newest = [], lineups.last_read(inp) or week_playbook.last_sync(inp)
    for name, entry in inp.manifest.items():
        error, pending = str(entry.get("error") or ""), bool(entry.get("pending"))
        at = parse_time(entry.get("synced_at"))
        state = "failed" if error else "pending" if pending else "ok"
        when = kickoff.format_et(at) if at else ""
        if state == "ok" and at and newest and newest - at > timedelta(hours=24):
            state, when = (
                "old",
                f"{at.astimezone():%b} {at.astimezone().day}",
            )  # a weekday would read as this week
        if error:  # what is on the page is from its last good read, not from the try that failed
            good = odds.snapshots(inp.data_dir, name)
            in_use = bool(good) and (inp.data_dir / "current" / f"{name}.csv").exists()
            when = _read_at(good[-1][0], inp.now) if in_use else ""
        out.append({"name": name, "state": state, "at": when, "error": plain_error(name, error)})
    order = {"failed": 0, "pending": 1, "old": 2, "ok": 3}
    return sorted(out, key=lambda s: (order[s["state"]], s["name"]))


def sheet_state(inp: WeekInputs, sheet) -> dict[str, Any]:  # noqa: ANN001 - LiveSheet | None
    """Which sheet the page is on, whether it was read and when, and the one sentence that says what to do
    when nothing may be written to it (`week_shell.sheet_week_html` says the same on the current page)."""
    live = sheet is not None and sheet.ok
    title = ((sheet.title if sheet is not None else "") or inp.sheet_title).strip()
    closed = closed_week.sheet_week(title) in inp.closed_weeks
    newer = inp.sheet_title.strip()
    says = ""
    if closed and newer and newer != title:  # `week new` ran since this server began
        says = (
            f"This page is still on {title}'s sheet, which is closed. Stop it and run dfs week serve again "
            f"to work on {newer}."
        )
    elif closed:
        says = (
            f"{title} is closed: nothing is written to it. Start the new week before you sync, build or pick."
        )
    return {
        "title": title,
        "closed": closed,
        "says": says,
        "read": live,
        "read_at": kickoff.format_et(inp.now) if live else "",
        "error": "" if live or sheet is None else sheet.error,
    }


def never_closed(inp: WeekInputs) -> list[dict]:
    """A past week nobody closed, as a stale note: its phrase is what fixes it."""
    weeks = [str(w) for w in inp.never_closed]
    if not weeks:
        return []
    if inp.never_closed == [inp.week - 1]:
        text = f"Week {weeks[0]} is not closed yet, so its results are not in your record."
    else:
        many = len(weeks) > 1
        text = f"Week{'s' if many else ''} {', '.join(weeks)} {'were' if many else 'was'} never closed."
    return [{"short": f"Week {weeks[0]} not closed", "fix": "close the week", "text": text}]


def slate_label() -> str:
    """ "Thursday slate" on a secondary slate's page, "" on the main one: two pages can be open at once."""
    return "" if slate.is_main() else f"{slate.DAY_NAMES[slate.DAYS[slate.current()]]} slate"


def stale(inp: WeekInputs) -> list[dict]:
    notes = week_today.stale_notes(
        now=inp.now,
        manifest=inp.manifest,
        late_swap_at=parse_time((inp.late_swap or {}).get("saved_at")),
        season_at=parse_time((inp.season_long or {}).get("saved_at")),
        day=inp.now.astimezone().weekday(),
        played=week_playbook.phase(inp) in (week_playbook.CLOSE, week_playbook.REST, week_playbook.OVER),
    )
    return never_closed(inp) + [{"short": n.short, "fix": n.fix, "text": n.text} for n in notes]


def payload(inp: WeekInputs, sheet=None, *, stamp: float = 0.0) -> dict[str, Any]:  # noqa: ANN001 - LiveSheet
    live = sheet is not None and sheet.ok
    by_id = wb.pool_by_id(inp, sheet.pool if live else None)
    lock = week_page.lock_view(inp, sheet)
    practiced = board.practice(inp)
    sat = board.missed(inp)
    players = [player(row, by_id, inp.news or {}, practiced) for row in inp.edge or [] if wb.pid(row)]
    for p in players:
        p["missed"] = p["id"] in sat
    players.sort(key=lambda p: (-(p["points"] or 0), p["name"]))
    first, synced = week_playbook.first_kickoff(inp), lineups.last_read(inp) or week_playbook.last_sync(inp)
    shown = {p["team"] for p in players}
    return {
        "season": inp.season,
        "week": inp.week,
        "stamp": stamp,
        "now": lock.state if lock is not None else "build",
        "slate": slate_label(),
        "sheet": sheet_state(inp, sheet),
        "synced": kickoff.format_et(synced) if synced else "",
        "locks": kickoff.format_et(first) if first else "",
        "locked": bool(first and first <= inp.now),
        "stale": stale(inp),
        "sources": sources(inp),
        "players": players,
        "out": who_is_out(inp, players),
        "board": board.payload(inp, by_id),
        "lock": lineups.payload(inp, sheet, lock),
        "builds": builds.payload(inp, sheet),
        "cities": {t: c for t, c in teams.CITIES.items() if t in shown},
        "colors": {t: c for t, c in teams.COLORS.items() if t in shown},
        "more": [
            {"title": title_, "links": [{"view": k, "label": label} for k, label in group]}
            for title_, group in zip(week_shell.MORE_TITLES, week_shell.MORE, strict=True)
        ],
    }
