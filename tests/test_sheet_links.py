from dfs.derived import EDGE_COLUMNS, edge_last_letter, edge_sheet_letter, edge_vlookup_index
from dfs.sheet_columns import PLAYER_POOL_COLUMN_ORDER
from dfs.sheet_links import (
    COLOR_SCALE_LINKED_COLUMNS,
    LINKED_EDGE_COLUMNS,
    edge_lookup_formula,
    edge_row_hyperlink_formula,
    link_edge_columns,
    write_edge_row_links,
)
from dfs.sheet_names import resolve_name_expr
from dfs.sheets import column_letter


class SpySheetsClient:
    """Records calls instead of touching a real sheet. `header_row` is the
    tab's *entire* current header row -- link_edge_columns only ever reads
    "A1:1", so that's the only read_range response this fake needs to
    fake realistically."""

    def __init__(self, header_row: list[str]):
        self.header_row = header_row
        self.update_calls: list[tuple[str, str, list[list]]] = []
        self.color_scale_calls: list[tuple[str, str]] = []
        self.boolean_rule_calls: list[tuple[str, str]] = []
        self.group_calls: list[tuple[str, str, str, bool]] = []
        self.clear_group_calls: list[str] = []
        self.group_control_before_calls: list[str] = []
        self.ensure_capacity_calls: list[tuple[str, int]] = []

    def read_range(self, tab_name: str, a1_range: str):
        assert a1_range == "A1:1", f"link_edge_columns should only ever read A1:1, got {a1_range!r}"
        return [self.header_row] if self.header_row else []

    def update_range(self, tab_name, a1_range, rows):
        self.update_calls.append((tab_name, a1_range, rows))

    def add_color_scale(self, tab_name, a1_range, **_colors):
        self.color_scale_calls.append((tab_name, a1_range))

    def add_boolean_rule(self, tab_name, a1_range, **_kwargs):
        self.boolean_rule_calls.append((tab_name, a1_range))

    def add_color_scales(self, tab_name, specs):
        for spec in specs:
            self.color_scale_calls.append((tab_name, spec["a1_range"]))

    def add_boolean_rules(self, tab_name, specs):
        for spec in specs:
            self.boolean_rule_calls.append((tab_name, spec["a1_range"]))

    def group_columns(self, tab_name, first_col_a1, last_col_a1, *, collapsed=False):
        self.group_calls.append((tab_name, first_col_a1, last_col_a1, collapsed))

    def clear_column_groups(self, tab_name):
        self.clear_group_calls.append(tab_name)

    def set_column_group_control_before(self, tab_name):
        self.group_control_before_calls.append(tab_name)

    def tab_gid(self, tab_name):
        return 999

    def ensure_column_capacity(self, tab_name, min_cols):
        self.ensure_capacity_calls.append((tab_name, min_cols))


