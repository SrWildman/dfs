"""The season-log carry by label (`week_carry`, `sheet_week_carry`, `dfs week carry`, `dfs setup
results-layout`, `dfs week new`'s preflight): Week 13's sheet came up with a Results tab whose week labels
were gone, so the "12 Thu" carry stopped halfway (Dec 2). These run it against in-memory sheets."""

from __future__ import annotations

import inspect
import re

import pytest
import typer

from dfs import cli, week_carry
from dfs.config import Config
from dfs.sheet_season_view import build_season_grid, chart_data_grid
from dfs.sheet_week_carry import (
    apply_results,
    apply_season,
    plan_results,
    plan_season,
    preflight,
    read_results,
    read_season,
    repair_results_layout,
    results_layout_plan,
)
from dfs.sheets import column_index, column_letter

RESULTS_HEADER = ("Week", "Cash Pts", "Cash Line", "Cash Results", "H2H Entered", "H2H Win", "H2H %")
COLOURS = ("Red/Orange", "Blue/Green", "Black/White/Purple")
_REF = re.compile(r"(\$?)([A-Z]+)(\$?)(\d+)")


class Sheet:
    """One spreadsheet as A1 cells per tab: Results as the template has it (weeks 1-18 in rows 2-19, a blank
    formula row, the averages at 23) and Season as `build_season_grid` makes it. A row insert shifts every
    reference at or below it, as Sheets does."""

    def __init__(self, title: str, *, labels: bool = True):
        self.title = title
        self.cells: dict[str, dict[str, object]] = {"Results": {}, "Season": {}, "Bankroll": {}}
        self.writes: list[tuple[str, str]] = []
        self.inserted: list[tuple[str, int]] = []
        for r, row in enumerate(build_season_grid(), start=1):
            for c, v in enumerate(row):
                if v != "":
                    self.cells["Season"][f"{column_letter(c)}{r}"] = v
        for r, row in enumerate(chart_data_grid(), start=1):
            for c, v in enumerate(row):
                self.cells["Season"][f"{column_letter(column_index('T') + c)}{r}"] = v
        for c, name in zip("RS", ("Other Net", "Other Risked"), strict=True):
            self.cells["Season"][f"{c}1"] = name
        res = self.cells["Results"]
        for c, name in zip("ABCDEFGHIJ", RESULTS_HEADER + COLOURS, strict=True):
            res[f"{c}1"] = name
        for r in range(2, 21):
            if r <= 19 and labels:
                res[f"A{r}"] = r - 1
            res[f"D{r}"] = f'=IF(B{r}, IF(C{r}="", "", B{r}>=C{r}), "")'
            res[f"G{r}"] = f'=IF(E{r}="","",IFERROR(F{r}/E{r},""))'
        res["B23"] = '=IF(COUNT(B2:B20)=0,"",AVERAGE(B2:B20))'
        res["E23"] = "=SUM(E2:E22)"

    def describe(self):
        return self.title, f"https://example/{self.title}"

    def tab_exists(self, tab):
        return tab in self.cells

    @staticmethod
    def _bounds(a1):
        m = re.fullmatch(r"([A-Z]+)(\d+)(?::([A-Z]+)?(\d+))?", a1)  # "A1:1" is the whole row
        c1, r1 = column_index(m.group(1)), int(m.group(2))
        if m.group(4) is None:
            return c1, r1, c1, r1
        return c1, r1, column_index(m.group(3)) if m.group(3) else 99, int(m.group(4))

    def _read(self, tab, a1):
        c1, r1, c2, r2 = self._bounds(a1)
        cells = self.cells.get(tab, {})
        rows = [
            [cells.get(f"{column_letter(c)}{r}", "") for c in range(c1, c2 + 1)] for r in range(r1, r2 + 1)
        ]
        while rows and not any(v != "" for v in rows[-1]):
            rows.pop()
        return [r[: max((i + 1 for i, v in enumerate(r) if v != ""), default=0)] for r in rows]

    def read_range(self, tab, a1):
        return [[str(v) for v in row] for row in self._read(tab, a1)]

    read_formula = read_range

    def read_range_unformatted(self, tab, a1):
        return self._read(tab, a1)

    def update_range(self, tab, a1, rows):
        c1, r1, _, _ = self._bounds(a1)
        self.writes.append((tab, a1))
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                key = f"{column_letter(c1 + j)}{r1 + i}"
                if v == "" or v is None:
                    self.cells.setdefault(tab, {}).pop(key, None)
                else:
                    self.cells.setdefault(tab, {})[key] = v

    def update_ranges(self, tab, updates):
        for a1, rows in updates.items():
            self.update_range(tab, a1, rows)

    def insert_rows(self, tab, *, at_row, count):
        self.inserted.append((tab, at_row))

        def shift(m):
            row = int(m.group(4))
            return f"{m.group(1)}{m.group(2)}{m.group(3)}{row + count if row >= at_row else row}"

        moved = {}
        for key, v in self.cells.get(tab, {}).items():
            col, row = re.fullmatch(r"([A-Z]+)(\d+)", key).groups()
            if isinstance(v, str) and v.startswith("="):
                v = _REF.sub(shift, v)
            moved[f"{col}{int(row) + count if int(row) >= at_row else row}"] = v
        self.cells[tab] = moved

    def format_range(self, *a, **k):
        pass

    def column(self, tab, col="A", first=2, last=24):
        return [self.cells[tab].get(f"{col}{r}", "") for r in range(first, last + 1)]

    def row_of(self, tab, label):
        for r in range(2, 40):
            if week_carry.canonical(self.cells[tab].get(f"A{r}", "")) == label:
                return r
        raise KeyError(label)


