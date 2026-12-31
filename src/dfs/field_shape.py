"""What the field will look like on paper, before lock: its middle and its middle half, for the Week page's
"Your lineups against the field" (`week_field.py`). Sam, 2026-12-30.

Three measures of a lineup, each on the numbers the page already shows: **points** (the nine's CalPts),
**ownership** (the nine's projected ownership added up, 1.50 = 150%) and **low** (how many of them are under
`LOW_OWN`). The field's own middle of each comes from projected ownership alone: a lineup drawn from the field
holds player i with chance `own_i`, so on average it projects `sum(own_i * CalPts_i)`, adds up to
`sum(own_i * own_i)` and holds `sum(own_i for own_i < LOW_OWN)` low-owned players. Real fields sit a little
off those sums, by an amount that has been steady: `SHIFT` is what to add for the bottom quarter, the middle
and the top quarter, the mean over Weeks 7-9 and 11-14 of 2026 (28 GPPs, 21,048 lineups; 35 double-ups,
91,243). Leaving one week out, the GPP middle misses by 1.2 points on average (3.4 at worst), the double-up
middle by 2.5 (5.2 at worst).

Those errors are at lock. Earlier in the week projected ownership is too flat and the middle comes out low: 2
to 3 points off in the last two days, 5 to 8 points too low before that. So until `SETTLED` before the first
kickoff, or before ownership is out, only the Default is used: the field's middle has sat `DEFAULT_GAP` points
under it at lock (`Field.rough`), and nothing is said about ownership.

Ownership is `GppOwn` for a GPP and `CashOwn` for a cash lineup. Information only. Pure: rows in, numbers
out."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta

from dfs.derived import OWNERSHIP_PUBLISHED_SUM_THRESHOLD
from dfs.lineup_state import CASH, GPP
from dfs.models import ROSTER_SLOTS
from dfs.player_join import normalize_name

LOW_OWN = 0.05  # "under 5%", the same cut the GPP table uses (`week_gpp`)
OWN_COLUMN = {GPP: "GppOwn", CASH: "CashOwn"}


@dataclass(frozen=True)
class Band:
    """The field's middle half (`lo` to `hi`) and its middle (`mid`, the median)."""

    lo: float
    mid: float
    hi: float


# kind -> measure -> (bottom quarter, middle, top quarter), added to the ownership-weighted sum
SHIFT: dict[str, dict[str, Band]] = {
    GPP: {
        "points": Band(-3.1, 1.5, 5.8),
        "own": Band(-0.43, -0.06, 0.32),
        "low": Band(-0.9, 0.1, 1.3),
    },
    CASH: {
        "points": Band(-4.2, 0.9, 3.8),
        "own": Band(-0.51, 0.34, 0.83),
        "low": Band(-0.9, -0.2, 1.1),
    },
}
DEFAULT_GAP = {GPP: 12.0, CASH: 4.5}  # the Default's CalPts at lock over the field's middle, the same weeks
MISS = {GPP: 1.2, CASH: 2.5}  # the middle's average miss in points at lock, one week left out
MISS_EARLY = {GPP: 2.6, CASH: 3.1}  # and 6 to 48 hours before it
AT_LOCK, SETTLED = timedelta(hours=6), timedelta(hours=48)  # before the first kickoff


@dataclass(frozen=True)
class Field:
    kind: str  # "gpp" / "cash"
    points: Band
    own: Band | None = None  # None before ownership is out
    low: Band | None = None
    rough: bool = False  # from the Default alone


@dataclass(frozen=True)
class Measures:
    """One finished lineup's own numbers; None where a player's number is missing."""

    points: float | None
    own: float | None
    low: int | None


def _num(value: object) -> float | None:
    try:
        out = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if out != out else out


def ownership(rows: Iterable[Mapping] | None, kind: str) -> dict[str, float]:
    """Normalised name -> projected ownership (a share) in this kind's field; {} until it is published."""
    out: dict[str, float] = {}
    for r in rows or []:
        own = _num(r.get(OWN_COLUMN[kind]))
        if own is not None:
            out.setdefault(normalize_name(r.get("Name")), own)
    return out if round(sum(out.values()), 6) >= OWNERSHIP_PUBLISHED_SUM_THRESHOLD else {}


def points(rows: Iterable[Mapping] | None) -> dict[str, float]:
    out: dict[str, float] = {}
    for r in rows or []:
        value = _num(r.get("CalPts"))
        if value is not None:
            out.setdefault(normalize_name(r.get("Name")), value)
    return out


def _shifted(base: float, by: Band, floor: float = 0.0) -> Band:
    return Band(*(max(floor, base + x) for x in (by.lo, by.mid, by.hi)))


def miss(kind: str, to_go: timedelta | None) -> float:
    """How far off the forecast's middle has been, on average, this long before the first kickoff."""
    return MISS[kind] if to_go is None or to_go <= AT_LOCK else MISS_EARLY[kind]


def forecast(
    rows: Sequence[Mapping] | None, kind: str, default: float | None = None, to_go: timedelta | None = None
) -> Field | None:
    """The field on paper, `to_go` before the first kickoff (None: at lock). From `default` (the Default cash
    lineup's CalPts now) until ownership is out and settled; None when there is neither."""
    settled = to_go is None or to_go <= SETTLED
    own, cal, shift = ownership(rows, kind) if settled else {}, points(rows), SHIFT[kind]
    if not own:
        if default is None:
            return None
        mid = default - DEFAULT_GAP[kind]
        by = shift["points"]
        return Field(kind, Band(mid + by.lo - by.mid, mid, mid + by.hi - by.mid), rough=True)
    scale = len(ROSTER_SLOTS) / sum(own.values())  # published ownership adds up to a little under nine
    return Field(
        kind,
        _shifted(sum(o * cal.get(k, 0.0) for k, o in own.items()) * scale, shift["points"]),
        _shifted(sum(o * o for o in own.values()) * scale, shift["own"]),
        _shifted(sum(o for o in own.values() if o < LOW_OWN) * scale, shift["low"]),
    )


def measures(names: Sequence[str], rows: Sequence[Mapping] | None, kind: str) -> Measures:
    """The three numbers for one lineup's names."""
    keys = [normalize_name(n) for n in names if n]
    own, cal = ownership(rows, kind), points(rows)
    pts = [cal.get(k) for k in keys]
    full = len(keys) == len(ROSTER_SLOTS)
    return Measures(
        sum(p or 0.0 for p in pts) if full and all(p is not None for p in pts) else None,
        sum(own.get(k, 0.0) for k in keys) if full and own else None,
        sum(1 for k in keys if own.get(k, 1.0) < LOW_OWN) if full and own else None,
    )
