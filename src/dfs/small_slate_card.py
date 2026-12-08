"""The small-slate scorecard (Small slates Tier 2, item 2): measure only, no model change.

There has been one small slate so far (Thanksgiving 2026), so a slate-size ownership term or a simulated
small-slate cash line fitted now would be fitted on noise. Every slate of `[small_slate] max_games` games or
fewer, closed with its own `SlateKey`, gets one row (`row`), so the offseason has data to fit on:

- **ownership**: TFFB's slate `Own%` against the actual `%Drafted` in his contests of that slate, next to ours
  (the main-slate model, `field_own.slate_scores`, which a small slate keeps as its shadow): the mean absolute
  miss over the players that mattered and the chalk bias (predicted minus actual for the players who were
  chalk), per format (`gpp`, `cash`), in ownership points (0.05 = 5 points);
- **duplication** of his lineups: how many other entries in the same contest had the same nine players
  (`decisions.csv`'s `copies`), on average, and the share of his entries that had any;
- **the double-up line against the field mean**: each double-up's cash line minus the field's mean points
  (`edge_at_lock.csv`), averaged over the slate's double-ups (the main-slate fit is +9.5 in the simulator's
  points, +0.6 on real points);
- **the cash rate**: the share of his cash entries (double-ups, 50/50s, multipliers) that cashed.

`summary_lines` gives the close report one line per slate size. A slate-size ownership term is
pre-registered (`research/registry.toml`, S1) to be fitted once there are `FIT_AFTER` small slates; until then
every line says there are too few to fit anything. Nothing here is switched on, and nothing reads these rows
into a model. Pure: the rows are read and written by `small_slate_store`.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

import pandas as pd

FIT_AFTER = 3  # small slates before the slate-size ownership term may be fitted (registry S1)
TFFB_MODEL = "TFFB Own%"
OUR_MODEL = "Ours"
DOUBLE_UP = "Double Up"
CASH_CLASS = "cash"

COLUMNS = [
    "season",
    "week",
    "SlateKey",
    "games",
    "gpp_n",
    "gpp_tffb_mae",
    "gpp_ours_mae",
    "gpp_chalk_n",
    "gpp_tffb_chalk_bias",
    "gpp_ours_chalk_bias",
    "cash_n",
    "cash_tffb_mae",
    "cash_ours_mae",
    "cash_chalk_n",
    "cash_tffb_chalk_bias",
    "cash_ours_chalk_bias",
    "entries",
    "copies_mean",
    "duplicated_share",
    "double_ups",
    "du_line_minus_mean",
    "cash_entries",
    "cash_rate",
]


def _float(value: object) -> float:
    try:
        out = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return math.nan
    return out


def _mean(values: Iterable[float]) -> float:
    vals = [v for v in values if not math.isnan(v)]
    return sum(vals) / len(vals) if vals else math.nan


def _truthy(value: object) -> bool:
    return str(value).strip().lower() in ("true", "1", "1.0", "yes")


def ownership_fields(scores: Iterable[dict], week: int) -> dict[str, float]:
    """The week's ownership misses (`field_own.SCORE_COLUMNS` rows: Week, Format, Model, n, MAE, Chalk n,
    Chalk bias), TFFB's and ours, per format; NaN for a format the slate had no contest in."""
    out: dict[str, float] = {}
    rows = [r for r in scores if int(_float(r.get("Week")) or 0) == week]
    for fmt in ("gpp", "cash"):
        mine = {r.get("Model"): r for r in rows if r.get("Format") == fmt}
        tffb, ours = mine.get(TFFB_MODEL, {}), mine.get(OUR_MODEL, {})
        out[f"{fmt}_n"] = _float(tffb.get("n"))
        out[f"{fmt}_tffb_mae"] = _float(tffb.get("MAE"))
        out[f"{fmt}_ours_mae"] = _float(ours.get("MAE"))
        out[f"{fmt}_chalk_n"] = _float(tffb.get("Chalk n"))
        out[f"{fmt}_tffb_chalk_bias"] = _float(tffb.get("Chalk bias"))
        out[f"{fmt}_ours_chalk_bias"] = _float(ours.get("Chalk bias"))
    return out


def duplication_fields(decisions: Iterable[dict], season: int, week: int) -> dict[str, float]:
    """His entries' duplication and cash rate from the slate's `decisions.csv` rows (one per entry: `cls`,
    `cashed`, `copies` = the other entries in that contest with the same nine players)."""
    rows = [
        r
        for r in decisions
        if int(_float(r.get("season")) or 0) == season and int(_float(r.get("week")) or 0) == week
    ]
    copies = [_float(r.get("copies")) for r in rows]
    copies = [c for c in copies if not math.isnan(c)]
    cash = [r for r in rows if str(r.get("cls")).strip().lower() == CASH_CLASS]
    return {
        "entries": float(len(rows)),
        "copies_mean": _mean(copies),
        "duplicated_share": (sum(c >= 1 for c in copies) / len(copies)) if copies else math.nan,
        "cash_entries": float(len(cash)),
        "cash_rate": (sum(_truthy(r.get("cashed")) for r in cash) / len(cash)) if cash else math.nan,
    }


