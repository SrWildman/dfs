"""The HTML of Week page v2's top half (the mockup's layout, in its order): the progress strip, the brief with
the next step, the pool panel, the decisions, the board beside the value / leverage maps and the slate's game
cards, then the Explorer. The answers are `week_board`'s; the charts `week_charts`'; the Explorer's data and
script `week_explorer`'s.

`live` is the served page (`dfs week serve`): its controls are buttons that write the sheet (`week_writes`,
through the server). The static page (`dfs week page`) shows the same answers read-only, with the phrase to say
in place of a button and no command text.
"""

from __future__ import annotations

import html
import json
import re

from dfs import proof, week_charts, week_explorer, week_gpp, week_likes, week_plays, week_shade, week_today
from dfs import week_board as wb
from dfs.week_inputs import WeekInputs, parse_time
from dfs.week_page import caption, chip_html, how_html
from dfs.week_plays import POSITIONS, num
from dfs.week_style import card, fold, status_tag

TIP = {
    "CalPts": week_explorer.TIPS["CalPts"],
    "Per $1K": week_explorer.TIPS["Per $1K"],
    "CashOwn": week_explorer.TIPS["CashOwn"],
    "GppOwn": week_explorer.TIPS["GppOwn"],
    "Hit 3x": week_explorer.TIPS["Hit3x%"],
    "Boom": week_explorer.TIPS["Boom%"],
    "leverage": "Leverage: upside the field is not on (ceiling or Boom% rank against ownership rank).",
}
ROLE_CLASS = {
    wb.VALUE: "value",
    wb.CASH: "cash",
    wb.CHALK_CORE: "chalk",
    wb.UPSIDE: "upside",
    wb.FADE_ROLE: "fade",
}
CHIP_WORD = {wb.CHALK_CORE: "Chalk"}  # "Cash core" is only the cash board's own
CASH_REAL_TIP = (
    "Cash core: in 70%+ of the lineups within 1.5 points of the Default cash lineup (your last build)."
)
CASH_GUESS_TIP = "A guess before the first build: " + week_plays.CASH_CORE_RULE.removeprefix("Cash core: ")
ROLE_TIP = {
    wb.VALUE: "Value: top CalPts per $1K at his position.",
    wb.CASH: week_plays.CASH_CORE_RULE,
    wb.CHALK_CORE: "Chalk: predicted in 30% or more of double-up lineups (CashOwn); play him or "
    "fade him on purpose.",
    wb.UPSIDE: "Upside: best Boom% (once GPP ownership is out, the top half of Boom% by leverage).",
    wb.FADE_ROLE: "Fade: the FADE↓ signal (a tight end scoring above his usage), proven in Model Check.",
}


def e(text: object) -> str:
    return html.escape(str(text), quote=True)


def tip(word: str, label: str | None = None) -> str:
    """A word with its plain-words tooltip (dotted underline)."""
    return f'<abbr title="{e(TIP[word])}">{e(label or word)}</abbr>'


def pl(row: dict) -> str:
    """A player's name that opens the drawer."""
    return f'<a class="pl" href="#" data-id="{e(row.get("Id", ""))}">{e(row.get("Name", ""))}</a>'


def say(phrase: str) -> str:
    return f'<code class="say">&quot;{e(phrase)}&quot;</code>'


def pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.0f}%"


# -- the pool control ----------------------------------------------------------------------------------------


def pool_seg(row_id: str, name: str, value: str, live: bool) -> str:
    """Cash / GPP / Both / none, like the sheet's dropdown. Live: it writes the same Pool cell. Static: it shows
    the value and is read-only."""
    value = value or ""
    dis = (
        "" if live else ' disabled title="Read only here: the served page (dfs week serve) writes the sheet"'
    )
    buttons = "".join(
        f'<button type="button" data-v="{v}"{" class=on" if value == v else ""}{dis}>{lab}</button>'
        for v, lab in (("Cash", "Cash"), ("GPP", "GPP"), ("Both", "Both"), ("", "none"))
    )
    return f'<span class="seg" data-id="{e(row_id)}" data-name="{e(name)}" data-was="{e(value)}">{buttons}</span>'


# -- the strip ------------------------------------------------------------------------------------------------

STRIP_CSS = """
.strip{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin:0 0 14px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px;min-width:0}
.tile small{display:block;font-size:11px;letter-spacing:.04em;text-transform:uppercase;color:var(--dim)}
.tile b{display:block;font-size:20px;line-height:1.25;overflow-wrap:anywhere}
.tile span{display:block;font-size:12.5px;color:var(--dim)}
.tile.warn b{color:var(--warn)}.tile.ok b{color:var(--ok)}
@media(max-width:760px){.strip{grid-template-columns:repeat(3,minmax(0,1fr));gap:4px}.tile{padding:5px 7px}
.tile small{font-size:9.5px}.tile b{font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tile span{display:none}}
"""


def strip_html(tiles) -> str:  # noqa: ANN001 - lock_state.Tile
    """The strip (blueprint 7: five items at most): time to lock, entered vs planned, open decisions, news
    pending, lineup health. Grey; amber only when wrong."""
    cells = "".join(
        f'<div class="tile {e(t.tone)}" data-key="{e(t.key)}"><small>{e(t.label)}</small><b>{e(t.value)}</b>'
        f"<span>{e(t.note)}</span></div>"
        for t in tiles
    )
    return f'<section class="strip" id="strip" aria-label="The week at a glance">{cells}</section>'


# -- the brief -----------------------------------------------------------------------------------------------


def sentence_html(s: wb.Sentence) -> str:
    rows = {str(r.get("Name", "")): r for r in s.names}

    def link(m: re.Match) -> str:
        name = m.group(1)
        return pl(rows[name]) if name in rows else e(name)

    parts = re.split(r"(\{[^{}]+\})", s.text)
    return "".join(link(re.match(r"\{(.+)\}", p)) if re.fullmatch(r"\{[^{}]+\}", p) else e(p) for p in parts)


def brief_html(sentences: list[wb.Sentence], day_word: str) -> str:
    items = "".join(f"<li>{sentence_html(s)}</li>" for s in sentences)
    return (
        f'<section class="card brief" id="brief"><div class="card-head"><h2>The brief</h2>'
        f'<span class="asof">{e(day_word)}</span></div><ul>{items}</ul></section>'
    )


# -- the pool panel ------------------------------------------------------------------------------------------


def _players(n: int) -> str:
    return f"{n} player{'' if n == 1 else 's'}"


def _nw(html: str) -> str:
    """Kept on one line, so a player's pool square never ends a line without his name."""
    return f'<span class="nw">{html}</span>'


