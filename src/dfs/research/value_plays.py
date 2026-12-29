"""V1 (research/registry.toml): does ValAdj on CalPts point at players who beat their price better than
today's ValAdj on TFFB's ProjPts? Sam, 2026-12-09: "I need a good way to identify value plays each week and
who is good at their salary."

**The outcome, beat-price:** DK points minus what his salary buys at his position: one OLS line of `DkActual`
on `Salary` per position, pooled over every measured week's rosterable pool (an outcome, so the pooled fit is
no lookahead for the measures).

**The measures,** each from the week's own rows, with CalPts walk-forward (`calibration.calpts_for_week`: fit
only on the weeks before, so Week 2 counts): today's `ValAdj` (the blend on ProjPts, `derived.val_adj`), the
same blend on CalPts, `vs Price` (CalPts minus the slate's own pool-scoped price line, `derived.vs_price`),
CalPts per $1K, the ProjPts residual and TFFB's Val; and, for its sign, `xFP/$` and `PriceGap`
(`opportunity.attach_features`, cut at the week).

**The population:** the rosterable pool (`results_analysis.usable`, the repo's standard), every row with a
CalPts, the same rows for every measure.

**What is read:** the within-position Spearman with beat-price, the mean over positions per week, paired
against today's ValAdj with weeks as the unit; the top 3 per position per week and the top 2 (the cash view):
mean beat-price, hit 3x / 4x (DK points at least 3 / 4 x salary in $K); the cheap top 8 per week ($6,000 or
less); each position's own correlation. The bar is the registry's: new minus old above 0 by more than 2 SE,
and the top-3 / top-2 differences not below 0 by more than 1 SE.

Pure except `load` (the scored history and the research cache). `python -m dfs.research.value_plays [--write]`
prints the report, and `--write` saves it to `REPORT` (gitignored).
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from dfs.paths import REPO_ROOT

POSITIONS = ("QB", "RB", "WR", "TE", "DST")
TOP_N = 3
CASH_N = 2
CHEAP_MAX = 6000
CHEAP_N = 8
MIN_GROUP = 5  # a position-week needs this many rows for a rank correlation
SE_BAR = 2.0  # variants_tried 1
TOP_SE = 1.0  # "not worse at the top-N": not below 0 by more than 1 SE
REPORT = REPO_ROOT / "docs" / "research" / "value" / "V1_VALUE_PLAYS.md"

OLD, NEW = "ValAdj", "ValAdjCal"
# (column, label) in report order. Every measure is "higher = better value".
MEASURES: tuple[tuple[str, str], ...] = (
    (NEW, "ValAdj on CalPts"),
    (OLD, "ValAdj today (ProjPts)"),
    ("VsPrice", "vs Price (CalPts residual)"),
    ("CalPerK", "CalPts per $1K"),
    ("ProjResid", "ProjPts residual"),
    ("Val", "TFFB Val (ProjPts per $1K)"),
    ("xFP/$", "xFP/$"),
    ("PriceGap", "PriceGap"),
)


def beat_price(frame: pd.DataFrame) -> pd.Series:
    """`DkActual` minus a pooled within-position OLS line of `DkActual` on `Salary` (every row of `frame` at
    that position, all weeks). NaN where either is missing."""
    actual = pd.to_numeric(frame["DkActual"], errors="coerce")
    salary = pd.to_numeric(frame["Salary"], errors="coerce")
    out = pd.Series(np.nan, index=frame.index, dtype=float)
    for _pos, idx in frame.groupby("Position").groups.items():
        a, s = actual.loc[idx], salary.loc[idx]
        ok = a.notna() & s.notna()
        if ok.sum() < 2 or s[ok].nunique() < 2:
            continue
        slope, intercept = np.polyfit(s[ok].to_numpy(float), a[ok].to_numpy(float), 1)
        out.loc[idx] = a - (intercept + slope * s)
    return out


def week_measures(rows: pd.DataFrame) -> pd.DataFrame:
    """One week's rows (every listed player, `ProjPts`, `CalPts`, `Salary`, `Position`) with the measures
    added, each as the live sync computes it (`derived.val_adj` / `vs_price` against the rosterable pool by
    ProjPts)."""
    from dfs import derived

    out = rows.copy()
    proj = pd.to_numeric(out["ProjPts"], errors="coerce")
    cal = pd.to_numeric(out["CalPts"], errors="coerce")
    salary = pd.to_numeric(out["Salary"], errors="coerce")
    pos = out["Position"]
    pool = derived._rosterable_pool_mask(proj, pos)
    out[OLD] = derived.val_adj(proj, salary, pos, pool)
    playing = derived.calpts_pool(out)
    out[NEW] = derived.val_adj(cal.fillna(proj), salary, pos, playing)
    out["VsPrice"] = derived.vs_price(cal.fillna(proj), salary, pos, playing)
    out["ProjResid"] = derived.vs_price(proj, salary, pos, pool)
    out["CalPerK"] = cal / (salary / 1000)
    out["Val"] = proj / (salary / 1000)
    return out


def spearman(a: pd.Series, b: pd.Series) -> float:
    ok = a.notna() & b.notna()
    if ok.sum() < MIN_GROUP:
        return math.nan
    return float(a[ok].rank().corr(b[ok].rank()))


def week_rho(frame: pd.DataFrame, column: str) -> dict[int, float]:
    """Per week: the mean over positions of the within-position Spearman of `column` with `Beat`."""
    out = {}
    for week, wk in frame.groupby("week"):
        rhos = [spearman(g[column], g["Beat"]) for _, g in wk.groupby("Position")]
        rhos = [r for r in rhos if not math.isnan(r)]
        if rhos:
            out[int(week)] = float(np.mean(rhos))
    return out


def position_rho(frame: pd.DataFrame, column: str) -> dict[str, float]:
    """Per position: the mean over weeks of the within-week Spearman."""
    out = {}
    for pos in POSITIONS:
        part = frame[frame["Position"] == pos]
        rhos = [spearman(g[column], g["Beat"]) for _, g in part.groupby("week")]
        rhos = [r for r in rhos if not math.isnan(r)]
        out[pos] = float(np.mean(rhos)) if rhos else math.nan
    return out


def top_picks(frame: pd.DataFrame, column: str, n: int) -> pd.DataFrame:
    """Each week's and position's top `n` by `column` (ties: the higher salary, then the name)."""
    ranked = frame[frame[column].notna()].sort_values(
        ["week", "Position", column, "Salary", "Name"], ascending=[True, True, False, False, True]
    )
    return ranked.groupby(["week", "Position"]).head(n)


def cheap_picks(frame: pd.DataFrame, column: str) -> pd.DataFrame:
    """Each week's top `CHEAP_N` at `CHEAP_MAX` or less by `column`, across positions."""
    cheap = frame[(frame["Salary"] <= CHEAP_MAX) & frame[column].notna()]
    ranked = cheap.sort_values(["week", column, "Salary"], ascending=[True, False, False])
    return ranked.groupby("week").head(CHEAP_N)


