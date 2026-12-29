"""`dfs week new` rebuilds Model Check and Contests on the new sheet (expert review, item 14): the new sheet
only, and a failure is a warning."""

from __future__ import annotations

import inspect
from types import SimpleNamespace

import pytest

from dfs import cli, results_update, sheet_contests

CFG = SimpleNamespace(
    google_sheets=SimpleNamespace(sheet_id="CLOSED"),  # what config.toml said before: never to be written
    contests=SimpleNamespace(tab="Contests"),
)


@pytest.fixture
def written(monkeypatch):
    """Every sheet id a season tab was written to, in order."""
    out: list[tuple[str, str]] = []

    def model_check(cfg, *, season, sheet_id=None, **_kw):
        out.append(("Model Check", sheet_id or cfg.google_sheets.sheet_id))
        return SimpleNamespace(lines=["Model Check written"])

    def contests(client, season, tab):
        out.append((tab, client.sheet_id))
        return "Contests: built"

    monkeypatch.setattr(results_update, "update_results", model_check)
    monkeypatch.setattr(sheet_contests, "refresh_new_week", contests)
    return out


def refresh(sheet_id="NEW"):
    cli._refresh_season_tabs(
        CFG, SimpleNamespace(sheet_id=sheet_id), sheet_id, closed_sheet_id="CLOSED", season=2026
    )


def test_both_tabs_are_rebuilt_on_the_new_sheet_only(written, capsys):
    refresh()
    assert written == [("Model Check", "NEW"), ("Contests", "NEW")]
    out = capsys.readouterr().out
    assert "Model Check written" in out and "Contests: built" in out


def test_the_closed_sheet_is_never_written(written, capsys):
    refresh("CLOSED")
    assert written == []
    assert "closed sheet" in capsys.readouterr().out


def test_a_failure_is_a_warning_and_the_other_tab_still_runs(written, monkeypatch, capsys):
    def broken(*_a, **_kw):
        raise RuntimeError("quota exceeded")

    monkeypatch.setattr(results_update, "update_results", broken)
    refresh()  # must not raise
    assert written == [("Contests", "NEW")]
    monkeypatch.setattr(sheet_contests, "refresh_new_week", broken)
    refresh()
    out = capsys.readouterr().out
    assert "Model Check not refreshed (quota exceeded)" in out and "dfs results update" in out
    assert "Contests not refreshed (quota exceeded)" in out and "dfs contests update" in out


def test_week_new_hands_it_the_new_sheet_last_and_never_in_test_mode():
    source = inspect.getsource(cli.week_new)
    call = source.index(
        "_refresh_season_tabs(new_cfg, new_client, new_sheet_id, closed_sheet_id=old_sheet_id"
    )
    assert source.index("Test mode done") < source.index("rewrite_sheet_id(") < call
    assert source.index("run_sync(") < call < source.rindex("_setup_summary(")
