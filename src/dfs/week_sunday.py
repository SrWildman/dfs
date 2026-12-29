"""The design pass's Sunday (Sam, 2026-11-17 and 2026-11-18; the expert review's order, December 2026): the Week
page's Lock view, in the order he reads it on the slate's morning (Sunday's, or its own day's on a secondary
slate).

1. **Your lineups** (`#your-lineups`): every lineup on the Lineups tab (read fresh on the served page, else as of
   the last sync), one row each: its Cash / GPP mark or "not marked", the quarterback and his stack, "9 of 9" or
   "8 of 9, FLEX empty", the salary left, and anyone in it OUT, Doubtful or Questionable (`lineup_state`). An
   unfinished or unmarked lineup is amber. Week 13's 12:46 pm, three of six unfinished and the page all clear, is
   the case it must catch.
2. **Chalk your cash lineups lack** (`#chalk-sun`): every 30%+ CashOwn player, from the latest sync, missing from
   at least one cash lineup, a column per cash lineup. Week 9's CeeDee Lamb (20% Saturday night, 36% at 11:57 am
   and 41% at 12:40 pm Sunday) is the case it must catch. Information: no button writes the rules box.
3. **What changed since your build** (`#lock-card`; since the night before the slate when there is no build):
   one line when nothing that changed touches a lineup, open otherwise: the high-priority inactives first (an
   OUT / D / Q player in a lineup, the Default or the pool, listed while he is there, whatever the time of the
   change), then the week's movement that has a better swap, by points at stake. The rest sits in one fold, "No
   action needed". Every rule is blueprint C2's (`lock_state`): before lock the lineups are the Lineups tab (no
   recording needed), swaps are the inactives check's pivots, and Swap / Keep / Later record to the decision
   log (`/api/lock`) and never write a sheet.
4. **Before lock** (`#prelock`): the six checks, one line each (the DK Upload count and the open-slot wind are
   the retired Cockpit tab's, December batch F10); one line in all when none is wrong.
5. **Late window** (`#late`): folded to one line.

Pure: it renders a `lock_state.LockView` and the week's inputs. Layout and type come from `week_style`."""

from __future__ import annotations

from dfs import inactives, kickoff, lineup_state, small_slate, week_plays, week_saturday, week_today
from dfs import lock_state as ls
from dfs import week_board as wb
from dfs.player_join import normalize_name
from dfs.week_inputs import WeekInputs, parse_time
from dfs.week_page import num, pct
from dfs.week_style import card, e, fold

LINEUPS_ID = "your-lineups"
LOCK_ID = "lock-card"  # the id the Lock state's buttons, tests and links already use
CHALK_ID = "chalk-sun"
CHECKS_ID = "prelock"
LATE_ID = "late"

MAX_COLUMNS = 4  # cash lineups with a column each on the chalk card; more, and one "missing from" column

