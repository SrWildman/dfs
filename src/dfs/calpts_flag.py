"""`calpts_residual = "fade,matchup"` for `dfs backtest`: builds made from CalPts moved by the residual step.

The proof harness for `[calibration] residual_signals` (`calibration.fit_residual`): the week's builder runs
on the pre-lock EdgeRaw as it always does, with each player's `CalPts` moved by the offsets fitted on the
weeks BEFORE that week only (the flags are the week's own archive's, as of its lock). Value: a comma list of
`calibration.RESIDUAL_SIGNALS` ("fade", "matchup", "valadj"). Importing this module is the whole hook:
`dfs.backtest_settings.PLUGIN_MODULES` names it.
"""

from __future__ import annotations

import pandas as pd

from dfs import backtest_settings as bs

FLAG = "calpts_residual"
_CACHE: dict = {}


def signals_of(value) -> tuple[str, ...]:  # noqa: ANN001
    """The signals a flag value names ("fade,matchup" or a list); any other name is refused."""
    from dfs import calibration

    parts = value if isinstance(value, (list, tuple)) else str(value).replace(" ", "").split(",")
    names = tuple(p for p in parts if p)
    unknown = [n for n in names if n not in calibration.RESIDUAL_SIGNALS]
    if unknown or not names:
        raise ValueError(f"{FLAG} = {value!r}: use a comma list of {', '.join(calibration.RESIDUAL_SIGNALS)}")
    return names


def _scored(season: int) -> pd.DataFrame:
    from dfs import results_signals, results_update

    if season not in _CACHE:
        _CACHE[season] = results_signals.attach_signal_flags(results_update.load_all_scored(season), season)
    return _CACHE[season]


def moved_edge(
    edge: pd.DataFrame, week: int, signals: tuple[str, ...], season: int
) -> tuple[pd.DataFrame, dict]:
    """`edge` with CalPts moved by the residual fitted before `week`, and the offsets (for the notes)."""
    from dfs import calibration, results_loop

    scored = _scored(season)
    residual = calibration.fit_residual(
        scored,
        before_week=week,
        season=season,
        signals=signals,
        shadow=calibration.configured_shadow(),
    )
    rows = scored[(pd.to_numeric(scored["week"], errors="coerce") == week) & (scored["season"] == season)]
    shift = calibration.residual_adjustment(rows, residual)
    by_id = pd.Series(shift.to_numpy(), index=results_loop._id_key(rows["Id"])).groupby(level=0).first()  # noqa: SLF001
    out = edge.copy()
    move = results_loop._id_key(out["Id"]).map(by_id).fillna(0.0)  # noqa: SLF001
    plain = pd.to_numeric(out["CalPts"], errors="coerce")
    out["CalPts"] = (plain + move).clip(lower=0.0).round(calibration.CAL_DECIMALS).where(plain.notna())
    return out, residual.offsets


def prepare(ctx: bs.BuildContext, value) -> bs.BuildContext:  # noqa: ANN001
    if not value:
        return ctx
    from dfs.research import curse

    signals = signals_of(value)
    ctx.edge, offsets = moved_edge(ctx.edge, int(ctx.week), signals, curse.SEASON)
    ctx.specs = ctx.lines = None  # derived again from the moved CalPts
    ctx.notes.append(
        f"{FLAG} = {','.join(signals)}: CalPts moved by "
        + (", ".join(f"{t} {o:+.2f}" for t, o in offsets.items()) or "nothing")
    )
    return ctx


FLAG_DEF = bs.register(
    bs.Flag(
        name=FLAG,
        doc='CalPts moved by the residual step: a comma list of "fade", "matchup", "valadj" (shadow)',
        version="1",
        prepare=prepare,
    )
)
