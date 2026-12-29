"""Sheet I/O for the season-log carry (`week_carry`): `dfs week carry`, `dfs setup results-layout` and `dfs
week new`'s preflight. Reads Results and Season by label and header, writes only the target, and reads back.

Results' week labels have no other writer: `dfs week new` used to copy column A from the outgoing sheet, so a
template whose labels were gone looked fine until the first carry that matched rows by label (Week 13, after
the "12 Thu" row). `repair_results_layout` puts weeks 1-18 back on a tab whose column A is blank, and the
per-row formulas (`Cash Results`, `H2H %`) where any is missing (`sheet_formula_ranges`).
"""

from __future__ import annotations

from dataclasses import dataclass

from dfs import results_rows, slate_chain, week_carry
from dfs.config import Config
from dfs.nfl_calendar import MAX_WEEK
from dfs.season_edits import HEADERS as SEASON_VALUE_HEADERS
from dfs.season_edits import same
from dfs.sheet_formula_ranges import (
    CASH_LINE_HEADER,
    CASH_POINTS_HEADER,
    CASH_RESULTS_HEADER,
    RESULTS_FORMULA_HEADERS,
    cleared_rows,
    describe_gap,
    find_gaps,
    formula_ranges,
    repair_formula_ranges,
)
from dfs.sheet_season_view import HEADER as SEASON_HEADER
from dfs.sheet_season_view import OTHER_NET_HEADER, OTHER_RISKED_HEADER, insert_slate_row
from dfs.sheets import column_letter

RESULTS_WEEK_HEADER = "Week"
SPAN = MAX_WEEK + results_rows.LABEL_SPARE  # rows read under the first data row: 18 weeks and the slate rows
_OPTIONAL_SEASON = (OTHER_NET_HEADER, OTHER_RISKED_HEADER)  # older Season tabs have no Other columns


@dataclass
class TabRead:
    tab: str
    header: list[str]
    rows: list[list]  # from first_row down, unformatted

    @property
    def cols(self) -> dict[str, int]:
        return {str(h).strip(): i for i, h in enumerate(self.header) if str(h).strip()}


def _read(client, tab: str, header_row: int, first_row: int, width: int | None = None) -> TabRead | None:  # noqa: ANN001
    if not client.tab_exists(tab):
        return None
    head = client.read_range(tab, f"A{header_row}:{column_letter((width or 26) - 1)}{header_row}")
    header = [str(h).strip() for h in (head[0] if head else [])]
    if width:
        header = header[:width]
    last = column_letter(max(len(header), 1) - 1)
    rows = client.read_range_unformatted(tab, f"A{first_row}:{last}{first_row + SPAN - 1}")
    return TabRead(tab, header, [list(r) for r in rows])


def read_results(client, cfg: Config) -> TabRead | None:  # noqa: ANN001
    return _read(client, cfg.results.tab, cfg.results.header_row, cfg.results.first_row)


def read_season(client, cfg: Config) -> TabRead | None:  # noqa: ANN001
    return _read(
        client, cfg.season.tab, cfg.season.header_row, cfg.season.first_row, width=len(SEASON_HEADER)
    )


def results_value_names(source: TabRead, target: TabRead) -> list[str]:
    """Results' typed columns by header (every named column but Week and the two formula columns), which
    must all be on the target too (the team-colour names are carried by `week new` before this)."""
    names = [h for h in source.header if h and h != RESULTS_WEEK_HEADER and h not in RESULTS_FORMULA_HEADERS]
    missing = [h for h in names if h not in target.cols]
    if missing:
        raise week_carry.CarryError(
            f"{target.tab}: the target has no column(s) {missing} that the source has -- nothing written"
        )
    return names


def season_value_names(source: TabRead, target: TabRead) -> list[str]:
    """Season's money and count columns (the ones the tool writes, `season_edits.HEADERS`), by header; Other
    Net / Other Risked only where both sheets have them."""
    names = []
    for name in SEASON_VALUE_HEADERS.values():
        on_both = name in source.cols and name in target.cols
        if not on_both and name not in _OPTIONAL_SEASON:
            raise week_carry.CarryError(f"{target.tab}: {name!r} is not on both sheets -- nothing written")
        if on_both:
            names.append(name)
    return names


def plan_results(source: TabRead, target: TabRead, cfg: Config) -> week_carry.TabPlan:
    return week_carry.plan_tab(
        cfg.results.tab,
        source=source.rows,
        target=target.rows,
        source_cols=source.cols,
        target_cols=target.cols,
        value_names=results_value_names(source, target),
        first_row=cfg.results.first_row,
        fill_main_labels=True,
    )


def plan_season(source: TabRead, target: TabRead, cfg: Config) -> week_carry.TabPlan:
    return week_carry.plan_tab(
        cfg.season.tab,
        source=source.rows,
        target=target.rows,
        source_cols=source.cols,
        target_cols=target.cols,
        value_names=season_value_names(source, target),
        first_row=cfg.season.first_row,
    )


