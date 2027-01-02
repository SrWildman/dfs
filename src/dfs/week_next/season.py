"""The Close and More views' season: every closed week's results, the money, the contest record, the leagues.

Read only. What a close already worked out comes from its saved inputs (`data/week/inputs`); the contests and
their money come from the contest log, which has every week whether it was closed or not. Opponents' names are
never in here. Contests of $1 or less count in a week's money and nowhere else."""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

from dfs import decisions_log, ledger, slate, week_inputs
from dfs.contests import history
from dfs.player_join import normalize_name
from dfs.week_plays import num

FUN_FEE = 1.0  # a contest of this or less is for fun: its money counts, its result is not a result
HAD = {"you had him": "cash", "a choice": "pool"}
CONTEST_WORD = {
    "Double Up": "Double-up",
    "50/50": "50/50",
    "Multiplier": "Multiplier",
    "Showdown": "Showdown",
}
WON_WORD = {"Double Up": "Double-ups", "N-max GPP": "Multi-entry GPPs", "SE GPP": "Single-entry GPPs"}
FIELD_SIZES = ((0, 1000, "Under 1,000"), (1000, 3000, "1,000 to 3,000"), (3000, 1e12, "3,000 and up"))
GPP_BUCKETS = ("SE GPP", "3-max/5-max", "20-max and up", "N-max, max not in name", "Other Classic GPP")
SHOWN = 8  # his GPP players against the field: the widest gaps
DUELS, DOUBLES = "H2H", ("Double Up", "50/50")


def _n(value: object, digits: int = 2) -> float | None:
    found = num(value)
    return None if found is None else round(found, digits)


def _rows(path: Path) -> list[dict]:
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh))
    except (OSError, csv.Error):
        return []


def _whole(value: object) -> int | None:
    found = num(value)
    return None if found is None else int(found)


def contest_name(series: str) -> str:
    return re.sub(r"^NFL ", "", re.sub(r"\s*\[.*?\]", "", series)).replace(" (Sat)", "").strip()


def _points(value: float | None) -> list:
    return [None if value is None else round(float(value), 2)]


class Files:
    """The season's saved files, read once for one payload."""

    def __init__(self, data_dir: Path, season: int):
        here = data_dir / "contests"
        self.data_dir, self.season = data_dir, season
        self.log = ledger.load(history.read_log(here / "contest_log.csv"))
        self.log = self.log[self.log["Sport"] == "NFL"]
        ours = lambda name: self._ours(here / name)  # noqa: E731
        self.at_lock: dict[int, list[dict]] = defaultdict(list)
        slates = sorted((data_dir / "slates").glob("*/contests/edge_at_lock.csv"))  # Thanksgiving, Saturday
        for r in [*ours("edge_at_lock.csv"), *(r for p in slates for r in self._ours(p))]:
            self.at_lock[_whole(r["week"]) or 0].append(r)
        self.swings: dict[int, list[dict]] = defaultdict(list)
        for r in ours("decision_swings.csv"):
            self.swings[_whole(r["week"]) or 0].append(r)
        # a week closed after his pool was cleared has nobody in it: nothing to say
        self.pool = {_whole(r["week"]): r for r in ours("pool_hits.csv") if _whole(r.get("pooled"))}

    def _ours(self, path: Path) -> list[dict]:
        return [r for r in _rows(path) if _whole(r.get("season")) == self.season]

    def saved(self, name: str, week: int) -> dict:
        return week_inputs.load_input(name, self.season, week, self.data_dir) or {}

    def newest(self, name: str, week: int) -> dict:
        """The latest saved one of a per-week input, up to `week`."""
        return next((found for w in range(week, 0, -1) if (found := self.saved(name, w))), {})


