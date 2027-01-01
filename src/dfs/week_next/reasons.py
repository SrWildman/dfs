"""Why a player's number is what it is: one short list per player, in plain words, for the new page.

Nothing here is a new signal or a weight. Every line restates something a sync already saved: his status and
practice, teammate news (`news_context`), the work he gains from an absence, what moved in the last sync, the
usage notes, the line moves, the matchup, the wind, and where the projection sources disagree."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from typing import Any

from dfs import news_context
from dfs.player_join import normalize_name
from dfs.week_plays import num

TONE = {news_context.UP: "u", news_context.DOWN: "d", news_context.WARN: "q"}
STATUS = {"Q": "Questionable", "D": "Doubtful", "OUT": "Out", "IR": "On injured reserve"}
PRACTICE = {"Did": "did not practice", "Lim": "limited in practice", "Ful": "practiced in full"}
SOURCES = (
    ("TFFB", "ProjPts"),
    ("Sleeper", "SleeperPts"),
    ("FantasyPros", "FantasyProsPts"),
    ("ESPN", "EspnPts"),
)
USAGE = (
    ("USAGE↑", "u", "Share of carries up over his last two games"),
    ("USAGE↓", "d", "Share of carries down over his last two games"),
    ("FADE↓", "d", "Scoring above his usage lately"),
)
MOVED = (
    ("calpts", "Projection", 1.0, lambda v: f"{v:.1f}"),
    ("cash_own", "Cash ownership", 0.08, lambda v: f"{v:.0%}"),
)
SNAPS_LOW = 35  # percent over his last five games: said out loud, because a projection hides it
LINE_MOVE = 1.5
WIND = 15
JUMP = 3.0  # points in one sync: news, not noise
DISAGREE = 5.0  # points between the highest and lowest source

Key = tuple[str, str]


def _key(row: Mapping) -> Key:
    return normalize_name(str(row.get("Name") or "")), str(row.get("Team") or "")


def last_name(name: str) -> str:
    return re.sub(r" (Jr\.|Sr\.|II|III|IV|V)$", "", re.sub(r"^\S+ ", "", name))


def _plain_news(text: str, doubtful: Iterable[str]) -> str:
    """The news line in the page's words. `news_context` groups Doubtful with Out; here it says which."""
    text = re.sub(
        r"QB downgrade: (.+?) \(backup\) for (.+?) \((.+?)\)",
        lambda m: f"Backup QB {m[1]} starts for {m[2]} ({m[3] if m[3] == 'IR' else m[3].lower()})",
        text.replace("Teammate ", "", 1),
    )
    text = text.replace("(OUT)", "(out)").replace("Lead target: ", "Leads with ")
    for name in doubtful:
        text = text.replace(f"{name} out", f"{name} doubtful").replace(f"{name} (D)", f"{name} (doubtful)")
    return text


def _doubtful(edge: list[dict]) -> dict[str, set[str]]:
    """Team -> the last names of its doubtful players. By team: another team can have an out Smith."""
    out: dict[str, set[str]] = defaultdict(set)
    for r in edge:
        if r.get("Avail") == "D":
            out[str(r.get("Team") or "")].add(last_name(str(r["Name"])))
    return out


def _plain_matchup(text: str) -> str:
    """The first matchup reason as a sentence; what the defense allows leads when it is there."""
    out = []
    for part in text.split("; "):
        part = re.sub(
            r"(\w+) allow ([+-])([\d.]+) pts/g to (\w+) above average",
            lambda m: (
                f"{m[1]} allows {m[3]} {'more' if m[2] == '+' else 'fewer'} points a game "
                f"to {m[4]}s than most"
            ),
            part,
        )
        part = re.sub(
            r"(\w+) offense gives up ([+-])([\d.]+) DST pts/g vs average",
            lambda m: (
                f"{m[1]} gives defenses {m[3]} {'more' if m[2] == '+' else 'fewer'} points a game than most"
            ),
            part,
        )
        part = re.sub(r"(\w+) implied total", r"\1 expected to score", part)
        part = re.sub(r"^implied total", "team expected to score", part)
        part = re.sub(r"pace ([\d.]+)s/play", r"team snaps it every \1 seconds", part)
        part = re.sub(
            r"PROE ([+-])([\d.]+)",
            lambda m: f"team passes {m[2]} points {'more' if m[1] == '+' else 'less'} than expected",
            part,
        )
        part = re.sub(r"(\w+) defense \+([\d.]+) EPA/(pass|rush) allowed", r"\1 is poor against the \3", part)
        part = re.sub(
            r"(\w+) defense -([\d.]+) EPA/(pass|rush) allowed", r"\1 is strong against the \3", part
        )
        out.append(part)
    return min(out, key=lambda p: 0 if "allows" in p or "gives" in p else 1)


def _favored(spread: float) -> str:
    return "a pick" if spread == 0 else f"favored by {-spread:g}" if spread < 0 else f"underdog by {spread:g}"


