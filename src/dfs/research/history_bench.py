"""The history bench: does a change to the projection build better lineups, on 69 past slates?

A 2026 week is one observation, so a lineup idea takes a season to judge. Two free archives give more: Sleeper
still serves every week's component projections back to 2018, and RotoGuru publishes DraftKings salaries and
points through 2021. Joined, that is every Sunday main slate of 2018-2021 with a real projection, salary and
score per player. The bench builds each slate's best lineups on a projection and scores them on what happened.

**What is measured** (`compare`): the mean actual DK points of the `k` best legal lineups (`best_lineups`), a
candidate minus the base, with the WEEK as the unit; beside it the candidate's gain in squared error, because
the two can disagree: a correction can lower the average error and still build worse lineups.

**Read it with care.**
- The base is one source (Sleeper), not the three or more CalPts blends. An idea that wins here still has to
  hold on 2026.
- The lineup result moves with `k` (today's cell bias read -4.2 at 4 lineups and -2.2 at 10), and a few slates
  carry a lot of it. Fix `k` (`K`) and the bar before looking; `compare` prints the median and the best and
  worst seasons' split for this reason.
- Players who did not play are left out for base and candidate alike. No ownership and no cash lines exist for
  these seasons, so nothing here speaks to cash rate or to GPP finishes.
- Sleeper's records are its final pre-game ones. The 2026 weeks as synced before lock and as served later
  agree (median gap 0.01 points, RMSE 6.56 and 6.55), so no hindsight was found in them.

**Files** (`data/research/history/`, gitignored; about 300 MB): `sleeper/<season>_<week>.json`,
`dk_salaries/<season>_<week>.txt`, and the joined `frame.parquet` made from them.

    python -m dfs.research.history_bench                  # the standing candidates against the base
    python -m dfs.research.history_bench --only cells     # one of them
    python -m dfs.research.history_bench --rebuild        # rejoin the files first
    python -m dfs.research.history_bench --fetch          # download the files that are missing (one a second)

A new idea is one function in `CANDIDATES`: the frame in, a projection per row out, learned only from other
seasons or earlier weeks. Register it in `research/registry.toml` before running it.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from dfs import calibration
from dfs.paths import DATA_DIR

HISTORY_DIR = DATA_DIR / "research" / "history"
FRAME_FILE = "frame.parquet"
SEASONS = (2018, 2019, 2020, 2021)  # RotoGuru's DraftKings salaries stop after 2021
SLEEPER_URL = (
    "https://api.sleeper.com/projections/nfl/{season}/{week}?season_type=regular&position[]=QB&position[]=RB"
    "&position[]=WR&position[]=TE&position[]=DEF&order_by=pts_ppr"
)
SALARY_URL = "http://rotoguru1.com/cgi-bin/fyday.pl?week={week}&year={season}&game=dk&scsv=1"
SALARY_COLUMNS = ["week", "season", "gid", "raw_name", "pos", "team", "ha", "opp", "pts", "Salary"]
# RotoGuru's team codes that are not DraftKings' own in lower case.
SALARY_TEAMS = {
    "gnb": "GB",
    "kan": "KC",
    "nor": "NO",
    "nwe": "NE",
    "sfo": "SF",
    "tam": "TB",
    "lvr": "LV",
    "oak": "LV",
    "sdg": "LAC",
    "jac": "JAX",
}
MAIN_SLATE = ("12:55", "16:30")  # Sunday kickoffs, ET

SALARY_CAP = 50_000
POSITIONS = ("QB", "RB", "WR", "TE", "DST")
MAX_SHARED = 7  # two lineups of one set differ by at least two players
K = 10  # lineups per slate
SHAPES = ({"RB": 3, "WR": 3, "TE": 1}, {"RB": 2, "WR": 4, "TE": 1}, {"RB": 2, "WR": 3, "TE": 2})
STEP = 1.5  # points below the ceiling the search opens with, and widens by, until it has `k` lineups
BASE = "base"
MIN_FIT_POINTS = 3.0  # rows a correction is learned from and applied to
MIN_ERROR_POINTS = 4.0  # rows the squared error is read on


# ---------------------------------------------------------------------------------------------------------
# Lineups
# ---------------------------------------------------------------------------------------------------------


def _priced(values: np.ndarray, salaries: np.ndarray, count: int, price: float) -> float:
    """The most `count` players can be worth once each pays `price` points per dollar of salary."""
    worth = values - price * salaries
    return float(np.partition(worth, -count)[-count:].sum()) if len(worth) >= count else -math.inf


def _groups(
    values: np.ndarray, salaries: np.ndarray, count: int, price: float, slack: float
) -> tuple[np.ndarray, np.ndarray]:
    """Every choice of `count` players whose priced worth is within `slack` of the best such choice, and how
    far below it each is, closest first."""
    worth = values - price * salaries
    order = np.argsort(-worth, kind="stable")
    # swapped for the last man of the best group, a player this far down already costs more than the slack
    order = order[worth[order] >= worth[order[count - 1]] - slack - 1e-9]
    top = worth[order[:count]].sum()
    chosen = np.empty((1, 0), dtype=int)
    total = np.zeros(1)
    for i in range(count):  # one player at a time, in worth order, dropping what can no longer make it
        last = chosen[:, -1] if i else np.full(1, -1)
        row, nxt = np.nonzero(np.arange(len(order))[None, :] > last[:, None])
        partial = total[row] + worth[order[nxt]]
        left = count - i - 1  # the players still to come are at best the ones right behind this one
        tail = np.concatenate([[0.0], np.cumsum(worth[order])])
        end = nxt + 1 + left
        possible = end <= len(order)
        row, nxt, partial, end = row[possible], nxt[possible], partial[possible], end[possible]
        near = partial + tail[end] - tail[nxt + 1] >= top - slack - 1e-9
        chosen = np.column_stack([chosen[row[near]], nxt[near]])
        total = partial[near]
    short = np.maximum(top - total, 0.0)
    by = np.argsort(short, kind="stable")
    return order[chosen[by]], short[by]


def _shape_price(players: dict[str, tuple], shape: dict[str, int]) -> tuple[float, float]:
    """(ceiling, price): the salary price that gives this shape its lowest ceiling. At any price no legal
    lineup is worth more than the cap's price plus the best priced group of each position (weak duality), and
    that bound is convex in the price, so a ternary search finds the tightest one."""

    def ceiling(price: float) -> float:
        return price * SALARY_CAP + sum(_priced(v, s, shape[p], price) for p, (_, v, s) in players.items())

    low, high = 0.0, 0.02  # 20 points per $1,000 is far beyond any real exchange rate
    for _ in range(60):
        a, b = low + (high - low) / 3, high - (high - low) / 3
        if ceiling(a) <= ceiling(b):
            high = b
        else:
            low = a
    return ceiling(low), low


def _shape_lineups(
    players: dict[str, tuple], shape: dict[str, int], price: float, slack: float
) -> tuple[np.ndarray, np.ndarray]:
    """Every legal lineup of this shape within `slack` points of its ceiling: rows of the pool, and points."""
    rows = np.empty((1, 0), dtype=int)
    short, cost, points = np.zeros(1), np.zeros(1), np.zeros(1)
    for position, (index, values, salaries) in players.items():
        group, off = _groups(values, salaries, shape[position], price, slack)
        room = np.searchsorted(off, slack - short + 1e-9, side="right")  # `off` is sorted
        left = np.repeat(np.arange(len(rows)), room)
        right = np.arange(len(left)) - np.repeat(np.cumsum(room) - room, room)
        rows = np.column_stack([rows[left], index[group[right]]])
        short = short[left] + off[right]
        cost = cost[left] + salaries[group].sum(axis=1)[right]
        points = points[left] + values[group].sum(axis=1)[right]
    # money left over is worth its price too, so it counts against the ceiling
    legal = (cost <= SALARY_CAP) & (short + price * (SALARY_CAP - cost) <= slack + 1e-9)
    return rows[legal], points[legal]


def best_lineups(pool: pd.DataFrame, column: str, k: int = K) -> list[list]:
    """The `k` best legal Classic lineups by `column`, best first, as lists of `pool` index labels; each
    differs from every earlier one by at least two players. Fewer when the pool runs out.

    Exact, and one pass a slate: each roster shape gets a proven ceiling (`_shape_price`), every lineup within
    a few points of the highest ceiling is listed (`_shape_lineups`), and the `k` are read off that list best
    first. A lineup not on the list is worth less than all of them, so when the list holds `k` they are the
    answer; when it does not, it is widened by `STEP`. `tests/research/test_history_bench.py` checks it
    against an integer program."""
    pool = pool[pool[column] > 0]
    value, salary = pool[column].to_numpy(float), pool["Salary"].to_numpy(float)
    position = pool["Position"].to_numpy()
    players = {}
    for p in POSITIONS:
        at = np.flatnonzero(position == p)
        players[p] = (at, value[at], salary[at])
    shapes = [{"QB": 1, "DST": 1, **s} for s in SHAPES]
    shapes = [s for s in shapes if all(len(players[p][0]) >= n for p, n in s.items())]
    if not shapes:
        return []
    ceilings = [_shape_price(players, s) for s in shapes]
    top = max(c for c, _ in ceilings)
    floor = top
    while True:
        floor -= STEP
        found = [
            _shape_lineups(players, s, price, c - floor)
            for s, (c, price) in zip(shapes, ceilings, strict=True)
            if c >= floor
        ]
        rows = np.vstack([r for r, _ in found])
        points = np.concatenate([p for _, p in found])
        picked = _spread_out(rows, points, k, len(pool))
        if len(picked) == k or floor <= 0:
            return [list(pool.index[np.sort(r)]) for r in picked]


def _spread_out(rows: np.ndarray, points: np.ndarray, k: int, size: int) -> list[np.ndarray]:
    """The best `k` of `rows`, best first, each sharing at most `MAX_SHARED` players with any before."""
    rows = rows[np.argsort(-np.round(points, 9), kind="stable")]
    out = []
    while len(rows) and len(out) < k:
        first = np.zeros(size, dtype=int)
        first[rows[0]] = 1
        out.append(rows[0])
        rows = rows[first[rows].sum(axis=1) <= MAX_SHARED]
    return out


def slate_points(args: tuple[pd.DataFrame, Sequence[str], int]) -> dict[str, tuple[float, float]]:
    """{column: (mean actual, mean projected) points of its best lineups}, one slate; `pts` is the actual."""
    pool, columns, k = args
    out = {}
    for column in columns:
        found = best_lineups(pool, column, k)
        if found:
            out[column] = (
                float(np.mean([pool.loc[x, "pts"].sum() for x in found])),
                float(np.mean([pool.loc[x, column].sum() for x in found])),
            )
    return out


def lineup_points(
    frame: pd.DataFrame, columns: Sequence[str], *, k: int = K, workers: int | None = None
) -> pd.DataFrame:
    """One row per slate (`season`, `week`) and column: `actual` and `projected` points of its best lineups.
    `workers=1` stays in this process."""
    needed = ["Position", "Salary", "pts", *columns]
    slates = [(key, part[needed]) for key, part in frame.groupby(["season", "week"])]
    jobs = [(part, tuple(columns), k) for _, part in slates]
    workers = workers or max(1, (os.cpu_count() or 2) - 2)
    if workers == 1 or len(jobs) < 2:
        results = [slate_points(j) for j in jobs]
    else:
        with ProcessPoolExecutor(min(workers, len(jobs))) as pool:
            results = list(pool.map(slate_points, jobs))
    rows = [
        {"season": key[0], "week": key[1], "column": c, "actual": a, "projected": p}
        for (key, _), found in zip(slates, results, strict=True)
        for c, (a, p) in found.items()
    ]
    return pd.DataFrame(rows, columns=["season", "week", "column", "actual", "projected"])


# ---------------------------------------------------------------------------------------------------------
# Comparing
# ---------------------------------------------------------------------------------------------------------


def mean_se(values: Sequence[float]) -> tuple[float, float]:
    x = np.asarray(values, dtype=float)
    if len(x) == 0:
        return math.nan, math.nan
    return float(x.mean()), float(x.std(ddof=1) / math.sqrt(len(x))) if len(x) > 1 else math.nan


def compare(
    frame: pd.DataFrame, columns: Sequence[str], *, k: int = K, workers: int | None = None
) -> pd.DataFrame:
    """Each column against `BASE`, slates as the unit: lineup points gained (mean, SE, median, share of slates
    ahead, by season), how far the lineups fell short of their projection, and the gain in squared error."""
    points = lineup_points(frame, [BASE, *columns], k=k, workers=workers)
    actual = points.pivot(index=["season", "week"], columns="column", values="actual")
    short = points.assign(short=points["projected"] - points["actual"]).groupby("column")["short"].mean()
    rated = frame[frame[BASE] >= MIN_ERROR_POINTS]
    rows = []
    for column in columns:
        gain = (actual[column] - actual[BASE]).dropna()
        better = (rated["pts"] - rated[BASE]) ** 2 - (rated["pts"] - rated[column]) ** 2
        mean, se = mean_se(gain)
        error, error_se = mean_se(better.groupby([rated["season"], rated["week"]]).mean())
        rows.append(
            {
                "candidate": column,
                "slates": len(gain),
                "gain": mean,
                "se": se,
                "median": float(gain.median()),
                "ahead": float((gain > 0).mean()),
                "short": float(short[column]),
                "base short": float(short[BASE]),
                "sq err gain": error,
                "sq err se": error_se,
                **{str(s): float(g.mean()) for s, g in gain.groupby("season")},
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------------------------------------
# Candidates
# ---------------------------------------------------------------------------------------------------------


def cell_bias(train: pd.DataFrame, rows: pd.DataFrame, shrink: float = calibration.CAL_SHRINK_K) -> pd.Series:
    """`rows`' base plus CalPts' own correction: `train`'s shrunk mean miss per (position, salary tier)."""
    train = train[train[BASE] >= MIN_FIT_POINTS]
    tier = calibration.tier_index(train["Position"], train["Salary"])
    miss = (train["pts"] - train[BASE]).groupby([train["Position"], tier]).agg(["sum", "size"])
    bias = {
        key: calibration.shrunk_bias(float(r["sum"]), int(r["size"]), shrink) for key, r in miss.iterrows()
    }
    tiers = calibration.tier_index(rows["Position"], rows["Salary"])
    shift = [bias.get((p, t), 0.0) for p, t in zip(rows["Position"], tiers, strict=True)]
    return rows[BASE] + np.where(rows[BASE] >= MIN_FIT_POINTS, shift, 0.0)


