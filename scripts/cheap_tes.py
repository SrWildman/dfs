"""Item 19: why the builder uses two tight ends, and what it costs (docs/research/cheap_tes/).

    python scripts/cheap_tes.py count            # how often: saved builds, his entries, the field
    python scripts/cheap_tes.py calpts           # CalPts' miss by position and salary (T1, T2)
    python scripts/cheap_tes.py why              # the search, the shapes, the pool
    python scripts/cheap_tes.py valadj           # the builds with ValAdj blanked: are they the same?
    python scripts/cheap_tes.py cost             # saved builds and the field, 2-TE against 1-TE (T3 to T5)
    python scripts/cheap_tes.py run --workers 3  # the backtest builds (T6 to T9), saved under OUT
    python scripts/cheap_tes.py backtest         # ... and their scores

Weeks are the unit everywhere. Some arms are not settings of the builder, so this file wraps it, in this
process only: "one TE" adds "at most one TE" to every search (`one_te`), and the CalPts arms move the cheap
TEs' `CalPts` before the build (`move_cheap_te`). No builder code changes. Files only: no sheet, no network.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import types
import warnings
from collections import Counter, defaultdict
from contextlib import contextmanager, nullcontext
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

SEASON = 2026
WEEKS = (2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13)  # scored, with an earlier week to fit CalPts on
FIELD_WEEKS = (2, 4, 5, 6, 7, 8, 9, 11, 12, 13)  # with a contest's standings
BUILD_WEEKS = (7, 8, 9, 11, 12, 13)  # saved builds, scored
CHEAP = 3500
BANDS = ((0, 3000), (3001, 3500), (3501, 4000), (4001, 5000), (5001, 6000), (6001, 20000))
SHRINK = 30  # as `calibration.CAL_SHRINK_K`
OUT = Path("data/research/cheap_tes")


def mean_se(values) -> tuple[float, float, int]:  # noqa: ANN001
    v = np.asarray([x for x in values if x == x], float)
    if not len(v):
        return float("nan"), float("nan"), 0
    return float(v.mean()), float(v.std(ddof=1) / np.sqrt(len(v))) if len(v) > 1 else float("nan"), len(v)


def line(values) -> str:  # noqa: ANN001
    m, se, n = mean_se(values)
    z = m / se if se else float("nan")
    return f"{m:+.3f} (SE {se:.3f}, {z:+.1f} SE, {n} weeks, above 0 in {sum(x > 0 for x in values)})"


def rate_line(values) -> str:  # noqa: ANN001
    m, se, n = mean_se(values)
    return f"{m:.1%} (SE {se:.1%}, {n} weeks)"


def price_line(prices: list[int]) -> str:
    v = np.array(prices)
    return f"median ${np.median(v):,.0f}, {np.mean(v <= CHEAP):.0%} at ${CHEAP:,} or less"


# --- loading --------------------------------------------------------------------------------------------


@lru_cache
def scored() -> pd.DataFrame:
    from dfs import results_update

    return results_update.load_all_scored(SEASON)


def norm(name: str) -> str:
    from dfs.player_join import normalize_name

    return normalize_name(name)


@lru_cache
def players(week: int) -> dict[str, tuple[str, int, str]]:
    """`{normalised name: (position, salary, team)}` on the week's DraftKings main slate."""
    from dfs.sim import contest_retro

    frame = contest_retro.players_frame(week)
    return {
        norm(n): (str(p), int(s), str(t).upper())
        for n, p, s, t in zip(frame["Name"], frame["Position"], frame["Salary"], frame["Team"], strict=True)
    }


@lru_cache
def edge(week: int) -> pd.DataFrame:
    """The last pre-lock snapshot, main slate, CalPts on every rated row."""
    from dfs.research import curse
    from dfs.sim import contest_retro

    return curse.main_slate(contest_retro.pre_lock_edge(week), week)


@contextmanager
def no_field_features():
    """`load_real_contests` without its per-lineup field measures (nothing here reads them; minutes saved)."""
    from dfs.contests import field

    real = field.field_stats
    field.field_stats = lambda s, *_a, **_k: types.SimpleNamespace(
        features=pd.DataFrame(index=range(len(s.lineups)))
    )
    try:
        yield
    finally:
        field.field_stats = real


@lru_cache
def entered() -> list:
    from dfs import backtest

    with no_field_features():
        return backtest.load_entered(FIELD_WEEKS)


def tes(names, week: int) -> list[int] | None:  # noqa: ANN001
    """The salaries of a lineup's tight ends, cheapest first (None: a player is not on the slate file)."""
    book = players(week)
    got = [book.get(norm(n)) for n in names]
    if any(g is None for g in got):
        return None
    return sorted(g[1] for g in got if g[0] == "TE")


