"""Clear last week's typed-in lineup data from the working sheet, leaving
every formula and all formatting (conditional formatting included) intact.

The sheet gets duplicated fresh from a template every week (see the
weekly-template link in README.md), so most tabs start clean automatically.
Three tabs don't, because they hold typed values a human enters while
building lineups, not formulas: `Lineups` and `Player Pool` (a name column
per row, everything else VLOOKUPs off it -- though see Task K below,
`Player Pool`'s Name column isn't actually typed anymore), and
`DK Upload` (a full grid of typed contest entries with no formulas at
all). `Scratch` used to be a fourth (an empty grid, no formulas) -- removed
entirely in Part 4b (2026-09-22), see CONTRIBUTING.md's changelog.

Task K (4.3) made Player Pool's Name column a SORT/FILTER formula off
EdgeRaw's Pool tick column instead of a typed value -- `clear_previous_week`
detects this (a formula in the first block's first cell) and skips
clearing Player Pool entirely rather than destroying the formula, since
the actual per-week state (which players are ticked) lives in EdgeRaw,
which `dfs sync` already rewrites every week regardless. A follow-up to
4.3 (same session) then resized the RB/TE/DST blocks larger (Sam wanted
headroom rather than a manual-override escape hatch) via a real
`insertDimension`-based row insert -- see `sheet_pool_resize.py` -- which
is why PLAYER_POOL_NAME_BLOCKS' row counts aren't uniform per position.

The row blocks below are specific to this sheet's template layout -- they
were measured directly off the live sheet (non-blank formula rows in each
tab's Pts column), not derived from any general rule, because the blocks
aren't even uniformly sized (Lineups' first block is 10 rows, every other
one is 11). If the template's row layout ever changes, these need
re-measuring the same way.

Lineups specifically: every block from the 2nd one on opens with a
repeated sub-header row (Pos./Team/... re-printed so you don't have to
scroll back up to read the column labels for e.g. lineup 5) whose own
column A holds the literal text "Name", not a player slot -- clearing
that row's column A would wipe the label, not a stale pick. The first
block has no such row (the tab's own header, immediately above it,
already covers it), so its start stays as measured; every later block's
start is offset by 1 to skip it. Confirmed once already: an earlier
version of this file didn't do this and clearing wiped those 19 labels,
restored by hand.

Lineups' header sits at row 1. It didn't always: between 2026-09-06 and
2026-09-16 it moved to row 11, then back, as the "pool deck" (frozen rows
above the header holding a browsable window into Player Pool) was built,
resized twice, and finally removed outright after a week of real use
showed Player Pool's own colour scales/chips/`Used`/`In` columns already
covered the job -- see CONTRIBUTING.md's structural changelog for the
full history (four shifts total: +7, +14 net (-4 from the first), -4
more, and this -10 back to the original). Only the CURRENT position
matters for this constant; `sheet_pool_deck.py`'s module docstring has
the removal's own details.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from dfs.config import EntryTableConfig
from dfs.lineups import DK_UPLOAD_SHEET_HEADER
from dfs.sheets import SheetsClient, column_letter

# Fix 2.4: each tuple is now the NINE REAL ROSTER ROWS ONLY (QB, RB, RB,
# WR, WR, WR, TE, FLEX, DST) -- `end` used to also be that block's totals
# row (the SUM/remaining-salary row directly below the 9th slot), which
# meant `dfs setup link-edge`/`polish_guardrails` treated it as a tenth
# roster slot: a permanent #N/A tenth-player VLOOKUP that could never
# resolve, since the totals row's own Name cell (column A) is always
# blank. The totals row for a given block is now `LINEUPS_TOTALS_ROWS`'
# corresponding entry (always `end + 1`) -- every consumer that used to
# read `end` as "the totals row" and back out the last real slot via
# `end - 1` now reads `end` directly as the last real slot, and reaches
# for `LINEUPS_TOTALS_ROWS` (or an inline `end + 1`) for the totals row
# itself. See CONTRIBUTING.md's structural changelog for the full list of
# symbols this touched.
LINEUPS_NAME_BLOCKS = [
    (2, 10),
    (15, 23),
    (28, 36),
    (41, 49),
    (54, 62),
    (67, 75),
    (80, 88),
    (93, 101),
    (106, 114),
    (119, 127),
    (132, 140),
    (145, 153),
    (158, 166),
    (171, 179),
    (184, 192),
    (197, 205),
    (210, 218),
    (223, 231),
    (236, 244),
    (249, 257),
]
LINEUPS_TOTALS_ROWS = [end + 1 for _, end in LINEUPS_NAME_BLOCKS]

# A3: row 1 became a real "add a player" control (a name search box, see
# `sheet_pool_control.py`) via a real `insertDimension` -- every row below
# shifted down by 1 from the pre-A3 layout `[(2, 11), (13, 32), (34, 58),
# (60, 69), (71, 80)]`. `PLAYER_POOL_CONTROL_ROW`/`PLAYER_POOL_HEADER_ROW`
# are the two new fixed positions this shift created; every consumer that
# used to assume Player Pool's header sits at row 1 (`sheet_pool_deck.py`,
# `sheet_reorder.py`'s callers, `sheet_links.link_edge_columns`, `doctor.py`)
# now derives it from `PLAYER_POOL_HEADER_ROW` instead. See
# CONTRIBUTING.md's structural changelog for the full list this touched.
PLAYER_POOL_CONTROL_ROW = 1
# PROMPT_BOARD_FIXES.md item 8 (2026-09-25): grown from
# `[(3, 12), (14, 33), (35, 59), (61, 70), (72, 81)]` by the one-time
# `dfs setup resize-player-pool` (removed Nov 2026) -- verified against a
# real cell read on the template (`B` column's own position labels,
# contiguous QB/RB/WR/TE/DST runs) before pinning here.
#
# Sheet repairs Part 2 (2026-12-06): DST grown from 12 rows (90-101) to 20 (90-109) into the blank rows under
# it -- no row insert, so nothing above or beside it moved. Sam pooled 16 DSTs on Dec 6 (the most this season,
# `data/pools/`); the other blocks already hold their season max plus two separators (QB 11, RB 17, WR 24,
# TE 13 players). `dfs setup pool-blocks` fills the new rows from the block's last row.
PLAYER_POOL_NAME_BLOCKS = [(3, 19), (21, 42), (44, 70), (72, 88), (90, 109)]
PLAYER_POOL_HEADER_ROW = PLAYER_POOL_NAME_BLOCKS[0][0] - 1

# PROMPT_BOARD_FIXES.md item 8 (2026-09-25): each block's real PLAYER
# capacity vs. the ROW count it needs -- the gap is `sheet_pool_formulas.
# _grouped_with_separators_formula`'s own blank separator rows between the
# Both/Cash/GPP groups (up to 2 per block, Fix 3/A7). Sam's own decided
# table: QB/TE go to 15 (were 10), RB/WR/DST each grow by 2 to restore the
# slots the old row counts had already been silently losing to separators.
# The one-time `dfs setup resize-player-pool` (removed Nov 2026) grew
# `PLAYER_POOL_NAME_BLOCKS` to these row counts; the resulting block
# boundaries are pinned above as a literal. These two dicts are the record
# of that target, not live-computed values; nothing reads them now.
# DST: 20 rows from Dec 6 (Sheet repairs Part 2); a full block drops its separators rather than cut a player,
# so a block shows as many players as it has rows.
PLAYER_POOL_BLOCK_CAPACITIES = {"QB": 15, "RB": 20, "WR": 25, "TE": 15, "DST": 18}
PLAYER_POOL_BLOCK_ROWS = {"QB": 17, "RB": 22, "WR": 27, "TE": 17, "DST": 20}

# The add-a-player control row (`sheet_pool_control.py`): the hint that sits in the box while it is empty (the
# box is the cell in the Name column, so this is the text a person overwrites), and the type the dropdown
# beside it resets to each week. (Until the actions round the box fed a hidden, accumulated `Added` list
# that the Name formulas also read; it is retired, and the box now sets EdgeRaw's `Pool` directly.)
PLAYER_POOL_CONTROL_HINT = "Add a player: type a name"
PLAYER_POOL_CONTROL_DEFAULT_TYPE = "Cash"

# Full-grid tab: clear everything below the header, generously past any
# row/column count actually seen so far.
# (DK's nine slots plus the Format / Lineup / Suggested / Why columns: `lineups.DK_UPLOAD_SHEET_HEADER`.)
DK_UPLOAD_RANGE = f"A2:{column_letter(len(DK_UPLOAD_SHEET_HEADER) - 1)}1000"


def lineups_typed_ranges() -> list[str]:
    """What Sam types on Lineups, all of it last week's on a copied sheet: each block's nine Name cells and
    the Cash / GPP marker under them (column A of the block's Total row, `LINEUPS_TOTALS_ROWS`; a dropdown he
    sets per lineup). The same cells `sheet_protection.lineups_unprotected_ranges` leaves open. The template
    has the markers blank; until Dec 2026 the reset left a copy's markers behind."""
    return [f"A{s}:A{e}" for s, e in LINEUPS_NAME_BLOCKS] + [f"A{row}" for row in LINEUPS_TOTALS_ROWS]


