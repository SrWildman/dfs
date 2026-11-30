"""The Season sheet's layout, pure: every tab's rows from the leagues' views and trade ideas.

One sheet for every league; leagues are rows and pickers, never extra tabs (Sam, 2026-10-29). Eight visible
tabs and three hidden raw ones:

- **Overview**: one row per league, this week across leagues (`across.py`), the odds history, then Sam's
  exposure (each player he rosters and in how many leagues);
- **Outlook**: playoff odds, power rankings and strength of schedule for every team (`outlook_run.py`);
- **My Teams**: one block per league (roster with values and this week's lineup, the needs line);
- **Trade Finder**: the targeting box (`BOX_FIELDS`, the only typed cells besides the pickers) and every
  league's ideas in one list with a League column;
- **League** / **Players**: a league picker in `B1` and a FILTER over the raw tab below it;
- **Analyzer**: the last trade analyzed.
- `SeasonLeaguesRaw` (the picker's list), `SeasonTeamsRaw`, `SeasonPlayersRaw`: rewritten whole by every
  `dfs season sync`.

Every column a formula reads is found by name in `TEAM_COLUMNS` / `PLAYER_COLUMNS` (`raw_letter`), never typed
as a letter, so a column added to a raw tab moves every formula with it.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field

import pandas as pd

from dfs.season_long import across, history
from dfs.season_long import finder as fd
from dfs.season_long import roster_moves as rm
from dfs.season_long import trade as tr
from dfs.season_long.league_view import LeagueView
from dfs.season_long.objective import Evaluator
from dfs.sheets import column_letter

OVERVIEW_TAB = "Overview"
MY_TEAMS_TAB = "My Teams"
TRADE_FINDER_TAB = "Trade Finder"
LEAGUE_TAB = "League"
PLAYERS_TAB = "Players"
ANALYZER_TAB = "Analyzer"
WAIVERS_TAB = "Waivers"
OUTLOOK_TAB = "Outlook"
VISIBLE_TABS = (
    OVERVIEW_TAB,
    OUTLOOK_TAB,
    MY_TEAMS_TAB,
    WAIVERS_TAB,
    TRADE_FINDER_TAB,
    LEAGUE_TAB,
    PLAYERS_TAB,
    ANALYZER_TAB,
)
LEAGUES_RAW = "SeasonLeaguesRaw"
TEAMS_RAW = "SeasonTeamsRaw"
PLAYERS_RAW = "SeasonPlayersRaw"
RAW_TABS = (LEAGUES_RAW, TEAMS_RAW, PLAYERS_RAW)
PICKER_CELL = "B1"
RAW_ROWS = 5000

SLOT_TYPES = ("QB", "RB", "WR", "TE", "FLEX", "SUPER_FLEX", "WRRB_FLEX", "REC_FLEX", "K", "DEF")
TEAM_COLUMNS = [
    "League", "Team", "Manager", "Mine", "Record", "PointsFor", "FAAB", "ValueRank", "TeamValue",
    "PlayoffOdds", "SurviveThisWeek", "ExpWeeksSurvived", "LastManStanding", "ByeOdds", "DivisionOdds",
    "ExpWins", "PowerMove", "BiggestNeed", "Needs",
    *[f"{s} pts/wk" for s in SLOT_TYPES],
    "Activity", "Moves", "Trades", "TradedPositions", "LastMove", "LineupMisses",
    "OppStrength", "NFLEaseROS", "NFLEasePlayoffs",
]  # fmt: skip
PLAYER_COLUMNS = [
    "League", "Name", "Pos", "NFL", "Status", "Owner", "Mine", "ROS", "ROSWeighted", "PlayoffWeeks",
    "NextWeek", "GamesLeft", "OurValue", "Consensus", "OursMinusConsensus", "Read", "PlayoffOpp",
    "PlayoffEase", "DefIndexROS", "DefIndexPlayoffs",
]  # fmt: skip
# The League and Players tabs show these raw columns (all but League, which the picker already says), sorted.
LEAGUE_VIEW = [c for c in TEAM_COLUMNS if c not in {"League", "Mine"}]
LEAGUE_SORT = "ValueRank"
PLAYERS_VIEW = [c for c in PLAYER_COLUMNS if c != "League"]
PLAYERS_SORT = "ROSWeighted"
VIEW_HEADER_ROW = 3

BOX_TITLE_ROW = 1
BOX_FIELDS = ("League", "Get", "Give", "Keep", "Partner", "Shapes", "Max consensus loss", "Show lopsided")
BOX_FIRST_ROW = 2
IDEAS_HEADER = [
    "League", "#", "Target", "You give", "You get", "Partner", "Your gain", "Their gain", "Market for them",
    "Read", "Why",
]  # fmt: skip
IDEAS_HEADER_ROW = BOX_FIRST_ROW + len(BOX_FIELDS) + 2

OVERVIEW_HEADER = [
    "League", "Sleeper league", "Kind", "Record", "Standing", "Team value rank", "Odds", "This week",
    "Lineup alerts", "Biggest need", "Free move first", "Best pickup", "Best trade idea", "Ours vs market",
    "Note",
]  # fmt: skip
ACROSS_TITLE = (
    "This week across leagues: lineup alerts first, then the biggest pickups and trades "
    "(size = the change over the spread of the league's teams)"
)
HISTORY_TITLE = (
    "Odds history: your playoff odds after each scored week (a chopped league: your chance of being the "
    "last one alive)"
)
EXPOSURE_TITLE = "Your exposure: each player you roster, and in how many leagues"
EXPOSURE_HEADER = ["Player", "Pos", "Leagues", "Which"]
HISTORY_FIXED = ["League", "Metric"]
MEDIAN_NOTE = "Plays a second game each week against the league median: weekly points count double."


def box_cell(name: str) -> str:
    return f"B{BOX_FIRST_ROW + BOX_FIELDS.index(name)}"


def raw_letter(columns: list[str], name: str) -> str:
    return column_letter(columns.index(name))


def _pct(x: float) -> str:
    return "" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.0%}"


# -- the data ----------------------------------------------------------------------------------------------


@dataclass
class LeagueRun:
    """One league's sync: the view, its evaluator and market, and the ideas found (top first)."""

    view: LeagueView
    ev: Evaluator
    market: tr.Market
    ideas: list[fd.Idea]
    free_move: tuple[list[str] | None, list[str], list[str]] = (None, [], [])
    notes: list[str] = field(default_factory=list)
    check: str = ""  # consensus_check.CheckResult.line()
    ir: list = field(default_factory=list)  # roster_rules.IRLine: move X to IR, activate a healthy reserve
    pickups: list = field(default_factory=list)  # waivers.Pickup, best first
    cuffs: list = field(default_factory=list)  # waivers.handcuffs
    chop: object = None  # waivers.ChopPlan in a chopped league
    plan: object = None  # lineups.Plan for the coming week
    alerts: list = field(default_factory=list)  # lineups.Alert, the Sunday check
    streams: dict = field(default_factory=dict)  # lineups.streams
    activity: dict = field(default_factory=dict)  # activity.manager_activity
    schedule: object = None  # activity.playoff_schedule
    outlook: object = None  # outlook_run.LeagueOutlook
    trades_searched: bool = True  # False: the sync ran no trade finder (`cli.SYNC_FINDS_TRADES`)


