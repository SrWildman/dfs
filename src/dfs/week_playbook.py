"""The day's one line: what is left today, or "that's everything" (expert review, item 2; pure).

`docs/PLAYBOOK.md` is the story of the week. This is its finish line on the page: one row under the status
strip on the three day views, the same on each, with only today's items, each ticked from what the tool
already knows. When every item is done the line turns green and says so, and Sam can stop. It replaced two
step lists that could never be finished.

By the slate's own days, each item and where it comes from:

- *close* (Tuesday): the week is closed (the run log); the new sheet exists (its title, else the run log);
- *pool* (Wednesday to Friday): today's sync ran; ownership is in; nobody pooled is out or doubtful;
- *build* (Saturday): today's sync ran; the build is newer than it; every lineup has nine players and a mark
  (`lineup_state`);
- *lock* (Sunday): a sync that started once inactives were out; nobody in a lineup is out; every lineup has
  nine and a mark; entries are on file;
- *rest* (Monday): nothing to do.

**When a sync started.** The run log has only the time a command ended. The sources' own `synced_at` times
(`data/manifest.json`) say when the sync read its first source, so "synced after 11:30" compares that: the
earliest source read by the last sync that finished today. Without those times (a replay), the end has to be
`SYNC_SPAN` past the cutoff, longer than any sync has taken.

Counts (chalk he is not on, the data likes) sit at the right and never hold up the finish. It informs: nothing
here runs, blocks or orders anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from html import escape as e

from dfs import kickoff, lineup_state, nfl_calendar, week_board, week_plays, week_today
from dfs.week_inputs import WeekInputs, parse_time

CLOSE, POOL, BUILD, LOCK, REST, OVER = "close", "pool", "build", "lock", "rest", "over"
INACTIVES = timedelta(minutes=90)  # inactives are out this long before a kickoff (11:30 am for 1 pm)
SYNC_SPAN = timedelta(minutes=10)  # longer than a sync takes, start to end
SYNC_READS = timedelta(minutes=30)  # a source's `synced_at` further than this from the end is another sync's
MAIN_LOCK = time(13, 0)  # the first kickoff when the slate file has none (Eastern)


@dataclass(frozen=True)
class Item:
    key: str
    label: str
    done: bool
    note: str = ""


@dataclass(frozen=True)
class DayLine:
    day: str  # "Wednesday"
    phase: str
    items: list[Item] = field(default_factory=list)
    nxt: str = ""  # "Saturday, build": what comes after today

    @property
    def finished(self) -> bool:
        return bool(self.items) and all(i.done for i in self.items)

    @property
    def done(self) -> int:
        return sum(1 for i in self.items if i.done)


# -- the day ------------------------------------------------------------------------------------------------


def _day(now: datetime) -> int:
    return now.astimezone().weekday()


def phase(inp: WeekInputs) -> str:
    """Which part of the week today is, from the slate's own days (`week_today.slate_days`): the main slate by
    the weekday, so it holds on a Tuesday with last week's games still in the file; a secondary slate by its
    kickoffs' date, so it is over once it is played."""
    from dfs import slate

    days = week_today.slate_days(inp.edge)
    close_after = (days.close - days.lock) % 7
    since_lock = (_day(inp.now) - days.lock) % 7
    if not slate.is_main() and (first := first_kickoff(inp)) is not None:
        since_lock = (inp.now.astimezone(first.tzinfo).date() - first.date()).days
        if since_lock < -1:
            return POOL
        if since_lock == -1:
            return BUILD
        if since_lock > close_after:
            return OVER
    if since_lock == 0:
        return LOCK
    if since_lock == 6:
        return BUILD
    if since_lock == close_after:
        return CLOSE
    return REST if since_lock < close_after else POOL


