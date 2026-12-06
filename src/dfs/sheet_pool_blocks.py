"""Player Pool's position blocks put right on an existing sheet (`dfs setup pool-blocks`): no pooled player is
cut, and every warning is where it belongs (Sheet repairs Part 2, Dec 6; Sam: "If I have more in my pool they
don't show").

What it does, all found by header and by `weekly_reset.PLAYER_POOL_NAME_BLOCKS`, never by a typed row:

- **Rows a block grew into** (DST went from 90-101 to 90-109, into the blank rows under it; no row insert,
  so nothing moved) get the block's per-row cells: every formula and label of the block's last filled row,
  moved to the new row (`sheet_formula_ranges.shift_rows`), except `Name` (the block's one spilling formula)
  and `Overflow` (only at the block's start). A row that is not blank is refused, never overwritten.
- **The Name, Overflow and Pool formulas** are rewritten on every block (`sheet_pool_formulas`): the Name
  formula drops the Both/Cash/GPP separators when they would cut a player, and the Overflow warning uses the
  same cap.
- **Overflow cells left at old rows** (row 37 and 63 on Week 13 and the template) are cleared.

Then `dfs setup polish` (formats, the Pool dropdowns, banding over the new rows) and `dfs setup build-views`
(Board reads the blocks' ranges). `pool_block_problems` is `dfs doctor`'s check of the same things.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from dfs import sheet_pool_cells as pc
from dfs.derived import edge_sheet_letter
from dfs.sheet_formula_ranges import referenced_rows, shift_rows
from dfs.sheet_pool_formulas import (
    _ID_HEADER,
    _NAME_HEADER,
    _OVERFLOW_HEADER,
    _POSITION_HEADER,
    NAME_CAP,
    OVERFLOW_CAP,
    STALE_SCAN_ROWS,
    _name_formula,
    _overflow_formula,
    block_cap,
    write_pool_formulas,
)
from dfs.sheet_pool_usage import IN_COLUMN, USED_COLUMN, write_pool_usage_columns
from dfs.sheets import column_index, column_letter
from dfs.sources.edge import POOL_COLUMN
from dfs.weekly_reset import PLAYER_POOL_HEADER_ROW, PLAYER_POOL_NAME_BLOCKS

# Name and Overflow sit at a block's start only; Used and In are rewritten over every block row by their own
# writer (`sheet_pool_usage.write_pool_usage_columns`; In reads Lineups' blocks, not its own row).
_SKIP_COPY = (_NAME_HEADER, _OVERFLOW_HEADER, USED_COLUMN, IN_COLUMN)


@dataclass
class PoolBlocksPlan:
    tab: str
    fills: dict[str, list[list]] = field(default_factory=dict)  # A1 -> one row of cells for a grown row
    filled_rows: list[tuple[int, int]] = field(default_factory=list)  # (new row, the row it copies)
    stale_overflow: list[str] = field(default_factory=list)
    formulas_to_write: list[str] = field(default_factory=list)  # block starts whose Name/Overflow differ
    pool_rows_missing: list[str] = field(default_factory=list)  # Pool cells with no formula
    problems: list[str] = field(default_factory=list)  # refused: left for Sam
    counts: list[tuple[str, int, int, int]] = field(default_factory=list)  # position, pooled, rows, start

    @property
    def empty(self) -> bool:
        return not (self.fills or self.stale_overflow or self.formulas_to_write or self.pool_rows_missing)


def _cell(grid: list[list], offset: int, col: int) -> str:
    row = grid[offset] if 0 <= offset < len(grid) else []
    value = row[col] if col < len(row) else ""
    return "" if value is None else str(value)


def _pooled_by_position(client, edge_tab: str) -> dict[str, int]:  # noqa: ANN001
    """EdgeRaw's pooled players per position (any Pool tag): what each block should show."""
    pos = edge_sheet_letter("Position")
    pool_i, pos_i = 0, column_index(pos) - column_index(POOL_COLUMN)
    out: dict[str, int] = {}
    for row in client.read_range(edge_tab, f"{POOL_COLUMN}2:{pos}"):
        if len(row) > pos_i and str(row[pool_i]).strip():
            key = str(row[pos_i]).strip()
            out[key] = out.get(key, 0) + 1
    return out


