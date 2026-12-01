"""Sam's hand edits to the Season tab always win (Dec batch, item 2): a re-read or a close never overwrites a
Season cell he changed; it says so instead. Everything runs against an in-memory sheet and a temp record."""

import pytest

from dfs import season, season_edits
from dfs.config import SeasonConfig
from dfs.sheet_bankroll_view import WeeklyBettingStats
from tests.test_other_sports import Grid

CFG = SeasonConfig(tab="Season", header_row=1, first_row=2, last_row=20)


@pytest.fixture
def record(tmp_path, monkeypatch):
    path = tmp_path / "season_written.json"
    monkeypatch.setattr(season_edits, "WRITTEN_FILE", path)
    monkeypatch.setattr(season_edits.load, "__defaults__", (path,))
    monkeypatch.setattr(season_edits.save, "__defaults__", (path,))
    return path


def tab(**cells):
    base = {"A2": 10, "A3": 11, "A4": "12 Thu", "A5": 12, "A7": "Year to date"}
    base.update(cells)
    return Grid({"Season": base})


def close(week=11, key="main", cash=72.6, gpp=82.0, betting_net=39.30, ending=394.12):
    totals = season.WeekBankrollNet(week, cash, 95.0, gpp, 90.0, 0.0, 0.0, key)
    stats = WeeklyBettingStats(13, 11, 2, 0, 186.27, betting_net, 8.9)
    return season.WeekClose(totals, stats, ending)


def write(grid, c, kept):
    return season.write_week_close(grid, CFG, c, other_columns=True, season=2026, kept=kept)


def test_decide_keeps_a_value_the_tool_never_wrote():
    current = {"D": 40.0, "F": 383.40, "B": 0.0}
    new = {"D": 39.30, "F": 394.12, "B": 72.6}
    write_, kept = season_edits.decide("11", current, new, {"D": [27.58], "F": [383.40]})
    assert write_ == {"F": 394.12, "B": 72.6}  # F was the tool's 383.40; B was blank-as-zero
    assert [(k.column, k.yours, k.ledger) for k in kept] == [("D", 40.0, 39.30)]
    assert kept[0].line() == "Season 11 Betting Net: yours 40.00, the Bankroll says 39.30 (kept yours)"


def test_a_row_with_no_record_is_kept_and_said_never_overwritten():
    """Sam, Dec 1: a cell the tool has no record of writing is kept (Week 8's promos); blank / 0 fill."""
    current = {"C": -48.0, "H": 101.0, "B": 0.0, "D": ""}
    new = {"C": -53.5, "H": 104.0, "B": 12.0, "D": 5.0}
    write_, kept = season_edits.decide("8", current, new, None)
    assert write_ == {"B": 12.0, "D": 5.0}
    assert [k.line() for k in kept] == [
        "Season 8 GPP Net: yours -48.00, the Bankroll says -53.50 (kept: no record the tool wrote it; "
        "clear the cell to take the Bankroll's)",
        "Season 8 GPP Risked: yours 101.00, the Bankroll says 104.00 (kept: no record the tool wrote it; "
        "clear the cell to take the Bankroll's)",
    ]


def test_an_unrecorded_cell_stays_kept_until_sam_clears_it_then_fills_and_is_recorded(record):
    """The first pass keeps an old row's cell; later passes keep it again (still no record of it); once Sam
    clears it the re-read writes the Bankroll's value, and from then on it moves with the Bankroll."""
    grid = tab(F3=383.40)  # written by the close before the record existed; Sam's Bankroll now says 394.12
    kept: list = []
    write(grid, close(), kept)
    assert grid.cells["Season"]["F3"] == 383.40
    assert [k.column for k in kept] == ["F"] and kept[0].unrecorded
    kept = []
    write(grid, close(), kept)
    assert grid.cells["Season"]["F3"] == 383.40 and [k.column for k in kept] == ["F"]
    grid.cells["Season"]["F3"] = ""  # Sam clears the stale tool value
    kept = []
    write(grid, close(), kept)
    assert grid.cells["Season"]["F3"] == 394.12 and kept == []
    kept = []
    write(grid, close(ending=395.0), kept)  # the Bankroll moves again: the tool's own value follows it
    assert grid.cells["Season"]["F3"] == 395.0 and kept == []


def test_the_reread_moves_what_the_tool_wrote_and_keeps_what_sam_typed(record):
    """Week 11: the close wrote betting 27.58 / ending 383.40; Sam then settled bets on Week 11's Bankroll
    (39.30 / 394.12) and also typed his own Cash Net on the Season row. The re-read takes the Bankroll's
    betting and ending and leaves his Cash Net."""
    grid = tab()
    kept: list = []
    assert write(grid, close(betting_net=27.58, ending=383.40), kept) and kept == []
    assert grid.cells["Season"]["D3"] == 27.58 and grid.cells["Season"]["F3"] == 383.40
    grid.cells["Season"]["B3"] = 70.0  # Sam's own edit on the Season tab
    assert write(grid, close(), kept)
    cells = grid.cells["Season"]
    assert (cells["D3"], cells["F3"]) == (39.30, 394.12)
    assert cells["B3"] == 70.0
    assert [k.line() for k in kept] == [
        "Season 11 Cash Net: yours 70.00, the Bankroll says 72.60 (kept yours)"
    ]


def test_a_slate_row_written_as_zero_before_its_close_is_filled_at_the_next_reread(record):
    """Week 12 main was set up before Thanksgiving was played, so its '12 Thu' row was written as $0 and an
    ending of $394.12; once Thanksgiving closes, the re-read fills it (GPP -90, ending 366.92)."""
    grid = tab()
    kept: list = []
    write(grid, close(week=12, key="thu", cash=0.0, gpp=0.0, betting_net=0.0, ending=394.12), kept)
    write(grid, close(week=12, key="thu", cash=0.0, gpp=-90.0, betting_net=62.8, ending=366.92), kept)
    cells = grid.cells["Season"]
    assert (cells["C4"], cells["D4"], cells["F4"]) == (-90.0, 62.8, 366.92) and kept == []


def test_without_the_guard_arguments_the_write_is_unchanged(record):
    grid = tab(B3=70.0)
    assert season.write_week_close(grid, CFG, close(), other_columns=True)
    assert grid.cells["Season"]["B3"] == 72.6
    assert not record.exists()


def test_the_close_prints_the_whole_keep_list_with_a_count(monkeypatch):
    from rich.console import Console

    from dfs import cli

    out = Console(record=True, width=200)
    monkeypatch.setattr(cli, "console", out)
    cli._print_kept_season_edits(
        [
            season_edits.KeptEdit("8", "C", -48.0, -53.5, unrecorded=True),
            season_edits.KeptEdit("11", "B", 70.0, 72.6),
        ]
    )
    lines = out.export_text().splitlines()
    assert lines[0] == (
        "Season: 2 cell(s) kept as they are (your edits win); 1 with no record the tool wrote them: "
        "clear any that is a stale tool value:"
    )
    assert lines[1].startswith("Season 8 GPP Net: yours -48.00") and lines[2].endswith("(kept yours)")
    cli._print_kept_season_edits([])
    assert out.export_text() == ""
