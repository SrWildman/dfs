"""`dfs setup build-columns` (`sheet_build_columns`): vs Price, CashOwn and GppOwn right after CalPts on
Player Pool and Lineups. Planned against the Template's and Week 14's real header rows (headers only), applied
to a fake sheet."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from dfs import cli
from dfs import sheet_build_columns as sbc
from dfs.sheet_columns import BUILD_COLUMNS
from dfs.sheet_links import build_lookup_formula, edge_lookup_formula
from dfs.sheets import column_index, column_letter
from dfs.weekly_reset import LINEUPS_NAME_BLOCKS, PLAYER_POOL_NAME_BLOCKS

REAL = json.loads((Path(__file__).parent / "fixtures" / "sheet_headers.json").read_text())
CFG = SimpleNamespace(
    lineups=SimpleNamespace(player_pool_tab="Player Pool", builder_tab="Lineups"),
    google_sheets=SimpleNamespace(tab_mappings={"edge": "EdgeRaw"}),
)
POOL, LINEUPS = sbc.specs(CFG)
CASES = [(sheet, spec) for sheet in ("Template", "Week 14") for spec in (POOL, LINEUPS)]


def put(header):
    at = header.index("CalPts") + 1
    return [*header[:at], *BUILD_COLUMNS, *header[at:]]


def plan(spec, header, **kw):
    return sbc.plan_tab(spec, header, gid=7, edge_tab="EdgeRaw", **kw)


# --- the plan --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("sheet", "spec"), CASES)
def test_the_plan_on_the_real_headers_inserts_three_columns_after_calpts_and_touches_nothing_else(
    sheet, spec
):
    header = REAL[sheet][spec.tab]
    p = plan(spec, header)
    at = header.index("CalPts") + 1
    assert p.state == "insert" and p.at == at
    assert p.new_header == put(header)
    inserts = [r["insertDimension"] for r in p.requests if "insertDimension" in r]
    assert inserts == [
        {
            "range": {"sheetId": 7, "dimension": "COLUMNS", "startIndex": at, "endIndex": at + 3},
            "inheritFromBefore": True,
        }
    ]
    assert "insertDimension" in p.requests[0]  # first: everything after it is about the new columns
    for request in p.requests[1:]:
        (body,) = request.values()
        rng = body["range"]
        assert rng["sheetId"] == 7
        first, last = rng.get("startColumnIndex", rng.get("startIndex")), rng.get("endColumnIndex")
        assert at <= first and (last or rng["endIndex"]) <= at + 3, request
    assert {next(iter(r)) for r in p.requests} <= {
        "insertDimension", "updateCells", "repeatCell", "updateDimensionProperties",
    }  # fmt: skip


@pytest.mark.parametrize(("sheet", "spec"), CASES)
def test_every_player_row_gets_its_own_formulas_and_no_other_row_does(sheet, spec):
    header = REAL[sheet][spec.tab]
    written: dict[int, list[str]] = {}
    for request in plan(spec, header).requests:
        body = request.get("updateCells")
        if not body:
            continue
        for i, row in enumerate(body["rows"]):
            values = [next(iter(v["userEnteredValue"].values())) for v in row["values"]]
            written[body["range"]["startRowIndex"] + 1 + i] = values
    rows = {r for start, end in spec.blocks for r in range(start, end + 1)}
    heads = {spec.header_row, *spec.header_repeats}
    assert set(written) == rows | heads
    assert all(written[r] == list(BUILD_COLUMNS) for r in heads)
    name_col = column_letter(header.index("Name"))
    for r in rows:
        assert written[r] == [edge_lookup_formula(r, "EdgeRaw", c, name_col=name_col) for c in BUILD_COLUMNS]


def test_lineups_header_repeats_are_every_blocks_own_row():
    assert (LINEUPS.header_row, *LINEUPS.header_repeats) == tuple(s - 1 for s, _ in LINEUPS_NAME_BLOCKS)
    assert POOL.header_repeats == () and POOL.blocks == tuple(PLAYER_POOL_NAME_BLOCKS)


def test_the_formula_finds_the_column_by_its_name_never_by_a_number():
    formula = build_lookup_formula(5, "EdgeRaw", "CashOwn", name_col="B")
    assert formula.startswith('=IF($B5="","",IFNA(INDEX(EdgeRaw!$A:$')
    assert 'MATCH("CashOwn",EdgeRaw!$A$1:$' in formula


def test_a_tab_that_has_them_plans_nothing_and_a_half_or_misplaced_one_is_refused():
    header = REAL["Week 14"]["Lineups"]
    done = plan(LINEUPS, put(header))
    assert done.state == "done" and done.requests == []
    for wrong in (
        [*header, *BUILD_COLUMNS],  # appended at the end
        put(header)[:9] + put(header)[10:],  # one missing
        [*put(header), "CashOwn"],  # one twice
        [h for h in header if h != "CalPts"],
        [*header, "CalPts"],
    ):
        with pytest.raises(sbc.BuildColumnsError):
            plan(LINEUPS, wrong)


@pytest.mark.parametrize(("sheet", "spec"), CASES)
def test_undo_deletes_exactly_those_three_and_puts_the_header_back(sheet, spec):
    header = REAL[sheet][spec.tab]
    p = sbc.plan_undo(spec, put(header), gid=7)
    at = header.index("CalPts") + 1
    assert p.state == "undo" and p.new_header == header
    assert p.requests == [
        {
            "deleteDimension": {
                "range": {"sheetId": 7, "dimension": "COLUMNS", "startIndex": at, "endIndex": at + 3}
            }
        }
    ]
    assert sbc.plan_undo(spec, header, gid=7).requests == []  # nothing to undo
    with pytest.raises(sbc.BuildColumnsError):
        sbc.plan_undo(spec, [*header, "CashOwn"], gid=7)


# --- applying it -----------------------------------------------------------------------------------------


class Sheet:
    """A Week 14-shaped workbook that answers `send_requests` as Google would (insert, cells, delete)."""

    def __init__(self):
        edge_header = list(REAL["Week 14"]["EdgeRaw"])
        self.players = {"Josh Allen": ("+3.1", "41.0%", "22.0%"), "Bills": ("-0.4", "8.0%", "6.0%")}
        rows = [edge_header]
        for name, values in self.players.items():
            row = [""] * len(edge_header)
            row[edge_header.index("Name")] = name
            for column, value in zip(BUILD_COLUMNS, values, strict=True):
                row[edge_header.index(column)] = value
            rows.append(row)
        self.tabs = {"EdgeRaw": rows, "Board": [["SLATE SHAPE"], ["Josh Allen", "x"]], "Exposure": [["E"]]}
        self.gids = {"Player Pool": 1, "Lineups": 2}
        for spec in (POOL, LINEUPS):
            header = REAL["Week 14"][spec.tab]
            grid = [[""] * len(header) for _ in range(spec.last_row)]
            for head in (spec.header_row, *spec.header_repeats):
                grid[head - 1] = list(header)
            first = spec.blocks[0][0]
            for i, name in enumerate(self.players):
                grid[first - 1 + i] = [f"{name}/{h}" for h in header]
                grid[first - 1 + i][header.index("Name")] = name
            self.tabs[spec.tab] = grid
        self.sent: list[list[dict]] = []
        self.corrupt = None

    # reads
    def read_tab(self, tab):
        return [list(r) for r in self.tabs[tab]]

    def tab_exists(self, tab):
        return tab in self.tabs

    def tab_gid(self, tab):
        return self.gids[tab]

    def describe(self):
        return "Week 14", "https://example.invalid/sheet"

    def read_range(self, tab, a1):
        first, _, last = a1.partition(":")
        r1 = int("".join(c for c in first if c.isdigit()))
        r2 = int("".join(c for c in last if c.isdigit()) or r1)
        letters = "".join(c for c in last if c.isalpha())
        grid = self.tabs[tab][r1 - 1 : r2]
        return [list(r[: column_index(letters) + 1] if letters else r) for r in grid]

    # writes
    def send_requests(self, requests):
        self.sent.append(requests)
        by_gid = {g: t for t, g in self.gids.items()}
        for request in requests:
            ((kind, body),) = request.items()
            if kind not in ("insertDimension", "deleteDimension", "updateCells"):
                continue
            rng = body["range"]
            grid = self.tabs[by_gid[rng["sheetId"]]]
            if kind == "updateCells":
                for i, row in enumerate(body["rows"]):
                    for j, cell in enumerate(row["values"]):
                        ((how, value),) = cell["userEnteredValue"].items()
                        r, c = rng["startRowIndex"] + i, rng["startColumnIndex"] + j
                        grid[r][c] = self.evaluate(grid, r, value) if how == "formulaValue" else value
            else:
                a, b = rng["startIndex"], rng["endIndex"]
                for row in grid:
                    if kind == "insertDimension":
                        row[a:a] = [""] * (b - a)
                    else:
                        del row[a:b]
        if self.corrupt:
            self.corrupt(self)

    def evaluate(self, grid, r, formula):
        header = next(g for g in grid if "Name" in g)
        values = self.players.get(grid[r][header.index("Name")])
        column = next(c for c in BUILD_COLUMNS if f'"{c}"' in formula)
        return values[BUILD_COLUMNS.index(column)] if values else ""


def run(sheet, spec, *, undo=False):
    p = sbc.make_plan(sheet, spec, edge_tab="EdgeRaw", undo=undo)
    return sbc.apply(sheet, p, edge_tab="EdgeRaw", wait=lambda s: None)


@pytest.mark.parametrize("spec", [POOL, LINEUPS], ids=lambda s: s.tab)
def test_apply_then_undo_leaves_the_tab_exactly_as_it_was(spec):
    sheet = Sheet()
    before = sheet.read_tab(spec.tab)
    assert run(sheet, spec) == []
    assert len(sheet.sent) == 1  # one batch: all of it or none of it
    header = sheet.tabs[spec.tab][spec.header_row - 1]
    assert header == put(REAL["Week 14"][spec.tab])
    row = sheet.tabs[spec.tab][spec.blocks[0][0] - 1]
    assert [row[header.index(c)] for c in BUILD_COLUMNS] == ["+3.1", "41.0%", "22.0%"]
    assert sbc.make_plan(sheet, spec, edge_tab="EdgeRaw").state == "done"  # a second run plans nothing
    assert run(sheet, spec, undo=True) == []
    assert sheet.read_tab(spec.tab) == before


def test_the_read_back_names_a_value_that_changed_and_a_number_that_does_not_match_edgeraw():
    sheet = Sheet()

    def corrupt(s):
        s.tabs["Lineups"][1][0] = "Somebody Else"
        s.tabs["Board"][1][1] = "#REF!"

    sheet.corrupt = corrupt
    problems = run(sheet, LINEUPS)
    assert any("Lineups: A2 was 'Josh Allen'" in p for p in problems)
    assert any("Board: B2 was 'x', reads '#REF!'" in p for p in problems)

    sheet = Sheet()
    sheet.corrupt = lambda s: s.tabs["Player Pool"][2].__setitem__(10, "+9.9")
    (problem,) = run(sheet, POOL)
    assert problem == "Player Pool: Josh Allen vs Price reads '+9.9', EdgeRaw '+3.1'"


def test_a_header_that_changed_since_the_plan_writes_nothing():
    sheet = Sheet()
    p = sbc.make_plan(sheet, LINEUPS, edge_tab="EdgeRaw")
    sheet.tabs["Lineups"][0][3] = "Opponent"
    with pytest.raises(sbc.BuildColumnsError, match="changed since the plan"):
        sbc.apply(sheet, p, edge_tab="EdgeRaw", wait=lambda s: None)
    assert sheet.sent == []


# --- code and sheet out of step --------------------------------------------------------------------------


def test_the_used_and_in_step_never_adds_a_column_the_code_knows_and_the_sheet_lacks(monkeypatch):
    """`dfs setup link-edge` / `pool-blocks` run between the merge and `build-columns`."""
    from dfs import sheet_pool_usage

    asked = []
    monkeypatch.setattr(
        sheet_pool_usage,
        "provision_missing_columns",
        lambda client, tab, order, *, header_row: asked.append(list(order)),
    )
    client = SimpleNamespace(
        read_range=lambda tab, a1: [REAL["Week 14"]["Player Pool"]],
        update_range=lambda *a, **k: None,
    )
    try:
        sheet_pool_usage.write_pool_usage_columns(client, "Player Pool", "Lineups")
    except AttributeError:
        pass  # the fake stops at the first formatting call; only the provisioning list matters here
    assert asked == [["Used", "In"]]


def test_the_boards_player_pool_letters_come_from_the_sheets_own_header():
    from dfs.sheet_views import _pool_header, _pp_rng

    for header in (REAL["Week 14"]["Player Pool"], put(REAL["Week 14"]["Player Pool"])):
        client = SimpleNamespace(tab_exists=lambda t: True, read_range=lambda t, a, h=header: [h])
        read = _pool_header(client, "Player Pool")
        for name in ("Name", "Pts", "CalPts", "Bust%", "Avail", "Edge", "Id"):
            letter = column_letter(header.index(name))
            assert _pp_rng("Player Pool", name, 3, 19, read) == f"'Player Pool'!${letter}$3:${letter}$19"


# --- the command -----------------------------------------------------------------------------------------


def _cli(monkeypatch, sheet):
    cfg = SimpleNamespace(
        google_sheets=SimpleNamespace(
            tab_mappings={"edge": "EdgeRaw"}, model_copy=lambda update: SimpleNamespace(**update)
        ),
        lineups=CFG.lineups,
    )
    folded = []
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: cfg)
    monkeypatch.setattr(cli, "SheetsClient", lambda gs: sheet)
    monkeypatch.setattr(cli, "_refold_lineup_columns", lambda client, cfg: folded.append(1))
    monkeypatch.setattr("time.sleep", lambda s: None)
    return folded


def test_the_command_is_a_dry_run_until_write(monkeypatch):
    sheet = Sheet()
    folded = _cli(monkeypatch, sheet)
    result = CliRunner().invoke(cli.app, ["setup", "build-columns", "--sheet-id", "abc", "--requests"])
    assert result.exit_code == 0, result.output
    assert "Dry run (nothing written) on: Week 14" in result.output and "insertDimension" in result.output
    assert sheet.sent == [] and folded == []
    result = CliRunner().invoke(cli.app, ["setup", "build-columns", "--write"])
    assert result.exit_code == 0, result.output
    assert len(sheet.sent) == 2 and folded == [1]
    assert "Next: `dfs setup polish`" in result.output


def test_the_command_stops_when_the_read_back_is_wrong(monkeypatch):
    sheet = Sheet()
    _cli(monkeypatch, sheet)
    sheet.corrupt = lambda s: s.tabs["Board"][0].__setitem__(0, "#REF!")
    result = CliRunner().invoke(cli.app, ["setup", "build-columns", "--write"])
    assert result.exit_code == 1 and "--undo" in result.output
    assert len(sheet.sent) == 1  # Lineups was not touched