def plan_pool_blocks(
    client,  # noqa: ANN001
    *,
    tab: str,
    edge_tab: str,
    name_blocks: list[tuple[int, int]] = PLAYER_POOL_NAME_BLOCKS,
    header_row: int = PLAYER_POOL_HEADER_ROW,
) -> PoolBlocksPlan:
    plan = PoolBlocksPlan(tab)
    header = (client.read_range(tab, f"A{header_row}:{header_row}") or [[]])[0]
    needed = (_NAME_HEADER, _POSITION_HEADER, _ID_HEADER, _OVERFLOW_HEADER, pc.POOL_HEADER)
    missing = [h for h in needed if h not in header]
    if missing:
        plan.problems.append(f"{tab}: no {missing} column in the header row -- nothing planned")
        return plan
    col = {h: header.index(h) for h in needed}
    first = header_row + 1
    last = max(end for _, end in name_blocks) + STALE_SCAN_ROWS
    grid = client.read_formula(tab, f"A{first}:{column_letter(len(header) - 1)}{last}")
    pooled = _pooled_by_position(client, edge_tab)
    starts = {start for start, _ in name_blocks}

    for start, end in name_blocks:
        position = _cell(grid, start - first, col[_POSITION_HEADER]).strip()
        if not position:
            plan.problems.append(f"{tab}: no position label at {column_letter(col[_POSITION_HEADER])}{start}")
            continue
        cap = block_cap(start, end)
        plan.counts.append((position, pooled.get(position, 0), cap, start))
        pattern = None
        for row in range(start, end + 1):
            label = _cell(grid, row - first, col[_POSITION_HEADER]).strip()
            if label == position:
                pattern = row
                continue
            if label or pattern is None:
                plan.problems.append(
                    f"{tab}: row {row} of the {position} block reads {label!r} -- left alone"
                )
                continue
            fill = _fill_row(plan, grid, header, first, pattern, row, tab)
            if fill:
                plan.fills.update(fill)
                plan.filled_rows.append((row, pattern))
        name_a1 = f"{column_letter(col[_NAME_HEADER])}{start}"
        overflow_a1 = f"{column_letter(col[_OVERFLOW_HEADER])}{start}"
        if _cell(grid, start - first, col[_NAME_HEADER]) != _name_formula(edge_tab, position, cap):
            plan.formulas_to_write.append(name_a1)
        if _cell(grid, start - first, col[_OVERFLOW_HEADER]) != _overflow_formula(edge_tab, position, cap):
            plan.formulas_to_write.append(overflow_a1)
        pool_letter = column_letter(col[pc.POOL_HEADER])
        filled = {r for r, _ in plan.filled_rows}
        for row in range(start, end + 1):
            if row not in filled and not _cell(grid, row - first, col[pc.POOL_HEADER]).startswith("="):
                plan.pool_rows_missing.append(f"{pool_letter}{row}")

    overflow_letter = column_letter(col[_OVERFLOW_HEADER])
    for offset in range(len(grid)):
        row = first + offset
        if row not in starts and _cell(grid, offset, col[_OVERFLOW_HEADER]).strip():
            plan.stale_overflow.append(f"{overflow_letter}{row}")
    return plan


def _fill_row(plan: PoolBlocksPlan, grid, header, first: int, pattern: int, row: int, tab: str) -> dict:  # noqa: ANN001
    cells = []
    for i, name in enumerate(header):
        if _cell(grid, row - first, i).strip():
            plan.problems.append(f"{tab}: {column_letter(i)}{row} is not blank -- the row is left alone")
            return {}
        value = _cell(grid, pattern - first, i)
        if name in _SKIP_COPY or not value:
            cells.append("")
            continue
        if value.startswith("="):
            if referenced_rows(value) - {pattern}:
                plan.problems.append(
                    f"{tab}: {column_letter(i)}{pattern} reads another row -- not copied to row {row}"
                )
                cells.append("")
                continue
            value = shift_rows(value, pattern, row)
        cells.append(value)
    return {f"A{row}:{column_letter(len(header) - 1)}{row}": [cells]}


def describe(plan: PoolBlocksPlan) -> list[str]:
    lines = []
    for position, pooled, rows, start in plan.counts:
        verdict = "all shown" if pooled <= rows else f"{pooled - rows} hidden"
        lines.append(
            f"{position} block (rows from {start}): {rows} rows, {pooled} pooled in EdgeRaw -- {verdict}"
        )
    if plan.filled_rows:
        rows = [r for r, _ in plan.filled_rows]
        lines.append(
            f"Fill rows {rows[0]}-{rows[-1]} (the block grew) from row {plan.filled_rows[0][1]}: every "
            "formula and label but Name and Overflow"
        )
    if plan.formulas_to_write:
        lines.append(f"Rewrite the Name / Overflow formulas at {', '.join(plan.formulas_to_write)}")
    if plan.pool_rows_missing:
        lines.append(f"Put the Pool formula back in {', '.join(plan.pool_rows_missing)}")
    if plan.stale_overflow:
        lines.append(f"Clear Overflow left at old rows: {', '.join(plan.stale_overflow)}")
    for problem in plan.problems:
        lines.append(f"Not changed: {problem}")
    if plan.empty:
        lines.append("Nothing to write: every block is in place")
    return lines


