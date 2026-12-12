"""Lineups and Player Pool in one window: which columns stay visible, and the collapsed column groups that
fold the rest, one level deep.

Audit item 1 (Nov 2026, Sam approved it for Thanksgiving on): with Lineups in one half of a split screen, only
the columns he builds from show. Every other column folds into a collapsed column group (the +/- above the
column letters), so he can open any of them by hand. **Display only:** nothing moves, nothing is renamed and
nothing is deleted. December batch item 1 does the same for Player Pool (`POOL`).

**Visible on Lineups** (`VISIBLE`, usability build PR C, 2026-12-10): what he decides with, in the tab's
order: Name, Pos., Team, Opp., DK Sal, CalPts, vs Price, CashOwn, GppOwn, then Avail, Flags, Edge and Issues.
The scoreboard (Typical, Big night, Cash chance, Top 1%) sits on each Total row in vs Price, Avail, Flags and
Edge (`sheet_lineup_sim.SIM_SLOT_HEADERS`), so it shows too; the Total row's CashOwn and GppOwn are the
lineup's ownership sums.

**Visible on Player Pool** (`POOL_VISIBLE`): Pool, Name, Pos., Team, Opp., DK Sal, CalPts, vs Price, CashOwn,
GppOwn, Ceil, then Used. Flags, Edge, Own% and Avail are one fold, right after Ceil; In is one after Used.

**A sheet without the build columns yet** (`sheet_columns.BUILD_COLUMNS`; `dfs setup build-columns` adds them)
keeps the fold it had (`LEGACY`): its scoreboard is still in Val, ValAdj, Hit3x% and Boom%, and folding those
would hide it.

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
from dfs.sheet_columns import BUILD_COLUMNS
from dfs.sheet_lineup_sim import LEGACY_SLOT_HEADERS, SIM_SLOT_HEADERS
from dfs.sheets import column_letter

ISSUES_HEADER = "Issues"
# Lineups: what he decides with, then the scoreboard's fourth column (Avail) and Issues. Every column a
# scoreboard number sits in is here.
VISIBLE: tuple[str, ...] = tuple(
    dict.fromkeys(
        (
            "Name",
            "Pos.",
            "Team",
            "Opp.",
            "DK Sal",
            "CalPts",
            "vs Price",
            "CashOwn",
            "GppOwn",
            *SIM_SLOT_HEADERS,
            ISSUES_HEADER,
        )
    )
)

# Player Pool, by the tab's own header names ("Pos" is `Pos.`, "Salary" `DK Sal`, "Ceiling" `Ceil`).
POOL_VISIBLE: tuple[str, ...] = (
    "Pool",
    "Name",
    "Pos.",
    "Team",
    "Opp.",
    "DK Sal",
    "CalPts",
    "vs Price",
    "CashOwn",
    "GppOwn",
    "Ceil",
    "Used",
)

# The fold of a sheet that has no build columns yet (the December batch's): the scoreboard there is in Val,
# ValAdj, Hit3x% and Boom%.
LEGACY_VISIBLE: tuple[str, ...] = (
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
    *LEGACY_SLOT_HEADERS,
    ISSUES_HEADER,
)
LEGACY_POOL_VISIBLE: tuple[str, ...] = (
    "Pool",
    "Name",
    "Pos.",
    "Team",
    "Opp.",
    "DK Sal",
    "CalPts",
    "ValAdj",
    "Ceil",
    "Own%",
    "Flags",
    "Edge",
    "Used",
    "In",
)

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
POOL = FoldSpec("Player Pool", POOL_VISIBLE)
LEGACY = {
    LINEUPS: FoldSpec("Lineups", LEGACY_VISIBLE, BUILD_COLUMNS),
    POOL: FoldSpec("Player Pool", LEGACY_POOL_VISIBLE, BUILD_COLUMNS),
}


def spec_for(header: Sequence[str], spec: FoldSpec) -> FoldSpec:
    """The fold for this sheet: `spec`, or its legacy one while the tab has no build columns."""
    names = {str(h).strip() for h in header}
    return spec if set(BUILD_COLUMNS) <= names else LEGACY.get(spec, spec)


class LineupColumnsError(ValueError):
    """The header is missing a column that should stay visible (nothing is written)."""


def missing_visible(header: Sequence[str], spec: FoldSpec = LINEUPS) -> list[str]:
    """The required visible names (not `optional`) the header does not have."""
    spec = spec_for(header, spec)
    names = {str(h).strip() for h in header}
    return [name for name in spec.visible if name not in names and name not in spec.optional]


def absent_optional(header: Sequence[str], spec: FoldSpec = LINEUPS) -> list[str]:
    """The `optional` visible names the header does not have (shown once the tab has them)."""
    names = {str(h).strip() for h in header}
    return [name for name in spec_for(header, spec).optional if name not in names]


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
    keep = spec_for(header, spec).shown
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
    keep = spec_for(header, spec).shown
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
