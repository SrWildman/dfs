"""The day's one line (expert review, item 2): today's items, ticked from what the tool knows."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from test_week_board import inputs
from test_week_plays import page_text, slate_rows

from dfs import (
    commands_doc,
    runlog,
    slate,
    week_board,
    week_page,
    week_playbook,
    week_shell,
    week_tools,
    week_writes,
)

ET = ZoneInfo("America/New_York")
SIX_PM = {"2026-11-08T18:00:00Z"}  # the fixture's kickoff reads as Eastern wall-clock time
NINE = ["Qb Alpha", "Rb Fine", "Rb Warn", "Wr Value", "Wr Star", "Wr Deep", "Te Plain", "Te Fade", "Dst One"]


def at(day, hour, minute=0):
    """November 2026, Eastern: Week 9's Sunday is the 8th (its games, 1:00 pm). The day is the machine's own,
    so every hour here is before 7 pm: the same day on CI's UTC clock."""
    return datetime(2026, 11, day, hour, minute, tzinfo=ET)


def ran(when, command="dfs sync", ok=True):
    return runlog.Run(when, command, ok)


def week(tmp_path, now, *runs, rows=None, **fields):
    fields.setdefault("manifest", {})
    rows = [
        {**r, "GameStart": start if (start := r["GameStart"]) not in SIX_PM else "2026-11-08T13:00:00Z"}
        for r in rows or slate_rows()
    ]
    return inputs(tmp_path, rows, now, runs=list(runs), **fields)


def lineup(label, mark, names=NINE):
    return {"label": label, "marker": mark, "names": list(names)}


def render(inp, **kw):
    return week_page.render(inp, registered=set(commands_doc.all_commands()), **kw)


def items(line):
    return {i.key: i for i in line.items}


# -- the day -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "phase"),
    [
        (3, "close"),
        (4, "pool"),
        (5, "pool"),
        (6, "pool"),
        (7, "build"),
        (8, "lock"),
        (9, "rest"),
        (10, "close"),
    ],
)
def test_the_week_goes_close_pool_build_lock_rest(tmp_path, day, phase):
    assert week_playbook.phase(week(tmp_path, at(day, 12))) == phase


def test_a_thanksgiving_slate_has_its_own_days_and_is_over_once_it_is_closed(tmp_path):
    rows = slate_rows()
    for r in rows:
        r["GameStart"] = "2026-11-26T13:00:00Z"
    phases = {}
    with slate.active("thu"):
        for day in range(23, 30):
            phases[day] = week_playbook.phase(replace(week(tmp_path, at(8, 12), rows=rows), now=at(day, 12)))
        line = week_playbook.day_line(replace(week(tmp_path, at(8, 12), rows=rows), now=at(25, 12)), {}, [])
    assert phases == {23: "pool", 24: "pool", 25: "build", 26: "lock", 27: "close", 28: "over", 29: "over"}
    assert line.day == "Wednesday" and line.nxt.startswith("Thursday, sync after")


# -- midweek -------------------------------------------------------------------------------------------------


def owned(rows=None):
    return [{**r, "CashOwn": "0.10"} for r in rows or slate_rows()]


def test_midweek_is_done_once_synced_with_ownership_and_nobody_out(tmp_path):
    now = at(4, 18, 40)
    inp = week(tmp_path, now, ran(at(4, 18, 14)), rows=owned())
    line = week_playbook.day_line(inp, {"Qb Alpha": "Cash"}, [])
    assert line.finished and line.nxt == "Saturday, build"
    assert items(line)["sync"].note == "6:14 pm ET" and items(line)["pool"].label == "Pool: 1, nobody out"
    html = week_playbook.html(line, [("the data likes 8", "likes")])
    assert 'class="ready all"' in html and html.count('class="ri on"') == 3
    assert "Wednesday: 3 of 3" in html and "Next: Saturday, build." in html
    assert '<a href="#likes">the data likes 8</a>' in html  # a count, and it never holds up the finish


def test_an_old_failed_or_partial_sync_is_not_todays(tmp_path):
    now = at(4, 18, 40)
    for run in (
        ran(now - timedelta(days=1)),
        ran(now - timedelta(hours=1), ok=False),
        ran(now - timedelta(hours=1), "dfs sync --only"),
    ):
        item = items(week_playbook.day_line(week(tmp_path, now, run, rows=owned()), {}, []))["sync"]
        assert not item.done and item.label == "Sync"