def bankroll_ledger_ranges(
    cash: EntryTableConfig | None,
    gpp: EntryTableConfig | None,
    bets: EntryTableConfig | None,
    other: EntryTableConfig | None,
) -> list[tuple[str, str]]:
    """Every typed ledger range on the Bankroll tab, `(label, A1 range)`: the ones `clear_previous_week`
    clears, from config.toml's `[bankroll.*]` tables (their rows and key column live there, not here)."""
    out = []
    for label, table in (("cash", cash), ("GPP", gpp), ("other sports", other)):
        if table is not None:
            out.append((label, f"A{table.first_row}:H{table.last_row}"))
            key = table.entry_key_column
            out.append((f"{label} key", f"{key}{table.first_row}:{key}{table.last_row}"))
    if bets is not None:
        out.append(("betting", f"A{bets.first_row}:B{bets.last_row}"))
        out.append(("betting", f"D{bets.first_row}:E{bets.last_row}"))
    return out


def _clear_bankroll_bucket(
    client: SheetsClient, bankroll_tab: str, label: str, table_cfg: EntryTableConfig
) -> str:
    # Typed columns only (Fix 5H): A-H are `bankroll.sync_bucket`'s own
    # `_entry_row` (Entry/Place/Points/Winnings/Entries/Entry Fee/Prize
    # Pool/Places Paid), plus the dedupe-key column -- verified live
    # against a real synced sheet (read_formula, not just read_range) that
    # I ("% Paid", `=H{r}/E{r}`) and J ("Place %", `=B{r}/E{r}`) are
    # formulas, never touched here. Clearing the whole row would wipe
    # those on the very first `dfs week new` after this shipped.
    ranges = [
        f"A{table_cfg.first_row}:H{table_cfg.last_row}",
        f"{table_cfg.entry_key_column}{table_cfg.first_row}:{table_cfg.entry_key_column}{table_cfg.last_row}",
    ]
    client.clear_ranges(bankroll_tab, ranges)
    return f"{bankroll_tab}: cleared {label} contest rows {table_cfg.first_row}-{table_cfg.last_row}"


