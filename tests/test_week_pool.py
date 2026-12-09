"""The Board's Pool summary, Your stacks and Pool check, on the page (usability audit, fix 3's inventory)."""

from test_week_board import inputs
from test_week_plays import WED, row, slate_rows

from dfs import week_board, week_pool, week_top


def _panel(tmp_path, pool, rows=None):
    inp = inputs(tmp_path, rows or slate_rows(), WED)
    b = week_board.board(inp)
    return week_board.pool_panel(inp, b, pool), inp


def test_salaries_by_position_with_the_cheapest(tmp_path):
    panel, _ = _panel(tmp_path, {"Qb Alpha": "Cash", "Qb Beta": "Cash", "Wr Value": "GPP"})
    qb = panel.salaries["QB"]
    assert (qb.low, qb.high, qb.avg) == (5000, 6000, 5500)
    assert qb.cheapest == "Qb Beta" and qb.cheapest_salary == 5000
    assert "RB" not in panel.salaries  # nobody pooled there


def test_a_pooled_qb_shows_his_pooled_pass_catchers_and_the_bring_back(tmp_path):
    panel, _ = _panel(tmp_path, {"Qb Alpha": "Both", "Wr Value": "Cash", "Te Plain": "Cash", "Wr Out": "GPP"})
    (stack,) = panel.stacks
    assert stack.qb["Name"] == "Qb Alpha"
    assert [r["Name"] for r in stack.catchers] == ["Wr Value", "Te Plain"]  # DAL's pass catchers
    assert [r["Name"] for r in stack.bring_back] == ["Wr Out"]  # IND's, the other side of the game


def test_the_pool_check_names_a_pooled_player_whose_numbers_went_bad(tmp_path):
    rows = slate_rows()
    for r in rows:
        if r["Name"] == "Wr Value":
            r["Bust%"] = "10"  # a low bust rate: under his position's top-quartile cut
    rows.append(row("Wr Gone", "WR", "DAL", "IND", 5000, 9.0, ProjPts="12.5", Edge="FADE↓"))
    panel, _ = _panel(tmp_path, {"Wr Gone": "Cash", "Wr Value": "Cash"}, rows)
    flagged = {r["Name"]: why for r, why in panel.check}
    assert "Wr Gone" in flagged and "Wr Value" not in flagged
    assert any("below TFFB" in w for w in flagged["Wr Gone"]) and any(
        "FADE↓" in w for w in flagged["Wr Gone"]
    )


def test_the_quantile_is_sheets_percentile():
    assert week_pool._quantile([10, 20, 30, 40], 0.75) == 32.5
    assert week_pool._quantile([], 0.75) is None


def test_the_pool_panel_says_all_three(tmp_path):
    panel, _ = _panel(tmp_path, {"Qb Alpha": "Both", "Wr Value": "Cash"})
    html = week_top.pool_panel_html(panel, True, "live")
    assert "Salaries in your pool" in html and "Your stacks" in html and "bring-back none" in html
