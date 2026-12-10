"""The Saturday view's own blocks (design pass, PR 1; Sam's answers of 2026-11-17).

- **The slate digest** (before a build it leads the day; after one it folds under the cash board): the games
  ranked by total with each team's implied total and the line's move since the opening snapshot, the key
  injuries and the line moves in one list, then the best plays per position (three per position, one number
  each: CalPts; the rest is in the drawer), the pool square on every name.
- **Chalk you're not on**: every player projected at 30%+ double-up ownership (CashOwn) who is not in Sam's
  cash lineup, in two groups by how often that number was right (`lineup_state.chalk_word`), with the 20-29%
  names in one line under them. The lineup is the one he marked Cash, else the Default cash lineup, else the
  newest round's first cash build, else the cash lineup he entered. Before the slate's build day it is the
  `Early chalk guess`, folded to one line. Information only.
- **Fades**: FADE↓ (Model Check's signal, with its record), folded to the names.
- **Someone else** for an open spot (`spot_options`): every slate player who fits the slot (his position;
  RB / WR / TE for FLEX) and the salary (the Default's player's salary plus what the Default leaves), not
  already in the Default, with his difference against the Default's player. The page lists the ones in his
  pool; a pick writes the same `cash: Name` on Always use as a card pick (`week_actions.decide_pool`).

Pure: everything reads `WeekInputs` and the board.
"""

from __future__ import annotations

from dfs import lineup_state, small_slate, week_plays, week_today
from dfs import week_board as wb
from dfs.week_inputs import WeekInputs
from dfs.week_page import TRUST, builds_of, chip_html, e, num, pct, pn
from dfs.week_style import card, fold

POSITIONS = week_plays.POSITIONS
SKILL = ("RB", "WR", "TE")
BEST_PER_POS = 3
MOVE_SPREAD = 1.0  # a spread move this big (points, since the opening snapshot) is listed as a line move
CASH_FORMATS = ("Double Up", "50/50", "H2H", "Head to Head", "Multiplier")
CHALK_ID = "chalk-off"
DIGEST_ID = "digest"
FADES_ID = "fades"


def _money(v: object) -> str:
    x = num(v)
    return "-" if x is None else f"${x:,.0f}"


def _f(v: object, digits: int = 1) -> str:
    x = num(v)
    return "-" if x is None else f"{x:.{digits}f}"


def _signed(v: float | None, digits: int = 1) -> str:
    return "" if v is None or abs(v) < 0.05 else f"{v:+.{digits}f}"


def player(row: dict, meta: str = "") -> str:
    """The player cell: position, the name (opens the drawer; the page puts the pool square before it), a
    status tag, then a 12 px meta line."""
    status = wb.avail(row)
    tag = ""
    if status in ("Q", "D"):
        tag = f' <span class="tag q">{e(status)}</span>'
    elif status in ("OUT", "IR"):
        tag = f' <span class="tag out">{e(status)}</span>'
    return (
        f'<span class="posl">{e(row.get("Position", ""))}</span>{pn(row.get("Name", ""), row.get("Team", ""), wb.pid(row))}'
        f"{tag}" + (f'<span class="meta"> {meta}</span>' if meta else "")
    )


def game_meta(row: dict) -> str:
    opp = str(row.get("Opp") or "")
    return e(f"{row.get('Team', '')} v {opp}" if opp else str(row.get("Team", "")))


# -- your cash lineup --------------------------------------------------------------------------------------


def _cash_entry(lineup: dict) -> bool:
    return any(
        any(f.lower() in str(c.get("format") or c.get("name") or "").lower() for f in CASH_FORMATS)
        for c in lineup.get("contests") or []
    )