def _in_season(frame: pd.DataFrame, shrink: float) -> pd.Series:
    """CalPts' method: each week corrected by the season's earlier weeks only."""
    parts = [
        cell_bias(frame[(frame["season"] == s) & (frame["week"] < w)], part, shrink)
        for (s, w), part in frame.groupby(["season", "week"])
    ]
    return pd.concat(parts).reindex(frame.index)


def _other_seasons(frame: pd.DataFrame, fit: Callable[[pd.DataFrame, pd.DataFrame], pd.Series]) -> pd.Series:
    parts = [fit(frame[frame["season"] != s], part) for s, part in frame.groupby("season")]
    return pd.concat(parts).reindex(frame.index)


def ridge(
    train: pd.DataFrame, rows: pd.DataFrame, features: Sequence[str], penalty: float = 100.0
) -> pd.Series:
    """`rows`' base plus a per-position ridge regression of the base's miss on standardised `features`."""
    out = rows[BASE].astype(float).copy()
    train = train[train[BASE] >= MIN_FIT_POINTS]
    for position, fit in train.groupby("Position"):
        part = rows[(rows["Position"] == position) & (rows[BASE] >= MIN_FIT_POINTS)]
        x = fit[list(features)].astype(float)
        centre, spread = x.mean(), x.std() + 1e-9
        z = ((x - centre) / spread).fillna(0.0).to_numpy()
        miss = (fit["pts"] - fit[BASE]).to_numpy(float)
        beta = np.linalg.solve(z.T @ z + penalty * np.eye(z.shape[1]), z.T @ (miss - miss.mean()))
        new = ((part[list(features)].astype(float) - centre) / spread).fillna(0.0).to_numpy()
        out.loc[part.index] += miss.mean() + new @ beta
    return out


