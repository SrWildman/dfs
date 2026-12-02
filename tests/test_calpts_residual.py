"""The CalPts residual step (Part 2 of the model-use round): offsets learned only from the weeks before
the target week, shrunk and held to the size they were measured at, fitted jointly so overlapping flags are
not counted twice, off by default and byte-identical when off, and a reason in the hover text for a player
it moved."""

import numpy as np
import pandas as pd
import pytest

from dfs import calibration as cal
from dfs import config as C

FADE, MATCHUP = cal.FADE_COLUMN, cal.MATCHUP_COLUMN


def _week(week, n=80, *, seed=0, fade=0, matchup=0, fade_miss=-4.0, matchup_miss=-2.0, both=0):
    """`n` pool rows in a week: TFFB projects 10, the truth is 10 plus noise; the first `fade` rows are FADE
    flagged (they miss by `fade_miss`), the next `matchup` are bottom-4 matchups (miss `matchup_miss`), and
    the next `both` carry both flags (they miss by the sum)."""
    rng = np.random.default_rng(seed + week)
    d = pd.DataFrame(
        {
            "season": 2026,
            "week": week,
            "Id": [f"{week}-{i}" for i in range(n)],
            "Position": "WR",
            "Salary": 5000,
            "ProjPts": 10.0,
            "SleeperPts": np.nan,
            "FantasyProsPts": np.nan,
            "AggPts": 10.0,
            "RosterablePool": True,
            "Status": "scored",
            FADE: False,
            MATCHUP: False,
        }
    )
    miss = rng.normal(0, 1.0, n)
    d.loc[:, FADE] = np.arange(n) < fade
    d.loc[:, MATCHUP] = (np.arange(n) >= fade) & (np.arange(n) < fade + matchup)
    both_rows = (np.arange(n) >= fade + matchup) & (np.arange(n) < fade + matchup + both)
    d.loc[both_rows, [FADE, MATCHUP]] = True
    miss = miss + np.where(d[FADE], fade_miss, 0.0) + np.where(d[MATCHUP], matchup_miss, 0.0)
    d["DkActual"] = 10.0 + miss
    return d


def _scored(weeks=(1, 2, 3, 4, 5), **kw):
    return pd.concat([_week(w, **kw) for w in weeks], ignore_index=True)


# --- the fit -------------------------------------------------------------------------------------------


def test_a_flag_that_misses_gets_a_shrunk_offset_toward_zero_by_how_many_rows_it_has():
    few = cal.fit_residual(_scored(fade=1), before_week=6, signals=("fade",))
    many = cal.fit_residual(_scored(fade=12), before_week=6, signals=("fade",))
    assert (
        many.counts["fade"] == 48 and few.counts["fade"] == 4
    )  # weeks 2-5 (week 1 has no CalPts of its own)
    raw = many.raw["fade"]
    assert -4.5 < raw < -3.0  # the miss the flagged rows really had (CalPts is TFFB's 10 there)
    # with no overlap the joint fit is exactly sum / (n + K): the cell biases' own shrinkage
    assert many.offsets["fade"] == pytest.approx(
        max(raw * many.counts["fade"] / (many.counts["fade"] + cal.RESIDUAL_SHRINK_K), -2.4), abs=1e-6
    )
    assert abs(few.offsets["fade"]) < abs(many.offsets["fade"]) < abs(raw)


def test_each_offset_is_held_to_the_size_and_sign_it_was_measured_at():
    huge = cal.fit_residual(_scored(fade=40, fade_miss=-9.0), before_week=6, signals=("fade",))
    assert huge.offsets["fade"] == -2.4  # the measured size, however big the miss grows
    wrong_way = cal.fit_residual(_scored(fade=40, fade_miss=+5.0), before_week=6, signals=("fade",))
    assert wrong_way.offsets["fade"] == 0.0 and not wrong_way.active  # a FADE that beat CalPts is not flipped
    matchup = cal.fit_residual(_scored(matchup=40, matchup_miss=-6.0), before_week=6, signals=("matchup",))
    assert matchup.offsets["matchup"] == -1.0
    assert cal.RESIDUAL_BOUNDS["valadj_top"][0] == 0.0 and cal.RESIDUAL_BOUNDS["valadj_bottom"][1] == 0.0