def test_a_player_out_in_the_pool_or_no_ownership_yet_holds_the_line_open(tmp_path):
    now = at(4, 18, 40)
    inp = week(tmp_path, now, ran(at(4, 18)))
    for r in inp.edge:
        r["CashOwn"] = ""
    line = week_playbook.day_line(inp, {"Wr Out": "Cash"}, [])
    assert not line.finished and items(line)["sync"].done
    assert items(line)["pool"].label == "In your pool: Out OUT"
    assert not items(line)["own"].done and items(line)["own"].note == "usually Wednesday or Thursday"
    assert "all" not in re.search(r'class="(ready[^"]*)"', week_playbook.html(line)).group(1).split()


# -- build day -----------------------------------------------------------------------------------------------


def test_the_build_is_ticked_only_when_it_is_newer_than_the_sync(tmp_path):
    now = at(7, 18)

    def line(built):
        s = {"round": 1, "at": built.isoformat(), "builds": [{"kind": "cash", "names": NINE}]}
        return items(week_playbook.day_line(week(tmp_path, now, ran(at(7, 15)), suggest=s), {}, []))

    assert line(at(7, 16))["build"].done and line(at(7, 16))["sync"].note == "3:00 pm ET"
    old = line(at(5, 12))["build"]
    assert not old.done and old.label == "Build after the sync" and old.note == "built Thu 12:00 pm ET"
    fact = week_shell.build_fact(
        week(
            tmp_path, now, ran(at(7, 15)), suggest={"at": at(5, 12).isoformat(), "builds": [{"kind": "cash"}]}
        )
    )
    assert fact.value == "Thu 12:00 pm ET" and fact.note == "older than Sat's sync"
    assert fact.run == ("dfs lineups suggest", "Build again")


def test_the_lineups_are_done_with_nine_players_and_a_mark_each(tmp_path):
    inp = week(tmp_path, at(7, 18))
    get = lambda lus: items(week_playbook.day_line(inp, {}, lus))["lineups"]  # noqa: E731
    assert not get([]).done and "type and mark" in get([]).label
    assert get([lineup("L2", "Cash"), lineup("L3", "GPP")]).done
    short = get([lineup("L2", "Cash"), lineup("L5", "", [*NINE[:7], "", NINE[8]])])
    assert not short.done and short.label == "Finish L5; mark L5"


# -- game day ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("end", "read", "done"),
    [
        ((10, 55), None, False),  # before inactives
        ((11, 35), (11, 28), False),  # it ended after 11:30 but read its first source before
        ((11, 38), (11, 31), True),
        ((11, 35), None, False),  # no sources' times: the end must be well past 11:30
        ((11, 45), None, True),
    ],
)
def test_the_final_sync_is_ticked_by_when_it_started_not_when_it_ended(tmp_path, end, read, done):
    manifest = {}
    if read:
        stamp = at(8, *read).isoformat()
        manifest = {"dk": {"synced_at": stamp}, "odds": {"synced_at": at(8, *end).isoformat()}}
    inp = week(tmp_path, at(8, 12, 30), ran(at(8, *end), "dfs sync --live"), manifest=manifest)
    item = items(week_playbook.day_line(inp, {}, []))["sync"]
    assert item.done is done
    if done:
        assert item.label == "Synced after 11:30 ET"
    else:
        assert item.label == "Sync after 11:30 ET" and "before inactives" in item.note


def test_a_source_the_sync_before_read_does_not_move_the_start(tmp_path):
    manifest = {
        "slow": {"synced_at": at(8, 10, 50).isoformat()},
        "dk": {"synced_at": at(8, 11, 40).isoformat()},
    }
    inp = week(
        tmp_path, at(8, 12), ran(at(8, 10, 55)), ran(at(8, 11, 42), "dfs sync --live"), manifest=manifest
    )
    assert items(week_playbook.day_line(inp, {}, []))["sync"].done


def test_game_day_wants_nobody_out_lineups_finished_and_entries_on_file(tmp_path):
    inp = week(tmp_path, at(8, 12, 46), ran(at(8, 12, 40)))
    out = [*NINE[:4], "Wr Out", *NINE[5:]]
    got = items(week_playbook.day_line(inp, {}, [lineup("L2", "Cash", out)]))
    assert not got["health"].done and got["health"].label == "Out out, in L2"
    assert got["lineups"].done and not got["entered"].done
    entered = {"lineups": [{"names": NINE}], "recorded_at": at(8, 13, 17).isoformat()}
    line = week_playbook.day_line(
        replace(inp, entered=entered, now=at(8, 13, 20)), {}, [lineup("L2", "Cash"), lineup("L5", "")]
    )
    # entered and under way: an unmarked lineup is nothing to finish any more
    assert line.finished and items(line)["entered"].note == "1:17 pm ET"
    assert line.nxt == "Tuesday, close the week"


