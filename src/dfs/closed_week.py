"""A closed week's sheet is never written again (fix batch, Dec 2026).

On Dec 16 `dfs week new` did not switch config.toml, and the next `dfs sync` wrote Week 15's players into the
closed Week 14 sheet. So: a week is closed when **a saved record says so**, never because of the date, and
every write to a closed week's sheet is refused: "Week 14 is closed: run `dfs week new` first."

**The record.** `dfs week close` writes `data/week/closed/<season>-wk<NN>.json` (a secondary slate's under
`data/slates/<key>/week/closed/`) once the bankroll step has gone through (`record`), and only when that
slate's games are over: a close run on a Thursday by mistake must not lock Sunday's sheet. It names the
sheet, by id and title. The close's older file (`data/week/inputs/<season>-wk<NN>-close.json`) is **not**
proof by itself, since `dfs week review` writes it too: it counts only for the weeks closed before this
record existed (`LEGACY_THROUGH`). To reopen a week by hand, delete its record.

**Which sheet is which week** (`closed_sheet`): the id in a record, else the sheet's own title ("Week 14";
"Week 12 Thanksgiving" for a secondary slate). A sheet with no week in its title (the Template, a "Copy of
Week 14" being set up, the Season sheet) is never closed.

**Where it is enforced.** Twice, so no command needs a check of its own:

- `prompt_missing.PromptingGroup.main` calls `refuse_command` before a command that writes the weekly sheet
  (`SHEET_WRITERS`) starts, so nothing is fetched or saved first;
- every `SheetsClient` asks `refuse_write` before each request that is not a read (`perf`'s HTTP client),
  which covers the page's edits, `--sheet-id`, and anything the list above misses.

**Who may still write** (`AFTER_CLOSE`): `dfs week close`, whatever its options (Sam reruns it after fixing a
bet), and the two commands the close itself says to run when a step of it had no data yet, `dfs results
update` and `dfs contests update`. Only on the newest closed week, and only on a sheet config.toml still
points at.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from dfs import nfl_calendar, slate
from dfs.sheets import ClosedWeekError

EASTERN = ZoneInfo("America/New_York")
SUBDIR = ("week", "closed")
SHEET_FILE = ("week", "sheet.json")  # the sheet config.toml points at, as last opened (`remember`)
# The last week closed before `record` existed. Up to here the close's saved page input is the record; the
# weeks before the first of those (2026's 1-3) were closed before the tool saved anything.
LEGACY_THROUGH = (2026, 16)
MAIN_OVER_ET = time(20, 0)  # Sunday, ET: the main slate's last games are over

AFTER_CLOSE = frozenset({"dfs week close", "dfs results update", "dfs contests update"})
# Commands that write the weekly sheet, refused before they start. (`dfs week new` and `dfs week close` have
# their own rules; `dfs setup ...` is every one but the read-only checks.)
SHEET_WRITERS = frozenset(
    {
        "dfs sync",
        "dfs stacks",
        "dfs bankroll sync",
        "dfs bankroll carry",
        "dfs bankroll build-betting-ledger",
        "dfs bankroll stakes",
        "dfs lineups clear",
        "dfs lineups late-swap",
        "dfs lineups suggest",
        "dfs pool add",
        "dfs pool remove",
        "dfs pool clear",
        "dfs entries fill",
        "dfs entries record",
        "dfs week carry",
        *AFTER_CLOSE - {"dfs week close"},
    }
)
SETUP_READS = frozenset({"dfs setup inspect", "dfs setup audit-style"})
NO_WRITE_FLAGS = frozenset({"--no-upload", "--no-sheet", "--dry-run", "--propose"})

_MAIN_TITLE = re.compile(r"^Week (\d+)$")
_command: str | None = None


@dataclass(frozen=True)
class Closed:
    season: int
    week: int
    key: str = slate.MAIN
    closed_at: str = ""
    sheet_id: str = ""
    title: str = ""

    @property
    def name(self) -> str:
        if self.key == slate.MAIN:
            return f"Week {self.week}"
        return self.title or f"Week {self.week} {slate.DAY_NAMES[slate.DAYS[self.key]]}"


# -- the record --------------------------------------------------------------------------------------------


def record_path(season: int, week: int, key: str | None = None) -> Path:
    return slate.root(key).joinpath(*SUBDIR, f"{season}-wk{week:02d}.json")


def week_is_over(season: int, week: int, key: str | None = None, now: datetime | None = None) -> bool:
    """Whether the slate's games have been played: the main slate's from Sunday 8 pm ET, a secondary slate's
    from the day after its day."""
    at = (now or datetime.now(UTC)).astimezone(EASTERN)
    k = slate.validate(key or slate.current())
    if k != slate.MAIN:
        return at.date() > slate.slate_date(k, season, week)
    sunday = nfl_calendar.week_start_date(week, season) + timedelta(days=5)
    return at >= datetime.combine(sunday, MAIN_OVER_ET, EASTERN)


def record(
    season: int, week: int, *, sheet_id: str = "", title: str = "", now: datetime | None = None
) -> Path | None:
    """Save that the active slate's Week `week` is closed; None (nothing saved) when its games are not over.
    The sheet is named only when its own title says that week: `week close --week 15` run on the Week 17 sheet
    must not close Week 17's sheet."""
    if not week_is_over(season, week, now=now):
        return None
    own = _title_week(title) == week
    path = record_path(season, week)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "season": season,
        "week": week,
        "slate": slate.current(),
        "sheet_id": sheet_id if own else "",
        "title": title if own else "",
        "closed_at": (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="seconds"),
    }
    path.write_text(json.dumps(body, indent=1))
    return path


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def closed_weeks(season: int, key: str | None = None, root: Path | None = None) -> dict[int, Closed]:
    """`{week: its record}` for every closed week of a slate's season (`root`: that slate's data folder)."""
    k = slate.validate(key or slate.current())
    base = root or slate.root(k)
    out: dict[int, Closed] = {}
    if season == LEGACY_THROUGH[0]:
        for path in sorted((base / "week" / "inputs").glob(f"{season}-wk[0-9][0-9]-close.json")):
            week = int(path.name.split("-wk")[1][:2])
            if week <= LEGACY_THROUGH[1]:
                out[week] = Closed(season, week, k, str((_read(path) or {}).get("saved_at") or ""))
        if out and k == slate.MAIN:
            out.update({w: Closed(season, w, k) for w in range(1, min(out))})
    for path in sorted(base.joinpath(*SUBDIR).glob(f"{season}-wk[0-9][0-9].json")):
        week = int(path.name.split("-wk")[1][:2])
        data = _read(path) or {}  # a damaged record still means the week was closed
        out[week] = Closed(
            season,
            week,
            k,
            str(data.get("closed_at") or ""),
            str(data.get("sheet_id") or ""),
            str(data.get("title") or ""),
        )
    return dict(sorted(out.items()))