def _standing(view: LeagueView, rid: int) -> int:
    teams = view.league.alive_teams()
    order = sorted(teams, key=lambda t: (-t.wins, -t.points_for))
    return [t.roster_id for t in order].index(rid) + 1


def _value_ranks(run: LeagueRun) -> dict[int, int]:
    base = run.ev.base()
    order = sorted(base, key=lambda r: -base[r].value)
    return {rid: i + 1 for i, rid in enumerate(order)}


def needs_text(run: LeagueRun, rid: int, n: int = 3) -> str:
    return (
        ", ".join(f"{s} {d:+.1f}/wk (#{r})" for s, d, r in run.view.needs.get(rid, [])[:n] if d < 0) or "none"
    )


def _r(x: float, n: int) -> float:
    return x if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), n)


def _num(x: object) -> object:
    return "" if x is None or (isinstance(x, float) and math.isnan(x)) else x


def _activity_cells(run: LeagueRun, rid: int) -> dict:
    a = run.activity.get(rid)
    if a is None:
        return {
            "Activity": "",
            "Moves": "",
            "Trades": "",
            "TradedPositions": "",
            "LastMove": "",
            "LineupMisses": "",
        }
    return {
        "Activity": a.label(run.view.league.current_week), "Moves": a.moves, "Trades": a.trades,
        "TradedPositions": a.positions_text(), "LastMove": a.last_move or "", "LineupMisses": a.lineup_misses,
    }  # fmt: skip