# -- the close -----------------------------------------------------------------------------------------------


def test_tuesday_is_done_with_the_week_closed_and_the_new_sheet(tmp_path):
    now = at(10, 12)
    inp = week(tmp_path, now)
    line = week_playbook.day_line(inp, {}, [], "Week 9")
    assert [i.label for i in line.items] == ["Close Week 9", "Make the Week 10 sheet"] and not line.done
    closed = replace(inp, runs=[ran(at(10, 9), "dfs week close --research")])
    line = week_playbook.day_line(closed, {}, [], "Week 10")
    assert line.finished and [i.label for i in line.items] == ["Week 9 closed", "Week 10 sheet made"]
    # the run log says it too, when the sheet's title does not
    made = replace(closed, runs=[*closed.runs, ran(at(10, 11), "dfs week new")])
    assert week_playbook.day_line(made, {}, [], "").finished
    # last week's close is not this one's
    assert not week_playbook.day_line(replace(inp, runs=[ran(at(3, 9), "dfs week close")]), {}, []).done


def test_monday_has_nothing_to_do(tmp_path):
    line = week_playbook.day_line(week(tmp_path, at(9, 12)), {}, [])
    assert not line.finished and "Monday: nothing to do until Tuesday." in week_playbook.html(line)


# -- on the page ---------------------------------------------------------------------------------------------


def test_the_page_has_one_line_and_neither_step_list(tmp_path):
    inp = week(tmp_path, at(4, 18, 40), ran(at(4, 18)), rows=owned())
    page = render(inp, sheet=week_writes.LiveSheet(pool={}, title="Week 9", lineups=[]))
    assert page.count('id="day-line"') == 1
    wrap = page[: page.index('id="day-line"')].rsplit('data-v="', 1)[1].split('"')[0]
    assert wrap == "build lock close everything"  # the same line on each day view
    assert 'id="progress"' not in page and 'id="playbook-' not in page and 'class="steps"' not in page
    assert "Wednesday:" in page_text(page)


def test_each_count_links_to_a_card_on_the_page(tmp_path):
    cc = {"default": {"names": ["Qb Alpha"], "ids": [""], "players": []}, "core": [], "open": []}
    rows = [{**r, "CashOwn": "0.40"} for r in slate_rows()]
    page = render(week(tmp_path, at(7, 18), rows=rows, cash_core=cc))
    line = re.search(r'<section class="ready.*?</section>', page, re.S).group(0)
    links = re.findall(r'href="#([^"]+)"', line)
    assert "chalk-off" in links and all(f'id="{sid}"' in page for sid in links)


def _logged(*args):
    import typer

    from dfs.cli import app

    return runlog.command_from_args(typer.main.get_command(app), list(args))


def test_a_money_only_run_is_never_a_close(tmp_path):
    """`dfs week close --money-only` is logged like any run, but closes nothing: every place on the page that
    asks whether the week was closed, or when the close last ran, passes it over."""
    money, close = _logged("week", "close", "--money-only"), _logged("week", "close", "--research")
    assert money == "dfs week close --money-only"
    now = at(10, 14)
    start = at(4, 0)

    def answers(*runs):
        inp = week(tmp_path, now, *runs)
        tools = {t.command: t.last for t in week_tools.build(inp.runs)}
        return (
            week_playbook._close_items(inp, "Week 9")[0].done,
            week_board.week_closed(inp),
            week_board.last_ran(inp, "Close", None, start)[0],
            week_shell._with_run(week_shell.Fact("x", "y"), inp, week_shell.CLOSE_WEEK).ran,
            tools["dfs week close"],
        )

    assert answers(ran(at(10, 13), money)) == answers() == (False, None, None, "", None)
    real = ran(at(10, 12), close)
    done, closed, last, text, tool = answers(real, ran(at(10, 13), money))
    assert done and closed == last == real.time and tool == real and "12:00 pm" in text
    failed = answers(ran(at(10, 13), money, ok=False))
    assert failed == (False, None, None, "", None)
    assert runlog.last_run([ran(at(10, 13), money)], money) is not None  # asked for by name, it is there