def first_kickoff(inp: WeekInputs) -> datetime | None:
    """The slate's first kickoff, in Eastern time."""
    from zoneinfo import ZoneInfo

    starts = [kickoff.parse_kickoff(r.get("GameStart")) for r in inp.edge or []]
    starts = [s for s in starts if s is not None]
    return min(starts).astimezone(ZoneInfo(kickoff.KICKOFF_TIMEZONE)) if starts else None


def _clock(at: datetime) -> str:
    """ "12:46 pm", in Eastern time."""
    return kickoff.format_et(at, suffix=False).split(" ", 1)[1]


def clock_or_day(at: datetime, now: datetime) -> str:
    """ "12:46 pm" today, "Tue 9:09 pm" on another day (Eastern)."""
    if at.astimezone().date() == now.astimezone().date():
        return _clock(at)
    return kickoff.format_et(at, suffix=False)


# -- what the run log says -----------------------------------------------------------------------------------


def syncs(inp: WeekInputs) -> list[datetime]:
    """When each sync that finished ended, oldest first; a sync of only some sources (`--only`) or one that
    wrote no sheet (`--no-upload`) is not one."""
    return sorted(
        r.time for r in inp.runs if r.ok and r.path == "dfs sync" and not r.flags & {"--only", "--no-upload"}
    )


def last_sync(inp: WeekInputs) -> datetime | None:
    """When the last sync ended: the run log, else the newest source's own time."""
    ran = [t for t in syncs(inp) if t <= inp.now]
    if ran:
        return ran[-1]
    read = [t for v in inp.manifest.values() if (t := parse_time(v.get("synced_at"))) is not None]
    return max(read) if read else None


def sync_today(inp: WeekInputs) -> datetime | None:
    today = inp.now.astimezone().date()
    ran = [t for t in syncs(inp) if t.astimezone().date() == today and t <= inp.now]
    return ran[-1] if ran else None


def sync_start(inp: WeekInputs, end: datetime) -> datetime | None:
    """When the sync that ended at `end` read its first source (see the module docstring); None when the
    sources' times do not say."""
    before = [t for t in syncs(inp) if t < end]
    floor = max([end - SYNC_READS, *before[-1:]])
    read = [
        t
        for v in inp.manifest.values()
        if not v.get("error") and (t := parse_time(v.get("synced_at"))) is not None and floor < t <= end
    ]
    return min(read) if read else None


def inactives_at(inp: WeekInputs) -> datetime:
    """When the first games' inactives are out, today: 90 minutes before the first kickoff."""
    from zoneinfo import ZoneInfo

    eastern = ZoneInfo(kickoff.KICKOFF_TIMEZONE)
    first = first_kickoff(inp)
    at = first.timetz().replace(tzinfo=None) if first is not None else MAIN_LOCK
    return datetime.combine(inp.now.astimezone(eastern).date(), at, tzinfo=eastern) - INACTIVES


# -- today's items -------------------------------------------------------------------------------------------


def _sync_item(inp: WeekInputs) -> Item:
    at = sync_today(inp)
    if at is not None:
        return Item("sync", "Synced", True, _clock(at))
    last = last_sync(inp)
    return Item("sync", "Sync", False, f"last {clock_or_day(last, inp.now)}" if last else "")


def _final_sync_item(inp: WeekInputs) -> Item:
    cutoff = inactives_at(inp)
    word = _clock(cutoff).removesuffix(" am").removesuffix(" pm")
    end = sync_today(inp)
    if end is None:
        return Item("sync", f"Sync after {word}", False)
    start = sync_start(inp, end)
    late = start >= cutoff if start is not None else end >= cutoff + SYNC_SPAN
    if late:
        return Item("sync", f"Synced after {word}", True, _clock(end))
    return Item("sync", f"Sync after {word}", False, f"ran {_clock(end)}, before inactives")


def _own_item(inp: WeekInputs, early: bool) -> Item:
    if week_plays.own_published(inp.edge or [], "CashOwn"):
        return Item("own", "Ownership is in", True, "early" if early else "")
    return Item("own", "Ownership isn't out yet", False, week_today.own_publishes())


