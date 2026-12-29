"""The money side of the close: Season following the Bankroll tab after the close (`dfs week close
--money-only`), the line that says when they differ, and the bets with no result. In-memory sheets driven
through the real commands (`tests/test_slate_money.py`'s Sheet)."""

import copy
from datetime import UTC, datetime

import pytest
import requests
import typer
from gspread.exceptions import APIError

from dfs import cli, closed_week, season_check, season_edits, week_inputs
from dfs.config import BankrollConfig, Config
from dfs.season import WeekBankrollNet, WeekClose, bankroll_number, read_week_close
from dfs.sheets import SheetsError
from dfs.step_timer import StepTimer, clock
from tests.test_slate_money import CASH, GPP, SEASON, Sheet, _cfg, season  # noqa: F401 - the fixture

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


# -- what the review of the fix batch found ------------------------------------------------------------------


def _week12(sheets, monkeypatch, thu=None):
    """Week 12, open, as the live sheet after Week 11 (and Thanksgiving's sheet between them)."""
    w12 = sheets["W12"] = copy.deepcopy(sheets["W11"])
    w12.title = "Week 12"
    w12.cells["Bankroll"] = {"B1": 105.0, "A39": "played", "D39": 0.0, "F39": 5.0}
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: _cfg("W12", "W11", thu))
    return w12


def test_the_weeks_review_does_not_make_an_open_week_closed(money, monkeypatch, capsys):
    """`dfs week review` saves the `close` input for an open week too."""
    sheets, _, _ = money
    w12 = _week12(sheets, monkeypatch)
    SHEETS.clear()
    SHEETS.update(sheets)
    week_inputs.save_input("close", {"x": 1}, season=SEASON, week=12)
    try:
        before = {c: w12.cells["Season"].get(f"{c}{w12.season_row('12')}") for c in "BCDFGH"}
        _as_typed(monkeypatch)
        assert {c: w12.cells["Season"].get(f"{c}{w12.season_row('12')}") for c in "BCDFGH"} == before
    finally:
        week_inputs.input_path("close", SEASON, 12).unlink(missing_ok=True)
    assert "Week 12 is not closed yet" in capsys.readouterr().out


@pytest.mark.parametrize("cell", ["H12", "D13", "B2"])
@pytest.mark.parametrize("bad", ["#VALUE!", "#REF!", "tbd"])
def test_a_broken_bankroll_total_is_never_written_as_zero(money, monkeypatch, capsys, cell, bad):
    sheets, cfg, row = money
    w11 = sheets["W11"]
    w11.cells["Bankroll"]["D39"] = 17.5
    real = w11._read
    monkeypatch.setattr(
        w11, "_read", lambda tab, a1: [[bad]] if (tab, a1) == ("Bankroll", cell) else real(tab, a1)
    )
    before = copy.deepcopy(w11.cells["Season"])
    with pytest.raises(typer.Exit) as stop:
        _money_only()
    assert stop.value.exit_code == 1 and w11.cells["Season"] == before
    out = " ".join(capsys.readouterr().out.split())
    assert f"Bankroll!{cell} holds" in out and bad in out and "agree" not in out
    assert any(f"Bankroll!{cell}" in w for w in cli._money_warnings(cfg))


def test_a_blank_ending_is_never_agreement(money, monkeypatch, capsys):
    sheets, cfg, row = money
    w11 = sheets["W11"]
    real = w11._read
    monkeypatch.setattr(w11, "_read", lambda t, a1: [] if (t, a1) == ("Bankroll", "B2") else real(t, a1))
    with pytest.raises(typer.Exit):
        _money_only()
    out = " ".join(capsys.readouterr().out.split())
    assert "blank Ending Bankroll" in out and "agree" not in out
    assert w11.cells["Season"][f"F{row}"] == 105.0  # the last good one stays
    assert any("blank Ending Bankroll" in w for w in cli._money_warnings(cfg))