def pool_panel_html(panel: wb.PoolPanel, live: bool, source: str, *, early: bool = False) -> str:
    """Your pool. Before the slate's build day (`early`) it leads Build, open and short: the counts, who is
    Questionable or OUT, the widest gaps from TFFB, the stacks and the starting pool. On the build day it is
    one line. The rest (salaries, what is worth a look) folds under it either way."""
    head = "".join(f"<th>{p}</th>" for p in POSITIONS)
    body = "".join(
        f"<tr><td>{kind}</td>" + "".join(f"<td>{panel.counts[kind][p]}</td>" for p in POSITIONS) + "</tr>"
        for kind in ("Cash", "GPP")
    )
    parts = (
        [f'<table class="counts"><tr><th></th>{head}</tr>{body}</table>']
        if panel.total
        else ["<p>Nothing picked yet: add from the players below, or the suggested starting pool.</p>"]
    )
    if panel.out:
        names = ", ".join(f"<b>{_nw(pl(r))}</b>" for r in panel.out)
        parts.append(f'<p class="bad"><b>OUT ({len(panel.out)}):</b> {names}</p>')
    if panel.questionable:
        names = ", ".join(
            _nw(pl(r)) + (" (Doubtful)" if wb.avail(r) == "D" else "") for r in panel.questionable
        )
        parts.append(f"<p><b>Questionable ({len(panel.questionable)}):</b> {names}</p>")
    if panel.wide:
        names = ", ".join(_nw(f"{pl(r)} {gap:+.1f}") for r, gap in panel.wide)
        parts.append(f'<p title="CalPts minus TFFB\'s points"><b>Widest gap from TFFB:</b> {names}</p>')
    if panel.gaps:
        parts.append(f"<p><b>Gaps:</b> {e('; '.join(panel.gaps))}</p>")
    if panel.stacks:
        items = "".join(
            f"<li>{pl(st.qb)} ({e(st.qb.get('Team', ''))}): "
            + (", ".join(pl(c) for c in st.catchers) or "no pass catcher")
            + "; bring-back "
            + (", ".join(pl(c) for c in st.bring_back) or "none")
            + "</li>"
            for st in panel.stacks
        )
        n = len(panel.stacks)
        parts.append(
            f'<details class="sub"><summary>Your {n} stack{"" if n == 1 else "s"}</summary>'
            f'<ul class="stk">{items}</ul></details>'
        )
    more = []
    if panel.salaries:
        more.append(
            "<p><b>Salaries:</b> "
            + " · ".join(
                f"{p} ${sal.low:,.0f}-${sal.high:,.0f} (avg ${sal.avg:,.0f}; cheapest {e(sal.cheapest)})"
                for p, sal in panel.salaries.items()
            )
            + "</p>"
        )
    if panel.check:
        more.append(
            "<p><b>Worth a look:</b> "
            + "; ".join(f"{pl(r)} ({e(', '.join(why))})" for r, why in panel.check)
            + "</p>"
        )
    if more:
        parts.append(
            f'<details class="sub"><summary>Salaries and worth a look</summary>{"".join(more)}</details>'
        )
    if live and panel.start:
        names = ", ".join(f"{r.get('Name', '')} ({v})" for r, v in panel.start)
        changes = [{"id": str(r.get("Id", "")), "value": v, "was": ""} for r, v in panel.start]
        parts.append(
            f'<p><button type="button" id="start-pool" data-names="{e(names)}" '
            f"data-changes='{e(json.dumps(changes))}' title=\"It asks first. Nobody already in your pool is "
            f'changed.">Add the suggested starting pool ({len(panel.start)})</button></p>'
        )
    elif not live:
        parts.append(f'<p class="note">To add someone, say {say("add X, Y to my pool")}.</p>')
    inner = f'<div class="sec-b">{"".join(parts)}</div>'
    out = f"{len(panel.out)} OUT" if panel.out else "nobody OUT"
    if early:
        sub = f"{_players(panel.total)}, {out}" if panel.total else "empty"
        return card(
            "pool", "Your pool", inner, sub=sub, cls="pool", end=f'<span class="meta">{e(source)}</span>'
        )
    line = (
        f"{_players(panel.total)}: "
        + " · ".join(f"{p} {panel.counts['Cash'][p]}/{panel.counts['GPP'][p]}" for p in POSITIONS)
        + " (cash/GPP)"
        + (f"; {len(panel.questionable)} questionable" if panel.questionable else "")
        + (f"; {out}" if panel.out else "")
        if panel.total
        else "empty: add from the slate, or the suggested starting pool"
    )
    return fold(
        "pool", "Your pool", line, inner, open_=not panel.total, end=f'<span class="meta">{e(source)}</span>'
    ).replace('class="card sec"', 'class="card sec pool"', 1)


# -- the data likes, not in your pool ------------------------------------------------------------------------

LIKES_ID = "likes"
LIKES_HOW = (
    "Players the numbers like (top value, cash core or upside on the board, or one of the three best by vs "
    "Price at QB, RB, TE and DST) who are healthy and not in your pool: at most three a position, at 8 CalPts "
    "or more, and every defense. The sheet Board's Model likes is this same list."
)
LIKES_FOR = "A check for someone you forgot; no better than your own picks so far."


def likes_html(likes: list[week_likes.Like], *, open_: bool = True) -> str:
    """The one "data likes" list (`week_likes`), each row one click from the pool (the square beside the
    name). Open before the slate's build day; on it, folded to its count."""
    if not likes:
        body = '<p class="empty">Everyone the data likes is already in your pool.</p>'
        count = "none left"
        sub = ""
    else:
        defenses = sum(1 for like in likes if like.pos == "DST")
        players = len(likes) - defenses
        count = f"{len(likes)} not in your pool"
        sub = " and ".join(
            x
            for x in (
                f"{players} name{'' if players == 1 else 's'} at {week_likes.MIN_CALPTS:g} points or more"
                if players
                else "",
                f"{defenses} defense{'' if defenses == 1 else 's'}" if defenses else "",
            )
            if x
        )
        sub += "; click a square to add"
        rows = "".join(_like_row(like) for like in likes)
        head = (
            '<tr><th>Player</th><th class="n hm">Salary</th><th class="n">CalPts</th>'
            '<th class="n">vs Price</th><th class="n">CashOwn</th></tr>'
        )
        body = f'<div class="sec-b flush"><table class="t likes">{head}{rows}</table></div>'
    foot = LIKES_FOR if likes else ""
    if open_:
        title = "The data likes, not in your pool"
        return card(LIKES_ID, title, body, sub=sub, foot=foot, how=LIKES_HOW)
    if sub:
        body = f'<div class="sec-b"><p class="note">{e(sub)}.</p></div>{body}'
    body += f'<div class="sec-f">{foot}</div>' if foot else ""
    return fold(LIKES_ID, "The data likes", count, body, how=LIKES_HOW)


def _like_row(like: week_likes.Like) -> str:
    from dfs.week_saturday import player

    own = like.own
    return (
        f'<tr data-id="{e(like.id)}"><td class="who">{player(like.row, str(like.row.get("Team", "")))}'
        f'<div class="meta">{e(like.why)}</div></td>'
        f'<td class="n hm">{_money(like.row.get("Salary"))}</td><td class="n"><b>{like.calpts:.1f}</b></td>'
        + price_td(like.vs_price)
        + f'<td class="n{own_class(own)}">{pct(own)}</td></tr>'
    )


def own_class(own: float | None) -> str:
    """The class of an ownership cell: orange from 20% up, never red."""
    return " own20" if own is not None and own >= week_shade.OWN_HIGH else ""


def price_td(value: float | None) -> str:
    """A vs Price cell: green above 0, red below."""
    if value is None:
        return '<td class="n">-</td>'
    cls = " up" if value > 0 else " down" if value < 0 else ""
    return f'<td class="n{cls}">{value:+.1f}</td>'


# -- the decisions -------------------------------------------------------------------------------------------


def decision_text(d: wb.Decision, now) -> str:
    r = d.row or {}
    if d.kind == "chalk":
        return (
            f"{pl(r)} will be in about <b>{pct(num(r.get('CashOwn')))}</b> of double-up lineups "
            f"({e(r.get('Position', ''))}, ${week_plays.salary(r):,.0f}, {num(r.get('CalPts')) or 0:.1f} CalPts). "
            "Play him or fade him on purpose."
        )
    if d.kind == "q":
        return f"{pl(r)} is <b>Questionable</b> ({num(r.get('CalPts')) or 0:.1f} CalPts, {e(wb.news_due(r, now))})."
    a, b = d.stacks
    return (
        f"Steer the GPP builds toward a stack, if you want to: <b>{e(a.get('qb', ''))}</b> + "
        f"{e(a.get('mates', ''))} ({e(a.get('game', ''))}) or <b>{e(b.get('qb', ''))}</b> + "
        f"{e(b.get('mates', ''))} ({e(b.get('game', ''))})."
    )


