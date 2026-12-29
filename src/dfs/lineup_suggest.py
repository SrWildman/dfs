"""Suggested lineups: complete DraftKings builds from Sam's own pool, scored by the lineup simulator.

`dfs lineups suggest` writes them to the `Suggested` tab (`sheet_suggested.py`); nothing here touches a
sheet. Sam's own lineups are never overwritten: he copies a build into an empty Lineups block himself
(Lineup Tools > Copy builds to Lineups).

**Candidates.** The players in his pool (`Cash` and `Both` for cash builds, `GPP` and `Both` for GPP
builds) plus EVERY defense on the slate, pooled or not (Sam, 2026-10-17: the DST is the cheapest slot to
get wrong and the least worth hand-picking), nobody listed OUT or IR, nobody whose game has started
(`late_swap_search.swap_pool`), ranked by the projection (`CalPts`, `ProjPts` where CalPts is blank). The
rules are late swap's: the salary cap, the roster slots (FLEX takes an RB, WR or TE), no DST against his own
QB and at most one RB per game.

**Cash builds** (default 1: the Default; blueprint Phase A). The best `CASH_TOP_K` lineups by projection (the
branch-and-bound of `late_swap_search`, `top_lineups`) are searched, and the builds are the best by projection
(`cash_key`: then the cheaper lineup, then the names), each differing from the builds before it by at least
`MIN_DIFFERENCE` players. Only the chosen builds are simulated. `cash_core.py` reads the same top lineups for
the Default's core (players in 70%+ of the lineups within 1.5 points) and its open spots. No Cash % ranks or
is
shown per build: twenty cash builds a week differ by half a point in projection and by 18 in results, and no
pre-lock number picked between them (blueprint finding 6).

**GPP builds** (exactly `--gpp N` of them, under the whole rules box; without a number `BUILDS_PER_QB` = 2 for
every QB with a stack; any pool player may be used, but never a lineup of only Cash-marked ones). Which
candidates are taken, the caps and floors, and what is searched again when the caps have used the first
candidates up: `gpp_fill.py` (`gpp_search` is the search it calls). Every candidate holds
a stack: the QB and one to three of his teammates at any skill position (RB, WR or TE, in any mix), with or
without a bring-back (Sam, 2026-10-18: the bring-back is not forced, the simulator decides). The candidates
come from several soft shapes (`lineup_shapes.py`): the stack with a bring-back, the naked stack, a stack that
holds a RB, a game stack, a stack with a RB and his own DST and a contrarian stack, each searched exactly
for every QB that can reach it. A branch-and-bound that cannot see a stack would spend its whole budget on
lineups without one, so each QB is searched on his own, cutting every branch that can no longer reach the
shape.
Candidates are ranked by `--rank`: `top1` (the default) by their `Top 1%`, the simulator's chance of reaching
the large-field top-1% line, the field's average score plus 63 points (with `--fixed-lines` the old fixed GPP
target); `share` by their Top 1% share (`Scored.gpp_value`: that chance divided by 1 + the identical entries
expected, `sim/dups.py`). Sam, 2026-10-18: the share is not the default until he has seen it retro-tested
on his own weeks. A build's title names its shape, its make-up and
the copies expected ("DET stack QB+WR+TE + ARI bring-back  ·  ~0.3 dupes").

**Order.** The builds are listed Cash first, then GPP; inside each by quarterback (name, A to Z), then the
highest `CalPts` total first (`display_key`), and numbered 1..n down that list (`number_builds`). Which
lineups are chosen is decided by the odds above; the order only changes how they are shown.

**FLEX** is always the player with the latest kickoff among the position that has one more player than its
own slots (`flex_order`; Sam's rule), so a build is ready to enter as it stands.

**Deterministic**: the search has no randomness and the simulator runs a fixed number of draws with a fixed
seed (`sim_inputs.N_SIMS`, `SEED`), so the same pool and the same data give the same builds. Probabilities
are counts of draws, so many lineups TIE exactly (on a quiet slate most GPP lineups reach the target in 0-5 of
1,500 draws); every ordering therefore ends in a canonical tie-break (`lineup_key`, the sorted names) and
compares probabilities at a fixed precision (`PROB_DECIMALS`), never on the last bits of a float. The choice
among tied lineups can then not depend on iteration order or on how the machine rounded a sum."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime

import pandas as pd

from dfs import build_exact, cash_pairs, chalk_watch, gpp_fill, small_slate
from dfs import cash_core as cash_core_mod
from dfs import lineup_shapes as shapes_mod
from dfs import search_clock as clock
from dfs import suggest_state as st
from dfs.build_exact import LeafRules, described, rules_of, top_lineups  # the search, by the solver in use
from dfs.flex_order import BASE_SLOTS
from dfs.gpp_fill import BUILDS_PER_QB, MIN_DIFFERENCE, exposure_cap  # noqa: F401 - re-exported
from dfs.kickoff import parse_kickoff
from dfs.late_swap_search import (
    LineupState,
    OpenSlot,
    SwapPlayer,
    swap_pool,
)
from dfs.lineup_shapes import can_stack, is_stacked  # noqa: F401 - re-exported: callers and tests use both
from dfs.models import ROSTER_SLOTS
from dfs.sim import dups
from dfs.sim.field import CASH_FROM_CASHOWN, FieldModel
from dfs.sim.simulate import PlayerSpec
from dfs.sim_inputs import N_SIMS, SEED, cash_field_source, lineup_from_names, slate_field

DEFAULT_CASH_BUILDS = 1  # one Default cash lineup, its core and open spots (blueprint Phase A)
CASH_TOP_K = 300  # the best cash lineups by projection the cash search returns (`cash_core` reads them)
PER_QB = 80  # stacked lineups kept per quarterback while building the GPP candidates
TIME_LIMIT_SECONDS = 120.0  # the whole search, cash and GPP together (a real slate needs 53-152 s)
CASH_SHARE_OF_TIME = 0.4  # the cash search may use this share of it; GPP gets the rest
GPP_SHAPES = shapes_mod.SHAPES  # the shapes the GPP candidates are drawn from (lineup_shapes.py)
RANKS = ("top1", "share")  # `--rank`: what orders the GPP candidates (see `rank_key`)
DEFAULT_RANK = "top1"  # the share becomes the default only after Sam has seen it retro-tested on his weeks
# GPP candidate searches, in the order they run: (shape, lineups kept per quarterback, time weight). The
# stack with a bring-back goes first and has the biggest share; each shape's time box is its weight's share of
# what is left when it starts (so time a shape does not use rolls forward to the next).
GPP_PLAN = (
    (shapes_mod.STACK, 40, 6.0),
    (shapes_mod.NAKED, 20, 2.0),
    (shapes_mod.RB_STACK, 20, 1.5),
    (shapes_mod.GAME, 10, 1.0),
    (shapes_mod.RB_DST, 10, 1.0),
    (shapes_mod.CONTRARIAN, 10, 0.5),
)

# The searches that fill the count (`gpp_fill.py`): half the lineups per quarterback of the first search, and
# their own search budget (a small part of it is needed on a real slate: see docs/CALCULATIONS.md).
FILL_PLAN = tuple((shape, max(4, per_qb // 2), weight) for shape, per_qb, weight in GPP_PLAN)
FILL_SECONDS = 120.0
FILL_SEARCH_SECONDS = 10.0  # one of them that visits more than this is cut short (it keeps what it found)

CASH_TAGS = frozenset({"Cash", "Both"})
GPP_TAGS = frozenset({"Cash", "GPP", "Both"})  # a GPP build may use anyone in the pool, whatever the mark
GPP_MARKS = frozenset({"GPP", "Both"})  # the pool marks that count as "GPP" for the rule below
GPP_MIN_NOT_CASH_ONLY = 1  # ...but not a lineup of nothing but Cash-marked players (small-field contests)


@dataclass(frozen=True)
class Build:
    """One suggested lineup: nine players in `ROSTER_SLOTS` order, what they cost and project, the simulator's
    odds, and (for a GPP build) the stack that names it."""

    number: int
    kind: str  # "cash" or "gpp"
    title: str
    players: tuple[SwapPlayer, ...]
    salary: int
    projection: float
    p_cash: float
    p_gpp: float
    typical: float  # the simulated median score
    big_night: float  # the simulated 90th percentile
    stack: str = ""  # a GPP build's shape name ("DET game stack")
    shapes: tuple[str, ...] = ()  # every shape the lineup matches (lineup_shapes.SHAPES)
    own_sum: float | None = None  # the nine players' ownership added up (1.16 = 116%); None: no ownership yet
    own_product: float | None = None  # ... and multiplied: the uniqueness measure (sim/dups.py)
    e_dups: float | None = (
        None  # expected identical entries: GPP builds in a `entries`-entry GPP, cash builds in a double-up
    )
    entries: int = 0  # the contest size e_dups assumes
    objective: float | None = None  # a GPP build's Top 1% share: p_gpp / (1 + e_dups); None without ownership
    # The iterate rerun's state (`lineup_iterate`; blank on a plain run): what Sam decided, what he locked,
    # which players he typed in himself, why the build is what it is and where it came from.
    decision: str = ""  # "Keep", "Rebuild" or "" (blank: Rebuild); the bar's decision cell
    locked: tuple[str, ...] = ()  # names that stay in this build (the lock column's ticks)
    yours: tuple[str, ...] = ()  # locked names Sam typed in over another player ("your pick")
    note: str = ""  # the one-line "what changed" under the build
    problem: bool = False  # the note is a refusal (an invalid edit), shown in red
    origin: str = "new"  # "kept", "rebuilt" or "new"


@dataclass
class SuggestReport:
    """What a run produced and what it could not: shown in the terminal and as the tab's status line."""

    builds: list[Build] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    seconds: float = 0.0
    candidates: dict[str, int] = field(default_factory=dict)  # "cash" / "gpp" -> players considered
    complete: bool = True  # False when the time limit cut a search short
    phases: dict[str, float] = field(default_factory=dict)  # phase -> seconds, in the order they ran
    rank: str = DEFAULT_RANK  # what ordered the GPP candidates ("top1" or "share")
    # The Default cash lineup, its core and its open spots (`cash_core.py`; None without a cash search)
    cash_core: cash_core_mod.CashCore | None = None
    # the cheap same-team pair the Default holds (flagged) or avoided (a note) (`cash_pairs`)
    cheap_pair: cash_pairs.CheapPair | None = None
    spread: str = ""  # the run's last line: how the GPP builds spread over the pool (`gpp_fill.spread_line`)
    cash_band: str = ""  # the Default's band ("lean: cash builds have cashed 14 of 25"); never a percentage
    # The iterate state shown on the tab (`sheet_suggested`): which round this is, the typed rules box (label
    # -> text, carried from the tab) and the one-line history of every round.
    round: int = 0
    rules: dict[str, str] = field(default_factory=dict)
    history: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------------------------