LINEUPS_HOW = (
    "The Lineups tab: each lineup's nine Name cells and the Cash or GPP mark on its Total row, read when this "
    "page was drawn (the served page) or by the last sync. The stack is his quarterback's own RB / WR / TE. "
    "Salary left is under the $50,000 cap. OUT, D and Q are the "
    "latest sync's, for players whose game has not started."
)
LOCK_HOW = (
    "The news change log (data/news/changes.csv) netted from the baseline (the build your lineups came from, "
    "else 9 pm ET the night before the slate). First: every OUT / D / Q player in a lineup, the Default or your pool, listed while "
    "he is there whatever the time of the change. Then what moved (a status, CalPts by 1+ pt, ownership by 5+ "
    "points) and has a better swap. Sorted by points at stake. Best swap = the inactives check's pivot (same "
    "slot, the salary he frees plus what the lineup leaves, game not started, clean status), the most CalPts "
    "(a GPP lineup's tie goes to the lower GppOwn), offered when it gains "
    f"{ls.MIN_SWAP_GAIN:g}+ pts. Before lock the lineups are the "
    "Lineups tab; after it, the entries you recorded. From: changes.csv, EdgeRaw Avail / CalPts / CashOwn / "
    "GppOwn / GameStart / Salary."
)
CHALK_SUN_HOW = (
    "Every player with CashOwn 30% or more in the latest sync (the double-up field's projected ownership; a "
    "small slate's own cut) who is missing from at least one of your cash lineups and is not OUT or IR. Your cash "
    "lineups: those marked Cash on the Lineups tab (with none marked, the unmarked ones); once the games start, "
    "your recorded entries in a cash contest; the Default when there are none. Chalk = 45% and up, likely = 30% "
    "to 44%. From: EdgeRaw CashOwn / CalPts / Salary / Avail, changes.csv."
)
CHECKS_HOW = (
    "Six checks on the lineups (the Lineups tab before lock): no OUT / IR / Doubtful player, the latest player "
    "of each lineup in a FLEX-eligible slot, every contest has an entry (the recorded entries; before them, "
    "the DK Upload tab read now: entries with no lineup picked and their fees), salary sanity, no open slot "
    f"in a {ls.WIND_MPH:g}+ mph wind outdoors (EdgeRaw Wind / Roof), no cheap same-team pair in a cash lineup. "
    "Grey when fine, amber only when wrong."
)


# -- your lineups ------------------------------------------------------------------------------------------


def _flagged(st: lineup_state.LineupState, by_name: dict[str, dict], now) -> list[tuple[str, str]]:  # noqa: ANN001
    """(name, OUT / IR / D / Q) for each player in the lineup whose game has not started."""
    out = []
    for n in st.names:
        r = by_name.get(normalize_name(n)) if n else None
        if r is not None and (status := inactives.status(r)) in ls.LIVE and not inactives.started(r, now):
            out.append((str(r.get("Name") or n), status))
    return out


def _last(name: str) -> str:
    """The last name for a list ("St. Brown", where `week_board.short_name` alone says "Brown")."""
    words, last = str(name).split(), wb.short_name(name)
    return f"St. {last}" if "St." in words[1:-1] else last


def _stack(st: lineup_state.LineupState) -> str:
    if not st.qb:
        return '<span class="meta">no quarterback yet</span>'
    out = f"<b>{e(st.qb)}</b>"
    if st.mates:
        out += " + " + e(", ".join(_last(n) for n in st.mates))
    return out


def _lineup_row(st: lineup_state.LineupState, by_name: dict[str, dict], now) -> str:  # noqa: ANN001
    cls = {"Cash": "tag cashk", "GPP": "tag gppk"}.get(st.mark, "tag q")
    flags = "".join(
        f'<span class="fl"><span class="tag {"q" if status == "Q" else "out"}">{e(status)}</span> {e(name)}</span>'
        for name, status in _flagged(st, by_name, now)
    )
    if st.left is None:
        left = "-"
    elif st.left < 0:
        left = f'<span class="todo">${-st.left:,} over</span>'
    else:
        left = f"${st.left:,}"
    return (
        f'<div class="lr" data-lineup="{e(st.label)}"><span class="lb">{e(st.label)}</span>'
        f'<span><span class="{cls}">{e(st.mark or "not marked")}</span></span>'
        f'<span class="who1">{_stack(st)}{f"<div>{flags}</div>" if flags else ""}</span>'
        f'<span class="st {"ok9" if st.finished else "todo"}">{e(st.text)}</span>'
        f'<span class="r lf">{left}</span></div>'
    )


