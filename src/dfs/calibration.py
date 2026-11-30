"""`CalPts`: a calibrated ensemble projection, and the expanding-window backtest that judges it.

Pure and offline-testable: every function takes dataframes, none reads a file or the network. The
callers (`results_loop` for the backfill, Model Check, later the sync) own the disk.

**Why it exists.** On Weeks 1-4 TFFB ranks players about as well as anything (within position-week
Spearman .48), but its error is mostly a LEVEL bias that depends on position x salary: it runs high
on cheap RBs and WRs and low on the expensive ones. Cash value plays lean on exactly those cheap
players. Fixing the level is the cheapest large win, so `CalPts` is "the sources, corrected for the
bias we have already measured, then averaged".

**Method** (every number is a named constant below, never a literal in the maths):

1. Salary tiers per position (`CAL_SALARY_TIERS`); a cell is (position, tier).
2. Per source and cell, `bias = sum(actual - source) / (n + CAL_SHRINK_K)`: empirical-Bayes
   shrinkage toward 0, the same for every source. n = 0 gives 0, n = 10 keeps 25% of the raw mean,
   n = 30 keeps 50%, n = 160 keeps 84%.
   `calibrated_source = source + bias`.
3. Per position, source weights from the inverse MSE of the calibrated sources, shrunk toward equal
   weights: `w = (n * w_invmse + CAL_WEIGHT_K * w_equal) / (n + CAL_WEIGHT_K)`. The MSE is measured
   on the training rows where EVERY source exists (comparing sources on different players would
   compare players, not sources) and n is that row count. A player's own weights are renormalised
   over the sources he actually has.
4. `CalPts = sum(w * calibrated_source)`, rounded to 0.1.

**Shadow sources.** A source named in `[projection] shadow_sources` (`ShadowPolicy`) is scored by Model
Check from its first week but is NOT in the blend until it has `shadow_min_weeks` scored weeks in the
training rows (a week counts when the source rated at least `SHADOW_MIN_ROWS_PER_WEEK` players in it).
`fit` drops a source that is not yet active BEFORE any maths runs, so while it is in shadow `CalPts` is
byte-identical to a table that does not have the column at all (`tests/test_calibration.py` asserts it).
Once active it goes through steps 2-4 like every other source.

**No lookahead, ever.** `fit` takes the scored table and `before_week`, and uses only weeks
strictly before it, rosterable pool, `Status == "scored"`. Week 1 has no history, so its `CalPts`
is `AggPts` exactly. `tests/test_calibration.py` changes a week's actuals and asserts nothing in
that week's `CalPts` moves.

Players outside the rosterable pool get the same cell bias: they come from the same salary
distribution, and a backup's bias is the cell's bias.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from dfs.config import SHADOW_MIN_WEEKS_DEFAULT, SHADOW_SOURCES_DEFAULT
from dfs.results_analysis import _spearman, usable

POSITIONS = ["QB", "RB", "WR", "TE", "DST"]
# Upper edges of each position's salary tiers (a salary equal to an edge belongs to the HIGHER tier):
# QB <$5.5k / 5.5-6.5k / 6.5k+; RB and WR <$4.5k / 4.5-6k / 6-7.5k / 7.5k+; TE <$3.5k / 3.5-5k / 5k+;
# DST <$2.8k / 2.8k+. From the planning session's prototype (Weeks 1-4, TFFB runs 3.1 points high on
# RBs under $4.5k and 4.8 low on WRs at $7.5k+).
CAL_SALARY_TIERS = {
    "QB": (5500, 6500),
    "RB": (4500, 6000, 7500),
    "WR": (4500, 6000, 7500),
    "TE": (3500, 5000),
    "DST": (2800,),
}
# Pseudo-observations pulling a cell's bias toward 0. 30 (was 40): Weeks 2-4 walk-forward MAE 4.99 -> 4.97,
# rho .517 unchanged; a thin cell (n = 11) now keeps 27% of its raw miss instead of 22%.
CAL_SHRINK_K = 30
CAL_WEIGHT_K = 100  # pseudo-rows pulling the source weights toward equal
CAL_DECIMALS = 1
# The projection sources the ensemble blends, as columns of the scored table. `ProjPts` is TFFB's own.
# UM (`UmPts`, the `dfs.model` mean, blank outside its training population) is NOT in the blend: the research
# found it adds nothing (MAE 5.29 -> 5.26, rho .446 -> .442; docs/RESEARCH.md), so it is tracked in the Model
# Check race as its own row and `UM_SOURCE` names its column there.
TFFB_SOURCE = "ProjPts"
UM_SOURCE = "UmPts"
CAL_SOURCES = ("ProjPts", "SleeperPts", "FantasyProsPts")
SOURCE_LABELS = {
    "ProjPts": "TFFB",
    "SleeperPts": "Sleeper",
    "FantasyProsPts": "FantasyPros",
    "UmPts": "UM",
    "EspnPts": "ESPN",
    "PropPts": "Props",
}
# A shadow source's week only counts as "scored" when it rated at least this many players that week: a stray
# handful of rows (a partial props pull, one position) is not a week of evidence.
SHADOW_MIN_ROWS_PER_WEEK = 20
# Positions whose CalPts is AggPts, the plain mean of the DK-scored sources (Dec batch, item 9; Sam: "use
# AggPts for QB and TE unless that is worse by 1 SE walk-forward"). QB, walk-forward Weeks 2-11 (9 weeks, 217
# players): AggPts' MAE is 0.060 better (SE 0.027, better in 7 of 9 weeks), rank correlation +0.004 (SE
# 0.012), squared error 0.68 better (SE 0.40): not worse, so QB uses it. TE (269 players): MAE 0.040 better
# (SE 0.042) but squared error 0.62 WORSE (SE 0.41, 1.5 SE; better in 2 of 9 weeks): held for Sam's call.
AGGPTS_POSITIONS: tuple[str, ...] = ("QB",)
_EPS = 1e-9


def tier_labels(position: str) -> list[str]:
    """Human labels for a position's tiers, low to high: ['<$4.5k', '$4.5-6k', '$6-7.5k', '$7.5k+']."""
    edges = CAL_SALARY_TIERS.get(position, ())
    if not edges:
        return []

    def k(value: float) -> str:
        return f"{value / 1000:g}k"

    labels = [f"<${k(edges[0])}"]
    labels += [f"${low / 1000:g}\u2013{k(high)}" for low, high in zip(edges, edges[1:], strict=False)]
    labels.append(f"${k(edges[-1])}+")
    return labels


