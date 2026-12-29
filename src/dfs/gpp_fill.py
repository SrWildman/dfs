"""Filling the GPP builds to the number asked for (`dfs lineups suggest --gpp N`, and the new builds of
`--iterate`): which lineups are taken, in what order, and what is searched again when the caps have used up
the ones already found.

Pure: no sheet, no file. The searches and the simulator come in as one callable (`lineup_suggest.gpp_search`),
so everything here can be tested on made-up lineups.

**One build at a time.** Each pick is the best candidate (by the run's rank) that fits with everything
already on the tab:

- **quarterbacks in rounds**: every quarterback with a legal stack gets one build, then every one a second,
  before anyone gets a third; nobody goes over the limit per quarterback (`--max-per-qb`, or `any QB: 3` in
  the Max exposure line; default `MAX_PER_QB`). A quarterback's own line (`Geno: 5`) wins. When the limit
  times the quarterbacks is less than the builds wanted it is raised just enough, and a note says so. With
  more quarterbacks than builds, the ones with the best first builds are used and the rest are named;
- **player caps**: `MAX_EXPOSURE` (60%) of all the GPP builds on the tab, the first builds included; a cap in
  the rules wins, and a player on Always use has none;
- **floors** (`Brown: >= 3`): while a floor is not met the pick must hold one of those players (more than one
  when the builds left would not be enough otherwise);
- **difference**: `MIN_DIFFERENCE` players from every other build, or Sam's `min unique N`;
- **supply**: a pick is passed over when it would leave a position without enough uncapped players for the
  builds still to come (`_supply`), so a small pool is spread instead of running into a wall. When nothing
  else fits, this one gives way first.

**The caps and floors are inside the search.** When a quarterback has no candidate left that fits, he is
searched again with the players at their cap out of the pool and the floor player fixed in, and every
lineup too close to a build already taken cut off (`Ask.feasible`). So the search looks where the builds can
still come from, instead of returning forty versions of a lineup that is already used up.

**Still short: loosen, in this order, and say each step**: the difference 3 to 2 (never when Sam typed
`min unique`), then the player cap 60% to 70% to 80%. What Sam typed is never loosened. If it is still short,
the note names the players and the rules in the way.

Deterministic: candidates are ordered by the run's key with the names as the last tie-break, and the search
budget is work, not seconds (`search_clock`)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from itertools import combinations, islice
from typing import TYPE_CHECKING, Any

from dfs.late_swap_search import SwapPlayer, conflicts
from dfs.lineup_shapes import can_stack
from dfs.lineup_shapes import seat as seats_for
from dfs.models import ROSTER_SLOTS

if TYPE_CHECKING:
    from dfs.suggest_state import Rules

BUILDS_PER_QB = 2  # with no number asked for: this many builds for every quarterback with a stack
MAX_PER_QB = 3  # no quarterback in more than this many GPP builds (`--max-per-qb`, `any QB: N`)
MIN_DIFFERENCE = 3  # each build differs from every other by at least this many players
LOOSE_DIFFERENCE = 2  # ... and by this many once the run is short (never when Sam typed `min unique`)
MAX_EXPOSURE = 0.6  # no player in more than this share of the GPP builds
LOOSE_EXPOSURE = (0.7, 0.8)  # ... and these, in order, once the run is still short
FLOOR_SETS = 6  # groups of floor players tried in one build, when one at a time cannot meet the floors
RESTARTS = 3  # times the picks start over with a quarterback who was left out going first
SLOTS = len(ROSTER_SLOTS)
SKILL = ("RB", "WR", "TE")
# How many of each position every lineup holds at least; "SKILL" is the three together (the FLEX is one).
NEEDS = {"RB": 2, "WR": 3, "TE": 1, "DST": 1, "SKILL": 7}


def exposure_cap(builds: int, share: float = MAX_EXPOSURE) -> int:
    """The most builds one player may be in: about `share` of them, never less than one."""
    return max(1, round(share * builds))


def fits_together(players: Sequence[SwapPlayer], salary_cap: int) -> bool:
    """Can these players be in one lineup: a free slot for each, no rule broken, inside the salary cap?"""
    return (
        seats_for(players) is not None
        and sum(p.salary for p in players) <= salary_cap
        and not any(conflicts(p, [o for o in players if o is not p]) for p in players)
    )


Most = tuple[frozenset[str], int]  # a lineup may hold at most this many of these names


@dataclass(frozen=True)
class Ask:
    """One search: the best lineups around `fixed` players without the `banned` names, inside every one of
    `most` (the builds already taken: at most six players of one; a scarce position: `_Fill._supply`)."""

    fixed: tuple[SwapPlayer, ...]
    banned: frozenset[str]
    most: tuple[Most, ...]

    def ok(self, players: Sequence[SwapPlayer]) -> bool:
        names = frozenset(p.name for p in players)
        return not (names & self.banned) and within(names, self.most)

    def feasible(self, placed: list[SwapPlayer], rest: list[str]) -> bool:
        """The search prune: players only ever add up, so a branch over one of `most` stays over it."""
        return within({p.name for p in placed}, self.most)


def within(names: frozenset[str] | set[str], most: Iterable[Most]) -> bool:
    return all(len(names & group) <= n for group, n in most)


def apart(other: Iterable[str], minimum: int) -> Most:
    """`minimum` players different from `other` (a build's names), as a `Most`."""
    return frozenset(other), SLOTS - minimum


# ---------------------------------------------------------------------------------------------
# Limits: who may be in how many builds
# ---------------------------------------------------------------------------------------------


@dataclass
class Limits:
    """How many of the tab's `total` GPP builds one player may be in. `per_qb` is the limit for a
    quarterback with no line of his own; `free` names have no limit (on Always use, or locked)."""

    rules: Rules
    total: int
    per_qb: int
    qbs: frozenset[str]  # every quarterback's name (their limit is per quarterback, not the 60%)
    free: frozenset[str] = frozenset()
    share: float = MAX_EXPOSURE

    def cap(self, name: str) -> int | None:
        if name in self.free or name in self.rules.more:
            return None
        if name in self.rules.caps:
            return self.rules.caps[name]
        default = self.per_qb if name in self.qbs else exposure_cap(self.total, self.share)
        return max(default, self.rules.floors.get(name, 0))  # a typed floor beats a default cap

    def full(self, name: str, uses: Counter) -> bool:
        cap = self.cap(name)
        return cap is not None and uses[name] >= cap


def raise_per_qb(limits: Limits, qbs: Iterable[str], uses: Counter, want: int) -> str | None:
    """Raise `limits.per_qb` just enough that `qbs` can hold `want` more builds; the line that says so, or
    None when it already was enough (or only the quarterbacks' own lines are in the way)."""
    qbs = list(qbs)

    def room() -> int:
        caps = {q: limits.cap(q) for q in qbs}
        return sum(want if cap is None else max(0, cap - uses[q]) for q, cap in caps.items())

    def bound_by_default(q: str) -> bool:
        return limits.cap(q) is not None and q not in limits.rules.caps

    before = limits.per_qb
    open_qbs = [q for q in qbs if bound_by_default(q)]
    while open_qbs and room() < want and limits.per_qb < limits.total:
        limits.per_qb += 1
    if limits.per_qb == before:
        return None
    return (
        f"Max per QB raised from {before} to {limits.per_qb}: {len(qbs)} QB{'s' if len(qbs) != 1 else ''} at "
        f"{before} each cannot fill {limits.total} GPP builds."
    )


def floor_reason(name: str, rules: Rules, total: int, *, playable: bool, reach: int | None = None) -> str:
    """Why `name` is in fewer builds than his `>= N` asks for."""
    floor = rules.floors[name]
    if name in rules.never_for("gpp"):
        return "he is on your Never use line"
    if not playable:
        return "he is out, his game has started or he has no projection"
    cap = rules.caps.get(name)
    if cap is not None and cap < floor:
        return f"your own cap of {cap} on him wins"
    if floor > total:
        return f"there are only {total} GPP builds"
    if reach is not None and reach < floor:
        return f"the builds you kept leave room for him in only {reach}"
    return "no other legal lineup with him fits your rules, the caps and the difference between builds"


def floor_notes(
    rules: Rules,
    uses: Counter,
    total: int,
    *,
    playable: Callable[[str], bool],
    reach: Callable[[str], int] | None = None,
) -> list[str]:
    """One line for every `>= N` that was not met, with the reason. `reach` (a rerun) is how many builds a
    player could have been in: the ones he was kept in and the ones that were searched."""
    return [
        f"{name} is in {uses[name]} GPP build{'' if uses[name] == 1 else 's'}; you asked for {floor}+: "
        + floor_reason(name, rules, total, playable=playable(name), reach=reach and reach(name))
        + "."
        for name, floor in sorted(rules.floors.items())
        if uses[name] < floor
    ]


def cap_notes(rules: Rules, uses: Counter, *, otherwise: str) -> list[str]:
    """One line for every typed cap the GPP builds are over: he is on Always use, or `otherwise`."""
    always = rules.always_for("gpp")
    return [
        f"{name} is in {uses[name]} GPP builds, over the {cap} you asked for "
        f"({'he is on Always use' if name in always else otherwise})."
        for name, cap in sorted(rules.caps.items())
        if uses[name] > cap
    ]


def spread_line(
    lineups: Sequence[Sequence[SwapPlayer]], pooled: Iterable[str], *, wanted: int | None = None
) -> str:
    """The last line of a run: how much of the pool the GPP builds use, who is in the most of them and how
    many builds each quarterback has."""
    uses = Counter(p.name for lu in lineups for p in lu)
    qbs = Counter(p.name for lu in lineups for p in lu if p.position == "QB")
    pool = set(pooled)
    top = sorted(((n, c) for n, c in uses.items() if n not in qbs), key=lambda nc: (-nc[1], nc[0]))[:5]
    per_qb = sorted(qbs.items(), key=lambda nc: (-nc[1], nc[0]))
    count = f"{len(lineups)}" + (f" of {wanted}" if wanted is not None and wanted != len(lineups) else "")
    return (
        f"GPP spread, {count} build{'' if len(lineups) == 1 else 's'}: {len(pool & set(uses))} of "
        f"{len(pool)} pooled players used; most used: {', '.join(f'{n} {c}' for n, c in top)}; "
        f"builds per QB: {', '.join(f'{n} {c}' for n, c in per_qb)}."
    )


# ---------------------------------------------------------------------------------------------
# The fill
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Level:
    """How strict the picks are: the players two builds must differ by and the default player cap."""

    difference: int
    share: float


def levels(min_unique: int | None) -> list[Level]:
    """The first is the rule; the others are the loosening steps, in order."""
    if min_unique is not None:  # Sam's own difference is never loosened
        return [Level(min_unique, s) for s in (MAX_EXPOSURE, *LOOSE_EXPOSURE)]
    return [
        Level(MIN_DIFFERENCE, MAX_EXPOSURE),
        *(Level(LOOSE_DIFFERENCE, s) for s in (MAX_EXPOSURE, *LOOSE_EXPOSURE)),
    ]


@dataclass
class Filled:
    picks: list[Any] = field(default_factory=list)  # `lineup_suggest.Scored`, in the order picked
    notes: list[str] = field(default_factory=list)
    wanted: int = 0
    max_per_qb: int = MAX_PER_QB
    difference: int = MIN_DIFFERENCE  # the loosest difference used
    share: float = MAX_EXPOSURE  # the loosest player cap used
    loosened: dict[int, Level] = field(default_factory=dict)  # pick index -> the level that let it in


def fill(
    base: Sequence[Any],
    *,
    want: int | None,
    pool: Sequence[SwapPlayer],
    rules: Rules,
    key: Callable[[Any], Any],
    search: Callable[[list[Ask]], list[Any]],
    salary_cap: int,
    always: Sequence[SwapPlayer] = (),
    others: Sequence[Sequence[SwapPlayer]] = (),
    kept: Sequence[Sequence[SwapPlayer]] = (),
    total: int | None = None,
    per_qb: int | None = None,
    playable: Callable[[str], SwapPlayer | None] | None = None,
    out_of_time: Callable[[], bool] = lambda: False,
) -> Filled:
    """`want` new GPP builds (None: `BUILDS_PER_QB` for every quarterback with a stack), starting from the
    candidates of the first search (`base`: anything with `.players`), best first by `key`.

    `pool` is who may be used (Never use already out, Always use in), `always` who every build holds, `kept`
    the GPP builds already on the tab (they count toward every cap, floor and quarterback) and `others` every
    build a new one must differ from. `total` is how many GPP builds the tab will hold (default: `kept` and
    `want`). `per_qb` beats the rules' `any QB: N`. `playable` finds a player by name when he can still be
    used (a floor player outside the pool is Sam's own ask, as on Always use). `search` runs the asks and
    returns their lineups scored."""
    run = _Fill(
        base=base,
        pool=list(pool),
        rules=rules,
        key=key,
        search=search,
        salary_cap=salary_cap,
        always=tuple(always),
        others=[frozenset(p.name for p in lu) for lu in others],
        kept=[tuple(lu) for lu in kept],
        playable=playable or {p.name: p for p in pool}.get,
        out_of_time=out_of_time,
    )
    return run.run(want, total, per_qb if per_qb is not None else rules.max_per_qb or MAX_PER_QB)


class _Fill:
    def __init__(
        self, *, base, pool, rules, key, search, salary_cap, always, others, kept, playable, out_of_time
    ):  # noqa: ANN001
        self.pool, self.rules, self.key, self.search = pool, rules, key, search
        self.salary_cap, self.always, self.others = salary_cap, always, others
        self.kept, self.playable, self.out_of_time = kept, playable, out_of_time
        self.always_names = frozenset(p.name for p in always)
        self.by_qb: dict[str, dict[tuple[str, ...], Any]] = {}
        self.ranks: dict[tuple[str, ...], tuple] = {}
        self.names: dict[tuple[str, ...], frozenset[str]] = {}
        self.asked: set[tuple] = set()
        self.qb_player = {p.name: p for p in pool if p.position == "QB"}
        self.notes: list[str] = []
        self.priority: list[str] = []
        self.left_out: set[str] = set()
        self.add(base)

    # --- candidates -------------------------------------------------------------------------------------

    def add(self, scored: Iterable[Any]) -> None:
        for s in scored:
            qb = next((p for p in s.players if p.position == "QB"), None)
            if qb is None:
                continue
            names = tuple(sorted(p.name for p in s.players))
            if names in self.ranks:
                continue
            k = self.key(s)
            wanted = -sum(1 for n in names if n in self.rules.more)  # `more Name`: preferred
            self.ranks[names] = (wanted, *(k if isinstance(k, tuple) else (k,)), names)
            self.names[names] = frozenset(names)
            self.by_qb.setdefault(qb.name, {})[names] = s
            self.qb_player.setdefault(qb.name, qb)

    def first(self, qb: str) -> tuple:
        """How good the quarterback's best candidate is (none: last)."""
        ranks = [self.ranks[n] for n in self.by_qb.get(qb, {})]
        return (0, min(ranks)) if ranks else (1, (qb,))

    # --- the state of one attempt -----------------------------------------------------------------------

    def reset(self) -> None:
        self.picks: list[Any] = []
        self.loosened: dict[int, Level] = {}
        self.taken: list[frozenset[str]] = list(self.others)
        self.uses: Counter = Counter(p.name for lu in self.kept for p in lu)

    @property
    def left(self) -> int:
        return self.want - len(self.picks)

    def set_level(self, level: Level) -> None:
        self.level = level
        self.limits.share = level.share
        self.apart_by = level.difference
        if self.rules.min_unique is None:  # players on Always use leave fewer slots to differ in
            self.apart_by = max(1, min(level.difference, SLOTS - len(self.always)))

    def _supply(self) -> list[Most]:
        """For each scarce position: how many of its critical players the next pick may use before the builds
        after it cannot all be filled. A player counts as often as his cap still allows, at most once a
        build; the ones whose cap binds before the builds run out are the critical ones. A position that
        cannot be filled as it is gives no rule (the loosening deals with it)."""
        after = self.left - 1
        out: list[Most] = []
        if after <= 0:
            return out
        room = {}
        for p in self.pool:
            cap = self.limits.cap(p.name)
            room[p.name] = after + 1 if cap is None else max(0, cap - self.uses[p.name])
        for position, need in NEEDS.items():
            mine = [p.name for p in self.pool if p.position == position or position == "SKILL"
                    and p.position in SKILL]  # fmt: skip
            spare = sum(min(room[n], after) for n in mine) - need * after
            critical = frozenset(n for n in mine if room[n] <= after)
            if spare >= 0 and len(critical) and spare < SLOTS:
                out.append((critical, spare))
        return out

    def refresh(self) -> None:
        """What the next pick must fit with: who is at his cap, and how much of what it may hold."""
        self.full = frozenset(n for n in self.uses if self.limits.full(n, self.uses)) | self.zero
        self.most: tuple[Most, ...] = (
            *(apart(names, self.apart_by) for names in self.taken),
            *(self._supply() if self.spread else ()),
        )

    def fits(self, names: frozenset[str]) -> bool:
        return not (names & self.full) and within(names, self.most)

    def ask(self, qb: str, floors: tuple[str, ...]) -> Ask | None:
        fixed = list(self.always)
        for p in (self.qb_player.get(qb), *(self.playable(n) for n in floors)):
            if p is None:
                return None
            if p.name not in {x.name for x in fixed}:
                fixed.append(p)
        if not fits_together(fixed, self.salary_cap) or {p.name for p in fixed} & self.full:
            return None
        return Ask(fixed=tuple(fixed), banned=self.full, most=self.most)

    def look(self, qbs: Iterable[str], floors: tuple[str, ...], state: object) -> bool:
        """Search again for `qbs` with `floors` fixed in, once for each `state`. True when it searched. A
        quarterback who still has nothing that fits is done for this level: the limits only get tighter."""
        qbs = [q for q in qbs if (q, floors) not in self.dead]
        looked, asks = [], []
        for qb in qbs:
            mark = (qb, floors, state)
            if mark in self.asked or self.out_of_time():
                continue
            self.asked.add(mark)
            looked.append(qb)
            if (a := self.ask(qb, floors)) is not None:
                asks.append(a)
        if asks:
            self.add(self.search(asks))
        self.dead.update((qb, floors) for qb in looked if self.best([qb], floors) is None)
        return bool(asks)

    # --- one pick ---------------------------------------------------------------------------------------

    def deficits(self) -> dict[str, int]:
        """Floors not met yet (quarterbacks aside: those are handled by who goes next)."""
        out = {}
        for name, floor in self.rules.floors.items():
            if name in self.always_names or name in self.hopeless or name in self.limits.qbs:
                continue
            if name in self.never:  # Never use wins over a floor (the note says so)
                continue
            cap = self.limits.cap(name)
            target = floor if cap is None else min(floor, cap)
            if target > self.uses[name]:
                out[name] = target - self.uses[name]
        return out

    def floor_sets(self) -> list[tuple[str, ...]]:
        """Which floor players the next build must hold, the sets to try in order; the last is nobody. One
        at a time, unless the builds left are too few for that."""
        short = {n: min(d, self.left) for n, d in self.deficits().items()}
        if not short:
            return [()]
        order = sorted(short, key=lambda n: (-short[n], n))
        size = max(-(-sum(short.values()) // self.left), sum(1 for n in order if short[n] >= self.left))
        together = islice(combinations(order, size), FLOOR_SETS) if size > 1 else ()
        sets = [tuple(sorted(names)) for names in together]
        return list(dict.fromkeys([*sets, *((n,) for n in order), ()]))

    def needs(self, qb: str) -> int:
        """Builds this quarterback still has to get: his first, and his own floor."""
        if qb in self.given_up:
            return 0
        cap = self.limits.cap(qb)
        need = max(1, self.rules.floors.get(qb, 0))
        return max(0, (need if cap is None else min(need, cap)) - self.uses[qb])

    def tiers(self) -> list[list[str]]:
        """The quarterbacks who may have the next build, in groups: fewest builds first."""
        open_ = [q for q in self.qbs if not self.limits.full(q, self.uses)]
        owed = [q for q in open_ if self.needs(q)]
        first = [q for q in self.priority if q in owed and not self.uses[q]]
        if sum(self.needs(q) for q in owed) >= self.left:  # the builds left are all spoken for
            open_ = owed
        counts = sorted({self.uses[q] for q in open_})
        return ([first] if first else []) + [[q for q in open_ if self.uses[q] == c] for c in counts]

    def best(self, qbs: Sequence[str], floors: tuple[str, ...]) -> Any | None:
        must = frozenset(floors)
        found = [
            (self.ranks[names], s)
            for qb in qbs
            for names, s in self.by_qb.get(qb, {}).items()
            if must <= self.names[names] and self.fits(self.names[names])
        ]
        return min(found, key=lambda rs: rs[0])[1] if found else None

    def pick(self) -> bool:
        """Take the next build; False when nothing fits at this level."""
        self.refresh()
        for floors in self.floor_sets():
            for tier in self.tiers():
                if floors:  # the first search hardly saw him: look for every quarterback with him once
                    self.look(tier, floors, "floor")
                dry = [q for q in tier if self.best([q], floors) is None]
                self.look(dry, floors, self.full)
                chosen = self.best(tier, floors)
                if chosen is None and self.look(dry, floors, (self.full, len(self.taken), self.level)):
                    chosen = self.best(tier, floors)
                if chosen is not None:
                    self.take(chosen)
                    return True
            if len(floors) == 1:
                self.hopeless.add(floors[0])  # nobody can host him any more: stop asking at this level
        return False

    def take(self, chosen: Any) -> None:
        if self.level != self.levels[0]:
            self.loosened[len(self.picks)] = self.level
        self.picks.append(chosen)
        names = frozenset(p.name for p in chosen.players)
        self.taken.append(names)
        self.uses.update(names)

    # --- the run ----------------------------------------------------------------------------------------

    def fill_level(self, level: Level) -> None:
        self.set_level(level)
        self.hopeless: set[str] = set()
        self.dead: set[tuple] = set()
        self.spread = True  # the supply rule: a preference, dropped when it is all that stands in the way
        while self.left > 0:
            if self.pick():
                continue
            if not self.spread or not self._supply():
                break
            self.spread, self.hopeless, self.dead = False, set(), set()

    def owed(self) -> list[str]:
        return [q for q in self.qbs if not self.uses[q] and self.needs(q)]

    def quarterbacks(self, want: int | None) -> int:
        """Settle who the quarterbacks are and how many builds that makes; say who is left out and why."""
        always_qb = [p.name for p in self.always if p.position == "QB"]
        mine = [p.name for p in self.pool if p.position == "QB" and (not always_qb or p.name in always_qb)]
        for name in self.rules.floors:  # a floor on a quarterback outside the pool is Sam's own ask
            p = self.playable(name)
            if p is not None and p.position == "QB" and name not in mine and not always_qb:
                mine.append(name)
                self.qb_player[name] = p
                self.pool.append(p)
        mine = [q for q in mine if q not in self.rules.never_for("gpp")]
        self.limits.qbs = frozenset(mine)
        self.limits.per_qb = max(self.limits.per_qb, 1)
        capped = [q for q in mine if self.limits.cap(q) == 0]
        self.set_level(self.levels[0])
        stacks = [q for q in mine if q not in capped and can_stack(self.qb_player[q], self.pool)]
        self.qbs, self.want = stacks, want or 0
        self.refresh()
        self.look([q for q in stacks if q not in self.by_qb], (), "first")
        found = [q for q in stacks if q in self.by_qb]
        alone = sorted(q for q in mine if q not in stacks and q not in capped)
        if alone and found:
            self.notes.append(
                f"No GPP build for {', '.join(alone)}: no stack (no RB, WR or TE of his is in your pool)."
            )
        none = sorted(q for q in stacks if q not in found)
        if none and found:
            self.notes.append(
                f"No GPP build for {', '.join(none)}: no lineup with a stack of his fits the salary cap and "
                "your rules."
            )
        self.qbs = sorted(found, key=self.first)
        return BUILDS_PER_QB * len(self.qbs) if want is None else want

    def drop_extra_qbs(self) -> None:
        """More quarterbacks than builds: keep the best first builds (and any typed floor), name the rest."""
        out = []
        waiting = [q for q in self.qbs if not self.uses[q] and not self.rules.floors.get(q)]
        places = self.want - sum(self.needs(q) for q in self.qbs if q not in waiting)
        while sum(self.needs(q) for q in self.qbs) > self.want:
            loose = [q for q in self.qbs if not self.uses[q] and not self.rules.floors.get(q)]
            if not loose:
                break
            out.append(loose[-1])
            self.qbs = [q for q in self.qbs if q != loose[-1]]
        if out:
            self.left_out = set(out)
            what = "More QBs with a stack than GPP builds"
            if any(self.uses[q] for q in self.limits.qbs):  # a top-up: some have a build on the tab already
                what = "More QBs still without a build than new GPP builds"
            after = " left after your floors" if places < self.want else ""
            self.notes.append(
                f"{what} ({len(waiting)} for {max(places, 0)}{after}): the best first builds were used. Left "
                f"out: {', '.join(reversed(out))}."
            )

    def run(self, want: int | None, total: int | None, per_qb: int) -> Filled:
        self.levels = levels(self.rules.min_unique)
        # Nobody here is in a new build, whatever else asks for him: every search bans them and `fits` refuses
        # them (a player on Always use, or locked, is Sam's own exception).
        self.never = frozenset(self.rules.never_for("gpp")) - self.always_names
        self.zero = self.never | (
            frozenset(n for n, cap in self.rules.caps.items() if cap == 0) - self.always_names
        )
        self.pool = [p for p in self.pool if p.name not in self.never]
        self.given_up: set[str] = set()
        self.want = want or 0
        self.limits = Limits(self.rules, total or 1, per_qb, frozenset(self.qb_player), self.always_names)
        self.reset()
        self.hopeless, self.dead, self.spread = set(), set(), True
        self.want = self.quarterbacks(want)
        self.limits.total = total if total is not None else len(self.kept) + self.want
        self.set_level(self.levels[0])
        out = Filled(wanted=self.want)
        if not self.qbs or self.want <= 0:
            out.notes = self.notes
            return out
        self.drop_extra_qbs()
        if (line := raise_per_qb(self.limits, self.qbs, self.uses, self.want)) is not None:
            self.notes.append(line)
        self.strict()
        for level in self.levels[1:]:
            if self.left <= 0:
                break
            before = len(self.picks)
            self.fill_level(level)
            self.say_loosened(level, len(self.picks) - before, before)
        if self.left > 0 and (stuck := self.owed()):  # their places go to the others
            self.given_up = set(stuck)
            for level in self.levels:
                if self.left > 0:
                    self.fill_level(level)
        missing = sorted(q for q in self.qbs if not self.uses[q])
        if missing:
            self.notes.append(
                f"No GPP build for {', '.join(missing)}: every legal lineup of his is too close to another "
                "build or needs a player at his cap."
            )
        if self.left > 0:
            self.notes.append(self.blocked())
        used = list(self.loosened.values())
        out.picks, out.loosened, out.notes = self.picks, self.loosened, self.notes
        out.max_per_qb = self.limits.per_qb
        out.difference = min([lv.difference for lv in used], default=self.levels[0].difference)
        out.share = max([lv.share for lv in used], default=MAX_EXPOSURE)
        return out

    def strict(self) -> None:
        """The picks at the rule itself. When a quarterback ends up with nothing because the others used up
        his teammates' caps, start over with him first, before anything is loosened."""
        self.fill_level(self.levels[0])
        for _ in range(RESTARTS):
            stuck = self.owed()
            if not stuck or self.left <= 0 or self.out_of_time():
                return
            before = (self.picks, self.taken, self.uses, self.loosened, self.priority)
            self.priority = list(dict.fromkeys([*stuck, *self.priority]))
            self.reset()
            self.fill_level(self.levels[0])
            if len(self.owed()) >= len(stuck):
                self.picks, self.taken, self.uses, self.loosened, self.priority = before
                return

    def say_loosened(self, level: Level, added: int, had: int) -> None:
        previous = self.levels[self.levels.index(level) - 1]
        if level.difference != previous.difference:
            what = (
                f"the players two builds must differ by went from {previous.difference} to {level.difference}"
            )
        else:
            what = (
                f"the player cap went from {previous.share:.0%} to {level.share:.0%} of the builds (at most "
                f"{exposure_cap(self.limits.total, level.share)} of {self.limits.total})"
            )
        self.notes.append(
            f"Short at {had} of {self.want} new GPP builds, so {what}: "
            + (f"{added} more build{'' if added == 1 else 's'}." if added else "no more builds.")
        )

    def blocked(self) -> str:
        """The line for a run that is still short: who and what is in the way."""
        why = []
        at_cap = sorted(
            (n for n in self.uses if n not in self.limits.qbs and self.limits.full(n, self.uses)),
            key=lambda n: (-self.uses[n], n),
        )
        if at_cap:
            why.append("at their cap: " + ", ".join(f"{n} ({self.uses[n]})" for n in at_cap[:8]))
        qbs = [q for q in self.qbs if self.limits.full(q, self.uses)]
        if qbs:
            why.append("QBs at their limit: " + ", ".join(f"{q} ({self.uses[q]})" for q in qbs))
        banned = self.zero | self.rules.never_for("gpp")
        for position, need in NEEDS.items():
            have = sum(
                1
                for p in self.pool
                if (p.position == position or (position == "SKILL" and p.position in SKILL))
                and p.name not in banned
            )
            if position != "SKILL" and have <= need:
                why.append(f"only {have} {position}{'' if have == 1 else 's'} in the pool")
        typed = []
        if self.rules.min_unique is not None:
            typed.append(f"min unique {self.rules.min_unique}")
        if self.rules.max_per_game is not None:
            typed.append(f"max from one game {self.rules.max_per_game}")
        if self.rules.stacks:
            typed.append("your stack rules")
        if self.always:
            typed.append("Always use " + ", ".join(p.name for p in self.always))
        if never := sorted(self.rules.never_for("gpp")):
            typed.append("Never use " + ", ".join(never))
        if typed:
            why.append("your rules (never loosened): " + ", ".join(typed))
        if self.out_of_time():
            why.append("the search budget ran out (raise it with `--seconds`)")
        if not why:
            why.append(
                f"every legal lineup left is within {self.apart_by - 1} player"
                f"{'' if self.apart_by == 2 else 's'} of another build"
            )
        return (
            f"Only {len(self.picks)} of {self.want} new GPP builds: no other legal lineup fits, with "
            f"{self.apart_by}+ players different and no player over {self.limits.share:.0%}. In the way: "
            + "; ".join(why)
            + ". More players in the pool is what helps."
        )