def practice_text(steps: list[tuple[str, str]], last_day: str = "", last: str = "") -> str:
    """The week's practice reports in words, each with the day a sync first READ it (`practice.Trend.steps`):
    "did not practice in the report read Wed, limited in the one read Thu". A report read again a day later is
    still one report, so an older one says when the page `last` looked, never that he missed again."""
    said = [(PRACTICE.get(word[:3], "") or "did not practice", day) for day, word in steps]
    text = ", ".join(
        f"{word} in the {'one' if i else 'report'} read {day}" for i, (word, day) in enumerate(said)
    )
    return f"{text}. Last checked {last}" if text and last and last_day != said[-1][1] else text


def _status(
    row: Mapping, report: Mapping, seen: str, missed: bool = False, read: bool = False
) -> list[list[str]]:
    word = STATUS.get(str(row.get("Avail") or ""))
    injury = str(report.get("report_primary_injury") or "").lower()
    practice = seen or PRACTICE.get(str(report.get("practice_status") or "")[:3], "")
    if not word:
        on = "On the injury report" + (f" ({injury})" if injury else "")
        kind = "q" if missed else "n"
        return [[kind, f"{on} with no game status: {seen}", ""]] if seen else []
    if not practice and read and row["Avail"] in ("Q", "D"):
        practice = "no practice report read yet"
    text = word + (f" ({injury})" if injury else "") + (f", {practice}" if practice else "")
    return [["q" if row["Avail"] == "Q" else "d", text, ""]]


def _expected(text: str, team: str, expected: Mapping[str, float]) -> str:
    """The matchup file's expected points are from when TFFB last loaded: say the newest line's instead."""

    def now(m: re.Match) -> str:
        who = team if m[1] == "team" else m[1]
        return f"{m[1]} expected to score {expected[who]:.1f}" if who in expected else m[0]

    return re.sub(r"\b(team|[A-Z]{2,3}) expected to score [\d.]+", now, text)


def _gains(items: list[dict], edge_status: Mapping[str, str]) -> list[list[str]]:
    out = []
    for b in sorted(items, key=lambda b: -(num(b.get("xfp_gain")) or 0)):
        who, games, carries = (
            last_name(str(b["OutPlayers"])),
            num(b.get("n")) or 0,
            num(b.get("car_gain")) or 0,
        )
        if carries < 1.5:
            continue
        gone = b.get("OutStatus") == "out"
        how = (
            f"from {games:.0f} games without {who}"
            if b.get("Method") == "with-or-without"
            else f"the usual share when a back like {who} sits"
        )
        state = (
            "doubtful" if edge_status.get(str(b["OutPlayers"])) == "D" else "out" if gone else "questionable"
        )
        lead = "" if gone else f"If {who} sits: "
        text = f"{lead}{'About' if gone else 'about'} {carries:.0f} more carries a game, {how}"
        out.append(["u" if gone else "q", text, f"{who} {state}"])
    return out


def _moved(changes: list[dict], last: str) -> list[list[str]]:
    out = []
    for field, word, least, show in MOVED:
        for c in changes:
            before, after = num(c.get("before")), num(c.get("after"))
            if c["field"] != field or c["at"] != last or before is None or after is None:
                continue
            if abs(after - before) >= least:
                out.append(
                    [
                        "u" if after > before else "d",
                        f"{word} {show(before)} to {show(after)} in the last sync",
                        "",
                    ]
                )
    return out


def _unmoved(changes: list[dict], own: float | None) -> list[list[str]]:
    """Ownership is guessed apart from the projection: a jump in points it has not followed yet is said."""
    jumps = [
        c["at"]
        for c in changes
        if c["field"] == "calpts" and (num(c.get("after")) or 0) - (num(c.get("before")) or 0) >= JUMP
    ]
    if own is None or not jumps or any(c["field"] == "cash_own" and c["at"] >= jumps[-1] for c in changes):
        return []
    return [["n", f"His ownership ({own:.0%}) has not moved since his projection did", ""]]


def _lines(row: Mapping) -> list[list[str]]:
    out, total, spread = [], num(row.get("OverUnder")), num(row.get("Spread"))
    by_total, by_spread = num(row.get("TotMove")) or 0, num(row.get("SpdMove")) or 0
    if total is not None and abs(by_total) >= LINE_MOVE:
        out.append(
            ["u" if by_total > 0 else "d", f"Game total {total - by_total:g} to {total:g} this week", ""]
        )
    if spread is not None and abs(by_spread) >= LINE_MOVE:
        out.append(["n", f"{row['Team']} {_favored(spread)}, was {_favored(spread - by_spread)}", ""])
    return out


def sources(row: Mapping) -> list[list]:
    found = [[name, num(row.get(column))] for name, column in SOURCES]
    return [[name, round(value, 1)] for name, value in found if value]