CFG = Config.model_validate(
    {
        "google_sheets": {
            "sheet_id": "W13",
            "previous_sheet_id": "W12",
            "credentials_file": "c.json",
            "tab_mappings": {},
        }
    }
)


def _week_12() -> Sheet:
    """Week 12 as it is: Results and Season with weeks 1-12 and "12 Thu" filled, and the stray second "18"
    left under Results' week 18."""
    w12 = Sheet("Week 12")
    w12.insert_rows("Results", at_row=13, count=1)
    w12.cells["Results"]["A13"] = "12 Thu"
    w12.cells["Results"]["D13"] = '=IF(B13, IF(C13="", "", B13>=C13), "")'
    w12.cells["Results"]["G13"] = '=IF(E13="","",IFERROR(F13/E13,""))'
    w12.cells["Results"]["A21"] = 18  # the stray duplicate
    res = w12.cells["Results"]
    for week in range(1, 13):
        r = w12.row_of("Results", str(week))
        res.update({f"B{r}": 100.0 + week, f"C{r}": 110.0, f"E{r}": 20, f"F{r}": week, f"H{r}": 90.5})
    res.update({"E13": 0, "F13": 0})
    from dfs.sheet_season_view import insert_slate_row

    insert_slate_row(w12, "Season", "12 Thu")
    sea = w12.cells["Season"]
    for label in [str(w) for w in range(1, 12)] + ["12 Thu", "12"]:
        r = w12.row_of("Season", label)
        sea.update({f"B{r}": 10.0, f"C{r}": -5.5, f"F{r}": 200.0 + r, f"R{r}": 0})
    w12.writes.clear()
    w12.inserted.clear()
    return w12


# -- the pure plan ------------------------------------------------------------------------------------------


def test_a_blank_results_gets_its_labels_the_slate_row_and_the_values_by_label():
    w12, w13 = _week_12(), Sheet("Week 13", labels=False)
    plan = plan_results(read_results(w12, CFG), read_results(w13, CFG), CFG)
    assert plan.fill_labels[0] == (2, "1") and plan.fill_labels[-1] == (19, "18")
    assert plan.inserts == [("12 Thu", 13)]
    rows = {(w.label, w.column): (w.row, w.value) for w in plan.writes}
    assert rows[("12", "Cash Pts")] == (14, 112.0)  # week 12 sits under "12 Thu" once it is in
    assert rows[("12 Thu", "H2H Entered")] == (13, 0)
    assert not any(w.column in ("Cash Results", "H2H %") for w in plan.writes)  # formulas are never copied
    assert any("'18' twice" in n for n in plan.notes)  # Week 12's stray "18" is not carried


