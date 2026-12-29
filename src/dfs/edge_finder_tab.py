"""The `Edge Finder` tab: pure layout from the sync's saved tables.

Nothing here reads a sheet or the network. `load_inputs` reads what `edge_finder.enrich` saved under
`data/current/edge_finder/` plus `data/current/edge.csv` and the weekly usage tables; `build_layout` turns
them into rows, groups and formatting instructions; `sheet_edge_finder.write_tab` writes them. Python writes
the tab on every sync (it is a view of the sync, not a formula tab).

**Columns (fixed across sections).** `A` **Pool** (the player's pool state and its dropdown: a formula the
bound Apps Script restores after an edit, see `sheet_pool_cells`), `B`-`E` Name, Pos, Team, Salary, `F`
**Own%** (blank until ownership publishes); `G`-`L` section-specific (six slots, named by each section's
header row); then, named in `TRAILING_HEADERS`: `M` **Do** (a verb), `N` **Why** (the one most useful fact,
about 60 characters, last so it can overflow right; the full text is the cell's note), `O` **Id** (his
DraftKings id, hidden: the Apps Script and every formula find the player by it, never by name), and `P` a
hidden group key (see below).

**Sections, top to bottom:** cash core; GPP upside; punt plays; projection disagreements; injury beneficiaries
(carries only) with the absent regulars as context; usage trends (context); matchups (context, with each
team's top players one click away); context signals (unproven). Each section opens with a title bar and a
second line, "what it is · what to do".

**Overflow and groups.** Cash core, GPP upside and punt plays write every rosterable player up to
`MAX_PER_POSITION`; the first `VISIBLE_PER_POSITION[pos]` rows show, the rest sit in a level-2 row group
(collapsed) under a header row "▸ 34 more RBs (click + to show)". Each section's body is a level-1 group. A
group's key is written in hidden column `Q` on the row above it (the section title, or
`section|position|more`), so `sheet_edge_finder` can read which groups Sam had open and shut them again
after a rewrite, even when the count in a header changes.

**Do verbs.** The static verb for each row is chosen here (`cash_verb`, `gpp_verb`, ...); the sheet turns it
into a formula that reads "In pool (Cash)" instead whenever the player is already pooled, so the override is
live.

**Short Why, full note.** Every player row carries two texts: `why` (what the cell shows, `SHORT_WHY_CHARS` at
most, number first, nothing another column on the row already shows) and `why_full` (the whole reason, kept as
the cell's note). `Layout.notes` maps a row to its note.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from dfs import calibration, signals_data, store, usage_r6
from dfs.derived import _rosterable_pool_mask
from dfs.edge_finder import (
    ABSENCES_FILE,
    BENEFICIARIES_FILE,
    MATCHUPS_FILE,
    PLAYERS_FILE,
    STATUS_FILE,
    output_dir,
)
from dfs.kickoff import format_et, parse_kickoff
from dfs.research_constants import ResearchConstantsError, signal_thresholds
from dfs.sheet_clipping import FIT_PADDING_PX, FIT_PX_PER_CHAR, estimate_px
from dfs.sheet_color_scales import BLOCK_BAD, BLOCK_DIFF, BLOCK_GOOD, BLOCK_OWN, BLOCK_SIGN
from dfs.sheet_pool_cells import POOL_OPTIONS  # noqa: F401 - re-exported for the Edge Finder writer

EDGE_FINDER_TAB = "Edge Finder"
SECTION_TOP_N = 5  # the Board's one-line summary panel
VISIBLE_PER_POSITION = {"QB": 6, "RB": 10, "WR": 12, "TE": 6, "DST": 6}
MAX_PER_POSITION = 40
DISAGREEMENT_PER_DIRECTION = 2
BENEFICIARY_CONFIRMED_N = 12
BENEFICIARY_QUESTIONABLE_N = 6
SIGNALS_PER_TOKEN = 6
TREND_ROWS_PER_POSITION = 8
R6_SIGNAL_ROWS = 8  # players listed per R6 signal in Context signals
PUNT_SALARY_WINDOW = 1000  # dollars above each position's cheapest salary on the slate (the Board's old rule)
PUNT_ROWS_PER_POSITION = 5
PRICE_GAP_ROWS = 10  # "Opportunity the price hasn't caught": the top players by PriceGap, all positions
PRICE_GAP_MIN = 0.5  # SDs of expected scoring above what his salary buys; below this the list stops
MATCHUP_PLAYERS = 3
MUTED_BELOW_GAMES = 3
CASH_CORE_MIN_CALPTS_PCT = 50.0
CASH_ADD_TOP_N = 3  # "Cash add": top 3 Hit3x% at the position AND Bust% below the position median
GPP_ADD_TOP_QUARTILE = 0.75
OWN_STAR_BOTTOM_HALF = 0.5
POSITIONS = ["QB", "RB", "WR", "TE", "DST"]
OUT_STATUSES = {"OUT", "IR", "D"}
STAR = "★"
LEVERAGE_MIN_LEV = 25  # `Lev` at or above this, with Boom% in the top half, is "GPP leverage"
LEVERAGE_ROWS_PER_POSITION = 5
CHALK_ROWS_PER_POSITION = 3
CHALK_THIRD = 1 / 3  # Bust% in the bottom third of the position -> eat; top third -> fade candidate
OWN_NOT_OUT = "Ownership not out yet; GPP leverage appears when it does."

POOL_HEADER = "Pool"
LEAD = [POOL_HEADER, "Name", "Pos", "Team", "Salary", "Own%"]  # A-F
SLOTS = 6  # G-L
TRAILING_HEADERS = ["Do", "Why", "Id"]  # M-O
KEY_INDEX = len(LEAD) + SLOTS + len(TRAILING_HEADERS)  # P, the hidden group key
# Q and R: two more hidden columns, the ids of the model's favourites in rank order (the Cash and the GPP
# list). Other tabs read them (the soft-yellow "Consider" highlight, the Board's "Model likes" list) so the
# verbs, which only Python computes, need not be recomputed in a formula. Row 1 holds the label.
FAVOURITE_CASH_INDEX, FAVOURITE_GPP_INDEX = KEY_INDEX + 1, KEY_INDEX + 2
COLUMN_COUNT = KEY_INDEX + 3
FIRST_TRAILING = len(LEAD) + SLOTS
SHORT_WHY_CHARS = 60  # what the Why cell shows; the rest is the cell's note

# Pool and Name stay frozen, so a title that runs across the A:B boundary is chopped there. Every title,
# sub-header and note row therefore keeps a SHORT label in A (it overflows into the empty B, inside the frozen
# pane) and puts the longer description in column C, which overflows right freely (Sam, 2026-10-09).
FROZEN_PX = 70 + 155  # Pool's width + the narrowest Name may be
DETAIL_INDEX = 2  # column C, the first column right of the frozen pane
DETAIL_CHARS = 135  # a description longer than this continues on the next row


def _fits_frozen(text: str, bold: bool) -> bool:
    return estimate_px(text, per_char=FIT_PX_PER_CHAR, padding=FIT_PADDING_PX, bold=bold) <= FROZEN_PX


def split_label(
    text: str, *, bold: bool = False, fallback: str | None = None, join: bool = True
) -> tuple[str, str]:
    """`(label, detail)` for a text row: the label fits the frozen A:B pane, the detail starts in column C.
    A text that fits whole stays the label (`RB  —  top 10 of 32` reads `RB · top 10 of 32`); otherwise it is
    cut at its first `  —  ` or `: ` when the head fits (always, for a title: `join=False`); otherwise
    `fallback` (e.g. "Note") labels the whole text, or a word-boundary cut of it does."""
    joined = text.replace("  —  ", " · ")
    if join and _fits_frozen(joined, bold):
        return joined, ""
    for separator in ("  —  ", ": "):
        head, found, tail = text.partition(separator)
        if found and _fits_frozen(head, bold):
            return head, tail
    if fallback is not None:
        return fallback, text
    cut = text
    while cut and not _fits_frozen(cut + "…", bold):
        cut = cut.rsplit(" ", 1)[0] if " " in cut else cut[:-1]
    return cut + "…", text


def detail_lines(text: str, limit: int = DETAIL_CHARS) -> list[str]:
    """`text` as lines of at most `limit` characters, broken at the last sentence end, `; ` or `  ·  ` that
    leaves a reasonable first line, else at a space. A `·` separator is dropped, a full stop or `;` stays."""
    text = text.strip()
    lines: list[str] = []
    while len(text) > limit:
        window = text[: limit + 2]
        best = None  # (first line ends at, rest starts at)
        for separator, keep in ((". ", 1), ("; ", 1), ("  ·  ", 0), (" · ", 0)):
            at = window.rfind(separator)
            if at > limit // 3 and (best is None or at > best[0]):
                best = (at + keep, at + len(separator))
        if best is None:
            at = window[:limit].rfind(" ")
            best = (at, at + 1) if at > 0 else (limit, limit)
        lines.append(text[: best[0]].strip())
        text = text[best[1] :].strip()
    return [*lines, text] if text else lines


def column_letter(index: int) -> str:
    return chr(ord("A") + index)


def _lead_letter(header: str) -> str:
    return column_letter(LEAD.index(header))


def _trailing_letter(header: str) -> str:
    return column_letter(FIRST_TRAILING + TRAILING_HEADERS.index(header))


POOL_COL = _lead_letter(POOL_HEADER)
NAME_COL = _lead_letter("Name")
OWN_COL = _lead_letter("Own%")
EDGE_COL = column_letter(FIRST_TRAILING - 1)  # the chips: always the last of the six slots
DO_COL = _trailing_letter("Do")
WHY_COL = _trailing_letter("Why")
ID_COL = _trailing_letter("Id")
KEY_COL = column_letter(KEY_INDEX)
FAVOURITE_CASH_COL = column_letter(FAVOURITE_CASH_INDEX)
FAVOURITE_GPP_COL = column_letter(FAVOURITE_GPP_INDEX)
LAST_COLUMN = column_letter(COLUMN_COUNT - 1)
LAST_VISIBLE_COL = WHY_COL  # Id, the group key and the two favourites lists are hidden
FAVOURITE_CASH_LABEL, FAVOURITE_GPP_LABEL = "Cash favourites (Id)", "GPP favourites (Id)"
CONSIDER_VERBS = ("Cash add", "GPP add", "GPP leverage")  # a Do that starts with one of these is "Consider"

# The Top plays section (Week 6): the model's best plays at a glance, stacked Cash then GPP (the two would not
# fit side by side: every column is shared with the sections below). Up to this many rows per position.
NEXT_UP_VERB = "Next up"  # a Top plays Cash row the model does not pick: filler, best Hit3x% remaining
TOP_CASH_PER_POSITION = {"QB": 3, "RB": 5, "WR": 6, "TE": 3, "DST": 3}
TOP_GPP_PER_POSITION = {"QB": 3, "RB": 4, "WR": 6, "TE": 3, "DST": 3}
TOP_CASH_COLUMNS = ["CalPts", "Hit3x%", "Edge"]
TOP_GPP_COLUMNS = ["CalPts", "Boom%", "Bust%", "Lev", "Edge"]
CASH_COLUMNS = ["CalPts", "Hit3x%", "Bust%", "ProjPts", "Floor", "Edge"]
GPP_COLUMNS = ["CalPts", "Boom%", "Bust%", "Lev", "ValAdj", "Edge"]  # Bust% took CeilM's slot (Sam)
LEVERAGE_COLUMNS = ["CalPts", "Boom%", "Bust%", "Lev", "ValAdj", "Edge"]
CHALK_COLUMNS = ["CalPts", "Boom%", "Bust%", "ProjPts", "ValAdj", "Edge"]
PUNT_COLUMNS = ["CalPts", "ValAdj", "Hit3x%", "Boom%", "Floor", "Edge"]
PRICE_GAP_COLUMNS = ["CalPts", "PriceGap", "xFP/$", "TPRR~", "xFP trend", "Edge"]
# number formats the usage-per-dollar columns need (pattern, Sheets type), chosen by header name
PRICE_GAP_FORMATS = {
    "PriceGap": ("+0.0;-0.0;0.0", "NUMBER"),
    "xFP trend": ("+0.0;-0.0;0.0", "NUMBER"),
    "xFP/$": ("0.00", "NUMBER"),
    "TPRR~": ("0%", "PERCENT"),
}
DISAGREE_COLUMNS = ["TFFB", "Sleeper", "FantPros", "CalPts", "Diff", "Edge"]
BENEFICIARY_COLUMNS = ["CalPts", "+Car/G", "+xFP/G", "Method", "Priced?", "Edge"]
ABSENCE_COLUMNS = ["Role", "Tgt/G", "Car/G", "Missed"]
TREND_HEADERS = ["Metric", "Last 3", "Earlier", "Change", "Trend"]
# A team row reads Matchup | Pos | Grade | Players (B-E; the players' names are one left-aligned cell that
# overflows right). The player rows nested under it have their own small header row, the standard player
# columns, so their Salary / Own% / CalPts ... carry the sheet-wide formats and colours.
MATCHUP_LEAD = ["", "Matchup", "Pos", "Grade", "Players", ""]
MATCHUP_COLUMNS = ["CalPts", "Hit3x%", "Boom%", "Bust%"]  # the nested player rows' number columns
# The slot columns are 64-72 px wide, so a value shown in one is short; the Why's note has the full words.
METHOD_SHORT = {"with-or-without": "w/wo", "measured table": "table"}
TREND_METRIC_SHORT = {"Air-yards share": "AY share"}
SIGNAL_COLUMNS = ["Token", "xFP/G", "DK/G L3"]
R6_SIGNAL_COLUMNS = ["Read", "CalPts", "ProjPts"]

MEANINGS = {
    "TOP PLAYS": (
        "The GPP view: the best plays by Hit3x% (cash) and Boom% (GPP), the source of the GPP darts. Not "
        "proven better than your own pool. The pool list is the Week page's \"data likes\" (the Board's "
        "Model likes shows it too).  ·  Do: pool the 'GPP add' and 'GPP leverage' rows you want. A grey "
        "row is a 'Next up' (filler, not a pick) or thin evidence (under 3 games, or a '?' Proj chip)."
    ),
    "CASH CORE": (
        "Players most likely to score 3× their salary, the pace that usually cashes.  ·  Do: pool the "
        "'Cash add' rows for cash lineups; 'Cash option' rows are the next tier."
    ),
    "GPP UPSIDE": (
        "Players with the best chance to score 4× their salary, the pace that wins tournaments.  ·  Do: pool "
        f"the 'GPP add' and 'GPP leverage' rows for tournaments. {STAR} marks a top-quartile Boom% that is "
        "also owned below his position's median (once ownership is out)."
    ),
    "LEVERAGE PLAYS": (
        "The best Boom% against ownership: Lev is his Boom% rank minus his Own% rank among his position's "
        "players (+35 = far more upside than ownership).  ·  Do: pool 'GPP leverage' rows for tournaments; "
        "ownership is a large-field projection, so it is directional for small fields."
    ),
    "CHALK TO FADE OR EAT": (
        "The 3 highest-owned players at each position.  ·  Do: 'Chalk: eat' when his bust odds are in the "
        "bottom third of his position (safe to roster), 'Chalk: fade candidate' when they are in the top "
        "third."
    ),
    "PUNT PLAYS": (
        "The best value within $1,000 of each position's cheapest salary on the slate.  ·  Do: pick one to "
        "free up salary for your stars; the top row at a position is the best punt."
    ),
    "PRICE GAP": (
        "Players whose role (expected fantasy points from his targets and touches this season) is bigger "
        "than his salary usually buys at his position. PriceGap is in standard deviations; TPRR~ is a proxy "
        "for targets per route.  ·  Do: a price check, not a pick: look at the player, then pool him if the "
        "projection agrees. Context only; Model Check scores it against CalPts."
    ),
    "PROJECTION DISAGREEMENTS": (
        "Where our corrected projection (CalPts) differs most from TFFB's, which most of the field uses.  ·  "
        "Do: look closer at 'Look closer ▲' (we are higher), be careful with 'Caution ▼' (we are lower); "
        "Why splits the gap."
    ),
    "INJURY BENEFICIARIES": (
        "Backs who inherit carries when a regular back is out.  ·  Do: 'Bump ▲' = confirmed out, a pool "
        "candidate. A questionable back's beneficiaries are not listed (not proven)."
    ),
    "USAGE TRENDS": (
        "Players whose usage over the last 3 games moved beyond normal week-to-week noise (context only, "
        "no chips).  ·  Do: 'Watch' rising or falling roles; the Why line says what moved."
    ),
    "MATCHUPS (CONTEXT)": (
        "How soft or tough each offense's matchup is, softest first; the 4 toughest are graded Tough (the "
        "softest-8 grade was removed: not proven). Context only, it moves no projection.  ·  Do: open a "
        "team (click +) to see its top players and set their Pool."
    ),
    "CONTEXT SIGNALS": (
        "FADE↓ (TEs), USAGE↑ and USAGE↓ (RBs): unproven chips.  ·  Do: use them as a tiebreaker at most; "
        "Model Check tracks every one."
    ),
}


@dataclass
class R6View:
    """The sheet's view of R6 (`usage_r6`): the 12 chip definitions, who they fire for (rosterable pool only),
    the trend arrows, and how many pool players are too new for an arrow."""

    chips: dict[str, usage_r6.Chip]
    signals: dict[str, usage_r6.PlayerSignal]  # gsis id -> what fired for him
    trends: pd.DataFrame  # `usage_r6.compute_trends`
    min_games: int
    short_games: int = 0  # pool players with fewer than `min_games` earlier games: no arrow for them


@dataclass
class Inputs:
    """What the tab is built from. `edge` is the enriched edge frame (`data/current/edge.csv`); `players` the
    signals table (`Games`, `DkG`, `GsisId`, ...); the rest are the sync's saved tables. `r6` is the
    `R6View` (the R6 usage arrows and the 12 `Proj` signals; None when its data is not available);
    `history` maps a position to the typical best Hit3x% of earlier weeks."""

    edge: pd.DataFrame
    players: pd.DataFrame
    beneficiaries: pd.DataFrame
    matchups: pd.DataFrame
    status: dict
    absences: pd.DataFrame = field(default_factory=pd.DataFrame)
    calibration: calibration.Calibration | None = None
    r6: R6View | None = None
    history: dict[str, tuple[float, int]] = field(default_factory=dict)
    # The page's "data likes" list as DraftKings ids, Cash (Cash and Both) then GPP (`week_likes.sheet_ids`)
    likes: tuple[list[str], list[str]] = field(default_factory=lambda: ([], []))
    price_gap_record: str = ""  # Model Check's one-line record of the PRICE GAP signal (blank until saved)


@dataclass
class Group:
    """A row group to create: `first`..`last` (1-based), `depth` 1 (a section) or 2 (an overflow or a team),
    its `key` (written in hidden column Q on the row above) and whether it starts collapsed."""

    first: int
    last: int
    depth: int
    key: str
    collapsed: bool


@dataclass
class Layout:
    """Rows (1-based numbers resolved) plus what the writer must format."""

    rows: list[list]
    title_row: int = 1
    section_rows: list[int] = field(default_factory=list)
    meaning_rows: list[int] = field(default_factory=list)
    subheader_rows: list[int] = field(default_factory=list)
    verdict_rows: list[int] = field(default_factory=list)
    header_rows: list[int] = field(default_factory=list)
    inner_header_rows: list[int] = field(default_factory=list)  # a small header inside a group (matchups)
    # The section's header, repeated at the top of every position block after the first, in the same dark
    # style but smaller: Sheets freezes rows only at the top of the tab, so this keeps labels near numbers.
    repeat_header_rows: list[int] = field(default_factory=list)
    # A player row that starts a new position inside one table (Top plays): a new colour block begins there.
    break_rows: list[int] = field(default_factory=list)
    favourites_cash: list = field(default_factory=list)  # the model's Cash favourites, ids in rank order
    favourites_gpp: list = field(default_factory=list)  # the GPP favourites, ids in rank order
    note_rows: list[int] = field(default_factory=list)
    overflow_rows: list[int] = field(default_factory=list)
    team_rows: list[int] = field(default_factory=list)
    muted_rows: list[int] = field(default_factory=list)  # static muting (thin sample, questionable, unproven)
    player_rows: list[int] = field(default_factory=list)  # rows with a Pool control and an Id
    notes: dict[int, str] = field(default_factory=dict)  # player row -> the full Why, kept as the cell's note
    status_rows: list[int] = field(default_factory=list)
    groups: list[Group] = field(default_factory=list)
    all_links: dict[int, str] = field(default_factory=dict)  # section row -> EdgeRaw filter view title
    percent_cells: list[str] = field(default_factory=list)
    own_cells: list[str] = field(default_factory=list)  # Own% ranges (a fraction shown as a percent)
    lev_cells: list[str] = field(default_factory=list)  # Lev ranges (a signed whole number)
    # (cell, pattern, type): a number format chosen per ROW (usage trends mix percents and per-game numbers)
    cell_formats: list[tuple[str, str, str]] = field(default_factory=list)
    # (range, pattern, type): a number format for a whole column run, chosen by header name (PRICE GAP)
    range_formats: list[tuple[str, str, str]] = field(default_factory=list)
    money_cells: list[str] = field(default_factory=list)
    point_cells: list[str] = field(default_factory=list)
    chip_ranges: list[str] = field(default_factory=list)  # `Edge` / token cells
    # (kind, column letter, first row, last row): one colour scale per number column per position block
    # (`_mark_colours`; kinds are the `COLOUR_*` constants).
    colour_blocks: list[tuple[str, str, int, int]] = field(default_factory=list)


# ---------------------------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------------------------


def _read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path) if path.exists() else pd.DataFrame()


def load_r6(edge: pd.DataFrame, players: pd.DataFrame) -> R6View | None:
    """The R6 view for the slate, from the features the sync saved (`usage_r6.SAVED_FILE`) and the research
    files (`usage_signals.json`, `trend_bands.json`). None when either is missing: the tab then says so."""
    path = output_dir() / usage_r6.SAVED_FILE
    if not path.exists() or "GsisId" not in players.columns:
        return None
    try:
        features = pd.read_csv(path)
        chips = usage_r6.load_chips()
        bands = usage_r6.load_trend_bands()
        min_games = usage_r6.min_earlier_games()
    except (OSError, ValueError, ResearchConstantsError):
        return None
    pool_ids = edge.loc[rosterable(edge), "Id"]
    pool = set(players.loc[players["Id"].isin(pool_ids), "GsisId"].dropna())
    in_pool = features[features["gsis_id"].isin(pool)]
    return R6View(
        chips={c.id: c for c in chips},
        signals=usage_r6.slate_signals(features, chips, pool),
        trends=usage_r6.compute_trends(features, bands, min_games=min_games, population=pool),
        min_games=min_games,
        short_games=int((in_pool["earlier_games"] < min_games).sum()),
    )


def typical_best_hit3x(season: int, before_week: int) -> dict[str, tuple[float, int]]:
    """Per position: the median across earlier weeks of that week's best cash-core `Hit3x%`, and how many
    weeks it rests on. A week is read the way Sam saw it: the last saved signals archive taken before each
    player's own kickoff. Empty with no earlier week (the verdict line is then skipped, never invented)."""
    best: dict[str, list[float]] = {p: [] for p in POSITIONS}
    for week in range(1, before_week):
        rows = signals_data.select_archive_rows(signals_data.load_archives(season, week), None)
        if rows.empty or "Hit3x%" not in rows.columns:
            continue
        pool = rows[rosterable(rows)]
        for position in POSITIONS:
            part = pool[pool["Position"] == position]
            calpts = pd.to_numeric(part["CalPts"], errors="coerce")
            part = part[calpts >= calpts[calpts != 0].median()]  # 0 = not playing: no part of the median
            top = pd.to_numeric(part["Hit3x%"], errors="coerce").max()
            if pd.notna(top):
                best[position].append(float(top))
    return {p: (float(np.median(v)), len(v)) for p, v in best.items() if v}


