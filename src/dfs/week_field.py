"""The Week page's picture of his lineups against the field (Sam, 2026-12-30: "give me a way to visualize my
lineups against these medians and other things").

1. **Your lineups against the field** (`card_html`, `#vs-field`; Build, Lock and the My lineups view): one row
   per finished lineup on the Lineups tab, his GPP ones against the GPP field and his cash ones against the
   double-up field. Three strips a row, each on one scale for the group: projected points, ownership added up,
   and players under 5% owned. The grey band is the field's middle half, the line its middle, the dot his
   lineup, the dashed line the Default. The field is a forecast (`field_shape`), and the card says how far off
   it has been. A lineup that is not finished is listed by what it lacks.
2. **Your GPP lineups against their fields** (`close_html`, `#close-field`; the Close view): the closed
   week's, from the real standings (`edge_at_lock.gpp_lineups`): where each started on paper and where it
   finished; then every lineup of the season as one dot, on paper against in the end.

Drawn as HTML strips placed in percent, so the text never scales with the picture. Colour only tells his dot
from the field: nothing is marked good or bad, and nothing here ranks, blocks or changes a lineup. Pure."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from dfs import edge_at_lock, field_shape, lineup_state, week_cash, week_charts, week_playbook
from dfs.edge_at_lock import GppLineup
from dfs.field_shape import Band, Field, Measures
from dfs.lineup_state import CASH, GPP, LineupState
from dfs.week_inputs import WeekInputs
from dfs.week_style import card, e

CARD_ID = "vs-field"
CLOSE_ID = "close-field"
TITLE = "Your lineups against the field"
# Same QB and stack, same contest: real points per projected point, over his 2026 GPPs' standings (Weeks 2,
# 4-9 and 11-14; 43 contests, about 36,000 lineups; SE 0.23 by week, above zero in 10 of 11; 2026-12-30).
POINT_WORTH = "0.8"
HOW = (
    "The field's middle comes from projected ownership: what a lineup drawn from the field projects, adds up "
    "to in ownership and holds under 5%, plus the small steady gap real fields have shown (Weeks 7-9 and "
    "11-14). GPP rows use GppOwn, cash rows CashOwn. Points are today's CalPts."
)
FOOT = (
    "Points are the one with a record: with the same quarterback and stack, each extra projected point has "
    f"been worth about {POINT_WORTH} real points in your 2026 GPPs. Ownership and low-owned players made no "
    "clear difference once points were equal. Facts only: the lineups are your call."
)
EMPTY = (
    "Nothing to draw yet. Type a lineup on the Lineups tab and mark its Total row Cash or GPP; it shows here "
    "against the field."
)
NO_FIELD = (
    "No field to draw yet: ownership is too rough until two days before kickoff. Build once and the Default "
    "gives a rough one."
)
CLOSE_HOW = (
    "On paper: the nine's CalPts at lock against every lineup in the same contest. In the end: the share of "
    "the field it beat. A lineup in several contests is averaged over them. Contests of $1 or less are left "
    "out. From: the standings you downloaded, data/contests/edge_at_lock.csv."
)
KINDS = (
    (GPP, "GPP lineups", "the GPP field"),
    (CASH, "Cash lineups", "the double-up field"),
)


# -- a strip -------------------------------------------------------------------------------------------------


def _scale(values: Sequence[float], pad: float, floor: float | None = None) -> tuple[float, float]:
    """One scale for a group: every value on it, with `pad` around them."""
    lo, hi = min(values) - pad, max(values) + pad
    return (lo if floor is None else max(floor, lo), hi)


def _at(value: float, scale: tuple[float, float]) -> float:
    lo, hi = scale
    return min(100.0, max(0.0, (value - lo) / ((hi - lo) or 1.0) * 100))


def strip(
    value: float, band: Band | None, scale: tuple[float, float], title: str, mark: float | None = None
) -> str:
    """One strip: the field's band and middle, a dashed `mark`, his dot."""
    parts = []
    if band is not None:
        lo, hi = _at(band.lo, scale), _at(band.hi, scale)
        parts.append(f'<i class="fband" style="left:{lo:.1f}%;width:{hi - lo:.1f}%"></i>')
        parts.append(f'<i class="fmid" style="left:{_at(band.mid, scale):.1f}%"></i>')
    if mark is not None:
        parts.append(f'<i class="fmark" style="left:{_at(mark, scale):.1f}%"></i>')
    parts.append(f'<i class="fdot" style="left:{_at(value, scale):.1f}%"></i>')
    return f'<div class="fstrip" role="img" aria-label="{e(title)}" title="{e(title)}">{"".join(parts)}</div>'