def teams_frame(runs: list[LeagueRun]) -> pd.DataFrame:
    rows = []
    for run in runs:
        v, lg = run.view, run.view.league
        base, ranks = run.ev.base(), _value_ranks(run)
        for t in lg.alive_teams():
            o = base[t.roster_id]
            need = v.needs.get(t.roster_id, [])
            strength = v.strengths.get(t.roster_id, {})
            to = run.outlook.team(t.roster_id) if run.outlook is not None else None
            rows.append({
                "League": lg.name, "Team": t.label, "Manager": t.manager,
                "Mine": "Y" if t.roster_id == lg.my_roster_id else "",
                "Record": "" if lg.chopped else f"{t.wins}-{t.losses}" + (f"-{t.ties}" if t.ties else ""),
                "PointsFor": t.points_for, "FAAB": t.faab_left, "ValueRank": ranks[t.roster_id],
                "TeamValue": round(o.value, 3 if lg.chopped else 1),
                "PlayoffOdds": "" if lg.chopped else round(o.p_playoffs, 3),
                "SurviveThisWeek": round(o.p_survive_now, 3) if lg.chopped else "",
                "ExpWeeksSurvived": round(o.expected_weeks, 2) if lg.chopped else "",
                "LastManStanding": round(o.p_last_standing, 3) if lg.chopped else "",
                "ByeOdds": "" if lg.chopped else _num(_r(o.p_bye, 3)),
                "DivisionOdds": "" if lg.chopped else _num(_r(o.p_division, 3)),
                "ExpWins": "" if lg.chopped else _num(_r(o.exp_wins, 1)),
                "PowerMove": "" if to is None or to.move is None else to.move,
                "BiggestNeed": need[0][0] if need and need[0][1] < 0 else "",
                "Needs": needs_text(run, t.roster_id),
                **{f"{s} pts/wk": strength.get(s, "") for s in SLOT_TYPES},
                **_activity_cells(run, t.roster_id),
                "OppStrength": "" if to is None else _num(_r(to.opp_strength, 1)),
                "NFLEaseROS": "" if to is None else _num(_r(to.nfl_ros, 3)),
                "NFLEasePlayoffs": "" if to is None else _num(_r(to.nfl_playoffs, 3)),
            })  # fmt: skip
    return pd.DataFrame(rows, columns=TEAM_COLUMNS)


def players_frame(runs: list[LeagueRun]) -> pd.DataFrame:
    rows = []
    for run in runs:
        v, lg = run.view, run.view.league
        owner = {p: t for t in lg.alive_teams() for p in t.players}
        s = v.ros.summary
        keep = s[(s["ros_pts"] > 0) | s.index.isin(owner)]
        for pid, r in keep.iterrows():
            ours, cons = float(run.market.ours.get(pid, 0.0)), float(run.market.consensus.get(pid, 0.0))
            gap = ours - cons
            read = ""
            if abs(gap) >= tr.DISAGREE_MIN_PTS and max(ours, cons) >= min(ours, cons) * (
                1 + tr.DISAGREE_SHARE
            ):
                read = "we like him more" if gap > 0 else "market likes him more"
            t = owner.get(pid)
            rows.append({
                "League": lg.name, "Name": r["name"], "Pos": r["position"], "NFL": r["team"],
                "Status": r["injury_status"], "Owner": t.label if t else "free agent",
                "Mine": "Y" if t is not None and t.roster_id == lg.my_roster_id else "",
                "ROS": r["ros_pts"], "ROSWeighted": r["ros_weighted"], "PlayoffWeeks": r["playoff_pts"],
                "NextWeek": "" if pd.isna(r["next_week"]) else round(float(r["next_week"]), 1),
                "GamesLeft": int(r["games_left"]), "OurValue": round(ours, 1), "Consensus": round(cons, 1),
                "OursMinusConsensus": round(gap, 1), "Read": read,
                "PlayoffOpp": run.schedule["PlayoffOpp"].get(pid, "") if run.schedule is not None else "",
                "PlayoffEase": _num(run.schedule["PlayoffEase"].get(pid)) if run.schedule is not None else "",
                "DefIndexROS": _num(_r(run.outlook.sos_ros.get(pid), 3)) if run.outlook is not None else "",
                "DefIndexPlayoffs": (
                    _num(_r(run.outlook.sos_playoffs.get(pid), 3)) if run.outlook is not None else ""
                ),
            })  # fmt: skip
    frame = pd.DataFrame(rows, columns=PLAYER_COLUMNS)
    return frame.sort_values(["League", "ROSWeighted"], ascending=[True, False]).head(RAW_ROWS - 1)


