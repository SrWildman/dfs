"""Best plays' record: the players the Week page's `#plays` card would have listed, week by week.

    python scripts/price_bands.py --data ../dfs/data

Read-only, offline. For every scored week from the second on: the week's own walk-forward CalPts
(`calibration.calpts_for_week`), `vs Price` on it, then the top `week_best.SHOWN` in each position and salary
band (`week_best.BANDS`). "Beat price" is DraftKings points minus a pooled within-position line of points on
salary, as in V1. "Over the band" is the picks' beat price minus everyone else's in the same position and band
that week, so a band whose players all beat the line gets no credit for it. Weeks are the unit.
The bands were not tuned to the result, but nothing was registered first: this is a record, not a proof.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from dfs import calibration, derived, week_best

BAND_NAMES = [name for _, name in week_best.BAND_NAMES]


def frame(data: Path, season: int) -> pd.DataFrame:
    files = sorted((data / "results").glob(f"scored_{season}_w*.csv"))
    scored = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    out = []
    for week in sorted(scored["week"].unique())[1:]:
        d, _ = calibration.calpts_for_week(scored, int(week), season=season)
        d = d[d["CalPts"].notna() & d["DkActual"].notna() & (d["Salary"] > 0)]
        d = d[~d["Avail"].fillna("").isin(["OUT", "IR", "D"])]
        rank = d.groupby("Position")["ProjPts"].rank(ascending=False, method="first")
        d = d[rank <= d["Position"].map(derived.VAL_ADJ_ROSTERABLE_TOP_N)].copy()
        everyone = pd.Series(True, index=d.index)
        d["vs"] = derived.vs_price(d["CalPts"], d["Salary"], d["Position"], everyone)
        out.append(d)
    d = pd.concat(out, ignore_index=True)
    for _, g in d.groupby("Position"):
        slope, base = np.polyfit(g["Salary"], g["DkActual"], 1)
        d.loc[g.index, "beat"] = g["DkActual"] - (base + slope * g["Salary"])
    d["band"] = [BAND_NAMES[week_best.band_of(p, s)] for p, s in zip(d["Position"], d["Salary"], strict=True)]
    order = d.sort_values(["vs", "CalPts"], ascending=False)
    d["pick"] = order.groupby(["week", "Position", "band"]).cumcount() < week_best.SHOWN
    return d


def line(d: pd.DataFrame) -> str:
    picks = d[d["pick"]]
    beat = picks.groupby("week")["beat"].mean()
    keys = ["week", "Position", "band"]
    gap = (picks.groupby(keys)["beat"].mean() - d[~d["pick"]].groupby(keys)["beat"].mean()).dropna()
    over = gap.groupby("week").mean()

    def say(s: pd.Series) -> str:
        se = s.std() / len(s) ** 0.5
        return f"{s.mean():+5.2f} (SE {se:.2f}, ahead {int((s > 0).sum())} of {len(s)} weeks)"

    return f"n {len(picks):4d}  beat price {say(beat)}  over the band {say(over)}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--data", type=Path, default=Path("data"))
    ap.add_argument("--season", type=int, default=2026)
    args = ap.parse_args()
    d = frame(args.data, args.season)
    print(f"Weeks {', '.join(str(w) for w in sorted(d['week'].unique()))}: {len(d)} players")
    print("all      ", line(d))
    for band in BAND_NAMES:
        print(f"{band:9s}", line(d[d["band"] == band]))
    for pos in week_best.POSITIONS:
        for band in BAND_NAMES:
            print(f"{pos:4s}{band:8s}", line(d[(d["Position"] == pos) & (d["band"] == band)]))


if __name__ == "__main__":
    main()