VEGAS = ("implied", "total", "spread", "home")
CANDIDATES: dict[str, tuple[str, Callable[[pd.DataFrame], pd.Series]]] = {
    "cells": ("CalPts' cell bias, from the season's earlier weeks", lambda f: _in_season(f, 30)),
    "cells k100": ("the same, damped harder", lambda f: _in_season(f, 100)),
    "cells pooled": ("the cell bias of the other seasons", lambda f: _other_seasons(f, cell_bias)),
    "salary": (
        "base and salary, fitted on the other seasons",
        lambda f: _other_seasons(f, lambda a, b: ridge(a, b, (BASE, "Salary"))),
    ),
    "salary + vegas": (
        "the same with the implied total, total, spread and home",
        lambda f: _other_seasons(f, lambda a, b: ridge(a, b, (BASE, "Salary", *VEGAS))),
    ),
}


# ---------------------------------------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------------------------------------


def weeks_of(season: int) -> range:
    return range(1, 18 if season < 2021 else 19)


def fetch(directory: Path = HISTORY_DIR, seasons: Sequence[int] = SEASONS, *, say=print) -> int:  # noqa: ANN001
    """Download the files `directory` does not have yet, one a second; how many. A file is never replaced."""
    import httpx

    got = 0
    for folder in ("sleeper", "dk_salaries"):
        (directory / folder).mkdir(parents=True, exist_ok=True)
    for season in seasons:
        for week in weeks_of(season):
            salary = directory / "dk_salaries" / f"{season}_{week}.txt"
            sleeper = directory / "sleeper" / f"{season}_{week}.json"
            for path, url in ((sleeper, SLEEPER_URL), (salary, SALARY_URL)):
                if path.exists():
                    continue
                answer = httpx.get(url.format(season=season, week=week), timeout=60, follow_redirects=True)
                answer.raise_for_status()
                text = answer.text
                if path is salary:
                    rows = [r for r in text.splitlines() if r.startswith(f"{week};{season};")]
                    text = "\n".join(rows)
                if not text or text == "[]":
                    raise ValueError(
                        f"{season} week {week}: nothing in {url.format(season=season, week=week)}"
                    )
                path.write_text(text)
                say(f"  {path.parent.name}/{path.name}")
                got += 1
                time.sleep(1)
    return got