SPARKLINE = "=SPARKLINE("
_DATE_LIKE = re.compile(r"^\d{1,4}[-/]\d{1,2}([-/]\d{1,4})?$")


def literal(value: object) -> object:
    """A text cell as typed text. Sheets parses what it is sent (USER_ENTERED), so "8-6" became a date and
    "+33.4 value" a broken formula; a leading apostrophe keeps either as the text it is. Numbers pass."""
    if isinstance(value, str) and value.startswith(SPARKLINE):
        return value  # the odds-history trend cell is a real formula
    if isinstance(value, str) and (value[:1] in {"=", "+", "-"} or _DATE_LIKE.match(value)):
        return "'" + value
    return value


def literal_rows(rows: list[list]) -> list[list]:
    return [[literal(v) for v in row] for row in rows]


def cells(frame: pd.DataFrame) -> list[list]:
    body = frame.astype(object).where(frame.notna(), "").values.tolist()
    return literal_rows([list(frame.columns), *body])


# -- visible tabs ------------------------------------------------------------------------------------------


def side_text(view: LeagueView, side: tr.Side) -> str:
    return (
        ", ".join([view.name(p) for p in side.players] + ([f"${side.faab} FAAB"] if side.faab else [])) or "-"
    )


def gain_text(a: tr.Analysis, t: tr.TeamResult) -> str:
    if a.chopped:
        return f"{t.after.expected_weeks - t.before.expected_weeks:+.2f} wks survived"
    return f"{t.delta:+.1f} value ({_pct(t.before.p_playoffs)}->{_pct(t.after.p_playoffs)} playoffs)"


def free_move_text(run: LeagueRun) -> str:
    roster, added, dropped = run.free_move
    if roster is None:
        return "none"
    v = run.view
    return "; ".join(f"add {v.name(a)}, drop {v.name(d)}" for a, d in zip(added, dropped, strict=True))


def overview_rows(runs: list[LeagueRun]) -> list[list]:
    rows: list[list] = [["Season: every league", *[""] * (len(OVERVIEW_HEADER) - 1)], OVERVIEW_HEADER]
    for run in runs:
        v, lg = run.view, run.view.league
        me = lg.my_roster_id
        o = run.ev.base()[me]
        kind = "chopped" if lg.chopped else "redraft"
        record = (
            f"{len(lg.alive_teams())} of {len(lg.teams)} alive"
            if lg.chopped
            else f"{lg.me.wins}-{lg.me.losses}"
        )
        standing = "" if lg.chopped else f"{_standing(v, me)} of {len(lg.alive_teams())}"
        if lg.chopped:
            odds = (
                f"survive wk {lg.remaining_weeks[0]} {_pct(o.p_survive_now)}, last man "
                f"{o.p_last_standing:.1%}"
            )
        else:
            odds = f"playoffs {_pct(o.p_playoffs)}"
        need = v.needs.get(me, [])
        best = run.ideas[0] if run.ideas else None
        idea = (
            f"give {side_text(v, best.analysis.give)} for {side_text(v, best.analysis.get)} "
            f"({lg.team(best.analysis.partner).label}; {gain_text(best.analysis, best.analysis.me)})"
            if best
            else ("none found" if run.trades_searched else "")  # blank when the sync ran no trade finder
        )
        note = "; ".join(run.notes)
        rows.append(
            [
                lg.name,
                lg.title,
                kind,
                record,
                standing,
                f"{_value_ranks(run)[me]} of {len(lg.alive_teams())}",
                odds,
                this_week_text(run),
                alerts_text(run),
                f"{need[0][0]} {need[0][1]:+.1f}/wk" if need and need[0][1] < 0 else "none",
                free_move_text(run),
                pickup_text(run),
                idea,
                run.check,
                note,
            ]
        )
    rows += [[""], [ACROSS_TITLE], *across.rows(runs)]
    # Rows so far + a blank + the title + the header = where the first league row lands (1-based).
    hist = history_rows(runs, len(rows) + 4)
    if hist:
        rows += [[""], [HISTORY_TITLE], *hist]
    rows += [
        [""],
        [EXPOSURE_TITLE],
        EXPOSURE_HEADER,
    ]
    seen: dict[str, list[str]] = defaultdict(list)
    pos: dict[str, str] = {}
    for run in runs:
        for pid in run.view.league.me.players:
            name = run.view.name(pid)
            seen[name].append(run.view.league.name)
            pos[name] = str(run.view.table.at[pid, "position"]) if pid in run.view.table.index else ""
    for name in sorted(seen, key=lambda n: (-len(seen[n]), n)):
        rows.append([name, pos[name], len(seen[name]), ", ".join(seen[name])])
    return rows