def test_already_linked_columns_positions_never_move():
    # `dfs setup link-edge` writes VLOOKUP formulas into PlayerPoolRaw/
    # Player Pool/Lineups with a HARDCODED column-index integer per column
    # (see edge_lookup_formula/_vlookup_index) -- those formulas are plain
    # text, not live references to EDGE_COLUMNS, so if a column already
    # linked this way ever moves position in EDGE_COLUMNS, every
    # already-written formula for every column *after* it silently starts
    # reading the wrong data. This actually happened once (LineMove was
    # inserted between GameEnv and Stadium instead of appended at the very
    # end) and was only caught by re-verifying resolved values on the live
    # sheet, not by any test -- this pins the exact positions the current
    # live sheet's already-written formulas depend on, so it can't happen
    # silently again. If this test ever needs to change, `dfs sheets
    # link-edge` must be re-run (after clearing the old linked block) on
    # every sheet it's been applied to.
    # Phase 3 reordered EDGE_COLUMNS into designed IDENTITY/DECISION/GAME/
    # WEATHER/MOVEMENT/INTERNAL zones (see derived.py) and expanded
    # LINKED_EDGE_COLUMNS from 10 to 16 members (Id/OwnPct/ImpliedMove/
    # TotMove/SpdMove/GameStart newly surfaced onto Player Pool/Lineups/
    # PlayerPoolRaw) -- that's fine, since `edge_lookup_formula` derives
    # each column's VLOOKUP index from its own position relative to Name,
    # not from LINKED_EDGE_COLUMNS being contiguous within EDGE_COLUMNS.
    # Phase 5 (2026-09-16) pulled CeilPct/OwnPct out of the tail INTERTAL
    # zone and next to Ceiling/CeilVal and ProjOwn respectively (so
    # EdgeRaw's own position-fair percentile columns are visible while
    # filtering by position, instead of requiring a scroll past
    # Stadium..Id first) -- their EDGE_COLUMNS index dropped a lot (25/26
    # -> 9/11) while everything from Leverage onward shifted +2. Then a
    # native `OppPosRank` was added right after `GameEnv` (Sam: "all data
    # should be in edge raw") -- everything from `Stadium` onward shifted
    # a further +1.
    #
    # Phase 6, Part 2 (2026-09-17): redesigned into a shared spine +
    # collapsed groups (Game, Ceiling detail, Movement, Weather). ProjOwn
    # (was a linked-nowhere native/spine value) is renamed to Own% and
    # stays out of LINKED_EDGE_COLUMNS entirely; Leverage moves off the
    # spine into the Ceiling detail group (Part 7.1, folded into this
    # reorder). This pins the NEW positions; `link-edge --force` must be
    # (and was) re-run on both sheets after this reorder.
    #
    # Part 7.9 (2026-09-17) changed LINKED_EDGE_COLUMNS' actual membership
    # again -- OwnPct dropped, LevBasis renamed OwnStatus, Flag/Flags
    # split -- but by coincidence landed on the same index list that
    # existed right after Part 2. That coincidence broke the same day:
    # the zone-label usability fix (GAME_LABEL/CEILING_DETAIL_LABEL/
    # MOVEMENT_LABEL/WEATHER_LABEL, one native column inserted before each
    # collapsed zone) shifts every linked column from GAME onward, since
    # each is now one position further right than before.
    #
    # Part 7.2 (2026-09-18) added `ValAdj` to EDGE_COLUMNS right after
    # `Val`, and to LINKED_EDGE_COLUMNS as its new first member (it's a
    # whole-slate regression residual, not a native per-row formula) --
    # shifting every OTHER linked column one further right too. Part 7.4
    # (same day) added `GameID`/`TmRank` right after `OppPosRank` --
    # shifting everything from `CeilPct` onward two further right.
    # Part C, C5 (2026-09-24) added `AggPts` right after `ProjPts`, well
    # before every other linked column, and to LINKED_EDGE_COLUMNS as its
    # new first member (also linked, a whole-slate join/average, not a
    # native per-row formula) -- shifting every OTHER linked column one
    # further right again. Part C, C6 (same day) appended `Snap%` after
    # WEATHER's own three linked columns (Stadium/Roof/Wind), as its own
    # new last member before INTERNAL (Id/Flag) -- nothing before it
    # shifts. Part C, C7 (2026-09-25) inserted `Pace`/`PROE`/`Expl%` right
    # after `GameEnv` (all three linked, whole-slate joins against
    # nflverse play-by-play, not native per-row formulas) -- shifting
    # `GameID`/`TmRank` and everything in Ceiling detail/Movement/Weather/
    # Usage three further right. Computed programmatically, not by hand,
    # to avoid exactly the arithmetic mistake this comment's own history
    # warns about.
    # GPS (2026-09-26) inserted `ModelImplied` right after `Expl%` (also
    # linked, a whole-slate join against TFFB's Pace of Play worksheet, not
    # a native per-row formula) -- shifting `GameID`/`TmRank` and everything
    # in Ceiling detail/Movement/Weather/Usage one further right. Round 5
    # item 5c (2026-09-29) REMOVED it again (the worksheet's "Implied
    # Total" is Vegas, not a model), shifting all of those one back left;
    # item 9 (same day) then inserted `OppEPA` right after `OppPosRank`,
    # shifting `GameID`/`TmRank` and everything after one right again.
    # Round 5 item 3 appended five hidden `*%ile` percentile helpers right
    # after `Flag` (linked, INTERNAL) -- nothing before them moves.
    # Usage work (2026-10-02) appended `Tgt%`/`WOPR`/`Rush%`/`RZ/G`/`HVT/G` right after `Snap%` (all
    # linked, 40-44) and five more hidden `*%ile` helpers after the existing five (52-56): `Id`,
    # `Flag` and the first five helpers move five right (40/41/42-46 -> 45/46/47-51); nothing at
    # or before `Snap%` (39) moves.
    # Edge Finder (2026-10-07) APPENDED ten columns after `NameKey` (the last column): nothing at or before
    # it moves, so the pinned list below is the linked columns that existed before, unchanged.
    # Shadow projections (2026-10-17): `EspnPts` / `PropPts` joined LINKED_EDGE_COLUMNS (right after `CalPts`
    # on Player Pool / PlayerPoolRaw / Lineups). They were already EdgeRaw columns APPENDED after the Edge
    # Finder ones (2026-10-13), so, like those, they are not in the pinned list: nothing before them moves.
    # Value plays (2026-12-08): `vs Price` APPENDED to EDGE_COLUMNS (the frame's order), linked, not pinned.
    from dfs.derived import EDGE_FINDER_COLUMNS, EDGE_SOURCE_COLUMNS, VS_PRICE

    appended_names = {*EDGE_FINDER_COLUMNS, *EDGE_SOURCE_COLUMNS, VS_PRICE}
    appended = [c for c in LINKED_EDGE_COLUMNS if c in appended_names]
    assert appended and all(EDGE_COLUMNS.index(c) > EDGE_COLUMNS.index("NameKey") for c in appended)
    assert all(c in LINKED_EDGE_COLUMNS for c in EDGE_SOURCE_COLUMNS)
    assert [EDGE_COLUMNS.index(c) for c in LINKED_EDGE_COLUMNS if c not in appended_names] == [
        6,
        8,
        10,
        12,
        13,
        17,
        18,
        19,
        20,
        22,
        23,
        24,
        26,
        27,
        28,
        30,
        31,
        32,
        33,
        35,
        36,
        37,
        39,
        40,
        41,
        42,
        43,
        44,
        45,
        46,
        47,
        48,
        49,
        50,
        51,
        52,
        53,
        54,
        55,
        56,
    ]