def test_overlapping_flags_are_fitted_jointly_so_the_shared_miss_is_counted_once():
    scored = _scored(fade=0, matchup=0, both=30, fade_miss=-1.0, matchup_miss=-1.0)  # every flagged row both
    joint = cal.fit_residual(scored, before_week=6, signals=("fade", "matchup"))
    alone = cal.fit_residual(scored, before_week=6, signals=("fade",))
    # the lone flag takes the whole -2 miss; fitted together the two share it instead of each taking it
    assert alone.offsets["fade"] < joint.offsets["fade"] <= 0.0
    both = joint.offsets["fade"] + joint.offsets["matchup"]
    assert both == pytest.approx(alone.offsets["fade"], abs=0.35)  # not -2 times over


def test_no_signal_is_no_residual():
    assert cal.fit_residual(_scored(fade=10), before_week=6, signals=()) == cal.Residual()
    assert cal.fit(_scored(fade=10), before_week=6).residual is None
    assert not cal.Residual().active


# --- no lookahead --------------------------------------------------------------------------------------


def test_the_fit_never_sees_the_target_week_or_anything_after_it():
    """Wreck the target week and add a later one: the offsets and the target week's CalPts must not move.
    (A fit that read week 5's flags or actuals would change here, so this fails on leakage.)"""
    scored = _scored(weeks=(1, 2, 3, 4, 5), fade=10, matchup=10)
    target = 5
    before = cal.fit_residual(scored, before_week=target, signals=("fade", "matchup"))
    wrecked = scored.copy()
    hit = wrecked["week"] == target
    wrecked.loc[hit, "DkActual"] = np.where(wrecked.loc[hit, FADE] | wrecked.loc[hit, MATCHUP], -40.0, 99.0)
    flipped = wrecked.copy()
    flipped.loc[hit, FADE] = ~flipped.loc[hit, FADE]  # even the target week's own flags
    later = pd.concat([wrecked, _week(6, fade=30, fade_miss=-20.0, matchup=30)], ignore_index=True)
    for table in (wrecked, flipped, later):
        assert cal.fit_residual(table, before_week=target, signals=("fade", "matchup")) == before
    only_earlier = cal.fit_residual(
        scored[scored["week"] < target], before_week=target, signals=("fade", "matchup")
    )
    assert only_earlier == before
    # the target week's own CalPts: its actuals and every later week are invisible to it (its flags are not:
    # they are known before the games)
    mine, _ = cal.calpts_for_week(scored, target, residual_signals=("fade", "matchup"))
    other, _ = cal.calpts_for_week(later, target, residual_signals=("fade", "matchup"))
    pd.testing.assert_series_equal(
        mine.reset_index(drop=True)["CalPts"], other.reset_index(drop=True)["CalPts"]
    )


def test_each_training_week_is_judged_on_its_own_out_of_sample_calpts():
    """A week's residual is measured against the CalPts that week really had (fitted on the weeks before it),
    never against a CalPts that had already seen it: with the cell biases fitted in-sample the flagged rows'
    miss would shrink and the offset with it."""
    scored = _scored(weeks=(1, 2, 3, 4), fade=15)
    res = cal.fit_residual(scored, before_week=5, signals=("fade",))
    # flagged rows miss by -4 against TFFB's 10; week 1 carries no CalPts of its own, so weeks 2-4 count
    assert res.weeks == (2, 3, 4) and res.counts["fade"] == 45
    assert res.raw["fade"] == pytest.approx(-4.0, abs=0.6)


# --- off by default, and byte-identical ----------------------------------------------------------------


