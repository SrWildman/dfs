"""The Week page's GPP section (`#gpp`; expert review, item 3): his own GPP lineups, what each contest has
paid him, the one stacking line with a record, then the tool's own GPP builds folded small.

1. **Your GPP lineups**: once entries are recorded, the lineups in them; before that, the Lineups tab's (the
   served page reads it fresh, `lock_state.LockView.lineups`). One row each, best CalPts first: the
   quarterback with his pass catchers and the bring-backs, the CalPts total and its gap to his best, how many
   players are under 5% GppOwn, how many he shares with his cash lineup, and the contest (only when an
   entries record says it). A recorded lineup is cash when any of its contests is a double-up, 50/50 or H2H,
   or when it is one he marked Cash on the Lineups tab; where else a cash lineup went is one line under the
   table.
2. **What each contest has paid you** (`record_html`, shown on the contest plan too): the ledger's rows, his
   own paid entries. Within 2 standard errors of zero reads "too close to call".
3. **Stacking**: lineups with the quarterback and two of his pass catchers against the rest, in the standings
   saved for his own 2026 GPPs (`STACK_*`, measured 2026-12-10).
4. **The tool's GPP builds** and its top stacks, folded.

Information only: nothing here reorders, hides or scores a contest or a lineup. Pure."""

from __future__ import annotations

from dataclasses import dataclass

from dfs import ledger, lineup_state
from dfs.contests import series as series_mod
from dfs.player_join import normalize_name
from dfs.week_inputs import WeekInputs, parse_time
from dfs.week_page import (
    BUILD_BUTTON,
    CAP_ASOF,
    NOT_PROVEN,
    Section,
    builds_of,
    chip_html,
    dollars,
    e,
    not_run,
    note,
    num,
    pct,
    pn,
    pns,
    round_label,
    table,
)

LOW_OWN = 0.05  # "under 5%": GppOwn under this
STACK_GAMES = 5  # the top-stacks table's rows, one a game
WORDS_SE = 2.0  # the record table's "losing" / "winning": this many standard errors from zero
# The stacking line: the share of lineups that made their contest's top 10%, those with the QB and 2+ of his
# WR / TE against every other, over the standings saved for his 2026 GPPs (52 contests, Weeks 2, 4-9,
# 11-13; pooled).
STACK_TWO, STACK_REST, STACK_WEEKS, STACK_CONTESTS = 0.120, 0.091, 10, 52

# ledger bucket -> the table's words, in the table's order. The N-max ones after it show only when he has
# played one this season.
RECORD_ROWS: tuple[tuple[str, str], ...] = (
    ("SE GPP", "Single-entry GPP"),
    ("3-max/5-max", "3-max and 5-max GPP"),
    ("20-max and up", "20-max and up GPP"),
    ("N-max, max not in name", "Other multi-entry GPP"),
    ("Showdown", "Showdown"),
    ("Double-up", "Double-up"),
    ("50/50", "50/50"),
    ("H2H", "H2H"),
)
ALWAYS_SHOWN = {"SE GPP", "3-max/5-max", "Showdown", "Double-up", "H2H"}


@dataclass
class GppSection(Section):
    line: str = ""  # the fold's one line


# -- his lineups --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Mine:
    """One of his GPP lineups."""

    state: lineup_state.LineupState
    low: tuple[str, ...] | None  # his players under 5% GppOwn; None before ownership is out
    shared: int | None  # players also in his cash lineup; None without one
    contest: str = ""  # "$5 single", "" until entries say


@dataclass(frozen=True)
class Lineups:
    gpp: tuple[Mine, ...]
    started: int  # every lineup he has, cash and GPP
    source: str
    cash: lineup_state.LineupState | None = None  # the cash lineup the shared count is against
    copies: tuple[tuple[str, str], ...] = ()  # (a cash lineup's quarterback, the GPPs it is also in)


def contest_label(contest: dict) -> str:
    """`$5 single`, `$1 3-max`, `free`: one recorded contest in a few characters."""
    fee = num(str(contest.get("entry_fee") or "").replace("$", "").replace(",", "")) or 0.0
    fmt = str(contest.get("format") or "")
    if not fee:
        return "free"
    size = ledger.contest_max(str(contest.get("name") or ""))
    kind = {
        series_mod.SE_GPP: "single",
        "N-max GPP": f"{int(size)}-max" if size == size else "multi-entry",
        "Private": "private",
    }.get(fmt, fmt.lower())
    money = f"${fee:,.0f}" if fee == int(fee) else f"${fee:,.2f}"
    return f"{money} {kind}"