def test_edge_lookup_formula_uses_correct_range_and_column_index():
    # Phase 6, Part 2 moved Leverage off the spine into the collapsed
    # Ceiling detail group; Part 7.9 then dropped OwnPct entirely (one
    # fewer column ahead of it) and reordered Ceiling detail itself
    # (CeilPct, Leverage, OwnStatus). The same-day zone-label usability
    # fix then inserted GAME_LABEL and CEILING_DETAIL_LABEL ahead of
    # Leverage's own zone. Part 7.2 (2026-09-18) then inserted `ValAdj`
    # right after `Val`, well before Leverage's own zone. Part 7.4 (same
    # day) inserted `GameID`/`TmRank` right after `OppPosRank`, also
    # ahead of Leverage's own zone -- landing Leverage at EDGE_COLUMNS
    # index 22. Part C, C5 (2026-09-24) inserted `AggPts` right after
    # `ProjPts`, also ahead of Leverage's own zone -- shifting it one
    # further right, to index 23. Part C, C7 (2026-09-25) inserted
    # `Pace`/`PROE`/`Expl%` right after `GameEnv`, also ahead of
    # Leverage's own zone -- shifting it three further right, to index 26.
    # GPS (2026-09-26) then inserted `ModelImplied` right after `Expl%`,
    # also ahead of Leverage's own zone -- shifting it one further right,
    # to index 27 (and item 5c's removal of it put it back at 26). The
    # Name-anchored range is VLOOKUP column 28 (1-based,
    # relative to Name at index 0) regardless of EDGE_DATA_OFFSET (a
    # uniform shift cancels out of a *relative* position) -- but the
    # range's own start/end letters do shift by that offset, since Pool
    # occupies column A ahead of EDGE_COLUMNS, and the range's own END
    # letter also grows by one per column added. Matches what
    # `sheet_style.polish_edge` reports for the same columns.
    # Slice 5 (2026-10-09): the tab is written in `EDGE_SHEET_ORDER` (Leverage was 32nd counting from Name).
    # Shadow sources (2026-10-13): `EspnPts` and `PropPts` sit right after `CalPts`, ahead of Leverage: 34th.
    # Every linked formula was rewritten (`dfs setup link-edge --force`) on both sheets.
    # The regroup (2026-10-22): the SRC and OWN groups (label + 4 sources, label + 3 ownership) sit
    # ahead of GAME and `EspnPts` / `PropPts` left the spine: 41st.
    # Value plays (2026-12-08): `vs Price` sits right after `ValAdj` on the tab: 42nd. Every linked formula is
    # rewritten (`dfs setup link-edge --force`) on both sheets.
    assert edge_vlookup_index("Leverage") == 42
    start_col = edge_sheet_letter("Name")
    end_col = edge_last_letter()
    key = resolve_name_expr("$A5", "EdgeRaw")
    assert edge_lookup_formula(5, "EdgeRaw", "Leverage") == (
        f'=IF($A5="","",VLOOKUP({key},EdgeRaw!${start_col}:${end_col},42,false))'
    )