def load_inputs(*, scored: pd.DataFrame | None = None, season: int | None = None) -> Inputs | None:
    """The saved sync outputs, or None when no sync has produced them yet. `scored` (every scored table) lets
    the disagreement reasons quote the calibration's own biases."""
    edge = _read(store.current_dir() / "edge.csv")
    players = _read(output_dir() / PLAYERS_FILE)
    if edge.empty or players.empty:
        return None
    status = {}
    status_path = output_dir() / STATUS_FILE
    if status_path.exists():
        status = json.loads(status_path.read_text())
    fitted = None
    if scored is not None and not scored.empty and status.get("week"):
        residual_signals = calibration.configured_residual()  # the step's offsets, so a hover can name them
        if residual_signals:
            from dfs import results_signals

            scored = results_signals.attach_signal_flags(scored, int(season or status.get("season")))
        fitted = calibration.fit(
            scored,
            before_week=int(status["week"]),
            season=season or status.get("season"),
            shadow=calibration.configured_shadow(),
            residual_signals=residual_signals,
        )
    history = {}
    if status.get("week") and (season or status.get("season")):
        history = typical_best_hit3x(int(season or status["season"]), int(status["week"]))
    return Inputs(
        price_gap_record=_price_gap_record(season or status.get("season")),
        edge=edge,
        players=players,
        beneficiaries=_read(output_dir() / BENEFICIARIES_FILE),
        matchups=_read(output_dir() / MATCHUPS_FILE),
        absences=_read(output_dir() / ABSENCES_FILE),
        status=status,
        calibration=fitted,
        r6=load_r6(edge, players),
        history=history,
        likes=_likes_ids(status.get("season"), status.get("week")),
    )


