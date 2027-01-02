"""Read-only structural validator for a weekly sheet copy -- `dfs doctor`.

Every check here is something that has already gone wrong silently at
least once: a stale template missing a tab `dfs export`/`dfs lineups
clear` needs (`DK Upload`), a duplicate `LINKED_EDGE_COLUMNS`
append caused by the tail-only idempotency check `sheet_links.py` used to
have, an `EdgeRaw` header that's drifted from `derived.EDGE_COLUMNS`, or a
`Lineups`/`Bankroll` row layout that's shifted from what the hardcoded row
constants assume. None of these fail loudly where they happen -- they
surface three commands later as a blank column, a wrong VLOOKUP result, or
a `dfs export`/`dfs lineups clear` crash on a sheet that looked fine to
the eye. This module only reads; nothing here ever writes to the sheet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from dfs import sheet_bankroll_other as bankroll_other
from dfs import sheet_dk_upload as dk_upload
from dfs import sheet_edge_header, sheet_scales
from dfs.config import Config
from dfs.derived import ALL_PCT_COLUMNS, EDGE_SHEET_ORDER, edge_sheet_letter
from dfs.edge_finder_tab import EDGE_FINDER_TAB
from dfs.edge_finder_tab import ID_COL as EDGE_FINDER_ID_COL
from dfs.edge_finder_tab import POOL_COL as EDGE_FINDER_POOL_COL
from dfs.kickoff import KICKOFF_TIMEZONE
from dfs.lineups import DK_UPLOAD_EXTRA_HEADERS, DK_UPLOAD_HEADER, DK_UPLOAD_SHEET_HEADER
from dfs.sheet_columns import BUILD_COLUMNS, INTERNAL
from dfs.sheet_empty_guards import describe as describe_unguarded
from dfs.sheet_empty_guards import find_unguarded
from dfs.sheet_formula_ranges import DKSALCLEAN_TAB, describe_gap, find_gaps, formula_ranges
from dfs.sheet_instructions import INSTRUCTIONS_LAST_ROW, INSTRUCTIONS_TAB, render_instructions_grid
from dfs.sheet_lineup_keys import LINEUP_KEY_HEADER
from dfs.sheet_lineup_sim import MARKER_HEADER, SIM_SLOT_HEADERS, labels, sim_slots, stale_slots
from dfs.sheet_links import LINKED_EDGE_COLUMNS, PLAYER_POOL_RAW_TAB
from dfs.sheet_names import ALIAS_TAB
from dfs.sheet_pool_cells import POOL_OPTIONS
from dfs.sheet_pool_control import control_cells
from dfs.sheet_scales import SCALES_TAB
from dfs.sheet_season_view import OTHER_NET_HEADER, OTHER_RISKED_HEADER, other_columns_state
from dfs.sheet_stakes import STAKES_FIRST_COLUMN, STAKES_TITLE
from dfs.sheet_style import (
    EDGE_HIDDEN_HELPERS,
    EDGE_ROWS,
    INPUT_BG,
    POOL_RAW_ROWS,
    edge_group_spans,
    stored_anchor_rows,
)
from dfs.sheet_suggested import FIRST_BUILD_ROW as SUGGESTED_FIRST_ROW
from dfs.sheet_suggested import LOCK_INDEX as SUGGESTED_LOCK_INDEX
from dfs.sheet_suggested import NAME_INDEX as SUGGESTED_NAME_INDEX
from dfs.sheet_suggested import TAB as SUGGESTED_TAB
from dfs.sheet_suggested import layout_problem as suggested_layout_problem
from dfs.sheet_views import BOARD_ID_COL, BOARD_LIST_POOL_COL, BOARD_TAB, EXPOSURE_TAB, LINEUP_COUNT_CELL
from dfs.sheets import column_index, column_letter
from dfs.sources.edge import POOL_HEADER
from dfs.stacks_tab import STACKS_TAB
from dfs.week import parse_week_from_title
from dfs.weekly_reset import (
    LINEUPS_NAME_BLOCKS,
    PLAYER_POOL_CONTROL_HINT,
    PLAYER_POOL_CONTROL_ROW,
    PLAYER_POOL_HEADER_ROW,
)

# Column A of every repeated Lineups sub-header row is the literal text
# "Name" (see weekly_reset.py's module docstring) -- the tab's own header
# row (immediately above the first block) also starts with this, so the
# same check covers both.
_LINEUPS_HEADER_MARKER = "Name"

# Week 3 follow-ups, Item 1 (2026-09-23): the one title that is
# deliberately NOT required to parse as "Week <n>" -- confirmed live
# (both sheets' own `describe()`) to be the template's actual, fixed
# title. There is no other signal in this codebase that distinguishes
# "this is the template" from "this is a weekly copy" (no dedicated
# sheet-id constant, no config flag) -- the title is the only thing that
# already reliably identifies it, which is also exactly the thing
# `parse_week_from_title` itself already treats as the boundary case
# (see that function's own docstring). Doctor runs against the template
# constantly as part of the "template first" verification workflow,
# so without this exemption every one of those runs would report a
# permanent, un-fixable failure.
_TEMPLATE_TITLE = "Template"


@dataclass
class DoctorIssue:
    check: str
    detail: str
    severity: str = "fail"  # "warn" is shown but never stops `dfs week new` or turns `dfs doctor` red


class DoctorClient:
    """The subset of SheetsClient this module needs -- kept narrow so
    offline tests can fake it without a real gspread backend, the same way
    test_sheet_links.py's SpySheetsClient does."""

    def list_tabs(self) -> list:  # pragma: no cover - structural only
        raise NotImplementedError

    def read_range(self, tab_name: str, a1_range: str) -> list[list[str]]:  # pragma: no cover
        raise NotImplementedError

    def read_formula(self, tab_name: str, a1_range: str) -> list[list[str]]:  # pragma: no cover
        raise NotImplementedError

    def row_count(self, tab_name: str) -> int:  # pragma: no cover
        raise NotImplementedError

    def get_column_widths(self, tab_name: str, last_col_a1: str) -> list[dict]:  # pragma: no cover
        raise NotImplementedError

    def get_column_groups(self, tab_name: str) -> list[tuple[int, int, bool]]:  # pragma: no cover
        raise NotImplementedError

    def time_zone(self) -> str | None:  # pragma: no cover
        """The workbook's time zone; None (not checked) for a client that cannot say."""
        return None

    def gradient_anchors(self, tab_name: str) -> list[list[str]] | None:  # pragma: no cover
        """Each colour scale's end and middle values; None (not checked) for a client that cannot say."""
        return None

    def read_protection(self, tab_name: str) -> list[dict] | None:  # pragma: no cover
        """The tab's protected ranges (`SheetsClient.read_protection`); None (not checked) for a client that
        cannot say."""
        return None

    def has_data_validation(self, tab_name: str, a1_cell: str) -> bool | None:  # pragma: no cover
        """True when the cell has a dropdown rule; None (not checked) for a client that cannot say."""
        return None


def _check_sheet_title(title: str) -> list[DoctorIssue]:
    """Week 3 follow-ups, Item 1: catches a bad weekly-copy title (`Week4`,
    `week 4`, `Week 4 DFS`, `Copy of Template`, ...) the moment `week new`
    runs `dfs doctor` against the fresh copy -- not at Tuesday's `week
    close`, which is where this used to fail instead (Fix 1). Reuses
    `week.parse_week_from_title` itself, so this can never drift from
    the exact rule `week close`/`bankroll sync` depend on."""
    if title == _TEMPLATE_TITLE:
        return []
    try:
        parse_week_from_title(title)
    except ValueError as e:
        return [DoctorIssue("sheet-title", str(e))]
    return []