def test_edge_lookup_formula_wraps_optional_columns_in_ifna():
    formula = edge_lookup_formula(5, "EdgeRaw", "Wind")
    assert 'IF($A5="","",IFNA(VLOOKUP(' in formula
    assert formula.endswith(")))")


def test_edge_lookup_formula_does_not_wrap_reliable_columns_in_ifna():
    formula = edge_lookup_formula(5, "EdgeRaw", "Flag")
    assert "IFNA(" not in formula


def test_edge_lookup_formula_guards_against_a_blank_name():
    # An unfilled Player Pool/Lineups slot's Name cell is blank -- VLOOKUP
    # against a blank key resolves to #N/A, not blank, so every linked
    # column needs this guard to just sit empty instead. Found live: an
    # under-capacity position block showed a wall of #N/A instead.
    formula = edge_lookup_formula(5, "EdgeRaw", "Flag")
    assert formula.startswith('=IF($A5="","",')
    assert formula.endswith(")")


def test_link_edge_columns_writes_header_at_first_free_column():
    client = SpySheetsClient(header_row=["Name", "Pos.", "Team", "DK Sal"])  # width 4 -> next col E
    link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw")

    # All 25 names are missing, so they're all created (appended) in
    # LINKED_EDGE_COLUMNS' own order -- one contiguous run, E through AC
    # (Part C's `AggPts`/`Snap%`/`Pace`/`PROE`/`Expl%` plus GPS's
    # `ModelImplied`, six more than before Part C started).
    last = column_letter(4 + len(LINKED_EDGE_COLUMNS) - 1)  # E is the first free column
    header_call = next(c for c in client.update_calls if c[1] == f"E1:{last}1")
    assert header_call[2] == [LINKED_EDGE_COLUMNS]


def test_link_edge_columns_grows_grid_capacity_before_appending():
    # Live bug (Phase 5F): a tab already at its provisioned grid width --
    # e.g. fully linked already, with one name suddenly "missing" because
    # a rename changed what Python looks for -- raised "exceeds grid
    # limits" the instant this tried to write past the current column
    # count, since a sheet's grid width doesn't auto-grow for a write.
    client = SpySheetsClient(header_row=["Name", "Pos.", "Team", "DK Sal"])
    link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw")

    assert ("Player Pool", 4 + len(LINKED_EDGE_COLUMNS)) in client.ensure_capacity_calls