def your_cash_lineup(inp: WeekInputs, typed: list[dict] | None = None) -> tuple[list[str], str]:
    """(the names, where they came from): every name in the lineups marked Cash among `typed` (the Lineups
    tab's, `lineup_state`), else the Default cash lineup, else the newest round's first cash build,
    else the cash lineup he entered; ([], "") when there is none."""
    mine = [x for x in lineup_state.states(typed, inp.edge) if x.mark == "Cash" and x.filled]
    if mine:
        names = list(dict.fromkeys(n for x in mine for n in x.names if n))
        return names, f"your cash lineup{'' if len(mine) == 1 else 's'} ({', '.join(x.label for x in mine)})"
    d = (inp.cash_core or {}).get("default") or {}
    if d.get("names"):
        return list(d["names"]), "the Default cash lineup"
    cash = builds_of(inp, "cash")
    if cash and cash[0].get("names"):
        return list(cash[0]["names"]), "cash build 1 of the newest round"
    for lu in (inp.entered or {}).get("lineups") or []:
        if _cash_entry(lu) and lu.get("names"):
            return list(lu["names"]), "the cash lineup you entered"
    return [], ""


def chalk_not_on(inp: WeekInputs, names: list[str]) -> list[dict] | None:
    """The 30%+ CashOwn players not in `names` (a small slate: its own cut, `week_plays.slate_cut`), most
    owned first; None before CashOwn publishes."""
    mine = set(names)
    cut = week_plays.slate_cut(inp.edge)
    published = False
    out = []
    for r in inp.edge or []:
        own = num(r.get("CashOwn"))
        if own is None:
            continue
        published = True
        if own >= cut and r.get("Name") not in mine and wb.avail(r) not in ("OUT", "IR"):
            out.append(r)
    if not published:
        return None
    return sorted(out, key=lambda r: -(num(r.get("CashOwn")) or 0))


CHALK_HOW = (
    "Every player with CashOwn (the double-up field's projected ownership) 30% or more who is not in your cash "
    "lineup (the one marked Cash, else the Default, else the newest round's first cash build, else the cash lineup you entered) and is "
    "not OUT or IR. Play keeps him in every cash build and Fade keeps him out; the cash builds run again after "
    "either. From: EdgeRaw CashOwn / CalPts / Salary / Avail, data/week/inputs/*-cash_core.json."
)
DIGEST_HOW = (
    "Games ranked by the Vegas total, the implied team totals from the spread; injuries are OUT / D / Q among "
    "each team's likely starters (the top earners by salary at each position, IR left out), with who gains (the "
    "plays model's teammate bump); a line move is 2+ points of total or 1+ point of spread since the "
    "week's opening snapshot. Best plays: the board's top three per position, shown by CalPts. "
    "From: EdgeRaw Total / Spread / TotMove / Avail / Salary / CalPts."
)
FADES_HOW = (
    "FADE↓ is the signal, with its record from Model Check. The plays model's own calls are on Model vs "
    "sources. From: EdgeRaw flags."
)


def chalk_html(
    inp: WeekInputs,
    *,
    sid: str = CHALK_ID,
    prev: dict[str, float] | None = None,
    ds: list | None = None,
    live: bool = False,
    lineup: tuple[list[str], str] | None = None,
    controls: bool = True,
    foot: str = "",
    how: str = CHALK_HOW,
    since: str = "since your build",
) -> str:
    """The card. `prev` (Sunday) maps a name to his CashOwn at the baseline, for the move column (headed
    `since`, the baseline in words: `lock_state.Baseline.since`); `ds` are the
    page's chalk decisions (`week_board.decisions`): a row with one carries its Play / Fade (`cash: Name` on
    Always use / Never use), the same answer the old decisions block gave. `lineup` is (names, where) when the
    caller knows the cash lineup (Sunday: the Lineups tab's cash lineups); `controls=False` leaves out the
    Play / Fade column (Sunday writes no sheet); `foot` goes under the Maybe line."""
    names, where = lineup if lineup is not None else your_cash_lineup(inp)
    rows = chalk_not_on(inp, names)
    line = small_slate.percent(week_plays.slate_cut(inp.edge))
    title = "Chalk you're not on"
    if not names:
        return card(sid, title, '<p class="empty">No cash lineup yet: it compares the chalk with one.</p>')
    if rows is None:
        return card(
            sid, title, f'<p class="empty">Ownership is not published yet ({week_today.own_publishes()}).</p>'
        )
    maybe = maybe_line(inp, names)
    if not rows:
        return card(
            sid,
            title,
            f'<p class="empty">Every player projected at {line}+ cash ownership is in {e(where)}.</p>',
            sub=f"against {e(where)}",
            foot=maybe,
        )
    sub = f"not in {e(where)}"
    if _main_cut(inp):
        sub += "; right = he ended up at 30% or more, over the last six scored weeks"
    return card(
        sid,
        title,
        _chalk_table(inp, rows, prev=prev, ds=ds, live=live, controls=controls, since=since),
        sub=sub,
        foot="<br>".join(x for x in (maybe, foot) if x),
        cls="dec",
        how=how,
    )