def _clear_bankroll_bets(client: SheetsClient, bankroll_tab: str, table_cfg: EntryTableConfig) -> str:
    # Round 5, item 7: the Betting ledger's typed columns are A (Name), B
    # (Odds %), D (Entered), E (Won) -- NOT contiguous, since C (Odds) and
    # F (Net) are formulas sitting between them (see
    # `sheet_bankroll_view.py`). Unlike Cash/GPP's single A-H block, this
    # needs two separate ranges so the formula columns are never touched.
    ranges = [
        f"A{table_cfg.first_row}:B{table_cfg.last_row}",
        f"D{table_cfg.first_row}:E{table_cfg.last_row}",
    ]
    client.clear_ranges(bankroll_tab, ranges)
    return f"{bankroll_tab}: cleared betting rows {table_cfg.first_row}-{table_cfg.last_row}"


def clear_previous_week(
    client: SheetsClient,
    lineups_tab: str,
    player_pool_tab: str,
    dk_upload_tab: str,
    *,
    bankroll_tab: str | None = None,
    bankroll_cash: EntryTableConfig | None = None,
    bankroll_gpp: EntryTableConfig | None = None,
    bankroll_bets: EntryTableConfig | None = None,
    bankroll_other: EntryTableConfig | None = None,
) -> list[str]:
    """Clear last week's lineup data. Returns a human-readable line per tab
    describing what was cleared, for CLI display.

    `bankroll_tab`/`bankroll_cash`/`bankroll_gpp` are optional (a caller
    with no `[bankroll.cash]`/`[bankroll.gpp]` configured passes nothing,
    same as `doctor._check_bankroll_headers`' own None-check) and, when
    given, must be cleared AFTER `dfs week new`'s own bankroll-carryover
    step has already read the CURRENT sheet's Ending balance -- this
    function only ever runs against the NEW sheet, so that ordering is
    naturally satisfied by `week_new`'s own call sequence (carry forward,
    THEN `clear_previous_week`) rather than anything enforced here; see
    `cli.py`'s `week_new` docstring. Sam: "New week should clear out
    everything" -- `clear_previous_week` cleared Lineups/Player Pool/
    DK Upload already but never Bankroll, so a fresh weekly copy opened
    showing last week's contests as if they were this week's.

    Part 4b (2026-09-22): `Scratch` and the `EntriesRaw`/`GPPin`/
    `DKLineupsRaw`/`DKLineupsFinal` chain are removed entirely (see
    CONTRIBUTING.md's changelog) -- neither this function nor anything
    else in `dfs` reads or writes any of the five, so there is nothing
    left here to clear for them.
    """
    summary = []

    client.clear_ranges(lineups_tab, lineups_typed_ranges())
    summary.append(
        f"{lineups_tab}: cleared Name column and the Cash / GPP marker across {len(LINEUPS_NAME_BLOCKS)} "
        "lineup slot(s)"
    )

    # Player Pool's Name column is found by header text (it sits right of the Pool column).
    header_row_values = client.read_range(
        player_pool_tab, f"A{PLAYER_POOL_HEADER_ROW}:{PLAYER_POOL_HEADER_ROW}"
    )
    header = header_row_values[0] if header_row_values else []
    name_col = column_letter(header.index("Name")) if "Name" in header else "A"

    # The add-a-player box (row PLAYER_POOL_CONTROL_ROW, the Name column) is a plain typed value, not a
    # formula, so a name typed last week must not survive into a new week any more than a stale Lineups pick
    # would (Fix 2.14's "blank is better than bad"): it goes back to its hint, the type to its default.
    if "Name" in header:
        name_index = header.index("Name")
        box = f"{name_col}{PLAYER_POOL_CONTROL_ROW}"
        client.update_range(player_pool_tab, box, [[PLAYER_POOL_CONTROL_HINT]])
        if name_index > 0:
            type_cell = f"{column_letter(name_index - 1)}{PLAYER_POOL_CONTROL_ROW}"
            client.update_range(player_pool_tab, type_cell, [[PLAYER_POOL_CONTROL_DEFAULT_TYPE]])
        summary.append(f"{player_pool_tab}: reset the add-a-player box ({box}) to its hint")

    first_start, _ = PLAYER_POOL_NAME_BLOCKS[0]
    first_cell = client.read_formula(player_pool_tab, f"{name_col}{first_start}")
    is_formula_driven = bool(first_cell and first_cell[0] and str(first_cell[0][0]).startswith("="))
    if is_formula_driven:
        # Task K 4.3: Player Pool's Name column is a SORT/FILTER formula off
        # EdgeRaw's Pool tick column, not a typed value -- clearing it would
        # destroy the feature on the very first `dfs week new` after it
        # ships. Nothing here needs clearing: the ticks live in EdgeRaw,
        # which `dfs sync` already rewrites (and restores, see
        # sources/edge.py) every week regardless.
        summary.append(f"{player_pool_tab}: formula-driven (Task K), Name column left alone")
    else:
        pool_ranges = [f"{name_col}{s}:{name_col}{e}" for s, e in PLAYER_POOL_NAME_BLOCKS]
        client.clear_ranges(player_pool_tab, pool_ranges)
        n = len(PLAYER_POOL_NAME_BLOCKS)
        summary.append(f"{player_pool_tab}: cleared Name column across {n} block(s)")

    client.clear_ranges(dk_upload_tab, [DK_UPLOAD_RANGE])
    summary.append(f"{dk_upload_tab}: cleared {DK_UPLOAD_RANGE}")

    if bankroll_tab and bankroll_cash:
        summary.append(_clear_bankroll_bucket(client, bankroll_tab, "cash", bankroll_cash))
    if bankroll_tab and bankroll_gpp:
        summary.append(_clear_bankroll_bucket(client, bankroll_tab, "GPP", bankroll_gpp))
    if bankroll_tab and bankroll_bets:
        summary.append(_clear_bankroll_bets(client, bankroll_tab, bankroll_bets))
    if bankroll_tab and bankroll_other:
        # Plan D item 2: the Other Sports ledger, the same typed A-H block + dedupe key as Cash and GPP.
        summary.append(_clear_bankroll_bucket(client, bankroll_tab, "other sports", bankroll_other))

    return summary