def test_link_edge_columns_fills_every_row_in_every_block():
    client = SpySheetsClient(header_row=["Name"])  # width 1 -> next col B
    link_edge_columns(client, "Player Pool", [(2, 3), (5, 5)], "EdgeRaw")

    # All 25 created columns land contiguous (B through Z, Part C's
    # `AggPts`/`Snap%`/`Pace`/`PROE`/`Expl%` plus GPS's `ModelImplied`, six
    # wider than before Part C started) since they're all newly appended
    # together, so each name_block still writes in one `update_range` call,
    # just a wider one than the old 10-column block.
    last = column_letter(len(LINKED_EDGE_COLUMNS))  # B is the first free column
    block_calls = {a1: rows for _, a1, rows in client.update_calls if a1 != f"B1:{last}1"}
    assert f"B2:{last}3" in block_calls
    assert len(block_calls[f"B2:{last}3"]) == 2  # rows 2 and 3
    assert f"B5:{last}5" in block_calls
    assert len(block_calls[f"B5:{last}5"]) == 1


def test_link_edge_columns_repeats_header_at_given_rows():
    client = SpySheetsClient(header_row=["Name"])
    link_edge_columns(client, "Lineups", [(2, 5)], "EdgeRaw", header_repeats_at=[14, 27])

    repeated = [a1 for _, a1, rows in client.update_calls if rows == [LINKED_EDGE_COLUMNS]]
    last = column_letter(len(LINKED_EDGE_COLUMNS))
    assert f"B1:{last}1" in repeated
    assert f"B14:{last}14" in repeated
    assert f"B27:{last}27" in repeated


def test_link_edge_columns_is_idempotent_when_already_linked():
    # The exact bug this guards against: a header whose *last* N columns
    # already match LINKED_EDGE_COLUMNS must be detected as already-linked,
    # not treated as "current width, so append past it" -- the latter is
    # always true right after a successful run (that's what shipped one
    # real duplicate append to a live sheet before this test existed).
    already_linked_header = ["Name", "Pos.", "Team", *LINKED_EDGE_COLUMNS]
    client = SpySheetsClient(header_row=already_linked_header)
    result = link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw")

    assert client.update_calls == []
    assert client.color_scale_calls == []
    assert client.group_calls == []
    assert "skipped" in result


def test_link_edge_columns_force_refreshes_formulas_on_an_already_linked_tab():
    # The exact case `force` exists for: `edge_lookup_formula`'s own
    # generation logic changed (the blank-name guard), not any column's
    # position -- the normal "something's missing" trigger never fires on
    # a tab that's already fully linked, so nothing would otherwise pick
    # up the new formula shape without a manual clear-and-relink.
    already_linked_header = ["Name", "Pos.", "Team", *LINKED_EDGE_COLUMNS]
    client = SpySheetsClient(header_row=already_linked_header)
    result = link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw", force=True)

    assert "skipped" not in result
    assert client.update_calls  # formulas actually rewritten
    formulas = {cell for _, _, rows in client.update_calls for row in rows for cell in row}
    assert edge_lookup_formula(2, "EdgeRaw", "Flag") in formulas


def test_link_edge_columns_force_writes_no_header_row_when_nothing_is_missing():
    # force refreshes formulas, but must not touch row 1 at all when
    # every name is already present -- there's nothing to create.
    already_linked_header = ["Name", "Pos.", "Team", *LINKED_EDGE_COLUMNS]
    client = SpySheetsClient(header_row=already_linked_header)
    link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw", force=True)

    assert not any(a1.endswith("1") for _, a1, _ in client.update_calls)


def test_link_edge_columns_skips_when_linked_block_is_not_at_the_tail():
    # The exact drift found on the old weekly template: LINKED_EDGE_COLUMNS
    # is linked correctly, but two more columns (Venue, Ceil) sit after it
    # because that sheet diverged from the one the tail-only check was
    # written against. A tail-only check sees `[..., "Flag", "Venue",
    # "Ceil"]` as not-yet-linked and appends a second copy; the fix must
    # find the block anywhere in the row and skip.
    header = ["Name", "Pos.", "Team", *LINKED_EDGE_COLUMNS, "Venue", "Ceil"]
    client = SpySheetsClient(header_row=header)
    result = link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw")

    assert client.update_calls == []
    assert client.color_scale_calls == []
    assert client.group_calls == []
    assert "skipped" in result


