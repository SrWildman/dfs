"""Sam's Week 11 note (PR 1 item 4): a command that already ran had no easy rerun. Each day's status line has
the buttons that day needs, and game day's say when they last ran."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from dfs import runlog, week_board, week_inputs, week_live, week_page, week_shell
from dfs import week_board as wb

NOW = datetime(2026, 11, 8, 20, 30, tzinfo=UTC)  # Week 9's Sunday, 3:30 pm ET


def inp(runs=(), **kw):
    return week_inputs.WeekInputs(season=2026, week=9, now=NOW, data_dir=Path("."), runs=list(runs), **kw)


def run(command, hour, ok=True, day=8):
    return runlog.Run(datetime(2026, 11, day, hour, 0, tzinfo=UTC), command, ok)


def steps_by_name(i, pool=None):
    return {s.name: s for s in week_board.progress(i, pool or {"id-a": "Cash"})}


def test_a_step_that_ran_says_when_it_last_ran():
    i = inp(
        [run("dfs lineups late-swap --refresh-injuries", 17)],
        late_swap={"saved_at": "2026-11-08T17:00:00+00:00"},
        suggest={"at": "2026-11-07T23:00:00+00:00", "builds": [{"label": "C1"}], "round": 2},
    )
    steps = steps_by_name(i)
    assert steps["Late swap"].state == wb.DONE and steps["Late swap"].at == datetime(
        2026, 11, 8, 17, tzinfo=UTC
    )
    assert steps["Builds"].at == datetime(2026, 11, 7, 23, tzinfo=UTC)  # no run logged: when it was saved


def test_a_newer_failed_run_is_the_one_shown():
    i = inp(
        [run("dfs lineups late-swap", 17), run("dfs lineups late-swap --refresh-injuries", 19, ok=False)],
        late_swap={"saved_at": "2026-11-08T17:00:00+00:00"},
    )
    s = steps_by_name(i)["Late swap"]
    assert s.at == datetime(2026, 11, 8, 19, tzinfo=UTC) and s.failed


def test_a_run_from_last_week_is_not_this_weeks():
    i = inp([run("dfs lineups late-swap", 17, day=1)], late_swap={"saved_at": "2026-11-08T17:00:00+00:00"})
    assert steps_by_name(i)["Late swap"].at == datetime(2026, 11, 8, 17, tzinfo=UTC)


def test_sundays_status_line_reruns_the_sync_and_the_late_swap():
    facts = {f.label: f for f in week_shell.sunday_facts(inp(), None)}
    assert facts["News"].run == ("dfs sync --live", "Sync") and facts["News"].ran == ""
    assert facts["Swaps open"].run == ("dfs lineups late-swap --refresh-injuries", "Late swap")
    assert facts["Entered"].run == ("dfs entries record", "Record")
    i = inp([run("dfs sync --live", 16), run("dfs lineups late-swap --refresh-injuries", 18)])
    facts = {f.label: f for f in week_shell.sunday_facts(i, None)}
    assert (
        facts["News"].run == ("dfs sync --live", "Sync again")
        and facts["News"].ran == "last ran Sun 11:00 am ET"
    )
    assert facts["Swaps open"].run[1] == "Late swap again" and "Sun 1:00 pm ET" in facts["Swaps open"].ran
    line = week_shell.status_lines(replace(i, changes=None), None, {})["lock"]
    assert 'data-command="dfs sync --live" data-label="Sync again"' in line
    assert '<span class="ran">last ran Sun 11:00 am ET</span>' in line
    served = week_live.augment(line, token="t", nonce="n", read_only=False)
    assert 'class="runbtn" data-command="dfs lineups late-swap --refresh-injuries">Late swap again<' in served


def test_the_build_strip_syncs_and_builds_and_the_close_asks_for_its_options_first():
    facts = {f.label: f for f in week_shell.saturday_facts(inp(), None, {})}
    assert facts["News"].run == ("dfs sync", "Sync") and facts["Builds"].run == (
        "dfs lineups suggest",
        "Build",
    )
    close = week_shell.tuesday_facts(inp())[-1]
    assert close.form and close.run == ("dfs week close --research", "Close the week")
    token = week_page._LIVE.set(True)
    try:
        line = week_shell.status_lines(inp(), None, {})["close"]
    finally:
        week_page._LIVE.reset(token)
    assert 'data-command="dfs week close --research" data-form="1">Close the week<' in line
    # the static page shows no button, and nothing a click could run without its options
    assert "dfs week close" not in week_shell.status_lines(inp(), None, {})["close"]
