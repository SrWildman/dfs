"""Writes EdgeRaw's derived columns (CeilVal, Leverage, Flag, ...) into
Player Pool, Lineups and PlayerPoolRaw, via the same VLOOKUP-by-Name join
those tabs already use against PlayerPoolRaw for Pos./Team/Pts/etc.

Phase 3 rewrite: finds each linked column BY HEADER NAME rather than
assuming a contiguous appended block. The old append-only design (see
CONTRIBUTING.md's Phase 8 postmortem) worked only because every linked
column sat past everything native; `sheet_columns.py`'s designed order
deliberately interleaves them (GameEnv inside GAME, Stadium/Roof/Wind as
their own WEATHER group, etc.), which a pure append can no longer produce.
`link_edge_columns` now writes into whatever column already carries a
given name in the header -- created via `SheetsClient.move_columns` as
part of the Phase 3 reorder itself, not by this function -- and only
creates (appends) a column here as a fallback for a name genuinely absent
from the header, e.g. a fresh sheet build that hasn't been through that
reorder. Still idempotent: if every name in LINKED_EDGE_COLUMNS is already
present somewhere in the header, it reports "already linked" and does
nothing.

The written cells are plain formula *text*, not a living reference to
`derived.EDGE_COLUMNS` -- if that list's order or membership ever changes,
the already-written formulas in the sheet won't update themselves. Re-run
`dfs setup link-edge` after such a change (clearing the old linked columns
by hand first).
"""

from __future__ import annotations

from dfs import perf
from dfs.column_reorder import group_into_contiguous_runs
from dfs.derived import edge_last_letter, edge_sheet_letter, edge_vlookup_index
from dfs.sheet_color_scales import column_rule_specs
from dfs.sheet_columns import (
    BUILD_COLUMNS,
    BUILD_LINKED_COLUMNS,
    CEILING_DETAIL,
    GAME,
    LINKED_COLUMNS,
    MOVEMENT,
    USAGE,
    WEATHER,
)
from dfs.sheet_names import resolve_name_expr
from dfs.sheets import SheetsClient, column_letter

# The EdgeRaw columns worth surfacing elsewhere -- excludes what Player
# Pool/Lineups already show via PlayerPoolRaw (Position, Team, Opp, Salary,
# ProjPts/Pts, Ceiling/Ceil, Val, Own%), so nothing gets duplicated.
# Re-exports `sheet_columns.LINKED_COLUMNS` (defined there, next to the
# zones it's drawn from) under this module's established name.
LINKED_EDGE_COLUMNS = LINKED_COLUMNS
# Player Pool's and Lineups' list: those plus `sheet_columns.BUILD_COLUMNS` (vs Price, CashOwn, GppOwn), which
# PlayerPoolRaw never carries.
BUILD_LINKED_EDGE_COLUMNS = BUILD_LINKED_COLUMNS

# Color-scaled the same way EdgeRaw itself is (sheet_style.polish_edge) --
# these three are the ones actually worth scanning by eye.
COLOR_SCALE_LINKED_COLUMNS = ("Leverage", "CeilVal", "GameEnv")

# PlayerPoolRaw is the template's hub tab that Player Pool AND Lineups both
# already VLOOKUP against for Pos./Team/Pts/etc. -- fixed name, not
# user-configurable, unlike the dfs-managed source tabs in
# config.toml's tab_mappings. Every column there fills via a formula keyed
# off DkSalClean's own row (e.g. `=DkSalClean!D2`), not a manually-typed
# Name column like Player Pool/Lineups have, so there's exactly one
# contiguous block rather than per-lineup/per-position blocks. Measured
# directly off the live sheet the same way weekly_reset.py's blocks were
# (its Pts column's non-blank formula rows run 2-987) -- re-measure if the
# template's provisioned player-pool capacity ever changes.
PLAYER_POOL_RAW_TAB = "PlayerPoolRaw"
PLAYER_POOL_RAW_BLOCK = [(2, 987)]

# Wrapped in IFNA because these can legitimately be blank for a valid,
# already-typed-in player (a dome game has no Wind; games/weather may not
# be synced this run) -- matching Player Pool's own O/U, Spread, Team
# Implied columns, which use IFNA for the same reason. Everything else here
# should reliably resolve once EdgeRaw is synced, matching the un-wrapped
# VLOOKUPs Pos./Team/Pts/etc. already use.
_OPTIONAL_LINKED_COLUMNS = {"Wind"}