def test_link_edge_columns_not_fooled_by_a_short_header():
    # A header shorter than LINKED_EDGE_COLUMNS can't possibly already be
    # linked -- must not raise or false-positive on the slice comparison.
    client = SpySheetsClient(header_row=["Name", "Pos."])
    result = link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw")
    assert "skipped" not in result
    assert client.update_calls


def test_link_edge_columns_applies_color_scale_to_three_columns_only():
    client = SpySheetsClient(header_row=["Name"])
    link_edge_columns(client, "Player Pool", [(2, 10)], "EdgeRaw")
    # Steps (CeilVal, GameEnv) or a gradient (Leverage) on exactly those columns, plus the grey
    # zero chip where zero means missing.
    coloured = {a1.split(":")[0][0] for _tab, a1 in client.color_scale_calls}
    coloured |= {a1.split(":")[0][0] for _tab, a1 in client.boolean_rule_calls}
    assert len(coloured) == len(COLOR_SCALE_LINKED_COLUMNS)


def test_link_edge_columns_groups_and_collapses_game_ceiling_detail_movement_and_weather():
    # Phase 6, Part 2: GAME (GameEnv is the only linked member -- O/U,
    # Spread, Team Implied, OppPosRank are native, absent from this
    # minimal fixture), CEILING DETAIL, MOVEMENT (ImpliedMove/TotMove/
    # SpdMove/GameStart) and WEATHER (Stadium/Roof/Wind -- Venue is
    # native, also absent here) all collapse by default -- CeilVal/Avail/
    # Flags stay ungrouped and always visible, and Id/Flag (INTERNAL,
    # Part 7.9) sit past this merged group, hidden outright rather than
    # grouped. CEILING DETAIL is CeilPct/Leverage/OwnStatus now (Part
    # 7.9 dropped OwnPct, renamed LevBasis to OwnStatus) -- one column
    # narrower than before. These four zones sit back-to-back with
    # nothing between them (in this fixture, GameEnv lands immediately
    # before CeilPct once all 17 missing linked columns are appended
    # together), so they land as ONE combined group, not four separate
    # `group_columns` calls -- Sheets silently extends an existing group
    # to cover an adjacent `addDimensionGroup`, so independent calls at
    # adjacent ranges make a later call's own collapse-fold request fail
    # outright ("no group spans exactly that range"). Found live, on the
    # template, the first time MOVEMENT/INTERNAL were added as their own
    # groups next to the pre-existing WEATHER one (Phase 3); re-confirmed
    # here now that a fourth zone (GAME) joins the same merge. Part 7.2's
    # `ValAdj` sits earlier in the header (right after Val, well before
    # this merged block) so it shifts the whole merged range one column
    # right (F..P -> G..Q); Part 7.4's `GameID`/`TmRank` (linked, joining
    # GameEnv inside GAME itself) then widen the merged range by two more
    # columns (G..Q -> G..S). Part C, C5's `AggPts` sits earlier still
    # (right after ProjPts, well before this merged block too) so it
    # shifts the whole merged range one column further right (G..S ->
    # H..T). Part C, C7's `Pace`/`PROE`/`Expl%` (right after `GameEnv`,
    # inside GAME itself, same as `GameID`/`TmRank`) widen the merged range
    # by three more columns (H..T -> H..W). GPS's `ModelImplied` (same
    # place, right after `Expl%`) widens it by one more column (H..W ->
    # H..X).
    client = SpySheetsClient(header_row=["Name", "Pos."])  # width 2 -> next col C
    link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw")
    assert client.group_calls == [
        # GameEnv..Wind merged, plus USAGE's Snap% and the five usage metrics (Round 5 1b; usage work
        # 2026-10-02): this fixture has no USAGE label column between them, so they merge too.
        # (L..AL until `EspnPts` / `PropPts` joined the linked columns, 2026-10-17: two more ahead of it)
        # (N..AN until `Bust%` moved out of the Ceiling detail group to sit after `Boom%`, 2026-10-17: the
        # merged block starts one column later, its end is unchanged)
        # (O..AN until `vs Price` joined the linked columns, 2026-12-08: one more ahead of it)
        ("Player Pool", "P", "AO", True),
    ]


