"""Removal F10: the Cockpit refresh used to be what saved the Lineups tab for the Week page's Sunday check,
and only on a sheet that had the tab. `cli._save_sheet_lineups` does it now: the live sheet only, a title with
its week, never failing the command that called it."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from dfs import cli, week_inputs
from dfs.entries import SheetLineup

NOW = datetime(2026, 11, 29, 17, 0, tzinfo=UTC)


class Client:
    def __init__(self, sheet_id, title="Week 13"):
        self._cfg = SimpleNamespace(sheet_id=sheet_id)
        self.title = title

    def describe(self):
        return self.title, "https://example.invalid"


def cfg(sheet_id="live"):
    return SimpleNamespace(
        google_sheets=SimpleNamespace(sheet_id=sheet_id), lineups=SimpleNamespace(builder_tab="Lineups")
    )


@pytest.fixture
def saved(monkeypatch):
    calls = []
    lineup = SheetLineup(number=1, names=("A", "B"), marker="Cash")
    monkeypatch.setattr("dfs.sheet_dk_upload.read_lineups", lambda client, tab: [lineup])

    def save(lineups, *, season, week):
        calls.append((lineups, season, week))

    monkeypatch.setattr(week_inputs, "save_sheet_lineups", save)
    return calls


def test_the_live_sheet_is_saved_under_its_week(saved):
    cli._save_sheet_lineups(cfg(), Client("live"), now=NOW)
    ((lineups, season, week),) = saved
    assert (season, week) == (2026, 13) and lineups[0].number == 1


def test_a_template_or_test_copy_is_never_saved(saved):
    cli._save_sheet_lineups(cfg(), Client("template"), now=NOW)
    cli._save_sheet_lineups(cfg(), Client("live", title="Copy of Template"), now=NOW)
    assert saved == []


def test_a_failure_is_a_yellow_line_never_an_error(monkeypatch, capsys):
    def boom(client, tab):
        raise ValueError("Lineups header moved")

    monkeypatch.setattr("dfs.sheet_dk_upload.read_lineups", boom)
    cli._save_sheet_lineups(cfg(), Client("live"), now=NOW)
    assert "Lineups not saved for the Week page: Lineups header moved" in capsys.readouterr().out
