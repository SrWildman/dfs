"""The close report's keep-honest lines (Part 3 of the model-use round): one line per change in use, each
against the old way with weeks as the unit; a change that has stopped beating it over its last four weeks
says so and nothing is switched off."""

import math

import numpy as np
import pandas as pd
import pytest

from dfs import close_research, model_use


def _standing(gains, **kw):
    return model_use.Standing("calpts_residual", "CalPts residual (fade, matchup)", "pts/wk", gains, **kw)


# --- one line per change ------------------------------------------------------------------------------------


def test_a_residual_line_reads_like_the_scorecards_pts_a_week():
    s = _standing({w: 0.3 for w in range(2, 13)})
    assert s.weeks == 11 and s.mean == pytest.approx(0.3) and not s.stopped
    assert s.line() == "CalPts residual (fade, matchup): +0.30 pts/wk vs plain, 11 wks"


def test_a_line_error_line_names_both_errors_the_old_way_and_the_weeks():
    s = model_use.Standing(
        "cash_field", "CashOwn field", "pts", {w: 1.0 for w in range(5, 12)}, new=3.14, old=4.44
    )
    assert s.line() == "CashOwn field: line error 3.1 vs 4.4 (TFFB), 7 wks"


def test_a_change_that_stopped_beating_the_old_way_over_its_last_four_weeks_says_so():
    gains = {1: 0.5, 2: 0.4, 3: 0.6, 4: 0.5, 5: -0.2, 6: 0.1, 7: -0.3, 8: -0.1}
    s = _standing(gains)
    assert s.recent == pytest.approx(-0.125) and s.stopped
    assert "NOT ahead over its last 4 wks (-0.12 pts/wk)" in s.line() or "(-0.13 pts/wk)" in s.line()
    assert "nothing was switched off, your call" in s.line()
    # and a change that is still ahead over those four says nothing of the kind
    assert not _standing({**gains, 5: 0.2, 6: 0.1, 7: 0.3, 8: 0.1}).stopped
    assert "NOT ahead" not in _standing({**gains, 5: 0.2, 6: 0.1, 7: 0.3, 8: 0.1}).line()


def test_fewer_than_four_weeks_is_never_called_stopped_and_no_weeks_is_not_enough_weeks():
    assert not _standing({2: -1.0, 3: -1.0, 4: -1.0}).stopped
    empty = _standing({})
    assert empty.line().endswith("not enough weeks yet") and math.isnan(empty.mean)


def test_the_standard_error_is_over_weeks():
    s = _standing({1: 1.0, 2: 3.0, 3: 2.0})
    assert s.se == pytest.approx(1.0 / math.sqrt(3))
    assert math.isnan(_standing({1: 1.0}).se)


# --- the CashOwn line check ---------------------------------------------------------------------------------


def test_the_field_mean_is_nine_slots_of_ownership_times_the_real_points():
    assert model_use.field_mean(np.array([0.5, 0.5]), np.array([10.0, 20.0])) == pytest.approx(135.0)
    assert model_use.field_mean(np.array([2.0, 6.0]), np.array([10.0, 20.0])) == pytest.approx(9 * 17.5)
    assert math.isnan(model_use.field_mean(np.array([0.0, np.nan]), np.array([10.0, 20.0])))


def test_a_sources_line_is_its_field_mean_plus_its_own_typical_gap_from_the_weeks_before():
    weeks = [
        model_use.CashWeek(4, line=120.0, tffb=100.0, cashown=118.0),
        model_use.CashWeek(5, line=140.0, tffb=118.0, cashown=139.0),
        model_use.CashWeek(6, line=130.0, tffb=112.0, cashown=129.0),
    ]
    s = model_use.cash_line_gains(weeks)
    # week 5: TFFB gap so far 20 -> 118 + 20 = 138 (error 2); CashOwn gap 2 -> 139 + 2 = 141 (error 1)
    # week 6: TFFB gap (20 + 22) / 2 = 21 -> 133 (error 3); CashOwn gap (2 + 1) / 2 = 1.5 -> 130.5 (error 0.5)
    assert s.gain == {5: pytest.approx(1.0), 6: pytest.approx(2.5)}
    assert (s.old, s.new) == (pytest.approx(2.5), pytest.approx(0.75))
    assert s.line() == "CashOwn field: line error 0.8 vs 2.5 (TFFB), 2 wks"


def test_the_first_week_has_no_gap_to_learn_from_and_a_week_with_no_line_is_skipped():
    assert model_use.cash_line_gains([model_use.CashWeek(4, 120.0, 100.0, 118.0)]) is None
    weeks = [
        model_use.CashWeek(4, 120.0, 100.0, 118.0),
        model_use.CashWeek(5, float("nan"), 118.0, 139.0),
        model_use.CashWeek(6, 130.0, 112.0, 129.0),
    ]
    assert list(model_use.cash_line_gains(weeks).gain) == [6]