def stack_html(d: wb.Decision, live: bool, now, rules_read: bool) -> str:
    """The top stacks inside the GPP fold, one row a game, as information with its optional buttons (usability
    audit, fix 10: stacks are not proven, so it is not one of the week's decisions). A button names its stack
    ("Goff + St. Brown"); two saved stacks of one game are one row, and its button takes both. `.dec` keeps
    the page's handlers."""
    games = _stack_games(d.stacks)
    rows = "".join(
        f'<div><b>{e(week_gpp.stack_label(names))}</b> <span class="meta">{e(game)}</span></div>'
        for game, names, _ in games
    )
    if d.answer:
        picked = next((week_gpp.stack_label(n) for _, n, key in games if key == d.answer), "Both games")
        undo = f' <button type="button" class="undo" data-key="{e(d.key)}">Undo</button>' if live else ""
        controls = (
            f'<span class="answer" data-key="{e(d.key)}">{e(picked)}: steered on Max exposure (GPP builds)'
            f"</span>{undo if d.undo else ''}"
        )
    else:
        options = [(key, week_gpp.stack_label(names)) for _, names, key in games]
        if len(games) > 1:
            options.append(("both", "Both games"))
        controls = "".join(
            f'<button type="button" class="opt" data-key="{e(d.key)}" data-opt="{e(key)}">{e(label)}</button>'
            if live
            else f'<button type="button" disabled>{e(label)}</button>'
            for key, label in options
        )
        if not live:
            controls += (
                ' <span class="note">say ' + " or ".join(say(x) for x in d.say.split(" / ")) + "</span>"
            )
    foot = (
        '<p class="note">A button writes <code>more Name</code> on Max exposure (GPP builds only) and adds the QB '
        "and mates to your pool as GPP; Undo takes back both.</p>"
        if live
        else ""
    )
    if live and not rules_read:
        foot += '<p class="warn">The rules box could not be read, so a choice already made is not shown.</p>'
    return (
        f'<div class="dec" id="stack-pick"><ul><li class="{"answered" if d.answer else ""}" '
        f'data-key="{e(d.key)}"><div><p>Steer the GPP builds toward a stack, if you want to:</p>{rows}</div>'
        f'<div class="opts">{controls}</div></li></ul>{foot}</div>'
    )


def _stack_games(stacks: list[dict]) -> list[tuple[str, list[str], str]]:
    """The decision's stacks as one row a game: (game, the names, the button's option: a, b or both)."""
    named = [(str(s.get("game") or ""), wb.stack_names(s)) for s in stacks]
    if len(named) == 2 and named[0][0] == named[1][0] and named[0][1][:1] == named[1][1][:1]:
        return [(named[0][0], list(dict.fromkeys([*named[0][1], *named[1][1]])), "both")]
    return [(game, names, key) for (game, names), key in zip(named, ("a", "b"), strict=False)]


def _decision_item(d: wb.Decision, live: bool, now, pool_by_id: dict[str, str] | None) -> str:
    """One choice: its words, its buttons (or the answer and Undo), and a Questionable star's pivots."""
    text = decision_text(d, now)
    if d.answer:
        undo = (
            f' <button type="button" class="undo" data-key="{e(d.key)}">Undo</button>'
            if live and d.undo
            else ""
        )
        controls = f'<span class="answer" data-key="{e(d.key)}">{e(d.answer_text)}</span>{undo}'
    elif live:
        controls = "".join(
            f'<button type="button" class="opt" data-key="{e(d.key)}" data-opt="{e(o.key)}">{e(o.label)}</button>'
            for o in d.options
        )
    else:
        controls = (
            "".join(f'<button type="button" disabled>{e(o.label)}</button>' for o in d.options)
            + ' <span class="note">say '
            + " or ".join(say(x) for x in d.say.split(" / "))
            + "</span>"
        )
    pivots = ""
    if d.kind == "q" and d.pivots and not d.answer:
        rows = "".join(
            f"<li>{pl(p)} ${week_plays.salary(p):,.0f}, {num(p.get('CalPts')) or 0:.1f} CalPts"
            + (
                f' <button type="button" class="pivot" data-key="{e(d.key)}" data-pivot="{e(p.get("Id", ""))}" '
                f'data-was="{e((pool_by_id or {}).get(str(p.get("Id", "")), ""))}">'
                "Add as Both</button>"
                if live
                else ""
            )
            + "</li>"
            for p in d.pivots
        )
        pivots = f'<ul class="pivots" data-key="{e(d.key)}"{" hidden" if live else ""}>{rows}</ul>'
    pooled = [r for r in ([d.row] if d.kind in ("chalk", "q") and d.row else [])]
    badge = "".join(
        f' <span class="poolval{" in" if (pool_by_id or {}).get(wb.pid(r)) else ""}" data-id="{e(wb.pid(r))}">'
        f"{e((pool_by_id or {}).get(wb.pid(r)) or 'not in pool')}</span>"
        for r in pooled
    )
    return (
        f'<li class="{"answered" if d.answer else ""}" data-key="{e(d.key)}"><div>{text}{badge}</div>'
        f'<div class="opts">{controls}</div>{pivots}</li>'
    )


PLAY_WORDS = (
    "Play keeps him in every cash build and adds him to your pool as Cash; Fade keeps him out of the cash "
    "builds. Then press Rebuild cash."
)


def decisions_html(
    ds: list[wb.Decision], live: bool, now, rules_read: bool, pool_by_id: dict[str, str] | None = None
) -> str:
    if not ds:
        return (
            '<section class="card dec" id="decisions"><div class="card-head"><h2>Decisions this week</h2></div>'
            '<p class="dim">Nothing to decide yet: no 30%+ double-up chalk and no Questionable star.</p></section>'
        )
    items = [_decision_item(d, live, now, pool_by_id) for d in ds]
    words = [PLAY_WORDS] if any(d.kind == "chalk" for d in ds) else []
    words += ["A pivot is added to your pool as Both."] if any(d.kind == "q" for d in ds) else []
    foot = (
        f'<p class="note">{" ".join(words)} Undo takes it back.</p>'
        if live
        else '<p class="note">Answers are read from the sheet on the served page.</p>'
    )
    if live and not rules_read:
        foot += '<p class="warn">The rules box could not be read, so answers are not shown.</p>'
    return (
        '<section class="card dec" id="decisions"><div class="card-head"><h2>Decisions this week</h2></div>'
        f"<ul>{''.join(items)}</ul>{foot}</section>"
    )


# -- the Default cash lineup (blueprint Phase A) -----------------------------------------------------------

