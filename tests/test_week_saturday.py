"""The design pass's Saturday (Sam, 2026-11-17): the slate digest before a build, "Chalk you're not on" after
one, and "Someone else..." for an open spot."""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime

from test_week_plays import inputs, slate_rows

from dfs import week_board as wb
from dfs import week_page, week_saturday, week_top


def chalk_slate():
    """Wr Star is Week 9's CeeDee Lamb: 58% of the double-up field, not in the cash lineup."""
    rows = slate_rows(
        alpha={"CashOwn": "0.62"},
        star={"CashOwn": "0.58"},  # Questionable: listed all the same
        value={"CashOwn": "0.30"},
    )
    for r in rows:
        r["CashOwn"] = r.get("CashOwn") or "0.04"
        if r["Name"] == "Wr Out":
            r["CashOwn"] = "0.50"  # OUT: never listed, however owned
    return rows


def core(names):
    players = [{"name": n, "position": "", "team": "", "salary": 0, "projection": 0.0} for n in names]
    return {
        "default": {
            "names": names,
            "ids": [""] * len(names),
            "projection": 120.0,
            "left": 1500,
            "players": players,
        },
        "core": [],
        "open": [],
    }


def test_chalk_youre_not_on_catches_a_ceedee_lamb_and_leaves_out_who_you_have_and_who_is_out(tmp_path):
    inp = inputs(tmp_path, chalk_slate(), cash_core=core(["Qb Alpha", "Rb Fine"]))
    names, where = week_saturday.your_cash_lineup(inp)
    assert names == ["Qb Alpha", "Rb Fine"] and "Default" in where
    got = [r["Name"] for r in week_saturday.chalk_not_on(inp, names)]
    assert got == ["Wr Star", "Wr Value"]  # most owned first; 30% counts; Qb Alpha is his; Wr Out is OUT
    card = html.unescape(week_saturday.chalk_html(inp))
    text = re.sub(r"<[^>]+>", " ", card)
    assert "Chalk you're not on" in text and "58%" in text and "$9,000" in text and "21.0" in text
    assert 'class="how"' in card  # how it is built, and from what


def test_chalk_waits_for_ownership_and_says_so(tmp_path):
    rows = slate_rows()
    for r in rows:
        r["CashOwn"] = ""
    inp = inputs(tmp_path, rows, cash_core=core(["Qb Alpha"]))
    assert week_saturday.chalk_not_on(inp, ["Qb Alpha"]) is None


SAT_NIGHT = datetime(2026, 11, 7, 21, 0, tzinfo=UTC)  # Saturday, the build day


def test_before_the_build_day_your_pool_leads_and_the_chalk_is_an_early_guess(tmp_path):
    page = week_page.render(inputs(tmp_path, chalk_slate(), cash_core=core(["Qb Alpha", "Rb Fine"])))
    order = [page.index(f'id="{x}"') for x in ("pool", "likes", "chalk-off", "open-spots", "digest")]
    assert order == sorted(order)
    early = html.unescape(page[order[2] : page.index("</section>", order[2])])
    assert "Early chalk guess" in early and "Early: most of Sunday's chalk isn't here yet" in early
    assert "Star 58%" in early
    assert '<details class="dfold"><summary><h2>Open spots and cash core' in page  # one line


def test_on_the_build_day_the_chalk_leads_then_the_open_spots_and_the_core(tmp_path):
    data = chalk_slate()
    page = week_page.render(inputs(tmp_path, data, SAT_NIGHT, cash_core=core(["Qb Alpha", "Rb Fine"])))
    order = [page.index(f'id="{x}"') for x in ("chalk-off", "open-spots", "cash-board", "likes", "pool")]
    assert order == sorted(order)
    assert "The data likes</h2>" in page and "Early chalk guess" not in page
    before = week_page.render(inputs(tmp_path / "b", data, SAT_NIGHT))  # no build yet: the slate leads
    assert 'id="chalk-off"' not in before
    assert before.index('id="digest"') < before.index('id="likes"') < before.index('id="pool"')


