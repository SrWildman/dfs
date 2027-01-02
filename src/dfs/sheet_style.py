"""Presentation-only styling for the workbook: widths, freeze panes, number
formats, header treatment, conditional-format chips, tab colour/order/
visibility.

Deliberately scoped to things that CANNOT invalidate a hardcoded position.
Nothing here inserts, deletes, moves or renames a column, row or tab, and
nothing writes a cell value -- so no VLOOKUP index, no `LINEUPS_NAME_BLOCKS`
range, no `bankroll.cash.header_row`, and no `tab_mappings` entry can be
broken by running any of it. That is the whole design constraint; if a
future addition here needs to move something, it belongs in a different
module with a changelog entry attached.

Column positions are derived from `derived.EDGE_COLUMNS` rather than written
as literal letters, for the same reason `sheet_links.py` derives its VLOOKUP
indices: when that list changes, this file follows it instead of silently
formatting the wrong column.

Re-runnable. Every styling function clears the tab's existing conditional
formats (and, where relevant, its column groups/banding) before adding its
own, so running twice leaves the same result as running once rather than
stacking duplicate rules -- verified directly by `dfs setup audit-style`.

`polish_edge()` applies EdgeRaw's frozen header and its colour scales as
part of this pass -- the standalone `dfs sheets format-edge` command that
used to apply a couple of these effects on its own was removed once
`polish` fully superseded it (nothing else called it, and maintaining two
implementations of the same colour scales was pure drift risk).

VISUAL GRAMMAR -- the whole workbook obeys this, not just EdgeRaw. If a new
tab or column needs styling, it fits one of these; if it doesn't, that's a
sign the new thing needs a new rule stated here, not a one-off in whatever
function happens to touch it first.

- Dark header (`_HEADER_FMT`, #20262F/white/bold) means "this row is a
  table header." Nothing else in the workbook uses this fill.
- Pale yellow (`INPUT_BG`, #FFFDF5) means "you type here" -- and is the
  ONLY thing that means that, with ONE exception: Lineups' Name column is
  typed but plain white, so the correlation tints read against one backdrop
  (`polish_lineups_identity_cells`). Pale yellow marks EdgeRaw's Pool
  column, Player Pool's own add-a-player control cell
  (`sheet_pool_control.ensure_pool_control_row`), Exposure's Target column,
  and the pool deck's B1/D1/F1 controls (`polish_pool_deck`). Everywhere
  else is a formula; if it isn't pale yellow (or Lineups' Name column),
  don't type into it.
- Red -> yellow -> green (`GRAD_MIN`/`GRAD_MID`/`GRAD_MAX`, via
  `add_color_scale`) means "more is better," for the decision numbers
  named in `FIELD_COLOR_SCALES`/`FIELD_FORMATS`. Reversed (max color at the
  low end) for a rank column, where 1st is best. A true diverging scale
  (`mid_type="NUMBER", mid_value="0"`, white midpoint) is for a signed
  delta where zero -- not the median -- is the meaningful center: ImpliedMove,
  TotMove, SpdMove and Spread, nowhere else.
- White -> amber -> red (`WARM_MIN`/`WARM_MID`/`WARM_MAX`, kind `_WARM`) is
  the ONE exception to "more is better": ownership (`Own%` -- Phase 6,
  Part 2 unified EdgeRaw's own `ProjOwn` and Player Pool/Lineups' own
  `Rstr%` into this one shared name). High ownership is chalk -- a caution,
  not a quality -- so it never gets the green=good treatment, and
  deliberately reuses `WARN_BG`/`CRIT_BG`'s exact hues rather than
  inventing a fourth palette, so it still reads as the workbook's existing
  warning language.
- Flat grey (`ZERO_GREY_BG`) on an exact `0` in a `ZERO_EXCLUDED_COLUMNS`
  column (`Own%`) means "no real value yet," not
  "the worst of the range" -- a real, common zero (unpublished ownership
  reads 0 for the whole slate until midweek) would otherwise anchor a
  gradient's low end and compress everyone else's actual spread into a
  sliver of it. The gradient's own minpoint for these columns is computed
  over non-zero values only (a live `MINIFS` formula), and the grey chip
  is added after the gradient so it wins on an exact zero -- both rely on
  the same insert-at-front behavior described on `FLAG_CHIPS` below.
- Chips (`_chip`, solid background + bold matching text) mark categorical
  STATE only -- Flags, Avail, the Guardrails column, position tints. Never
  put a chip on a number; that's what the colour scales are for.
- Grey (`INK_MUTED`) on `OwnStatus` (renamed from `LevBasis`, Part 7.9)
  marks a data-freshness note, not a value of its own -- it reads
  "unpublished" while Own% (and therefore Leverage) hasn't been populated
  by TFFB yet this week (see `polish_edge`).
- Colour that doesn't encode a value gets removed, full stop. Banding and
  the position tint are deliberately near-invisible for this reason: they
  carry structure (which row, which position), not a value, so they must
  never compete with a scale or a chip for attention.
"""

from __future__ import annotations

from collections.abc import Sequence

from dfs import perf, sheet_scales
from dfs.cash_core import UNDER
from dfs.derived import (
    ALL_PCT_COLUMNS,
    CHALK_OWNERSHIP_THRESHOLD,
    EDGE_DATA_OFFSET,
    EDGE_ONLY_LABELS,
    EDGE_SHEET_ORDER,
    SPLIT_TFFB_HIGH,
    SPLIT_TFFB_LOW,
    ZONE_LABELS,
    edge_last_letter,
    edge_sheet_index,
    edge_sheet_letter,
)
from dfs.line_movement import FLAG_IMPL_DOWN, FLAG_IMPL_UP
from dfs.lineups import DK_UPLOAD_EXTRA_HEADERS, DK_UPLOAD_HEADER
from dfs.models import ROSTER_SLOTS
from dfs.sheet_color_scales import (
    BLOCK_BAD,
    BLOCK_DIFF,
    BLOCK_GOOD,
    BLOCK_ORANGE,
    BLOCK_OWN,
    BLOCK_RED,
    FIELD_COLOR_SCALES,
    GRAD_MAX,
    GRAD_MID,
    GRAD_MIN,
    WHITE,
    column_rule_specs,
    diverging_anchor_kwargs,
    grouped_column_rule_specs,
)
from dfs.sheet_column_notes import (
    BOARD_NOTES,
    ISSUES_FLEX_NOTE,
    ISSUES_SLOT_NOTE,
    ISSUES_TOTAL_NOTE,
    SLATE_GAME_NOTES,
    SLATE_TEAMS_NOTES,
    apply_header_notes,
    edgeraw_notes,
    player_tab_notes,
)
from dfs.sheet_columns import BUILD_WIDTHS, INTERNAL
from dfs.sheet_consider import CONSIDER_BG, add_consider_rule, consider_formula, listed_formula
from dfs.sheet_edge_header import ensure_trailing_headers
from dfs.sheet_lineup_keys import LINEUP_KEY_HEADER
from dfs.sheet_lineup_sim import TOTAL_SUM_HEADERS, sim_slots
from dfs.sheet_links import LINKED_EDGE_COLUMNS, PLAYER_POOL_RAW_TAB
from dfs.sheet_pool_cells import POOL_COLUMN_WIDTH, POOL_OPTIONS
from dfs.sheet_views import (
    BANNER_START_COL,
    BOARD_BUSTCUT_COL_INDEX,
    BOARD_CHALK_COL,
    BOARD_CHALK_COLHEADER,
    BOARD_CHALK_COLHEADER_ROW,
    BOARD_CHALK_FIRST_ROW,
    BOARD_CHALK_HEADER_ROW,
    BOARD_CHALK_LAST_ROW,
    BOARD_CHALK_POSITION_ROWS,
    BOARD_CHECK_COLHEADER_ROW,
    BOARD_CHECK_FIRST_ROW,
    BOARD_CHECK_HEADER_ROW,
    BOARD_CHECK_LAST_ROW,
    BOARD_ID_COL,
    BOARD_LIKES_COLHEADER_ROW,
    BOARD_LIKES_FIRST_ROW,
    BOARD_LIKES_HEADER_ROW,
    BOARD_LIKES_LAST_ROW,
    BOARD_LIST_COLHEADER,
    BOARD_LIST_NAME_COL,
    BOARD_LIST_POOL_COL,
    BOARD_MAX_VISIBLE_COL_INDEX,
    BOARD_POOL_COL,
    BOARD_POOL_COLHEADER,
    BOARD_POOL_COLHEADER_ROW,
    BOARD_POOL_FIRST_ROW,
    BOARD_POOL_GAP_ROW,
    BOARD_POOL_HEADER_ROW,
    BOARD_POOL_LAST_ROW,
    BOARD_PORTFOLIO_ROW,
    BOARD_QUEUE_COLHEADER_ROW,
    BOARD_QUEUE_FIRST_ROW,
    BOARD_QUEUE_HEADER_ROW,
    BOARD_QUEUE_LAST_ROW,
    BOARD_SLATE_COL,
    BOARD_SLATE_COLHEADER,
    BOARD_SLATE_COLHEADER_ROW,
    BOARD_SLATE_FIRST_ROW,
    BOARD_SLATE_GAMEID_COL_INDEX,
    BOARD_SLATE_GPSCHK_COL,
    BOARD_SLATE_HEADER_ROW,
    BOARD_SLATE_LAST_ROW,
    BOARD_STACK_COL,
    BOARD_STACK_COLHEADER_ROW,
    BOARD_STACK_FIRST_ROW,
    BOARD_STACK_HEADER_ROW,
    BOARD_STACK_LAST_ROW,
    BOARD_STACK_SALARY_COLS,
    BOARD_STACKS_COLHEADER,
    BOARD_STACKS_COLHEADER_ROW,
    BOARD_STACKS_HEADER_ROW,
    BOARD_STACKS_LAST_ROW,
    SLATE_COL,
    SLATE_GAME_FIRST_ROW,
    SLATE_GAME_LAST_ROW,
    SLATE_GPS_CHECK_COL,
    SLATE_GPS_CHECK_COL_INDEX,
    SLATE_ON_SLATE_COL,
    SLATE_TEAMS_COLHEADER,
    SLATE_TEAMS_COLHEADER_ROW,
    SLATE_TEAMS_FIRST_ROW,
    SLATE_TEAMS_HEADER_ROW,
    SLATE_TEAMS_LAST_ROW,
    apply_queue_pool_dropdown,
    apply_queue_visibility,
    queue_player_count,
    size_slate_shape,
    used_queue_rows,
)
from dfs.sheets import SheetsClient, column_letter
from dfs.sources.edge import POOL_COLUMN, POOL_HEADER

# Rows to format on the big tabs. EdgeRaw currently carries ~743 players;
# 1000 is the provisioned depth and costs nothing to format past the data.
EDGE_ROWS = 1000
POOL_RAW_ROWS = 987

# ---------------------------------------------------------------------------
# Palette. Sheets wants 0-1 floats, not hex.
# ---------------------------------------------------------------------------


def _rgb(hex_str: str) -> dict:
    h = hex_str.lstrip("#")
    return {
        "red": int(h[0:2], 16) / 255,
        "green": int(h[2:4], 16) / 255,
        "blue": int(h[4:6], 16) / 255,
    }


INK = _rgb("#12161C")
INK_MUTED = _rgb("#798494")
# WHITE lives in sheet_color_scales.py now (imported above) -- shared with
# every diverging-scale rule's own white midpoint.
HEADER_BG = _rgb("#20262F")
BAND_BG = _rgb("#F7F8FA")

OK_BG, OK_FG = _rgb("#DCEBE3"), _rgb("#15704A")
WARN_BG, WARN_FG = _rgb("#F7E9CF"), _rgb("#8F5406")
CRIT_BG, CRIT_FG = _rgb("#F8DEDA"), _rgb("#A22C23")
FLAT_BG, FLAT_FG = _rgb("#E7EBF0"), _rgb("#4A5563")

# The ONE cue for "you type here", everywhere in the workbook -- see the
# visual-grammar docstring below. Every typed cell uses this and nothing
# else uses it: EdgeRaw's Pool column, Player Pool's add-a-player control
# cell, Lineups block column A, Exposure's Target column, and the pool
# deck's B1/D1/F1 controls.
INPUT_BG = _rgb("#FFFDF5")

# GRAD_MIN/MID/MAX live in sheet_color_scales.py now (imported above).

# Tab families -- the same four-way taxonomy already in the sheet, just
# desaturated so the strip reads as a system instead of a highlighter set.
FAMILY_COLORS = {
    "decide": _rgb("#3F6E8C"),
    "build": _rgb("#A93B30"),
    "money": _rgb("#15704A"),
    "contest": _rgb("#856508"),
    "feed": _rgb("#79356F"),
}

_HEADER_FMT = {
    "backgroundColor": HEADER_BG,
    "textFormat": {"bold": True, "foregroundColor": WHITE, "fontSize": 10},
    "verticalAlignment": "MIDDLE",
    "horizontalAlignment": "LEFT",
}
# Public alias -- sheet_audit.py reuses this exact style so it can check
# a header's colour against what polish actually applied, without
# duplicating the color/weight choices in two places.
HEADER_FMT = _HEADER_FMT

_TITLE_FMT = {"textFormat": {"bold": True, "fontSize": 13, "foregroundColor": INK}}


def _chip(bg: dict, fg: dict) -> dict:
    return {"backgroundColor": bg, "textFormat": {"bold": True, "foregroundColor": fg}}


def _num(pattern: str, type_: str = "NUMBER") -> dict:
    return {"numberFormat": {"type": type_, "pattern": pattern}}


# ---------------------------------------------------------------------------
# FIELD_FORMATS -- the single source of truth for "what does this field look
# like", keyed by header TEXT. Every tab in the workbook that shows a given
# field applies the SAME entry here, whether that tab discovers its header
# dynamically (`apply_field_formats`, used by EdgeRaw and the builder tabs)
# or is an authored view with a literal layout (Board/Slate Grid/Exposure/
# Movement/Bankroll, which reference these constants directly rather than
# re-deriving their own `_num(...)` call). Before this existed, the exact
# same field (e.g. `Pts`) could be `General` in one place and `0.0` in
# another purely because two different dicts had drifted -- measured for
# real in the Lineups pool deck, whose window sat directly above block rows
# using a different format for the same column. Keys are the header text a
# tab actually prints, so aliases for the same concept (`Pts` vs `ProjPts`,
# `Ceil` vs `Ceiling`, `DK Sal` vs `Salary`) each get their own entry
# pointing at an equivalent format rather than being normalized away --
# normalizing header text is a structural change this file deliberately
# never makes (see the module docstring).
FIELD_FORMATS = {
    # Id is a raw DraftKings player ID, never meant to be looked at
    # (hidden outright on EdgeRaw, collapsed into the INTERNAL group
    # elsewhere) -- but it's also the exact string `sources/edge.py`'s
    # pre_upload/post_upload match Pool ticks by across a sync, and with
    # no explicit format here it silently inherited a stray "0.0" pattern
    # from wherever it happened to sit before Phase 3 moved it (carried
    # along by `moveDimension`, the same way a stale formula or column
    # group can be -- see CONTRIBUTING.md's Phase 3 changelog). Every
    # real Id rendered as e.g. "44133074.0" instead of "44133074", so a
    # tick captured before a sync never matched the freshly-written Id
    # string after it -- found live, a second real cause of the same
    # "every Pool tick vanished" symptom `sheet_links.py`'s Id-position
    # fix already covered once. A plain integer format closes this for
    # good, the same "derive/set explicitly, never inherit" rule as
    # every other field here.
    "Id": _num("0"),
    "DK Sal": _num("$#,##0", "CURRENCY"),
    "Salary": _num("$#,##0", "CURRENCY"),
    "Pts": _num("0.0"),
    "ProjPts": _num("0.0"),
    "AggPts": _num("0.0"),
    # Edge Finder (2026-10-07). The three probabilities are 0-100 numbers with a literal "%" suffix (the
    # Expl% pattern, so Sheets does not multiply them by 100); Floor/CeilM are points; xFP/G is points
    # per game. `Edge` is text and has no format.
    "CalPts": _num("0.0"),
    "EspnPts": _num("0.0"),  # shadow sources (EdgeRaw only)
    "PropPts": _num("0.0"),
    # Field ownership shadow (2026-10-20): fractions, like Own%.
    "GppOwn": _num("0.0%", "PERCENT"),
    "CashOwn": _num("0.0%", "PERCENT"),
    "OurOwn": _num("0.0%", "PERCENT"),
    # EdgeRaw's one-place columns (2026-10-21): the source projections are points, TPRR~ and the L5 snap share
    # are fractions, the per-$1k rates carry two decimals and PriceGap is a signed z-score.
    "SleeperPts": _num("0.0"),
    "FantasyProsPts": _num("0.0"),
    "TPRR~": _num("0.0%", "PERCENT"),
    "xFP Rec%": _num("0%", "PERCENT"),
    "TPRR~ L3": _num("0.0%", "PERCENT"),
    "xFP Szn": _num("0.0"),
    "xFP trend": _num("+0.0;-0.0;0.0"),
    "xFP/$": _num("0.00"),
    "Tgt/$": _num("0.00"),
    "HVT/$": _num("0.00"),
    "PriceGap": _num("+0.0;-0.0;0.0"),
    "Snap% L5": _num("0.0%", "PERCENT"),
    "Tgt L5": _num("0.0"),
    "Car L5": _num("0.0"),
    "DK L5": _num("0.0"),
    "Hit3x%": _num('0"%"'),
    "Boom%": _num('0"%"'),
    "Bust%": _num('0"%"'),
    "Floor": _num("0.0"),
    "CeilM": _num("0.0"),
    "xFP/G": _num("0.0"),
    "Ceil": _num("0.0"),
    "Ceiling": _num("0.0"),
    "O/U": _num("0.0"),
    "OU": _num("0.0"),
    "OverUnder": _num("0.0"),
    "Team Implied": _num("0.0"),
    "GameEnv": _num("0.0"),
    # Part C, C7 (2026-09-25): Pace is a real seconds-per-snap number
    # (typically 25-40). PROE is a raw points-of-pass-rate-over-expected
    # number (can be negative), same "no % sign" convention CeilPct/
    # ValAdj/GameEnv already use for a 0-100-ish score that isn't a true
    # fraction. Expl% IS a literal share, already on a 0-100 scale
    # (`team_metrics.team_explosive_pct` multiplies by 100 itself) rather
    # than the 0-1 fraction PERCENT-type formatting expects (Own%/Snap%) --
    # a literal "%" suffix text on the plain number, same pattern Wind's
    # own `mph` suffix uses, avoids Sheets re-multiplying it by 100.
    "Pace": _num('0.0" s"'),
    "PROE": _num("0.0"),
    "Expl%": _num('0.0"%"'),
    "Total": _num("0.0"),
    "Leverage": _num("0.0"),
    "CeilPct": _num("0.0"),
    # Third real instance of the exact incident described in `Id`'s own
    # comment above (2026-09-16): OppPosRank, newly added to EDGE_COLUMNS
    # right before Stadium, landed on the physical column two prior
    # reorders had left Stadium sitting on -- itself carrying a STALE
    # "0 \"mph\"" format inherited from Wind's position two reorders
    # before that. Invisible the whole time Stadium (plain text) sat
    # there, since a number format never affects how text renders; it
    # surfaced the instant a real NUMBER (OppPosRank's rank) occupied
    # that cell, rendering a real rank like 11 as "11 mph". A plain
    # integer format here means every future reorder resets it via
    # `apply_field_formats`, rather than silently inheriting whatever a
    # stale physical column happened to carry.
    "OppPosRank": _num("0"),
    "OppEPA": _num("0.000"),
    # Part 7.4: a plain integer rank (1, 2, 3...), same reasoning as
    # OppPosRank above -- a future reorder resets this via
    # apply_field_formats rather than inheriting a stale physical
    # column's format.
    "TmRank": _num("0"),
    "Spread": _num('"+"0.0;"-"0.0;0.0'),
    "ImpliedMove": _num('"+"0.0;"-"0.0;0.0'),
    "TotMove": _num('"+"0.0;"-"0.0;0.0'),
    "SpdMove": _num('"+"0.0;"-"0.0;0.0'),
    # Slate Grid/Board Slate shape only: GPS is a 1-5 score (never negative).
    "GPS": _num("0.00"),
    # Slate Grid's TEAMS section (2026-10-02). EPA per play is a small signed number, three
    # decimals like `OppEPA`; "Implied" is a Vegas implied team total like `Team Implied`.
    "Implied": _num("0.0"),
    "Off EPA/play": _num("0.000"),
    "Off EPA/pass": _num("0.000"),
    "Off EPA/rush": _num("0.000"),
    "Opp Def EPA/pass": _num("0.000"),
    "Opp Def EPA/rush": _num("0.000"),
    "Val": _num("0.00"),
    # A3 (2026-09-22): ValAdj is a 0-100 within-position percentile blend
    # now, not a raw points residual -- same one-decimal format as
    # CeilPct/GameEnv, its fellow 0-100 scores, not Val/CeilVal's 0.00.
    "ValAdj": _num("0.0"),
    # Value plays (2026-12-08): points over (or under) what his salary buys, signed like PriceGap.
    "vs Price": _num("+0.0;-0.0;0.0"),
    "CeilVal": _num("0.00"),
    # Phase 6, Part 2: EdgeRaw's own ProjOwn and the other three tabs'
    # native Rstr% are unified into one shared "Own%" name -- previously
    # two different stored scales (EdgeRaw: a raw percentage-as-number;
    # the others: a true fraction, `.../100` in their own native formula)
    # under two different formats. `derived.build_edge_frame` now divides
    # EdgeRaw's own value by 100 too, so both sides are true fractions and
    # can share this one PERCENT format.
    "Own%": _num("0.0%", "PERCENT"),
    "Snap%": _num("0.0%", "PERCENT"),
    # Usage volume (2026-10-02). Shares are true fractions like Snap%/Own%; WOPR is a plain
    # score (nflverse's own 1.5 x target share + 0.7 x air-yards share, ~0-1.5); the two
    # per-game counts carry two decimals (a 3-game average of whole touches).
    "Tgt%": _num("0.0%", "PERCENT"),
    "Rush%": _num("0.0%", "PERCENT"),
    "WOPR": _num("0.00"),
    "RZ/G": _num("0.00"),
    "HVT/G": _num("0.00"),
    "% of Cap": _num("0.0%", "PERCENT"),
    "Exposure": _num("0.0%", "PERCENT"),
    "Target": _num("0.0%", "PERCENT"),
    "vs Target": _num("0.0%", "PERCENT"),
    "H2H %": _num("0.0%", "PERCENT"),
    "Wind": _num('0" mph"'),
    "Gust": _num('0" mph"'),
    # Part 7.5: Lineups-only lineup-metrics block (Round 5 1c trimmed it to
    # these two).
    "Games": _num("0"),
    "Min Unique": _num("0"),
}


# ---------------------------------------------------------------------------
# One alignment rule (Sam, 2026-10-02): text left, numbers right, and a header
# sits the way its column does. Before this, Player Pool/Lineups had numbers
# left, centred and unset in the same tab, with every header left. Derived from
# the column's declared format, never from sample data: a column that is blank
# today (empty pool, empty week) must still align correctly when it fills.
#
# The one exception is Sam's: coloured pills and icon links (`CENTERED_COLUMNS`)
# stay centred, header included. `Issues` is text with chips but was not in that
# list when the rule was agreed, so it stays an ordinary text column.
# ---------------------------------------------------------------------------
CENTERED_COLUMNS = frozenset(
    {"Avail", "Flags", "Venue", "Pool", "OwnStatus", "Edge ↗", *ZONE_LABELS, *EDGE_ONLY_LABELS}
)
_NUMERIC_FORMAT_TYPES = frozenset({"NUMBER", "CURRENCY", "PERCENT"})
# Numbers with no FIELD_FORMATS entry: Player Pool's `Used` count and the hidden
# within-position percentile helpers.
NUMERIC_UNFORMATTED_COLUMNS = frozenset({"Used", *ALL_PCT_COLUMNS.values()})


