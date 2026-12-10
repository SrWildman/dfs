"""The design pass's Tuesday (Sam, 2026-11-17): the closed week leads in the order he reads it, the one thing
right under the sentence; and the stale notice as one line (Sam, 2026-11-18)."""

from __future__ import annotations

import re
from datetime import UTC, timedelta

from test_close_view import TUE, close_input
from test_week_plays import inputs, page_text, render, slate_rows

from dfs import close_view, week_shell, week_today, week_tuesday


def _open(page: str, sid: str) -> bool:
    start = page.index(f'id="{sid}"')
    return '<details class="dfold" open>' in page[start : start + 200]


def test_tuesday_leads_with_the_sentence_and_the_one_thing_then_the_close_in_order(tmp_path):
    page = render(inputs(tmp_path, slate_rows(), now=TUE, close=close_input()))
    ids = ("close-card", "close-decided", "close-vs", "close-scores", "close-ledger", "decision-log")
    at = [page.index(f'id="{i}"') for i in ids]
    assert at == sorted(at)
    first = page[at[0] : at[1]]
    text = re.sub(r"\s+", " ", page_text(first))
    # cash on its own line, then the one thing under it
    assert text.index("Cash: you 133.0. 3 of 6 double-ups cashed (lines 132.6-135.1)") < text.index(
        "The one thing worth changing"
    )
    assert "Nothing." in text and "nothing here blocks, warns or writes a sheet" in text
    scores = page[at[3] : at[4]]
    assert scores.index("close-tiles") < scores.index("Projection (CalPts vs TFFB)")  # tiles, then the table
    assert not _open(page, "close-ledger") and not _open(page, "decision-log")  # folded
    assert "41% → 31%" in page_text(page[at[1] : at[2]])  # predicted → actual cash own
    assert 'id="next-week"' in page and "start week 10" in page
    assert page.index('id="status-close"') < at[0]


def _override(kind, points, build_points, **kw):
    return {
        "kind": kind,
        "entries": 1,
        "build": f"{kind} build 1 (round 1)",
        "shared": 2,
        "into": [["Wr Star", 10.0]],
        "out": [["Te Fade", 3.0]],
        "points": points,
        "build_points": build_points,
        "delta": points - build_points,
    } | kw


def test_cash_and_gpp_have_their_own_lines_against_the_builds(tmp_path):
    """Expert review, item 7: the cash lineup against the Default's, scored and on paper, then GPP."""
    path = tmp_path / "contests" / "edge_at_lock.csv"
    path.parent.mkdir(parents=True)
    path.write_text(
        "season,week,format,proj_calpts\n2026,9,Double Up,133.7\n2026,9,SE GPP,140.0\n2026,8,Double Up,1\n"
    )
    inp = inputs(
        tmp_path,
        slate_rows(),
        now=TUE,
        close=close_input(),
        scorecard={
            "week": 9,
            "overrides": [
                _override("cash", 133.0, 140.5),
                _override("gpp", 150.0, 140.0),
                _override("gpp", 120.0, 123.7),
                _override("gpp", 133.0, 160.0),  # his cash lineup again, in a GPP: not a GPP lineup
            ],
        },
        cash_core={"default": {"names": ["Qb Alpha", "Rb One", "Te Fade"], "projection": 138.7}},
        entered={"lineups": [{"names": ["Qb Alpha", "Rb One", "Wr Star"], "contests": []}]},
    )
    text = re.sub(r"\s+", " ", page_text(week_tuesday.sentence_html(inp)))
    assert "Cash: you 133.0, Default 140.5; on paper 133.7 against 138.7. 3 of 6 double-ups cashed" in text
    assert "GPP: 2 lineups, best 150.0; your changes +6.3 points in all against the nearest builds." in text
    assert text.index("Cash:") < text.index("GPP:") < text.index("The one thing")
    vs = re.sub(r"\s+", " ", page_text(week_tuesday.vs_html(inp.close, week_tuesday.kinds(inp))))
    assert "This week, cash -7.5 pts" in vs and "This week, GPP +6.3 pts" in vs
    # a build that was not the Default is not called it, and last week's scorecard is not this week's
    inp.cash_core["default"]["names"] = ["Somebody Else"]
    assert "the nearest build 140.5" in page_text(week_tuesday.sentence_html(inp))
    inp.scorecard["week"] = 8
    assert week_tuesday.kinds(inp) == {"cash": None, "gpp": None}


def test_the_retired_cash_chance_never_leads():
    """An older close saved the cash chance as the one thing; its own scorecard called the gap noise."""
    old = {"one_thing": "The cash chance shown runs 15 points above the cash rate (the line is 10): ..."}
    noise = {"model": "Cash % calibration", "status": "Within noise (n=33)"}
    assert close_view.one_thing_text(old | {"scorecards": [noise]}) == close_view.NOTHING
    over = {"model": "Cash % calibration", "status": "Overstated"}
    assert "by more than luck" in close_view.one_thing_text(old | {"scorecards": [over]})
    assert close_view.one_thing_text({"one_thing": "The Fun line"}) == "The Fun line"
    assert close_view.one_thing_text(None) == close_view.NOTHING


def test_tuesday_before_the_close_says_what_runs_it(tmp_path):
    out = week_tuesday.tuesday_html(inputs(tmp_path, slate_rows(), now=TUE))
    assert "Not run yet" in out and "close the week" in out and 'id="decision-log"' in out
    assert 'id="close-decided"' not in out
    assert "close the week" in week_tuesday.next_html(inputs(tmp_path, slate_rows(), now=TUE))


# -- the stale notice ----------------------------------------------------------------------------------------


def _notes(**over):
    now = TUE
    stamp = (now - timedelta(hours=1)).astimezone(UTC).isoformat()
    args = {
        "now": now,
        "manifest": {
            "edge": {"synced_at": stamp, "error": None},
            "tffb_gps": {"synced_at": stamp, "error": None, "pending": "GPS not published"},
        },
        "late_swap_at": None,
        "season_at": None,
        "day": week_today.TUE,
    } | over
    return week_today.stale_notes(**args)


def test_each_stale_thing_has_a_short_label_and_what_to_say_to_fix_it():
    sun = _notes(late_swap_at=TUE - timedelta(hours=2), day=week_today.SUN)
    assert [(n.short, n.fix) for n in sun] == [
        ("Stale late swap", "late swap"),
        ("tffb_gps pending", ""),  # nothing fixes a source that has not published: last
    ]
    assert [n.fix for n in _notes(manifest={})] == ["sync"]
    assert week_today.stale_items(now=TUE, manifest={}, late_swap_at=None, season_at=None, day=0) == [
        n.text for n in _notes(manifest={})
    ]


def test_the_stale_notice_is_one_line_with_the_rest_behind_a_click():
    html = week_shell.stale_html(_notes(late_swap_at=TUE - timedelta(hours=2), day=week_today.SUN))
    summary = html[html.index("<summary") : html.index("</summary>")]
    assert "Stale late swap" in summary and "say “late swap”" in summary and "+1 more" in summary
    assert "Late swap last ran" not in summary.split(">", 1)[1]  # the sentence is behind the click
    assert html.count("<li>") == 2 and "Pending (not published yet, not a failure): tffb_gps." in html
    assert 'class="wk-meta stale warn"' in html and "dfs " not in html  # no command text
    only_pending = week_shell.stale_html(_notes())
    assert 'class="wk-meta stale "' in only_pending and "warn" not in only_pending  # grey: nothing to fix
    assert week_shell.stale_html([]) == '<section class="stalebox" id="stale-note"></section>'