def _contests(entries: pd.DataFrame, at_lock: list[dict]) -> list[dict]:
    """His entries over $1 that are not head-to-heads, each with the line it had to reach when it is known."""
    by_contest: dict[str, list[dict]] = defaultdict(list)
    for r in at_lock:
        by_contest[str(r["contest_key"])].append(r)
    out = []
    for r in entries.to_dict("records"):
        scored = _n(r["Points"])
        same = [
            q
            for q in by_contest.get(str(r["Contest_Key"]), [])
            if scored is not None and abs((num(q.get("realized")) or 0) - scored) < 0.02
        ]
        q, size = (same[0] if same else {}), _whole(r["field"]) or 0
        cash = str(r["Format_Class"]) == "cash"
        place = _whole(r["Place"])
        out.append(
            {
                "key": str(r["Contest_Key"]),
                "n": contest_name(str(r["Series"])),
                "k": CONTEST_WORD.get(str(r["Format"]), "GPP"),
                "f": str(r["Format"]),
                "cash": cash,
                # a line comes from standings, which only the classic contests have
                "can": str(r["Game_Type"]) == "Classic" and str(r["Format"]) != "Multiplier",
                "sl": "" if str(r["SlateKey"]) in ("", "nan", slate.MAIN) else str(r["SlateKey"]),
                "fee": _n(r["fee"]),
                "p": scored,
                "line": _n(q.get("line")),
                "fin": round(1 - place / size, 3) if place and size > 1 else None,
                "pap": _n(q.get("pct_calpts")),
                "net": _n(r["net"]),
                "won": bool(r["net"] > 0),
            }
        )
    return sorted(out, key=lambda c: (not c["cash"], c["k"], -c["fee"], -(c["p"] or 0)))


def _swings(rows: list[dict], at_lock: list[dict], contests: set[str]) -> list[dict]:
    """One row for each "You played X, not Y", dearest first. A Y already in that lineup is not a choice."""
    nine: dict[str, list[set[str]]] = defaultdict(list)
    for r in at_lock:
        nine[str(r["contest_key"])].append(set(str(r.get("nine") or "").split("|")))
    pairs: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        key = str(r["contest_id"])
        had = nine.get(key)
        if key in contests and not (had and all(normalize_name(r["alt"]) in n for n in had)):
            pairs[r["player"], r["alt"]].append(r)
    out = [
        {
            "a": a,
            "ap": _n(g[0]["player_pts"]),
            "b": b,
            "bp": _n(g[0]["alt_pts"]),
            "s": _n(g[0]["swing"]),
            "n": len(g),
        }
        for (a, b), g in pairs.items()
    ]
    return sorted(out, key=lambda z: (z["s"] or 0) * z["n"])[:4]


def _in_the_end(d: dict, at_lock: list[dict]) -> str:
    """A cash decision he went back on: who he entered instead. "" when he kept it, or nothing says."""
    nines = [
        set(str(r.get("nine") or "").split("|"))
        for r in at_lock
        if r.get("format") in DOUBLES and (num(r.get("fee")) or 0) > FUN_FEE and r.get("nine")
    ]
    had = (d.get("chosen") or {}).get("name") or ""
    other = (d.get("default_at_time") or {}).get("name") or ""
    if not str(d.get("lineup") or "").startswith("Cash") or not nines or not had or not other:
        return ""
    went = all(normalize_name(had) not in n and normalize_name(other) in n for n in nines)
    return other if went else ""


def _won(review: dict, contests: list[dict]) -> list[dict]:
    out = []
    for f in review.get("formats") or []:
        top, line = f.get("winner") or {}, f.get("cash_line") or {}
        if top.get("points") is None or line.get("points") is None:
            continue
        # the review is the main slate's; with only $1 contests of his in it, there is no result to compare
        these = [c for c in contests if c["f"] == f["format"] and not c["sl"]]
        mine = [c["p"] for c in these if c["p"] is not None]
        if not mine:
            continue
        # the review read every contest of the kind, his $1 ones too: take the line from the others, and say
        # so of a winner that may have been in a $1 one (the review keeps one winner for the kind)
        lines = [c["line"] for c in these if c["line"] is not None]
        out.append(
            {
                "f": WON_WORD.get(f["format"], f["format"]),
                "w": _n(top["points"]),
                "l": min(lines) if lines else _n(line["points"]),
                "mix": (f.get("contests") or 0) > len({c["key"] for c in these}),
                "me": max(mine),
                "names": top.get("names") or [],
                "sh": top.get("shape") or "",
            }
        )
    return out