def column_alignment(name: str) -> str:
    """LEFT / RIGHT / CENTER for the column headed `name` (see the block above)."""
    if name in CENTERED_COLUMNS:
        return "CENTER"
    fmt = FIELD_FORMATS.get(name)
    is_number = name in NUMERIC_UNFORMATTED_COLUMNS or (
        fmt is not None and fmt.get("numberFormat", {}).get("type") in _NUMERIC_FORMAT_TYPES
    )
    return "RIGHT" if is_number else "LEFT"


def apply_column_alignment(
    client: SheetsClient, tab: str, header: list, *, header_rows: list[int], data_start: int, last_row: int
) -> int:
    """Set `column_alignment` on every column of `header`: the data rows and each
    row in `header_rows` (the real header plus Lineups' repeats). Neighbouring
    columns with the same alignment share one request. Touches only
    `horizontalAlignment`, so fills, fonts and number formats are left alone.
    Run it after the header fill is applied, and before the chip/zone helpers
    (which only ever set CENTER, the same thing this does for their columns).
    Returns how many columns were set."""
    runs: list[tuple[str, int, int]] = []  # (alignment, first col index, last col index)
    for i, name in enumerate(header):
        alignment = column_alignment(str(name))
        if runs and runs[-1][0] == alignment and runs[-1][2] == i - 1:
            runs[-1] = (alignment, runs[-1][1], i)
        else:
            runs.append((alignment, i, i))
    for alignment, first, last in runs:
        first_letter, last_letter = column_letter(first), column_letter(last)
        fmt = {"horizontalAlignment": alignment}
        client.format_range(tab, f"{first_letter}{data_start}:{last_letter}{last_row}", fmt)
        for row in header_rows:
            client.format_range(tab, f"{first_letter}{row}:{last_letter}{row}", fmt)
    return len(header)


def apply_field_formats(
    client: SheetsClient, tab: str, header: list, *, header_row: int, last_row: int
) -> int:
    """Format every column in `header` whose text is a FIELD_FORMATS key.
    `header` is the tab's own header row, already read (or, for EdgeRaw,
    known from EDGE_COLUMNS without a read -- see `polish_edge`) so this
    never assumes a column's position. Returns how many columns matched,
    for callers' own status lines."""
    applied = 0
    data_start = header_row + 1
    for i, name in enumerate(header):
        fmt = FIELD_FORMATS.get(name)
        if not fmt:
            continue
        letter = column_letter(i)
        client.format_range(tab, f"{letter}{data_start}:{letter}{last_row}", fmt)
        applied += 1
    return applied


# ---------------------------------------------------------------------------
# FIELD_COLOR_SCALES -- the "one visual policy" (Fix 2.1): every tab that
# shows a given field gets the SAME colour scale, found by header text the
# same way FIELD_FORMATS already works. Before this existed, EdgeRaw,
# Player Pool and Lineups each scaled a different set of columns -- some of
# it written by this codebase (EdgeRaw's own six, plus the three
# `sheet_links.link_edge_columns` puts on every EdgeRaw-linked block),
# the rest hand-applied directly in the browser at various points and never
# reconciled, including one rule that colour-scaled `Venue` (`H`/`R` text)
# as if it were a quantity. Replaces the old per-tab `EDGE_COLOR_SCALES`
# tuple entirely.
#
# `_GRADIENT`/`_DIVERGING`/`_REVERSED`/`_WARM`/`WARM_MIN`/`WARM_MID`/
# `WARM_MAX`/`FIELD_COLOR_SCALES`/`ZERO_EXCLUDED_COLUMNS`/`ZERO_GREY_BG` all
# live in `sheet_color_scales.py` now (imported above) -- see that
# module's own docstring for why (PROMPT_BOARD_FIXES.md item 7,
# 2026-09-25: `sheet_links.py`/`sheet_pool_resize.py` need the same
# `_scale_rule_specs` dispatch, and importing it FROM here would be
# circular).
# Phase 4 (4.1): EdgeRaw is sorted by Leverage, not grouped by position --
# one gradient across the whole 743-row tab paints every DST red next to
# a QB's real 27 points. Rather than add a second per-position-scaled
# copy of these columns, EdgeRaw skips scaling its raw, position-skewed
# player-performance metrics entirely and relies on the already-
# percentile CeilPct/Leverage instead (recommended over adding new
# percentile columns for Pts/Ceil, since those already exist). Player
# Pool/Lineups don't need this exclusion -- they scale per position/
# lineup block (`apply_grouped_color_scales`), where a raw Pts/Ceil
# comparison is exactly the right one.
#
# Round 5 item 3 REMOVED this exclusion: every metric is a gradient over its whole column
# on every tab, EdgeRaw included, so nothing needs skipping. Kept as an empty set so
# `skip=` call sites and tests stay valid.
EDGE_UNSCALED_PLAYER_METRICS: frozenset[str] = frozenset()

# Colour only what decides something (Sam, usability build item 17, 2026-12-10): on Player Pool and Lineups
# no column has a heat scale but `vs Price` (green over 0, red under); `CashOwn` and `GppOwn` turn orange from
# 20% (`apply_ownership_orange`). Every other tab keeps its scales.
GROUPED_TAB_SCALED_COLUMNS = frozenset({"vs Price"})
GROUPED_TAB_UNSCALED_COLUMNS: frozenset[str] = frozenset(FIELD_COLOR_SCALES) - GROUPED_TAB_SCALED_COLUMNS
OWNERSHIP_ORANGE_COLUMNS = ("CashOwn", "GppOwn")

# Deliberately absent from FIELD_COLOR_SCALES: `Salary`/`DK Sal` -- a
# constraint, not a quality; scaling it would imply cheap is good.
# `GameID`/`TmRank` (Part 7.4) too -- GameID is an identifier, not a
# quantity; TmRank is a crude target-hierarchy PROXY (salary rank within
# team+position), and colour-scaling it would visually imply it's a
# measured quality worth ranking by, which docs/CALCULATIONS.md
# explicitly warns against reading it as.

# ZERO_EXCLUDED_COLUMNS/ZERO_GREY_BG live in sheet_color_scales.py now
# (imported above), alongside FIELD_COLOR_SCALES itself.


def field_scale_specs(
    tab: str,
    columns: list[tuple[int, str]],
    data_start: int,
    last_row: int,
    *,
    header: list,
    stored: bool = False,
) -> tuple[list[dict], list[str], list[dict]]:
    """`(gradient_specs, their column names, boolean_specs)` for `columns` (index, name) of one tab."""
    gradients: list[dict] = []
    names: list[str] = []
    booleans: list[dict] = []
    for i, name in columns:
        found, rules = column_rule_specs(
            name,
            column_letter(i),
            data_start,
            last_row,
            header=header,
            anchors_on=sheet_scales.quoted(tab) if stored else "",
        )
        gradients += found
        names += [name] * len(found)
        booleans += rules
    return gradients, names, booleans


def stored_anchor_rows(tab: str, header: list, last_row: int, *, skip: frozenset[str] = frozenset()) -> list:
    """What `Scales` must hold for `tab` (`sheet_scales.drift` compares it with the sheet)."""
    columns = [(i, n) for i, n in enumerate(header) if FIELD_COLOR_SCALES.get(n) and n not in skip]
    specs, names, _ = field_scale_specs(tab, columns, 2, last_row, header=header, stored=True)
    return sheet_scales.anchor_rows(specs, names)


def apply_field_color_scales(
    client: SheetsClient,
    tab: str,
    header: list,
    *,
    header_row: int,
    last_row: int,
    skip: frozenset[str] = frozenset(),
    store_anchors: bool = False,
) -> int:
    """Colour-scale every column in `header` whose text is a
    FIELD_COLOR_SCALES key (except any name in `skip` -- see
    EDGE_UNSCALED_PLAYER_METRICS). Clears each matched column's own conditional
    formats first, scoped to BOTH that column AND this exact data range
    (`header_row+1`..`last_row`) -- though the real cleanup of a tab's
    pre-existing mess is its caller's whole-tab `clear_conditional_formats`
    (see `polish_edge`/`polish_builder_tab`), since a hand-applied rule can
    span multiple columns at once and a column-scoped clear alone can't
    reliably catch that.

    Fix A2, found live: a column-ONLY clear here (no row scoping) doesn't
    just clear THIS call's own prior rule -- it deletes every rule on that
    column regardless of row, including a DIFFERENT caller's rule covering
    different rows on the exact same column. `polish_pool_deck` calls this
    for the pool deck's own narrow window (rows 4-9) right after
    `polish_builder_tab` has just color-scaled the same columns across the
    20 real lineup blocks below (rows 12-268) -- a column-only clear from
    the deck's own call silently deleted the blocks' already-correct
    gradient on every single `dfs setup polish` run, which is why
    Lineups' real blocks had chips (Flag/Avail/Venue, cleared by
    `polish_guardrails`/`polish_builder_tab` itself with different scoping)
    but never any colour scale. Scoping the clear to both column and row
    range means each caller's own clear can only ever touch its own rule.
    `store_anchors` works each gradient's ends and middle out once, on the hidden `Scales` tab
    (`sheet_scales`), instead of in the rule: for EdgeRaw and PlayerPoolRaw, where Sheets otherwise works
    them out again for every coloured cell and a sync waits over a minute for it.

    Returns how many columns matched, for callers' own status lines.
    """
    data_start = header_row + 1
    scaled_columns = [
        (i, name) for i, name in enumerate(header) if FIELD_COLOR_SCALES.get(name) and name not in skip
    ]
    # One read, one delete for every column (item 2) -- see
    # `SheetsClient.clear_conditional_formats_for`.
    client.clear_conditional_formats_for(
        tab, [(column_letter(i), (data_start, last_row)) for i, _name in scaled_columns]
    )
    # One gradient per column over the whole column (value-based, so it follows any sort or
    # filter) plus the grey zero chip, collected and sent in two batched calls. Gradients
    # first, then booleans, so the chip lands above any gradient on the same column.
    gradient_specs, gradient_names, boolean_specs = field_scale_specs(
        tab, scaled_columns, data_start, last_row, header=header, stored=store_anchors
    )
    if store_anchors:
        gradient_specs = sheet_scales.store_anchors(client, tab, gradient_specs, gradient_names)
    client.add_color_scales(tab, gradient_specs)
    client.add_boolean_rules(tab, boolean_specs)
    return len(scaled_columns)


def apply_grouped_color_scales(
    client: SheetsClient,
    tab: str,
    header: list,
    groups: list[tuple[int, int]],
    *,
    skip: frozenset[str] = frozenset(),
) -> int:
    """Player Pool (per position) / Lineups (per lineup) colouring.

    One set of rules per column across ALL the blocks (`grouped_column_rule_specs`): the player
    metrics are stepped by their hidden within-position percentile helper (linked from EdgeRaw),
    so a player is the same colour on every tab, and the other columns are one gradient over the
    union of the blocks. (Round 5 item 3 removed the old one-rule-per-block scaling that made the
    same number a different colour on each tab.) Header and totals rows between/below the blocks
    hold text or blanks, which no step matches. Returns how many columns were coloured."""
    columns = [
        (i, name) for i, name in enumerate(header) if FIELD_COLOR_SCALES.get(name) and name not in skip
    ]
    # One read, one delete for every column (item 2).
    client.clear_conditional_formats_for(
        tab, [(column_letter(i), (start, end)) for start, end in groups for i, _name in columns]
    )
    gradient_specs: list[dict] = []
    boolean_specs: list[dict] = []
    for i, name in columns:
        gradient, booleans = grouped_column_rule_specs(name, column_letter(i), groups, header=header)
        if gradient is not None:
            gradient_specs.append(gradient)
        boolean_specs += booleans
    client.add_color_scales_multi_range(tab, gradient_specs)
    client.add_boolean_rules(tab, boolean_specs)
    return len(columns)


def apply_ownership_orange(
    client: SheetsClient, tab: str, header: list, groups: list[tuple[int, int]]
) -> int:
    """`CashOwn` and `GppOwn` orange from `CHALK_OWNERSHIP_THRESHOLD` (20%) up, player rows only."""
    specs = []
    for name in OWNERSHIP_ORANGE_COLUMNS:
        if name not in header:
            continue
        letter = column_letter(header.index(name))
        specs += [
            {
                "a1_range": f"{letter}{start}:{letter}{end}",
                "condition_type": "NUMBER_GREATER_THAN_EQ",
                "values": [f"{CHALK_OWNERSHIP_THRESHOLD:g}"],
                "fmt": {"backgroundColor": BLOCK_ORANGE},
            }
            for start, end in groups
        ]
    client.add_boolean_rules(tab, specs)
    return sum(name in header for name in OWNERSHIP_ORANGE_COLUMNS)


# ---------------------------------------------------------------------------
# EdgeRaw (Direction B)
# ---------------------------------------------------------------------------

# Pixel widths by EdgeRaw column NAME, not letter -- so a reordered
# EDGE_COLUMNS still gets the right width on the right column.
EDGE_WIDTHS = {
    "Id": 90,
    # Round 5 item 3 / item 6: hidden helper columns, but every column still gets
    # an explicit width so the widths audit has nothing unmanaged to flag.
    **{pct: 80 for pct in ALL_PCT_COLUMNS.values()},
    "NameKey": 150,
    # Part B widths-audit extension (2026-09-22): EdgeRaw's own checkbox
    # column had NO explicit width anywhere in code -- the exact
    # "unmanaged column" class the new sheet_audit.py check exists to
    # catch. Matches its actual current live width (found fine, not
    # truncated), just centralizes it instead of leaving it to chance.
    "Pool": 90,
    "Name": 165,
    # Phase 6, Part 1.5: Position/ProjPts/Ceiling/CeilPct/ProjOwn/Leverage/
    # OverUnder/Spread/GameEnv/OppPosRank all clipped live at their old
    # widths ("Posi", "ProjPt", "Ceilinc", "CeilPc", "ProjO", "Leverag",
    # "OverU", "Spreac", "GameEn", "OppPosRar") -- nothing checked a
    # column's width against its own rendered header text. Widened here;
    # `sheet_audit.py` now has a check so this can't silently regress.
    "Position": 92,
    # Widened from 54 -- NOT in the originally-reported list, but found by
    # actually looking at the rendered sheet (not trusting the pixel
    # heuristic, which said this one was fine): "Team" clipped to "Tearr"
    # live.
    "Team": 66,
    "Opp": 54,
    "Salary": 78,
    "ProjPts": 85,
    "AggPts": 85,  # Part C, C5: same width as ProjPts, right beside it
    # Phase 6, Part 2: renamed from ProjOwn (EdgeRaw's own former name for
    # this column, unified with the other three tabs' Rstr% into one
    # shared "Own%").
    "Own%": 85,
    "Ceiling": 85,
    # Widened from 58 -- found by looking at Lineups' own totals row, not
    # the width-truncation heuristic (which only checks header text):
    # "Remaining" (polish_lineups_totals_rows' text label, placed in this
    # column specifically -- see that function's own docstring) clipped
    # to "Remainin" live. A short numeric Val (e.g. "3.45") never needed
    # this much room; the totals-row label did.
    "Val": 80,
    # Part 7.2: signed residual (e.g. "-3.45"), plus the 6-character
    # header itself -- not in a totals row like Val, no extra padding
    # needed for that.
    "ValAdj": 72,
    "vs Price": 72,  # value plays (2026-12-08): "+12.3" under an 8-character header
    "CeilVal": 68,
    "CeilPct": 85,
    "Leverage": 92,
    # Widened from 74 -- same as Team above, found by looking, not by the
    # heuristic: "LevBasis" clipped to "LevBasi" live. Renamed from
    # LevBasis (Part 7.9).
    "OwnStatus": 90,
    "GameEnv": 90,
    "Pace": 70,
    "PROE": 70,
    "Expl%": 70,
    "OppPosRank": 115,
    "OppEPA": 80,
    # nflverse's own GameId format is "2026_02_DET_BUF" -- season, week,
    # away, home -- up to 15 characters.
    "GameID": 130,
    "TmRank": 70,
    "Stadium": 150,
    "Roof": 76,
    "Wind": 68,
    "Avail": 60,
    # Widened from 96: can hold multiple space-separated tokens (Fix 2.1),
    # e.g. "WIND IMPL↑ LEVERAGE". Renamed from Flag (Part 7.9) -- "Flag"
    # itself is hidden now, single-highest-priority-token only, and
    # doesn't need a width entry.
    "Flags": 170,
    # Widened from 78 (same width as TotMove/SpdMove, 7 chars each) --
    # "ImpliedMove" is 11 characters; Fix 2.2 renamed it from the
    # 8-character "LineMove" without widening its column to match.
    "ImpliedMove": 105,
    "TotMove": 78,
    "SpdMove": 78,
    "GameStart": 132,
    "OverUnder": 105,
    "Spread": 78,
    # Zone labels (2026-09-17): narrow but readable at their own short
    # text -- see `sheet_style._apply_zone_label_style` for the rest of
    # their look (centered, muted, a light tint to read as a divider
    # rather than a data column).
    "SRC": 40,  # the three EdgeRaw-only group labels (2026-10-22)
    "OWN": 40,
    "OPP$": 48,
    "GAME": 52,
    "CEIL": 52,
    "MOVE": 56,
    "WX": 44,
    "USAGE": 56,  # Part C, C6 -- a full word, not a 2-4 letter abbreviation like the others
    "Snap%": 78,
    "Tgt%": 72,
    "WOPR": 72,
    "Rush%": 76,
    "RZ/G": 72,
    "HVT/G": 76,
    # Edge Finder (2026-10-07): appended after NameKey on EdgeRaw.
    "CalPts": 80,
    "EspnPts": 80,
    "PropPts": 80,
    "GppOwn": 80,
    "CashOwn": 80,
    "OurOwn": 80,
    "SleeperPts": 84,
    "FantasyProsPts": 112,
    "Kickoff": 108,
    "TPRR~": 66,
    "TPRR~ L3": 78,
    "xFP Szn": 72,
    "xFP Rec%": 70,
    "xFP trend": 78,
    "xFP/$": 62,
    "Tgt/$": 62,
    "HVT/$": 66,
    "PriceGap": 76,
    "Snap% L5": 80,
    "Tgt L5": 62,
    "Car L5": 62,
    "DK L5": 62,
    "Hit3x%": 80,
    "Boom%": 80,
    "Bust%": 80,
    "Floor": 66,
    "CeilM": 72,
    "xFP/G": 72,
    "Edge": 150,
}

# Phase 6, Part 2 (2026-09-17) overrides Fix 2.9: Stadium/Roof/Wind used
# to be deliberately left ungrouped on EdgeRaw specifically ("Sam wants
# weather visible by default on EdgeRaw itself, where it's the tab you're
# actually reading closely"), unlike the collapsed-by-default treatment
# Lineups/Player Pool already had. Part 2's own goal -- EdgeRaw/Player
# Pool/Lineups look identical, spine visible, everything else one click
# away -- explicitly overrides that: Game/Ceiling detail/Movement/Weather
# all collapse on EdgeRaw now too.
#
# 2026-09-17, later the same day: originally one merged group (OverUnder
# through Wind), since all four zones sat back-to-back with nothing
# native between them and Sheets merges adjacent same-depth groups into
# one regardless (the same reality `sheet_links.link_edge_columns` works
# around for the other three tabs). Split into four independent ranges
# once each zone got its own real label column (`derived.GAME_LABEL`
# etc., see `sheet_columns.py`'s module docstring) immediately before it
# -- a usability fix, not in the original spec: Sam wanted to be able to
# expand just Weather, or just Game, without guessing which unlabeled `+`
# is which. The label itself sits OUTSIDE each tuple's own range,
# deliberately -- collapsing hides everything inside a group's range,
# label included, so a label can only stay visible by never being part of
# what it's labeling.
#
# Id/Flag used to be grouped here too, but neither is genuinely useful to
# look at (a raw DraftKings player ID; a single-token internal duplicate
# of Flags), so both are fully hidden instead (see polish_edge's
# hide_columns call) -- a group would just be a second click for
# something that never needs to come back.
EDGE_COLUMN_GROUPS = [
    # The regroup (2026-10-22): the source projections and the ownership shadow, each behind its own label,
    # right after the spine.
    ("SleeperPts", "PropPts"),
    ("GppOwn", "OurOwn"),
    # Part 7.4 (2026-09-18) added GameID/TmRank to EDGE_COLUMNS right
    # after OppPosRank -- this tuple's own "last" member missed updating
    # at the time, leaving both sitting outside the collapsed GAME range
    # on EdgeRaw specifically (found live: visible immediately after the
    # collapsed group instead of folded into it, unlike Player Pool/
    # Lineups, where `sheet_columns.GAME` already included them).
    ("OverUnder", "TmRank"),
    ("CeilPct", "Bust%"),
    ("ImpliedMove", "Kickoff"),
    ("Stadium", "Wind"),
    # Round 5 1b: USAGE (Snap%) was never grouped -- the "arrow" Sam saw beside it
    # was the hidden Id/Flag columns, not a fold control. One real group, like the rest. It now
    # also holds his last-five averages.
    ("Snap%", "DK L5"),
    ("PriceGap", "TPRR~ L3"),
]

# The only EdgeRaw columns that are hidden outright (everything else is either visible or inside a
# collapsed group above): the id, the single-token flag, the percentile helpers (the colour steps read
# them) and the name key. `polish_edge` hides exactly these and `dfs doctor` checks exactly these.
EDGE_HIDDEN_HELPERS = ("Id", "Flag", *ALL_PCT_COLUMNS.values(), "NameKey")


def edge_group_spans() -> list[tuple[int, int]]:
    """Each EdgeRaw group as a 0-indexed (first, last) sheet-column pair, found by NAME through
    `edge_sheet_index` -- the only way a group may be positioned (slice 5's rule)."""
    return [(edge_sheet_index(first), edge_sheet_index(last)) for first, last in EDGE_COLUMN_GROUPS]


# Muted, per-position backgrounds -- just enough to see position boundaries
# while scanning a list sorted by Leverage, not loud enough to compete with
# the colour scales on the decision columns.
POSITION_TINTS = {
    "QB": _rgb("#ECE7F5"),
    "RB": _rgb("#E5F1E8"),
    "WR": _rgb("#E5EEF7"),
    "TE": _rgb("#FBEEE0"),
    "DST": _rgb("#EEEEEE"),
}

# Same threshold and colour Slate Grid's own Wind/Gust chip uses (see
# style_slate_grid) -- one number, one meaning, everywhere it appears.
WIND_CHIP_THRESHOLD = "15"

# Part 7.10 (2026-09-18): a light per-tag tint on Player Pool's own
# `Pool` column, so the two sort groups (Cash then GPP --
# see `sources.edge.POOL_TYPE_SORT_ORDER`) read as bands at a glance,
# same "muted, don't compete with the Flag chips" policy as
# `POSITION_TINTS` above. A blank Pool cell (shouldn't happen on a real
# Player Pool row -- every row is already someone's pick -- but a
# control-cell add whose EdgeRaw tag lookup came back empty is possible)
# is deliberately left untinted rather than guessed at.
#
# The Week page's colours (usability build item 17): Cash blue, GPP purple (`week_style`'s
# `--cash`, `--gpp`, `--gpp-soft`).
POOL_TAG_TINTS = {
    "Cash": _rgb("#E5EEF7"),
    "GPP": _rgb("#F1EAFA"),
}

# Soft accent used only for "this player is already in your pool" -- applied
# to the Name column alone. A full-row tint was tried and rejected: Sheets
# shows exactly one conditional-format rule per cell, so tinting the whole
# row would silently blank out the six colour scales on every ticked
# player's row instead of coexisting with them.
POOL_TINT_BG = _rgb("#EAF1FB")