def history_rows(runs: list[LeagueRun], first_data_row: int) -> list[list]:
    """The odds-history block: a header (League, Metric, one column per scored week, Trend), a row per league
    with Sam's odds after each week and a sparkline over them. `first_data_row`: the 1-based sheet row of the
    first league row (the sparkline names its own row). Empty when no league has a snapshot."""
    series = {}
    for run in runs:
        lg = run.view.league
        data = history.load(lg.name)
        field_ = "p_last" if lg.chopped else "p_playoffs"
        series[lg.name] = (
            "Last one alive" if lg.chopped else "Playoffs",
            {k: v for k, v in history.series(data, lg.my_roster_id, field_) if v is not None},
        )
    weeks = sorted({k for _, d in series.values() for k in d})
    if not weeks:
        return []
    first = column_letter(len(HISTORY_FIXED))
    last = column_letter(len(HISTORY_FIXED) + len(weeks) - 1)
    out: list[list] = [[*HISTORY_FIXED, *[f"After wk {w}" for w in weeks], "Trend"]]
    for name, (metric, d) in series.items():
        n = first_data_row + len(out) - 1
        trend = f'{SPARKLINE}{first}{n}:{last}{n},{{"charttype","line"}})'
        out.append([name, metric, *[round(d[w], 3) if w in d else "" for w in weeks], trend])
    return out


def overview_marks(rows: list[list]) -> tuple[list[int], list[int], list[tuple[int, int, int]]]:
    """(title rows, header rows, percent blocks) of the Overview, 1-based, found by text. A percent block
    is (first row, last row, last column index) of the odds-history numbers."""
    titles, headers, pct = [], [], []
    for i, r in enumerate(rows, 1):
        head = r[:1]
        if (
            head
            and isinstance(head[0], str)
            and head[0].startswith(("Season:", ACROSS_TITLE[:20], HISTORY_TITLE[:20], EXPOSURE_TITLE[:20]))
        ):
            titles.append(i)
        if r == OVERVIEW_HEADER or r == across.ACROSS_HEADER or r == EXPOSURE_HEADER:
            headers.append(i)
        if r[:2] == HISTORY_FIXED:
            headers.append(i)
            j = i
            while j < len(rows) and rows[j] and rows[j][0]:
                j += 1
            pct.append((i + 1, j, len(r) - 2))
    return titles, headers, pct


@dataclass
class Block:
    rows: list[list]
    title_rows: list[int]
    header_rows: list[int]


def this_week_text(run: LeagueRun) -> str:
    p = run.plan
    if p is None:
        return ""
    if run.view.league.chopped:
        return f"survive Week {p.week} {_pct(p.survive_prob)}; {p.mean:.0f} pts"
    parts = [f"win {_pct(p.win_prob)} vs {p.opponent}"] if p.opponent else []
    if not math.isnan(p.median_prob):
        parts.append(f"above the median {_pct(p.median_prob)}")
    return "; ".join(parts + [f"{p.mean:.0f} pts"])


def alerts_text(run: LeagueRun) -> str:
    if not run.alerts:
        return "none"
    return "; ".join(f"{a.cue} {a.slot} {a.player}: {a.swap or a.reason}" for a in run.alerts)


