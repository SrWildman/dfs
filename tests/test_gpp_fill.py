"""`gpp_fill.fill`: the GPP count, quarterback coverage, the caps and floors inside the search, the loosening
order and what it says. The searches run over a made-up list of legal lineups in which the best ones all hold
the same four cheap stars (the Week 15 problem), so nothing here needs the real search or the simulator."""

import random
from collections import Counter
from itertools import combinations

import pytest

from dfs import gpp_fill
from dfs import lineup_suggest as ls
from dfs import suggest_state as st
from dfs.late_swap_search import SwapPlayer, conflicts

CAP = 50000
CHALK = ("T01 RB", "T03 RB", "T02 WR1", "T05 WR1")
TEAMS = 12


def slate_pool(teams=TEAMS):
    out = []
    for t in range(teams):
        team, opp, game = f"T{t:02d}", f"T{t ^ 1:02d}", f"G{t // 2}"
        for name, pos, value in (
            ("QB", "QB", 20.0), ("RB", "RB", 12.0), ("WR1", "WR", 12.0), ("WR2", "WR", 9.0),
            ("TE", "TE", 8.0), ("DST", "DST", 7.0),
        ):  # fmt: skip
            full = f"{team} {name}"
            star = 8.0 if full in CHALK else 0.0
            out.append(SwapPlayer(full, pos, team, opp, game, 5500, value + star - t * 0.1))
    return out


POOL = slate_pool()
BY = {p.name: p for p in POOL}


def scored(players):
    total = sum(p.value for p in players)
    return ls.Scored(tuple(players), total, sum(p.salary for p in players), 0.5, total / 1000, total, total)


def every_lineup(count=12000, seed=4):
    """Legal stacked lineups, most of them holding the chalk; the same list every time."""
    rng = random.Random(seed)
    by = {pos: [p for p in POOL if p.position == pos] for pos in ("QB", "RB", "WR", "TE", "DST")}
    found = {}
    for _ in range(count):
        stars = [BY[n] for n in CHALK if rng.random() < 0.6]
        qb = rng.choice(by["QB"])
        mate = rng.choice([p for p in POOL if p.team == qb.team and p.position in ("WR", "TE")])
        chosen = list({p.name: p for p in [qb, mate, *stars]}.values())
        for pos, need in (("RB", 2), ("WR", 3), ("TE", 1), ("DST", 1)):
            spare = [p for p in by[pos] if p not in chosen]
            have = sum(p.position == pos for p in chosen)
            chosen += rng.sample(spare, max(0, need - have))
        if len(chosen) == 8:
            chosen.append(rng.choice([p for p in by["WR"] + by["TE"] if p not in chosen]))
        if (
            gpp_fill.fits_together(chosen, CAP)
            and len(chosen) == 9
            and sum(p.team == qb.team and p.position in ("RB", "WR", "TE") for p in chosen) <= 3
        ):
            found.setdefault(ls.lineup_names(chosen), scored(chosen))
    return list(found.values())


LINEUPS = every_lineup()


def searcher(lineups=LINEUPS, asks_seen=None, per_ask=6):
    def search(asks):
        out = []
        for ask in asks:
            if asks_seen is not None:
                asks_seen.append(ask)
            fixed = {p.name for p in ask.fixed}
            fit = [s for s in lineups if fixed <= {p.name for p in s.players} and ask.ok(s.players)]
            out += sorted(fit, key=ls.top1_key)[:per_ask]
        return out

    return search


def fill(want, *, qbs=11, lineups=LINEUPS, rules=None, asks=None, **kw):
    """`want` builds from a first search that kept the best eight lineups of each of the first `qbs`
    quarterbacks (they nearly all hold the four stars)."""
    names = [p.name for p in POOL if p.position == "QB"][:qbs]
    pool = [p for p in POOL if p.position != "QB" or p.name in names]
    mine = [s for s in lineups if any(p.name in names for p in s.players)]
    base = [
        s
        for qb in names
        for s in sorted((s for s in mine if qb in {p.name for p in s.players}), key=ls.top1_key)[:8]
    ]
    text = st.RulesText(**(rules or {}))
    parsed = st.parse_rules(text, [p.name for p in POOL], [])
    kw.setdefault("search", searcher(mine, asks))
    kw.setdefault("pool", pool)
    return gpp_fill.fill(
        base, want=want, rules=parsed, key=ls.top1_key, salary_cap=CAP,
        playable=BY.get, **kw,
    )  # fmt: skip