def test_the_week_inputs_come_from_each_weeks_own_fit_on_the_weeks_before():
    frame = pd.DataFrame(
        {
            "week": [4, 4, 5, 5, 6, 6],
            "Id": ["a", "b", "a", "b", "a", "b"],
            "Own%": [0.5, 0.5, 0.5, 0.5, 0.5, 0.5],
        }
    )
    fitted = []

    def fit_model(f, earlier):
        fitted.append(list(earlier))
        return "model"

    def predict(test, model):
        assert model == "model"
        return pd.Series([0.75, 0.25], index=test.index)

    points = {(w, i): p for w in (4, 5, 6) for i, p in (("a", 20.0), ("b", 10.0))}
    out = model_use.cash_weeks_from(
        frame, points, {5: 100.0, 6: 110.0}, fit_model=fit_model, predict=predict, cash_weeks=[4, 5, 6]
    )
    assert fitted == [[4], [4, 5]]  # week 5 learns from week 4 only, week 6 from 4 and 5: never its own
    assert [w.week for w in out] == [5, 6] and out[0].line == 100.0
    assert out[0].tffb == pytest.approx(9 * 15.0) and out[0].cashown == pytest.approx(
        9 * (0.75 * 20 + 0.25 * 10)
    )


# --- the residual line --------------------------------------------------------------------------------------


def test_the_residual_gain_is_the_plain_mae_minus_the_steps_per_week():
    per_week = pd.DataFrame({"week": [2, 3, 4], "plain": [4.80, 4.70, 4.90], "residual": [4.75, 4.72, 4.80]})
    s = model_use.residual_gains(per_week, ("fade", "matchup"))
    assert s.gain == {2: pytest.approx(0.05), 3: pytest.approx(-0.02), 4: pytest.approx(0.10)}
    assert s.label == "CalPts residual (fade, matchup)"
    assert model_use.residual_gains(pd.DataFrame(columns=["week", "plain", "residual"]), ("fade",)) is None


def test_the_residual_check_scores_each_week_with_and_without_the_step():
    from dfs import calibration as cal

    rows = []
    for week in range(1, 6):
        rng = np.random.default_rng(week)
        d = pd.DataFrame(
            {
                "season": 2026,
                "week": week,
                "Id": [f"{week}-{i}" for i in range(60)],
                "Position": "WR",
                "Salary": 5000,
                "ProjPts": 10.0,
                "SleeperPts": np.nan,
                "FantasyProsPts": np.nan,
                "AggPts": 10.0,
                "RosterablePool": True,
                "Status": "scored",
                cal.FADE_COLUMN: np.arange(60) < 20,
                cal.MATCHUP_COLUMN: False,
            }
        )
        d["DkActual"] = 10.0 + rng.normal(0, 1.0, 60) - np.where(d[cal.FADE_COLUMN], 4.0, 0.0)
        rows.append(d)
    out = model_use.residual_per_week(pd.concat(rows, ignore_index=True), ("fade",), season=2026)
    assert out["week"].tolist() == [2, 3, 4, 5]
    assert out["residual"].iloc[0] == pytest.approx(out["plain"].iloc[0])  # week 2: nothing to learn from yet
    assert (out["residual"].iloc[1:] < out["plain"].iloc[1:]).all()  # then it learns the FADE miss
    assert model_use.residual_gains(out, ("fade",)).mean > 0


# --- the close report ---------------------------------------------------------------------------------------


def test_the_close_report_carries_one_line_per_change_and_never_switches_anything_off(monkeypatch):
    ahead = model_use.Standing(
        "cash_field", "CashOwn field", "pts", dict.fromkeys(range(4, 12), 2.0), new=3.1, old=5.1
    )
    slipped = _standing({1: 0.4, 2: 0.4, 3: 0.4, 4: 0.4, 5: -0.1, 6: -0.1, 7: -0.1, 8: -0.1})
    monkeypatch.setattr(model_use, "close_lines", lambda season, week, say=print: [ahead, slipped])
    from dfs import slate

    monkeypatch.setattr(slate, "is_main", lambda: True)
    (result,) = close_research._model_use_results(2026, 12)
    assert result.key == "scorecards.model_use" and result.status == "ok"
    assert result.headline[0] == "CashOwn field: line error 3.1 vs 5.1 (TFFB), 8 wks"
    assert result.headline[1].startswith(
        "CalPts residual (fade, matchup): +0.15 pts/wk vs plain, 8 wks; NOT ahead"
    )
    assert "Not ahead of the old way over the last 4 weeks: CalPts residual" in result.verdict
    assert result.metrics["cash_field stopped"] is False and result.metrics["calpts_residual stopped"] is True
    assert "never switches anything off" in result.ship_bar