def _cell(drawn: str, value: str, words: str, cls: str = "") -> str:
    """A strip with its number and a few words under it."""
    return (
        f"<div{f' class={cls}' if cls else ''}>{drawn}"
        f'<p><b>{e(value)}</b> <span class="dim">{e(words)}</span></p></div>'
    )


def _key(band: str, mark: str) -> str:
    """What the marks on a strip mean."""
    items = [("kband", band), ("kmid", "its middle"), ("kdot", "your lineup")]
    if mark:
        items.append(("kmark", mark))
    spans = "".join(f'<span><i class="{c}"></i>{e(text)}</span>' for c, text in items)
    return f'<p class="fkey">{spans}</p>'


def _gap(x: float, over: str, under: str, of: str) -> str:
    """ "4 above the middle", "3 below the middle" or "level with the middle", in whole points."""
    n = round(x)
    return f"{abs(n)} {over if n > 0 else under} {of}" if n else f"level with {of}"


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


# -- before lock ---------------------------------------------------------------------------------------------


def _label(s: LineupState) -> str:
    from dfs.week_board import last_name

    if not s.qb:
        return f"<b>{e(s.label)}</b>"
    mates = f" + {', '.join(last_name(n) for n in s.mates)}" if s.mates else ", no stack"
    mark = "" if s.marked else " (not marked)"
    return f'<b>{e(s.label)}</b> {e(last_name(s.qb))}<span class="dim">{e(mates + mark)}</span>'


def _row(s: LineupState, m: Measures, f: Field, default: float | None, scales: dict) -> str:
    words = _gap(m.points - f.points.mid, "above", "below", "the field's middle")
    if default is not None:
        words += ", " + _gap(m.points - default, "over", "under", "the Default")
    drawn = strip(m.points, f.points, scales["points"], f"{m.points:.0f} points, {words}", default)
    cells = [_cell(drawn, f"{m.points:.0f}", words, "fpts")]
    if f.own is not None and m.own is not None:
        title = f"{_pct(m.own)} owned in all, the field's middle {_pct(f.own.mid)}"
        cells.append(_cell(strip(m.own, f.own, scales["own"], title), _pct(m.own), "owned in all"))
    if f.low is not None and m.low is not None:
        title = f"{m.low} under 5% owned, the field's middle {f.low.mid:.0f}"
        cells.append(_cell(strip(m.low, f.low, scales["low"], title), str(m.low), "under 5%"))
    who = f'<div class="fwho">{_label(s)}</div>'
    return f'<div class="frow" data-lineup="{e(s.label)}">{who}{"".join(cells)}</div>'


def _unfinished(s: LineupState) -> str:
    why = "a player has no CalPts" if s.finished else s.text
    return f'<p class="fshort"><b>{e(s.label)}</b> <span class="dim">{e(why)}</span></p>'


def _group(
    inp: WeekInputs, kind: str, title: str, of: str, found: list[LineupState], default: float | None
) -> str:
    """One kind's lineups against its field, best points first; the unfinished ones under them."""
    if not found:
        return ""
    each = [(s, field_shape.measures(s.names, inp.edge, kind)) for s in found]
    done = sorted((x for x in each if x[1].points is not None), key=lambda x: -x[1].points)
    late = "".join(_unfinished(s) for s, m in each if m.points is None)
    first = week_playbook.first_kickoff(inp)
    to_go = first - inp.now if first is not None else None
    f = field_shape.forecast(inp.edge, kind, default, to_go)
    if f is None or not done:
        why = f'<p class="empty">{e(NO_FIELD)}</p>' if done else ""
        return f"<h4>{e(title)}</h4>{why}{late}"
    points = [m.points for _, m in done] + [f.points.lo, f.points.hi]
    scales = {"points": _scale(points + ([default] if default is not None else []), 3.0)}
    middle = [f"{f.points.mid:.0f} points"]
    if f.own is not None and f.low is not None:
        scales["own"] = _scale([m.own or 0.0 for _, m in done] + [f.own.lo, f.own.hi], 0.15, 0.0)
        scales["low"] = _scale([float(m.low or 0) for _, m in done] + [f.low.lo, f.low.hi, 4.0], 0.4)
        middle += [f"{_pct(f.own.mid)} owned in all", f"{f.low.mid:.0f} under 5%"]
    over = sum(1 for _, m in done if m.points >= f.points.mid)
    count = f"{over} of {len(done)} at or above the field's middle on points"
    guess = (
        "a rough guess from the Default until ownership settles, two days before kickoff"
        if f.rough
        else f"a forecast, off by {field_shape.miss(kind, to_go):g} points on average at this stage"
    )
    return (
        f'<h4>{e(title)} <span class="dim">{e(count)}</span></h4>'
        f'<p class="note">The middle of {e(of)}: <b>{e(", ".join(middle))}</b> ({e(guess)}).</p>'
        f'<div class="frows{" rough" if f.rough else ""}">'
        + "".join(_row(s, m, f, default, scales) for s, m in done)
        + f"</div>{late}"
    )