def saved_builds(week: int) -> list[dict]:
    """Every build of every saved round: kind, names, round."""
    data = json.loads(Path(f"data/suggest_state/{week}.json").read_text())
    return [
        {"kind": b["kind"], "names": b["names"], "round": i, "command": r.get("command", "")}
        for i, r in enumerate(data["rounds"])
        for b in r["builds"]
        if all(b["names"])
    ]


def distinct(builds: list[dict]) -> list[dict]:
    return list({tuple(sorted(b["names"])): b for b in builds}.values())


# --- 1. how often ---------------------------------------------------------------------------------------


def count() -> None:
    for kind in ("gpp", "cash"):
        print(
            f"\nTool's {kind} builds: week, distinct (n, 2-TE), every round (n, 2-TE), last round (n, 2-TE)"
        )
        shares: dict[str, list[float]] = defaultdict(list)
        tot: dict[str, Counter] = defaultdict(Counter)
        prices, seconds = [], []
        for w in (*BUILD_WEEKS, 14):
            rows = [b for b in saved_builds(w) if b["kind"] == kind]
            last = max((b["round"] for b in saved_builds(w)), default=0)
            sets = {
                "distinct": distinct(rows),
                "all": rows,
                "first": [b for b in rows if b["round"] == 0],
                "last": [b for b in rows if b["round"] == last],
            }
            out = []
            for label, builds in sets.items():
                got = [t for b in builds if (t := tes(b["names"], w)) is not None]
                two = sum(len(t) > 1 for t in got)
                out.append(f"{label} {two}/{len(got)}")
                if got and w != 14:
                    shares[label].append(two / len(got))
                    tot[label].update(n=len(got), two=two)
                if label == "distinct" and w != 14:
                    prices += [p for t in got if len(t) > 1 for p in t]
                    seconds += [t[0] for t in got if len(t) > 1]
            print(f"  W{w}: {', '.join(out)}")
        for label, v in shares.items():
            c = tot[label]
            print(f"  {label}: by week {rate_line(v)}; pooled {c['two']}/{c['n']} = {c['two'] / c['n']:.1%}")
        if prices:
            print(f"  TEs in 2-TE builds: {price_line(prices)}; the cheaper one: {price_line(seconds)}")

    print("\nSam's entered lineups (data/entered)")
    for p in sorted(Path("data/entered").glob("*.json")):
        d = json.loads(p.read_text())
        w = int(d["week"])
        got: dict[str, Counter] = defaultdict(Counter)
        for lu in d["lineups"]:
            t = tes(lu["names"], w)
            fmts = {c["format"] for c in lu["contests"]}
            cash = bool(fmts & {"Double Up", "50/50", "H2H", "Double-Up"})
            got["cash" if cash else "gpp"].update(
                n=1, two=int(t is not None and len(t) > 1), miss=int(t is None)
            )
        print(
            f"  W{w}:",
            {k: dict(v) for k, v in got.items()},
            sorted({c["format"] for lu in d["lineups"] for c in lu["contests"]}),
        )

    print("\nThe field (standings of contests Sam entered) and Sam's own lineups in them")
    for fmt in ("gpp", "cash"):
        wk, mine, cheap = defaultdict(Counter), defaultdict(Counter), []
        for e in entered():
            if e.fmt != fmt:
                continue
            f = field_tes(e)
            me = e.c.standings.lineups["entry_name"].astype(str).str.casefold() == "srwildman"
            ok = f["n_te"] >= 0
            wk[e.c.week].update(n=int((ok & ~me).sum()), two=int((f["n_te"][ok & ~me] > 1).sum()))
            mine[e.c.week].update(n=int((ok & me).sum()), two=int((f["n_te"][ok & me] > 1).sum()))
            cheap += list(f["low"][ok & (f["n_te"] > 1)])
        print(f"  {fmt}: by week", {w: f"{c['two'] / c['n']:.0%} of {c['n']}" for w, c in sorted(wk.items())})
        print(
            f"    field {rate_line([c['two'] / c['n'] for c in wk.values()])}; cheaper TE {price_line(cheap)}"
        )
        same = [c["two"] / c["n"] for w, c in wk.items() if w in BUILD_WEEKS]
        print(f"    field, the saved builds' weeks only {rate_line(same)}")
        print(
            "    Sam",
            {w: f"{c['two']}/{c['n']}" for w, c in sorted(mine.items())},
            rate_line([c["two"] / c["n"] for c in mine.values() if c["n"]]),
            f"pooled {sum(c['two'] for c in mine.values())}/{sum(c['n'] for c in mine.values())}",
        )


_FIELD: dict[str, pd.DataFrame] = {}


