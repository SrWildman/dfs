import pytest

from dfs.sheet_columns import PLAYER_POOL_RAW_COLUMN_ORDER
from dfs.sheet_names import resolve_name_expr
from dfs.sheet_native_links import (
    NATIVE_LOOKUP_COLUMNS,
    native_lookup_formula,
    rewrite_native_lookup_columns,
)
from dfs.sheets import column_letter


class SpySheetsClient:
    def __init__(self, header_row: list[str]):
        self.header_row = header_row
        self.update_calls: list[tuple[str, str, list[list]]] = []

    def read_range(self, tab_name: str, a1_range: str):
        return [self.header_row] if self.header_row else []

    def update_range(self, tab_name, a1_range, rows):
        self.update_calls.append((tab_name, a1_range, rows))


def test_native_lookup_formula_derives_range_and_index_from_column_order():
    index = PLAYER_POOL_RAW_COLUMN_ORDER.index("Team") + 1
    col = column_letter(index - 1)
    assert native_lookup_formula(5, "Team") == (
        f'=IF($A5="","",VLOOKUP({resolve_name_expr("$A5", "EdgeRaw")},PlayerPoolRaw!$A:${col},{index},false))'
    )


def test_native_lookup_formula_wraps_only_the_optional_columns_in_ifna():
    assert "IFNA(VLOOKUP(" in native_lookup_formula(2, "O/U")
    assert "IFNA(" not in native_lookup_formula(2, "Team")


def test_native_lookup_formula_guards_against_a_blank_name():
    # Same live-sheet finding as sheet_links.edge_lookup_formula: a blank
    # Name cell (an unfilled slot) must resolve to blank, not #N/A.
    formula = native_lookup_formula(5, "Team")
    assert formula.startswith('=IF($A5="","",')
    assert formula.endswith(")")


def test_rewrite_native_lookup_columns_writes_every_column_for_every_block():
    client = SpySheetsClient(header_row=PLAYER_POOL_RAW_COLUMN_ORDER)
    result = rewrite_native_lookup_columns(client, "Player Pool", [(2, 3), (5, 5)])

    assert "12 native" in result
    total_cells_written = sum(len(rows) * len(rows[0]) for _, _, rows in client.update_calls)
    assert total_cells_written == len(NATIVE_LOOKUP_COLUMNS) * 3  # 2 rows + 1 row, 12 columns each


def test_rewrite_native_lookup_columns_finds_each_column_by_header_name():
    # Team sits at whatever index the header actually has it, not a
    # hardcoded position -- shuffle the header and confirm the write still
    # lands on the right column letter.
    header = ["Name", "Extra1", "Extra2", *NATIVE_LOOKUP_COLUMNS]
    client = SpySheetsClient(header_row=header)
    rewrite_native_lookup_columns(client, "Player Pool", [(2, 2)])

    team_col = column_letter(header.index("Team"))
    team_calls = [a1 for _, a1, _ in client.update_calls if a1.startswith(f"{team_col}2")]
    assert team_calls, f"expected a write starting at {team_col}2"


def test_rewrite_native_lookup_columns_raises_on_missing_column():
    header = [name for name in PLAYER_POOL_RAW_COLUMN_ORDER if name != "Team"]
    client = SpySheetsClient(header_row=header)
    with pytest.raises(ValueError, match="Team"):
        rewrite_native_lookup_columns(client, "Player Pool", [(2, 3)])


# --- Plan N: stale baked EdgeRaw letters (the Joe Milton #N/A) ----------------------------------------------


def test_stale_native_cells_finds_a_formula_that_is_not_todays_and_refresh_rewrites_only_then():
    from types import SimpleNamespace

    from dfs.sheet_native_links import (
        NATIVE_LOOKUP_COLUMNS,
        native_lookup_formula,
        refresh_native_lookups,
        stale_native_cells,
    )

    header = ["Name", *NATIVE_LOOKUP_COLUMNS]

    class Sheet:
        def __init__(self):
            self.cells = {
                (r, i): native_lookup_formula(
                    r, n, name_col="A", header=header
                )  # the fake PlayerPoolRaw has this header
                for r in (2, 3)
                for i, n in enumerate(NATIVE_LOOKUP_COLUMNS, start=1)
            }
            self.writes = []

        def tab_exists(self, tab):
            return tab == "Player Pool"

        def read_range(self, tab, a1):
            return [header]

        def read_formula(self, tab, a1):
            return [[self.cells[(r, i)] for i in range(1, len(header))] for r in (2, 3)]

        def update_range(self, tab, a1, rows):
            self.writes.append(a1)

    sheet = Sheet()
    cfg = SimpleNamespace(lineups=SimpleNamespace(player_pool_tab="Player Pool", builder_tab="Lineups"))
    import dfs.sheet_native_links as links

    blocks = [(2, 3)]
    assert stale_native_cells(sheet, "Player Pool", blocks) == []
    links_tabs = links.native_lookup_tabs
    try:
        links.native_lookup_tabs = lambda cfg: [("Player Pool", blocks, 1), ("Lineups", blocks, 1)]
        assert refresh_native_lookups(sheet, cfg) == [] and sheet.writes == []
        sheet.cells[(3, 1)] += " "  # any drift from the formula written today (a stale baked letter)
        assert stale_native_cells(sheet, "Player Pool", blocks) == ["B3"]
        (line,) = refresh_native_lookups(sheet, cfg)
        assert "1 stale cell(s), first B3" in line and sheet.writes
    finally:
        links.native_lookup_tabs = links_tabs