def lineups_html(inp: WeekInputs, lv: ls.LockView | None) -> str:
    """Lock's first card: every lineup he has started, finished or not."""
    title = "Your lineups"
    found = lv.lineups if lv is not None else ()
    if not found:
        return card(LINEUPS_ID, title, '<p class="empty">No lineup on the Lineups tab yet.</p>')
    by_name = ls._by_name(inp.edge or [])
    head = (
        '<div class="lr h"><span>Lineup</span><span>Type</span><span class="who1">Quarterback and his stack</span>'
        '<span class="st">Players in</span><span class="r lf">Salary left</span></div>'
    )
    foot = "Type is the Cash or GPP mark on each lineup's Total row."
    if lineup_state.unmarked(found):
        foot += (
            " A lineup with no mark is not counted as cash."
            if lineup_state.any_cash_mark(s.mark for s in found)
            else " None is marked Cash, so the ones with no mark are checked as cash."
        )
    body = head + "".join(_lineup_row(st, by_name, inp.now) for st in found)
    return card(
        LINEUPS_ID,
        title,
        f'<div class="lrs">{body}</div>',
        sub=e(f"from the Lineups tab, {lv.lineups_at}"),
        foot=e(foot),
        how=LINEUPS_HOW,
    )


# -- what changed ------------------------------------------------------------------------------------------


def holders(lv: ls.LockView | None) -> set[str]:
    """Every name in a lineup the Lock state checks (normalised), or the Default's own nine when there is no
    lineup: a row's `touches` also counts lineups a teammate's news reaches, so "in a lineup" is asked here."""
    if lv is None:
        return set()
    names = [n for s in lv.sources for n in s.names] if lv.sources else lv.default_names
    return {normalize_name(n) for n in names if str(n).strip()}


def at_risk(lv: ls.LockView | None) -> list[ls.Row]:
    """The OUT / D / Q players in a lineup (or the Default, when no lineup is on file), game not started."""
    if lv is None:
        return []
    mine = holders(lv)
    return [
        r for r in lv.changes.all if r.status in ls.LIVE and not r.started and normalize_name(r.name) in mine
    ]


def lineups_holding(lv: ls.LockView, rows: list[ls.Row]) -> list[str]:
    """The labels of the lineups that hold any of `rows`' players (the Default's label when none is on file)."""
    keys = {normalize_name(r.name) for r in rows}
    labels = {s.label for s in lv.sources if keys & {normalize_name(n) for n in s.names}}
    if not lv.sources and keys & holders(lv):
        labels = {ls.DEFAULT_LABEL}
    return sorted(labels, key=lambda x: (len(x), x))


def is_inactive(r: ls.Row) -> bool:
    """A live problem: his status now is OUT / IR / D / Q (`lock_state.rows` only lists one that touches a
    lineup, the Default or the pool)."""
    return r.status in ls.LIVE


def lead_rows(lv: ls.LockView) -> tuple[list[ls.Row], list[ls.Row]]:
    """(the rows that lead, the rest). Lead: every live problem, and every change with a better swap whose game
    has not started; inactives first, rows in a lineup before pool-only ones, then by points at stake."""
    lead, rest = [], []
    for r in lv.changes.all:
        (lead if is_inactive(r) or (r.swap is not None and not r.started) else rest).append(r)
    lead.sort(
        key=lambda r: (
            not r.in_lineup,
            not is_inactive(r),
            -r.stake,
            -ls.WORSE.get(r.status, 0),
            r.name,
        )
    )
    return lead, rest


def _status_tag(r: ls.Row) -> str:
    if not is_inactive(r):
        return ""
    cls = "out" if r.status in ("OUT", "IR", "D") else "q"
    return f'<span class="tag {cls}">{e(r.status)}</span> '


def _buttons(r: ls.Row, lv: ls.LockView, live: bool) -> str:
    """Swap / Keep / Later (`week_views._lock_buttons`); Swap only when there is a swap to make."""
    from dfs import week_views as wv

    html = wv._lock_buttons(r, lv.answered, live)
    if r.swap is None and 'data-action="swap"' in html:
        start = html.index('<button type="button" class="lockbtn primary"')
        html = html[:start] + html[html.index("</button>", start) + len("</button>") :]
    return html