def _check_time_zone(client: DoctorClient) -> list[DoctorIssue]:
    """The workbook's time zone must be Eastern, the zone TFFB's `GameStart` kickoffs are written in: the
    Lineups FLEX warning compares `NOW()` with them, so any other zone makes it fire (or stay quiet) early."""
    zone = client.time_zone()
    if zone is None or zone == KICKOFF_TIMEZONE:
        return []
    return [
        DoctorIssue(
            "time-zone",
            f"the workbook's time zone is {zone}, not {KICKOFF_TIMEZONE} (the zone kickoffs are written in): "
            "the Lineups FLEX warning compares NOW() with them. `dfs setup polish` sets it.",
        )
    ]


def _check_pool_control_row(
    client: DoctorClient, cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list[str]]
) -> list[DoctorIssue]:
    """Player Pool's row 1 is the add-a-player control: a type dropdown (Cash / GPP) in the Pool column
    and the name box (a dropdown over EdgeRaw's names) in the Name column, holding its hint while empty. The
    Apps Script finds the box from the header, so what matters is that both cells are still there: the type
    valid, the box not blank (a blank box has lost its hint) and both still dropdowns. Found live on Weeks 5
    and 6, where a name typed over the old label cell blanked it and the box did nothing."""
    pool_tab = cfg.lineups.player_pool_tab
    if pool_tab not in tab_titles:
        return []
    cells = control_cells(headers_by_tab.get(pool_tab) or None)
    row = client.read_range(pool_tab, f"A{PLAYER_POOL_CONTROL_ROW}:{PLAYER_POOL_CONTROL_ROW}")
    values = row[0] if row else []
    box_index, type_index = column_index(cells["input"]), column_index(cells["type"])
    problems = []
    if box_index >= len(values) or not values[box_index].strip():
        problems.append(f"the box {cells['input']} is blank (it should hold {PLAYER_POOL_CONTROL_HINT!r})")
    type_value = values[type_index].strip() if type_index < len(values) else ""
    if type_index != box_index and type_value not in POOL_OPTIONS:
        problems.append(f"the type in {cells['type']} is not Cash or GPP")
    for what, key in (("type dropdown", "type"), ("name box dropdown", "input")):
        if client.has_data_validation(pool_tab, cells[key]) is False:
            problems.append(f"{cells[key]} has lost its {what}")
    if not problems:
        return []
    return [
        DoctorIssue(
            "pool-control-row",
            f"{pool_tab!r} row 1 (the add-a-player control): " + "; ".join(problems) + ". "
            "`dfs setup add-pool-control` puts the row back.",
        )
    ]


def _check_instructions_drift(client: DoctorClient, tab_titles: set[str]) -> list[DoctorIssue]:
    """Week 3 follow-ups, Item 2: `sheet_instructions.build_instructions_tab`
    only ever runs when someone remembers to call it (`dfs setup
    instructions`, or `dfs setup polish`) -- the exact same "correct in
    code, stale on the sheet until someone reruns it" drift class every
    other check in this file exists to catch. Renders the same grid
    `build_instructions_tab` would write (`render_instructions_grid`,
    shared so the two can never disagree about what "correct" looks
    like) and diffs it against one bulk read of the live tab -- a single
    `A1:B<last row>` read, not one read per row, since this tab is
    ~29 rows and a doctor check shouldn't cost that many round trips.
    Every fact this tab generates comes from a static Python constant
    (no sheet title, URL, or date embedded anywhere in it -- confirmed
    by reading through `sheet_instructions.py` before writing this
    check), so the comparison needs no per-sheet normalisation: the
    exact same grid is correct on the template and on every weekly copy."""
    if INSTRUCTIONS_TAB not in tab_titles:
        return []

    expected = render_instructions_grid()
    raw = client.read_range(INSTRUCTIONS_TAB, f"A1:B{INSTRUCTIONS_LAST_ROW}")

    def actual_row(row_num: int) -> tuple[str, str]:
        idx = row_num - 1
        if idx >= len(raw) or not raw[idx]:
            return ("", "")
        row = raw[idx]
        a = row[0] if len(row) > 0 else ""
        b = row[1] if len(row) > 1 else ""
        return (a, b)

    drifted_rows = [row_num for row_num, values in expected.items() if actual_row(row_num) != values]
    if drifted_rows:
        return [
            DoctorIssue(
                "instructions-drift",
                f"{INSTRUCTIONS_TAB!r} differs from what sheet_instructions.py generates at "
                f"row(s) {sorted(drifted_rows)} -- run `dfs setup instructions` "
                "(or `dfs setup polish`) to bring it back in sync.",
            )
        ]
    return []


def _expected_tabs(cfg: Config) -> set[str]:
    tabs = set(cfg.google_sheets.tab_mappings.values())
    tabs.add(cfg.lineups.upload_tab)
    tabs.add(cfg.lineups.builder_tab)
    tabs.add(cfg.lineups.player_pool_tab)
    tabs.add(cfg.bankroll.tab)
    tabs.add(cfg.results.tab)
    tabs.add(cfg.season.tab)
    tabs.add(ALIAS_TAB)
    tabs.add(PLAYER_POOL_RAW_TAB)
    tabs.add(DKSALCLEAN_TAB)
    tabs.add(EDGE_FINDER_TAB)  # written by every sync; `dfs setup build-views` creates the empty state
    tabs.add(SUGGESTED_TAB)  # written by `dfs lineups suggest`; `dfs setup build-views` creates it empty
    tabs.add(cfg.contests.tab)  # rebuilt by `dfs week close` / `dfs contests update`
    return tabs


def _check_tabs_exist(cfg: Config, tab_titles: set[str]) -> list[DoctorIssue]:
    issues = []
    for tab in sorted(_expected_tabs(cfg)):
        if tab not in tab_titles:
            issues.append(DoctorIssue("tab-exists", f"{tab!r} is missing from this sheet"))
    return issues


def _check_edge_header(
    cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list[str]]
) -> list[DoctorIssue]:
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab or edge_tab not in tab_titles:
        return []
    header = headers_by_tab.get(edge_tab, [])
    # Pool (Task K) sits in column A, ahead of EDGE_COLUMNS -- see
    # sources/edge.py's docstring on why it's a real column deliberately
    # kept out of the EDGE_COLUMNS list itself. Checked together with
    # EDGE_COLUMNS as one contiguous expected header, not separately, now
    # that its position is load-bearing (not just appended past the end).
    expected = [POOL_HEADER, *EDGE_SHEET_ORDER]
    if header[: len(expected)] != expected:
        return [
            DoctorIssue(
                "edgeraw-header",
                f"{edge_tab!r} header does not match [Pool, *EDGE_SHEET_ORDER].\n"
                f"    expected: {expected}\n"
                f"    actual:   {header[: len(expected)]}"
                + (
                    "\n    (only the trailing column(s) are missing: `dfs setup polish` or a sync adds them)"
                    if sheet_edge_header.missing_trailing(header, expected)
                    else ""
                ),
            )
        ]
    return []


def failures(issues: list[DoctorIssue]) -> list[DoctorIssue]:
    """The issues that stop a command (everything but a warning)."""
    return [i for i in issues if i.severity != "warn"]