def test_a_cell_that_holds_something_else_is_kept_and_a_blank_source_never_blanks_one():
    w12, w13 = _week_12(), Sheet("Week 13")
    w13.cells["Results"]["B3"] = 999.0  # week 2's Cash Pts, typed by hand on the new sheet
    w13.cells["Results"]["B16"] = 150.0  # week 15 (row 16 before the insert): the source has nothing there
    plan = plan_results(read_results(w12, CFG), read_results(w13, CFG), CFG)
    assert [(k.label, k.column, k.yours) for k in plan.kept] == [("2", "Cash Pts", 999.0)]
    assert not any(w.label in ("2", "15") and w.column == "Cash Pts" for w in plan.writes)


def test_a_target_whose_rows_cannot_be_matched_is_refused():
    w12, w13 = _week_12(), Sheet("Week 13")
    w13.cells["Results"]["A5"] = 3  # week 3 twice, week 4 gone
    with pytest.raises(week_carry.CarryError, match="no row for week"):
        plan_results(read_results(w12, CFG), read_results(w13, CFG), CFG)


def test_layout_problems_name_what_is_wrong():
    assert "no Week labels" in week_carry.layout_problems(["", ""], 2, tab="Results")[0]
    run = [str(w) for w in range(1, 19)] + ["18"]
    assert any("more than one row" in p for p in week_carry.layout_problems(run, 2, tab="Results"))
    swapped = ["2", "1"] + [str(w) for w in range(3, 19)]
    assert any("date order" in p for p in week_carry.layout_problems(swapped, 2, tab="Results"))
    good = [str(w) for w in range(1, 12)] + ["12 Thu"] + [str(w) for w in range(12, 19)]
    assert week_carry.layout_problems(good, 2, tab="Results") == []


# -- applying it ------------------------------------------------------------------------------------------


def test_the_carry_writes_once_and_a_second_run_writes_nothing():
    w12, w13 = _week_12(), Sheet("Week 13", labels=False)
    apply_results(w12, w13, CFG)
    apply_season(w12, w13, CFG)
    assert w13.inserted == [("Results", 13), ("Season", 13)]  # "12 Thu" once on each tab
    expected = [str(w) for w in range(1, 12)] + ["12 Thu"] + [str(w) for w in range(12, 19)]
    assert [week_carry.canonical(v) for v in w13.column("Results", last=20)] == expected
    assert (
        w13.cells["Results"]["D13"] == '=IF(B13, IF(C13="", "", B13>=C13), "")'
    )  # the slate row has its own formulas
    assert w13.cells["Results"]["B14"] == 112.0 and w13.cells["Results"]["E13"] == 0
    assert w13.cells["Results"]["B24"].endswith("AVERAGE(B2:B21))")  # the averages grew over the new row
    assert (
        w13.cells["Season"][f"F{w13.row_of('Season', '12')}"]
        == w12.cells["Season"][f"F{w12.row_of('Season', '12')}"]
    )
    assert w12.writes == [] and w12.inserted == []  # the source is only read

    w13.writes.clear()
    w13.inserted.clear()
    apply_results(w12, w13, CFG)
    apply_season(w12, w13, CFG)
    assert w13.inserted == [] and w13.writes == []  # nothing written the second time
    plan = plan_results(read_results(w12, CFG), read_results(w13, CFG), CFG)
    assert plan.empty and plan_season(read_season(w12, CFG), read_season(w13, CFG), CFG).empty


def test_results_layout_puts_the_labels_back_once():
    template = Sheet("Template", labels=False)
    labels, gaps, problems = results_layout_plan(template, CFG)
    assert (labels[0], labels[-1], gaps, problems) == ((2, "1"), (19, "18"), [], [])
    lines = repair_results_layout(template, CFG)
    assert "read back clean" in lines[-1]
    assert [template.cells["Results"][f"A{r}"] for r in range(2, 20)] == list(range(1, 19))
    template.writes.clear()
    assert results_layout_plan(template, CFG) == ([], [], [])
    assert "read back clean" in repair_results_layout(template, CFG)[-1] and template.writes == []