def _row(r: ls.Row, lv: ls.LockView, live: bool, mine: set[str]) -> str:
    from dfs import week_views as wv

    when = e(ls.clock(r.seen)) if r.seen else '<span title="before this week\'s log">earlier</span>'
    sub = f"{r.position} · {r.team}" + (
        f" · CalPts {wv._signed(r.d_points)}" if r.d_points is not None else ""
    )
    started = " · <b>game started</b>" if r.started else ""
    via = (
        '<span class="meta">through his teammates: </span>'
        if r.touches and normalize_name(r.name) not in mine
        else ""
    )
    who = wv._who(r, "; ")
    if who == '<span class="dim">-</span>':
        who = ""
    return (
        f'<div class="chg{" inact" if is_inactive(r) else ""}" data-row="{e(r.key)}">'
        f'<div class="when">{when}</div>'
        f'<div class="what">{_status_tag(r)}<b>{wv._what_line(r)}</b> <span class="meta">{e(sub)}{started}</span>'
        + (f'<div class="meta">{who}</div>' if who else "")
        + f'<div class="tchs">{via}{wv._touch(r)}</div></div>'
        f'<div class="swap">{wv._swap_cell(r)}</div>'
        f'<div class="btns">{_buttons(r, lv, live)}</div></div>'
    )


def changed_line(lv: ls.LockView, lead: list[ls.Row]) -> str:
    """The card's one line when nothing that changed touches a lineup."""
    if not lv.has_log and not lead:
        return "no change logged this week yet"
    line = "nothing that touches your lineups"
    groups: dict[str, list[str]] = {}
    for r in lead:
        if is_inactive(r):
            groups.setdefault(ls.STATUS_WORD.get(r.status, r.status), []).append(r.name)
    said = []
    for word, names in groups.items():
        names = names if len(names) <= 3 else [*names[:2], f"{len(names) - 2} more"]
        said.append(f"{lineup_state.and_list(names)} {word}")
    if said:
        line += f"; in your pool: {', '.join(said)}"
    return line


def changed_html(inp: WeekInputs, lv: ls.LockView | None, live: bool) -> str:
    title = f"What changed {lv.base.since}" if lv is not None else "What changed"
    if lv is None:
        return card(LOCK_ID, title, '<p class="empty">Nothing to show: no slate synced.</p>')
    lead, rest = lead_rows(lv)
    since = lv.base.label
    where = f"lineups: {lv.where}" if lv.where else "lineups: your recorded entries" if lv.sources else ""
    sub = e(" · ".join(x for x in (since, "by points at stake", where) if x))
    parts = []
    if not lv.has_log:
        last = f"last sync {ls.when(lv.synced)}" if lv.synced else "no sync on file"
        parts.append(f'<p class="empty">No change logged this week yet ({e(last)}).</p>')
    if lead:
        mine = holders(lv) | {normalize_name(n) for n in lv.default_names}
        parts.append('<div class="chgs">' + "".join(_row(r, lv, live, mine) for r in lead) + "</div>")
    elif lv.has_log:
        parts.append('<p class="empty">No inactive player in your lineups, the Default or your pool, and nothing '
                     "that moved has a better swap.</p>")  # fmt: skip
    if rest or lv.changes.other:
        from dfs import week_views as wv

        items = "".join(wv._none_row(r) for r in rest)
        other = (
            f'<li class="dim">{lv.changes.other} other change{"s" if lv.changes.other != 1 else ""} touch no '
            "lineup and no pooled player</li>"
            if lv.changes.other
            else ""
        )
        parts.append(
            f'<details class="noact"><summary>No action needed ({len(rest)}) '
            '<span class="meta">moved, touches your lineups or pool, nothing better fits</span></summary>'
            f'<ul class="noact">{items}{other}</ul></details>'
        )
    body = f'<div class="sec-b">{"".join(parts)}</div>'
    foot = (
        "Swap, Keep and Later record your choice in the decision log and name the swap; you make it on "
        "DraftKings. Nothing here writes a sheet."
    )
    if any(r.in_lineup for r in lv.changes.all):  # a card, so a refresh never folds it away
        head = card(LOCK_ID, title, body, sub=sub, foot=foot, how=LOCK_HOW)
    else:
        line = changed_line(lv, lead)
        head = fold(LOCK_ID, title, line, f'{body}<div class="sec-f">{foot}</div>', how=LOCK_HOW)
    return head.replace(f'id="{LOCK_ID}"', f'id="{LOCK_ID}" data-state="{e(lv.state)}"', 1)