# Candidates and rules
# ---------------------------------------------------------------------------------------------


def _all_open_state(cap: int) -> LineupState:
    return LineupState(
        cap=cap, fixed={}, open=[OpenSlot(i, slot, None) for i, slot in enumerate(ROSTER_SLOTS)]
    )


def slate_dsts(edge: pd.DataFrame) -> set[str]:
    """Every defense on the slate (the names of EdgeRaw's DST rows), pooled or not."""
    if "Position" not in edge.columns:
        return set()
    return {str(name) for name in edge.loc[edge["Position"] == "DST", "Name"]}


def pool_for(
    edge: pd.DataFrame,
    tags: dict[str, str],
    wanted: frozenset[str],
    *,
    now: datetime,
    metric: str,
    any_dst: bool = False,
) -> list[SwapPlayer]:
    """The pool players tagged with one of `wanted` who can still be used: not OUT or IR, game not started.
    With `any_dst`, every defense on the slate too (Sam, 2026-10-17: any DST, pooled or not)."""
    names = {name for name, tag in tags.items() if tag in wanted}
    if any_dst and tags:  # an empty pool stays empty: there is nothing to build around
        names |= slate_dsts(edge)
    return swap_pool(edge, now=now, metric=metric, pool_names=names)


def not_all_cash(tags: dict[str, str]):
    """The GPP test on a finished lineup: at least `GPP_MIN_NOT_CASH_ONLY` of its players are marked GPP or
    Both, so a GPP build is never nine Cash-marked players. A defense nobody pooled is not marked GPP either:
    it does not count toward the minimum."""

    def ok(players: Sequence[SwapPlayer]) -> bool:
        return sum(1 for p in players if tags.get(p.name) in GPP_MARKS) >= GPP_MIN_NOT_CASH_ONLY

    return described(ok, LeafRules(need_one_of=frozenset(n for n, t in tags.items() if t in GPP_MARKS)))


def most_from_one_game(players: Sequence[SwapPlayer]) -> int:
    """The most players of a lineup that share a game (a player with no game on file counts for none)."""
    return max(Counter(p.game for p in players if p.game).values(), default=0)


def whole_lineup_test(
    rules: st.Rules, tags: dict[str, str], kind: str
) -> Callable[[Sequence[SwapPlayer]], bool] | None:
    """The whole-lineup test a finished candidate must pass under the rules box: the stack rules, `max from
    one game N`, and (GPP) never nine players the pool marks Cash only."""
    tests: list[Callable[[Sequence[SwapPlayer]], bool]] = []
    if rules.stacks:
        tests.append(rules.stacks.ok)
    if rules.max_per_game is not None:
        tests.append(lambda players: most_from_one_game(players) <= rules.max_per_game)
    if kind == "gpp":
        tests.append(not_all_cash(tags))
    if not tests:
        return None
    return described(
        lambda players: all(test(players) for test in tests),
        LeafRules(
            need_one_of=frozenset(n for n, t in tags.items() if t in GPP_MARKS) if kind == "gpp" else None,
            max_per_game=rules.max_per_game,
            stacks=rules.stacks or None,
        ),
    )