# How often a CashOwn this high really ended up at 30% or more, at lock, over the last six scored weeks (expert
# review, December 2026); a main slate's record, so a small slate shows none
CHALK_RECORD = {"chalk": (24, 24), "likely": (15, 24), "maybe": (7, 28)}
CHALK_GROUP = {"chalk": "Chalk, 45% and up", "likely": "Likely, 30 to 44%", "maybe": "Maybe, 20 to 29%"}


def _main_cut(inp: WeekInputs) -> bool:
    return week_plays.slate_cut(inp.edge) == week_plays.CHALK


def _chalk_table(
    inp: WeekInputs,
    rows: list[dict],
    *,
    prev: dict[str, float] | None = None,
    ds: list | None = None,
    live: bool = False,
    controls: bool = True,
    since: str = "",
) -> str:
    """The chalk, most owned first, under a line for each group with its record."""
    from dfs.week_top import _cash_controls, own_class

    by_id = {wb.pid(d.row): d for d in ds or [] if d.kind == "chalk" and d.row}
    ranks = wb.game_rank(inp.edge or [])
    cols = 4 + (prev is not None) + controls
    body, group = [], ""
    for r in rows:
        own = num(r.get("CashOwn")) or 0
        if (word := lineup_state.chalk_word(own)) != group and word:
            group = word
            right, of = CHALK_RECORD[word]
            record = f" <span>{right} of {of} were right</span>" if _main_cut(inp) else ""
            body.append(f'<tr class="grp"><td colspan="{cols}">{CHALK_GROUP[word]}{record}</td></tr>')
        move = ""
        if prev is not None and r.get("Name") in prev:
            d = (own - prev[str(r["Name"])]) * 100
            move = f"{d:+.0f}" if abs(d) >= 1 else ""
        body.append(
            f'<tr data-id="{e(wb.pid(r))}"><td class="who">{player(r, game_meta(r))}'
            f'<div class="meta">{e(wb.why_facts(r, ranks))}</div></td>'
            f'<td class="n hm">{_money(r.get("Salary"))}</td><td class="n">{_f(r.get("CalPts"))}</td>'
            f'<td class="n{own_class(own)}"><b>{pct(own)}</b></td>'
            + (f'<td class="n">{e(move)}</td>' if prev is not None else "")
            + (
                f'<td class="acts"><span class="opts">{_cash_controls(by_id.get(wb.pid(r)), live)}</span></td>'
                if controls
                else ""
            )
            + "</tr>"
        )
    own_chip = chip_html(*TRUST["plays_own"])
    head = (
        '<tr><th>Player</th><th class="n hm">Salary</th><th class="n">CalPts</th>'
        f'<th class="n">CashOwn {own_chip}</th>'
        + (f'<th class="n">{e(since)}</th>' if prev is not None else "")
        + ("<th></th>" if controls else "")
        + "</tr>"
    )
    return f'<div class="sec-b flush"><table class="t">{head}{"".join(body)}</table></div>'