def test_results_layout_puts_a_missing_formula_back_from_a_healthy_row():
    template = Sheet("Template")
    del template.cells["Results"]["G7"]
    _, gaps, _ = results_layout_plan(template, CFG)
    assert gaps and "row(s) 7" in gaps[0]
    repair_results_layout(template, CFG)
    assert template.cells["Results"]["G7"] == '=IF(E7="","",IFERROR(F7/E7,""))'


def test_results_layout_puts_the_blank_line_formula_in_and_leaves_the_cells_sam_cleared(monkeypatch, capsys):
    """Item 3: Weeks 15 and 16 (Cash Pts, no Cash Line, `Cash Results` cleared by hand) stay empty."""
    sheet = Sheet("Week 17")
    res = sheet.cells["Results"]
    for r in range(2, 21):
        res[f"D{r}"] = f'=IF(B{r}, B{r}>=C{r}, "")'
    res.update({"B15": 178.74, "C15": 163.72, "B16": 88.4, "B17": 91.2})
    del res["D16"], res["D17"]
    before = {k: v for k, v in res.items() if not k.startswith("D")}
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: CFG)
    monkeypatch.setattr(cli, "SheetsClient", lambda gs: sheet)
    cli.sheets_results_layout(sheet_id=None, write=False)
    assert sheet.writes == [] and "row(s) 2-15, 18-20" in " ".join(capsys.readouterr().out.split())
    cli.sheets_results_layout(sheet_id=None, write=True)
    out = capsys.readouterr().out
    assert "read back clean" in " ".join(out.split()) and out.count("cleared by hand: left empty") == 2
    assert "D16" not in res and "D17" not in res
    for r in (*range(2, 16), *range(18, 21)):
        assert res[f"D{r}"] == f'=IF(B{r}, IF(C{r}="", "", B{r}>=C{r}), "")'
    assert {k: v for k, v in res.items() if not k.startswith("D")} == before
    sheet.writes.clear()
    cli.sheets_results_layout(sheet_id=None, write=True)
    assert sheet.writes == []  # a second run writes nothing


def test_results_layout_leaves_a_partly_labelled_column_alone():
    template = Sheet("Template", labels=False)
    template.cells["Results"]["A5"] = "junk"
    labels, _, problems = results_layout_plan(template, CFG)
    assert labels == [] and "not blank" in problems[0]


# -- `dfs week new`'s preflight -------------------------------------------------------------------------


def test_preflight_stops_a_copy_with_no_results_labels():
    w12, w13 = _week_12(), Sheet("Copy of Template", labels=False)
    problems = preflight(w12, w13, CFG)
    assert problems and "no Week labels" in problems[0] and "results-layout" in problems[0]
    assert preflight(w12, Sheet("Copy of Template"), CFG) == []


def test_preflight_stops_a_copy_with_no_season_labels_or_formulas():
    w12, w13 = _week_12(), Sheet("Copy of Template")
    for r in range(2, 20):
        del w13.cells["Season"][f"A{r}"]
    del w13.cells["Results"]["D9"]
    problems = preflight(w12, w13, CFG)
    assert any("Season (new sheet): no Week labels" in p for p in problems)
    assert any("Cash Results" in p and "row(s) 9" in p for p in problems)


def test_week_new_runs_the_preflight_before_it_writes_anything():
    """The Dec 2 run rewrote config.toml and carried the bankroll before the Results carry failed. The
    preflight sits before the confirmation and every write."""
    source = inspect.getsource(cli.week_new)
    check = source.index("_carry_preflight_or_exit(")
    for first_write in ("_confirm_or_exit(", "set_title(", "rewrite_sheet_id(", "update_range("):
        assert check < source.index(first_write), first_write


def test_the_preflight_exit_names_the_fix(monkeypatch, capsys):
    w12, w13 = _week_12(), Sheet("Copy of Template", labels=False)
    with pytest.raises(typer.Exit):
        cli._carry_preflight_or_exit(CFG, w12, w13, "NEWID", season_client=w12)
    out = capsys.readouterr().out
    assert "dfs setup results-layout --sheet-id NEWID --write" in out and "Nothing changed" in out
    assert w13.writes == [] and w12.writes == []


# -- `dfs week carry` -----------------------------------------------------------------------------------