def pool_with(pool: list[SwapPlayer], fixed: Sequence[SwapPlayer], never: frozenset[str]) -> list[SwapPlayer]:
    """The candidates of one search: the pool minus the Never list, plus the fixed players (locks beat the
    pool and the Never list)."""
    keep = {p.name for p in fixed}
    out = [p for p in pool if p.name not in never or p.name in keep]
    have = {p.name for p in out}
    return out + [p for p in fixed if p.name not in have]


def stack_name(players: Sequence[SwapPlayer]) -> str:
    """ "DET stack QB+WR+TE + ARI bring-back" for a stacked lineup, "" for one without a stack."""
    return shapes_mod.shape_name(players)


def seat(players: Sequence[SwapPlayer], kickoff: dict[str, datetime | None]) -> tuple[SwapPlayer, ...]:
    """Nine players in `ROSTER_SLOTS` order with the FLEX rule applied: of the position that has one more
    player than its own slots, the one with the latest kickoff is the FLEX (a tie, or no kickoffs, puts the
    lowest projected there). Within a position the earlier kickoffs come first, then the higher projection."""

    def start(p: SwapPlayer):
        k = kickoff.get(p.name)
        return (k is None, k, -p.value, p.name)

    by_position: dict[str, list[SwapPlayer]] = {}
    for p in players:
        by_position.setdefault(p.position, []).append(p)
    flex_position = next(
        (pos for pos, base in BASE_SLOTS.items() if len(by_position.get(pos, [])) > base), None
    )
    flex = None
    if flex_position is not None:
        group = by_position[flex_position]
        known = [kickoff[p.name] for p in group if kickoff.get(p.name) is not None]
        latest = max(known) if known else None
        last = [p for p in group if latest is not None and kickoff.get(p.name) == latest] or group
        flex = min(last, key=lambda p: (p.value, p.name))
        by_position[flex_position] = [p for p in group if p is not flex]
    queues = {pos: iter(sorted(group, key=start)) for pos, group in by_position.items()}
    return tuple(flex if slot == "FLEX" else next(queues[slot]) for slot in ROSTER_SLOTS)


# ---------------------------------------------------------------------------------------------
# Candidate lineups
# ---------------------------------------------------------------------------------------------


def cash_lineups(
    pool: list[SwapPlayer],
    *,
    cap: int,
    k: int = CASH_TOP_K,
    deadline: float | None = None,
    fixed: Sequence[SwapPlayer] = (),
    leaf_ok: Callable[[Sequence[SwapPlayer]], bool] | None = None,
    feasible: Callable[[list[SwapPlayer], list[str]], bool] | None = None,
) -> tuple[list[list[SwapPlayer]], bool]:
    """The best `k` legal lineups from `pool` by projection (any shape), best first. `fixed` players (an
    iterate rerun's locks) are in every lineup; `leaf_ok` is an extra test a finished lineup must pass and
    `feasible` cuts a branch that cannot pass it (`cash_pairs`)."""
    remaining = None if deadline is None else max(0.0, deadline - clock.now())
    if not fixed:
        found, complete = top_lineups(
            _all_open_state(cap), pool, k=k, leaf_filter=leaf_ok, feasible=feasible, time_limit=remaining
        )
        return [[a[i] for i in range(len(ROSTER_SLOTS))] for a in found], complete
    seated = shapes_mod.seat(list(fixed))
    if seated is None:
        return [], True  # they cannot share a lineup
    state = LineupState(
        cap=cap,
        fixed=seated,
        open=[OpenSlot(i, slot, None) for i, slot in enumerate(ROSTER_SLOTS) if i not in seated],
    )
    names = {p.name for p in fixed}
    found, complete = top_lineups(
        state,
        [p for p in pool if p.name not in names],
        k=k,
        leaf_filter=leaf_ok,
        feasible=feasible,
        time_limit=remaining,
    )
    return [[*seated.values(), *a.values()] for a in found], complete


PAIR_SEARCH_SECONDS = 20.0  # the "no cheap pair" cash search's own budget when the first one used the share


def cash_candidates(
    pool: list[SwapPlayer],
    *,
    cap: int,
    deadline: float | None = None,
    fixed: Sequence[SwapPlayer] = (),
    leaf_ok: Callable[[Sequence[SwapPlayer]], bool] | None = None,
    cheap_salary: int = cash_pairs.CHEAP_SALARY,
    pair_margin: float = cash_pairs.PAIR_MARGIN,
    own: Mapping[str, float] | None = None,
    enforce_pair: bool = True,
) -> tuple[list[list[SwapPlayer]], bool, cash_pairs.CheapPair | None]:
    """The cash search (`cash_lineups`) with the cheap-pair rule (`cash_pairs`, Sam's Week 11 note): when
    the best lineup holds two cheap players from one team, the search runs again without such a pair,
    keeping the pair's most-owned player in cash (`own`, `cash_ownership`), and those lineups are the
    candidates unless the pair beats them by more than `pair_margin`. Returns (lineups, finished, the pair
    kept or avoided)."""
    lineups, done = cash_lineups(pool, cap=cap, deadline=deadline, fixed=fixed, leaf_ok=leaf_ok)
    finished = [done]

    def search_free(keep: tuple[SwapPlayer, ...]) -> list[list[SwapPlayer]]:
        until = (
            clock.now() + PAIR_SEARCH_SECONDS
            if deadline is None
            else max(deadline, clock.now() + PAIR_SEARCH_SECONDS)
        )
        free, free_done = cash_lineups(
            pool,
            cap=cap,
            deadline=until,
            fixed=[*fixed, *(p for p in keep if p.name not in {f.name for f in fixed})],
            leaf_ok=cash_pairs.leaf(cheap_salary, leaf_ok),
            feasible=cash_pairs.feasible(cheap_salary),
        )
        finished.append(free_done)
        return free

    chosen, pair = cash_pairs.choose(
        lineups,
        search_free,
        fixed=[p.name for p in fixed],
        own=own,
        cheap_salary=cheap_salary,
        margin=pair_margin,
        enforce=enforce_pair,
    )
    return chosen, all(finished), pair


def cash_ownership(edge: pd.DataFrame) -> dict[str, float]:
    """`{Name: cash ownership}` for the cheap-pair rule's keeper: `CashOwn` (the double-up field's), else
    `Own%` where CashOwn is blank; empty before ownership publishes (then no one is kept by ownership)."""
    own: dict[str, float] = {}
    if "Name" not in edge.columns:
        return own
    for column in ("CashOwn", "Own%"):
        if column not in edge.columns:
            continue
        for name, value in zip(edge["Name"], pd.to_numeric(edge[column], errors="coerce"), strict=True):
            key = str(name or "").strip()
            if key and key not in own and pd.notna(value):
                own[key] = float(value)
    return own