# Ordered LEAST urgent first, matching derived._flag_for_row's priority
# (OUT, WIND, IMPL↑/↓, LEVERAGE, CHALK) IN REVERSE. Verified empirically
# against a live sheet's raw `conditionalFormats` metadata: both
# `add_boolean_rule` and `add_color_scale` explicitly pass `"index": 0`,
# so each new rule is inserted at the very FRONT of the sheet's rule list
# -- the LAST one added ends up at index 0, which Sheets checks first.
# That means, for a set of rules added in a loop over this dict, the
# highest-priority entry has to be the one defined LAST, not first, or
# the visual chip on an overlapping cell silently picks the wrong flag.
# This matters now that Flag can hold more than one space-separated token
# (Fix 2.1 -- e.g. "WIND LEVERAGE"): whichever of the matching rules was
# added last wins the cell's colour, so this order must track priority in
# reverse for that colour to actually match what the text says is most
# urgent.
FLAG_CHIPS = {
    "CHALK": _chip(FLAT_BG, FLAT_FG),
    "LEVERAGE": _chip(OK_BG, OK_FG),
    FLAG_IMPL_DOWN: _chip(CRIT_BG, CRIT_FG),
    FLAG_IMPL_UP: _chip(OK_BG, OK_FG),
    "WIND": _chip(WARN_BG, WARN_FG),
    "OUT": _chip(CRIT_BG, CRIT_FG),
    # Part C, C5b: "look closer," not "danger" -- same flat/neutral tone
    # CHALK uses, not a valence colour (unlike IMPL↑/↓, which really is
    # good/bad news, SPLIT is direction-neutral: sources disagreeing isn't
    # itself good or bad). Both arrows share this one tone; the text
    # itself carries the direction, same as LINE's own token text does.
    SPLIT_TFFB_HIGH: _chip(FLAT_BG, FLAT_FG),
    SPLIT_TFFB_LOW: _chip(FLAT_BG, FLAT_FG),
}

# Edge Finder token chips (2026-10-07), on the `Edge` column of every tab that shows it. TEXT_CONTAINS (a
# cell holds several space-separated tokens); the highest-priority rule is added LAST so it wins an
# overlapping cell, same convention as FLAG_CHIPS: INJ+ (strong green) beats the soft ones.
_SOFT_OK_BG, _SOFT_CRIT_BG = _rgb("#EDF5F0"), _rgb("#FBEFED")
# A row holding both a soft green and a soft red token shows the red (caution first).
EDGE_CHIPS = {
    "USAGE↑": _chip(_SOFT_OK_BG, OK_FG),
    "USAGE↓": _chip(_SOFT_CRIT_BG, CRIT_FG),
    "FADE↓": _chip(_SOFT_CRIT_BG, CRIT_FG),
    "INJ+": _chip(OK_BG, OK_FG),
    # R6's one chip per player (`usage_r6`): which way the projection is likely wrong. A trailing "?" means
    # only the weaker (test-led) evidence supports it, so it is drawn flat grey. Later = higher priority, so
    # the "?" forms (which also contain the plain text) win.
    "Proj ▲": _chip(_SOFT_OK_BG, OK_FG),
    "Proj ▼": _chip(_SOFT_CRIT_BG, CRIT_FG),
    "Proj ▲?": _chip(FLAT_BG, FLAT_FG),
    "Proj ▼?": _chip(FLAT_BG, FLAT_FG),
    # The shadow projection's chip (`Props ▲ +4.2`): flat grey both ways, since it only says the props see him
    # differently, not that either number is right. Context only.
    "Props ▲": _chip(FLAT_BG, FLAT_FG),
    "Props ▼": _chip(FLAT_BG, FLAT_FG),
}
# Header text of the model's probability and range columns, muted for a low-projected DST (see
# `probabilities.PROB_DST_LOW_CONFIDENCE_BELOW`): the values are shown but understate upside.
LOW_CONFIDENCE_COLUMNS = ("Hit3x%", "Boom%", "Bust%", "Floor", "CeilM")

AVAIL_CHIPS = {
    "OUT": _chip(CRIT_BG, CRIT_FG),
    "IR": _chip(CRIT_BG, CRIT_FG),
    "Q": _chip(WARN_BG, WARN_FG),
}

# Player Pool's own surfaced Pool value (Fix 2.11) -- categorical state,
# same treatment as Source/Venue, never a colour scale.
# The same two colours wherever the Pool dropdown is, and on the Week page.
POOL_TYPE_CHIPS = {
    "Cash": _chip(POOL_TAG_TINTS["Cash"], _rgb("#1F56D6")),
    "GPP": _chip(POOL_TAG_TINTS["GPP"], _rgb("#7A3FC4")),
}

# Venue (Fix 2.1): `H`/`R` text, categorical only -- home/road is
# provenance, not a quality to colour-scale (a hand-applied scale on this
# column, found live, was exactly the bug this replaces). Two distinct
# neutral tones so the two states still read at a glance, neither tinted
# as good/bad.
VENUE_CHIPS = {
    "H": _chip(_rgb("#E5EEF7"), _rgb("#2E5A82")),
    "R": _chip(_rgb("#F0EAE0"), _rgb("#8A6D3B")),
}


def _edge_letter(column_name: str) -> str | None:
    """Real EdgeRaw column letter for a column NAME, or None if that column
    isn't in EDGE_COLUMNS on this version of the CLI. Offset by
    EDGE_DATA_OFFSET since column A is Pool, not the first EDGE_COLUMNS
    entry -- see derived.py's own comment on EDGE_DATA_OFFSET.

    Part B widths-audit extension (2026-09-22): `POOL_HEADER` special-
    cased to `POOL_COLUMN` (both fixed, real constants -- not a guess) so
    `EDGE_WIDTHS["Pool"]` actually resolves to something instead of
    silently doing nothing (`Pool` isn't in `EDGE_COLUMNS` -- that's the
    whole reason `EDGE_DATA_OFFSET` exists -- so the plain lookup below
    always returned None for it, which is exactly why EdgeRaw's own Pool
    column had no code-managed width at all before this)."""
    if column_name == POOL_HEADER:
        return POOL_COLUMN
    if column_name not in EDGE_SHEET_ORDER:
        return None
    return edge_sheet_letter(column_name)


# ---------------------------------------------------------------------------
# Phase 5C: the four pieces of EdgeRaw's own look (Wind chip, per-position
# tint, OwnStatus's grey freshness marker (renamed from LevBasis, Part
# 7.9), Name bold-on-Flag) that `polish_builder_tab` didn't yet apply to
# Player Pool/Lineups -- pulled out
# so `polish_edge` and `polish_builder_tab` share one implementation instead
# of a second copy drifting the moment one of them changes. Each takes
# `header`/a column letter looked up BY NAME (never a hardcoded position,
# same discipline as every other function in this module) so either caller
# can pass its own header shape -- EdgeRaw's `[POOL_HEADER, *EDGE_COLUMNS]`
# or a builder tab's own read-back row.
# ---------------------------------------------------------------------------


def _merge_contiguous(values: list[int]) -> list[tuple[int, int]]:
    """Sorts `values` and merges consecutive runs into (start, end) pairs
    -- e.g. [2, 3, 4, 9, 11, 12] -> [(2, 4), (9, 9), (11, 12)]. Shared by
    `_unhide_ungrouped_columns` (column indices) and
    `apply_edge_position_scales` (row numbers) -- same merge, different
    axis, kept in one place so the two never drift."""
    runs: list[tuple[int, int]] = []
    for v in sorted(values):
        if runs and runs[-1][1] + 1 == v:
            runs[-1] = (runs[-1][0], v)
        else:
            runs.append((v, v))
    return runs


def apply_block_scale(client: SheetsClient, tab: str, kind: str, rng: str) -> None:
    """One position block's colour scale for a number column (`sheet_color_scales.BLOCK_*`): good-high is
    white up to the median then green, bad-high white then red, ownership white to orange, a difference
    red / white / green around 0, a sign green or red."""
    white = WHITE
    if kind == BLOCK_GOOD:
        client.add_color_scale(tab, rng, min_color=white, mid_color=white, max_color=GRAD_MAX)
    elif kind == BLOCK_BAD:
        client.add_color_scale(tab, rng, min_color=white, mid_color=white, max_color=BLOCK_RED)
    elif kind == BLOCK_OWN:
        half = {k: white[k] + (BLOCK_ORANGE[k] - white[k]) * 0.5 for k in ("red", "green", "blue")}
        client.add_color_scale(tab, rng, min_color=white, mid_color=half, max_color=BLOCK_ORANGE)
    elif kind == BLOCK_DIFF:
        client.add_color_scale(
            tab,
            rng,
            min_color=BLOCK_RED,
            mid_color=white,
            max_color=GRAD_MAX,
            mid_type="NUMBER",
            mid_value="0",
        )
    else:
        for condition, colour in (("NUMBER_GREATER", GRAD_MAX), ("NUMBER_LESS", BLOCK_RED)):
            client.add_boolean_rule(
                tab, rng, condition_type=condition, values=["0"], fmt={"backgroundColor": colour}
            )


def _unhide_columns(client: SheetsClient, tab: str, total_width: int) -> None:
    """Unhides columns A through `total_width`. Only safe when the tab has no column groups (clear them
    first): unhiding a grouped column desyncs the group's collapsed flag."""
    client.hide_columns(tab, column_letter(0), column_letter(total_width - 1), hidden=False)


def _unhide_ungrouped_columns(client: SheetsClient, tab: str, total_width: int) -> None:
    """Unhides every column NOT currently covered by a collapsed group,
    across the tab's full known width -- the fix for a real, three-times-
    repeated live incident (Name; Avail/Flags; GAME/CEIL/MOVE, all on
    EdgeRaw) where a killed/retried polish run left a stray column hidden
    that should never have been: `polish_edge`/`polish_builder_tab`'s own
    hide-Id/Flag loop only ever ADDS a hide, so a stale one from an
    earlier, superseded run (computed against a header that was mid-
    reorder at the time) survives every later run unless something
    explicitly undoes it.

    Deliberately skips any column inside an EXISTING group rather than
    unhiding the whole width in one call -- verified live (see `SheetsClient.
    get_grouped_column_indices`'s own docstring) that explicitly unhiding a
    grouped range's columns makes them visible while the group's own
    metadata still says `collapsed: true`, desyncing the UI. Called
    BEFORE the specific Id/Flag hide below, so it's harmless that this
    pass leaves Id/Flag visible too -- they're about to be hidden again a
    few lines later, same as every other polish run."""
    grouped = client.get_grouped_column_indices(tab)
    ungrouped = [i for i in range(total_width) if i not in grouped]
    for start, end in _merge_contiguous(ungrouped):
        client.hide_columns(tab, column_letter(start), column_letter(end), hidden=False)


def _apply_wind_chip(client: SheetsClient, tab: str, header: list, *, data_start: int, last_row: int) -> None:
    if "Wind" not in header:
        return
    letter = column_letter(header.index("Wind"))
    client.add_boolean_rule(
        tab,
        f"{letter}{data_start}:{letter}{last_row}",
        condition_type="NUMBER_GREATER",
        values=[WIND_CHIP_THRESHOLD],
        fmt=_chip(WARN_BG, WARN_FG),
    )


def _apply_low_confidence_dst(
    client: SheetsClient, tab: str, header: list, *, position_column: str, data_start: int, last_row: int
) -> None:
    """Mute (grey text) the model's probability/range columns on a DST whose `CalPts` is under
    `probabilities.PROB_DST_LOW_CONFIDENCE_BELOW`: the values are shown but understate upside. One formula
    rule per column, relative to the row, so it follows a sort or filter. Skipped when the tab lacks the
    columns it needs (a tab without Edge Finder columns)."""
    from dfs.probabilities import PROB_DST_LOW_CONFIDENCE_BELOW

    if position_column not in header or "CalPts" not in header:
        return
    pos = f"${column_letter(header.index(position_column))}{data_start}"
    cal = f"${column_letter(header.index('CalPts'))}{data_start}"
    for name in LOW_CONFIDENCE_COLUMNS:
        if name not in header:
            continue
        letter = column_letter(header.index(name))
        client.add_boolean_rule(
            tab,
            f"{letter}{data_start}:{letter}{last_row}",
            condition_type="CUSTOM_FORMULA",
            values=[
                f'=AND({pos}="DST",ISNUMBER({cal}),{cal}<{PROB_DST_LOW_CONFIDENCE_BELOW:g},ISNUMBER({letter}{data_start}))'
            ],
            fmt={"textFormat": {"italic": True, "foregroundColor": INK_MUTED}},
        )


def _apply_position_tint(
    client: SheetsClient, tab: str, header: list, *, column_name: str, data_start: int, last_row: int
) -> None:
    if column_name not in header:
        return
    letter = column_letter(header.index(column_name))
    for position, bg in POSITION_TINTS.items():
        client.add_boolean_rule(
            tab,
            f"{letter}{data_start}:{letter}{last_row}",
            condition_type="TEXT_EQ",
            values=[position],
            fmt={"backgroundColor": bg},
        )


def _apply_pool_tag_tint(
    client: SheetsClient, tab: str, header: list, *, column_name: str, data_start: int, last_row: int
) -> None:
    """Part 7.10: bands Player Pool's `Pool` column by tag (Cash /
    GPP) so the sort groups `sheet_pool_formulas.py` now produces read
    visually, not just by scrolling and reading the text. No-ops on any
    tab without a `Pool` column (PlayerPoolRaw/Lineups have no such
    column -- only Player Pool surfaces the tag), same guard
    `_apply_position_tint` already uses for its own optional column."""
    if column_name not in header:
        return
    letter = column_letter(header.index(column_name))
    for tag in POOL_TAG_TINTS:
        client.add_boolean_rule(
            tab,
            f"{letter}{data_start}:{letter}{last_row}",
            condition_type="TEXT_EQ",
            values=[tag],
            fmt=POOL_TYPE_CHIPS[tag],
        )


def _apply_pool_control(
    client: SheetsClient, tab: str, header: list, *, blocks: list[tuple[int, int]]
) -> None:
    """Player Pool's `Pool` column is the control (the same Cash / GPP dropdown as every tab's): input
    colour and a dropdown over each position block. No-ops on a tab without a `Pool` column. The tags'
    own tint and chip colours sit on top (conditional formats outrank the base fill)."""
    if "Pool" not in header:
        return
    letter = column_letter(header.index("Pool"))
    for start, end in blocks:
        rng = f"{letter}{start}:{letter}{end}"
        client.format_range(tab, rng, {"backgroundColor": INPUT_BG})
        client.set_dropdown_validation(tab, rng, POOL_OPTIONS, strict=False)


def _apply_zone_label_style(
    client: SheetsClient, tab: str, header: list, *, data_start: int, last_row: int
) -> None:
    """Zone labels (2026-09-17 usability fix -- see `sheet_columns.py`'s
    own module docstring): a light, neutral tint down the DATA rows only,
    same `FLAT_BG`/`FLAT_FG` pairing as other categorical/neutral chips
    (`CHALK`, Player Pool's `Source`), so each label reads as a solid
    divider strip while scrolling through hundreds of player rows, not a
    data column that happens to be blank.

    Deliberately does NOT touch the header row -- first tried that (a
    lighter background there too, to stand out even more), and `dfs
    setup audit-style` immediately caught the real problem with it: it
    silently overwrote the shared dark header fill every other column's
    header cell gets, which the audit's own "shared dark fill" check
    treats as a real defect, not a style choice, because normally it is
    one. The label TEXT itself (`GAME`/`CEIL`/`MOVE`/`WX`, short and in
    all caps) already reads as distinct from an ordinary column heading
    without needing a different background too -- the data-row tint below
    it is what actually needs to be different, since that's the part that
    would otherwise look like an unexplained blank column."""
    for name in (*ZONE_LABELS, *EDGE_ONLY_LABELS):
        if name not in header:
            continue
        letter = column_letter(header.index(name))
        client.format_range(
            tab,
            f"{letter}{data_start}:{letter}{last_row}",
            {
                "backgroundColor": FLAT_BG,
                "textFormat": {"foregroundColor": FLAT_FG, "bold": True},
                "horizontalAlignment": "CENTER",
            },
        )


def _apply_own_status_marker(
    client: SheetsClient, tab: str, header: list, *, data_start: int, last_row: int
) -> None:
    """Renamed from `_apply_lev_basis_marker` (Part 7.9, alongside the
    `LevBasis` -> `OwnStatus` column rename)."""
    if "OwnStatus" not in header:
        return
    letter = column_letter(header.index("OwnStatus"))
    client.format_range(
        tab,
        f"{letter}{data_start}:{letter}{last_row}",
        {"textFormat": {"foregroundColor": INK_MUTED}, "horizontalAlignment": "CENTER"},
    )


def _apply_edge_link_style(
    client: SheetsClient, tab: str, header: list, *, data_start: int, last_row: int
) -> None:
    """Week 3 feedback (A5), 2026-09-22: Sam: "Can we make the link a
    little smaller, it's distracting to look at in its current state."
    Shrinks "Edge ↗"'s font and mutes its colour so it reads as a quiet
    affordance in the corner of the eye, not a call to action competing
    with real decision columns -- the same visual demotion `INK_MUTED`
    already gives `OwnStatus` just above. Column WIDTH is handled
    separately, by `BUILDER_WIDTHS["Edge ↗"]` (this function only touches
    text formatting); the hyperlink's own target/behaviour is untouched --
    `edge_row_hyperlink_formula` shortened the displayed text itself
    (`"Edge ↗"` -> `"↗"`) so a glyph-width column doesn't clip it."""
    if "Edge ↗" not in header:
        return
    letter = column_letter(header.index("Edge ↗"))
    client.format_range(
        tab,
        f"{letter}{data_start}:{letter}{last_row}",
        {"textFormat": {"foregroundColor": INK_MUTED, "fontSize": 8}, "horizontalAlignment": "CENTER"},
    )


def _apply_name_flag_style(
    client: SheetsClient,
    tab: str,
    header: list,
    *,
    data_start: int,
    last_row: int,
    pool_column: str | None = None,
) -> None:
    """Bolds the Name cell when Flag is set. On EdgeRaw (`pool_column`
    given -- the one tab spanning both pooled and unpooled players) also
    tints it when the row is pooled, as three mutually-exclusive
    combinations (Sheets renders only one matching rule per cell, so two
    overlapping single-condition rules would silently hide one cue).
    Player Pool/Lineups have no unpooled rows to distinguish -- every row
    on either tab is already someone's pool pick or roster slot -- so
    `pool_column=None` there skips the tint dimension entirely and just
    bolds on Flag.
    """
    if "Name" not in header or "Flag" not in header:
        return
    name_col = column_letter(header.index("Name"))
    flag_col = column_letter(header.index("Flag"))
    rng = f"{name_col}{data_start}:{name_col}{last_row}"
    flag_ref = f"${flag_col}{data_start}"

    if pool_column and pool_column in header:
        pool_ref = f"${column_letter(header.index(pool_column))}{data_start}"
        pooled_and_flagged = {"backgroundColor": POOL_TINT_BG, "textFormat": {"bold": True}}
        pooled_only = {"backgroundColor": POOL_TINT_BG}
        flagged_only = {"textFormat": {"bold": True}}
        rules = [
            (f'=AND({pool_ref}<>"",{flag_ref}<>"")', pooled_and_flagged),
            (f'=AND({pool_ref}<>"",{flag_ref}="")', pooled_only),
        ]
        if "Id" in header:
            # "Consider" (`sheet_consider`): not pooled and on the model's favourites list -> soft yellow
            # (bold too when flagged); exclusive with the plain flagged rule (one rule applies per cell).
            id_ref = f"${column_letter(header.index('Id'))}{data_start}"
            consider = consider_formula(pool_ref, id_ref)
            rules += [
                (
                    f'=AND({consider},{flag_ref}<>"")',
                    {"backgroundColor": CONSIDER_BG, "textFormat": {"bold": True}},
                ),
                (f'=AND({consider},{flag_ref}="")', {"backgroundColor": CONSIDER_BG}),
                (f'=AND({pool_ref}="",{flag_ref}<>"",NOT({listed_formula(id_ref)}))', flagged_only),
            ]
        else:
            rules.append((f'=AND({pool_ref}="",{flag_ref}<>"")', flagged_only))
        for formula, fmt in rules:
            client.add_boolean_rule(tab, rng, condition_type="CUSTOM_FORMULA", values=[formula], fmt=fmt)
    else:
        client.add_boolean_rule(
            tab,
            rng,
            condition_type="CUSTOM_FORMULA",
            values=[f'={flag_ref}<>""'],
            fmt={"textFormat": {"bold": True}},
        )


def apply_edge_column_groups(client: SheetsClient, edge_tab: str, *, clear: bool = True) -> None:
    """EdgeRaw's collapsible column groups (`EDGE_COLUMN_GROUPS`), rebuilt
    from scratch. Split out of `polish_edge` so a group change can be
    applied without re-running the whole polish pass. `polish_edge` has already cleared them (it must,
    before it unhides anything) and passes `clear=False`."""
    if clear:
        client.clear_column_groups(edge_tab)
    client.set_column_group_control_before(edge_tab)
    for first, last in EDGE_COLUMN_GROUPS:
        a, b = _edge_letter(first), _edge_letter(last)
        if a and b:
            # Phase 6, Part 2 override of Fix 2.9 -- collapsed by default
            # now, matching Player Pool/Lineups (see EDGE_COLUMN_GROUPS'
            # own comment).
            client.group_columns(edge_tab, a, b, collapsed=True)


