"""`dfs week new` from a copy of last week's sheet (or of the Template): the week-specific inventory
(`weekly_reset.WEEK_SPECIFIC`), what the copy was made from (`detect_source`), the reset and the read-back
that stops before config.toml changes (`sheet_week_reset`), and the label carry of Results and Season
(idempotent, hand edits kept). Everything runs on in-memory sheets."""

from __future__ import annotations

import inspect
import re
from contextlib import nullcontext

import pytest
import typer
from test_week_carry import CFG as CARRY_CFG
from test_week_carry import Sheet, _week_12

from dfs import cli, sheet_week_reset
from dfs import edge_finder_tab as eft
from dfs import sheet_views as sv
from dfs.config import Config
from dfs.sheet_edge_finder import tab_rows
from dfs.sheets import column_index, column_letter
from dfs.suggest_state import TabState
from dfs.weekly_reset import (
    LAST_WEEK_COPY,
    LINEUPS_NAME_BLOCKS,
    NOT_WEEK_SPECIFIC,
    PLAYER_POOL_CONTROL_HINT,
    TEMPLATE_COPY,
    WEEK_SPECIFIC,
    detect_source,
    filled_row_label,
)

MAPPINGS = {
    "projections": "TFFBOptoRaw",
    "draftkings": "DKSalRaw",
    "nfl_odds": "oddsraw",
    "edge": "EdgeRaw",
}
CFG = Config.model_validate(
    {
        "google_sheets": {
            "sheet_id": "W14",
            "previous_sheet_id": "W13",
            "credentials_file": "c.json",
            "tab_mappings": MAPPINGS,
        },
        "bankroll": {
            "tab": "Bankroll",
            "cash": {"header_row": 16, "first_row": 17, "last_row": 40},
            "gpp": {"header_row": 49, "first_row": 50, "last_row": 80},
        },
    }
)
SOURCES = list(MAPPINGS)

# The template's tabs (Dec 2026) and the ones config.toml maps a source to.
TEMPLATE_TABS = (
    "Instructions, Slate Grid, Board, Edge Finder, EdgeRaw, Player Pool, Suggested, Stacks, Lineups, "
    "DK Upload, Exposure, Movement, Bankroll, Season, Results, Model Check, Contests, SoSComb, "
    "PlayerPoolRaw, DKSalRaw, DkSalClean, oddsraw, oddsFinal, TFFBOptoRaw, GamesRaw, WeatherRaw, GPSRaw, "
    "TeamMetricsRaw, NameAlias, Scales, "
    "SoSQB, SoSRB, SoSWr, SoSTE, SoSDef, SleeperRaw, FantasyProsRaw, SnapsRaw"
).split(", ")
SYNCED_TABS = {
    "TFFBOptoRaw", "DKSalRaw", "SleeperRaw", "FantasyProsRaw", "SnapsRaw", "TeamMetricsRaw", "oddsraw",
    "GamesRaw", "WeatherRaw", "GPSRaw", "EdgeRaw", "SoSQB", "SoSRB", "SoSWr", "SoSTE", "SoSDef",
}  # fmt: skip


# -- an in-memory spreadsheet ---------------------------------------------------------------------------

_A1 = re.compile(r"([A-Z]*)(\d*)(?::([A-Z]*)(\d*))?")