def test_the_chalk_is_in_two_groups_with_their_records_and_the_maybes_are_one_line(tmp_path):
    data = chalk_slate()
    next(r for r in data if r["CashOwn"] == "0.04")["CashOwn"] = "0.24"
    inp = inputs(tmp_path, data, cash_core=core(["Qb Alpha", "Rb Fine"]))
    card = re.sub(r"<[^>]+>", "", html.unescape(week_saturday.chalk_html(inp)))
    assert "Chalk, 45% and up 24 of 24 were right" in card
    assert "Likely, 30 to 44% 15 of 24 were right" in card
    assert "Maybe, 20 to 29% (7 of 28 were right): " in card and "24%" in card
    assert "over the last six scored weeks" in card


def test_the_chalk_compares_with_the_lineup_marked_cash_when_there_is_one(tmp_path):
    inp = inputs(tmp_path, chalk_slate(), cash_core=core(["Qb Alpha", "Rb Fine"]))
    typed = [
        {"label": "L2", "marker": "Cash", "names": ["Wr Star"]},
        {"label": "L3", "marker": "", "names": ["X"]},
    ]
    assert week_saturday.your_cash_lineup(inp, typed) == (["Wr Star"], "your cash lineup (L2)")
    assert week_saturday.your_cash_lineup(inp, typed[1:])[1] == "the Default cash lineup"


def test_the_digest_ranks_games_by_total_with_implied_totals_and_three_plays_per_position(tmp_path):
    inp = inputs(tmp_path, chalk_slate())
    body = html.unescape(week_saturday.digest_html(inp, wb.board(inp)))
    text = re.sub(r"<[^>]+>", " ", body)
    assert text.index("52.5") < text.index("38.5")  # the high total first
    assert "DAL 29.2" in text  # 52.5 / 2 + 6 / 2: the favorite's implied total
    assert "Best plays" in text and 'class="how"' in body
    for pos, rows in week_saturday.best_plays(wb.board(inp)).items():
        assert len(rows) <= week_saturday.BEST_PER_POS, pos
        assert [r.calpts for r in rows] == sorted((r.calpts for r in rows), reverse=True), pos


def test_someone_else_offers_who_fits_the_slot_and_the_salary_left_as_differences(tmp_path):
    cc = core(["Qb Alpha", "Wr Value"])
    spot = {
        "slot": "FLEX",
        "default": {"name": "Wr Value", "salary": 4000, "cash_own": 0.30},
        "alternatives": [],
    }
    inp = inputs(tmp_path, chalk_slate(), cash_core=cc)
    opts = week_saturday.spot_options(inp, spot, cc["default"])
    # FLEX takes RB / WR / TE; at most $4,000 + the $1,500 the Default leaves; never OUT or in the Default
    assert {o["name"] for o in opts} == {"Te Plain", "Te Fade", "Rb Warn", "Rb Fine"}
    fade = next(o for o in opts if o["name"] == "Te Fade")
    assert fade["d_points"] == -3.0 and fade["d_salary"] == -500 and fade["cash_own"] == 0.04
    assert [o["d_points"] for o in opts] == sorted((o["d_points"] for o in opts), reverse=True)
    assert week_saturday.fits_spot(inp, spot, cc["default"], "id-Wr Star") is None  # $9,000: too dear
    assert week_saturday.fits_spot(inp, spot, cc["default"], "id-Qb Beta") is None  # a QB is not a FLEX
    assert week_saturday.fits("RB2", "RB") and not week_saturday.fits("RB2", "WR")


def test_a_gap_of_a_point_or_less_is_a_tie():
    assert week_top._is_tie({"d_points": -1.0}) and week_top._is_tie({"d_points": 0.4})
    assert not week_top._is_tie({"d_points": -1.1})