def read_sleeper(path: Path) -> pd.DataFrame:
    """One week's Sleeper file as `season`, `week`, `Position`, `key`, `base` (its projection in DK points),
    by the sync's own field mapping. A record with no real projection is left out, never 0."""
    from dfs.dk_scoring import score_dst_frame, score_offense_frame
    from dfs.sources import sleeper_projections as source

    offense, defense = [], []
    for record in json.loads(path.read_text()):
        position = (record.get("player") or {}).get("position")
        if position == "DEF":
            defense.append(source._extract_dst_row(record))
        elif position in POSITIONS:
            offense.append(source._extract_offense_row(record))
    parts = []
    for rows, score, needs in (
        (offense, score_offense_frame, "rec_yd"),
        (defense, score_dst_frame, "sack"),
    ):
        part = pd.DataFrame(rows).dropna(subset=[needs]) if rows else pd.DataFrame()
        if not part.empty:
            part = part.assign(**{BASE: score(part)})
            parts.append(part[["Name", "Team", "Position", BASE]])
    out = pd.concat(parts, ignore_index=True)
    season, week = path.stem.split("_")
    out["season"], out["week"] = int(season), int(week)
    out["key"] = _keys(out["Name"], out["Team"], out["Position"])
    out = out.sort_values(BASE, ascending=False).drop_duplicates(["Position", "key"])
    return out[["season", "week", "Position", "key", BASE]]


