"""The small-slate scorecard (Small slates Tier 2, item 2): one row per small slate, one close-report line per
slate size, measure only.

The records are synthetic, in the shape Thanksgiving 2026's close left them (`data/slates/thu/contests/`): a
3-game slate, his six GPP entries in one N-max GPP and no double-up, so no line and no cash rate. No
DraftKings data is kept in git.
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from dfs import close_research, slate, small_slate_card, small_slate_store, week_review

SEASON, WEEK = 2026, 12

# `field_own.slate_scores` rows (ownership in fractions: 0.031 = 3.1 points): GPP only on Thanksgiving
THANKSGIVING_OWN = [
    {
        "Week": 12,
        "Format": "gpp",
        "Model": "TFFB Own%",
        "n": 40,
        "MAE": 0.031,
        "Chalk n": 6,
        "Chalk bias": -0.042,
    },
    {"Week": 12, "Format": "gpp", "Model": "Ours", "n": 40, "MAE": 0.034, "Chalk n": 6, "Chalk bias": 0.010},
    {"Week": 11, "Format": "gpp", "Model": "TFFB Own%", "n": 99, "MAE": 0.5, "Chalk n": 9, "Chalk bias": 0.5},
]
# `decisions.csv`: one row per entry; copies = the other entries in that contest with the same nine players
THANKSGIVING_DECISIONS = [
    {"season": "2026", "week": "12", "cls": "gpp", "cashed": "False", "copies": c}
    for c in ("1", "1", "0", "0", "0", "0")
] + [{"season": "2026", "week": "11", "cls": "cash", "cashed": "True", "copies": "40"}]
# `edge_at_lock.csv`: one row per lineup and contest; Thanksgiving had no double-up
THANKSGIVING_EDGE = [
    {
        "season": "2026",
        "week": "12",
        "contest_key": "1",
        "format": "N-max GPP",
        "line": "180",
        "field_mean_pts": "155",
    },
]


def thanksgiving_row(**over):
    return small_slate_card.row(
        SEASON,
        WEEK,
        "thu",
        3,
        ownership=over.get("ownership", THANKSGIVING_OWN),
        decisions=over.get("decisions", THANKSGIVING_DECISIONS),
        edge_rows=over.get("edge_rows", THANKSGIVING_EDGE),
    )


def test_the_thanksgiving_row():
    row = thanksgiving_row()
    assert list(row) == small_slate_card.COLUMNS
    assert (row["season"], row["week"], row["SlateKey"], row["games"]) == (2026, 12, "thu", 3)
    assert row["gpp_tffb_mae"] == 0.031 and row["gpp_ours_mae"] == 0.034
    assert row["gpp_tffb_chalk_bias"] == -0.042 and row["gpp_ours_chalk_bias"] == 0.010
    assert math.isnan(row["cash_tffb_mae"]) and math.isnan(row["cash_ours_mae"])
    assert row["entries"] == 6 and row["copies_mean"] == pytest.approx(2 / 6)
    assert row["duplicated_share"] == pytest.approx(2 / 6)
    assert row["double_ups"] == 0 and math.isnan(row["du_line_minus_mean"])
    assert row["cash_entries"] == 0 and math.isnan(row["cash_rate"])


def test_the_thanksgiving_close_line():
    frame = pd.DataFrame([thanksgiving_row()])
    assert small_slate_card.summary_lines(frame) == [
        "Small slates, 3 games (n=1): TFFB own MAE 3.1 vs ours 3.4 (GPP; chalk bias -4.2 vs +1.0); no "
        "double-ups; copies 0.3 a lineup (33% duplicated); too few to fit anything"
    ]


def test_a_slate_with_double_ups_shows_the_line_and_the_cash_rate():
    decisions = [
        {"season": "2026", "week": "12", "cls": "cash", "cashed": c, "copies": "3"}
        for c in ("True", "True", "False")
    ]
    edge = [
        {
            "season": "2026",
            "week": "12",
            "contest_key": "7",
            "format": "Double Up",
            "line": "150",
            "field_mean_pts": "140",
        },
        {
            "season": "2026",
            "week": "12",
            "contest_key": "7",
            "format": "Double Up",
            "line": "150",
            "field_mean_pts": "140",
        },
        {
            "season": "2026",
            "week": "12",
            "contest_key": "8",
            "format": "Double Up",
            "line": "146",
            "field_mean_pts": "140",
        },
    ]
    row = thanksgiving_row(decisions=decisions, edge_rows=edge)
    assert row["double_ups"] == 2 and row["du_line_minus_mean"] == pytest.approx(8.0)
    assert row["cash_rate"] == pytest.approx(2 / 3)
    line = small_slate_card.summary_lines(pd.DataFrame([row]))[0]
    assert "double-up line +8.0 over the field mean (2 double-ups), cash rate 67%" in line


def test_one_line_per_slate_size_and_the_fit_message_from_three():
    rows = [dict(thanksgiving_row(), week=w, games=g) for w, g in ((12, 3), (15, 2), (16, 3), (19, 3))]
    lines = small_slate_card.summary_lines(pd.DataFrame(rows))
    assert [line.split(":")[0] for line in lines] == [
        "Small slates, 2 games (n=1)",
        "Small slates, 3 games (n=3)",
    ]
    assert lines[0].endswith("too few to fit anything")
    assert (
        "3 slates: the slate-size ownership term may be fitted (registry S1), nothing is switched on"
        in lines[1]
    )
    assert small_slate_card.summary_lines(pd.DataFrame()) == []


def test_the_store_keeps_each_slates_own_file_and_reads_them_all():
    with slate.active("thu"):
        p = small_slate_store.upsert(thanksgiving_row())
        small_slate_store.upsert(dict(thanksgiving_row(), copies_mean=9.0))  # a rerun replaces the week's row
    assert p.parts[-4:] == ("slates", "thu", "contests", "small_slates.csv")
    main_row = dict(thanksgiving_row(), SlateKey="main", week=19)
    small_slate_store.upsert(main_row)
    rows = small_slate_store.load_all(SEASON)
    assert sorted(rows["SlateKey"]) == ["main", "thu"]
    assert rows.loc[rows["SlateKey"] == "thu", "copies_mean"].tolist() == [9.0]
    assert small_slate_store.load_all(2025).empty


def _contests_on_disk(monkeypatch, games):
    from dfs import edge_at_lock, field_own
    from dfs.sim import contest_retro

    teams = ["DET", "GB", "DAL", "KC", "BAL", "CIN", "NYG", "PHI", "SF", "LAR"][: games * 2]
    edge = pd.DataFrame({"Team": teams, "Opp": [teams[i ^ 1] for i in range(len(teams))]})
    monkeypatch.setattr(contest_retro, "pre_lock_edge", lambda week, season: edge)
    monkeypatch.setattr(field_own, "slate_scores", lambda *a, **k: pd.DataFrame(THANKSGIVING_OWN))
    monkeypatch.setattr(edge_at_lock, "read", lambda path=None: THANKSGIVING_EDGE)
    folder = week_review._contests_dir()
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(THANKSGIVING_DECISIONS).to_csv(folder / "decisions.csv", index=False)


def test_the_week_review_records_a_small_slate_and_says_its_line(monkeypatch):
    said = []
    with slate.active("thu"):
        _contests_on_disk(monkeypatch, 3)
        week_review.say_small_slate(SEASON, WEEK, said.append)
        recorded = small_slate_store.read(small_slate_store.path())
    assert len(recorded) == 1 and recorded.loc[0, "games"] == 3 and recorded.loc[0, "SlateKey"] == "thu"
    assert said == small_slate_card.summary_lines(recorded)


def test_a_main_size_slate_records_nothing(monkeypatch):
    said = []
    _contests_on_disk(monkeypatch, 5)
    week_review.say_small_slate(SEASON, WEEK, said.append)
    assert said == [] and not small_slate_store.path().exists()


def test_the_close_report_carries_the_line_only_once_a_small_slate_closed():
    assert close_research._small_slate_results(SEASON) == []
    with slate.active("thu"):
        small_slate_store.upsert(thanksgiving_row())
    (result,) = close_research._small_slate_results(SEASON)
    assert result.key == "scorecards.small_slates" and result.verdict == "Measure only: 1 small slate"
    assert result.headline == small_slate_card.summary_lines(small_slate_store.load_all(SEASON))


def test_small_slate_is_a_review_part_that_needs_standings():
    assert "small_slate" in week_review.PARTS and "small_slate" in week_review.NEEDS_STANDINGS
    assert week_review.PARTS[-1] == "close"