def contests_text(contests: list[dict]) -> str:
    """Every contest a lineup is in but the cash ones: `$5 single, $1 3-max x2`; a free one only when it is in
    nothing paid."""
    count: dict[str, int] = {}
    for c in contests:
        if str(c.get("format") or "") not in series_mod.CASH_FORMATS:
            label = contest_label(c)
            count[label] = count.get(label, 0) + max(1, len(c.get("entry_ids") or []))
    paid = {k: n for k, n in count.items() if k != "free"}
    return ", ".join(k + (f" x{n}" if n > 1 else "") for k, n in (paid or dict.fromkeys(count, 1)).items())


def _key(names) -> frozenset[str]:  # noqa: ANN001
    return frozenset(normalize_name(n) for n in names if n)


def _entered(inp: WeekInputs) -> list[dict]:
    """The recorded lineups as `lineup_state` rows, each marked Cash or GPP, with its contests."""
    tab = (inp.sheet_lineups or {}).get("lineups") or []
    marked = {_key(lu["names"]) for lu in tab if str(lu.get("marker") or "").strip().lower() == "cash"}
    out = []
    for lu in (inp.entered or {}).get("lineups") or []:
        contests = list(lu.get("contests") or [])
        cash = _key(lu.get("names") or []) in marked or any(
            str(c.get("format") or "") in series_mod.CASH_FORMATS for c in contests
        )
        out.append(
            {
                "label": str(lu.get("label") or ""),
                "marker": "Cash" if cash else "GPP",
                "names": list(lu.get("names") or []),
                "contests": contests,
            }
        )
    return out


def lineups(inp: WeekInputs, tab: list[lineup_state.LineupState] | None, at: str = "") -> Lineups:
    """His GPP lineups, best CalPts first, unfinished ones last: the recorded entries once there are any, else
    `tab` (the Lineups tab as `lineup_state` reads it, read `at`)."""
    rows = _entered(inp)
    if rows:
        found = lineup_state.states(rows, inp.edge)
        texts = [contests_text(r["contests"]) for r in rows]
        when = parse_time((inp.entered or {}).get("recorded_at"))
        from dfs import week_today

        source = "as you entered them" + (f", {week_today.when(inp.now, when)}" if when else "")
    else:
        found = list(tab or [])
        texts = ["" for _ in found]
        source = "from the Lineups tab" + (f", {at}" if at else "")
    cash = next((s for s in lineup_state.cash(found) if s.filled), None)
    mine_cash = _key(cash.names) if cash else frozenset()
    own = {}
    for r in inp.edge or []:
        own.setdefault(normalize_name(r.get("Name")), num(r.get("GppOwn")))
    published = any(v is not None for v in own.values())
    out = []
    for s, text in zip(found, texts, strict=True):
        if s.kind != lineup_state.GPP:
            continue
        low = tuple(n for n in s.names if n and (v := own.get(normalize_name(n))) is not None and v < LOW_OWN)
        out.append(
            Mine(s, low if published else None, len(_key(s.names) & mine_cash) if cash else None, text)
        )
    out.sort(key=lambda m: (m.state.calpts is None, -(m.state.calpts or 0.0)))
    copies = tuple(
        (s.qb, text) for s, text in zip(found, texts, strict=True) if s.kind == lineup_state.CASH and text
    )
    return Lineups(tuple(out), len(found), source, cash, copies)


def _who(name: str) -> str:
    """A player by his last name, linked to his card."""
    from dfs.week_board import last_name

    return f'<a class="pl" href="#" data-name="{e(name)}">{e(last_name(name))}</a>'


def _stack_cell(s: lineup_state.LineupState, positions: dict[str, str]) -> str:
    mates = [n for n in s.mates if positions.get(normalize_name(n)) in ("WR", "TE")]
    head = f"<b>{_who(s.qb)}</b>" if s.qb else "<b>No quarterback yet</b>"
    if s.qb and mates:
        head += " + " + ", ".join(_who(n) for n in mates)
    elif s.qb:
        head += ", no stack"
    back = "bring-back: " + ", ".join(_who(n) for n in s.bring_back) if s.bring_back else "no bring-back"
    if not s.qb:
        back = ""
    if not s.marked:
        back += (", " if back else "") + '<span class="warn">not marked Cash or GPP</span>'
    return head + (f'<div class="dim">{back}</div>' if back else "")


