"""His lineups against the field on the Week page (`week_field`): before lock, and the closed week's."""

from __future__ import annotations

import re

from test_week_gpp import ALLEN, CASH, GOFF, edge, inputs, tab
from test_week_plays import page_text

from dfs import edge_at_lock, field_shape, week_field


def wide(own=True):
    """The slate with enough ownership on it to count as published, in both columns."""
    rows = [dict(r) for r in edge()]
    for r in rows:
        r["GppOwn"] = r["CashOwn"] = "0.7" if own else ""
    if own:
        next(r for r in rows if r["Name"] == "Wr One")["GppOwn"] = "0.02"
    return rows


def text(html: str) -> str:
    return re.sub(r"\s+", " ", page_text(html))


def draw(inp, *lineups):
    return week_field.card_html(inp, tab(*lineups, data=inp.edge), "read now")


def test_each_kind_is_drawn_against_its_own_field_best_points_first():
    inp = inputs(edge=wide())
    html = draw(inp, ("L2", "Cash", CASH), ("L3", "GPP", ALLEN), ("L4", "GPP", GOFF))
    said = text(html)
    assert html.index('data-lineup="L4"') < html.index('data-lineup="L3"') < html.index('data-lineup="L2"')
    assert said.index("GPP lineups") < said.index("Cash lineups")
    mid = field_shape.forecast(inp.edge, "gpp").points.mid
    assert f"The middle of the GPP field: {mid:.0f} points" in said and "off by 1.2 points on average" in said
    assert "The middle of the double-up field" in said and "from the Lineups tab, read now" in said
    assert html.count('class="fstrip"') == 9  # three strips a lineup
    assert "1 under 5%" in said and "St. Brown, LaPorta" in said
    assert "the Default" not in said  # no build yet: no dashed line and no gap to it


def test_the_default_is_the_dashed_line_and_a_gap_in_words():
    default = {"names": CASH, "players": [], "projection": 1.0}
    inp = inputs(edge=wide(), cash_core={"default": default})
    html = draw(inp, ("L3", "GPP", ALLEN), ("L2", "Cash", CASH))
    said = text(html)
    # the Default in today's CalPts (129), not the total its build saved
    assert "117" in said and "12 under the Default" in said and "level with the Default" in said
    assert html.count('class="fmark"') == 2  # on the points strip only


def test_before_ownership_there_are_points_only_and_it_says_rough():
    inp = inputs(edge=wide(own=False), cash_core={"default": {"names": CASH}})
    html = draw(inp, ("L4", "GPP", GOFF), ("L2", "Cash", CASH))
    assert "a rough guess from the Default until ownership settles" in text(html)
    assert html.count('class="fstrip"') == 2 and "owned in all" not in text(html)
    bare = draw(inputs(edge=wide(own=False)), ("L4", "GPP", GOFF), ("L2", "Cash", CASH))
    assert "No field to draw yet" in text(bare) and "fstrip" not in bare


def test_an_unfinished_lineup_says_what_it_lacks_and_no_lineup_says_what_to_do():
    inp = inputs(edge=wide())
    html = draw(inp, ("L2", "Cash", CASH), ("L5", "GPP", GOFF[:7] + ["", "Packers"]))
    assert "L5 8 of 9, FLEX empty" in text(html)
    assert "Type a lineup on the Lineups tab" in text(week_field.card_html(inp, []))


def test_every_mark_stays_on_its_strip():
    html = week_field.strip(500.0, field_shape.Band(-50.0, 100.0, 900.0), (90.0, 150.0), "t", 1.0)
    spots = [float(x) for x in re.findall(r"left:([\d.]+)%", html)]
    assert spots and all(0.0 <= x <= 100.0 for x in spots)


# -- the closed week -------------------------------------------------------------------------------------


def row(
    week, nine, points, *, fee="10", fmt="SE GPP", key="c1", margin="-5", finish="0.4", qb="Jared Goff", **kw
):
    return {
        **dict.fromkeys(edge_at_lock.COLUMNS, ""),
        "season": "2026", "week": str(week), "contest_key": key, "format": fmt, "fee": fee,
        "paid_share": "0.22", "proj_calpts": str(points), "line": "140", "margin": margin,
        "field_p25_calpts": "126", "field_p50_calpts": "130", "field_p75_calpts": "134",
        "pct_calpts": "0.7", "finish": finish, "qb": qb, "nine": nine, **kw,
    }  # fmt: skip


ROWS = [
    row(13, "a", 127),
    row(14, "b", 135, margin="4", finish="0.9"),
    row(14, "b", 135, key="c2", finish="0.5"),  # the same nine in a second contest: one lineup
    row(14, "c", 125, qb="Joe Milton III"),
    row(14, "d", 120, fee="1"),  # a fun contest
    row(14, "e", 120, fmt="Double Up"),
    row(14, "f", 120, field_p50_calpts=""),  # saved before the columns existed
    row(15, "g", 120),  # a later week
]


def test_one_lineup_a_week_without_fun_contests_cash_or_old_rows():
    found = edge_at_lock.gpp_lineups(ROWS, 2026, 14)
    assert [(x.week, x.points, x.contests) for x in found] == [(13, 127, 1), (14, 135, 2), (14, 125, 1)]
    both = found[1]
    assert both.cashed == 0.5 and both.finish == 0.7 and not both.below and found[2].below
    assert edge_at_lock.gpp_text(found, 14) == (
        "GPP lineups that started below their field's middle: 1 of 2 this week, 2 of 3 this season."
    )
    assert edge_at_lock.gpp_text(found, 12).endswith("middle: 2 of 3 this season.")
    assert edge_at_lock.gpp_text([], 14) == ""


def test_the_close_card_draws_the_week_and_the_season(tmp_path):
    edge_at_lock.replace_week(ROWS[:1], 2026, 13, tmp_path / "contests" / "edge_at_lock.csv")
    edge_at_lock.replace_week(ROWS[1:7], 2026, 14, tmp_path / "contests" / "edge_at_lock.csv")
    inp = inputs()
    inp.data_dir = tmp_path
    html = week_field.close_html(inp)
    said = text(html)
    assert "1 of 2 this week, 2 of 3 this season" in said
    assert "started below it cashed 0% of the time (2 lineups), the rest 50% (1)" in said
    assert "Goff 2 contests" in said and "5 above the middle" in said and "70% of the field beaten" in said
    assert html.count('class="dot GPP') == 3 and html.count('class="dot GPP strong"') == 2


def test_nothing_is_drawn_until_a_week_has_the_comparison(tmp_path):
    inp = inputs()
    assert week_field.close_html(inp) == ""
    inp.data_dir = tmp_path
    assert week_field.close_html(inp) == ""
