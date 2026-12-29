"""Value plays (V1, research/registry.toml): ValAdj and `vs Price` on CalPts (`derived.rebase_val_adj`), the
study that measured it (`research.value_plays`), the Week page's Value list and the close report's line."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from dfs import derived, model_use
from dfs.research import value_plays as vp


def slate(n: int = 12, *, cal_shift: dict[int, float] | None = None) -> pd.DataFrame:
    """One position's slate: ProjPts on a straight salary line, CalPts equal to it unless shifted."""
    salary = np.arange(n) * 500 + 4000
    proj = salary / 1000 * 2.0
    cal = proj.copy()
    for i, add in (cal_shift or {}).items():
        cal[i] += add
    return pd.DataFrame(
        {
            "Id": [f"id{i}" for i in range(n)],
            "Name": [f"P{i}" for i in range(n)],
            "Position": "RB",
            "Salary": salary,
            "ProjPts": proj,
            "CalPts": cal,
            "Other": range(n),
        }
    )


# --- vs Price: sign and scale ------------------------------------------------------------------------------


def test_vs_price_is_points_over_or_under_the_slates_own_price_line():
    frame = slate()
    frame.loc[[2, 9], "Salary"] = 6000  # +3 and -3 at one price: the fitted line stays the true one
    pool = pd.Series(True, index=frame.index)
    points = frame["Salary"] / 1000 * 2.0
    points.loc[2], points.loc[9] = 6000 / 1000 * 2 + 3.0, 6000 / 1000 * 2 - 3.0
    out = derived.vs_price(points, frame["Salary"], frame["Position"], pool)
    assert out.loc[2] == pytest.approx(3.0, abs=0.05) and out.loc[9] == pytest.approx(-3.0, abs=0.05)
    assert out.drop([2, 9]).abs().max() <= 0.1  # everyone on the line reads about 0
    assert out.round(1).equals(out)  # in points, one decimal


def test_vs_price_is_blank_where_the_projection_is_blank():
    frame = slate()
    points = frame["CalPts"].copy()
    points.loc[3] = np.nan
    out = derived.vs_price(points, frame["Salary"], frame["Position"], pd.Series(True, index=frame.index))
    assert math.isnan(out.loc[3]) and out.drop(3).notna().all()


# --- the rebased blend --------------------------------------------------------------------------------------


def test_the_rebased_valadj_is_the_same_blend_on_calpts():
    frame = slate(cal_shift={4: 2.5})
    frame["ValAdj"] = derived.val_adj(
        frame["ProjPts"],
        frame["Salary"],
        frame["Position"],
        derived._rosterable_pool_mask(frame["ProjPts"], frame["Position"]),
    )
    out = derived.rebase_val_adj(frame).set_index("Id")
    pool = derived._rosterable_pool_mask(frame["ProjPts"], frame["Position"])
    expected = derived.val_adj(frame["CalPts"], frame["Salary"], frame["Position"], pool)
    assert out["ValAdj"].to_dict() == pd.Series(expected.to_numpy(), index=frame["Id"]).to_dict()
    assert out.loc["id4", "ValAdj"] > frame.set_index("Id").loc["id4", "ValAdj"]  # CalPts likes him more
    assert out["ValAdj"].between(0, 100).all()  # the same 0-100 scale
    assert out.loc["id4", derived.VS_PRICE] > 0


def test_with_calpts_equal_to_projpts_nothing_moves():
    frame = slate()
    pool = derived._rosterable_pool_mask(frame["ProjPts"], frame["Position"])
    frame["ValAdj"] = derived.val_adj(frame["ProjPts"], frame["Salary"], frame["Position"], pool)
    frame[derived.VS_PRICE] = derived.vs_price(frame["ProjPts"], frame["Salary"], frame["Position"], pool)
    out = derived.rebase_val_adj(frame)
    pd.testing.assert_frame_equal(
        out.sort_values("Id").reset_index(drop=True), frame.sort_values("Id").reset_index(drop=True)
    )


def test_only_valadj_and_vs_price_change_and_the_frame_is_resorted_by_valadj():
    frame = slate(cal_shift={0: 6.0, 11: -6.0})
    frame["ValAdj"] = 50.0
    frame[derived.VS_PRICE] = 0.0
    out = derived.rebase_val_adj(frame)
    assert list(out["ValAdj"]) == sorted(out["ValAdj"], reverse=True)
    left = out.drop(columns=["ValAdj", derived.VS_PRICE]).sort_values("Id").reset_index(drop=True)
    right = frame.drop(columns=["ValAdj", derived.VS_PRICE]).sort_values("Id").reset_index(drop=True)
    pd.testing.assert_frame_equal(left, right)


def test_a_player_with_no_calpts_falls_back_to_projpts_and_no_calpts_at_all_changes_nothing():
    frame = slate(cal_shift={5: 4.0})
    frame["ValAdj"] = 1.0
    frame[derived.VS_PRICE] = 0.0
    frame.loc[7, "CalPts"] = np.nan
    out = derived.rebase_val_adj(frame).set_index("Id")
    assert out["ValAdj"].notna().all() and out[derived.VS_PRICE].notna().all()
    blank = frame.assign(CalPts=np.nan)
    assert derived.rebase_val_adj(blank) is blank
    assert derived.rebase_val_adj(frame.drop(columns="CalPts")).equals(frame.drop(columns="CalPts"))


def test_vs_price_is_edgeraws_last_column_and_sits_right_after_calpts_on_player_pool():
    from dfs.lineup_columns import POOL_VISIBLE

    assert derived.EDGE_SHEET_ORDER[-1] == derived.VS_PRICE  # nothing on EdgeRaw moved (Sam, 2026-12-08)
    assert derived.EDGE_COLUMNS[-1] == derived.VS_PRICE  # appended: nothing in edge.csv's order moved
    at = POOL_VISIBLE.index("CalPts")
    assert POOL_VISIBLE[at : at + 2] == ("CalPts", derived.VS_PRICE)


