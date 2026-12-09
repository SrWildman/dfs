"""The playbook strip at the top of each day view (PR B item 3): ticked from what the tool knows, never run
or enforced by it."""

from datetime import timedelta

from test_week_board import inputs
from test_week_plays import WED, slate_rows

from dfs import runlog, week_board, week_playbook


def _steps(tmp_path, pool):
    inp = inputs(tmp_path, slate_rows(), WED)
    return inp, week_board.progress(inp, pool)


def _item(items, label):
    return next(i for i in items if i.label == label)


def test_the_build_steps_tick_from_the_pool_and_the_runs(tmp_path):
    inp, steps = _steps(tmp_path, {"Qb Alpha": "Cash"})
    sync = runlog.Run(inp.now - timedelta(hours=1), "dfs sync", True)
    items = week_playbook.checklist(
        "build", runs=[sync], now=inp.now, steps=steps, pool_total=1, likes_left=4, built=False
    )
    assert _item(items, "Sync").state == week_board.DONE
    assert (
        _item(items, "Your pool").state == week_board.DONE and _item(items, "Your pool").note == "1 players"
    )
    likes = _item(items, "The data likes, not in your pool")
    assert likes.state == week_playbook.LOOK and likes.note == "4 to look at" and likes.where == "likes"
    assert _item(items, "Builds").state == week_board.TODO
    assert not any(i.label == "Chalk you're not on" for i in items)  # no build yet: no chalk to compare with


def test_a_failed_or_old_sync_is_not_ticked(tmp_path):
    inp, steps = _steps(tmp_path, {})
    old = runlog.Run(inp.now - timedelta(days=2), "dfs sync", True)
    failed = runlog.Run(inp.now - timedelta(minutes=5), "dfs sync", False)
    items = week_playbook.checklist(
        "build", runs=[old, failed], now=inp.now, steps=steps, pool_total=0, likes_left=0, built=True
    )
    assert _item(items, "Sync").state == week_board.TODO
    assert _item(items, "Your pool").state == week_board.TODO
    assert _item(items, "Chalk you're not on").state == week_playbook.LOOK  # after a build it is a look


def test_each_view_has_its_own_steps_and_the_page_strip_marks_the_first_open_one_next(tmp_path):
    inp, steps = _steps(tmp_path, {})
    for view, first in (("build", "Sync"), ("lock", "Final sync"), ("close", "Close the week")):
        items = week_playbook.checklist(
            view, runs=[], now=inp.now, steps=steps, pool_total=0, likes_left=0, built=False
        )
        assert items[0].label == first
        html = week_playbook.html(view, items, week_playbook.TITLES[view])
        assert f'id="playbook-{view}"' in html and html.count('class="next"') == 1
        assert html.index('class="next"') < html.index("</ul>")


def test_a_step_with_nothing_to_tick_is_never_ticked(tmp_path):
    inp, steps = _steps(tmp_path, {})
    items = week_playbook.checklist(
        "close", runs=[], now=inp.now, steps=steps, pool_total=0, likes_left=0, built=False
    )
    assert _item(items, "Start the new week").state == week_playbook.LOOK  # by hand, asks Sam first