def pick_summary(picks: pd.DataFrame) -> dict[str, float]:
    """n, mean beat-price, hit 3x / 4x rate of a set of picks."""
    per_k = picks["Salary"] / 1000
    return {
        "n": float(len(picks)),
        "beat": float(picks["Beat"].mean()) if len(picks) else math.nan,
        "hit3": float((picks["DkActual"] >= 3 * per_k).mean()) if len(picks) else math.nan,
        "hit4": float((picks["DkActual"] >= 4 * per_k).mean()) if len(picks) else math.nan,
    }


def by_week_beat(picks: pd.DataFrame) -> dict[int, float]:
    return {int(w): float(g["Beat"].mean()) for w, g in picks.groupby("week")}


@dataclass(frozen=True)
class Paired:
    """New minus old by week: mean, SE, weeks, how many weeks new was ahead."""

    diff: dict[int, float]

    @property
    def n(self) -> int:
        return len(self.diff)

    @property
    def mean(self) -> float:
        return float(np.mean(list(self.diff.values()))) if self.diff else math.nan

    @property
    def se(self) -> float:
        if self.n < 2:
            return math.nan
        return float(np.std(list(self.diff.values()), ddof=1) / math.sqrt(self.n))

    @property
    def ahead(self) -> int:
        return sum(v > 0 for v in self.diff.values())

    def text(self, unit: str = "") -> str:
        z = self.mean / self.se if self.se else math.nan
        lead = f"{self.mean:+.3f}{unit} (SE {self.se:.3f}, {z:+.1f} SE)"
        return f"{lead}, ahead in {self.ahead} of {self.n} weeks"


