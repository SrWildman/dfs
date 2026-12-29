"""The cash card (expert review, item 5): the Default alone, then Sam's lineup beside it; the same nine across
the week's builds; his own record, always computed."""

from __future__ import annotations

import csv
import json
import os
from datetime import UTC, datetime, timedelta

import pytest
from test_week_plays import inputs, page_text, row

from dfs import nfl_calendar, week_cash

NINE = ["Qb A", "Rb A", "Rb B", "Wr A", "Wr B", "Wr C", "Te A", "Fl A", "Dst A"]
SLOTS = ["QB", "RB1", "RB2", "WR1", "WR2", "WR3", "TE", "FLEX", "DST"]
POS = ["QB", "RB", "RB", "WR", "WR", "WR", "TE", "WR", "DST"]
NOW = datetime(2026, 11, 7, 18, 0, tzinfo=UTC)  # Week 9's Saturday


def edge(**calpts):
    rows = [row(n, p, "DAL", "IND", 5000, 10.0) for n, p in zip(NINE, POS, strict=True)]
    rows.append(row("Amon-Ra St. Brown", "WR", "DET", "TEN", 8000, 21.4))
    return rows


def core(at=NOW, cash_own=0.2, **over):
    players = [
        {"name": n, "position": p, "team": "DAL", "salary": 5000, "projection": 10.2, "cash_own": cash_own}
        for n, p in zip(NINE, POS, strict=True)
    ]
    d = {"names": NINE, "slots": SLOTS, "players": players, "projection": 139.4, "left": 300, "salary": 49700}
    return {"round": 1, "at": at.isoformat(), "core": [], "open": [], "default": d, **over}


def save_rounds(d, week, *nines, start=NOW):
    rounds = [
        {"round": i, "at": (start + timedelta(minutes=i)).isoformat(),
         "builds": [{"kind": "gpp", "names": ["x"]}, {"kind": "cash", "names": names}]}
        for i, names in enumerate(nines, 1)
    ]  # fmt: skip
    path = d / "suggest_state" / f"{week}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"rounds": rounds}))


def page(tmp_path, **fields):
    fields.setdefault("cash_core", core())
    fields.setdefault("manifest", {})
    fields.setdefault("runs", [])
    return inputs(tmp_path, edge(), NOW + timedelta(hours=1), **fields)


def lineup(label, mark, names):
    return {"label": label, "marker": mark, "names": names}


# -- the same nine ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("nines", "text"),
    [
        ([NINE], ""),
        ([NINE, NINE[::-1], NINE], "Same nine in all 3 builds."),  # the order of the nine is not a change
        ([[*NINE[:8], "Dst B"], NINE, NINE], "Same nine in the last 2 builds."),
        ([NINE, [*NINE[:8], "Dst B"]], "Changed: A out, B in."),
    ],
)
def test_the_default_says_whether_it_changed_between_builds(tmp_path, nines, text):
    save_rounds(tmp_path, 9, *nines)
    assert week_cash.same_nine(page(tmp_path)).text == text


# -- the Default alone -----------------------------------------------------------------------------


LEDGER = {"rows": [{"format": "H2H", "season": {"n": 9, "cash": 0}},
                   {"format": "Double-up", "season": {"n": 50, "cash": 44.0}}]}  # fmt: skip


def test_before_a_lineup_is_marked_cash_the_card_is_the_default(tmp_path):
    save_rounds(tmp_path, 9, NINE, NINE, NINE)
    html = week_cash.card_html(page(tmp_path, ledger=LEDGER), [lineup("L2", "", NINE)])  # not marked
    text = " ".join(page_text(html).split())
    assert html.count('class="slotrow"') == 9 and "the Default" in text
    assert "139 points · $300 left" in text
    assert "Same nine in all 3 builds. Rebuild only for news." in text
    assert "Your double-ups this season: 22 of 50 cashed." in text
    assert "Your edits" not in text and "Cash chance" not in text and "%" not in text
    assert week_cash.card_html(page(tmp_path, cash_core=None), []) == ""


def test_a_default_built_before_ownership_says_so_with_the_build_button(tmp_path):
    html = week_cash.card_html(page(tmp_path, cash_core=core(cash_own=None)), [])
    assert "from Sat 1:00 pm ET, before ownership" in html and 'data-label="Build again"' in html
    # built with ownership, but the numbers have moved on since
    from dfs import runlog

    later = page(tmp_path, runs=[runlog.Run(NOW + timedelta(minutes=30), "dfs sync", True)])
    html = week_cash.card_html(later, [])
    assert "from Sat 1:00 pm" in html and "before ownership" not in html and "Build again" in html
    assert "Build again" not in week_cash.card_html(page(tmp_path), [])


