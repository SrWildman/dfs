"""`dfs setup pool-blocks` and doctor's `pool-blocks` check (Sheet repairs Part 2, Dec 6): a block that grew
gets its rows filled from its last row, every block's Name and Overflow formulas use the block's own cap,
stale Overflow cells are cleared, a non-blank row is never overwritten, and a second run writes nothing."""

import re

import pytest

from dfs import sheet_pool_blocks
from dfs.derived import edge_sheet_letter
from dfs.sheet_columns import PLAYER_POOL_COLUMN_ORDER
from dfs.sheet_pool_blocks import apply_pool_blocks, describe, plan_pool_blocks, pool_block_problems
from dfs.sheet_pool_formulas import _name_formula, _overflow_formula, _pool_type_formula, block_cap
from dfs.sheets import column_index, column_letter
from dfs.sources.edge import POOL_COLUMN
from dfs.weekly_reset import PLAYER_POOL_HEADER_ROW, PLAYER_POOL_NAME_BLOCKS

HEADER = list(PLAYER_POOL_COLUMN_ORDER)
COL = {name: column_letter(i) for i, name in enumerate(HEADER)}
POSITIONS = ("QB", "RB", "WR", "TE", "DST")
OLD_DST_END = 101  # the DST block before Dec 6: rows 90-101
LINK = '=IFERROR(VLOOKUP($B{r},EdgeRaw!$A:$Z,5,FALSE),"")'  # a linked column: reads its own row only


class Sheet:
    """Player Pool as a dict of cells plus EdgeRaw's Pool/Position columns."""

    def __init__(self, pooled: dict[str, int] | None = None):
        self.cells: dict[tuple[int, str], str] = {}
        self.updates: list[str] = []
        self.cleared: list[str] = []
        for i, name in enumerate(HEADER):
            self.cells[(PLAYER_POOL_HEADER_ROW, column_letter(i))] = name
        pooled = pooled or {}
        self.edge = [[("Both" if k < pooled.get(p, 0) else ""), "", p] for p in POSITIONS for k in range(25)]

    def lay_out(self, blocks, *, overflow=_overflow_formula, extra_overflow=()):
        for (start, end), pos in zip(blocks, POSITIONS, strict=True):
            for r in range(start, end + 1):
                self.cells[(r, COL["Pos."])] = pos
                self.cells[(r, COL["Pool"])] = _pool_type_formula("EdgeRaw", r, id_col=COL["Id"])
                self.cells[(r, COL["DK Sal"])] = LINK.format(r=r)
            cap = block_cap(start, end)
            self.cells[(start, COL["Name"])] = _name_formula("EdgeRaw", pos, cap)
            self.cells[(start, COL["Overflow"])] = overflow("EdgeRaw", pos, cap)
        for row, text in extra_overflow:
            self.cells[(row, COL["Overflow"])] = text

    @staticmethod
    def _bounds(a1):
        m = re.fullmatch(r"([A-Z]+)(\d+)(?::([A-Z]*)(\d*))?", a1)
        c1, r1 = column_index(m.group(1)), int(m.group(2))
        if m.group(3) is None:  # one cell
            return c1, r1, c1, r1
        c2 = column_index(m.group(3)) if m.group(3) else len(HEADER) - 1  # "A2:2" is the whole row
        return c1, r1, c2, int(m.group(4)) if m.group(4) else 200

    def _grid(self, a1):
        c1, r1, c2, r2 = self._bounds(a1)
        return [
            [self.cells.get((r, column_letter(c)), "") for c in range(c1, c2 + 1)] for r in range(r1, r2 + 1)
        ]

    def read_range(self, tab, a1):
        if tab == "EdgeRaw":
            assert a1 == f"{POOL_COLUMN}2:{edge_sheet_letter('Position')}"
            return self.edge
        return self._grid(a1)

    def read_formula(self, tab, a1):
        return self._grid(a1)

    def update_range(self, tab, a1, rows):
        self.updates.append(a1)
        c1, r1, _, _ = self._bounds(a1.split(":")[0])
        for dr, row in enumerate(rows):
            for dc, value in enumerate(row):
                self.cells[(r1 + dr, column_letter(c1 + dc))] = value

    def update_ranges(self, tab, updates):
        for a1, rows in updates.items():
            self.update_range(tab, a1, rows)

    def clear_ranges(self, tab, ranges):
        for a1 in ranges:
            self.cleared.append(a1)
            c1, r1, c2, r2 = self._bounds(a1)
            for r in range(r1, r2 + 1):
                for c in range(c1, c2 + 1):
                    self.cells.pop((r, column_letter(c)), None)


OLD_BLOCKS = [*PLAYER_POOL_NAME_BLOCKS[:-1], (PLAYER_POOL_NAME_BLOCKS[-1][0], OLD_DST_END)]
STALE = ((37, "=old RB warning"), (63, "17 WR slots, 19 ticked -- some are hidden"))


@pytest.fixture
def usage(monkeypatch):
    calls = []
    monkeypatch.setattr(
        sheet_pool_blocks, "write_pool_usage_columns", lambda *a: calls.append(a) or "Used/In"
    )
    return calls


def test_the_dst_block_holds_this_seasons_most_pooled():
    # 16 DSTs pooled on Dec 6 (data/pools), the season's most; 20 rows hold them with both separators.
    start, end = PLAYER_POOL_NAME_BLOCKS[-1]
    assert block_cap(start, end) >= 16 + 2
    # Grown into blank rows only: every other block is where it was.
    assert PLAYER_POOL_NAME_BLOCKS[:-1] == [(3, 19), (21, 42), (44, 70), (72, 88)]