def polish_edge(client: SheetsClient, edge_tab: str) -> str:
    """Direction B: make EdgeRaw readable without moving anything.

    Widths, a dark frozen header, Id hidden and Pool+Name pinned while you
    scroll right, light row banding, number formats on every numeric
    column, FIELD_COLOR_SCALES applied to every matching column except
    EDGE_UNSCALED_PLAYER_METRICS (a diverging scale for ImpliedMove/TotMove/
    SpdMove/Spread, gradient for the rest -- see Phase 4's own comment
    below on why a flat WHOLE-TAB scale on raw Pts/Ceil/Val/CeilVal would
    be misleading). Those four get a REAL per-position scale instead
    (`apply_edge_position_scales`, 2026-09-18) -- Sam's actual workflow is
    filtering to a position and sorting by a raw stat to spot outliers,
    which a flat scale (or none at all) can't support. Also a muted
    per-position tint, a Wind chip matching Slate Grid's, Flags/Avail as
    chips, the Name cell tinted when that player is already pooled and
    bolded when Flag is set, and OwnStatus greyed as the data-freshness
    marker it is (see the module docstring's colour policy).
    """
    if not client.tab_exists(edge_tab):
        return f"{edge_tab}: not present -- skipped"

    edge_header = [POOL_HEADER, *EDGE_SHEET_ORDER]
    last_col = edge_last_letter()
    added = ensure_trailing_headers(
        client, edge_tab, edge_header
    )  # a sheet not synced since a column was added
    client.clear_conditional_formats(edge_tab)
    client.clear_banding(edge_tab)
    client.add_row_banding(
        edge_tab, f"A2:{last_col}{EDGE_ROWS}", first_band_color=WHITE, second_band_color=BAND_BG
    )

    # A reordered tab keeps each old column's number format, alignment, fill and font at its OLD letter (a
    # sync rewrites values, never formats): clear them over the data area first, so every column then gets
    # exactly the look its name says it should (EDGE_SHEET_ORDER, slice 5, 2026-10-09).
    client.format_range(
        edge_tab,
        f"A2:{last_col}{EDGE_ROWS}",
        {"numberFormat": None, "horizontalAlignment": None, "backgroundColor": None, "textFormat": None},
    )

    widths = {}
    for name, px in EDGE_WIDTHS.items():
        letter = _edge_letter(name)
        if letter:
            widths[letter] = px
    client.set_column_widths(edge_tab, widths)

    client.format_range(edge_tab, f"A1:{last_col}1", _HEADER_FMT)
    # The one typed column on this tab -- pale yellow, the same "you type
    # here" cue every other typed cell in the workbook uses (see the
    # visual-grammar docstring below).
    client.format_range(edge_tab, f"{POOL_COLUMN}2:{POOL_COLUMN}{EDGE_ROWS}", {"backgroundColor": INPUT_BG})
    # Pool and Name pinned while you scroll right; Id/Flag are hidden
    # outright rather than pinned -- a raw DraftKings ID is never worth
    # looking at, and Flag (Part 7.9's single-highest-priority token) is
    # superseded for reading by the visible "Flags" column. Phase 3 moved
    # Id into EDGE_COLUMNS' INTERNAL zone (near the far right, now shared
    # with Flag -- Part 7.9) rather than keeping it as Pool's immediate
    # neighbor; both are still individually hidden here regardless of
    # where they physically sit, found by name like everything else in
    # this function.
    #
    # Reset every non-grouped column visible first, THEN hide only Id/Flag
    # -- found live, three separate times in one session (Name;
    # Avail/Flags; GAME/CEIL/MOVE), that a killed/retried polish run can
    # leave a STALE hide behind (see `_unhide_ungrouped_columns`'s own
    # docstring for the mechanism). Makes this call idempotent and
    # self-correcting instead of purely additive.
    #
    # Slice 5 (2026-10-09) found the hole in that reset: after the EdgeRaw reorder the groups still on the
    # tab sat at the OLD letters, so "skip every column in a group" skipped columns (Avail, Flags, Edge, the
    # GAME / MOVE / WX labels) that the stale collapsed groups had hidden; the groups were then cleared and
    # rebuilt at the new letters, and Sheets leaves a deleted collapsed group's columns hidden. So on this
    # tab the groups go FIRST, then every column is unhidden (nothing is grouped to desync), then only the
    # helpers are hidden, and `apply_edge_column_groups` regroups last.
    client.clear_column_groups(edge_tab)
    _unhide_columns(client, edge_tab, len(EDGE_SHEET_ORDER) + EDGE_DATA_OFFSET)
    for hidden_name in EDGE_HIDDEN_HELPERS:
        letter = _edge_letter(hidden_name)
        if letter:
            client.hide_columns(edge_tab, letter, letter)
    name_idx = edge_sheet_index("Name") if "Name" in EDGE_SHEET_ORDER else 1
    client.freeze(edge_tab, rows=1, cols=name_idx + 1)

    # EdgeRaw's real header is `[POOL_HEADER, *EDGE_COLUMNS]` by construction
    # (see `sources/edge.py`'s `to_sheet_rows`) -- built here rather than
    # read back, same as every other position in this function.
    apply_field_formats(client, edge_tab, edge_header, header_row=1, last_row=EDGE_ROWS)

    # FIELD_COLOR_SCALES (Fix 2.1) -- the one canonical policy every tab
    # that shows a given field applies; on EdgeRaw that's ProjPts, Ceiling,
    # Val, CeilVal, Leverage, GameEnv, OverUnder (gradient), Own% (warm),
    # and ImpliedMove/TotMove/SpdMove/Spread (diverging).
    # Phase 4 (4.1): EdgeRaw is sorted by Leverage, not grouped by
    # position, so its raw player-performance metrics (Pts/Ceil/Val/
    # CeilVal) are skipped here -- one gradient across all 743 players
    # would paint every DST red next to a QB's real 27 points. The
    # already-percentile CeilPct/OwnPct/Leverage stay scaled; they don't
    # need position-grouping to mean something.
    # Round 5 item 3: every scaled column now gets ONE set of formula rules over the
    # whole column -- the five player metrics keyed off their hidden within-position
    # percentile, the rest banded on their own value or by PERCENTRANK -- so a sort or
    # a filter can never put a colour on the wrong player, and nothing needs
    # re-polishing after a sync. (This used to add ~1,400 per-position row-run rules.)
    n_scaled = apply_field_color_scales(
        client, edge_tab, edge_header, header_row=1, last_row=EDGE_ROWS, store_anchors=True
    )

    _apply_wind_chip(client, edge_tab, edge_header, data_start=2, last_row=EDGE_ROWS)
    _apply_position_tint(
        client, edge_tab, edge_header, column_name="Position", data_start=2, last_row=EDGE_ROWS
    )

    # Part 7.9: chips go on "Flags" (visible, every matching token) --
    # "Flag" (singular) is hidden now, single-highest-priority-token only.
    flag_col = _edge_letter("Flags")
    if flag_col:
        client.format_range(edge_tab, f"{flag_col}2:{flag_col}{EDGE_ROWS}", {"horizontalAlignment": "CENTER"})
        # TEXT_CONTAINS, not TEXT_EQ: Flags can hold more than one
        # space-separated token (Fix 2.1). None of the six tokens is a
        # substring of another (checked -- IMPL↑/IMPL↓ in particular don't
        # collide, different trailing glyph), so substring matching can't
        # misfire onto the wrong flag.
        for text, fmt in FLAG_CHIPS.items():
            client.add_boolean_rule(
                edge_tab,
                f"{flag_col}2:{flag_col}{EDGE_ROWS}",
                condition_type="TEXT_CONTAINS",
                values=[text],
                fmt=fmt,
            )

    edge_col = _edge_letter("Edge")
    if edge_col:
        client.format_range(edge_tab, f"{edge_col}2:{edge_col}{EDGE_ROWS}", {"horizontalAlignment": "CENTER"})
        for text, fmt in EDGE_CHIPS.items():
            client.add_boolean_rule(
                edge_tab,
                f"{edge_col}2:{edge_col}{EDGE_ROWS}",
                condition_type="TEXT_CONTAINS",
                values=[text],
                fmt=fmt,
            )
    _apply_low_confidence_dst(
        client, edge_tab, edge_header, position_column="Position", data_start=2, last_row=EDGE_ROWS
    )

    avail_col = _edge_letter("Avail")
    if avail_col:
        client.format_range(
            edge_tab, f"{avail_col}2:{avail_col}{EDGE_ROWS}", {"horizontalAlignment": "CENTER"}
        )
        for text, fmt in AVAIL_CHIPS.items():
            client.add_boolean_rule(
                edge_tab,
                f"{avail_col}2:{avail_col}{EDGE_ROWS}",
                condition_type="TEXT_EQ",
                values=[text],
                fmt=fmt,
            )

    # OwnStatus's one job (renamed from LevBasis, Part 7.9) is a
    # data-freshness marker: "unpublished" means Own% is still all zeros
    # this week, so Leverage reads blank rather than a number that looks
    # real but isn't. Grey the whole row via OwnStatus itself rather than
    # graying CeilPct -- CeilPct is a real, independent number regardless
    # of ownership status, never a stand-in for Leverage anymore.
    _apply_own_status_marker(client, edge_tab, edge_header, data_start=2, last_row=EDGE_ROWS)
    _apply_zone_label_style(client, edge_tab, edge_header, data_start=2, last_row=EDGE_ROWS)

    # "Already in my pool" + "flagged" on the Name cell -- Pool is a
    # blank/Cash/GPP dropdown now, not a TRUE/FALSE checkbox (Fix
    # 2.11), so any non-blank value counts as "pooled".
    _apply_name_flag_style(
        client, edge_tab, edge_header, data_start=2, last_row=EDGE_ROWS, pool_column=POOL_HEADER
    )

    # The Pool cell shows its Cash / GPP colour here too, the same chips as the Edge Finder and the
    # Board (the typed-input fill stays under a blank cell).
    for state, fmt in POOL_TYPE_CHIPS.items():
        client.add_boolean_rule(
            edge_tab,
            f"{POOL_COLUMN}2:{POOL_COLUMN}{EDGE_ROWS}",
            condition_type="TEXT_EQ",
            values=[state],
            fmt=fmt,
        )

    apply_edge_column_groups(client, edge_tab, clear=False)
    # One-hover definition on every header (`sheet_column_notes.player_tab_notes`); replaces what was there.
    apply_header_notes(client, edge_tab, 1, edgeraw_notes())

    return (
        (added + "\n" if added else "")
        + f"{edge_tab}: widths, header, banding, formats, {n_scaled} highlighted column(s), "
        "position tint, chips applied"
    )


# ---------------------------------------------------------------------------
# Player Pool / Lineups / PlayerPoolRaw -- number formats and freeze only
# ---------------------------------------------------------------------------

# EDGE_WIDTHS merged in so the EdgeRaw-linked block (CeilVal/Leverage/
# GameEnv/Stadium/Roof/Wind/Avail/Flag/...) gets the same widths here as
# on EdgeRaw itself, not left at Sheets' own default -- found missing by
# `dfs setup audit-style`. "Name"/"Team" appear in both dicts with
# identical values, so the merge doesn't change either.
ISSUES_WIDTH = 110  # Sam kept it at 110: a long warning clips, and the cell's note lists every one
BUILDER_WIDTHS = {
    **{pct: 80 for pct in ALL_PCT_COLUMNS.values()},  # hidden helpers (item 3)
    **EDGE_WIDTHS,
    **BUILD_WIDTHS,  # vs Price, CashOwn, GppOwn on Player Pool and Lineups
    "Pos.": 52,
    # Widened from 54 (Week 3 fixes, Fix 6.2, 2026-09-23): A8 moved the
    # totals row's "Total"/"Remaining" labels into THIS column
    # (`polish_lineups_totals_rows`' `total_label_col`), but nothing
    # widened it for its new content -- "Remaining" (9 characters)
    # clipped to "Remaini" live. Same value already proven for this
    # exact text on "Val" below (Fix 2.4-era, back when the label used
    # to live there instead) -- reused rather than re-guessed.
    "Opp.": 80,
    "Venue": 56,
    "DK Sal": 78,
    # Widened from 72 -- Phase 6, Part 1.5's own audit-style check (built
    # for EdgeRaw) also caught this one truncating live once run against
    # every audited tab, the same bug class just outside 1.5's original
    # scope. Renamed "% of Rstr" -> "% of Own" in Part 2 (alongside Rstr%'s
    # own rename to Own%), then "% of Own" -> "% of Cap" in Part 7.9 (its
    # denominator changed from the lineup's own running salary total to
    # the salary cap constant).
    "% of Cap": 90,
    # Part B widths-audit extension (2026-09-22): Lineups' own "Issues"
    # column was already given an explicit width (110px), but via a
    # one-off `set_column_widths` call inside `polish_guardrails` rather
    # than this dict -- correct live, but invisible to the new
    # sheet_audit.py check that everything else's width is tracked
    # through. Centralized here to match; `polish_guardrails`'s own call
    # is redundant now but harmless (same value, set twice).
    "Issues": ISSUES_WIDTH,
    "Pool": POOL_COLUMN_WIDTH,
    # Actions round, slice 3 (2026-10-09): the header "Edge ↗" needs ~52px and was being cut at 28 (Week 3's
    # Fix 6.5 narrowed it to the glyph the cells show and accepted the clipped header). The header is read as
    # a column name everywhere, so the width goes up, not the text down, and the audit no longer exempts it.
    "Edge ↗": 58,
    "Used": 52,
    "In": 96,
    # "Team Implied"/"Ceil"/"Overflow" had NO entry here at all before this
    # -- PlayerPoolRaw/Player Pool/Lineups' own `polish_builder_tab` only
    # sets a width for a name it finds IN this dict (see its own width
    # loop below), so an absent entry means "whatever the column
    # currently is," never actively managed. Found live: "Team Implied"
    # sat at two DIFFERENT widths on PlayerPoolRaw (81px) and Player Pool
    # (57px), both too narrow -- consistent with nothing ever having set
    # either on purpose. Added explicitly so all three tabs converge to
    # the same, sufficient width and self-heal on every future polish run.
    "Team Implied": 115,
    "Ceil": 56,
    "Overflow": 88,
    # Same gap, found live during Part 7.4's own reorder (2026-09-18):
    # inserting GameID/TmRank shifted "O/U" onto a physical column that
    # had previously held something narrower, and nothing had ever set
    # its width on purpose either -- `dfs setup audit-style` caught it
    # truncating on Player Pool (33px, needs ~37px). "Pts" has the exact
    # same gap (no entry, so no active management) -- added preemptively
    # rather than waiting for the next reorder to expose it too.
    "O/U": 60,
    "Pts": 65,
    "AggPts": 65,  # Part C, C5: same width as Pts, right beside it
    "CalPts": 68,  # Edge Finder: right after AggPts
    # Shadow projections (2026-10-17): narrow, one decimal. Sam asked for ~56, but "EspnPts" clips there; he
    # chose 69, which is what the content fit (`sheet_clipping`) lands on.
    "EspnPts": 69,
    "PropPts": 69,
    "Hit3x%": 70,
    "Boom%": 70,
    "Bust%": 70,
    "Floor": 56,
    "CeilM": 64,
    "xFP/G": 64,
    "Edge": 130,
    # Part 7.5: Lineups-only, the lineup-metrics block
    # (`sheet_lineup_metrics.LINEUP_METRIC_HEADERS`).
    "Games": 56,
    "Min Unique": 92,
    # Results-only. Found live during Part 4b's own verification pass
    # (2026-09-22): no Results column had ever had an explicit width --
    # `style_results` falls back to `_GENERIC_COLUMN_PX` for anything not
    # in this dict -- and that generic width truncates this one header.
    # 150 = `sheet_audit._min_header_width_px("Black/White/Purple")` (135)
    # plus a small margin, same convention as "Edge ↗" above.
    "Black/White/Purple": 150,
}


def polish_builder_tab(
    client: SheetsClient,
    tab: str,
    *,
    last_row: int,
    header_row: int = 1,
    freeze_rows: int | None = None,
    freeze_cols: int = 1,
    header_repeats_at: list[int] | None = None,
    band_blocks: list[tuple[int, int]] | None = None,
    color_scale_groups: list[tuple[int, int]] | None = None,
    position_tint: bool = True,
) -> str:
    """Number formats, widths, header treatment, colour scales, chips and
    row banding on a tab whose header row names its columns -- the same
    "one visual policy" (Fix 2) EdgeRaw itself gets via `polish_edge`.
    Reads the header first and matches by name, so it never assumes a
    column is in a given position.

    Starts with a whole-tab `clear_conditional_formats`, same as
    `polish_edge` -- necessary here specifically because Player Pool and
    Lineups had accumulated hand-applied rules directly in the browser
    (including one that colour-scaled `Venue`'s `H`/`R` text, and a couple
    spanning two columns at once) that a narrower, column-scoped clear
    can't reliably find. Callers that also own conditional formats outside
    this function's reach on the same tab (`polish_guardrails`' column O)
    must re-run *after* this, not before -- see `sheets_polish`'s own call
    order.

    `header_row` defaults to 1, true for every tab this function styles --
    Lineups' own header sat at row 11 while the (now-removed) pool deck
    occupied the rows above it; back at row 1 like everything else since
    Phase 5's removal (2026-09-16, see `sheet_pool_deck.py`'s module
    docstring). `freeze_rows`/`freeze_cols` default to freezing through
    the header row and pinning Name (column A), same as every other tab.

    `header_repeats_at` styles Lineups' repeated sub-header rows (one per
    lineup block after the first, see `weekly_reset.py`) the same dark
    way as the real header, so every block reads consistently instead of
    only the first one looking like a header. Player Pool/PlayerPoolRaw
    have no repeats and pass nothing.

    `band_blocks` (Fix 2.2) row-bands each block independently -- Player
    Pool/Lineups' per-position/per-lineup blocks are separated by repeated
    header rows and spacer rows that shouldn't be banded as if they were
    data, so each block restarts its own alternating pattern. Omit for a
    tab with no gaps (PlayerPoolRaw): the whole `header_row+1:last_row`
    span is banded as one block.

    `color_scale_groups` (Phase 4, 4.1/4.2): scales colour-scaled columns
    PER GROUP (`apply_grouped_color_scales`) instead of once across the
    whole tab -- Player Pool's 5 position blocks, Lineups' 20 lineup
    blocks, each skipping `GROUPED_TAB_UNSCALED_COLUMNS` (every scale but `vs Price`'s). Omit (the
    default) for a tab that isn't naturally grouped (PlayerPoolRaw),
    which keeps the original whole-tab `apply_field_color_scales`.

    Phase 5C: also applies the rest of EdgeRaw's own look wherever the
    matching column exists in `header` -- a Wind chip, a muted
    per-position tint (`Pos.`, EdgeRaw's own equivalent column is
    `Position`), OwnStatus greyed as the data-freshness marker it is, and
    Name bolded when Flag is set -- via the same shared helpers
    `polish_edge` itself calls (see the module-level comment just above
    `polish_edge`), so the two never drift into two different policies.

    `position_tint=False` (Lineups only, Week 5) leaves the `Pos.` column without its per-position tint:
    Lineups' identity cells are plain white so the correlation tints (`sheet_lineup_tints`) read against
    one backdrop -- see `polish_lineups_identity_cells`. Every other tab keeps the tint.

    Part 7.9: also hides `Id`/`Flag` outright by name, same as
    `polish_edge` already did for EdgeRaw's own `Id` -- neither was ever
    hidden here before this, since both sit past the collapsed group's own
    range (see this function's body for why).
    """
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"

    header_rows = client.read_range(tab, f"A{header_row}:{header_row}")
    header = header_rows[0] if header_rows else []
    if not header:
        return f"{tab}: empty header row -- skipped"

    last_col = column_letter(len(header) - 1)
    client.clear_conditional_formats(tab)
    client.clear_banding(tab)
    for start, end in band_blocks or [(header_row + 1, last_row)]:
        client.add_row_banding(
            tab, f"A{start}:{last_col}{end}", first_band_color=WHITE, second_band_color=BAND_BG
        )

    client.format_range(tab, f"A{header_row}:{last_col}{header_row}", _HEADER_FMT)
    for repeat_row in header_repeats_at or []:
        client.format_range(tab, f"A{repeat_row}:{last_col}{repeat_row}", _HEADER_FMT)
    client.freeze(tab, rows=freeze_rows if freeze_rows is not None else header_row, cols=freeze_cols)
    apply_column_alignment(
        client,
        tab,
        header,
        header_rows=[header_row, *(header_repeats_at or [])],
        data_start=header_row + 1,
        last_row=last_row,
    )

    # Id/Flag hidden outright, same treatment as `polish_edge`'s own
    # EdgeRaw -- both sit in `sheet_columns.INTERNAL`, past the collapsed
    # Game/Ceiling detail/Movement/Weather group, so neither is inside
    # that group's own range and both would otherwise sit fully visible
    # right before this tab's own trailing columns (Overflow/Pool/Used/In
    # on Player Pool, nothing on PlayerPoolRaw/Lineups). Found missing
    # entirely on all three tabs while wiring up Part 7.9's Flag/Flags
    # split -- EdgeRaw was the only tab that ever actually hid Id.
    #
    # Reset every non-grouped column visible first, same reasoning and
    # same fix as `polish_edge`'s own reset just above it -- a
    # killed/retried run can otherwise leave a stale hide on the wrong
    # column behind forever.
    _unhide_ungrouped_columns(client, tab, len(header))
    for hidden_name in (*INTERNAL, LINEUP_KEY_HEADER):
        if hidden_name in header:
            letter = column_letter(header.index(hidden_name))
            client.hide_columns(tab, letter, letter)

    widths = {}
    for i, name in enumerate(header):
        if name in BUILDER_WIDTHS:
            widths[column_letter(i)] = BUILDER_WIDTHS[name]
    if widths:
        client.set_column_widths(tab, widths)

    applied = apply_field_formats(client, tab, header, header_row=header_row, last_row=last_row)
    if color_scale_groups is not None:
        scaled = apply_grouped_color_scales(
            client, tab, header, color_scale_groups, skip=GROUPED_TAB_UNSCALED_COLUMNS
        )
        scaled += apply_ownership_orange(client, tab, header, color_scale_groups)
    else:
        scaled = apply_field_color_scales(
            client, tab, header, header_row=header_row, last_row=last_row, store_anchors=True
        )

    # Flag/Avail/Venue/Pool chips, same as EdgeRaw's own (Flag/Avail were
    # found missing entirely by `dfs setup audit-style`; Venue is new --
    # Fix 2.1/2.3). The whole-tab clear above already removed any prior
    # rule on these columns; the per-column clear here just keeps this
    # loop safe to call on its own too.
    chipped = 0
    data_start = header_row + 1
    chip_columns = [
        (column_name, chips)
        for column_name, chips in (
            ("Flags", FLAG_CHIPS),
            ("Edge", EDGE_CHIPS),
            ("Avail", AVAIL_CHIPS),
            ("Venue", VENUE_CHIPS),
            ("Pool", POOL_TYPE_CHIPS),
        )
        if column_name in header
    ]
    client.clear_conditional_formats_for(
        tab, [(column_letter(header.index(name)), None) for name, _chips in chip_columns]
    )
    for column_name, chips in chip_columns:
        letter = column_letter(header.index(column_name))
        client.format_range(
            tab, f"{letter}{data_start}:{letter}{last_row}", {"horizontalAlignment": "CENTER"}
        )
        # Flags alone can hold more than one space-separated token (Fix
        # 2.1); Avail/Venue/Pool are still single exact values.
        condition_type = "TEXT_CONTAINS" if column_name in ("Flags", "Edge") else "TEXT_EQ"
        for text, fmt in chips.items():
            client.add_boolean_rule(
                tab,
                f"{letter}{data_start}:{letter}{last_row}",
                condition_type=condition_type,
                values=[text],
                fmt=fmt,
            )
        chipped += 1

    # Phase 5C: the rest of EdgeRaw's own look (Wind chip, per-position
    # tint, OwnStatus's grey freshness marker, Name bold-on-Flag) --
    # `pool_column=None` since Player Pool/Lineups/PlayerPoolRaw have no
    # unpooled rows to distinguish the way EdgeRaw does (see
    # `_apply_name_flag_style`'s own docstring).
    _apply_wind_chip(client, tab, header, data_start=data_start, last_row=last_row)
    _apply_low_confidence_dst(
        client, tab, header, position_column="Pos.", data_start=data_start, last_row=last_row
    )
    if position_tint:
        _apply_position_tint(
            client, tab, header, column_name="Pos.", data_start=data_start, last_row=last_row
        )
    _apply_pool_tag_tint(client, tab, header, column_name="Pool", data_start=data_start, last_row=last_row)
    _apply_pool_control(client, tab, header, blocks=band_blocks or [(data_start, last_row)])
    _apply_own_status_marker(client, tab, header, data_start=data_start, last_row=last_row)
    _apply_edge_link_style(client, tab, header, data_start=data_start, last_row=last_row)
    _apply_name_flag_style(client, tab, header, data_start=data_start, last_row=last_row)
    _apply_zone_label_style(client, tab, header, data_start=data_start, last_row=last_row)

    # One-hover definition on every header, the repeated headers too (`sheet_column_notes.player_tab_notes`);
    # replaces what was there, so a note left behind by a column move is cleared.
    notes = player_tab_notes()
    noted = apply_header_notes(client, tab, header_row, notes)
    for repeat_row in header_repeats_at or []:
        apply_header_notes(client, tab, repeat_row, notes)

    pin_note = "Name pinned" if freeze_cols else "no column pin"
    return (
        f"{tab}: header styled, {pin_note}, banded, {applied} column(s) number-formatted, "
        f"{scaled} colour scale(s), {chipped} chip column(s), {noted} header note(s)"
    )


# ---------------------------------------------------------------------------
# Lineups Guardrails (Task L): per-lineup validation in the "Issues" column
# ---------------------------------------------------------------------------

# Renamed from "Check" -- Sam asked what it was, since the old name didn't
# say (Fix A1). Also the header text `polish_guardrails` finds ITS OWN
# column by -- Phase 3 gave "Issues" a real, designed position of its own
# in `sheet_columns.LINEUPS_COLUMN_ORDER`, so hardcoding a column letter
# here (this used to be `_GUARDRAILS_COLUMN = "O"`, true only because
# "Issues" happened to sit at O in the pre-Phase-3 layout) is exactly the
# hazard CONTRIBUTING.md warns about: Phase 3's reorder moved "Issues" to
# a new column, and this function kept writing to the OLD literal "O" --
# which by then held "Flag" -- silently clobbering Flag's real EdgeRaw
# formula with a duplicate copy of the guardrails header/formulas. Found
# during Phase 3's own template verification pass; see CONTRIBUTING.md's
# changelog.
_GUARDRAILS_HEADER = "Issues"
_GUARDRAILS_CHIPS = [
    ("TEXT_CONTAINS", "DUPLICATE", _chip(CRIT_BG, CRIT_FG)),
    ("TEXT_CONTAINS", "OVER", _chip(CRIT_BG, CRIT_FG)),
    # Part 7.4: both real Issues warnings (not the reported-only stack
    # shape, see `_stack_check_formula`'s own docstring) -- same CRIT
    # severity as DUPLICATE/OVER, since both are simply correct for cash
    # and GPP alike, not a judgment call. TEXT_CONTAINS since the totals
    # cell may combine this with an unrelated OVER/INCOMPLETE token.
    ("TEXT_CONTAINS", "DST/QB", _chip(CRIT_BG, CRIT_FG)),
    ("TEXT_CONTAINS", "RB/GAME", _chip(CRIT_BG, CRIT_FG)),
    ("TEXT_EQ", "OUT", _chip(CRIT_BG, CRIT_FG)),
    ("TEXT_EQ", "IR", _chip(CRIT_BG, CRIT_FG)),
    ("TEXT_EQ", "Q", _chip(WARN_BG, WARN_FG)),
    ("TEXT_CONTAINS", "INCOMPLETE", _chip(WARN_BG, WARN_FG)),
    ("TEXT_CONTAINS", "to FLEX", _chip(WARN_BG, WARN_FG)),
    ("TEXT_EQ", "OK", _chip(OK_BG, OK_FG)),
]
NOTES_PREFIX = "notes:"
# The notes row: grey, never a chip. Added last, so it outranks the rules above (a note holding the word
# "Overused" would otherwise match the OVER-the-cap chip: Sheets ignores case).
_NOTES_RULE = ("TEXT_STARTS_WITH", NOTES_PREFIX, {"textFormat": {"foregroundColor": INK_MUTED}})
_NOTES_FORMAT = {
    "wrapStrategy": "OVERFLOW_CELL",
    "horizontalAlignment": "LEFT",
    "textFormat": {"fontSize": 8, "foregroundColor": INK_MUTED},
}