class Grid:
    """Tabs of A1 cells. Ranges may be open ("F2:F", "A1:1"); reads trim trailing blanks as Sheets does. Every
    formatting call is a no-op."""

    def __init__(self, tabs: dict[str, dict[str, object]]):
        self.tabs = {t: dict(c) for t, c in tabs.items()}
        self.title = "Week 14"

    def __getattr__(self, name):
        return lambda *a, **k: None

    def batched(self):
        return nullcontext()

    def describe(self):
        return self.title, f"https://example/{self.title}"

    def tab_exists(self, tab):
        return tab in self.tabs

    def row_count(self, tab):
        return 2000

    def column_count(self, tab):
        return 60

    @staticmethod
    def _bounds(a1):
        m = _A1.fullmatch(a1)
        c1 = column_index(m.group(1)) if m.group(1) else 0
        r1 = int(m.group(2)) if m.group(2) else 1
        if m.group(3) is None and m.group(4) is None:
            return c1, r1, c1, r1
        c2 = column_index(m.group(3)) if m.group(3) else 60
        r2 = int(m.group(4)) if m.group(4) else 2000
        return c1, r1, c2, r2

    def _read(self, tab, a1):
        c1, r1, c2, r2 = self._bounds(a1)
        cells = self.tabs.get(tab, {})
        used = [self._rc(k) for k in cells]
        r2 = min(r2, max((r for r, _ in used), default=0))
        rows = [
            [cells.get(f"{column_letter(c)}{r}", "") for c in range(c1, c2 + 1)] for r in range(r1, r2 + 1)
        ]
        while rows and not any(v != "" for v in rows[-1]):
            rows.pop()
        return [r[: max((i + 1 for i, v in enumerate(r) if v != ""), default=0)] for r in rows]

    @staticmethod
    def _rc(key):
        col, row = re.fullmatch(r"([A-Z]+)(\d+)", key).groups()
        return int(row), column_index(col)

    def read_range(self, tab, a1):
        return [[str(v) for v in row] for row in self._read(tab, a1)]

    read_formula = read_range
    read_range_unformatted = _read

    def read_tab(self, tab):
        return self.read_range(tab, "A1:BH2000")

    def batch_read_ranges(self, specs):
        return [self.read_range(t, a1) for t, a1 in specs]

    def clear_ranges(self, tab, ranges):
        for a1 in ranges:
            c1, r1, c2, r2 = self._bounds(a1)
            for key in list(self.tabs.get(tab, {})):
                r, c = self._rc(key)
                if r1 <= r <= r2 and c1 <= c <= c2:
                    del self.tabs[tab][key]

    def update_range(self, tab, a1, rows):
        c1, r1, _, _ = self._bounds(a1)
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                key = f"{column_letter(c1 + j)}{r1 + i}"
                if v in ("", None):
                    self.tabs.setdefault(tab, {}).pop(key, None)
                else:
                    self.tabs.setdefault(tab, {})[key] = v

    def write_tab(self, tab, rows, **_):
        self.tabs[tab] = {}
        self.update_range(tab, "A1", rows)


SCOREBOARD_HEADER = {
    "F1": "vs Price",
    "G1": "CashOwn",
    "H1": "GppOwn",
    "I1": "Edge",
    "J1": "Avail",
    "K1": "Flags",
}


def _last_weeks_sheet() -> Grid:
    """A copy of Week 13 as it came out of Drive: every week-specific range holds Week 13's data."""
    top, _ = LINEUPS_NAME_BLOCKS[1]
    first_marker = LINEUPS_NAME_BLOCKS[0][1] + 1
    return Grid(
        {
            "Lineups": {
                "A1": "Name",
                f"A{top}": "Jared Goff",
                f"A{first_marker}": "Cash",
                "B2": "=VLOOKUP(A2)",
                **SCOREBOARD_HEADER,
                f"F{first_marker}": 118.4,  # Typical, under vs Price
                f"I{first_marker}": '=IF($A11="Cash","-",0.021)',  # Top 1%, under Edge
                f"G{first_marker}": 1.31,  # CashOwn's sum: a formula's result, not the scoreboard's
            },
            "Player Pool": {
                "A1": "GPP",
                "B1": "Bijan Robinson",
                "A2": "Pool",
                "B2": "Name",
                "B3": "=SORT(x)",
            },
            "DK Upload": {"A1": "Entry ID", "A2": "4711", "E2": "Jared Goff"},
            "EdgeRaw": {"A1": "Pool", "B1": "Name", "A5": "Both", "B5": "Jared Goff"},
            "TFFBOptoRaw": {"A1": "Name", "A2": "Jared Goff"},
            "Exposure": {"A1": "Name", "F1": "Target", "F5": "60%", "A2": "=SORT(x)"},
            "Bankroll": {"A1": "Starting", "A17": "GIANT Double Up", "H17": 1000, "L17": "key-1", "B50": 41},
            "Suggested": {"A1": "SUGGESTED LINEUPS"},
            eft.EDGE_FINDER_TAB: {"A1": "EDGE FINDER", "A5": "TOP PLAYS", "B6": "Jared Goff"},
            sv.BOARD_TAB: {
                "A1": "THIS WEEK'S BOARD",
                f"B{sv.BOARD_QUEUE_FIRST_ROW}": "Jared Goff",
                f"A{sv.BOARD_PORTFOLIO_ROW}": "Portfolio: 3 lineups  ·  1.3 expected cashes",
            },
            "Stacks": {"A1": "STACKS  Week 13", "B5": "DET"},
            "Contests": {
                "A1": "Contests",
                "A4": "THIS WEEK, YOUR DECISIONS  -  Week 13",
                "A5": "Cash: scored 101.3",
                "A6": "GPP: 8 entries",
                "A8": "Your decisions, season",
                "A9": "Stacked",
            },
        }
    )