_EDGE_NAME_COLUMN = "Name"
_EDGE_RANGE_START = edge_sheet_letter(_EDGE_NAME_COLUMN)
_EDGE_RANGE_END = edge_last_letter()


def _name_column(header: list[str]) -> str:
    """The letter of the tab's own `Name` column (the VLOOKUP key). Player Pool's is column B now that its
    `Pool` control sits left of it; Lineups' and PlayerPoolRaw's stay A. Read from the header, never
    assumed."""
    return column_letter(header.index("Name")) if "Name" in header else "A"


def _vlookup_index(column_name: str) -> int:
    """1-based position of `column_name` within EdgeRaw!$<start>:$<end>,
    for VLOOKUP's 3rd argument."""
    return edge_vlookup_index(column_name, _EDGE_NAME_COLUMN)


def edge_lookup_formula(row: int, edge_tab: str, column_name: str, *, name_col: str = "A") -> str:
    """The VLOOKUP-by-Name formula for one cell: `row`'s player Name
    (column A of the tab this formula is written into) looked up against
    `edge_tab`'s `column_name`. Wrapped in an `IF($A<row>="","",...)`
    blank-name guard -- an unfilled Player Pool/Lineups slot's Name cell
    is blank, and VLOOKUP against a blank key resolves to `#N/A` rather
    than blank, unlike `sheet_pool_formulas.py`'s own Source/Pool columns
    (which always had this guard). Found live: a lineup/position block
    with more capacity than actual picks showed a wall of `#N/A` across
    every linked column instead of just sitting empty."""
    if column_name in BUILD_COLUMNS:
        return build_lookup_formula(row, edge_tab, column_name, name_col=name_col)
    index = _vlookup_index(column_name)
    # Round 5 item 6: the typed name is resolved to DK's canonical spelling first
    # (`sheet_names.resolve_name_expr`), so "kenneth walker" finds Kenneth Walker III.
    key = resolve_name_expr(f"${name_col}{row}", edge_tab)
    base = f"VLOOKUP({key},{edge_tab}!${_EDGE_RANGE_START}:${_EDGE_RANGE_END},{index},false)"
    lookup = f"IFNA({base})" if column_name in _OPTIONAL_LINKED_COLUMNS else base
    return f'=IF(${name_col}{row}="","",{lookup})'


def build_lookup_formula(row: int, edge_tab: str, column_name: str, *, name_col: str = "A") -> str:
    """A build column's cell (`sheet_columns.BUILD_COLUMNS`): the player by name AND the column by its header
    text on EdgeRaw's row 1, so a reordered EdgeRaw cannot make it read the wrong column. Blank while the name
    is blank, and when EdgeRaw lacks the player or the column (a sheet not synced since it was added)."""
    key = resolve_name_expr(f"${name_col}{row}", edge_tab)
    last = _EDGE_RANGE_END
    cell = (
        f"INDEX({edge_tab}!$A:${last},"
        f"MATCH({key},{edge_tab}!${_EDGE_RANGE_START}:${_EDGE_RANGE_START},0),"
        f'MATCH("{column_name}",{edge_tab}!$A$1:${last}$1,0))'
    )
    return f'=IF(${name_col}{row}="","",IFNA({cell}))'