def _likes_ids(season, week) -> tuple[list[str], list[str]]:  # noqa: ANN001
    """The page's one "data likes" list (`week_likes`) as the two id lists the sheet Board reads, from the
    same edge.csv and the same real cash core the page uses; empty (with a warning) when it cannot be made."""
    from dfs import week_board, week_inputs, week_likes

    try:
        rows = week_inputs.load_edge_file(store.current_dir() / "edge.csv") or []
        built = week_inputs.load_input("cash_core", season, week) if season and week else None
        core = {str(c.get("name")) for c in (built or {}).get("core") or [] if not c.get("faded")}
        board = week_board.board_of(rows, {}, core)
        return week_likes.sheet_ids(week_likes.data_likes(board, rows, {}))
    except Exception as err:  # noqa: BLE001 - a sync side effect: warn, the tab still writes
        import warnings

        warnings.warn(f"the Board's model likes list was not written: {err}", stacklevel=2)
        return [], []


def _price_gap_record(season) -> str:  # noqa: ANN001
    """The PRICE GAP line from Model Check's saved opportunity report ("" until `results update` saves it)."""
    from dfs import results_signals, results_update

    if not season:
        return ""
    try:
        table = pd.read_csv(results_update.opportunity_table_path(int(season)))
    except (OSError, ValueError):
        return ""
    return results_signals.price_gap_record_line(table)


# ---------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------


_PERCENT_TEXT = re.compile(r"^[\d.]+%$")


def _clean(value):
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return ""
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, str) and (value.startswith(("=", "+", "-", "@")) or _PERCENT_TEXT.match(value)):
        return "'" + value  # kept as text: "79%" would otherwise become the number 0.79
    return value


def available(edge: pd.DataFrame) -> pd.Series:
    """True where DraftKings does not list him OUT, IR or doubtful."""
    return ~edge["Avail"].fillna("").astype(str).str.upper().isin(OUT_STATUSES)


def rosterable(edge: pd.DataFrame) -> pd.Series:
    return _rosterable_pool_mask(pd.to_numeric(edge["ProjPts"], errors="coerce"), edge["Position"])


def with_games(edge: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """The edge frame with `Games`, `DkG`, `TdExcess` and `UsageN` from the signals table, by `Id`."""
    cols = [c for c in ("Id", "Games", "DkG", "TdExcess", "UsageN", "GsisId") if c in players.columns]
    return edge.merge(players[cols].drop_duplicates("Id"), on="Id", how="left")


def _is_thin(games) -> bool:
    return bool(pd.notna(games) and games < MUTED_BELOW_GAMES)


def _thin_note(games) -> str:
    return f"only {int(games)} game{'s' if int(games) != 1 else ''} of data" if _is_thin(games) else ""


def _join(*parts: str) -> str:
    return "; ".join(p for p in parts if p)


def _plural(position: str) -> str:
    return "DSTs" if position == "DST" else f"{position}s"


def money(value) -> str:
    return f"${value:,.0f}"


def _k(value) -> str:
    return f"${value / 1000:.1f}k"


def existing_chip_reasons(edge_text: object) -> str:
    """Why the older unproven chips (FADE↓ for TEs, USAGE↑ / USAGE↓ for RBs) are on a player, in words, read
    from the research thresholds. Shown beside an R6 reason when both apply, so there is one Why, never two
    contradictory stories."""
    tokens = usage_r6.edge_tokens(edge_text)
    try:
        s = signal_thresholds()
    except ResearchConstantsError:
        return ""
    parts = []
    if "FADE↓" in tokens:
        parts.append(f"FADE↓: last-3 DK points a game at least {s.fade_gap_points:g} above expected")
    if "USAGE↑" in tokens:
        parts.append(f"USAGE↑: carry share up {s.usage_up:.0%}+ over the last 2 games")
    if "USAGE↓" in tokens:
        parts.append(f"USAGE↓: carry share down {s.usage_down:.0%}+ over the last 2 games")
    return "; ".join(parts)


class _Builder:
    def __init__(self, r6: R6View | None = None, fitted=None) -> None:  # noqa: ANN001
        self.r6 = r6
        self.fitted = fitted  # for `gap_short`
        self.price_gap_record = ""  # the PRICE GAP block's track-record line
        self.layout = Layout(rows=[])
        self._section: tuple[str, int] | None = None
        self._open: tuple[str, int] | None = None  # (key, header row) of an open depth-2 group
        self._edge_last = False  # the current header's last slot is `Edge`: it sits in the final slot column
        self._header_names: list = []  # the current section's column header, repeated per position block
        self._position_blocks = 0  # position blocks started in the current section

    @property
    def next_row(self) -> int:
        return len(self.layout.rows) + 1

    @property
    def last_row(self) -> int:
        return len(self.layout.rows)

    def add(self, values: list) -> int:
        cleaned = [_clean(v) for v in values]
        self.layout.rows.append(cleaned + [""] * (COLUMN_COUNT - len(cleaned)))
        return len(self.layout.rows)

    def blank(self) -> None:
        self.add([])

    def set_key(self, row: int, key: str) -> None:
        self.layout.rows[row - 1][KEY_INDEX] = key

    # ---- sections ------------------------------------------------------------------------
    def text_row(
        self,
        text: str,
        kind: list[int] | None,
        *,
        bold: bool = False,
        label: str | None = None,
        detail: str | None = None,
        fallback: str | None = None,
        join: bool = True,
    ) -> int:
        """A row of text: a short label in A and the description from column C (see `split_label`). A long
        description continues on following rows (same kind, no label). Returns the first row."""
        lab, det = (
            (label, detail or "")
            if label is not None
            else split_label(text, bold=bold, fallback=fallback, join=join)
        )
        lines = detail_lines(det) or [""]
        first = 0
        for i, line in enumerate(lines):
            cells = [lab if i == 0 else "", "", line]
            row = self.add(cells)
            if i == 0:
                first = row
            if kind is not None:
                kind.append(row)
        return first

    # ---- sections ------------------------------------------------------------------------
    def begin_section(self, title: str, *, link: str | None = None) -> None:
        """Blank row, the title bar, and the "what it is" and "what to do" lines. The section's body
        (everything until `end_section`) becomes a level-1 group whose toggle sits on the last of those."""
        short = title.split("  ")[0]
        self.blank()
        row = self.text_row(title, self.layout.section_rows, bold=True, join=False)
        if link:
            self.layout.all_links[row] = link
        what, _, do = MEANINGS[short].partition("  ·  ")
        self.text_row(what, self.layout.meaning_rows, label="What it is", detail=what)
        if do:
            do = do.removeprefix("Do: ")
            self.text_row(do, self.layout.meaning_rows, label="Do", detail=do)
        self._section = (short, self.last_row)
        self._position_blocks = 0

    @property
    def section_key(self) -> str:
        return self._section[0]

    def end_section(self) -> None:
        key, meaning = self._section
        if self.last_row > meaning:
            self.layout.groups.append(Group(meaning + 1, self.last_row, 1, key, False))
            self.set_key(meaning, key)
        self._section = None

    def sub(self, title: str, *, label: str | None = None, detail: str | None = None) -> int:
        return self.text_row(title, self.layout.subheader_rows, bold=True, label=label, detail=detail)

    def verdict(self, text: str) -> None:
        self.text_row(text, self.layout.verdict_rows, fallback="Verdict")

    def note(self, text: str, *, label: str | None = None) -> None:
        self.text_row(text, self.layout.note_rows, label=label, fallback="Note")

    def header(self, slots: list[str], *, lead: list[str] | None = None) -> int:
        """A column-header row. A section whose last slot is `Edge` (the chips) always shows it in the same,
        final slot column, with any unused slots blank before it, so the chips line up down the whole tab."""
        self._edge_last = bool(slots) and slots[-1] == "Edge"
        slots = self._edge_to_the_end(slots)
        names = [*(lead or LEAD), *slots, *TRAILING_HEADERS]
        row = self.add(names)
        self.layout.header_rows.append(row)
        self._header_names = names
        return row

    def position_header(self) -> None:
        """Called under each position block's title: every block after the section's first repeats the
        section's column header (`repeat_header_rows`), so the labels are never far above the numbers."""
        if self._position_blocks > 0:
            self.layout.repeat_header_rows.append(self.add(list(self._header_names)))
        self._position_blocks += 1

    def inner_header(self, slots: list[str]) -> int:
        """A small header row for the player rows of the group being built: the standard player columns
        (`LEAD`), then `slots`, Do, Why, Id. It is first in the group, so it folds away with it, and it names
        the columns the number formats and colours key off."""
        row = self.add([*LEAD, *self._edge_to_the_end(slots), *TRAILING_HEADERS])
        self.layout.inner_header_rows.append(row)
        return row

    # ---- groups ------------------------------------------------------------------------------
    def open_group(self, header_text: str, key: str, *, team: bool = False) -> int:
        """A header row (the toggle sits on it) whose following rows form a collapsed level-2 group. Its text
        starts in the Name column, under the section's names, not in the narrow Pool column."""
        row = self.add(["", header_text])
        (self.layout.team_rows if team else self.layout.overflow_rows).append(row)
        self._open = (key, row)
        self.set_key(row, key)
        return row

    def folded(self, part: pd.DataFrame, visible: int, noun: str, key: str):
        """Yield `part`'s rows; those past the first `visible` sit in a collapsed "▸ N more <noun>" group
        (opened and closed here), the same fold the position blocks use, so no capped list hides players."""
        total = len(part)
        for index, (_, r) in enumerate(part.iterrows()):
            if index == visible:
                self.open_group(
                    f"▸ {total - visible} more {noun} (click + to show)", f"{self.section_key}|{key}|more"
                )
            yield r
        if total > visible:
            self.close_group()

    def close_group(self) -> None:
        key, row = self._open
        if self.last_row > row:
            self.layout.groups.append(Group(row + 1, self.last_row, 2, key, True))
        self._open = None

    # ---- rows ----------------------------------------------------------------------------------
    def r6_text(self, gsis, edge_text: object, why: str, verb: str) -> tuple[str, str, bool, str]:
        """Add the R6 signals behind a player to a row's `Why` and `Do`: every signal that fired in plain
        words (with the reason of an older chip beside it when one overlaps), and the chip beside the verb
        (`verb_with_proj`: one verb per row). Returns (why, verb, muted, short): a chip on weaker evidence
        only mutes; `short` is the signal in a few words for the shown Why."""
        sig = self.r6.signals.get(gsis) if self.r6 is not None and isinstance(gsis, str) else None
        if sig is None:
            return why, verb, False, ""
        why = _join(why, usage_r6.signal_why(sig, self.r6.chips), existing_chip_reasons(edge_text))
        verb = verb_with_proj(verb, sig.chip)
        return why, verb, usage_r6.weaker_only(sig, self.r6.chips), usage_r6.signal_short(sig, self.r6.chips)

    def _edge_to_the_end(self, slots: list) -> list:
        """`slots` padded to `SLOTS`, with the Edge value last when the section's header ends in `Edge`."""
        slots = list(slots)
        if self._edge_last and slots:
            return [*slots[:-1], *[""] * (SLOTS - len(slots)), slots[-1]]
        return [*slots, *[""] * (SLOTS - len(slots))]

    def player_row(
        self,
        lead: list,
        slots: list,
        *,
        why: str,
        verb: str,
        pid,
        short: str | None = None,
        muted: bool = False,
        gsis=None,
        edge="",
    ) -> int:
        """One player row: Pool (filled by the writer), `lead` (Name, Pos, Team, Salary, Own%), the section's
        `slots`, Do, Why, Id. `why` is the whole reason (the cell's note); `short` is what the cell shows (the
        whole reason cut to `SHORT_WHY_CHARS` when not given)."""
        why, verb, weak, signal = self.r6_text(gsis, edge, why, verb)
        muted = muted or weak
        slots = self._edge_to_the_end(slots)
        base = short if short is not None else short_why(why)
        shown = short_why(_short(base, signal)) if signal else short_why(base)
        row = self.add(["", *lead, *slots, verb, shown, pid])
        self.layout.player_rows.append(row)
        self.layout.notes[row] = why
        if muted:
            self.layout.muted_rows.append(row)
        return row


def short_why(text: str, limit: int = SHORT_WHY_CHARS) -> str:
    """The cell's version of a reason: its first clause (up to the first `;` or `. `), cut at a word boundary
    to `limit` characters with an ellipsis. Specific rows pass their own short text instead."""
    text = (text or "").strip()
    cut = min((i for i in (text.find("; "), text.find(". ")) if i > 0), default=len(text))
    text = text[:cut]
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(",:·-") + "…"


def on_slate(beneficiaries: pd.DataFrame, by_gsis: pd.DataFrame) -> pd.DataFrame:
    """Only beneficiaries DraftKings lists this week (a back with no salary is no option)."""
    if beneficiaries is None or beneficiaries.empty or by_gsis.empty:
        return beneficiaries.iloc[0:0] if beneficiaries is not None else pd.DataFrame()
    return beneficiaries[beneficiaries["GsisId"].isin(by_gsis.index)]


# ---------------------------------------------------------------------------------------------
# Status lines
# ---------------------------------------------------------------------------------------------


def _snapshot_et(stamp: str) -> str:
    try:
        return format_et(datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC))
    except ValueError:
        return "unknown"