def _check_build_columns(tab: str, header: list[str]) -> list[DoctorIssue]:
    """vs Price, CashOwn and GppOwn right after CalPts on Player Pool and Lineups, and every column the fold
    keeps in sight on the tab."""
    from dfs.lineup_columns import LINEUPS, POOL, missing_visible, spec_for
    from dfs.sheet_build_columns import BuildColumnsError, locate

    try:
        state, _at = locate(header)
    except BuildColumnsError as e:
        return [DoctorIssue("build-columns", f"{tab!r} {e}")]
    if state == "insert":
        return [
            DoctorIssue(
                "build-columns",
                f"{tab!r}: {', '.join(BUILD_COLUMNS)} are not on this tab yet (`dfs setup build-columns`)",
                "warn",
            )
        ]
    spec = spec_for(header, POOL if "Pool" in header else LINEUPS)
    lost = missing_visible(header, spec)
    if lost:
        return [DoctorIssue("build-columns", f"{tab!r}: the header has no {', '.join(lost)} column")]
    return []


def _check_linked_edge_columns(
    cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list[str]]
) -> list[DoctorIssue]:
    # Phase 3: LINKED_EDGE_COLUMNS no longer lands as one contiguous
    # appended block (see sheet_links.py's rewrite) -- a designed order
    # interleaves them with native columns, so this checks presence and
    # uniqueness of each NAME independently instead of matching a run.
    # Player Pool and Lineups also carry the build columns (`sheet_columns.BUILD_COLUMNS`); PlayerPoolRaw
    # never does. A sheet that has none of them yet is a warning, not a failure: it works as it did, and
    # `dfs week new` stops on any failure.
    issues = []
    builders = (cfg.lineups.player_pool_tab, cfg.lineups.builder_tab)
    for tab in (*builders, PLAYER_POOL_RAW_TAB):
        if tab not in tab_titles:
            continue
        header = headers_by_tab.get(tab, [])
        if tab in builders:
            issues += _check_build_columns(tab, header)
        for name in LINKED_EDGE_COLUMNS:
            count = header.count(name)
            if count == 0:
                issues.append(DoctorIssue("linked-edge-columns", f"{tab!r}: {name!r} not found in header"))
            elif count > 1:
                issues.append(
                    DoctorIssue(
                        "linked-edge-columns",
                        f"{tab!r}: {name!r} appears {count} times in header -- ambiguous",
                    )
                )
    return issues


def _check_lineups_header_repeats(
    client: DoctorClient, cfg: Config, tab_titles: set[str]
) -> list[DoctorIssue]:
    tab = cfg.lineups.builder_tab
    if tab not in tab_titles:
        return []

    expected_rows = [start - 1 for start, _ in LINEUPS_NAME_BLOCKS]
    last_row = max(expected_rows)
    raw = client.read_range(tab, f"A1:A{last_row}")

    def cell(row_num: int) -> str:
        idx = row_num - 1
        if idx < 0 or idx >= len(raw):
            return ""
        row = raw[idx]
        return row[0] if row else ""

    bad_rows = [row for row in expected_rows if cell(row) != _LINEUPS_HEADER_MARKER]
    if bad_rows:
        return [
            DoctorIssue(
                "lineups-header-repeats",
                f"{tab!r}: expected column A == {_LINEUPS_HEADER_MARKER!r} at row(s) "
                f"{bad_rows} (per LINEUPS_NAME_BLOCKS) -- header repeats have drifted",
            )
        ]
    return []


def _check_lineup_scoreboard(
    client: DoctorClient, cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list]
) -> list[DoctorIssue]:
    """The simulator's four numbers sit in the columns named by `SIM_SLOT_HEADERS` (the older four on a sheet
    with no build columns yet), found by header text: every lineup's Remaining row must carry the four labels
    in them (and nothing in the columns the scoreboard used to occupy). Reads Lineups only."""
    tab = cfg.lineups.builder_tab
    if tab not in tab_titles:
        return []
    header = headers_by_tab.get(tab, [])
    slots = sim_slots(header)
    if slots is None:
        return [
            DoctorIssue(
                "lineups-scoreboard",
                f"{tab!r}: the header does not have each of {list(SIM_SLOT_HEADERS)} once -- the "
                "simulator's Typical / Big night / Cash chance / Top 1% have no home",
            )
        ]
    names = [str(h).strip() for h in header]
    stale_cols = stale_slots(header)
    first_remaining = LINEUPS_NAME_BLOCKS[0][1] + 2
    last_remaining = LINEUPS_NAME_BLOCKS[-1][1] + 2
    lo = min([*slots, *stale_cols])
    hi = max([*slots, *stale_cols])
    rows = client.read_range(tab, f"{column_letter(lo)}{first_remaining}:{column_letter(hi)}{last_remaining}")

    def cell(row: int, col: int) -> str:
        r = row - first_remaining
        c = col - lo
        if r < 0 or r >= len(rows) or c >= len(rows[r]):
            return ""
        return str(rows[r][c]).strip()

    bad = []
    for _start, end in LINEUPS_NAME_BLOCKS:
        row = end + 2
        if [cell(row, i) for i in slots] != labels() or any(cell(row, i) for i in stale_cols):
            bad.append(row)
    if bad:
        return [
            DoctorIssue(
                "lineups-scoreboard",
                f"{tab!r}: the Remaining-row labels under the scoreboard are wrong or stale at row(s) {bad} "
                f"(expected {labels()} in {[names[i] for i in slots]}) -- run `dfs setup polish`",
            )
        ]
    return []


def _covers(bounds: tuple, row: int, col: int) -> bool:
    """Is the 1-based `row`, 0-based `col` inside a grid range given as 0-based half-open
    `(first_row, last_row, first_col, last_col)` where None is "no bound"?"""
    first_row, last_row, first_col, last_col = bounds
    return (
        (first_row is None or row - 1 >= first_row)
        and (last_row is None or row - 1 < last_row)
        and (first_col is None or col >= first_col)
        and (last_col is None or col < last_col)
    )


def _check_lineup_markers_are_typeable(
    client: DoctorClient, cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list]
) -> list[DoctorIssue]:
    """The Cash / GPP marker (column A of each lineup's Total row) is something Sam sets on every lineup, so
    it must be carved out of Lineups' warning-only protection like the Name cells (2026-10-17). Reads the
    protection only; says nothing when the tab has no whole-sheet protection or the client cannot read it."""
    tab = cfg.lineups.builder_tab
    if tab not in tab_titles:
        return []
    header = [str(h).strip() for h in headers_by_tab.get(tab, [])]
    if MARKER_HEADER not in header:
        return []
    column = header.index(MARKER_HEADER)
    protections = client.read_protection(tab)
    if protections is None:
        return []
    markers = [end + 1 for _start, end in LINEUPS_NAME_BLOCKS]
    bad: list[int] = []
    for protection in protections:
        if not protection["whole_sheet"]:
            continue
        for row in markers:
            if not any(_covers(b, row, column) for b in protection["unprotected"]) and row not in bad:
                bad.append(row)
    if bad:
        cells = [f"{column_letter(column)}{row}" for row in sorted(bad)]
        return [
            DoctorIssue(
                "lineups-marker-protected",
                f"{tab!r}: the Cash/GPP marker cell(s) {cells} are behind the sheet protection, so setting "
                "one shows a warning -- run `dfs setup protect`",
            )
        ]
    return []


def _check_suggested_layout(client: DoctorClient, tab_titles: set[str]) -> list[DoctorIssue]:
    """The Suggested tab must be in the current layout (lock column, rules box). A sheet whose last run
    predates them holds builds with Name in column B: `--iterate` and the rules box cannot read it. Reads the
    top of the tab only (the rules box and the first build's header sit well inside it)."""
    if SUGGESTED_TAB not in tab_titles:
        return []
    problem = suggested_layout_problem(client.read_range(SUGGESTED_TAB, "A1:C40"))
    return [DoctorIssue("suggested-layout", f"{SUGGESTED_TAB!r}: {problem}")] if problem else []