# --- 2026-12-09: the index comes from the sheet's own PlayerPoolRaw header, not the code's order -----------


def _header_missing_one() -> list[str]:
    """A sheet behind the code: the code's order with one linked column (`AggPts`) left out."""
    return [name for name in PLAYER_POOL_RAW_COLUMN_ORDER if name != "AggPts"]


def test_native_lookup_index_follows_the_sheets_header_when_the_code_knows_a_column_it_lacks():
    assert "AggPts" in PLAYER_POOL_RAW_COLUMN_ORDER  # the situation this guards: code ahead of the sheet
    raw = _header_missing_one()
    for name in NATIVE_LOOKUP_COLUMNS:
        formula = native_lookup_formula(5, name, header=raw)
        index = raw.index(name) + 1
        assert f"PlayerPoolRaw!$A:${column_letter(index - 1)},{index}," in formula, name
    # a column after the missing one lands one place left of where the code's order puts it
    assert native_lookup_formula(5, "Val", header=raw) != native_lookup_formula(5, "Val")


def test_native_lookup_formula_raises_for_a_column_the_sheet_lacks():
    with pytest.raises(ValueError, match="AggPts"):
        native_lookup_formula(5, "AggPts", header=_header_missing_one())


class _TwoTabClient:
    def __init__(self, tab_header, raw_header):
        self.headers = {"Player Pool": tab_header, "PlayerPoolRaw": raw_header}
        self.writes = []

    def read_range(self, tab, a1):
        return [self.headers[tab]]

    def update_range(self, tab, a1, rows):
        self.writes.append((tab, a1, rows))

    def read_formula(self, tab, a1):
        return [[]]


def test_rewrite_and_stale_check_use_the_sheets_raw_header_not_the_codes_order():
    from dfs.sheet_native_links import stale_native_cells

    tab_header = ["Name", *NATIVE_LOOKUP_COLUMNS]
    client = _TwoTabClient(tab_header, _header_missing_one())
    rewrite_native_lookup_columns(client, "Player Pool", [(3, 3)], header_row=1)
    raw = _header_missing_one()
    written = {}
    for _tab, a1, rows in client.writes:
        start = a1.split(":")[0].rstrip("0123456789")
        start_index = sum((ord(c) - 64) * 26**i for i, c in enumerate(reversed(start))) - 1
        for offset, formula in enumerate(rows[0]):
            written[tab_header[start_index + offset]] = formula
    assert set(written) == set(NATIVE_LOOKUP_COLUMNS)
    for name, formula in written.items():
        assert formula == native_lookup_formula(3, name, header=raw), name

    # the stale check agrees: the code-order (shifted) formulas are stale, the header-derived ones are not
    shifted = [native_lookup_formula(3, n) for n in NATIVE_LOOKUP_COLUMNS]
    right = [native_lookup_formula(3, n, header=raw) for n in NATIVE_LOOKUP_COLUMNS]
    client.read_formula = lambda tab, a1: [shifted]
    assert len(stale_native_cells(client, "Player Pool", [(3, 3)])) > 0
    client.read_formula = lambda tab, a1: [right]
    assert stale_native_cells(client, "Player Pool", [(3, 3)]) == []


def test_the_build_columns_never_go_on_playerpoolraw_so_no_native_lookup_moves():
    """Every Player Pool / Lineups native lookup counts its column in PlayerPoolRaw: a column put there moves
    what all of them read (2026-12-09). vs Price, CashOwn and GppOwn are Player Pool's and Lineups' only."""
    from dfs.sheet_columns import BUILD_COLUMNS, LINEUPS_COLUMN_ORDER, PLAYER_POOL_COLUMN_ORDER
    from dfs.sheet_links import LINKED_EDGE_COLUMNS

    assert not set(BUILD_COLUMNS) & set(PLAYER_POOL_RAW_COLUMN_ORDER)
    assert not set(BUILD_COLUMNS) & set(LINKED_EDGE_COLUMNS)
    for order in (PLAYER_POOL_COLUMN_ORDER, LINEUPS_COLUMN_ORDER):
        at = order.index("CalPts") + 1
        assert tuple(order[at : at + 3]) == BUILD_COLUMNS