def _slot_check_formula(start: int, end: int, row: int, avail_col: str, key_col: str = "A") -> str:
    """Flags a name duplicated elsewhere in its own block, else surfaces
    that pick's linked Avail flag (OUT/IR/Q) if it has one. `end` is the
    block's own last REAL roster row now (Fix 2.4 -- it used to also be
    the totals row), so the duplicate check spans `start..end` directly,
    no `-1` needed.

    Round 5 follow-up item 3: the duplicate is judged on `key_col` -- the hidden
    `Player Key` (DK's canonical name for whatever was typed) -- so two spellings of
    one player inside a lineup are caught. Blank-ness is still read off the typed
    column A. `key_col` defaults to A, the old behaviour, if that column is absent."""
    return (
        f'=IF($A{row}="","",'
        f'IF(COUNTIF(${key_col}${start}:${key_col}${end},${key_col}{row})>1,"DUPLICATE",'
        f'IF(${avail_col}{row}<>"",${avail_col}{row},"")))'
    )


def _stack_check_formula(
    start: int,
    end: int,
    *,
    position_col: str,
    team_col: str,
    opp_col: str,
    gameid_col: str,
    raw_tab: str = PLAYER_POOL_RAW_TAB,
    small_slate: str | None = None,
) -> str:
    """Part 7.4's two "real Issues warnings" stack rules -- both simply
    correct for cash and GPP alike (unlike stack SHAPE, which is
    REPORTED, never warned about -- see the lineup-metrics block, Part
    7.5, and 7.4's own spec text on why a QB+2/QB+1/no-stack judgment
    call doesn't belong here). Computed once per lineup block's totals
    row. `IFERROR` degrades a position genuinely absent from a still-
    partial lineup (no QB rostered yet, say) to "no violation possible
    yet" rather than a broken `#N/A` cell.

    1. Never roster a DST against your own QB's team -- correlation
       -0.46, the largest single coefficient in the whole review; when
       this DST does well, it's specifically at this QB's expense.
    2. Max one RB per game -- `COUNTIFS(GameID_range, GameID_range, ...)`
       inside `SUMPRODUCT`, a self-referential duplicate-count idiom.
       Confirmed elementwise-safe inside `SUMPRODUCT` on the template's
       Scratch tab before shipping -- unlike `MATCH`, which does NOT
       broadcast the same way inside a plain array literal (see
       `sheet_pool_formulas.py`'s own docstring for that one).

       Found live testing a real lineup (2026-09-18, right after the
       "DEF"->"DST" fix): the earlier Scratch verification of the blank-
       `GameID` case was WRONG -- it tested two rows with BOTH `Position`
       and `GameID` genuinely blank (never-typed cells), which trivially
       can't match since `Position="RB"` is already false for a blank
       cell. It never exercised the REAL shape: two fixed roster slots
       whose `Position` is a real, non-blank `"RB"` label (Lineups' `Pos.`
       column is static text per slot, filled or not) while `GameID` is a
       FORMULA cell (`=IF($A="","",...)`) that RESOLVES to `""` when the
       slot has no name typed. A formula-produced `""` is NOT the same as
       a truly empty cell to `COUNTIFS`: `COUNTIFS(range, range)` DOES
       treat two formula-blank `""` cells as matching each other (unlike
       two genuinely-blank cells, which don't match) -- confirmed
       directly on Scratch. That made `rb_per_game` fire on every
       lineup with 2+ unfilled RB slots, i.e. almost every incomplete
       lineup -- a real, active false positive.

       Fixed by multiplying in a direct `GameID_range<>""` SUMPRODUCT
       term (not a `COUNTIFS` `"<>"` criterion -- also confirmed on
       Scratch that `COUNTIFS(range,"<>")` treats a formula-blank cell as
       *non*-blank, since the cell holds a formula, so that pattern does
       NOT filter these rows out). Direct cell inequality (`<>""`) does
       correctly evaluate `FALSE` for a formula-blank cell, zeroing out
       any row with no real `GameID` before it can self-match, while
       still catching two RBs that genuinely share a real `GameID`.

    Deliberately NOT a QB+RB rule (7.4's own text: sources disagree
    wildly, 0.07 to 0.43, and the two that measured it carefully call it
    functionally zero).

    Part B (2026-09-22): `rb_per_game` read `${position_col}` (Lineups'
    `Pos.`, a FIXED per-slot label -- "QB, RB, RB, WR, WR, WR, TE, FLEX,
    DST" -- filled or not) directly, so it was blind to an RB rostered in
    the FLEX slot: that row's label reads "FLEX", never "RB", regardless
    of which position actually sits there. `lineups.py`/`late_swap.py`
    already resolve a FLEX slot's real position from the roster data
    (`player.position`) rather than trusting the slot label; this mirrors
    that in a formula via `resolved_pos` below: FLEX resolves to the
    named player's real position (`raw_tab`'s own `Pos.` column, VLOOKUP
    by Name), every other slot keeps its own label (QB/DST can never
    legally sit in FLEX, so trusting their own slot label is always
    correct -- this fix only mattered for RB).

    `COUNTIFS(range,range)`'s self-referential duplicate-count trick (the
    ORIGINAL implementation, still used elsewhere in this codebase, e.g.
    `sheet_pool_formulas.py`) requires a real cell RANGE argument, not a
    computed array -- `resolved_pos` is a formula result, not a range, so
    COUNTIFS can't take it. Rebuilt as a matrix comparison instead:
    `(gameid_range = TRANSPOSE(gameid_range))` broadcasts to an NxN
    pairwise-equality matrix (confirmed empirically on the template's
    Scratch tab, same discipline as every other array-broadcast finding
    this session), multiplied by both a normal and a transposed copy of
    the RB mask to keep only RB-vs-RB pairs with a real (non-blank)
    shared GameID, summed, then the N self-matches (i==j, every RB
    trivially shares a GameID with itself) subtracted back out. A
    strictly positive remainder means at least one off-diagonal RB pair
    shares a game."""
    qb_team = (
        f"IFERROR(INDEX(${team_col}${start}:${team_col}${end},"
        f'MATCH("QB",${position_col}${start}:${position_col}${end},0)),"")'
    )
    dst_opp = (
        f"IFERROR(INDEX(${opp_col}${start}:${opp_col}${end},"
        f'MATCH("DST",${position_col}${start}:${position_col}${end},0)),"")'
    )
    dst_vs_own_qb = f'IF(AND({qb_team}<>"",{dst_opp}<>"",{qb_team}={dst_opp}),"DST/QB","")'

    position_rng = f"${position_col}${start}:${position_col}${end}"
    gameid_rng = f"${gameid_col}${start}:${gameid_col}${end}"
    resolved_pos = (
        f'IF({position_rng}="FLEX",'
        f'IFERROR(VLOOKUP($A${start}:$A${end},{raw_tab}!$A:$B,2,FALSE),""),'
        f"{position_rng})"
    )
    is_rb = f'({resolved_pos}="RB")'
    rb_pair_matches = (
        f'SUMPRODUCT(({gameid_rng}=TRANSPOSE({gameid_rng}))*({gameid_rng}<>"")*{is_rb}*TRANSPOSE({is_rb}*1))'
    )
    rb_self_matches = f'SUMPRODUCT({is_rb}*({gameid_rng}<>"")*1)'
    rb_per_game = f'IF({rb_pair_matches}-{rb_self_matches}>0,"RB/GAME","")'
    both = f'TEXTJOIN(" ",TRUE,{dst_vs_own_qb},{rb_per_game})'
    # December batch item 4: on a small slate both rules are off (`small_slate.py`), so neither is flagged.
    return f'IF({small_slate},"",{both})' if small_slate else both


def _small_slate_formula(edge_tab: str, max_games: int) -> str:
    """TRUE on a small slate: EdgeRaw's distinct `GameID`s (the slate's games, the sheet's own count of what
    `small_slate.SlateSize` reads from the draft group) number 1 to `max_games` (`[small_slate] max_games`).
    FALSE on an empty EdgeRaw (before the first sync), so the rules stay on until the slate is known.
    `GameID`'s letter comes from `derived.edge_sheet_letter`, never typed."""
    letter = edge_sheet_letter("GameID")
    games = f"{edge_tab}!${letter}$2:${letter}"
    return f'LET(n,IFERROR(COUNTUNIQUE(FILTER({games},{games}<>"")),0),AND(n>0,n<={max_games}))'


def _flex_order_formula(
    start: int, end: int, *, position_col: str, gamestart_col: str, raw_tab: str = PLAYER_POOL_RAW_TAB
) -> str:
    """The FLEX rule (`flex_order.py`) as the text of an `Issues` cell, WITHOUT the leading `=`: "Move Puka
    Nacua to FLEX (plays SNF)" when a player of the flex position kicks off later than whoever sits in FLEX,
    else "". Goes on the block's FLEX row, so it spills right into the empty cells beside it.

    Read per block, by range: names in column A, the fixed slot labels in `position_col`, kickoffs in
    `gamestart_col` (Lineups' linked `GameStart`: TFFB's Eastern wall-clock text, so the ISO string is
    parsed with DATEVALUE + TIMEVALUE and compared with NOW(), which is Eastern when the sheet's time zone
    is -- `dfs setup`/`doctor` keep it America/New_York). A FLEX player's real position comes from
    `raw_tab` (the slot label says only "FLEX"). Quiet unless exactly one player has the latest kickoff
    (a tie is left as it is), every flex-position player has a kickoff, and neither the player who should
    move in nor the one in FLEX has kicked off yet (a started player is never moved)."""
    names = f"$A${start}:$A${end}"
    labels = f"${position_col}${start}:${position_col}${end}"
    starts = f"${gamestart_col}${start}:${gamestart_col}${end}"
    when = (
        'IF(WEEKDAY(mx)=5,"TNF",IF(WEEKDAY(mx)=2,"MNF",IF(AND(WEEKDAY(mx)=1,HOUR(mx)>=19),"SNF",'
        'TEXT(mx,"ddd")&" "&LOWER(TEXT(mx,"h:mm am/pm")))))'
    )
    return (
        "IFERROR(LET("
        f"nm,{names},"
        f"ps,{labels},"
        f"gs,{starts},"
        f'rp,ARRAYFORMULA(IF(ps="FLEX",IFERROR(VLOOKUP(nm,{raw_tab}!$A:$B,2,FALSE),""),ps)),'
        'k,ARRAYFORMULA(IF(gs="","",DATEVALUE(LEFT(gs,10))+TIMEVALUE(MID(gs,12,8)))),'
        'fp,IF(COUNTIF(rp,"RB")>2,"RB",IF(COUNTIF(rp,"WR")>3,"WR",IF(COUNTIF(rp,"TE")>1,"TE",""))),'
        'known,AND(fp<>"",SUMPRODUCT((rp=fp)*1)=SUMPRODUCT((rp=fp)*ISNUMBER(k))),'
        "mx,IF(known,MAX(FILTER(k,rp=fp)),0),"
        "last,SUMPRODUCT((rp=fp)*(k=mx)),"
        'kf,INDEX(k,MATCH("FLEX",ps,0)),'
        "who,INDEX(nm,MATCH(1,ARRAYFORMULA((rp=fp)*(k=mx)),0)),"
        "IF(AND(known,last=1,kf<>mx,mx>NOW(),kf>NOW()),"
        f'"Move "&who&" to FLEX (plays "&{when}&")","")'
        '),"")'
    )


def _weak_cash_formula(totals_row: int, cash_col: str) -> str:
    """ "Weak for cash" when the Total row's marker says Cash and its cash chance reads `under` (the band
    word written there by `sheet_lineup_sim`); empty otherwise, and while the cell is blank (an unbuilt
    lineup, or a sync that has not simulated it yet)."""
    cell = f"{cash_col}{totals_row}"
    return f'IF(AND($A{totals_row}="Cash",LEFT({cell},{len(UNDER)})="{UNDER}"),"Weak for cash: {UNDER}","")'


def _notes_formula(parts: list[str]) -> str:
    """The row under a Total row: "notes: ..." joining whichever nudges apply (weak for cash, missing chalk,
    overused), blank when none does. None of them breaks a lineup, so none of them sits in the
    Total row's Issues cell."""
    if not parts:
        return ""
    joined = f'TEXTJOIN(" · ",TRUE,{",".join(parts)})'
    return f'=IF({joined}="","","{NOTES_PREFIX} "&{joined})'


def _chalk_formula(start: int, end: int, totals_row: int, edge_tab: str) -> str:
    """ "Chalk: Simone 70% +1" on the Total row when this (complete) lineup holds none of the players
    projected at `chalk_watch.CASH_PROJECTED_OWN` (a lineup marked Cash or blank) or `GPP_PROJECTED_OWN`
    (marked GPP) who are not OUT or IR: the most owned one and how many more. Empty otherwise. Read
    straight from EdgeRaw's Name, Own% and Avail columns, found by `derived.edge_sheet_letter`; Own% is a
    projection, so a double-up's real chalk can be higher (`chalk_watch`)."""
    from dfs.chalk_watch import CASH_PROJECTED_OWN, GPP_PROJECTED_OWN

    def col(name: str) -> str:
        letter = edge_sheet_letter(name)
        return f"{edge_tab}!${letter}$2:${letter}"

    names, own, avail = col("Name"), col("Own%"), col("Avail")
    mine = f"$A${start}:$A${end}"
    found = (
        f'FILTER({{{names},{own}}},ISNUMBER({own}),{own}>=IF($A{totals_row}="GPP",'
        f'{GPP_PROJECTED_OWN:g},{CASH_PROJECTED_OWN:g}),{names}<>"",ISNA(MATCH({names},{mine},0)),'
        f'{avail}<>"OUT",{avail}<>"IR")'
    )
    return (
        f'IF(COUNTA({mine})<9,"",LET(f,{found},IFERROR("Chalk: "&INDEX(SORT(f,2,FALSE),1,1)&" "&'
        f'TEXT(INDEX(SORT(f,2,FALSE),1,2),"0%")&IF(ROWS(f)>1," +"&(ROWS(f)-1),""),"")))'
    )


def _overuse_formula(start: int, end: int, name_blocks: list[tuple[int, int]]) -> str:
    """ "Overused: Bijan Robinson 9/14 +1" on the Total row: a player of THIS lineup who is in more than
    `lineup_watch.OVERUSE_SHARE` of the built lineups (complete ones, counted by formula from `name_blocks`;
    nothing below `MIN_LINEUPS`). Names are counted over the whole Name column, where only players appear."""
    from dfs.lineup_watch import MIN_LINEUPS, OVERUSE_SHARE

    first, last = name_blocks[0][0], name_blocks[-1][1] + 1
    column = f"$A${first}:$A${last}"
    mine = f"$A${start}:$A${end}"
    built = "+".join(f"(COUNTA($A${s}:$A${e})=9)" for s, e in name_blocks)
    return (
        f'IF(COUNTA({mine})<9,"",LET(n,{built},f,FILTER({mine},{mine}<>"",'
        f"COUNTIF({column},{mine})/n>{OVERUSE_SHARE:g}),"
        f'IF(n<{MIN_LINEUPS},"",IFERROR("Overused: "&INDEX(f,1)&" "&COUNTIF({column},INDEX(f,1))&"/"&n&'
        f'IF(ROWS(f)>1," +"&(ROWS(f)-1),""),""))))'
    )


def _totals_check_formula(
    start: int,
    end: int,
    totals_row: int,
    salary_col: str,
    *,
    stack_check: str | None = None,
) -> str:
    """Salary cap, roster completeness, or OK -- on the block's totals
    row (Fix 2.4: `totals_row` is `end + 1`, a real separate row now, not
    `end` itself). `salary_col` is found by header name at the call site
    (DK Sal), never hardcoded -- this used to read the literal column
    `D`, true only because DK Sal happened to sit there before Phase 3's
    reorder moved it.

    `stack_check` (Part 7.4, `_stack_check_formula`'s own output, passed
    in rather than built here so this function's own cap/completeness
    logic stays independently testable) is appended ADDITIVELY --
    "OVER $500 RB/GAME", say -- rather than replacing whatever OVER/
    INCOMPLETE/OK already resolved to, so a real stack violation is never
    silently masked by an unrelated cap/completeness issue (the same
    "don't let one condition hide another" principle `Flags` already
    established after Part 1.1's LINE-suppresses-everything bug). `None`
    (the caller's default when Position/Team/Opp/GameID aren't all
    linked yet) reproduces the exact prior behaviour.

    Only what breaks a lineup goes here; the nudges are on the row below (`_notes_formula`)."""
    cap_or_completeness = (
        f'IF(COUNTA($A${start}:$A${end})=0,"",'
        f'IF({salary_col}{totals_row}>50000,"OVER "&TEXT({salary_col}{totals_row}-50000,"$#,##0"),'
        f"IF(COUNTA($A${start}:$A${end})<9,"
        f'"INCOMPLETE "&COUNTA($A${start}:$A${end})&"/9","OK")))'
    )
    if not stack_check:
        return f"={cap_or_completeness}"
    base = f"({cap_or_completeness})"
    broken = f'IF({base}="OK",{stack_check},{base}&" "&{stack_check})'
    return f'=IF({base}="","",IF({stack_check}="",{base},{broken}))'


LINEUPS_IDENTITY_COLUMNS = ("Name", "Pos.", "Team")


def polish_lineups_identity_cells(
    client: SheetsClient, tab: str, *, header_row: int, name_blocks: list[tuple[int, int]]
) -> str:
    """Week 5: Lineups' identity cells (Name, Pos., Team) are PLAIN WHITE in every lineup block, so a
    correlation tint (`sheet_lineup_tints`: blue stack, amber bring-back, lavender other) is the only
    colour there and reads at a glance. Column A of a block is still where you type a player, but it no
    longer carries the pale-yellow "you type here" fill -- the yellow sat too close to the amber
    bring-back tint to tell apart -- and `Pos.` no longer has its per-position tint
    (`polish_builder_tab(position_tint=False)`). Every other tab keeps both.

    A static white fill is a layer below the conditional tint rules and below the guardrail / typo-guard
    warnings, so a tint or a red warning still wins over it. Columns are found by header text."""
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"
    header_rows = client.read_range(tab, f"A{header_row}:{header_row}")
    header = header_rows[0] if header_rows else []
    letters = [column_letter(header.index(n)) for n in LINEUPS_IDENTITY_COLUMNS if n in header]
    if not letters:
        return f"{tab}: Name/Pos./Team not found in the header -- identity cells left alone"
    for start, end in name_blocks:
        for letter in letters:
            client.format_range(tab, f"{letter}{start}:{letter}{end}", {"backgroundColor": WHITE})
    return f"{tab}: Name/Pos./Team plain white across {len(name_blocks)} lineup block(s)"


# A Total row's ownership sum: a percent on the right (the scoreboard's cell until 2026-12-12).
_OWN_TOTAL_FORMAT = {
    "numberFormat": {"type": "PERCENT", "pattern": "0.0%"},
    "horizontalAlignment": "RIGHT",
    "wrapStrategy": "OVERFLOW_CELL",
    "textFormat": {"bold": False, "fontSize": 10},
}
_ISSUES_SUMMARY_FORMAT = {"horizontalAlignment": "LEFT", "textFormat": {"bold": True}}

# The projections that get a nine-slot Total on Lineups (2026-10-17): `CalPts` is the headline one, `AggPts`
# and the two shadow sources sit beside it. `Pts` has its own plain SUM.
NINE_SLOT_TOTAL_COLUMNS = ("AggPts", "CalPts", "EspnPts", "PropPts")


def _nine_slot_total_formula(letter: str, start: int, end: int) -> str:
    """A lineup's total of one projection column (`AggPts`, `EspnPts`, `PropPts`), but only when
    EVERY slot has a number: a partial sum would read as a low projection (a DST never has `PropPts`, and a
    player a source did not rate is blank), so the cell stays blank. The slot count comes from the block."""
    cells = f"{letter}{start}:{letter}{end}"
    return f'=IF(COUNT({cells})={end - start + 1},SUM({cells}),"")'


def _running_total_formula(letter: str, start: int, end: int) -> str:
    """`CalPts`' Total: the players in so far, as the lineup is built (it took over from `Pts`' running sum,
    which is folded away). Blank with nobody in, and while a player who is in has no number: a sum missing
    one would read as a low projection."""
    cells, names = f"{letter}{start}:{letter}{end}", f"$A${start}:$A${end}"
    return f'=IF(OR(COUNT({cells})=0,COUNT({cells})<COUNTA({names})),"",SUM({cells}))'