def _check_suggested_typed_cells(client: DoctorClient, tab_titles: set[str]) -> list[DoctorIssue]:
    """What Sam types on the Suggested tab must be carved out of its warning-only protection, as Lineups'
    names are: the lock column (a tick per player) and the Name column, which holds each build's decision
    cell, the rules box and the names he types over a player. Reads the protection only; says nothing when
    the tab has no whole-sheet protection or the client cannot read it. The rows move with every run, so the
    carve-outs are whole columns (`sheet_suggested.typed_ranges`)."""
    if SUGGESTED_TAB not in tab_titles:
        return []
    protections = client.read_protection(SUGGESTED_TAB)
    if protections is None:
        return []
    row = SUGGESTED_FIRST_ROW + 2  # a row inside the builds
    issues = []
    for check, column, what in (
        ("suggested-lock-protected", SUGGESTED_LOCK_INDEX, "the lock column"),
        (
            "suggested-decision-protected",
            SUGGESTED_NAME_INDEX,
            "the Name column (decision cells, rules box, typed names)",
        ),
    ):
        behind = any(
            protection["whole_sheet"] and not any(_covers(b, row, column) for b in protection["unprotected"])
            for protection in protections
        )
        if behind:
            issues.append(
                DoctorIssue(
                    check,
                    f"{SUGGESTED_TAB!r}: {what} ({column_letter(column)}) is behind the sheet protection, so "
                    "ticking or typing there shows a warning -- run `dfs setup protect`",
                )
            )
    return issues


def _check_bankroll_headers(client: DoctorClient, cfg: Config, tab_titles: set[str]) -> list[DoctorIssue]:
    tab = cfg.bankroll.tab
    if tab not in tab_titles:
        return []

    issues = []
    for label, table in (("cash", cfg.bankroll.cash), ("gpp", cfg.bankroll.gpp), ("bets", cfg.bankroll.bets)):
        if table is None:
            continue
        row = client.read_range(tab, f"A{table.header_row}:{table.header_row}")
        values = row[0] if row else []
        if not any(v.strip() for v in values if isinstance(v, str)):
            issues.append(
                DoctorIssue(
                    "bankroll-header-row",
                    f"{tab!r}: bankroll.{label}.header_row ({table.header_row}) is blank -- "
                    f"expected a header row there",
                )
            )
    return issues


def _check_other_sports(
    client: DoctorClient, cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list[str]]
) -> list[DoctorIssue]:
    """Plan D item 2: the Bankroll tab's Other Sports ledger and weekly line (Cash/GPP NFL only, every dollar
    still in Ending Bankroll) and the Season tab's Other Net / Other Risked columns. `dfs setup
    other-sports` builds both (template first)."""
    issues = []
    other, gpp = cfg.bankroll.other_table(), cfg.bankroll.gpp
    if cfg.bankroll.tab in tab_titles and other is not None and gpp is not None:
        state = bankroll_other.read_state(client, cfg.bankroll.tab, other)
        for problem in bankroll_other.problems(state, other, gpp):
            issues.append(
                DoctorIssue("bankroll-other", f"{cfg.bankroll.tab!r}: {problem} -- `dfs setup other-sports`")
            )
    if cfg.season.tab in tab_titles:
        if other_columns_state(headers_by_tab.get(cfg.season.tab, [])) != "done":
            issues.append(
                DoctorIssue(
                    "season-other",
                    f"{cfg.season.tab!r}: R/S are not {OTHER_NET_HEADER!r} / {OTHER_RISKED_HEADER!r} -- "
                    "`dfs setup other-sports`",
                )
            )
    return issues


def _check_literal_lookups(
    client: DoctorClient, tab_titles: set[str], headers_by_tab: dict[str, list[str]]
) -> list[DoctorIssue]:
    """The hand-built lookups on PlayerPoolRaw, oddsFinal and SoSComb (`sheet_literal_lookups`) are the
    header form (December batch item 3). The old typed-column VLOOKUP is named with its fix (`dfs setup
    header-lookups`, template first); anything else is a formula that drifted. Only each lookup's first
    formula row is read: `dfs setup header-lookups` checks every row before it writes."""
    from dfs import sheet_literal_lookups as sll

    issues: list[DoctorIssue] = []
    legacy: dict[str, list[str]] = {}
    for tab in sll.LOOKUP_TABS:
        if tab not in tab_titles:
            continue
        header = [str(c).strip() for c in headers_by_tab.get(tab, [])]
        lookups = sll.lookups_for(tab)
        for lookup in lookups:
            if lookup.header not in header:
                issues.append(DoctorIssue("literal-lookups", f"{tab!r}: no {lookup.header!r} column"))
        present = [lu for lu in lookups if lu.header in header]
        rows: dict[int, list] = {}
        for first_row in sorted({lu.first_row for lu in present}):
            last = column_letter(max(header.index(lu.header) for lu in present if lu.first_row == first_row))
            row = client.read_formula(tab, f"A{first_row}:{last}{first_row}")
            rows[first_row] = row[0] if row else []
        for lookup in present:
            formulas = rows[lookup.first_row]
            i = header.index(lookup.header)
            found = str(formulas[i]).strip() if i < len(formulas) else ""
            kind = sll.kind(lookup, lookup.first_row, found)
            if kind == "legacy":
                legacy.setdefault(tab, []).append(lookup.header)
            elif kind == "wrong":
                issues.append(
                    DoctorIssue(
                        "literal-lookups",
                        f"{tab!r} {lookup.header!r} reads the wrong team's row, so its numbers are wrong -- "
                        "`dfs setup header-lookups` corrects it (template first, then the live week)",
                    )
                )
            elif kind != "header":
                issues.append(
                    DoctorIssue(
                        "literal-lookups",
                        f"{tab!r} {lookup.header!r} row {lookup.first_row} is {found or '(blank)'!r}, "
                        f"expected {lookup.formula_at(lookup.first_row)!r} (see sheet_literal_lookups.py)",
                    )
                )
    for tab, heads in legacy.items():
        issues.append(
            DoctorIssue(
                "literal-lookups",
                f"{tab!r} {', '.join(heads)}: still the VLOOKUPs with a typed column number -- "
                "`dfs setup header-lookups` rewrites them by header (template first, then the live week)",
            )
        )
    return issues


def _check_stakes_block(client: DoctorClient, cfg: Config, tab_titles: set[str]) -> list[DoctorIssue]:
    """The Bankroll tab's STAKES block (`sheet_stakes.py`) must start where it is written. A sheet without
    it (the template before `dfs bankroll stakes --sheet-id <template>` ran) has drifted from one with it."""
    tab = cfg.bankroll.tab
    if tab not in tab_titles:
        return []
    cell = client.read_range(tab, f"{STAKES_FIRST_COLUMN}1:{STAKES_FIRST_COLUMN}1")
    found = str(cell[0][0]).strip() if cell and cell[0] else ""
    if found.startswith(STAKES_TITLE.split()[0]):
        return []
    return [
        DoctorIssue(
            "stakes-block",
            f"{tab!r}: no STAKES block at {STAKES_FIRST_COLUMN}1 (reads {found or '(blank)'!r}) -- "
            "`dfs bankroll stakes` writes it (template first)",
        )
    ]