def pickup_text(run: LeagueRun) -> str:
    if not run.pickups:
        return "none"
    p = run.pickups[0]
    b = p.bid
    bid = f"bid ${b.low}-{b.high}" if b.comps else "no comparable bids"
    ir = [f"{run.view.name(x)} to IR" for x in p.to_ir]
    spot = (
        run.view.name(p.drop) if p.drop else (", ".join(ir) + " (nobody dropped)" if ir else "an open spot")
    )
    return f"add {run.view.name(p.player_id)} for {spot} ({bid})" + (
        " [bye-week stream]" if p.stream_week else ""
    )


MY_TEAMS_HEADER = [
    "Slot", "Player", "Pos", "NFL", "Status", "This week", "Floor-ceiling", "ROS", "ROS weighted", "Market",
    "Close call",
]  # fmt: skip


def my_teams_block(runs: list[LeagueRun]) -> Block:
    rows: list[list] = []
    titles, headers = [], []
    for run in runs:
        v, lg = run.view, run.view.league
        me = lg.me
        s = v.ros.summary
        titles.append(len(rows) + 1)
        rows.append([f"{lg.name}: {me.label} ({lg.title})"])
        rows.append([f"Needs: {needs_text(run, me.roster_id)}. Free move first: {free_move_text(run)}."])
        if run.plan is not None:
            rows.append(
                [f"Week {run.plan.week}: {this_week_text(run)}; close calls decided by {run.plan.objective}."]
            )
        if run.alerts:
            rows.append([f"Lineup check: {alerts_text(run)}"])
        for pos, picks in (run.streams or {}).items():
            listed = ", ".join(
                f"{name if name.startswith('yours') else v.name(name)} {w}" for name, w in picks
            )
            rows.append([f"Stream {pos} (next weeks): {listed}"])
        headers.append(len(rows) + 1)
        rows.append(MY_TEAMS_HEADER)
        starters = run.plan.starters if run.plan is not None else []
        for st_ in starters:
            pid = st_.player_id
            r = s.loc[pid] if pid in s.index else None

            def col(name: str, r=r) -> object:
                return r[name] if r is not None else ""

            rows.append(
                [
                    st_.slot,
                    v.name(pid) if pid else "(empty)",
                    col("position"),
                    col("team"),
                    col("injury_status"),
                    round(st_.pts, 1),
                    f"{st_.floor:.0f}-{st_.ceiling:.0f}" if pid else "",
                    col("ros_pts"),
                    col("ros_weighted"),
                    round(float(run.market.consensus.get(pid, 0.0)), 1),
                    st_.close,
                ]
            )
        started = {x.player_id for x in starters}
        bench = s.reindex([p for p in me.players if p not in started]).sort_values(
            "ros_weighted", ascending=False
        )
        for pid, r in bench.iterrows():
            rows.append([
                "bench", r["name"], r["position"], r["team"], r["injury_status"],
                "" if pd.isna(r["next_week"]) else round(float(r["next_week"]), 1), "", r["ros_pts"],
                r["ros_weighted"], round(float(run.market.consensus.get(pid, 0.0)), 1), "",
            ])  # fmt: skip
        rows.append([""])
    return Block(rows, titles, headers)


def ideas_rows(runs: list[LeagueRun]) -> list[list]:
    out = [IDEAS_HEADER]
    for run in runs:
        v = run.view
        for i, idea in enumerate(run.ideas, 1):
            a = idea.analysis
            out.append(
                [
                    v.league.name,
                    i,
                    idea.target,
                    side_text(v, a.give),
                    side_text(v, a.get),
                    v.league.team(a.partner).label,
                    gain_text(a, a.me),
                    gain_text(a, a.them),
                    f"{a.fair_ratio:.0%}" if math.isfinite(a.fair_ratio) else "all gain",
                    "; ".join(a.labels),
                    idea.why,
                ]
            )
    return out


def box_rows(values: dict[str, str]) -> list[list]:
    rows = [['Targeting (type in column B, then say "find me trades")']]
    for name in BOX_FIELDS:
        rows.append([name, values.get(name, "")])
    rows.append(
        [
            "Names or positions, comma-separated. Shapes: 1-1, 2-1, 1-2, 2-2. Loss: e.g. 10%. "
            "Show lopsided: yes adds ideas the market has over 125% for the partner."
        ]
    )
    return rows


