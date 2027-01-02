"""The search's per-slot bound (`_Search._best_rest`) is `_Bound.best_sum` worked out once a slot instead of
once a candidate: the same number to the last bit, so the same branches are cut and the same lineups found."""

from __future__ import annotations

import dataclasses
import itertools
import random

from dfs import late_swap_search as lss
from dfs.models import ROSTER_SLOTS

TEAMS = ("AAA", "BBB", "CCC", "DDD")
OPP = {"AAA": "BBB", "BBB": "AAA", "CCC": "DDD", "DDD": "CCC"}


def _player(name: str, position: str, rng: random.Random) -> lss.SwapPlayer:
    team = rng.choice(TEAMS)
    return lss.SwapPlayer(
        name=name,
        position=position,
        team=team,
        opp=OPP[team],
        game="@".join(sorted((team, OPP[team]))),
        salary=rng.randrange(20, 90) * 100,
        value=round(rng.uniform(0, 25), 1),
    )


def _slate(rng: random.Random) -> list[lss.SwapPlayer]:
    counts = {"QB": (1, 3), "RB": (1, 7), "WR": (2, 8), "TE": (1, 4), "DST": (1, 3)}
    return [
        _player(f"{pos}{i}", pos, rng) for pos, (lo, hi) in counts.items() for i in range(rng.randint(lo, hi))
    ]


class _Checked(lss._Search):
    """The search, comparing every bound it asks for with `best_sum` for that candidate."""

    checked = 0

    def _best_rest(self, depth, pos, used, floor):
        quick = super()._best_rest(depth, pos, used, floor)
        frozen = set(used)

        def both(i: int) -> float:
            player = self.by_position[pos][i]
            slow = self.bound.best_sum(
                self.rest_needs[depth],
                self.rest_flex[depth],
                frozen | {player.name},
                {**floor, pos: i},
                self.by_position,
            )
            value = quick(i)
            assert value == slow
            type(self).checked += 1
            return value

        return both


def _open_state(slate: list[lss.SwapPlayer], rng: random.Random) -> tuple[lss.LineupState, list]:
    fixed: dict[int, lss.SwapPlayer] = {}
    for i, slot in enumerate(ROSTER_SLOTS):
        fits = [p for p in slate if lss._fits(slot, p) and p not in fixed.values()]
        if fits and rng.random() < 0.25:
            fixed[i] = rng.choice(fits)
    open_ = [lss.OpenSlot(i, slot, None) for i, slot in enumerate(ROSTER_SLOTS) if i not in fixed]
    state = lss.LineupState(cap=rng.choice((40000, 50000, 60000)), fixed=fixed, open=open_)
    return state, [p for p in slate if p not in fixed.values()]


def test_the_bound_is_best_sum_for_every_candidate_the_search_weighs():
    rng = random.Random(7)
    _Checked.checked = 0
    for _ in range(150):
        state, candidates = _open_state(_slate(rng), rng)
        if state.open:
            _Checked(state, candidates, None, k=rng.choice((1, 4))).run()
    assert _Checked.checked > 2000


def test_the_bound_holds_when_two_players_share_a_name():
    rng = random.Random(3)
    _Checked.checked = 0
    for _ in range(40):
        slate = _slate(rng)
        slate[-1] = dataclasses.replace(slate[-1], name=slate[0].name)
        state, candidates = _open_state(slate, rng)
        if state.open:
            _Checked(state, candidates, None, k=2).run()
    assert _Checked.checked > 200


def test_the_best_lineup_is_the_one_trying_every_lineup_finds():
    rng = random.Random(11)
    found = 0
    for _ in range(12):
        slate = [p for p in _slate(rng)]
        by = {pos: [p for p in slate if p.position == pos][:4] for pos in ("QB", "RB", "WR", "TE", "DST")}
        candidates = [p for players in by.values() for p in players]
        state = lss.LineupState(
            cap=50000, fixed={}, open=[lss.OpenSlot(i, s, None) for i, s in enumerate(ROSTER_SLOTS)]
        )
        search = lss._Search(state, candidates, None)
        search.run()
        best = None
        for qb, dst in itertools.product(by["QB"], by["DST"]):
            for skill in itertools.combinations(by["RB"] + by["WR"] + by["TE"], 7):
                counts = [sum(p.position == pos for p in skill) for pos in ("RB", "WR", "TE")]
                if counts not in ([3, 3, 1], [2, 4, 1], [2, 3, 2]):
                    continue
                lineup = [qb, dst, *skill]
                if sum(p.salary for p in lineup) > 50000:
                    continue
                if any(lss.conflicts(p, [o for o in lineup if o is not p]) for p in lineup):
                    continue
                total = sum(p.value - lss._SALARY_TIEBREAK * p.salary / 100 for p in lineup)
                best = total if best is None else max(best, total)
        if best is None:
            assert search.best is None
        else:
            found += 1
            assert abs(search.best_obj - best) < 1e-6
    assert found