def names_of(filled):
    return [frozenset(p.name for p in s.players) for s in filled.picks]


def uses_of(filled):
    return Counter(n for names in names_of(filled) for n in names)


def qbs_of(filled):
    return Counter(next(p.name for p in s.players if p.position == "QB") for s in filled.picks)


def closest(filled):
    return min(len(a - b) for a, b in combinations(names_of(filled), 2))


# --- the count, the quarterbacks and the caps ---------------------------------------------------------------


@pytest.mark.parametrize("qbs", [6, 9, 11])
def test_fifteen_builds_cover_every_qb_inside_every_limit(qbs):
    got = fill(15, qbs=qbs)
    per_qb = qbs_of(got)
    assert len(got.picks) == 15 and len(per_qb) == qbs and max(per_qb.values()) <= 3
    assert max(per_qb.values()) - min(per_qb.values()) <= 1  # two each before anyone gets a third
    assert max(uses_of(got).values()) <= 9  # 60% of 15, the first builds counted
    assert closest(got) >= 3 and not got.loosened and got.notes == []


def test_the_first_candidates_alone_could_not_reach_the_count():
    """The Week 15 failure: without a second search every candidate left holds a player at his cap."""
    short = fill(15, qbs=9, search=lambda asks: [])
    assert len(short.picks) < 15
    assert "Only" in short.notes[-1] and "at their cap" in " ".join(short.notes)


def test_players_at_their_cap_are_out_of_the_pool_that_is_searched_again():
    asks = []
    fill(15, qbs=9, asks=asks)
    banned = set().union(*(a.banned for a in asks))
    assert banned & set(CHALK)
    for ask in asks:  # a search is never asked for a lineup the caps would refuse
        assert not {p.name for p in ask.fixed} & ask.banned


def test_the_same_candidates_in_another_order_give_the_same_builds():
    shuffled = list(LINEUPS)
    random.Random(1).shuffle(shuffled)
    assert names_of(fill(15, qbs=9)) == names_of(fill(15, qbs=9, lineups=shuffled))


def test_with_no_number_every_qb_gets_two():
    got = fill(None, qbs=7)
    assert set(qbs_of(got).values()) == {2} and len(got.picks) == got.wanted == 14


def test_more_qbs_than_builds_uses_the_best_first_builds_and_names_the_rest():
    got = fill(5, qbs=8)
    first = sorted(
        {q for q in (f"T{t:02d} QB" for t in range(8))},
        key=lambda q: min(ls.top1_key(s) for s in LINEUPS if q in {p.name for p in s.players}),
    )
    assert set(qbs_of(got)) == set(first[:5]) and len(got.picks) == 5
    note = next(n for n in got.notes if "Left out" in n)
    assert all(q in note for q in first[5:]) and "8 for 5" in note


def test_a_top_up_counts_only_the_qbs_still_without_a_build():
    first = fill(4, qbs=9)
    kept = [s.players for s in first.picks]
    got = fill(3, qbs=9, kept=kept, others=kept, total=7)
    (note,) = [n for n in got.notes if "Left out" in n]
    assert "More QBs still without a build than new GPP builds (5 for 3)" in note
    assert not set(qbs_of(got)) & set(qbs_of(first)) and len(got.picks) == 3
    # a floor takes its places first
    (note,) = [n for n in fill(5, qbs=8, rules={"exposure": "T07 QB: >= 3"}).notes if "Left out" in n]
    assert "More QBs with a stack than GPP builds (7 for 2 left after your floors)" in note


def test_the_qb_limit_is_raised_just_enough_and_says_so():
    got = fill(15, qbs=4)
    assert got.max_per_qb == 4 and sorted(qbs_of(got).values()) == [3, 4, 4, 4]
    assert "Max per QB raised from 3 to 4" in got.notes[0]
    assert fill(12, qbs=6, per_qb=2).max_per_qb == 2