def field_tes(e) -> pd.DataFrame:  # noqa: ANN001
    """One row per lineup of a real contest: how many TEs (-1: a player is unknown), the cheaper's price."""
    cid = e.c.contest_id
    if cid not in _FIELD:
        book = players(e.c.week)
        n, low = [], []
        for slots in e.c.standings.lineups["slots"]:
            got = [book.get(norm(name)) for _, name in slots]
            if any(g is None for g in got):
                n.append(-1)
                low.append(0)
                continue
            s = sorted(g[1] for g in got if g[0] == "TE")
            n.append(len(s))
            low.append(s[0] if s else 0)
        _FIELD[cid] = pd.DataFrame(
            {"n_te": n, "low": low, "points": e.c.standings.lineups["points"].to_numpy(float)}
        )
    return _FIELD[cid]


# --- 2. CalPts ------------------------------------------------------------------------------------------


@lru_cache
def misses() -> pd.DataFrame:
    """One row per scored main-slate player-week: `CalPts` as the pre-lock snapshot had it (filled
    walk-forward where it predates the column), today's walk-forward `CalNow`, the sources and `DkActual`."""
    from dfs import calibration
    from dfs.sim import retro

    out = []
    for w in WEEKS:
        e = edge(w)
        path, _ = retro.edge_snapshot_before(w)
        raw = pd.read_csv(path)
        own = "CalPts" in raw.columns and pd.to_numeric(raw["CalPts"], errors="coerce").notna().sum() > 100
        now, _ = calibration.calpts_for_week(scored(), w, season=SEASON)
        rows = now.assign(_k=retro._id_key(now["Id"])).drop_duplicates("_k").set_index("_k")  # noqa: SLF001
        k = retro._id_key(e["Id"])  # noqa: SLF001
        f = pd.DataFrame({"week": w, "Name": e["Name"], "Position": e["Position"], "Salary": e["Salary"]})
        f["CalPts"] = pd.to_numeric(e["CalPts"], errors="coerce")
        f["live"] = own
        for col in (
            "ProjPts",
            "AggPts",
            "SleeperPts",
            "FantasyProsPts",
            "DkActual",
            "Status",
            "RosterablePool",
        ):
            f[col] = k.map(rows[col]).to_numpy()
        f["CalNow"] = k.map(rows["CalPts"]).to_numpy()
        out.append(f)
    f = pd.concat(out, ignore_index=True)
    f["RosterablePool"] = f["RosterablePool"].fillna(False).astype(bool)
    return f[
        (f["Status"] == "scored")
        & f["CalPts"].notna()
        & pd.to_numeric(f["DkActual"], errors="coerce").notna()
    ]


def by_week(f: pd.DataFrame, col: str) -> list[float]:
    """The week means of points minus `col`."""
    d = pd.to_numeric(f["DkActual"]) - pd.to_numeric(f[col], errors="coerce")
    return [float(v) for v in d.groupby(f["week"]).mean() if v == v]


def miss_line(f: pd.DataFrame, col: str = "CalPts") -> str:
    d = pd.to_numeric(f["DkActual"]) - pd.to_numeric(f[col], errors="coerce")
    return f"n {int(d.notna().sum()):4d}, by player {d.mean():+.2f}, by week {line(by_week(f, col))}"


def te_in_builds() -> set[tuple[int, str]]:
    """`(week, name)` of every TE in a saved 2-TE build."""
    out = set()
    for w in BUILD_WEEKS:
        for b in saved_builds(w):
            names = [norm(n) for n in b["names"]]
            te = [n for n in names if players(w).get(n, ("",))[0] == "TE"]
            if len(te) > 1:
                out |= {(w, n) for n in te}
    return out


def pool_names(week: int) -> set[str]:
    from dfs import pool_store
    from dfs.contests import week_frames

    snap = pool_store.pool_at(SEASON, week, week_frames.lock_utc(SEASON, week))
    return {norm(n) for n in snap.pool} if snap else set()