def test_link_edge_columns_groups_independently_once_zone_labels_separate_them():
    # The test above exercises `link_edge_columns` against a header that's
    # missing its native zone-label columns (GAME/CEIL/MOVE/WX) -- exactly
    # what happens before `migrate_tab_to_designed_order`'s own native-
    # provisioning step has run. Once a tab is FULLY provisioned (this
    # test's header is the real `PLAYER_POOL_COLUMN_ORDER`, labels
    # included), each zone's own real gap column keeps the five ranges
    # apart -- confirming the zone-label usability fix is what actually
    # delivers independent per-zone collapse, not just a workaround for a
    # not-yet-fully-migrated tab.
    header = list(PLAYER_POOL_COLUMN_ORDER)
    client = SpySheetsClient(header_row=header)
    link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw", force=True)

    assert len(client.group_calls) == 5
    assert all(collapsed is True for _tab, _start, _end, collapsed in client.group_calls)
    expected = [
        (column_letter(header.index("O/U")), column_letter(header.index("TmRank"))),
        # Floor and CeilM joined the Ceiling detail group (Bust% moved up beside Boom%)
        (column_letter(header.index("CeilPct")), column_letter(header.index("CeilM"))),
        (column_letter(header.index("ImpliedMove")), column_letter(header.index("GameStart"))),
        (column_letter(header.index("Venue")), column_letter(header.index("Wind"))),
        # USAGE: xFP/G (Edge Finder) is its last member
        (column_letter(header.index("Snap%")), column_letter(header.index("xFP/G"))),
    ]
    assert [(start, end) for _tab, start, end, _collapsed in client.group_calls] == expected


def test_link_edge_columns_sets_column_group_control_before_the_group():
    # 2026-09-18 usability fix: Sheets' default toggle placement (after
    # the group) reads as belonging to the *next* zone's label under this
    # tab's label-before-zone design -- see
    # SheetsClient.set_column_group_control_before's own docstring.
    header = list(PLAYER_POOL_COLUMN_ORDER)
    client = SpySheetsClient(header_row=header)
    link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw", force=True)

    assert client.group_control_before_calls == ["Player Pool"]


def test_link_edge_columns_writes_into_an_interleaved_designed_position():
    # 3.2's core fix: a linked column already sitting somewhere in the
    # middle of the header (as the Phase 3 reorder leaves it -- GameEnv
    # between two native columns here) must get its formulas written INTO
    # that column, never appended as a second copy past the end.
    header = ["Name", "Pos.", "Team Implied", "GameEnv", "OppPosRank"]  # GameEnv is column D
    client = SpySheetsClient(header_row=header)
    link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw")

    # GameEnv's row-2:3 formulas land in column D, not appended past the
    # tab's original width (column F onward).
    assert any(a1 == "D2:D3" for _, a1, _ in client.update_calls)
    # And GameEnv's header cell (D1, already correct) is never rewritten.
    assert not any(a1 == "D1" for _, a1, _ in client.update_calls)


def test_link_edge_columns_only_creates_the_names_actually_missing():
    header = ["Name", "Pos.", "GameEnv"]  # GameEnv already linked in place
    client = SpySheetsClient(header_row=header)
    result = link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw")

    header_writes = [rows[0] for _, a1, rows in client.update_calls if a1.endswith("1") and len(rows) == 1]
    created_names = {name for row in header_writes for name in row}
    assert "GameEnv" not in created_names
    assert created_names == set(LINKED_EDGE_COLUMNS) - {"GameEnv"}
    assert f"{len(LINKED_EDGE_COLUMNS) - 1} newly created" in result


