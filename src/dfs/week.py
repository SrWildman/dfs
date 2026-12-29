"""Pure logic for `dfs week new`: parsing a pasted sheet URL, rewriting
config.toml's sheet_id, and carrying the Results log forward -- kept
separate from cli.py's Sheets/typer-touching wrapper per CONTRIBUTING.md's
"split fetch logic into pure, testable functions" rule.

`rewrite_sheet_id` is a targeted line rewrite, not a `tomli-w` round-trip --
tomli-w would re-serialize the whole file and drop every comment (config.toml
is hand-commented throughout, see config.example.toml), so this only ever
touches the `sheet_id = "..."` line and one `previous_sheet_id = "..."` line
next to it, leaving everything else byte-for-byte as the user wrote it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_URL_ID_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9_-]+)")
_SHEET_ID_LINE_RE = re.compile(r'^sheet_id\s*=\s*".*"\s*$', re.MULTILINE)
_PREVIOUS_SHEET_ID_LINE_RE = re.compile(r'^previous_sheet_id\s*=\s*".*"\s*$', re.MULTILINE)
_WEEK_TITLE_RE = re.compile(r"^Week (\d+)$")
# Inside a [slates.<key>] table: one line each, never the newlines after it (the table may not be the last).
_SLATE_SHEET_ID_LINE_RE = re.compile(r'^sheet_id[ \t]*=[ \t]*"[^"\n]*"[ \t]*$', re.MULTILINE)
_SLATE_WEEK_LINE_RE = re.compile(r"^week[ \t]*=[ \t]*\d+[ \t]*$", re.MULTILINE)

# Cells `dfs week new` copies from the outgoing sheet's Bankroll tab to the
# new one -- the Ending balance of each of the three parallel bankrolls
# (main/DK, PP, UD) becomes the new sheet's Starting balance. See
# docs/planning/ROADMAP.md's Phase 4 section for how these cell addresses were found;
# they're specific to the current template layout, not derived from anything
# self-describing in the sheet.
#
# Also the four TYPED inputs that persist from week to week: Budget (D1), Deposited (D2),
# Withdrawn (D3) and Weekly Budget (B6). They used to be left to "the user updates by hand",
# which meant every new week came up with the TEMPLATE's placeholders ($10 deposited, $100
# weekly budget) instead of the real $170 / $150 (found Week 4, 2026-10-01). They are plain
# typed numbers, never formulas, so copying the resolved value is exact.
BANKROLL_STARTING_CELL = "B1"  # Starting Bankroll: the week's bankroll, carried from last week's Ending
BANKROLL_WEEKLY_BUDGET_CELL = "B6"  # Weekly Budget: typed, carried; the STAKES block reads it from here
BANKROLL_WEEKLY_COST_CELL = "B7"  # Weekly Cost: Cash + GPP + Betting entry fees so far this week
BANKROLL_CARRYOVER_CELLS = [
    ("B2", BANKROLL_STARTING_CELL),
    ("I2", "I1"),
    ("L2", "L1"),
    ("D1", "D1"),
    ("D2", "D2"),
    ("D3", "D3"),
    (BANKROLL_WEEKLY_BUDGET_CELL, BANKROLL_WEEKLY_BUDGET_CELL),
]

# The Results tab's column layout: A=Week, B=Cash Pts, C=Cash Line,
# D=Cash Results (formula, =IF(B, IF(C="", "", B>=C), "")), E=H2H Entered, F=H2H Win,
# G=H2H % (formula, =F/E), H:J = the three team-colour columns (the template
# calls them Red, Blue, Black; Sam renamed them to the colours he really
# plays, e.g. "Red/Orange"). D and G are already
# built into every row of the tab (same "pre-built per-row formula" shape
# as Bankroll's entry tables) -- carrying them over as literal values
# would freeze last week's formula result in place of this week's. Only
# the typed-value columns get carried; the formula columns are left for
# whatever's already sitting in that row on the destination sheet.
#
# The team-colour columns' HEADER cells are carried too (`carry_team_colour_headers`): they are typed
# names, not formulas, and a fresh copy of the template would otherwise bring the template's own back
# every week. Never read or write any other Results header cell: the rest are structural names (`Cash
# Results`, `H2H %`) the code finds columns by.
RESULTS_TEAM_COLOUR_RANGE = "H:J"
RESULTS_VALUE_COLUMN_RANGES = ["A", "B:C", "E:F", RESULTS_TEAM_COLOUR_RANGE]


def range_width(col_range: str) -> int:
    """How many columns an A1 column range such as "H:J" covers (a single "A" covers one)."""

    def index(letters: str) -> int:
        n = 0
        for ch in letters.strip().upper():
            n = n * 26 + (ord(ch) - ord("A") + 1)
        return n

    start, _, end = col_range.partition(":")
    return index(end or start) - index(start) + 1


def carry_team_colour_headers(outgoing: list[str], incoming: list[str]) -> list[str]:
    """The header cells to leave in the new sheet's team-colour columns (`RESULTS_TEAM_COLOUR_RANGE`).

    For each column: the outgoing sheet's header if it has one, otherwise whatever the new sheet already
    has. A blank on the outgoing sheet never wipes a name. Both lists may come back short from the Sheets
    API (trailing blanks are dropped); the result is always `range_width(RESULTS_TEAM_COLOUR_RANGE)` long."""
    width = range_width(RESULTS_TEAM_COLOUR_RANGE)

    def cell(cells: list[str], i: int) -> str:
        return str(cells[i]).strip() if i < len(cells) and cells[i] is not None else ""

    return [cell(outgoing, i) or cell(incoming, i) for i in range(width)]


def team_colour_headers_to_write(outgoing: list[str], incoming: list[str]) -> list[str] | None:
    """`carry_team_colour_headers`' result when it differs from what the new sheet already holds, else None
    (nothing to write: no request, no restyle)."""
    merged = carry_team_colour_headers(outgoing, incoming)
    current = carry_team_colour_headers(incoming, [])
    return merged if merged != current else None


def extract_results_value_columns(rows: list[list[str]]) -> dict[str, list[list[str]]]:
    """`rows` is the Results tab's A:J data range (one inner list per row,
    0-indexed A=0 .. J=9). Returns the same rows split into the
    column-groups in RESULTS_VALUE_COLUMN_RANGES, ready to write one
    `update_range` call per group -- skipping columns D and G (the
    formula columns) entirely, so a carryover write never overwrites a
    formula with a stale literal value."""

    def cell(row: list[str], idx: int) -> str:
        return row[idx] if idx < len(row) else ""

    return {
        "A": [[cell(r, 0)] for r in rows],
        "B:C": [[cell(r, 1), cell(r, 2)] for r in rows],
        "E:F": [[cell(r, 4), cell(r, 5)] for r in rows],
        "H:J": [[cell(r, 7), cell(r, 8), cell(r, 9)] for r in rows],
    }


def parse_sheet_id_from_url(url_or_id: str) -> str:
    """Pull the ID segment out of a pasted Google Sheets URL
    (docs.google.com/spreadsheets/d/<id>/edit...), or accept a bare ID
    as-is. Raises ValueError with a clear message on anything else."""
    match = _URL_ID_RE.search(url_or_id)
    if match:
        return match.group(1)

    candidate = url_or_id.strip()
    if not candidate or "/" in candidate or " " in candidate:
        raise ValueError(
            f"Could not find a sheet ID in {url_or_id!r} -- pass the full sheet URL "
            f"(https://docs.google.com/spreadsheets/d/<id>/edit) or just the ID segment."
        )
    return candidate


def parse_week_from_title(title: str) -> int:
    """Which week a sheet's own title claims to be ("Week 3" -> 3).

    Week-3-fixes Fix 1 (2026-09-23): `week close`/`bankroll sync` used to
    scope their ledger filter to `nfl_calendar.current_week()` -- today's
    calendar week -- rather than the week the TARGET SHEET represents.
    That breaks the normal Tuesday `week close` run: by Tuesday,
    `current_week()` has already rolled to the next week (see
    `nfl_calendar.WEEK_ROLLOVER_LEAD_DAYS`), so the filter kept zero
    entries from the week that was just played -- they never reach the
    ledger, silently, for either command. The sheet's own title is
    unambiguous about which week it is, so it's the correct scope. There
    is deliberately no fallback to `current_week()` when the title
    doesn't parse -- that fallback is exactly how this broke. The
    template's own title ("Template") correctly raises here too: nobody
    should be running a bankroll close against it.

    On a secondary slate (`slate.py`) the title is "Week <n> <name>" ("Week 12 Thanksgiving") and a plain
    "Week <n>" (a main sheet's title) raises; on the main slate nothing changed.
    """
    from dfs import slate

    if not slate.is_main():
        found = slate.title_week(title)
        if found is None:
            raise ValueError(
                f'Sheet title {title!r} is not a {slate.label()} slate sheet\'s ("Week <n> <name>", e.g. '
                '"Week 12 Thanksgiving"): a plain "Week <n>" is the main slate\'s sheet.'
            )
        return found
    match = _WEEK_TITLE_RE.match(title.strip())
    if not match:
        raise ValueError(
            f'Sheet title {title!r} does not match the expected "Week <n>" format -- '
            "can't tell which week's ledger this is. Pass --week explicitly."
        )
    return int(match.group(1))


@dataclass
class WeekTitleResolution:
    target_title: str
    needs_rename: bool


def resolve_week_title(current_title: str, resolved_week: int) -> WeekTitleResolution:
    """Week 3 follow-ups, Item 1 (2026-09-23): what `dfs week new` should
    title the fresh copy, given the week it's already resolved (from
    `--week` or `nfl_calendar.current_week()`) -- pure decision logic,
    split out of cli.py's own Sheets-touching wrapper the same way every
    other `week new` calculation here is, so it can be tested without a
    real sheet.

    Raises `ValueError` if `current_title` ALREADY parses as `Week <n>`
    for a DIFFERENT `n` -- `week_new` must stop and ask rather than
    silently overwrite a title that might have been deliberate (a sheet
    reused on purpose, or a typo Sam already caught and fixed by hand).
    A title that doesn't parse at all (`Copy of Template`, blank, a typo)
    is NOT a conflict -- that's the expected, common state of a sheet
    fresh out of Drive's "make a copy," and gets renamed freely."""
    target_title = f"Week {resolved_week}"
    try:
        existing_week = parse_week_from_title(current_title)
    except ValueError:
        existing_week = None
    if existing_week is not None and existing_week != resolved_week:
        raise ValueError(
            f'Sheet is already titled "{current_title}" (Week {existing_week}), but the '
            f"derived week is {resolved_week}."
        )
    return WeekTitleResolution(target_title=target_title, needs_rename=current_title != target_title)


