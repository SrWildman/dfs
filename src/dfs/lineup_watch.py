"""One note on built lineups, never a filter (Sam, 2026-10-19): **Overused**, a player in more than
`OVERUSE_SHARE` of the built lineups (needs `MIN_LINEUPS` built: with two lineups every shared player is
"50%"). Week 6: Bijan and London were in 13 of 15 and sank the set. A lineup's total ownership is shown and
never judged (expert review, item 10).

Pure functions; the sheet carries the same check as an Issues note under a lineup's Total row
(`sheet_style._overuse_formula`).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

OVERUSE_SHARE = 0.5
MIN_LINEUPS = 3


def overused(lineups: Sequence[Sequence[str]]) -> list[tuple[str, int, int]]:
    """`(name, lineups holding him, lineups built)` for every player in more than `OVERUSE_SHARE` of the built
    (complete, nine-name) lineups, most used first. Empty below `MIN_LINEUPS`."""
    built = [[n for n in lineup if n] for lineup in lineups]
    built = [lineup for lineup in built if len(lineup) == 9]
    if len(built) < MIN_LINEUPS:
        return []
    uses = Counter(name for lineup in built for name in set(lineup))
    over = [(n, c, len(built)) for n, c in uses.items() if c / len(built) > OVERUSE_SHARE]
    return sorted(over, key=lambda t: (-t[1], t[0]))


def overuse_line(over: list[tuple[str, int, int]]) -> str:
    if not over:
        return ""
    shown = ", ".join(f"{n} ({c} of {total})" for n, c, total in over[:6])
    more = f" and {len(over) - 6} more" if len(over) > 6 else ""
    return f"In more than half of your built lineups: {shown}{more}. One bad game sinks them all together."
