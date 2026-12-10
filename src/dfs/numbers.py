"""How good are our numbers (Plan K item 9): one small panel the Week page's trust chips link to.

- **CalPts against TFFB, by week**: average error (MAE, DK points) of each over the scored players of every
  closed week, from Model Check's own race (`calibration.backtest_by_week`: CalPts refit on the weeks before
  each one, so no week is scored by a model that saw it).
- **Cash % shown against the cash rate**: every distinct cash build of a closed week (any round), the Cash %
  the Suggested tab showed for it, and whether its nine actual scores beat that week's double-up cash line
  (`data/contests/cash_shown.csv`, one row per build, written at the close by `week_review`). Per week and
  overall: the average shown against the share that cashed.
- **Each signal's record**: Model Check's signal table (`results/signal_table_<season>.csv`): times fired,
  hit rate against CalPts, and its label (Not proven for all of them: none is past the bar), a thin sample
  said.

Pure except the two readers.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd

from dfs import proof

CASH_COLUMNS = ["season", "week", "label", "shown", "points", "line", "cashed"]
# Signals past the 3 standard-error bar (`scorecard.BAR_SE`): none. FADE↓ is the closest, at 2.8 (65 plays,
# 2.2 points under CalPts, Weeks 1-13).
PROVEN_SIGNALS: tuple[str, ...] = ()
BASELINE_PREFIX = "Unflagged "


def projection_by_week(scored: pd.DataFrame) -> list[dict]:
    """[{week, n, calpts, tffb}] average errors, oldest week first ([] before any scored week)."""
    from dfs import calibration

    if scored is None or scored.empty:
        return []
    trend = calibration.backtest_by_week(scored, shadow=calibration.configured_shadow())
    if trend.empty:
        return []
    out = []
    for week, part in trend.groupby("Week"):
        by = part.set_index("Source")
        if "CalPts" not in by.index or "TFFB" not in by.index:
            continue
        out.append(
            {
                "week": int(week),
                "n": int(by.loc["TFFB", "n"]),
                "calpts": float(by.loc["CalPts", "MAE"]),
                "tffb": float(by.loc["TFFB", "MAE"]),
            }
        )
    return sorted(out, key=lambda r: r["week"])


def projection_by_week_on(rows: pd.DataFrame, train: pd.DataFrame) -> list[dict]:
    """[{week, n, calpts, tffb}] for `rows` (a secondary slate's scored players), each week's CalPts from a
    fit on `train` (the main slate's scored rows) BEFORE that week: the slate is judged with the main slate's
    model, with no lookahead (Dec batch, item 8: Thanksgiving's own week, which `projection_by_week` could not
    score from the slate's rows alone)."""
    from dfs import calibration
    from dfs.results_analysis import usable

    if rows is None or rows.empty:
        return []
    out = []
    shadow = calibration.configured_shadow()
    for week in sorted(int(w) for w in pd.to_numeric(rows["week"], errors="coerce").dropna().unique()):
        part = rows[pd.to_numeric(rows["week"], errors="coerce") == week].copy()
        fitted = calibration.fit(train, before_week=week, sources=calibration.CAL_SOURCES, shadow=shadow)
        part["CalPts"] = calibration.predict(part, fitted)
        part = usable(part, "pool")
        if part.empty:
            continue
        table = calibration.score_predictions(part, calibration.PROJECTIONS)
        by = table[table["Position"] == "All"].set_index("Source")
        if "CalPts" not in by.index or "TFFB" not in by.index:
            continue
        out.append(
            {
                "week": week,
                "n": int(by.loc["TFFB", "n"]),
                "calpts": float(by.loc["CalPts", "MAE"]),
                "tffb": float(by.loc["TFFB", "MAE"]),
            }
        )
    return out


def cash_calibration(rows: list[dict]) -> dict:
    """Per week and overall: builds, the average Cash % shown, the share that cashed."""
    usable = [r for r in rows if r.get("shown") not in (None, "") and r.get("cashed") not in (None, "")]

    def summary(part: list[dict]) -> dict:
        shown = [float(r["shown"]) for r in part]
        cashed = [str(r["cashed"]).lower() in ("true", "1") for r in part]
        return {
            "n": len(part),
            "shown": sum(shown) / len(shown),
            "cashed": sum(cashed) / len(cashed),
        }

    weeks: dict[int, list[dict]] = {}
    for r in usable:
        weeks.setdefault(int(r["week"]), []).append(r)
    return {
        "weeks": [{"week": w, **summary(p)} for w, p in sorted(weeks.items())],
        "all": summary(usable) if usable else None,
    }


def signal_trust(signal: str) -> str:
    """A signal's label word. Read at the page, so an input saved under an older bar shows today's."""
    return proof.PROVEN if signal.startswith(PROVEN_SIGNALS) else proof.NOT_PROVEN


def signal_rows(table: list[dict]) -> list[dict]:
    out = []
    for r in table:
        name = str(r.get("Signal", ""))
        n = int(float(r.get("n") or 0))
        if not name or name.startswith(BASELINE_PREFIX) or n == 0:
            continue
        hit = r.get("HitCal") if r.get("HitCal") not in (None, "") else r.get("HitProj")
        out.append(
            {
                "signal": name,
                "n": n,
                "hit": None if hit in (None, "") else float(hit),
                "vs_cal": None if r.get("VsCal") in (None, "") else float(r["VsCal"]),
                "thin": str(r.get("Thin", "")).lower() == "true",
                "trust": signal_trust(name),
            }
        )
    return sorted(out, key=lambda r: (r["trust"] != proof.PROVEN, -r["n"], r["signal"]))


def payload(scored: pd.DataFrame | None, cash_rows: list[dict], signal_table: list[dict]) -> dict:
    return {
        "projection": projection_by_week(scored) if scored is not None else [],
        "cash": cash_calibration(cash_rows),
        "signals": signal_rows(signal_table),
    }


def headline(p: dict | None) -> str:
    if not p:
        return ""
    bits = []
    proj = p.get("projection") or []
    if proj:
        better = sum(r["calpts"] < r["tffb"] for r in proj)
        bits.append(f"CalPts beat TFFB's error in {better} of {len(proj)} weeks")
    sig = p.get("signals") or []
    if sig:
        bits.append(f"{len(sig)} signals scored")
    return "; ".join(bits)


# -- the files
# -------------------------------------------------------------------------------------------------


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def replace_week(path: Path, season: int, week: int, rows: list[dict]) -> None:
    """Write `rows` as that season-week's (a rerun replaces them); other weeks are kept. A secondary slate's
    file carries its key."""
    from dfs import slate

    cols = slate.columns(CASH_COLUMNS)
    rows = [slate.stamp(r) for r in rows]
    kept = [
        r for r in read_csv(path) if (str(r.get("season")), str(r.get("week"))) != (str(season), str(week))
    ]
    allrows = kept + [{c: r.get(c, "") for c in cols} for r in rows]
    allrows.sort(key=lambda r: (int(r["season"]), int(r["week"]), str(r["label"])))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(allrows)