def _injury_phrase(info: dict | None) -> str:
    if not info:
        return "from DraftKings' Avail (no injury report recorded)"
    if int(info.get("with_status") or 0) == 0:
        return "practice reports only until Friday"
    return "final statuses are in"


def _injury_report_line(info: dict | None) -> str:
    """Where the injury statuses came from and how complete that source was when fetched. A report with no
    final statuses yet is a timing fact (teams publish them Friday), not a fault."""
    if not info:
        return "Not recorded for this sync (statuses come from DraftKings' Avail)."
    fetched = str(info.get("fetched") or "")
    try:
        when = format_et(datetime.fromisoformat(fetched.replace("Z", "+00:00")))
    except ValueError:
        when = "unknown time"
    rows, with_status = int(info.get("rows") or 0), int(info.get("with_status") or 0)
    text = (
        f"nflverse Week {info.get('week', '?')} release: {rows} rows, {with_status} with a final status, "
        f"fetched {when}."
    )
    if with_status == 0:
        text += " Outs are DraftKings' Avail until Friday."
    return text


def _status_lines(inputs: Inputs, published: bool = True) -> list[tuple[str, str]]:
    """`(label, text)` for each status row: the label sits in the frozen pane, the text starts in column C."""
    s = inputs.status
    weeks = s.get("calpts_weeks") or []
    trained = f"Weeks {min(weeks)}–{max(weeks)}" if weeks else "no earlier weeks (CalPts = AggPts)"
    sources = ", ".join(s.get("calpts_sources", []))
    first_kick = ""
    if "GameStart" in inputs.edge.columns:
        starts = [parse_kickoff(v) for v in inputs.edge["GameStart"].dropna().unique()]
        starts = [x for x in starts if x is not None]
        if starts:
            first_kick = f" First kickoff {format_et(min(starts))}."
    return [
        (
            "Data",
            f"Stats through Week {s.get('stats_through_week', '?')} · "
            f"Injuries: {_injury_phrase(s.get('injury_report'))} · "
            f"Projections updated {_snapshot_et(str(s.get('projection_snapshot') or ''))}",
        ),
        ("Injury report", _injury_report_line(s.get("injury_report"))),
        (
            "CalPts",
            f"trained on {trained} ({sources}). The context columns are unproven; Model Check tracks each.",
        ),
        ("Final sync", f"Run the final `dfs sync --live` about 90 minutes before kickoff.{first_kick}"),
        *([] if published else [("Ownership", OWN_NOT_OUT)]),
    ]


# ---------------------------------------------------------------------------------------------
# Pools, verbs and verdicts
# ---------------------------------------------------------------------------------------------


def cash_core(edge: pd.DataFrame, position: str) -> pd.DataFrame:
    """Rosterable, available players at a position by `Hit3x%`, among those whose `CalPts` is at least the
    position's median (CalPts%ile >= 50). Every one of them, best first; the sheet shows the top few."""
    part = edge[(edge["Position"] == position) & available(edge) & rosterable(edge)]
    part = part[(pd.to_numeric(part["CalPts%ile"], errors="coerce") >= CASH_CORE_MIN_CALPTS_PCT)]
    part = part[pd.to_numeric(part["Hit3x%"], errors="coerce").notna()]
    return part.sort_values("Hit3x%", ascending=False)


def gpp_upside(edge: pd.DataFrame, position: str) -> pd.DataFrame:
    part = edge[(edge["Position"] == position) & available(edge) & rosterable(edge)]
    part = part[pd.to_numeric(part["Boom%"], errors="coerce").notna()]
    return part.sort_values("Boom%", ascending=False)


def disagreements(edge: pd.DataFrame, position: str, direction: str) -> pd.DataFrame:
    """Largest CalPts - ProjPts at a position among rosterable, available players with a TFFB projection:
    `up` = the model is higher than TFFB, `down` = lower."""
    mask = (edge["Position"] == position) & available(edge) & rosterable(edge)
    part = edge[mask].copy()
    part["Diff"] = pd.to_numeric(part["CalPts"], errors="coerce") - pd.to_numeric(
        part["ProjPts"], errors="coerce"
    )
    part = part[part["Diff"].notna() & (pd.to_numeric(part["ProjPts"], errors="coerce") > 0)]
    return part.sort_values("Diff", ascending=(direction == "down"))


def punt_plays(edge: pd.DataFrame, position: str) -> tuple[pd.DataFrame, float | None]:
    """Rosterable, available players within `PUNT_SALARY_WINDOW` of the position's cheapest salary on the
    slate (the floor counts every listing, as DraftKings' own price floor does), best `ValAdj` first. Returns
    the players and the floor. The Board's old Punt finder, ported."""
    at = edge[edge["Position"] == position]
    salary = pd.to_numeric(at["Salary"], errors="coerce")
    if salary.dropna().empty:
        return at.iloc[0:0], None
    floor = float(salary.min())
    part = edge[(edge["Position"] == position) & available(edge) & rosterable(edge)]
    part = part[pd.to_numeric(part["Salary"], errors="coerce") <= floor + PUNT_SALARY_WINDOW]
    part = part[pd.to_numeric(part["ValAdj"], errors="coerce").notna()]
    return part.sort_values("ValAdj", ascending=False), floor


def _and(names: tuple[str, ...]) -> str:
    return " and ".join(names)


def disagreement_reason(row: pd.Series, fitted: calibration.Calibration | None) -> str:
    """Why CalPts differs from ProjPts, split into two parts that add up to the gap: what the measured bias
    for his position and salary contributes (the amount actually applied, after shrinking for a small sample)
    and what the other sources contribute by disagreeing with TFFB. A source he lacks is named."""
    why = calibration.explain_gap(row, fitted)
    if why is None:
        return "sources disagree with TFFB"
    parts = []
    if abs(why.bias) >= 0.05:
        thin = "; shrunk, small sample" if 0 < why.n < calibration.CAL_SHRINK_K else ""
        parts.append(f"{why.bias:+.1f} from TFFB's measured bias on {why.cell} (n={why.n}{thin})")
    for label, points in why.residual_reasons:
        parts.append(f"{points:+.1f} {label}")
    if abs(why.sources) >= 0.05:
        side = "higher" if why.higher and not why.lower else "lower"
        names = why.higher if side == "higher" else why.lower
        if names and not (why.higher and why.lower):
            verb = f"{_and(names)} both project {side}" if len(names) > 1 else f"{names[0]} projects {side}"
        else:
            verb = "the other sources differ from TFFB"
        parts.append(f"{why.sources:+.1f} because {verb}")
    if why.missing:
        parts.append(f"no {_and(why.missing)} projection for him")
    return "; ".join(parts) if parts else "sources agree with TFFB"


def disagreement_short(row: pd.Series, fitted: calibration.Calibration | None) -> str:
    """The two parts of the gap in one line: `-1.2 other sources, +0.4 bias`. The whole reason is the note."""
    why = calibration.explain_gap(row, fitted)
    if why is None:
        return "sources disagree with TFFB"
    parts = []
    if abs(why.sources) >= 0.05:
        parts.append(f"{why.sources:+.1f} other sources")
    if abs(why.bias) >= 0.05:
        parts.append(f"{why.bias:+.1f} bias")
    parts += [f"{points:+.1f} {label}" for label, points in why.residual_reasons]
    return ", ".join(parts) or "sources agree with TFFB"


def verb_with_proj(verb: str, chip: str | None) -> str:
    """One verb per row, with the R6 chip beside it, never a second instruction. A `Proj ▼` DOWNGRADES a
    `Cash add` to `Cash option (Proj ▼)` (a fade signal cannot sit beside "add"); a `Proj ▲` never upgrades
    anything, it only shows beside the verb (`Cash option (Proj ▲)`). A blank verb has no chip."""
    if not verb or chip not in (usage_r6.PROJ_DOWN, usage_r6.PROJ_UP):
        return verb
    if chip == usage_r6.PROJ_DOWN and verb == "Cash add":
        verb = "Cash option"
    return f"{verb} ({chip})"


def cash_verb(rank: int, bust: float, bust_median: float) -> str:
    """`Cash add`: top `CASH_ADD_TOP_N` Hit3x% at the position AND Bust% below the position median."""
    return "Cash add" if rank <= CASH_ADD_TOP_N and bust < bust_median else "Cash option"


def gpp_verb(
    boom: float, boom_cut: float, starred: bool, lev: float | None = None, boom_half: bool = False
) -> str:
    """`GPP leverage`: `Lev` at least `LEVERAGE_MIN_LEV` with Boom% in the top half of his position;
    `GPP add`: top-quartile Boom%; `GPP option` otherwise. A star (top-quartile Boom% owned below his
    position's median, `gpp_upside` / `_gpp_section`) is appended to any of them."""
    if lev is not None and pd.notna(lev) and lev >= LEVERAGE_MIN_LEV and boom_half:
        verb = "GPP leverage"
    elif boom >= boom_cut:
        verb = "GPP add"
    else:
        verb = "GPP option"
    return f"{verb} {STAR}" if starred else verb


def chalk_verb(bust_pct: float) -> str:
    """`Chalk: eat` when his Bust% rank within the position is in the bottom third (safe), `Chalk: fade
    candidate` in the top third, plain `Chalk` between. `bust_pct` is that rank, 0-1 (1 = most bust-prone)."""
    if bust_pct <= CHALK_THIRD:
        return "Chalk: eat"
    if bust_pct >= 1 - CHALK_THIRD:
        return "Chalk: fade candidate"
    return "Chalk"


def cash_verdict(position: str, best: float, history: dict[str, tuple[float, int]]) -> str | None:
    """ "Thin week at RB: best cash odds 34% (typical best ~41%)" when the block's best `Hit3x%` is below the
    median best of the earlier weeks; None when it is not, or when there is no history (never invented)."""
    if position not in history:
        return None
    typical, weeks = history[position]
    if best >= typical:
        return None
    return (
        f"Thin week at {position}: best cash odds {best:.0f}% (typical best ~{typical:.0f}%, "
        f"{weeks} earlier week{'s' if weeks != 1 else ''})"
    )


def team_players(edge: pd.DataFrame, team: str, position: str) -> pd.DataFrame:
    """A team's top `MATCHUP_PLAYERS` rosterable, available players at a position by CalPts, among those the
    outcome model rated (a backup it has no odds for is not an option worth listing)."""
    part = edge[(edge["Team"] == team) & (edge["Position"] == position) & available(edge) & rosterable(edge)]
    part = part[pd.to_numeric(part["Hit3x%"], errors="coerce").notna()]
    part = part.assign(_c=pd.to_numeric(part["CalPts"], errors="coerce"))
    return part.sort_values("_c", ascending=False).head(MATCHUP_PLAYERS)


def with_leverage(edge: pd.DataFrame) -> pd.DataFrame:
    """The edge frame with `BoomRank`, `OwnRank`, `Lev` and `BoomHalf`, all within position among the
    rosterable, available players who have both a `Boom%` and an `Own%`: the percentile rank (0-100) of each,
    `Lev` their difference (Boom% rank minus Own% rank, rounded), `BoomHalf` whether his Boom% is at or above
    the position's median. All NaN / False for a player outside that pool, and for everyone while ownership is
    unpublished. Reads `Own%`, changes none of the projection columns."""
    out = edge.copy()
    out["BoomRank"] = np.nan
    out["OwnRank"] = np.nan
    out["Lev"] = np.nan
    out["BoomHalf"] = False
    pool = rosterable(out) & available(out)
    for position in POSITIONS:
        at = out[pool & (out["Position"] == position)]
        boom = pd.to_numeric(at["Boom%"], errors="coerce")
        own = pd.to_numeric(at["Own%"], errors="coerce")
        ok = boom.notna() & own.notna()
        if "OwnStatus" in at.columns:
            ok &= at["OwnStatus"] == "real"  # a placeholder 0 before ownership publishes is not ownership
        if ok.sum() < 2:
            continue
        boom, own = boom[ok], own[ok]
        boom_pct, own_pct = boom.rank(pct=True) * 100, own.rank(pct=True) * 100
        out.loc[boom.index, "BoomRank"] = boom_pct.round()
        out.loc[own.index, "OwnRank"] = own_pct.round()
        out.loc[boom.index, "Lev"] = (boom_pct - own_pct).round()
        out.loc[boom.index, "BoomHalf"] = boom >= boom.median()
    return out