def edge_row_hyperlink_formula(row: int, edge_tab: str, edge_gid: int, *, name_col: str = "A") -> str:
    """A3: `=HYPERLINK("#gid=...&range=...","↗")` jumping straight to this
    row's own player on `edge_tab`, so removing someone from the pool
    (unchecking EdgeRaw's Pool column) is one click away instead of a
    scroll/search through 743 rows. `#gid=<id>&range=<a1>` is Sheets' own
    same-spreadsheet navigation syntax -- no full URL needed, so this
    keeps working if the spreadsheet itself is ever renamed or moved.
    Blank-name guarded like `edge_lookup_formula`; `IFNA` guards a name
    that doesn't currently match anything on EdgeRaw (a bye-week pick, a
    stale add) so it reads as a dash rather than `#N/A`.

    Week 3 feedback (A5), 2026-09-22: displayed text shortened from
    `"Edge ↗"` to just `"↗"` -- Sam found the full label distracting, and
    a glyph-only label is what lets `sheet_style.BUILDER_WIDTHS["Edge ↗"]`
    narrow the column to roughly a glyph's width without clipping it. The
    header text itself (the column's NAME, "Edge ↗", used everywhere this
    codebase finds the column by header) is unchanged -- only the cell
    VALUE each row's HYPERLINK displays."""
    typed = resolve_name_expr(f"${name_col}{row}", edge_tab)
    match = f"MATCH({typed},{edge_tab}!${_EDGE_RANGE_START}:${_EDGE_RANGE_START},0)"
    target = f'"#gid={edge_gid}&range={_EDGE_RANGE_START}"&{match}'
    return f'=IF(${name_col}{row}="","",IFNA(HYPERLINK({target},"↗"),"-"))'


def write_edge_row_links(
    client: SheetsClient,
    tab: str,
    name_blocks: list[tuple[int, int]],
    edge_tab: str,
    *,
    header_row: int = 1,
) -> str:
    """Fills the "Edge ↗" column (A3, if present in `tab`'s header) across
    every row in `name_blocks` with `edge_row_hyperlink_formula`. Skips
    cleanly if the tab has no "Edge ↗" column -- older sheets, or a tab
    this feature was never asked for on. Always fully rewritten (same
    idempotency stance as `sheet_pool_formulas.write_pool_formulas`):
    there's no "already has it" state worth skipping, and `edge_gid` is
    re-read fresh every call rather than cached, so a tab that was ever
    deleted and recreated self-heals on the next `dfs setup polish` rather
    than needing a manual fix.
    """
    header_rows = client.read_range(tab, f"A{header_row}:{header_row}")
    header = header_rows[0] if header_rows else []
    if "Edge ↗" not in header:
        return f"{tab}: no 'Edge ↗' column -- skipped"

    col = column_letter(header.index("Edge ↗"))
    name_col = _name_column(header)
    edge_gid = client.tab_gid(edge_tab)
    for start, end in name_blocks:
        rows = [
            [edge_row_hyperlink_formula(row, edge_tab, edge_gid, name_col=name_col)]
            for row in range(start, end + 1)
        ]
        client.update_range(tab, f"{col}{start}:{col}{end}", rows)

    total_rows = sum(end - start + 1 for start, end in name_blocks)
    return f"{tab}: 'Edge ↗' links written for {total_rows} row(s)"