CASH_CSS = """
.near{white-space:nowrap}
.nearbar{display:inline-block;width:44px;height:5px;border-radius:3px;background:var(--sunk);margin-left:8px;
vertical-align:2px;overflow:hidden}.nearbar i{display:block;height:100%;background:var(--ink-3)}
table.t tr.faded .who b{text-decoration:line-through;color:var(--ink-2)}
table.spt td.gap{color:var(--ink-2)}
table.spt td{white-space:nowrap}table.spt td.who{white-space:normal;width:100%}
table.spt td.who .meta{margin-left:6px}
table.spt tr.base td{font-weight:600}table.spt tr.base td .meta{font-weight:400}
table.spt tr.grp td{white-space:normal;color:var(--ink)}
table.spt tr.grp .state{font-weight:400;color:var(--ink-2);margin-left:6px}
table.spt tr.grp .undo{margin-left:8px;font-size:12px;padding:1px 8px}
table.spt tr.picked td{background:var(--accent-soft)}
table.spt tr.one td{white-space:normal}
table.spt tr.one .line{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px}
table.spt .other{margin:0}table.spt tr.one .other[open]{flex-basis:100%}
table.spt tr.else td{padding-top:2px}
@media (max-width:700px){
  table.spt td.who .meta{display:block;margin-left:0}table.spt .u,table.spt .inword{display:none}
  table.spt th,table.spt td{padding-left:6px;padding-right:6px}table.spt th.n{white-space:normal}}
tbody.spot+tbody.spot>tr.one>td{border-top:1px solid var(--line)}
.slotrow{display:grid;grid-template-columns:44px minmax(0,1fr) 64px 22px;gap:8px;padding:6px 10px;
  border-top:1px solid var(--line)}.slotrow .sl{font-size:11px;font-weight:600;color:var(--ink-2)}
.slotrow .tm{font-size:12px;color:var(--ink-2)}.slotrow .open{color:var(--ink-2);font-style:italic}
"""


def _money(v: object) -> str:
    x = num(v)
    return f"${x:,.0f}" if x is not None else "-"


def _clock(p: dict) -> str:
    """The kickoff's time without its day: "4:25 pm"."""
    return re.sub(r"^\w{3} ", "", str(p.get("kickoff") or ""))


def _cash_controls(d: wb.Decision | None, live: bool, opt_class: str = "opt") -> str:
    if d is None:
        return ""
    if d.answer:
        undo = (
            f' <button type="button" class="undo" data-key="{e(d.key)}">Undo</button>'
            if live and d.undo
            else ""
        )
        return f'<span class="answer" data-key="{e(d.key)}">{e(d.answer_text)}</span>{undo}'
    if live:
        return "".join(
            f'<button type="button" class="{opt_class}" data-key="{e(d.key)}" data-opt="{e(o.key)}">'
            f"{e(o.label)}</button>"
            for o in d.options
        )
    return "".join(f'<button type="button" disabled>{e(o.label)}</button>' for o in d.options)


def near_html(c: dict, core: dict) -> str:
    """ "in 11 of 44" of the near-tied lineups, with a small bar."""
    near, truncated = int(num(core.get("near")) or 0), core.get("near_truncated")
    n = int(num(c.get("in")) or 0)
    bar = (
        f'<span class="nearbar hm"><i style="width:{min(100, round(100 * n / near))}%"></i></span>'
        if near
        else ""
    )
    return f'<span class="near"><span class="inword">in </span>{n} of {near}{"+" if truncated else ""}</span>{bar}'


def core_body(
    core: dict, ds: list[wb.Decision], why: dict[str, str], live: bool, own: dict[str, float]
) -> str:
    """The Default's core: one row per player (name, game and why on a second line, salary, CalPts, CashOwn,
    "in N of M") with Play / Fade (the `core:` decisions; a faded one is listed with his Undo). The points are
    the build's; `own` is the last sync's CashOwn by name."""
    by_key = {d.key: d for d in ds}
    by_name = {str((d.row or {}).get("Name")): d for d in ds if d.kind == "core"}
    rows = []
    for c in core.get("core") or []:
        d = by_name.get(str(c.get("name")))
        if c.get("faded"):
            rows.append(
                f'<tr class="faded"><td class="who"><b>{e(c["name"])}</b><div class="meta">faded: the next build '
                'leaves him out</div></td><td class="n hm"></td><td></td><td></td><td class="hm"></td>'
                f'<td class="acts"><span class="opts">{_cash_controls(d, live)}</span></td></tr>'
            )
            continue
        d = d or by_key.get(f"core:{c.get('id', '')}")
        status = f" {status_tag(c['status'])}" if c.get("status") else ""
        game = f"{c.get('team', '')} vs {c.get('opp', '')}"
        late = f", late {_clock(c)}" if c.get("late") else ""
        name = pl({"Name": c["name"], "Id": c.get("id", ""), "Team": c.get("team", "")})
        cash_own = own.get(c["name"], num(c.get("cash_own")))
        rows.append(
            f'<tr data-id="{e(c.get("id", ""))}"><td class="who" title="{e(why.get(c["name"], ""))}"><span class="posl">{e(c.get("position", ""))}</span>'
            f'{name}{status}<span class="meta nw"> {e(game)}{e(late)}</span></td>'
            f'<td class="n hm">{_money(c.get("salary"))}</td>'
            f'<td class="n">{num(c.get("projection")) or 0:.1f}</td>'
            f'<td class="n{own_class(cash_own)}">{pct(cash_own)}</td>'
            f'<td class="n hm">{near_html(c, core)}</td>'
            f'<td class="acts"><span class="opts">{_cash_controls(d, live)}</span></td></tr>'
        )
    if not rows:
        return f'<div class="sec-b">{pair_flag_html(core)}<p class="dim">No core yet.</p></div>'
    from dfs.week_page import TRUST

    head = (
        '<tr><th>Player</th><th class="n hm">Salary</th>'
        f'<th class="n">CalPts {chip_html(*TRUST["plays_value"])}</th>'
        f'<th class="n">CashOwn {chip_html(*TRUST["plays_own"])}</th>'
        '<th class="n hm">Near lineups</th><th></th></tr>'
    )
    pair = pair_flag_html(core)
    return (f'<div class="sec-b">{pair}</div>' if pair else "") + (
        f'<div class="sec-b flush"><table class="t">{head}{"".join(rows)}</table></div>'
    )


def core_sub(core: dict) -> str:
    of = f"{core.get('near', 0)}+" if core.get("near_truncated") else str(core.get("near", 0))
    return f"in 70% or more of the {of} lineups within {num(core.get('near_points')) or 1.5:g} points of the Default"


def pair_flag_html(core: dict) -> str:
    """The cheap-pair flag (`cash_pairs`, the `cash_core` input's `cheap_pair`): the pair the Default holds,
    with the best lineup without them one click away as a difference, or the pair it avoided, with what the
    rule changed. Empty when there is neither."""
    pair = (core.get("cheap_pair") or {}).get("pair")
    if not pair:
        return ""
    text = e(pair.get("text", ""))
    cls = "pairflag" if pair.get("kept") else "pairflag avoided"
    change = pair.get("change")
    if not change:
        return f'<p class="{cls}">{text}</p>'
    rows = "".join(
        f'<li><span class="posb">{e(w.get("position", ""))}</span>{e(w.get("out", ""))} &rarr; '
        f'<b>{e(w.get("in", ""))}</b><span class="num">{num(w.get("d_points")) or 0:+.1f} pts</span>'
        f'<span class="num">{_signed_money(w.get("d_salary"))} freed</span></li>'
        for w in change.get("swaps") or []
    )
    head = (
        "The best lineup without them"
        if pair.get("kept")
        else f"The lineup with them was {num(change.get('from_projection')) or 0:.1f} pts; the Default"
    )
    return (
        f'<details class="{cls}"><summary>{text}</summary><p class="dim">{e(head)}: '
        f"{num(change.get('projection')) or 0:.1f} pts, {_money(change.get('salary'))}.</p>"
        f'<ul class="pairswaps">{rows}</ul></details>'
    )