def read_salaries(path: Path) -> pd.DataFrame:
    """One week's RotoGuru file (`Last, First` names, a defense by team) with DraftKings' team codes."""
    raw = pd.read_csv(path, sep=";", header=None, names=SALARY_COLUMNS)
    raw["Position"] = raw["pos"].replace({"Def": "DST"})
    raw["Salary"] = pd.to_numeric(raw["Salary"], errors="coerce")
    raw = raw[raw["Position"].isin(POSITIONS) & (raw["Salary"] > 0)].copy()
    raw["team"] = [SALARY_TEAMS.get(t, str(t).upper()) for t in raw["team"]]
    parts = raw["raw_name"].str.partition(", ")
    raw["Name"] = (parts[2] + " " + parts[0]).str.strip()
    raw["key"] = _keys(raw["Name"], raw["team"], raw["Position"])
    raw["pts"] = pd.to_numeric(raw["pts"], errors="coerce").fillna(0.0)
    columns = ["season", "week", "Position", "key", "Name", "team", "Salary", "pts"]
    return raw[columns].drop_duplicates(["Position", "key"])


def _keys(names: pd.Series, teams: pd.Series, positions: pd.Series) -> list[str]:
    from dfs.player_join import normalize_name, normalize_team

    return [
        normalize_team(t) if p == "DST" else normalize_name(n)
        for n, t, p in zip(names, teams, positions, strict=True)
    ]