# -- chalk your cash lineups lack -------------------------------------------------------------------------------


def cash_lineups(inp: WeekInputs, lv: ls.LockView | None) -> list[tuple[str, list[str]]]:
    """His cash lineups as (label, names): the cash ones among the lineups the Lock state reads (the Lineups
    tab before lock, the recorded entries after), else Saturday's one (the Default, the newest cash build)."""
    cash = ls.unique_labels([s for s in (lv.sources if lv is not None else ()) if s.kind == inactives.CASH])
    if cash:
        return [(s.label, [str(n) for n in s.names if str(n).strip()]) for s in cash]
    names, where = week_saturday.your_cash_lineup(inp)
    return [("the Default" if "Default" in where else where, names)] if names else []


def own_at_baseline(inp: WeekInputs, lv: ls.LockView | None) -> dict[str, float]:
    """Name -> CashOwn at the baseline, for every player whose cash ownership moved since (the rest did not)."""
    if lv is None:
        return {}
    out = {}
    for n in ls.net_changes(inp.changes, lv.base.at, inp.now):
        if n.field == "cash_own" and (b := num(n.before)) is not None:
            out[n.name] = b
    return out


def _all_have(names: list[str], many: int) -> str:
    """ "London, Irving and Robinson are in both": the chalk every cash lineup already holds."""
    if not names:
        return ""
    if len(names) > 5:
        return f"; {len(names)} more are in {'both' if many == 2 else 'all of them' if many > 2 else 'it'}"
    where = "it" if many == 1 else "both" if many == 2 else f"all {many}"
    return f"; {lineup_state.and_list([_last(n) for n in names])} {'is' if len(names) == 1 else 'are'} in {where}"


def chalk_html(inp: WeekInputs, lv: ls.LockView | None) -> str:
    cash = cash_lineups(inp, lv)
    one = len(cash) == 1
    title = f"Chalk your cash lineup{'' if one else 's'} lack{'s' if one else ''}"
    if not cash:
        return card(
            CHALK_ID, title, '<p class="empty">No cash lineup yet: it compares the chalk with one.</p>'
        )
    rows = week_saturday.chalk_not_on(inp, [])  # every chalk player, most owned first
    if rows is None:
        text = f"Ownership is not published yet ({week_today.own_publishes()})."
        return card(CHALK_ID, title, f'<p class="empty">{e(text)}</p>')
    held = [(label, {normalize_name(n) for n in names}) for label, names in cash]
    lack = [r for r in rows if not all(normalize_name(r.get("Name")) in has for _, has in held)]
    line = small_slate.percent(week_plays.slate_cut(inp.edge))
    against = "" if not one else f", against {cash[0][0]}"
    has_all = [str(r.get("Name")) for r in rows if r not in lack]
    sub = f"{line} or more of the double-up field{against}{_all_have(has_all, len(cash))}"
    if not lack:
        words = "No player is expected to be that popular." if not rows else (
            f"Nothing missing: every player expected in {line} or more of the double-up field is in "
            f"{'it' if one else 'every one'}."
        )  # fmt: skip
        return card(CHALK_ID, title, f'<p class="empty">{e(words)}</p>', sub=e(sub), how=CHALK_SUN_HOW)
    base = own_at_baseline(inp, lv)

    def moved(r: dict) -> float:
        before = base.get(str(r.get("Name")))
        return 0.0 if before is None else ((num(r.get("CashOwn")) or 0) - before) * 100

    moves = any(abs(moved(r)) >= 1 for r in lack)
    columns = len(held) <= MAX_COLUMNS
    body = []
    for r in lack:
        key, own = normalize_name(r.get("Name")), num(r.get("CashOwn")) or 0
        word = lineup_state.chalk_word(own)
        if columns:
            cells = "".join(
                '<td class="n"><span class="yes">✓</span></td>'
                if key in has
                else '<td class="n"><span class="no">no</span></td>'
                for _, has in held
            )
        else:
            cells = f"<td>{e(', '.join(label for label, has in held if key not in has))}</td>"
        body.append(
            f'<tr data-id="{e(wb.pid(r))}"><td class="who">{week_saturday.player(r, week_saturday.game_meta(r))}</td>'
            f'<td class="n hm">{week_saturday._money(r.get("Salary"))}</td>'
            f'<td class="n hm">{week_saturday._f(r.get("CalPts"))}</td>'
            f'<td class="n"><b>{pct(own)}</b>{f" <span class=meta>{word}</span>" if word else ""}</td>'
            + (f'<td class="n hm">{f"{moved(r):+.0f}" if abs(moved(r)) >= 1 else ""}</td>' if moves else "")
            + cells
            + "</tr>"
        )
    heads = (
        "".join(f'<th class="n">in {e(label)}</th>' for label, _ in held)
        if columns
        else "<th>Missing from</th>"
    )
    head = (
        '<tr><th>Player</th><th class="n hm">Salary</th><th class="n hm">CalPts</th><th class="n">CashOwn</th>'
        + (f'<th class="n hm">{e(lv.base.since)}</th>' if moves else "")
        + heads
        + "</tr>"
    )
    return card(
        CHALK_ID,
        title,
        f'<div class="sec-b flush"><table class="t">{head}{"".join(body)}</table></div>',
        sub=e(sub),
        foot="Information only. The swap is yours to make.",
        how=CHALK_SUN_HOW,
    )