@perf.timed()
def link_edge_columns(
    client: SheetsClient,
    tab: str,
    name_blocks: list[tuple[int, int]],
    edge_tab: str,
    *,
    header_row: int = 1,
    header_repeats_at: list[int] | None = None,
    force: bool = False,
    columns: list[str] | None = None,
) -> str:
    """`columns` are the linked columns this tab carries: `LINKED_EDGE_COLUMNS` by default,
    `BUILD_LINKED_EDGE_COLUMNS` for Player Pool and Lineups.

    Fill LINKED_EDGE_COLUMNS' VLOOKUP-by-Name formulas into `tab`, into
    whatever column already carries each name in the header. A name
    genuinely absent from the header is created by appending past the
    current width -- a fallback for a fresh sheet build that hasn't been
    through the Phase 3 reorder yet (`column_reorder.compute_column_moves`
    + `SheetsClient.move_columns` puts a freshly-created column into its
    designed zone; this function only guarantees the header text and
    formulas exist somewhere for that reorder to move). `header_repeats_at`
    re-prints newly-created header text at additional rows (Lineups
    repeats its header once per lineup slot). Idempotent: if every name in
    LINKED_EDGE_COLUMNS is already present somewhere in the header, does
    nothing and reports that it skipped -- unless `force=True`, which
    refreshes every linked column's formula in place regardless (still
    finding each by name, never touching what it creates/moves). Needed
    whenever `edge_lookup_formula`'s own generation logic changes (e.g.
    the blank-name-guard fix below) rather than a column's position: the
    normal "something's missing" trigger never fires for a tab that's
    already fully linked, so nothing would otherwise pick up the new
    formula shape.

    `header_row` defaults to 1, true for every tab this function links now
    -- Lineups' own header briefly sat elsewhere while the pool deck
    occupied the rows above it (2026-09-06 through 2026-09-16, removed
    entirely -- see `sheet_pool_deck.py`'s module docstring); reading/
    writing row 1 there during that window found the deck's controls
    instead of the real header, mistook an already-linked tab for an
    unlinked one, and appended a *second*, wrongly-positioned copy of
    LINKED_EDGE_COLUMNS starting at column B -- overwriting every lineup
    block's Pos./Team/DK Sal/etc. data with a duplicate EdgeRaw lookup.
    This happened for real on the template; see CONTRIBUTING.md's
    changelog. The CLI still passes Lineups' header row explicitly
    (derived from `LINEUPS_NAME_BLOCKS`, currently 1) rather than
    hardcoding it, so this stays correct if it ever moves again.
    """
    header_row_values = client.read_range(tab, f"A{header_row}:{header_row}")
    header = list(header_row_values[0]) if header_row_values else []

    linked = list(columns) if columns is not None else LINKED_EDGE_COLUMNS
    missing = [name for name in linked if name not in header]
    if not missing and not force:
        return f"{tab}: already linked ({len(linked)} header column(s) present) -- skipped"

    if missing:
        created_start = column_letter(len(header))
        header.extend(missing)
        created_end = column_letter(len(header) - 1)
        # A tab already at its provisioned grid width (e.g. fully linked
        # before a rename made one name look "missing" again -- see
        # `sheet_reorder.rename_header_column`, which exists so a pure
        # rename never reaches this append path in the first place)
        # otherwise raises "exceeds grid limits" the instant this tries
        # to write past the current column count. Same fix as
        # `provision_missing_columns`.
        client.ensure_column_capacity(tab, len(header))
        client.update_range(tab, f"{created_start}{header_row}:{created_end}{header_row}", [missing])
        for header_row_num in header_repeats_at or []:
            a1 = f"{created_start}{header_row_num}:{created_end}{header_row_num}"
            client.update_range(tab, a1, [missing])

    positions = {name: header.index(name) for name in linked}
    name_col = _name_column(header)

    # Write one `update_range` call per contiguous run of column indices
    # per name_block, not one per individual column -- the designed order
    # keeps some linked columns adjacent (Leverage/Avail/Flag, the three
    # collapsed groups) even though it's no longer ONE contiguous block,
    # so this still batches almost as well as the old append-only version
    # did, and stays correct (one call per column) for a name that ends up
    # isolated (CeilVal, GameEnv).
    runs = group_into_contiguous_runs(linked, positions)

    for start, end in name_blocks:
        for run in runs:
            start_col = column_letter(positions[run[0]])
            end_col = column_letter(positions[run[-1]])
            rows = [
                [edge_lookup_formula(row, edge_tab, name, name_col=name_col) for name in run]
                for row in range(start, end + 1)
            ]
            client.update_range(tab, f"{start_col}{start}:{end_col}{end}", rows)

    # PROMPT_BOARD_FIXES.md item 7 (2026-09-25): routed through the shared
    # `_scale_rule_specs` dispatch (`sheet_color_scales.py`) instead of a
    # hand-rolled gradient dict, so these three pick up the same zero-
    # exclusion (CeilVal/GameEnv both have real zeros -- an OUT/deep-
    # backup player's own Ceiling projects to 0, and GameEnv per-position
    # ties can too) every other scaled column in the workbook now gets.
    last_row = max(end for _, end in name_blocks)
    gradient_specs: list[dict] = []
    boolean_specs: list[dict] = []
    for column_name in COLOR_SCALE_LINKED_COLUMNS:
        # The shared colour dispatch (steps or a gradient, plus the grey zero chip).
        gradients, booleans = column_rule_specs(
            column_name, column_letter(positions[column_name]), 2, last_row, header=header
        )
        gradient_specs += gradients
        boolean_specs += booleans
    client.add_color_scales(tab, gradient_specs)
    client.add_boolean_rules(tab, boolean_specs)

    # Phase 6, Part 2: GAME/CEILING DETAIL/MOVEMENT/WEATHER all collapse by
    # default now (Sam's own fixed left-to-right order) -- the spine
    # (DK Sal..Flag) stays expanded, everything else is one click away.
    # Built from the tab's own FULL header (`header.index`), not the
    # `positions` dict above -- GAME and WEATHER each mix linked columns
    # (GameEnv; Stadium/Roof/Wind) with native ones (O/U/Spread/Team
    # Implied/OppPosRank; Venue) that aren't in LINKED_EDGE_COLUMNS at
    # all, so `positions[name]` would KeyError on the native members. Only
    # collapses a zone whose members actually landed contiguous in this
    # tab's header -- true once the Phase 3/6 reorder has run, but not yet
    # true right after this function's own append-missing fallback
    # creates a column, so a fresh/partially-reordered sheet doesn't get
    # an accidental collapse spanning unrelated columns in between.
    #
    # These four zones used to sit back-to-back with nothing native
    # between them, so their column ranges were themselves adjacent -- and
    # Sheets does NOT create independent groups for adjacent
    # `addDimensionGroup` calls at the same depth (nesting doesn't help
    # either, verified live on the template's Scratch tab); it silently
    # EXTENDS the first group to cover the later ones, which then makes a
    # later call's own `updateDimensionGroup` (folding shut) fail outright
    # ("no group spans exactly that range"). Found running this live
    # (originally with three zones, Phase 3) -- WEATHER alone (the only
    # group that existed before Phase 3) had never hit this since nothing
    # used to sit adjacent to it. Fixed two ways, stacked: the merge logic
    # below combines any ranges that STILL end up touching (belt and
    # suspenders, and the only thing standing between Sam and one big
    # merged group before the zone-label fix); and each zone now has its
    # own real label column (`sheet_columns.GAME_LABEL` etc.) immediately
    # before it, which is what actually keeps the four ranges apart in
    # practice and lets Sam independently expand/collapse each one --
    # see `sheet_columns.py`'s own module docstring for why a label can't
    # live inside the range it names.
    client.clear_column_groups(tab)
    client.set_column_group_control_before(tab)
    for start, end in zone_column_ranges(header):
        client.group_columns(tab, column_letter(start), column_letter(end), collapsed=True)

    return f"{tab}: linked {len(linked)} EdgeRaw column(s) ({len(missing)} newly created)"


