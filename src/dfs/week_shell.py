"""The Week page's shell (design pass, PR 1): the sticky header with the three day views, the status line of
each day, and the More bar.

- **The day views** (Build, Lock, Close, each with the slate's own day: `Sat · Build`, `Sun · Lock`,
  `Tue · Close` on a Sunday slate, `Wed · Build`, `Thu · Lock`, `Fri · Close` on Thanksgiving;
  `week_today.slate_days`) are reachable on any day; the clock (`lock_state.state`) only picks which one opens
  first (it carries the dot).
- **The status line** changes by view (Sam, 2026-11-17): Build: Lock · Pool (by position) · Builds · News ·
  Entered. Lock: Lock · News (changes since the build his lineups came from) · Lineups (at risk) · Swaps open
  · Entered. Close: Week net · Cash (x of y) · Scorecards · Next. Grey; amber or green only for an outlier. An
  item that waits on a step says what it waits for: "not run yet" never takes a row. The buttons a day needs
  sit on it: Build has Build again and Sync; Lock has Sync, Late swap and Record; Close has Close the week. The
  day's one line (`week_playbook`) sits right under it.
- **More**: one row of pills, each a view of its own (`#name`), so every section the page has is one click away
  while the day view leads.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from dfs import closed_week, kickoff, proof, week_playbook, week_today
from dfs import week_board as wb
from dfs.week_inputs import WeekInputs, parse_time
from dfs.week_page import BUILD_BUTTON, builds_of, e, num
from dfs.week_plays import POSITIONS
from dfs.week_style import Fact, status_line

VIEWS = ("build", "lock", "close")  # the day views; their labels are the slate's own days (`day_tabs`)
# More: (view, label) groups; each is a view of its own (`week_views.VIEWS`)
MORE = (
    (
        ("players", "Board"),
        ("explore", "Explorer"),
        ("slate", "Games"),
        ("usage", "Usage"),
        ("injuries", "Injuries"),
        ("model", "Model vs sources"),
        ("overview", "Overview"),
    ),
    (
        ("mylineups", "My lineups"),
        ("builds", "Builds"),
        ("gameday", "Game day"),
        ("money", "Ledger and plan"),
        ("lastweek", "Last week"),
        ("seasonlong", "Season-long"),
    ),
    (("run", "Run a command"), ("everything", "Everything")),
)
MORE_TITLES = ("Players and games", "Lineups, money, past weeks", "Everything else")
NEWS_WINDOW = timedelta(hours=24)  # Saturday's News item before a build: the last day of the change log


# -- the header ------------------------------------------------------------------------------------------------


def day_tabs(edge: list[dict] | None = None) -> tuple[tuple[str, str], ...]:
    """The day views' labels, each with the slate's own day (`week_today.slate_days`, from its kickoffs in
    `edge`): `Sat · Build`, `Sun · Lock`, `Tue · Close` on a Sunday slate; `Wed · Build`, `Thu · Lock`,
    `Fri · Close` on a Thursday one (secondary slates and the playoffs alike)."""
    days = week_today.slate_days(edge)
    return tuple((k, days.tab(k)) for k in VIEWS)


def slate_badge() -> str:
    """` · Thursday slate` beside the week on a secondary slate's page; "" on the main slate."""
    from dfs import slate

    if slate.is_main():
        return ""
    return f' <b class="slate">· {e(slate.DAY_NAMES[slate.DAYS[slate.current()]])} slate</b>'


def small_slate_rules(config: dict | None) -> list[tuple[str, bool, str]]:
    """The rules a small slate can switch, each (name, on, note), as `[small_slate]` in config.toml sets
    them (off by default; `config.SmallSlateConfig`)."""
    sc = (config or {}).get("small_slate") or {}
    hard = bool(sc.get("hard_rules", False))
    return [
        ("Cheap-pair rule", bool(sc.get("cheap_pair", False)), "a pair is still flagged"),
        ("One RB a game", hard, ""),
        ("No DST against his QB", hard, ""),
    ]