def test_with_nothing_switched_on_calpts_is_byte_identical_flags_or_not():
    scored = _scored(fade=10, matchup=10)
    plain, fit_plain = cal.calpts_for_week(scored, 5)
    bare, _ = cal.calpts_for_week(scored.drop(columns=[FADE, MATCHUP]), 5)
    assert fit_plain.residual is None
    assert plain["CalPts"].to_numpy().tobytes() == bare["CalPts"].to_numpy().tobytes()
    assert "CalPtsPlain" not in plain.columns
    explicit, _ = cal.calpts_for_week(scored, 5, residual_signals=())
    assert plain["CalPts"].to_numpy().tobytes() == explicit["CalPts"].to_numpy().tobytes()


def test_switched_on_it_moves_only_the_flagged_rows_and_keeps_the_plain_calpts():
    scored = _scored(fade=10, matchup=10)
    plain, _ = cal.calpts_for_week(scored, 5)
    moved, fitted = cal.calpts_for_week(scored, 5, residual_signals=("fade", "matchup"))
    assert fitted.residual.active
    assert moved["CalPtsPlain"].tolist() == plain["CalPts"].tolist()
    flagged = (moved[FADE] | moved[MATCHUP]).to_numpy()
    assert (moved.loc[flagged, "CalPts"] < moved.loc[flagged, "CalPtsPlain"]).all()
    assert (moved.loc[~flagged, "CalPts"] == moved.loc[~flagged, "CalPtsPlain"]).all()
    fade_only = moved[moved[FADE] & ~moved[MATCHUP]]
    shift = (fade_only["CalPts"] - fade_only["CalPtsPlain"]).round(1).unique()
    assert shift.tolist() == [round(fitted.residual.offsets["fade"], 1)]


def test_a_week_with_no_history_is_untouched_and_a_moved_calpts_never_goes_below_zero():
    scored = _scored(fade=10)
    first, fitted = cal.calpts_for_week(scored, 1, residual_signals=("fade",))
    assert fitted.residual is None and first["CalPts"].tolist() == first["AggPts"].tolist()
    frame = pd.DataFrame({FADE: [True, False]})
    res = cal.Residual(("fade",), {"fade": -2.4}, {"fade": 50}, {"fade": -3.0}, (2,))
    moved = cal.apply_residual(frame, pd.Series([1.0, 5.0]), res)
    assert moved.tolist() == [0.0, 5.0]
    nan = cal.apply_residual(frame, pd.Series([np.nan, 5.0]), res)
    assert np.isnan(nan.iloc[0]) and nan.iloc[1] == 5.0


# --- the flags -----------------------------------------------------------------------------------------


def test_valadj_fifths_are_ranked_within_position_and_week_among_the_pool():
    rows = []
    for week in (1, 2):
        for position in ("RB", "WR"):
            for k in range(10):
                rows.append({"week": week, "Position": position, "ValAdj": float(k), "RosterablePool": True})
    frame = pd.DataFrame(rows)
    frame.loc[0, "RosterablePool"] = False  # a non-pool player is never in a fifth
    flags = cal.term_flags(frame, ["valadj_top", "valadj_bottom"])
    assert flags.groupby([frame["week"], frame["Position"]]).sum().stack().isin([2]).sum() >= 6
    assert flags["valadj_top"].sum() <= 8 and flags["valadj_bottom"].sum() <= 8
    assert not (flags["valadj_top"] & flags["valadj_bottom"]).any() and not flags.loc[0].any()
    pre = pd.DataFrame({"ValAdjTop": [True, False], "ValAdjBottom": [False, True]})
    assert cal.term_flags(pre, ["valadj_top", "valadj_bottom"]).values.tolist() == [
        [True, False],
        [False, True],
    ]
    with pytest.raises(ValueError):
        cal.term_flags(frame, ["nonsense"])


# --- the config switch ---------------------------------------------------------------------------------