def maybe_line(inp: WeekInputs, names: list[str]) -> str:
    """The 20-29% names he is not on, in one line: "Maybe, 20 to 29% (7 of 28 were right): Hockenson 23% · ...";
    "" with none."""
    mine = set(names)
    found = [
        r
        for r in inp.edge or []
        if lineup_state.chalk_word(num(r.get("CashOwn"))) == "maybe"
        and r.get("Name") not in mine
        and wb.avail(r) not in ("OUT", "IR")
    ]
    if not found:
        return ""
    found.sort(key=lambda r: -(num(r.get("CashOwn")) or 0))
    right, of = CHALK_RECORD["maybe"]
    record = f" ({right} of {of} were right)" if _main_cut(inp) else ""
    last = [wb.short_name(str(r.get("Name", ""))) for r in inp.edge or []]
    shown = " · ".join(f"{e(_label(r, last))} {pct(num(r.get('CashOwn')))}" for r in found[:MAYBE_MAX])
    more = f" and {len(found) - MAYBE_MAX} more" if len(found) > MAYBE_MAX else ""
    return f"{CHALK_GROUP['maybe']}{record}: {shown}{more}"


def _label(row: dict, last: list[str]) -> str:
    """His last name, or the whole name when another player on the slate shares it (`last`: every last name)."""
    name = str(row.get("Name", ""))
    short = wb.short_name(name)
    return short if last.count(short) == 1 else name


MAYBE_MAX = 8  # names in the Maybe line


def early_chalk_html(
    inp: WeekInputs,
    *,
    ds: list | None = None,
    live: bool = False,
    lineup: tuple[list[str], str] | None = None,
) -> str:
    """The chalk before the slate's build day: one folded line that says it is a guess. Every 20%+ name's number
    moves until then, and most of the slate's real chalk is not on it yet."""
    names, where = lineup if lineup is not None else your_cash_lineup(inp)
    rows = chalk_not_on(inp, names)
    day = week_today.slate_days(inp.edge).name("lock")
    early = f"Early: most of {day}'s chalk isn't here yet"
    title = "Early chalk guess"
    if rows is None:
        line, body = f"ownership is not out yet ({week_today.own_publishes()})", ""
    elif not rows:
        line, body = early, '<p class="empty">Nobody else is at the chalk line yet.</p>'
    else:
        last = [wb.short_name(str(r.get("Name", ""))) for r in inp.edge or []]
        line = " · ".join(f"{_label(r, last)} {pct(num(r.get('CashOwn')))}" for r in rows[:4])
        line += f". {early}"
        body = _chalk_table(inp, rows, ds=ds, live=live)
    foot = " · ".join(x for x in (f"not in {e(where)}" if where else "", maybe_line(inp, names)) if x)
    if foot and body:
        body += f'<div class="sec-f">{foot}</div>'
    out = fold(CHALK_ID, title, line, body, how=CHALK_HOW if body else "")
    return out.replace('class="card sec"', 'class="card sec dec"', 1)  # `.dec`: the Play / Fade handlers


# -- the slate digest ---------------------------------------------------------------------------------------


def _game_rows(games: list[week_plays.Game]) -> str:
    out = []
    for g in games:
        imp = " · ".join(f"{t} {v:.1f}" for t, v in sorted(g.implied.items(), key=lambda kv: -kv[1]))
        tmove = _signed(g.tot_move)
        spread = f"{g.favorite} {g.spread:+.1f}" if g.spread is not None else "-"
        smove = _signed(g.spread_move)
        wx = f' <span class="tag">{e(g.weather)}</span>' if g.weather else ""
        out.append(
            f'<tr><td class="who"><a class="tm" href="#" data-game="{e(g.key)}" data-team="{e(g.away)}">'
            f"{e(g.away)} @ {e(g.home)}</a>{wx}<div class=meta>{e(g.kickoff)}</div></td>"
            f"<td class=n><b>{'-' if g.total is None else f'{g.total:g}'}</b>"
            + (f'<div class="meta">{e(tmove)} since open</div>' if tmove else "")
            + f"</td><td class=n>{e(spread)}"
            + (f'<div class="meta">{e(smove)}</div>' if smove else "")
            + f'</td><td class="hm">{e(imp)}</td></tr>'
        )
    return "".join(out)


