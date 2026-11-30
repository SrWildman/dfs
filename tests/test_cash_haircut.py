"""The Lineups tab's Cash % haircut (Dec batch, item 8): fitted on the scored cash builds, at most 1, and 1
once the shown number tracks."""

import math

import pandas as pd

from dfs import cash_haircut as ch


def rows(weeks: dict[int, tuple[float, int, int]]) -> pd.DataFrame:
    """`{week: (shown, cashed, builds)}`."""
    out = []
    for week, (shown, cashed, n) in weeks.items():
        out += [{"season": 2026, "week": week, "shown": shown, "cashed": i < cashed} for i in range(n)]
    return pd.DataFrame(out)


def test_the_real_record_through_week_11_is_cut_to_what_cashed():
    """cash_shown.csv through Week 11: 30 builds over 4 weeks, shown 72.7% on average, 19 cashed."""
    frame = rows({7: (0.701, 1, 3), 8: (0.698, 5, 10), 9: (0.755, 8, 12), 11: (0.736, 5, 5)})
    h = ch.fit(frame)
    assert (h.builds, h.weeks) == (30, 4) and math.isclose(h.realized, 19 / 30)
    assert h.factor == round((19 / 30) / h.shown, 2) == 0.87 and not h.tracks
    assert h.note().startswith("Cash % shown x 0.87 until it tracks")


def test_it_tracks_after_enough_weeks_with_the_gap_inside_one_se():
    frame = rows({w: (0.6, 3 if w % 2 else 4, 6) for w in range(1, 7)})  # 50%/67%: shown 60%
    h = ch.fit(frame)
    assert h.weeks == 6 and abs(h.gap) <= h.se and h.factor == 1.0 and h.tracks
    assert h.note().endswith("so it tracks.")


def test_never_scaled_up_and_nothing_without_enough_builds():
    assert ch.fit(rows({w: (0.5, 6, 6) for w in range(1, 5)})).factor == 1.0  # shown under what happened
    assert ch.fit(rows({1: (0.9, 0, 5)})).factor == 1.0  # 5 builds: too few
    assert ch.fit(pd.DataFrame()) == ch.NONE
    assert ch.load(ch.CASH_SHOWN_FILE.parent / "missing.csv") == ch.NONE