def small_slate_html(inp: WeekInputs) -> tuple[str, str]:
    """(` · 3-game slate` beside the week, the one-line note under the header) on a small slate
    (`small_slate.py`); ("", "") on a main slate. The rules a small slate switches are listed each with On or
    Off (December batch item 2: "off: the cheap-pair rule, ..." read as a list of rules that are on)."""
    from dfs import small_slate, week_plays

    size = small_slate.rows_size(inp.edge)
    if size is None or not size.small:
        return "", ""
    cut = small_slate.percent(week_plays.slate_cut(inp.edge))
    chalk = (
        "Small slate: ownership concentrates, so chalk is the top 10% of this slate's projected double-up "
        f"ownership ({cut} here, not a flat 30%); salary left is a fair way to differ."
    )
    rules = small_slate_rules(getattr(inp, "config", None))
    items = " · ".join(
        f'{e(name)} <b class="{"on" if on else "off"}">{"On" if on else "Off"}</b>'
        + (f" ({e(why)})" if why and not on else "")
        for name, on, why in rules
    )
    title = chalk + " Rules on this slate: " + "; ".join(f"{n} {'On' if on else 'Off'}" for n, on, _ in rules)
    return (
        f' <b class="slate" title="{e(title)}">· {e(size.label)}</b>',
        f'<p class="sub wk-meta small-slate">{e(chalk)} <span class="rules">Rules on this slate: {items}.</span> '
        f"{e(small_slate.COPIES_NOTE)}</p>",
    )


POOL_FILTERS = (
    ("all", "All players", "Every chart and list shows every player"),
    ("mine", "My pool", "Only players you have in your pool, Cash or GPP"),
    ("cash", "Cash pool", "Only players you have as Cash"),
    ("gpp", "GPP pool", "Only players you have as GPP (a GPP build can use your Cash players too)"),
)


def pool_filter_html() -> str:
    """The page-wide pool filter (Sam, 2026-12-12: "filter all my visualizations and compare only the people in my
    pool"): one control, in the header. The script (`week_ui`) reads it, remembers it per browser and in the
    URL (`?pool=gpp`) and makes every chart and player list follow it."""
    buttons = "".join(
        f'<button type="button" data-pool="{k}" title="{e(tip)}" aria-pressed="{"true" if k == "all" else "false"}">'
        f'{e(label)}<i class="pfc"></i></button>'
        for k, label, tip in POOL_FILTERS
    )
    return f'<span class="poolf" role="group" aria-label="Show these players">{buttons}</span>'


def sheet_week_html(inp: WeekInputs, title: str = "") -> tuple[str, str]:
    """(the header's "Sheet: Week 17", the line under the header). The sheet is the one config.toml points at:
    `title` as the server just read it, else as a command last opened it. Red once that week is closed, since
    nothing may be written there; the line also names a past week that was never closed (Week 15 sat open for
    nine days in December). Both are `section[id]`, so the served page's refresh replaces them."""
    title = (title or inp.sheet_title).strip()
    week = closed_week.sheet_week(title)
    closed = week is not None and week in inp.closed_weeks
    bad = " bad" if closed else ""
    text = f"Sheet: {title}{' (closed)' if closed else ''}" if title else ""
    lines = []
    moved = (
        bool(inp.sheet_title) and title != inp.sheet_title.strip()
    )  # `week new` ran since the server began
    if closed and moved:
        lines.append(
            f'<p class="sub wk-meta bad">This page is still on {e(title)}\'s sheet, which is closed. Restart it '
            f"(<code>dfs week serve</code>) to work on {e(inp.sheet_title)}.</p>"
        )
    elif closed:
        lines.append(
            f'<p class="sub wk-meta bad">{e(title)} is closed, and the sheet is still {e(title)}\'s: run '
            "<code>dfs week new</code> before you sync, build or pick. Nothing is written to it.</p>"
        )
    if inp.never_closed:
        weeks = [str(w) for w in inp.never_closed]
        if inp.never_closed == [inp.week - 1]:
            says = f"Week {weeks[0]} is not closed yet"
        else:
            says = f"Week{'s' if len(weeks) > 1 else ''} {', '.join(weeks)} {'were' if len(weeks) > 1 else 'was'}"
            says += " never closed"
        lines.append(f'<p class="sub wk-meta warn">{e(says)}: <code>dfs week close</code>.</p>')
    return (
        f'<section class="sheetwk{bad}" id="sheet-week">{e(text)}</section>',
        f'<section class="sheetnote" id="sheet-note">{"".join(lines)}</section>',
    )