def clear_synced_tabs(
    client: SheetsClient, tab_mappings: dict[str, str], source_names: list[str]
) -> list[str]:
    """Fix 2.14 -- Sam: "If it's not ready when we do our new week, blank
    is better than bad." A synced source's own upload step already
    clears its tab right before writing fresh data, but only on success
    (`run_sync` continues past a failed source rather than stopping, so a
    source that fails on `dfs week new`'s first-ever sync against a
    brand-new sheet copy never touches its tab at all). That tab is then
    left holding whatever the TEMPLATE happened to carry -- which can be
    real-looking, wrong data, not an obvious blank: the canonical
    template is periodically rebuilt from a real past week's live sheet
    (see CONTRIBUTING.md), so its raw source tabs can still hold that
    week's actual numbers.

    Called unconditionally before the first sync a new week runs, this
    blanks every tab a source in `source_names` is mapped to, so a
    failure during that sync leaves a genuinely empty tab instead of a
    stale-but-plausible one. `client.write_tab(tab, [])` is `ws.clear()`
    with nothing written back -- the same clear every source's own
    upload already does, just run for all of them up front rather than
    one at a time on success.
    """
    from dfs.derived import EDGE_SHEET_ORDER
    from dfs.sources.edge import POOL_HEADER

    summary = []
    for name in source_names:
        tab = tab_mappings.get(name)
        if not tab:
            continue
        if name == "edge" and client.tab_exists(tab):
            # EdgeRaw keeps its header row: formulas and `dfs doctor` find its columns by it, and a `week new`
            # that stopped after this used to fail its own next run on the missing header (Dec 29). The rows
            # go first and the header is written over itself, so it is never blank in between.
            last = column_letter(client.column_count(tab) - 1)
            client.clear_ranges(tab, [f"A2:{last}{client.row_count(tab)}"])
            header = [POOL_HEADER, *EDGE_SHEET_ORDER]
            client.update_range(tab, f"A1:{column_letter(len(header) - 1)}1", [header])
            summary.append(f"{tab}: cleared under its header before first sync ({name})")
            continue
        client.write_tab(tab, [], clear_first=True)
        summary.append(f"{tab}: cleared before first sync ({name})")
    return summary


