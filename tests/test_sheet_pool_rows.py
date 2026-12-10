"""Player Pool's empty rows, folded (`sheet_pool_rows`): never a player hidden, his own open fold kept."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from dfs import cli
from dfs import sheet_pool_rows as spr
from dfs.weekly_reset import PLAYER_POOL_NAME_BLOCKS

BLOCKS = list(PLAYER_POOL_NAME_BLOCKS)
HEADER = ["Pool", "Name", "Pos.", "DK Sal"]


def filled(count, block):
    size = block[1] - block[0] + 1
    return [f"P{i}" for i in range(count)] + [""] * (size - count)


def test_the_fold_starts_three_rows_under_the_last_player_and_a_full_block_has_none():
    block = (3, 19)  # 17 rows
    assert spr.spare_span(block, filled(9, block)) == (15, 19)  # players on 3-11, 12-14 open
    assert spr.spare_span(block, []) is None  # no player yet: every row shows (a new week)
    assert spr.spare_span(block, filled(1, block)) == (9, 19)
    for count in (14, 15, 16, 17):  # three or fewer spare rows: nothing to fold
        assert spr.spare_span(block, filled(count, block)) is None
    # a blank separator between the Both and GPP players is not the end of the block
    assert spr.spare_span(block, ["a", "b", "", "c", "", "d", "e", "f"]) == (14, 19)


@pytest.mark.parametrize("count", range(0, 28))
def test_no_fold_ever_holds_a_player(count):
    for block in BLOCKS:
        n = min(count, block[1] - block[0] + 1)
        span = spr.spare_span(block, filled(n, block))
        assert span is None or (span[0] > block[0] + n - 1 + spr.SPARE_ROWS - 1 and span[1] == block[1])


class Sheet:
    """Player Pool: names per block, row groups and hidden rows, answering `send_requests` as Google does."""

    def __init__(self, counts=(9, 10, 18, 11, 10), groups=()):
        self.names = [filled(n, b) for n, b in zip(counts, BLOCKS, strict=True)]
        self.groups = [dict(g) for g in groups]
        self.hidden: set[int] = set()
        self.sent, self.cells, self.formats = [], {}, []
        for g in self.groups:
            if g["collapsed"]:
                self.hidden |= set(range(g["start"], g["end"] + 1))

    def describe(self):
        return "Week 14", "https://example.invalid/sheet"

    def tab_gid(self, tab):
        return 5

    def read_range(self, tab, a1):
        if a1 == "A2:2":
            return [HEADER]
        assert a1 == f"B{BLOCKS[0][0]}:B{BLOCKS[-1][1]}"
        out = {}
        for block, names in zip(BLOCKS, self.names, strict=True):
            out.update(dict(enumerate(names, start=block[0])))
        return [[out.get(r, "")] for r in range(BLOCKS[0][0], BLOCKS[-1][1] + 1)]

    def read_formula(self, tab, a1):
        return [[self.cells.get(a1.split(":")[0], "")]]

    def read_row_groups(self, tab):
        return [dict(g) for g in self.groups]

    def update_ranges(self, tab, updates):
        self.cells.update({k: v[0][0] for k, v in updates.items()})

    def format_range(self, tab, a1, fmt):
        self.formats.append(a1)

    def send_requests(self, requests):
        self.sent.append(requests)
        for request in requests:
            ((kind, body),) = request.items()
            rng = body.get("range") or body["dimensionGroup"]["range"]
            assert rng["sheetId"] == 5 and rng["dimension"] == "ROWS"
            first, last = rng["startIndex"] + 1, rng["endIndex"]
            if kind == "deleteDimensionGroup":
                self.groups = [g for g in self.groups if (g["start"], g["end"]) != (first, last)]
            elif kind == "updateDimensionProperties":
                self.hidden -= set(range(first, last + 1))
            elif kind == "addDimensionGroup":
                self.groups.append({"start": first, "end": last, "depth": 1, "collapsed": False})
            elif kind == "updateDimensionGroup":
                g = next(g for g in self.groups if (g["start"], g["end"]) == (first, last))
                g["collapsed"] = body["dimensionGroup"]["collapsed"]
                if g["collapsed"]:
                    self.hidden |= set(range(first, last + 1))

    def player_rows(self):
        return {
            block[0] + i
            for block, names in zip(BLOCKS, self.names, strict=True)
            for i, name in enumerate(names)
            if name
        }


def test_setting_it_up_hides_only_empty_rows_and_a_second_run_writes_nothing():
    sheet = Sheet()
    spr.apply(sheet, spr.make_plan(sheet, "Player Pool"))
    assert len(sheet.sent) == 1 and sheet.hidden
    assert not sheet.hidden & sheet.player_rows()
    assert [(g["start"], g["end"]) for g in sheet.groups] == [
        (15, 19), (34, 42), (65, 70), (86, 88), (103, 109),
    ]  # fmt: skip
    spr.write_hidden_cells(sheet, "Player Pool")
    assert spr.refresh(sheet, "Player Pool") is None and len(sheet.sent) == 1


def set_up(sheet):
    """`dfs setup pool-rows --write`."""
    spr.apply(sheet, spr.make_plan(sheet, "Player Pool"))
    spr.write_hidden_cells(sheet, "Player Pool")
    return sheet


def test_a_sync_shows_a_player_who_landed_in_a_folded_row():
    sheet = set_up(Sheet())
    for count in (12, 15, 17, 3, 0):  # more than the open rows, full, then fewer again
        sheet.names[0] = filled(count, BLOCKS[0])
        spr.refresh(sheet, "Player Pool")
        assert not sheet.hidden & sheet.player_rows(), count
        assert all(g["end"] <= 109 for g in sheet.groups)


def test_a_new_week_from_an_empty_template_shows_every_row_until_the_first_sync_with_players():
    sheet = set_up(Sheet(counts=(0, 0, 0, 0, 0)))
    assert sheet.sent == [] and sheet.groups == []
    for block, count in zip(range(5), (9, 10, 18, 11, 10), strict=True):
        sheet.names[block] = filled(count, BLOCKS[block])
    assert not sheet.hidden & sheet.player_rows()
    assert "30 empty rows folded" in spr.refresh(sheet, "Player Pool")
    assert not sheet.hidden & sheet.player_rows()
    sheet.names = [filled(0, b) for b in BLOCKS]  # the next week's copy, cleared
    spr.refresh(sheet, "Player Pool")
    assert sheet.groups == [] and sheet.hidden == set()


def test_a_fold_he_opened_stays_open_and_the_others_follow_the_pool():
    sheet = set_up(Sheet())
    sheet.groups[0]["collapsed"] = False
    sheet.hidden -= set(range(15, 20))
    assert spr.refresh(sheet, "Player Pool") is None  # the folds fit: nothing is written
    sheet.names[0] = filled(10, BLOCKS[0])
    assert "rows folded" in spr.refresh(sheet, "Player Pool")
    group = next(g for g in sheet.groups if g["end"] == 19)
    assert group == {"start": 16, "end": 19, "depth": 1, "collapsed": False}


def test_a_sync_changes_nothing_on_a_sheet_that_was_never_set_up():
    sheet = Sheet()
    assert spr.refresh(sheet, "Player Pool") is None and sheet.sent == []
    own = [{"start": 112, "end": 115, "depth": 1, "collapsed": True}]  # his own group, under the blocks
    sheet = Sheet(groups=own)
    assert spr.refresh(sheet, "Player Pool") is None and sheet.sent == []


def test_a_row_group_of_his_own_over_the_players_stops_it():
    sheet = Sheet(groups=[{"start": 3, "end": 40, "depth": 1, "collapsed": False}])
    plan = spr.make_plan(sheet, "Player Pool")
    assert not plan.changed and "left alone" in plan.notes[0]


def test_undo_shows_every_row_again():
    sheet = Sheet()
    spr.apply(sheet, spr.make_plan(sheet, "Player Pool"))
    spr.apply(sheet, spr.make_plan(sheet, "Player Pool", undo=True))
    assert sheet.groups == [] and sheet.hidden == set()


def test_the_line_under_a_block_counts_the_players_that_do_not_show():
    assert spr.hidden_formula((3, 19), "G") == (
        "=IF(COUNT($G$3:$G$19)-SUBTOTAL(102,$G$3:$G$19)>0,"
        'COUNT($G$3:$G$19)-SUBTOTAL(102,$G$3:$G$19)&" hidden: press the + at the left","")'
    )
    sheet = Sheet()
    spr.write_hidden_cells(sheet, "Player Pool")
    assert list(sheet.cells) == ["B20", "B43", "B71", "B89", "B110"]  # the blank row under each block
    assert all("$D$" in f for f in sheet.cells.values())  # DK Sal, by its header
    spr.write_hidden_cells(sheet, "Player Pool")  # its own formula is not in the way
    sheet.cells["B43"] = "my note"
    with pytest.raises(spr.PoolRowsError, match="my note"):
        spr.write_hidden_cells(sheet, "Player Pool", undo=True)


def test_a_failure_never_fails_a_sync(capsys):
    cfg = SimpleNamespace(lineups=SimpleNamespace(player_pool_tab="Player Pool"))
    cli._refold_pool_rows(cfg, SimpleNamespace())  # a client that can read nothing
    assert "not folded again" in capsys.readouterr().out


def test_the_command_is_a_dry_run_until_write(monkeypatch):
    sheet = Sheet()
    cfg = SimpleNamespace(
        google_sheets=SimpleNamespace(model_copy=lambda update: update),
        lineups=SimpleNamespace(player_pool_tab="Player Pool"),
    )
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: cfg)
    monkeypatch.setattr(cli, "SheetsClient", lambda gs: sheet)
    result = CliRunner().invoke(cli.app, ["setup", "pool-rows", "--sheet-id", "abc"])
    assert result.exit_code == 0 and "Nothing written" in result.output and sheet.sent == []
    result = CliRunner().invoke(cli.app, ["setup", "pool-rows", "--write"])
    assert result.exit_code == 0, result.output
    assert len(sheet.sent) == 1 and "B20" in sheet.cells