def header_html(
    inp: WeekInputs, clock_state: str, live: bool, meta: str, stale: str, sheet_title: str = ""
) -> str:
    tabs = "".join(
        f'<a href="#{k}" data-view="{k}"{" class=on" if k == clock_state else ""}>{e(label)}'
        + ('<span class="now" title="Today, by the clock"></span>' if k == clock_state else "")
        + "</a>"
        for k, label in day_tabs(inp.edge)
    )
    # who to play, one click from every view on every day
    tabs += '<a href="#best" data-view="best">Best plays</a>'
    ask = (
        '<button type="button" class="askbtn" id="ask-open" title="Open the chat">Ask Claude</button>'
        if live
        else ""
    )
    badge, note = small_slate_html(inp)
    sheet, sheet_note = sheet_week_html(inp, sheet_title)
    return (
        f'<header class="wk-top"><div class="wk">Week {inp.week}{slate_badge()}{badge}<span>{e(kickoff.format_et(inp.now))}</span></div>'
        f"{sheet}"
        f'<nav id="views" class="daytabs" aria-label="Day views">{tabs}</nav>'
        '<div class="wk-tools">'
        + pool_filter_html()
        + '<span class="vsearch"><input id="psearch" type="search" placeholder="Find a player  /" '
        'autocomplete="off" aria-label="Find a player"><span id="psearch-list" class="srlist" hidden></span></span>'
        f"{ask}</div></header>" + sheet_note + f'<p class="sub wk-meta">{meta}</p>' + note + stale
    )


def more_html() -> str:
    groups = "".join(
        f'<span class="grp"><b>{e(title)}</b>'
        + "".join(f'<a href="#{k}" data-view="{k}">{e(label)}</a>' for k, label in g)
        + "</span>"
        for title, g in zip(MORE_TITLES, MORE, strict=True)
    )
    return f'<nav id="more" class="morebar" aria-label="More"><h2>More</h2>{groups}</nav>'


# -- the status lines ------------------------------------------------------------------------------------------


def _tile(lv, key: str):  # noqa: ANN001, ANN202 - lock_state.LockView, Tile
    return next((t for t in (lv.tiles if lv is not None else []) if t.key == key), None)


def _lock_fact(lv) -> Fact:  # noqa: ANN001
    t = _tile(lv, "time")
    if t is None:
        return Fact("Lock", "not known", "no kickoffs synced yet")
    return Fact("Lock", t.value, t.note, t.tone)


def _entered_fact(lv, inp: WeekInputs | None = None) -> Fact:  # noqa: ANN001
    """Entered against the plan, and what `dfs entries record` last recorded (December batch item 3: a
    Record from the drop zone shows here once the page refreshes, plan or no plan)."""
    rec = (inp.entered if inp is not None else None) or {}
    n = len(rec.get("lineups") or [])
    at = parse_time(rec.get("recorded_at"))
    lineups = f"{n} lineup{'s' if n != 1 else ''}"
    recorded = f"{lineups} recorded" + (f" {kickoff.format_et(at)}" if at else "") if n else ""
    t = _tile(lv, "entered")
    if t is None or t.value == "not run yet":  # no plan to hold it against
        return Fact("Entered", lineups if n else "nothing yet", recorded)
    return Fact("Entered", t.value, recorded or "nothing on file", t.tone)


def pool_counts(inp: WeekInputs, by_id: dict[str, str]) -> dict[str, int]:
    out = dict.fromkeys(POSITIONS, 0)
    for r in inp.edge or []:
        if by_id.get(wb.pid(r)) and r.get("Position") in out:
            out[str(r["Position"])] += 1
    return out


def saturday_facts(inp: WeekInputs, lv, by_id: dict[str, str]) -> list[Fact]:  # noqa: ANN001
    counts = pool_counts(inp, by_id)
    total = sum(counts.values())
    pool = Fact(
        "Pool",
        f"{total} players" if total else "empty",
        " · ".join(f"{p} {n}" for p, n in counts.items()) if total else "add from Best plays",
    )
    builds = build_fact(inp)
    at = week_playbook.built_at(inp)
    # one News count for Build and Lock once there is a build to count from (usability audit, fix 11)
    news = change_fact(lv) if lv is not None and lv.base.round is not None else news_fact(inp, at)
    return [_lock_fact(lv), pool, builds, replace(news, run=BUILD_SYNC), _entered_fact(lv, inp)]


def build_fact(inp: WeekInputs) -> Fact:
    """Builds: when the newest one ran, and whether the numbers have moved on since ("older than Wed's
    sync"), with the button that builds."""
    at = week_playbook.built_at(inp)
    if at is None:
        return Fact("Builds", "none yet", "", run=BUILD_BUTTON)
    synced = week_playbook.last_sync(inp)
    if synced is not None and at < synced:
        note = f"older than {kickoff.format_et(synced).split(' ', 1)[0]}'s sync"
    else:
        cash, gpp = builds_of(inp, "cash"), builds_of(inp, "gpp")
        note = f"{len(cash)} cash · {len(gpp)} GPP"
    return Fact("Builds", kickoff.format_et(at), note, run=(BUILD_BUTTON[0], "Build again"))