# --- The week-specific inventory (`dfs week new` from the template OR from a copy of last week's sheet) -----
#
# A new week's sheet can be a copy of the Template or of last week's (closed) sheet. After `dfs week new` the
# two must be indistinguishable but for Sam's own formatting, so every range that holds last week's data is
# listed here once, with how it is found and why it is week-specific. `sheet_week_reset.reset` puts each back
# and `sheet_week_reset.verify` reads each back before config.toml changes (it stops on the first cell that
# is not). A test fails on an entry with no reset or no check, and on a tab of the template that is in neither
# list below. Positions come from the named constants above, a header, a label, or config.toml: never a
# literal address.


@dataclass(frozen=True)
class WeekRange:
    key: str
    tab: str  # the tab's name as config.toml or its module names it ("synced tabs" for the source tabs)
    cells: str  # how the range is found
    reset: str  # what `dfs week new` leaves there
    why: str  # why it is last week's on a copy


WEEK_SPECIFIC: tuple[WeekRange, ...] = (
    WeekRange(
        "lineups",
        "Lineups",
        "each lineup block's nine Name cells and the Cash / GPP marker under them (`lineups_typed_ranges`; "
        "Lineups' Name column is A everywhere in the code, `sheet_protection` included)",
        "blank",
        "Sam's picks and each lineup's format for last week's slate; every other Lineups cell is a formula "
        "off the name, so a stale name shows last week's player with this week's numbers",
    ),
    WeekRange(
        "lineups-scoreboard",
        "Lineups",
        "the simulator's four cells on every lineup's Total row, by the headers they sit under "
        "(`sheet_lineup_sim.sim_slots`: vs Price, Avail, Flags, Edge)",
        "blank",
        "last week's lineups' Typical, Big night, Cash chance and Top 1%: values the sync writes, and only "
        "for a lineup that is built",
    ),
    WeekRange(
        "pool-box",
        "Player Pool",
        "the add-a-player box (row `PLAYER_POOL_CONTROL_ROW`, the column headed Name) and the type cell left "
        "of it",
        f"the hint ({PLAYER_POOL_CONTROL_HINT!r}) and {PLAYER_POOL_CONTROL_DEFAULT_TYPE!r}",
        "a name typed last week, and the type it was added as",
    ),
    WeekRange(
        "pool-names",
        "Player Pool",
        "the Name blocks (`PLAYER_POOL_NAME_BLOCKS`, the column headed Name)",
        "formulas (left alone) or blank (a typed name is cleared)",
        "the names follow EdgeRaw's Pool ticks; a typed name there would be last week's",
    ),
    WeekRange(
        "dk-upload",
        "DK Upload",
        "every row under the header, as wide as the header (`DK_UPLOAD_RANGE`)",
        "blank",
        "last week's contest entries and the lineups picked for them; `dfs entries fill` writes this week's",
    ),
    WeekRange(
        "edge-pool",
        "EdgeRaw",
        "the column headed Pool (EdgeRaw is one of the synced tabs, cleared under its header)",
        "blank",
        "last week's pool ticks: the sync keeps Pool by player Id, so a player on both slates could come "
        "back pooled",
    ),
    WeekRange(
        "exposure-target",
        "Exposure",
        "the column headed Target, under the header",
        "blank",
        "last week's exposure targets: `dfs setup build-views` puts Target back by player name, so a target "
        "would follow a player into this week",
    ),
    WeekRange(
        "bankroll-ledgers",
        "Bankroll",
        "the Cash, GPP, Other sports and Betting ledgers' typed columns and the key column, from "
        "config.toml's `[bankroll.*]` tables (`bankroll_ledger_ranges`)",
        "blank, after the bankroll carry has read the closed week's Ending",
        "last week's contests and bets; the close books this week's",
    ),
    WeekRange(
        "suggested",
        "Suggested",
        "the whole tab: builds, lock ticks, decisions and the rules box",
        "the empty layout (rules box, no builds)",
        "last week's builds and rules; `--iterate` would build on them",
    ),
    WeekRange(
        "edge-finder",
        "Edge Finder",
        "the whole tab",
        "its empty state ('Not synced yet')",
        "last week's plays, which read as this week's until the edge source syncs (or for good, when it "
        "fails)",
    ),
    WeekRange(
        "board-queue",
        "Board",
        "the Queue's body (`sheet_views.BOARD_QUEUE_FIRST_ROW` to `BOARD_QUEUE_LAST_ROW`, column A through "
        "the hidden Id column)",
        "the one 'No changes since the last sync' line",
        "last week's changed players, each with a live Pool dropdown",
    ),
    WeekRange(
        "board-portfolio",
        "Board",
        "the Portfolio line (`sheet_views.BOARD_PORTFOLIO_ROW`, column A)",
        "its placeholder",
        "last week's lineups' cash odds",
    ),
    WeekRange(
        "stacks",
        "Stacks",
        "the whole tab",
        "one line saying the sync builds it",
        "last week's stacks under a 'Week N' title; the sync rebuilds the tab only when the field model is "
        "there",
    ),
    WeekRange(
        "contests-decisions",
        "Contests",
        "the THIS WEEK, YOUR DECISIONS block, found by its heading: the heading and every row down to the "
        "first blank one",
        "blank (the close writes this week's)",
        "last week's post-mortem, which the close's research report reads (`close_research."
        "decisions_from_tab`): a close whose Contests rebuild failed would report it as this week's",
    ),
    WeekRange(
        "synced-tabs",
        "synced tabs",
        "every tab config.toml's `[google_sheets.tab_mappings]` gives a source (`clear_synced_tabs`)",
        "blank (EdgeRaw keeps its header row)",
        "last week's projections, salaries, odds and games: a source that fails its first sync must leave "
        "its tab blank, never last week's",
    ),
)