def _contest_cell(text: str) -> str:
    return ", ".join(f'<span class="nw">{e(x)}</span>' for x in text.split(", ")) if text else "-"


def lineups_html(inp: WeekInputs, found: Lineups) -> str:
    """The first table: his own GPP lineups."""
    title = "<h4>Your GPP lineups</h4>"
    if not found.gpp:
        n = found.started
        if not n:
            text = "No lineup on the Lineups tab yet."
        elif inp.entered and (inp.entered.get("lineups") or []):
            text = "None of the lineups you entered is a GPP lineup."
        else:
            text = (
                f"No lineup on the Lineups tab is marked GPP ({n} started)."
                if n > 1
                else "The one lineup on the Lineups tab is not marked GPP."
            )
        return title + f'<p class="dim">{e(text)}</p>'
    positions = {normalize_name(r.get("Name")): str(r.get("Position") or "") for r in inp.edge or []}
    done = [m.state.calpts for m in found.gpp if m.state.calpts is not None]
    best = round(max(done)) if done else None
    contest = any(m.contest for m in found.gpp)
    rows = []
    for i, m in enumerate(found.gpp):
        s = m.state
        if s.calpts is None:
            points = f'<span class="warn">{e(s.text)}</span>' if not s.finished else "-"
        else:
            gap = round(s.calpts) - (best or 0)
            points = f"{s.calpts:.0f}" + (
                ' <span class="dim">best</span>'
                if i == 0
                else f' <span class="dim">{gap:+d}</span>'.replace("-", "−")
                if gap
                else ' <span class="dim">even</span>'
            )
        low = "-" if m.low is None else f'<span title="{e(", ".join(m.low))}">{len(m.low) or "none"}</span>'
        rows.append(
            [
                _stack_cell(s, positions),
                f'<span class="nw">{points}</span>',
                low,
                "-" if m.shared is None else str(m.shared),
                *([_contest_cell(m.contest)] if contest else []),
            ]
        )
    cash_name = ""
    if found.cash is not None:
        from dfs.week_board import last_name

        cash_name = found.cash.label or f"your {last_name(found.cash.qb)} lineup"
    how = "Under 5% counts players under 5% projected GPP ownership."
    if cash_name:
        how += f" Also in cash counts players shared with {cash_name}."
    how += " Facts only: nothing here says which to play."
    heads = ["Stack", "CalPts", "Under 5%", "Also in cash", *(["Contest"] if contest else [])]
    out = title.replace("</h4>", f' <span class="dim">{e(found.source)}, best CalPts first</span></h4>')
    out += table(heads, rows, how=how, cls="gppmine")
    if found.copies:
        from dfs.week_board import last_name

        where = "; ".join(f"{last_name(qb)} ({text})" for qb, text in found.copies)
        out += note(f"Your cash lineups are in GPPs too: {where}.")
    return out


# -- the record ---------------------------------------------------------------------------------------------


def words(roi: float | None, se: float | None) -> str:
    """`losing`, `winning` or `too close to call` (within `WORDS_SE` standard errors of zero)."""
    if roi is None or se is None:
        return "too few weeks"
    if abs(roi) <= WORDS_SE * se:
        return "too close to call"
    return "losing" if roi < 0 else "winning"


def record_rows(ld: dict | None) -> list[dict]:
    """The record table's rows from the ledger: label, entries, ROI, SE, this season's net, the words."""
    by = {r["format"]: r for r in (ld or {}).get("rows") or []}
    out = []
    for bucket, label in RECORD_ROWS:
        r = by.get(bucket)
        season = (r or {}).get("season") or {}
        if r is None or not (bucket in ALWAYS_SHOWN or season.get("n")):
            continue
        every = r["all"]
        out.append(
            {
                "label": label,
                "n": every.get("n", 0),
                "roi": every.get("roi"),
                "se": every.get("se"),
                "season": season.get("net") if season.get("n") else None,
                "words": words(every.get("roi"), every.get("se")),
            }
        )
    return out