def _named(rows: list[dict]) -> str:
    """ "Evans OUT, Waller doubtful", at most three."""
    words = {"D": "doubtful"}
    bits = []
    for r in rows:
        status = week_board.avail(r)
        bits.append(f"{week_board.short_name(str(r.get('Name', '')))} {words.get(status, status)}")
    more = f" and {len(bits) - 3} more" if len(bits) > 3 else ""
    return ", ".join(bits[:3]) + more


def _pool_item(inp: WeekInputs, pool: dict[str, str]) -> Item:
    if not pool:
        return Item("pool", "Pool: nobody in it yet", False)
    bad = [
        r for r in inp.edge or [] if r.get("Name") in pool and week_board.avail(r) in week_plays.UNPLAYABLE
    ]
    if bad:
        return Item("pool", f"In your pool: {_named(bad)}", False)
    return Item("pool", f"Pool: {len(pool)}, nobody out", True)


def _build_item(inp: WeekInputs) -> Item:
    built = built_at(inp)
    if built is None:
        return Item("build", "Build your lineups", False)
    synced = last_sync(inp)
    if synced is not None and built < synced:
        return Item("build", "Build after the sync", False, f"built {clock_or_day(built, inp.now)}")
    from dfs import week_cash

    same = week_cash.same_nine(inp)
    return Item(
        "build", "Built after the sync", True, "same cash nine" if same.rounds > 1 and same.same else ""
    )


def built_at(inp: WeekInputs) -> datetime | None:
    """When this week's newest build ran; None before one."""
    s = inp.suggest or {}
    at = parse_time(s.get("at"))
    return at if s.get("builds") and at is not None and at >= _week_start(inp) else None


def _week_start(inp: WeekInputs) -> datetime:
    return datetime.combine(nfl_calendar.week_start_date(inp.week, inp.season), time.min).astimezone()


def _lineups_item(inp: WeekInputs, found: list[lineup_state.LineupState]) -> Item:
    if not found:
        return Item("lineups", "Lineups: type and mark them", False)
    if lineup_state.ready(found):
        return Item("lineups", "Lineups finished and marked", True)
    first = first_kickoff(inp)
    if entered(inp) and first is not None and inp.now >= first:
        return Item("lineups", "Lineups are locked", True)  # entered and under way: nothing left to finish
    return Item("lineups", lineup_state.summary(found), False)


def _health_item(inp: WeekInputs, found: list[lineup_state.LineupState], synced: bool) -> Item:
    if not found:
        return Item("health", "Nobody out", False, "no lineups typed yet")
    out = []
    for r in inp.edge or []:
        if week_board.avail(r) in ("OUT", "IR"):
            out += [(r, s.label) for s in found if r.get("Name") in s.names]
    if out:
        names = list(dict.fromkeys(str(r.get("Name", "")) for r, _ in out))
        where = lineup_state.and_list(list(dict.fromkeys(label for _, label in out)))
        who = lineup_state.and_list([week_board.short_name(n) for n in names])
        return Item("health", f"{who} out, in {where}", False)
    last = last_sync(inp)
    note = f"as of {clock_or_day(last, inp.now)}" if last is not None and not synced else ""
    return Item("health", "Nobody out", True, note)


def entered(inp: WeekInputs) -> list:
    return list((inp.entered or {}).get("lineups") or [])


def _entered_item(inp: WeekInputs) -> Item:
    if not entered(inp):
        return Item("entered", "Enter and record", False)
    at = parse_time((inp.entered or {}).get("recorded_at"))
    return Item("entered", "Entries recorded", True, clock_or_day(at, inp.now) if at else "")