def test_link_edge_columns_run_twice_only_appends_once():
    # The direct regression test for the shipped bug: calling twice against
    # the *same* evolving header (as a real re-run would see) must not grow
    # the tab a second time.
    header = ["Name", "Pos."]
    client = SpySheetsClient(header_row=header)
    link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw")

    # Simulate the header as it'd really look after that write.
    client.header_row = header + LINKED_EDGE_COLUMNS
    first_run_call_count = len(client.update_calls)

    result = link_edge_columns(client, "Player Pool", [(2, 3)], "EdgeRaw")
    assert len(client.update_calls) == first_run_call_count  # no new writes
    assert "skipped" in result


def test_edge_row_hyperlink_formula_targets_the_right_gid_and_column():
    formula = edge_row_hyperlink_formula(5, "EdgeRaw", 999)
    start_col = edge_sheet_letter("Name")
    # Week 3 feedback (A5): displayed text shortened to just "↗" -- the
    # column's own HEADER text stays "Edge ↗" (see sheet_columns.py),
    # only this per-row HYPERLINK's visible label changed.
    assert formula == (
        f'=IF($A5="","",IFNA(HYPERLINK("#gid=999&range={start_col}"&'
        f'MATCH({resolve_name_expr("$A5", "EdgeRaw")},EdgeRaw!${start_col}:${start_col},0),"↗"),"-"))'
    )


def test_edge_row_hyperlink_formula_guards_against_a_blank_name():
    formula = edge_row_hyperlink_formula(5, "EdgeRaw", 999)
    assert formula.startswith('=IF($A5="","",')


def test_write_edge_row_links_skips_a_tab_with_no_edge_column():
    client = SpySheetsClient(header_row=["Name", "Pos."])
    result = write_edge_row_links(client, "Player Pool", [(2, 3)], "EdgeRaw")
    assert "no 'Edge ↗' column" in result
    assert client.update_calls == []


def test_write_edge_row_links_writes_every_row_in_every_block():
    client = SpySheetsClient(header_row=["Name", "Edge ↗", "Pos."])
    result = write_edge_row_links(client, "Player Pool", [(2, 3), (5, 6)], "EdgeRaw")

    ranges_written = {a1 for _, a1, _ in client.update_calls}
    assert ranges_written == {"B2:B3", "B5:B6"}
    assert "4 row(s)" in result


# group_lineups_columns/VEGAS_GROUP_COLUMNS removed in Phase 6, Part 2 --
# GAME is now one of the four groups link_edge_columns itself builds
# identically on every tab (see test_link_edge_columns_groups_and_
# collapses_game_ceiling_detail_movement_and_weather below), superseding
# Lineups' own separate "Vegas" group entirely.


def test_write_edge_row_links_honors_a_non_default_header_row():
    client = SpySheetsClient(header_row=["Name", "Edge ↗"])

    class HeaderRowSpy(SpySheetsClient):
        def read_range(self, tab_name: str, a1_range: str):
            assert a1_range == "A11:11"
            return [self.header_row]

    client = HeaderRowSpy(header_row=["Name", "Edge ↗"])
    write_edge_row_links(client, "Lineups", [(12, 13)], "EdgeRaw", header_row=11)
    assert {a1 for _, a1, _ in client.update_calls} == {"B12:B13"}


def test_bust_pct_sits_right_after_boom_pct_on_all_three_tabs_and_is_linked_once():
    """Sam, 2026-10-17: Bust% wherever Boom% shows. It left the Ceiling detail group for the spine, linked
    once (a second copy would be a duplicate link)."""
    from dfs.sheet_columns import (
        CEILING_DETAIL,
        DECISION,
        LINEUPS_COLUMN_ORDER,
        PLAYER_POOL_COLUMN_ORDER,
        PLAYER_POOL_RAW_COLUMN_ORDER,
    )

    assert DECISION.index("Bust%") == DECISION.index("Boom%") + 1
    assert "Bust%" not in CEILING_DETAIL
    for order in (PLAYER_POOL_RAW_COLUMN_ORDER, PLAYER_POOL_COLUMN_ORDER, LINEUPS_COLUMN_ORDER):
        assert order.count("Bust%") == 1
        assert order.index("Bust%") == order.index("Boom%") + 1
    assert LINKED_EDGE_COLUMNS.count("Bust%") == 1
