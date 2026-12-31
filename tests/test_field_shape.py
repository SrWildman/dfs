"""The field on paper before lock (`field_shape`): its middle from ownership, and a lineup's own numbers."""

from __future__ import annotations

from datetime import timedelta

import pytest

from dfs import field_shape as fs

NINE = [f"P{i}" for i in range(9)]


def rows(own=0.5, pts=14.0, column="GppOwn", n=18):
    return [{"Name": f"P{i}", "CalPts": str(pts), column: "" if own is None else str(own)} for i in range(n)]


def test_the_middle_is_the_ownership_weighted_sum_plus_the_measured_shift():
    f = fs.forecast(rows(), "gpp")  # 18 players at 50%: a lineup of nine, 14 points each
    shift = fs.SHIFT["gpp"]
    assert f.points.mid == pytest.approx(9 * 14 + shift["points"].mid)
    assert f.points.lo < f.points.mid < f.points.hi and not f.rough
    assert f.own.mid == pytest.approx(18 * 0.25 + shift["own"].mid)
    assert f.low.mid == pytest.approx(shift["low"].mid)  # nobody is under 5%


def test_ownership_that_adds_up_to_less_than_nine_is_scaled_up():
    assert fs.forecast(rows(own=0.45), "gpp").points.mid == pytest.approx(
        fs.forecast(rows(), "gpp").points.mid
    )


def test_each_kind_reads_its_own_ownership():
    assert fs.forecast(rows(column="CashOwn"), "gpp") is None
    assert fs.forecast(rows(column="CashOwn"), "cash").kind == "cash"


def test_before_ownership_the_default_gives_a_rough_middle_and_nothing_on_ownership():
    f = fs.forecast(rows(own=None), "gpp", default=143.0)
    assert f.rough and f.points.mid == 143.0 - fs.DEFAULT_GAP["gpp"] and f.own is None and f.low is None
    assert f.points.lo < f.points.mid < f.points.hi
    assert fs.forecast(rows(own=0.1), "gpp") is None  # a few numbers are not published ownership
    assert fs.forecast(None, "gpp") is None


def test_early_ownership_is_not_used_and_the_miss_said_fits_the_time():
    """Before two days out the ownership forecast ran 5 to 8 points low, so only the Default speaks."""
    day = timedelta(hours=24)
    assert (
        fs.forecast(rows(), "gpp", 143.0, 3 * day).rough and fs.forecast(rows(), "gpp", None, 3 * day) is None
    )
    assert not fs.forecast(rows(), "gpp", 143.0, 1.5 * day).rough
    assert fs.miss("gpp", day) > fs.miss("gpp", timedelta(hours=1)) == fs.miss("gpp", None)


def test_a_lineups_own_numbers():
    edge = rows()
    edge[0]["GppOwn"] = "0.04"
    m = fs.measures(NINE, edge, "gpp")
    assert m.points == 126.0 and m.own == pytest.approx(4.04) and m.low == 1
    assert fs.measures(NINE[:8] + [""], edge, "gpp") == fs.Measures(None, None, None)  # not finished
    assert fs.measures(NINE[:8] + ["Nobody"], edge, "gpp").points is None
    assert fs.measures(NINE, rows(own=None), "gpp") == fs.Measures(126.0, None, None)