def card_html(inp: WeekInputs, found: Sequence[LineupState], at: str = "") -> str:
    """The card; with no lineup typed yet it says what fills it."""
    if not found:
        return card(CARD_ID, TITLE, f'<div class="sec-b"><p class="empty">{e(EMPTY)}</p></div>')
    default = week_cash.default_total(inp)
    body = "".join(
        _group(inp, kind, title, of, [s for s in found if s.kind == kind], default)
        for kind, title, of in KINDS
    )
    drawn = 'class="fstrip"' in body
    key = _key("the middle half of the field", "" if default is None else "the Default cash lineup")
    return card(
        CARD_ID,
        TITLE,
        f'<div class="sec-b">{key if drawn else ""}{body}</div>',
        sub=e("from the Lineups tab" + (f", {at}" if at else "")),
        how=HOW,
        foot=e(FOOT) if drawn else "",
    )


def lineups_of(inp: WeekInputs, lv) -> tuple[list[LineupState], str]:  # noqa: ANN001 - lock_state.LockView
    """(the Lineups tab's lineups, when they were read): fresh on the served page, else the last sync's."""
    if lv is not None:
        return list(lv.lineups), lv.lineups_at
    return lineup_state.states((inp.sheet_lineups or {}).get("lineups"), inp.edge), "as of the last sync"


# -- after the games -----------------------------------------------------------------------------------------


def _rate(found: Sequence[GppLineup]) -> str:
    return f"{sum(x.cashed for x in found) / len(found) * 100:.0f}%"


def season_text(found: Sequence[GppLineup]) -> str:
    """ "This season the ones that started below it cashed 24% of the time (21 lineups), the rest 43% (44).";
    "" until there is one of each."""
    below, rest = [x for x in found if x.below], [x for x in found if not x.below]
    if not below or not rest:
        return ""
    return (
        f"This season the ones that started below it cashed {_rate(below)} of the time ({len(below)} "
        f"lineup{'s' if len(below) != 1 else ''}), the rest {_rate(rest)} ({len(rest)})."
    )


def _qb(x: GppLineup) -> str:
    from dfs.week_board import last_name

    return last_name(x.qb) if x.qb else "Lineup"


def _close_row(x: GppLineup, scale: tuple[float, float]) -> str:
    gap = _gap(x.points - x.mid, "above", "below", "the middle")
    paper = strip(x.points, Band(x.lo, x.mid, x.hi), scale, f"{x.points:.0f} points, {gap}")
    end = f"beat {_pct(x.finish)} of the field; the top {_pct(x.paid)} were paid"
    finish = strip(x.finish, None, (0.0, 1.0), end, 1 - x.paid)
    many = f' <span class="dim">{x.contests} contests</span>' if x.contests > 1 else ""
    return (
        f'<div class="frow two"><div class="fwho"><b>{e(_qb(x))}</b>{many}</div>'
        + _cell(paper, f"{x.points:.0f}", gap)
        + _cell(finish, _pct(x.finish), "of the field beaten")
        + "</div>"
    )


def season_chart(found: Sequence[GppLineup], week: int) -> str:
    """Every GPP lineup of the season: ahead of the field on paper (across) against in the end (up)."""
    dots = [
        week_charts.Point(
            x=x.ahead * 100,
            y=x.finish * 100,
            pos="GPP",
            name=x.qb,
            id="",
            title=f"Week {x.week}, {_qb(x)}: ahead of {_pct(x.ahead)} on paper, beat {_pct(x.finish)}",
            label=_qb(x) if x.week == week else "",
            strong=x.week == week,
        )
        for x in found
    ]
    return week_charts.scatter(
        dots,
        width=440,
        height=300,
        x_range=(0.0, 100.0),
        y_range=(0.0, 100.0),
        x_label="% of the field it was ahead of on paper",
        y_label="% beaten in the end",
        shade=(0.0, 50.0, 0.0, 100.0, "started below the middle"),
        aria="Every GPP lineup this season: how much of its field it was ahead of on paper, how much it beat",
    )