def view_formula(raw: str, columns: list[str], view: list[str], sort_by: str, ascending: bool) -> str:
    """`=SORT(FILTER({cols}, League = B1), sort col, asc)` over the raw tab, columns by name."""
    league = raw_letter(columns, "League")
    # Open-ended ranges (`B2:B`): a sync that grows a raw tab inserts rows, and Sheets moves a fixed end row
    # (B2:B5000 became B2:B6085 on the first real sync), which the doctor then reads as stale.
    picks = ", ".join(f"{raw}!{raw_letter(columns, c)}2:{raw_letter(columns, c)}" for c in view)
    cond = f"{raw}!{league}2:{league}=$B$1"
    sort_index = view.index(sort_by) + 1
    return (
        f'=IFERROR(SORT(FILTER({{{picks}}}, {cond}), {sort_index}, {"TRUE" if ascending else "FALSE"}), "")'
    )


def league_tab_rows() -> list[list]:
    return [
        ["League", ""],
        ["Every team's strength by slot (points per week from that slot in its best lineups) and needs."],
        LEAGUE_VIEW,
        [view_formula(TEAMS_RAW, TEAM_COLUMNS, LEAGUE_VIEW, LEAGUE_SORT, True)],
    ]


def players_tab_rows() -> list[list]:
    return [
        ["League", ""],
        [
            "Rest-of-season points in this league's scoring; our value and the market's "
            "(FantasyPros ROS consensus)."
        ],
        PLAYERS_VIEW,
        [view_formula(PLAYERS_RAW, PLAYER_COLUMNS, PLAYERS_VIEW, PLAYERS_SORT, False)],
    ]


def analyzer_rows(view: LeagueView, lines: list[str], a: tr.Analysis, when: str) -> list[list]:
    rows: list[list] = [[f"Analyzer: {view.league.name} ({view.league.title}), {when}"], [""]]
    rows += [[line.strip()] for line in lines]
    rows += [[""], ["Week", "Your lineup change", "Their lineup change"]]
    for w in sorted(a.me.weekly_gain):
        tag = " (playoffs)" if w in view.league.playoff_weeks else ""
        rows.append([f"{w}{tag}", a.me.weekly_gain[w], a.them.weekly_gain.get(w, 0.0)])
    return rows


WAIVERS_HEADER = ["League", "#", "Add", "Pos", "NFL", "Drop", "Your gain", "This week", "Bid guide", "Note"]


def waivers_block(runs: list[LeagueRun]) -> Block:
    """Every league's best pickups in one list, then each league's handcuffs and, if chopped, the bid plan."""
    rows: list[list] = [["Waivers: the best free agents for your team, and what to bid"], WAIVERS_HEADER]
    titles, headers = [1], [2]
    for run in runs:
        v = run.view
        s = v.ros.summary
        # The IR housekeeping comes first: it frees a spot with nobody dropped.
        for line in run.ir:
            pid = line.player_id
            rows.append([
                v.league.name, "IR", v.name(pid), s["position"].get(pid, ""), s["team"].get(pid, ""),
                "to IR (nobody dropped)" if line.kind == "move" else "activate him", "", "", "", line.text,
            ])  # fmt: skip
        for i, p in enumerate(run.pickups, 1):
            gain = f"{p.expected_weeks:+.2f} wks survived" if v.league.chopped else f"{p.value:+.1f} value"
            spot = rm.move_text(v, [p.drop] if p.drop else [], p.to_ir, verb=False)
            rows.append([
                v.league.name, i, v.name(p.player_id), s["position"].get(p.player_id, ""),
                s["team"].get(p.player_id, ""), spot, gain,
                f"{p.this_week:+.1f}", p.bid.text(v.league.me.faab_left), p.note,
            ])  # fmt: skip
    for run in runs:
        v = run.view
        if run.cuffs:
            rows += [
                [""],
                [f"{v.league.name}: handcuffs to stash (what each is worth if his RB1 misses time)"],
            ]
            titles.append(len(rows))
            for h in run.cuffs:
                share = f" ({h.rb1_share:.0%} of the carries)" if h.rb1_share is not None else ""
                share += f", {h.rb1_status} now" if h.rb1_status else ""
                team = v.ros.summary["team"].get(h.player_id, "")
                backs = f"backs up {v.name(h.rb1)}{share}"
                rows.append([v.league.name, "", v.name(h.player_id), "RB", team, "", f"+{h.value:.1f}",
                             f"{h.if_out:.0f} if he sits", backs, ""])  # fmt: skip
        plan = run.chop
        if plan is not None:
            rows += [
                [""],
                [
                    f"{v.league.name}: bid plan for {plan.team} "
                    f"({plan.chop_risk:.0%} likely chopped this week)"
                ],
            ]
            titles.append(len(rows))
            rows.append(
                [
                    "Player",
                    "Your survival gain",
                    "Worth to you",
                    "League paid",
                    "Bid",
                    f"You have ${plan.faab}",
                ]
            )
            headers.append(len(rows))
            for pid, gain, worth, price in plan.picks:
                rows.append(
                    [v.name(pid), f"{gain:+.3f}", f"${worth}", f"${price:.0f}", plan.bid(worth, price)]
                )
            if plan.rivals:
                rows.append(["Most FAAB: " + ", ".join(f"{n} ${f}" for n, f in plan.rivals)])
    return Block(rows, titles, headers)


