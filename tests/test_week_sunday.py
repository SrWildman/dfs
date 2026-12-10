"""The Lock view (Sam, 2026-11-18; the expert review, December 2026): your lineups lead, the chalk your cash
lineups lack reads the latest sync, what changed since your build, the checks and the late window folded to a
line when there is nothing to act on."""

from __future__ import annotations

import csv
import html
import json
import re
import shutil
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_week_plays import inputs, slate_rows

from dfs import lock_state, news_store, week_inputs, week_page, week_shell, week_sunday

FIX = Path(__file__).parent / "fixtures" / "week9_sunday"


def _replay(tmp_path: Path, stamp: str, at: datetime) -> week_inputs.WeekInputs:
    """Week 9 at `at`: the real EdgeRaw snapshot of that minute (trimmed to the chalk and Sam's L1) and the
    real news change log up to it."""
    d = tmp_path / stamp
    (d / "current").mkdir(parents=True)
    shutil.copy(FIX / f"edge_{stamp}.csv", d / "current" / "edge.csv")
    log = d / news_store.NEWS_SUBDIR / news_store.CHANGES_FILE
    log.parent.mkdir(parents=True)
    with (FIX / "changes.csv").open() as src, log.open("w", newline="") as out:
        reader = csv.DictReader(src)
        writer = csv.DictWriter(out, fieldnames=reader.fieldnames)
        writer.writeheader()
        writer.writerows(r for r in reader if datetime.fromisoformat(r["at"].replace("Z", "+00:00")) <= at)
    return week_inputs.gather(2026, 9, at.astimezone(), d)


@pytest.mark.parametrize(
    "stamp,at,own,move",
    [
        ("1157", datetime(2026, 11, 8, 16, 57, 30, tzinfo=UTC), "36%", "+17"),  # 11:57 am ET
        ("1240", datetime(2026, 11, 8, 17, 40, 40, tzinfo=UTC), "41%", "+21"),  # 12:40 pm ET
    ],
)
def test_sunday_chalk_finds_week_9s_ceedee_lamb_from_the_latest_sync(tmp_path, stamp, at, own, move):
    """Sam's Week 9: CeeDee Lamb was 20% projected cash ownership Saturday night (under the 30% line), then
    36% at 11:57 am and 41% at 12:40 pm Sunday; 58% of double-up cashers had him and Sam's cash lineup did
    not. The Sunday card reads the latest sync against the Lineups tab's cash lineup (L1, before lock)."""
    inp = _replay(tmp_path, stamp, at)
    l1 = json.loads((FIX / "lineup_l1.json").read_text())
    lv = lock_state.view(inp, live_lineups=[l1])
    assert week_sunday.cash_lineups(inp, lv) == [("L1", l1["names"])]
    assert "CeeDee Lamb" not in l1["names"]
    card = html.unescape(week_sunday.chalk_html(inp, lv))
    row = re.search(r'<tr data-id="[^"]*">(?:(?!</tr>).)*CeeDee Lamb.*?</tr>', card, re.S)
    assert row, "CeeDee Lamb is not on Sunday's chalk card"
    cells = re.findall(r"<td[^>]*>(.*?)</td>", row.group(0), re.S)
    text = [re.sub(r"<[^>]+>", "", c).strip() for c in cells]
    assert f"{own} likely" in text and move in text  # his ownership now, and the move since Saturday night
    assert "<button" not in card  # no Play / Fade: Sunday writes no sheet


def test_saturday_night_had_ceedee_under_the_line(tmp_path):
    """The honest half: at Saturday 6:01 pm ET (the 23:01Z sync) he was 19.7%, so Saturday's card could not
    list him; the 30% line is Sam's, kept."""
    rows = [r for r in csv.DictReader((FIX / "changes.csv").open()) if r["name"] == "CeeDee Lamb"]
    sat = [r for r in rows if r["field"] == "cash_own" and r["at"] == "2026-11-07T23:01:09Z"]
    assert sat and float(sat[0]["after"]) < week_page.CHALK_THRESHOLD


