"""ST1 (research/registry.toml): when TFFB has cut a player well below the other sources, does leaving the
lagging sources out of the blend make CalPts better? Sam, 2026-12-13: "Gibbs is likely not playing today but
we keep putting his CalPts up because sources are dropping him and we keep their old values."

**The rule at a threshold `t`** (`fires`, `ruled`). Others = Sleeper, FantasyPros, ESPN and the props,
whichever have him (`MIN_OTHERS` or more). It fires when TFFB is below `t` x the others' median and that
median is `MIN_MEDIAN`+; never for a DST, never for a player who is not playing (`calibration.not_playing`
already makes him 0). A source is then lagging when TFFB is below `t` x that source, and AggPts and CalPts
are the blend without the lagging sources, at the usual weights and with no cell bias.

**No lookahead.** Each week's CalPts is walk-forward (`calibration.calpts_for_week`), and so is `t`
(`choose_threshold`): the one with the lowest error over the earlier weeks' candidate rows (the rows it
fires on at 80%), or none. Every player's sources and `Avail` come from snapshots taken before his own kickoff
(`pre_lock`: the scored file takes them at the week's reference moment, which can differ from his own).

**The outcome** is DK points, 0 for a listed player who did not play (`dnp`); `unmatched` rows are left out.
The baseline is CalPts with the not-playing fix in, so the rule gets no credit for what that fix does.

Read 2026-12-29: FAILED, so nothing here is used by a sync or a build (the report:
`docs/research/stale_sources/ST1_STALE_SOURCES.md`). Pure except `load`, `source_moves` and `earlier_look`
(the scored history and the raw snapshots). `python -m dfs.research.stale_sources` prints every table.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import UTC, datetime
from functools import cache

import numpy as np
import pandas as pd

from dfs import calibration

SEASON = 2026
THRESHOLDS = tuple(round(t / 100, 2) for t in range(40, 81, 5))
OTHERS = ("SleeperPts", "FantasyProsPts", "EspnPts", "PropPts")
AGG_SOURCES = ("ProjPts", "SleeperPts", "FantasyProsPts")  # what `derived._attach_agg_pts` averages
MIN_OTHERS = 2
MIN_MEDIAN = 6.0
MIN_CANDIDATES = 10  # fewer earlier candidate rows than this: no threshold is chosen, the rule is off
SE_BAR = 2.5  # variants_tried 2
MIN_ROWS, MIN_WEEKS = 20, 6
SCORECARD_SLACK = 0.01
SCORECARD_SE = 3.0
SEEN_WEEKS = range(6, 14)  # the planning session already looked at these
REVERSE = 1.6  # TFFB above this many times the others' median: the reverse case (flag only)


# ---------------------------------------------------------------------------------------------------------
# The rule
# ---------------------------------------------------------------------------------------------------------


def _num(frame: pd.DataFrame, column: str) -> pd.Series:
    if column not in frame.columns:
        return pd.Series(np.nan, index=frame.index, dtype=float)
    return pd.to_numeric(frame[column], errors="coerce")


def others(frame: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({c: _num(frame, c) for c in OTHERS}, index=frame.index)


def eligible(frame: pd.DataFrame) -> pd.Series:
    """Rows the rule may look at: a TFFB number, two or more others at a median of 6+, not a DST, playing."""
    o = others(frame)
    return (
        _num(frame, "ProjPts").notna()
        & (o.notna().sum(axis=1) >= MIN_OTHERS)
        & (o.median(axis=1) >= MIN_MEDIAN)
        & (frame["Position"] != "DST")
        & ~calibration.not_playing(frame)
    )


def fires(frame: pd.DataFrame, t: float) -> pd.Series:
    return eligible(frame) & (_num(frame, "ProjPts") < t * others(frame).median(axis=1))


def ruled(frame: pd.DataFrame, fitted: calibration.Calibration, t: float) -> pd.DataFrame:
    """`AggPts` and `CalPts` with the rule on at `t`; a row it does not fire on keeps both exactly."""
    out = pd.DataFrame({"AggPts": _num(frame, "AggPts"), "CalPts": _num(frame, "CalPts")})
    on = fires(frame, t)
    if not on.any():
        return out
    part = frame[on]
    tffb = _num(part, "ProjPts")
    kept = {c: _num(part, c).where(tffb >= t * _num(part, c)) for c in OTHERS}
    kept["ProjPts"] = tffb
    agg = pd.DataFrame({c: kept[c] for c in AGG_SOURCES}).mean(axis=1).round(2)
    total = pd.Series(0.0, index=part.index)
    points = pd.Series(0.0, index=part.index)
    for source in fitted.sources:
        weight = part["Position"].map(lambda p, s=source: fitted.weights.get(p, {}).get(s, 0.0))
        value = kept[source]
        total += weight.where(value.notna(), 0.0)
        points += (weight * value).fillna(0.0)
    cal = (points / total.where(total > 0)).fillna(tffb)
    cal = cal.where(~part["Position"].isin(calibration.AGGPTS_POSITIONS), agg)
    out.loc[on, "AggPts"] = agg
    out.loc[on, "CalPts"] = cal.round(calibration.CAL_DECIMALS)
    return out


def choose_threshold(earlier: pd.DataFrame) -> float | None:
    """The threshold with the lowest mean error over `earlier`'s candidate rows (the lowest one on a tie);
    None with fewer than `MIN_CANDIDATES` of them, or when leaving CalPts alone is as good."""
    if earlier.empty:
        return None
    rows = earlier[earlier["candidate"]]
    if len(rows) < MIN_CANDIDATES:
        return None
    errors = {t: float((rows[f"cal_{t}"] - rows["points"]).abs().mean()) for t in THRESHOLDS}
    best = min(THRESHOLDS, key=lambda t: (round(errors[t], 9), t))
    return best if errors[best] < float((rows["CalPts"] - rows["points"]).abs().mean()) - 1e-9 else None


def walk_forward(scored: pd.DataFrame, shadow: calibration.ShadowPolicy | None = None) -> pd.DataFrame:
    """Every row of every week from the second on: `CalPts` and `AggPts` as they are, the rule's at each
    threshold (`cal_t`, `agg_t`), the threshold the week would have used (`t`, NaN = off), and the rule's
    own `on`, `RuleCal`, `RuleAgg`."""
    weeks = sorted(int(w) for w in pd.to_numeric(scored["week"], errors="coerce").dropna().unique())
    pieces: list[pd.DataFrame] = []
    for week in weeks[1:]:
        rows, fitted = calibration.calpts_for_week(scored, week, shadow=shadow)
        rows = rows.copy()
        known = rows["Status"].isin(["scored", "dnp"])
        rows["points"] = pd.to_numeric(rows["DkActual"], errors="coerce").fillna(0.0).where(known)
        rows["candidate"] = fires(rows, max(THRESHOLDS)) & rows["points"].notna()
        for t in THRESHOLDS:
            both = ruled(rows, fitted, t)
            rows[f"cal_{t}"], rows[f"agg_{t}"], rows[f"on_{t}"] = (
                both["CalPts"],
                both["AggPts"],
                fires(rows, t),
            )
        t = choose_threshold(pd.concat(pieces)) if pieces else None
        rows["t"] = np.nan if t is None else t
        rows["on"] = False if t is None else rows[f"on_{t}"]
        rows["RuleCal"] = rows["CalPts"] if t is None else rows[f"cal_{t}"]
        rows["RuleAgg"] = rows["AggPts"] if t is None else rows[f"agg_{t}"]
        pieces.append(rows)
    return pd.concat(pieces, ignore_index=True)


# ---------------------------------------------------------------------------------------------------------
# What is read
# ---------------------------------------------------------------------------------------------------------

SHOWN = (("TFFB", "ProjPts"), ("AggPts", "AggPts"), ("CalPts", "CalPts"), ("Rule", "RuleCal"))


def errors(rows: pd.DataFrame, columns: Sequence[tuple[str, str]] = SHOWN) -> dict[str, float]:
    """n, then each projection's MAE and bias (projection minus points, so + is too high)."""
    out: dict[str, float] = {"n": len(rows), "dnp": int((rows["Status"] == "dnp").sum())}
    for label, column in columns:
        miss = pd.to_numeric(rows[column], errors="coerce") - rows["points"]
        out[f"{label} MAE"] = float(miss.abs().mean()) if len(rows) else math.nan
        out[f"{label} bias"] = float(miss.mean()) if len(rows) else math.nan
    return out