def _close_items(inp: WeekInputs, sheet_title: str) -> list[Item]:
    """Tuesday: the week that just locked is closed, and the next one's sheet exists."""
    from dfs import slate

    days = week_today.slate_days(inp.edge)
    lock_date = inp.now.astimezone().date() - timedelta(days=(_day(inp.now) - days.lock) % 7)
    after = datetime.combine(lock_date + timedelta(days=1), time.min).astimezone()

    def ran(command: str) -> bool:
        return any(r.ok and r.path == command and after <= r.time <= inp.now for r in inp.runs)

    week = nfl_calendar.week_for_date(lock_date, inp.season)
    closed = ran("dfs week close")
    items = [Item("close", f"Week {week} closed" if closed else f"Close Week {week}", closed)]
    if slate.is_main() and week < nfl_calendar.MAX_WEEK:
        import re

        named = re.search(rf"\bWeek\s*0?{week + 1}\b", sheet_title, re.I) is not None
        made = named or ran("dfs week new")
        items.append(
            Item("new", f"Week {week + 1} sheet made" if made else f"Make the Week {week + 1} sheet", made)
        )
    return items


def day_line(
    inp: WeekInputs, pool: dict[str, str], lineups: list[dict] | None, sheet_title: str = ""
) -> DayLine:
    """Today's line. `pool` is name -> Cash / GPP / Both; `lineups` the Lineups tab's (`lineup_state`)."""
    days = week_today.slate_days(inp.edge)
    now_phase = phase(inp)
    name = week_today.DAY_NAMES[_day(inp.now)]
    if now_phase == OVER:
        return DayLine(name, now_phase)
    if now_phase == REST:
        return DayLine(name, now_phase, nxt=days.name("close"))
    if now_phase == CLOSE:
        nxt = f"{week_today.DAY_NAMES[(days.close + 1) % 7]}, sync"
        return DayLine(name, now_phase, _close_items(inp, sheet_title), nxt)
    if now_phase == POOL:
        items = [_sync_item(inp), _own_item(inp, early=True), _pool_item(inp, pool)]
        return DayLine(name, now_phase, items, f"{days.name('build')}, build")
    found = lineup_state.states(lineups, inp.edge)
    if now_phase == BUILD:
        items = [_sync_item(inp), _build_item(inp), _lineups_item(inp, found)]
        cutoff = _clock(inactives_at(inp))
        return DayLine(name, now_phase, items, f"{days.name('lock')}, sync after {cutoff}")
    sync = _final_sync_item(inp)
    items = [sync, _health_item(inp, found, sync.done), _lineups_item(inp, found), _entered_item(inp)]
    return DayLine(name, now_phase, items, f"{days.name('close')}, close the week")


# -- the row -------------------------------------------------------------------------------------------------


def html(line: DayLine, counts: list[tuple[str, str]] = ()) -> str:
    """The row. `counts` are (text, section id): "2 chalk names you're not on", linked to the card."""
    if not line.items:
        text = "nothing left on this slate" if line.phase == OVER else f"nothing to do until {line.nxt}"
        head, items = f"{line.day}: {text}.", ""
    else:
        head = f"{line.day}: {line.done} of {len(line.items)}"
        items = "".join(
            f'<span class="ri {"on" if i.done else "off"}" data-item="{e(i.key)}">'
            f"<i>{'✓' if i.done else '○'}</i>"
            f"<span>{e(i.label)}" + (f" <small>{e(i.note)}</small>" if i.note else "") + "</span></span>"
            for i in line.items
        )
    links = " · ".join(f'<a href="#{e(sid)}">{e(text)}</a>' for text, sid in counts)
    end = f"<b>That's everything for today.</b> Next: {e(line.nxt)}." if line.finished else ""
    right = " ".join(x for x in (end, f'<span class="cnt">{links}</span>' if links else "") if x)
    return (
        f'<section class="ready{" all" if line.finished else ""}" id="day-line" aria-label="Today">'
        f'<span class="rh">{e(head)}</span>{items}'
        + (f'<span class="re">{right}</span>' if right else "")
        + "</section>"
    )