# -- what changed: the lead list, the status line ------------------------------------------------------------


def _row(name, status="", *, touches=(), pooled=False, swap=None, stake=1.0, started=False, kind="status"):
    return lock_state.Row(
        f"id-{name}:{kind}", None, f"id-{name}", name, "WR", "DAL", kind, name, None, None, None, (),
        tuple(touches), pooled, swap, stake, started, status,
    )  # fmt: skip


def _view(rows, sources=()):
    lv = lock_state.LockView(
        "lock",
        lock_state.Baseline(datetime(2026, 11, 8, 2, tzinfo=UTC), "since Saturday 9 pm"),
        lock_state.ChangeList(none=list(rows)),
        [],
        [],
        [],
        "the Lineups tab, read now",
        {},
        None,
        True,
        tuple(sources),
    )
    return lv


def test_inactives_lead_then_movement_and_a_teammates_lineups_are_not_his():
    from dfs.inactives import Source

    swap = object()
    rows = [
        _row("Pool Q", "Q", pooled=True, stake=9),
        _row("Mover", "", touches=("L2",), swap=swap, stake=5, kind="projection"),
        _row("Lineup Out", "OUT", touches=("L1",), stake=3),
        _row("Mate Out", "OUT", touches=("L1",), stake=8),  # his teammate is in L1, he is not
        _row("Quiet", "", touches=("L1",), stake=4, kind="projection"),
        _row("Started Mover", "", touches=("L1",), swap=swap, stake=7, started=True, kind="projection"),
    ]
    lv = _view(rows, [Source("L1", "cash", ("Lineup Out", "A")), Source("L2", "gpp", ("Mover",))])
    lead, rest = week_sunday.lead_rows(lv)
    # inactives first (in a lineup by stake, the pool-only one after), then movement with a swap
    assert [r.name for r in lead] == ["Mate Out", "Lineup Out", "Mover", "Pool Q"]
    assert [r.name for r in rest] == ["Quiet", "Started Mover"]
    assert [r.name for r in week_sunday.at_risk(lv)] == ["Lineup Out"]  # only who is in a lineup
    facts = {f.label: f for f in week_shell.sunday_facts(replace(_inp_stub(), changes=None), lv)}
    assert facts["Lineups"].value == "1 player at risk" and "L1" in facts["Lineups"].note
    assert "since Sat night" in facts["News"].note


def _inp_stub():
    return week_inputs.WeekInputs(
        season=2026, week=9, now=datetime(2026, 11, 8, 16, tzinfo=UTC), data_dir=Path(".")
    )


def test_the_sunday_view_leads_with_your_lineups_then_chalk_what_changed_checks_and_late(tmp_path):
    inp = inputs(tmp_path, slate_rows(), now=datetime(2026, 11, 8, 15, tzinfo=UTC).astimezone())
    lv = lock_state.view(inp, live_lineups=[{"label": "L1", "marker": "", "names": ["Qb Alpha", "Wr Star"]}])
    out = week_sunday.sunday_html(inp, lv, live=True)
    order = [
        out.index(f'id="{sid}"') for sid in ("your-lineups", "chalk-sun", "lock-card", "prelock", "late")
    ]
    assert order == sorted(order)
    assert out.count('<li class="chk1') == 6  # the six checks, one line each
    late = out[out.index('id="late"') :]
    assert "<details" in late and " open" not in late.split(">", 2)[1]  # folded to its one line
    page = week_page.render(inp)
    assert page.index('id="status-lock"') < page.index('id="your-lineups"') < page.index('id="lock-card"')