def mean_se(xs: Sequence[float]) -> tuple[float, float]:
    v = np.asarray(list(xs), dtype=float)
    if len(v) == 0:
        return math.nan, math.nan
    return float(v.mean()), float(v.std(ddof=1) / math.sqrt(len(v))) if len(v) > 1 else math.nan


def scorecard(frame: pd.DataFrame, column: str) -> dict[int, float]:
    """The close's projection scorecard: per week, TFFB's MAE minus `column`'s on its population."""
    from dfs.results_analysis import usable

    pool = usable(frame, "pool").dropna(subset=["AggPts", column])
    gap = (pool["DkActual"] - pool["ProjPts"]).abs() - (pool["DkActual"] - pool[column]).abs()
    return {int(w): float(g) for w, g in gap.groupby(pool["week"]).mean().items()}


def verdict(frame: pd.DataFrame) -> dict:
    """The registry's four parts, each with its numbers, and `passed` only when all four hold."""
    hit = frame[frame["on"] & frame["points"].notna()].copy()
    hit["gain"] = (hit["CalPts"] - hit["points"]).abs() - (hit["RuleCal"] - hit["points"]).abs()
    by_week = {int(w): float(g) for w, g in hit.groupby("week")["gain"].mean().items()}
    mean, se = mean_se(list(by_week.values()))
    unseen = hit[~hit["week"].isin(SEEN_WEEKS)]
    now, new = scorecard(frame, "CalPts"), scorecard(frame, "RuleCal")
    card_now, card_new = mean_se(list(now.values())), mean_se(list(new.values()))
    parts = {
        "gain by week": bool(mean > 0 and se == se and mean >= SE_BAR * se),
        "rows and weeks": len(hit) >= MIN_ROWS and len(by_week) >= MIN_WEEKS,
        "unseen weeks": bool(len(unseen) and unseen["gain"].mean() > 0),
        "scorecard": bool(
            card_new[0] >= card_now[0] - SCORECARD_SLACK and card_new[0] > SCORECARD_SE * card_new[1]
        ),
    }
    return {
        "by_week": by_week,
        "mean": mean,
        "se": se,
        "rows": len(hit),
        "unseen_rows": len(unseen),
        "unseen_gain": float(unseen["gain"].mean()) if len(unseen) else math.nan,
        "card_now": card_now,
        "card_new": card_new,
        "parts": parts,
        "passed": all(parts.values()),
    }


