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
PLAYER_POOL_CONTROL_DEFAULT_TYPE = "Both"

# Full-grid tab: clear everything below the header, generously past any
# row/column count actually seen so far.
# (DK's nine slots plus the Format / Lineup / Suggested / Why columns: `lineups.DK_UPLOAD_SHEET_HEADER`.)
DK_UPLOAD_RANGE = f"A2:{column_letter(len(DK_UPLOAD_SHEET_HEADER) - 1)}1000"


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

    lineups_ranges = [f"A{s}:A{e}" for s, e in LINEUPS_NAME_BLOCKS]
    client.clear_ranges(lineups_tab, lineups_ranges)
    summary.append(f"{lineups_tab}: cleared Name column across {len(LINEUPS_NAME_BLOCKS)} lineup slot(s)")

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
    summary = []
    for name in source_names:
        tab = tab_mappings.get(name)
        if not tab:
            continue
        client.write_tab(tab, [], clear_first=True)
        summary.append(f"{tab}: cleared before first sync ({name})")
    return summary
