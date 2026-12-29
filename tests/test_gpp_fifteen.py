"""Fifteen GPP entries end to end, offline: the real search fills 15 builds under a rules box, a rerun
replaces some of them inside the same limits, Lineup Tools > Copy builds to Lineups (Code.gs, under node) puts
them in blocks marked GPP, and `dfs entries fill` suggests 15 different lineups for one 15-entry contest."""

import copy
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from itertools import combinations

import pytest

sys.path.insert(0, "tests")
import builder_helpers as syn  # noqa: E402
from test_apps_script import _empty_lineups, _plan, needs_node, node_module  # noqa: E402, F401
from test_entries import write_entries_file  # noqa: E402

from dfs import build_exact  # noqa: E402
from dfs import entries as ent  # noqa: E402
from dfs import lineup_iterate as li  # noqa: E402
from dfs import sheet_suggested as ss  # noqa: E402
from dfs import suggest_state as st  # noqa: E402
from dfs.sim_inputs import build_specs  # noqa: E402

pytestmark = pytest.mark.slow

FLOORS = "T04 RB2: >= 3; T05 WR3: >= 3"
N_SIMS = 500
SHAPES = ("stack",)  # one shape: the count and the limits are what is tested, not the shapes


def pool_tags(edge):
    """A pool the size of a real one: everyone but the fourth receiver and the second tight end."""
    return {n: "Both" for n in edge["Name"] if not n.endswith(("WR4", "TE2"))}


@pytest.fixture(scope="module", autouse=True)
def exact_search():
    with build_exact.use(build_exact.EXACT):  # seconds instead of the budgeted search's minute
        yield


@pytest.fixture(scope="module")
def edge():
    return syn.slate(teams=6, seed=5)


@pytest.fixture(scope="module")
def rules(edge):
    return st.RulesText(exposure=FLOORS, wanted="gpp 15")


@pytest.fixture(scope="module")
def fifteen(edge, rules):
    parsed = st.parse_rules(rules, list(edge["Name"]), set(edge["Team"]))
    assert not parsed.problems
    return syn.run(
        edge, pool_tags(edge), cash_builds=0, gpp_builds=15, rules=parsed, n_sims=N_SIMS, shapes=SHAPES
    )


def check(builds):
    sets = [frozenset(p.name for p in b.players) for b in builds]
    uses = Counter(n for names in sets for n in names)
    qbs = Counter(p.name for b in builds for p in b.players if p.position == "QB")
    assert len(builds) == 15 and len(qbs) == 6 and max(qbs.values()) <= 3
    assert max(uses.values()) <= 9 and uses["T04 RB2"] >= 3 and uses["T05 WR3"] >= 3
    assert min(len(a - b) for a, b in combinations(sets, 2)) >= 3
    for b in builds:
        syn.assert_legal(b)


def tab_of(report, edge, rules):
    report = copy.copy(report)
    report.round, report.rules = 1, rules.by_label()
    return ss.build_layout(report, edge, metric="CalPts", cash_line=145.0, gpp_target=190.0).rows


def test_a_fresh_run_makes_fifteen_builds_inside_every_limit(fifteen):
    check(fifteen.builds)
    assert "15 builds: " in fifteen.spread and not any("Short at" in n for n in fifteen.notes)


def test_a_rerun_replaces_dropped_builds_inside_the_same_limits(fifteen, edge, rules):
    tab = ss.parse_state(tab_of(fifteen, edge, rules))
    for b in tab.builds:
        b.decision = "Drop" if b.number in (2, 5, 9, 14) else "Rebuild" if b.number == 7 else "Keep"
    kept = {frozenset(b.names) for b in tab.builds if b.decision == "Keep"}
    prior = st.RoundRecord(1, "2026-10-18T12:00:00+00:00", "suggest", {}, li.records_from_report(fifteen))
    result = li.iterate_builds(
        edge, pool_tags(edge), build_specs(edge), tab, prior, now=syn.NOW, cap=syn.CAP, cash_line=145.0,
        gpp_target=190.0, metric="CalPts", n_sims=N_SIMS, shapes=SHAPES,
    )  # fmt: skip
    check(result.report.builds)
    assert kept <= {frozenset(p.name for p in b.players) for b in result.report.builds}
    assert "15 builds: " in result.report.spread
    phases = result.report.phases
    assert 0 < phases["search"] and sum(phases.values()) <= result.report.seconds + 0.5


def test_never_use_beats_a_floor_in_a_fresh_run_and_a_top_up_and_always_over_its_cap_is_said(edge):
    never = "T04 RB2"
    typed = st.RulesText(
        exposure=f"{never}: >= 3; T01 WR1: 1", never=never, always="gpp: T01 WR1", wanted="cash 0, gpp 5"
    )
    parsed = st.parse_rules(typed, list(edge["Name"]), set(edge["Team"]))
    options = {"n_sims": N_SIMS, "shapes": SHAPES}
    fresh = syn.run(edge, pool_tags(edge), cash_builds=0, gpp_builds=5, rules=parsed, **options)
    topped = li.iterate_builds(
        edge, pool_tags(edge), build_specs(edge), st.TabState(rules=typed), None, now=syn.NOW, cap=syn.CAP,
        cash_line=145.0, gpp_target=190.0, metric="CalPts", **options,
    ).report  # fmt: skip
    for report in (fresh, topped):
        assert len(report.builds) == 5
        assert never not in {p.name for b in report.builds for p in b.players}
        assert any(never in n and "Never use line" in n for n in report.notes)
        assert "T01 WR1 is in 5 GPP builds, over the 1 you asked for (he is on Always use)." in report.notes


@needs_node
def test_fifteen_builds_reach_fifteen_different_entries(fifteen, edge, rules, node_module, tmp_path):  # noqa: F811
    grid = tab_of(fifteen, edge, rules)
    plan = _plan(node_module, grid, "all", _empty_lineups(blocks=20))
    placed = plan["placements"]
    assert plan["status"] == "ok" and not plan["unplaced"] and len(placed) == 15
    assert {p["marker"] for p in placed} == {"GPP"}
    assert len({p["block"]["first"] for p in placed}) == 15

    top1 = {b.number: b.p_gpp for b in fifteen.builds}
    lineups = [
        ent.SheetLineup(n, tuple(p["build"]["names"]), p["marker"], top1=top1[p["build"]["number"]],
                        cal_pts=100.0)
        for n, p in enumerate(placed, 1)
    ]  # fmt: skip
    lineups += [ent.SheetLineup(n, ("",) * 9) for n in range(16, 21)]

    # the slate's night game is an afternoon one here: a Sunday-night game would make it another slate
    kickoffs = {"13:00": "01:00PM", "16:25": "04:25PM", "20:20": "04:25PM"}
    table = []
    for _, r in edge.iterrows():
        clock = kickoffs[re.search(r"T(\d\d:\d\d)", r["GameStart"]).group(1)]
        game = f"{min(r['Team'], r['Opp'])}@{max(r['Team'], r['Opp'])} 10/18/2026 {clock} ET"
        table.append((r["Position"], r["Name"], str(1000 + r["Id"]), game, r["Team"]))
    rows = [(str(9000 + i), "NFL $5K Slant [20 Entry Max]", "800", "$3", []) for i in range(15)]
    parsed = ent.read_entries_file(write_entries_file(tmp_path / "entries.csv", rows, table))
    fill = ent.plan_fill(parsed, {}, lineups, now=datetime(2026, 10, 18, 12, 0, tzinfo=UTC))
    suggested = [r.suggested for r in fill.rows]
    assert len(suggested) == 15 and set(suggested) == {f"L{n}" for n in range(1, 16)}