# ---------------------------------------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------------------------------------


@cache
def _as_of(source: str, stamp: str) -> pd.DataFrame | None:
    from dfs import results_loop

    when = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    return results_loop.as_of(source, when)


def pre_lock(scored: pd.DataFrame) -> pd.DataFrame:
    """`scored` with Sleeper, FantasyPros and `Avail` (and so AggPts) of the players whose own snapshot is
    not the week's reference one taken as of THEIR snapshot: the reference moment is after their kickoff."""
    from types import SimpleNamespace

    from dfs import results_loop

    out = scored.copy()
    early = out[(out["Snapshot"] != out["RefSnapshot"]) & out["Snapshot"].notna()]
    for stamp, part in early.groupby("Snapshot"):
        inputs = SimpleNamespace(sleeper=_as_of("sleeper", stamp), fantasypros=_as_of("fantasypros", stamp))
        got = results_loop.source_projection_columns(part, inputs)
        for column in ("SleeperPts", "FantasyProsPts"):
            out.loc[part.index, column] = got[column].to_numpy()
        out.loc[part.index, "AggPts"] = out.loc[part.index, list(AGG_SOURCES)].mean(axis=1).round(2)
        salaries = _as_of("draftkings", stamp)
        if salaries is not None and {"ID", "Status"} <= set(salaries.columns):
            status = salaries.drop_duplicates("ID").set_index("ID")["Status"]
            out.loc[part.index, "Avail"] = part["Id"].map(status).to_numpy()
    return out