def tier_index(position: pd.Series, salary: pd.Series) -> pd.Series:
    """Each row's tier number within its position (0 = cheapest); -1 when the position has no tiers or
    the salary is missing."""
    out = pd.Series(-1, index=position.index, dtype=int)
    salary = pd.to_numeric(salary, errors="coerce")
    for pos, edges in CAL_SALARY_TIERS.items():
        mask = (position == pos) & salary.notna()
        out[mask] = np.searchsorted(np.array(edges, dtype=float), salary[mask].to_numpy(), side="right")
    return out


@dataclass(frozen=True)
class ShadowPolicy:
    """Which projection columns are tracked but kept out of the CalPts blend, and how many scored weeks
    each needs first. The defaults are `[projection]`'s defaults (`config.py`); callers with a config pass
    `configured_shadow()`. Pass `ShadowPolicy(sources=())` to switch the gating off."""

    sources: tuple[str, ...] = tuple(SHADOW_SOURCES_DEFAULT)
    min_weeks: int = SHADOW_MIN_WEEKS_DEFAULT
    min_rows_per_week: int = SHADOW_MIN_ROWS_PER_WEEK


DEFAULT_SHADOW = ShadowPolicy()


def configured_shadow() -> ShadowPolicy:
    """The policy from `config.toml`'s `[projection]`, or the defaults when there is no usable config
    (tests, a fresh checkout). The one place this module touches the config file."""
    from dfs.config import ConfigError, load_config

    try:
        cfg = load_config().projection
    except ConfigError:
        return DEFAULT_SHADOW
    return ShadowPolicy(sources=tuple(cfg.shadow_sources), min_weeks=cfg.shadow_min_weeks)


