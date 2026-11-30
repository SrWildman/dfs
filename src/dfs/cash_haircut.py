"""The Lineups tab's Cash %, shown with a haircut until it tracks (Dec batch, item 8).

Every cash build Sam played is scored at the close (`data/contests/cash_shown.csv`: the Cash % shown for it,
and whether it cashed). Through Week 11 the shown number ran ahead of what happened: 30 builds over 4 weeks
were shown 72.8% on average and 19 of them cashed (63.3%). Until the shown number tracks, the Lineups tab
shows it times `realized / shown` over every scored build (0.87 today), and its label note says so. Nothing
ranks on it: the builds, late swap and the simulator use the raw probability; only the number on the Total row
is scaled.

**When it tracks.** `MIN_WEEKS` scored weeks or more and the gap (mean shown minus the cash rate, each week
weighted equally) within one standard error clustered by week (builds in one week share a slate and a line, so
they are not independent). Then the factor is 1 and the label says the Cash % tracks. A shown number BELOW
what happened is never scaled up: the factor is at most 1.

`cash_shown.csv` keeps the raw shown number (`p_cash_shown`, before the haircut), so the fit never feeds on
its
own output. Pure apart from `load`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from dfs.paths import CONTESTS_DIR

CASH_SHOWN_FILE = CONTESTS_DIR / "cash_shown.csv"
MIN_WEEKS = 6  # fewer scored weeks than this and the Cash % is not called tracking, whatever the gap
MIN_BUILDS = 10  # fewer scored builds than this: no haircut at all (nothing to fit)


@dataclass(frozen=True)
class Haircut:
    factor: float  # what the shown Cash % is multiplied by (1.0 = shown as simulated)
    builds: int
    weeks: int
    shown: float  # mean shown Cash % over the scored builds
    realized: float  # their cash rate
    gap: float  # mean over weeks of (shown - cash rate)
    se: float  # its standard error, clustered by week (nan with one week)

    @property
    def tracks(self) -> bool:
        return self.factor >= 1.0

    def note(self) -> str:
        """One line for the Cash % label's note and the sync summary."""
        if self.builds == 0:
            return "Cash % as simulated (no cash build scored yet)."
        record = (
            f"your {self.builds} scored cash builds over {self.weeks} week{'s' if self.weeks != 1 else ''} "
            f"were shown {self.shown:.0%} and cashed {self.realized:.0%}"
        )
        if self.tracks:
            return f"Cash % as simulated: {record}, so it tracks."
        return (
            f"Cash % shown x {self.factor:.2f} until it tracks: {record} (gap {self.gap:+.0%} a week, SE "
            f"{self.se:.0%}; it tracks at {MIN_WEEKS}+ weeks with the gap within one SE)."
        )


NONE = Haircut(1.0, 0, 0, math.nan, math.nan, math.nan, math.nan)


def fit(rows: pd.DataFrame) -> Haircut:
    """The haircut from `cash_shown.csv`'s rows (`week`, `shown`, `cashed`); `NONE` with too few builds."""
    if rows is None or rows.empty:
        return NONE
    frame = rows.assign(
        shown=pd.to_numeric(rows["shown"], errors="coerce"),
        cashed=rows["cashed"].map(lambda v: str(v).strip().lower() in ("true", "1", "1.0", "yes")),
    ).dropna(subset=["shown"])
    if frame.empty:
        return NONE
    weeks = frame.groupby(["season", "week"] if "season" in frame.columns else ["week"])
    per_week = weeks.apply(lambda g: g["shown"].mean() - g["cashed"].mean(), include_groups=False)
    n_weeks = len(per_week)
    gap = float(per_week.mean())
    se = float(per_week.std(ddof=1) / math.sqrt(n_weeks)) if n_weeks > 1 else math.nan
    shown, realized = float(frame["shown"].mean()), float(frame["cashed"].mean())
    tracks = n_weeks >= MIN_WEEKS and (math.isnan(se) or abs(gap) <= se)
    factor = 1.0
    if len(frame) >= MIN_BUILDS and not tracks and shown > 0 and realized < shown:
        factor = round(realized / shown, 2)
    return Haircut(factor, len(frame), n_weeks, shown, realized, gap, se)


def load(path: Path = CASH_SHOWN_FILE) -> Haircut:
    """The haircut on the saved file; `NONE` without one (fail soft: the Cash % is shown as simulated)."""
    try:
        return fit(pd.read_csv(path))
    except (OSError, ValueError, KeyError, pd.errors.EmptyDataError):
        return NONE