@pytest.fixture
def quiet_writers(monkeypatch):
    monkeypatch.setattr(cli.perf, "_sleep", lambda s: None)
    """The Edge Finder's and Suggested's own writers style hundreds of ranges: here they only write the
    values, and the STAKES block is not rebuilt."""
    from dfs import sheet_edge_finder

    def edge_finder(client, inputs, *, edge_tab="EdgeRaw"):
        client.write_tab(
            eft.EDGE_FINDER_TAB, tab_rows(eft.build_layout(None, edge_tab_name=edge_tab), edge_tab)
        )
        return "ok"

    def suggested(client, reset=False):
        client.write_tab("Suggested", [["SUGGESTED LINEUPS"]])
        return ["Suggested: reset"]

    monkeypatch.setattr(sheet_edge_finder, "write_tab", edge_finder)
    monkeypatch.setattr(cli, "setup_controls", suggested)
    monkeypatch.setattr(cli, "_refresh_stakes_block", lambda *a, **k: None)
    monkeypatch.setattr("dfs.sheet_suggested.read_state", lambda client: TabState())


# -- the inventory --------------------------------------------------------------------------------------


def test_every_inventory_entry_has_a_check_and_a_reason():
    assert [r.key for r in WEEK_SPECIFIC] == list(sheet_week_reset._CHECKS)
    for r in WEEK_SPECIFIC:
        assert r.tab and r.cells and r.reset and r.why, r.key


def test_every_tab_of_the_template_is_in_one_list_or_the_other():
    """A new tab must be placed: week-specific (and reset) or not (and why)."""
    covered = {r.tab for r in WEEK_SPECIFIC} | SYNCED_TABS
    named = " ".join(NOT_WEEK_SPECIFIC)
    missing = [t for t in TEMPLATE_TABS if t not in covered and t not in named]
    assert missing == []


def test_the_inventory_types_no_address():
    """Positions come from constants, headers, labels or config.toml: no "A17"-style address in the text."""
    for r in WEEK_SPECIFIC:
        assert not re.search(r"\b[A-Z]{1,2}\d{1,4}\b", r.cells), r.key


# -- what the copy was made from ------------------------------------------------------------------------


def test_a_template_copy_has_no_signal():
    found = detect_source("Copy of Template", 14, ledger_cells={"cash": 0}, previous_rows={})
    assert found.kind == TEMPLATE_COPY and found.signals == [] and not found.is_last_week


@pytest.mark.parametrize(
    ("title", "ledger", "rows", "expected"),
    [
        ("Copy of Week 13", {"cash": 0}, {}, 'the title "Copy of Week 13" names Week 13'),
        ("Week 14", {"cash": 12}, {}, "Bankroll cash ledger: 12 filled cell(s)"),
        ("Week 14", {}, {"Season": "Week 13"}, "Season: the Week 13 row is filled in"),
    ],
)
def test_each_signal_alone_means_last_weeks_sheet(title, ledger, rows, expected):
    found = detect_source(title, 14, ledger_cells=ledger, previous_rows=rows)
    assert found.kind == LAST_WEEK_COPY and found.signals == [expected]


def test_a_title_two_weeks_back_is_not_a_signal():
    assert detect_source("Copy of Week 12", 14, ledger_cells={}, previous_rows={}).kind == TEMPLATE_COPY


def test_the_previous_weeks_row_counts_only_when_a_value_is_in_it():
    rows = [["12", "", ""], ["13", "", "-90"], ["14", "", ""]]
    cols = {"Week": 0, "Cash Net": 1, "GPP Net": 2}
    assert filled_row_label(rows, cols, ["Cash Net", "GPP Net"], "13") == "13"
    assert filled_row_label(rows, cols, ["Cash Net"], "13") is None
    assert filled_row_label(rows, cols, ["Cash Net", "GPP Net"], "12") is None


def test_detection_reads_the_ledgers_and_the_season_tab():
    """`read_source` on a copy of Week 12's sheet set up for Week 13: its Season and Results hold Week 12."""
    w12 = _week_12()
    w12.batch_read_ranges = lambda specs: [w12.read_range(t, a1) for t, a1 in specs]
    found = sheet_week_reset.read_source(w12, CARRY_CFG, "Week 13", 13)
    assert found.is_last_week
    assert "Results: the Week 12 row is filled in" in found.signals
    assert "Season: the Week 12 row is filled in" in found.signals
    blank = Sheet("Copy of Template")
    blank.batch_read_ranges = lambda specs: [[] for _ in specs]
    assert not sheet_week_reset.read_source(blank, CARRY_CFG, "Copy of Template", 13).is_last_week


# -- the reset and the read-back ------------------------------------------------------------------------