def close_html(inp: WeekInputs) -> str:
    """The Close view's card; "" when no week has the CalPts comparison saved."""
    if not inp.data_dir:
        return ""
    path = Path(inp.data_dir) / "contests" / "edge_at_lock.csv"
    week = int((inp.close or {}).get("week") or inp.week)
    found = edge_at_lock.gpp_lineups(edge_at_lock.read(path), inp.season, week)
    if not found:
        return ""
    this = [x for x in found if x.week == week]
    lead, season = edge_at_lock.gpp_text(found, week), season_text(found)
    parts = [f'<p class="line1">{e(lead)} <span class="dim">{e(season)}</span></p>']
    if this:
        scale = _scale([v for x in this for v in (x.points, x.lo, x.hi)], 3.0)
        parts.append(
            _key("the middle half of its field", "where the money started")
            + '<div class="frows"><div class="frow two h"><div></div><div>On paper, at lock</div>'
            "<div>In the end</div></div>" + "".join(_close_row(x, scale) for x in this) + "</div>"
        )
    weeks = len({x.week for x in found})
    span = f"{len(found)} lineup{'s' if len(found) != 1 else ''}, {weeks} week{'s' if weeks != 1 else ''}"
    span += "; the bold dots are this week's" if this else ""
    parts.append(f'<h4>The season so far <span class="dim">{e(span)}</span></h4>{season_chart(found, week)}')
    return card(
        CLOSE_ID,
        "Your GPP lineups against their fields",
        f'<div class="sec-b">{"".join(parts)}</div>',
        sub="from the real standings",
        how=CLOSE_HOW,
    )


CSS = """
.fkey{display:flex;flex-wrap:wrap;gap:4px 16px;margin:0 0 4px;font-size:12px;color:var(--ink-2)}
.fkey span{display:inline-flex;align-items:center;gap:6px}.fkey i{display:inline-block;flex:none}
.fkey .kband{width:20px;height:10px;border-radius:3px;background:var(--rest)}
.fkey .kmid{width:2px;height:14px;background:var(--ink-2)}
.fkey .kdot{width:10px;height:10px;border-radius:50%;background:var(--accent)}
.fkey .kmark{width:0;height:14px;border-left:2px dashed var(--ink-3)}
.frows{margin:4px 0 12px}
.frow{display:grid;gap:4px 20px;align-items:start;padding:10px 0;border-top:1px solid var(--line);
grid-template-columns:minmax(120px,1fr) minmax(0,2.4fr) minmax(0,1.1fr) minmax(0,1.1fr)}
.frow:first-child{border-top:0}.frows.rough .frow{grid-template-columns:minmax(120px,1fr) minmax(0,3fr)}
.frow.two{grid-template-columns:minmax(110px,1fr) minmax(0,2fr) minmax(0,2fr)}
.frow.h{font-size:12px;color:var(--ink-3);padding:4px 0}
.frow p,.fshort{margin:2px 0 0;font-size:13px;font-variant-numeric:tabular-nums}.fwho{overflow-wrap:anywhere}
.fstrip{position:relative;height:20px;border-radius:4px;background:var(--sunk)}
.fstrip i{position:absolute;display:block}
.fstrip .fband{top:4px;bottom:4px;border-radius:3px;background:var(--rest)}
.fstrip .fmid{top:1px;bottom:1px;width:2px;margin-left:-1px;background:var(--ink-2)}
.fstrip .fmark{top:0;bottom:0;margin-left:-1px;border-left:2px dashed var(--ink-3)}
.fstrip .fdot{top:4px;width:12px;height:12px;margin-left:-6px;border-radius:50%;background:var(--accent);
box-shadow:0 0 0 2px var(--surface)}
#vs-field h4 .dim,#close-field h4 .dim{font-weight:400}
#close-field .chart{width:440px;max-width:100%;height:auto}
#close-field .chart .shade{fill:var(--sunk)}#close-field .chart .shade-lbl{fill:var(--ink-3)}
.chart .dot.GPP{fill:var(--ink-3);cursor:default}.chart .dot.GPP.strong{fill:var(--accent)}
@media(max-width:700px){.frow,.frow.two{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
.frows.rough .frow{grid-template-columns:minmax(0,1fr)}
.frow .fwho,.frow .fpts{grid-column:1/-1}.frow.h>div:first-child{display:none}}
"""