def leverage_plays(edge: pd.DataFrame, position: str) -> pd.DataFrame:
    """Players at a position with Boom% in the top half and a `Lev`, best `Lev` first."""
    part = edge[(edge["Position"] == position) & edge["BoomHalf"] & edge["Lev"].notna()]
    return part.sort_values(["Lev", "Boom%"], ascending=False)


def chalk_players(edge: pd.DataFrame, position: str) -> pd.DataFrame:
    """The highest-owned rosterable, available players at a position, with `BustPct`: his Bust% rank within
    that position's pool, 0-1 (1 = the most bust-prone)."""
    pool = rosterable(edge) & available(edge) & (edge["Position"] == position)
    part = edge[pool & pd.to_numeric(edge["Own%"], errors="coerce").gt(0)].copy()
    if part.empty:
        return part
    bust = pd.to_numeric(edge.loc[pool, "Bust%"], errors="coerce")
    part["BustPct"] = bust.rank(pct=True).reindex(part.index)
    return part.sort_values("Own%", ascending=False)


# ---------------------------------------------------------------------------------------------
# The layout
# ---------------------------------------------------------------------------------------------


def _lead(r, pos: str | None = None) -> list:
    """Name, Pos, Team, Salary and Own% (blank until ownership publishes)."""
    return [r["Name"], pos or r["Position"], r["Team"], r["Salary"], r.get("Own%", "")]


def _muted(r) -> bool:
    return _is_thin(r.get("Games"))


GAP_WORTH_EXPLAINING = 0.5  # points of CalPts away from TFFB below which the gap is not worth a reason


def gap_short(r, fitted) -> str:  # noqa: ANN001
    """Why CalPts sits away from TFFB's number, in a few words, for the shown Why: `TFFB bias on QBs
    $4.5-6k`, `Sleeper and FantasyPros both higher`. Blank when the gap is under half a point, there is no
    calibration, or nothing explains it: the Why never repeats the CalPts and ProjPts columns beside it."""
    try:
        diff = float(r["CalPts"]) - float(r["ProjPts"])
    except (TypeError, ValueError, KeyError):
        return ""
    if pd.isna(diff) or abs(diff) < GAP_WORTH_EXPLAINING:
        return ""
    why = calibration.explain_gap(r, fitted)
    if why is None:
        return ""
    parts = []
    parts += [f"{points:+.1f} {label}" for label, points in why.residual_reasons]
    if abs(why.bias) >= 0.3:
        parts.append(f"TFFB bias on {why.cell}")
    if abs(why.sources) >= 0.3 and bool(why.higher) != bool(why.lower):
        names, side = (why.higher, "higher") if why.higher else (why.lower, "lower")
        parts.append(f"{_and(names)} {'both ' if len(names) > 1 else ''}{side}")
    return " · ".join(parts)


def _short(*parts: str) -> str:
    return " · ".join(p for p in parts if p)


def _thin_short(games) -> str:
    return f"{int(games)} game{'s' if int(games) != 1 else ''}" if _is_thin(games) else ""


def _ranked_blocks(
    b: _Builder,
    parts: dict[str, pd.DataFrame],
    row_for,
    *,
    before_rows=None,
) -> None:
    """One block per position: subheader ("RB — top 10 of 28"), the optional verdict, the visible rows, then
    the rest (up to `MAX_PER_POSITION` in all) in a collapsed group under "▸ 18 more RBs (click + to show)".
    `row_for(position, rank, total, row)` writes one player row."""
    for pos in POSITIONS:
        part = parts.get(pos)
        if part is None or part.empty:
            continue
        total = len(part)
        shown = part.head(MAX_PER_POSITION)
        visible = VISIBLE_PER_POSITION[pos]
        b.sub(f"{pos}  —  top {min(visible, total)} of {total}")
        b.position_header()
        if before_rows is not None:
            before_rows(pos, part)
        for rank, (_, r) in enumerate(shown.head(visible).iterrows(), start=1):
            row_for(pos, rank, total, r)
        rest = shown.iloc[visible:]
        if not rest.empty:
            b.open_group(
                f"▸ {len(rest)} more {_plural(pos)} (click + to show)", f"{b.section_key}|{pos}|more"
            )
            for rank, (_, r) in enumerate(rest.iterrows(), start=visible + 1):
                row_for(pos, rank, total, r)
            b.close_group()


def build_layout(inputs: Inputs | None, *, edge_tab_name: str = "EdgeRaw") -> Layout:
    """The whole tab. `inputs` None gives the empty-state layout (a template, or no sync yet)."""
    b = _Builder(
        inputs.r6 if inputs is not None else None, inputs.calibration if inputs is not None else None
    )
    b.price_gap_record = inputs.price_gap_record if inputs is not None else ""
    b.text_row(
        "EDGE FINDER  —  calibrated projections, outcome odds and the signals that matter",
        None,
        bold=True,
        join=False,
    )
    if inputs is None:
        b.note("Not synced yet -- run `dfs sync`; this tab is written by the sync and holds nothing typed.")
        for title in (
            "TOP PLAYS  —  the model's best plays this week",
            "CASH CORE  —  best Hit3x% per position",
            "GPP UPSIDE  —  best Boom% per position",
            "LEVERAGE PLAYS  —  the most upside for the ownership",
            "CHALK TO FADE OR EAT  —  the highest-owned at each position",
            "PUNT PLAYS  —  the best value near each position's cheapest salary",
            "PROJECTION DISAGREEMENTS  —  where CalPts differs most from TFFB",
            "INJURY BENEFICIARIES  —  who inherits a back's carries; absences are context",
            "USAGE TRENDS  —  whose usage moved beyond normal noise",
            "MATCHUPS (CONTEXT)  —  every offense; the 4 toughest graded",
            "CONTEXT SIGNALS  —  unproven",
        ):
            b.blank()
            b.text_row(title, b.layout.section_rows, bold=True, join=False)
            b.note("Nothing yet.")
        return b.layout

    edge = with_leverage(with_games(inputs.edge, inputs.players))
    for col in ("SleeperPts", "FantasyProsPts"):
        if col in inputs.players.columns and col not in edge.columns:
            edge = edge.merge(inputs.players[["Id", col]].drop_duplicates("Id"), on="Id", how="left")
    published = (edge.get("OwnStatus", pd.Series(dtype=object)) == "real").any()
    if not published:
        edge["Own%"] = np.nan  # defensive: the status line and every Own% cell agree it is not out
    for label, line in _status_lines(inputs, published):
        b.text_row(line, b.layout.status_rows, label=label, detail=line)

    _top_plays_section(b, edge, published)
    b.layout.favourites_cash, b.layout.favourites_gpp = inputs.likes
    _cash_section(b, edge, inputs)
    _gpp_section(b, edge, published)
    _leverage_section(b, edge, published)
    _chalk_section(b, edge, published)
    _punt_section(b, edge)
    # PRICE GAP (opportunity per dollar) is off the tab (Dec batch, item 4: a dead signal); EdgeRaw keeps
    # the OPP$ columns, folded.
    _disagreement_section(b, edge, inputs.calibration)
    by_gsis = (
        edge.drop_duplicates("GsisId").set_index("GsisId") if "GsisId" in edge.columns else pd.DataFrame()
    )
    _injury_section(b, inputs, by_gsis)
    _trend_section(b, inputs, edge)
    _matchup_section(b, inputs, edge)
    _signal_section(b, edge)
    _mark_formats(b.layout)
    _mark_colours(b.layout)
    return b.layout


@dataclass
class _RowSpec:
    """One player row as a section writes it: `values` by slot-column name (a section picks the columns it
    shows, so the Cash core and the Top plays share one definition of a row) and the rest of what
    `_Builder.player_row` takes. `base_verb` is the Do verb without a star or R6 chip."""

    values: dict
    kwargs: dict
    base_verb: str


def _cash_context(edge: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], dict[str, float]]:
    """Each position's `cash_core` and the median `Bust%` of it (a "Cash add" must bust less than that)."""
    parts = {pos: cash_core(edge, pos) for pos in POSITIONS}
    medians = {p: pd.to_numeric(df["Bust%"], errors="coerce").median() for p, df in parts.items() if len(df)}
    return parts, medians


def _cash_row(b: _Builder, pos: str, rank: int, r: pd.Series, medians: dict[str, float]) -> _RowSpec:
    # Cash rows never mention ownership: it is a large-field projection and Sam ignores it in cash.
    why = _join(
        f"{r['Hit3x%']:.0f}% to reach 3x salary, {r['Bust%']:.0f}% to bust (under 2x)",
        f"CalPts {r['CalPts']:.1f} vs TFFB {r['ProjPts']:.1f}",
        _thin_note(r.get("Games")),
    )
    verb = cash_verb(rank, r["Bust%"], medians.get(pos, np.inf))
    return _RowSpec(
        values={c: r[c] for c in CASH_COLUMNS},
        kwargs=dict(
            why=why,
            short=_short(gap_short(r, b.fitted), _thin_short(r.get("Games"))),
            verb=verb,
            pid=r["Id"],
            gsis=r.get("GsisId"),
            edge=r.get("Edge", ""),
            muted=_muted(r),
        ),
        base_verb=verb,
    )


def _cash_section(b: _Builder, edge: pd.DataFrame, inputs: Inputs) -> None:
    b.begin_section(
        "CASH CORE  —  best Hit3x% per position (CalPts at least the position median)", link="Cash"
    )
    b.header(CASH_COLUMNS)
    parts, medians = _cash_context(edge)

    def verdict(pos: str, part: pd.DataFrame) -> None:
        text = cash_verdict(pos, float(part.iloc[0]["Hit3x%"]), inputs.history)
        if text:
            b.verdict(text)

    def row_for(pos: str, rank: int, total: int, r: pd.Series) -> None:
        spec = _cash_row(b, pos, rank, r, medians)
        b.player_row(_lead(r, pos), [spec.values[c] for c in CASH_COLUMNS], **spec.kwargs)

    _ranked_blocks(b, parts, row_for, before_rows=verdict)
    b.end_section()


def _gpp_context(edge: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], dict[str, tuple[float, float]]]:
    """Each position's `gpp_upside` and its cuts: top-quartile `Boom%`, median `Own%` among the owned."""
    parts = {pos: gpp_upside(edge, pos) for pos in POSITIONS}
    cuts = {}
    for pos, part in parts.items():
        if part.empty:
            continue
        own = pd.to_numeric(part["Own%"], errors="coerce")
        cuts[pos] = (
            pd.to_numeric(part["Boom%"], errors="coerce").quantile(GPP_ADD_TOP_QUARTILE),
            own[own > 0].quantile(OWN_STAR_BOTTOM_HALF) if (own > 0).any() else np.nan,
        )
    return parts, cuts


def _gpp_row(
    b: _Builder, pos: str, r: pd.Series, cuts: dict[str, tuple[float, float]], published: bool
) -> _RowSpec:
    boom_cut, own_cut = cuts[pos]
    own = r["Own%"] if published and pd.notna(r["Own%"]) and r["Own%"] > 0 else ""
    starred = bool(
        published and own != "" and pd.notna(own_cut) and r["Boom%"] >= boom_cut and own <= own_cut
    )
    lev = r["Lev"] if pd.notna(r["Lev"]) else ""
    why = _join(
        f"{r['Boom%']:.0f}% to reach 4x salary; the model's 85th percentile is {r['CeilM']:.1f} pts",
        f"owned {own:.1%}" if own != "" else ("" if published else "ownership not out yet"),
        f"Lev {lev:+.0f} (Boom% rank minus Own% rank among {_plural(pos)})" if lev != "" else "",
        "low-owned for his upside" if starred else "",
        _thin_note(r.get("Games")),
    )
    short = (
        "Low-owned for his upside"
        if starred
        else (
            f"Boom {r['BoomRank']:.0f}th pct, owned {r['OwnRank']:.0f}th pct"
            if lev != ""
            else ("Top-quartile Boom%" if r["Boom%"] >= boom_cut else "")
        )
    )
    verb = gpp_verb(r["Boom%"], boom_cut, starred, r["Lev"], bool(r["BoomHalf"]))
    values = {c: r[c] for c in GPP_COLUMNS if c not in ("Lev",)}
    values["Lev"] = lev
    return _RowSpec(
        values=values,
        kwargs=dict(
            why=why,
            short=_short(short, _thin_short(r.get("Games"))),
            verb=verb,
            pid=r["Id"],
            gsis=r.get("GsisId"),
            edge=r.get("Edge", ""),
            muted=_muted(r),
        ),
        base_verb=verb.removesuffix(f" {STAR}"),
    )


