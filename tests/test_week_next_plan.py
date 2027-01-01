"""What becomes of a planned swap when a lineup is read again (`week_next/static/plan.js`), run in node.
A nine is written QB RB RB WR WR WR TE FLEX DST, one letter a player, `-` an open spot."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from dfs.week_next import page

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")
BASE = "abcdefghi"


def settle(plans, shown, **how):
    """`plans`: name -> (base, want); `shown`: name -> nine. The plans that stand, and what he is told."""
    given = {t: {"base": list(b), "want": list(w)} for t, (b, w) in plans.items()}
    args = [given, [{"t": t, "k": list(k)} for t, k in shown.items()], {"entered": True, **how}]
    script = (
        f"const m = require({json.dumps(str(page.STATIC / 'plan.js'))});"
        f"console.log(JSON.stringify(m.settlePlans(...{json.dumps(args)})));"
    )
    out = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True).stdout)
    left = {t: ("".join(p["base"]), "".join(p["want"])) for t, p in out["plans"].items()}
    return left, out["done"], out["lost"]


def one(want, now, base=BASE, **how):
    return settle({"L1": (base, want)}, {"L1": now}, **how)


@pytest.mark.parametrize("entered", [True, False])
@pytest.mark.parametrize(
    "want, now",
    [
        ("abcxefghi", "abcxefghi"),
        ("abcxefghi", "acbfxeghi"),  # its RBs and WRs in another order
        ("abcxyfghi", "abcyfxghi"),  # two at one position
        ("ahcdefgbi", "ahcdefgbi"),  # a move to FLEX
        ("ahcdefgbi", "achdefgbi"),
        ("ahcxefgbi", "achfxegbi"),  # a move and a swap
        ("abcxefghi", "abchefgxi"),  # the new one went into FLEX instead: the same nine people
    ],
)
def test_a_swap_that_was_made_is_done_in_any_order(want, now, entered):
    assert one(want, now, entered=entered) == ({}, ["L1"], [])


@pytest.mark.parametrize("now", ["abcdefghi", "abcedfghi", "acbfdeghi"])
@pytest.mark.parametrize("want", ["abcxyfghi", "abcxefghi", "ahcdefgbi", "axcdefghi", "abc-efghi"])
def test_another_order_of_the_same_nine_never_costs_him_a_plan(want, now):
    left, done, lost = one(want, now)
    assert (left, done, lost) == ({"L1": (BASE, want)}, [], [])


def test_what_is_left_of_a_plan_stands_when_part_of_it_was_made():
    assert one("abcxyfghi", "abcfxeghi") == ({"L1": ("abcxefghi", "abcxyfghi")}, [], [])
    # the swap is in, the FLEX move is not: never called done
    assert one("ahcxefgbi", "abcxefghi") == ({"L1": ("abcxefghi", "ahcxefgbi")}, [], [])


def test_a_change_elsewhere_keeps_the_plan_and_one_to_its_own_player_drops_it():
    assert one("abcxefghi", "abcdefgzi") == ({"L1": ("abcdefgzi", "abcxefgzi")}, [], [])
    assert one("abcxefghi", "abczefghi") == ({}, [], ["L1"])
    assert one("ahcdefgbi", "abcdefgzi") == ({}, [], ["L1"])  # half a move is never carried
    assert one("abcxefghi", "axcdefghi") == ({}, [], ["L1"])  # he is in the lineup already
    assert one("azcxefghi", "abcwefghi") == ({"L1": ("abcwefghi", "azcwefghi")}, [], ["L1"])


def test_a_plan_follows_its_lineup_not_the_name():
    plan = {"L1": (BASE, "ybcxefghi")}
    # another entry, one player away, took the name once d became x
    shown = {"L1": "zbcdefghi", "Entered lineup 2": "abcxefghi"}
    assert settle(plan, shown) == ({"Entered lineup 2": ("abcxefghi", "ybcxefghi")}, [], [])
    assert settle({"L1": (BASE, "abcxefghi")}, shown) == ({}, ["Entered lineup 2"], [])
    shown = {"Entered lineup 2": "jklmnopqr", "Entered lineup 3": BASE}
    left = {"Entered lineup 3": (BASE, "abcxefghi")}
    assert settle({"Entered lineup 2": (BASE, "abcxefghi")}, shown) == (left, [], [])


def test_two_plans_never_land_on_one_lineup():
    plans = {"L1": (BASE, "abcxefghi"), "L2": ("zbcdefghi", "zbcyefghi")}
    left, done, lost = settle(plans, {"L2": BASE, "L1": "zbcdefghi"})
    assert left == {"L2": plans["L1"], "L1": plans["L2"]} and not done and not lost


def test_a_plan_waits_when_its_lineup_has_no_entry_or_the_tab_was_not_read():
    plans = {"L2": (BASE, "abcxefghi")}
    near = {"L1": "zbcdefghi"}  # a lineup he did enter, one player away

    def rest(nine):
        return [{"t": "L2", "k": list(nine)}]

    assert settle(plans, near, rest=rest(BASE)) == (plans, [], [])
    # its own lineup on the tab is what the plan is read against
    assert settle(plans, near, rest=rest("abcdefgzi")) == ({"L2": ("abcdefgzi", "abcxefgzi")}, [], [])
    assert settle(plans, near, rest=rest("abcxefghi")) == ({}, ["L2"], [])
    assert settle(plans, near, rest=rest("abczefghi")) == ({}, [], ["L2"])
    assert settle(plans, {"L1": BASE}, rest=rest(BASE)) == ({"L1": plans["L2"]}, [], [])
    assert settle(plans, {"L1": "jklmnopqr"}, live=False) == (plans, [], [])
    assert settle(plans, {"L1": "jklmnopqr"}) == ({}, [], ["L2"])
    assert settle(plans, near, entered=False) == ({}, [], ["L2"])  # on the tab the name is the lineup


@pytest.mark.parametrize("typed", range(9))
def test_a_half_typed_lineup_keeps_what_he_filled_in(typed):
    base = BASE[:typed] + "-" * (9 - typed)
    want = BASE[:typed] + "x" + "-" * (8 - typed)
    assert one(want, base, base, entered=False) == ({"L1": (base, want)}, [], [])
    assert one(want, want, base, entered=False) == ({}, ["L1"], [])
    if typed > 2:  # another lineup typed over it
        assert one(want, "mnopqrst"[:typed] + "-" * (9 - typed), base, entered=False) == ({}, [], ["L1"])


def test_a_spot_he_cleared_on_the_tab_still_waits_for_the_planned_player():
    assert one("abcxefghi", "abc-efghi", entered=False) == ({"L1": ("abc-efghi", "abcxefghi")}, [], [])
    assert one("abc-efghi", "abc-efghi", entered=False) == ({}, ["L1"], [])
    assert one("ahcdefgbi", "a-cdefghi", entered=False) == ({}, [], ["L1"])  # a move needs both its players


def test_a_new_lineup_under_the_old_name_never_takes_the_plan():
    assert one("abcxefghi", "mnodpqrst", entered=False) == ({}, [], ["L1"])  # rebuilt on the tab
    assert one("abcxefghi", "abcdefuvw") == ({}, [], ["L1"])  # another entry that shares six


def test_of_two_entries_that_fit_the_one_still_to_be_swapped_keeps_the_plan():
    plan = {"Entered lineup 1": (BASE, "abcxefghi")}
    left = {"Entered lineup 2": plan["Entered lineup 1"]}
    assert settle(plan, {"Entered lineup 1": "abcxefghi", "Entered lineup 2": BASE}) == (left, [], [])


def put(want, puts, sheet=BASE, late=()):
    """One change to a plan: the nine, and the slot each open spot was in before (-1 where there is none)."""
    args = [list(want), list(sheet), [list(u) for u in late], [list(p) for p in puts]]
    script = (
        f"const m = require({json.dumps(str(page.STATIC / 'plan.js'))});"
        f"const o = m.placed(...{json.dumps(args)}); console.log(JSON.stringify([o.k.join(''), o.from]));"
    )
    return json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True).stdout)


def test_a_player_put_back_goes_to_his_own_slot_so_the_plan_says_who_is_out_for_whom():
    assert put("axcdefghi", [(2, "b")])[0] == "abxdefghi"  # b out for x, then b in for c: x for c
    assert put("abcxefghi", [(3, "d")])[0] == BASE
    assert put("abc-efghi", [(4, "d")]) == ["abcd-fghi", [-1, -1, -1, -1, 3, -1, -1, -1, -1]]
    assert put("abc-efghi", [(4, "-")])[1][3:5] == [3, 4]


def test_moving_a_player_to_flex_past_a_late_swap_never_has_anyone_twice():
    # RB c went to FLEX, h to RB, then z in for h; z has kicked off, so the lineup is a b c ... h again
    assert put("abzdefgci", [(7, "c"), (2, "h")], late=[(2, 7)])[0] == "abhdefgci"
    # x was to come in for b, who has started: x may still come in for c, and is then there once
    assert put("axcdefghi", [(2, "x")], late=[(1,)])[0] == "abxdefghi"


@pytest.mark.slow  # thousands of random lineups: over 3 s on a busy machine
def test_no_run_of_presses_doubles_loses_or_misreads_a_player():
    script = Path(__file__).with_name("plan_random.js")
    run = subprocess.run([NODE, str(script), str(page.STATIC / "plan.js")], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out.pop("plans") > 5000
    assert not any(out.values()), out


def test_the_pages_scripts_join_into_one_that_parses(tmp_path):
    """Two files that name one thing twice break the whole page; nothing else here would say which."""
    joined = tmp_path / "page.js"
    joined.write_text("\n".join((page.STATIC / name).read_text() for name in page.SCRIPTS))
    found = subprocess.run([NODE, "--check", str(joined)], capture_output=True, text=True)
    assert found.returncode == 0, found.stderr