def is_closed(season: int, week: int, key: str | None = None) -> bool:
    return week in closed_weeks(season, key)


def never_closed(season: int, week: int, root: Path | None = None) -> list[int]:
    """The weeks before `week` with no close record, from the first week the tool saved anything for."""
    base = root or slate.root()
    closed = closed_weeks(season, root=root)
    first = [
        int(p.name.split("-wk")[1][:2]) for p in (base / "week" / "inputs").glob(f"{season}-wk[0-9][0-9]-*")
    ]
    start = min([*first, *closed], default=week)
    return [w for w in range(start, week) if w not in closed]


# -- which sheet is closed ---------------------------------------------------------------------------------


def _title_week(title: str) -> int | None:
    found = _MAIN_TITLE.match((title or "").strip())
    return int(found.group(1)) if found else slate.title_week(title or "")


def _slate_named(sheet_id: str, title: str) -> str | None:
    """Which secondary slate a "Week 12 Thanksgiving" sheet is: the one config.toml gives it to, else the day
    in its name; None when neither says (another slate of that week being closed is not proof)."""
    for key, sid in _configured()[1].items():
        if sid == sheet_id:
            return key
    text = title.casefold()
    if "thanksgiving" in text:
        return "thu"
    return next((k for k, day in slate.DAYS.items() if slate.DAY_NAMES[day].casefold() in text), None)


def closed_sheet(sheet_id: str, title: str) -> Closed | None:
    """The closed week this sheet belongs to, or None (open, or no weekly sheet at all)."""
    season = nfl_calendar.current_season()
    for key in slate.KEYS:
        for rec in closed_weeks(season, key).values():
            if sheet_id and rec.sheet_id == sheet_id:
                return rec
    text = (title or "").strip()
    main = _MAIN_TITLE.match(text)
    if main:
        return closed_weeks(season, slate.MAIN).get(int(main.group(1)))
    week = slate.title_week(text)
    key = _slate_named(sheet_id, text) if week is not None else None
    return closed_weeks(season, key).get(week) if key else None