def test_a_secondary_slate_and_a_report_with_no_change_in_use_add_nothing(monkeypatch):
    from dfs import slate

    monkeypatch.setattr(model_use, "close_lines", lambda season, week, say=print: [])
    monkeypatch.setattr(slate, "is_main", lambda: True)
    assert close_research._model_use_results(2026, 12) == []
    monkeypatch.setattr(slate, "is_main", lambda: False)
    monkeypatch.setattr(
        model_use, "close_lines", lambda *a, **k: pytest.fail("a secondary slate must not run it")
    )
    assert close_research._model_use_results(2026, 12) == []


def test_close_lines_leaves_a_failing_study_out_and_reports_the_rest(monkeypatch):
    from dfs import calibration, field_own, results_update, sim_inputs

    monkeypatch.setattr(results_update, "load_all_scored", lambda season: pd.DataFrame())
    monkeypatch.setattr(sim_inputs, "cash_own_enabled", lambda: True)
    monkeypatch.setattr(calibration, "configured_residual", lambda: ())

    def boom(season, through=None):
        raise OSError("no standings on this machine")

    monkeypatch.setattr(field_own, "training_frame", boom)
    said = []
    assert model_use.close_lines(2026, 12, say=said.append) == []
    assert said and "CashOwn line check: skipped (OSError" in said[0]


# --- CalPts against the plain average -----------------------------------------------------------------------


def _scored_weeks(weeks=(1, 2, 3)) -> pd.DataFrame:
    rng = np.random.default_rng(5)
    rows = []
    for week in weeks:
        for position, n in (("QB", 6), ("RB", 12), ("WR", 14), ("TE", 7), ("DST", 6)):
            for i in range(n):
                salary = int(rng.integers(28, 80)) * 100
                proj = round(salary / 420 + rng.normal(0, 1), 1)
                rows.append(
                    {
                        "season": 2026,
                        "week": week,
                        "Id": f"{position}{i}",
                        "Name": f"{position} {i}",
                        "Position": position,
                        "Salary": salary,
                        "ProjPts": proj,
                        "SleeperPts": proj + 1,
                        "FantasyProsPts": proj + 0.5,
                        "AggPts": proj + 0.5,
                        "Avail": "",
                        "RosterablePool": True,
                        "Status": "scored",
                        "DkActual": max(0.0, round(proj + rng.normal(0, 6), 1)),
                    }
                )
    return pd.DataFrame(rows)


def test_the_plain_average_frame_starts_at_the_second_week_and_counts_a_no_show_as_zero():
    scored = _scored_weeks()
    week2 = scored.index[scored["week"] == 2]
    scored.loc[week2[0], ["Status", "DkActual"]] = ["dnp", np.nan]
    scored.loc[week2[1], "Status"] = "unmatched"
    scored.loc[week2[2], "Avail"] = "OUT"
    frame = model_use.plain_average_frame(scored, 2026)
    assert set(frame["week"]) == {2, 3}
    ids = set(frame.loc[frame["week"] == 2, "Id"])
    assert scored.loc[week2[1], "Id"] not in ids and scored.loc[week2[2], "Id"] not in ids
    no_show = frame[(frame["week"] == 2) & (frame["Id"] == scored.loc[week2[0], "Id"])]
    assert no_show["pts"].tolist() == [0.0]
    assert model_use.plain_average_frame(pd.DataFrame(), 2026).empty


def test_calpts_is_measured_against_the_plain_average_on_players_and_on_lineups():
    frame = model_use.plain_average_frame(_scored_weeks(), 2026)
    level = model_use.plain_average_gains(frame.assign(CalPts=frame["AggPts"]))
    assert [s.key for s in level] == ["calpts_players", "calpts_lineups"]
    assert all(set(s.gain) == {2, 3} and set(s.gain.values()) == {0.0} for s in level)
    knows = model_use.plain_average_gains(frame.assign(CalPts=frame["pts"].clip(lower=0.1)))
    assert all(min(s.gain.values()) > 0 for s in knows)  # ahead reads positive, on both
    assert model_use.plain_average_gains(pd.DataFrame()) == []


def test_the_lineup_line_always_carries_its_standard_error():
    s = model_use.Standing("k", "CalPts lineups", model_use.PER_LINEUP, {2: 4.0, 3: -10.0, 4: 1.0, 5: -3.0})
    assert s.line().startswith("CalPts lineups: -2.0 pts a lineup vs plain (SE 3.0), 4 wks; NOT ahead")
