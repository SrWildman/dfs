"""A closed week's sheet is never written (`closed_week`): what counts as closed, which sheet is which week,
who may still write, and the two places it is enforced (the entry point and the Sheets client)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import typer
from typer.testing import CliRunner

from dfs import cli, closed_week, nfl_calendar, paths, perf, run_lock, slate, week_writes
from dfs.config import Config
from dfs.sheets import ClosedWeekError, SheetsClient

SEASON = 2026
AFTER_SUNDAY = datetime(2026, 12, 21, 15, 0, tzinfo=UTC)  # the Monday of Week 15


@pytest.fixture(autouse=True)
def december(monkeypatch):
    monkeypatch.setattr(nfl_calendar, "current_season", lambda today=None: SEASON)
    monkeypatch.setattr(nfl_calendar, "current_week", lambda today=None: 17)


@pytest.fixture
def config(monkeypatch):
    """config.toml with the live sheet LIVE and, on request, a Thanksgiving sheet."""

    def set_to(sheet_id="LIVE", thu=None):
        cfg = Config.model_validate(
            {
                "google_sheets": {"sheet_id": sheet_id, "credentials_file": "c.json", "tab_mappings": {}},
                "slates": {"thu": {"sheet_id": thu, "week": 12}} if thu else {},
            }
        )
        load = lambda: cfg  # noqa: E731
        load.cache_clear = lambda: None
        monkeypatch.setattr("dfs.config.load_base_config", load)
        monkeypatch.setattr("dfs.config.load_config", load)
        return cfg

    set_to()
    return set_to


def legacy_close(week, key="main"):
    path = slate.root(key) / "week" / "inputs" / f"{SEASON}-wk{week:02d}-close.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"saved_at": "2026-12-14T15:00:00+00:00"}))


# -- the record ------------------------------------------------------------------------------------


def test_a_close_is_recorded_with_its_sheet():
    path = closed_week.record(SEASON, 15, sheet_id="W15", title="Week 15", now=AFTER_SUNDAY)
    assert path == paths.DATA_DIR / "week" / "closed" / "2026-wk15.json"
    rec = closed_week.closed_weeks(SEASON)[15]
    assert (rec.sheet_id, rec.title, rec.name) == ("W15", "Week 15", "Week 15")


@pytest.mark.parametrize(
    ("at", "over"),
    [
        (datetime(2026, 12, 17, 15, 0, tzinfo=UTC), False),  # Thursday of Week 15
        (datetime(2026, 12, 21, 0, 30, tzinfo=UTC), False),  # Sunday 7:30 pm ET
        (datetime(2026, 12, 21, 1, 30, tzinfo=UTC), True),  # Sunday 8:30 pm ET
        (AFTER_SUNDAY, True),
    ],
)
def test_a_close_run_before_the_games_are_over_closes_nothing(at, over):
    saved = closed_week.record(SEASON, 15, sheet_id="W15", title="Week 15", now=at)
    assert (saved is not None) == over and closed_week.is_closed(SEASON, 15) == over


def test_a_slates_week_is_over_the_day_after_its_day():
    with slate.active("thu"):
        assert not closed_week.week_is_over(SEASON, 12, now=datetime(2026, 11, 27, 3, 0, tzinfo=UTC))
        assert closed_week.week_is_over(SEASON, 12, now=datetime(2026, 11, 27, 12, 0, tzinfo=UTC))


def test_closing_an_earlier_week_by_hand_never_names_the_sheet_it_ran_on(config):
    """`week close --week 15` with config.toml on Week 17's sheet: Week 17's sheet stays open."""
    closed_week.record(SEASON, 15, sheet_id="LIVE", title="Week 17", now=AFTER_SUNDAY)
    assert closed_week.closed_sheet("LIVE", "Week 17") is None
    assert closed_week.closed_sheet("OLD", "Week 15").week == 15


def test_the_old_close_file_counts_only_for_the_weeks_before_the_record_existed():
    legacy_close(4)
    legacy_close(16)
    legacy_close(17)  # `dfs week review` writes this one too: no proof of a close
    closed = closed_week.closed_weeks(SEASON)
    assert set(closed) == {1, 2, 3, 4, 16}  # 1-3 were closed before the tool saved anything
    assert not closed_week.is_closed(SEASON, 17)


def test_past_weeks_never_closed_are_named():
    legacy_close(13)
    legacy_close(14)
    (paths.DATA_DIR / "week" / "inputs" / "2026-wk15-calls.json").write_text("{}")
    assert closed_week.never_closed(SEASON, 17) == [15, 16]
    closed_week.record(SEASON, 15, now=AFTER_SUNDAY)
    assert closed_week.never_closed(SEASON, 17) == [16]


def test_a_first_week_with_nothing_saved_names_no_week():
    assert closed_week.never_closed(SEASON, 9) == []


# -- which sheet is closed -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sheet_id", "title", "closed"),
    [
        ("W14", "Week 14", True),
        ("W14", "Renamed by hand", True),  # by its id
        ("ANY", "Week 13", True),  # an older record has no id: by its title
        ("LIVE", "Week 17", False),
        ("TPL", "Template", False),
        ("TPL", "DFS Template (Week 14 layout)", False),
        ("NEW", "Copy of Week 14", False),  # the new week's sheet, before it is titled
        ("SEASON", "Season 2026", False),
    ],
)
def test_the_sheet_is_known_by_its_id_or_its_title(config, sheet_id, title, closed):
    legacy_close(13)
    closed_week.record(SEASON, 14, sheet_id="W14", title="Week 14", now=AFTER_SUNDAY)
    assert (closed_week.closed_sheet(sheet_id, title) is not None) == closed


def test_the_thanksgiving_sheet_is_closed_by_its_own_record(config):
    config(thu="THU")
    legacy_close(12)  # Week 12's main slate closed: not Thanksgiving's record
    assert closed_week.closed_sheet("THU", "Week 12 Thanksgiving") is None
    legacy_close(12, "thu")
    assert closed_week.closed_sheet("THU", "Week 12 Thanksgiving").key == "thu"
    config()  # and once config.toml no longer names it
    assert closed_week.closed_sheet("THU", "Week 12 Thanksgiving").key == "thu"
    assert closed_week.closed_sheet("FRI", "Week 12 Black Friday") is None  # another slate of that week


# -- who may still write ---------------------------------------------------------------------------


def refused(command, sheet_id="LIVE", title="Week 16"):
    with closed_week.running(command):
        try:
            closed_week.refuse_write(sheet_id, title)
        except ClosedWeekError as e:
            return str(e)
    return ""


def test_everything_but_the_close_is_refused_and_told_what_to_run(config):
    legacy_close(16)
    for command in ("dfs sync --live", "dfs lineups suggest", "dfs setup polish", "dfs week serve", None):
        assert refused(command).startswith("Week 16 is closed: run `dfs week new` first.")


@pytest.mark.parametrize(
    "command",
    ["dfs week close", "dfs week close --money-only", "dfs week close --research", "dfs results update"],
)
def test_the_close_and_its_follow_ups_may_write_the_week_just_closed(config, command):
    legacy_close(16)
    assert refused(command) == ""


def test_the_close_may_not_write_an_older_sheet_or_one_config_has_left(config):
    legacy_close(14)
    legacy_close(16)
    assert "Week 14 is closed" in refused("dfs week close", "LIVE", "Week 14")  # not the newest
    assert "read only" in refused("dfs results update", "W16", "Week 16")  # --sheet-id at last week's sheet


def test_an_open_week_is_written_by_anything(config):
    legacy_close(16)
    assert refused("dfs sync", title="Week 17") == ""


# -- the two places it is enforced -----------------------------------------------------------------


def test_every_writing_command_is_placed():
    """A new command that takes the run lock must say whether it writes the weekly sheet."""
    not_the_weekly_sheet = {
        "dfs backtest", "dfs contests analyze", "dfs contests dupes", "dfs contests plan", "dfs export",
        "dfs model fetch", "dfs model train", "dfs news backfill", "dfs odds snapshot", "dfs ownership log",
        "dfs plays", "dfs research fetch", "dfs research refresh", "dfs research run", "dfs sim backtest",
        "dfs sim fit", "dfs sim script", "dfs week review",
        "dfs week new", "dfs week close",  # their own rules
    }  # fmt: skip
    rest = {c for c in run_lock.WRITERS if not c.startswith(("dfs setup ", "dfs season "))}
    assert rest - closed_week.SHEET_WRITERS == not_the_weekly_sheet
    assert closed_week.SHEET_WRITERS <= run_lock.WRITERS


@pytest.mark.parametrize(
    ("command", "dry", "writes"),
    [
        ("dfs sync", False, True),
        ("dfs sync --no-upload", False, False),
        ("dfs setup polish --sheet-id", False, True),
        ("dfs setup pool-rows", True, False),
        ("dfs setup pool-rows --write", True, True),
        ("dfs setup inspect", False, False),
        ("dfs season sync", False, False),
        ("dfs entries fill --dry-run", False, False),
        ("dfs status", False, False),
    ],
)
def test_which_command_lines_write_the_sheet(command, dry, writes):
    assert closed_week.writes_sheet(command, dry_by_default=dry) == writes


@pytest.fixture
def sheet_titles(monkeypatch):
    titles = {"LIVE": "Week 16", "TPL": "Template", "W14": "Week 14"}
    monkeypatch.setattr(
        SheetsClient, "describe", lambda self: (titles[self._cfg.sheet_id], f"https://x/{self._cfg.sheet_id}")
    )
    return titles


def test_sync_stops_before_it_fetches_anything(config, sheet_titles, monkeypatch):
    legacy_close(16)
    monkeypatch.setattr(cli, "run_sync", lambda *a, **k: pytest.fail("synced"))
    got = CliRunner().invoke(cli.app, ["sync"])
    assert got.exit_code == 1 and "Week 16 is closed: run `dfs week new` first." in got.output
    assert closed_week.remembered_title() == "Week 16"  # the page's header


def test_sheet_id_at_a_closed_sheet_is_refused_and_the_template_is_not(config, sheet_titles, monkeypatch):
    legacy_close(14)
    sheet_titles["LIVE"] = "Week 17"
    ran = []
    monkeypatch.setattr(cli, "run_sync", lambda *a, **k: ran.append(1) or [])
    got = CliRunner().invoke(cli.app, ["sync", "--sheet-id", "W14"])
    assert got.exit_code == 1 and "Week 14 is closed" in got.output and "read only" in got.output
    closed_week.refuse_command("dfs sync --sheet-id", ["sync", "--sheet-id=TPL"])
    closed_week.refuse_command("dfs sync", ["sync"])
    with pytest.raises(ClosedWeekError):
        closed_week.refuse_command("dfs sync --sheet-id", ["sync", "--sheet-id=W14"])
    assert ran == []


def test_with_no_closed_week_the_sheet_is_not_even_opened(config, monkeypatch):
    monkeypatch.setattr(SheetsClient, "describe", lambda self: pytest.fail("opened"))
    closed_week.refuse_command("dfs sync", ["sync"])


def test_the_client_refuses_a_write_and_still_reads(config, monkeypatch):
    """The backstop under every command, the page and `--sheet-id`: any request that is not a GET."""
    import gspread

    legacy_close(14)
    sent = []
    monkeypatch.setattr(
        gspread.http_client.HTTPClient, "request", lambda self, method, *a, **k: sent.append(method) or "ok"
    )
    http = perf.InstrumentedHTTPClient.__new__(perf.InstrumentedHTTPClient)
    client = SheetsClient(config("W14").google_sheets)
    client._sheet = SimpleNamespace(title="Week 14")
    http.write_guard = client._refuse_closed_week
    assert http.request("get", "u") == "ok"
    for method in ("post", "put"):
        with pytest.raises(ClosedWeekError):
            http.request(method, "u")
    assert sent == ["get"]
    client._sheet.title = "Week 15"  # the copy `week new` has just retitled
    http.request("put", "u")
    assert sent == ["get", "put"]


def test_the_pages_edits_are_refused_on_a_closed_sheet(config):
    legacy_close(16)
    client = SimpleNamespace(_cfg=SimpleNamespace(sheet_id="LIVE"))
    edits = week_writes.SheetEdits(client, edge_tab="EdgeRaw", title="Week 16")
    with pytest.raises(week_writes.ReadOnly, match="Week 16 is closed: run `dfs week new` first"):
        edits.set_pool([{"id": "1", "value": "Cash", "was": ""}])


# -- the close writes the record -------------------------------------------------------------------


def test_the_close_records_its_week(config, sheet_titles, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_closed_week", lambda cfg, week: 16)
    monkeypatch.setattr(closed_week, "week_is_over", lambda *a, **k: True)
    cli._record_week_closed(config(), None)
    assert closed_week.closed_weeks(SEASON)[16].sheet_id == "LIVE"
    assert "Week 16 is recorded as closed" in " ".join(capsys.readouterr().out.split())


def test_a_close_before_the_games_leaves_the_sheet_open(config, sheet_titles, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_closed_week", lambda cfg, week: 16)
    monkeypatch.setattr(closed_week, "week_is_over", lambda *a, **k: False)
    cli._record_week_closed(config(), None)
    assert not closed_week.is_closed(SEASON, 16)
    assert "its sheet stays open" in " ".join(capsys.readouterr().out.split())


# -- `week close --slate X` ------------------------------------------------------------------------


@pytest.fixture
def close_thu(config, sheet_titles, monkeypatch):
    def run(week=None, *, main_title="Week 14", now=14):
        config(thu="THU")
        monkeypatch.setattr(cli, "load_config", lambda: config(thu="THU"))
        sheet_titles.update(LIVE=main_title, THU="Week 12 Thanksgiving")
        monkeypatch.setattr(nfl_calendar, "current_week", lambda today=None: now)
        with slate.active("thu"):
            cli._refuse_slate_close(week)

    return run


def test_a_slate_of_another_week_is_not_closed(close_thu, capsys):
    with pytest.raises(typer.Exit):
        close_thu()
    assert "is for Week 12, not Week 14" in " ".join(capsys.readouterr().out.split())


def test_a_slate_whose_week_is_closed_is_not_closed_again(close_thu, capsys):
    legacy_close(12)
    with pytest.raises(typer.Exit):
        close_thu(week=12)
    assert "Week 12 is closed" in " ".join(capsys.readouterr().out.split())


def test_the_main_close_warns_first_about_a_slate_never_closed(close_thu, config, capsys):
    cfg = config(thu="THU")
    said = lambda: " ".join(capsys.readouterr().out.split())  # noqa: E731
    cli._warn_open_slates(cfg, 12)
    text = said()
    assert "slate of Week 12 was never closed, and must be closed first" in text
    assert "Run `dfs week close --slate thu` before Week 12's main close" in text and "carries on" in text
    cli._warn_open_slates(cfg, 14)  # not that slate's week
    legacy_close(12, "thu")
    cli._warn_open_slates(cfg, 12)  # closed already
    assert said() == ""


def test_after_the_main_close_the_way_to_close_the_slate_is_one_that_works(close_thu, config, capsys):
    """The refusal, the warning on a rerun and the close's own summary say the same thing, and it works."""
    from dfs import slate_close

    record = closed_week.record(SEASON, 12, sheet_id="LIVE", title="Week 12", now=AFTER_SUNDAY)
    how = " ".join(slate_close.how_to_close("thu", SEASON, 12).split())
    assert "is refused" in how and str(record) in how
    with pytest.raises(typer.Exit):
        close_thu(week=12)
    refusal = capsys.readouterr().out
    assert "delete" in refusal and "".join(str(record).split()) in "".join(refusal.split())
    record.unlink()
    close_thu(week=12)  # what the line said to do


def test_the_warning_never_stops_the_close(capsys):
    cli._warn_open_slates(SimpleNamespace(slates={"thu": object()}), 12)
    assert "not checked" in capsys.readouterr().out


def test_the_slate_of_this_week_closes_and_can_be_closed_again(close_thu):
    close_thu(now=12, main_title="Week 11")  # the Friday, before Week 12's main sheet exists
    close_thu(now=13, main_title="Week 12")  # the Tuesday after
    legacy_close(12, "thu")  # its own close is no reason to refuse: he fixed a bet
    close_thu(now=12, main_title="Week 12")
