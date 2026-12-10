"""What the sheet Board says about the pool, on the page (usability audit, fix 3's inventory; pure).

The Board tab's Pool summary (salary spread and the cheapest by position), Your stacks (each pooled QB's
pooled pass catchers and bring-back) and Pool check (pooled players whose numbers went bad) had no home on
the page, which kept only the counts, the gaps and the Q / OUT lines. These are the same three, from the
same rules (`sheet_views.CHECK_*`), read from the pool by name. They inform: nothing here blocks, removes
or changes a pick.
"""

from __future__ import annotations

from dataclasses import dataclass

from dfs import week_plays
from dfs.sheet_views import CHECK_BUST_QUANTILE, CHECK_CALPTS_BELOW_PROJPTS, CHECK_FADE_CHIP
from dfs.week_plays import POSITIONS, num

PASS_CATCHERS = ("WR", "TE")


@dataclass
class Salary:
    low: float
    high: float
    avg: float
    cheapest: str  # his name
    cheapest_salary: float


@dataclass
class Stack:
    qb: dict
    catchers: list[dict]  # his team's pooled WR / TE
    bring_back: list[dict]  # the other side's pooled WR / TE


def salaries(pooled: list[dict]) -> dict[str, Salary]:
    """Per position with someone pooled: lowest, highest and average salary, and the cheapest player."""
    out: dict[str, Salary] = {}
    for pos in POSITIONS:
        at = [r for r in pooled if r.get("Position") == pos and week_plays.salary(r) > 0]
        if not at:
            continue
        values = [week_plays.salary(r) for r in at]
        cheapest = min(at, key=week_plays.salary)
        out[pos] = Salary(
            min(values), max(values), sum(values) / len(values), str(cheapest.get("Name", "")), min(values)
        )
    return out


def stacks(pooled: list[dict]) -> list[Stack]:
    """Each pooled QB with his team's pooled pass catchers and the opponent's (the bring-back)."""
    out = []
    for qb in (r for r in pooled if r.get("Position") == "QB"):
        team, opp = qb.get("Team"), qb.get("Opp")
        catchers = [r for r in pooled if r.get("Position") in PASS_CATCHERS and r.get("Team") == team]
        back = [r for r in pooled if r.get("Position") in PASS_CATCHERS and opp and r.get("Team") == opp]
        out.append(Stack(qb, catchers, back))
    return out


def _quantile(values: list[float], q: float) -> float | None:
    """Sheets' PERCENTILE: linear between the closest ranks."""
    if not values:
        return None
    v = sorted(values)
    at = q * (len(v) - 1)
    low = int(at)
    high = min(low + 1, len(v) - 1)
    return v[low] + (v[high] - v[low]) * (at - low)


def bust_cuts(edge: list[dict]) -> dict[str, float]:
    """Each position's Bust% top-quartile cut among its rosterable players (the sheet's `_bust_cut`)."""
    out = {}
    for pos in POSITIONS:
        bust = [num(r.get("Bust%")) for r in week_plays.rosterable(edge) if r.get("Position") == pos]
        cut = _quantile([b for b in bust if b is not None], CHECK_BUST_QUANTILE)
        if cut is not None:
            out[pos] = cut
    return out


def check(pooled: list[dict], edge: list[dict]) -> list[tuple[dict, list[str]]]:
    """Pooled players whose numbers went bad, with why: bust odds in the position's top quartile, CalPts at
    least `CHECK_CALPTS_BELOW_PROJPTS` under TFFB's, a FADE↓ chip. (Listed OUT / Q is said by the panel.)"""
    cuts = bust_cuts(edge)
    out = []
    for r in pooled:
        why = []
        bust, cut = num(r.get("Bust%")), cuts.get(str(r.get("Position")))
        if bust is not None and cut is not None and bust >= cut:
            why.append(f"bust odds {bust:.0f}% (top quartile for {r.get('Position')})")
        cal, proj = num(r.get("CalPts")), num(r.get("ProjPts"))
        if cal is not None and proj is not None and cal <= proj - CHECK_CALPTS_BELOW_PROJPTS:
            why.append(f"CalPts {proj - cal:.1f} below TFFB")
        if CHECK_FADE_CHIP in str(r.get("Edge") or ""):
            why.append(f"{CHECK_FADE_CHIP} chip")
        if why:
            out.append((r, why))
    return out


WIDE_AT = 1.0  # a gap under this is a tie
WIDE_MAX = 4


def widest(pooled: list[dict]) -> list[tuple[dict, float]]:
    """The pooled players whose CalPts sits furthest from TFFB's points (a point or more), widest first."""
    out = []
    for r in pooled:
        cal, proj = num(r.get("CalPts")), num(r.get("ProjPts"))
        if cal is not None and proj is not None and abs(cal - proj) >= WIDE_AT:
            out.append((r, cal - proj))
    return sorted(out, key=lambda x: -abs(x[1]))[:WIDE_MAX]