def zone_column_ranges(header: list[str]) -> list[tuple[int, int]]:
    """The collapsed zones' column ranges in `header` (0-indexed, inclusive): GAME, CEILING DETAIL, MOVEMENT,
    WEATHER and USAGE, each only where its members sit contiguous, and ranges that touch merged into one (see
    `link_edge_columns`). Pure."""
    zone_ranges: list[tuple[int, int]] = []
    for group in (GAME, CEILING_DETAIL, MOVEMENT, WEATHER, USAGE):
        indices = sorted(header.index(name) for name in group if name in header)
        if indices and indices == list(range(indices[0], indices[0] + len(indices))):
            zone_ranges.append((indices[0], indices[-1]))

    merged_ranges: list[tuple[int, int]] = []
    for start, end in zone_ranges:
        if merged_ranges and merged_ranges[-1][1] + 1 == start:
            merged_ranges[-1] = (merged_ranges[-1][0], end)
        else:
            merged_ranges.append((start, end))
    return merged_ranges


# Phase 5D's Lineups-only "Vegas" group (O/U, Spread, Team Implied) and
# the `group_lineups_columns` function that built it are REMOVED in Phase
# 6, Part 2: GAME (O/U, Spread, Team Implied, GameEnv, OppPosRank) is now
# one of the four uniformly-collapsed groups `link_edge_columns` itself
# builds identically on every tab, including Lineups -- the Vegas trio is
# a strict subset of it. Left in place, this function would actively
# corrupt the new grouping: it's called right after `link_edge_columns`
# in the same command, and `clear_column_groups` wipes every group on a
# tab, so its own rebuild (still using the old three-zone WEATHER/
# MOVEMENT/INTERNAL split) would silently replace the correct four-zone
# GAME/CEILING_DETAIL/MOVEMENT/WEATHER grouping `link_edge_columns` just
# created moments before. See CONTRIBUTING.md's changelog for the removal.