def test_the_read_back_finds_last_weeks_data_in_every_range(quiet_writers, monkeypatch):
    sheet = _last_weeks_sheet()
    monkeypatch.setattr("dfs.sheet_suggested.read_state", lambda client: TabState(builds=[object()]))
    found = {left.key for left in sheet_week_reset.verify(sheet, CFG, SOURCES)}
    # pool-names holds formulas on this copy (Task K), so it is the one range already as a new week has it
    assert found == {r.key for r in WEEK_SPECIFIC} - {"pool-names"}


def test_the_reset_leaves_every_range_as_a_new_week_starts_and_the_read_back_passes(quiet_writers, capsys):
    sheet = _last_weeks_sheet()
    cli._reset_new_sheet(CFG, sheet)
    assert sheet_week_reset.verify(sheet, CFG, SOURCES) == []
    cli._verify_new_sheet_or_exit(CFG, sheet)
    assert "read back: every week-specific range" in capsys.readouterr().out
    # what was not week-specific is still there
    assert sheet.tabs["Lineups"]["B2"] == "=VLOOKUP(A2)" and sheet.tabs["Exposure"]["A2"] == "=SORT(x)"
    assert sheet.tabs["Lineups"][f"G{LINEUPS_NAME_BLOCKS[0][1] + 1}"] == 1.31  # the ownership sum stays
    assert sheet.tabs["EdgeRaw"]["A1"] == "Pool" and "A5" not in sheet.tabs["EdgeRaw"]  # its header stays
    assert sheet.tabs["Player Pool"]["B3"] == "=SORT(x)"
    assert sheet.tabs["Contests"]["A8"] == "Your decisions, season"  # the season block under it stays
    assert sheet.tabs["Player Pool"]["B1"] == PLAYER_POOL_CONTROL_HINT
    assert sheet.tabs[sv.BOARD_TAB][f"A{sv.BOARD_PORTFOLIO_ROW}"] == sv.BOARD_PORTFOLIO_PLACEHOLDER


def test_the_read_back_fails_closed_with_the_cell_and_the_reason(quiet_writers, capsys):
    sheet = _last_weeks_sheet()
    cli._reset_new_sheet(CFG, sheet)
    sheet.tabs["Exposure"]["F9"] = "40%"  # a target the reset missed
    with pytest.raises(typer.Exit):
        cli._verify_new_sheet_or_exit(CFG, sheet)
    out = capsys.readouterr().out
    assert "Exposure!F9 still holds '40%'" in out and "exposure targets" in out
    assert "config.toml was not changed" in out


def test_a_scoreboard_number_the_reset_missed_stops_the_command(quiet_writers, capsys):
    sheet = _last_weeks_sheet()
    cli._reset_new_sheet(CFG, sheet)
    row = LINEUPS_NAME_BLOCKS[3][1] + 1
    sheet.tabs["Lineups"][f"K{row}"] = "lean\n19 of 33 cashed"
    with pytest.raises(typer.Exit):
        cli._verify_new_sheet_or_exit(CFG, sheet)
    assert f"Lineups!K{row} still holds" in capsys.readouterr().out


def test_a_late_read_back_is_read_once_more(quiet_writers, monkeypatch, capsys):
    """Google can answer the first read after a large clear with the old cells: they are read again."""
    sheet = _last_weeks_sheet()
    cli._reset_new_sheet(CFG, sheet)
    real, calls = sheet_week_reset.verify, []

    def late(*a, **k):
        calls.append(1)
        return (
            [sheet_week_reset.Leftover("synced-tabs", "DKSalRaw!A1", "Name")] if len(calls) == 1 else real(*a)
        )

    monkeypatch.setattr(sheet_week_reset, "verify", late)
    monkeypatch.setattr(cli.perf, "_sleep", lambda s: None)
    cli._verify_new_sheet_or_exit(CFG, sheet)
    assert len(calls) == 2 and "reading them again" in capsys.readouterr().out


def test_a_view_that_fails_to_reset_is_caught_by_the_read_back(quiet_writers, monkeypatch, capsys):
    sheet = _last_weeks_sheet()

    def broken(client, cfg):
        raise RuntimeError("quota exceeded")

    monkeypatch.setattr(sheet_week_reset, "reset_views", broken)
    cli._reset_new_sheet(CFG, sheet)  # never fails here
    with pytest.raises(typer.Exit):
        cli._verify_new_sheet_or_exit(CFG, sheet)
    out = capsys.readouterr().out
    assert "quota exceeded" in out and "Stacks!A1 still holds 'STACKS  Week 13'" in out


