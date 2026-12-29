"""Per-row formula ranges that nothing in this repo writes -- and so nothing else guards.

Round 5 follow-up item 2 (2026-09-29). Two template regressions went unnoticed until
they were stumbled on: Results' `Cash Results`/`H2H %` formulas, and DkSalClean's row
formulas (without which PlayerPoolRaw -- and so Player Pool and Lineups -- reads blank).
Both are hand-built formula columns that `dfs setup ...` never rewrites, so a template
copy that lost them looked fine to every existing `dfs doctor` check.

This module says where such ranges are and finds gaps in them:

* a row with **no formula** (a typed value or nothing);
* a row whose formula is an **unguarded** division/average (Results' `H2H %`) -- it
  would show `#DIV/0!` on an empty week; see `sheet_empty_guards`;
* a `Cash Results` formula that says TRUE on a week with no Cash Line (`blank_without_a_line`), or counts a
  tie at the line as a miss;
* a row whose formula **points at a different row** (`=DKSalRaw!A3083` on row 1000) --
  on Results, Season and DkSalClean row N reads row N, so a formula reading another
  row's cells is a leftover from an old row deletion. (Not checked on PlayerPoolRaw,
  whose identity columns read DkSalClean in a deliberately permuted order.)

`dfs doctor` reports both (read-only). `repair_formula_ranges` -- behind `dfs setup
repair-formula-ranges` -- rewrites each gap from the nearest healthy row, and clears
formulas left past the documented last row on the hub tabs.

Positions are derived, never typed: the row span comes from config / `PLAYER_POOL_RAW_BLOCK`
/ `sheet_season_view`, and columns are found by header name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from dfs.config import Config
from dfs.derived import ZONE_LABELS
from dfs.sheet_empty_guards import guard_formula, is_unguarded
from dfs.sheet_links import PLAYER_POOL_RAW_BLOCK, PLAYER_POOL_RAW_TAB
from dfs.sheet_season_view import FIRST_ROW as SEASON_FIRST_ROW
from dfs.sheet_season_view import LAST_ROW as SEASON_LAST_ROW
from dfs.sheets import column_letter

DKSALCLEAN_TAB = "DkSalClean"

# Header names of the hand-built formula columns on Results and Season (every other
# column on those tabs is typed or written by `dfs week close`).
CASH_RESULTS_HEADER = "Cash Results"
RESULTS_FORMULA_HEADERS = (CASH_RESULTS_HEADER, "H2H %")
SEASON_FORMULA_HEADERS = ("Total Net", "Cum. Cash", "Cum. GPP", "Cum. Betting", "Cum. Total")

# A relative A1 cell reference: `D2`, `$A2`, `DKSalRaw!H745`. Not `A$2`/`$A$2` (a
# deliberately anchored row), not a function call like `LOG10(`, not the tail of a name.
_REF = re.compile(r"(?<![A-Za-z0-9_$])(\$?[A-Z]{1,3})(\d+)(?![\d(A-Za-z_])")


# `Cash Results` is `=IF(B2, B2>=C2, "")`: DraftKings pays ties at the last paid place, so a score equal to
# the cash line cashed (Week 7: 551 entries tied at the line, the double-ups paid). A strict `>` reads that
# as a miss.
_STRICT_GREATER = re.compile(r"(?<![<>=!])>(?!=)")


# With no Cash Line, `B2>=C2` compares against a blank (0) and says TRUE: Weeks 15 and 16, when he entered no
# double-up, read as cashed. The formula is `=IF(B2, IF(C2="", "", B2>=C2), "")`: no line, no result.
CASH_POINTS_HEADER = "Cash Pts"
CASH_LINE_HEADER = "Cash Line"


def is_strict_tie_formula(formula: str) -> bool:
    return bool(_STRICT_GREATER.search(formula))


def count_ties_as_cashed(formula: str) -> str:
    """`=IF(B2, B2>C2, "")` -> `=IF(B2, B2>=C2, "")`; a formula that already has `>=` is unchanged."""
    return _STRICT_GREATER.sub(">=", formula)


def blank_without_a_line(formula: str, points: str, line: str, row: int) -> str:
    """The known formula `=IF(B2, B2>=C2, "")` with the blank-line test added; any other is returned as it
    is (never guessed at, never flagged)."""
    b, c = f"{points}{row}", f"{line}{row}"
    if formula.replace("$", "").replace(" ", "").upper() == f'=IF({b},{b}>={c},"")':
        return f'=IF({b}, IF({c}="", "", {b}>={c}), "")'
    return formula


@dataclass(frozen=True)
class FormulaRange:
    """Formulas expected on every row `first_row`..`last_row` of these columns."""

    tab: str
    columns: dict[int, str]  # 0-based column index -> header text
    first_row: int
    last_row: int
    clear_tail: bool = False  # hub tabs: formulas past `last_row` are stale leftovers
    # True where row N's formulas must read row N (Results, Season, DkSalClean). False on
    # PlayerPoolRaw, whose Name/Pos./Team/Opp./DK Sal cells read DkSalClean in a permuted
    # order (row 16 reads DkSalClean row 17, and so on) -- deliberate, self-consistent per
    # row -- so only "a formula is there" is checkable.
    same_row_only: bool = True
    # True where a division/average must carry its empty-state guard (`sheet_empty_guards`):
    # Results' `H2H %` reads `=IF(E2="","",IFERROR(F2/E2,""))`, not `=F2/E2`.
    guarded: bool = False
    # Results only: 0-based columns of `Cash Pts` and `Cash Line`, which `Cash Results` reads.
    cash_points: int | None = None
    cash_line: int | None = None


@dataclass(frozen=True)
class FormulaGap:
    tab: str
    column: str  # letter
    header: str
    rows: tuple[int, ...]
    kind: str  # "missing" | "wrong-row" | "unguarded" | "strict-tie" | "blank-line"


def referenced_rows(formula: str) -> set[int]:
    return {int(m.group(2)) for m in _REF.finditer(formula)}


def shift_rows(formula: str, from_row: int, to_row: int) -> str:
    """Rewrite every relative reference to `from_row` as `to_row` (the pattern row's own
    row number, wherever it appears -- `$A2`, `F2/E2`, `DKSalRaw!H2`)."""

    def _sub(m: re.Match) -> str:
        return f"{m.group(1)}{to_row}" if int(m.group(2)) == from_row else m.group(0)

    return _REF.sub(_sub, formula)


def _columns_from_header(header: list[str], names: tuple[str, ...] | None, *, skip=()) -> dict[int, str]:
    if names is None:
        return {i: h for i, h in enumerate(header) if str(h).strip() and h not in skip}
    return {i: h for i, h in enumerate(header) if h in names}


def formula_ranges(cfg: Config, headers_by_tab: dict[str, list[str]], client=None) -> list[FormulaRange]:  # noqa: ANN001
    """Every range worth guarding, for the tabs present in `headers_by_tab`. With `client`, Results' range is
    grown by the slate rows inserted above its last row (`results_rows.span`: a "12 Thu" row pushes weeks
    12-18 and the blank formula row under Week 18 down one), so that blank row is still checked; without it
    (or when the labels cannot be read) the range is config's."""
    ranges: list[FormulaRange] = []
    hub_last_row = max(end for _, end in PLAYER_POOL_RAW_BLOCK)
    hub_first_row = min(start for start, _ in PLAYER_POOL_RAW_BLOCK)

    if cfg.results.tab in headers_by_tab:
        header = headers_by_tab[cfg.results.tab]
        cols = _columns_from_header(header, RESULTS_FORMULA_HEADERS)
        last_row = results_last_row(client, cfg) if client is not None else cfg.results.last_row
        both = CASH_POINTS_HEADER in header and CASH_LINE_HEADER in header
        ranges.append(
            FormulaRange(
                cfg.results.tab,
                cols,
                cfg.results.first_row,
                last_row,
                guarded=True,
                cash_points=header.index(CASH_POINTS_HEADER) if both else None,
                cash_line=header.index(CASH_LINE_HEADER) if both else None,
            )
        )
    if cfg.season.tab in headers_by_tab:
        cols = _columns_from_header(headers_by_tab[cfg.season.tab], SEASON_FORMULA_HEADERS)
        ranges.append(FormulaRange(cfg.season.tab, cols, SEASON_FIRST_ROW, SEASON_LAST_ROW))
    if DKSALCLEAN_TAB in headers_by_tab:
        cols = _columns_from_header(headers_by_tab[DKSALCLEAN_TAB], None)
        ranges.append(FormulaRange(DKSALCLEAN_TAB, cols, hub_first_row, hub_last_row, clear_tail=True))
    if PLAYER_POOL_RAW_TAB in headers_by_tab:
        # The zone-label columns (GAME, CEIL, MOVE, WX, USAGE) are header-only by design.
        cols = _columns_from_header(headers_by_tab[PLAYER_POOL_RAW_TAB], None, skip=ZONE_LABELS)
        ranges.append(
            FormulaRange(
                PLAYER_POOL_RAW_TAB, cols, hub_first_row, hub_last_row, clear_tail=True, same_row_only=False
            )
        )
    return ranges


