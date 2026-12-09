"""The one "data likes, not in your pool" list (usability audit, fix 3): what is on it, what is not, that the
page and the sheet Board draw the same list, and the page's section."""

from test_week_board import inputs
from test_week_plays import WED, row, slate_rows

from dfs import week_board, week_likes, week_top


def _rows():
    rows = slate_rows()
    rows += [
        row("Qb Cheap", "QB", "NE", "NYJ", 4600, 17.5, Spread="-1.5", **{"vs Price": "4.2"}),
        row("Wr Cheap", "WR", "NE", "NYJ", 3200, 13.0, Spread="-1.5", **{"vs Price": "5.0"}),
    ]
    for r in rows:
        r.setdefault("vs Price", "")
    return rows


def _likes(tmp_path, pool=None):
    inp = inputs(tmp_path, _rows(), WED)
    b = week_board.board(inp)
    return week_likes.data_likes(b, inp.edge, pool or {}), b


def test_the_list_is_the_boards_players_plus_the_best_vs_price_at_qb_rb_te_dst(tmp_path):
    likes, _ = _likes(tmp_path)
    by_name = {like.name: like for like in likes}
    assert "Qb Cheap" in by_name and by_name["Qb Cheap"].on_price  # vs Price +4.2 at QB
    assert "vs Price" in by_name["Qb Cheap"].reasons
    assert {like.pos for like in likes} >= {"QB", "WR"}
    # WR joins on its board roles only, never on vs Price (value does not predict there)
    wr_cheap = by_name.get("Wr Cheap")
    assert wr_cheap is None or not wr_cheap.on_price


def test_nobody_pooled_faded_or_unhealthy_is_on_it(tmp_path):
    likes, _ = _likes(tmp_path, {"Qb Alpha": "Cash"})
    names = {like.name for like in likes}
    assert "Qb Alpha" not in names  # pooled
    assert "Te Fade" not in names  # a FADE↓ is a Fade, not a like
    assert not names & {"Wr Out", "Wr Star"}  # OUT and Questionable are decisions of their own
    assert all(like.id for like in likes)


def test_at_most_three_a_position_and_the_strongest_first(tmp_path):
    likes, _ = _likes(tmp_path)
    for pos in ("QB", "RB", "WR", "TE", "DST"):
        at = [like for like in likes if like.pos == pos]
        assert len(at) <= week_likes.PER_POSITION
        assert [len(x.reasons) for x in at] == sorted((len(x.reasons) for x in at), reverse=True)
    assert len(likes) <= week_likes.MAX_ROWS


def test_the_sheet_gets_the_same_list_as_two_id_lists(tmp_path):
    likes, _ = _likes(tmp_path)
    cash, gpp = week_likes.sheet_ids(likes)
    assert set(cash) | set(gpp) == {like.id for like in likes}  # the same players, none dropped or added
    assert not set(cash) & set(gpp)
    assert all(next(x for x in likes if x.id == i).kind in ("Cash", "Both") for i in cash)
    assert all(next(x for x in likes if x.id == i).kind == "GPP" for i in gpp)


def test_the_page_section_is_open_with_three_one_click_adds_a_row(tmp_path):
    likes, b = _likes(tmp_path)
    html = week_top.likes_html(likes, b)
    assert '<details class="dfold" open>' in html and "The data likes, not in your pool" in html
    for like in likes:
        assert html.count(f'class="addpool" data-id="{like.id}"') == 3
    assert "weak at TE" in html and "Qb Cheap" in html


def test_an_empty_list_says_so(tmp_path):
    _, b = _likes(tmp_path)
    html = week_top.likes_html([], b)
    assert "already in your pool" in html and "addpool" not in html


def test_the_sync_writes_the_same_ids_the_page_lists(tmp_path, monkeypatch):
    """`edge_finder_tab._likes_ids` (what Edge Finder's hidden favourites columns hold, so the Board's Model
    likes) reads the same edge.csv and gives the same list as the page."""
    from test_week_plays import write_csv

    from dfs import edge_finder_tab as eft
    from dfs import store

    write_csv(tmp_path / "current" / "edge.csv", _rows())
    monkeypatch.setattr(store, "current_dir", lambda: tmp_path / "current")
    monkeypatch.setattr("dfs.week_inputs.load_input", lambda *a, **k: None)  # no build yet: the guessed core
    likes, _ = _likes(tmp_path)
    assert eft._likes_ids(2026, 9) == week_likes.sheet_ids(likes)
    assert eft._likes_ids(2026, 9) != ([], [])