def players(
    edge: list[dict],
    *,
    news: Mapping[str, list],
    report: list[dict],
    beneficiaries: list[dict],
    matchups: list[dict],
    changes: list[dict],
    depth: Mapping[Key, int],
    practice: Mapping[str, str] | None = None,
    missed: Collection[str] = (),
) -> dict[str, dict[str, Any]]:
    """EdgeRaw Id -> `w` (his reasons, each `[tone, sentence, short label or ""]`, most telling first), `h`
    (his projection sync by sync), `s` (the sources) and `k` (kickoff)."""
    reports = {_key(r): r for r in report}
    gains: dict[Key, list[dict]] = defaultdict(list)
    for b in beneficiaries:
        if (num(b.get("xfp_gain")) or 0) >= 1:
            gains[_key(b)].append(b)
    soft = {(m["Position"], m["Team"]): m for m in matchups}
    mine: dict[str, list[dict]] = defaultdict(list)
    for c in changes:
        mine[str(c["player_id"])].append(c)
    last = max((c["at"] for c in changes), default="")
    status = {str(r["Name"]): str(r.get("Avail") or "") for r in edge}
    doubtful = _doubtful(edge)
    expected = {
        str(r["Team"]): (total - spread) / 2
        for r in edge
        if (total := num(r.get("OverUnder"))) is not None and (spread := num(r.get("Spread"))) is not None
    }
    out = {}
    for row in edge:
        pid, key, points = str(row.get("Id") or ""), _key(row), num(row.get("CalPts")) or 0
        if not pid:
            continue
        team = str(row.get("Team") or "")
        said = _status(
            row, reports.get(key, {}), (practice or {}).get(pid, ""), pid in missed, bool(practice)
        )
        snaps = num(row.get("Snap% L5"))
        low = row.get("Position") != "DST" and points >= 8 and snaps is not None and snaps * 100 < SNAPS_LOW
        if low and depth.get((*key, str(row["Position"]))) == 1:
            if not any("Starting" in f.text for f in news.get(pid, [])):
                said.append(
                    ["u", f"{row['Team']} lists him first on its depth chart", "First on the depth chart"]
                )
        said += [
            [TONE[f.tone], _plain_news(f.text, doubtful[team]), _plain_news(f.short, doubtful[team])]
            for f in news.get(pid, [])
        ]
        said += _gains(gains.get(key, []), status)
        said += _moved(mine[pid], last)
        if str(row.get("Avail") or "") not in ("D", "OUT", "IR"):
            said += _unmoved(mine[pid], num(row.get("CashOwn")))
        said += [[tone, text, ""] for token, tone, text in USAGE if token in str(row.get("Edge") or "")]
        said += _lines(row)
        m = soft.get((row.get("Position"), row.get("Team")))
        if m and m.get("Group") in ("top", "bottom") and m.get("Reasons") and points >= 3:
            easy = m["Group"] == "top"
            text, rank = _expected(_plain_matchup(m["Reasons"]), team, expected), num(row.get("OppPosRank"))
            # the score also counts the team's own points and pace: only the defense's part is a matchup, and
            # only when his matchup rank says the same
            agrees = "allow" in text or "gives" in text
            agrees = agrees and (rank is None or (rank <= 12 if easy else rank >= 21))
            word = (
                ("Soft" if easy else "Tough") + " matchup"
                if agrees
                else ("Good" if easy else "Poor") + " scoring spot"
            )
            said.append(["u" if easy else "d", f"{word}: {text}", ""])
        wind = num(row.get("Wind"))
        if wind and wind >= WIND and row.get("Roof") == "outdoors":
            said.append(["d", f"Wind {wind:.0f} mph", ""])
        src = sources(row)
        if len(src) > 1 and points >= 8:
            least, most = min(src, key=lambda s: s[1]), max(src, key=lambda s: s[1])
            if most[1] - least[1] >= DISAGREE:
                text = f"Sources disagree: {least[0]} {least[1]:.1f}, {most[0]} {most[1]:.1f}"
                said.append(["n", text, ""])
            if points < least[1] - 0.05:
                said.append(
                    ["n", "Below every source: each is corrected for how it has missed at his position", ""]
                )
        if low:
            said.append(
                ["n", f"Played {snaps:.0%} of snaps over his last five games", f"{snaps:.0%} of snaps lately"]
            )
        moves = [
            c
            for c in mine[pid]
            if c["field"] == "calpts" and num(c["before"]) is not None and num(c["after"]) is not None
        ]
        out[pid] = {
            "w": said,
            "h": [num(moves[0]["before"]), *(num(c["after"]) for c in moves)] if moves else [],
            "s": src,
            "k": str(row.get("Kickoff") or "").replace(" ET", ""),
        }
    return out


def teams(lines: Mapping[str, list[str]], edge: list[dict]) -> dict[str, list[str]]:
    """Team -> its news, one line each, in the same words. A lead back's line says everything his plain "out"
    line does, so only the first is kept."""
    doubtful = _doubtful(edge)
    out = {}
    for team, items in lines.items():
        said = [_plain_news(t, doubtful[team]) for t in items]
        lead = {m[1] for t in said if (m := re.match(r"Lead back (\S+)", t))}
        out[team] = [
            t for t in said if not any(re.match(rf"{re.escape(n)} (out|doubtful) \(", t) for n in lead)
        ]
    return out