# -- yours beside the Default ----------------------------------------------------------------------


def test_a_lineup_marked_cash_sits_beside_the_default_where_they_differ(tmp_path):
    save_rounds(tmp_path, 9, NINE, NINE)
    mine = [*NINE[:3], "Amon-Ra St. Brown", *NINE[4:]]
    html = week_cash.card_html(page(tmp_path), [lineup("L2", "Cash", mine), lineup("L4", "GPP", NINE)])
    text = " ".join(page_text(html).split())
    assert "yours (L2) and the Default" in text and 'class="slotrow"' not in html
    # only who differs, in whole points, then both totals; no verdict and no colour
    assert "WR St. Brown 21 A 10 All nine 101 90" in text
    assert 'class="g' not in html and 'class="rd' not in html and "-11" not in text and "+11" not in text
    assert "In both: " in text and "Default: same nine in all 2 builds." in text
    # marked Cash and the same nine: it is the Default
    same = week_cash.card_html(page(tmp_path), [lineup("L3", "Cash", NINE)])
    assert "yours (L3) is the Default" in same and same.count('class="slotrow"') == 9
    both = week_cash.card_html(page(tmp_path), [lineup("L2", "Cash", mine), lineup("L3", "Cash", NINE)])
    assert "L3 is the Default." in both


def test_an_unfinished_lineup_has_no_total(tmp_path):
    html = week_cash.card_html(page(tmp_path), [lineup("L2", "Cash", [*NINE[:7], "", NINE[8]])])
    text = " ".join(page_text(html).split())
    assert "8 of 9, FLEX empty 90" in text


# -- his edits -------------------------------------------------------------------------------------


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def record(d, week, his, default):
    """A scored week: his double-ups' points, and the Default's nine scoring `default` in all."""
    start = datetime.combine(nfl_calendar.week_start_date(week, 2026), datetime.min.time(), tzinfo=UTC)
    save_rounds(d, week, NINE[::-1], NINE, start=start + timedelta(days=4))
    write(
        d / "results" / f"scored_2026_w{week:02d}.csv",
        [{"Name": n, "DkActual": default if i == 0 else 0} for i, n in enumerate(NINE)],
    )
    return [{"season": 2026, "week": week, "format": "Double Up", "points": p} for p in his]


def test_his_edits_are_his_double_ups_against_the_default_and_never_hand_typed(tmp_path):
    rows = record(tmp_path, 6, [110.0, 110.0], 100.0) + record(tmp_path, 7, [95.0], 100.0)
    rows += [{"season": 2026, "week": 6, "format": "H2H", "points": 500.0}]  # another format
    rows += [{"season": 2025, "week": 6, "format": "Double Up", "points": 500.0}]  # another season
    rows += [{"season": 2026, "week": 5, "format": "Double Up", "points": 120.0}]  # no build on file
    write(tmp_path / "contests" / "decisions.csv", rows)
    assert week_cash.own_edits(tmp_path, 2026, 9) == {6: 10.0, 7: -5.0}
    assert week_cash.own_edits(tmp_path, 2026, 7) == {6: 10.0}  # only the weeks before this one
    text = "+2.5 points a week over the Default in 2 weeks. Too few to call."
    assert week_cash.edits_text(week_cash.own_edits(tmp_path, 2026, 9)) == text
    html = week_cash.card_html(page(tmp_path), [lineup("L2", "Cash", NINE)])
    assert text in page_text(html)
    # a newer record is read again
    path = tmp_path / "contests" / "decisions.csv"
    write(path, rows[:2])
    os.utime(path, ns=(1, 1))
    assert week_cash.own_edits(tmp_path, 2026, 9) == {6: 10.0}


def test_no_record_no_line(tmp_path):
    assert week_cash.own_edits(tmp_path, 2026, 9) == {} and week_cash.edits_text({}) == ""
    assert week_cash.doubles_text(None) == "" and week_cash.doubles_text({"rows": []}) == ""


def test_a_player_of_his_the_slate_file_does_not_have_is_still_on_the_card(tmp_path):
    html = week_cash.card_html(page(tmp_path), [lineup("L1", "Cash", ["Gone Guy", *NINE[1:]])])
    assert "Guy" in html