def stacked_lineups(
    pool: list[SwapPlayer],
    *,
    cap: int,
    k: int | None = None,
    per_qb: int = PER_QB,
    deadline: float | None = None,
    leaf_ok: Callable[[Sequence[SwapPlayer]], bool] | None = None,
) -> tuple[list[list[SwapPlayer]], bool]:
    """The best stacked lineups from `pool` by projection, best first: `per_qb` for each quarterback (all of
    them, or the best `k` of those when `k` is given). `leaf_ok` is an extra test a finished lineup must pass.
    The search is `lineup_shapes.shape_lineups` for the `stack` shape."""
    ranked, complete = shapes_mod.shape_lineups(
        pool, shapes_mod.STACK, cap=cap, per_qb=per_qb, deadline=deadline, leaf_ok=leaf_ok
    )
    return (ranked if k is None else ranked[:k]), complete


PROB_DECIMALS = 9  # probabilities and projections compare at this precision (draw counts are far coarser)
VALUE_DECIMALS = 6


def lineup_names(players: Sequence[SwapPlayer]) -> tuple[str, ...]:
    """A lineup's canonical identity: its players' names, sorted. The last tie-break of every ordering."""
    return tuple(sorted(p.name for p in players))


# ---------------------------------------------------------------------------------------------
# Scoring and choosing
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Scored:
    players: tuple[SwapPlayer, ...]  # in ROSTER_SLOTS order, FLEX rule applied
    projection: float
    salary: int
    p_cash: float
    p_gpp: float
    typical: float
    big_night: float
    shapes: tuple[str, ...] = ()
    own_sum: float | None = None
    own_product: float | None = None
    e_dups: float | None = None
    objective: float | None = (
        None  # GPP: p_gpp / (1 + e_dups); None when there is no ownership to know dups from
    )

    @property
    def gpp_value(self) -> float:
        """What ranks a GPP candidate: its Top 1% share, or the plain Top 1% chance without ownership."""
        return self.p_gpp if self.objective is None else self.objective


def annotate(
    scored: list[Scored],
    shares: dict[str, float] | None,
    entries: int,
    *,
    objective: bool,
    contrarian_at: float | None = None,
    dup_model: dups.DupModel = dups.DupModel(),
    dup_shares: dict[str, float] | None = None,
) -> list[Scored]:
    """`scored` with each lineup's ownership sum and product, its expected duplicates among `entries` entries
    (`dups.expected_dups`), the shapes it matches and, for a GPP candidate (`objective`), its Top 1% share.
    Without `shares` (no ownership published) only the shapes are filled in. `dup_shares` (default none: the
    same `shares`) is the ownership the sum, product and copies are read from, for a duplicate model fitted on
    a different ownership (Plan S's removed `share_dupes_fitted` flag used `GppOwn`); the shapes always use
    `shares`."""
    out = []
    for s in scored:
        matched = shapes_mod.shapes_of(s.players, contrarian_at=contrarian_at, own=shares)
        if shares is None:
            out.append(replace(s, shapes=matched))
            continue
        own = dups.shares_for([p.name for p in s.players], dup_shares if dup_shares is not None else shares)
        e = dup_model.expected(own, entries)
        out.append(
            replace(
                s,
                shapes=matched,
                own_sum=dups.ownership_sum(own),
                own_product=dups.ownership_product(own),
                e_dups=e,
                objective=dups.top1_share(s.p_gpp, e) if objective else None,
            )
        )
    return out


def with_shown_cash(
    builds: list[Build],
    specs: dict[str, PlayerSpec],
    field: FieldModel,
    *,
    n_sims: int = N_SIMS,
    seed: int = SEED,
) -> list[Build]:
    """`builds` with `p_cash` re-scored against `field` (`SimLines.display_field`, `[sim.lines]
    calibrated_cash_offset`): the Cash % SHOWN for builds already chosen and ranked on today's line. Nothing
    else about a build changes; a build the simulator cannot rate keeps its number."""
    from dfs.sim.simulate import simulate_lineups

    rated = [
        (i, s) for i, b in enumerate(builds) if (s := lineup_from_names([p.name for p in b.players], specs))
    ]
    if not rated:
        return builds
    result = simulate_lineups(
        [s for _, s in rated], n_sims=n_sims, seed=seed, field=field, universe=specs.values()
    )
    out = list(builds)
    for (i, _), stats in zip(rated, result.lineups, strict=True):
        out[i] = replace(out[i], p_cash=float(stats.p_cash))
    return out


def score(
    lineups: list[list[SwapPlayer]],
    specs: dict[str, PlayerSpec],
    kickoff: dict[str, datetime | None],
    *,
    cash_line: float,
    gpp_target: float,
    n_sims: int = N_SIMS,
    seed: int = SEED,
    field: FieldModel | None = None,
    draws: dict | None = None,
) -> list[Scored]:
    """Simulate every lineup in ONE run (a player in two lineups has the same draws in both) and return them
    with their odds. Every player of `specs` is the run's universe (`simulate_lineups`), so a lineup's odds
    depend only on the lineup and the slate, never on which other lineups were scored or in what order. A
    lineup with a player the simulator has no spec for is left out. With a `field` the odds are against the
    field's lines (Cash % and Top 1%), else against `cash_line` / `gpp_target`. `draws` is a dict to share
    between the calls of one run, so the slate is drawn once (`simulate_lineups`)."""
    from dfs.sim.simulate import simulate_lineups

    seated = [seat(lineup, kickoff) for lineup in lineups]
    rated = [
        (players, specs_list)
        for players in seated
        if (specs_list := lineup_from_names([p.name for p in players], specs)) is not None
    ]
    if not rated:
        return []
    result = simulate_lineups(
        [s for _, s in rated],
        n_sims=n_sims,
        seed=seed,
        cash_line=cash_line,
        gpp_target=gpp_target,
        field=field,
        draws=draws,
        universe=specs.values(),  # common random numbers: a lineup's draws do not depend on the others
    )
    return [
        Scored(
            players=players,
            projection=sum(p.value for p in players),
            salary=sum(p.salary for p in players),
            p_cash=float(stats.p_cash),
            p_gpp=float(stats.p_gpp),
            typical=float(stats.quantiles[0.5]),
            big_night=float(stats.quantiles[0.9]),
        )
        for (players, _), stats in zip(rated, result.lineups, strict=True)
    ]