# Everything else on the sheet, and why `dfs week new` leaves it as the copy has it.
NOT_WEEK_SPECIFIC: dict[str, str] = {
    "Instructions": "the how-to text, the same every week (`sheet_instructions`)",
    "Slate Grid": "formulas off GamesRaw and oddsraw: it recomputes when they sync",
    "Movement": "formulas off oddsraw (`dfs setup build-views`); nothing typed",
    "Board (all but the Queue and the Portfolio line)": "formulas off EdgeRaw and Lineups",
    "Player Pool (all but the add-a-player box)": "formulas off EdgeRaw's Pool; the proof words on row 1 are "
    "rewritten by every sync from the latest close (`sheet_proof`)",
    "Lineups (all but the names, the markers and the scoreboard)": "formulas off the Name cells",
    "Exposure (all but Target)": "formulas off EdgeRaw and Lineups (H1 counts the lineups built)",
    "Bankroll balances and budget cells": "carried from the closed week (`week.BANKROLL_CARRYOVER_CELLS`), "
    "never cleared; every other Bankroll cell outside the ledgers is a formula",
    "Bankroll STAKES block": "rebuilt by `dfs week new` from the carried cells "
    "(`sheet_stakes.refresh_block`)",
    "Results, Season": "the season logs: carried by label from the closed week, Sam's hand edits kept "
    "(`sheet_week_carry`)",
    "Model Check": "a season view (every scored week), rebuilt whole by `dfs results update`, the close and "
    "`dfs week new`; "
    "nothing typed, nothing reads it back. A copy's is newer than the template's",
    "Contests (all but the decisions block)": "a season view, rebuilt whole by the close, "
    "`dfs contests update` and `dfs week new`; nothing typed",
    "PlayerPoolRaw, DkSalClean, oddsFinal, SoSComb": "formula tabs off the synced raw tabs",
    "Scales": "where each colour scale starts, turns and ends (`sheet_scales`): formulas off EdgeRaw and "
    "PlayerPoolRaw",
    "NameAlias": "the name alias table, season-long; the same on the template and every week",
}