def main_slate_teams(games: pd.DataFrame, seasons: Sequence[int]) -> pd.DataFrame:
    """`season`, `week`, `team`, and that side's Vegas numbers, for every Sunday 1:00 to 4:25 ET game."""
    from dfs.model.history import team_game_context

    early, late = MAIN_SLATE
    sunday = games[
        games["season"].isin(seasons)
        & (games["weekday"] == "Sunday")
        & (games["gametime"] >= early)
        & (games["gametime"] <= late)
    ]
    return sunday[["season", "week", "game_id"]].merge(team_game_context(games), on="game_id")


def build_frame(directory: Path = HISTORY_DIR, seasons: Sequence[int] = SEASONS) -> pd.DataFrame:
    """Every main-slate player who played and had a Sleeper projection, one row each."""
    from dfs.model.data import read_games, read_season_files

    pairs = [(s, w) for s in seasons for w in weeks_of(s)]
    missing = [p for p in pairs for f in _pair(directory, *p) if not f.exists()]
    if missing:
        raise FileNotFoundError(
            f"{len(missing)} history files are missing from {directory}: run with --fetch first"
        )
    base = pd.concat([read_sleeper(_pair(directory, *p)[0]) for p in pairs], ignore_index=True)
    salaries = pd.concat([read_salaries(_pair(directory, *p)[1]) for p in pairs], ignore_index=True)
    frame = salaries.merge(main_slate_teams(read_games(), seasons), on=["season", "week", "team"])
    frame = frame.merge(base, on=["season", "week", "Position", "key"])
    stats = read_season_files(
        "stats_player", list(seasons), ["season", "week", "position", "player_display_name"]
    )
    from dfs.player_join import normalize_name

    played = {
        (int(s), int(w), normalize_name(n))
        for s, w, n in zip(stats["season"], stats["week"], stats["player_display_name"], strict=True)
    }
    in_game = [
        p == "DST" or (int(s), int(w), key) in played
        for s, w, p, key in zip(frame["season"], frame["week"], frame["Position"], frame["key"], strict=True)
    ]
    return frame[np.array(in_game) & (frame[BASE] > 0)].reset_index(drop=True)


def _pair(directory: Path, season: int, week: int) -> tuple[Path, Path]:
    return (
        directory / "sleeper" / f"{season}_{week}.json",
        directory / "dk_salaries" / f"{season}_{week}.txt",
    )


def load(directory: Path = HISTORY_DIR, *, rebuild: bool = False) -> pd.DataFrame:
    """The joined frame, from its saved file unless `rebuild` (or there is none)."""
    path = directory / FRAME_FILE
    if path.exists() and not rebuild:
        return pd.read_parquet(path)
    frame = build_frame(directory)
    frame.to_parquet(path)
    return frame


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m dfs.research.history_bench")
    parser.add_argument("--fetch", action="store_true", help="download the missing files first")
    parser.add_argument("--rebuild", action="store_true", help="rejoin the files")
    parser.add_argument("--only", help="comma-separated candidates: " + ", ".join(CANDIDATES))
    parser.add_argument("--lineups", type=int, default=K, help=f"lineups per slate (default {K})")
    args = parser.parse_args(argv)
    names = [n.strip() for n in args.only.split(",")] if args.only else list(CANDIDATES)
    unknown = [n for n in names if n not in CANDIDATES]
    if unknown:
        parser.error(f"unknown candidates {unknown}; choose from {', '.join(CANDIDATES)}")
    if args.fetch:
        print(f"{fetch()} files downloaded")
    frame = load(rebuild=args.rebuild or args.fetch)
    for name in names:
        frame[name] = CANDIDATES[name][1](frame)
        print(f"{name}: {CANDIDATES[name][0]}")
    slates = frame.groupby(["season", "week"]).ngroups
    print(
        f"\n{slates} slates, {len(frame):,} player-weeks, the {args.lineups} best lineups each, DK points\n"
    )
    print(compare(frame, names, k=args.lineups).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
