"""The money side of the close: Season following the Bankroll tab after the close (`dfs week close
--money-only`), the line that says when they differ, and the bets with no result. In-memory sheets driven
through the real commands (`tests/test_slate_money.py`'s Sheet)."""

import copy

import pytest
import typer

from dfs import cli, season_check, season_edits, week_inputs
from dfs.config import BankrollConfig, Config
from dfs.season import WeekBankrollNet, WeekClose
from dfs.step_timer import StepTimer, clock
from tests.test_slate_money import CASH, GPP, SEASON, _cfg, season  # noqa: F401 - the fixture

BETS = {"header_row": 16, "first_row": 17, "last_row": 36}


@pytest.fixture
def money(season, tmp_path, monkeypatch):  # noqa: F811
    """Week 11's sheet, closed by the real close; the tool's record of its Season writes in a temp file."""
    sheets, csv = season
    path = tmp_path / "season_written.json"
    monkeypatch.setattr(season_edits.load, "__defaults__", (path,))
    monkeypatch.setattr(season_edits.save, "__defaults__", (path,))
    monkeypatch.setattr(cli, "_save_bankroll_health", lambda *a, **k: None)
    w11 = sheets["W11"]
    row = w11.season_row("11")
    for col in "BCFGH":
        w11.cells["Season"].pop(f"{col}{row}", None)
    cfg = _cfg("W11", None, None)
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: cfg)
    cli._sync_bankroll_from_csv(cfg, csv, close=True)
    assert w11.cells["Season"][f"F{row}"] == 105.0
    return sheets, cfg, row


def _money_only(**kw):
    args = {"csv": None, "week": None, "research": False, "monthly": False, "slate_key": "main"}
    cli.week_close(**{**args, "money_only": True, **kw})


def _snapshot(sheet):
    return copy.deepcopy(sheet.cells)


def test_a_bet_fixed_after_the_close_reaches_season_and_only_season(money, capsys):
    sheets, _, row = money
    w11 = sheets["W11"]
    w11.cells["Bankroll"]["D39"] = 17.5  # the boost he types after the close
    before = _snapshot(w11)
    _money_only()
    after = w11.cells
    assert (after["Season"][f"B{row}"], after["Season"][f"F{row}"]) == (12.5, 112.5)
    changed = {
        (tab, cell)
        for tab in after
        for cell in after[tab].keys() | before[tab].keys()
        if after[tab].get(cell) != before[tab].get(cell)
    }
    assert {tab for tab, _ in changed if tab != "Bankroll"} == {"Season"}
    assert all(cell in ("B2", "H12") for tab, cell in changed if tab == "Bankroll")  # its own formulas
    out = capsys.readouterr().out
    assert "Cash Net 5.00 -> 12.50" in out and "agree on Week 11 (ending 112.50)" in out


def test_it_never_writes_the_close_record(money):
    _, _, _ = money
    path = week_inputs.input_path("close", SEASON, 11)
    assert not path.exists()
    _money_only()
    assert not path.exists()


def test_a_season_cell_he_typed_is_kept_and_said(money, capsys):
    sheets, _, row = money
    w11 = sheets["W11"]
    w11.cells["Season"][f"B{row}"] = 9.0  # his own number on Season
    w11.cells["Bankroll"]["D39"] = 17.5
    _money_only()
    assert w11.cells["Season"][f"B{row}"] == 9.0
    assert w11.cells["Season"][f"F{row}"] == 112.5
    out = " ".join(capsys.readouterr().out.split())
    assert "Cash Net 9.00 against 12.50" in out and "it is kept" in out


def test_an_open_weeks_own_row_is_not_written_and_the_week_before_is(money, monkeypatch, capsys):
    """Week 12 is the live sheet, still open: fixing Week 11's ledger reaches Week 12's Season tab from Week
    11's own sheet, which is only read. Its stale Starting Bankroll is said, never written."""
    sheets, _, row = money
    w11 = sheets["W11"]
    w12 = sheets["W12"] = copy.deepcopy(w11)
    w12.title = "Week 12"
    w12.cells["Bankroll"] = {"B1": 105.0, "A39": "played", "D39": 0.0, "F39": 5.0}
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: _cfg("W12", "W11", None))
    w11.cells["Bankroll"]["D39"] = 17.5
    before = _snapshot(w11)
    _money_only()
    assert w12.cells["Season"][f"F{row}"] == 112.5
    assert f"F{w12.season_row('12')}" not in w12.cells["Season"]
    assert w12.cells["Bankroll"]["B1"] == 105.0
    assert w11.cells["Season"] == before["Season"]
    out = " ".join(capsys.readouterr().out.split())
    assert "Week 12 is not closed yet" in out
    assert "Week 12 starts from 105.00, but Week 11 ended at 112.50" in out


def test_it_goes_alone_and_on_its_own_week_only(money, tmp_path):
    sheets, _, _ = money
    before = _snapshot(sheets["W11"])
    for kw in ({"csv": tmp_path / "x.csv"}, {"research": True}, {"monthly": True}, {"week": 10}):
        with pytest.raises(typer.Exit) as stop:
            _money_only(**kw)
        assert stop.value.exit_code == 1
    assert sheets["W11"].cells["Season"] == before["Season"]


# -- the line that says they differ --------------------------------------------------------------------------