def rewrite_slate_sheet_id(config_text: str, *, key: str, new_sheet_id: str, week: int | None = None) -> str:
    """Set `[slates.<key>] sheet_id = "<new_sheet_id>"` (and `week = <week>` when given: the NFL week the
    sheet is for, `slate_chain`) in config.toml's text (`slate.py`): replace the lines in that table when they
    exist, else add them (the table is appended at the end when there is none). Nothing else changes, and the
    result is checked: it must still parse, keep `[google_sheets] sheet_id` (and `previous_sheet_id`) exactly
    as they were, and hold the new id (and week). Raises ValueError otherwise."""
    import tomllib

    if not re.fullmatch(r"[a-zA-Z0-9_-]+", new_sheet_id):
        raise ValueError(f"{new_sheet_id!r} is not a sheet id.")
    before = tomllib.loads(config_text)
    header = re.compile(rf"^\[slates\.{re.escape(key)}\]\s*$", re.MULTILINE)
    found = header.search(config_text)
    line = f'sheet_id = "{new_sheet_id}"'
    week_line = f"week = {int(week)}" if week is not None else None
    if found is None:
        extra = f"{week_line}\n" if week_line else ""
        updated = config_text.rstrip("\n") + f"\n\n[slates.{key}]\n{line}\n{extra}"
    else:
        start = found.end()
        nxt = re.search(r"^\[", config_text[start:], re.MULTILINE)
        end = start + nxt.start() if nxt else len(config_text)
        table = config_text[start:end]
        if _SLATE_SHEET_ID_LINE_RE.search(table):
            table = _SLATE_SHEET_ID_LINE_RE.sub(line, table, count=1)
        else:
            table = f"\n{line}" + table
        if week_line is not None:
            if _SLATE_WEEK_LINE_RE.search(table):
                table = _SLATE_WEEK_LINE_RE.sub(week_line, table, count=1)
            else:
                table = table.replace(line, f"{line}\n{week_line}", 1)
        updated = config_text[:start] + table + config_text[end:]
    after = tomllib.loads(updated)
    if after.get("google_sheets") != before.get("google_sheets"):
        raise ValueError("Rewriting [slates] would change [google_sheets]: not written.")
    entry = after.get("slates", {}).get(key, {})
    if entry.get("sheet_id") != new_sheet_id:
        raise ValueError(f"[slates.{key}] sheet_id did not take: not written.")
    if week is not None and entry.get("week") != int(week):
        raise ValueError(f"[slates.{key}] week did not take: not written.")
    return updated


def rewrite_sheet_id(config_text: str, *, new_sheet_id: str, previous_sheet_id: str) -> str:
    """Replace config.toml's `sheet_id = "..."` line with `new_sheet_id`,
    and set (inserting if absent) a `previous_sheet_id = "..."` line right
    after it recording what `sheet_id` used to be. Every other line,
    including comments and blank lines, passes through unchanged."""
    if not _SHEET_ID_LINE_RE.search(config_text):
        raise ValueError('config.toml has no `sheet_id = "..."` line to rewrite.')

    updated = _SHEET_ID_LINE_RE.sub(f'sheet_id = "{new_sheet_id}"', config_text, count=1)

    previous_line = f'previous_sheet_id = "{previous_sheet_id}"'
    if _PREVIOUS_SHEET_ID_LINE_RE.search(updated):
        updated = _PREVIOUS_SHEET_ID_LINE_RE.sub(previous_line, updated, count=1)
    else:
        updated = _SHEET_ID_LINE_RE.sub(f'sheet_id = "{new_sheet_id}"\n{previous_line}', updated, count=1)

    return updated
