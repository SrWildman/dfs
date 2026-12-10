"""Bankroll health (Plan K item 1): the Season tab's curve, the Bankroll block and the stake guide."""

from __future__ import annotations

from dfs import bankroll_health as bh
from dfs.config import StakesConfig

# The Season tab's header in a shuffled order: columns are found by header, never by position.
HEADER = ["Week", "GPP Net", "Cash Net", "Ending Bankroll", "Betting Net", "Other Net", "Cash Risked",
          "GPP Risked", "Betting Risked", "Other Risked", "Total Net"]  # fmt: skip
GRID = [
    HEADER,
    [1, "$10.00", "($5.00)", "$205.00", 0, 0, 20, 30, 0, 0, 5],
    [2, -40, 10, 175, "$5.00", "-$5.00", 20, 40, 10, 5, -30],
    [3, "", "", "", "", "", "", "", "", "", ""],  # a week not played yet
]
BLOCK = [
    ["Starting Bankroll", "$175.00", "", "Weekly Budget", "$50.00"],
    ["Weekly Cost", "$12.00", "", "% Budget Remaining", "80%"],
]


def test_season_rows_are_found_by_header_and_empty_weeks_dropped():
    rows = bh.season_rows(GRID)
    assert [r["week"] for r in rows] == [1, 2]
    assert rows[0]["cash_net"] == -5.0 and rows[0]["gpp_net"] == 10.0
    assert rows[1]["other_net"] == -5.0


def test_the_curve_is_cumulative_per_series_with_spend_as_a_share():
    curve = bh.curve(bh.season_rows(GRID))
    assert curve[0]["cum"] == {"dfs": 5.0, "betting": 0.0, "other": 0.0, "total": 5.0}
    assert curve[1]["cum"] == {"dfs": -25.0, "betting": 5.0, "other": -5.0, "total": -25.0}
    assert curve[0]["spend_share"] is None  # no bankroll known before Week 1
    assert curve[1]["start"] == 205.0
    assert abs(curve[1]["spend_share"] - 75 / 205) < 1e-9


def test_block_values_are_read_by_label():
    block = bh.block_values(BLOCK)
    assert block == {
        "Starting Bankroll": 175.0,
        "Weekly Budget": 50.0,
        "Weekly Cost": 12.0,
        "% Budget Remaining": 0.8,
    }


def test_your_rules_win_over_the_weekly_budget():
    guide = bh.stake_guide(StakesConfig(max_pct_bankroll_per_week=10, max_entry_fee_pct=2), 200.0, 80.0)
    assert guide.source == "your rules"
    assert guide.week == 20.0 and guide.entry == 4.0
    assert bh.over_sentence(80.0, 200.0, guide) == (
        "Your Weekly Budget $80.00 is above what a $200.00 bankroll supports under your 10%-a-week rule "
        "($20.00): 4 times the guide."
    )


def test_without_rules_the_guide_is_the_weekly_budget_and_never_over():
    out = bh.payload(bh.season_rows(GRID), bh.block_values(BLOCK), StakesConfig())
    g = out["guide"]
    assert g["source"] == "Weekly Budget"
    assert g["week"] == 50.0
    assert g["pct_week"] == round(50 / 175 * 100, 1)
    assert "tiers" not in g  # the cash and GPP dollars are the STAKES block's (`stakes.week_money`)
    assert out["over"] == "" and out["budget_left"] == 38.0


def test_the_proposal_is_never_used_for_the_guide(monkeypatch):
    from dfs import stakes

    def boom(*a, **k):
        raise AssertionError("stakes.propose must not be called")

    monkeypatch.setattr(stakes, "propose", boom)
    assert bh.stake_guide(StakesConfig(), 175.0, 50.0).source == "Weekly Budget"


def test_no_budget_and_no_rules_means_no_guide():
    guide = bh.stake_guide(StakesConfig(), 175.0, None)
    assert guide.source == "none" and guide.week is None
    assert bh.over_sentence(None, 175.0, guide) == ""
    within = bh.stake_guide(StakesConfig(max_pct_bankroll_per_week=50), 200.0, 50.0)
    assert bh.over_sentence(50.0, 200.0, within) == ""


def test_an_empty_sheet_reads_as_nothing():
    assert bh.season_rows([]) == []
    assert bh.season_rows([["Not the header"]]) == []
    assert bh.curve([]) == []
    assert bh.block_values([]) == {}


# the Bankroll tab's STAKES block as `sheet_stakes.build_layout` writes it: label, value, how
STAKES_GRID = [
    ["STAKES  -  your own history and your own rules"],
    [],
    ["Cash", 285, -0.257],  # the by-format table's own Cash row is not the plan's
    ["THIS WEEK'S PLAN  -  your rules, as arithmetic"],
    ["Weekly budget (B6)", 250, "typed on this tab"],
    ["Split", "Cash 26% / GPP 54%"],
    ["Cash amount", 65.6],
    ["GPP amount", "$134.40"],
    ["Betting amount", 50],
    ["Largest single entry", "no limit set"],
]


def test_the_stakes_blocks_split_is_read_by_label_and_is_the_one_plan():
    from dfs import stakes

    block = bh.stakes_values(STAKES_GRID)
    assert block == {"budget": 250.0, "cash": 65.6, "gpp": 134.4, "betting": 50.0}
    assert bh.stakes_values([[], ["Cash"]]) == {}
    out = bh.payload([], {"Weekly Budget": 250.0}, StakesConfig(), stakes_block=block)
    assert stakes.week_money(out) == stakes.WeekMoney(250.0, 65.6, 134.4, 50.0)


def test_b6_decides_when_the_stakes_block_was_built_on_another_budget():
    from dfs import stakes

    old = {"budget": 250.0, "cash": 65.6, "gpp": 134.4, "betting": 50.0}
    out = bh.payload([], {"Weekly Budget": 100.0}, StakesConfig(), stakes_block=old)
    assert stakes.week_money(out) == stakes.WeekMoney(100.0, 26.24, 53.76, 20.0)


def test_without_the_block_only_the_budget_is_known():
    from dfs import stakes

    plan = stakes.week_money(bh.payload([], {"Weekly Budget": 250.0}, StakesConfig()))
    assert plan.budget == 250.0 and not plan.split
    assert stakes.week_money(None) is None and stakes.week_money({"budget": None}) is None


def test_the_labels_read_are_the_ones_the_block_writes():
    from dfs import stakes
    from dfs.sheet_stakes import build_layout

    stats = {b: stakes.Stat(200, 100.0, 10.0, 0.1, 0.5, None, 5) for b in stakes.BUCKETS}
    cfg = StakesConfig()
    plan = stakes.make_plan(cfg, budget=250.0, bankroll=282.52, stats=stats)
    grid = build_layout([], plan, cfg, season=2026, first_season=2021, last_season=2026, log_entries=1).rows
    assert bh.stakes_values(grid) == {"budget": 250.0, "cash": 100.0, "gpp": 100.0, "betting": 50.0}
