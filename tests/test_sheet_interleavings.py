"""The weekend-sheet apply, in every order it can meet a sync: the code merged and the sheet not yet applied,
one tab done and the other not, the columns in but not polished, all done, and undone again. At each stage a
real `write_lineup_sim` (what a sync writes on Lineups) runs on the sheet as it then is, and must write only
the lineups' own Total and Remaining rows, in the right columns, and leave every player row alone."""

from __future__ import annotations

import re

import pytest

from dfs import run_lock
from dfs import sheet_lineup_sim as sls
from dfs.doctor import _check_build_columns, failures
from dfs.lineup_columns import LINEUPS as LINEUPS_FOLD
from dfs.lineup_columns import POOL as POOL_FOLD
from dfs.lineup_columns import missing_visible, spec_for
from dfs.sheet_columns import BUILD_COLUMNS
from dfs.sheets import column_index
from dfs.weekly_reset import LINEUPS_NAME_BLOCKS
from tests.test_sheet_build_columns import LINEUPS, POOL, Sheet, run
from tests.test_sheet_lineup_sim import FULL_A, FULL_B, RESULTS, _edge


class Week(Sheet):
    """The workbook with two finished lineups on it, which also answers what a sync asks."""

    def __init__(self):
        super().__init__()
        grid = self.tabs["Lineups"]
        for (start, _end), names in zip(LINEUPS_NAME_BLOCKS[:2], (FULL_A, FULL_B), strict=True):
            for i, name in enumerate(names):
                grid[start - 1 + i][0] = name
        self.wrote: dict[str, object] = {}
        self.fitted = False

    def batch_read_ranges(self, specs):
        return [RESULTS if tab == "Results" else self.read_range(tab, a1) for tab, a1 in specs]

    def update_ranges(self, tab, updates):
        for a1, rows in updates.items():
            first = a1.split(":")[0]
            letters, row = re.fullmatch(r"([A-Z]+)(\d+)", first).groups()
            for j, value in enumerate(rows[0]):
                c = column_index(letters) + j
                self.tabs[tab][int(row) - 1][c] = value
                self.wrote[(int(row), c)] = value

    def set_row_notes(self, *a, **k):
        pass

    def sync(self):
        self.wrote = {}
        report = sls.write_lineup_sim(
            self,
            "Lineups",
            header_row=1,
            name_blocks=LINEUPS_NAME_BLOCKS,
            edge=_edge(),
            depth_rows=None,
            gsis_by_id=None,
            results_tab="Results",
            week=5,
            gpp_target=190.0,
            n_sims=200,
        )
        assert report.simulated == 2, report

    def header(self, tab="Lineups"):
        spec = LINEUPS if tab == "Lineups" else POOL
        return self.tabs[tab][spec.header_row - 1]

    def total(self, name, block=0):
        return self.tabs["Lineups"][LINEUPS_NAME_BLOCKS[block][1]][self.header().index(name)]

    def label(self, name, block=0):
        return self.tabs["Lineups"][LINEUPS_NAME_BLOCKS[block][1] + 1][self.header().index(name)]


def players(sheet):
    """Every player row of Lineups, as {column header: value} per row."""
    return [
        dict(zip(sheet.header(), sheet.tabs["Lineups"][r - 1], strict=True))
        for start, end in LINEUPS_NAME_BLOCKS
        for r in range(start, end + 1)
    ]


def check_sync(sheet, *, slots):
    before = players(sheet)
    sheet.sync()
    assert players(sheet) == before  # not one player cell moved
    own_rows = {end + k for _s, end in LINEUPS_NAME_BLOCKS for k in (1, 2)}
    assert {r for r, _c in sheet.wrote} <= own_rows
    assert [sheet.label(h) for h in slots] == sls.labels()
    numbers = [sheet.total(h) for h in slots]
    assert numbers[0] > 0 and numbers[1] > numbers[0]
    if slots == sls.SIM_SLOT_HEADERS:  # nothing is left where the scoreboard used to be
        for h in sls.LEGACY_SLOT_HEADERS:
            assert sheet.total(h) == sheet.label(h) == ""
    # what doctor and the folds say of both tabs as they are now: never a failure
    for tab, fold in (("Player Pool", POOL_FOLD), ("Lineups", LINEUPS_FOLD)):
        header = sheet.header(tab)
        assert failures(_check_build_columns(tab, header)) == []
        assert missing_visible(header, spec_for(header, fold)) == []


def test_every_order_of_apply_and_sync_is_safe():
    sheet = Week()
    check_sync(sheet, slots=sls.LEGACY_SLOT_HEADERS)  # merged, not applied

    assert run(sheet, POOL) == []
    check_sync(sheet, slots=sls.LEGACY_SLOT_HEADERS)  # Player Pool done, Lineups not

    assert run(sheet, LINEUPS) == []
    check_sync(sheet, slots=sls.SIM_SLOT_HEADERS)  # both done, not polished
    check_sync(sheet, slots=sls.SIM_SLOT_HEADERS)  # and again

    for spec in (LINEUPS, POOL):
        assert run(sheet, spec, undo=True) == []
    assert not set(BUILD_COLUMNS) & set(sheet.header())
    check_sync(sheet, slots=sls.LEGACY_SLOT_HEADERS)  # undone: as before the weekend

    assert run(sheet, LINEUPS) == []  # and it can be applied again, Lineups first this time
    check_sync(sheet, slots=sls.SIM_SLOT_HEADERS)


def test_undoing_keeps_every_player_number_that_was_there():
    sheet = Week()
    before = sheet.read_tab("Lineups"), sheet.read_tab("Player Pool")
    for spec in (POOL, LINEUPS):
        run(sheet, spec)
    for spec in (POOL, LINEUPS):
        run(sheet, spec, undo=True)
    assert (sheet.read_tab("Lineups"), sheet.read_tab("Player Pool")) == before


def test_a_sync_and_the_apply_can_never_run_at_the_same_moment():
    """The run lock: every step of the apply is a writer, so a sync waits for it and it for a sync."""
    for command in ("sync", "setup build-columns", "setup pool-rows", "setup polish", "setup build-views"):
        assert any(w == command or w == f"dfs {command}" for w in run_lock.WRITERS), command


@pytest.mark.parametrize("bad", [["CalPts", "vs Price"], ["CalPts", "CashOwn", "vs Price", "GppOwn"]])
def test_a_half_done_tab_is_a_failure_doctor_names(bad):
    header = ["Name", *bad, "Val"]
    assert failures(_check_build_columns("Lineups", header))