def polish_lineups_totals_rows(
    client: SheetsClient, tab: str, *, header_row: int, name_blocks: list[tuple[int, int]], salary_cap: int
) -> str:
    """Fix 2.4: every totals row (the row directly below each block's 9th
    real slot) was being treated as a tenth roster slot by every
    VLOOKUP-by-name column -- Venue, O/U, Spread, Team Implied,
    OppPosRank, and the entire EdgeRaw-linked block (CeilVal..Flag), all
    permanently `#N/A` since a totals row's own Name cell (column A) is
    always blank. This clears those dead cells, sums Ceil onto the totals
    row the same way Pts already is (only Salary and Pts were summed
    before; Sam had been hand-editing Ceil totals into lineups), and
    labels the row so it reads as a footer rather than a broken slot.
    Issues is left alone -- it already holds the real cap/completeness
    check, not a dead VLOOKUP, despite sitting near the columns that do.

    Phase 6, Part 1 (2026-09-17): Pts and Rstr%'s totals-row cells are
    ALSO now unconditionally overwritten with a real `SUM`, not left
    alone. They were assumed (see the paragraph above, before this fix)
    to "already hold real, working formulas" -- verified false live: only
    5 of 20 blocks (0, 1, 2, 3, 6) actually had `=SUM(...)`; the other 15
    had `=VLOOKUP($A<row>,PlayerPoolRaw!$A:S,11,false)` /
    `,14,false)` sitting in Pts/Rstr% instead -- a lookup against the
    totals row's own permanently-blank Name cell, which resolves to
    `#N/A` the moment a lineup in one of those blocks is built. Not
    written by any `dfs` command (same as Salary's own totals-row SUM,
    which was and still is correct on every block) -- likely a stale
    hand-edit or an incomplete copy/paste, not a code defect. Fixed the
    same self-healing way Ceil already was: derived from `name_blocks`,
    rewritten unconditionally on every call.

    "Total" sits at Opp.'s column (left of the Salary sum), an otherwise-
    dead cell on a totals row -- unchanged since Phase 3. "Remaining" used
    to sit a dozen columns away at Venue (the number) and Val (the label),
    both incidental leftovers of an even older, pre-Phase-3 layout -- Fix
    2.4/Phase 3's own history is in CONTRIBUTING.md's changelog.

    Week 3 feedback (A8), 2026-09-22: Sam: "In lineups, I'd like remaining
    under the total, not off to the side (I manually did it this week)."
    Found live: no code had ever actually written the documented "average
    remaining per slot" helper row either (docs/SHEET_REFERENCE.md
    described `polish_lineups_remaining_per_slot_helper` as regenerating
    a genuinely hand-authored `INDIRECT` formula -- but that formula was
    never actually present on the template OR the live sheet, so that
    function silently no-op'd on every single call it ever made; verified
    directly before touching anything, not assumed). Sam's own hand-edit
    on the live sheet matched exactly what's built here: `Remaining` now
    lives ONE ROW BELOW the totals row, in the SAME column as `Total`'s
    own Salary sum (`salary_col`) -- read directly off that row rather
    than an `INDIRECT`-built reference, since this function writes it
    fresh every time rather than trying to preserve a hand-authored
    formula's position across a reorder; there is nothing left to
    preserve. Its own "Remaining" label sits directly below "Total"'s,
    same column (`total_label_col`). `Venue`'s old totals-row cell and
    Val's old "Remaining" label are both now genuinely dead and cleared
    like any other stale cell.

    Average remaining per unfilled slot (A8's second ask) rides on the
    SAME new row, in `Pts`'s column (otherwise dead there) --
    `remaining / COUNTBLANK(this block's Name cells)`, blank (not a
    divide-by-zero error) once every slot is filled, same "blank over a
    confusing error" instinct as `% of Cap`'s own guard.

    Column positions are found from the tab's own header, never
    hardcoded -- same reasoning as every other lookup-by-name function in
    this file. Idempotent: every write here is a plain overwrite (a
    formula, a label, or a cleared cell), safe to re-run.
    """
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"
    header_rows = client.read_range(tab, f"A{header_row}:{header_row}")
    header = header_rows[0] if header_rows else []
    if not header:
        return f"{tab}: no header found at row {header_row} -- skipped"

    def col(name: str) -> str | None:
        return column_letter(header.index(name)) if name in header else None

    # The scoreboard's own cells are the simulator's: blanking them would lose them until the next sync.
    scoreboard = [header[i] for i in sim_slots(header) or []]
    # The nine-slot projection totals are written below, so they are not "dead" here.
    dead_columns = [
        c
        for c in ("O/U", "Spread", "Team Implied", "OppPosRank", *LINKED_EDGE_COLUMNS)
        if col(c) and c not in NINE_SLOT_TOTAL_COLUMNS and c not in scoreboard
    ]
    ceil_col = col("Ceil")
    pts_col = col("Pts")
    rstr_col = col("Own%")
    salary_col = col("DK Sal")
    total_label_col = col("Opp.")
    # A8: Venue's old remaining-cap NUMBER and Val's old "Remaining" LABEL
    # are both genuinely dead now that both live one row below instead --
    # cleared alongside Team's old "Total" leftover, same reasoning. A
    # plain set: Venue shows up in both original reasons, only worth
    # clearing once.
    stale_total_cols = {
        col(name)
        for name in ("Team", "Venue", "Val")
        if col(name) and name not in scoreboard and col(name) != total_label_col
    }
    # The average left per open slot sits under the points total he can see.
    average_col = col("CalPts") or pts_col
    issues_col = col(_GUARDRAILS_HEADER)
    position_col = col("Pos.")

    cleared = 0
    labeled = 0
    summed = 0
    reset = 0
    for start, end in name_blocks:
        totals_row = end + 1
        remaining_row = totals_row + 1
        for name in dead_columns:
            letter = col(name)
            client.update_range(tab, f"{letter}{totals_row}", [[""]])
            cleared += 1
        for stale_col in sorted(stale_total_cols):
            client.update_range(tab, f"{stale_col}{totals_row}", [[""]])
        if ceil_col:
            ceil_sum = f"=SUM({ceil_col}{start}:{ceil_col}{end})"
            client.update_range(tab, f"{ceil_col}{totals_row}", [[ceil_sum]])
            summed += 1
        if pts_col:
            pts_sum = f"=SUM({pts_col}{start}:{pts_col}{end})"
            client.update_range(tab, f"{pts_col}{totals_row}", [[pts_sum]])
            summed += 1
        for projection in NINE_SLOT_TOTAL_COLUMNS:
            if col(projection):
                letter = col(projection)
                total = _running_total_formula if projection == "CalPts" else _nine_slot_total_formula
                client.update_range(tab, f"{letter}{totals_row}", [[total(letter, start, end)]])
                # formatted exactly like the Pts total beside them, so CalPts reads as the same kind of number
                client.format_range(tab, f"{letter}{totals_row}", FIELD_FORMATS["Pts"])
                summed += 1
        if rstr_col:
            rstr_sum = f"=SUM({rstr_col}{start}:{rstr_col}{end})"
            client.update_range(tab, f"{rstr_col}{totals_row}", [[rstr_sum]])
            summed += 1
        # CashOwn and GppOwn add up like Own% does (the lineup's total ownership, in each kind). Found by
        # header name; a column the scoreboard sits in is never summed (`sheet_lineup_sim.TOTAL_SUM_HEADERS`).
        for name in TOTAL_SUM_HEADERS:
            if name == "Own%" or not col(name) or name in scoreboard:
                continue  # Own% is summed above
            letter = col(name)
            client.update_range(tab, f"{letter}{totals_row}", [[f"=SUM({letter}{start}:{letter}{end})"]])
            client.format_range(tab, f"{letter}{totals_row}", _OWN_TOTAL_FORMAT)
            summed += 1
        if total_label_col:
            client.update_range(tab, f"{total_label_col}{totals_row}", [["Total"]])
            labeled += 1
        # A8: Remaining -- value and label both -- now sits directly below
        # Total, in the same two columns, rather than off to the side.
        if salary_col:
            remaining_formula = f"={salary_cap}-{salary_col}{totals_row}"
            client.update_range(tab, f"{salary_col}{remaining_row}", [[remaining_formula]])
        if total_label_col:
            client.update_range(tab, f"{total_label_col}{remaining_row}", [["Remaining"]])
            labeled += 1
        # A8: average remaining per unfilled slot, same new row, CalPts'
        # column (Pts' until 2026-12-10, now folded) -- blank once the block
        # is full rather than a #DIV/0! error.
        if pts_col and average_col != pts_col:
            client.update_range(tab, f"{pts_col}{remaining_row}", [[""]])
        if average_col and salary_col:
            name_range = f"$A${start}:$A${end}"
            avg_formula = (
                f'=IF(COUNTBLANK({name_range})=0,"",{salary_col}{remaining_row}/COUNTBLANK({name_range}))'
            )
            client.update_range(tab, f"{average_col}{remaining_row}", [[avg_formula]])
            # Fix 6.3 (Week 3 fixes, 2026-09-23): this cell holds a dollar
            # value, not points -- Pts' own column-wide format (FIELD_
            # FORMATS["Pts"], "0.0") rendered it as a raw "5555.6" instead
            # of matching Remaining's own "$5,556" one row up. A direct
            # per-cell override, since the rest of the Pts column must
            # stay in the "0.0" points format.
            client.format_range(tab, f"{average_col}{remaining_row}", FIELD_FORMATS["DK Sal"])
        # What Issues says, at the left edge too: Issues itself sits past what half a screen shows. It runs
        # on over the blank Team cell beside it.
        if position_col and issues_col:
            client.update_range(tab, f"{position_col}{totals_row}", [[f"={issues_col}{totals_row}"]])
            client.format_range(tab, f"{position_col}{totals_row}", _ISSUES_SUMMARY_FORMAT)
        # Column A (Name) on a totals row still carried the same input
        # background AND typo-guard player dropdown as a real roster
        # slot -- a leftover from before an earlier fix (2.4) shrank each
        # block's own range to exclude the totals row, never retroactively
        # cleaned up off the row it stopped covering. Found live, from a
        # screenshot: the totals row showed the exact same dropdown arrow
        # as the real slot above it.
        client.clear_data_validation(tab, f"A{totals_row}")
        client.format_range(tab, f"A{totals_row}", {"backgroundColor": WHITE})
        reset += 1
    if position_col and issues_col:  # the summary wears Issues' own chips (polish cleared the tab's rules)
        last = max(end for _, end in name_blocks) + 1
        for condition_type, value, fmt in _GUARDRAILS_CHIPS:
            client.add_boolean_rule(
                tab,
                f"{position_col}2:{position_col}{last}",
                condition_type=condition_type,
                values=[value],
                fmt=fmt,
            )

    return (
        f"{tab}: {len(name_blocks)} totals row(s) -- {cleared} dead VLOOKUP(s) cleared, "
        f"{summed} sum(s) written (Ceil/Pts/Own%/CashOwn/GppOwn), {labeled} label(s) written, "
        f"{reset} Name cell(s) un-typo-guarded"
    )


def polish_guardrails(
    client: SheetsClient,
    tab: str,
    *,
    header_row: int,
    name_blocks: list[tuple[int, int]],
    header_repeats_at: list[int] | None = None,
    edge_tab: str = "EdgeRaw",
    small_slate_max_games: int | None = None,
) -> str:
    """Each lineup block currently checks exactly one thing (salary
    remaining, via its own DK Sal-column formulas). This adds the checks
    that actually catch mistakes, in the "Issues" column -- found by
    header name (see the module-level note by `_GUARDRAILS_HEADER` on why
    this was a hardcoded column letter before Phase 3 and why that broke).

    Per roster slot: DUPLICATE if the same name appears twice in that
    lineup, else that pick's Avail flag (OUT/IR/Q) if it has one. On the
    block's totals row: OVER the cap, INCOMPLETE (fewer than 9 picks),
    Part 7.4's two stack-rule violations (DST/QB, RB/GAME -- see
    `_stack_check_formula`), any combination of those additively, or OK. Only what is broken. On the row
    under it, in grey after "notes:" (`_notes_formula`): weak for cash, missing chalk, overused.
    The Avail/DK Sal/Pos./Team/Opp./GameID columns are all found by
    header name, never a hardcoded letter -- exactly the class of
    assumption that caused this feature's own prerequisite bug (see
    CONTRIBUTING.md's changelog); skips cleanly if `dfs setup link-edge`
    hasn't run yet, or if "Issues"/"DK Sal" aren't in the header for some
    other reason. The two stack checks specifically degrade gracefully
    (no crash, just skipped) if Position/Team/Opp./GameID aren't all
    linked yet -- they're additive on top of the cap/completeness check,
    never a hard requirement for this function to run at all.

    `small_slate_max_games` (December batch item 4; `[small_slate] max_games`, or None when `[small_slate]
    hard_rules` keeps the rules on everywhere): on a slate of that many games or fewer the builders' two
    hard rules are off (`small_slate.py`), so the Total row no longer says DST/QB or RB/GAME there. The
    sheet decides by itself (`_small_slate_formula`, from EdgeRaw's games), so a sheet copied from the
    template follows its own slate with no rewrite.

    `header_repeats_at` (Fix 2.6) re-prints the header at Lineups' repeated
    sub-header rows too -- the original version only wrote it once, at
    `header_row`, which is why 19 of 20 blocks were missing it (found by
    Sam: "the Check header appears only on the pool and the first
    lineup"). `link_edge_columns`/`polish_builder_tab` already take the
    same parameter for the same reason; this was the one column that
    hadn't caught up.

    Re-runnable -- clears only the Issues column's own conditional-format
    rules first, never the tab's other rules, which
    `sheet_links.link_edge_columns` already owns.
    """
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"

    header_rows = client.read_range(tab, f"A{header_row}:{header_row}")
    header = header_rows[0] if header_rows else []
    if "Avail" not in header:
        return f"{tab}: 'Avail' not linked yet (run `dfs setup link-edge` first) -- skipped"
    if _GUARDRAILS_HEADER not in header:
        return f"{tab}: {_GUARDRAILS_HEADER!r} column not found in header -- skipped"
    if "DK Sal" not in header:
        return f"{tab}: 'DK Sal' column not found in header -- skipped"
    avail_col = column_letter(header.index("Avail"))
    salary_col = column_letter(header.index("DK Sal"))
    guardrails_col = column_letter(header.index(_GUARDRAILS_HEADER))
    key_col = column_letter(header.index(LINEUP_KEY_HEADER)) if LINEUP_KEY_HEADER in header else "A"

    # Part 7.4: the two stack checks are additive, not required -- a
    # Lineups build that predates `GameID` being linked (or mid-migration)
    # still gets its cap/completeness check exactly as before.
    stack_cols = ("Pos.", "Team", "Opp.", "GameID")
    stack_ready = all(name in header for name in stack_cols)
    position_col, team_col, opp_col, gameid_col = (
        (column_letter(header.index(name)) for name in stack_cols)
        if stack_ready
        else (None, None, None, None)
    )

    small_slate = (
        _small_slate_formula(edge_tab, small_slate_max_games)
        if small_slate_max_games is not None and client.tab_exists(edge_tab)
        else None
    )

    # The FLEX row also says when the FLEX should hold someone else (the latest kickoff of the flex position):
    # it needs the slot labels (`Pos.`) and the linked `GameStart`; an older sheet without them skips it.
    flex_ready = "Pos." in header and "GameStart" in header
    flex_position_col = column_letter(header.index("Pos.")) if flex_ready else None
    gamestart_col = column_letter(header.index("GameStart")) if flex_ready else None

    # The cash chance sits on each Total row, in the third of the four scoreboard columns (by header name);
    # without the slots (an old sheet) the weak-cash note is simply left out.
    slots = sim_slots(header)
    cash_col = column_letter(slots[2]) if slots else None

    client.set_column_widths(tab, {guardrails_col: ISSUES_WIDTH})
    client.update_range(tab, f"{guardrails_col}{header_row}", [[_GUARDRAILS_HEADER]])
    for repeat_row in header_repeats_at or []:
        client.update_range(tab, f"{guardrails_col}{repeat_row}", [[_GUARDRAILS_HEADER]])

    for start, end in name_blocks:
        totals_row = end + 1
        rows = [[_slot_check_formula(start, end, row, avail_col, key_col)] for row in range(start, end + 1)]
        if flex_ready:
            flex_row = start + ROSTER_SLOTS.index("FLEX")
            flex_issue = _flex_order_formula(
                start, end, position_col=flex_position_col, gamestart_col=gamestart_col
            )
            slot_check = rows[flex_row - start][0][1:]  # without the leading "="
            rows[flex_row - start] = [f'=TEXTJOIN(" ",TRUE,{slot_check},{flex_issue})']
        stack_check = (
            _stack_check_formula(
                start,
                end,
                position_col=position_col,
                team_col=team_col,
                opp_col=opp_col,
                gameid_col=gameid_col,
                small_slate=small_slate,
            )
            if stack_ready
            else None
        )
        nudges = [
            _weak_cash_formula(totals_row, cash_col) if cash_col else None,
            _chalk_formula(start, end, totals_row, edge_tab) if client.tab_exists(edge_tab) else None,
            _overuse_formula(start, end, name_blocks),
        ]
        rows.append([_totals_check_formula(start, end, totals_row, salary_col, stack_check=stack_check)])
        rows.append([_notes_formula([n for n in nudges if n])])
        notes_row = totals_row + 1
        client.update_range(tab, f"{guardrails_col}{start}:{guardrails_col}{notes_row}", rows)
        client.format_range(tab, f"{guardrails_col}{notes_row}", _NOTES_FORMAT)
        # The cell clips at ISSUES_WIDTH, so the full warnings live in a note on each cell.
        notes = {f"{guardrails_col}{row}": ISSUES_SLOT_NOTE for row in range(start, end + 1)}
        if flex_ready:
            notes[f"{guardrails_col}{start + ROSTER_SLOTS.index('FLEX')}"] = ISSUES_FLEX_NOTE
        notes[f"{guardrails_col}{totals_row}"] = ISSUES_TOTAL_NOTE
        client.set_cell_notes(tab, notes)

    client.clear_conditional_formats(tab, column=guardrails_col)
    last_row = max(end for _, end in name_blocks) + 2
    a1_range = f"{guardrails_col}2:{guardrails_col}{last_row}"
    for condition_type, value, fmt in (*_GUARDRAILS_CHIPS, _NOTES_RULE):
        client.add_boolean_rule(tab, a1_range, condition_type=condition_type, values=[value], fmt=fmt)

    return f"{tab}: guardrails applied to column {guardrails_col} across {len(name_blocks)} lineup(s)"


# ---------------------------------------------------------------------------
# Bankroll (Direction G)
# ---------------------------------------------------------------------------

_CURRENCY = _num("$#,##0.00", "CURRENCY")
_PERCENT = _num("0.0%", "PERCENT")

# The KPI block at the top of Bankroll, addressed by the cells the tab
# already uses. Rows 1-13 only; both ledgers live below row 15 and are not
# touched here beyond their header rows and money columns.
# Row 11 is the Weekly Other line (Plan D item 2, `sheet_bankroll_other.OTHER_SUMMARY_ROW`; blank on a
# sheet without it, where formatting it changes nothing visible).
BANKROLL_CURRENCY_CELLS = ["B1:B2", "D1:D3", "F1", "I1:I2", "B6:B7", "B9", "D11:D13", "F11:F13", "H11:H13"]
BANKROLL_PERCENT_CELLS = ["D4", "F2", "B8", "B10", "B11:B13"]
BANKROLL_LABEL_CELLS = ["A1:A13", "C1:C4", "E1:E2", "G11:G13", "H1:H2", "C11:E13"]
# The KPI block is rows 1..BANKROLL_KPI_LAST_ROW (the Betting summary row is the last;
# a test pins it to `sheet_bankroll_view.SUMMARY_ROW`). Its numeric value cells align
# right and everything else in it (labels, the W-L-P record text) aligns left. Declared
# cells, not sampled values: a blank week's guarded formulas return "" and must still
# align right once they fill.
BANKROLL_KPI_LAST_ROW = 14
BANKROLL_KPI_LAST_COLUMN = "J"
BANKROLL_VALUE_CELLS = [
    "B1:B2",
    "D1:D4",
    "F1:F2",
    "I1:I2",
    "B6:B10",
    "B11:B14",
    "D11:D14",
    "F11:F14",
    "H11:H14",
]
# Every ledger is a text column A (entry name) and numbers across the rest.
BANKROLL_LEDGER_LAST_COLUMN = {"betting": "F", "cash": "J", "gpp": "J", "other": "J"}


def polish_bankroll(
    client: SheetsClient,
    tab: str,
    *,
    cash: tuple[int, int, int],
    gpp: tuple[int, int, int],
    betting: tuple[int, int, int] | None = None,
    other: tuple[int, int, int] | None = None,
    entry_key_columns: tuple[str, ...] = (),
) -> str:
    """Direction G: the same ledger, read as a scoreboard.

    `betting` is the Betting ledger's (header_row, first_row, last_row), passed in
    because those rows are `sheet_bankroll_view`'s constants (which imports this
    module); it only affects alignment.

    Currency and percent formats across the KPI block, the two ledger
    header rows given the same dark treatment as everywhere else, money
    columns formatted, and green/red on the net figures. `cash` and `gpp`
    are (header_row, first_row, last_row) straight from config, so no row
    number is written here.

    `entry_key_columns` (Fix 2.17) hides `bankroll.sync_bucket`'s dedupe
    key column(s) -- an unexplained value with no header sitting in the
    middle of the ledger otherwise (Sam: "a stray column appears at L
    after sync"). Hidden, not deleted or moved -- `sync_bucket` still
    writes real dedupe keys there every sync; same "grouped/hidden, never
    gone" treatment as EdgeRaw's own `Id` column.
    """
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"

    client.clear_conditional_formats(tab)
    for col in sorted(set(entry_key_columns)):
        client.hide_columns(tab, col, col)

    for rng in BANKROLL_CURRENCY_CELLS:
        client.format_range(tab, rng, _CURRENCY)
    for rng in BANKROLL_PERCENT_CELLS:
        client.format_range(tab, rng, _PERCENT)
    for rng in BANKROLL_LABEL_CELLS:
        client.format_range(
            tab, rng, {"textFormat": {"foregroundColor": INK_MUTED, "fontSize": 9, "bold": False}}
        )

    # The three figures worth reading first, made bigger than their labels.
    for cell in ("B1", "B2", "F1"):
        client.format_range(tab, cell, {"textFormat": {"bold": True, "fontSize": 12, "foregroundColor": INK}})

    for header_row, first, last in (cash, gpp, *([other] if other else [])):
        client.format_range(tab, f"A{header_row}:J{header_row}", _HEADER_FMT)
        client.format_range(tab, f"B{first}:B{last}", _num("0"))
        client.format_range(tab, f"C{first}:C{last}", _num("0.0"))
        for col in ("D", "F", "G"):
            client.format_range(tab, f"{col}{first}:{col}{last}", _CURRENCY)
        for col in ("I", "J"):
            client.format_range(tab, f"{col}{first}:{col}{last}", _PERCENT)

    # One alignment rule (see `column_alignment`): text left, numbers right, each ledger
    # header over its own column. Left first, then the numeric cells right over it.
    client.format_range(
        tab,
        f"A1:{BANKROLL_KPI_LAST_COLUMN}{BANKROLL_KPI_LAST_ROW}",
        {"horizontalAlignment": "LEFT"},
    )
    for rng in BANKROLL_VALUE_CELLS:
        client.format_range(tab, rng, {"horizontalAlignment": "RIGHT"})
    ledgers = [("cash", cash), ("gpp", gpp)] + ([("betting", betting)] if betting else [])
    ledgers += [("other", other)] if other else []
    for key, (header_row, _first, last) in ledgers:
        last_col = BANKROLL_LEDGER_LAST_COLUMN[key]
        client.format_range(tab, f"A{header_row}:A{last}", {"horizontalAlignment": "LEFT"})
        client.format_range(tab, f"B{header_row}:{last_col}{last}", {"horizontalAlignment": "RIGHT"})

    # Net green when positive, red when negative -- on the season net, the
    # weekly net, and the Cash/GPP/Betting weekly nets.
    for rng in ("F1", "B9", "H11:H14"):
        client.add_boolean_rule(
            tab,
            rng,
            condition_type="NUMBER_GREATER",
            values=["0"],
            fmt={"textFormat": {"foregroundColor": OK_FG, "bold": True}},
        )
        client.add_boolean_rule(
            tab,
            rng,
            condition_type="NUMBER_LESS",
            values=["0"],
            fmt={"textFormat": {"foregroundColor": CRIT_FG, "bold": True}},
        )

    return f"{tab}: KPI block tiled, ledger headers styled, money columns formatted"


# ---------------------------------------------------------------------------
# Tab chrome (Direction M, plus D's colours and hiding -- no renames)
# ---------------------------------------------------------------------------

# Part 4 (2026-09-22): position used to encode frequency (Fix 2.12's
# most-used-first reorder) while colour encoded phase-of-week, and they
# disagreed -- e.g. `Slate Grid` ("decide") sat physically among the
# `contest`-coloured tabs. Committed to week order instead: research,
# shortlist, build, enter, monitor, reconcile, one contiguous colour band
# per phase. `Instructions` moved first -- it explains the sheet and used
# to sit 20th of 21. Tabs absent from a given sheet are skipped, so this
# is safe on both the template and the live copy.
#
# 13 visible tabs, down from 21: `SoSQB`/`SoSRB`/`SoSWr`/`SoSTE`/`SoSDef`
# moved into `HIDE_TABS` below (a synced feed nobody opens directly,
# `SoSComb` stays as the visible lookup); `Scratch`/`EntriesRaw`/`GPPin`/
# `DKLineupsRaw`/`DKLineupsFinal` removed entirely (Part 4b, see
# CONTRIBUTING.md's changelog).
#
# `Movement`/`Slate Grid`'s family tags were flagged as possibly wrong
# independent of ordering (`Movement` is a Thu/Sun research tab, tagged
# `contest`; `Slate Grid` is tagged `decide` but used to sit with the
# `contest` tabs) -- reported to Sam rather than silently retagged; this
# reorder alone already puts `Slate Grid` back among its own `decide`
# family, which was the visible half of that mismatch.
WEEK_ORDER = [
    ("Instructions", "decide"),
    # Slate Grid before Board (Sam, 2026-09-30): the slate-level view comes first.
    ("Slate Grid", "decide"),
    ("Board", "decide"),
    # Edge Finder (2026-10-07): right after Board. Written by the sync, nothing on it is typed.
    ("Edge Finder", "decide"),
    ("EdgeRaw", "decide"),
    ("Player Pool", "build"),
    # Suggested builds (Week 6): written by `dfs lineups suggest`; between the pool and the lineups you type.
    ("Suggested", "build"),
    # Stacks (2026-10-21): the QB stack ranker, right after Suggested. Written by Python (`dfs setup stacks`,
    # then `dfs stacks` / `dfs sync`); nothing on it is typed.
    ("Stacks", "build"),
    ("Lineups", "build"),
    ("DK Upload", "build"),
    ("Exposure", "contest"),
    ("Movement", "contest"),
    ("Bankroll", "money"),
    ("Season", "money"),
    ("Results", "money"),
    # Results loop (2026-10-02): projections scored against what actually happened, rebuilt from
    # data/results/ by `dfs results update`. Nothing on it is typed. Last in the money band, after Season
    # and Results (Sam: "season, results, model").
    ("Model Check", "money"),
    # Contest selection (Week 6): what each contest series has done, the real cash lines and how the fields
    # build. Rebuilt by `dfs week close` / `dfs contests update`; nothing on it is typed.
    ("Contests", "money"),
    ("SoSComb", "feed"),
    ("PlayerPoolRaw", "feed"),
]