def test_the_lock_view_carries_the_retired_cockpits_dk_upload_count_and_slots(tmp_path):
    """December batch F10: the served page's DK Upload read reaches the Before lock card (entries with no
    lineup picked and their fees), and the Lock fact names how many of his slots lock first."""
    from dfs import week_writes

    inp = _replay(tmp_path, "1157", datetime(2026, 11, 8, 16, 57, 30, tzinfo=UTC))
    l1 = json.loads((FIX / "lineup_l1.json").read_text())
    upload = [
        {"entry_id": "1", "fee": "$5.00", "format": "GPP", "lineup": ""},
        {"entry_id": "2", "fee": "$10.00", "format": "Double Up", "lineup": "L1"},
    ]
    lv = week_page.lock_view(inp, week_writes.LiveSheet(lineups=[l1], upload=upload))
    card = html.unescape(week_sunday.checks_html(lv))
    assert "1 of 2 DK Upload entries have no lineup picked (GPP $5 x1; $5 in fees)" in card
    assert "No open slot in a 15+ mph wind" in card
    fact = week_shell._lock_fact(lv)
    assert re.search(r"Sun 1:00 pm ET \(\d+ of your slots?\)", fact.note), fact.note


# -- Week 13 at 12:46 pm, the expert review's acceptance test -----------------------------------------------

FIX13 = Path(__file__).parent / "fixtures" / "week13_sunday"


def _week13(tmp_path: Path, lineups: list[dict] | None = None, now=None):
    """Week 13's real state 14 minutes before lock: the last sync before it (12:38 pm ET, trimmed to his
    players and the chalk) and the Lineups tab as it stood at 12:46 pm."""
    d = tmp_path / "wk13"
    (d / "current").mkdir(parents=True, exist_ok=True)
    shutil.copy(FIX13 / "edge_1238.csv", d / "current" / "edge.csv")
    inp = week_inputs.gather(2026, 13, now or datetime(2026, 12, 6, 17, 46, tzinfo=UTC), d)
    tab = lineups if lineups is not None else json.loads((FIX13 / "lineups_1246.json").read_text())
    return inp, lock_state.view(inp, live_lineups=tab)


def _cells(card: str, name: str) -> list[str]:
    row = re.search(rf'<tr data-id="[^"]*">(?:(?!</tr>).)*{re.escape(name)}.*?</tr>', card, re.S)
    assert row, f"{name} is not on the chalk card"
    return [
        " ".join(re.sub(r"<[^>]+>", "", c).split())
        for c in re.findall(r"<td[^>]*>(.*?)</td>", row.group(0), re.S)
    ]


def test_week_13_lock_opens_with_three_of_six_lineups_unfinished_and_four_unmarked(tmp_path):
    inp, lv = _week13(tmp_path)
    out = html.unescape(week_sunday.sunday_html(inp, lv, live=True))
    assert out.index('id="your-lineups"') < out.index('id="chalk-sun"') < out.index('id="lock-card"')
    rows = dict(
        re.findall(r'<div class="lr" data-lineup="(L\d)">(.*?)</div>(?=<div class="lr"|</div>)', out, re.S)
    )
    assert list(rows) == ["L2", "L3", "L5", "L6", "L7", "L8"]
    text = {k: " ".join(re.sub(r"<[^>]+>", " ", v).split()) for k, v in rows.items()}
    assert text["L2"].startswith("L2 Cash Spencer Rattler") and text["L2"].endswith("9 of 9 $100")
    assert "L3 Cash Jared Goff + St. Brown, LaPorta" in text["L3"]
    assert "L5 not marked Josh Allen + Shakir, Moore" in text["L5"] and "8 of 9, FLEX empty" in text["L5"]
    assert "8 of 9, FLEX empty" in text["L6"] and "7 of 9, WR and FLEX empty" in text["L8"]
    assert "not marked" in text["L7"] and "9 of 9" in text["L7"]
    assert [k for k, v in rows.items() if 'class="st todo"' in v] == ["L5", "L6", "L8"]  # amber, never grey
    facts = {f.label: f for f in week_shell.sunday_facts(inp, lv)}
    assert (facts["Lineups"].value, facts["Lineups"].note, facts["Lineups"].tone) == (
        "3 of 6 finished",
        "4 have no Cash or GPP mark",
        "warn",
    )