def shadow_scored_weeks(train: pd.DataFrame, source: str, policy: ShadowPolicy = DEFAULT_SHADOW) -> int:
    """How many weeks of `train` (already the strictly-earlier, scored, rosterable-pool rows) `source`
    rated at least `policy.min_rows_per_week` players in."""
    if train.empty or source not in train.columns:
        return 0
    rated = pd.to_numeric(train[source], errors="coerce").notna()
    per_week = rated.groupby(pd.to_numeric(train["week"], errors="coerce")).sum()
    return int((per_week >= policy.min_rows_per_week).sum())


def resolve_sources(
    train: pd.DataFrame, sources: tuple[str, ...], policy: ShadowPolicy = DEFAULT_SHADOW
) -> tuple[str, ...]:
    """The blend for this fit: `sources` minus any shadow source that has not earned its place yet, plus
    any shadow source that has (and is not already listed). Order: the caller's sources, then newly
    active shadows in policy order."""
    kept = [s for s in sources if s not in policy.sources]
    kept += [
        s
        for s in sources
        if s in policy.sources and shadow_scored_weeks(train, s, policy) >= policy.min_weeks
    ]
    earned = [
        s
        for s in policy.sources
        if s not in sources
        and s not in CAL_SOURCES
        and shadow_scored_weeks(train, s, policy) >= policy.min_weeks
    ]
    return tuple(dict.fromkeys([*kept, *earned]))


@dataclass(frozen=True)
class Calibration:
    """What `fit` learned. `bias` is keyed (source, position, tier) and already shrunk; `counts` holds the
    n behind each cell; `weights` is position -> source -> weight (summing to 1 over `sources`)."""

    sources: tuple[str, ...]
    bias: dict[tuple[str, str, int], float] = field(default_factory=dict)
    counts: dict[tuple[str, str, int], int] = field(default_factory=dict)
    weights: dict[str, dict[str, float]] = field(default_factory=dict)
    weight_rows: dict[str, int] = field(default_factory=dict)
    train_rows: int = 0
    weeks: tuple[int, ...] = ()

    @property
    def is_empty(self) -> bool:
        """True with no training rows at all (Week 1): `CalPts` is then `AggPts`."""
        return self.train_rows == 0


def shrunk_bias(residual_sum: float, n: int, k: float = CAL_SHRINK_K) -> float:
    """`sum(actual - source) / (n + k)`. 0 at n = 0; the raw mean times n/(n+k) otherwise."""
    return residual_sum / (n + k) if (n + k) > 0 else 0.0


def blended_weight(w_invmse: float, w_equal: float, n: int, k: float = CAL_WEIGHT_K) -> float:
    """`(n * w_invmse + k * w_equal) / (n + k)`: equal weights at n = 0, the inverse-MSE weight as n grows."""
    return (n * w_invmse + k * w_equal) / (n + k)


def training_rows(scored: pd.DataFrame, before_week: int, season: int | None = None) -> pd.DataFrame:
    """The rows `fit` may learn from: weeks strictly BEFORE `before_week`, rosterable pool, scored,
    with a known actual. This is the only place the no-lookahead rule is enforced."""
    if scored is None or scored.empty:
        return pd.DataFrame()
    df = scored[pd.to_numeric(scored["week"], errors="coerce") < before_week]
    if season is not None and "season" in df.columns:
        df = df[df["season"] == season]
    df = df[df["RosterablePool"].astype(bool) & (df["Status"] == "scored")]
    return df[pd.to_numeric(df["DkActual"], errors="coerce").notna()].copy()