# -- before lock ------------------------------------------------------------------------------------------------


def checks_html(lv: ls.LockView | None) -> str:
    if lv is None or not lv.checks:
        return ""
    items = []
    for c in lv.checks:
        cls = "bad" if c.ok is False else ("unk" if c.ok is None else "fine")
        mark = "!" if c.ok is False else ("?" if c.ok is None else "✓")
        items.append(
            f'<li class="chk1 {cls}" data-key="{e(c.key)}" title="{e(c.detail)}"><span class="mk">{mark}</span>'
            f'<b>{e(c.text)}</b><span class="meta">{e(c.detail)}</span></li>'
        )
    bad = sum(1 for c in lv.checks if c.ok is False)
    body = f'<ul class="chk1s">{"".join(items)}</ul>'
    if bad:  # a card, so a refresh never folds it away
        return card(CHECKS_ID, "Before lock", body, sub=f"{bad} to look at", how=CHECKS_HOW)
    fine = sum(1 for c in lv.checks if c.ok)
    unknown = len(lv.checks) - fine
    line = "; ".join(
        x
        for x in (
            f"{fine} check{'s' if fine != 1 else ''} fine" if fine else "",
            f"{unknown} can't be checked yet" if unknown else "",
        )
        if x
    )
    return fold(CHECKS_ID, "Before lock", line, body, how=CHECKS_HOW)


# -- the late window --------------------------------------------------------------------------------------------


def late_line(lv: ls.LockView | None) -> str:
    if lv is None or not lv.late:
        return "no player in your lineups plays after the first kickoff, or every game has started"
    players = {i.name for lu in lv.late for i in lu.items}
    swaps = sum(1 for lu in lv.late for i in lu.items if i.alt is not None)
    return (
        f"{len(players)} player{'s' if len(players) != 1 else ''} in later games across {len(lv.late)} "
        f"lineup{'s' if len(lv.late) != 1 else ''}; {swaps or 'no'} spot{'s' if swaps != 1 else ''} could swap for more"
    )


SAME_LINEUP = 7  # of the nine names: a lineup a late-swap run saw, up to two swaps ago