def results_last_row(client, cfg: Config) -> int:  # noqa: ANN001
    """Results' blank formula row under Week 18, found by the week labels (`results_rows.span`)."""
    from dfs.results_rows import span  # results_rows imports this module

    try:
        return span(client, cfg.results).last_row
    except Exception:  # noqa: BLE001 - a doctor check never fails on reading the labels: config's range
        return cfg.results.last_row


def _grid_cell(grid: list[list], row_offset: int, col: int) -> str:
    if row_offset >= len(grid):
        return ""
    row = grid[row_offset]
    return row[col] if col < len(row) and isinstance(row[col], str) else ""


def _empty(grid: list[list], row_offset: int, col: int) -> bool:
    row = grid[row_offset] if row_offset < len(grid) else []
    return col >= len(row) or row[col] is None or str(row[col]).strip() == ""


def cleared_by_hand(grid: list[list], spec: FormulaRange, col: int, row: int) -> bool:
    """An empty `Cash Results` cell on a week with Cash Pts but no Cash Line: Sam cleared it (Weeks 15 and
    16), and the formula would show nothing there anyway. Left empty, never refilled; once the week has a
    Cash Line it is a missing formula like any other."""
    if spec.columns.get(col) != CASH_RESULTS_HEADER or spec.cash_points is None or spec.cash_line is None:
        return False
    at = row - spec.first_row
    return (
        _empty(grid, at, col) and _empty(grid, at, spec.cash_line) and not _empty(grid, at, spec.cash_points)
    )


