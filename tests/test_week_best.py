"""Best plays (`week_best`): the top players at every price, by position; studs included, records shown."""

import html
import re

from test_week_plays import row

from dfs import week_best, week_views


def _p(name, pos, salary, vs, **kw):
    return row(name, pos, "DAL", "NYG", salary, 12.0, **{"vs Price": str(vs), **kw})


def _rows():
    return [
        _p("Rb Stud", "RB", 9000, -0.5, CashOwn="0.56"),
        _p("Rb Star", "RB", 7000, 1.9),
        _p("Rb Mid", "RB", 6900, 3.0),
        _p("Rb Gone", "RB", 8000, 9.0, Avail="OUT"),
        _p("Rb Maybe", "RB", 5400, 1.0, Avail="Q"),
        *[_p(f"Rb Cheap {i}", "RB", 4500, 5 - i) for i in range(5)],
        _p("Te Hot", "TE", 5000, 1.0, Edge="FADE↓"),
    ]


def _names(rows):
    return [r["Name"] for r in rows]


def test_each_price_ranks_its_own_players_by_vs_price_so_a_stud_is_never_crowded_out():
    up, mid, value = week_best.best(_rows())["RB"]
    assert _names(up) == ["Rb Star", "Rb Stud"]  # OUT is not a play, whatever his number
    assert _names(mid) == ["Rb Mid"]
    assert _names(value)[:3] == ["Rb Cheap 0", "Rb Cheap 1", "Rb Cheap 2"]


def test_the_bands_meet_with_no_gap_and_no_overlap():
    for pos, (up, mid) in week_best.BANDS.items():
        assert [week_best.band_of(pos, s) for s in (up, up - 100, mid, mid - 100)] == [0, 1, 1, 2]
        assert week_best.band_range(pos, 1) == f"${mid:,} to ${up - 100:,}"


def test_the_card_shows_three_a_cell_and_five_cheap_backs_and_says_where_the_order_is_weak():
    body = week_best.best_html(_rows())
    text = html.unescape(re.sub(r"<[^>]+>", " ", body))
    assert 'class="bpmore"' in body
    assert len(re.findall(r'class="bp"', body)) == 2 + 1 + 5 + 1  # RB up, middle, value; TE middle
    assert len(re.findall(r'class="bp x"', body)) == 1  # the sixth cheap back
    assert "top 3: +4.2 over the rest, 12/13 weeks" in text
    assert body.count(week_best.WEAK_WORDS) == 2  # TE's Pay up and Middle; none at RB
    assert 'class="own own20">56%' in body and 'class="tag q">Q' in body and ">Fade</span>" in body


def test_only_backs_and_receivers_below_pay_up_go_five_deep():
    deep = {(p, b) for p in week_best.BANDS for b, _ in week_best.BAND_NAMES if week_best.shown(p, b) == 5}
    assert deep == {("RB", "mid"), ("RB", "value"), ("WR", "mid"), ("WR", "value")}
    assert all(week_best.shown(p, "up") == week_best.SHOWN for p in week_best.BANDS)


def test_every_band_has_a_record_and_the_weak_cells_name_real_ones():
    keys = {k for k, _ in week_best.BAND_NAMES}
    assert set(week_best.RECORD) == keys
    assert all(pos in week_best.BANDS and band in keys for pos, band in week_best.WEAK)


def test_nothing_synced_says_so():
    assert "No slate synced yet" in week_best.best_html([])


def test_it_is_on_build_and_on_its_own_view_with_the_pool_beside_it():
    for place in ("plays", "pool"):
        assert {"build", "best", "everything"} == set(week_views.PLACES[place].split())