# Pure staging. Hidden, not deleted -- the API writes to hidden tabs
# perfectly happily, so `dfs sync` is unaffected. PlayerPoolRaw stays
# visible on purpose: it's the hub every other tab reads, and hiding it
# makes a broken lookup much harder to debug.
#
# Part 4 (2026-09-22): `SoSQB`/`SoSRB`/`SoSWr`/`SoSTE`/`SoSDef` joined
# this list -- they became a synced source in Phase 5 Section I, so
# they're feeds nobody opens directly; `SoSComb` (the combined lookup
# every other tab actually reads) stays visible in `WEEK_ORDER` above.
# `EntriesRaw`/`DKLineupsRaw` DROPPED from this list (Part 4b): both are
# removed entirely now (template) or hidden by the same removal step
# itself (live), not by this generic staging-hide mechanism.
HIDE_TABS = [
    "DKSalRaw",
    "DkSalClean",
    "oddsraw",
    "oddsFinal",
    "TFFBOptoRaw",
    "GamesRaw",
    "WeatherRaw",
    # GPS (2026-09-26): a feed nobody opens directly (Slate Grid/Board's
    # Slate shape and EdgeRaw's own ModelImplied read it), same treatment
    # as GamesRaw/WeatherRaw just above.
    "GPSRaw",
    # Per-team pbp metrics (usage work, 2026-10-02): Slate Grid's TEAMS section reads it.
    "TeamMetricsRaw",
    # Round 5 item 6: static DST alias lookup (`sheet_names.NameAlias`).
    "NameAlias",
    # Every colour scale's anchors, worked out once (`sheet_scales`, 2027-01-01).
    sheet_scales.SCALES_TAB,
    "SoSQB",
    "SoSRB",
    "SoSWr",
    "SoSTE",
    "SoSDef",
]


# The raw tabs named in config.toml's `tab_mappings` (by key) that no formula or person opens directly.
# Their NAMES come from the config, never from here (a rename there must not leave one visible).
HIDE_SOURCE_KEYS = ("sleeper", "fantasypros", "snaps")


def hidden_source_tabs(tab_mappings: dict[str, str]) -> list[str]:
    """The config-named raw tabs for `HIDE_SOURCE_KEYS` that are mapped, in that order."""
    return [tab_mappings[key] for key in HIDE_SOURCE_KEYS if tab_mappings.get(key)]


def apply_tab_chrome(
    client: SheetsClient, *, hide_staging: bool = True, extra_hidden: Sequence[str] = ()
) -> list[str]:
    """Order the tab strip by phase of the week, colour it by family, and
    hide the staging tabs (`HIDE_TABS` plus `extra_hidden`, the config-named
    raw tabs from `hidden_source_tabs`). Order, colour and visibility only --
    no renames, so nothing in `tab_mappings` or `config.toml` is affected.
    """
    results = []
    index = 0
    for tab, family in WEEK_ORDER:
        if not client.tab_exists(tab):
            continue
        client.set_tab_properties(tab, color=FAMILY_COLORS[family], index=index, hidden=False)
        index += 1
    results.append(f"tab strip: {index} tab(s) ordered by week phase and colour-coded")

    if hide_staging:
        hidden = 0
        for tab in [*HIDE_TABS, *(t for t in extra_hidden if t not in HIDE_TABS)]:
            if not client.tab_exists(tab):
                continue
            client.set_tab_properties(tab, color=FAMILY_COLORS["feed"], index=index, hidden=True)
            index += 1
            hidden += 1
        results.append(f"staging: {hidden} tab(s) hidden (still fully writable by dfs sync)")

    return results


# ---------------------------------------------------------------------------
# Tab notes (Fix 3 + Fix 1.5): every visible tab explains itself
# ---------------------------------------------------------------------------

# A note, not a row -- nothing shifts, unlike Pool Picks' own title ROW
# (Fix 3.1, `sheet_pool_picks.py`), which needed a real structural change
# since it's a tab this codebase writes formulas into below row 1. Every
# other tab gets its explanation as an A1 cell note (Insert > Note)
# instead: pure metadata, safe on a typed cell (EdgeRaw's Pool header) or
# a computed one alike. Grounded in `docs/SHEET_REFERENCE.md`'s per-tab
# descriptions rather than invented here -- if a tab's behavior changes,
# update that doc's entry first and this text second, not the reverse.
_SORT_SEARCH_HINT = "Click any header arrow to sort or search. Saved views: Data > Filter views."
_SAVED_VIEW_HINT = "Sort/filter via Data > Filter views (this tab's own cells stay untouched)."
# What a bold player name means (`_apply_name_flag_style`): the rule is "any flag at all", stated wherever
# a bold name appears so nobody has to guess.
BOLD_NAME_HINT = "Bold name = at least one flag; see Flags."

MORE = "More: Instructions tab."
TAB_NOTES: dict[str, str] = {
    # Usability round, slice 6: a tab note pops up whenever A1 is selected, so each is one or two lines and
    # ends with a pointer to the Instructions tab (the full explanation lives there and in docs/).
    "Board": f"BOARD -- the slate, your pool's health and the stacks. Only Pool is typed. {MORE}",
    "EdgeRaw": f"EDGERAW -- every synced player by ValAdj. Pick Pool to add a player. {MORE}",
    "Edge Finder": (
        f"EDGE FINDER -- written by `dfs sync`; pick Pool to add a player, clear it to remove. {MORE}"
    ),
    "Player": (
        f"PLAYER -- pick a name in B1 and read everything about him on one page. Only B1 is typed. {MORE}"
    ),
    "Compare": (
        f"COMPARE -- pick up to four names in B1:E1 and read them side by side. Only B1:E1 are typed. {MORE}"
    ),
    "Slate Grid": f"SLATE GRID -- one row per game, then every team by implied total. Read-only. {MORE}",
    "Player Pool": (
        f"PLAYER POOL -- everyone you added, by position. Pick a name in row 1 to add; clear Pool to remove. "
        f"{MORE}"
    ),
    "Suggested": (
        f"SUGGESTED -- builds from your pool (`dfs lineups suggest`). Copy one into Lineups: Lineup Tools. "
        f"{MORE}"
    ),
    "Lineups": (
        f"LINEUPS -- one block per lineup; type names in column A, set Cash or GPP on the Total row. {MORE}"
    ),
    "DK Upload": (
        f"DK UPLOAD -- one entry per row: choose its Lineup, `dfs entries fill` does the slots. {MORE}"
    ),
    "Movement": f"MOVEMENT -- how each team's line has moved this week. Read-only. {MORE}",
    "Exposure": f"EXPOSURE -- how much of your lineups each player is in. Type a Target. {MORE}",
    "Bankroll": f"BANKROLL -- Cash and GPP ledgers; `dfs week close` appends rows. {MORE}",
    "Results": f"RESULTS -- one row per week, never reset; type all columns except the two formulas. {MORE}",
    "SoSQB": f"SOSQB -- strength of schedule for QBs, synced by `dfs sync`. {MORE}",
    "SoSRB": f"SOSRB -- strength of schedule for RBs, synced by `dfs sync`. {MORE}",
    "SoSWr": f"SOSWR -- strength of schedule for WRs, synced by `dfs sync`. {MORE}",
    "SoSTE": f"SOSTE -- strength of schedule for TEs, synced by `dfs sync`. {MORE}",
    "SoSDef": f"SOSDEF -- strength of schedule for DSTs, synced by `dfs sync`. {MORE}",
    "SoSComb": f"SOSCOMB -- the five SoS tabs in one lookup, feeding OppPosRank. {MORE}",
    "Instructions": "INSTRUCTIONS -- read this first: the week step by step, the numbers, the tabs.",
    "Model Check": (
        f"MODEL CHECK -- every projection scored against what happened; `dfs results update`. {MORE}"
    ),
    "Contests": f"CONTESTS -- your contests, real cash lines, how fields build; `dfs week close`. {MORE}",
    "PlayerPoolRaw": f"PLAYERPOOLRAW -- the hub other tabs read from. Nothing here is typed. {MORE}",
}


def apply_tab_notes(client: SheetsClient, notes: dict[str, str] = TAB_NOTES) -> list[str]:
    """One explanatory note on A1 of every tab in `notes` -- see TAB_NOTES'
    own comment for why this is a note and not a row almost everywhere.
    Pure metadata (no cell value, formula or format touched), safe to call
    unconditionally as part of `dfs setup polish`."""
    results = []
    for tab, text in notes.items():
        if not client.tab_exists(tab):
            results.append(f"{tab}: not present -- skipped")
            continue
        client.set_note(tab, "A1", text)
        results.append(f"{tab}: A1 note set")
    return results


# ---------------------------------------------------------------------------
# The derived view tabs (Directions A, E, F, H)
# ---------------------------------------------------------------------------

# `sheet_views` writes these tabs' formulas; this styles them. Kept here
# rather than in that module so all presentation decisions live in one
# file -- and so the layout constants below sit next to the palette they
# use. The column positions ARE literal here, unlike everywhere else in
# this file, because these are tabs we author ourselves: their layout is
# defined by `sheet_views`, not discovered from the sheet. If you change a
# layout there, change it here.

_PANEL_FMT = {
    "backgroundColor": HEADER_BG,
    "textFormat": {"bold": True, "foregroundColor": WHITE, "fontSize": 9},
    "horizontalAlignment": "LEFT",
}
_SUBHEAD_FMT = {
    "backgroundColor": FLAT_BG,
    "textFormat": {"bold": True, "foregroundColor": FLAT_FG, "fontSize": 9},
}
_BANNER_FMT = {
    "backgroundColor": WARN_BG,
    "textFormat": {"bold": True, "foregroundColor": WARN_FG, "fontSize": 10},
}


# The old Board ran past row 150 (leaders, punt finder, chalk map, edges panel); its dark bands and header
# fills stayed visible below the new Board's last row until the reset covered them (found live, Week 5,
# 2026-10-08).
BOARD_RESET_ROWS = 400


def style_board(client: SheetsClient, tab: str = "Board") -> str:
    """The Board's formatting: five collapsible ROW sections (Slate shape, Queue, Pool check, Pool summary,
    Stack candidates). Row positions come from `sheet_views`' own `BOARD_*` constants, the single source of
    truth `build_board` writes against, imported here rather than re-counted by hand so the two can't drift
    apart. Every section is grouped and left EXPANDED (the +/- controls still collapse them).

    Column A is the Pool gutter: on the player rows of the Queue, Pool check and Chalk map it is the live
    `Pool` cell, a pale-yellow Cash / GPP dropdown (`POOL_OPTIONS`) the Apps Script reads; on every
    other row it stays blank. The hidden `Id` column behind the player rows is what the Apps Script finds the
    player by. The Queue's unused rows are hidden again here (the sync hides them when it writes; a polish
    run must not undo that). Position-ranked colour scales are gone with the leaders; Slate shape and Stack
    candidates are scaled across their whole section through the shared `_scale_rule_specs` dispatch
    (`sheet_color_scales.py`)."""
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"
    client.clear_conditional_formats(tab)
    client.clear_row_groups(tab)
    # Deleting a collapsed group leaves its rows hidden; open everything, then regroup.
    client.unhide_rows(tab, 1, BOARD_RESET_ROWS)
    # Fill and font resets leave borders alone: an old layout's rules (rows 99, 109, 114) stayed visible.
    client.clear_borders(tab, 1, BOARD_RESET_ROWS)
    # An earlier layout's dropdowns (the old `Set` column) stayed behind after a rebuild.
    client.clear_data_validation(tab, f"A1:{column_letter(BOARD_MAX_VISIBLE_COL_INDEX)}{BOARD_RESET_ROWS}")
    last_visible_col = column_letter(BOARD_MAX_VISIBLE_COL_INDEX)
    # Reset the TEXT format, alignment and number format too, not just the fill: an earlier layout's dark
    # header rows left white bold text behind, and when the rebuilt sections' rows moved, real player rows
    # landed on those stale rows and rendered white-on-white (found live, Week 4, 2026-09-30).
    client.format_range(
        tab,
        f"A1:{last_visible_col}{BOARD_RESET_ROWS}",
        {
            "backgroundColor": WHITE,
            "textFormat": {"foregroundColor": INK, "bold": False, "italic": False, "fontSize": 10},
            "horizontalAlignment": None,
            "numberFormat": None,
        },
    )
    client.set_column_widths(
        tab,
        {
            "A": POOL_COLUMN_WIDTH,
            BOARD_LIST_NAME_COL: 170,
            **{column_letter(i): 90 for i in range(2, BOARD_MAX_VISIBLE_COL_INDEX + 1)},
        },
    )
    client.format_range(tab, "A1", _TITLE_FMT)
    # Banner (row 2): one live line in B, bold, overflowing right (a formula cell cannot hold rich text).
    client.format_range(
        tab, f"A2:{last_visible_col}2", {"textFormat": {"fontSize": 10}, "horizontalAlignment": None}
    )
    client.format_range(
        tab,
        f"{column_letter(BANNER_START_COL)}2",
        {"textFormat": {"bold": True, "foregroundColor": INK, "fontSize": 10}},
    )
    client.format_range(tab, f"A3:{last_visible_col}3", _BANNER_FMT)

    # The hidden helper block (GameId/Away/Home/GPS check, then the list Ids and the Bust% cuts). Unhide
    # everything left of it first: an earlier layout hid columns that are visible now.
    client.hide_columns(tab, "A", column_letter(BOARD_SLATE_GAMEID_COL_INDEX - 1), hidden=False)
    client.hide_columns(
        tab, column_letter(BOARD_SLATE_GAMEID_COL_INDEX), column_letter(BOARD_BUSTCUT_COL_INDEX)
    )

    def _section(
        header_row: int, colheader_row: int, last_row: int, *, last_col: str, group_from: int | None = None
    ) -> None:
        client.format_range(tab, f"A{header_row}:{last_col}{header_row}", _PANEL_FMT)
        client.format_range(tab, f"A{colheader_row}:{last_col}{colheader_row}", _SUBHEAD_FMT)
        client.group_rows(tab, group_from or colheader_row, last_row, collapsed=False)

    list_last = column_letter(len(BOARD_LIST_COLHEADER) - 1)
    pool_last = column_letter(len(BOARD_POOL_COLHEADER) - 1)
    _section(
        BOARD_SLATE_HEADER_ROW,
        BOARD_SLATE_COLHEADER_ROW,
        BOARD_SLATE_LAST_ROW,
        last_col=column_letter(len(BOARD_SLATE_COLHEADER) - 1),
    )
    _section(BOARD_QUEUE_HEADER_ROW, BOARD_QUEUE_COLHEADER_ROW, BOARD_QUEUE_LAST_ROW, last_col=list_last)
    _section(BOARD_CHECK_HEADER_ROW, BOARD_CHECK_COLHEADER_ROW, BOARD_CHECK_LAST_ROW, last_col=list_last)
    _section(BOARD_LIKES_HEADER_ROW, BOARD_LIKES_COLHEADER_ROW, BOARD_LIKES_LAST_ROW, last_col=list_last)
    # Pool summary: its gap line and portfolio line sit under the title, above the table, inside the group.
    _section(
        BOARD_POOL_HEADER_ROW,
        BOARD_POOL_COLHEADER_ROW,
        BOARD_STACKS_LAST_ROW,
        last_col=pool_last,
        group_from=BOARD_POOL_GAP_ROW,
    )
    stacks_last = column_letter(len(BOARD_STACKS_COLHEADER) - 1)
    for row in (BOARD_STACKS_HEADER_ROW, BOARD_STACKS_COLHEADER_ROW):
        client.format_range(tab, f"A{row}:{stacks_last}{row}", _SUBHEAD_FMT)
    _section(BOARD_CHALK_HEADER_ROW, BOARD_CHALK_COLHEADER_ROW, BOARD_CHALK_LAST_ROW, last_col=list_last)
    _section(
        BOARD_STACK_HEADER_ROW,
        BOARD_STACK_COLHEADER_ROW,
        BOARD_STACK_LAST_ROW,
        last_col=last_visible_col,
    )

    # Queue, Pool check and Chalk map: the Pool gutter is the control (input colour, a Cash / GPP
    # dropdown, and a chip colour per state).
    # (The Queue's dropdown goes on its player rows only, below, once its body is read back.)
    for first, last in (
        (BOARD_QUEUE_FIRST_ROW, BOARD_QUEUE_LAST_ROW),
        (BOARD_CHECK_FIRST_ROW, BOARD_CHECK_LAST_ROW),
        (BOARD_LIKES_FIRST_ROW, BOARD_LIKES_LAST_ROW),
        (BOARD_CHALK_FIRST_ROW, BOARD_CHALK_LAST_ROW),
    ):
        pool = f"{BOARD_LIST_POOL_COL}{first}:{BOARD_LIST_POOL_COL}{last}"
        client.format_range(tab, pool, {"backgroundColor": INPUT_BG, "horizontalAlignment": "CENTER"})
        if first != BOARD_QUEUE_FIRST_ROW:
            client.set_dropdown_validation(tab, pool, POOL_OPTIONS, strict=False)
        for state, fmt in POOL_TYPE_CHIPS.items():
            client.add_boolean_rule(tab, pool, condition_type="TEXT_EQ", values=[state], fmt=fmt)

    # Pool summary: counts and salaries; the gap and portfolio lines read as plain bold sentences.
    client.format_range(
        tab, f"A{BOARD_POOL_GAP_ROW}:A{BOARD_PORTFOLIO_ROW}", {"textFormat": {"bold": True, "fontSize": 10}}
    )
    for name in ("Min Sal", "Max Sal", "Avg Sal", "Cheapest Sal"):
        col = BOARD_POOL_COL[name]
        client.format_range(
            tab, f"{col}{BOARD_POOL_FIRST_ROW}:{col}{BOARD_POOL_LAST_ROW}", FIELD_FORMATS["Salary"]
        )
    for name in ("Pooled", "Cash", "GPP"):
        col = BOARD_POOL_COL[name]
        client.format_range(
            tab,
            f"{col}{BOARD_POOL_FIRST_ROW}:{col}{BOARD_POOL_LAST_ROW}",
            {"horizontalAlignment": "CENTER"},
        )

    def _scaled(col: str, first_row: int, last_row: int, field_name: str) -> None:
        """The shared colour dispatch (`column_rule_specs`), applied over one section's column."""
        gradients, booleans = column_rule_specs(field_name, col, first_row, last_row)
        for spec in gradients:
            client.add_color_scale(tab, spec.pop("a1_range"), **spec)
        for spec in booleans:
            client.add_boolean_rule(tab, spec.pop("a1_range"), **spec)

    # Slate shape: Total/Fav/Spread/Pace/Wind. Fav is text (no scale, no format); the rest are FIELD_FORMATS'
    # own formats, scaled across the whole section (not position-ranked). Wind keeps its plain format.
    slate_col = BOARD_SLATE_COL
    for name, field_name in (
        ("Total", "Total"),
        ("Spread", "Spread"),
        ("Pace", "Pace"),
        ("PROE", "PROE"),
        ("Expl%", "Expl%"),
        ("GameEnv", "GameEnv"),
        ("Wind", "Wind"),
        ("GPS", "GPS"),
    ):
        col = slate_col[name]
        client.format_range(
            tab, f"{col}{BOARD_SLATE_FIRST_ROW}:{col}{BOARD_SLATE_LAST_ROW}", FIELD_FORMATS[field_name]
        )
    for name in ("Total", "Spread", "Pace", "PROE", "Expl%", "GameEnv", "GPS"):
        _scaled(slate_col[name], BOARD_SLATE_FIRST_ROW, BOARD_SLATE_LAST_ROW, name)
    # Muted marker on a game's GPS cell when the worksheet's implied totals are far off Vegas
    # (`gps_check.py`): a swapped row in the source.
    gps_col = slate_col["GPS"]
    client.add_boolean_rule(
        tab,
        f"{gps_col}{BOARD_SLATE_FIRST_ROW}:{gps_col}{BOARD_SLATE_LAST_ROW}",
        condition_type="CUSTOM_FORMULA",
        values=[f"=${BOARD_SLATE_GPSCHK_COL}{BOARD_SLATE_FIRST_ROW}=TRUE"],
        fmt=_chip(WARN_BG, WARN_FG),
    )

    # Stack candidates: Total scaled across the whole section (per game, not position-ranked); every Salary
    # column (QB/WR1/WR2/WR3/TE1/RB1's own Sal columns D/F/H/J/L/N) stays unscaled.
    total_col = BOARD_STACK_COL["Total"]
    client.format_range(
        tab, f"{total_col}{BOARD_STACK_FIRST_ROW}:{total_col}{BOARD_STACK_LAST_ROW}", FIELD_FORMATS["Total"]
    )
    _scaled(total_col, BOARD_STACK_FIRST_ROW, BOARD_STACK_LAST_ROW, "Total")

    # Chalk map: Sal, CashOwn, CalPts, Hit3x% (FIELD_FORMATS' own formats; CashOwn keeps the warm scale).
    for column, field_name in zip(
        ("Sal", "CashOwn", "CalPts", "Hit3x%"), ("Salary", "CashOwn", "CalPts", "Hit3x%"), strict=True
    ):
        letter = BOARD_CHALK_COL[column]
        client.format_range(
            tab,
            f"{letter}{BOARD_CHALK_FIRST_ROW}:{letter}{BOARD_CHALK_LAST_ROW}",
            {**FIELD_FORMATS[field_name], "horizontalAlignment": "RIGHT"},
        )
    # Each position block is coloured by the one per-block scheme: CalPts, Hit3x% good-high, CashOwn orange.
    block_first = BOARD_CHALK_FIRST_ROW
    for count in BOARD_CHALK_POSITION_ROWS.values():
        block_last = block_first + count - 1
        for column, kind in (("CashOwn", BLOCK_OWN), ("CalPts", BLOCK_GOOD), ("Hit3x%", BLOCK_GOOD)):
            letter = BOARD_CHALK_COL[column]
            apply_block_scale(client, tab, kind, f"{letter}{block_first}:{letter}{block_last}")
        block_first = block_last + 1
    # Position groups read as groups: every other block gets a pale band (the Player..Hit3x% columns; the Pool
    # gutter keeps its input colour) and the position label is bold. The groups are the
    # BOARD_CHALK_POSITION_ROWS blocks, in order.
    band_first, band_last = BOARD_CHALK_COL["Player"], column_letter(len(BOARD_CHALK_COLHEADER) - 1)
    block_first = BOARD_CHALK_FIRST_ROW
    for index, count in enumerate(BOARD_CHALK_POSITION_ROWS.values()):
        block_last = block_first + count - 1
        if index % 2 == 1:
            client.format_range(
                tab, f"{band_first}{block_first}:{band_last}{block_last}", {"backgroundColor": FLAT_BG}
            )
        pos_col = BOARD_CHALK_COL["Pos"]
        client.format_range(
            tab, f"{pos_col}{block_first}:{pos_col}{block_last}", {"textFormat": {"bold": True}}
        )
        block_first = block_last + 1
    for col in BOARD_STACK_SALARY_COLS:
        client.format_range(
            tab, f"{col}{BOARD_STACK_FIRST_ROW}:{col}{BOARD_STACK_LAST_ROW}", FIELD_FORMATS["Salary"]
        )

    # The Queue shows only the rows it uses (the sync hid the rest; undo nothing here).
    body = client.read_range(tab, f"A{BOARD_QUEUE_FIRST_ROW}:{BOARD_ID_COL}{BOARD_QUEUE_LAST_ROW}")
    apply_queue_visibility(client, used_queue_rows(body))
    apply_queue_pool_dropdown(client, queue_player_count(body))
    size_slate_shape(client)
    client.freeze(tab, rows=3)
    # "Consider": a favourite not in the pool gets a soft-yellow Player cell (Chalk map and Model likes).
    for first, last in (
        (BOARD_LIKES_FIRST_ROW, BOARD_LIKES_LAST_ROW),
        (BOARD_CHALK_FIRST_ROW, BOARD_CHALK_LAST_ROW),
    ):
        add_consider_rule(
            client,
            tab,
            f"{BOARD_LIST_NAME_COL}{first}:{BOARD_LIST_NAME_COL}{last}",
            consider_formula(f"${BOARD_LIST_POOL_COL}{first}", f"${BOARD_ID_COL}{first}"),
        )
    # One-hover definition on every table's header row (replacing whatever note sat there before).
    board_notes = {**player_tab_notes(), **BOARD_NOTES}
    for header_row in (
        BOARD_SLATE_COLHEADER_ROW,
        BOARD_QUEUE_COLHEADER_ROW,
        BOARD_CHECK_COLHEADER_ROW,
        BOARD_LIKES_COLHEADER_ROW,
        BOARD_POOL_COLHEADER_ROW,
        BOARD_STACKS_COLHEADER_ROW,
        BOARD_CHALK_COLHEADER_ROW,
        BOARD_STACK_COLHEADER_ROW,
    ):
        apply_header_notes(client, tab, header_row, board_notes)
    return f"{tab}: styled (collapsible sections, banner, colour scales, Pool dropdowns, header notes)"