def fit(
    scored: pd.DataFrame,
    *,
    before_week: int,
    season: int | None = None,
    sources: tuple[str, ...] = CAL_SOURCES,
    shadow: ShadowPolicy | None = None,
) -> Calibration:
    """Learn the cell biases and the position weights from weeks `< before_week` only. A shadow source
    (see `ShadowPolicy`) is left out until it has enough scored weeks; a source that is out takes no part
    in any of the maths below, so its column cannot move a single weight or bias."""
    train = training_rows(scored, before_week, season)
    sources = resolve_sources(train, sources, shadow or DEFAULT_SHADOW)
    sources = tuple(s for s in sources if train.empty or s in train.columns)
    if train.empty:
        return Calibration(sources=tuple(sources))
    train["_tier"] = tier_index(train["Position"], train["Salary"])
    actual = pd.to_numeric(train["DkActual"], errors="coerce")

    bias: dict[tuple[str, str, int], float] = {}
    counts: dict[tuple[str, str, int], int] = {}
    for source in sources:
        value = pd.to_numeric(train[source], errors="coerce")
        have = value.notna() & (train["_tier"] >= 0)
        residual = (actual - value)[have]
        grouped = residual.groupby([train.loc[have, "Position"], train.loc[have, "_tier"]])
        for (position, tier), total in grouped.sum().items():
            n = int(grouped.size()[(position, tier)])
            bias[(source, str(position), int(tier))] = shrunk_bias(float(total), n)
            counts[(source, str(position), int(tier))] = n

    weights: dict[str, dict[str, float]] = {}
    weight_rows: dict[str, int] = {}
    equal = 1.0 / len(sources) if sources else 0.0
    for position in POSITIONS:
        part = train[train["Position"] == position]
        common = part.dropna(subset=list(sources)) if sources else part
        n = len(common)
        weight_rows[position] = n
        if n == 0:
            weights[position] = {s: equal for s in sources}
            continue
        mse = {}
        for source in sources:
            calibrated = common[source].astype(float) + [
                bias.get((source, position, int(t)), 0.0) for t in common["_tier"]
            ]
            mse[source] = float(((pd.to_numeric(common["DkActual"]) - calibrated) ** 2).mean())
        inverse = {s: 1.0 / max(m, _EPS) for s, m in mse.items()}
        total = sum(inverse.values())
        weights[position] = {s: blended_weight(inverse[s] / total, equal, n) for s in sources}

    return Calibration(
        sources=tuple(sources),
        bias=bias,
        counts=counts,
        weights=weights,
        weight_rows=weight_rows,
        train_rows=len(train),
        weeks=tuple(sorted(int(w) for w in train["week"].unique())),
    )


def calibrated_sources(frame: pd.DataFrame, calibration: Calibration) -> pd.DataFrame:
    """Each source plus its cell bias, one column per source (NaN where the source is NaN)."""
    tiers = tier_index(frame["Position"], frame["Salary"])
    out = pd.DataFrame(index=frame.index)
    for source in calibration.sources:
        if source not in frame.columns:
            out[source] = np.nan
            continue
        shift = [
            calibration.bias.get((source, pos, int(t)), 0.0) if t >= 0 else 0.0
            for pos, t in zip(frame["Position"], tiers, strict=True)
        ]
        out[source] = pd.to_numeric(frame[source], errors="coerce") + np.array(shift)
    return out