MOVED = 0.7  # a source has cut him when it is at 70% or less of its own high of the week (or dropped him)
SERIES = (("TFFB", "projections", "ProjPts"), ("Sleeper", "sleeper", "DkPts")) + (
    ("FantasyPros", "fantasypros", "DkPts"),
    ("ESPN", "espn", "DkPts"),
    ("Props", "odds_props", "PropPts"),
)


def first_cut(values: Sequence[tuple[str, float | None]]) -> tuple[str, float] | None:
    """(stamp, share of the week's high it fell to) of the first cut that still stands at the last snapshot;
    None when the source has not cut him. A snapshot without him after one with him is a cut to nothing."""
    high, since = 0.0, None
    for stamp, value in values:
        v = 0.0 if value is None or value != value else float(value)
        high = max(high, v)
        if high <= 0:
            continue
        if v <= MOVED * high:
            since = since or (stamp, v / high)
        else:
            since = None
    return since


def _week_series(week: int, season: int, last: str) -> list[tuple[str, str, pd.DataFrame]]:
    """(source label, stamp, frame of Name / Team / Position / `_v`) for the week's snapshots up to `last`."""
    from dfs import results_loop

    began = results_loop._week_began(week, season).strftime("%Y%m%dT%H%M%SZ")  # noqa: SLF001
    out = []
    for label, source, column in SERIES:
        for _ts, path in results_loop.snapshot_files(source):
            if not began <= path.stem <= last:
                continue
            snap = results_loop.read_snapshot(path)
            if snap is not None and {"Name", "Team", "Position", column} <= set(snap.columns):
                keep = snap[["Name", "Team", "Position"]].assign(_v=pd.to_numeric(snap[column], "coerce"))
                out.append((label, path.stem, keep))
    return out


def source_moves(hit: pd.DataFrame, season: int = SEASON) -> pd.DataFrame:
    """Per affected player: the stamp at which each source cut him that week, before his lock ("" = it never
    did), from every raw snapshot of the week. Blank for a source with no snapshot that has him."""
    from dfs import player_join

    out = pd.DataFrame(index=hit.index, columns=[label for label, *_ in SERIES], dtype=object)
    player_join.log.disabled = True  # one line per snapshot about duplicates the sync already reported
    try:
        for week, players in hit.groupby("week"):
            dk = players[["Id", "Name", "Team", "Position"]].assign(_i=players.index)
            series: dict[tuple[int, str], list] = {}
            lasts = {str(n).split()[-1].lower() for n in players["Name"]} | {"jr.", "sr.", "ii", "iii"}
            for label, stamp, full in _week_series(int(week), season, str(players["Snapshot"].max())):
                # only the namesakes: the join over a source's whole list is the slow part
                snap = full[full["Name"].astype(str).str.lower().str.split().str[-1].isin(lasts)]
                got = player_join.join_source_to_dk(
                    dk,
                    snap,
                    source_name_col="Name",
                    source_team_col="Team",
                    source_position_col="Position",
                    source=label,
                ).matched
                values = got.drop_duplicates("_i").set_index("_i")["_v"]
                for i, lock in players["Snapshot"].items():
                    if stamp <= lock:
                        series.setdefault((i, label), []).append((stamp, values.get(i)))
            for (i, label), values in series.items():
                if any(v is not None and v == v and v > 0 for _, v in values):
                    cut = first_cut(values)
                    out.loc[i, label] = cut[0] if cut else ""
    finally:
        player_join.log.disabled = False
    return out