def test_week_13_chalk_is_checked_against_the_two_marked_cash_lineups(tmp_path):
    inp, lv = _week13(tmp_path)
    card = html.unescape(week_sunday.chalk_html(inp, lv))
    assert "in L2</th>" in card and "in L3</th>" in card and "in L5" not in card
    assert [_cells(card, n)[-3:] for n in ("Mike Evans", "Amon-Ra St. Brown", "Jahmyr Gibbs")] == [
        ["33% likely", "no", "no"],
        ["30% likely", "no", "✓"],
        ["47% chalk", "✓", "no"],
    ]
    assert len(re.findall(r'<tr data-id="', card)) == 4  # those three and Hockenson
    assert "London, Irving and Robinson are in both" in card


def test_week_13_raises_no_cash_pair_flag_about_a_lineup_that_is_not_cash(tmp_path):
    inp, lv = _week13(tmp_path)
    pair = next(c for c in lv.checks if c.key == "pair")
    assert pair.ok is True and "none of 2 cash lineups" in pair.detail
    flex = next(c for c in lv.checks if c.key == "flex")
    assert "L5, L6 and L8 not finished yet" in flex.detail
    salary = next(c for c in lv.checks if c.key == "salary")
    assert salary.detail.startswith("all 3 finished lineups")
    # nothing is wrong, so the checks and what changed are one line each
    out = week_sunday.sunday_html(inp, lv, live=True)
    for sid in ("lock-card", "prelock"):
        block = out[out.index(f'id="{sid}"') :][:200]
        assert '<details class="dfold">' in block, sid


def test_finished_marked_lineups_say_so_and_more_than_four_cash_lineups_list_who_lacks_him(tmp_path):
    tab = json.loads((FIX13 / "lineups_1246.json").read_text())
    full = [{**lu, "marker": "Cash", "names": tab[0]["names"]} for lu in tab[:5]]
    inp, lv = _week13(tmp_path, full)
    facts = {f.label: f for f in week_shell.sunday_facts(inp, lv)}
    assert (facts["Lineups"].value, facts["Lineups"].tone) == ("5 of 5 finished", "")
    card = html.unescape(week_sunday.chalk_html(inp, lv))
    assert "Missing from</th>" in card and _cells(card, "Mike Evans")[-1] == "L2, L3, L5, L6, L7"


def test_a_lineup_tags_a_player_out_until_his_game_starts(tmp_path):
    inp, _ = _week13(tmp_path)
    for r in inp.edge:
        if r["Name"] in ("Drake London", "Christian Watson"):
            r["Avail"] = {"Drake London": "OUT"}.get(r["Name"], "Q")
    tab = json.loads((FIX13 / "lineups_1246.json").read_text())
    out = week_sunday.lineups_html(inp, lock_state.view(inp, live_lineups=tab))
    assert out.count('<span class="tag out">OUT</span> Drake London') == 4  # L2, L3, L7, L8
    assert out.count('<span class="tag q">Q</span> Christian Watson') == 1  # L6
    later = replace(inp, now=datetime(2026, 12, 7, 2, tzinfo=UTC))
    assert "OUT</span>" not in week_sunday.lineups_html(later, lock_state.view(later, live_lineups=tab))


def test_no_lineups_compares_the_chalk_with_the_default_and_the_static_page_says_when_it_read_them(tmp_path):
    inp, _ = _week13(tmp_path)
    default = json.loads((FIX13 / "lineups_1246.json").read_text())[0]["names"]
    inp = replace(inp, cash_core={"default": {"names": default}})
    lv = lock_state.view(inp, live_lineups=[])
    assert "No lineup on the Lineups tab yet" in week_sunday.lineups_html(inp, lv)
    card = html.unescape(week_sunday.chalk_html(inp, lv))
    assert "Chalk your cash lineup lacks" in card and "in the Default</th>" in card
    saved = {
        "lineups": [{"label": "L2", "marker": "Cash", "names": default}],
        "saved_at": "2026-12-06T17:38:00+00:00",
    }
    lv = lock_state.view(replace(inp, sheet_lineups=saved))
    assert "as of the last sync, Sun 12:38 pm" in week_sunday.lineups_html(inp, lv)


# -- players at risk (expert review, 11) --------------------------------------------------------------------