def test_any_qb_and_a_qbs_own_line():
    got = fill(15, qbs=8, rules={"exposure": "any QB: 2; T02 QB: 1"})
    per_qb = qbs_of(got)
    assert per_qb["T02 QB"] == 1 and max(per_qb.values()) == 2 and len(got.picks) == 15
    # his own line beats the limit, both ways; the option beats the `any QB` line
    got = fill(15, qbs=6, rules={"exposure": "any QB: 2; T03 QB: >= 5"}, per_qb=3)
    assert qbs_of(got)["T03 QB"] == 5 and max(n for q, n in qbs_of(got).items() if q != "T03 QB") <= 3


# --- caps and floors ----------------------------------------------------------------------------------------


def test_floors_are_met_and_a_named_cap_beats_the_sixty_percent():
    got = fill(15, qbs=9, rules={"exposure": "T07 RB: >= 3; T08 TE: >= 3; T02 WR1: 4; T01 RB: 12"})
    uses = uses_of(got)
    assert len(got.picks) == 15 and uses["T07 RB"] >= 3 and uses["T08 TE"] >= 3
    assert uses["T02 WR1"] <= 4 and uses["T01 RB"] <= 12
    assert all(n <= 9 for name, n in uses.items() if name != "T01 RB")
    assert closest(got) >= 3


def test_a_floor_player_outside_the_first_candidates_is_fixed_into_the_search():
    asks = []
    fill(10, qbs=6, rules={"exposure": "T09 RB: >= 2"}, asks=asks)
    assert any("T09 RB" in {p.name for p in a.fixed} for a in asks)


def test_many_floors_share_builds():
    floors = ["T07 RB", "T08 WR1", "T09 WR1", "T10 WR1", "T06 TE"]  # 15 places in 10 builds
    got = fill(10, qbs=6, rules={"exposure": "; ".join(f"{n}: >= 3" for n in floors)})
    uses = uses_of(got)
    assert len(got.picks) == 10 and all(uses[n] >= 3 for n in floors)


def test_a_cap_under_a_floor_wins_and_the_note_says_why():
    rules = {"exposure": "T07 RB: 2; T07 RB: >= 4"}
    parsed = st.parse_rules(st.RulesText(**rules), list(BY), [])
    assert any("the cap wins" in p for p in parsed.problems)
    got = fill(15, qbs=9, rules=rules)
    assert uses_of(got)["T07 RB"] == 2 and len(got.picks) == 15
    (note,) = gpp_fill.floor_notes(parsed, uses_of(got), 15, playable=lambda n: True)
    assert "in 2 GPP builds; you asked for 4+" in note and "your own cap of 2" in note


@pytest.mark.parametrize(
    ("rules", "playable", "why"),
    [
        ({"exposure": "T07 RB: >= 3", "never": "T07 RB"}, True, "Never use"),
        ({"exposure": "T07 RB: >= 3"}, False, "he is out"),
        ({"exposure": "T07 RB: >= 30"}, True, "only 15 GPP builds"),
        ({"exposure": "T07 RB: >= 3"}, True, "no other legal lineup"),
    ],
)
def test_an_unmet_floor_gives_its_reason(rules, playable, why):
    parsed = st.parse_rules(st.RulesText(**rules), list(BY), [])
    (note,) = gpp_fill.floor_notes(parsed, Counter(), 15, playable=lambda n: playable)
    assert why in note