def test_the_switch_is_on_without_a_config(monkeypatch):
    from dfs import edge_finder
    from dfs.config import ConfigError

    def missing():
        raise ConfigError("no config")

    monkeypatch.setattr("dfs.config.load_config", missing)
    assert edge_finder.val_adj_on_calpts() is True


# --- the study ---------------------------------------------------------------------------------------------


def weeks_frame(seed: int = 3, weeks: int = 6, good: str = "CalPts") -> pd.DataFrame:
    """A scored-like history: DK points follow `good` plus noise; ProjPts is a noisier copy."""
    rng = np.random.default_rng(seed)
    parts = []
    for w in range(1, weeks + 1):
        for pos in ("QB", "RB", "WR", "TE", "DST"):
            n = 20
            salary = rng.integers(30, 90, n) * 100
            true = salary / 1000 * 2.2 + rng.normal(0, 3, n)
            parts.append(
                pd.DataFrame(
                    {
                        "week": w,
                        "Position": pos,
                        "Name": [f"{pos}{w}_{i}" for i in range(n)],
                        "Salary": salary,
                        "CalPts": true + rng.normal(0, 1, n),
                        "ProjPts": true + rng.normal(0, 4, n),
                        "DkActual": true + rng.normal(0, 2, n),
                    }
                )
            )
    frame = pd.concat(parts, ignore_index=True)
    measured = pd.concat([vp.week_measures(g) for _, g in frame.groupby("week")], ignore_index=True)
    measured["Beat"] = vp.beat_price(measured)
    return measured


def test_beat_price_is_zero_mean_within_position():
    frame = weeks_frame()
    assert frame.groupby("Position")["Beat"].mean().abs().max() < 1e-6


def test_the_better_projection_clears_the_bar_and_the_report_says_so():
    res = vp.measure(weeks_frame())
    assert res.corr.mean > 0 and res.corr.ahead == res.corr.n
    assert res.passed
    text = vp.report(res)
    assert "PASSES" in text and "ValAdj on CalPts" in text


def test_top_picks_take_each_weeks_and_positions_best_n():
    frame = weeks_frame()
    picks = vp.top_picks(frame, vp.NEW, 3)
    assert picks.groupby(["week", "Position"]).size().eq(3).all()
    best = frame.loc[frame.groupby(["week", "Position"])[vp.NEW].idxmax()]
    assert set(best.index) <= set(picks.index)
    cheap = vp.cheap_picks(frame, "VsPrice")
    assert (cheap["Salary"] <= vp.CHEAP_MAX).all() and cheap.groupby("week").size().le(vp.CHEAP_N).all()


def test_paired_differences_are_by_week():
    p = vp.paired({1: 0.3, 2: 0.1, 3: 0.2}, {1: 0.1, 2: 0.2, 3: 0.0})
    assert p.diff == pytest.approx({1: 0.2, 2: -0.1, 3: 0.2}) and p.ahead == 2 and p.n == 3


def test_the_loader_measures_nothing_without_history():
    assert vp.load(2026, scored=pd.DataFrame(), opportunity=False).empty


# --- the close report's line --------------------------------------------------------------------------------


def test_the_close_line_reads_valadj_on_calpts_against_the_old_one():
    st = model_use.valadj_gains({2: 0.10, 3: 0.20, 4: 0.30}, {2: 0.08, 3: 0.15, 4: 0.20, 9: 0.1})
    assert st.weeks == 3
    assert st.line() == "ValAdj (CalPts) vs old: rank corr +0.057, 3 wks"
    assert model_use.valadj_gains({}, {2: 0.1}) is None


def test_close_lines_carries_the_valadj_line_while_the_switch_is_on(monkeypatch):
    from dfs import calibration, edge_finder, results_update, sim_inputs

    monkeypatch.setattr(results_update, "load_all_scored", lambda season: pd.DataFrame())
    monkeypatch.setattr(sim_inputs, "cash_own_enabled", lambda: False)
    monkeypatch.setattr(calibration, "configured_residual", lambda: ())
    monkeypatch.setattr(model_use, "valadj_per_week", lambda scored, season: ({2: 0.2}, {2: 0.1}))
    monkeypatch.setattr(edge_finder, "val_adj_on_calpts", lambda: True)
    (line,) = model_use.close_lines(2026, 12)
    assert line.key == "valadj_calpts" and line.mean == pytest.approx(0.1)
    monkeypatch.setattr(edge_finder, "val_adj_on_calpts", lambda: False)
    assert model_use.close_lines(2026, 12) == []


# --- who is not playing is no part of the price line --------------------------------------------------------


@pytest.mark.parametrize("measure", ["rebased", "study"])
def test_a_healthy_players_value_does_not_depend_on_an_out_players_calpts(measure):
    def scores(out_calpts: float) -> pd.DataFrame:
        frame = slate(cal_shift={3: 1.5, 7: -1.0}).assign(AggPts=10.0, Avail="")
        frame.loc[10, ["Avail", "CalPts"]] = ["OUT", out_calpts]  # the second most expensive back
        if measure == "study":
            return vp.week_measures(frame).set_index("Id")[[vp.NEW, "VsPrice"]]
        return derived.rebase_val_adj(frame).set_index("Id")[["ValAdj", derived.VS_PRICE]].sort_index()

    zero, stale = scores(0.0), scores(18.0)
    pd.testing.assert_frame_equal(zero.drop("id10"), stale.drop("id10"))
    assert zero.loc["id10"].notna().all()  # he is still scored, against the players who play