def standings(inp: WeekInputs, lv: ls.LockView) -> dict[str, str]:
    """{lineup label: where it stands on the line that pays}, from this week's last late-swap run
    (`late_swap_store`, `late_swap_position.paid_text`). The run's lineup is matched by its names: after the
    first kickoff the lineups are the recorded entries, whose labels are not the Lineups tab's numbers."""
    run = [r for r in (inp.late_swap or {}).get("lineups") or [] if r.get("paid")]
    out = {}
    for src in ls.unique_labels(lv.sources):
        mine = {normalize_name(n) for n in src.names if str(n).strip()}
        shared = [(len(mine & {normalize_name(n) for n in r.get("names") or []}), r) for r in run]
        n, best = max(shared, key=lambda x: (x[0], x[1].get("goal") == src.kind), default=(0, None))
        if best is not None and n >= SAME_LINEUP:
            since = "" if n >= len(mine) else ", before you changed it"
            out[src.label] = f"{best['paid']}{since}"
    return out


def standing_note(inp: WeekInputs, lv: ls.LockView | None, stands: dict[str, str]) -> str:
    """When the standings were read, or what is missing for them (nothing before the first kickoff)."""
    starts = ls.kickoffs(inp.edge)
    if lv is None or not lv.late or not starts or inp.now < starts[0]:
        return ""
    if stands:
        at = ls.when(parse_time((inp.late_swap or {}).get("saved_at")))
        return f'<p class="meta">Against the line that pays, at your last late swap ({e(at)}).</p>'
    return (
        '<p class="meta">Where each lineup stands against the line that pays: run late swap while the games '
        "are on (it reads the live scores).</p>"
    )


def _late_rows(lv: ls.LockView | None, stands: dict[str, str]) -> str:
    from dfs.week_page import pn

    if lv is None or not lv.late:
        return (
            '<p class="dim">No player in your lineups plays after the first kickoff, or every game has '
            "started.</p>"
        )
    rows = []
    for lu in lv.late:
        contests = f"{lu.contests} contest{'s' if lu.contests != 1 else ''}" if lu.contests else lu.kind
        stand = stands.get(lu.label, "")
        rows.append(
            f'<tr class="lw-head"><th colspan=2>{e(lu.label)} <span class=dim>{e(contests)}</span>'
            + (f'<div class="stand">{e(stand[:1].upper() + stand[1:])}</div>' if stand else "")
            + "</th></tr>"
        )
        for i in lu.items:
            swap = '<span class="dim">-</span>'
            if i.alt is not None:
                more = i.alt.salary - (i.salary or 0)
                swap = (
                    f"could swap to {pn(i.alt.name, i.alt.team)} <span class=up>{e(f'{i.gain:+.1f} pts')}</span> "
                    f"{'+' if more >= 0 else '−'}${abs(more):,}"
                )
            money = f" · ${i.salary:,}" if i.salary else ""
            rows.append(
                f"<tr><td>{pn(i.name)} <span class=dim>{e(i.slot)} · {e(kickoff.with_et(i.kickoff_text))}{money}</span></td>"
                f"<td>{swap}</td></tr>"
            )
    return '<div class="scroll"><table class="late">' + "".join(rows) + "</table></div>"


def late_html(inp: WeekInputs, lv: ls.LockView | None) -> str:
    stands = standings(inp, lv) if lv is not None else {}
    body = standing_note(inp, lv, stands) + _late_rows(lv, stands)
    return fold(
        LATE_ID,
        "Late window",
        late_line(lv),
        f'<div class="sec-b">{body}</div>',
        how="Your players whose games start after the first kickoff, by lineup, with the best pivot still "
        "open for each (same slot, salary he frees plus what the lineup leaves; the most CalPts, and in a GPP "
        "lineup the lower GppOwn on a tie). Where a lineup stands is the last late swap's: its middle "
        "simulated finish against the cash line, or in a GPP against the share its contests pay (their own "
        "past payouts, else your GPPs this season, about 22%), and the chance it gets there. About = no "
        "export of the real field, so the line is estimated from the live scores and projected ownership. "
        "From: EdgeRaw GameStart / Salary / CalPts, late_swap.json.",
    )