def calpts() -> None:
    f = misses()
    print("weeks whose snapshot had its own CalPts:", sorted(f[f["live"]]["week"].unique()))
    r = f[f["RosterablePool"]]
    te = r[(r["Position"] == "TE") & (r["Salary"] <= CHEAP)]
    print("\nT1. Cheap TE, points minus CalPts:", miss_line(te))
    print(
        "    by week",
        {w: f"{(g['DkActual'] - g['CalPts']).mean():+.1f} (n {len(g)})" for w, g in te.groupby("week")},
    )
    wr = r[r["Position"].isin(["RB", "WR"]) & (r["Salary"] <= CHEAP)]
    print("    RB/WR at the same price:", miss_line(wr), dict(wr["Position"].value_counts()))
    a = te.assign(d=te["DkActual"] - te["CalPts"]).groupby("week")["d"].mean()
    b = wr.assign(d=wr["DkActual"] - wr["CalPts"]).groupby("week")["d"].mean()
    print("T2. Cheap TE minus cheap RB/WR:", line((a - b).dropna().tolist()))
    print("\nLooks (description)")
    for label, g in (
        ("live-CalPts weeks only", te[te["live"]]),
        ("walk-forward, today's method", None),
        (
            "every listed TE, not just the rosterable pool",
            f[(f["Position"] == "TE") & (f["Salary"] <= CHEAP)],
        ),
        ("under $3,500 (CalPts' own tier)", te[te["Salary"] < CHEAP]),
        (
            "the review's own cut: every listed TE, CalPts 5 or more, live-CalPts weeks",
            f[(f["Position"] == "TE") & (f["Salary"] <= CHEAP) & (f["CalPts"] >= 5) & f["live"]],
        ),
        (
            "cheap TEs outside the rosterable pool",
            f[(f["Position"] == "TE") & (f["Salary"] <= CHEAP) & ~f["RosterablePool"]],
        ),
    ):
        print(f"  {label}:", miss_line(te, "CalNow") if g is None else miss_line(g))
    for col in ("ProjPts", "AggPts", "SleeperPts", "FantasyProsPts"):
        print(f"  by {col}:", miss_line(te, col))
    used = te_in_builds()
    key = list(zip(f["week"], f["Name"].map(norm), strict=True))
    inb = pd.Series([k in used for k in key], index=f.index)
    for label, g in (
        ("all TEs in saved 2-TE builds", f[inb]),
        (f"  of them ${CHEAP} or less", f[inb & (f["Salary"] <= CHEAP)]),
    ):
        print(f"  {label}:", miss_line(g))
    inp = pd.Series([n in pool_names(w) if w in BUILD_WEEKS else False for w, n in key], index=f.index)
    p = f[inp]
    for pos in ("RB", "WR", "TE"):
        for lo, hi in ((0, 3500), (3501, 4500), (4501, 6000), (6001, 20000)):
            g = p[(p["Position"] == pos) & p["Salary"].between(lo, hi)]
            if len(g):
                print(f"  his pool {pos} {lo}-{hi}: {miss_line(g)}")
    print("\nPosition and price, rosterable pool: points minus CalPts (and minus TFFB)")
    for pos in ("QB", "RB", "WR", "TE"):
        for lo, hi in BANDS:
            g = r[(r["Position"] == pos) & r["Salary"].between(lo, hi)]
            if len(g) >= 10:
                per = 1000 * g["CalPts"].sum() / g["Salary"].sum()
                act = 1000 * g["DkActual"].sum() / g["Salary"].sum()
                tffb = np.mean(by_week(g, "ProjPts"))
                print(
                    f"  {pos} {lo:>5}-{hi:<5} {miss_line(g)} | TFFB {tffb:+.2f}"
                    f" | CalPts/$1K {per:.2f}, real {act:.2f}"
                )


# --- 4. cost, from what was really built ----------------------------------------------------------------


def percentiles(week: int, fmt: str, points: float) -> float:
    """The mean finish percentile of `points` over the week's contests of that kind."""
    return float(np.mean([e.percentile(points) for e in entered() if e.c.week == week and e.fmt == fmt]))


@lru_cache
def real_points(week: int) -> dict[str, float]:
    from dfs import backtest

    out = {norm(n): float(v) for n, v in zip(edge(week)["Name"], _fallback(week), strict=True) if v == v}
    out.update(backtest.week_points(entered(), week))
    return out


def _fallback(week: int) -> list[float]:
    from dfs.research import curse

    e = edge(week)
    got = curse.realized_points(e, scored(), {}, week)
    return [got[str(n)] for n in e["Name"]]


def gaps(per_week: dict[int, tuple[list, list]]) -> list[float]:
    return [float(np.mean(a) - np.mean(b)) for a, b in per_week.values() if a and b]