def _apply_column_rules(
    client: SheetsClient, tab: str, name: str, letter: str, first_row: int, last_row: int
) -> None:
    """Round 5 item 3: one `FIELD_COLOR_SCALES` column through the shared dispatch
    (`column_rule_specs`) -- steps or a gradient, plus the grey zero chip -- applied
    immediately, for the small view tabs."""
    gradients, booleans = column_rule_specs(name, letter, first_row, last_row)
    for spec in gradients:
        client.add_color_scale(tab, spec.pop("a1_range"), **spec)
    for spec in booleans:
        client.add_boolean_rule(tab, spec.pop("a1_range"), **spec)


def style_slate_grid(client: SheetsClient, tab: str = "Slate Grid") -> str:
    """Game rows (A:Q, hidden helpers R:S) then the TEAMS section below. Every column letter comes
    from `sheet_views.SLATE_COL` / `SLATE_TEAMS_COLHEADER`, never typed: the usage work (2026-10-02)
    inserted four game columns ahead of the hidden helpers and moved them from N/O to R/S."""
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"
    c = SLATE_COL
    first, last = SLATE_GAME_FIRST_ROW, SLATE_GAME_LAST_ROW
    client.clear_conditional_formats(tab)
    widths = {
        c["Matchup"]: 140,
        c["Kickoff"]: 116,
        c["Total"]: 64,
        c["Spread"]: 72,
        c["Roof"]: 84,
        c["Wind"]: 72,
        c["Gust"]: 72,
        c["Rest (A/H)"]: 84,
        # Wide enough for the TEAMS header "Off EPA/rush" that shares this column (wrapped, 2 lines).
        c["Div"]: 84,
        c["Stadium"]: 160,
        # A9 (2026-09-22): per-game line movement -- same widths `style_movement` already
        # uses for these two header names.
        c["Total move"]: 92,
        c["Spread move"]: 92,
        c["GPS"]: 52,
        # Usage work (2026-10-02): the Board Slate shape's combined-game values.
        c["GameEnv"]: 72,
        c["Pace"]: 72,
        c["PROE"]: 64,
        c["Expl%"]: 72,
        # Hidden helpers: "GPS off Vegas" (Round 5 item 5c) and "On DK slate" (Round 5 follow-up 1).
        SLATE_GPS_CHECK_COL: 84,
        SLATE_ON_SLATE_COL: 84,
    }
    client.set_column_widths(tab, widths)
    client.format_range(tab, f"A1:{SLATE_ON_SLATE_COL}1", _HEADER_FMT)
    for name in ("Total", "Spread"):
        client.format_range(tab, f"{c[name]}{first}:{c[name]}{last}", FIELD_FORMATS[name])
    client.format_range(tab, f"{c['Wind']}{first}:{c['Gust']}{last}", FIELD_FORMATS["Wind"])
    client.format_range(tab, f"{c['Div']}{first}:{c['Div']}{last}", {"horizontalAlignment": "CENTER"})
    _apply_column_rules(client, tab, "Total", c["Total"], first, last)
    client.add_boolean_rule(
        tab,
        f"{c['Wind']}{first}:{c['Gust']}{last}",
        condition_type="NUMBER_GREATER",
        values=["15"],
        fmt=_chip(WARN_BG, WARN_FG),
    )
    client.add_boolean_rule(
        tab,
        f"{c['Div']}{first}:{c['Div']}{last}",
        condition_type="TEXT_EQ",
        values=["DIV"],
        fmt=_chip(FLAT_BG, FLAT_FG),
    )
    # A9: same diverging-at-zero treatment `style_movement` gives these exact two column
    # names -- zero is the meaningful midpoint, not the statistical median. Two separate rules,
    # one per column, since Total move and Spread move are different metrics each needing its
    # own min/max.
    move_first, move_last = c["Total move"], c["Spread move"]
    client.format_range(tab, f"{move_first}{first}:{move_last}{last}", FIELD_FORMATS["ImpliedMove"])
    for col in (move_first, move_last):
        client.add_color_scale(
            tab,
            f"{col}{first}:{col}{last}",
            min_color=GRAD_MIN,
            mid_color=WHITE,
            max_color=GRAD_MAX,
            mid_type="NUMBER",
            mid_value="0",
            **diverging_anchor_kwargs(f"{col}{first}:{col}{last}"),
        )
    # GPS: a 1-5 score, gradient like Total; a muted chip when the worksheet's implied totals
    # are far off Vegas (hidden helper column, see `sheet_views.build_slate_grid`).
    gps = c["GPS"]
    client.format_range(tab, f"{gps}{first}:{gps}{last}", FIELD_FORMATS["GPS"])
    _apply_column_rules(client, tab, "GPS", gps, first, last)
    client.add_boolean_rule(
        tab,
        f"{gps}{first}:{gps}{last}",
        condition_type="CUSTOM_FORMULA",
        values=[f"=${SLATE_GPS_CHECK_COL}{first}=TRUE"],
        fmt=_chip(WARN_BG, WARN_FG),
    )
    # The Board Slate shape's combined-game metrics, same formats and same colouring as there.
    for name in ("GameEnv", "Pace", "PROE", "Expl%"):
        client.format_range(tab, f"{c[name]}{first}:{c[name]}{last}", FIELD_FORMATS[name])
        _apply_column_rules(client, tab, name, c[name], first, last)
    # Round 5 follow-up item 1: a game with no players on the DK slate stays listed here (the
    # full week in one place) but in muted text. Added LAST so it wins over every other rule's
    # text colour. Reads the hidden "On DK slate" helper.
    dim = {"textFormat": {"foregroundColor": INK_MUTED, "italic": True}}
    client.add_boolean_rule(
        tab,
        f"A{first}:{column_letter(SLATE_GPS_CHECK_COL_INDEX - 1)}{last}",
        condition_type="CUSTOM_FORMULA",
        values=[f"=${SLATE_ON_SLATE_COL}{first}=FALSE"],
        fmt=dim,
    )

    # ---- TEAMS: one row per team on the schedule ------------------------------------------
    t_first, t_last = SLATE_TEAMS_FIRST_ROW, SLATE_TEAMS_LAST_ROW
    last_teams_col = column_letter(len(SLATE_TEAMS_COLHEADER) - 1)
    t = {name: column_letter(i) for i, name in enumerate(SLATE_TEAMS_COLHEADER)}
    title_row, head_row = SLATE_TEAMS_HEADER_ROW, SLATE_TEAMS_COLHEADER_ROW
    client.format_range(tab, f"A{title_row}:{last_teams_col}{title_row}", _PANEL_FMT)
    client.format_range(
        tab, f"A{head_row}:{last_teams_col}{head_row}", {**_SUBHEAD_FMT, "wrapStrategy": "WRAP"}
    )
    # The long headers ("Opp Def EPA/rush") wrap over two lines in the column widths above.
    client.set_row_heights(tab, start_row=head_row, end_row=head_row, pixel_size=34)
    # Reset the rows' number format first: they share columns with the game rows above, whose
    # formats (Wind "mph", move signs, ...) must not bleed down.
    client.format_range(tab, f"A{t_first}:{last_teams_col}{t_last}", {"numberFormat": None})
    for name in SLATE_TEAMS_COLHEADER[2:]:
        client.format_range(tab, f"{t[name]}{t_first}:{t[name]}{t_last}", FIELD_FORMATS[name])
        _apply_column_rules(client, tab, name, t[name], t_first, t_last)
    # Dimmed when the team has no player on the DK slate (same rule as the game rows, same helper).
    client.add_boolean_rule(
        tab,
        f"A{t_first}:{last_teams_col}{t_last}",
        condition_type="CUSTOM_FORMULA",
        values=[f"=${SLATE_ON_SLATE_COL}{t_first}=FALSE"],
        fmt=dim,
    )
    client.hide_columns(tab, SLATE_GPS_CHECK_COL, SLATE_ON_SLATE_COL)
    # One-hover definitions: the game metrics in row 1, then the TEAMS header (same texts, different meaning).
    apply_header_notes(client, tab, 1, SLATE_GAME_NOTES)
    apply_header_notes(client, tab, SLATE_TEAMS_COLHEADER_ROW, SLATE_TEAMS_NOTES)
    # No frozen row (`sheet_audit.FREEZE_OVERRIDES`): a pinned game header would mislabel the TEAMS
    # columns once you scroll down to them. Column A (Matchup / Team) stays pinned.
    client.freeze(tab, rows=0, cols=1)
    return (
        f"{tab}: styled (totals colour-scaled, high wind flagged, movement scaled, GPS and game "
        "metrics scaled, TEAMS section)"
    )


def style_exposure(client: SheetsClient, tab: str = "Exposure") -> str:
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"
    client.clear_conditional_formats(tab)
    client.set_column_widths(
        tab,
        {
            "A": 165,
            "B": 52,
            "C": 78,
            "D": 84,
            "E": 84,
            "F": 84,
            "G": 88,
            "H": 24,
            "I": 96,
            "J": 72,
            # Part 7.5's portfolio headline (K1:P1) -- label/value pairs,
            # same "no entry means Sheets' own 100px default" gap this
            # whole function exists to avoid for A-J. "Distinct games"
            # (14 characters) is the widest label and needs more than
            # the 100px default to avoid truncating.
            "K": 96,
            "L": 40,
            "M": 84,
            "N": 40,
            "O": 110,
            "P": 40,
        },
    )
    client.format_range(tab, "A1:G1", _HEADER_FMT)
    client.format_range(tab, "I1", {"textFormat": {"foregroundColor": INK_MUTED, "fontSize": 9}})
    # Part 7.5's portfolio headline labels -- same muted treatment as I1
    # ("Slots filled") above, not the dark spine header style, since
    # these are a second, unrelated row-1 label/value strip.
    client.format_range(tab, "K1", {"textFormat": {"foregroundColor": INK_MUTED, "fontSize": 9}})
    client.format_range(tab, "M1", {"textFormat": {"foregroundColor": INK_MUTED, "fontSize": 9}})
    client.format_range(tab, "O1", {"textFormat": {"foregroundColor": INK_MUTED, "fontSize": 9}})
    client.format_range(tab, "C2:C180", FIELD_FORMATS["Salary"])
    client.format_range(tab, "D2:D180", _num("0"))
    client.format_range(tab, "E2:E180", FIELD_FORMATS["Exposure"])
    client.format_range(tab, "F2:F180", FIELD_FORMATS["Target"])
    client.format_range(tab, "G2:G180", FIELD_FORMATS["vs Target"])
    # Target is the one typed column in the whole workbook that this
    # module touches -- mark it as input rather than output.
    client.format_range(tab, "F2:F180", {"backgroundColor": INPUT_BG, "textFormat": {"italic": True}})
    # Item 1d: the shared system (zero-excluded reversed gradient + the grey zero chip), not a
    # hand-coded scale that counted the very common 0% as the bottom of the range.
    _apply_column_rules(client, tab, "Exposure", "E", 2, 180)
    client.add_boolean_rule(
        tab, "G2:G180", condition_type="NUMBER_GREATER", values=["0"], fmt=_chip(CRIT_BG, CRIT_FG)
    )
    client.add_boolean_rule(
        tab, "G2:G180", condition_type="NUMBER_LESS", values=["0"], fmt=_chip(WARN_BG, WARN_FG)
    )
    client.freeze(tab, rows=1, cols=1)
    return f"{tab}: styled (Target marked as input, over/under target flagged)"


_MOVEMENT_WIDTHS = {  # the whole table fits ~1,230 px: nothing is off-screen at a laptop width
    "Team": 56,
    "Opp": 56,
    "Implied now": 94,
    "Implied move": 96,
    "Total move": 84,
    "Spread move": 102,  # not 100: the audit reads exactly 100 as "never set"
    "Kickoff (ET)": 112,
    "Top players": 360,  # 330 cut "Jayden Daniels, Jacory Cros..." (needs ~358) on Week 5
    "What it means": 290,
}

# Diverging, not the standard red->yellow->green: each is a signed delta
# and zero (no movement) is the meaningful midpoint, same reasoning as
# EdgeRaw's own ImpliedMove/TotMove/SpdMove columns (see polish_edge).
_MOVEMENT_SCALED_COLUMNS = ("Implied move", "Total move", "Spread move")


def style_movement(client: SheetsClient, tab: str = "Movement") -> str:
    """Section F: `build_movement`'s header can now be anywhere from 4 to
    7 columns wide (Total move/Spread move/Kickoff are each included only
    when EdgeRaw/GameStart actually have them) -- styling by a hardcoded
    A:E range assumed the old fixed 5-column shape and silently
    mis-styled (or under-styled) the tab the moment that shape changed.
    Read row 3's real header instead and match every styled column by
    NAME, same discipline as `polish_builder_tab`.
    """
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"

    header_rows = client.read_range(tab, "A3:3")
    header = header_rows[0] if header_rows else []
    if not header:
        return f"{tab}: empty header row -- skipped"

    last_col = column_letter(len(header) - 1)
    client.clear_conditional_formats(tab)
    widths = {
        column_letter(i): _MOVEMENT_WIDTHS[name] for i, name in enumerate(header) if name in _MOVEMENT_WIDTHS
    }
    client.set_column_widths(tab, widths)
    client.format_range(tab, "A1", _TITLE_FMT)
    client.format_range(tab, f"A3:{last_col}3", _HEADER_FMT)

    scaled = 0
    for name in _MOVEMENT_SCALED_COLUMNS:
        if name not in header:
            continue
        letter = column_letter(header.index(name))
        rng = f"{letter}4:{letter}60"
        client.format_range(tab, rng, FIELD_FORMATS["ImpliedMove"])
        client.add_color_scale(
            tab,
            rng,
            min_color=GRAD_MIN,
            mid_color=WHITE,
            max_color=GRAD_MAX,
            mid_type="NUMBER",
            mid_value="0",
            **diverging_anchor_kwargs(rng),
        )
        scaled += 1

    if "Implied now" in header:
        letter = column_letter(header.index("Implied now"))
        client.format_range(tab, f"{letter}4:{letter}60", {**_num("0.0"), "horizontalAlignment": "RIGHT"})
    client.freeze(tab, rows=3, cols=1)
    return f"{tab}: styled ({scaled} movement column(s) colour-scaled)"


def style_view_tabs(client: SheetsClient) -> list[str]:
    """Style whichever of the four derived tabs exist. Each is skipped
    cleanly if `dfs setup build-views` hasn't created it yet, so `polish`
    is safe to run on a sheet that has none of them."""
    return [
        style_board(client),
        style_slate_grid(client),
        style_exposure(client),
        style_movement(client),
    ]


# ---------------------------------------------------------------------------
# Tier 2/3 (Task 2.9): tabs that have never been styled at all
# ---------------------------------------------------------------------------

# Distinct from Sheets' own 100px column default (see
# `SheetsClient.get_column_widths`'s docstring) so `dfs setup audit-style`
# recognizes a column here as deliberately set, not left untouched.
_GENERIC_COLUMN_PX = 110


def style_flat_tab(client: SheetsClient, tab: str, *, last_row: int, header_row: int = 1) -> str:
    """The standard treatment -- dark header, frozen pane, a width on
    every column, FIELD_FORMATS wherever a header matches -- for a tab
    that has otherwise never been styled: DK Upload, SoSComb.
    Header-driven like `polish_builder_tab`, but without that function's
    Name-pin/Flag-Avail-chip assumptions, which don't apply to either
    (neither has a Name, Flag or Avail column). Skips cleanly on an empty
    header -- DK Upload always has one (a fixed DK-export label row), but
    SoSComb is hand-built and could be blank before Sam has set it up for
    the week.
    """
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"

    header_rows = client.read_range(tab, f"A{header_row}:{header_row}")
    header = header_rows[0] if header_rows else []
    if not header:
        return f"{tab}: empty header row -- skipped"

    last_col = column_letter(len(header) - 1)
    client.format_range(tab, f"A{header_row}:{last_col}{header_row}", _HEADER_FMT)
    client.freeze(tab, rows=header_row)

    widths = {column_letter(i): BUILDER_WIDTHS.get(name, _GENERIC_COLUMN_PX) for i, name in enumerate(header)}
    client.set_column_widths(tab, widths)

    applied = apply_field_formats(client, tab, header, header_row=header_row, last_row=last_row)
    return f"{tab}: header styled, frozen, widths set, {applied} column(s) number-formatted"


def style_results(client: SheetsClient, tab: str = "Results", *, last_row: int) -> str:
    """Results is a season-long log with real win/loss and H2H data and
    had no header fill, no freeze, and no conditional formatting at all --
    the standard treatment plus the two columns worth a glance at rather
    than a read: `Cash Results` (TRUE/FALSE) chipped green/red, `H2H %`
    colour-scaled like every other percentage-of-success metric in the
    workbook. Column layout is `week.py`'s own documented one (Week,
    Cash Pts, Cash Line, Cash Results, H2H Entered, H2H Win, H2H %, Red,
    Blue, Black) but found by header name here too, not assumed.
    """
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"

    header_rows = client.read_range(tab, "A1:1")
    header = header_rows[0] if header_rows else []
    if not header:
        return f"{tab}: empty header row -- skipped"

    last_col = column_letter(len(header) - 1)
    client.clear_conditional_formats(tab)
    client.format_range(tab, f"A1:{last_col}1", _HEADER_FMT)
    client.freeze(tab, rows=1)

    widths = {column_letter(i): BUILDER_WIDTHS.get(name, _GENERIC_COLUMN_PX) for i, name in enumerate(header)}
    client.set_column_widths(tab, widths)

    applied = apply_field_formats(client, tab, header, header_row=1, last_row=last_row)

    if "Cash Results" in header:
        letter = column_letter(header.index("Cash Results"))
        a1 = f"{letter}2:{letter}{last_row}"
        client.add_boolean_rule(tab, a1, condition_type="TEXT_EQ", values=["TRUE"], fmt=_chip(OK_BG, OK_FG))
        client.add_boolean_rule(
            tab, a1, condition_type="TEXT_EQ", values=["FALSE"], fmt=_chip(CRIT_BG, CRIT_FG)
        )
    if "H2H %" in header:
        letter = column_letter(header.index("H2H %"))
        client.add_color_scale(
            tab, f"{letter}2:{letter}{last_row}", min_color=GRAD_MIN, mid_color=GRAD_MID, max_color=GRAD_MAX
        )

    return f"{tab}: header styled, frozen, {applied} column(s) number-formatted, Cash Results/H2H % coloured"


# The number of NFL teams -- a hard upper bound on how many data rows a
# hand-pasted Strength-of-Schedule tab can ever have, used only to bound
# how far down formatting is applied (harmless past the real data, same
# reasoning as EDGE_ROWS/POOL_RAW_ROWS above).
_SOS_MAX_ROWS = 32


def style_sos_tab(client: SheetsClient, tab: str) -> str:
    """SoSQB/SoSRB/SoSWr/SoSTE/SoSDef: hand-pasted Strength-of-Schedule
    data, current week only (see the Instructions tab). Standard header/
    freeze/widths, plus a colour scale on `Rank` -- REVERSED from every
    other rank/value column in the workbook, since here a LOW rank is
    the good matchup (an easy upcoming schedule), not a high one.
    Skips cleanly if nothing's been pasted yet this week -- these are
    entirely hand-built, not written by any `dfs` command, so an empty
    header is the normal state between weeks, not a bug.
    """
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"

    header_rows = client.read_range(tab, "A1:1")
    header = header_rows[0] if header_rows else []
    if not header:
        return f"{tab}: empty -- nothing pasted yet this week, skipped"

    last_col = column_letter(len(header) - 1)
    client.clear_conditional_formats(tab)
    client.format_range(tab, f"A1:{last_col}1", _HEADER_FMT)
    client.freeze(tab, rows=1)

    widths = {column_letter(i): BUILDER_WIDTHS.get(name, _GENERIC_COLUMN_PX) for i, name in enumerate(header)}
    client.set_column_widths(tab, widths)

    scaled = False
    if "Rank" in header:
        letter = column_letter(header.index("Rank"))
        # Reversed: max colour (green) at the MIN end, min colour (red)
        # at the MAX end -- a low rank is the good matchup here.
        client.add_color_scale(
            tab,
            f"{letter}2:{letter}{_SOS_MAX_ROWS + 1}",
            min_color=GRAD_MAX,
            mid_color=GRAD_MID,
            max_color=GRAD_MIN,
        )
        scaled = True

    return f"{tab}: header styled, frozen, widths set{', Rank scaled (reversed)' if scaled else ''}"


def restore_dk_upload_header(client: SheetsClient, tab: str = "DK Upload") -> str:
    """Row 1 of DK Upload is DK Classic's bulk-edit header (`lineups.DK_UPLOAD_HEADER`). It was
    once a Showdown one (CPT, FLEX x5) on every sheet, which misled and was never what `dfs
    export` reads (that is positional). Writes row 1 only when it differs; never touches entries."""
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"
    rows = client.read_range(tab, "A1:1")
    current = [c.strip() for c in (rows[0] if rows else [])]
    expected = list(DK_UPLOAD_HEADER)
    beyond = current[len(expected) :]  # the entries layout's Format/Lineup/Suggested/Why are allowed there
    if current[: len(expected)] == expected and (
        not any(beyond) or beyond[: len(DK_UPLOAD_EXTRA_HEADERS)] == list(DK_UPLOAD_EXTRA_HEADERS)
    ):
        return f"{tab}: header already DK Classic"
    client.update_range(tab, f"A1:{column_letter(len(expected) - 1)}1", [expected])
    return f"{tab}: header restored to DK Classic"


def style_tier23_tabs(
    client: SheetsClient,
    *,
    dk_upload_last_row: int,
    results_last_row: int,
    sos_comb_last_row: int,
) -> list[str]:
    """Every Tier 2/3 tab in one call, each skipped cleanly if the tab
    doesn't exist or (for the hand-pasted SoS tabs) is currently empty."""
    results = [
        restore_dk_upload_header(client),
        style_flat_tab(client, "DK Upload", last_row=dk_upload_last_row),
        style_results(client, last_row=results_last_row),
    ]
    for tab in ("SoSQB", "SoSRB", "SoSWr", "SoSTE", "SoSDef"):
        results.append(style_sos_tab(client, tab))
    results.append(style_flat_tab(client, "SoSComb", last_row=sos_comb_last_row))
    return results


# Round 5 item 2: every public step above is a recorded `perf` phase, so a
# `--profile` run names the slow ones. Wrapped after definition (rather than
# decorating each) so the list below is the one place that says which are timed.
for _name in (
    "apply_field_formats",
    "apply_field_color_scales",
    "apply_grouped_color_scales",
    "apply_edge_column_groups",
    "polish_edge",
    "polish_builder_tab",
    "polish_lineups_identity_cells",
    "polish_lineups_totals_rows",
    "polish_guardrails",
    "polish_bankroll",
    "apply_tab_chrome",
    "hidden_source_tabs",
    "apply_tab_notes",
    "style_board",
    "style_slate_grid",
    "style_exposure",
    "style_movement",
    "restore_dk_upload_header",
    "style_flat_tab",
    "style_results",
    "style_sos_tab",
):
    globals()[_name] = perf.timed(_name)(globals()[_name])