def _write_values(client, tab: str, target: TabRead, plan: week_carry.TabPlan) -> None:  # noqa: ANN001
    cols = target.cols
    client.update_ranges(tab, {f"{column_letter(cols[w.column])}{w.row}": [[w.value]] for w in plan.writes})


def _fill_labels(client, tab: str, plan: week_carry.TabPlan) -> None:  # noqa: ANN001
    if not plan.fill_labels:
        return
    first, last = plan.fill_labels[0][0], plan.fill_labels[-1][0]
    client.update_ranges(tab, {f"A{first}:A{last}": [[int(label)] for _, label in plan.fill_labels]})


def apply_results(source_client, target_client, cfg: Config) -> list[str]:  # noqa: ANN001
    """Carry Results into the target: labels (a blank column A), slate rows, then the typed values. Each
    step re-reads the target first; a slate row lands where the plan said or the carry stops."""
    rc = cfg.results
    source = read_results(source_client, cfg)
    target = read_results(target_client, cfg)
    plan = plan_results(source, target, cfg)
    done = []
    _fill_labels(target_client, rc.tab, plan)
    if plan.fill_labels:
        done.append(f"{rc.tab}: week labels 1-{len(plan.fill_labels)} written")
    for label, at in plan.inserts:
        week, key = slate_chain.parse_label(label)
        row, lines = results_rows.ensure_row(target_client, rc, week, key)
        if row != at:
            raise week_carry.CarryError(
                f"{rc.tab}: {label!r} went in at row {row}, not {at} -- stopped there"
            )
        done += lines
    target = read_results(target_client, cfg)
    plan = plan_results(source, target, cfg)
    if plan.inserts or plan.fill_labels:
        raise week_carry.CarryError(f"{rc.tab}: the rows still differ after the inserts -- no values written")
    _write_values(target_client, rc.tab, target, plan)
    done.append(f"{rc.tab}: {len(plan.writes)} cell(s) written, {len(plan.kept)} kept")
    return done


def apply_season(source_client, target_client, cfg: Config) -> list[str]:  # noqa: ANN001
    """Carry Season into the target: slate rows (`sheet_season_view.insert_slate_row`), then the values."""
    sc = cfg.season
    source = read_season(source_client, cfg)
    target = read_season(target_client, cfg)
    plan = plan_season(source, target, cfg)
    done = []
    for label, at in plan.inserts:
        row, lines = insert_slate_row(target_client, sc.tab, label, sc.first_row)
        if row != at:
            raise week_carry.CarryError(
                f"{sc.tab}: {label!r} went in at row {row}, not {at} -- stopped there"
            )
        done += lines
    target = read_season(target_client, cfg)
    plan = plan_season(source, target, cfg)
    if plan.inserts:
        raise week_carry.CarryError(f"{sc.tab}: the rows still differ after the inserts -- no values written")
    _write_values(target_client, sc.tab, target, plan)
    done.append(f"{sc.tab}: {len(plan.writes)} cell(s) written, {len(plan.kept)} kept")
    return done


def side_by_side(source: TabRead, target: TabRead, names: list[str]) -> list[str]:
    """Each target row next to the source's row of the same label, for the read-back: `=` where every
    carried cell agrees, else the cells that differ."""
    src = {}
    for r in source.rows:
        label = week_carry.canonical(r[0] if r else "")
        if label is None:
            break
        src.setdefault(label, r)
    lines = []
    for r in target.rows:
        label = week_carry.canonical(r[0] if r else "")
        if label is None:
            break
        s = src.get(label)
        if s is None:
            lines.append(f"  {label:>7}: not on the source")
            continue
        diffs = []
        for name in names:
            a = s[source.cols[name]] if source.cols[name] < len(s) else ""
            b = r[target.cols[name]] if target.cols[name] < len(r) else ""
            if not same(a, b):
                diffs.append(f"{name} source {a!r} / here {b!r}")
        lines.append(f"  {label:>7}: " + ("; ".join(diffs) if diffs else "same"))
    return lines


# --- the Results layout on its own (template first, then a new copy) ------------------------------------


def results_formula_gaps(
    client,  # noqa: ANN001
    cfg: Config,
    header: list[str],
    kinds: tuple[str, ...] = ("missing",),
) -> list[str]:
    """The Results formula-column gaps of these `kinds` (`sheet_formula_ranges`), as `dfs doctor` words
    them. `dfs week new`'s preflight stops only on a missing formula."""
    lines = []
    for spec in formula_ranges(cfg, {cfg.results.tab: header}, client):
        if spec.tab != cfg.results.tab:
            continue
        if not spec.columns:
            lines.append(f"{spec.tab!r}: no {' / '.join(RESULTS_FORMULA_HEADERS)} column in its header row")
            continue
        lines += [describe_gap(g) for g in find_gaps(client, spec) if g.kind in kinds]
    return lines