def cost() -> None:
    for kind in ("gpp", "cash"):
        for label in ("distinct", "last round"):
            pts: dict[int, tuple[list, list]] = {w: ([], []) for w in BUILD_WEEKS}
            pct: dict[int, tuple[list, list]] = {w: ([], []) for w in BUILD_WEEKS}
            for w in BUILD_WEEKS:
                rows = saved_builds(w)
                last = max(b["round"] for b in rows)
                rows = [b for b in rows if b["kind"] == kind]
                for b in distinct(rows) if label == "distinct" else [b for b in rows if b["round"] == last]:
                    t = tes(b["names"], w)
                    p = sum(real_points(w).get(norm(n), float("nan")) for n in b["names"])
                    if t is None or p != p:
                        continue
                    side = 0 if len(t) > 1 else 1
                    pts[w][side].append(p)
                    pct[w][side].append(percentiles(w, kind, p))
            name = " (T3, T4)" if kind == "gpp" and label == "distinct" else ""
            print(f"\nSaved {kind} builds ({label}), 2-TE minus 1-TE{name}")
            print("  points:", line(gaps(pts)), {w: f"{len(a)}v{len(b)}" for w, (a, b) in pts.items()})
            print("  percentile:", line(gaps(pct)))
            print(
                "  by week pct:",
                {w: f"{np.mean(a):.2f} v {np.mean(b):.2f}" for w, (a, b) in pct.items() if a and b},
            )
    for fmt in ("gpp", "cash"):
        d, d10, dc, cheap = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
        n = Counter()
        for e in entered():
            if e.fmt != fmt:
                continue
            f = field_tes(e)
            f = f[f["n_te"] > 0]
            q = f["points"].map(e.percentile)
            two = f["n_te"] > 1
            if two.sum() < 5:
                continue
            w = e.c.week
            n.update(two=int(two.sum()), one=int((~two).sum()))
            d[w].append(q[two].mean() - q[~two].mean())
            top = f["points"] >= e.line(0.10) - 1e-9
            d10[w].append(top[two].mean() - top[~two].mean())
            paid = f["points"] >= e.line(min(1.0, e.c.places_paid / len(e.sorted_pts))) - 1e-9
            dc[w].append(paid[two].mean() - paid[~two].mean())
            c2 = two & (f["low"] <= CHEAP)
            if c2.sum() >= 5:
                cheap[w].append(q[c2].mean() - q[~two].mean())
        print(f"\nThe field's {fmt} lineups, 2-TE minus 1-TE (n {dict(n)}){' (T5)' if fmt == 'gpp' else ''}")
        for label, x in (
            ("percentile", d),
            ("top 10%", d10),
            ("cash rate", dc),
            ("percentile, a cheap TE among the two", cheap),
        ):
            print(f"  {label}: {line([float(np.mean(v)) for v in x.values()])}")
            if 2 in x:
                late = [float(np.mean(v)) for w, v in x.items() if w != 2]
                print(f"    without Week 2 (one 100-entry contest): {line(late)}")
        print("  by week:", {w: f"{np.mean(v):+.3f}" for w, v in sorted(d.items())})
    print("\nSam's own GPP entries, 2-TE minus 1-TE, percentile")
    mine: dict[int, tuple[list, list]] = defaultdict(lambda: ([], []))
    for e in entered():
        if e.fmt == "gpp":
            f = field_tes(e)
            me = e.c.standings.lineups["entry_name"].astype(str).str.casefold().to_numpy() == "srwildman"
            for n_te, p in zip(f["n_te"][me], f["points"][me], strict=True):
                if n_te > 0:
                    mine[e.c.week][0 if n_te > 1 else 1].append(e.percentile(p))
    print(f"  {line(gaps(mine))}, {sum(len(a) for a, _ in mine.values())} of them 2-TE")


# --- 3 and 5. builds ------------------------------------------------------------------------------------

# arm -> (pool, what it is). The first four carry T6 to T9; the rest are looks.
ARMS = {
    "today": ("auto", "today's builder"),
    "one_te": ("auto", "held to one TE"),
    "te_walk": ("auto", "cheap TEs moved by their miss in earlier weeks"),
    "te_all": ("auto", "cheap TEs moved by their miss over all weeks (hindsight)"),
    "te_less": ("auto", "cheap TEs cut 0.9 in every week, the review's number"),
    "tffb": ("auto", "built on TFFB's points instead of CalPts"),
    "constructed": ("constructed", "the top CalPts per position, not his pool"),
}


@contextmanager
def one_te():
    """At most one TE in every lineup the builder's searches return: a test on a partial lineup, added to the
    searches' own (`top_lineups(feasible=...)`)."""
    from dfs import build_exact
    from dfs import lineup_shapes as sh
    from dfs import lineup_suggest as ls

    real = build_exact.top_lineups

    def capped(state, candidates, *, leaf_filter=None, feasible=None, rules=None, **kw):  # noqa: ANN001, ANN202
        def few(placed, rest):  # noqa: ANN001, ANN202
            return sum(p.position == "TE" for p in placed) < 2 and (
                feasible is None or feasible(placed, rest)
            )

        def leaf(players):  # noqa: ANN001, ANN202
            return sum(p.position == "TE" for p in players) < 2 and (
                leaf_filter is None or leaf_filter(players)
            )

        rules = rules if rules is not None else build_exact.rules_of(leaf_filter)
        return real(state, candidates, leaf_filter=leaf, feasible=few, rules=rules, **kw)

    ls.top_lineups = sh.top_lineups = capped
    try:
        yield
    finally:
        ls.top_lineups = sh.top_lineups = real


def cheap_te_offset(before_week: int | None) -> float:
    """The cheap TEs' mean miss over the weeks before `before_week`, shrunk as CalPts' cells are; over every
    week and unshrunk with None (hindsight)."""
    f = misses()
    f = f[f["RosterablePool"] & (f["Position"] == "TE") & (f["Salary"] <= CHEAP)]
    if before_week is None:
        return float((f["DkActual"] - f["CalNow"]).mean())
    f = f[f["week"] < before_week]
    return float((f["DkActual"] - f["CalPts"]).sum() / (len(f) + SHRINK))


