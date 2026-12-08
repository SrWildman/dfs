"""The small-slate scorecard's rows on disk (`small_slate_card`): `data/contests/small_slates.csv` for a small
main slate (a playoff Sunday), each secondary slate's own copy under its folder (`slate.data_path`:
`data/slates/thu/contests/small_slates.csv`). A slate writes only its own file; the close report reads them
all (`load_all`), since the scorecard is one table across every slate."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from dfs.small_slate_card import COLUMNS

FILE = "small_slates.csv"


def path(key: str | None = None) -> Path:
    """The slate's own file (the active slate by default)."""
    from dfs import slate
    from dfs.paths import CONTESTS_DIR

    return slate.data_path(CONTESTS_DIR / FILE, key)


def read(p: Path) -> pd.DataFrame:
    if not p.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(p)


def upsert(row: dict, p: Path | None = None) -> Path:
    """Write `row` as its slate's row for its week (a rerun replaces it), keeping every other row."""
    p = p or path(row["SlateKey"])
    frame = read(p)
    if not frame.empty:
        same = (
            (frame["season"].astype(int) == int(row["season"]))
            & (frame["week"].astype(int) == int(row["week"]))
            & (frame["SlateKey"].astype(str) == str(row["SlateKey"]))
        )
        frame = frame[~same]
    out = pd.concat([frame, pd.DataFrame([row], columns=COLUMNS)], ignore_index=True)
    out = out.sort_values(["season", "week", "SlateKey"]).reset_index(drop=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    out[COLUMNS].to_csv(p, index=False)
    return p


def load_all(season: int | None = None) -> pd.DataFrame:
    """Every slate's rows (main's file and each slate folder's), one table; `season` keeps that season's."""
    from dfs import slate

    frames = [read(path(k)) for k in slate.KEYS if path(k).exists()]
    frames = [f for f in frames if not f.empty]
    if not frames:
        return pd.DataFrame(columns=COLUMNS)
    out = pd.concat(frames, ignore_index=True)
    if season is not None:
        out = out[out["season"].astype(int) == season]
    return out.reset_index(drop=True)