# Tabs removed from the code: nothing writes or reads them any more (removal F9, 2026-11-17: Player, Compare
# and their two raw tabs; removal F10, December 2026: Cockpit, whose Sunday view is the Week page's Lock
# state). A sheet that still has one has drifted from the template; Sam deletes it by hand (template first,
# then the live week).
RETIRED_TABS = ("Player", "Compare", "PlayerCardRaw", "PlayerCardRows", "Cockpit")


def _check_retired_tabs(tab_titles: set[str]) -> list[DoctorIssue]:
    """A tab the code no longer writes or reads (`RETIRED_TABS`) is still on the sheet. Nothing breaks (no
    formula on another tab reads them), but it shows stale numbers and keeps the two sheets apart."""
    return [
        DoctorIssue(
            "retired-tab",
            f"{tab!r} is no longer written or read (removal {'F10' if tab == 'Cockpit' else 'F9'}): "
            "delete the tab by hand, template first, then the live week",
        )
        for tab in RETIRED_TABS
        if tab in tab_titles
    ]


def _check_stacks_tab(tab_titles: set[str]) -> list[DoctorIssue]:
    """The Stacks tab (`stacks_tab.py`) must exist: `dfs stacks` and `dfs sync` only refresh a sheet that has
    one, so a sheet without it (the template before `dfs setup stacks --sheet-id <template>` ran) has drifted
    from one with it. Nothing on the tab is typed, so existence is the whole check."""
    if STACKS_TAB in tab_titles:
        return []
    return [
        DoctorIssue(
            "stacks-tab",
            f"no {STACKS_TAB!r} tab -- `dfs setup stacks` creates it right after Suggested (template first)",
        )
    ]


def _check_dk_upload_header(
    cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list]
) -> list[DoctorIssue]:
    """Row 1 must be DK Classic's header. `dfs export` reads the slots by position, so a wrong
    header (it was Showdown's CPT/FLEX x5 on every sheet) does not break it, but it misleads."""
    tab = cfg.lineups.upload_tab
    if tab not in tab_titles:
        return []
    found = [str(c).strip() for c in headers_by_tab.get(tab, [])]
    expected = list(DK_UPLOAD_HEADER)
    if found[: len(expected)] == expected:
        return []
    return [
        DoctorIssue(
            "dk-upload-header",
            f"{tab!r}: row 1 reads {', '.join(found) or '(blank)'} -- expected the DK Classic header "
            f"({', '.join(expected)}); `dfs setup polish` restores it",
        )
    ]


def _check_dk_upload_layout(
    cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list]
) -> list[DoctorIssue]:
    """DK Upload carries the entries layout `dfs entries fill` writes: DK's own columns, then Format / Lineup
    / Suggested / Why (`lineups.DK_UPLOAD_SHEET_HEADER`). A tab still on DK's bare header (a sheet that has
    not had `dfs setup dk-upload` yet) reads as drift, template first."""
    tab = cfg.lineups.upload_tab
    if tab not in tab_titles:
        return []
    found = [str(c).strip() for c in headers_by_tab.get(tab, [])]
    if found[: len(DK_UPLOAD_SHEET_HEADER)] == list(DK_UPLOAD_SHEET_HEADER):
        return []
    if found[: len(DK_UPLOAD_HEADER)] != list(DK_UPLOAD_HEADER):
        return []  # `dk-upload-header` already says the DK part is wrong
    return [
        DoctorIssue(
            "dk-upload-layout",
            f"{tab!r}: row 1 has no {', '.join(DK_UPLOAD_EXTRA_HEADERS)} columns after DK's own (found "
            f"{', '.join(found[len(DK_UPLOAD_HEADER) :]) or 'nothing'}) -- `dfs setup dk-upload` builds them",
        )
    ]


def _same_fill(found: dict | None, expected: dict) -> bool:
    return bool(found) and all(abs(found.get(k, -1) - v) < 0.01 for k, v in expected.items())


def _check_dk_upload_lineup_column(
    client: DoctorClient, cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list]
) -> list[DoctorIssue]:
    """DK Upload's Lineup column is the one thing Sam types on that tab, so it must still be a dropdown, still
    wear the pale-yellow typed-cell cue (`INPUT_BG`), and be carved out of the tab's warning-only protection
    (`sheet_dk_upload.unprotected_ranges`). Reads only; a client that cannot say a thing is not asked."""
    tab = cfg.lineups.upload_tab
    found = [str(c).strip() for c in headers_by_tab.get(tab, [])]
    if tab not in tab_titles or found[: len(DK_UPLOAD_SHEET_HEADER)] != list(DK_UPLOAD_SHEET_HEADER):
        return []
    column = dk_upload.column_index(dk_upload.LINEUP_HEADER)
    letter = column_letter(column)
    cells = [f"{letter}{dk_upload.FIRST_ROW}", f"{letter}{dk_upload.LAST_ROW}"]
    problems = []
    lost = [c for c in cells if client.has_data_validation(tab, c) is False]
    if lost:
        problems.append(
            ("dk-upload-lineup-dropdown", f"{', '.join(lost)} has lost the Lineup dropdown (L1..L20)")
        )
    read_formats = getattr(client, "get_cell_formats", None)
    if read_formats is not None:
        formats = read_formats(tab, cells[0])
        fmt = formats[0][0] if formats and formats[0] else {}
        if not _same_fill(fmt.get("backgroundColor"), INPUT_BG):
            problems.append(
                (
                    "dk-upload-lineup-cue",
                    f"{cells[0]} has lost the pale-yellow typed-cell cue (the Lineup column)",
                )
            )
    protections = client.read_protection(tab)
    if protections is not None:
        for protection in protections:
            if not protection["whole_sheet"]:
                continue
            behind = [
                r
                for r in (dk_upload.FIRST_ROW, dk_upload.LAST_ROW)
                if not any(_covers(b, r, column) for b in protection["unprotected"])
            ]
            if behind:
                problems.append(
                    (
                        "dk-upload-lineup-protected",
                        f"the Lineup column ({letter}) is behind the sheet protection, so choosing a lineup "
                        "shows a warning -- run `dfs setup protect`",
                    )
                )
                break
    return [DoctorIssue(check, f"{tab!r}: {detail}") for check, detail in problems]


def _check_lineup_count_cell(client: DoctorClient, cfg: Config, tab_titles: set[str]) -> list[DoctorIssue]:
    """`Exposure!H1` is Exposure's divisor: the number of Lineups blocks that hold a player, COUNTED by a
    formula (`sheet_views.lineups_built_formula`). It was a typed number until 2026-10-20 and stayed at 6
    through a 15-lineup week, so Exposure showed a player at 150%. Flag a cell that holds a typed value (or a
    formula that no longer has a term per lineup block), and a value outside 0..capacity."""
    if EXPOSURE_TAB not in tab_titles:
        return []

    capacity = len(LINEUPS_NAME_BLOCKS)
    where = f"{EXPOSURE_TAB!r}: {LINEUP_COUNT_CELL} (lineups built, Exposure's divisor)"
    formula = client.read_formula(EXPOSURE_TAB, f"{LINEUP_COUNT_CELL}:{LINEUP_COUNT_CELL}")
    text = str(formula[0][0]) if formula and formula[0] else ""
    if not text.startswith("="):
        return [
            DoctorIssue(
                "lineup-count-cell",
                f"{where} holds {text!r}, a typed value that goes stale; it should be the formula that "
                "counts the built lineups -- `dfs setup build-views` rewrites it (template first)",
            )
        ]
    if text.count("COUNTIF(") != capacity:
        return [
            DoctorIssue(
                "lineup-count-cell",
                f"{where} counts {text.count('COUNTIF(')} lineup block(s), expected {capacity} -- "
                "`dfs setup build-views` rewrites it",
            )
        ]
    raw = client.read_range(EXPOSURE_TAB, LINEUP_COUNT_CELL)
    value = raw[0][0] if raw and raw[0] else ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return [DoctorIssue("lineup-count-cell", f"{where} is {value!r}, not a number")]
    if not (0 <= number <= capacity):
        return [DoctorIssue("lineup-count-cell", f"{where} is {number!r}, expected 0..{capacity}")]
    return []


