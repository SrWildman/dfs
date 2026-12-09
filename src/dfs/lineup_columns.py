"""Lineups and Player Pool in one window: which columns stay visible, and the collapsed column groups that
fold the rest, one level deep.

Audit item 1 (Nov 2026, Sam approved it for Thanksgiving on): with Lineups in one half of a split screen, only
the columns he builds from show. Every other column folds into a collapsed column group (the +/- above the
column letters), so he can open any of them by hand. **Display only:** nothing moves, nothing is renamed and
nothing is deleted. December batch item 1 does the same for Player Pool (`POOL`).

**Visible on Lineups** (`VISIBLE`): the audit's 13 (Name, Pos., Team, Opp., DK Sal, Pts, CalPts, ValAdj, Ceil,
Own%, Flags, Edge, Leverage), plus two Sam added on Nov 23 when the audit's letters turned out to hide them:

- the scoreboard's columns (`sheet_lineup_sim.SIM_SLOT_HEADERS`: Val, ValAdj, Hit3x%, Boom%). Typical, Big
  night, Cash % and Top 1% sit on each Total row in those four columns, so folding them would hide the
  scoreboard ("Keep K-N visible");
- `Issues`, the one column that says a lineup is broken ("Keep Issues visible").

**Visible on Player Pool** (`POOL_VISIBLE`, December batch item 1): Pool, Name, Pos., Team, Opp., DK Sal,
CalPts, vs Price, ValAdj, Ceil, Own%, GppOwn, CashOwn, Flags, Edge, Used, In. `GppOwn` and `CashOwn` are not
linked onto Player Pool today (`derived.FIELD_OWN_COLUMNS` lives on EdgeRaw only), and `vs Price`
(2026-12-08) only once `dfs setup reorder-columns` has linked it, so they are `optional`: shown when the tab
has them, named as absent when it does not, never a reason to stop.

**One level of folds** (December batch item 2, "nested groups read as hidden data"): every group is depth 1.
The zone labels (`derived.ZONE_LABELS`: GAME, CEIL, MOVE, WX, USAGE) stay visible on both tabs: each is the
narrow header-only column right before its zone, and the zone's + sits on it
(`set_column_group_control_before`), so each zone opens with one click, under its own name. They are also what
keeps one zone's group from touching the next (Sheets merges touching groups of one depth into one).

**Folds** (`fold_runs`): every run of columns that is neither visible nor a zone label, found by header, never
by letter, so a column inserted later folds with its neighbours instead of shifting the fold onto the wrong
columns. A zone split by a visible column (Lineups' CEIL around `Leverage`) is two groups, each with its own
+. The hidden helpers after USAGE (`Id`, `Flag`, the `%ile` columns, `Player Key` / `Overflow`) have no label
of their own, so they share USAGE's group: one + opens both.

`sheet_lineup_columns` reads the header, applies this plan and reads it back."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from dfs.derived import ZONE_LABELS
from dfs.sheet_lineup_sim import SIM_SLOT_HEADERS
from dfs.sheets import column_letter

# The audit's 13 (Nov 2026), in the tab's order.
AUDIT_VISIBLE = (
    "Name",
    "Pos.",
    "Team",
    "Opp.",
    "DK Sal",
    "Pts",
    "CalPts",
    "ValAdj",
    "Ceil",
    "Own%",
    "Flags",
    "Edge",
    "Leverage",
)
ISSUES_HEADER = "Issues"
# What stays visible: the audit's 13, the scoreboard's columns and Issues (Sam, Nov 23).
VISIBLE: tuple[str, ...] = tuple(dict.fromkeys((*AUDIT_VISIBLE, *SIM_SLOT_HEADERS, ISSUES_HEADER)))

# Player Pool's visible columns (Sam, December batch item 1), by the tab's own header names: "Pos" is
# `Pos.`, "Opp" `Opp.`, "Salary" `DK Sal`, "Ceiling" `Ceil`; `Edge` is the chips column, not the `Edge ↗`
# link.
POOL_VISIBLE: tuple[str, ...] = (
    "Pool",
    "Name",
    "Pos.",
    "Team",
    "Opp.",
    "DK Sal",
    "CalPts",
    "vs Price",
    "ValAdj",
    "Ceil",
    "Own%",
    "GppOwn",
    "CashOwn",
    "Flags",
    "Edge",
    "Used",
    "In",
)
# EdgeRaw-only today: shown once linked. `vs Price` (2026-12-08) is linked by `dfs setup reorder-columns`.
POOL_OPTIONAL: tuple[str, ...] = ("GppOwn", "CashOwn", "vs Price")

# One group: 0-indexed first and last column (inclusive), depth (1 = outermost), collapsed.
Group = tuple[int, int, int, bool]


@dataclass(frozen=True)
class FoldSpec:
    """One tab's fold: the columns that stay visible, and those of them that may be absent."""

    name: str  # for messages: "Lineups" / "Player Pool"
    visible: tuple[str, ...]
    optional: tuple[str, ...] = ()

    @property
    def shown(self) -> frozenset[str]:
        """Every header that stays out of the folds: the visible columns and the zone labels."""
        return frozenset((*self.visible, *ZONE_LABELS))