@pytest.fixture
def sheets(monkeypatch):
    found = {"W12": _week_12(), "W13": Sheet("Week 13", labels=False)}
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: CFG)
    monkeypatch.setattr(cli, "SheetsClient", lambda gs: found[gs.sheet_id])
    monkeypatch.setattr(cli, "_client_for", lambda cfg, sid: found[sid])
    return found


def test_week_carry_dry_run_writes_nothing(sheets, capsys):
    cli.week_carry_cmd(from_sheet="W12", write=False, bankroll=False)
    out = capsys.readouterr().out
    assert "insert row 13 for '12 Thu'" in out and "Dry run: nothing written" in out
    assert sheets["W13"].writes == [] and sheets["W13"].inserted == []


def test_week_carry_writes_then_reads_back_and_a_second_run_writes_nothing(sheets, capsys):
    cli.week_carry_cmd(from_sheet="W12", write=True, bankroll=False)
    out = capsys.readouterr().out
    assert "read back: nothing left to carry" in out
    assert "12 Thu: same" in out
    assert sheets["W12"].writes == []
    sheets["W13"].writes.clear()
    cli.week_carry_cmd(from_sheet="W12", write=True, bankroll=False)
    assert sheets["W13"].inserted == [("Results", 13), ("Season", 13)]  # still once each
    assert sheets["W13"].writes == []


def test_week_carry_refuses_last_weeks_sheet_as_the_target(sheets, monkeypatch):
    closed = CFG.model_copy(
        update={"google_sheets": CFG.google_sheets.model_copy(update={"previous_sheet_id": "W13"})}
    )
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: closed)
    with pytest.raises(typer.Exit):
        cli.week_carry_cmd(from_sheet="W12", write=True, bankroll=False)
    assert sheets["W13"].writes == []


# -- what blanked the template's Results: not `setup polish` or `setup header-lookups` ---------------------

_LOGS = ("Results", "Season")


class _Spy:
    """Every SheetsClient call recorded; Results and Season served from an in-memory `Sheet` (so polish's
    Results styling runs on a real header), every other tab empty."""

    def __init__(self, sheet: Sheet):
        self.sheet = sheet
        self.calls: list[tuple[str, tuple]] = []

    def describe(self):
        return "Template", "https://example/Template"

    def batched(self):
        class _Batch:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        return _Batch()

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args[:2]))
            tab = args[0] if args else None
            if tab in _LOGS and name in ("read_range", "read_formula", "read_range_unformatted"):
                return getattr(self.sheet, name)(*args)
            if name.startswith("read") or name in ("list_tabs", "batch_read_ranges", "get_cell_formats"):
                return []
            if name in ("get_column_widths", "get_column_groups"):
                return []
            if name == "tab_exists":
                return True
            if name in ("row_count", "column_count"):
                return 100
            return None

        return call


_VALUE_WRITES = ("update_range", "update_ranges", "clear_ranges", "write_tab", "insert_rows", "delete_rows")


@pytest.mark.parametrize("command", ["polish", "header-lookups"])
def test_polish_and_header_lookups_never_write_results_or_season(command, monkeypatch, capsys):
    """Dec 2: the template's Results lost its week labels by the time `week new` copied it, and these two had
    just run on it. Neither writes a Results or Season cell (polish only styles Results)."""
    sheet = Sheet("Template")
    before = {tab: dict(sheet.cells[tab]) for tab in _LOGS}
    spy = _Spy(sheet)
    cfg = CFG.model_copy(
        update={"google_sheets": CFG.google_sheets.model_copy(update={"tab_mappings": {"edge": "EdgeRaw"}})}
    )
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: cfg)
    monkeypatch.setattr(cli, "SheetsClient", lambda gs: spy)
    if command == "polish":
        cli.sheets_polish(sheet_id="TEMPLATE", skip_chrome=False)
        assert any(name == "format_range" and args[:1] == ("Results",) for name, args in spy.calls)
    else:
        cli.setup_header_lookups(sheet_id="TEMPLATE")
    writes = [(n, a) for n, a in spy.calls if n in _VALUE_WRITES and a[:1] and a[0] in _LOGS]
    assert writes == []
    assert {tab: sheet.cells[tab] for tab in _LOGS} == before