def _gpp_section(b: _Builder, edge: pd.DataFrame, published: bool) -> None:
    b.begin_section("GPP UPSIDE  —  best Boom% per position", link="GPP")
    b.header(GPP_COLUMNS)
    if not published:
        b.note(OWN_NOT_OUT)
    parts, cuts = _gpp_context(edge)

    def row_for(pos: str, rank: int, total: int, r: pd.Series) -> None:
        spec = _gpp_row(b, pos, r, cuts, published)
        b.player_row(_lead(r, pos), [spec.values[c] for c in GPP_COLUMNS], **spec.kwargs)

    _ranked_blocks(b, parts, row_for)
    b.end_section()


def final_verb(b: _Builder, spec: _RowSpec) -> str:
    """The Do verb as the sheet shows it: the section's verb with the R6 chip beside it (a `Proj ▼`
    downgrades a `Cash add` to `Cash option (Proj ▼)`). Top plays and the favourites go by THIS, the verb Sam
    reads."""
    k = spec.kwargs
    return b.r6_text(k["gsis"], k["edge"], k["why"], k["verb"])[1]


def top_cash_picks(b: _Builder, edge: pd.DataFrame) -> list[tuple[str, int, pd.Series, _RowSpec]]:
    """Per position, up to `TOP_CASH_PER_POSITION` rows by `Hit3x%`: the model's own `Cash add` rows first,
    then the best remaining Cash core players (`Next up`, muted) to fill the list.
    `(position, rank in the Cash core, player, row)`, positions in `POSITIONS` order. Only a `Cash add` is a
    model pick: a `Next up` row keeps the Cash core's own verdict in its Why but not the verb, so Consider
    never highlights it."""
    parts, medians = _cash_context(edge)
    picks = []
    for pos in POSITIONS:
        model, rest = [], []
        for rank, (_, r) in enumerate(parts[pos].head(MAX_PER_POSITION).iterrows(), start=1):
            spec = _cash_row(b, pos, rank, r, medians)
            if final_verb(b, spec).startswith("Cash add"):
                model.append((pos, rank, r, spec))
            else:
                next_up = replace(spec, kwargs={**spec.kwargs, "verb": NEXT_UP_VERB, "muted": True})
                rest.append((pos, rank, r, next_up))
        picks.extend((model + rest)[: TOP_CASH_PER_POSITION[pos]])
    return picks


def top_gpp_picks(b: _Builder, edge: pd.DataFrame, published: bool) -> list[tuple[str, pd.Series, _RowSpec]]:
    """The GPP add and GPP leverage rows, per position by `Boom%`, at most `TOP_GPP_PER_POSITION` each."""
    parts, cuts = _gpp_context(edge)
    picks = []
    for pos in POSITIONS:
        taken = 0
        for _, r in parts[pos].iterrows():
            spec = _gpp_row(b, pos, r, cuts, published)
            if (
                final_verb(b, spec).startswith(("GPP add", "GPP leverage"))
                and taken < TOP_GPP_PER_POSITION[pos]
            ):
                picks.append((pos, r, spec))
                taken += 1
    return picks


def _top_plays_section(b: _Builder, edge: pd.DataFrame, published: bool) -> None:
    """TOP PLAYS: the model's best plays at a glance, above the detail. Cash block (Cash add rows), then GPP
    block (GPP add and GPP leverage rows, with Lev). Each position's run is its own colour block, so a column
    is still compared with the same position's players (`Layout.break_rows`)."""
    b.begin_section(
        "TOP PLAYS  —  the GPP view: best Hit3x% and Boom%, not proven (pool from the Board's Model likes)"
    )
    b.sub("CASH  —  Cash add = the model's pick; greyed Next up = best Hit3x% left, to fill the list")
    b.header(TOP_CASH_COLUMNS)
    cash = top_cash_picks(b, edge)
    if not cash:
        b.note("No Cash add yet.")
    last_pos = None
    for pos, _rank, r, spec in cash:
        row = b.player_row(_lead(r, pos), [spec.values[c] for c in TOP_CASH_COLUMNS], **spec.kwargs)
        if last_pos is not None and pos != last_pos:
            b.layout.break_rows.append(row)
        last_pos = pos
    b.sub("GPP  —  GPP add and GPP leverage rows, best Boom% first within each position")
    b.header(TOP_GPP_COLUMNS)
    if not published:
        b.note(OWN_NOT_OUT)
    gpp = top_gpp_picks(b, edge, published)
    if not gpp:
        b.note("No GPP add yet.")
    last_pos = None
    for pos, r, spec in gpp:
        row = b.player_row(_lead(r, pos), [spec.values[c] for c in TOP_GPP_COLUMNS], **spec.kwargs)
        if last_pos is not None and pos != last_pos:
            b.layout.break_rows.append(row)
        last_pos = pos
    b.end_section()


def _leverage_section(b: _Builder, edge: pd.DataFrame, published: bool) -> None:
    """The top `LEVERAGE_ROWS_PER_POSITION` at each position by `Lev`, among players with a top-half Boom%."""
    b.begin_section("LEVERAGE PLAYS  —  the most upside for the ownership (Lev = Boom% rank minus Own% rank)")
    b.header(LEVERAGE_COLUMNS)
    if not published:
        b.note(OWN_NOT_OUT)
        b.end_section()
        return
    for pos in POSITIONS:
        part = leverage_plays(edge, pos)
        if part.empty:
            continue
        shown = part.head(MAX_PER_POSITION)
        b.sub(f"{pos}  —  top {min(LEVERAGE_ROWS_PER_POSITION, len(part))} of {len(part)} by Lev")
        b.position_header()
        for r in b.folded(shown, LEVERAGE_ROWS_PER_POSITION, _plural(pos), pos):
            lev = r["Lev"]
            b.player_row(
                _lead(r, pos),
                [r["CalPts"], r["Boom%"], r["Bust%"], lev, r["ValAdj"], r["Edge"]],
                why=_join(
                    f"Lev {lev:+.0f}: Boom% is at the {r['BoomRank']:.0f}th percentile of {_plural(pos)}, "
                    f"ownership at the {r['OwnRank']:.0f}th ({r['Own%']:.1%} owned)",
                    f"{r['Boom%']:.0f}% to reach 4x salary",
                    _thin_note(r.get("Games")),
                ),
                short=_short(
                    f"Boom {r['BoomRank']:.0f}th pct, owned {r['OwnRank']:.0f}th", _thin_short(r.get("Games"))
                ),
                verb="GPP leverage" if lev >= LEVERAGE_MIN_LEV else "GPP option",
                pid=r["Id"],
                gsis=r.get("GsisId"),
                edge=r.get("Edge", ""),
                muted=_muted(r),
            )
    b.end_section()


def _chalk_section(b: _Builder, edge: pd.DataFrame, published: bool) -> None:
    """The `CHALK_ROWS_PER_POSITION` highest-owned players at each position, with an eat or fade read."""
    b.begin_section("CHALK TO FADE OR EAT  —  the highest-owned at each position")
    b.header(CHALK_COLUMNS)
    if not published:
        b.note(OWN_NOT_OUT)
        b.end_section()
        return
    for pos in POSITIONS:
        part = chalk_players(edge, pos).head(MAX_PER_POSITION)
        if part.empty:
            continue
        b.sub(f"{pos}  —  the {min(CHALK_ROWS_PER_POSITION, len(part))} highest-owned")
        b.position_header()
        for r in b.folded(part, CHALK_ROWS_PER_POSITION, _plural(pos), pos):
            verb = chalk_verb(float(r["BustPct"]))
            third = {"Chalk: eat": "bottom", "Chalk: fade candidate": "top"}.get(verb, "middle")
            b.player_row(
                _lead(r, pos),
                [r["CalPts"], r["Boom%"], r["Bust%"], r["ProjPts"], r["ValAdj"], r["Edge"]],
                why=_join(
                    f"owned {r['Own%']:.1%}; {r['Boom%']:.0f}% to reach 4x salary, {r['Bust%']:.0f}% to bust",
                    f"his bust odds are in the {third} third of {_plural(pos)}",
                    _thin_note(r.get("Games")),
                ),
                short=_short(f"Bust odds in the {third} third", _thin_short(r.get("Games"))),
                verb=verb,
                pid=r["Id"],
                gsis=r.get("GsisId"),
                edge=r.get("Edge", ""),
                muted=_muted(r),
            )
    b.end_section()


def _punt_section(b: _Builder, edge: pd.DataFrame) -> None:
    b.begin_section("PUNT PLAYS  —  the best value near each position's cheapest salary")
    b.header(PUNT_COLUMNS)
    for pos in POSITIONS:
        part, floor = punt_plays(edge, pos)
        if part.empty:
            b.sub(f"{pos}  —  no rosterable player within {money(PUNT_SALARY_WINDOW)} of the cheapest")
            continue
        shown = part.head(MAX_PER_POSITION)
        best = min(PUNT_ROWS_PER_POSITION, len(part))
        b.sub(f"{pos}  —  best {best} of {len(part)} within {money(PUNT_SALARY_WINDOW)} of {_k(floor)}")
        b.position_header()
        for r in b.folded(shown, PUNT_ROWS_PER_POSITION, _plural(pos), pos):
            gap = float(r["Salary"]) - floor
            above = f"{money(gap)} above the cheapest {pos}" if gap else f"the cheapest {pos} on the slate"
            b.player_row(
                _lead(r, pos),
                [r["CalPts"], r["ValAdj"], r["Hit3x%"], r["Boom%"], r["Floor"], r["Edge"]],
                why=_join(
                    above,
                    f"ValAdj {r['ValAdj']:.1f} (value against what his price usually buys)",
                    _thin_note(r.get("Games")),
                ),
                short=_short(above, _thin_short(r.get("Games"))),
                verb="Punt option",
                pid=r["Id"],
                gsis=r.get("GsisId"),
                edge=r.get("Edge", ""),
                muted=_muted(r),
            )
    b.end_section()


def price_gap_plays(edge: pd.DataFrame) -> pd.DataFrame:
    """Rosterable, available players with a PriceGap of at least `PRICE_GAP_MIN`, biggest first, at most
    `PRICE_GAP_ROWS`. Empty (never an error) on an EdgeRaw that predates the column."""
    if "PriceGap" not in edge.columns:
        return edge.iloc[0:0]
    gap = pd.to_numeric(edge["PriceGap"], errors="coerce")
    part = edge[available(edge) & rosterable(edge) & (gap >= PRICE_GAP_MIN)]
    order = pd.to_numeric(part["PriceGap"], errors="coerce").sort_values(ascending=False).index
    return part.loc[order].head(PRICE_GAP_ROWS)


def _price_gap_why(r: pd.Series) -> str:
    xfp = pd.to_numeric(r.get("xFP Szn"), errors="coerce")
    parts = [
        f"{xfp:.1f} expected points a game at {money(r['Salary'])}: {float(r['PriceGap']):+.1f} SD "
        f"against what that salary buys at {r['Position']}"
    ]
    trend = pd.to_numeric(r.get("xFP trend"), errors="coerce")
    if pd.notna(trend) and abs(trend) >= 1:
        parts.append(f"last 3 games {trend:+.1f} against his season")
    tprr = pd.to_numeric(r.get("TPRR~"), errors="coerce")
    if pd.notna(tprr):
        parts.append(f"about {tprr:.0%} of his routes end in a target (proxy)")
    return _join(*parts)


def _price_gap_section(b: _Builder, edge: pd.DataFrame) -> None:
    b.begin_section("PRICE GAP  —  opportunity the price hasn't caught")
    if b.price_gap_record:
        b.text_row(b.price_gap_record, b.layout.note_rows, label="Track record", detail=b.price_gap_record)
    part = price_gap_plays(edge)
    if part.empty:
        b.note("Nobody yet: it needs three games this season, so it fills in from Week 4.")
        b.end_section()
        return
    b.header(PRICE_GAP_COLUMNS)
    b.sub(f"Top {len(part)} by PriceGap (SDs of expected scoring above his salary's usual)")
    for _, r in part.iterrows():
        xfp = pd.to_numeric(r.get("xFP Szn"), errors="coerce")
        b.player_row(
            _lead(r),
            [r["CalPts"], r["PriceGap"], r["xFP/$"], r["TPRR~"], r["xFP trend"], r["Edge"]],
            why=_price_gap_why(r),
            short=_short(
                f"{xfp:.1f} xFP/g · {float(r['PriceGap']):+.1f} SD for {_k(float(r['Salary']))}",
                _thin_short(r.get("Games")),
            ),
            verb="Price check",
            pid=r["Id"],
            gsis=r.get("GsisId"),
            edge=r.get("Edge", ""),
            muted=_muted(r),
        )
    b.end_section()