LINEUPS = FoldSpec("Lineups", VISIBLE)
POOL = FoldSpec("Player Pool", POOL_VISIBLE, POOL_OPTIONAL)


class LineupColumnsError(ValueError):
    """The header is missing a column that should stay visible (nothing is written)."""


def missing_visible(header: Sequence[str], spec: FoldSpec = LINEUPS) -> list[str]:
    """The required visible names (not `optional`) the header does not have."""
    names = {str(h).strip() for h in header}
    return [name for name in spec.visible if name not in names and name not in spec.optional]


def absent_optional(header: Sequence[str], spec: FoldSpec = LINEUPS) -> list[str]:
    """The `optional` visible names the header does not have (shown once the tab has them)."""
    names = {str(h).strip() for h in header}
    return [name for name in spec.optional if name not in names]


def fold_runs(header: Sequence[str], spec: FoldSpec = LINEUPS) -> list[tuple[int, int]]:
    """Each run of columns to fold (0-indexed, inclusive): every header cell that is neither visible nor a
    zone label, blank ones included, grouped into contiguous runs. Raises `LineupColumnsError` when a required
    visible column is missing, since the runs would then swallow it silently."""
    missing = missing_visible(header, spec)
    if missing:
        raise LineupColumnsError(
            f"the {spec.name} header has no {', '.join(missing)} column; nothing folded (`dfs doctor` checks "
            "the column order)"
        )
    keep = spec.shown
    runs: list[tuple[int, int]] = []
    for i, name in enumerate(header):
        if str(name).strip() in keep:
            continue
        if runs and runs[-1][1] == i - 1:
            runs[-1] = (runs[-1][0], i)
        else:
            runs.append((i, i))
    return runs


def group_plan(header: Sequence[str], spec: FoldSpec = LINEUPS) -> list[Group]:
    """Every column group the tab should have: each fold run, depth 1, collapsed. No group sits inside
    another, and no two touch (a visible column or a zone label is always between them)."""
    return [(first, last, 1, True) for first, last in fold_runs(header, spec)]


def visible_names(header: Sequence[str], spec: FoldSpec = LINEUPS) -> list[str]:
    """The header names the plan leaves showing, in the tab's order."""
    keep = spec.shown
    return [str(name).strip() for name in header if str(name).strip() in keep]


def span_text(header: Sequence[str], first: int, last: int) -> str:
    """`G AggPts` for one column, `X-Z Games..Edge ↗ (3)` for a run."""
    if first == last:
        return f"{column_letter(first)} {header[first]}"
    return (
        f"{column_letter(first)}-{column_letter(last)} {header[first]}..{header[last]} ({last - first + 1})"
    )


def visible_columns(header: Sequence[str], hidden: Sequence[bool]) -> list[str]:
    """The header names whose column is not hidden (`hidden` is index-aligned; a missing entry counts as
    shown)."""
    return [str(name).strip() for i, name in enumerate(header) if not (i < len(hidden) and hidden[i])]