def apply_pool_blocks(client, *, tab: str, edge_tab: str, lineups_tab: str) -> list[str]:  # noqa: ANN001
    """Write what `plan_pool_blocks` found, in one batch for the grown rows, then the block formulas (which
    also clear the stale Overflow cells) and Used/In over every block row, and plan again: the second plan
    must be empty."""
    plan = plan_pool_blocks(client, tab=tab, edge_tab=edge_tab)
    if plan.problems:
        return [f"Stopped, nothing written: {p}" for p in plan.problems]
    done = []
    if plan.fills:
        client.update_ranges(tab, plan.fills)
        done.append(f"{tab}: {len(plan.fills)} grown row(s) filled")
    done += write_pool_formulas(client, player_pool_tab=tab, edge_tab=edge_tab)
    if plan.fills:
        done.append(write_pool_usage_columns(client, tab, lineups_tab))
    after = plan_pool_blocks(client, tab=tab, edge_tab=edge_tab)
    if after.empty and not after.problems:
        done.append(f"{tab}: read back clean (every block filled, its formulas current, no stray Overflow)")
    else:
        done.append(f"{tab}: read back NOT clean: {describe(after)}")
    return done


def pool_block_problems(client, *, tab: str, header: list[str]) -> list[str]:  # noqa: ANN001
    """`dfs doctor`'s check: every block row has its position label and a Pool formula, each block's Name and
    Overflow formulas sit at its start with the block's own cap, and no Overflow cell is anywhere else."""
    needed = (_NAME_HEADER, _POSITION_HEADER, _OVERFLOW_HEADER, pc.POOL_HEADER)
    if any(h not in header for h in needed):
        return []  # the header checks report a missing column
    col = {h: header.index(h) for h in needed}
    first = PLAYER_POOL_HEADER_ROW + 1
    last = max(end for _, end in PLAYER_POOL_NAME_BLOCKS) + STALE_SCAN_ROWS
    grid = client.read_formula(tab, f"A{first}:{column_letter(max(col.values()))}{last}")
    out = []
    starts = set()
    for start, end in PLAYER_POOL_NAME_BLOCKS:
        starts.add(start)
        cap = block_cap(start, end)
        position = _cell(grid, start - first, col[_POSITION_HEADER]).strip()
        blank = [
            r for r in range(start, end + 1) if not _cell(grid, r - first, col[_POSITION_HEADER]).strip()
        ]
        if blank:
            out.append(
                f"{tab}: the {position or '?'} block has no position label on row(s) {blank[0]}-{blank[-1]}"
            )
        no_pool = [
            r
            for r in range(start, end + 1)
            if not _cell(grid, r - first, col[pc.POOL_HEADER]).startswith("=")
        ]
        if no_pool:
            out.append(
                f"{tab}: Pool has no formula on row(s) {', '.join(map(str, no_pool[:8]))} (a blank tag)"
            )
        name = NAME_CAP.search(_cell(grid, start - first, col[_NAME_HEADER]))
        warn = OVERFLOW_CAP.search(_cell(grid, start - first, col[_OVERFLOW_HEADER]))
        if not name or int(name.group(1)) != cap or not warn or int(warn.group(1)) != cap:
            got = (name.group(1) if name else "none", warn.group(1) if warn else "none")
            out.append(
                f"{tab}: the {position or '?'} block (rows {start}-{end}) needs cap {cap} in its Name and "
                f"Overflow formulas, has {got[0]} / {got[1]}"
            )
    stray = [
        f"{column_letter(col[_OVERFLOW_HEADER])}{first + i}"
        for i in range(len(grid))
        if first + i not in starts and _cell(grid, i, col[_OVERFLOW_HEADER]).strip()
    ]
    if stray:
        out.append(f"{tab}: Overflow left at old rows {', '.join(stray)}")
    if out:
        out[-1] += " -- `dfs setup pool-blocks --write` puts them right"
    return out