@pytest.mark.parametrize(
    ("value", "number"),
    [
        ("", None),
        (None, None),
        ("  ", None),
        (0, 0.0),
        (-8.58, -8.58),
        ("$1,234.50", 1234.5),
        ("($5.00)", -5.0),
        ("$(5.00)", -5.0),
        ("-$5", -5.0),
        ("$-5.25", -5.25),
        ("\u22125", -5.0),
        ("12%", 0.12),
        ("$ -", 0.0),
        (".5", 0.5),
    ],
)
def test_money_text_still_parses(value, number):
    assert bankroll_number(value, "Bankroll!B2") == (None if number is None else pytest.approx(number))


@pytest.mark.parametrize("value", ["#VALUE!", "#N/A", "nan", "inf", "tbd", "1-1-1", True])
def test_what_is_not_money_names_its_cell(value):
    with pytest.raises(SheetsError, match="Bankroll!B2 holds"):
        bankroll_number(value, "Bankroll!B2")


def test_an_error_in_the_betting_ledger_is_not_an_open_bet(season):  # noqa: F811
    sheets, _ = season
    w12 = sheets["W12"]
    _with_bets(w12, [("Lions ML", 5.0, "#REF!")])
    bank = BankrollConfig.model_validate({"cash": CASH, "gpp": GPP, "bets": BETS})
    with pytest.raises(SheetsError, match="Bankroll!E17"):
        read_week_close(w12, bank, 12)


def test_an_error_on_season_is_not_a_zero():
    row = [16, "#REF!", "", "", "", 370.13]
    close = WeekClose(WeekBankrollNet(16, 0.0, 0.0, 0.0, 0.0), None, 370.13)
    (d,) = season_check.differences(row, close, None, other_columns=True)
    assert d.column == "B" and "#REF!" in d.text()


def _as_typed(monkeypatch):
    """`dfs week close --money-only` as the entry point runs it: named to the closed-week guard, which every
    fake sheet asks before a write, as the real client does."""
    cfg = cli._load_config_or_exit()
    monkeypatch.setattr("dfs.config.load_base_config", lambda: cfg)
    real = Sheet.update_range

    def guarded(self, tab, a1, rows):
        closed_week.refuse_write(next(k for k, v in SHEETS.items() if v is self), self.title)
        return real(self, tab, a1, rows)

    monkeypatch.setattr(Sheet, "update_range", guarded)
    with closed_week.running("dfs week close --money-only"):
        _money_only()


SHEETS: dict = {}


@pytest.fixture
def closed_11(money):
    """Week 11 recorded as closed by a real close, on its own sheet."""
    sheets, _, row = money
    SHEETS.clear()
    SHEETS.update(sheets)
    after = datetime(2026, 11, 24, 15, tzinfo=UTC)
    assert closed_week.record(SEASON, 11, sheet_id="W11", title="Week 11", now=after)
    return sheets, row


def _records():
    return sorted(p.name for p in closed_week.record_path(SEASON, 1).parent.glob("*"))


def test_money_only_may_write_the_week_just_closed(closed_11, monkeypatch):
    sheets, row = closed_11
    sheets["W11"].cells["Bankroll"]["D39"] = 17.5
    record = closed_week.record_path(SEASON, 11).read_text()
    _as_typed(monkeypatch)
    assert sheets["W11"].cells["Season"][f"F{row}"] == 112.5
    assert _records() == ["2026-wk11.json"] and closed_week.record_path(SEASON, 11).read_text() == record


def test_money_only_is_refused_on_an_older_closed_sheet(closed_11, monkeypatch, capsys):
    sheets, _ = closed_11
    closed_week.record(SEASON, 12, title="Week 12", now=datetime(2026, 12, 1, 15, tzinfo=UTC))
    sheets["W11"].cells["Bankroll"]["D39"] = 17.5
    before = copy.deepcopy(sheets["W11"].cells["Season"])
    with pytest.raises(typer.Exit) as stop:
        _as_typed(monkeypatch)
    assert stop.value.exit_code == 1 and sheets["W11"].cells["Season"] == before
    out = " ".join(capsys.readouterr().out.split())
    assert "Week 11 is closed" in out and "Nothing changed" in out and "Could not read" not in out