def paired(new: dict[int, float], old: dict[int, float]) -> Paired:
    return Paired({w: new[w] - old[w] for w in sorted(new) if w in old})


@dataclass
class Result:
    frame: pd.DataFrame
    weeks: list[int]
    rho: dict[str, dict[int, float]] = field(default_factory=dict)
    corr: Paired | None = None
    top: Paired | None = None
    cash: Paired | None = None
    passed: bool = False


def measure(frame: pd.DataFrame) -> Result:
    """Every number the report reads, from the measured rows (`Beat` and the measures present)."""
    weeks = sorted(int(w) for w in frame["week"].unique())
    res = Result(frame=frame, weeks=weeks)
    for column, _ in MEASURES:
        if column in frame.columns:
            res.rho[column] = week_rho(frame, column)
    res.corr = paired(res.rho[NEW], res.rho[OLD])

    def at_top(n: int) -> Paired:
        return paired(by_week_beat(top_picks(frame, NEW, n)), by_week_beat(top_picks(frame, OLD, n)))

    res.top, res.cash = at_top(TOP_N), at_top(CASH_N)
    res.passed = (
        res.corr.mean > SE_BAR * res.corr.se
        and not res.top.mean < -TOP_SE * res.top.se
        and not res.cash.mean < -TOP_SE * res.cash.se
    )
    return res


# ---------------------------------------------------------------------------------------------------------
# xFP/$'s sign
# ---------------------------------------------------------------------------------------------------------


def sign_check(frame: pd.DataFrame) -> list[str]:
    """Why xFP/$ ranks backwards: its rank correlation with beat-price against salary's own, and within
    salary thirds (position by position) so the ratio's pull toward the cheap end is held still."""
    lines = []
    if "xFP/$" not in frame.columns:
        return ["Not measured (run without the opportunity inputs)."]
    have = frame[frame["xFP/$"].notna()]
    if have.empty:
        return ["No xFP/$ for any measured row (the research cache or ffopportunity was missing)."]
    lines.append(
        f"Rows with xFP/$: {len(have)} (RB / WR / TE with 3+ games). "
        f"Rank corr with beat-price: xFP/$ {_mean_rho(have, 'xFP/$'):+.3f}, "
        f"salary {_mean_rho(have, 'Salary'):+.3f}, "
        f"xFP Szn {_mean_rho(have, 'xFP Szn'):+.3f}, PriceGap {_mean_rho(have, 'PriceGap'):+.3f}, "
        f"vs Price {_mean_rho(have, 'VsPrice'):+.3f}."
    )
    third = have.groupby(["week", "Position"])["Salary"].rank(pct=True).mul(3).apply(math.ceil).clip(1, 3)
    parts = []
    for t, label in ((1, "cheapest third"), (2, "middle"), (3, "dearest third")):
        sub = have[third == t]
        parts.append(f"{label} {_mean_rho(sub, 'xFP/$', min_group=4):+.3f}")
    lines.append("xFP/$ within salary thirds (week x position): " + ", ".join(parts) + ".")
    gap = have["xFP Szn"] - have["CalPts"]
    lines.append(
        f"Rank corr of (xFP Szn minus CalPts) with beat-price: "
        f"{_mean_rho(have.assign(_g=gap), '_g'):+.3f} (season role the projections already discount)."
    )
    return lines