def change_fact(lv) -> Fact:  # noqa: ANN001 - lock_state.LockView
    """News as both day views count it: what changed since the baseline (the build your lineups came from),
    with the problems that were already there before it ("earlier") counted apart."""
    rows = [*lv.changes.act, *lv.changes.none]
    earlier = sum(1 for r in rows if r.sticky)
    n = len(rows) - earlier + lv.changes.other
    note = lv.base.since
    if lv.base.round is not None:
        from zoneinfo import ZoneInfo

        day = lv.base.at.astimezone(ZoneInfo(kickoff.KICKOFF_TIMEZONE)).weekday()
        note = f"since {week_today.DAY_NAMES[day]}'s build"
    if earlier:
        note = f"+ {earlier} earlier · {note}"
    return Fact("News", f"{n} change{'s' if n != 1 else ''}", note)


def news_fact(inp: WeekInputs, since=None) -> Fact:  # noqa: ANN001 - datetime | None
    from dfs import lock_state

    if not inp.changes:
        return Fact("News", "no log yet", "the news log starts with a sync")
    start = since or inp.now - NEWS_WINDOW
    nets = lock_state.net_changes(inp.changes, start, inp.now)
    status = [n for n in nets if n.field == "status"]
    when = "since the build" if since else "in the last day"
    return Fact(
        "News",
        f"{len(status)} status change{'s' if len(status) != 1 else ''}",
        f"{len(nets) - len(status)} projection / ownership moves {when}",
    )


# Sunday's two commands that run more than once (Sam's Week 11 note), on the status line: the final sync on
# News, the late swap on Swaps open (`docs/SHORTCUTS.md`'s "final sync" and "late swap")
BUILD_SYNC = ("dfs sync", "Sync")
SUNDAY_SYNC = ("dfs sync --live", "Sync")
SUNDAY_SWAP = ("dfs lineups late-swap --refresh-injuries", "Late swap")
RECORD = ("dfs entries record", "Record")
CLOSE_WEEK = ("dfs week close --research", "Close the week")


def _with_run(f: Fact, inp: WeekInputs, run: tuple[str, str]) -> Fact:
    """`f` with its command: "<label> again" and when it last ran once it has run this week."""
    from dfs import nfl_calendar, runlog

    command, label = run
    start = datetime.combine(
        nfl_calendar.week_start_date(inp.week, inp.season), datetime.min.time()
    ).astimezone()
    last = runlog.last_run(inp.runs, " ".join(w for w in command.split() if not w.startswith("-")))
    if last is None or last.time < start:
        return replace(f, run=(command, label))
    return replace(f, run=(command, f"{label} again"), ran=ran_text(last.time, not last.ok))


def sunday_facts(inp: WeekInputs, lv) -> list[Fact]:  # noqa: ANN001
    facts = _sunday_facts(inp, lv)
    facts[1] = _with_run(facts[1], inp, SUNDAY_SYNC)
    facts[3] = _with_run(facts[3], inp, SUNDAY_SWAP)
    facts[4] = replace(facts[4], run=RECORD)
    return facts


def _sunday_facts(inp: WeekInputs, lv) -> list[Fact]:  # noqa: ANN001
    if lv is None:
        return [
            _lock_fact(lv),
            Fact("News", "-"),
            Fact("Lineups", "-"),
            Fact("Swaps open", "-"),
            _entered_fact(lv, inp),
        ]
    swaps = sum(1 for r in lv.changes.act if r.key not in lv.answered)
    return [
        _lock_fact(lv),
        _short_news(lv),
        _lineups_fact(lv),
        Fact("Swaps open", str(swaps), "changes with a better swap" if swaps else "nothing to take"),
        _entered_fact(lv, inp),
    ]


def _short_news(lv) -> Fact:  # noqa: ANN001 - lock_state.LockView
    """`change_fact` with a note that fits Lock's strip."""
    from dataclasses import replace

    return replace(change_fact(lv), note=f"{lv.base.since}, {kickoff.format_et(lv.base.at)}")