def unscored(lineup: Sequence[SwapPlayer], kickoff: dict[str, datetime | None]) -> Scored:
    """A lineup seated, with its projection and salary and no simulated numbers (the cash choice reads only
    the projection; the chosen builds are simulated afterwards)."""
    players = seat(lineup, kickoff)
    return Scored(
        players=players,
        projection=sum(p.value for p in players),
        salary=sum(p.salary for p in players),
        p_cash=float("nan"),
        p_gpp=float("nan"),
        typical=float("nan"),
        big_night=float("nan"),
    )


def different_enough(a: Sequence[SwapPlayer], b: Sequence[SwapPlayer], minimum: int = MIN_DIFFERENCE) -> bool:
    """True when the two lineups differ by at least `minimum` players."""
    return len({p.name for p in a} - {p.name for p in b}) >= minimum


BACKTRACK_NODES = 20000  # placements the exposure-cap search may make before it gives up (never time)


def lineup_key(scored: Scored) -> tuple[str, ...]:
    return lineup_names(scored.players)


def cash_key(s: Scored):
    """Best first: the projection, the cheaper lineup, then names (blueprint Phase A: no number the tool shows
    ranks cash builds better than the projection, so the Cash % no longer orders them; `cash_core.default_key`
    is the same order)."""
    return (
        -round(s.projection, VALUE_DECIMALS),
        s.salary,
        lineup_key(s),
    )


def gpp_key(s: Scored):
    """Best first, `--rank share`: the Top 1% share (`Scored.gpp_value`: the Top 1% chance discounted by the
    duplicates expected; the plain chance when no ownership is published), then the Top 1% chance itself,
    projection, the cheaper lineup, then names."""
    return (
        -round(s.gpp_value, PROB_DECIMALS),
        -round(s.p_gpp, PROB_DECIMALS),
        -round(s.projection, VALUE_DECIMALS),
        s.salary,
        lineup_key(s),
    )


def top1_key(s: Scored):
    """Best first, `--rank top1` (the default): the Top 1% chance alone, then projection, the cheaper lineup,
    then names. The duplicates expected are still worked out and shown, they just do not rank."""
    return (
        -round(s.p_gpp, PROB_DECIMALS),
        -round(s.projection, VALUE_DECIMALS),
        s.salary,
        lineup_key(s),
    )


def rank_key(rank: str):
    """The GPP sort key for `rank` ("top1" or "share")."""
    if rank not in RANKS:
        raise ValueError(f"rank must be one of {', '.join(RANKS)}, not {rank!r}")
    return gpp_key if rank == "share" else top1_key


def _fits(
    candidate: Scored, chosen: list[Scored], uses: dict[str, int], min_difference: int, cap: int | None
):
    if not all(different_enough(candidate.players, c.players, min_difference) for c in chosen):
        return False
    return cap is None or not any(uses.get(p.name, 0) >= cap for p in candidate.players)


def choose(
    scored: list[Scored],
    count: int,
    *,
    key,  # noqa: ANN001 - Scored -> sort key, best first
    min_difference: int = MIN_DIFFERENCE,
    max_per_player: int | None = None,
) -> list[Scored]:
    """The best `count` by `key`, each differing from the ones already chosen by `min_difference` players and
    (when `max_per_player` is set) with no player in more than that many of them.

    Ordered by `key`, then by `lineup_key` (so a tie is never broken by input order). Greedy in that order.
    When the exposure cap leaves it short, EVERY candidate is searched for a set of `count` that satisfies
    every rule, and the first such set in order is returned. The search is exact: after each pick it keeps
    only the candidates that still fit with everything picked, and stops a branch the moment too few remain,
    so the count of placements (`BACKTRACK_NODES`), not the clock, is the only limit and the answer is the
    same on every machine. Fewer than `count` come back only when no such set exists (or the limit is hit)."""

    def ranked(s: Scored) -> tuple:
        k = key(s)
        return (*(k if isinstance(k, tuple) else (k,)), lineup_key(s))

    ordered = sorted(scored, key=ranked)
    chosen: list[Scored] = []
    uses: dict[str, int] = {}
    for candidate in ordered:
        if len(chosen) == count:
            break
        if _fits(candidate, chosen, uses, min_difference, max_per_player):
            chosen.append(candidate)
            for p in candidate.players:
                uses[p.name] = uses.get(p.name, 0) + 1
    if len(chosen) == count or max_per_player is None:
        return chosen

    names = [frozenset(p.name for p in c.players) for c in ordered]
    placements = 0

    def search(remaining: list[int], picked: list[int], used: dict[str, int]) -> list[int] | None:
        nonlocal placements
        need = count - len(picked)
        if need == 0:
            return list(picked)
        for position, i in enumerate(remaining):
            if len(remaining) - position < need:
                return None  # too few left to finish, whichever is picked
            placements += 1
            if placements > BACKTRACK_NODES:
                return None
            for name in names[i]:
                used[name] = used.get(name, 0) + 1
            still = [
                j
                for j in remaining[position + 1 :]
                if len(names[j] - names[i]) >= min_difference
                and not any(used.get(name, 0) >= max_per_player for name in names[j])
            ]
            picked.append(i)
            found = search(still, picked, used) if len(still) >= need - 1 else None
            picked.pop()
            for name in names[i]:
                used[name] -= 1
            if found is not None:
                return found
        return None

    found = search(list(range(len(ordered))), [], {})
    return [ordered[i] for i in found] if found is not None else chosen


def ownership_shares(
    specs: dict[str, PlayerSpec], edge: pd.DataFrame, field: FieldModel | None, contest: str
) -> dict[str, float] | None:
    """`{name: share of the contest's lineups holding him}` (sums to 9), the ownership the duplicate estimates
    use: the run's own field when it has one (`contest` "top" = a large-field GPP, "cash" = a double-up, with
    the config's ownership curves), else built from the edge's `Own%` with no curve. None when ownership has
    not published (then there is no duplicate estimate and the GPP objective is the plain Top 1% chance)."""
    if field is not None:
        return field.shares(contest)
    built = slate_field(specs.values(), edge, cash_offset=0.0, top_offset=0.0)
    return None if built is None else built.shares(contest)


def cash_dup_shares(
    shares: dict[str, float] | None, field: FieldModel | None, edge: pd.DataFrame
) -> dict[str, float] | None:
    """The shares the cash duplicate estimate reads, as double-up ownership. A field built from TFFB's
    projected Own% still has to go through the double-up curve (`dups.double_up_shares`); one built from
    `CashOwn` already IS double-up ownership, so it is used as it is (the curve would convert it twice)."""
    if shares is None:
        return None
    source = field.cash_source if field is not None else cash_field_source(edge)
    return shares if source == CASH_FROM_CASHOWN else dups.double_up_shares(shares)