def _exposure(rows: list[dict], at_lock: list[dict]) -> list[dict]:
    """The players in his GPP lineups over $1, each with his share and the field's, the widest gaps first."""
    counts: dict[str, int] = defaultdict(int)
    entries = 0
    for r in at_lock:
        if r.get("format") in DOUBLES or (num(r.get("fee")) or 0) <= FUN_FEE or not r.get("nine"):
            continue
        n = _whole(r.get("entries")) or 1
        entries += n
        for name in str(r["nine"]).split("|"):
            counts[name] += n
    out = [
        {"n": r["name"], "m": round(mine / entries, 2), "f": _n(r["field"])}
        for r in rows
        if num(r.get("field")) is not None and (mine := counts.get(normalize_name(r["name"]), 0))
    ]
    return sorted(out, key=lambda r: -abs(r["m"] - r["f"]))[:SHOWN]


def _own_slates(log: pd.DataFrame, away: pd.DataFrame, saved: dict[str, float]) -> dict[str, float]:
    """Net of each slate of its own (Thanksgiving, Saturday), less what the close's saved groups already hold:
    a close counted that day's Showdowns with the week's until the log tagged each entry with its slate."""
    main = log[~log.index.isin(away.index)].groupby("group")["net"].sum()
    for group, rows in away.groupby("group"):
        extra = saved.get(group, 0.0) - main.get(group, 0.0)
        for held in (rows, rows[rows["Game_Type"] != "Classic"]):
            if held["net"].sum() and abs(extra - held["net"].sum()) < 0.02:
                away = away.drop(held.index)
                break
    return {str(k): _n(g["net"].sum()) for k, g in away.groupby("SlateKey")}


WINS = (  # `contests/winners.csv`'s measure -> the page's words, and how it is written
    ("QB + 1 or more teammates (any position)", "Quarterback and a teammate", "share"),
    ("QB + 2 or more WR/TE", "Quarterback and two or more receivers or tight ends", "share"),
    ("Stack + a bring-back", "A stack and someone from the other team", "share"),
    ("A RB with his own DST", "A running back with his own defense", "share"),
    ("Ownership sum of the nine", "Ownership of all nine, added up", "sum"),
    ("Salary left ($)", "Salary left over", "money"),
)
BANDS = {"<100": "Under 100", ">=180": "180 or more"}


def what_wins(here: Path) -> dict[str, Any]:
    """How the top 1% of the large GPPs he entered were built, beside the whole field, and how often he wins a
    head-to-head by his own score (every season)."""
    rows = {r["measure"]: r for r in _rows(here / "winners.csv")}
    found = [(rows[m], say, kind) for m, say, kind in WINS if m in rows]
    return {
        "contests": _whole(found[0][0].get("contests")) if found else 0,
        "rows": [[say, _n(r["top1"], 4), _n(r["field"], 4), kind] for r, say, kind in found],
        "bands": [
            [BANDS.get(r["band"], r["band"].replace("-", " to ")), _whole(r["n"]), _n(r["win_rate"], 3)]
            for r in _rows(here / "h2h_bands.csv")
        ],
    }