def sunday_html(inp: WeekInputs, lv: ls.LockView | None, live: bool) -> str:
    """The Sunday view's main column, in order."""
    return (
        lineups_html(inp, lv)
        + chalk_html(inp, lv)
        + changed_html(inp, lv, live)
        + checks_html(lv)
        + late_html(inp, lv)
    )


CSS = """
.lrs{padding-bottom:4px}
.lr{display:grid;grid-template-columns:44px 84px minmax(0,1fr) 190px 84px;gap:4px 10px;align-items:baseline;
padding:8px 16px;border-top:1px solid var(--line)}
.lr.h{font-size:12px;color:var(--ink-3);border-top:0;padding-top:0}
.lr .lb{font-weight:600}.lr .r{text-align:right;font-variant-numeric:tabular-nums}
.lr .ok9{color:var(--ink-2)}.lr .todo{color:var(--warn);font-weight:600}
.lr .fl{display:inline-block;margin:2px 12px 0 0;font-size:13px}
.stand{font-weight:400;color:var(--ink);font-size:13px;padding:1px 0 4px}
.tag.cashk{background:var(--accent-soft);color:var(--cash)}.tag.gppk{background:var(--gpp-soft);color:var(--gpp)}
.yes{color:var(--good);font-weight:600}.no{color:var(--ink-3)}
.chgs{display:flex;flex-direction:column}
.chg{display:grid;grid-template-columns:64px minmax(0,1.4fr) minmax(0,1fr) auto;gap:4px 12px;align-items:start;
padding:10px 0;border-top:1px solid var(--line)}
.chg:first-child{border-top:0}
.chg .when{font-size:12px;color:var(--ink-3);padding-top:2px;font-variant-numeric:tabular-nums}
.chg .what b{font-weight:600}.chg .tchs{margin-top:4px}
.chg .swap{font-size:13px}.chg .swap .up{color:var(--good)}
.chg .btns .lockbtns{display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end}
.chg.inact .when{color:var(--bad)}
.tch{display:inline-block;font-size:11px;line-height:18px;padding:0 6px;border-radius:4px;background:var(--sunk);
color:var(--ink-2);margin-right:2px}.tch.pool{background:transparent;border:1px solid var(--accent);color:var(--accent)}
details.noact{margin-top:8px}details.noact summary{cursor:pointer;font-size:13px}
ul.noact{list-style:none;padding:0;margin:6px 0 0;font-size:13px}ul.noact li{padding:4px 0;border-top:1px solid var(--line)}
ul.chk1s{list-style:none;margin:0;padding:0 16px 8px}
.chk1{display:grid;grid-template-columns:18px auto minmax(0,1fr);gap:8px;align-items:baseline;padding:5px 0;
border-top:1px solid var(--line);color:var(--ink-3)}
.chk1:first-child{border-top:0}
.chk1 .meta{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.chk1 b{font-weight:500;color:var(--ink-2);white-space:nowrap}
.chk1.bad{color:var(--warn)}.chk1.bad b{color:var(--warn)}.chk1.bad .meta,.chk1.unk .meta{white-space:normal}
@media(max-width:700px){
.lr{grid-template-columns:36px minmax(0,1fr) auto;row-gap:2px}.lr.h{display:none}
.lr .who1{grid-column:2/-1;grid-row:2}.lr .st{grid-column:2/-1;grid-row:3}.lr .lf{grid-column:3;grid-row:1}
.chg{grid-template-columns:52px minmax(0,1fr)}.chg .swap,.chg .btns{grid-column:2}
.chg .btns .lockbtns{justify-content:flex-start}
.chk1{grid-template-columns:18px minmax(0,1fr)}.chk1 .meta{grid-column:2;white-space:normal}.chk1 b{white-space:normal}}
"""