def test_dry_run_plans_the_grown_rows_new_caps_and_stale_cells(usage):
    sheet = Sheet({"DST": 16, "WR": 19})
    sheet.lay_out(OLD_BLOCKS, extra_overflow=STALE)
    plan = plan_pool_blocks(sheet, tab="Player Pool", edge_tab="EdgeRaw")
    start, end = PLAYER_POOL_NAME_BLOCKS[-1]
    assert [r for r, _ in plan.filled_rows] == list(range(OLD_DST_END + 1, end + 1))
    assert {pattern for _, pattern in plan.filled_rows} == {OLD_DST_END}
    row = plan.fills[f"A{OLD_DST_END + 1}:{column_letter(len(HEADER) - 1)}{OLD_DST_END + 1}"][0]
    assert row[HEADER.index("Pos.")] == "DST"
    assert row[HEADER.index("DK Sal")] == LINK.format(r=OLD_DST_END + 1)
    assert row[HEADER.index("Name")] == row[HEADER.index("Overflow")] == ""
    assert plan.formulas_to_write == [f"{COL['Name']}{start}", f"{COL['Overflow']}{start}"]
    assert plan.stale_overflow == [f"{COL['Overflow']}37", f"{COL['Overflow']}63"]
    assert plan.problems == []
    assert ("DST", 16, 20, start) in plan.counts
    text = "\n".join(describe(plan))
    assert "DST block (rows from 90): 20 rows, 16 pooled in EdgeRaw -- all shown" in text
    assert sheet.updates == [] and sheet.cleared == []


def test_write_fills_reads_back_clean_and_a_second_run_writes_nothing(usage):
    sheet = Sheet({"DST": 16})
    sheet.lay_out(OLD_BLOCKS, extra_overflow=STALE)
    done = apply_pool_blocks(sheet, tab="Player Pool", edge_tab="EdgeRaw", lineups_tab="Lineups")
    assert any("read back clean" in line for line in done), done
    assert len(usage) == 1
    start, end = PLAYER_POOL_NAME_BLOCKS[-1]
    assert sheet.cells[(end, COL["Pos."])] == "DST"
    assert sheet.cells[(start, COL["Overflow"])] == _overflow_formula("EdgeRaw", "DST", block_cap(start, end))
    assert (63, COL["Overflow"]) not in sheet.cells and (37, COL["Overflow"]) not in sheet.cells
    assert pool_block_problems(sheet, tab="Player Pool", header=HEADER) == []

    again = plan_pool_blocks(sheet, tab="Player Pool", edge_tab="EdgeRaw")
    assert again.empty and again.problems == []


def test_a_row_that_is_not_blank_is_never_overwritten(usage):
    sheet = Sheet()
    sheet.lay_out(OLD_BLOCKS)
    sheet.cells[(105, COL["Team"])] = "typed by Sam"
    plan = plan_pool_blocks(sheet, tab="Player Pool", edge_tab="EdgeRaw")
    assert any("105" in p and "left alone" in p for p in plan.problems)
    assert 105 not in [r for r, _ in plan.filled_rows]
    before = dict(sheet.cells)
    done = apply_pool_blocks(sheet, tab="Player Pool", edge_tab="EdgeRaw", lineups_tab="Lineups")
    assert done[0].startswith("Stopped, nothing written")
    assert sheet.cells == before and usage == []


def test_doctor_flags_each_problem_and_names_the_fix():
    sheet = Sheet()
    old_overflow = lambda tab, pos, cap: f'=IF(ROWS(x)>{cap - 2},"old","")'  # noqa: E731
    sheet.lay_out(OLD_BLOCKS, overflow=old_overflow, extra_overflow=STALE[1:])
    problems = pool_block_problems(sheet, tab="Player Pool", header=HEADER)
    text = "\n".join(problems)
    assert "the QB block (rows 3-19) needs cap 17 in its Name and Overflow formulas, has 17 / none" in text
    assert "the DST block has no position label on row(s) 102-109" in text
    assert "Pool has no formula on row(s) 102" in text
    assert f"Overflow left at old rows {COL['Overflow']}63" in text
    assert problems[-1].endswith("`dfs setup pool-blocks --write` puts them right")


def test_doctor_is_quiet_on_a_sheet_in_order():
    sheet = Sheet()
    sheet.lay_out(PLAYER_POOL_NAME_BLOCKS)
    assert pool_block_problems(sheet, tab="Player Pool", header=HEADER) == []


def test_doctor_runs_the_check_in_its_pass():
    from types import SimpleNamespace

    from dfs import doctor

    sheet = Sheet()
    sheet.lay_out(OLD_BLOCKS, extra_overflow=STALE)
    cfg = SimpleNamespace(lineups=SimpleNamespace(player_pool_tab="Player Pool"))
    issues = doctor._check_pool_blocks(sheet, cfg, {"Player Pool"}, {"Player Pool": HEADER})
    assert issues and {i.check for i in issues} == {"pool-blocks"}
    assert doctor._check_pool_blocks(sheet, cfg, set(), {}) == []
    assert "_check_pool_blocks(client, cfg, tab_titles, headers_by_tab)" in __import__("inspect").getsource(
        doctor.run_doctor
    )