def _signed_money(v: object) -> str:
    x = num(v)
    if x is None:
        return "-"
    return f"{'-' if x < 0 else '+'}${abs(x):,.0f}"


SPOTS_COLS = (
    7  # player (name, team, kickoff, flags), salary, CalPts, against the Default, CashOwn, near, Pick
)
TIE = 1.0  # a gap of a point or less between two players is a tie
TIE_LINE = "A 16 usually lands 10 to 22. A point or less is a tie."


def _pick_cell(c: dict, d: wb.Decision | None, live: bool) -> str:
    """Pick for a candidate (the spot's option is his Id); "Picked" on the answered one; blank on the rest."""
    if d is not None and d.answer:
        return f'<span class="answer" data-key="{e(d.key)}">Picked</span>' if d.answer == c.get("id") else ""
    if live and d is not None:
        return f'<button type="button" class="opt" data-key="{e(d.key)}" data-opt="{e(c.get("id", ""))}">Pick</button>'
    return '<button type="button" disabled>Pick</button>'


def _is_tie(c: dict) -> bool:
    return abs(round(num(c.get("d_points")) or 0.0, 1)) <= TIE


def _cand_row(
    c: dict, i: int, d: wb.Decision | None, live: bool, core: dict, own_now: dict[str, float]
) -> str:
    """One line per candidate. The Default's player (i == 0) is the baseline, in bold; each alternative is his
    CalPts, then "tie" within a point of him, else the gap."""
    own = own_now.get(str(c.get("name", "")), num(c.get("cash_own")))
    freed = ""
    if i == 0:
        gap = "Default"
    else:
        gap = "tie" if _is_tie(c) else f"{num(c.get('d_points')) or 0:+.1f}"
        fr = int(num(c.get("d_salary")) or 0)
        freed = f'<span class="u"> {"saves" if fr > 0 else "costs"} ${abs(fr):,}</span>' if fr else ""
    flags = "".join(f" {status_tag(f)}" for f in c.get("flags") or [])
    meta = f"{c.get('team', '')} vs {c.get('opp', '')}" + (f", late {_clock(c)}" if c.get("late") else "")
    picked = d is not None and bool(d.answer) and d.answer == c.get("id")
    cls = " ".join(x for x in ("base" if i == 0 else "", "picked" if picked else "") if x)
    return (
        f'<tr class="{cls}">'
        f'<td class="who" title="{e(c.get("name", ""))} · {e(meta)}">'
        + _nw(pl({"Name": c.get("name", ""), "Id": c.get("id", ""), "Team": c.get("team", "")}))
        + f'<span class="meta">{e(meta)}</span>{flags}</td>'
        f'<td class="n hm">{_money(c.get("salary"))}{freed}</td>'
        f'<td class="n">{num(c.get("projection")) or 0:.1f}</td><td class="n gap">{gap}</td>'
        f'<td class="n hm{own_class(own)}">{pct(own)}</td><td class="n">{near_html(c, core)}</td>'
        f'<td class="acts">{_pick_cell(c, d, live)}</td></tr>'
    )


def _someone_else(d: wb.Decision | None, opts: list[dict] | None, live: bool) -> str:
    if not opts or d is None or d.answer:
        return ""
    data = json.dumps(opts, separators=(",", ":")).replace("</", "<\\/")
    return (
        f'<details class="other" data-key="{e(d.key)}" data-live="{1 if live else 0}">'
        "<summary>Someone else…</summary>"
        '<input type="search" placeholder="Search your pool" aria-label="Search your pool for this spot">'
        '<div class="olist"></div>'
        f'<script type="application/json" class="odata">{data}</script></details>'
    )


def spots_body(
    core: dict,
    ds: list[wb.Decision],
    live: bool,
    options: dict[str, list[dict]] | None = None,
    own: dict[str, float] | None = None,
) -> str:
    """Each open spot as compact rows in one table (Sam, 2026-11-19): the slot and its state, then one line
    per candidate (name, team and kickoff, salary, CalPts, the gap to the Default's player, CashOwn, "in N of
    M", Pick), the Default's player first in bold, then "Someone else…". A spot with no alternative is one
    line ("TE: Kelce, nothing close at the price, in 8 of 13") with "Someone else…". A pick writes
    `cash: Name` on Always use; Rebuild cash (`#cashbar`) then rebuilds the cash lineups."""
    from dfs import cash_core as cc

    by_key = {d.key: d for d in ds}
    groups = []
    for s in core.get("open") or []:
        slot = str(s.get("slot", ""))
        d = by_key.get(f"spot:{slot}")
        base = s.get("default") or {}
        answered = d is not None and bool(d.answer)
        undo = (
            f'<button type="button" class="undo" data-key="{e(d.key)}">Undo</button>'
            if live and d is not None and d.answer and d.undo
            else ""
        )
        other = _someone_else(d, (options or {}).get(slot), live)
        alts = s.get("alternatives") or []
        if not alts:
            name = pl({"Name": base.get("name", ""), "Id": base.get("id", ""), "Team": base.get("team", "")})
            state = f'<span class="state">{e(d.answer_text)}</span>{undo}' if answered else ""
            groups.append(
                f'<tbody class="spot" data-slot="{e(slot)}"><tr class="one"><td colspan="{SPOTS_COLS}">'
                f'<div class="line"><span><b>{e(slot)}</b>: {name}, '
                f'<span title="{e(cc.NOTHING_AT_THE_PRICE)}">nothing close at the price</span>, '
                f"{near_html(base, core)}{state}</span>"
                f"{other}</div></td></tr></tbody>"
            )
            continue
        if answered:
            state = e(d.answer_text)
        elif all(_is_tie(c) for c in alts):
            state = "a tie: take whichever you like"
        else:
            state = "pick one: the closest lineups differ here"
        rows = "".join(_cand_row(c, i, d, live, core, own or {}) for i, c in enumerate([base, *alts]))
        tail = f'<tr class="else"><td colspan="{SPOTS_COLS}">{other}</td></tr>' if other else ""
        groups.append(
            f'<tbody class="spot" data-slot="{e(slot)}"><tr class="grp"><td colspan="{SPOTS_COLS}">'
            f'{e(slot)} <span class="state">{state}</span>{undo}</td></tr>{rows}{tail}</tbody>'
        )
    if not groups:
        return '<div class="sec-b"><p class="ok">The closest lineups all agree. Nothing to decide.</p></div>'
    out = (
        '<div class="sec-b flush"><table class="t spt"><thead><tr><th>Player</th><th class="n hm">Salary</th>'
        '<th class="n">CalPts</th><th class="n">vs Default</th><th class="n hm">CashOwn</th>'
        '<th class="n">Near lineups</th><th></th></tr></thead>'
        f"{''.join(groups)}</table></div>"
    )
    if not live:
        out += f'<div class="sec-f">To pick, say {say("always <name> in cash")}, then {say(wb.CASH_RERUN_SAY)}.</div>'
    return out