OUTLOOK_REDRAFT_HEADER = [
    "Power", "Move", "Team", "Manager", "Record", "Team value", "Playoffs", "Bye", "Division", "Exp wins",
    "Opp strength", "NFL ease (rest)", "NFL ease (playoffs)", "",
]  # fmt: skip
OUTLOOK_CHOPPED_HEADER = ["Power", "Move", "Team", "Manager", "Team value", "Survive this week", "Exp weeks",
                          "Last one alive"]  # fmt: skip
OUTLOOK_NOTE = (
    "Power = rank by team value over the rest of the season (the same Team value rank as Overview); Move = "
    "places gained since the last scored week's snapshot. Opp strength = the teams you still face, in points "
    "per game over the league's average team (positive = harder). NFL ease = the starters' opponents' "
    "softness from Sleeper's "
    "weekly projections (1.00 = average, above 1 = easier)."
)


def _move_text(m: int | None) -> str:
    return "" if m is None else ("=" if m == 0 else f"{m:+d}")


def _fmt(x: float, spec: str) -> str:
    return "" if x is None or (isinstance(x, float) and math.isnan(x)) else format(x, spec)


def outlook_block(runs: list[LeagueRun]) -> Block:
    """Per league: the rules, then every team by power rank with its odds (or survival curve) and schedule."""
    rows: list[list] = [
        ["Outlook: playoff odds, power rankings and strength of schedule, every league"],
        [OUTLOOK_NOTE],
    ]
    titles, headers = [1], []
    for run in runs:
        o = run.outlook
        if o is None:
            continue
        lg = run.view.league
        rows += [[""], [f"{lg.name}: {lg.title} (after Week {o.through})"], [f"{o.rules} {o.spread_note}"]]
        titles.append(len(rows) - 1)
        if lg.chopped:
            rows.append(
                [*OUTLOOK_CHOPPED_HEADER, *[f"Alive after wk {w}" for w in o.weeks], "NFL ease (rest)", ""]
            )
        else:
            rows.append(OUTLOOK_REDRAFT_HEADER)
        headers.append(len(rows))
        for t in o.teams:
            you = "<- you" if t.mine else ""
            if lg.chopped:
                rows.append([
                    t.rank, _move_text(t.move), t.label, t.manager, round(t.value, 3),
                    _fmt(t.p_survive, ".0%"),
                    _fmt(t.exp_weeks, ".1f"), _fmt(t.p_last, ".1%"), *[_fmt(a, ".0%") for a in t.alive],
                    _fmt(t.nfl_ros, ".2f"), you,
                ])  # fmt: skip
            else:
                rows.append([
                    t.rank, _move_text(t.move), t.label, t.manager, t.record, round(t.value, 1),
                    _fmt(t.p_playoffs, ".0%"), _fmt(t.p_bye, ".0%"), _fmt(t.p_division, ".0%"),
                    _fmt(t.exp_wins, ".1f"), _fmt(t.opp_strength, "+.1f"), _fmt(t.nfl_ros, ".2f"),
                    _fmt(t.nfl_playoffs, ".2f"), you,
                ])  # fmt: skip
    return Block(rows, titles, headers)
