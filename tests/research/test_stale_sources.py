"""ST1 (`research.stale_sources`): the rule, the walk-forward threshold and the bar, on made-up players."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from dfs import calibration as cal
from dfs.research import stale_sources as st

FITTED = cal.Calibration(
    sources=("ProjPts", "SleeperPts", "FantasyProsPts"),
    bias={("ProjPts", "RB", 3): 4.0, ("SleeperPts", "RB", 3): 4.0, ("FantasyProsPts", "RB", 3): 4.0},
    weights={"RB": {"ProjPts": 0.5, "SleeperPts": 0.25, "FantasyProsPts": 0.25}},
    train_rows=100,
)


def player(tffb, sleeper, fp, espn=np.nan, props=np.nan, **kw):
    agg = float(np.nanmean([tffb, sleeper, fp]))
    row = {"Position": "RB", "Salary": 9000, "ProjPts": tffb, "SleeperPts": sleeper, "FantasyProsPts": fp}
    return {**row, "EspnPts": espn, "PropPts": props, "AggPts": agg, "Avail": "Q", "CalPts": 18.8, **kw}


def test_a_cut_player_keeps_only_the_sources_that_are_not_lagging_and_no_bias():
    gibbs = player(3.6, 26.8, 11.7, 27.9, 28.7)
    caught_up = player(6.0, 24.0, 7.0, 25.0, 25.0)  # FantasyPros has cut him too: it stays in
    out = st.ruled(pd.DataFrame([gibbs, caught_up]), FITTED, 0.6)
    assert out["CalPts"].tolist() == [3.6, pytest.approx((0.5 * 6 + 0.25 * 7) / 0.75, abs=0.05)]
    assert out["AggPts"].tolist() == [3.6, 6.5]


def test_the_rule_leaves_everyone_else_exactly_as_he_was():
    frame = pd.DataFrame(
        [
            player(11.2, 5.9, 10.1, 6.0),  # Vaki: TFFB is the high one
            player(17.0, 18.0, 16.0),
            player(2.0, 5.0, 5.0),  # the others are under 6
            player(3.0, 20.0, np.nan),  # one other source is not a consensus
            player(3.0, 20.0, 20.0, Position="DST"),
            player(3.0, 20.0, 20.0, Avail="OUT"),  # already 0 by the not-playing fix
        ]
    )
    assert not st.fires(frame, 0.8).any()
    pd.testing.assert_series_equal(st.ruled(frame, FITTED, 0.8)["CalPts"], frame["CalPts"])


def earlier(n, good):
    """`n` candidate rows on which only the threshold `good` is exact."""
    rows = pd.DataFrame({"candidate": True, "points": [5.0] * n, "CalPts": 10.0})
    return rows.assign(**{f"cal_{t}": 5.0 if t == good else 10.0 for t in st.THRESHOLDS})


def test_the_threshold_is_the_best_on_earlier_rows_or_off():
    assert st.choose_threshold(earlier(12, 0.55)) == 0.55
    assert st.choose_threshold(earlier(9, 0.55)) is None  # too few rows
    assert st.choose_threshold(earlier(12, None)) is None  # nothing beats leaving CalPts alone
    tie = earlier(12, 0.7).assign(**{"cal_0.5": 5.0})
    assert st.choose_threshold(tie) == 0.5


def season(weeks, cut_points=0.0):
    rows = []
    for week in range(1, weeks + 1):
        for i in range(6):
            points = 12.0 + i % 5
            rows.append(player(points, points, points, Avail="", DkActual=points, Status="scored"))
        for _ in range(12):
            rows.append(player(3.0, 20.0, 20.0, DkActual=cut_points, Status="scored"))
        for r in rows[-18:]:
            r.update(week=week, season=2026, RosterablePool=True)
    return pd.DataFrame(rows).drop(columns="CalPts")


def test_no_week_sees_its_own_or_later_results():
    scored = season(weeks=4)
    base = st.walk_forward(scored)
    changed = scored.copy()
    changed.loc[changed["week"] >= 4, "DkActual"] = 40.0
    again = st.walk_forward(changed)
    for week in (2, 3, 4):
        a, b = base[base["week"] == week], again[again["week"] == week]
        assert a["RuleCal"].tolist() == b["RuleCal"].tolist()
        assert a["t"].tolist() == b["t"].tolist() or a["t"].isna().all() and b["t"].isna().all()
    assert base.loc[base["week"] == 2, "t"].isna().all()  # nothing earlier to choose on
    assert base.loc[base["week"] == 4, "on"].sum() == 12


def test_the_bar_needs_every_part():
    frame = st.walk_forward(season(weeks=5))
    v = st.verdict(frame)
    assert v["rows"] == 36 and sorted(v["by_week"]) == [3, 4, 5]
    assert all(gain > 0 for gain in v["by_week"].values()) and v["parts"]["unseen weeks"] is True
    assert v["parts"]["rows and weeks"] is False and v["passed"] is False  # 3 weeks, and it needs 6


def test_first_cut_reads_a_fall_that_stands_and_a_source_that_dropped_him():
    assert st.first_cut([("a", 20.0), ("b", 13.0), ("c", 4.0)]) == ("b", 0.65)
    assert st.first_cut([("a", 20.0), ("b", 5.0), ("c", 19.0)]) is None  # it came back
    assert st.first_cut([("a", None), ("b", 20.0), ("c", None)]) == ("c", 0.0)
    assert st.first_cut([("a", 10.0), ("b", 9.0)]) is None