def move_cheap_te(frame: pd.DataFrame, points: float) -> pd.DataFrame:
    """`frame` with every cheap TE's CalPts moved by `points` (never under 0.1: the simulator needs one)."""
    out = frame.copy()
    cal = pd.to_numeric(out["CalPts"], errors="coerce")
    cheap = (out["Position"] == "TE") & (pd.to_numeric(out["Salary"], errors="coerce") <= CHEAP) & cal.notna()
    out["CalPts"] = cal.mask(cheap, (cal + points).clip(lower=0.1))
    return out


def job(args: tuple[int, str]) -> str:
    """One week's builds under one arm, saved (a saved one is kept)."""
    import time

    week, arm = args
    path = OUT / f"w{week:02d}-{arm}.json"
    if path.exists():
        return f"W{week} {arm}: saved"
    warnings.simplefilter("ignore")
    from dfs import backtest, build_exact, gpp_fill
    from dfs import backtest_settings as bs
    from dfs import lineup_suggest as ls
    from dfs.research import curse

    t0 = time.monotonic()
    settings = bs.Settings(name=arm, pool=ARMS[arm][0], solver="exact")
    wi = curse.Study([week]).weeks[week]
    ctx = backtest.make_context(wi, settings)
    offset = {
        "te_walk": lambda: cheap_te_offset(week),
        "te_all": lambda: cheap_te_offset(None),
        "te_less": lambda: -0.9,
    }
    if arm in offset:
        points = offset[arm]()
        ctx.edge = move_cheap_te(ctx.edge, points)
        ctx.notes.append(f"cheap TEs moved {points:+.2f}")
    if arm == "tffb":
        ctx.edge = curse.with_projection(
            ctx.edge, pd.to_numeric(ctx.edge["ProjPts"], errors="coerce").fillna(0.1)
        )
    seen: list[dict] = []
    real = gpp_fill.fill

    def watch(scored_, **kw):  # noqa: ANN001, ANN003, ANN202
        for s in scored_:
            seen.append(
                {
                    "qb": next(p.name for p in s.players if p.position == "QB"),
                    "te": sum(p.position == "TE" for p in s.players),
                    "proj": s.projection,
                    "top1": s.p_gpp,
                }
            )
        return real(scored_, **kw)

    gpp_fill.fill = watch
    try:
        with build_exact.use("exact"), one_te() if arm == "one_te" else nullcontext():
            ctx = backtest.prepare_context(ctx)
            builds = backtest.build_prepared(ctx)
            free = ls.pool_for(ctx.edge, ctx.tags, ls.GPP_TAGS, now=ctx.now, metric=ctx.metric, any_dst=True)
            best, _ = ls.cash_lineups(free, cap=ctx.cap)  # his GPP pool, no stack asked for
    finally:
        gpp_fill.fill = real
    rec = {
        "week": week,
        "arm": arm,
        "notes": ctx.notes,
        "builds": [backtest.build_record(b) for b in builds],
        "candidates": seen,
        "no_stack": [sum(p.position == "TE" for p in lu) for lu in best],
        "pool": {k: [p.salary for p in free if p.position == k] for k in ("QB", "RB", "WR", "TE")},
    }
    for r, b in zip(rec["builds"], builds, strict=True):
        qb = next(p for p in b.players if p.position == "QB")
        r["te"] = [
            [
                p.name,
                p.salary,
                p.value,
                "mate" if p.team == qb.team else "back" if p.team == qb.opp else "none",
            ]
            for p in b.players
            if p.position == "TE"
        ]
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec))
    two = sum(len(r["te"]) > 1 for r in rec["builds"])
    return f"W{week} {arm}: {len(builds)} builds, {two} with two TEs, {time.monotonic() - t0:.0f} s"


def run(workers: int) -> None:
    jobs = [(w, a) for a in ARMS for w in FIELD_WEEKS]
    with mp.get_context("spawn").Pool(workers, maxtasksperchild=4) as pool:
        for text in pool.imap_unordered(job, jobs):
            print(text, flush=True)


def record(week: int, arm: str) -> dict:
    return json.loads((OUT / f"w{week:02d}-{arm}.json").read_text())


def two_te_share(rec: dict, kind: str = "gpp") -> float:
    got = [len(b["te"]) > 1 for b in rec["builds"] if b["kind"] == kind]
    return float(np.mean(got)) if got else float("nan")