def one_week(f: Files, week: int, decisions: list[dict]) -> dict[str, Any] | None:
    """One week's results, or None when the log has no entry of his in it."""
    log = f.log[(f.log["Season"] == f.season) & (f.log["Week"] == week)]
    if log.empty:
        return None
    close, scorecard = f.saved("close", week), f.saved("scorecard", week)
    review, exposure = f.saved("field_review", week), f.saved("exposure_close", week)
    at_lock = f.at_lock.get(week, [])
    paid = log[log["fee"] > FUN_FEE]
    duels, others = paid[paid["Format"] == DUELS], paid[paid["Format"] != DUELS]
    doubles = set(paid[paid["Format"].isin(DOUBLES)]["Contest_Key"].astype(str))
    real = {round(float(p), 2) for p in paid["Points"].dropna()}
    away = log[~log["SlateKey"].fillna("").isin(["", slate.MAIN])]
    contests = _contests(others, at_lock)
    gpp_nines = {
        n
        for r in at_lock
        if (num(r.get("fee")) or 0) > FUN_FEE and r.get("format") not in DOUBLES
        for n in str(r.get("nine") or "").split("|")
    }
    return {
        "net": _n(log["net"].sum()),
        "n": len(log),
        "fee": _n(log["fee"].sum()),
        "small": int((log["fee"] <= FUN_FEE).sum()),
        "h": [
            int((duels["net"] > 0).sum()),
            int((duels["net"] + duels["fee"] <= 0).sum()),
            int(((duels["net"] <= 0) & (duels["net"] + duels["fee"] > 0)).sum()),  # a tie splits the prize
            _n(duels["net"].sum()),
        ],
        "c": contests,
        "pct": (close.get("percentile") or {}).get(str(week)),
        "closed": bool(close),
        "dec": [
            {
                "n": d["name"],
                "p": d["position"],
                "a": _n(d["in_cashers"]),
                "b": _n(d["in_non_cashers"]),
                "w": "gpp"
                if d.get("tag") != "you had him" and normalize_name(d["name"]) in gpp_nines
                else HAD.get(str(d.get("tag")), "no"),
            }
            for d in close.get("decided") or []
        ],
        "sw": _swings(f.swings.get(week, []), at_lock, doubles),
        "ov": [
            {
                "k": o["kind"],
                "e": o["entries"],
                "d": _n(o["delta"]),
                "i": [[name, *_points(p)] for name, p in o["into"]],
                "o": [[name, *_points(p)] for name, p in o["out"]],
            }
            for o in sorted(
                scorecard.get("overrides") or [], key=lambda o: (o["kind"] != "cash", -(o["delta"] or 0))
            )
            if round(float(o.get("points") or 0), 2) in real  # not one that only played for $1
        ],
        "won": _won(review, contests),
        "pool": [_whole(f.pool[week][k]) or 0 for k in ("pooled", "pooled_hits", "likes", "likes_hits")]
        if week in f.pool
        else None,
        "ex": _exposure((exposure.get("actual") or {}).get("rows") or [], at_lock),
        "g": {k: _n(v) for k, v in (close.get("by_group") or {}).items()},
        "gs": _own_slates(log, away, close.get("by_group") or {}),
        "dc": [
            {
                "id": d["id"],
                "kind": d.get("kind") or "",
                "s": d.get("slot") or "",
                "l": d.get("lineup") or "",
                "n": (d.get("chosen") or {}).get("name") or "",
                "o": (d.get("default_at_time") or {}).get("name") or "",
                "a": d.get("answer") or "",
                "r": d.get("reason") or "",
                "in": _in_the_end(d, at_lock),
            }
            for d in decisions
            if d.get("week") == week
        ],
    }


def contest_record(log: pd.DataFrame, season: int) -> dict[str, Any]:
    """Which contests pay him: by kind and by field size, this season and since the first one shown."""
    paid = log[log["fee"] > FUN_FEE]
    seen = ledger.shown(paid, season)
    gpps = seen[seen["bucket"].isin(GPP_BUCKETS)]
    sizes = []
    for lo, hi, label in FIELD_SIZES:
        g = gpps[(gpps["field"] >= lo) & (gpps["field"] < hi)]
        if g.empty:
            continue
        rake = g["rake"].median()
        sizes.append(
            {
                "f": label,
                "rake": None if pd.isna(rake) else round(float(rake), 3),
                "a": ledger.record(g),
                "s": ledger.record(g[g["Season"] == season]),
            }
        )
    return {
        "since": int(seen["Season"].min()) if len(seen) else season,
        "ct": [
            {"f": r["format"], "rake": r["rake"], "a": r["all"], "s": r["season"]}
            for r in ledger.rows(paid, season)
        ],
        "sz": sizes,
        "h2h": ledger.h2h(log, season)["season"],
        "yr": [
            [int(year), _n(g["net"].sum()), _n(g["fee"].sum()), len(g)]
            for year, g in ledger.shown(log, season).groupby("Season")
        ],
    }


def bankroll(saved: dict) -> dict[str, Any] | None:
    if not saved.get("curve"):
        return None
    out: dict[str, Any] = {
        k: _n(saved.get(k)) for k in ("bankroll", "budget", "cost", "budget_left", "season_left")
    }
    out["cur"] = [
        [
            r["label"],
            *(_n((r.get("net") or {}).get(k)) for k in ("dfs", "betting", "other")),
            _n(r.get("ending")),
        ]
        for r in saved["curve"]
    ]
    return out