def _configured() -> tuple[str, dict[str, str]]:
    """config.toml's live sheet and its `[slates.*]` sheets; blanks when it cannot be read."""
    try:
        from dfs.config import load_base_config

        cfg = load_base_config()
        return cfg.google_sheets.sheet_id, {k: v.sheet_id for k, v in (cfg.slates or {}).items()}
    except Exception:  # noqa: BLE001 - no config: nothing is configured
        return "", {}


def _newest(closed: Closed) -> bool:
    weeks = [w for key in slate.KEYS for w in closed_weeks(closed.season, key)]
    return closed.week >= max(weeks, default=closed.week)


def message(sheet_id: str, title: str, closed: Closed) -> str:
    live, slates = _configured()
    if sheet_id == live and closed.key == slate.MAIN:
        return (
            f"{closed.name} is closed: run `dfs week new` first. config.toml still points at its sheet, "
            "which is read only now (after fixing a bet on it, rerun `dfs week close`)."
        )
    if sheet_id in slates.values():
        return (
            f"{closed.name} is closed: run `dfs week new --slate {closed.key}` with a new sheet first. Its "
            "sheet is read only now."
        )
    return f'{closed.name} is closed: its sheet ("{title}") is read only.'


# -- the refusals ------------------------------------------------------------------------------------------


@contextmanager
def running(command: str | None) -> Iterator[None]:
    """Name the `dfs` command that runs in the block (`AFTER_CLOSE` looks at it)."""
    global _command
    before, _command = _command, command
    try:
        yield
    finally:
        _command = before


def _path(command: str | None) -> str:
    from dfs import run_lock

    return run_lock.normalize(command or "")


def refuse_write(sheet_id: str, title: str) -> None:
    """Raise `ClosedWeekError` when the running command may not write this sheet. Reads local files only."""
    closed = closed_sheet(sheet_id, title)
    if closed is None:
        return
    if _path(_command) in AFTER_CLOSE and _newest(closed):
        live, slates = _configured()
        if sheet_id in {live, *slates.values()}:
            return
    raise ClosedWeekError(message(sheet_id, title, closed))


def writes_sheet(command: str, *, dry_by_default: bool = False) -> bool:
    """Whether this command line writes the weekly sheet: one of `SHEET_WRITERS` or a `dfs setup`, without a
    flag that says not to (`dry_by_default`: the command writes only with `--write`)."""
    words = command.split()
    path = _path(command)
    if path in SETUP_READS or not (path in SHEET_WRITERS or path.startswith("dfs setup ")):
        return False
    if dry_by_default and "--write" not in words:
        return False
    return not NO_WRITE_FLAGS & set(words)


def _sheet_option(argv: Sequence[str]) -> str | None:
    args = list(argv)
    for i, token in enumerate(args):
        if token == "--sheet-id" and i + 1 < len(args):
            return args[i + 1]
        if token.startswith("--sheet-id="):
            return token.split("=", 1)[1]
    return None


def refuse_command(command: str | None, argv: Sequence[str], *, dry_by_default: bool = False) -> None:
    """Raise `ClosedWeekError` before a command that would write a closed week's sheet starts. Opens the sheet
    for its title, but only once some week is closed; a sheet that cannot be opened is left for the command
    itself to report."""
    if command is None or not writes_sheet(command, dry_by_default=dry_by_default):
        return
    season = nfl_calendar.current_season()
    if not any(closed_weeks(season, key) for key in slate.KEYS):
        return
    given = _sheet_option(argv)
    try:
        from dfs.config import load_config
        from dfs.sheets import SheetsClient

        gs = load_config().google_sheets
        if given:
            gs = gs.model_copy(update={"sheet_id": given})
        title, _url = SheetsClient(gs).describe()
    except Exception:  # noqa: BLE001 - the command says what is wrong with its sheet or config
        return
    if given is None:
        remember(gs.sheet_id, title)
    with running(command):
        refuse_write(gs.sheet_id, title)


# -- what the page shows -----------------------------------------------------------------------------------


def remember(sheet_id: str, title: str) -> None:
    """Keep the title of the sheet config.toml points at, for the Week page's header. Never raises."""
    try:
        path = slate.root().joinpath(*SHEET_FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"sheet_id": sheet_id, "title": title}))
    except OSError:
        pass


def remembered_title(root: Path | None = None) -> str:
    data = _read((root or slate.root()).joinpath(*SHEET_FILE)) or {}
    return str(data.get("title") or "")


def sheet_week(title: str) -> int | None:
    """The week a sheet's title names, on the main slate or a secondary one."""
    return _title_week(title)