def test_with_no_lineup_on_file_only_the_defaults_own_nine_are_at_risk():
    """Week 14 said 3: two of them were teammates of players in the Default."""
    rows = [
        _row("DeVonta Smith", "Q", touches=("Default",)),
        _row("Darren Waller", "OUT", touches=("Default",)),  # his teammate is in it, he is not
        _row("Jahmyr Gibbs", "Q", touches=("Default",), pooled=True),
    ]
    lv = replace(_view(rows), default_names=("DeVonta Smith", "Somebody Else"))
    assert [r.name for r in week_sunday.at_risk(lv)] == ["DeVonta Smith"]
    assert week_sunday.lineups_holding(lv, week_sunday.at_risk(lv)) == ["Default"]
    facts = {f.label: f for f in week_shell.sunday_facts(_inp_stub(), lv)}
    assert facts["Lineups"].value == "1 player at risk"
    assert week_sunday.at_risk(replace(lv, default_names=())) == []
    # and his row says the Default tag is a teammate's
    out = week_sunday.changed_html(_inp_stub(), lv, live=False)
    waller, smith = (next(x for x in out.split('class="chg')[1:] if n in x) for n in ("Waller", "Smith"))
    assert "through his teammates" in waller and "through his teammates" not in smith


def test_a_late_swap_from_another_week_is_not_this_weeks(tmp_path):
    """Expert review U9: Week 14's Lock view said "late swap ran Sun 3:44 pm ET (10 d ago)", Week 12's run."""
    d = tmp_path / "data"
    (d / "cockpit").mkdir(parents=True)
    saved = d / "cockpit" / "late_swap.json"
    now = datetime(2026, 12, 13, 21, tzinfo=UTC)
    saved.write_text(json.dumps({"saved_at": "2026-11-29T20:44:42+00:00", "lineups": []}))
    assert week_inputs.gather(2026, 14, now, d).late_swap is None
    saved.write_text(json.dumps({"saved_at": "2026-12-13T20:44:42+00:00", "lineups": []}))
    assert week_inputs.gather(2026, 14, now, d).late_swap is not None


def test_the_late_window_says_where_each_lineup_stands_against_the_line_that_pays(tmp_path):
    """Expert review G8: the top 1% is not the line that pays a small GPP or a double up."""
    at = datetime(2026, 12, 6, 19, 30, tzinfo=UTC)  # 2:30 pm ET, the early games on
    inp, lv = _week13(tmp_path, now=at)
    assert {"L2", "L7"} <= {lu.label for lu in lv.late}
    out = html.unescape(week_sunday.late_html(inp, lv))
    assert "run late swap while the games are on" in out and 'class="stand"' not in out
    names = {s.label: list(s.names) for s in lv.sources}
    swapped = ["Somebody Else", *names["L7"][1:]]
    run = {
        "saved_at": "2026-12-06T19:20:00+00:00",
        "lineups": [
            {"number": 2, "goal": "cash", "names": names["L2"], "paid": "about 4 pts behind the cash line"},
            {"number": 7, "goal": "gpp", "names": swapped, "paid": "about level with the top 22% that pay"},
            {"number": 6, "goal": "gpp", "names": names["L6"]},  # an older run's, with no standing
        ],
    }
    inp = replace(inp, late_swap=run)
    stands = week_sunday.standings(inp, lv)
    assert stands == {
        "L2": "about 4 pts behind the cash line",
        "L7": "about level with the top 22% that pay, before you changed it",
    }
    out = html.unescape(week_sunday.late_html(inp, lv))
    assert "About 4 pts behind the cash line" in out and "Sun 2:20 pm ET" in out
    # before the first kickoff there is nothing to stand on
    inp, lv = _week13(tmp_path)
    assert "line that pays:" not in week_sunday.late_html(inp, lv)


def test_no_sunday_note_says_gpp_swaps_rank_by_leverage():
    """They rank by CalPts (a tie to the lower GppOwn)."""
    for text in (week_sunday.LOCK_HOW, week_sunday.late_html(_inp_stub(), None)):
        assert "leverage" not in text.lower() and "CalPts" in text