def predict(frame: pd.DataFrame, calibration: Calibration) -> pd.Series:
    """`CalPts` per row. With no history (`calibration.is_empty`) it is `AggPts`; otherwise the
    weighted mean of the calibrated sources the player has, weights renormalised over those sources,
    rounded to 0.1, except at `AGGPTS_POSITIONS` (QB), where it is `AggPts` whenever he has one. A player
    with no source at all is NaN, never 0."""
    if calibration.is_empty:
        if "AggPts" in frame.columns:
            return pd.to_numeric(frame["AggPts"], errors="coerce")
        return pd.Series(np.nan, index=frame.index)
    cal = calibrated_sources(frame, calibration)
    weight = pd.DataFrame(
        {
            s: frame["Position"].map(lambda p, s=s: calibration.weights.get(p, {}).get(s, 0.0))
            for s in calibration.sources
        },
        index=frame.index,
    )
    present = cal.notna()
    masked = weight.where(present, 0.0)
    total = masked.sum(axis=1)
    value = (cal.fillna(0.0) * masked).sum(axis=1) / total.where(total > 0)
    if AGGPTS_POSITIONS and "AggPts" in frame.columns:
        agg = pd.to_numeric(frame["AggPts"], errors="coerce")
        use = frame["Position"].isin(AGGPTS_POSITIONS) & agg.notna()
        value = value.where(~use, agg)
    return value.round(CAL_DECIMALS)


@dataclass(frozen=True)
class GapExplanation:
    """Why one player's `CalPts` differs from TFFB's `ProjPts`, in two parts that add up to the gap.

    `bias` is the part that comes from the measured (shrunk) cell biases, weighted by the player's own source
    weights; `sources` is the rest, the other sources disagreeing with TFFB. `n` and `raw_bias` describe
    TFFB's own cell (the rows behind it and its unshrunk mean miss, actual minus TFFB)."""

    bias: float
    sources: float
    n: int
    raw_bias: float | None
    cell: str
    present: tuple[str, ...]  # the non-TFFB sources he has, as SOURCE_LABELS names
    higher: tuple[str, ...]  # of those, the ones above TFFB
    lower: tuple[str, ...]
    missing: tuple[str, ...]  # sources he lacks (TFFB included, in which case there is no gap to explain)


def explain_gap(row: pd.Series, fitted: Calibration | None) -> GapExplanation | None:
    """Split `CalPts - ProjPts` for one player into the bias part and the sources part. None when there is
    nothing to explain (no projection to compare, or no calibration was fitted)."""
    tffb = pd.to_numeric(row.get(TFFB_SOURCE), errors="coerce")
    cal = pd.to_numeric(row.get("CalPts"), errors="coerce")
    if fitted is None or pd.isna(tffb) or pd.isna(cal):
        return None
    position, salary = row["Position"], row["Salary"]
    tier = int(tier_index(pd.Series([position]), pd.Series([salary])).iloc[0])
    values = {s: pd.to_numeric(row.get(s), errors="coerce") for s in fitted.sources}
    present = [s for s, v in values.items() if pd.notna(v)]
    raw_weight = {s: fitted.weights.get(position, {}).get(s, 0.0) for s in present}
    total = sum(raw_weight.values())
    bias = 0.0
    if total > 0 and tier >= 0 and position not in AGGPTS_POSITIONS:  # AggPts carries no bias correction
        bias = sum(raw_weight[s] / total * fitted.bias.get((s, position, tier), 0.0) for s in present)
    key = (TFFB_SOURCE, position, tier)
    n = fitted.counts.get(key, 0)
    raw = fitted.bias[key] * (n + CAL_SHRINK_K) / n if n else None
    cell = f"{position}s {tier_labels(position)[tier]}" if tier >= 0 and tier_labels(position) else position
    others = [s for s in present if s != TFFB_SOURCE]
    higher = tuple(SOURCE_LABELS[s] for s in others if values[s] > tffb)
    lower = tuple(SOURCE_LABELS[s] for s in others if values[s] < tffb)
    missing = tuple(SOURCE_LABELS[s] for s in fitted.sources if s not in present)
    gap = float(cal - tffb)
    return GapExplanation(
        bias=round(bias, 1) if fitted.train_rows else 0.0,
        sources=round(gap - (round(bias, 1) if fitted.train_rows else 0.0), 1),
        n=n,
        raw_bias=raw,
        cell=cell,
        present=tuple(SOURCE_LABELS[s] for s in others),
        higher=higher,
        lower=lower,
        missing=missing,
    )