def cleared_rows(client, spec: FormulaRange) -> list[int]:  # noqa: ANN001
    """The rows whose `Cash Results` cell Sam cleared (`cleared_by_hand`)."""
    if not spec.columns:
        return []
    grid = read_range_grid(client, spec)
    rows = range(spec.first_row, spec.last_row + 1)
    return [r for r in rows if any(cleared_by_hand(grid, spec, c, r) for c in spec.columns)]


def _cash_results_formula(formula: str, spec: FormulaRange, row: int) -> str:
    """A `Cash Results` formula as it should read on `row`: a tie cashes, and no Cash Line shows nothing."""
    formula = count_ties_as_cashed(formula)
    if spec.cash_points is None or spec.cash_line is None:
        return formula
    return blank_without_a_line(formula, column_letter(spec.cash_points), column_letter(spec.cash_line), row)


def read_range_grid(client, spec: FormulaRange) -> list[list]:
    """Formula text for the whole span of `spec`, columns A..last checked column."""
    last_col = column_letter(max(spec.columns)) if spec.columns else "A"
    return client.read_formula(spec.tab, f"A{spec.first_row}:{last_col}{spec.last_row}")


def find_gaps(client, spec: FormulaRange) -> list[FormulaGap]:
    if not spec.columns:
        return []
    grid = read_range_grid(client, spec)
    gaps: list[FormulaGap] = []
    for col, header in sorted(spec.columns.items()):
        missing: list[int] = []
        wrong: list[int] = []
        unguarded: list[int] = []
        strict: list[int] = []
        no_line: list[int] = []
        for r in range(spec.first_row, spec.last_row + 1):
            cell = _grid_cell(grid, r - spec.first_row, col)
            if not cell.startswith("="):
                if not cleared_by_hand(grid, spec, col, r):
                    missing.append(r)
            elif spec.same_row_only and referenced_rows(cell) - {r}:
                wrong.append(r)
            elif spec.guarded and is_unguarded(cell):
                unguarded.append(r)
            elif header == CASH_RESULTS_HEADER and is_strict_tie_formula(cell):
                strict.append(r)
            elif header == CASH_RESULTS_HEADER and _cash_results_formula(cell, spec, r) != cell:
                no_line.append(r)
        letter = column_letter(col)
        if missing:
            gaps.append(FormulaGap(spec.tab, letter, header, tuple(missing), "missing"))
        if wrong:
            gaps.append(FormulaGap(spec.tab, letter, header, tuple(wrong), "wrong-row"))
        if unguarded:
            gaps.append(FormulaGap(spec.tab, letter, header, tuple(unguarded), "unguarded"))
        if strict:
            gaps.append(FormulaGap(spec.tab, letter, header, tuple(strict), "strict-tie"))
        if no_line:
            gaps.append(FormulaGap(spec.tab, letter, header, tuple(no_line), "blank-line"))
    return gaps


def _runs(rows: tuple[int, ...] | list[int]) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    for r in sorted(rows):
        if runs and r == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], r)
        else:
            runs.append((r, r))
    return runs


def describe_gap(gap: FormulaGap) -> str:
    spans = ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in _runs(gap.rows))
    what = {
        "missing": "have no formula",
        "wrong-row": "hold a formula pointing at another row",
        "unguarded": "divide with no empty-state guard (`dfs setup repair-formula-ranges`)",
        "strict-tie": "count a tie at the cash line as a miss (DK pays ties; "
        "`dfs setup repair-formula-ranges`)",
        "blank-line": "say TRUE on a week with no Cash Line (`dfs setup results-layout --write`)",
    }[gap.kind]
    return f"{gap.tab!r} column {gap.column} ({gap.header}): row(s) {spans} {what}"