def gpp_candidates(
    pool: list[SwapPlayer],
    *,
    cap: int,
    deadline: float,
    leaf_ok: Callable[[Sequence[SwapPlayer]], bool],
    shapes: Sequence[str],
    shares: dict[str, float] | None,
    notes: list[str],
    fixed: Sequence[SwapPlayer] = (),
    plan: Sequence[tuple[str, int, float]] | None = None,
    also: Callable[[list[SwapPlayer], list[str]], bool] | None = None,
) -> tuple[list[list[SwapPlayer]], bool, float | None]:
    """Every GPP candidate: the best lineups of each shape in `shapes`, merged (a lineup that two shapes both
    produce is kept once). The searches run in `GPP_PLAN` order, each inside its share of the time left, and
    the contrarian cut is a third of the ownership of the stacks the earlier searches found. The plain stack
    search (with a bring-back) is the one that must finish; the others are best-effort inside their boxes (a
    shape that does not finish keeps what it had found and says so in `notes`). Returns the lineups, whether
    the plain stack search finished and the contrarian cutoff (summed stack ownership; None when there is no
    ownership or no stack). `fixed` players are in every lineup (`shape_lineups`); `plan` replaces `GPP_PLAN`
    (the rerun searches fewer lineups per quarterback) and `also` is an extra prune (`shape_lineups`)."""
    found: dict[frozenset[str], list[SwapPlayer]] = {}
    complete = True
    cutoff = None
    plan = [step for step in (GPP_PLAN if plan is None else plan) if step[0] in shapes]
    for n, (shape, per_qb, weight) in enumerate(plan):
        now = clock.now()
        weights_left = sum(w for _, _, w in plan[n:])
        box = now + max(0.0, deadline - now) * weight / weights_left
        kwargs = {}
        if shape == shapes_mod.CONTRARIAN:
            cutoff = (
                shapes_mod.contrarian_cutoff(list(found.values()), shares) if shares is not None else None
            )
            if shares is None or cutoff is None:
                continue  # no ownership published: the one note about it is written by suggest_builds
            kwargs = {"own": shares, "max_stack_own": cutoff}
        lineups, done = shapes_mod.shape_lineups(
            pool,
            shape,
            cap=cap,
            per_qb=per_qb,
            deadline=box,
            leaf_ok=leaf_ok,
            fixed=fixed,
            also=also,
            **kwargs,
        )
        if shape == shapes_mod.STACK:
            complete = done
        elif not done:
            notes.append(
                f"The {shapes_mod.SHAPE_LABELS[shape]} search ran out of its time box and kept the best "
                "it had found (a longer `--seconds` lets it finish)."
            )
        for lu in lineups:
            found.setdefault(frozenset(p.name for p in lu), lu)
    if shares is not None and cutoff is None:
        cutoff = shapes_mod.contrarian_cutoff(list(found.values()), shares)
    return list(found.values()), complete, cutoff


def gpp_search(
    pool: list[SwapPlayer],
    *,
    cap: int,
    leaf_ok: Callable[[Sequence[SwapPlayer]], bool] | None,
    shapes: Sequence[str],
    shares: dict[str, float] | None,
    rate: Callable[[list[list[SwapPlayer]]], list[Scored]],
    timed: Callable[[str, float], float],
) -> Callable[[list[gpp_fill.Ask]], list[Scored]]:
    """The search behind `gpp_fill.fill`: each ask is `gpp_candidates` (every shape, `FILL_PLAN`) with its
    players fixed and its banned ones out of `pool`, and all the new lineups are simulated together by `rate`.
    These searches always run to the end (`build_exact`'s exact solver, or its checker when that is the one in
    use): about a second for one quarterback, where the budgeted search needs most of ten."""
    rated: dict[tuple[str, ...], Scored] = {}

    def search(asks: list[gpp_fill.Ask]) -> list[Scored]:
        t = time.monotonic()
        found: dict[tuple[str, ...], list[SwapPlayer]] = {}
        solver = build_exact.solver()
        exact = build_exact.EXACT if solver == build_exact.SEARCH else solver
        with build_exact.use(exact, safety=FILL_SEARCH_SECONDS):
            for ask in asks:
                test = ask.ok if leaf_ok is None else lambda ps, ok=ask.ok: ok(ps) and leaf_ok(ps)
                rules = rules_of(leaf_ok)
                lineups, _, _ = gpp_candidates(
                    pool_with([p for p in pool if p.name not in ask.banned], ask.fixed, frozenset()),
                    cap=cap,
                    deadline=clock.now() + FILL_SECONDS,
                    leaf_ok=test if rules is None else described(test, rules),
                    shapes=shapes,
                    shares=shares,
                    notes=[],
                    fixed=ask.fixed,
                    plan=FILL_PLAN,
                    also=ask.feasible if ask.most else None,
                )
                for lu in lineups:
                    found.setdefault(lineup_names(lu), lu)
        t = timed("search", t)
        new = [lu for names, lu in found.items() if names not in rated]
        if new:
            rated.update({lineup_key(s): s for s in rate(new)})
        timed("simulate", t)
        return [rated[names] for names in found if names in rated]

    return search


def fix_always(
    names: Sequence[str], find: Callable[[str], SwapPlayer | None], cap: int
) -> tuple[list[SwapPlayer], list[str]]:
    """The Always-use players a fresh run fixes in every GPP build, as many as fit together in one lineup, and
    a note for each one that cannot be."""
    fixed: list[SwapPlayer] = []
    notes = []
    for name in names:
        p = find(name)
        if p is None:
            notes.append(
                f"Always use: {name} cannot be used (out, his game has started or he has no projection)."
            )
        elif not gpp_fill.fits_together([*fixed, p], cap):
            notes.append(f"Always use: {name} does not fit in one lineup with the others on the line.")
        else:
            fixed.append(p)
    return fixed, notes