def calpts_for_week(
    scored: pd.DataFrame,
    week: int,
    *,
    season: int | None = None,
    sources: tuple[str, ...] = CAL_SOURCES,
    shadow: ShadowPolicy | None = None,
) -> tuple[pd.DataFrame, Calibration]:
    """The week's own rows with a `CalPts` column, fit only on weeks before it."""
    rows = scored[pd.to_numeric(scored["week"], errors="coerce") == week].copy()
    if season is not None and "season" in rows.columns:
        rows = rows[rows["season"] == season].copy()
    calibration = fit(scored, before_week=week, season=season, sources=sources, shadow=shadow)
    if rows.empty:
        rows["CalPts"] = pd.Series(dtype=float)
        return rows, calibration
    rows["CalPts"] = predict(rows, calibration)
    return rows, calibration


# ---------------------------------------------------------------------------------------------
# Backtest
# ---------------------------------------------------------------------------------------------

BACKTEST_COLUMNS = ["Source", "Position", "n", "Rho", "MAE", "Bias"]
# (label, column) pairs: the race on every usable row, and with UM beside it (rows UM rates only).
PROJECTIONS = (("TFFB", "ProjPts"), ("AggPts", "AggPts"), ("CalPts", "CalPts"))
PROJECTIONS_WITH_UM = (("TFFB", "ProjPts"), ("AggPts", "AggPts"), ("UM", UM_SOURCE), ("CalPts", "CalPts"))


def score_predictions(frame: pd.DataFrame, columns: tuple[tuple[str, str], ...]) -> pd.DataFrame:
    """Per projection column and position (plus "All"): n, within position-week Spearman, MAE and mean
    bias (actual - projected). `frame` needs `week`, `Position`, `DkActual` and each column. Only rows
    where EVERY listed column exists are scored, so the columns compare on the same players. Rho is the
    n-weighted mean over position-week groups of at least 5 players."""
    needed = [c for _, c in columns]
    df = frame.dropna(subset=["DkActual", *needed])
    rows = []
    for label, column in columns:
        for position in [*POSITIONS, "All"]:
            part = df if position == "All" else df[df["Position"] == position]
            if part.empty:
                continue
            error = part["DkActual"] - part[column]
            rhos = [
                (len(g), _spearman(g[column], g["DkActual"])) for _, g in part.groupby(["week", "Position"])
            ]
            rhos = [(n, r) for n, r in rhos if n >= 5 and not math.isnan(r)]
            rho = (
                float(np.average([r for _, r in rhos], weights=[n for n, _ in rhos]))
                if rhos
                else float("nan")
            )
            rows.append(
                {
                    "Source": label,
                    "Position": position,
                    "n": len(part),
                    "Rho": round(rho, 3),
                    "MAE": round(float(error.abs().mean()), 2),
                    "Bias": round(float(error.mean()), 2),
                }
            )
    return pd.DataFrame(rows, columns=BACKTEST_COLUMNS)


def backtest_frame(
    scored: pd.DataFrame,
    *,
    season: int | None = None,
    with_um: bool = False,
    shadow: ShadowPolicy | None = None,
) -> pd.DataFrame:
    """Every predictable week (the 2nd onward) with its out-of-sample projections: for k = 2..N, fit on
    weeks < k and predict week k. With `with_um` only the rows UM rated are kept, so UM and the others are
    judged on the same players. Rosterable pool rows with a real stat line and ProjPts > 0 only (Model
    Check's population)."""
    weeks = sorted(int(w) for w in pd.to_numeric(scored["week"], errors="coerce").dropna().unique())
    pieces = []
    for week in weeks[1:]:
        rows, _ = calpts_for_week(scored, week, season=season, sources=CAL_SOURCES, shadow=shadow)
        pieces.append(usable(rows, "pool"))
    if not pieces:
        return pd.DataFrame()
    out = pd.concat(pieces, ignore_index=True)
    if with_um:
        out = out[pd.to_numeric(out.get(UM_SOURCE), errors="coerce").notna()]
    return out


