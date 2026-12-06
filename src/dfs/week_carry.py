"""The season logs a new week's sheet carries (Results and Season), planned by label: `dfs week carry` and
`dfs week new`'s preflight. Pure: grids in, a plan out; `sheet_week_carry` reads and writes.

Both tabs hold one row per slate, labelled in column A ("1" .. "18", and "12 Thu" for a secondary slate,
`slate_chain.parse_label`), in date order from the tab's first data row. A carry makes the target's rows the
source's (a slate row the target lacks is inserted in date order) and then copies the typed cells by label,
never by position:

- a cell that already holds the source's value is left alone, so a second run writes nothing;
- a blank target cell takes the source's value;
- a target cell that holds something else is **kept** and reported (Sam's hand edits always win);
- a blank source cell never blanks the target.

Columns are found by header name on each sheet (`value_names`); formula columns are never in that list. A
source label seen twice (Week 12's stray second "18") is copied once, from its first row, and reported.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from dfs import slate, slate_chain
from dfs.nfl_calendar import MAX_WEEK
from dfs.season_edits import same

MAIN_WEEKS = tuple(range(1, MAX_WEEK + 1))


class CarryError(Exception):
    """A tab cannot be carried safely as it stands (nothing is written)."""


def canonical(cell: object) -> str | None:
    """A column-A label in its one spelling ("12", "12 Thu"), or None when the cell is not a label."""
    parsed = slate_chain.parse_label(cell)
    return None if parsed is None else slate_chain.season_label(*parsed)


def label_run(column_a: list[object]) -> list[str]:
    """The labels from the first data row down to the first cell that is not one."""
    out = []
    for cell in column_a:
        label = canonical(cell)
        if label is None:
            break
        out.append(label)
    return out


def _blank(value: object) -> bool:
    return value is None or str(value).strip() == ""


def _cell(row: list, i: int | None) -> object:
    return row[i] if i is not None and i < len(row) else ""


RESULTS_FIX = "`dfs setup results-layout --write` puts weeks 1-18 back"


def layout_problems(column_a: list[object], first_row: int, *, tab: str, fix: str = "") -> list[str]:
    """What is wrong with a tab's week labels (column A from `first_row` down): none at all, a main week
    missing or seen twice, labels out of date order, or a label under the run (a row cut off from it)."""
    run = label_run(column_a)
    if not run:
        how = f" -- {fix}" if fix else ""
        return [
            f"{tab}: no Week labels in A{first_row} and down (the carry and every writer find rows by "
            f"them){how}"
        ]
    problems = []
    mains = [slate_chain.parse_label(x)[0] for x in run if slate_chain.parse_label(x)[1] == slate.MAIN]
    missing = [w for w in MAIN_WEEKS if w not in mains]
    if missing:
        problems.append(f"{tab}: no row for week(s) {', '.join(map(str, missing))}")
    seen: set[str] = set()
    twice = []
    for label in run:
        if label in seen:
            twice.append(label)
        seen.add(label)
    if twice:
        problems.append(f"{tab}: label(s) {', '.join(repr(x) for x in twice)} on more than one row")
    positions = [slate_chain.label_position(x) for x in run]
    if positions != sorted(positions):
        problems.append(f"{tab}: the week labels are not in date order")
    stray = [
        f"A{first_row + i}"
        for i, cell in enumerate(column_a[len(run) :], start=len(run))
        if canonical(cell) is not None
    ]
    if stray:
        problems.append(f"{tab}: label(s) under the week rows, cut off from them: {', '.join(stray[:5])}")
    return problems


@dataclass(frozen=True)
class Write:
    label: str
    row: int
    column: str  # header name
    value: object
    before: object


@dataclass(frozen=True)
class Kept:
    label: str
    column: str
    yours: object
    source: object

    def line(self) -> str:
        return (
            f"{self.label} {self.column}: yours {self.yours!r}, the source says {self.source!r} (kept yours)"
        )


@dataclass
class TabPlan:
    tab: str
    fill_labels: list[tuple[int, str]] = field(default_factory=list)  # (row, label) into a blank column A
    inserts: list[tuple[str, int]] = field(default_factory=list)  # (label, row), in the order they go in
    writes: list[Write] = field(default_factory=list)
    kept: list[Kept] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    final: list[tuple[int, str]] = field(default_factory=list)  # (row, label) once the plan is applied

    @property
    def empty(self) -> bool:
        return not (self.fill_labels or self.inserts or self.writes)


def plan_tab(
    tab: str,
    *,
    source: list[list],
    target: list[list],
    source_cols: dict[str, int],
    target_cols: dict[str, int],
    value_names: list[str],
    first_row: int,
    fill_main_labels: bool = False,
) -> TabPlan:
    """The carry of one tab. `source`/`target` are the rows from `first_row` down (column A first,
    unformatted); `*_cols` map a header name to its 0-based column on that sheet. With `fill_main_labels` a
    target with no labels at all gets weeks 1-18 first (Results on a copy of a template that lost them).
    Raises CarryError when the target's rows cannot be matched to the source's."""
    plan = TabPlan(tab)
    src_labels = label_run([r[0] if r else "" for r in source])
    if not src_labels:
        raise CarryError(f"{tab}: the source sheet has no Week labels -- nothing to carry from")
    src: dict[str, list] = {}
    for i, label in enumerate(src_labels):
        if label in src:
            plan.notes.append(
                f"{tab}: the source has {label!r} twice (rows {first_row + src_labels.index(label)}"
                f" and {first_row + i}): copied from the first, the second left behind"
            )
            continue
        src[label] = source[i]

    dst_column_a = [r[0] if r else "" for r in target]
    dst_labels = label_run(dst_column_a)
    if not dst_labels:
        if not fill_main_labels:
            raise CarryError(f"{tab}: the target has no Week labels -- nothing matched, nothing written")
        slots = (dst_column_a + [""] * len(MAIN_WEEKS))[: len(MAIN_WEEKS)]
        if any(not _blank(c) for c in slots):
            raise CarryError(
                f"{tab}: the target's column A is not blank where weeks 1-{MAX_WEEK} go "
                f"(A{first_row}:A{first_row + len(MAIN_WEEKS) - 1}) -- nothing written"
            )
        plan.fill_labels = [(first_row + i, str(w)) for i, w in enumerate(MAIN_WEEKS)]
        dst_labels = [str(w) for w in MAIN_WEEKS]
    problems = layout_problems(dst_labels, first_row, tab=tab)
    if problems:
        raise CarryError("; ".join(problems) + " -- nothing written")

    records: list[tuple[str, list]] = [
        (label, target[i] if i < len(target) else []) for i, label in enumerate(dst_labels)
    ]
    for label in src_labels:
        if label in {x for x, _ in records}:
            continue
        parsed = slate_chain.parse_label(label)
        if parsed[1] == slate.MAIN:
            raise CarryError(f"{tab}: the target has no row for week {label} -- nothing written")
        position = slate_chain.label_position(label)
        at = next(
            (i for i, (x, _) in enumerate(records) if slate_chain.label_position(x) > position), len(records)
        )
        records.insert(at, (label, []))
        plan.inserts.append((label, first_row + at))

    for i, (label, row) in enumerate(records):
        plan.final.append((first_row + i, label))
        src_row = src.get(label)
        if src_row is None:
            continue
        for name in value_names:
            value = _cell(src_row, source_cols.get(name))
            current = _cell(row, target_cols.get(name))
            if same(value, current) or _blank(value):
                continue
            if _blank(current):
                plan.writes.append(Write(label, first_row + i, name, value, current))
            else:
                plan.kept.append(Kept(label, name, current, value))
    return plan


def describe(plan: TabPlan) -> list[str]:
    """The plan as lines for the terminal: labels, inserts, then the values by row."""
    lines = [f"{plan.tab}:"]
    if plan.fill_labels:
        first, last = plan.fill_labels[0][0], plan.fill_labels[-1][0]
        lines.append(f"  week labels 1-{len(plan.fill_labels)} into A{first}:A{last} (the column is blank)")
    for label, row in plan.inserts:
        lines.append(f"  insert row {row} for {label!r} (date order; formulas from the row above)")
    by_row: dict[tuple[int, str], list[Write]] = {}
    for w in plan.writes:
        by_row.setdefault((w.row, w.label), []).append(w)
    for (row, label), writes in sorted(by_row.items()):
        cells = ", ".join(f"{w.column} {w.value!r}" for w in writes)
        lines.append(f"  row {row} ({label}): {cells}")
    for k in plan.kept:
        lines.append(f"  kept: {k.line()}")
    for note in plan.notes:
        lines.append(f"  note: {note}")
    if plan.empty:
        lines.append("  nothing to write: the target already matches the source")
    return lines


def preflight_problems(
    *,
    results_source: list[list] | None,
    results_target: list[list] | None,
    season_source: list[list] | None,
    season_target: list[list] | None,
    results_formula_gaps: list[str],
    results_first_row: int,
    season_first_row: int,
) -> list[str]:
    """`dfs week new`'s check before anything is written: on the new copy, the Results labels exist and
    hold the source's main weeks, its formula columns are whole (`results_formula_gaps`, the
    `sheet_formula_ranges` gaps), and the Season labels exist; on the source, both tabs have labels. A tab
    the source does not have (None) is not carried, so not checked."""
    out: list[str] = []
    if results_source is not None:
        src = label_run([r[0] if r else "" for r in results_source])
        if not src:
            out.append("Results: the current sheet has no Week labels to carry")
        if results_target is None:
            out.append("Results: the new sheet has no Results tab")
        else:
            col_a = [r[0] if r else "" for r in results_target]
            out += layout_problems(col_a, results_first_row, tab="Results (new sheet)", fix=RESULTS_FIX)
            dst = label_run(col_a)
            src_main = [x for x in src if slate_chain.parse_label(x)[1] == slate.MAIN]
            dst_main = [x for x in dst if slate_chain.parse_label(x)[1] == slate.MAIN]
            if dst and sorted(set(src_main), key=int) != sorted(set(dst_main), key=int):
                out.append("Results: the new sheet's week rows are not the current sheet's")
        out += results_formula_gaps
    if season_source is not None:
        if not label_run([r[0] if r else "" for r in season_source]):
            out.append("Season: the current sheet has no Week labels to carry")
        if season_target is None:
            out.append("Season: the new sheet has no Season tab")
        else:
            out += layout_problems(
                [r[0] if r else "" for r in season_target], season_first_row, tab="Season (new sheet)"
            )
    return out