def news_items(inp: WeekInputs, games: list[week_plays.Game]) -> list[str]:
    """The key injuries (per game, `week_plays.key_injuries`), who gains (the plays calls' teammate bump),
    and the lines that moved, one line each."""
    from dfs import week_views

    items = []
    gains: dict[str, list[str]] = {}
    for b in week_views.bumps(inp)[:12]:
        gains.setdefault(b.source, []).append(f"{pn(b.name, b.team)} +{b.bump:.1f}")
    for g in games:
        for name, pos, team, status in g.injuries:
            cls = "out" if status in ("OUT", "IR") else "q"
            gain = gains.get(name)
            items.append(
                f'<li><span class="tag {cls}">{e(status)}</span> {pn(name, team)} <span class="meta">{e(pos)} '
                f"{e(team)}</span>"
                + (f'<span class="r meta">gains: {", ".join(gain[:2])}</span>' if gain else "")
                + "</li>"
            )
    for g in games:
        moves = []
        if g.moved and g.tot_move is not None:
            moves.append(f"total {g.tot_move:+.1f} to {g.total:g}")
        if g.spread_move is not None and abs(g.spread_move) >= MOVE_SPREAD and g.spread is not None:
            moves.append(f"spread {g.spread_move:+.1f} to {g.favorite} {g.spread:+.1f}")
        if moves:
            items.append(
                f'<li><span class="tag">line</span> {e(g.away)} @ {e(g.home)}'
                f'<span class="r">{e("; ".join(moves))}</span></li>'
            )
    return items


def best_plays(board: wb.Board) -> dict[str, list[wb.BoardRow]]:
    """The board's top rows per position (its own order: most roles, then projection), fades left out."""
    return {
        pos: sorted(
            [r for r in board.by_pos.get(pos, []) if not r.fade][:BEST_PER_POS], key=lambda r: -r.calpts
        )
        for pos in POSITIONS
        if board.by_pos.get(pos)
    }


def digest_html(inp: WeekInputs, board: wb.Board, *, open_: bool = True) -> str:
    games = week_plays.slate(inp.edge)
    if not games:
        return card(DIGEST_ID, "The slate", '<p class="empty">No slate synced yet.</p>')
    news = news_items(inp, games)
    best = best_plays(board)
    proj_chip = chip_html(*TRUST["plays_value"])
    best_html = "".join(
        f'<div><div class="grp">{e(pos)}</div>'
        + "".join(
            f'<div class="prow" data-id="{e(r.id)}"><span class="nm">{pn(r.name, r.row.get("Team", ""), r.id)}'
            f'<span class="meta"> {game_meta(r.row)} · '
            f"{_money(r.row.get('Salary'))}</span></span><span class=r>{r.calpts:.1f}</span></div>"
            for r in rows
        )
        + "</div>"
        for pos, rows in best.items()
    )
    pending = (
        '<p class="meta" style="padding:0 16px">Ownership is not published yet '
        f"({week_today.own_publishes()}): "
        "the plays are ranked without it.</p>"
        if board.cash_pending
        else ""
    )
    body = (
        '<div class="digest"><div><h3>Games, by total</h3>'
        '<table class="t"><tr><th>Game</th><th class="n">Total</th><th class="n">Spread</th>'
        f'<th class="hm">Implied</th></tr>{_game_rows(games)}</table></div>'
        "<div><h3>Injuries and line moves</h3>"
        + (f'<ul class="dl">{"".join(news)}</ul>' if news else '<p class="meta">Nothing flagged.</p>')
        + f'</div></div><div class="sec-h" style="padding-top:4px"><h2>Best plays</h2>'
        f'<p class="sub">three per position, with CalPts; the rest is in the drawer</p>'
        f'<span class="end">{proj_chip}</span></div>{pending}<div class="best">{best_html}</div>'
    )
    top = games[0]
    line = f"{len(games)} games; the top total {top.away} @ {top.home} {top.total:g}" if top.total else ""
    if open_:
        return card(
            DIGEST_ID,
            "The slate",
            body,
            sub=e(line),
            foot="Information: the lines and injuries from the last sync; the board's plays (More › Board).",
            how=DIGEST_HOW,
        )
    return fold(DIGEST_ID, "The slate", line, body, how=DIGEST_HOW)