def backtest(
    scored: pd.DataFrame,
    *,
    season: int | None = None,
    with_um: bool = False,
    shadow: ShadowPolicy | None = None,
) -> pd.DataFrame:
    """The expanding-window backtest table (`BACKTEST_COLUMNS`) by position and overall, each projection
    judged on weeks it did not train on: TFFB, AggPts and CalPts; with `with_um`, UM itself too, on the rows
    UM rates."""
    frame = backtest_frame(scored, season=season, with_um=with_um, shadow=shadow)
    if frame.empty:
        return pd.DataFrame(columns=BACKTEST_COLUMNS)
    return score_predictions(frame, PROJECTIONS_WITH_UM if with_um else PROJECTIONS)


# RB1 spread shadow (cloud G, docs/SIM.md "Do the projections already price it?"): a team's top running back
# outscores his projection by about +0.7 to +1.3 DK points per +10 points of spread in favour, in both eras.
# CalPts plus this many points per point of favouritism, for RB1s only. A MODEL CHECK ROW ONLY: it joins
# CalPts after `shadow_min_weeks` scored weeks and only if it beats CalPts. It is not a blend source.
RB1_SPREAD_PER_POINT = 0.1
RB1_SPREAD_SOURCE = "Rb1SpreadPts"
RB1_SPREAD_LABEL = "CalPts + RB1 spread (shadow)"


def with_rb1_spread(frame: pd.DataFrame) -> pd.DataFrame:
    """`frame` plus `Rb1SpreadPts`: for each team-week's RB1 (the running back with the highest `AggPts`, a
    pre-game fact), `CalPts - RB1_SPREAD_PER_POINT * Spread` (Spread is negative for the favourite); NaN for
    everyone else and where the spread is unknown."""
    out = frame.copy()
    out[RB1_SPREAD_SOURCE] = float("nan")
    if "Spread" not in out.columns or "CalPts" not in out.columns or out.empty:
        return out
    rb = out[out["Position"] == "RB"].dropna(subset=["AggPts"])
    if rb.empty:
        return out
    rb1 = rb.groupby(["week", "Team"])["AggPts"].idxmax().dropna()
    spread = pd.to_numeric(out.loc[rb1, "Spread"], errors="coerce")
    out.loc[rb1, RB1_SPREAD_SOURCE] = (out.loc[rb1, "CalPts"] - RB1_SPREAD_PER_POINT * spread).round(
        CAL_DECIMALS
    )
    return out


def rb1_spread_race(scored: pd.DataFrame, *, season: int | None = None) -> pd.DataFrame:
    """The RB1 spread shadow beside TFFB and CalPts on the RB1s it adjusted, out of sample (weeks CalPts did
    not train on): `SHADOW_RACE_COLUMNS` rows with "Rated by" = "RB1 spread". Empty before any RB1 has a
    spread."""
    frame = backtest_frame(scored, season=season, with_um=False)
    if frame.empty:
        return pd.DataFrame(columns=SHADOW_RACE_COLUMNS)
    rated = with_rb1_spread(frame)
    rated = rated[rated[RB1_SPREAD_SOURCE].notna()]
    if rated.empty:
        return pd.DataFrame(columns=SHADOW_RACE_COLUMNS)
    table = score_predictions(
        rated, (("TFFB", TFFB_SOURCE), ("CalPts", "CalPts"), (RB1_SPREAD_LABEL, RB1_SPREAD_SOURCE))
    )
    table.insert(0, "Rated by", "RB1 spread")
    return table