# --- Which kind of copy is this? -------------------------------------------------------------------------

TEMPLATE_COPY = "a copy of the Template"
LAST_WEEK_COPY = "a copy of last week's sheet"
_TITLE_WEEK = re.compile(r"\bweek\s*(\d+)\b", re.IGNORECASE)


@dataclass(frozen=True)
class SheetSource:
    kind: str  # TEMPLATE_COPY or LAST_WEEK_COPY
    signals: list[str]  # what was found (empty for a template copy)

    @property
    def is_last_week(self) -> bool:
        return self.kind == LAST_WEEK_COPY


def detect_source(
    title: str, week: int, *, ledger_cells: dict[str, int], previous_rows: dict[str, str]
) -> SheetSource:
    """What the new sheet was copied from. Any one of these means last week's sheet: a Bankroll ledger with
    rows in it (`ledger_cells`: label -> filled cells), Results or Season holding the previous week's row
    (`previous_rows`: tab -> label of a filled row), or a title naming the week before (`Copy of Week 13`
    for Week 14). The template has none of the three."""
    signals = [f"Bankroll {label} ledger: {n} filled cell(s)" for label, n in ledger_cells.items() if n]
    signals += [f"{tab}: the {label} row is filled in" for tab, label in previous_rows.items()]
    found = _TITLE_WEEK.search(title or "")
    if found and int(found.group(1)) == week - 1:
        signals.append(f'the title "{title}" names Week {week - 1}')
    return SheetSource(LAST_WEEK_COPY if signals else TEMPLATE_COPY, signals)


def filled_cells(rows: list[list]) -> int:
    return sum(1 for row in rows for value in row if str(value).strip())


def filled_row_label(rows: list[list], cols: dict[str, int], names: list[str], label: str) -> str | None:
    """`label` when the row labelled `label` (column A, `week_carry.canonical`) holds a value in any of the
    columns `names`, else None. `rows` start at the tab's first data row."""
    from dfs.week_carry import canonical

    for row in rows:
        if canonical(row[0] if row else "") != label:
            continue
        for name in names:
            i = cols.get(name)
            if i is not None and i < len(row) and str(row[i]).strip():
                return label
    return None
