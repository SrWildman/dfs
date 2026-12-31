"""Best plays (`#plays`): the best play at every price, by position. The first thing on Build (Sam,
2026-12-30: "the ability to identify the best plays every week").

One grid: a row per position, a column per price (`BANDS`: Pay up, Middle, Value), and in each cell the top
healthy players by `vs Price` (CalPts minus what his salary buys at his position;
`week_plays.value_key`, the measure V1 proved ranks who beats his price best). It replaced the digest's
"Best plays", which drew only from the players at $6,000 or less and so never named a stud.

Nothing is computed here that the sync did not already save: the bands only group the players. What the same
rule would have listed in the scored weeks, and how those players did, is `RECORD`
(`scripts/price_bands.py` prints it); it sits under each column's name, weak ones included. Information only:
a cell is never a pick, and the pool square beside each name is the only control.

Pure: reads the edge rows and returns HTML.
"""

from __future__ import annotations

from dfs import proof, week_plays
from dfs import week_board as wb
from dfs.week_page import chip_html, e, num, pct, pn
from dfs.week_plays import POSITIONS
from dfs.week_style import card, status_tag

BEST_ID = "plays"
SHOWN = 3  # in each cell, and what RECORD measures; "Show more" goes to MORE_SHOWN
# RB and WR show five in Middle and Value (Sam, 2026-12-30: "there are probably more than 3 best plays"): they
# fill most of a lineup, and in those columns ranks 4 to 8 still beat their price by about a point in the
# scored weeks. In Pay up, rank 4 and down lost to their price.
SHOWN_DEEP = 5
DEEP = {(pos, band) for pos in ("RB", "WR") for band in ("mid", "value")}
MORE_SHOWN = 8
BAND_NAMES = (("up", "Pay up"), ("mid", "Middle"), ("value", "Value"))
# Where a position's Pay up and Middle bands start, in dollars; under the second is Value. Fixed, so a
# player changes column only when DraftKings changes his price.
BANDS: dict[str, tuple[int, int]] = {
    "QB": (6500, 5500),
    "RB": (7000, 5500),
    "WR": (7000, 5000),
    "TE": (5500, 4000),
    "DST": (3300, 2700),
}
# `scripts/price_bands.py`, 2026 Weeks 2-9 and 11-15: how far each column's top 3 beat the other players at
# the same position and price, in DraftKings points a player, and in how many weeks they were ahead.
RECORD_WEEKS = "Weeks 2 to 15"
RECORD: dict[str, tuple[float, int, int]] = {
    "up": (2.3, 10, 13),
    "mid": (1.4, 11, 13),
    "value": (4.2, 12, 13),
}
# The cells where the top 3 were not ahead of the rest by even one standard error (Pay up TE: usually three
# players or fewer, so there is no rest). The cell says so.
WEAK = {("QB", "mid"), ("WR", "up"), ("WR", "mid"), ("TE", "up"), ("TE", "mid")}
WEAK_WORDS = "no edge shown yet"

HOW = (
    "Each cell is the top healthy players at that position and price by vs Price: CalPts minus what his "
    "salary buys at his position. Three a cell, five at RB and WR in Middle and Value; Show more goes to "
    "eight. Pay up / Middle start at: "
    + "; ".join(f"{p} ${a:,} / ${b:,}" for p, (a, b) in BANDS.items())
    + ". Under each column: how many more DraftKings points a player its top three scored than the rest at "
    f"the same position and price, {RECORD_WEEKS} of 2026, with each week's projections as they stood. The "
    "Pay up three beat the other expensive players but only matched their own price."
)
FOOT = (
    ". The order says who is priced too low, not "
    "who fits your lineup. Click a name for everything about him, the square to add him."
)


def band_of(pos: str, salary: float) -> int:
    """0 Pay up, 1 Middle, 2 Value."""
    up, mid = BANDS[pos]
    return 0 if salary >= up else 1 if salary >= mid else 2