def teammate_bump_race(
    scored: pd.DataFrame, roles: pd.DataFrame | None, *, season: int | None = None
) -> pd.DataFrame:
    """The teammate-bump shadow (`dfs.teammate_bump`) beside TFFB and CalPts on the players it adjusted, out
    of sample (weeks CalPts did not train on): `SHADOW_RACE_COLUMNS` rows with "Rated by" = "Teammate bump".
    Empty without `roles` (the nflverse cache), without a regular listed out, or before the table exists."""
    from dfs import teammate_bump as tb

    empty = pd.DataFrame(columns=SHADOW_RACE_COLUMNS)
    if roles is None or roles.empty:
        return empty
    frame = backtest_frame(scored, season=season, with_um=False)
    if frame.empty:
        return empty
    rated = tb.with_teammate_bump(frame, scored, roles)
    rated = rated[rated[tb.SOURCE].notna()]
    if rated.empty:
        return empty
    table = score_predictions(rated, (("TFFB", TFFB_SOURCE), ("CalPts", "CalPts"), (tb.LABEL, tb.SOURCE)))
    table.insert(0, "Rated by", "Teammate bump")
    return table


SHADOW_RACE_COLUMNS = ["Rated by", "Source", "Position", "n", "Rho", "MAE", "Bias"]


def shadow_label(source: str) -> str:
    return f"{SOURCE_LABELS.get(source, source)} (shadow)"


def shadow_race(
    scored: pd.DataFrame, *, season: int | None = None, shadow: ShadowPolicy | None = None
) -> pd.DataFrame:
    """Each shadow source as its own row beside TFFB and CalPts, judged on the players THAT source rated (the
    same rule as UM's row): out-of-sample CalPts (weeks it did not train on), n, rho, MAE and bias by position
    and overall. A source with no rated player yet has no rows. This is the evidence for letting a source into
    the blend; it never changes `CalPts` itself."""
    policy = shadow or DEFAULT_SHADOW
    frame = backtest_frame(scored, season=season, with_um=False, shadow=policy)
    pieces = []
    for source in policy.sources:
        if frame.empty or source not in frame.columns:
            continue
        rated = frame[pd.to_numeric(frame[source], errors="coerce").notna()]
        if rated.empty:
            continue
        label = shadow_label(source)
        table = score_predictions(rated, (("TFFB", TFFB_SOURCE), ("CalPts", "CalPts"), (label, source)))
        table.insert(0, "Rated by", SOURCE_LABELS.get(source, source))
        pieces.append(table)
    return pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame(columns=SHADOW_RACE_COLUMNS)


def shadow_progress(
    scored: pd.DataFrame, shadow: ShadowPolicy | None = None
) -> list[tuple[str, int, int, bool]]:
    """`(source label, scored weeks, weeks needed, in the blend)` for each shadow source that has a column in
    `scored` (a week counts once the source rated `min_rows_per_week` players that week)."""
    policy = shadow or DEFAULT_SHADOW
    usable_rows = usable(scored, "pool")
    out = []
    for source in policy.sources:
        weeks = shadow_scored_weeks(usable_rows, source, policy)
        out.append((SOURCE_LABELS.get(source, source), weeks, policy.min_weeks, weeks >= policy.min_weeks))
    return out


def backtest_by_week(
    scored: pd.DataFrame,
    *,
    season: int | None = None,
    with_um: bool = False,
    shadow: ShadowPolicy | None = None,
) -> pd.DataFrame:
    """The same race, one row per week and projection (n, Rho, MAE, Bias over the position groups), for the
    per-week trend in Model Check."""
    frame = backtest_frame(scored, season=season, with_um=with_um, shadow=shadow)
    columns = PROJECTIONS_WITH_UM if with_um else PROJECTIONS
    if frame.empty:
        return pd.DataFrame(columns=["Week", "Source", "n", "Rho", "MAE", "Bias"])
    rows = []
    for week, part in frame.groupby("week"):
        table = score_predictions(part, columns)
        table = table[table["Position"] == "All"].drop(columns="Position")
        table.insert(0, "Week", int(week))
        rows.append(table)
    return pd.concat(rows, ignore_index=True)
