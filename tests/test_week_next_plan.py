"""What becomes of a planned swap when a lineup is read again (`week_next/static/plan.js`), run in node.
A nine is written QB RB RB WR WR WR TE FLEX DST, one letter a player, `-` an open spot."""

from __future__ import annotations

import json
import shutil
import subprocess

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


def test_a_new_lineup_under_the_old_name_never_takes_the_plan():
    assert one("abcxefghi", "mnodpqrst", entered=False) == ({}, [], ["L1"])  # rebuilt on the tab
    assert one("abcxefghi", "abcdefuvw") == ({}, [], ["L1"])  # another entry that shares six


def test_of_two_entries_that_fit_the_one_still_to_be_swapped_keeps_the_plan():
    plan = {"Entered lineup 1": (BASE, "abcxefghi")}
    left = {"Entered lineup 2": plan["Entered lineup 1"]}
    assert settle(plan, {"Entered lineup 1": "abcxefghi", "Entered lineup 2": BASE}) == (left, [], [])


def test_the_pages_scripts_join_into_one_that_parses(tmp_path):
    """Two files that name one thing twice break the whole page; nothing else here would say which."""
    joined = tmp_path / "page.js"
    joined.write_text("\n".join((page.STATIC / name).read_text() for name in page.SCRIPTS))
    found = subprocess.run([NODE, "--check", str(joined)], capture_output=True, text=True)
    assert found.returncode == 0, found.stderr