def _disagreement_section(b: _Builder, edge: pd.DataFrame, fitted) -> None:
    b.begin_section(
        "PROJECTION DISAGREEMENTS  —  where CalPts differs most from TFFB (most of the field uses raw ones)"
    )
    b.header(DISAGREE_COLUMNS)
    for pos in POSITIONS:
        started = False  # the header repeats once per position, not once per direction
        for direction, label, verb in (
            ("up", "CalPts above TFFB", "Look closer ▲"),
            ("down", "CalPts below TFFB", "Caution ▼"),
        ):
            part = disagreements(edge, pos, direction).head(MAX_PER_POSITION)
            # the first DISAGREEMENT_PER_DIRECTION always show; the "more" group holds only gaps worth a look
            # (not the whole position sorted by a difference that has shrunk to nothing or flipped sign)
            sign = 1 if direction == "up" else -1
            worth = (part["Diff"] * sign) >= GAP_WORTH_EXPLAINING
            part = part[(np.arange(len(part)) < DISAGREEMENT_PER_DIRECTION) | worth]
            if part.empty:
                continue
            b.sub(f"{pos}  —  {label}")
            if not started:
                b.position_header()
                started = True
            for r in b.folded(part, DISAGREEMENT_PER_DIRECTION, _plural(pos), f"{pos}|{direction}"):
                b.player_row(
                    _lead(r, pos),
                    [
                        r["ProjPts"],
                        r.get("SleeperPts"),
                        r.get("FantasyProsPts"),
                        r["CalPts"],
                        round(r["Diff"], 1),
                        r["Edge"],
                    ],
                    why=_join(disagreement_reason(r, fitted), _thin_note(r.get("Games"))),
                    short=_short(disagreement_short(r, fitted), _thin_short(r.get("Games"))),
                    verb=verb,
                    pid=r["Id"],
                    gsis=r.get("GsisId"),
                    edge=r.get("Edge", ""),
                    muted=_muted(r),
                )
    b.end_section()


BENEFICIARY_SCOPE_NOTE = (
    "Backs only. When a WR or TE is out, the research found no teammate reliably gains targets (they spread "
    "thin), so those are listed as context under Absent regulars."
)


def _injury_section(b: _Builder, inputs: Inputs, by_gsis: pd.DataFrame) -> None:
    b.begin_section("INJURY BENEFICIARIES  —  who inherits a back's carries when he is confirmed out")
    b.note(BENEFICIARY_SCOPE_NOTE)
    b.header(BENEFICIARY_COLUMNS)
    ben = on_slate(inputs.beneficiaries, by_gsis)
    if ben.empty:
        b.note("No regular back is out with a beneficiary this week.")
    else:
        for status, label, cap, muted, verb in (
            # A questionable back's beneficiaries are not listed (Dec batch, item 4: dead after 11 weeks).
            ("out", "Confirmed out", BENEFICIARY_CONFIRMED_N, False, "Bump ▲"),
        ):
            part = ben[ben["OutStatus"] == status].head(MAX_PER_POSITION)
            total = int((ben["OutStatus"] == status).sum())
            if part.empty:
                continue
            explain = (
                "DraftKings or the injury report says he is out"
                if status == "out"
                else "assumed to play; decide after the final sync"
            )
            b.sub(
                "",
                label=f"{label} · {min(cap, len(part))} of {total}",
                detail=explain,
            )
            for r in b.folded(part, cap, "backs", status):
                info = by_gsis.loc[r["GsisId"]] if r["GsisId"] in by_gsis.index else None
                games = info["Games"] if info is not None and "Games" in info else np.nan
                priced = r.get("PricedIn", "")
                method = r["Method"] + (f" ({int(r['n'])} g)" if r["Method"] == "with-or-without" else "")
                method_cell = METHOD_SHORT.get(r["Method"], r["Method"]) + (
                    f" ({int(r['n'])} g)" if r["Method"] == "with-or-without" else ""
                )
                state = "out" if status == "out" else "questionable"
                priced_text = f"priced in: {priced}" if isinstance(priced, str) and priced else ""
                b.player_row(
                    [
                        r["Name"],
                        r["Position"],
                        r["Team"],
                        info["Salary"] if info is not None else "",
                        info["Own%"] if info is not None else "",
                    ],
                    [
                        info["CalPts"] if info is not None else "",
                        round(r["car_gain"], 1),
                        round(r["xfp_gain"], 1),
                        method_cell,
                        priced,
                        info["Edge"] if info is not None else "",
                    ],
                    why=_join(
                        f"{r['OutPlayers']} {state}: +{r['car_gain']:.1f} carries and "
                        f"+{r['xfp_gain']:.1f} expected points a game ({method})",
                        priced_text,
                        _thin_note(games),
                    ),
                    short=_short(f"{r['OutPlayers']} {state}", _thin_short(games)),
                    verb=verb,
                    pid=info["Id"] if info is not None else "",
                    gsis=r["GsisId"],
                    edge=info["Edge"] if info is not None else "",
                    muted=muted or _is_thin(games),
                )
    # Every confirmed absence of a regular, as context. No points are attached, for any position.
    b.sub("Absent regulars  —  context, not an edge (no points are moved for targets)")
    b.header(ABSENCE_COLUMNS)
    absent = inputs.absences
    if absent is None or absent.empty:
        b.note("No regular is confirmed out this week.")
    else:
        for _, r in absent.iterrows():
            info = by_gsis.loc[r["GsisId"]] if r["GsisId"] in by_gsis.index else None
            texts = [str(t) for t in (r.get("WithWithout"), r.get("History")) if isinstance(t, str) and t]
            b.player_row(
                [
                    r["Name"],
                    r["Position"],
                    r["Team"],
                    info["Salary"] if info is not None else "",
                    info["Own%"] if info is not None else "",
                ],
                [r["Role"], round(r["tgt_g"], 1), round(r["car_g"], 1), int(r["GamesMissed"])],
                why=_join(f"{r.get('Regular', '')}", *texts),
                short=str(r.get("Regular", "") or ""),
                verb="",  # context, not an action: the sub-header says so, and "Out" told him nothing
                pid=info["Id"] if info is not None else "",
                muted=True,
            )
    b.end_section()


def _trend_section(b: _Builder, inputs: Inputs, edge: pd.DataFrame) -> None:
    b.begin_section("USAGE TRENDS  —  whose last-3-games usage moved a lot against the 6 before")
    b.header(TREND_HEADERS)
    view = inputs.r6
    if view is None:
        b.note(
            "Usage trends need the R6 data: run a full `dfs sync` (it fetches last season's and this "
            "season's stats, play-by-play and snap counts)."
        )
        b.end_section()
        return
    trends = view.trends
    marked = trends[trends["Direction"] != ""] if not trends.empty else trends
    if view.short_games:
        b.note(
            f"Not enough games: {view.short_games} pool players have fewer than {view.min_games} earlier "
            "games, so they get no arrow (3 for the last-3 window and 6 for the 6 before it)."
        )
    if marked.empty:
        b.note("No player's usage has moved by more than R6's measured band over the last 3 games yet.")
        b.end_section()
        return
    ids = (
        inputs.players.drop_duplicates("GsisId").set_index("GsisId")["Id"]
        if "GsisId" in inputs.players.columns
        else pd.Series(dtype=object)
    )
    by_id = edge.drop_duplicates("Id").set_index("Id")
    marked = marked.assign(_id=marked["GsisId"].map(ids), _z=marked["Z"].abs()).dropna(subset=["_id"])
    marked["_id"] = marked["_id"].astype(int)
    marked = marked[marked["_id"].isin(by_id.index)]
    for pos in usage_r6.TREND_POSITIONS:
        at = marked[marked["Position"] == pos].sort_values("_z", ascending=False)
        if at.empty:
            continue
        # one row per player: his biggest move, with his other moves named in the Why
        players = list(dict.fromkeys(at["_id"]))[:MAX_PER_POSITION]
        visible = players[:TREND_ROWS_PER_POSITION]
        b.sub(
            "",
            label=f"{pos} · {len(visible)} of {len(players)} moved",
            detail="players whose usage moved more than the measured band",
        )

        def trend_row(pid, pos=pos, at=at) -> None:
            moves = at[at["_id"] == pid]
            r = moves.iloc[0]
            e = by_id.loc[pid]
            metric = r["Metric"]
            others = [f"{m['Metric']} {m['Direction']}" for _, m in moves.iloc[1:].iterrows()]
            move = "jump" if r["Direction"] == usage_r6.UP else "drop"
            numbers, patterns = usage_r6.trend_cells(metric, r["Recent"], r["Prior"], r["Change"])
            row = b.player_row(
                [e["Name"], pos, e["Team"], e["Salary"], e.get("Own%", "")],
                [TREND_METRIC_SHORT.get(metric, metric), *numbers, r["Direction"]],
                why=_join(usage_r6.trend_why(r), f"also moved: {', '.join(others)}" if others else ""),
                short=(
                    f"A bigger {move} than {1 - float(r['FlagRate']):.0%} of weeks"
                    f" · {'often fades' if r['Direction'] == usage_r6.UP else 'often rebounds'}"
                ),
                verb="Watch",
                pid=pid,
                gsis=r["GsisId"],
                edge=e.get("Edge", ""),
            )
            for offset, (pattern, kind) in enumerate(patterns, start=1):  # slots 2-4: Last 3, Earlier, Change
                b.layout.cell_formats.append((f"{column_letter(len(LEAD) + offset)}{row}", pattern, kind))

        for pid in visible:
            trend_row(pid)
        rest = players[len(visible) :]
        if rest:  # the same "▸ N more" fold as the other sections
            b.open_group(
                f"▸ {len(rest)} more {_plural(pos)} (click + to show)", f"{b.section_key}|{pos}|more"
            )
            for pid in rest:
                trend_row(pid)
            b.close_group()
    b.end_section()


def _matchup_section(b: _Builder, inputs: Inputs, edge: pd.DataFrame) -> None:
    b.begin_section("MATCHUPS (CONTEXT)  —  every offense, softest first; the 4 toughest graded")
    b.header([], lead=MATCHUP_LEAD)  # the team rows have no numbers: those headers sit in each group
    mu = inputs.matchups
    if mu.empty:
        b.note("No matchup tables yet (the schedule or last season's results were unavailable).")
        b.end_section()
        return
    pos_i, grade_i, players_i = LEAD.index("Pos"), LEAD.index("Team"), LEAD.index("Salary")
    for pos in POSITIONS:
        part = mu[mu["Position"] == pos]
        if part.empty:
            continue
        if "Score" in part.columns:
            part = part.sort_values("Score", ascending=False)  # softest first, the toughest last
        b.sub(pos)
        for _, r in part.iterrows():
            players = team_players(edge, r["Team"], pos)
            # Only the 4 toughest are graded: "Soft" (the top 8) was removed as a dead signal (Dec batch).
            grade = "Tough" if r["Group"] == "bottom" else ""
            row = b.open_group(f"{r['Team']} vs {r['Opp']}", f"MATCHUPS|{pos}|{r['Team']}", team=True)
            cells = b.layout.rows[row - 1]
            cells[pos_i], cells[grade_i] = pos, grade
            if not players.empty:  # one cell that overflows right; the salaries are on the player rows below
                cells[players_i] = ", ".join(players["Name"])
            cells[FIRST_TRAILING + TRAILING_HEADERS.index("Do")] = "Context only"
            reason = _join(
                str(r["Reasons"]),
                f"score {r['Score']:+.2f} (standard deviations above the league average; higher is softer)",
            )
            cells[FIRST_TRAILING + TRAILING_HEADERS.index("Why")] = short_why(reason)
            b.layout.notes[row] = reason
            if grade == "Tough":
                b.layout.muted_rows.append(row)
            if not players.empty:
                b.inner_header(MATCHUP_COLUMNS)
            for _, p in players.iterrows():
                b.player_row(
                    _lead(p, pos),
                    [p["CalPts"], p["Hit3x%"], p["Boom%"], p["Bust%"]],
                    why=f"CalPts {p['CalPts']:.1f} vs TFFB {p['ProjPts']:.1f}",
                    short=gap_short(p, b.fitted),
                    verb="Context only",
                    pid=p["Id"],
                    gsis=p.get("GsisId"),
                    edge=p.get("Edge", ""),
                )
            b.close_group()
    b.end_section()