def _mean_rho(frame: pd.DataFrame, column: str, *, min_group: int = MIN_GROUP) -> float:
    rhos = []
    for _, g in frame.groupby(["week", "Position"]):
        ok = g[column].notna() & g["Beat"].notna()
        if ok.sum() >= min_group:
            rhos.append(float(g.loc[ok, column].rank().corr(g.loc[ok, "Beat"].rank())))
    rhos = [r for r in rhos if not math.isnan(r)]
    return float(np.mean(rhos)) if rhos else math.nan


# ---------------------------------------------------------------------------------------------------------
# Loading (the scored history, CalPts walk-forward, the opportunity features)
# ---------------------------------------------------------------------------------------------------------


def load(
    season: int,
    *,
    scored: pd.DataFrame | None = None,
    opportunity: bool = True,
    say: Callable[[str], None] = print,
) -> pd.DataFrame:
    """The measured rows: each scored week from the second on, its measures computed on the whole week (every
    listed player), then kept to the usable rosterable pool with a CalPts, `Beat` added over them all.
    `scored` defaults to every scored week on disk; `opportunity` False leaves out xFP/$ and PriceGap (the
    close report's line needs neither). An empty frame when no week can be measured."""
    from dfs import calibration, results_update
    from dfs.results_analysis import usable

    if scored is None:
        scored = results_update.load_all_scored(season)
    if scored.empty or "week" not in scored.columns:
        return pd.DataFrame()
    weeks = sorted(int(w) for w in pd.to_numeric(scored["week"], errors="coerce").dropna().unique())
    shadow = calibration.configured_shadow()
    opp = _opportunity_loader(season, say) if opportunity else None
    parts = []
    for week in weeks[1:]:
        rows, _ = calibration.calpts_for_week(scored, week, season=season, shadow=shadow)
        if rows.empty:
            continue
        rows = week_measures(rows.reset_index(drop=True))
        if opp is not None:
            rows = rows.join(opp(rows, week))
        kept = usable(rows, "pool")
        parts.append(kept[pd.to_numeric(kept["CalPts"], errors="coerce").notna()])
    if not parts:
        return pd.DataFrame()
    frame = pd.concat(parts, ignore_index=True)
    for column in ("Salary", "DkActual", "CalPts", "ProjPts"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["Beat"] = beat_price(frame)
    return frame


def _opportunity_loader(season: int, say: Callable[[str], None]):  # noqa: ANN202
    """A function (week rows, week) -> `xFP Szn`, `xFP/$`, `PriceGap` index-aligned, cut at the week; all
    blank when the inputs cannot be read."""
    from dfs import opportunity, signals_data

    empty = lambda rows, week: pd.DataFrame(  # noqa: E731
        np.nan, index=rows.index, columns=["xFP Szn", "xFP/$", "PriceGap"]
    )
    try:
        data, _ = signals_data.load_current_data(season, refresh=False)
        notes: list[str] = []
        snaps, pbp, players = opportunity.read_research_frames(season, notes)
        weeks = data.ffo_weeks if data.ffo_weeks is not None else pd.DataFrame()
        games = opportunity.player_games(weeks, snaps, pbp, players)
    except Exception as e:  # noqa: BLE001 - the sign check is a side note
        say(f"xFP/$ skipped: {type(e).__name__}: {e}")
        return empty

    def attach(rows: pd.DataFrame, week: int) -> pd.DataFrame:
        keyed = rows.assign(RosterablePool=rows["RosterablePool"].astype(bool))
        feats = opportunity.attach_features(keyed, games, season, week)
        return feats[["xFP Szn", "xFP/$", "PriceGap"]]

    return attach


# ---------------------------------------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------------------------------------


def report(res: Result) -> str:
    f = res.frame
    lines = [
        "# V1: value plays, ValAdj on CalPts against today's ValAdj",
        "",
        f"Weeks {', '.join(map(str, res.weeks))} (2026, main slate), rosterable pool, rows with a CalPts: "
        f"n = {len(f)}. CalPts walk-forward per week. Beat-price = DK points minus a pooled within-position "
        "line of points on salary.",
        "",
        "## The bar (registered before reading)",
        "",
        f"- Rank correlation, ValAdj on CalPts minus today's, by week: {res.corr.text()}. "
        f"Needs > {SE_BAR:g} SE.",
        f"- Top {TOP_N} per position, beat-price new minus old by week: {res.top.text(' pts')}. "
        f"Needs not below -{TOP_SE:g} SE.",
        f"- Top {CASH_N} per position (cash): {res.cash.text(' pts')}. Needs not below -{TOP_SE:g} SE.",
        "",
        f"**Verdict: {'PASSES' if res.passed else 'DOES NOT PASS'}.**",
        "",
        "## Rank correlation with beat-price (mean over positions, then weeks)",
        "",
        "| Measure | Mean | vs today's ValAdj (by week) |",
        "|---|---|---|",
    ]
    old = res.rho[OLD]
    for column, label in MEASURES:
        if column not in res.rho or not res.rho[column]:
            continue
        r = res.rho[column]
        vs = "" if column == OLD else paired(r, old).text()
        lines.append(f"| {label} | {np.mean(list(r.values())):+.3f} | {vs} |")
    lines += ["", "## By week", "", "| Week | " + " | ".join(lbl for c, lbl in MEASURES[:4]) + " |"]
    lines.append("|---" * 5 + "|")
    for w in res.weeks:
        cells = [f"{res.rho[c].get(w, math.nan):+.3f}" for c, _ in MEASURES[:4]]
        lines.append(f"| {w} | " + " | ".join(cells) + " |")
    lines += ["", "## By position (mean of the weekly correlations)", ""]
    lines.append("| Measure | " + " | ".join(POSITIONS) + " |")
    lines.append("|---" * (len(POSITIONS) + 1) + "|")
    for column, label in MEASURES:
        if column not in f.columns or f[column].notna().sum() == 0:
            continue
        pr = position_rho(f, column)
        lines.append(f"| {label} | " + " | ".join(_fmt(pr[p]) for p in POSITIONS) + " |")
    lines += [
        "",
        "## The picks",
        "",
        f"Base hit-3x rate over every measured row: {(f['DkActual'] >= 3 * f['Salary'] / 1000).mean():.0%}.",
        "",
        "| Picks | Measure | n | Beat-price | Hit 3x | Hit 4x |",
        "|---|---|---|---|---|---|",
    ]
    for title, pick in (
        (f"Top {TOP_N} per position", lambda c: top_picks(f, c, TOP_N)),
        (f"Top {CASH_N} per position (cash)", lambda c: top_picks(f, c, CASH_N)),
        (f"Cheap top {CHEAP_N} (${CHEAP_MAX:,} or less)", lambda c: cheap_picks(f, c)),
    ):
        for column, label in MEASURES[:5]:
            s = pick_summary(pick(column))
            lines.append(
                f"| {title} | {label} | {s['n']:.0f} | {s['beat']:+.2f} | {s['hit3']:.0%} | {s['hit4']:.0%} |"
            )
    lines += ["", "### Top picks by position (top 3, beat-price)", ""]
    lines.append("| Measure | " + " | ".join(POSITIONS) + " |")
    lines.append("|---" * (len(POSITIONS) + 1) + "|")
    for column, label in MEASURES[:5]:
        picks = top_picks(f, column, TOP_N)
        cells = [_fmt(picks.loc[picks["Position"] == p, "Beat"].mean(), "+.2f") for p in POSITIONS]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines += ["", "## xFP/$'s sign", "", *[f"- {x}" for x in sign_check(f)], ""]
    return "\n".join(lines)


def _fmt(x: float, spec: str = "+.3f") -> str:
    return "" if x is None or (isinstance(x, float) and math.isnan(x)) else format(x, spec)


def main(argv: Sequence[str] | None = None) -> int:
    from dfs import nfl_calendar

    args = list(sys.argv[1:] if argv is None else argv)
    season = nfl_calendar.current_season()
    res = measure(load(season))
    text = report(res)
    print(text)
    if "--write" in args:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(text + "\n")
        print(f"wrote {REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