def _check_formula_ranges(
    client: DoctorClient, cfg: Config, headers_by_tab: dict[str, list[str]]
) -> list[DoctorIssue]:
    """Round 5 follow-up item 2: the hand-built per-row formula ranges nothing else
    writes (Results' `Cash Results`/`H2H %`, DkSalClean, PlayerPoolRaw, Season's totals)
    must have a formula on every row, and -- where row N must read row N -- not one
    pointing at another row. Both a missing DkSalClean formula and a blank Results
    column went unnoticed through several sessions before this existed."""
    issues = []
    for spec in formula_ranges(cfg, headers_by_tab, client):
        if not spec.columns:
            issues.append(
                DoctorIssue(
                    "formula-ranges",
                    f"{spec.tab!r}: none of the expected formula columns were found in its header row",
                )
            )
            continue
        for gap in find_gaps(client, spec):
            # a Cash Results with no Cash Line reads wrong but breaks nothing: never stops `dfs week new`
            severity = "warn" if gap.kind == "blank-line" else "fail"
            issues.append(DoctorIssue("formula-ranges", describe_gap(gap), severity))
    return issues


def _check_week_labels(client: DoctorClient, cfg: Config, tab_titles: set[str]) -> list[DoctorIssue]:
    """Results and Season find every row by its week label in column A ("1".."18", "12 Thu"): the carry from
    one week's sheet to the next (`dfs week new`, `dfs week carry`), `dfs results update` and the close all
    match on it. A tab with no labels (the template's Results lost them before Week 13), a week missing or
    labelled twice, or labels out of date order fails here; the per-row formulas are `formula-ranges`'."""
    from dfs.sheet_week_carry import SPAN
    from dfs.week_carry import RESULTS_FIX, layout_problems

    issues = []
    for tab, first_row, fix in (
        (cfg.results.tab, cfg.results.first_row, RESULTS_FIX),
        (cfg.season.tab, cfg.season.first_row, ""),
    ):
        if tab not in tab_titles:
            continue
        rows = client.read_range(tab, f"A{first_row}:A{first_row + SPAN - 1}")
        column_a = [r[0] if r else "" for r in rows]
        issues += [
            DoctorIssue("week-labels", p) for p in layout_problems(column_a, first_row, tab=tab, fix=fix)
        ]
    return issues


def _check_pool_blocks(
    client: DoctorClient, cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list[str]]
) -> list[DoctorIssue]:
    """Player Pool hides no pooled player only when every block row is filled (its position label and Pool
    formula), each block's Name formula and Overflow warning use the block's own size as their cap, and no
    Overflow warning is left at a row an older layout started a block on (Week 13 showed "17 WR slots, 19
    ticked" at row 63; `sheet_pool_blocks`)."""
    from dfs.sheet_pool_blocks import pool_block_problems

    tab = cfg.lineups.player_pool_tab
    if tab not in tab_titles:
        return []
    return [
        DoctorIssue("pool-blocks", p)
        for p in pool_block_problems(client, tab=tab, header=headers_by_tab.get(tab, []))
    ]


def _check_empty_guards(client: DoctorClient, cfg: Config, tab_titles: set[str]) -> list[DoctorIssue]:
    """Round 5 cleanup item 2: Results, Bankroll and Season divide and average in
    places that are empty on a fresh week; an unguarded one shows `#DIV/0!` instead of
    a blank. Results' per-row `H2H %` is checked with the other per-row formula ranges."""
    return [
        DoctorIssue("empty-guards", describe_unguarded(cells))
        for cells in find_unguarded(client, cfg, tab_titles)
    ]


# A synced EdgeRaw has hundreds of scored players; a handful of numbers is not a sync.
_PCT_HELPER_MIN_SOURCE_VALUES = 20


def _as_number(cell: str) -> float | None:
    try:
        return float(str(cell).strip().replace("$", "").replace(",", "").replace("%", ""))
    except ValueError:
        return None


def _check_pct_helpers(
    client: DoctorClient, cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list]
) -> list[DoctorIssue]:
    """The player-metric colour steps read hidden within-position percentile columns
    (`derived.ALL_PCT_COLUMNS`). If a sync leaves one blank -- or the link onto
    PlayerPoolRaw breaks -- those cells quietly get NO colour, and nothing else notices. Fails when
    a tab has numbers in a metric but not one number in its percentile column. (Whether a column
    exists at all is `_check_edge_header`'s and `_check_linked_edge_columns`' job.)"""
    issues: list[DoctorIssue] = []
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    for tab in (edge_tab, PLAYER_POOL_RAW_TAB):
        header = headers_by_tab.get(tab)
        if not tab or tab not in tab_titles or not header:
            continue
        wanted = [(m, h) for m, h in ALL_PCT_COLUMNS.items() if m in header and h in header]
        if not wanted:
            continue
        last_col = column_letter(max(header.index(c) for pair in wanted for c in pair))
        rows = client.read_range(tab, f"A2:{last_col}{client.row_count(tab)}")
        for metric, helper in wanted:
            m_i, h_i = header.index(metric), header.index(helper)
            source = [n for r in rows if len(r) > m_i and (n := _as_number(r[m_i])) not in (None, 0.0)]
            filled = [r for r in rows if len(r) > h_i and _as_number(r[h_i]) is not None]
            if len(source) >= _PCT_HELPER_MIN_SOURCE_VALUES and not filled:
                issues.append(
                    DoctorIssue(
                        "pct-helpers",
                        f"{tab}: {len(source)} non-zero {metric} values but no number in {helper} -- "
                        f"{metric}'s highlighting reads that column, so it shows no colour "
                        "(run `dfs sync --only edge`, then check the link with `dfs doctor`).",
                    )
                )
    return issues


def _check_scales(
    client: DoctorClient, cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list[str]]
) -> list[DoctorIssue]:
    """The colour rules on EdgeRaw and PlayerPoolRaw read their ends and middles from the hidden `Scales` tab
    (`sheet_scales`). A cell there that isn't the formula the columns call for now (a column moved, a tab
    copied without it) means wrong colours or none. A warning: no number depends on it."""
    fix = "Run `dfs setup polish`."
    lasts = {cfg.google_sheets.tab_mappings.get("edge"): EDGE_ROWS, PLAYER_POOL_RAW_TAB: POOL_RAW_ROWS}
    tabs = [t for t in lasts if t in tab_titles and headers_by_tab.get(t)]
    if not tabs:
        return []
    if SCALES_TAB not in tab_titles:
        why = "the colours work themselves out cell by cell, so a sync takes about a minute longer"
        return [DoctorIssue("scales", f"No {SCALES_TAB!r} tab: {why}. {fix}", "warn")]
    issues = []
    for tab in tabs:
        want = stored_anchor_rows(tab, headers_by_tab[tab], lasts[tab])
        wrong = sheet_scales.drift(client, tab, want) if want else None
        if wrong:
            issues.append(
                DoctorIssue("scales", f"{SCALES_TAB!r} {wrong}, so colours there can be off. {fix}", "warn")
            )
        if want and (slow := sheet_scales.rules_drift(client, tab)):
            issues.append(DoctorIssue("scales", f"{slow}. {fix}", "warn"))
    return issues