# -- fades ----------------------------------------------------------------------------------------------------


def fades_html(inp: WeekInputs, board: wb.Board) -> str:
    """FADE↓ (the signal, with its record), folded to one line; "" with none. The plays model's own calls are
    on the Model view."""
    found = [r for pos in POSITIONS for r in board.by_pos.get(pos, []) if r.fade]
    if not found:
        return ""
    rows = "".join(
        f'<tr data-id="{e(r.id)}"><td class="who">{player(r.row, game_meta(r.row))}'
        f'<div class="meta">{e(r.why)}</div></td>'
        f'<td class="n hm">{_money(r.row.get("Salary"))}</td><td class=n>{r.calpts:.1f}</td></tr>'
        for r in found
    )
    head = '<tr><th>Player</th><th class="n hm">Salary</th><th class="n">CalPts</th></tr>'
    rec = week_plays.record_line(wb.FADE, inp.signal_table, inp.scored_weeks)
    line = ", ".join(wb.short_name(r.name) for r in found[:4]) + (
        f" and {len(found) - 4} more" if len(found) > 4 else ""
    )
    body = f'<div class="sec-b flush"><table class="t">{head}{rows}</table></div><div class="sec-f">{e(rec)}</div>'
    return fold(FADES_ID, "Fades", line, body, how=FADES_HOW)


# -- someone else, for an open spot ---------------------------------------------------------------------------


def fits(slot: str, position: str) -> bool:
    return position in SKILL if slot == "FLEX" else position == slot.rstrip("0123456789")


def spot_options(inp: WeekInputs, spot: dict, default: dict) -> list[dict]:
    """Every slate player who could take `spot` in the Default: fits the slot, costs at most the Default's
    player's salary plus what the Default leaves, not in the Default, not OUT; each with his difference
    against the Default's player (points, salary freed, cash ownership). Most projected first."""
    base = spot.get("default") or {}
    base_row = next((r for r in inp.edge or [] if r.get("Name") == base.get("name")), None)
    base_pts = num(base_row.get("CalPts")) if base_row else num(base.get("projection"))
    base_sal = num(base.get("salary")) or (num(base_row.get("Salary")) if base_row else None) or 0
    base_own = num(base.get("cash_own"))
    cap = base_sal + (num(default.get("left")) or 0)
    taken = set(default.get("names") or [])
    out = []
    for r in inp.edge or []:
        sal = num(r.get("Salary"))
        if (
            sal is None
            or not r.get("Name")
            or r.get("Name") in taken
            or not fits(str(spot.get("slot", "")), str(r.get("Position", "")))
            or sal > cap
            or wb.avail(r) in ("OUT", "IR", "D")
        ):
            continue
        pts = num(r.get("CalPts"))
        own = num(r.get("CashOwn"))
        out.append(
            {
                "id": wb.pid(r),
                "name": str(r["Name"]),
                "team": str(r.get("Team", "")),
                "opp": str(r.get("Opp", "")),
                "pos": str(r.get("Position", "")),
                "status": wb.avail(r),
                "d_points": None if pts is None or base_pts is None else round(pts - base_pts, 1),
                "d_salary": int(base_sal - sal),
                "cash_own": own,
                "d_own": None if own is None or base_own is None else round(own - base_own, 3),
            }
        )
    out.sort(key=lambda o: -(o["d_points"] if o["d_points"] is not None else -99))
    return out


def fits_spot(inp: WeekInputs, spot: dict, default: dict, player_id: str) -> dict | None:
    """The option for `player_id` when he may take the spot, else None (the server's check on a pick)."""
    return next((o for o in spot_options(inp, spot, default) if o["id"] == player_id), None)