_LEAGUE = re.compile(r"^(?P<name>\S+) \(.*?\): (?P<team>.*?); (?P<odds>.*?); needs (?P<needs>.*)$")


def leagues(saved: dict) -> dict[str, Any] | None:
    """The four leagues' last sync, its lines split into the parts the page lays out."""
    found = saved.get("leagues") or {}
    if not found:
        return None
    out = []
    for name, lg in found.items():
        head = (lg.get("headline") or [""])[0]
        m = _LEAGUE.match(head)
        out.append(
            {
                "t": name,
                "team": m["team"] if m else "",
                "odds": m["odds"] if m else head,
                "needs": m["needs"].split(", ")[0] if m else "",
                "alerts": lg.get("alerts") or [],
                "pickup": [p.strip() for p in (lg.get("pickups") or [""])[0].split(" | ")],
                "trade": [
                    p.strip() for p in re.sub(r"^\[.*?\] ", "", (lg.get("ideas") or [""])[0]).split(" | ")
                ],
            }
        )
    return {"at": saved.get("saved_at") or "", "l": out}


def _stamp(data_dir: Path, season: int) -> tuple:
    """Changes when any file the payload reads does."""
    here = data_dir / "week" / "inputs"
    watched = [
        *here.glob(f"{season}-wk*-*.json"),
        here / "season_long.json",
        data_dir / "week" / "decisions.jsonl",
        data_dir / "contests" / "contest_log.csv",
        data_dir / "contests" / "edge_at_lock.csv",
        *(data_dir / "slates").glob("*/contests/edge_at_lock.csv"),
        data_dir / "contests" / "decision_swings.csv",
        *(data_dir / "contests" / f"{n}.csv" for n in ("pool_hits", "winners", "h2h_bands")),
        data_dir / "current" / "unmatched_fantasypros.csv",
        data_dir / "current" / "odds_credits.json",
    ]
    return tuple(sorted((str(p), p.stat().st_mtime_ns) for p in watched if p.exists()))


@lru_cache(maxsize=2)
def _built(data_dir: str, season: int, week: int, stamp: tuple) -> str:  # noqa: ARG001 - the cache key
    here = Path(data_dir)
    f = Files(here, season)
    decisions = decisions_log.read(season, None, here / "week" / "decisions.jsonl")
    weeks = {w: found for w in range(1, week + 1) if (found := one_week(f, w, decisions)) is not None}
    close, numbers = f.newest("close", week), f.newest("numbers", week)
    log = f.log[(f.log["Season"] < season) | (f.log["Week"] <= week)]
    return json.dumps(
        {
            "week": week,
            "weeks": weeks,
            "mine": [d for d in decisions if d.get("week") == week],
            "proj": [[p["week"], _n(p["calpts"]), _n(p["tffb"])] for p in numbers.get("projection") or []],
            "cash": (numbers.get("cash") or {}).get("all"),
            "sig": [
                [s["signal"], s["n"], s["vs_cal"], s.get("trust") or ""] for s in numbers.get("signals") or []
            ],
            "sigWeek": numbers.get("week"),
            "scorecards": close.get("scorecards") or [],
            "edge": {
                w: [v["edge"], v["realized"]]
                for w, v in ((close.get("edge") or {}).get("weeks") or {}).items()
            },
            "record": contest_record(log, season),
            "wins": what_wins(here / "contests"),
            "bank": bankroll(f.saved("bankroll", week)),
            "leagues": leagues(week_inputs.read_json(here / "week" / "inputs" / "season_long.json") or {}),
            "unmatched": [r.get("Name") or "" for r in _rows(here / "current" / "unmatched_fantasypros.csv")],
            "odds": week_inputs.read_json(here / "current" / "odds_credits.json"),
        },
        allow_nan=False,
    )


def payload(data_dir: Path, season: int, week: int) -> dict[str, Any]:
    """Everything above, kept until one of its files changes: the first read takes a second or two."""
    return json.loads(_built(str(data_dir), season, week, _stamp(data_dir, season)))