def _letters(spans: list[tuple[int, int]]) -> list[str]:
    return [f"{column_letter(a)}:{column_letter(b)}" for a, b in spans]


def _check_column_visibility(
    client: DoctorClient, cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list[str]]
) -> list[DoctorIssue]:
    """Which columns are hidden, by header NAME. A hidden column is right only if it is a helper
    (`Id`, the `*%ile` columns, ...) or sits inside a column group; a helper must be hidden; and EdgeRaw's
    groups must sit exactly where `EDGE_COLUMN_GROUPS` says. A group the person has expanded is fine.
    Caught after the EdgeRaw reorder (slice 5): Avail, Flags, Edge and the GAME / MOVE / WX labels were
    hidden outside any group because the hide logic had run against the old letters."""
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    targets: list[tuple[str, tuple[str, ...], list[tuple[int, int]] | None]] = [
        (cfg.lineups.player_pool_tab, tuple(INTERNAL), None),
        (cfg.lineups.builder_tab, (*INTERNAL, LINEUP_KEY_HEADER), None),
        (PLAYER_POOL_RAW_TAB, tuple(INTERNAL), None),
    ]
    if edge_tab:
        targets.insert(0, (edge_tab, EDGE_HIDDEN_HELPERS, edge_group_spans()))
    issues: list[DoctorIssue] = []
    for tab, helpers, expected_spans in targets:
        header = headers_by_tab.get(tab)
        if tab not in tab_titles or not header:
            continue
        hidden = [
            bool(m.get("hiddenByUser")) for m in client.get_column_widths(tab, column_letter(len(header) - 1))
        ]
        groups = client.get_column_groups(tab)
        grouped = {i for first, last, _ in groups for i in range(first, last + 1)}
        stray = [
            f"{column_letter(i)} {name}"
            for i, name in enumerate(header)
            if i < len(hidden) and hidden[i] and i not in grouped and name not in helpers
        ]
        # On Lineups and Player Pool a helper inside a column group is folded away (`lineup_columns` puts the
        # helpers in USAGE's group); it shows only while Sam has that group open, which is fine.
        folded = grouped if tab in (cfg.lineups.player_pool_tab, cfg.lineups.builder_tab) else set()
        shown = [
            f"{column_letter(i)} {name}"
            for i, name in enumerate(header)
            if name in helpers and not (i < len(hidden) and hidden[i]) and i not in folded
        ]
        if stray:
            issues.append(
                DoctorIssue(
                    "column-visibility",
                    f"{tab!r}: hidden but not a helper and not inside a column group: {', '.join(stray)} "
                    "(`dfs setup polish` unhides them).",
                )
            )
        if shown:
            issues.append(
                DoctorIssue(
                    "column-visibility",
                    f"{tab!r}: helper column(s) showing that should be hidden: {', '.join(shown)} "
                    "(`dfs setup polish` hides them).",
                )
            )
        if expected_spans is not None:
            actual = sorted((first, last) for first, last, _ in groups)
            if actual != sorted(expected_spans):
                issues.append(
                    DoctorIssue(
                        "column-visibility",
                        f"{tab!r}: column groups are at {_letters(actual)} but belong at "
                        f"{_letters(sorted(expected_spans))} (`dfs setup polish` rebuilds them).",
                    )
                )
    return issues


def _check_pool_cells_hold_the_formula(
    client: DoctorClient, cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list[str]]
) -> list[DoctorIssue]:
    """Every player row's `Pool` cell (Edge Finder, Board, Player Pool) must hold the formula that shows his
    EdgeRaw state. The cell is also a dropdown: if the bound Apps Script is not pasted, or an edit failed, a
    picked value overwrites the formula and then goes stale. A player row is one whose hidden `Id` cell is
    filled; a Pool cell on it that is not a formula (a typed value, or empty because a restore failed) is the
    failure."""
    pool_tab = cfg.lineups.player_pool_tab
    targets: list[tuple[str, str, str]] = [
        (EDGE_FINDER_TAB, EDGE_FINDER_POOL_COL, EDGE_FINDER_ID_COL),
        (BOARD_TAB, BOARD_LIST_POOL_COL, BOARD_ID_COL),
    ]
    header = headers_by_tab.get(pool_tab, [])
    if "Pool" in header and "Id" in header:
        targets.append((pool_tab, column_letter(header.index("Pool")), column_letter(header.index("Id"))))
    issues = []
    for tab, pool_col, id_col in targets:
        if tab not in tab_titles:
            continue
        last = client.row_count(tab)
        formulas = client.read_formula(tab, f"{pool_col}1:{pool_col}{last}")
        ids = client.read_range(tab, f"{id_col}1:{id_col}{last}")
        plain, stale = [], []
        for index, row in enumerate(formulas):
            cell = str(row[0]).strip() if row else ""
            has_id = index < len(ids) and bool(ids[index]) and str(ids[index][0]).strip() != ""
            id_text = str(ids[index][0]).strip() if index < len(ids) and ids[index] else ""
            is_header = cell == "Pool" or id_text == "Id"
            if has_id and not is_header and not cell.startswith("="):  # a header row has "Id" / "Pool"
                plain.append(index + 1)  # a typed value, or empty (a failed restore left it blank)
            elif has_id and not is_header and _stale_id_letter(cell):
                stale.append(index + 1)
        if stale:
            issues.append(
                DoctorIssue(
                    "pool-cell-stale-id-column",
                    f"{tab!r}: {len(stale)} Pool cell(s) look up EdgeRaw's Id in a column where it no "
                    f"longer is (first at {pool_col}{stale[0]}); an EdgeRaw column moved. "
                    "`dfs setup add-pool-control` (Player Pool), `dfs setup build-views` (Board) or "
                    "`dfs sync` (Edge Finder) rewrites them.",
                )
            )
        if plain:
            first = f"{pool_col}{plain[0]}"
            issues.append(
                DoctorIssue(
                    "pool-cell-plain-value",
                    f"{tab!r}: {len(plain)} Pool cell(s) are empty or hold a typed value instead of the "
                    f"formula (first at {first}) -- the Apps Script did not put it back (is it pasted and "
                    "current? see docs/APPS_SCRIPT.md); `dfs sync` or `dfs setup build-views` rewrites them.",
                )
            )
    return issues


_POOL_MATCH = re.compile(r"MATCH\(\$[A-Z]+\d+,[^,]*!\$([A-Z]+):\$([A-Z]+),0\)")


def _check_native_lookups_current(
    client: DoctorClient, cfg: Config, tab_titles: set[str]
) -> list[DoctorIssue]:
    """Plan N: Player Pool's and Lineups' native lookups bake EdgeRaw's Name / NameKey letters; when an
    EdgeRaw column moves, the baked letter goes stale and a player whose typed name needs NameKey reads
    #N/A (Joe Milton, Week 9). Every native cell must be the formula the code writes today."""
    from dfs.sheet_native_links import native_lookup_tabs, stale_native_cells

    issues = []
    for tab, blocks, header_row in native_lookup_tabs(cfg):
        if tab not in tab_titles:
            continue
        stale = stale_native_cells(client, tab, blocks, header_row=header_row)
        if stale:
            issues.append(
                DoctorIssue(
                    "native-lookup-stale",
                    f"{tab!r}: {len(stale)} native lookup cell(s) are not the current formula (first at "
                    f"{stale[0]}): an EdgeRaw column moved under a baked Name / NameKey letter. "
                    "`dfs setup native-lookups` rewrites them (a plain `dfs sync` does too).",
                )
            )
    return issues