@pytest.mark.parametrize("scope", ["", "gpp: "])
@pytest.mark.parametrize("name", ["T07 RB", "T03 QB"])
@pytest.mark.parametrize("pooled", [True, False])
def test_never_use_beats_a_floor_on_every_route(name, scope, pooled):
    """The floor used to fix him in from the whole slate. Never use wins: not in a build, not in a search,
    even with the caps loosened, and even when the first candidates (or the pool) still hold him."""
    rules = {"exposure": f"{name}: >= 3; T08 TE: >= 2", "never": f"{scope}{name}"}
    parsed = st.parse_rules(st.RulesText(**rules), list(BY), [])
    assert any(f"{name} is on the Never use line" in p and "Never wins" in p for p in parsed.problems)
    asks = []
    pool = [p for p in POOL if p.position != "QB" or p.name < "T09"]
    got = fill(15, qbs=9, rules=rules, asks=asks, pool=[p for p in pool if pooled or p.name != name])
    assert len(got.picks) == 15 and uses_of(got)[name] == 0 and uses_of(got)["T08 TE"] >= 2
    assert asks and all(name in a.banned and name not in {p.name for p in a.fixed} for a in asks)
    (note,) = gpp_fill.floor_notes(parsed, uses_of(got), 15, playable=lambda n: True)
    assert "he is on your Never use line" in note
    # a run that has to loosen everything still never uses him
    short = fill(15, qbs=2, lineups=LINEUPS[:200], rules=rules, pool=pool)
    assert short.loosened or len(short.picks) < 15
    assert uses_of(short)[name] == 0


def test_only_a_name_sam_typed_is_ever_fixed_in_from_outside_the_pool():
    asks, asked_for = [], []

    def playable(name):
        asked_for.append(name)
        return BY.get(name)

    outside = {"T07 RB", "T09 WR1", "T10 QB", "T11 TE"}
    pool = [p for p in POOL if p.name not in outside and (p.position != "QB" or p.name < "T06")]
    inside = [s for s in LINEUPS if not outside & {p.name for p in s.players}]
    names = {p.name for p in pool} | {"T07 RB"}
    parsed = st.parse_rules(st.RulesText(exposure="T07 RB: >= 2"), list(BY), [])
    got = gpp_fill.fill(
        inside, want=12, pool=pool, rules=parsed, key=ls.top1_key, salary_cap=CAP, playable=playable,
        search=searcher([s for s in LINEUPS if {p.name for p in s.players} <= names], asks),
    )  # fmt: skip
    assert uses_of(got)["T07 RB"] >= 2 and set(asked_for) == {"T07 RB"}
    assert all({p.name for p in a.fixed} <= names for a in asks)


def test_a_player_on_always_use_over_his_typed_cap_is_said():
    parsed = st.parse_rules(st.RulesText(always="T01 RB", exposure="T01 RB: 5; T03 RB: 2"), list(BY), [])
    uses = Counter({"T01 RB": 10, "T03 RB": 3})
    assert gpp_fill.cap_notes(parsed, uses, otherwise="a lock or a Keep") == [
        "T01 RB is in 10 GPP builds, over the 5 you asked for (he is on Always use).",
        "T03 RB is in 3 GPP builds, over the 2 you asked for (a lock or a Keep).",
    ]


def test_always_use_is_in_every_build_and_has_no_cap():
    star = BY["T01 RB"]
    base = [s for s in LINEUPS if star in s.players]
    got = fill(10, qbs=6, lineups=base, always=[star])
    assert uses_of(got)["T01 RB"] == 10 == len(got.picks)


def test_kept_builds_count_toward_the_caps_the_qbs_and_the_difference():
    first = fill(15, qbs=9)
    kept = [s.players for s in first.picks[:9]]
    got = fill(6, qbs=9, kept=kept, others=kept, total=15)
    both = Counter(p.name for lu in kept for p in lu) + uses_of(got)
    assert len(got.picks) == 6 and max(both.values()) <= 9
    assert max(n for name, n in both.items() if name.endswith("QB")) <= 3
    sets = [frozenset(p.name for p in lu) for lu in kept]
    assert min(len(a - b) for a in names_of(got) for b in sets) >= 3


# --- loosening ----------------------------------------------------------------------------------------------


def variants():
    """Twelve lineups of one core that differ from each other by two players only."""
    core = [BY[n] for n in ("T00 QB", "T00 WR1", "T01 RB", "T03 RB", "T02 WR1", "T05 WR1", "T04 DST")]
    ends = [("TE", "WR2"), ("TE", "WR1")]
    out = []
    for t in range(6, 12):
        for te, wr in ends[:1]:
            out.append(scored([*core, BY[f"T{t:02d} {te}"], BY[f"T{t:02d} {wr}"]]))
    return out