def test_the_calibration_section_defaults_to_off_and_takes_the_three_signals(monkeypatch):
    base = {"google_sheets": {"sheet_id": "x", "credentials_file": "c.json", "tab_mappings": {}}}
    assert C.Config.model_validate(base).calibration.residual_signals == []
    cfg = C.Config.model_validate({**base, "calibration": {"residual_signals": ["fade", "matchup"]}})
    monkeypatch.setattr(C, "load_config", lambda: cfg)
    assert cal.configured_residual() == ("fade", "matchup")
    with pytest.raises(Exception, match="residual_signals"):
        C.Config.model_validate({**base, "calibration": {"residual_signals": ["nonsense"]}})
    with pytest.raises(Exception, match="extra"):
        C.Config.model_validate({**base, "calibration": {"other": 1}})

    def none():
        raise C.ConfigError("no config")

    monkeypatch.setattr(C, "load_config", none)
    assert cal.configured_residual() == ()


# --- the hover text ------------------------------------------------------------------------------------


def _explained(scored, row_flags, signals=("fade", "matchup")):
    fitted = cal.fit(scored, before_week=6, residual_signals=signals)
    plain = cal.fit(scored, before_week=6)
    row = pd.Series({"Position": "WR", "Salary": 5000, "ProjPts": 10.0, "AggPts": 10.0, **row_flags})
    row["CalPts"] = float(
        cal.predict(row.to_frame().T.astype({"Salary": float, "ProjPts": float}), fitted).iloc[0]
    )
    return fitted, plain, row


def test_a_player_the_step_moved_half_a_point_or_more_gets_its_reason_in_the_hover():
    scored = _scored(weeks=(1, 2, 3, 4, 5), fade=15, matchup=15)
    fitted, _plain, row = _explained(scored, {FADE: True, MATCHUP: False})
    why = cal.explain_gap(row, fitted)
    assert why.residual <= -cal.RESIDUAL_MIN_MOVE and why.residual_reasons[0][0] == "FADE history"
    assert why.residual_reasons[0][1] == pytest.approx(fitted.residual.offsets["fade"])
    # the three parts add up to the whole gap
    assert why.bias + why.sources + why.residual == pytest.approx(row["CalPts"] - row["ProjPts"], abs=0.11)
    from dfs import edge_finder_tab as eft

    assert "FADE history" in eft.disagreement_reason(row, fitted)
    assert "FADE history" in eft.disagreement_short(row, fitted)
    assert "FADE history" in eft.gap_short(row, fitted)


def test_a_smaller_move_or_an_unflagged_player_gets_no_reason():
    scored = _scored(weeks=(1, 2, 3, 4, 5), fade=1, matchup=15)  # barely any FADE rows: a tiny offset
    fitted, _plain, row = _explained(scored, {FADE: True, MATCHUP: False})
    assert abs(fitted.residual.offsets["fade"]) < cal.RESIDUAL_MIN_MOVE
    assert cal.explain_gap(row, fitted).residual_reasons == ()
    _f, _p, clean = _explained(_scored(fade=15), {FADE: False, MATCHUP: False})
    assert (
        cal.explain_gap(clean, cal.fit(_scored(fade=15), before_week=6, residual_signals=("fade",))).residual
        == 0.0
    )


# --- the live slate ------------------------------------------------------------------------------------


def test_live_flags_are_the_archives_definition_and_the_edge_finder_moves_calpts_not_the_archive():
    from dfs import edge_finder, results_signals

    players = pd.DataFrame(
        {
            "Id": [1, 2, 3, 4],
            "Team": ["A", "A", "A", "B"],
            "Position": ["WR", "WR", "WR", "WR"],
            "ProjPts": [12.0, 11.0, 6.0, 9.0],
            "CalPts": [12.0, 11.0, 6.0, 9.0],
            "Edge": ["FADE↓", "", "", ""],
            "MatchupGroup": ["bottom", "bottom", "bottom", "top"],
        }
    )
    flags = results_signals.live_flags(players)
    # player 3 is a bottom-matchup WR but not his team's top two at the position: not in the group
    assert flags[FADE].tolist() == [True, False, False, False]
    assert flags[MATCHUP].tolist() == [True, True, False, False]
    res = cal.Residual(
        ("fade", "matchup"), {"fade": -1.2, "matchup": -0.6}, {"fade": 40, "matchup": 100}, {}, (2,)
    )
    fitted = cal.Calibration(sources=cal.CAL_SOURCES, train_rows=10, residual=res)
    moved = edge_finder._moved_players(
        players, pd.DataFrame({"Id": [1, 2, 3, 4]}), pd.DataFrame({"Id": [1]}), fitted
    )
    assert moved["CalPts"].tolist() == [10.2, 10.4, 6.0, 9.0]
    assert moved["CalPtsPlain"].tolist() == [12.0, 11.0, 6.0, 9.0] and moved[FADE].tolist() == [
        True,
        False,
        False,
        False,
    ]
    assert players["CalPts"].tolist() == [12.0, 11.0, 6.0, 9.0]  # the archive's players are untouched
    off = cal.Calibration(sources=cal.CAL_SOURCES, train_rows=10)
    assert edge_finder._moved_players(players, pd.DataFrame(), pd.DataFrame(), off) is players