def test_the_close_and_the_doctor_say_when_season_and_bankroll_differ(money, capsys):
    sheets, cfg, _ = money
    cli._season_check_after_close(cfg, 11)
    assert "Season and Bankroll agree on Week 11 (ending 105.00)." in capsys.readouterr().out
    assert cli._money_warnings(cfg) == []
    sheets["W11"].cells["Bankroll"]["D39"] = 17.5
    cli._season_check_after_close(cfg, 11)
    line = " ".join(capsys.readouterr().out.split())
    assert "DIFFER on Week 11" in line and "Ending Bankroll 105.00 against 112.50" in line
    assert "`dfs week close --money-only`" in line
    assert [w for w in cli._money_warnings(cfg) if "DIFFER on Week 11" in w]


def test_an_open_week_is_not_compared(money):
    sheets, _, _ = money
    w12 = sheets["W12"]
    w12.cells["Bankroll"].update({"B1": 105.0, "D39": 0.0, "F39": 5.0})
    assert (
        season_check.check(w12, w12, _cfg("W12", None, None).season, BankrollConfig(), 12, season=2026)
        is None
    )


def test_a_blank_and_a_zero_are_not_a_difference():
    row = [16, "", "", "", "", 370.13]
    close = WeekClose(WeekBankrollNet(16, 0.0, 0.0, 0.0, 0.0), None, 370.13)
    assert season_check.differences(row, close, None, other_columns=True) == []


# -- bets with no result -------------------------------------------------------------------------------------


def _with_bets(sheet, rows):
    b = sheet.cells["Bankroll"]
    for c, h in zip("ABCDEF", ("Name", "Odds %", "Odds", "Entered", "Won", "Net"), strict=True):
        b[f"{c}16"] = h
    for i, (name, entered, won) in enumerate(rows):
        for c, v in (("A", name), ("D", entered), ("E", won)):
            if v is not None:
                b[f"{c}{17 + i}"] = v


def test_the_open_bets_are_listed_with_their_stake(season, monkeypatch, capsys):  # noqa: F811
    sheets, _ = season
    w12 = sheets["W12"]
    _with_bets(w12, [("Lions ML", 5.0, 9.5), ("3 leg parlay", 4.48, None), ("Free bet", 0.0, 0.0)])
    raw = _cfg("W12", None, None).model_dump()
    raw["bankroll"] = {"cash": CASH, "gpp": GPP, "bets": BETS}
    cfg = Config.model_validate(raw)
    assert [(b.row, b.name, b.entered) for b in season_check.open_bets(w12, cfg.bankroll)] == [
        (18, "3 leg parlay", 4.48)
    ]
    cli._warn_open_bets(cfg, w12)
    out = " ".join(capsys.readouterr().out.split())
    assert "1 bet ($4.48) has a blank Won cell" in out and "row 18: 3 leg parlay, $4.48" in out
    w12.cells["Bankroll"]["E18"] = 0.0  # a loss, typed as 0, is a result
    cli._warn_open_bets(cfg, w12)
    assert capsys.readouterr().out == ""


def test_a_failed_bet_check_never_stops_the_close(capsys):
    class Broken:
        def read_range(self, *a):
            raise RuntimeError("quota")

    cfg = _cfg("W12", None, None)
    cfg.bankroll.bets = cfg.bankroll.cash
    cli._warn_open_bets(cfg, Broken())
    assert "Could not check the bets" in capsys.readouterr().out


# -- the close's steps ---------------------------------------------------------------------------------------


def test_the_close_warns_first_checks_season_last_and_numbers_every_step(monkeypatch, tmp_path, capsys):
    calls = []

    def stub(name):
        monkeypatch.setattr(cli, name, lambda *a, **k: calls.append(name))

    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: _cfg("W12", None, None))
    monkeypatch.setattr(cli, "SheetsClient", lambda gs: object())
    monkeypatch.setattr(cli, "_resolve_history_csv", lambda cfg, csv: tmp_path / "h.csv")
    monkeypatch.setattr(cli, "_closed_week", lambda cfg, week: 12)
    names = (
        "_warn_open_bets _carry_before_close _sync_bankroll_from_csv _keep_dk_files_before_scoring "
        "_score_results_after_close _contests_after_close _stakes_after_close _contest_plan_after_close "
        "_entered_record_warning _cash_postmortem_after_close _secondary_slates_after_close "
        "_du_line_after_close _plan_k_after_close _season_check_after_close"
    ).split()
    for name in names:
        stub(name)
    cli.week_close(csv=None, week=None, research=False, monthly=False, money_only=False, slate_key="main")
    assert calls == names  # the order the steps depend on
    out = capsys.readouterr().out
    for i in range(1, cli.CLOSE_STEPS + 1):
        assert f"[{i}/{cli.CLOSE_STEPS}]" in out
    assert "Done in 0 s. Slowest first:" in out


def test_the_step_timer_says_what_runs_and_how_long_it_took():
    ticks = iter([0.0, 125.0, 130.0, 138.4])
    said = []
    steps = StepTimer(2, said.append, now=lambda: next(ticks))
    with steps("Scoring"):
        pass
    with steps("Contests"):
        pass
    assert said == [
        "\n[1/2] Scoring...",
        "[1/2] Scoring: 2 min 05 s",
        "\n[2/2] Contests...",
        "[2/2] Contests: 8 s",
    ]
    assert steps.summary() == [
        "Done in 2 min 13 s. Slowest first:",
        "  2 min 05 s  Scoring",
        "         8 s  Contests",
    ]
    assert clock(59.6) == "1 min 00 s"
