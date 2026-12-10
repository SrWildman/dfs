"""December batch A: the page's words follow the slate, the drop zone's Record says what happened, and a slate
with no double-up entry says so instead of asking for standings.

- Item 1: the day views are Build / Lock / Close with the slate's own days (Thanksgiving `Wed · Build`,
  `Thu · Lock`, `Fri · Close`; a Sunday slate `Sat · Build`, `Sun · Lock`, `Tue · Close`), and no status line,
  card or checklist step names a hard-coded Saturday, Sunday or Tuesday on a slate that is not Sunday's.
- Item 3: `dfs entries record` run from the page ends with one line (`week_drops.record_line`), which the
  job runner adds as the job's last line, so the drop card's button shows it.
- Item 5: "No double-ups on this slate" on the Close view when the week had no double-up entry.

Every test builds its own data under `tmp_path` (conftest keeps the suite off the real `data/`)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from types import SimpleNamespace

from test_close_view import close_input
from test_week_plays import inputs, page_text, render, row

from dfs import (
    close_view,
    entered,
    lock_state,
    slate,
    week_board,
    week_drops,
    week_jobs,
    week_shell,
    week_tuesday,
)
from dfs import week_today as wt

THANKSGIVING_WED = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)  # Wednesday 7:00 am ET, Week 12
THANKSGIVING_THU = datetime(2026, 11, 26, 16, 0, tzinfo=UTC)  # Thursday 11:00 am ET


def thanksgiving_rows():
    """Three Thursday games: 12:30 pm, 4:30 pm and 8:20 pm ET on Nov 26, 2026 (TFFB's `GameStart` is Eastern
    wall time with a "Z": `kickoff.kickoff_utc`)."""
    games = [
        ("DET", "CHI", "2026-11-26T12:30:00Z"),
        ("DAL", "KC", "2026-11-26T16:30:00Z"),
        ("BAL", "CIN", "2026-11-26T20:20:00Z"),
    ]
    out = []
    for team, opp, start in games:
        out += [
            row(f"Qb {team}", "QB", team, opp, 6000, 20.0, GameStart=start, Kickoff="Thu"),
            row(f"Wr {team}", "WR", team, opp, 5000, 14.0, GameStart=start, Kickoff="Thu"),
        ]
    return out


# -- item 1: the slate's own days ----------------------------------------------------------------------------


def test_the_day_views_carry_the_slate_s_own_days():
    sunday = [row("Qb A", "QB", "DAL", "IND", 6000, 20.0)]  # Sunday 1:00 pm ET
    assert week_shell.day_tabs(sunday) == (
        ("build", "Sat · Build"),
        ("lock", "Sun · Lock"),
        ("close", "Tue · Close"),
    )
    assert week_shell.day_tabs() == week_shell.day_tabs(sunday)  # nothing synced: the main slate's Sunday
    with slate.active("thu"):
        tabs = week_shell.day_tabs(thanksgiving_rows())
        assert tabs == (("build", "Wed · Build"), ("lock", "Thu · Lock"), ("close", "Fri · Close"))
        assert week_shell.day_tabs() == tabs  # no kickoffs yet: the slate's own day from its key
    with slate.active("sat"):  # a Saturday slate (late season, the playoffs): Friday, Saturday, Sunday
        days = wt.slate_days()
        assert (days.name("build"), days.name("lock"), days.name("close")) == ("Friday", "Saturday", "Sunday")


def test_a_thanksgiving_page_names_no_saturday_sunday_or_tuesday_on_its_day_views(tmp_path):
    with slate.active("thu"):
        inp = inputs(tmp_path, thanksgiving_rows(), now=THANKSGIVING_WED)
        page = render(inp)
        steps = {s.name: s.status for s in week_board.progress(inp, {})}
    nav = re.search(r'<nav id="views".*?</nav>', page, re.S).group(0)
    assert "Wed · Build" in nav and "Thu · Lock" in nav and "Fri · Close" in nav
    for sid in ("status-build", "status-lock", "status-close", "day-line", "lock-card", "chalk-sun"):
        m = re.search(rf'id="{sid}".*?</section>', page, re.S)
        if m is None:
            continue
        text = page_text(m.group(0))
        for word in ("Saturday", "Sunday", "Tuesday", "Sat night", "Sat ", "Sun "):
            assert word not in text, f"{word!r} in #{sid}: {text[:200]}"
    assert steps["Late swap"] == "Thursday" and steps["Close"] == "Friday"


def test_the_main_slate_keeps_saturday_sunday_and_tuesday(tmp_path):
    inp = inputs(tmp_path, [row("Qb A", "QB", "DAL", "IND", 6000, 20.0)])
    steps = {s.name: s.status for s in week_board.progress(inp, {})}
    assert steps["Late swap"] == "Sunday" and steps["Close"] == "Tuesday"
    nav = re.search(r'<nav id="views".*?</nav>', render(inp), re.S).group(0)
    assert "Sat · Build" in nav and "Sun · Lock" in nav and "Tue · Close" in nav


def test_the_lock_baseline_in_words_never_names_a_fixed_day():
    night = lock_state.baseline([], [], datetime(2026, 11, 26, 17, 30, tzinfo=UTC), THANKSGIVING_WED)
    assert night.label == "since Saturday 9:00 pm ET (no build this week)"  # main: the night before Sunday
    with slate.active("thu"):
        night = lock_state.baseline([], [], datetime(2026, 11, 26, 17, 30, tzinfo=UTC), THANKSGIVING_WED)
    assert (
        night.since == "since Wed night" and night.label == "since Wednesday 9:00 pm ET (no build this week)"
    )
    built = datetime(2026, 11, 25, 23, 0, tzinfo=UTC)
    rounds = [{"round": 2, "at": built, "builds": []}]
    base = lock_state.baseline(rounds, [], None, THANKSGIVING_THU)
    assert base.round == 2 and base.since == "since your build"


def test_the_run_panel_s_days_follow_the_slate():
    known = {w.command: {"fields": [], "help": ""} for w in week_jobs.WEEKLY}
    when = {w["command"]: w["when"] for w in week_jobs.panel(known)["weekly"]}
    assert when["dfs sync"].startswith("Saturday") and when["dfs week close"] == "Tuesday"
    assert when["dfs lineups late-swap"].startswith("Sunday")
    with slate.active("thu"):
        when = {w["command"]: w["when"] for w in week_jobs.panel(known)["weekly"]}
    assert when["dfs sync"].startswith("Wednesday") and when["dfs week close"] == "Friday"
    assert all("{" not in w for w in when.values())


# -- item 3: the Record's one-line result ------------------------------------------------------------------


def _record(names: list[list[str]], at: str) -> entered.EnteredRecord:
    lineups = [entered.EnteredLineup(names=n, label=f"L{i}") for i, n in enumerate(names, start=1)]
    return entered.EnteredRecord(2026, 12, at, "entries file DKEntries.csv", lineups)


NINE = [f"P{i}" for i in range(9)]


def test_record_line_says_how_many_were_recorded_and_how_many_changed(tmp_path):
    path = tmp_path / "entered" / "2026-wk12.json"
    assert week_drops.record_line(2026, 12, path) is None  # nothing recorded yet
    first = [NINE, [*NINE[:8], "Q9"], [*NINE[:7], "Q8", "Q9"]]
    entered.save(_record(first, "2026-11-26T16:00:00+00:00"), path)
    assert week_drops.record_line(2026, 12, path) == "3 lineups recorded · the first record this week"
    entered.save(_record(first, "2026-11-26T16:30:00+00:00"), path)
    assert week_drops.record_line(2026, 12, path) == "3 lineups recorded · none changed since the last record"
    swapped = [NINE, [*NINE[:8], "R9"], [*NINE[:7], "R8", "R9"]]
    entered.save(_record(swapped, "2026-11-26T20:00:00+00:00"), path)
    assert week_drops.record_line(2026, 12, path) == "3 lineups recorded · 2 changed since the last record"


def test_the_job_runner_ends_a_record_with_its_result_line(tmp_path):
    script = tmp_path / "fakepy"
    script.write_text("#!/bin/sh\necho Recorded to somewhere\n")
    script.chmod(0o755)
    seen = []

    def result(job):
        seen.append(job.command)
        return "4 lineups recorded · the first record this week" if job.returncode == 0 else None

    runner = week_jobs.JobRunner(
        python=str(script), history_path=tmp_path / "jobs.jsonl", cwd=tmp_path, result=result
    )
    job = runner.start("dfs entries record", {"csv": "/x/DKEntries.csv"})
    with job.cond:
        job.cond.wait_for(lambda: job.done, timeout=10)
    assert job.lines[-1] == "4 lineups recorded · the first record this week"
    assert seen == ["dfs entries record --csv"]  # option names only, never the file's path


def test_the_served_page_s_result_hook_answers_only_a_real_record(tmp_path, monkeypatch):
    monkeypatch.setattr(week_drops, "record_line", lambda season, week: f"recorded {season} {week}")
    hook = week_drops.job_result(2026, 12)
    job = SimpleNamespace(command="dfs entries record --csv", returncode=0)
    assert hook(job) == "recorded 2026 12"
    assert hook(SimpleNamespace(command="dfs entries record --dry-run", returncode=0)) is None
    assert hook(SimpleNamespace(command="dfs entries record", returncode=1)) is None
    assert hook(SimpleNamespace(command="dfs sync", returncode=0)) is None


def test_the_entered_fact_shows_what_was_recorded_with_or_without_a_plan(tmp_path):
    inp = inputs(tmp_path, [row("Qb A", "QB", "DAL", "IND", 6000, 20.0)])
    inp.entered = {"lineups": [{"names": NINE}] * 10, "recorded_at": "2026-11-08T17:41:00+00:00"}
    lv = lock_state.view(inp)
    fact = next(f for f in week_shell.saturday_facts(inp, lv, {}) if f.label == "Entered")
    assert fact.value == "10 lineups" and fact.note.startswith("10 lineups recorded Sun 12:41 pm")


# -- item 5: a slate with no double-ups -------------------------------------------------------------------


def test_a_week_with_no_double_up_entry_says_so_instead_of_asking_for_standings():
    c = close_input(cash=None, decided=[], du_entered=0)
    assert close_view.week_line(c).startswith("No double-ups on this slate")
    assert "No double-ups on this slate." in page_text(week_tuesday.decided_html(c))
    assert "download" not in close_view.week_line(c)
    # double-ups entered, standings not downloaded: the old words stand
    missing = close_input(cash=None, decided=[], du_entered=2)
    assert close_view.week_line(missing).startswith("No double-up standings for this week")
    old = {k: v for k, v in close_input(cash=None).items() if k != "du_entered"}  # saved before the field
    assert close_view.week_line(old).startswith("No double-up standings for this week")


def test_the_review_says_no_double_ups_when_the_log_has_none(monkeypatch):
    import pandas as pd

    from dfs import ledger, week_review

    frame = pd.DataFrame({"Season": [2026], "Week": [12], "bucket": ["SE GPP"]})
    monkeypatch.setattr(ledger, "load", lambda *a, **k: frame)
    assert week_review._no_du_text(2026, 12) == "no double-ups on this slate"
    frame2 = pd.DataFrame({"Season": [2026], "Week": [12], "bucket": ["Double-up"]})
    monkeypatch.setattr(ledger, "load", lambda *a, **k: frame2)
    assert week_review._no_du_text(2026, 12) == ""