def results_layout_plan(client, cfg: Config) -> tuple[list[tuple[int, str]], list[str], list[str]]:  # noqa: ANN001
    """What `dfs setup results-layout` would do: `(labels to write, formula gaps, problems it will not fix)`.
    Labels are written only into a blank column A; any other label problem is reported, never guessed at."""
    found = read_results(client, cfg)
    if found is None:
        return [], [], [f"{cfg.results.tab}: no such tab"]
    column_a = [r[0] if r else "" for r in found.rows]
    labels: list[tuple[int, str]] = []
    problems: list[str] = []
    if not week_carry.label_run(column_a):
        slots = (column_a + [""] * MAX_WEEK)[:MAX_WEEK]
        if any(str(c).strip() for c in slots):
            problems.append(
                f"{cfg.results.tab}: column A is not blank where weeks 1-{MAX_WEEK} go -- left alone"
            )
        else:
            labels = [(cfg.results.first_row + i, str(w)) for i, w in enumerate(week_carry.MAIN_WEEKS)]
    else:
        problems += week_carry.layout_problems(column_a, cfg.results.first_row, tab=cfg.results.tab)
    gaps = results_formula_gaps(client, cfg, found.header, LAYOUT_KINDS)
    return labels, gaps, problems


LAYOUT_KINDS = ("missing", "wrong-row", "unguarded", "strict-tie", "blank-line")  # what the repair rewrites


def cash_results_read_back(client, cfg: Config) -> list[str]:  # noqa: ANN001
    """What `Cash Results` shows now on every week with Cash Pts, next to its Cash Line, by header; and the
    cells Sam cleared by hand, which stay empty."""
    found = read_results(client, cfg)
    if found is None or not {CASH_POINTS_HEADER, CASH_LINE_HEADER, CASH_RESULTS_HEADER} <= set(found.cols):
        return []
    at = [found.cols[h] for h in (CASH_POINTS_HEADER, CASH_LINE_HEADER, CASH_RESULTS_HEADER)]
    cleared = {
        r
        for s in formula_ranges(cfg, {cfg.results.tab: found.header}, client)
        for r in cleared_rows(client, s)
    }
    lines = []
    for i, row in enumerate(found.rows):
        label = week_carry.canonical(row[0] if row else "")
        points, line, result = (row[c] if c < len(row) else "" for c in at)
        if label is None or str(points).strip() == "":
            continue
        shown = "blank" if str(result).strip() == "" else str(result).upper()
        note = " (cleared by hand: left empty)" if cfg.results.first_row + i in cleared else ""
        lines.append(f"  Week {label}: Cash Pts {points}, Cash Line {line or 'blank'} -> {shown}{note}")
    return lines


def repair_results_layout(client, cfg: Config) -> list[str]:  # noqa: ANN001
    """Write what `results_layout_plan` found (labels, then the formula gaps, Results only) and
    read back. Idempotent: on a good tab it writes nothing."""
    labels, gaps, _ = results_layout_plan(client, cfg)
    done = []
    if labels:
        client.update_ranges(
            cfg.results.tab, {f"A{labels[0][0]}:A{labels[-1][0]}": [[int(x)] for _, x in labels]}
        )
        done.append(
            f"{cfg.results.tab}: week labels 1-{len(labels)} written to A{labels[0][0]}:A{labels[-1][0]}"
        )
    if gaps:
        header = read_results(client, cfg).header
        done += repair_formula_ranges(client, cfg, {cfg.results.tab: header})
    after_labels, after_gaps, after_problems = results_layout_plan(client, cfg)
    if after_labels or after_gaps or after_problems:
        done.append(
            f"{cfg.results.tab}: read back NOT clean: {after_gaps + after_problems or 'labels still missing'}"
        )
    else:
        done.append(
            f"{cfg.results.tab}: read back clean (weeks 1-{MAX_WEEK} labelled, formulas on every row)"
        )
    return done


def preflight(source_client, target_client, cfg: Config, *, season_client=None) -> list[str]:  # noqa: ANN001
    """`dfs week new`'s check before any write (see `week_carry.preflight_problems`). `season_client` is the
    sheet Season comes from when it is not `source_client` (the slate before by date)."""
    rs, rt = read_results(source_client, cfg), read_results(target_client, cfg)
    ss, st = read_season(season_client or source_client, cfg), read_season(target_client, cfg)
    gaps = results_formula_gaps(target_client, cfg, rt.header) if rt is not None and rs is not None else []
    return week_carry.preflight_problems(
        results_source=rs.rows if rs else None,
        results_target=rt.rows if rt else None,
        season_source=ss.rows if ss else None,
        season_target=st.rows if st else None,
        results_formula_gaps=gaps,
        results_first_row=cfg.results.first_row,
        season_first_row=cfg.season.first_row,
    )