_LOOKUP_TARGET = re.compile(r"(PlayerPoolRaw|EdgeRaw)!\$A:\$([A-Z]+),(\d+),(?:false|FALSE|0)")


def _check_lookup_targets(
    client: DoctorClient, cfg: Config, tab_titles: set[str], headers_by_tab: dict[str, list[str]]
) -> list[DoctorIssue]:
    """The VLOOKUP index is a bare integer Google never shifts, so each lookup on Player Pool and Lineups is
    checked against the SHEET's real header (not the code's column order, which can know a column the sheet
    lacks: Week 14, 2026-12-09, read PlayerPoolRaw one column to the right): the column the index lands on
    must carry the lookup's own header, and the range must end at that column."""
    from dfs.sheet_native_links import native_lookup_tabs

    issues = []
    for tab, blocks, _header_row in native_lookup_tabs(cfg):
        header = headers_by_tab.get(tab)
        if tab not in tab_titles or not header or not blocks:
            continue
        row = blocks[0][0]
        cells = client.read_formula(tab, f"A{row}:{column_letter(len(header) - 1)}{row}")
        first = cells[0] if cells else []
        bad = []
        for i, formula in enumerate(first[: len(header)]):
            found = _LOOKUP_TARGET.findall(str(formula))
            if not found:
                continue
            source, letter, index = found[-1]  # the outermost VLOOKUP is the last one in the text
            target = headers_by_tab.get(source)
            if not target:
                continue  # that tab is missing: _check_tabs_exist says so
            n = int(index)
            if n > len(target) or target[n - 1] != header[i] or letter != column_letter(n - 1):
                landed = target[n - 1] if n <= len(target) else "past the end"
                bad.append(
                    f"{header[i]} ({column_letter(i)}{row}) reads {source} column {n}, which is {landed!r}"
                )
        if bad:
            issues.append(
                DoctorIssue(
                    "lookup-target-wrong",
                    f"{tab!r}: {len(bad)} lookup(s) read the wrong column of the sheet's own header: "
                    + "; ".join(bad[:4])
                    + ". `dfs setup native-lookups --all` rewrites the PlayerPoolRaw ones from the sheet's "
                    "header; a sync rewrites the EdgeRaw ones.",
                )
            )
    return issues


def _stale_id_letter(formula: str) -> bool:
    """True when a Pool cell's formula finds the player on EdgeRaw by an `Id` column that is no longer where
    EdgeRaw's `Id` is (`derived.edge_sheet_letter("Id")`): the letter is baked into the formula when it is
    written, so an EdgeRaw column inserted ahead of `Id` leaves it reading the wrong column, and every pooled
    player's state silently goes blank (found live 2026-10-13 after `EspnPts`/`PropPts` were added)."""
    found = _POOL_MATCH.search(formula)
    return bool(found) and not (found.group(1) == found.group(2) == edge_sheet_letter("Id"))


def run_doctor(
    client: DoctorClient, cfg: Config, *, title: str, check_title: bool = True
) -> list[DoctorIssue]:
    """Every check below only reads. Order matters for readability, not
    correctness -- later checks on a tab that's missing entirely are
    skipped rather than raising, since `_check_tabs_exist` already reports
    that failure once.

    `title` is the connected sheet's own title (`SheetsClient.describe()`'s
    first element) -- the caller already fetches it to print "Checking:
    <title>" before calling this, so it's threaded through as a plain
    argument rather than pulled a second time via a `describe()` method
    on `DoctorClient`'s own narrow interface.

    `check_title=False` skips `_check_sheet_title` -- for exactly one
    caller, `dfs week new`'s own pre-flight doctor call, which runs
    BEFORE it has renamed the fresh copy (Week 3 follow-ups, Item 1):
    the copy's current title (`Copy of Template`, or whatever Drive's
    "make a copy" dialog left it as) is expected to not parse yet at
    that point, and `week new` validates/resolves the title itself via
    `week.parse_week_from_title` directly, with its own ask-on-conflict
    logic, rather than treating that as a doctor failure. Every other
    caller (plain `dfs doctor`) leaves this at the default and gets the
    real check."""
    tabs = client.list_tabs()
    tab_titles = {t.title for t in tabs}
    headers_by_tab = {t.title: t.header for t in tabs}

    # list_tabs()/TabInfo.header always reads row 1 -- true for every tab
    # except Player Pool, whose real header moved from row 1 to
    # PLAYER_POOL_HEADER_ROW when A3's add-a-player control row was
    # inserted above it. Without this override, _check_linked_edge_columns
    # would read that control row as Player Pool's "header" and report
    # every one of LINKED_EDGE_COLUMNS missing. Lineups needed the same
    # override for as long as the pool deck sat above ITS header too --
    # removed along with the deck itself; Lineups' header is back at row 1,
    # matching list_tabs()'s own default the same as every other tab.
    player_pool_tab = cfg.lineups.player_pool_tab
    if player_pool_tab in tab_titles:
        raw = client.read_range(player_pool_tab, f"A{PLAYER_POOL_HEADER_ROW}:{PLAYER_POOL_HEADER_ROW}")
        headers_by_tab[player_pool_tab] = raw[0] if raw else []

    issues: list[DoctorIssue] = []
    if check_title:
        issues += _check_sheet_title(title)
    issues += _check_tabs_exist(cfg, tab_titles)
    issues += _check_time_zone(client)
    issues += _check_instructions_drift(client, tab_titles)
    issues += _check_pool_control_row(client, cfg, tab_titles, headers_by_tab)
    issues += _check_edge_header(cfg, tab_titles, headers_by_tab)
    issues += _check_linked_edge_columns(cfg, tab_titles, headers_by_tab)
    issues += _check_lineups_header_repeats(client, cfg, tab_titles)
    issues += _check_lineup_scoreboard(client, cfg, tab_titles, headers_by_tab)
    issues += _check_lineup_markers_are_typeable(client, cfg, tab_titles, headers_by_tab)
    issues += _check_suggested_layout(client, tab_titles)
    issues += _check_suggested_typed_cells(client, tab_titles)
    issues += _check_dk_upload_header(cfg, tab_titles, headers_by_tab)
    issues += _check_dk_upload_layout(cfg, tab_titles, headers_by_tab)
    issues += _check_dk_upload_lineup_column(client, cfg, tab_titles, headers_by_tab)
    issues += _check_bankroll_headers(client, cfg, tab_titles)
    issues += _check_stakes_block(client, cfg, tab_titles)
    issues += _check_other_sports(client, cfg, tab_titles, headers_by_tab)
    issues += _check_literal_lookups(client, tab_titles, headers_by_tab)
    issues += _check_retired_tabs(tab_titles)
    issues += _check_stacks_tab(tab_titles)
    issues += _check_lineup_count_cell(client, cfg, tab_titles)
    issues += _check_formula_ranges(client, cfg, headers_by_tab)
    issues += _check_week_labels(client, cfg, tab_titles)
    issues += _check_pool_blocks(client, cfg, tab_titles, headers_by_tab)
    issues += _check_empty_guards(client, cfg, tab_titles)
    issues += _check_pct_helpers(client, cfg, tab_titles, headers_by_tab)
    issues += _check_scales(client, cfg, tab_titles, headers_by_tab)
    issues += _check_pool_cells_hold_the_formula(client, cfg, tab_titles, headers_by_tab)
    issues += _check_native_lookups_current(client, cfg, tab_titles)
    issues += _check_lookup_targets(client, cfg, tab_titles, headers_by_tab)
    issues += _check_column_visibility(client, cfg, tab_titles, headers_by_tab)
    return issues