def test_week_new_verifies_before_config_toml_changes_and_before_the_sync():
    source = inspect.getsource(cli.week_new)
    verify = source.index("_verify_new_sheet_or_exit(")
    assert source.index("_reset_new_sheet(cfg, new_client, old_title)") < verify
    assert verify < source.index("rewrite_sheet_id(") < source.index("store.clear_current()")
    assert verify < source.index("run_sync(")
    # the bankroll carry reads the closed week's Ending before anything is cleared
    assert source.index("BANKROLL_CARRYOVER_CELLS") < source.index("_reset_new_sheet(")
    # the test mode returns before config.toml, the local cache and the sync
    assert source.index('if reset_only:\n        console.print(\n            "\\n[green]Test mode done') < (
        source.index("rewrite_sheet_id(")
    )


# -- Results and Season on a copy of last week's sheet --------------------------------------------------


def _closed_week_12() -> Sheet:
    """Week 12 without the stray second "18" under Results' week 18 (a copy would carry it, and the label
    carry refuses a tab with a label twice: `test_week_carry`)."""
    w12 = _week_12()
    del w12.cells["Results"]["A21"]
    return w12


def _copy_of(sheet: Sheet, title: str) -> Sheet:
    copy = Sheet(title)
    copy.cells = {tab: dict(cells) for tab, cells in sheet.cells.items()}
    return copy


def test_the_label_carry_onto_a_copy_of_the_closed_sheet_writes_nothing(capsys):
    w12 = _closed_week_12()
    w13 = _copy_of(w12, "Copy of Week 12")
    cli._carry_logs_by_label(CARRY_CFG, w12, w12, w13)
    assert w13.writes == [] and w12.writes == []
    out = capsys.readouterr().out
    assert "Results: 0 cell(s) written, 0 kept" in out and "Season: 0 cell(s) written, 0 kept" in out
    assert "12 Thu: same" in out and "not on the source" not in out


def test_the_label_carry_fills_a_blank_keeps_a_hand_edit_and_a_second_run_writes_nothing(capsys):
    w12 = _closed_week_12()
    w13 = _copy_of(w12, "Copy of Week 12")
    r2 = w13.row_of("Results", "2")
    w13.cells["Results"][f"B{r2}"] = 999.0  # Sam's edit on the new sheet
    r5 = w13.row_of("Season", "5")
    del w13.cells["Season"][f"B{r5}"]  # a cell the copy lost
    cli._carry_logs_by_label(CARRY_CFG, w12, w12, w13)
    assert w13.cells["Results"][f"B{r2}"] == 999.0  # kept
    assert w13.cells["Season"][f"B{r5}"] == 10.0  # filled from the closed week
    out = capsys.readouterr().out
    assert "Results: 0 cell(s) written, 1 kept" in out and "Season: 1 cell(s) written, 0 kept" in out
    assert "Cash Pts source 102.0 / here 999.0" in out  # the read-back names the kept edit
    w13.writes.clear()
    cli._carry_logs_by_label(CARRY_CFG, w12, w12, w13)
    assert w13.writes == []  # idempotent


def test_a_missing_season_tab_stops_the_label_carry_before_config_toml(capsys):
    w12, w13 = _week_12(), Sheet("Copy of Week 12")
    del w13.cells["Season"]
    with pytest.raises(typer.Exit):
        cli._carry_logs_by_label(CARRY_CFG, w12, w12, w13)
    assert "no Season tab" in capsys.readouterr().out


# -- the test mode --------------------------------------------------------------------------------------


@pytest.mark.parametrize("target", ["W14", "W13", "THU", "FROM"])
def test_the_test_mode_never_writes_the_live_closed_slate_or_source_sheet(target, capsys):
    cfg = CFG.model_copy(
        update={"slates": {"thu": CFG.slates.get("thu") or _slate("THU")}},
    )
    with pytest.raises(typer.Exit):
        cli._refuse_reset_only_target(cfg, target, "FROM")
    assert "only writes a spare copy" in " ".join(capsys.readouterr().out.split())


def test_the_test_mode_needs_from_and_from_needs_the_test_mode(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: CFG)
    with pytest.raises(typer.Exit):
        cli.week_new(sheet_url="SPARE", week=14, yes=True, slate_key="main", reset_only=True, from_sheet=None)
    assert "--reset-only needs --from" in capsys.readouterr().out
    with pytest.raises(typer.Exit):
        cli.week_new(
            sheet_url="SPARE", week=14, yes=True, slate_key="main", reset_only=False, from_sheet="W13"
        )
    assert "--from goes with --reset-only" in capsys.readouterr().out


def _slate(sheet_id: str):
    from dfs.config import SlateSheetConfig

    return SlateSheetConfig(sheet_id=sheet_id)
