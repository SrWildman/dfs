"""Is each change we switched on still earning its place? One line per active change, in the close report.

These are measured here, each against the old way, with weeks as the unit (the scorecards' own bar):

- **The CashOwn double-up field** (`sim_inputs.slate_field`): the double-up cash line a field gives,
  against the real one. For each closed week with a real double-up and an earlier week to learn from, the
  forecast field mean is the players' REAL DK points weighted by ownership (nine slots' worth, as
  `du_line_retro.forecast_mean` does), plus that source's own typical gap to the real line over the weeks
  before. The line error is how far the result is from the real cash line, for `CashOwn` (fitted on the
  weeks before, as the field model is) and for TFFB's `Own%` as it was. No simulator: files only.
- **The CalPts residual step** (`calibration.fit_residual`, only while `[calibration] residual_signals`
  names a signal): the walk-forward MAE of CalPts without the step minus with it, per week, so "+0.3 pts/wk"
  reads as the scorecard's own "+0.49 pts/wk against TFFB" does.
- **ValAdj on CalPts** (V1, `derived.rebase_val_adj`, while `[projection] val_adj_on_calpts` is on): each
  week's rank correlation with beat-price (DK points minus what his salary buys at his position) of ValAdj
  on that week's walk-forward CalPts, minus the old ValAdj's on TFFB (`research.value_plays`).
- **CalPts' own calibration** (the cell biases and weights, `calibration.fit`) against `AggPts`, the plain
  average of the same sources (CAL1, `research/registry.toml`). Two lines, because they can disagree: the
  root-mean-square miss per player, and the actual points of the ten best lineups each one builds. The
  scorecard's own CalPts line is against TFFB alone, which the plain average beats too.

A line says so when a change has not beaten the old way over its last `RECENT_WEEKS` weeks. It never switches
anything off: that is Sam's call. Pure except `close_lines`, which reads the files the scorecards read.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

RECENT_WEEKS = 4  # a change "has stopped beating the old way" when its last four weeks do not
RANK_CORR = "rank corr"
PER_LINEUP = "pts a lineup"


@dataclass(frozen=True)
class Standing:
    """One change against the old way: `gain` is how much better the change did each week (positive = ahead:
    the old way's error minus the change's), keyed by week."""

    key: str
    label: str
    unit: str  # "pts" for a line error, "pts/wk" for a projection error, "rank corr" for a ranking
    gain: Mapping[int, float]
    new: float | None = None  # mean error with the change (a line error); None for a plain gain
    old: float | None = None  # ... and without it

    @property
    def weeks(self) -> int:
        return len(self.gain)

    @property
    def mean(self) -> float:
        return float(np.mean(list(self.gain.values()))) if self.gain else math.nan

    @property
    def se(self) -> float:
        if len(self.gain) < 2:
            return math.nan
        return float(np.std(list(self.gain.values()), ddof=1) / math.sqrt(len(self.gain)))

    @property
    def recent(self) -> float:
        """The mean gain over the last `RECENT_WEEKS` weeks (all of them when fewer)."""
        last = [self.gain[w] for w in sorted(self.gain)[-RECENT_WEEKS:]]
        return float(np.mean(last)) if last else math.nan

    @property
    def stopped(self) -> bool:
        """Not ahead of the old way over its last `RECENT_WEEKS` weeks (and there are that many to see)."""
        return self.weeks >= RECENT_WEEKS and not self.recent > 0

    def line(self) -> str:
        """One terse line: `CashOwn field: line error 3.1 vs 4.4 (TFFB), 11 wks`."""
        if not self.gain:
            return f"{self.label}: not enough weeks yet"
        if self.new is not None and self.old is not None:
            text = f"{self.label}: line error {self.new:.1f} vs {self.old:.1f} (TFFB), {self.weeks} wks"
        elif self.unit == RANK_CORR:
            text = f"{self.label} vs old: {self.unit} {self.mean:+.3f}, {self.weeks} wks"
        elif self.unit == PER_LINEUP:  # one slate swings this by 20 points, so it never goes without its SE
            text = f"{self.label}: {self.mean:+.1f} {self.unit} vs plain (SE {self.se:.1f}), {self.weeks} wks"
        else:
            text = f"{self.label}: {self.mean:+.2f} {self.unit} vs plain, {self.weeks} wks"
        if self.stopped:
            text += (
                f"; NOT ahead over its last {RECENT_WEEKS} wks ({self.recent:+.2f} {self.unit}): "
                "nothing was switched off, your call"
            )
        return text


# ---------------------------------------------------------------------------------------------------------
# The CashOwn double-up field
# ---------------------------------------------------------------------------------------------------------


def field_mean(own: np.ndarray, points: np.ndarray) -> float:
    """The forecast field mean on the real points: `own` normalised to nine slots' worth times each player's
    points (0 where he did not score). NaN without any ownership."""
    own = np.clip(np.nan_to_num(np.asarray(own, dtype=float)), 0.0, None)
    if own.sum() <= 0:
        return math.nan
    return float((9.0 * own / own.sum()) @ np.nan_to_num(np.asarray(points, dtype=float)))


@dataclass(frozen=True)
class CashWeek:
    """What one closed week gives the line check: the real cash line, the two forecast field means on the
    real points (TFFB's `Own%` as is, and `CashOwn` fitted on the weeks before), by week."""

    week: int
    line: float
    tffb: float
    cashown: float


def cash_line_gains(weeks: Sequence[CashWeek]) -> Standing | None:
    """`CashOwn` against TFFB on the double-up line, weeks as the unit. Each source's line for a week is its
    forecast field mean plus ITS OWN average gap to the real line over the weeks before (no lookahead: the
    first week has none, so it is not scored). None before two weeks."""
    ordered = sorted(weeks, key=lambda w: w.week)
    gain: dict[int, float] = {}
    err_new: list[float] = []
    err_old: list[float] = []
    for i, w in enumerate(ordered):
        before = ordered[:i]
        if not before or any(math.isnan(x) for x in (w.line, w.tffb, w.cashown)):
            continue
        usable = [b for b in before if not any(math.isnan(x) for x in (b.line, b.tffb, b.cashown))]
        if not usable:
            continue
        gap_t = float(np.mean([b.line - b.tffb for b in usable]))
        gap_c = float(np.mean([b.line - b.cashown for b in usable]))
        e_old = abs(w.tffb + gap_t - w.line)
        e_new = abs(w.cashown + gap_c - w.line)
        gain[w.week] = e_old - e_new
        err_old.append(e_old)
        err_new.append(e_new)
    if not gain:
        return None
    return Standing(
        key="cash_field",
        label="CashOwn field",
        unit="pts",
        gain=gain,
        new=float(np.mean(err_new)),
        old=float(np.mean(err_old)),
    )


def cash_weeks_from(
    frame: pd.DataFrame,
    points: Mapping[tuple[int, str], float],
    lines: Mapping[int, float],
    *,
    fit_model: Callable[[pd.DataFrame, list[int]], object],
    predict: Callable[[pd.DataFrame, object], pd.Series],
    cash_weeks: Sequence[int],
) -> list[CashWeek]:
    """The per-week inputs `cash_line_gains` needs from `field_own.training_frame`'s frame (`Id`, `Own%`,
    `week`, `act_cash`): for each week in `cash_weeks` with a real line and an earlier cash week, `fit_model(
    frame, earlier_weeks)` is the CashOwn model fitted on the weeks before (`field_own`'s own fit) and
    `predict(week's rows, model)` its CashOwn. `points[(week, Id)]` is a player's real DK points."""
    out = []
    weeks = sorted(set(int(w) for w in cash_weeks))
    for week in weeks:
        earlier = [w for w in weeks if w < week]
        line = lines.get(week)
        if not earlier or line is None:
            continue
        test = frame[frame["week"] == week]
        model = fit_model(frame, earlier)
        pts = np.array([points.get((week, str(i)), 0.0) for i in test["Id"]], dtype=float)
        tffb = pd.to_numeric(test["Own%"], errors="coerce").to_numpy(dtype=float)
        cash = predict(test, model).to_numpy(dtype=float)
        out.append(CashWeek(week, float(line), field_mean(tffb, pts), field_mean(cash, pts)))
    return out


# ---------------------------------------------------------------------------------------------------------
# The CalPts residual step
# ---------------------------------------------------------------------------------------------------------


def residual_gains(per_week: pd.DataFrame, signals: Sequence[str]) -> Standing | None:
    """The residual step against plain CalPts: `per_week` has `week`, `plain` and `residual`, each that week's
    out-of-sample MAE. Gain = plain minus residual (positive: the step helped that week)."""
    if per_week is None or per_week.empty:
        return None
    gain = {int(r.week): float(r.plain - r.residual) for r in per_week.itertuples()}
    return Standing(
        key="calpts_residual",
        label=f"CalPts residual ({', '.join(signals)})",
        unit="pts/wk",
        gain=gain,
    )


def residual_per_week(
    scored: pd.DataFrame, signals: Sequence[str], *, season: int | None = None
) -> pd.DataFrame:
    """Per scored week from the second on: CalPts's MAE without and with the residual step, each fitted on
    the weeks before it. `scored` must carry the flags (`results_signals.attach_signal_flags`)."""
    from dfs import calibration
    from dfs.results_analysis import usable

    shadow = calibration.configured_shadow()
    weeks = sorted(int(w) for w in pd.to_numeric(scored["week"], errors="coerce").dropna().unique())[1:]
    rows = []
    for week in weeks:
        maes = []
        for chosen in ((), tuple(signals)):
            part, _ = calibration.calpts_for_week(
                scored, week, season=season, shadow=shadow, residual_signals=chosen
            )
            part = usable(part, "pool")
            if part.empty:
                break
            maes.append(float((part["DkActual"] - part["CalPts"]).abs().mean()))
        if len(maes) == 2:
            rows.append({"week": week, "plain": maes[0], "residual": maes[1]})
    return pd.DataFrame(rows, columns=["week", "plain", "residual"])


# ---------------------------------------------------------------------------------------------------------
# ValAdj on CalPts
# ---------------------------------------------------------------------------------------------------------


def valadj_gains(new: Mapping[int, float], old: Mapping[int, float]) -> Standing | None:
    """ValAdj on CalPts against the old ValAdj: per week, its rank correlation with beat-price minus the old
    one's (positive: the CalPts one ranked who beat his price better that week). None with no shared week."""
    gain = {int(w): float(new[w] - old[w]) for w in sorted(new) if w in old}
    if not gain:
        return None
    return Standing(key="valadj_calpts", label="ValAdj (CalPts)", unit=RANK_CORR, gain=gain)


def valadj_per_week(scored: pd.DataFrame, season: int) -> tuple[dict[int, float], dict[int, float]]:
    """(new, old): each scored week's mean within-position rank correlation with beat-price, from the second
    week on (CalPts walk-forward), for ValAdj on CalPts and the old ValAdj on TFFB."""
    from dfs.research import value_plays

    frame = value_plays.load(season, scored=scored, opportunity=False)
    if frame.empty:
        return {}, {}
    return value_plays.week_rho(frame, value_plays.NEW), value_plays.week_rho(frame, value_plays.OLD)


# ---------------------------------------------------------------------------------------------------------
# CalPts against the plain average of its sources
# ---------------------------------------------------------------------------------------------------------


def plain_average_frame(scored: pd.DataFrame, season: int) -> pd.DataFrame:
    """Every player a lineup could have held, from the second scored week on: walk-forward `CalPts`, `AggPts`
    and `pts`, his DK points (0 for a listed player who did not play). A player OUT or IR, or one no stat line
    could be matched to, is left out for both."""
    from dfs import calibration

    if scored is None or scored.empty:
        return pd.DataFrame()
    shadow = calibration.configured_shadow()
    weeks = sorted(int(w) for w in pd.to_numeric(scored["week"], errors="coerce").dropna().unique())[1:]
    parts = [calibration.calpts_for_week(scored, w, season=season, shadow=shadow)[0] for w in weeks]
    if not parts:
        return pd.DataFrame()
    frame = pd.concat(parts, ignore_index=True)
    frame["AggPts"] = pd.to_numeric(frame["AggPts"], errors="coerce")
    frame["Salary"] = pd.to_numeric(frame["Salary"], errors="coerce")
    frame["pts"] = pd.to_numeric(frame["DkActual"], errors="coerce").where(frame["Status"] == "scored", 0.0)
    keep = (
        frame["Status"].isin(["scored", "dnp"])
        & ~calibration.not_playing(frame)
        & (frame["AggPts"] > 0)
        & (frame["CalPts"] > 0)
        & (frame["Salary"] > 0)
        & frame["pts"].notna()
    )
    return frame[keep].reset_index(drop=True)


def plain_average_gains(frame: pd.DataFrame) -> list[Standing]:
    """CalPts against `AggPts`, positive = CalPts ahead: per week, the drop in root-mean-square miss over the
    rosterable pool, and the extra actual points of its ten best lineups (`history_bench.best_lineups`)."""
    from dfs.research import history_bench
    from dfs.results_analysis import usable

    if frame.empty:
        return []
    rated = usable(frame, "pool")
    rms = {
        column: ((rated["DkActual"] - rated[column]) ** 2).groupby(rated["week"]).mean() ** 0.5
        for column in ("AggPts", "CalPts")
    }
    points = history_bench.lineup_points(frame, ["AggPts", "CalPts"], workers=1)
    built = points.pivot(index="week", columns="column", values="actual").dropna()
    players = {int(w): float(g) for w, g in (rms["AggPts"] - rms["CalPts"]).items()}
    lineups = {int(w): float(g) for w, g in (built["CalPts"] - built["AggPts"]).items()}
    return [
        Standing("calpts_players", "CalPts player error", "pts/wk", players),
        Standing("calpts_lineups", "CalPts lineups", PER_LINEUP, lineups),
    ]


# ---------------------------------------------------------------------------------------------------------
# The close report
# ---------------------------------------------------------------------------------------------------------


def close_lines(season: int, week: int, *, say: Callable[[str], None] = print) -> list[Standing]:
    """The standing of every change that is switched on, for the weeks closed through `week`: the CashOwn
    field (unless `[sim.lines] cash_own_field` is off), the residual step (unless no signal is named) and
    ValAdj on CalPts (unless `[projection] val_adj_on_calpts` is off), then CalPts against the plain average
    of its sources (always). A study that cannot run says so through `say` and leaves its line out; the rest
    still report."""
    from dfs import calibration, field_own, results_signals, results_update, sim_inputs
    from dfs.edge_finder import val_adj_on_calpts
    from dfs.research import curse

    out: list[Standing] = []
    scored = results_update.load_all_scored(season)
    if sim_inputs.cash_own_enabled():
        try:
            frame, _counts = field_own.training_frame(season, through=week)
            lines = curse.lines_through(season, week)
            pts = {
                (int(w), str(i)): float(p)
                for w, i, p in zip(scored["week"], scored["Id"], scored["DkActual"], strict=True)
                if pd.notna(p)
            }
            cash_weeks = field_own.weeks_with(frame, "cash")
            rows = cash_weeks_from(
                frame,
                pts,
                lines,
                fit_model=_cash_model,
                predict=lambda test, model: field_own.predict(test, model, "cash"),  # type: ignore[arg-type]
                cash_weeks=cash_weeks,
            )
            standing = cash_line_gains(rows)
            if standing is not None:
                out.append(standing)
        except Exception as exc:  # noqa: BLE001 - one study never takes the report down
            say(f"  CashOwn line check: skipped ({type(exc).__name__}: {exc})")
    signals = calibration.configured_residual()
    if signals:
        try:
            flagged = results_signals.attach_signal_flags(scored, season)
            standing = residual_gains(residual_per_week(flagged, signals, season=season), signals)
            if standing is not None:
                out.append(standing)
        except Exception as exc:  # noqa: BLE001
            say(f"  CalPts residual check: skipped ({type(exc).__name__}: {exc})")
    if val_adj_on_calpts():
        try:
            standing = valadj_gains(*valadj_per_week(scored, season))
            if standing is not None:
                out.append(standing)
        except Exception as exc:  # noqa: BLE001
            say(f"  ValAdj on CalPts check: skipped ({type(exc).__name__}: {exc})")
    try:
        out.extend(plain_average_gains(plain_average_frame(scored, season)))
    except Exception as exc:  # noqa: BLE001
        say(f"  CalPts against the plain average: skipped ({type(exc).__name__}: {exc})")
    return out


def _cash_model(frame: pd.DataFrame, earlier: list[int]):  # noqa: ANN202 - field_own.FieldOwnModel
    """`field_own`'s cash model fitted on `earlier` weeks of the training frame (the same fit `score_weeks`
    judges a week on)."""
    from dfs import field_own

    train = frame[frame["week"].isin(earlier)]
    return field_own.FieldOwnModel(
        exponent={"cash": field_own.fit_exponent(train, "cash")},
        totals={"cash": field_own.position_totals(train, "cash")},
        response=0.0,
        weeks=tuple(earlier),
    )