# --- the flags on the scored weeks, and the backtest flag ----------------------------------------------


def test_the_scored_weeks_get_their_flags_from_the_archives_and_nothing_else_moves(monkeypatch):
    from dfs import results_signals

    scored = pd.DataFrame(
        {
            "season": 2026,
            "week": [2, 2, 3],
            "Id": ["a", "b", "a"],
            "Position": ["TE", "WR", "TE"],
            "DkActual": [5.0, 8.0, 7.0],
        }
    )
    seen = pd.DataFrame(  # what `evaluation_frame` joins: the week's archive, as of before kickoff
        {
            "week": [2, 2],
            "Id": ["a", "b"],
            "Edge": ["FADE↓", ""],
            "MatchupGroup": ["middle", "bottom"],
            "MatchupTop": [False, True],
            "Position": ["TE", "WR"],
            "ProjPts": [9.0, 11.0],
            "CalPts": [9.0, 11.0],
        }
    )
    monkeypatch.setattr(results_signals, "evaluation_frame", lambda frame, season, r6=None: seen)
    out = results_signals.attach_signal_flags(scored, 2026)
    assert out[FADE].tolist() == [True, False, False]  # week 3 has no archive: False, never dropped
    assert out[MATCHUP].tolist() == [False, True, False]
    assert out["DkActual"].tolist() == scored["DkActual"].tolist() and len(out) == len(scored)
    monkeypatch.setattr(results_signals, "evaluation_frame", lambda frame, season, r6=None: pd.DataFrame())
    assert not results_signals.attach_signal_flags(scored, 2026)[[FADE, MATCHUP]].any().any()


def test_the_backtest_flag_names_the_signals_and_moves_calpts_by_the_offsets_fitted_before_the_week(
    monkeypatch,
):
    from dfs import calpts_flag

    assert calpts_flag.signals_of("fade, matchup") == ("fade", "matchup")
    assert calpts_flag.signals_of(["valadj"]) == ("valadj",)
    for bad in ("", "nonsense", "fade,nonsense"):
        with pytest.raises(ValueError, match="calpts_residual"):
            calpts_flag.signals_of(bad)
    scored = _scored(weeks=(1, 2, 3, 4, 5), fade=15)
    scored["Id"] = range(1000, 1000 + len(scored))  # DraftKings ids are numbers
    monkeypatch.setattr(calpts_flag, "_scored", lambda season: scored.assign(season=2026))
    from dfs import results_loop

    week5 = scored[scored["week"] == 5]
    edge = pd.DataFrame({"Id": week5["Id"].to_numpy(), "CalPts": 10.0})
    moved, offsets = calpts_flag.moved_edge(edge, 5, ("fade",), 2026)
    assert offsets["fade"] < 0
    flagged = week5[FADE].to_numpy()
    assert (moved.loc[flagged, "CalPts"] == round(10.0 + offsets["fade"], 1)).all()
    assert (moved.loc[~flagged, "CalPts"] == 10.0).all()
    # the same offsets the scorecard's fit gives for week 5: nothing from week 5 itself
    assert offsets == cal.fit_residual(scored, before_week=5, signals=("fade",)).offsets
    assert results_loop._id_key(edge["Id"]).notna().all()