def record_html(inp: WeekInputs) -> str:
    """What each contest has paid him: the one table the GPP section and the contest plan both show."""
    ld = inp.ledger
    rows = record_rows(ld)
    if not rows:
        return "<h4>What each contest has paid you</h4>" + not_run(
            "Your record by contest has not been saved this week", say="contest plan"
        )
    seasons = ld.get("seasons") or []
    span = f"{seasons[0]}-{str(seasons[-1])[-2:]}" if seasons else "All seasons"
    through = ld.get("through") or {}
    season = str(through.get("season") or "This season")

    def roi(r: dict) -> str:
        if r["roi"] is None:
            return "-"
        se = f' <span class="dim">(SE {int(r["se"] + 0.5)})</span>' if r["se"] is not None else ""
        value = f"{r['roi']:+.0f}%".replace("-", "−")
        return f'<span class="nw">{e(value)}{se}</span>'

    def net(v: float | None) -> str:
        if v is None:
            return "-"
        return e(("+" if round(v) > 0 else "") + dollars(round(v))).replace("-", "−")

    body = table(
        ["Contest", "Entries", span, season, "In words"],
        [
            [
                e(r["label"]),
                f"{r['n']:,}",
                roi(r),
                net(r["season"]),
                f'<span class="dim">{e(r["words"])}</span>',
            ]
            for r in rows
        ],
        how="SE is how far the number could be off by luck. Within 2 SE of zero reads too close to call.",
        cls="paid",
    )
    head = (
        '<h4>What each contest has paid you <span class="dim">your own paid entries, '
        f"through Week {e(through.get('week', '?'))}</span></h4>"
    )
    return head + body.replace(CAP_ASOF, "")  # the record is the log's, not the last sync's


# -- stacking, and the tool's builds -----------------------------------------------------------------------


def stacking_html() -> str:
    return (
        '<h4>Stacking <span class="dim">leans, not proven</span></h4>'
        "<p><b>QB plus two pass catchers.</b> In your own GPPs this season, those lineups made the top 10% "
        f"<b>{STACK_TWO:.1%}</b> of the time, the rest <b>{STACK_REST:.1%}</b> ({STACK_WEEKS} weeks, "
        f"{STACK_CONTESTS} contests). Which stack to pick: not proven.</p>"
    )


def stacks_trust(inp: WeekInputs) -> tuple[str, str]:
    retro = inp.stacks_retro or {}
    verdict = retro.get("verdict")
    z = num(retro.get("combined_z"))
    if verdict in ("tested", "weak"):
        zt = f"z {z:.2f}" if z is not None else ""
        return (
            NOT_PROVEN,
            f"Tested on past standings, the leverage signal is {verdict} ({zt}): information, not a rule.",
        )
    return NOT_PROVEN, "Tested on past standings: no better than stacks picked at random."


def one_per_game(rows: list[dict] | None) -> list[dict]:
    """The saved stacks with one a game, in their saved order: a game's best version with two pass catchers,
    else its best."""
    games: dict[str, list[dict]] = {}
    for r in rows or []:
        games.setdefault(str(r.get("game") or ""), []).append(r)

    def rank(r: dict) -> tuple:
        return (str(r.get("mates") or "").count(",") >= 1, num(r.get("lift")) or 0.0)

    return [max(versions, key=rank) for versions in games.values()]


def stack_label(names: list[str]) -> str:
    """`Goff + St. Brown`: a stack's players by last name, the quarterback first."""
    from dfs.week_board import last_name

    return " + ".join(last_name(n) for n in names if n)