def test_results_layout_is_one_of_the_guarded_writers():
    """Item 3's sheet step: refused on a closed sheet when it writes, free to look."""
    assert closed_week.writes_sheet("dfs setup results-layout --write", dry_by_default=True)
    assert not closed_week.writes_sheet("dfs setup results-layout", dry_by_default=True)


def test_money_only_on_an_open_week_records_nothing_as_closed(closed_11, monkeypatch):
    """The live sheet is Week 12, open: Week 11's money reaches it, Week 11's own sheet is only read."""
    sheets, row = closed_11
    w12 = _week12(sheets, monkeypatch)
    SHEETS.update(sheets)
    sheets["W11"].cells["Bankroll"]["D39"] = 17.5
    before = copy.deepcopy(sheets["W11"].cells["Season"])
    _as_typed(monkeypatch)
    assert w12.cells["Season"][f"F{row}"] == 112.5 and sheets["W11"].cells["Season"] == before
    assert _records() == ["2026-wk11.json"] and not closed_week.is_closed(SEASON, 12)


def test_a_closed_weeks_ending_he_cleared_is_filled_again(closed_11, monkeypatch):
    """The advice for a kept cell is "clear it": the close record still says the week was closed."""
    sheets, row = closed_11
    del sheets["W11"].cells["Season"][f"F{row}"]
    _as_typed(monkeypatch)
    assert sheets["W11"].cells["Season"][f"F{row}"] == 105.0


def test_an_open_thanksgiving_is_left_for_its_own_close(money, monkeypatch, capsys):
    sheets, _, row = money
    w12 = _week12(sheets, monkeypatch, thu="THU")
    thu = sheets["THU"]
    thu.title = "Week 12 Thanksgiving"
    thu.cells["Bankroll"].update({"B1": 105.0, "A39": "open entry", "F39": 5.0})
    sheets["W11"].cells["Bankroll"]["D39"] = 17.5
    before = _snapshot(thu)
    _money_only()
    assert "12 Thu" not in w12.labels()  # no row made for it, so no Ending
    assert w12.cells["Season"][f"F{row}"] == 112.5  # the main week before it is still copied
    assert thu.cells["Season"] == before["Season"]
    assert "Week 12 Thu is not closed yet" in capsys.readouterr().out


def _api_error():
    response = requests.Response()
    response.status_code = 429
    response._content = b'{"error": {"code": 429, "message": "Quota exceeded"}}'
    return APIError(response)


@pytest.mark.parametrize("error", [_api_error(), requests.ConnectionError("connection reset")])
@pytest.mark.parametrize("where", [("Season", "read"), ("Bankroll", "read"), ("Season", "write")])
def test_a_google_error_is_one_line_and_exit_1(money, monkeypatch, capsys, error, where):
    sheets, _, _ = money
    w11 = sheets["W11"]
    w11.cells["Bankroll"]["D39"] = 17.5
    tab, what = where
    name = "_read" if what == "read" else "update_range"
    real = getattr(w11, name)

    def fail(t, *a, **k):
        if t == tab:
            raise error
        return real(t, *a, **k)

    monkeypatch.setattr(w11, name, fail)
    with pytest.raises(typer.Exit) as stop:
        _money_only()
    assert stop.value.exit_code == 1
    out = capsys.readouterr().out
    said = "Could not read the sheet" if what == "read" else "could not refresh week 11's row"
    assert said in out and ("Quota exceeded" in out or "connection reset" in out)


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
        "_warn_open_slates _warn_open_bets _carry_before_close _sync_bankroll_from_csv _record_week_closed "
        "_keep_dk_files_before_scoring "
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