def suggest_builds(
    edge: pd.DataFrame,
    tags: dict[str, str],
    specs: dict[str, PlayerSpec],
    *,
    now: datetime,
    cap: int,
    cash_line: float,
    gpp_target: float,
    metric: str,
    cash_builds: int = DEFAULT_CASH_BUILDS,
    gpp_builds: int | None = None,  # None: every QB stack, `BUILDS_PER_QB` builds each; 0: no GPP builds
    n_sims: int = N_SIMS,
    seed: int = SEED,
    time_limit: float = TIME_LIMIT_SECONDS,
    field: FieldModel | None = None,
    gpp_entries: int = dups.DEFAULT_GPP_ENTRIES,
    double_up_entries: int = dups.DEFAULT_DOUBLE_UP_ENTRIES,
    shapes: Sequence[str] = GPP_SHAPES,
    rank: str = DEFAULT_RANK,
    gpp_dup_model: dups.DupModel = dups.DUP_MODEL_GPP,
    cash_dup_model: dups.DupModel = dups.DUP_MODEL_CASH,
    cash_fixed: Sequence[str] = (),
    gpp_dup_shares: dict[str, float] | None = None,
    cash_never: Sequence[str] = (),
    cheap_salary: int = cash_pairs.CHEAP_SALARY,
    cheap_pair_margin: float = cash_pairs.PAIR_MARGIN,
    enforce_pair: bool = True,
    rules: st.Rules | None = None,
    max_per_qb: int | None = None,
) -> SuggestReport:
    """Everything `dfs lineups suggest` computes. `tags` maps a name to his pool tag (Cash / GPP / Both).
    `field` (from `sim_inputs.resolve_lines`) scores against lines that move with the slate; without it the
    builds are scored against the fixed `cash_line` / `gpp_target`.

    `gpp_entries` is the size of the GPP the builds are for (the duplicates it expects are read against it);
    `double_up_entries` the size of a double-up, for the cash builds' duplication warning; `shapes` which
    GPP shapes to search (`lineup_shapes.SHAPES`); `rank` what orders the GPP candidates: "top1" (the
    default) the Top 1% chance alone, "share" that chance divided by 1 + the duplicates expected.
    `cash_fixed` names players every cash build holds (the backtest's `calls` flag locks the CORE calls;
    a name not in the cash pool is ignored); `cash_never` names players left out of the cash pool.
    `gpp_dup_shares` (default none: the field's own shares) is the
    ownership the GPP builds' copies are read from, with `gpp_dup_model` (a backtest hook can set
    both).

    `gpp_builds` GPP builds are made (None: `BUILDS_PER_QB` for every quarterback with a stack) by
    `gpp_fill.fill`, under the rules box as read (`rules`: every line of it but Builds wanted, which is the
    caller's to turn into `gpp_builds`) and `max_per_qb` (default: the rules' `any QB: N`, else 3). The cash
    builds do not read `rules`."""
    rules = rules if rules is not None else st.Rules()
    gpp_order = rank_key(rank)
    started = time.monotonic()
    budget_start = clock.now()  # the budget is search work, not wall seconds (search_clock.py)
    deadline = budget_start + time_limit
    cash_deadline = budget_start + time_limit * CASH_SHARE_OF_TIME  # the GPP search gets the rest
    report = SuggestReport(rank=rank)
    kickoff = {
        str(name): parse_kickoff(start)
        for name, start in zip(
            edge["Name"], edge.get("GameStart", pd.Series("", index=edge.index)), strict=True
        )
    }
    picked: list[tuple[str, Scored, str]] = []  # (kind, pick, stack name), in the order chosen

    def timed(phase: str, since: float) -> float:
        """Add the time since `since` to `phase` (a phase that runs twice, cash and GPP, adds up)."""
        now_ = time.monotonic()
        report.phases[phase] = report.phases.get(phase, 0.0) + now_ - since
        return now_

    t = time.monotonic()
    cash_pool = pool_for(edge, tags, CASH_TAGS, now=now, metric=metric, any_dst=True) if cash_builds else []
    if cash_never:
        cash_pool = [p for p in cash_pool if p.name not in set(cash_never)]
    gpp_pool = pool_for(edge, tags, GPP_TAGS, now=now, metric=metric, any_dst=True) if gpp_builds != 0 else []
    report.candidates = {"cash": len(cash_pool), "gpp": len(gpp_pool)}
    timed("candidates", t)

    if cash_builds:
        t = time.monotonic()
        fixed = [p for p in cash_pool if p.name in set(cash_fixed)]
        lineups, done, report.cheap_pair = cash_candidates(
            cash_pool,
            cap=cap,
            deadline=cash_deadline,
            fixed=fixed,
            cheap_salary=cheap_salary,
            pair_margin=cheap_pair_margin,
            own=cash_ownership(edge),
            enforce_pair=enforce_pair,
        )
        report.complete = report.complete and done
        report.cash_core = cash_core_mod.cash_core(
            lineups, cash_pool, cap=cap, kickoff=kickoff, k=CASH_TOP_K, complete=done
        )
        if report.cheap_pair is not None:
            report.notes.append("Cash: " + report.cheap_pair.text)
        t = timed("search", t)
        # Chosen by projection (`cash_key`): only the chosen ones are simulated (the Default's band, and what
        # the Total row and the saved round keep), never the whole top 300.
        picks = choose([unscored(lu, kickoff) for lu in lineups], cash_builds, key=cash_key)
        t = timed("choose", t)
        rated = {
            lineup_key(s): s
            for s in score(
                [list(p.players) for p in picks],
                specs,
                kickoff,
                cash_line=cash_line,
                gpp_target=gpp_target,
                n_sims=n_sims,
                seed=seed,
                field=field,
            )
        }
        picks = [rated.get(lineup_key(p), p) for p in picks]
        timed("simulate", t)
        # The Week 4 lesson, as a warning and never a filter: a double-up build many entries share.
        cash_shares = ownership_shares(specs, edge, field, "cash")
        picks = annotate(
            picks,
            cash_dup_shares(cash_shares, field, edge),
            double_up_entries,
            objective=False,
            dup_model=cash_dup_model,
        )
        picked.extend(("cash", pick, "") for pick in picks)
        if len(picks) < cash_builds:
            report.notes.append(
                f"Only {len(picks)} cash build(s): the cash pool ({len(cash_pool)} players) does not hold "
                f"{cash_builds} legal lineups that differ by {MIN_DIFFERENCE}+ players."
            )

    if gpp_builds != 0:
        t = time.monotonic()
        shares = ownership_shares(specs, edge, field, "top")
        if shares is None:
            report.notes.append(
                "Ownership has not published, so GPP builds are ranked by Top 1% alone (no duplicate "
                "estimate, no contrarian stacks)."
            )
        playable = {
            p.name: p
            for p in swap_pool(edge, now=now, metric=metric, pool_names={str(n) for n in edge["Name"]})
        }.get
        always, always_notes = fix_always(rules.always_for("gpp"), playable, cap)
        report.notes.extend(always_notes)
        pool = pool_with(gpp_pool, always, frozenset(rules.never_for("gpp")))
        leaf = whole_lineup_test(rules, tags, "gpp")
        lineups, done, cutoff = gpp_candidates(
            pool,
            cap=cap,
            deadline=deadline,
            leaf_ok=leaf,
            shapes=shapes,
            shares=shares,
            notes=report.notes,
            fixed=always,
        )
        report.complete = report.complete and done
        t = timed("search", t)

        draws: dict = {}  # the slate is drawn once for all the simulations of the GPP builds

        def rate(found: list[list[SwapPlayer]]) -> list[Scored]:
            scored = score(
                found,
                specs,
                kickoff,
                cash_line=cash_line,
                gpp_target=gpp_target,
                n_sims=n_sims,
                seed=seed,
                field=field,
                draws=draws,
            )
            return annotate(
                scored,
                shares,
                gpp_entries,
                objective=True,
                contrarian_at=cutoff,
                dup_model=gpp_dup_model,
                dup_shares=gpp_dup_shares if shares is not None else None,
            )

        scored = rate(lineups)
        t = timed("simulate", t)
        spent = sum(report.phases.values())
        fill_until = clock.now() + FILL_SECONDS
        filled = gpp_fill.fill(
            scored,
            want=gpp_builds,
            pool=pool,
            rules=rules,
            key=gpp_order,
            search=gpp_search(
                pool, cap=cap, leaf_ok=leaf, shapes=shapes, shares=shares, rate=rate, timed=timed
            ),
            salary_cap=cap,
            always=always,
            per_qb=max_per_qb,
            playable=playable,
            out_of_time=lambda: clock.now() > fill_until,
        )
        picks = filled.picks
        # what the fill spent searching and simulating is already in those phases
        inside = sum(report.phases.values()) - spent
        timed("choose", min(time.monotonic(), t + inside))
        picked.extend(("gpp", pick, shapes_mod.shape_name(pick.players, pick.shapes)) for pick in picks)
        report.notes.extend(filled.notes)
        if not picks and not filled.notes:
            report.notes.append(
                "No stacked GPP lineup fits: a stack needs a QB and one of his teammates (a RB, WR or TE) "
                f"from your pool ({len(gpp_pool)} players)."
            )
        if picks:
            uses = Counter(p.name for pick in picks for p in pick.players)
            report.notes.extend(gpp_fill.cap_notes(rules, uses, otherwise="nothing else fits"))
            report.notes.extend(
                gpp_fill.floor_notes(
                    rules, uses, filled.wanted, playable=lambda name: playable(name) is not None
                )
            )
            report.spread = gpp_fill.spread_line(
                [pick.players for pick in picks],
                [p.name for p in gpp_pool if p.name in tags],
                wanted=filled.wanted,
            )

    report.builds = number_builds(picked, gpp_entries=gpp_entries, double_up_entries=double_up_entries)
    cash_col, cash_bar = chalk_watch.cash_column(edge)  # CashOwn where published, else projected Own%
    gpp_bar = small_slate.column_cut(edge, "Own%", chalk_watch.GPP_PROJECTED_OWN)  # a small slate: its own
    for kind, column, threshold in (("cash", cash_col, cash_bar), ("gpp", "Own%", gpp_bar)):
        sets = [[p.name for p in b.players] for b in report.builds if b.kind == kind]
        line = chalk_watch.warning_line(
            chalk_watch.missing_chalk(edge, sets, threshold=threshold, column=column),
            kind=kind,
        )
        if line:
            report.notes.append(line.replace("your gpp", "your GPP"))
    for build in report.builds:
        if build.kind == "cash" and build.e_dups is not None and build.e_dups >= dups.DUP_WARN_COPIES:
            report.notes.append(
                f"Cash build {build.number} is expected to be one of about {build.e_dups:.0f} identical "
                f"entries in a {double_up_entries:,}-entry double-up (ownership sum {build.own_sum:.0%}). "
                "Duplicates do not change a cash result, but every copy cashes or busts with you."
            )

    report.seconds = time.monotonic() - started
    if not report.complete:
        report.notes.append(
            "The time limit cut the search short: a better build may exist (raise it with `--seconds`)."
        )
    return report