def why() -> None:
    print("Two-TE share of the rebuilt GPP builds (and the cash build), by arm, and minus today's")
    base = {w: two_te_share(record(w, "today")) for w in FIELD_WEEKS}
    for arm, (_, text) in ARMS.items():
        got = {w: two_te_share(record(w, arm)) for w in FIELD_WEEKS}
        cash = [two_te_share(record(w, arm), "cash") for w in FIELD_WEEKS]
        n = sum(sum(b["kind"] == "gpp" for b in record(w, arm)["builds"]) for w in FIELD_WEEKS)
        print(
            f"  {arm} ({text}): {rate_line(list(got.values()))}, n {n} builds, cash {np.nanmean(cash):.0%}; "
            f"minus today {line([got[w] - base[w] for w in FIELD_WEEKS])}"
        )
        print(
            "     ",
            {w: f"{v:.0%}" for w, v in got.items()},
            [x for w in FIELD_WEEKS for x in record(w, arm)["notes"] if "cheap TEs" in x],
        )
    saved = {
        w: np.mean(
            [
                len(t) > 1
                for b in distinct([b for b in saved_builds(w) if b["kind"] == "gpp"])
                if (t := tes(b["names"], w))
            ]
        )
        for w in BUILD_WEEKS
    }
    field = defaultdict(Counter)
    for e in entered():
        if e.fmt == "gpp":
            f = field_tes(e)
            field[e.c.week].update(n=int((f["n_te"] >= 0).sum()), two=int((f["n_te"] > 1).sum()))
    share = {w: c["two"] / c["n"] for w, c in field.items()}
    print("\nSaved builds minus the field:", line([saved[w] - share[w] for w in BUILD_WEEKS]))
    print("Rebuilt (today) minus the field:", line([base[w] - share[w] for w in FIELD_WEEKS]))
    x, y = [base[w] for w in FIELD_WEEKS], [share[w] for w in FIELD_WEEKS]
    rho = pd.Series(x).corr(pd.Series(y), method="spearman")
    print(f"  rank correlation over weeks, rebuilt and field: {rho:+.2f}")

    print("\nWhere in the builder it happens (today's arm; two-TE share, by week)")
    rows = defaultdict(list)
    for w in FIELD_WEEKS:
        r = record(w, "today")
        c = pd.DataFrame(r["candidates"])
        rows["1. best 300 lineups of his pool by CalPts, no stack asked for"].append(
            np.mean([t > 1 for t in r["no_stack"]])
        )
        rows["2. the GPP search's stacked candidates"].append((c["te"] > 1).mean())
        rows["3. of them, each QB's ten best by Top 1%"].append(
            (c.sort_values("top1", ascending=False).groupby("qb").head(10)["te"] > 1).mean()
        )
        rows["4. the builds chosen"].append(two_te_share(r))
        top = c.groupby(["qb", c["te"] > 1])["top1"].mean().unstack()
        if top.shape[1] == 2:
            rows["Top 1%, 2-TE minus 1-TE candidates of the same QB"].append((top[True] - top[False]).mean())
        one = pd.DataFrame(record(w, "one_te")["candidates"]).groupby("qb")["proj"].max()
        two = c[c["te"] > 1].groupby("qb")["proj"].max()
        rows["CalPts, the best 2-TE lineup minus the best 1-TE one, same QB"].append(
            (two - one).dropna().mean()
        )
    for label, v in rows.items():
        print(f"  {label}: {line(v) if 'minus' in label else rate_line(v)}")

    print("\nThe two TEs of a rebuilt 2-TE GPP build (today's arm)")
    role, low, n = Counter(), [], 0
    for w in FIELD_WEEKS:
        for b in record(w, "today")["builds"]:
            if b["kind"] == "gpp" and len(b["te"]) > 1:
                n += 1
                roles = {t[3] for t in b["te"]}
                role[
                    "a TE is the QB's mate"
                    if "mate" in roles
                    else "a TE is the bring-back"
                    if "back" in roles
                    else "neither"
                ] += 1
                low.append(min(t[1] for t in b["te"]))
    print(f"  n {n}: {dict(role)}; the cheaper one: {price_line(low)}")
    print("\nHis pool: players at $4,000 or less, by position (weeks with a saved pool)")
    for w in BUILD_WEEKS:
        print(
            f"  W{w}:",
            {
                k: f"{sum(x <= 4000 for x in v)} of {len(v)}"
                for k, v in record(w, "today")["pool"].items()
                if k != "QB"
            },
        )
    print("\nThe five best by CalPts (then TFFB) at each price: what they projected, what they scored")
    f = misses()
    for top in (3500, 4000, 4500):
        for col in ("CalPts", "ProjPts"):
            best = {}
            for pos in ("RB", "WR", "TE"):
                g = f[(f["Position"] == pos) & (f["Salary"] <= top)].sort_values(
                    ["week", col], ascending=[True, False]
                )
                best[pos] = g.groupby("week").head(5).groupby("week")[[col, "DkActual"]].mean()
            print(
                f"  ${top} or less by {col}:",
                {
                    p: f"{b[col].mean():.1f} then {b['DkActual'].mean():.1f}"
                    for p, b in best.items()
                    if len(b)
                },
                "TE minus WR: projected",
                f"{(best['TE'][col] - best['WR'][col]).mean():+.1f}, scored",
                line((best["TE"]["DkActual"] - best["WR"]["DkActual"]).tolist()),
            )