def line_fields(edge_rows: Iterable[dict], season: int, week: int) -> dict[str, float]:
    """The double-up line against the field mean from the slate's `edge_at_lock.csv` rows (one per lineup
    and contest: `contest_key`, `format`, `line`, `field_mean_pts`), each double-up counted once."""
    by_contest: dict[str, float] = {}
    for r in edge_rows:
        if int(_float(r.get("season")) or 0) != season or int(_float(r.get("week")) or 0) != week:
            continue
        if str(r.get("format")).strip() != DOUBLE_UP:
            continue
        gap = _float(r.get("line")) - _float(r.get("field_mean_pts"))
        if not math.isnan(gap):
            by_contest.setdefault(str(r.get("contest_key")), gap)
    return {"double_ups": float(len(by_contest)), "du_line_minus_mean": _mean(by_contest.values())}


def row(
    season: int,
    week: int,
    key: str,
    games: int,
    *,
    ownership: Iterable[dict],
    decisions: Iterable[dict],
    edge_rows: Iterable[dict],
) -> dict:
    """One small slate's scorecard row (`COLUMNS`)."""
    out: dict = {"season": season, "week": week, "SlateKey": key, "games": games}
    out.update(ownership_fields(list(ownership), week))
    out.update(duplication_fields(list(decisions), season, week))
    out.update(line_fields(list(edge_rows), season, week))
    return {c: out.get(c, math.nan) for c in COLUMNS}


# -- the close report ---------------------------------------------------------------------------------------


def _pts(value: float, signed: bool = False) -> str:
    """Ownership points: 0.031 -> `3.1`, signed -> `+3.1`."""
    if value is None or math.isnan(value):
        return "-"
    return f"{value * 100:+.1f}" if signed else f"{value * 100:.1f}"


def _avg(frame: pd.DataFrame, column: str) -> float:
    values = pd.to_numeric(frame[column], errors="coerce").dropna() if column in frame.columns else []
    return float(values.mean()) if len(values) else math.nan


def size_line(frame: pd.DataFrame, games: int) -> str:
    """One slate size's line: `Small slates, 3 games (n=1): TFFB own MAE 3.1 vs ours 3.4 (GPP; chalk bias
    -4.2 vs +1.0); cash: no double-ups; copies 0.5 a lineup (33% duplicated); too few to fit anything`."""
    n = len(frame)
    parts = [f"Small slates, {games} games (n={n})"]
    gpp_t, gpp_o = _avg(frame, "gpp_tffb_mae"), _avg(frame, "gpp_ours_mae")
    if math.isnan(gpp_t) and math.isnan(gpp_o):
        own = "ownership not scored (no GPP standings or no main-slate fit)"
    else:
        bias_t = _pts(_avg(frame, "gpp_tffb_chalk_bias"), True)
        bias_o = _pts(_avg(frame, "gpp_ours_chalk_bias"), True)
        own = f"TFFB own MAE {_pts(gpp_t)} vs ours {_pts(gpp_o)} (GPP; chalk bias {bias_t} vs {bias_o})"
    cash_t, cash_o = _avg(frame, "cash_tffb_mae"), _avg(frame, "cash_ours_mae")
    if not (math.isnan(cash_t) and math.isnan(cash_o)):
        own += f", cash {_pts(cash_t)} vs {_pts(cash_o)}"
    parts.append(own)
    double_ups = pd.to_numeric(frame.get("double_ups"), errors="coerce").fillna(0).sum()
    if double_ups:
        line = _avg(frame, "du_line_minus_mean")
        rate = _avg(frame, "cash_rate")
        parts.append(
            f"double-up line {line:+.1f} over the field mean ({int(double_ups)} double-ups)"
            + ("" if math.isnan(rate) else f", cash rate {rate * 100:.0f}%")
        )
    else:
        parts.append("no double-ups")
    copies = _avg(frame, "copies_mean")
    if not math.isnan(copies):
        share = _avg(frame, "duplicated_share")
        parts.append(f"copies {copies:.1f} a lineup ({share * 100:.0f}% duplicated)")
    parts.append(
        "too few to fit anything"
        if n < FIT_AFTER
        else f"{n} slates: the slate-size ownership term may be fitted (registry S1), nothing is switched on"
    )
    return "; ".join(parts[:1]) + ": " + "; ".join(parts[1:])


def summary_lines(frame: pd.DataFrame) -> list[str]:
    """One `size_line` per slate size (games), smallest first. Empty with no rows."""
    if frame is None or frame.empty or "games" not in frame.columns:
        return []
    games = pd.to_numeric(frame["games"], errors="coerce")
    return [size_line(frame[games == g], int(g)) for g in sorted(games.dropna().unique())]