def cash_main_html(
    inp: WeekInputs, ds: list[wb.Decision], board: wb.Board, live: bool, *, early: bool = False
) -> str:
    """Build's open spots, then the cash core (the lineup card sits in the side column:
    `week_cash.card_html`). Before the slate's build day (`early`) both fold into one line. Empty before the
    first run that saved a Default."""
    from dfs import week_saturday

    core = inp.cash_core
    if not core or not (core.get("default") or {}).get("names"):
        return ""
    why = {r.name: r.why for r in board.rows()}
    edge_rows = {str(r.get("Name")): r for r in inp.edge or []}
    for c in core.get("core") or []:
        if c.get("name") not in why and c.get("name") in edge_rows:
            why[c["name"]] = wb.why_facts(edge_rows[c["name"]], wb.game_rank(inp.edge or []))
    cash = [d for d in ds if d.kind in ("core", "spot")]
    default = core.get("default") or {}
    options = {
        str(sp.get("slot", "")): week_saturday.spot_options(inp, sp, default) for sp in core.get("open") or []
    }
    own = {n: v for n, r in edge_rows.items() if (v := num(r.get("CashOwn"))) is not None}
    spots = spots_body(core, cash, live, options, own)
    players = core_body(core, cash, why, live, own)
    when = built_when(inp)
    if early:
        line = f"from your build, {when}" if when else "from your last build"
        if all(p.get("cash_own") is None for p in default.get("players") or []):
            line += ", before ownership"
        body = (
            f'<div class="sec-b"><p class="note">{TIE_LINE}</p></div>{spots}'
            f'<div class="sec-b"><h3>Cash core</h3><p class="note">{e(core_sub(core))}</p></div>{players}'
        )
        out = fold("open-spots", "Open spots and cash core", line, body)
        return out.replace('class="card sec"', 'class="card sec dec"', 1)
    old = f"from your build, {when}" if when and behind(inp) else ""
    return card(
        "open-spots",
        "Open spots, your call",
        spots,
        sub=e(" · ".join(x for x in (TIE_LINE, old) if x)),
        cls="dec",
    ) + card(
        "cash-board",
        "Cash core",
        players,
        sub=e(" · ".join(x for x in (core_sub(core), old) if x)),
        cls="dec cashboard",
    )


def built_when(inp: WeekInputs) -> str:
    """ "Tue 9:09 pm" on another day, "9:09 pm" today: when the cash core on file was built."""
    from dfs import week_playbook

    at = parse_time((inp.cash_core or {}).get("at"))
    return week_playbook.clock_or_day(at, inp.now) if at is not None else ""


def behind(inp: WeekInputs) -> bool:
    """Whether a sync finished after the cash core on file was built."""
    from dfs import week_playbook

    at, last = parse_time((inp.cash_core or {}).get("at")), week_playbook.last_sync(inp)
    return at is not None and last is not None and last > at


# -- the board -----------------------------------------------------------------------------------------------


def role_chips(r: wb.BoardRow, practice: str = "") -> str:
    """The row's role chips, then a Q / D tag with the week's practice trend beside it (`practice.py`)."""

    def tip_for(x: str) -> str:
        if x == wb.CASH:
            return CASH_REAL_TIP if r.cash_real else CASH_GUESS_TIP
        return ROLE_TIP[x]

    chips = "".join(
        f'<span class="chip {ROLE_CLASS[x]}" title="{e(tip_for(x))}">'
        f"{e(CHIP_WORD.get(x, x) if x != wb.CASH or r.cash_real else 'Cash guess')}</span>"
        for x in r.roles
    )
    status = wb.avail(r.row)
    if status in ("Q", "D"):
        word = week_plays.STATUS_WORD[status]
        tip = f"{word}. Practice: {practice}" if practice else word
        chips += f'<span class="chip {"q" if status == "Q" else "out"}" title="{e(tip)}">{e(status)}</span>'
        if practice:
            chips += f'<span class="prac">{e(practice)}</span>'
    return chips


def own_td(value: float | None, pending: bool) -> str:
    if pending:
        return f'<td class="n dim" title="ownership publishes {week_today.own_publishes(gpp=True)}">-</td>'
    if value is None:
        return '<td class="n">-</td>'
    return f'<td class="n{own_class(value)}">{pct(value)}</td>'


BOARD_COLUMNS = (
    ("Player", ""),
    ("Opp", ""),
    ("Spread", "n"),
    ("Total", "n"),
    ("Implied", "n"),
    ("Salary", "n"),
    ("CalPts", "n"),
    ("Per $1K", "n"),
    ("CashOwn", "n"),
    ("GppOwn", "n"),
    ("Why", ""),
    ("Pool", ""),
)
GAME_TIP = {
    "Spread": "His team's spread from the line (minus = favoured).",
    "Total": "The game's total (over / under).",
    "Implied": week_explorer.TIPS["Implied"],
}
BOARD_HOW = (
    "Plan I's plays from the last sync (week_plays): Value = CalPts per $1K, Cash core = "
    + week_plays.CASH_CORE_RULE.removeprefix("Cash core: ")
    + " Upside = Boom% (by leverage once GppOwn is out); FADE↓ = the proven signal."
)


def game_link(row: dict, team: str) -> str:
    """A team (or Opp) cell that opens the game view (Plan N item 10)."""
    game = str(row.get("GameID") or "")
    if not team:
        return ""
    return f'<a class="tm" href="#" data-game="{e(game)}" data-team="{e(team)}" title="Open the game">{e(team)}</a>'


def sel_box(row_id: str) -> str:
    """The multi-select tick (Plan N item 7): shift-click ticks the range."""
    return f'<input type="checkbox" class="sel" data-id="{e(row_id)}" aria-label="Select">'


def _signed(value: float | None) -> str:
    return "-" if value is None else f"{value:+g}"


def board_head(pos: str) -> str:
    """The header row each position group repeats (sticky while its group scrolls by)."""
    cells = []
    for label, cls in BOARD_COLUMNS:
        if label == "Player":
            text = f'<span class="posname">{e(pos)}</span>'
        elif label in TIP:
            text = tip(label)
        elif label in GAME_TIP:
            text = f'<abbr title="{e(GAME_TIP[label])}">{e(label)}</abbr>'
        else:
            text = e(label)
        cells.append(
            f'<th class="{" ".join(c for c in (cls, "nm" if label == "Player" else "") if c)}">{text}</th>'
        )
    return f'<tr class="ph">{"".join(cells)}</tr>'


def value_td(per_k: float | None, pos: str) -> str:
    """The board's Per $1K cell, greyed at WR and TE (usability audit, fix 7)."""
    grey = f' nov" title="{e(week_explorer.VALUE_GREY_TIP)}' if proof.greyed("Per $1K", pos) else ""
    return f'<td class="n{grey}">{(per_k or 0):.2f}</td>'