def earlier_look(frame: pd.DataFrame, t: float = 0.6) -> pd.DataFrame:
    """NOT part of the bar. The case Sam saw was an hour before the lock, while the player was still
    questionable: every saved EdgeRaw of the week, and for each player the FIRST snapshot of the final day
    (24 hours before his last one) at which TFFB was below `t` of the others and he was not yet OUT or IR.
    `CalPts` is what the sheet showed then; `points` what he scored. From Week 6 on, when EdgeRaw first held
    all the sources."""
    from dfs import results_loop

    final = frame[frame["points"].notna()].drop_duplicates(["week", "Id"])
    locks = pd.to_datetime(final["Snapshot"], format="%Y%m%dT%H%M%SZ", utc=True)
    found: dict[tuple[int, int], dict] = {}
    for ts, path in results_loop.snapshot_files("edge"):
        near = final[(locks >= ts) & (locks < ts + pd.Timedelta(days=1))]
        if near.empty:
            continue
        snap = results_loop.read_snapshot(path)
        if snap is None or not {"Id", "CalPts", "ProjPts", "AggPts", "Avail", "SleeperPts"} <= set(
            snap.columns
        ):
            continue
        snap = snap[snap["Id"].isin(near["Id"])]
        snap = snap[fires(snap, t)]
        after = near.set_index("Id")
        for _, r in snap.iterrows():
            key = (int(after.loc[r["Id"], "week"]), int(r["Id"]))
            found.setdefault(
                key,
                {
                    "week": key[0],
                    "stamp": path.stem,
                    **{
                        c: r.get(c)
                        for c in ("Name", "Position", "Avail", "ProjPts", "AggPts", *OTHERS, "CalPts")
                    },
                    "at lock": after.loc[r["Id"], "Avail"],
                    "points": after.loc[r["Id"], "points"],
                    "Status": after.loc[r["Id"], "Status"],
                },
            )
    return pd.DataFrame(found.values())


def load(season: int = SEASON) -> pd.DataFrame:
    from dfs import results_update

    return pre_lock(results_update.load_all_scored(season))


# ---------------------------------------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------------------------------------


def _table(rows: list[dict]) -> list[str]:
    if not rows:
        return ["(none)"]
    heads = list(rows[0])

    def cell(v) -> str:  # noqa: ANN001
        if isinstance(v, float):
            return "-" if v != v else f"{v:.2f}"
        return str(v)

    lines = ["| " + " | ".join(heads) + " |", "|" + "---|" * len(heads)]
    return lines + ["| " + " | ".join(cell(r[h]) for h in heads) + " |" for r in rows]


def moves_tally(moves: pd.DataFrame) -> list[dict]:
    """Per other source: how often it cut the same players before, with or after TFFB."""
    tffb = moves["TFFB"].fillna("").astype(str)
    out = []
    for label in [m for m in moves.columns if m != "TFFB"]:
        has = moves[label].notna()
        when = moves[label].fillna("").astype(str)
        cut, both = has & (when != ""), has & (when != "") & (tffb != "")
        out.append(
            {
                "source": label,
                "had him": int(has.sum()),
                "never cut": int((has & ~cut).sum()),
                "cut before TFFB": int((both & (when < tffb)).sum()),
                "same sync": int((both & (when == tffb)).sum()),
                "after TFFB": int((both & (when > tffb)).sum()),
                "cut, TFFB did not": int((cut & (tffb == "")).sum()),
            }
        )
    return out


