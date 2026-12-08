"""DraftKings NFL salaries: draftgroups + player-pool CSV, both unauthenticated.

Ported from scrapers/draftkings/scraper.py, which had already worked out the
right heuristic for finding "the main slate" (Fantasy Football Millionaire
contest type, Sunday-afternoon-only games, largest such slate by game count)
but assumed the CSV endpoint needed a logged-in browser session ("(LOCKED)"
placeholder data) and fell back to webbrowser.open() + an AppleScript Cmd+W
that could close whatever window happened to be frontmost. Verified live: the
CSV endpoint returns real salaries with no auth at all, so this is now a
plain two-request fetch -- no browser involved.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import httpx
import pandas as pd

from dfs.log import get_logger
from dfs.sources.base import Source, SyncContext

log = get_logger("sources.draftkings")

DRAFTGROUPS_URL = "https://api.draftkings.com/draftgroups/v1/"
SALARY_CSV_URL = "https://www.draftkings.com/lineup/getavailableplayerscsv"
MILLIONAIRE_CONTEST_TYPE_ID = 21
_HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}

_DATE_FORMATS = (
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%d %H:%M:%S",
    "%m/%d/%Y %H:%M:%S",
    "%m-%d-%Y %H:%M:%S",
)


class DkSalariesFetchError(Exception):
    pass


def _is_sunday_afternoon(start_time: str) -> bool:
    """12 PM - 5 PM ET on a Sunday. Excludes SNF/MNF/Thursday games."""
    if not start_time:
        return False

    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(start_time, fmt)
            return dt.weekday() == 6 and 12 <= dt.hour <= 17
        except ValueError:
            continue

    time_match = re.search(r"(\d{1,2}):(\d{2})(AM|PM)\s*ET", start_time, re.IGNORECASE)
    date_match = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", start_time)
    if time_match and date_match:
        date = datetime.strptime(date_match.group(1), "%m/%d/%Y")
        if date.weekday() != 6:
            return False
        hour = int(time_match.group(1))
        if time_match.group(3).upper() == "PM" and hour != 12:
            hour += 12
        elif time_match.group(3).upper() == "AM" and hour == 12:
            hour = 0
        return 12 <= hour <= 17

    date_match = re.search(r"(\d{4}-\d{2}-\d{2})", start_time)
    if date_match:
        return datetime.strptime(date_match.group(1), "%Y-%m-%d").weekday() == 6

    return False


def pick_sunday_afternoon(data: dict, *, override: int | None = None) -> tuple[int, int]:
    """`(draftGroupId, games)`: the largest Sunday-afternoon-only Millionaire-type draft group (the regular
    season's main slate, as it always was; ties to the higher id). `override` (`[draft_groups] main`) wins
    when it is an upcoming Classic group."""
    if override is not None:
        chosen = next(
            (g for g in _upcoming_nfl(data) if _classic(g) and g.get("draftGroupId") == override), None
        )
        if chosen is not None:
            return override, len(chosen.get("games") or [])
        log.warning("[draft_groups] main = %s is not an upcoming Classic draft group: ignored", override)
    candidates = []
    for contest in data.get("draftGroups", []):
        if contest["contestType"]["sport"] != "NFL":
            continue
        if contest.get("draftGroupState") != "Upcoming":
            continue
        if contest["contestType"]["contestTypeId"] != MILLIONAIRE_CONTEST_TYPE_ID:
            continue

        games = contest.get("games", [])
        if not games:
            continue

        starts = [
            g.get("startTime")
            or g.get("startDate")
            or g.get("gameTime")
            or g.get("date")
            or g.get("startDateTime")
            or ""
            for g in games
        ]
        sunday_afternoon = [_is_sunday_afternoon(s) for s in starts]
        if sunday_afternoon and all(sunday_afternoon):
            candidates.append((len(games), contest["draftGroupId"]))

    if not candidates:
        raise DkSalariesFetchError(
            "No Sunday-afternoon-only Fantasy Football Millionaire contest found "
            "in DraftKings' current draftgroups."
        )

    candidates.sort(reverse=True)
    game_count, draft_group_id = candidates[0]
    return draft_group_id, game_count


def _draftgroups() -> dict:
    resp = httpx.get(DRAFTGROUPS_URL, headers=_HEADERS, timeout=30)
    resp.raise_for_status()
    return resp.json()


def configured_draft_group(key: str) -> int | None:
    """`[draft_groups] <key>` from config.toml (Sam's answer when the picker asked); None when it is not set
    or there is no config."""
    try:
        from dfs.config import load_base_config

        return load_base_config().draft_groups.get(key)
    except Exception:  # noqa: BLE001 - no config: no override
        return None


def find_main_slate_draft_group(season: int | None = None, week: int | None = None) -> int:
    """The main slate's draftGroupId (`pick_main_draft_group`). Without a season and week, the regular
    season's Sunday-afternoon group, as before."""
    from dfs import slate

    data = _draftgroups()
    override = configured_draft_group(slate.MAIN)
    if season is None or week is None:
        draft_group_id, game_count = pick_sunday_afternoon(data, override=override)
    else:
        draft_group_id, game_count = pick_main_draft_group(
            data, season, slate.sync_week(season, week), override=override
        )
    log.info("selected draft group %s (%d games, the main slate)", draft_group_id, game_count)
    return draft_group_id


_ISO_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?$"
)


def kickoff_eastern(start_time: str) -> datetime | None:
    """A draftgroups game time as an Eastern wall-clock datetime (naive). DraftKings sends UTC with a `Z`
    (`2026-11-26T17:30:00.0000000Z`, seven fractional digits); a time with no zone is read as Eastern
    already. None when it cannot be read. (The main slate's `_is_sunday_afternoon` is unchanged.)"""
    from zoneinfo import ZoneInfo

    m = _ISO_RE.match((start_time or "").strip())
    if not m:
        return None
    day, hh, mm, ss, zone = m.groups()
    naive = datetime.fromisoformat(f"{day}T{hh}:{mm}:{ss or '00'}")
    if not zone:
        return naive
    offset = "+00:00" if zone == "Z" else (zone if ":" in zone else f"{zone[:3]}:{zone[3:]}")
    aware = datetime.fromisoformat(f"{naive.isoformat()}{offset}")
    return aware.astimezone(ZoneInfo("America/New_York")).replace(tzinfo=None)


def _game_start(game: dict) -> str:
    return (
        game.get("startTime")
        or game.get("startDate")
        or game.get("gameTime")
        or game.get("date")
        or game.get("startDateTime")
        or ""
    )


def _classic(group: dict) -> bool:
    ctype = group.get("contestType") or {}
    return ctype.get("contestTypeId") == MILLIONAIRE_CONTEST_TYPE_ID


def _upcoming_nfl(data: dict) -> list[dict]:
    out = []
    for group in data.get("draftGroups", []):
        ctype = group.get("contestType") or {}
        if ctype.get("sport") == "NFL" and group.get("draftGroupState") == "Upcoming":
            out.append(group)
    return out


def _kicks(group: dict) -> list[datetime | None]:
    return [kickoff_eastern(_game_start(g)) for g in group.get("games") or []]


def _all_on(kicks: list[datetime | None], day: date) -> bool:
    return bool(kicks) and all(k is not None and k.date() == day for k in kicks)


def pick_day_draft_group(
    data: dict, day: date, what: str, *, key: str, override: int | None = None
) -> tuple[int, int]:
    """`(draftGroupId, games)`: the largest Classic (contest type `MILLIONAIRE_CONTEST_TYPE_ID`, the type the
    salary CSV uses) upcoming NFL draft group whose games ALL kick off, in Eastern time, on `day`. `what`
    names the slate in messages ("the sat slate of Week 15"), `key` is its slate key (`main`, `sat`, ...).

    Never a guess (Sam, Dec 8): two or more groups tied for the most games is a question, raised with every
    candidate and how to answer (`[draft_groups]` in config.toml); `override`, his answer, wins when it is an
    upcoming Classic group. A day with only Showdown groups (the Super Bowl, a one-game Monday) says there is
    no Classic slate. Raises DkSalariesFetchError."""
    groups = _upcoming_nfl(data)
    classic = [g for g in groups if _classic(g)]
    if override is not None:
        chosen = next((g for g in classic if g.get("draftGroupId") == override), None)
        if chosen is not None:
            return override, len(chosen.get("games") or [])
        log.warning(
            "[draft_groups] %s = %s is not an upcoming Classic draft group: ignored (picking %s)",
            key,
            override,
            what,
        )
    on_day = [g for g in classic if _all_on(_kicks(g), day)]
    if not on_day:
        others = [g for g in groups if not _classic(g) and _all_on(_kicks(g), day)]
        if others:
            games = max(len(g.get("games") or []) for g in others)
            raise DkSalariesFetchError(
                f"No Classic slate on {day:%A %b} {day.day} for {what}: DraftKings lists only Showdown (or "
                f"other non-Classic) groups that day ({games} game{'s' if games != 1 else ''}), and a "
                f"Classic slate needs two games or more. Nothing was picked. Groups that day: "
                f"{'; '.join(_describe_group(g.get('draftGroupId'), _kicks(g)) for g in others[:6])}."
            )
        listed = "; ".join(_describe_group(g.get("draftGroupId"), _kicks(g)) for g in classic[:12]) or "none"
        raise DkSalariesFetchError(
            f"No Classic draft group whose games are all on {day:%A %b %d} ({what}) in DraftKings' current "
            f"draftgroups (not posted yet, or already started). Upcoming NFL Classic groups listed: {listed}."
        )
    most = max(len(g.get("games") or []) for g in on_day)
    top = sorted(
        (g for g in on_day if len(g.get("games") or []) == most), key=lambda g: g.get("draftGroupId") or 0
    )
    if len(top) > 1:
        listed = "; ".join(_describe_group(g.get("draftGroupId"), _kicks(g)) for g in top)
        raise DkSalariesFetchError(
            f"More than one Classic draft group fits {what} ({day:%A %b} {day.day}, {most} games each): "
            f"{listed}. Not guessing: say which one is the slate you are entering, and put it in config.toml "
            f"as `[draft_groups] {key} = <id>`."
        )
    return top[0]["draftGroupId"], most


def pick_slate_draft_group(
    data: dict, key: str, season: int, week: int, *, override: int | None = None
) -> tuple[int, int]:
    """`(draftGroupId, games)` of a secondary slate (`slate.py`): `pick_day_draft_group` on the slate's date
    of the NFL week (Thanksgiving = that week's Thursday; in the playoffs `week` is the playoff week,
    `slate.sync_week`). Raises DkSalariesFetchError when there is none, or more than one."""
    from dfs import nfl_calendar, slate

    day = slate.slate_date(key, season, week)
    what = f"the {key} slate of " + (
        nfl_calendar.PLAYOFF_WEEKS[week] if week in nfl_calendar.PLAYOFF_WEEKS else f"Week {week}"
    )
    return pick_day_draft_group(data, day, what, key=key, override=override)


def pick_main_draft_group(
    data: dict, season: int, week: int, *, override: int | None = None
) -> tuple[int, int]:
    """`(draftGroupId, games)` of the main slate. In the regular season, the largest Sunday-afternoon-only
    Classic group (`pick_sunday_afternoon`, unchanged). In a playoff week (`week` 19-23, `slate.sync_week`)
    there is no such group and every day is its own small slate, so the main slate is that week's Sunday:
    `pick_day_draft_group` on it (Wild Card 3 games, Divisional 2, Conference 2; the Super Bowl is Showdown
    only and says so)."""
    from dfs import nfl_calendar

    if week in nfl_calendar.PLAYOFF_WEEKS:
        sunday = nfl_calendar.week_start_date(week, season) + timedelta(days=5)
        what = f"the main slate of {nfl_calendar.PLAYOFF_WEEKS[week]}"
        return pick_day_draft_group(data, sunday, what, key="main", override=override)
    return pick_sunday_afternoon(data, override=override)


def _describe_group(group_id: object, kicks: list[datetime | None]) -> str:
    """`138500 (11 games, Sun Nov 29 1:00 pm - 4:25 pm ET)`; unreadable times are counted."""
    known = sorted(k for k in kicks if k is not None)
    if not known:
        return f"{group_id} ({len(kicks)} games, no readable kickoff)"

    def at(k: datetime) -> str:
        return f"{k:%a %b} {k.day} {k.strftime('%I:%M %p').lstrip('0').lower()}"

    span = at(known[0]) if known[0] == known[-1] else f"{at(known[0])} - {at(known[-1])}"
    return f"{group_id} ({len(kicks)} games, {span} ET)"


def find_slate_draft_group(key: str, season: int, week: int) -> int:
    """The secondary slate's draftGroupId (`pick_slate_draft_group`, in the playoffs on the playoff week:
    `slate.sync_week`), from the same public draftgroups list the main slate's picker reads."""
    from dfs import slate

    group_id, games = pick_slate_draft_group(
        _draftgroups(), key, season, slate.sync_week(season, week), override=configured_draft_group(key)
    )
    log.info("selected draft group %s (%d games, the %s slate)", group_id, games, key)
    return group_id


class DkSalariesSource(Source):
    name = "draftkings"

    def fetch(self, ctx: SyncContext) -> pd.DataFrame:
        from dfs import slate

        key = slate.current()
        if key == slate.MAIN:
            draft_group_id = find_main_slate_draft_group(ctx.season, ctx.week)
        else:
            draft_group_id = find_slate_draft_group(key, ctx.season, ctx.week)
        resp = httpx.get(
            SALARY_CSV_URL,
            params={"contestTypeId": MILLIONAIRE_CONTEST_TYPE_ID, "draftGroupId": draft_group_id},
            headers=_HEADERS,
            timeout=30,
            follow_redirects=True,
        )
        resp.raise_for_status()
        if "(LOCKED)" in resp.text:
            raise DkSalariesFetchError(
                "DraftKings returned locked placeholder salaries -- this endpoint may "
                "now require an authenticated session (this tool never logs in to DraftKings)."
            )

        from io import StringIO

        df = pd.read_csv(StringIO(resp.text))
        if df.empty:
            raise DkSalariesFetchError(f"Salary CSV for draft group {draft_group_id} was empty.")
        return df