def board_html(
    b: wb.Board, pool_by_id: dict[str, str], live: bool, practice: dict[str, str] | None = None
) -> str:
    if b.empty:
        return (
            '<section class="card" id="board"><div class="card-head"><h2>The board</h2></div>'
            '<p class="notrun"><b>Not run yet.</b> Nothing is synced, so there is nothing on the board. Say '
            + say("sync")
            + ".</p></section>"
        )
    width = len(BOARD_COLUMNS)
    body = []
    for pos in POSITIONS:
        rows = b.by_pos.get(pos) or []
        if not rows:
            continue
        more = sum(1 for r in rows if not r.shown)
        body.append(f'<tbody class="posgrp" data-pos="{pos}">{board_head(pos)}')
        for r in rows:
            why = e(r.why) + (f'<br><span class="record">{e(r.record)}</span>' if r.record else "")
            cls = " ".join(c for c in ("fade-row" if r.fade else "", "" if r.shown else "more") if c)
            implied = wb.implied_total(r.row)
            total = num(r.row.get("OverUnder"))
            body.append(
                f'<tr class="{cls}" data-id="{e(r.id)}"{" hidden" if not r.shown else ""}><td class="nm">'
                f"{sel_box(r.id)}{pl(r.row)}"
                f'<div class="tags">{role_chips(r, (practice or {}).get(wb.pid(r.row), ""))}</div></td>'
                f"<td>{game_link(r.row, str(r.row.get('Opp') or ''))}</td>"
                f"<td class=n>{_signed(num(r.row.get('Spread')))}</td>"
                f"<td class=n>{'-' if total is None else f'{total:g}'}</td>"
                f"<td class=n>{'-' if implied is None else f'{implied:.1f}'}</td>"
                f"<td class=n>${week_plays.salary(r.row):,.0f}</td><td class=n>{r.calpts:.1f}</td>"
                + value_td(wb.per_k(r.row), pos)
                + own_td(num(r.row.get("CashOwn")), b.cash_pending)
                + own_td(num(r.row.get("GppOwn")), b.gpp_pending)
                + f'<td class="why">{why}</td><td>{pool_seg(r.id, r.name, pool_by_id.get(r.id, ""), live)}</td></tr>'
            )
        if more:
            body.append(
                f'<tr class="morerow"><td colspan="{width}"><button type="button" class="showmore" data-pos="{pos}">'
                f"Show {more} more {pos}</button></td></tr>"
            )
        body.append("</tbody>")
    pending = (
        f'<p class="flag">Ownership publishes {e(week_today.own_publishes(gpp=True))}: the ownership '
        "columns fill then.</p>"
        if b.cash_pending or b.gpp_pending
        else ""
    )
    return (
        '<section class="card" id="board"><div class="card-head"><h2>The board</h2>'
        + how_html(BOARD_HOW)
        + "</div>"
        '<p class="note">Each player once, with his roles: the top 3 per role and position (<i>Show more</i> for the '
        "next ones; a chalk player is always shown). A FADE↓ player is only a Fade, last in his position, with "
        "the signal's record. The Why line is what the columns do not say. Click a name for everything about him, "
        "an Opp for the game; tick players (shift-click for a range) to set their pool in one go.</p>"
        + pending
        + f'<div class="scroll tall"><table class="board stickyname">{"".join(body)}</table></div>'
        + caption(
            "Per $1K = CalPts ÷ salary × 1,000; Implied = half the total minus half the spread.",
            ("CalPts", "Salary", "Spread", "OverUnder", "CashOwn", "GppOwn"),
        )
        + "</section>"
    )


# -- the charts and the slate --------------------------------------------------------------------------------


def chart_card(sid: str, key: str, title: str, note_html: str, svg: str) -> str:
    """A chart in its card: the note, the legend, the chart, a Full screen button and the "how this is built"
    note (Plan N items 9 and 14). A click on the chart (not on a dot) opens the viewer too."""
    return (
        f'<section class="card chartcard" id="{sid}" data-chart="{key}"><div class="card-head"><h2>{e(title)}</h2>'
        f'<button type="button" class="expand" data-chart="{key}" title="Zoom, pan and select">⤢ Full screen</button>'
        + how_html(week_charts.HOW[key])
        + f"</div>{note_html}{week_charts.LEGEND}{svg}"
        + caption(week_charts.FORMULA[key] + " " + week_charts.HOW[key], week_charts.SOURCES[key])
        + "</section>"
    )


def charts_html(edge: list[dict] | None, ownership_out: bool) -> str:
    value = week_charts.value_map(edge, width=520, height=340)
    lev = week_charts.leverage_map(edge, width=520, height=340) if ownership_out else ""
    parts = []
    if value:
        parts.append(
            chart_card(
                "value-map",
                "value",
                "Value map",
                '<p class="note">RB, WR, TE. Dots above the dashed line beat 3 points per $1K; the best are named. '
                "Hover a dot for the numbers, click it for the player, click the chart to zoom and select.</p>",
                value,
            )
        )
    if lev:
        parts.append(
            chart_card(
                "leverage-map",
                "leverage",
                "Leverage map",
                f'<p class="note">GPP ownership against the ceiling. The shaded corner is {tip("leverage")}: '
                "low owned with a top-quarter ceiling.</p>",
                lev,
            )
        )
    elif value:
        parts.append(
            '<section class="card" id="leverage-map"><div class="card-head"><h2>Leverage map</h2></div>'
            '<p class="dim">Appears once GPP ownership publishes '
            f"({week_today.own_publishes(gpp=True)}).</p></section>"
        )
    return "".join(parts)


def stack_games(inp: WeekInputs) -> set[frozenset[str]]:
    """The games of the saved top stacks, as team pairs ("MIA v DET")."""
    out = set()
    for s in (inp.stacks or {}).get("rows") or []:
        teams = re.findall(r"[A-Z]{2,3}", str(s.get("game") or ""))
        if len(teams) >= 2:
            out.add(frozenset(teams[:2]))
    return out


def games_html(inp: WeekInputs, live: bool = False) -> str:
    games = week_plays.slate(inp.edge)
    if not games:
        return ""
    stacks = stack_games(inp)
    top_imp = max((v for g in games for v in g.implied.values()), default=30.0) or 30.0
    cards = []
    for g in games:
        title = f"{g.away} @ {g.home}" if g.away and g.home else g.key
        flags = []
        if frozenset((g.away, g.home)) in stacks:
            flags.append(
                '<span class="tag stack" title="One of the sim\'s top stacks is in this game">stack</span>'
            )
        if g.wind is not None and g.wind >= week_plays.WIND_MPH and g.roof != "dome":
            flags.append(f'<span class="tag wx">wind {g.wind:.0f} mph</span>')
        if g.moved:
            flags.append(f'<span class="tag">total {g.tot_move:+g} since open</span>')
        bars = "".join(
            f'<div class="bar"><span>{e(t)}</span><i style="width:{min(100.0, imp / top_imp * 100):.0f}%"></i>'
            f"<b>{imp:.1f}</b></div>"
            for t, imp in sorted(g.implied.items(), key=lambda x: -x[1])
        )
        total = f"{g.total:g}" if g.total is not None else "-"
        cards.append(
            f'<div class="game{" top" if g.top else ""}" data-game="{e(g.key)}" role="button" tabindex="0" '
            f'title="Open the game"><div class="gh"><b>{e(title)}</b><span>{e(total)}</span></div>'
            f'<div class="gk">{e(g.kickoff)}{(" · " + e(g.weather)) if g.weather else ""}</div>{bars}'
            f'<div class="gflags">{"".join(flags)}</div></div>'
        )
    opening = ""
    if all(g.tot_move is None for g in games):
        opening = (
            '<p class="note">No opening line saved yet, so no line movement'
            + ("" if live else ' (<code>dfs odds snapshot</code> saves one; "start week N" does it first)')
            + ".</p>"
        )
    return (
        '<section class="card" id="games"><div class="card-head"><h2>The slate</h2>'
        + how_html(
            "Every game in the last sync, highest total first: team implied total = half the total minus half "
            "the team's spread; stack = a game of the Stacks input's top rows."
        )
        + "</div>"
        '<p class="note">Team implied totals, highest games first; <span class="tag stack">stack</span> marks a '
        "game of the sim's top stacks. Click a game for both teams side by side.</p>"
        f'{opening}<div class="games">{"".join(cards)}</div></section>'
    )


GAME_GROUPS = (("QB", ("QB",)), ("Pass catchers", ("WR", "TE")), ("RB", ("RB",)), ("DST", ("DST",)))
GAME_HOW = (
    "Both teams' priced players from the last sync (OUT and IR left out), by position, best CalPts first; the "
    "line from the odds feed; the stacks are the Stacks input's saved top rows in this game (dfs stacks)."
)