def _r6_signal_blocks(b: _Builder, edge: pd.DataFrame) -> None:
    """Each of R6's 12 signals as its own sub-block: who is flagged, the effect, the evidence tier."""
    view = b.r6
    if view is None:
        b.note(
            "R6 usage signals are not available this sync (they need a full `dfs sync` and models/research/)."
        )
        return
    by_gsis = (
        edge.drop_duplicates("GsisId").set_index("GsisId") if "GsisId" in edge.columns else pd.DataFrame()
    )
    b.sub("R6 USAGE SIGNALS  —  spikes and slumps fade back (measured against the research projection)")
    for chip in view.chips.values():
        flagged = [
            g
            for g, s in view.signals.items()
            if chip.id in s.fired and not by_gsis.empty and g in by_gsis.index
        ]
        part = by_gsis.loc[flagged].copy() if flagged else by_gsis.iloc[0:0]
        part = part.assign(_c=pd.to_numeric(part.get("CalPts"), errors="coerce")).sort_values(
            "_c", ascending=False
        )
        read = "FADE (Proj ▼)" if chip.direction == usage_r6.FADE else "BUMP (Proj ▲)"
        tier = "weaker evidence" if chip.weaker else "tested on 2014-21 and 2022-25"
        b.sub(
            "",
            label=f"{chip.position} · {len(part)} flagged",
            detail=(
                f"{usage_r6.threshold_text(chip)}  ·  {read}  ·  {chip.effect_um_test:+.1f} pts  ·  {tier}"
            ),
        )
        if not part.empty:  # these columns are not the section's (Token | xFP/G | DK/G L3): name them
            b.inner_header(R6_SIGNAL_COLUMNS)
        for r in b.folded(part.head(MAX_PER_POSITION), R6_SIGNAL_ROWS, "flagged", chip.id):
            b.player_row(
                _lead(r),
                [read.split(" ")[0], r["CalPts"], r["ProjPts"]],
                why=usage_r6.chip_why(chip),
                short="",  # the sub-header above already says it; the note has the whole reason
                verb="Context only",
                pid=r["Id"],
                gsis=r.get("GsisId"),
                edge=r.get("Edge", ""),
                muted=chip.weaker,
            )


def _signal_section(b: _Builder, edge: pd.DataFrame) -> None:
    b.begin_section("CONTEXT SIGNALS  —  unproven; tracked in Model Check")
    b.header(SIGNAL_COLUMNS)
    pool = rosterable(edge)
    for token in ["FADE↓", "USAGE↑", "USAGE↓"]:
        has = edge["Edge"].fillna("").astype(str).map(lambda text, k=token: k in usage_r6.edge_tokens(text))
        part = edge[has & pool & available(edge)].sort_values("CalPts", ascending=False)
        if part.empty:
            continue
        b.sub(f"{token}  —  {min(len(part), SIGNALS_PER_TOKEN)} of {len(part)}")
        for r in b.folded(part.head(MAX_PER_POSITION), SIGNALS_PER_TOKEN, "players", token):
            b.player_row(
                _lead(r),
                [token, r["xFP/G"], r.get("DkG", "")],
                why=_join("context only, not proven to beat the projection", _thin_note(r.get("Games"))),
                short=_thin_short(r.get("Games")),  # "Context only" is the Do column's
                verb="Context only",
                pid=r["Id"],
                gsis=r.get("GsisId"),
                edge=r.get("Edge", ""),
                muted=True,
            )
    _r6_signal_blocks(b, edge)
    b.end_section()


POINT_HEADERS = frozenset(
    {
        "CalPts",
        "ProjPts",
        "TFFB",
        "Sleeper",
        "FantPros",
        "CeilM",
        "Floor",
        "Diff",
        "xFP/G",
        "Tgt/G",
        "Car/G",
        "+Car/G",
        "+xFP/G",
        "DK/G L3",
        "ValAdj",
    }
)
PERCENT_HEADERS = frozenset({"Hit3x%", "Boom%", "Bust%"})
OWN_HEADERS = frozenset({"Own%"})  # a 0-1 fraction on EdgeRaw, shown as a percent
LEV_HEADERS = frozenset({"Lev"})
CHIP_HEADERS = frozenset({"Edge", "Token", "Trend"})


# The one colour scheme for every number column in every player section, within its position block (Sam,
# 2026-10-09: "helps find outliers", especially in columns you are not sorting by).
COLOUR_GOOD, COLOUR_BAD, COLOUR_OWN, COLOUR_DIFF, COLOUR_SIGN = (
    BLOCK_GOOD,
    BLOCK_BAD,
    BLOCK_OWN,
    BLOCK_DIFF,
    BLOCK_SIGN,
)
COLOUR_KINDS: dict[str, str] = {
    # good-high: green, neutral at the median
    **dict.fromkeys(
        (
            "CalPts",
            "ProjPts",
            "Hit3x%",
            "Boom%",
            "CeilM",
            "Floor",
            "Lev",
            "+Car/G",
            "+xFP/G",
            "ValAdj",
            "Val",
            "TFFB",
            "Sleeper",
            "FantPros",
            "xFP/G",
            "DK/G L3",
            "Tgt/G",
            "Car/G",
            "PriceGap",
            "xFP/$",
            "TPRR~",
            "xFP trend",
        ),
        COLOUR_GOOD,
    ),
    "Bust%": COLOUR_BAD,  # bad-high: red
    "Own%": COLOUR_OWN,  # ownership is context, not good or bad: neutral to orange
    "Diff": COLOUR_DIFF,  # diverging around 0: red / white / green
    "Change": COLOUR_SIGN,  # a usage trend's change: green up, red down (the units differ by row)
}
# Not coloured: Salary, Team, Pos, text, a trend's Last 3 / Earlier (a percent in one row, a per-game number
# in the next) and a count (Missed).
COLOUR_MIN_PLAYERS = 2  # a block with a single player has no top or bottom to compare


# In a FADE↓ block a high DK/G against xFP/G is the warning (he is over-performing his usage), so a
# good-high scale on those two columns would mislead: they stay uncoloured there (Sam, 2026-10-10).
NEUTRAL_BLOCK_PREFIX = "FADE↓"
NEUTRAL_IN_FADE = frozenset({"xFP/G", "DK/G L3"})


def _header_name(cell) -> str:
    """A header's name: `'+Car/G` carries a leading apostrophe so Sheets reads text, not a formula."""
    return str(cell).removeprefix("'")


def _mark_colours(layout: Layout) -> None:
    """`colour_blocks`: a block is the run of rows under one sub-header (a position, an R6 signal, a token),
    team groups and overflow rows included, so a column is compared with the same position's other players.
    A column's kind comes from its header name in the nearest header row above the block's first player."""
    boundaries = set(layout.section_rows) | set(layout.subheader_rows) | set(layout.header_rows)
    headers = sorted(set(layout.header_rows) | set(layout.inner_header_rows))
    players = set(layout.player_rows)
    block: list[int] = []

    def close() -> None:
        if len(block) >= COLOUR_MIN_PLAYERS:
            first, last = block[0], block[-1]
            above = [h for h in headers if h < first]
            names = layout.rows[max(above) - 1] if above else []
            sub = max((r for r in layout.subheader_rows if r < first), default=0)
            fade = bool(sub) and str(layout.rows[sub - 1][0]).startswith(NEUTRAL_BLOCK_PREFIX)
            for index, name in enumerate(names[:FIRST_TRAILING]):
                kind = COLOUR_KINDS.get(_header_name(name))
                if fade and _header_name(name) in NEUTRAL_IN_FADE:
                    continue
                if kind:
                    layout.colour_blocks.append((kind, column_letter(index), first, last))
        block.clear()

    for row in range(1, len(layout.rows) + 1):
        blank = not any(str(c) for c in layout.rows[row - 1])
        if row in boundaries or blank:
            close()
        elif row in players:
            if row in layout.break_rows:
                close()  # a new position inside one table: compare it with its own position only
            block.append(row)
    close()


def _mark_formats(layout: Layout) -> None:
    """Number-format and chip ranges, derived from the header rows (every section's columns by NAME). A
    header's block runs until the next header, section or blank row."""
    section_rows = set(layout.section_rows)
    team_rows = set(layout.team_rows)  # a team row's cells are text under other names: never in a block
    headers = set(layout.header_rows) | set(layout.inner_header_rows)
    for header_row in sorted(headers):
        names = [_header_name(n) for n in layout.rows[header_row - 1]]
        last = header_row
        while (
            last < len(layout.rows)
            and any(c != "" for c in layout.rows[last])
            and (last + 1) not in section_rows
            and (last + 1) not in headers
            and (last + 1) not in team_rows
        ):
            last += 1
        first = header_row + 1
        for index, name in enumerate(names[:FIRST_TRAILING]):
            letter = column_letter(index)
            rng = f"{letter}{first}:{letter}{last}"
            if name == "Salary":
                layout.money_cells.append(rng)
            elif name in POINT_HEADERS:
                layout.point_cells.append(rng)
            elif name in PERCENT_HEADERS:
                layout.percent_cells.append(rng)
            elif name in OWN_HEADERS:
                layout.own_cells.append(rng)
            elif name in LEV_HEADERS:
                layout.lev_cells.append(rng)
            elif name in CHIP_HEADERS:
                layout.chip_ranges.append(rng)
            elif name in PRICE_GAP_FORMATS:
                layout.range_formats.append((rng, *PRICE_GAP_FORMATS[name]))


# ---------------------------------------------------------------------------------------------
# Board panel: "This week's edges", one line each
# ---------------------------------------------------------------------------------------------

BOARD_PANEL_LINES = 5
BOARD_TOP_CASH, BOARD_TOP_GPP, BOARD_TOP_DISAGREE, BOARD_TOP_INJURY = 3, 3, 3, 2


def _name_with(row: pd.Series, text: str) -> str:
    return f"{row['Name']} ({row['Position']}, {text})"


def board_panel_lines(inputs: Inputs | None) -> list[str]:
    """Five one-line summaries: top 3 cash core, top 3 GPP upside, top 3 disagreements, top 2 injury
    beneficiaries, best offense per position. A line with nothing to say says so."""
    if inputs is None:
        return ["Not synced yet -- run `dfs sync`."] + [""] * (BOARD_PANEL_LINES - 1)
    edge = with_games(inputs.edge, inputs.players)
    cash = pd.concat([cash_core(edge, p).head(BOARD_TOP_CASH) for p in POSITIONS if p != "DST"])
    cash = cash.sort_values("Hit3x%", ascending=False).head(BOARD_TOP_CASH)
    gpp = pd.concat([gpp_upside(edge, p).head(BOARD_TOP_GPP) for p in POSITIONS if p != "DST"])
    gpp = gpp.sort_values("Boom%", ascending=False).head(BOARD_TOP_GPP)
    diffs = pd.concat(
        [disagreements(edge, p, d).head(BOARD_TOP_DISAGREE) for p in POSITIONS for d in ("up", "down")]
    )
    diffs = (
        diffs.reindex(diffs["Diff"].abs().sort_values(ascending=False).index).head(BOARD_TOP_DISAGREE)
        if not diffs.empty
        else diffs
    )
    lines = [
        "Cash core: "
        + (" · ".join(_name_with(r, f"Hit3x {r['Hit3x%']:.0f}%") for _, r in cash.iterrows()) or "none"),
        "GPP upside: "
        + (" · ".join(_name_with(r, f"Boom {r['Boom%']:.0f}%") for _, r in gpp.iterrows()) or "none"),
        "Biggest disagreements with TFFB: "
        + (" · ".join(_name_with(r, f"CalPts {r['Diff']:+.1f}") for _, r in diffs.iterrows()) or "none"),
    ]
    by_gsis = (
        edge.drop_duplicates("GsisId").set_index("GsisId") if "GsisId" in edge.columns else pd.DataFrame()
    )
    ben = on_slate(inputs.beneficiaries, by_gsis)
    confirmed = ben[ben["OutStatus"] == "out"].head(BOARD_TOP_INJURY) if not ben.empty else ben
    lines.append(
        "Injury beneficiaries (carries): "
        + (
            " · ".join(
                f"{r['Name']} ({r['Position']}, +{r['xfp_gain']:.1f} xFP/G"
                + (
                    f", priced in: {r['PricedIn']}"
                    if isinstance(r.get("PricedIn"), str) and r["PricedIn"]
                    else ""
                )
                + ")"
                for _, r in confirmed.iterrows()
            )
            or "none"
        )
    )
    mu = inputs.matchups
    worst = []
    if not mu.empty:
        for pos in POSITIONS:
            part = mu[(mu["Position"] == pos) & (mu["Group"] == "bottom")]
            if not part.empty:
                low = part.sort_values("Score", ascending=True).iloc[0]
                worst.append(f"{pos} {low['Team']} vs {low['Opp']}")
    lines.append("Toughest offense per position: " + (" · ".join(worst) or "none"))
    return lines