def report(frame: pd.DataFrame, moves: pd.DataFrame | None = None, early: pd.DataFrame | None = None) -> str:
    v = verdict(frame)
    hit = frame[frame["on"] & frame["points"].notna()]
    out = ["# ST1: stale sources when TFFB cuts a player", ""]
    out += [f"Verdict: {'PASSED' if v['passed'] else 'FAILED'} ({v['parts']})", ""]
    out += [f"Mean gain by week {v['mean']:+.3f} (SE {v['se']:.3f}, {v['mean'] / v['se']:+.1f} SE), "]
    out += [f"{v['rows']} rows, {len(v['by_week'])} weeks; unseen weeks {v['unseen_gain']:+.2f} on "]
    out += [f"{v['unseen_rows']} rows; scorecard {v['card_now'][0]:+.4f} (SE {v['card_now'][1]:.4f}) now, "]
    out += [f"{v['card_new'][0]:+.4f} (SE {v['card_new'][1]:.4f}) with the rule.", ""]
    rows = []
    for week, part in frame.groupby("week"):
        on = part[part["on"] & part["points"].notna()]
        t = part["t"].iloc[0]
        rows.append({"week": int(week), "t": "off" if t != t else f"{t:.0%}", **errors(on)})
    rows.append({"week": "all", "t": "", **errors(hit)})
    for label, mask in (
        ("seen 6-13", hit["week"].isin(SEEN_WEEKS)),
        ("unseen", ~hit["week"].isin(SEEN_WEEKS)),
        ("played", hit["Status"] == "scored"),
        ("dnp", hit["Status"] == "dnp"),
        ("Q or D", hit["Avail"].isin(["Q", "D"])),
        ("no status", ~hit["Avail"].isin(["Q", "D"])),
        ("TFFB 0", hit["ProjPts"] == 0),
        ("TFFB above 0", hit["ProjPts"] > 0),
        *((p, hit["Position"] == p) for p in ("QB", "RB", "WR", "TE")),
    ):
        rows.append({"week": label, "t": "", **errors(hit[mask])})
    out += ["## Affected rows (MAE; bias + = too high)", "", *_table(rows), ""]
    sweep = []
    for t in THRESHOLDS:
        on = frame[frame[f"on_{t}"] & frame["points"].notna()].assign(RuleCal=lambda d, t=t: d[f"cal_{t}"])
        sweep.append({"t": f"{t:.0%}", "weeks": on["week"].nunique(), **errors(on)})
    out += ["## Fixed thresholds, every week (in sample: not the bar)", "", *_table(sweep), ""]
    card_now, card_new = scorecard(frame, "CalPts"), scorecard(frame, "RuleCal")
    cards = [{"week": w, "now": card_now[w], "with the rule": card_new[w]} for w in card_now]
    out += ["## Scorecard (TFFB's MAE minus CalPts')", "", *_table(cards), ""]
    o = others(frame)
    rev = frame[
        (o.notna().sum(axis=1) >= MIN_OTHERS)
        & (frame["ProjPts"] > REVERSE * o.median(axis=1))
        & (frame["ProjPts"] >= MIN_MEDIAN)
        & (frame["Position"] != "DST")
        & ~calibration.not_playing(frame)
        & frame["points"].notna()
    ]
    cols = ["week", "Name", "Position", "Avail", "ProjPts", *OTHERS, "CalPts", "RuleCal", "points", "Status"]
    out += ["## Reverse case (TFFB above 160% of the others, 6+)", "", *_table([errors(rev)]), ""]
    out += _table(rev.reindex(columns=cols).to_dict("records"))
    out += ["", "## The rows", "", *_table(hit.reindex(columns=cols).to_dict("records")), ""]
    if early is not None and len(early):
        out += ["## Earlier on the last day, before he was ruled out (60%, not part of the bar)", ""]
        parts = [
            ("all", early),
            *((f"{x or 'no status'} then", early[early["Avail"].fillna("") == x]) for x in ("Q", "D", "")),
        ]
        out += _table([{"rows": k, **errors(p, SHOWN[:3])} for k, p in parts if len(p)])
        out += ["", *_table(early.to_dict("records")), ""]
    if moves is not None and len(moves):
        out += ["## Which source moved first", ""]
        tffb = moves["TFFB"]
        n_cut = int((tffb.notna() & (tffb != "")).sum())
        out += [f"TFFB itself cut {n_cut} of {len(moves)} during the week; the rest it had low all week.", ""]
        out += _table(moves_tally(moves))
    return "\n".join(out) + "\n"


def ruled_out(frame: pd.DataFrame) -> pd.DataFrame:
    """Players OUT or IR at the lock whom two or more other sources still had at a median of 6+: the stale
    projections the not-playing fix now zeroes."""
    o = others(frame)
    stale = (o.notna().sum(axis=1) >= MIN_OTHERS) & (o.median(axis=1) >= MIN_MEDIAN)
    return frame[stale & frame["Avail"].isin(calibration.NOT_PLAYING) & frame["points"].notna()]


def main() -> int:  # pragma: no cover - the saved files
    frame = walk_forward(load())
    print(report(frame, source_moves(frame[frame["on"] & frame["points"].notna()]), earlier_look(frame)))
    gone = ruled_out(frame)
    print(f"## OUT or IR at the lock, still projected by the others: {len(gone)} players\n")
    print("\n".join(_table(moves_tally(source_moves(gone)))))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
