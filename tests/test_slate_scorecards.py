"""A secondary slate's close scores its own week (Dec batch, item 8): the projection card judges the slate's
players with the main slate's fit (weeks before it), Calibration and Edge at lock say there were no
double-ups, and its Contests tab is its own entries and its own week."""

import numpy as np
import pandas as pd

from dfs import contests_close, numbers, scorecard
from dfs.sheet_contests import Tables


def _rows(week, n, *, proj, actual, slate=None):
    base = {
        "season": 2026,
        "week": week,
        "Position": "WR",
        "Salary": 5000,
        "ProjPts": proj,
        "SleeperPts": np.nan,
        "FantasyProsPts": np.nan,
        "AggPts": proj,
        "DkActual": actual,
        "RosterablePool": True,
        "Status": "scored",
    }
    frame = pd.DataFrame([{**base, "DkActual": actual + (i % 3 - 1)} for i in range(n)])
    return frame.assign(SlateKey=slate) if slate else frame


def test_the_slates_week_is_scored_with_the_main_slates_fit():
    """Main weeks 10-11: TFFB 3 points light on these WRs. Thanksgiving (Week 12): CalPts carries that
    correction from main, so it beats TFFB on the slate's own players; the main rows of week 12 are never
    used (no lookahead), and the slate alone (no main) has nothing to learn from."""
    main = pd.concat([_rows(w, 40, proj=10.0, actual=13.0) for w in (10, 11)])
    thu = _rows(12, 20, proj=10.0, actual=13.0, slate="thu")
    [card] = numbers.projection_by_week_on(thu, main)
    assert card["week"] == 12 and card["n"] == 20
    assert card["calpts"] < card["tffb"]
    assert numbers.projection_by_week(thu) == []  # the old path: one week alone scores nothing


def test_a_slate_with_no_double_ups_says_so_on_calibration_and_edge_at_lock():
    cards = scorecard.scorecards(
        week=12,
        projection=[{"week": 12, "n": 73, "calpts": 5.37, "tffb": 6.31}],
        ownership=[],
        cash_rows=[],
        edge=None,
        double_ups=False,
    )
    assert (
        cards[0]["week"] == "MAE 5.37 vs 6.31" and cards[0]["baseline"] == "TFFB: CalPts better 1 of 1 weeks"
    )
    assert [c["week"] for c in cards[2:]] == [scorecard.NO_DOUBLE_UPS] * 2
    assert all(c["status"] == scorecard.NEW and c["weeks"] == 0 for c in cards[2:])


def test_a_slates_contests_tab_is_its_own_entries_and_week(monkeypatch):
    from dfs import slate_close

    log = pd.DataFrame(
        {
            "Season": [2026],
            "Week": [12],
            "Entry": ["NFL $15K Screen Pass"],
            "Game_Type": ["Classic"],
        }
    )
    monkeypatch.setattr(slate_close, "own_log", lambda season: log)
    from dfs.contests import history

    monkeypatch.setattr(history, "typed", lambda frame: frame.assign(season=2026))
    decisions = pd.DataFrame({"season": [2026, 2026], "week": [11, 12], "contest_id": ["a", "b"]})
    tables = Tables(
        typed=pd.DataFrame(),
        profiles=pd.DataFrame(),
        tough_series=pd.DataFrame(),
        field_stats=pd.DataFrame(),
        h2h_bands=pd.DataFrame(),
        h2h_opponents=pd.DataFrame(),
        decisions=decisions,
        swings=decisions,
        pool_hits=decisions,
    )
    out = contests_close.slate_tables(tables, 2026, 12)
    assert len(out.typed) == 1  # its own entries, not "0 entries logged"
    assert list(out.decisions["week"]) == [12] and list(out.swings["week"]) == [12]
    assert contests_close.slate_tables(tables, 2026, None).decisions.empty  # unknown week: no block quoted


def test_the_slate_close_says_no_double_ups_instead_of_asking_for_standings(monkeypatch, capsys):
    """Thanksgiving had no double-up: the cash post-mortem says so, not "download them before the close". A
    slate that did play one, or main, keeps the usual line."""
    from dfs import cash_postmortem, cli, slate

    def missing(season, week, **_):
        raise FileNotFoundError(f"no double-up standings for Week {week} (download them before the close)")

    monkeypatch.setattr(cash_postmortem, "run", missing)
    with slate.active("thu"):
        monkeypatch.setattr(cli, "_slate_played_double_ups", lambda season, week: False)
        cli._cash_postmortem_after_close(12)
        assert "Cash post-mortem: no double-ups on this slate." in capsys.readouterr().out
        monkeypatch.setattr(cli, "_slate_played_double_ups", lambda season, week: True)
        cli._cash_postmortem_after_close(12)
        assert "Cash post-mortem skipped" in capsys.readouterr().out
    cli._cash_postmortem_after_close(12)  # main: never the slate line
    assert "no double-ups on this slate" not in capsys.readouterr().out