def test_the_difference_is_loosened_first_then_the_cap_each_said():
    lineups = variants()
    got = fill(5, qbs=1, lineups=lineups, per_qb=5)
    text = " ".join(got.notes)
    first = text.index("must differ by went from 3 to 2")
    assert first < text.index("from 60% to 70%") < text.index("from 70% to 80%")
    assert got.difference == 2 and closest(got) == 2
    assert max(n for name, n in uses_of(got).items() if not name.endswith("QB")) <= gpp_fill.exposure_cap(
        5, 0.8
    )
    assert len(got.picks) == 4 and "Only 4 of 5" in got.notes[-1] and "T01 RB (4)" in got.notes[-1]


def test_what_sam_typed_is_never_loosened():
    got = fill(5, qbs=1, lineups=variants(), per_qb=5, rules={"build": "min unique 3"})
    assert len(got.picks) == 1 and not any("must differ by" in n for n in got.notes)
    assert "min unique 3" in got.notes[-1] and "never loosened" in got.notes[-1]
    got = fill(5, qbs=1, lineups=variants(), per_qb=5, rules={"exposure": "T02 WR1: 2"})
    assert uses_of(got)["T02 WR1"] == 2 == len(got.picks) and "T02 WR1 (2)" in got.notes[-1]


def test_a_qb_whose_only_mate_would_be_used_up_goes_first_instead_of_a_looser_cap():
    """`T05 QB` can only be stacked with the star, who is capped at 3: picked in order, he would get none."""
    star, qb = "T05 WR1", "T05 QB"
    lineups = [
        s
        for s in LINEUPS
        if qb not in {p.name for p in s.players}
        or (star in {p.name for p in s.players} and "T05 WR2" not in {p.name for p in s.players})
    ]
    # his lineups rank last, so without the restart the star's three places are gone when his turn comes
    lineups = [
        ls.replace(s, p_gpp=0.0001 + s.p_gpp / 1000) if qb in {p.name for p in s.players} else s
        for s in lineups
    ]
    got = fill(6, qbs=6, lineups=lineups, rules={"exposure": f"{star}: 3"})
    assert qbs_of(got)[qb] == 1 and len(got.picks) == 6 and not got.loosened


# --- the lines ----------------------------------------------------------------------------------------------


def test_the_spread_line_counts_the_pool_the_most_used_and_the_qbs():
    got = fill(15, qbs=9)
    line = gpp_fill.spread_line([s.players for s in got.picks], [p.name for p in POOL])
    used = len(uses_of(got))
    assert f"15 builds: {used} of {len(POOL)} pooled players used" in line
    assert "most used: " in line and "builds per QB: " in line and "T00 QB 2" in line


def test_every_pick_is_a_legal_lineup():
    for s in fill(15, qbs=9, rules={"exposure": "T07 RB: >= 3"}).picks:
        assert len({p.name for p in s.players}) == 9 and s.salary <= CAP
        assert not any(conflicts(p, [o for o in s.players if o is not p]) for p in s.players)


# --- the rules box ------------------------------------------------------------------------------------------


def test_any_qb_is_read_and_a_missing_semicolon_is_named():
    names = ["Geno Smith", "Cam Ward"]
    rules = st.parse_rules(st.RulesText(exposure="any QB: 3; Geno Smith: 4"), names, [])
    assert rules.max_per_qb == 3 and rules.caps == {"Geno Smith": 4} and not rules.problems
    assert st.parse_rules(st.RulesText(exposure="Any qb < 3"), names, []).max_per_qb == 2
    for bad in ("any QB: 0", "any QB: >= 2", "any QB"):
        rules = st.parse_rules(st.RulesText(exposure=bad), names, [])
        assert rules.max_per_qb is None and "any QB: 3" in rules.problems[0]
    rules = st.parse_rules(st.RulesText(exposure="Geno Smith: 3 Cam Ward: 3"), names, [])
    assert not rules.caps and "put a `;` between" in rules.problems[0]