def _lineups_fact(lv) -> Fact:  # noqa: ANN001 - lock_state.LockView
    """His lineups in one tile (expert review, 1): unfinished or unmarked ones first, else the players at risk
    (Sam, 2026-11-18: each OUT / D / Q player in a lineup once, with the lineups he is in), else all clear."""
    from dfs import lineup_state, week_sunday

    risky = week_sunday.at_risk(lv)
    players = len({r.player_id for r in risky})
    held = week_sunday.lineups_holding(lv, risky)
    risk = f"{players} player{'s' if players != 1 else ''} at risk"
    found = (
        lv.lineups if lv.where or not lv.sources else ()
    )  # once the entries are what is checked, not the tab
    unmarked = len(lineup_state.unmarked(found))
    no_mark = f"{unmarked} {'has' if unmarked == 1 else 'have'} no Cash or GPP mark" if unmarked else ""
    done = f"{len(found) - len(lineup_state.unfinished(found))} of {len(found)} finished"
    if lineup_state.unfinished(found):
        note = " · ".join(x for x in (no_mark, risk if players else "") if x)
        return Fact("Lineups", done, note or "the rest have an empty spot", "warn")
    if players:
        note = f"OUT / D / Q, in {', '.join(held)}" + (f" · {no_mark}" if no_mark else "")
        return Fact("Lineups", risk, note, "warn")
    if no_mark:
        return Fact("Lineups", done, no_mark, "warn")
    if found:
        return Fact("Lineups", done, "all marked, nobody OUT / D / Q")
    health = _tile(lv, "health")
    if health is not None and health.value != "-":
        return Fact("Lineups", "none at risk", "no OUT / D / Q player in them")
    return Fact("Lineups", "none yet", "the Lineups tab or your entries")


def tuesday_facts(inp: WeekInputs) -> list[Fact]:
    c = inp.close or {}
    if not c:
        return [
            Fact("Week net", "not closed", "say “close the week” after the games"),
            Fact("Cash", "-"),
            Fact("Scorecards", "-"),
            Fact("Next", f"Week {inp.week + 1}", "after the close", run=CLOSE_WEEK, form=True),
        ]
    net = num(c.get("net"))
    cash = c.get("cash") or {}
    cashed, entered = cash.get("cashed"), cash.get("entered")
    cards: dict[str, int] = {}
    for r in c.get("scorecards") or []:
        st = proof.label(str(r.get("status") or ""))
        if st:
            cards[st] = cards.get(st, 0) + 1
    return [
        Fact(
            "Week net", "-" if net is None else f"{'-' if net < 0 else '+'}${abs(net):,.0f}", "every contest"
        ),
        Fact(
            "Cash",
            f"{cashed} of {entered}" if entered else "-",
            "double-ups cashed" if entered else "no double-ups entered",
        ),
        Fact(
            "Scorecards",
            f"{sum(cards.values())} models" if cards else "-",
            " · ".join(f"{n} {k.lower()}" for k, n in cards.items()),
        ),
        Fact(
            "Next",
            f"Week {inp.week + 1}",
            f"say “start week {inp.week + 1}”",
            run=(CLOSE_WEEK[0], "Close again"),
            form=True,
        ),
    ]


def status_lines(inp: WeekInputs, lv, by_id: dict[str, str]) -> dict[str, str]:  # noqa: ANN001
    return {
        "build": status_line("status-build", saturday_facts(inp, lv, by_id)),
        "lock": status_line("status-lock", sunday_facts(inp, lv)),
        "close": status_line("status-close", tuesday_facts(inp)),
    }


# -- when things ran, and what is stale ------------------------------------------------------------------------


def ran_text(at, failed: bool = False) -> str:  # noqa: ANN001 - datetime | None
    """ "last ran Sun 3:41 pm ET" (every time on the page says ET), "(failed)" when that run did."""
    if at is None:
        return ""
    return f"last ran {kickoff.format_et(at)}" + (" (failed)" if failed else "")


def stale_html(notes: list) -> str:  # noqa: ANN001 - list[week_today.Stale]
    """The stale notice as one line (Sam, 2026-11-18): the most urgent thing and what to say to fix it,
    "+N more" when there is more, the full sentences behind the click. Amber, unless all of it is a source
    that has not published yet (nothing to fix: grey). Always a `section[id]`, so the served page's refresh
    replaces it (and keeps it open if Sam opened it)."""
    if not notes:
        return '<section class="stalebox" id="stale-note"></section>'  # kept, so a live refresh can fill it
    top = notes[0]
    more = len(notes) - 1
    tone = "warn" if any(n.fix for n in notes) else ""
    fix = f' <span class="fix">say “{e(top.fix)}”</span>' if top.fix else ""
    full = "".join(f"<li>{e(n.text)}" + (f" Say “{e(n.fix)}”." if n.fix else "") + "</li>" for n in notes)
    return (
        '<section class="stalebox" id="stale-note">'
        f'<details class="wk-meta stale {tone}"><summary title="{e(" ".join(n.text for n in notes))}">'
        f'<span class="what">{e(top.short)}</span>{fix}'
        f'<span class="more">{f"+{more} more" if more else "why"}</span></summary>'
        f"<ul>{full}</ul></details></section>"
    )


def since_build(inp: WeekInputs):  # noqa: ANN201 - datetime | None
    return parse_time((inp.suggest or {}).get("at"))