def band_range(pos: str, band: int) -> str:
    up, mid = BANDS[pos]
    return (f"${up:,} and up", f"${mid:,} to ${up - 100:,}", f"under ${mid:,}")[band]


def best(edge: list[dict] | None) -> dict[str, list[list[dict]]]:
    """Position -> its three bands, each every rosterable healthy player there, best vs Price first."""
    rows = week_plays.rosterable(edge or [])
    out: dict[str, list[list[dict]]] = {}
    key = week_plays.value_key(rows)
    for pos in POSITIONS:
        at = sorted((r for r in rows if r.get("Position") == pos), key=key)
        if at:
            out[pos] = [[r for r in at if band_of(pos, week_plays.salary(r)) == b] for b in range(3)]
    return out


def brief(row: dict) -> str:
    """One short line: his work a game, his team's implied total, the matchup when it is soft or tough. The
    whole of it (`week_board.why_facts`) is the line's tooltip and in his drawer."""
    pos = row.get("Position", "")
    parts: list[str] = []
    tgt, car = num(row.get("Tgt L5")), num(row.get("Car L5"))
    if pos == "RB" and car is not None:
        parts.append(f"{car:.0f} car" + (f" + {tgt:.0f} tgt" if tgt else ""))
    elif pos in ("WR", "TE") and tgt is not None:
        parts.append(f"{tgt:.0f} tgt")
    total = wb.opp_implied(row) if pos == "DST" else wb.implied_total(row)
    if total is not None:
        parts.append(f"{row.get('Opp', '') if pos == 'DST' else 'team'} total {total:.0f}")
    rank = num(row.get("OppPosRank"))
    if rank is not None and pos != "DST" and (rank <= 8 or rank >= 25):
        parts.append("soft matchup" if rank <= 8 else "tough matchup")
    return " · ".join(parts)


def shown(pos: str, band: str) -> int:
    """How many a cell lists before Show more."""
    return SHOWN_DEEP if (pos, band) in DEEP else SHOWN


def _pick(row: dict, rank: int, why: str, limit: int) -> str:
    status = wb.avail(row)
    tags = f" {status_tag(status)}" if status in ("Q", "D") else ""
    if week_plays.has_token(row, week_plays.FADE):
        tags += ' <span class="tag" title="The FADE&#8595; signal: see Fades">Fade</span>'
    vs, own = week_plays.vs_price(row), num(row.get("CashOwn"))
    tone = "" if not vs else " up" if vs > 0 else " down"
    hidden = "" if rank < limit else " x" if rank < MORE_SHOWN else " y"
    opp = str(row.get("Opp") or "")
    name, team = str(row.get("Name", "")), str(row.get("Team", ""))
    price = f"${week_plays.salary(row):,.0f}" + (f" v {opp}" if opp else "")
    return (
        f'<div class="bp{hidden}" data-id="{e(wb.pid(row))}"><div class="who">'
        f"{pn(name, team, wb.pid(row))} <span class='meta'>{e(team)}</span>{tags}</div>"
        f'<div class="nums"><span class="meta">{e(price)}</span>'
        f"<b>{num(row.get('CalPts')) or 0:.1f}</b>"
        f'<span class="vs{tone}">{"-" if vs is None else f"{vs:+.1f}"}</span>'
        f'<span class="own{" own20" if own is not None and own >= 0.2 else ""}">{pct(own)}</span></div>'
        f'<div class="meta why" title="{e(why)}">{e(brief(row))}</div></div>'
    )


def record_text(band: str) -> str:
    rec = RECORD.get(band)
    if rec is None:
        return ""
    gain, ahead, weeks = rec
    return f"top 3: {gain:+.1f} over the rest, {ahead}/{weeks} weeks"