def _pct1(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def game_data(inp: WeekInputs) -> dict:
    """The game view's data (Plan N item 10), per game key: the title and line, each team's players by position
    group (salary, CalPts, ceiling, GppOwn, leverage) and the saved stacks in the game."""
    games = week_plays.slate(inp.edge)
    if not games:
        return {}
    players = week_explorer.players(inp.edge)
    stacks = (inp.stacks or {}).get("rows") or []
    out = {}
    for g in games:
        teams = [t for t in (g.away, g.home) if t]
        title = f"{g.away} @ {g.home}" if g.away and g.home else g.key
        bits = [f"total {g.total:g}" if g.total is not None else "no total yet"]
        if g.favorite and g.spread is not None:
            bits.append(f"{g.favorite} {g.spread:+g}")
        imp = [f"{t} {g.implied[t]:.1f}" for t in teams if t in g.implied]
        if imp:
            bits.append("implied " + " / ".join(imp))
        bits += [x for x in (g.kickoff, g.weather) if x]
        by_team: dict[str, list] = {}
        for t in teams:
            mine = [r for r in players if r.get("Team") == t]
            groups = []
            for label, positions in GAME_GROUPS:
                rows = sorted(
                    (r for r in mine if r.get("Position") in positions),
                    key=lambda r: -(num(r.get("CalPts")) or 0),
                )
                if rows:
                    groups.append(
                        [
                            label,
                            [
                                {
                                    "id": wb.pid(r),
                                    "name": str(r.get("Name", "")),
                                    "pos": str(r.get("Position", "")),
                                    "sal": week_plays.salary(r),
                                    "cal": num(r.get("CalPts")),
                                    "ceil": num(r.get("CeilM")) or num(r.get("Ceiling")),
                                    "gpp": num(r.get("GppOwn")),
                                    "lev": num(r.get("Leverage")),
                                    "avail": wb.avail(r),
                                }
                                for r in rows
                            ],
                        ]
                    )
            by_team[t] = groups
        in_game = []
        for st in stacks:
            found = set(re.findall(r"[A-Z]{2,3}", str(st.get("game") or "")))
            if set(teams) and set(teams) <= found:
                lift = num(st.get("lift"))
                in_game.append(
                    f"{st.get('qb', '')} + {st.get('mates', '')}: Top 1% {_pct1(num(st.get('top1')))}"
                    + (f", lift {lift:.1f}x" if lift is not None else "")
                    + (f", leverage {_pct1(num(st.get('lev')))}" if num(st.get("lev")) is not None else "")
                )
        out[g.key] = {
            "title": title,
            "total_text": f"total {g.total:g}" if g.total is not None else "",
            "how": GAME_HOW,
            "line": " · ".join(bits),
            "order": teams,
            "implied": {t: g.implied.get(t) for t in teams},
            "teams": by_team,
            "stacks": in_game,
            "no_stacks": "None of the saved top stacks is in this game"
            if stacks
            else "No stacks saved for this week yet (dfs stacks saves its top rows).",
        }
    return out


def game_data_json(inp: WeekInputs) -> str:
    return json.dumps(game_data(inp), separators=(",", ":"), default=str).replace("</", "<\\/")


# -- the Explorer --------------------------------------------------------------------------------------------


def explorer_html(inp: WeekInputs, data: dict) -> str:
    if not data.get("rows"):
        return (
            '<section class="card" id="explorer-card"><div class="card-head"><h2>Explorer</h2></div>'
            '<p class="notrun"><b>Not run yet.</b> Nothing is synced.</p></section>'
        )
    charts = (
        '<div class="ex-chart chartcard" id="ex-chart" data-chart="explorer"><div class="card-head"><h4>Chart</h4>'
        '<button type="button" class="expand" data-chart="explorer" title="Open full screen: pan, zoom, select">'
        "Full screen</button></div>"
        + week_charts.LEGEND_ALL
        + '<div class="ex-plot"></div><p class="cap" id="ex-chart-cap"></p></div>'
    )
    sel = lambda i, label, first="": (  # noqa: E731
        f'<label>{label}<select id="{i}"><option value="">{first or "any"}</option></select></label>'
    )
    return (
        '<section class="card" id="explorer-card" data-keep><div class="card-head"><h2>Explorer</h2>'
        '<span class="asof">every priced player, every EdgeRaw column</span>'
        + how_html(
            "Every priced player in the last sync (OUT and IR left out) with every EdgeRaw column; a lens is a "
            "column set and a sort; Per $1K, Implied, Chalk, PropsGap and SrcSpread are worked out here."
        )
        + "</div>"
        '<div id="explorer"><div class="lenses" id="ex-lenses"></div><p class="note" id="ex-note"></p>'
        '<div class="ex-filters">'
        + sel("ex-pos", "Position")
        + '<label>Salary<span class="range"><input id="ex-smin" inputmode="numeric" placeholder="min" size="5">'
        '<input id="ex-smax" inputmode="numeric" placeholder="max" size="5"></span></label>'
        + sel("ex-team", "Team")
        + sel("ex-game", "Game")
        + sel("ex-kick", "Kickoff")
        + '<label>Status<select id="ex-q"><option value="">any</option><option value="healthy">healthy only</option>'
        '<option value="q">Questionable / Doubtful</option></select></label>'
        '<label>My pool<select id="ex-pool"><option value="">any</option><option value="any">in it</option>'
        '<option>Cash</option><option>GPP</option><option>Both</option><option value="none">not in it</option>'
        "</select></label>"
        + sel("ex-role", "Role chip")
        + sel("ex-sig", "Signal chip")
        + '<label>Name<input id="ex-name" placeholder="search" size="12"></label>'
        '<button type="button" id="ex-reset">Reset</button></div>'
        '<div class="ex-bar"><span>Show <button type="button" data-show="3">3</button><button type="button" '
        'data-show="10">10</button><button type="button" data-show="25">25</button><button type="button" '
        'data-show="all">all</button></span><span><button type="button" data-per="pos">per position</button>'
        '<button type="button" data-per="all">across positions</button></span><button type="button" id="ex-cols">'
        'Columns</button><span id="ex-count" class="dim"></span><span><button type="button" id="ex-prev">‹</button>'
        '<button type="button" id="ex-next">›</button></span></div>'
        '<div id="ex-picker" hidden></div>'
        + charts
        + '<p class="note">Each column header carries its trust: <span class="tchip proven">P</span> Proven, '
        '<span class="tchip shadow">S</span> Shadow, <span class="tchip untested">U</span> Untested, '
        '<span class="tchip data">D</span> Data (a feed, not a prediction). Hover for why.</p>'
        '<div class="scroll ex-scroll"><table id="ex-table" class="ex stickyname"></table></div>'
        + caption("Every priced player and every EdgeRaw column, as the last sync wrote them.", ("EdgeRaw",))
        + "</div></section>"
    )


DRAWER = '<div id="drawer" class="drawer" role="dialog" hidden aria-label="Player"></div>'


def explorer_data(data: dict) -> str:
    """The Explorer's data, before the shared script (`week_ui`, whose pool store starts from it)."""
    if not data.get("rows"):
        return ""
    return f'<script type="application/json" id="explorer-data">{week_explorer.payload_json(data)}</script>'


def explorer_js(data: dict, nonce_attr: str) -> str:
    """The Explorer's script: after the shared one, whose tick boxes and pool store it uses."""
    if not data.get("rows"):
        return ""
    return f"<script{nonce_attr}>{week_explorer.JS}</script>"


def explorer_script(data: dict, nonce_attr: str) -> str:
    """The Explorer's data and script together (the page itself puts the shared script between them)."""
    return explorer_data(data) + explorer_js(data, nonce_attr)