def builds_html(inp: WeekInputs, stack_pick: str) -> tuple[str, int]:
    """(the tool's GPP builds and top stacks, how many builds): inside their own fold."""
    every = builds_of(inp, "gpp")
    gpp = sorted(every, key=lambda b: -(num((b.get("metrics") or {}).get("p_gpp")) or 0))[:3]
    body = []
    if gpp:
        rows = []
        for b in gpp:
            m = b.get("metrics") or {}
            rows.append(
                [
                    e(b.get("number", "")),
                    e(b.get("title", "").split("  ·  ", 1)[-1]),
                    pns(b.get("names", [])),
                    e(pct(num(m.get("p_gpp")), 1)),
                ]
            )
        body.append(
            table(
                ["Build", "Shape", "Players", "Top 1%"],
                rows,
                how="The last build's GPP lineups: the top 3 by the simulated chance of a top-1% finish.",
            )
        )
    else:
        body.append(
            not_run(
                "No GPP builds are saved for this week",
                say="build me lineups",
                command="dfs lineups suggest",
                button=BUILD_BUTTON,
            )
        )
    stacks = inp.stacks
    label, why = stacks_trust(inp)
    body.append(f"<h4>Top stacks by the simulator {chip_html(label, why)}</h4>")
    if stacks and stacks.get("rows"):
        rows = [
            [
                pn(r["qb"]),
                pns(str(r.get("mates") or "").split(", ")),
                e(r["game"]),
                e(pct(num(r.get("top1")), 1)),
                e(f"{r['lift']:.1f}x") if num(r.get("lift")) is not None else "-",
                e(pct(num(r.get("lev")), 1)) if r.get("lev") is not None else "-",
            ]
            for r in one_per_game(stacks["rows"])[:STACK_GAMES]
        ]
        body.append(
            table(
                ["QB", "Teammates", "Game", "Top 1%", "Lift", "Lev"],
                rows,
                how="The Stacks tab's top rows, one a game: each stack's simulated top-1% rate against how "
                "much of the field plays it.",
            )
        )
        body.append(note(why))
        body.append(stack_pick)  # the top stacks with their buttons (`week_top.stack_html`)
    else:
        body.append(not_run("The Stacks view has not been saved for this week", command="dfs stacks"))
    return "".join(body), len(every)


def section(inp: WeekInputs, stack_pick: str = "", lv=None) -> Section:  # noqa: ANN001 - lock_state.LockView
    """The GPP section. `lv` carries the Lineups tab as the served page just read it."""
    if lv is not None:
        tab, at = list(lv.lineups), lv.lineups_at
    else:
        tab, at = (
            lineup_state.states((inp.sheet_lineups or {}).get("lineups"), inp.edge),
            "as of the last sync",
        )
    found = lineups(inp, tab, at)
    inner, n = builds_html(inp, stack_pick)
    count = f"{n} build{'' if n == 1 else 's'}" if n else "none yet"
    body = (
        lineups_html(inp, found)
        + record_html(inp)
        + stacking_html()
        + f'<details class="toolbuilds"><summary>The tool\'s GPP builds <span class="dim">{count}'
        + (f", {e(round_label(inp))}" if n and round_label(inp) else "")
        + f"</span></summary>{inner}</details>"
    )
    return GppSection("gpp", "GPP", body, None, line=fold_line(found, n))


def fold_line(found: Lineups, builds: int) -> str:
    """`6 lineups, best 138; 2 not finished`, or what is there instead."""
    if not found.gpp:
        return "no GPP lineups yet" + (f"; {builds} tool builds" if builds else "")
    n = len(found.gpp)
    best = max((m.state.calpts for m in found.gpp if m.state.calpts is not None), default=None)
    out = f"{n} GPP lineup{'' if n == 1 else 's'}" + (f", best {best:.0f} CalPts" if best is not None else "")
    short = sum(1 for m in found.gpp if not m.state.finished)
    return out + (f"; {short} not finished" if short else "")


CSS = """
table.gppmine td,table.paid td{vertical-align:top}
table.gppmine td:nth-child(n+2):nth-child(-n+4),table.gppmine th:nth-child(n+2):nth-child(-n+4),
table.paid td:nth-child(n+2):nth-child(-n+4),table.paid th:nth-child(n+2):nth-child(-n+4){text-align:right}
table.gppmine td:nth-child(5),table.gppmine th:nth-child(5),table.paid td:nth-child(5),
table.paid th:nth-child(5){padding-left:18px}
table.gppmine .pchip{display:none}
.nw,table.paid td:nth-child(4){white-space:nowrap}
.toolbuilds{margin-top:14px}.toolbuilds>summary{cursor:pointer;font-weight:600}
.toolbuilds>summary .dim{font-weight:400}
#gpp h4 .dim,#contest-plan h4 .dim{font-weight:400}
@media(max-width:520px){table.gppmine td:nth-child(4),table.gppmine th:nth-child(4),
table.paid td:nth-child(2),table.paid th:nth-child(2){display:none}
table.gppmine td:nth-child(5),table.gppmine th:nth-child(5),table.paid td:nth-child(5),
table.paid th:nth-child(5){padding-left:8px}}
"""