def repair_formula_ranges(client, cfg: Config, headers_by_tab: dict[str, list[str]]) -> list[str]:
    """Rewrite every gap from the nearest healthy row above it (below it if none), then
    clear stale formulas past the last row on the hub tabs. Returns one report line per
    action. Rewrites only cells `find_gaps` flagged; healthy cells are never touched."""
    report: list[str] = []
    for spec in formula_ranges(cfg, headers_by_tab, client):
        gaps = find_gaps(client, spec)
        if gaps:
            grid = read_range_grid(client, spec)
            by_col: dict[str, set[int]] = {}
            index_of = {column_letter(c): c for c in spec.columns}
            for gap in gaps:
                if gap.kind == "unguarded":
                    # Keep the row's own formula, just add the guard.
                    col = index_of[gap.column]
                    for a, b in _runs(gap.rows):
                        rows = [
                            [guard_formula(_grid_cell(grid, r - spec.first_row, col))]
                            for r in range(a, b + 1)
                        ]
                        client.update_range(spec.tab, f"{gap.column}{a}:{gap.column}{b}", rows)
                        report.append(
                            f"{spec.tab}!{gap.column}{a}:{gap.column}{b} guarded, e.g. {rows[0][0]}"
                        )
                    continue
                if gap.kind in ("strict-tie", "blank-line"):
                    col = index_of[gap.column]
                    for a, b in _runs(gap.rows):
                        rows = [
                            [_cash_results_formula(_grid_cell(grid, r - spec.first_row, col), spec, r)]
                            for r in range(a, b + 1)
                        ]
                        span = f"{spec.tab}!{gap.column}{a}:{gap.column}{b}"
                        client.update_range(spec.tab, f"{gap.column}{a}:{gap.column}{b}", rows)
                        what = (
                            "ties count as cashed" if gap.kind == "strict-tie" else "blank with no Cash Line"
                        )
                        report.append(f"{span} {what}, e.g. {rows[0][0]}")
                    continue
                by_col.setdefault(gap.column, set()).update(gap.rows)
            for letter, bad_rows in sorted(by_col.items()):
                col = index_of[letter]
                good = [
                    r
                    for r in range(spec.first_row, spec.last_row + 1)
                    if r not in bad_rows and _grid_cell(grid, r - spec.first_row, col).startswith("=")
                ]
                if not good:
                    report.append(f"{spec.tab}!{letter}: no healthy row to copy a pattern from -- skipped")
                    continue
                for a, b in _runs(bad_rows):
                    pattern_row = max((r for r in good if r < a), default=min(good))
                    pattern = _grid_cell(grid, pattern_row - spec.first_row, col)
                    rows = [[shift_rows(pattern, pattern_row, r)] for r in range(a, b + 1)]
                    if spec.guarded:
                        rows = [[guard_formula(row[0])] for row in rows]
                    if spec.columns[col] == CASH_RESULTS_HEADER:
                        rows = [[_cash_results_formula(row[0], spec, a + i)] for i, row in enumerate(rows)]
                    client.update_range(spec.tab, f"{letter}{a}:{letter}{b}", rows)
                    report.append(f"{spec.tab}!{letter}{a}:{letter}{b} rewritten from row {pattern_row}")
        if spec.clear_tail:
            report.extend(_clear_stale_tail(client, spec))
    return report


def _clear_stale_tail(client, spec: FormulaRange) -> list[str]:
    """Formulas below `last_row` in the checked columns: stale, clear them -- but only
    cells that hold a formula; a typed value there is left alone and reported."""
    first = spec.last_row + 1
    last_col = column_letter(max(spec.columns))
    tail = client.read_formula(spec.tab, f"A{first}:{last_col}{client.row_count(spec.tab)}")
    to_clear: dict[int, list[int]] = {}
    left_alone: list[str] = []
    for offset, row in enumerate(tail):
        for col in spec.columns:
            cell = row[col] if col < len(row) else ""
            if cell == "" or cell is None:
                continue
            if isinstance(cell, str) and cell.startswith("="):
                to_clear.setdefault(col, []).append(first + offset)
            else:
                left_alone.append(f"{column_letter(col)}{first + offset}")
    out: list[str] = []
    for col, rows in sorted(to_clear.items()):
        ranges = [f"{column_letter(col)}{a}:{column_letter(col)}{b}" for a, b in _runs(rows)]
        client.clear_ranges(spec.tab, ranges)
        out.append(f"{spec.tab}!{column_letter(col)}: cleared stale formulas at {', '.join(ranges)}")
    if left_alone:
        out.append(
            f"{spec.tab}: typed values past row {spec.last_row} left alone: {', '.join(left_alone[:10])}"
        )
    return out