def best_html(edge: list[dict] | None) -> str:
    grid = best(edge)
    if not grid:
        return card(BEST_ID, "Best plays", '<p class="empty">No slate synced yet.</p>')
    ranks = wb.game_rank(edge or [])
    vs_price = proof.STANDING["vs Price"]
    cols = '<span class="cols"><b>CalPts</b><span>vs Price</span><span>CashOwn</span></span>'
    head = '<div class="bh pos"></div>' + "".join(
        f'<div class="bh"><h3>{name}</h3><div class="meta">{record_text(key)}</div>{cols}</div>'
        for key, name in BAND_NAMES
    )
    body = ""
    more_to_show = False
    for pos, bands in grid.items():
        body += f'<div class="bpos">{pos}</div>'
        for b, rows in enumerate(bands):
            limit = shown(pos, BAND_NAMES[b][0])
            more_to_show = more_to_show or len(rows) > limit
            picks = "".join(_pick(r, i, wb.why_facts(r, ranks), limit) for i, r in enumerate(rows))
            weak = f" &middot; {WEAK_WORDS}" if (pos, BAND_NAMES[b][0]) in WEAK else ""
            body += (
                f'<div class="bcell"><div class="brange"><span class="bn">{BAND_NAMES[b][1]}: </span>'
                f"{band_range(pos, b)}{weak}</div>"
                f"{picks or '<p class=meta>Nobody at this price.</p>'}</div>"
            )
    more = (
        '<button type="button" class="bpmore"><span class="m">Show more</span>'
        '<span class="l">Show fewer</span></button>'
        if more_to_show
        else ""
    )
    return card(
        BEST_ID,
        "Best plays",
        f'<div class="bgrid">{head}{body}</div>',
        sub="the best at every price, by position",
        end=more,
        foot=f"Ranked by vs Price {chip_html(proof.PROVEN, vs_price.line)}{FOOT}",
        how=HOW,
    )


CSS = """
.bgrid{display:grid;grid-template-columns:44px repeat(3,minmax(0,1fr));font-variant-numeric:tabular-nums}
.bgrid>*{min-width:0;border-top:1px solid var(--line)}
.bh{padding:8px 12px 6px;background:var(--sunk)}
.bh .cols{display:flex;justify-content:flex-end;font-size:11px;color:var(--ink-3)}.bh .cols b{font-weight:600}
.bh .cols>*{margin-left:8px}
.bpos{padding:10px 0 0 16px;font-size:12px;font-weight:600;color:var(--ink-2)}
.bcell{padding:6px 12px 8px;border-left:1px solid var(--line)}
.brange{font-size:11px;color:var(--ink-3)}
.bp{padding:5px 0}.bp+.bp{border-top:1px solid var(--line)}
.bp:is(.x,.y){display:none}.best-more .bp.x{display:block}
.pf-on .bp{display:none}.pf-on .bp.pf-in{display:block}
.bp .who{display:flex;flex-wrap:wrap;align-items:center;gap:2px 4px}.bp .who a.pl{font-weight:600}
.bp .who .pchip.psq{margin-right:2px}.bp .newsrow{order:1;margin-left:0}
.bp .nums{display:grid;grid-template-columns:minmax(0,1fr) 32px 38px 34px;gap:4px;align-items:baseline}
.bp .nums>:not(.meta){text-align:right}
.bp .nums .meta,.bp .why{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bp .vs.up{color:var(--good)}.bp .vs.down{color:var(--bad)}.bp .own20{color:var(--warn);font-weight:600}
.bpmore .l,.best-more .bpmore .m{display:none}.best-more .bpmore .l{display:inline}
#plays .pchip.psq:not(.in){border-color:var(--line-2)}#plays .pchip.psq:not(.in)::after{opacity:1}
@media(hover:hover){.bp:hover{background-color:var(--row-hover)}}
@media(min-width:701px){.brange .bn{display:none}}
@media(max-width:700px){.bgrid{display:block}.bh.pos,.bh:not(:nth-child(4)) .cols{display:none}
.bpos{padding:12px 16px 0;font-size:14px}
.bcell{border-left:0;border-top:0;padding:6px 16px 8px}.brange{font-weight:600}}
"""