def valadj() -> None:
    """Week 13's builds again with Val and ValAdj blanked."""
    from dfs import backtest, build_exact
    from dfs import backtest_settings as bs
    from dfs.research import curse

    ctx = backtest.make_context(curse.Study([13]).weeks[13], bs.Settings(name="valadj", solver="exact"))
    ctx.edge = ctx.edge.copy()
    ctx.edge[["Val", "ValAdj"]] = float("nan")
    with build_exact.use("exact"):
        builds = backtest.build_prepared(backtest.prepare_context(ctx))
    same = [b["names"] for b in record(13, "today")["builds"]] == [
        [p.name for p in b.players] for b in builds
    ]
    print("Week 13 without Val and ValAdj, the same builds:", same)


def backtest_scores() -> pd.DataFrame:
    """Every arm's builds in every contest he entered, scored on the real field (`backtest.score_week`)."""
    from dfs import backtest
    from dfs import backtest_settings as bs

    out = []
    for arm in ARMS:
        for w in FIELD_WEEKS:
            rec = record(w, arm)
            rec["builds"] = [{**b, "number": b["number"]} for b in rec["builds"]]
            names = {n for b in rec["builds"] for n in b["names"]}
            actual = types.SimpleNamespace(
                actual={n: real_points(w).get(norm(n), float("nan")) for n in names}
            )
            rows, dropped = backtest.score_week(
                w, rec, entered(), actual, bs.Settings(name=arm, solver="exact")
            )
            if dropped:
                print(f"  {arm} W{w}: {len(dropped)} builds dropped, a player's score is unknown")
            out.append(rows.assign(side=arm))
    return pd.concat(out, ignore_index=True)


def backtest_stage() -> None:
    from dfs import backtest

    rows = backtest_scores()
    for fmt in ("gpp", "cash"):
        print(f"\n{fmt.upper()}")
        for arm in ARMS:
            d = rows[(rows["side"] == arm) & (rows["fmt"] == fmt)]
            for scope in ("any", "entry"):
                g = d[d["scope"] == scope]
                m = g.groupby("week")[["pct", "points", "top10", "cashed"]].mean().mean()
                print(
                    f"  {arm:12} {scope:5}: n {len(g)} entries, percentile {m['pct']:.3f}, "
                    f"points {m['points']:.1f}, top 10% {m['top10']:.1%}, cashed {m['cashed']:.1%}"
                )
                if arm == "today":
                    continue
                for col in ("pct", "points", "top10", "cashed"):
                    a = g.groupby("week")[col].mean()
                    b = (
                        rows[(rows["side"] == "today") & (rows["fmt"] == fmt) & (rows["scope"] == scope)]
                        .groupby("week")[col]
                        .mean()
                    )
                    x = (a - b).dropna()
                    check = backtest.paired_metric(rows, arm, "today", col, scope, fmt)
                    assert abs(check["diff_week"] - x.mean()) < 1e-9
                    by = (
                        {w: f"{v:+.3f}" for w, v in x.items()}
                        if col in ("pct", "points") and scope == "any"
                        else ""
                    )
                    print(f"      {col} minus today: {line(x.tolist())} {by}")
    print("\nThe rebuilt builds, 2-TE minus 1-TE inside today's arm (GPP, any contest)")
    tw = rows[(rows["side"] == "today") & (rows["fmt"] == "gpp") & (rows["scope"] == "any")].copy()
    two = {}
    for w in FIELD_WEEKS:
        for b in record(w, "today")["builds"]:
            if b["kind"] == "gpp":
                p = round(sum(real_points(w).get(norm(n), float("nan")) for n in b["names"]), 2)
                two[(w, p)] = len(b["te"]) > 1
    tw["two"] = [two.get((w, round(p, 2))) for w, p in zip(tw["week"], tw["points"], strict=True)]
    tw = tw[tw["two"].notna()]
    for col in ("pct", "points"):
        g = tw.groupby(["week", "two"])[col].mean().unstack()
        print(f"  {col}: {line((g[True] - g[False]).dropna().tolist())}")


STAGES = {
    "count": count,
    "calpts": calpts,
    "why": why,
    "valadj": valadj,
    "cost": cost,
    "backtest": backtest_stage,
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage")
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    warnings.simplefilter("ignore")
    run(args.workers) if args.stage == "run" else STAGES[args.stage]()


if __name__ == "__main__":
    main()