def display_key(kind_and_pick: tuple[str, Scored, str]):
    """The order builds are listed in: Cash before GPP, then by quarterback (name, A to Z), then the highest
    `CalPts` total first, then the cheaper lineup and the names, so the order never depends on input order."""
    kind, pick, _ = kind_and_pick
    qb = next((p.name for p in pick.players if p.position == "QB"), "")
    return (
        kind != "cash",
        qb,
        -round(pick.projection, VALUE_DECIMALS),
        pick.salary,
        lineup_key(pick),
    )


def number_builds(
    picked: Sequence[tuple[str, Scored, str]],
    *,
    gpp_entries: int = dups.DEFAULT_GPP_ENTRIES,
    double_up_entries: int = dups.DEFAULT_DOUBLE_UP_ENTRIES,
) -> list[Build]:
    """The chosen lineups as `Build`s in display order (`display_key`), numbered 1..n down that order (Sam,
    2026-10-17: Copy builds' "1,4,6" must match what the Suggested tab shows). Which lineups were chosen is
    decided by the simulator's odds; this only orders and numbers them. A GPP build's title names its shape
    and the copies expected ("GPP build 5  ·  DET game stack  ·  ~0.3 dupes")."""
    return [
        build_from(number, kind, pick, name, gpp_entries=gpp_entries, double_up_entries=double_up_entries)
        for number, (kind, pick, name) in enumerate(sorted(picked, key=display_key), start=1)
    ]


def build_from(
    number: int,
    kind: str,
    pick: Scored,
    name: str,
    *,
    gpp_entries: int = dups.DEFAULT_GPP_ENTRIES,
    double_up_entries: int = dups.DEFAULT_DOUBLE_UP_ENTRIES,
) -> Build:
    """One `Build` with its title: "Cash build 2", or "GPP build 5  ·  DET game stack  ·  ~0.3 dupes" (`name`
    is the GPP build's shape name; a lineup with no stack says so)."""
    if kind == "cash":
        return _build(number, kind, f"Cash build {number}", pick, entries=double_up_entries)
    title = f"GPP build {number}  ·  {name or 'no stack'}" + (
        f"  ·  {dups.dups_label(pick.e_dups)}" if pick.e_dups is not None else ""
    )
    return _build(number, kind, title, pick, stack=name, entries=gpp_entries)


def phase_lines(phases: dict[str, tuple[float, int]]) -> list[str]:
    """The run's phase times for the terminal, in the order they ran, one per line: seconds, the share of the
    total and (where the phase talks to the sheet) the API requests it made, then a total. `phases` maps a
    name to (seconds, requests); a phase that made no sheet request shows none."""
    total = sum(seconds for seconds, _ in phases.values())
    lines = ["Phase times:"]
    for name, (seconds, requests) in phases.items():
        share = f"{seconds / total:>4.0%}" if total > 0 else "   -"
        calls = f"  {requests} request{'' if requests == 1 else 's'}" if requests else ""
        lines.append(f"  {name:<18}{seconds:>6.1f} s  {share}{calls}")
    lines.append(f"  {'total':<18}{total:>6.1f} s")
    return lines


def _build(number: int, kind: str, title: str, pick: Scored, stack: str = "", entries: int = 0) -> Build:
    return Build(
        number=number,
        kind=kind,
        title=title,
        players=pick.players,
        salary=pick.salary,
        projection=pick.projection,
        p_cash=pick.p_cash,
        p_gpp=pick.p_gpp,
        typical=pick.typical,
        big_night=pick.big_night,
        stack=stack,
        shapes=pick.shapes,
        own_sum=pick.own_sum,
        own_product=pick.own_product,
        e_dups=pick.e_dups,
        entries=entries if pick.e_dups is not None else 0,
        objective=pick.objective,
    )
