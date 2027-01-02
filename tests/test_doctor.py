import json
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from dfs import derived, doctor
from dfs import sheet_dk_upload as dku
from dfs import sheet_literal_lookups as sll
from dfs.config import Config
from dfs.derived import ALL_PCT_COLUMNS, EDGE_COLUMNS, EDGE_SHEET_ORDER
from dfs.doctor import _check_scales, run_doctor
from dfs.lineups import DK_UPLOAD_HEADER, DK_UPLOAD_SHEET_HEADER
from dfs.sheet_columns import (
    INTERNAL,
    LINEUPS_COLUMN_ORDER,
    PLAYER_POOL_RAW_COLUMN_ORDER,
)
from dfs.sheet_formula_ranges import DKSALCLEAN_TAB, RESULTS_FORMULA_HEADERS, formula_ranges
from dfs.sheet_instructions import INSTRUCTIONS_LAST_ROW, INSTRUCTIONS_TAB, render_instructions_grid
from dfs.sheet_lineup_keys import LINEUP_KEY_HEADER
from dfs.sheet_lineup_sim import labels, sim_slots, stale_slots
from dfs.sheet_links import BUILD_LINKED_EDGE_COLUMNS, LINKED_EDGE_COLUMNS, PLAYER_POOL_RAW_TAB
from dfs.sheet_season_view import HEADER as SEASON_HEADER
from dfs.sheet_stakes import STAKES_FIRST_COLUMN, STAKES_TITLE
from dfs.sheet_style import (
    EDGE_HIDDEN_HELPERS,
    EDGE_ROWS,
    INPUT_BG,
    POOL_RAW_ROWS,
    edge_group_spans,
    stored_anchor_rows,
)
from dfs.sheet_views import EXPOSURE_TAB, LINEUP_COUNT_CELL, lineups_built_formula
from dfs.sheets import column_letter
from dfs.sources.edge import POOL_HEADER
from dfs.weekly_reset import LINEUPS_NAME_BLOCKS, PLAYER_POOL_HEADER_ROW


def column_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


@dataclass
class _FakeTab:
    title: str
    header: list[str]


class FakeDoctorClient:
    """Fakes the SheetsClient methods doctor.py calls -- list_tabs() for tab
    existence + header rows, read_range() for the row-specific checks
    (Lineups header repeats, Bankroll header rows, Exposure's lineup-count
    cell)."""

    def __init__(
        self,
        tabs: dict[str, list[str]],
        rows: dict[tuple[str, str], list[list[str]]] | None = None,
        formulas: dict[tuple[str, str], list[list[str]]] | None = None,
        hidden_names: dict[str, set[str]] | None = None,
        groups: dict[str, list[tuple[int, int, bool]]] | None = None,
    ):
        self._tabs = tabs
        self._rows = rows or {}
        self._formulas = {
            (EXPOSURE_TAB, f"{LINEUP_COUNT_CELL}:{LINEUP_COUNT_CELL}"): [[lineups_built_formula("Lineups")]],
            **(formulas or {}),
        }
        self._hidden_names = hidden_names or {}
        self._groups = groups or {}
        self.zone = "America/New_York"
        self.no_dropdown: set[tuple[str, str]] = set()

    def time_zone(self) -> str:
        return self.zone

    def get_column_widths(self, tab_name: str, last_col_a1: str) -> list[dict]:
        """Default: a healthy layout -- exactly the tab's helper columns hidden (by header name), plus the
        columns inside its collapsed groups. A test that wants a fault passes its own `hidden_names` /
        `groups`."""
        header = self._tabs[tab_name]
        if tab_name in self._hidden_names:
            hidden = self._hidden_names[tab_name]
        else:
            hidden = set(EDGE_HIDDEN_HELPERS if tab_name == "EdgeRaw" else INTERNAL)
            if tab_name == "Lineups":
                hidden.add(LINEUP_KEY_HEADER)
        in_group = {
            i for a, b, collapsed in self.get_column_groups(tab_name) if collapsed for i in range(a, b + 1)
        }
        return [{"hiddenByUser": name in hidden or i in in_group} for i, name in enumerate(header)]

    def get_column_groups(self, tab_name: str) -> list[tuple[int, int, bool]]:
        if tab_name in self._groups:
            return self._groups[tab_name]
        return [(a, b, True) for a, b in edge_group_spans()] if tab_name == "EdgeRaw" else []

    def list_tabs(self):
        tabs = [_FakeTab(title=title, header=header) for title, header in self._tabs.items()]
        return [*tabs, _FakeTab(title="Scales", header=self.scaled_tabs)] if self.scaled_tabs else tabs

    # A healthy `Scales` tab unless a test empties it.
    scaled_tabs = ["EdgeRaw", "Value", "PlayerPoolRaw", "Value"]

    def read_range(self, tab_name: str, a1_range: str) -> list[list[str]]:
        if tab_name == "Scales":
            return [self.scaled_tabs]
        if (tab_name, a1_range) not in self._rows and (tab_name, a1_range) == ("Player Pool", "A1:1"):
            return [
                ["Cash", "Add a player: type a name"]
            ]  # a healthy control row unless a test says otherwise
        if (
            (tab_name, a1_range) not in self._rows
            and tab_name in ("Results", "Season")
            and a1_range.startswith("A2:A")
        ):
            return [[str(w)] for w in range(1, 19)]  # weeks 1-18 labelled unless a test says otherwise
        return self._rows.get((tab_name, a1_range), [])

    gradients: list[list[str]] | None = None  # a test sets this to give the tabs colour scales to read

    def gradient_anchors(self, tab_name: str):
        return self.gradients

    def has_data_validation(self, tab_name: str, a1_cell: str) -> bool:
        return (tab_name, a1_cell) not in self.no_dropdown

    protection: dict[str, list[dict]] | None = None  # a test sets this to give a tab a protection to read

    def read_protection(self, tab_name: str):
        return None if self.protection is None else self.protection.get(tab_name, [])

    def row_count(self, tab_name: str) -> int:
        return 30

    def read_formula(self, tab_name: str, a1_range: str) -> list[list[str]]:
        """Default: a healthy grid (row N's every cell is `=X{N}`), so existing tests see
        no formula-range findings; a test that wants a gap passes its own grid."""
        if (tab_name, a1_range) in self._formulas:
            return self._formulas[(tab_name, a1_range)]
        if tab_name == "Scales":
            tab, last = ("EdgeRaw", EDGE_ROWS) if a1_range[0] == "A" else ("PlayerPoolRaw", POOL_RAW_ROWS)
            return stored_anchor_rows(tab, self._tabs[tab], last)
        m = re.fullmatch(r"([A-Z]+)(\d+):([A-Z]+)(\d+)", a1_range)
        first, last = int(m.group(2)), int(m.group(4))
        width = column_index(m.group(3)) + 1
        grid = [[f"=X{r}"] * width for r in range(first, last + 1)]
        header = self._tabs.get(tab_name, [])
        for lu in sll.lookups_for(tab_name):  # a healthy sheet holds the hand-built lookups by header
            if lu.first_row == first and lu.header in header and header.index(lu.header) < width:
                grid[0][header.index(lu.header)] = lu.formula_at(first)
        return grid


def _shift_edge_refs(rows: list[list[str]], first_letter: str, by: int) -> list[list[str]]:
    """The card as Sheets leaves it when EdgeRaw grows under it: every EdgeRaw reference at or past
    `first_letter` moves `by` columns right."""
    from dfs.sheets import column_index, column_letter

    start = column_index(first_letter)

    def move(m: re.Match) -> str:
        letter = m.group(1)
        new = column_letter(column_index(letter) + by) if column_index(letter) >= start else letter
        return f"EdgeRaw!${new}$2:${new}"

    return [[re.sub(r"EdgeRaw!\$([A-Z]+)\$2:\$[A-Z]+", move, str(c)) for c in row] for row in rows]


def _base_config(**overrides) -> Config:
    data = {
        "google_sheets": {
            "sheet_id": "abc",
            "credentials_file": "creds.json",
            "tab_mappings": {"edge": "EdgeRaw"},
        },
        "lineups": {
            "upload_tab": "DK Upload",
            "builder_tab": "Lineups",
            "player_pool_tab": "Player Pool",
        },
        "bankroll": {"tab": "Bankroll"},
    }
    data.update(overrides)
    return Config.model_validate(data)


_ALL_GOOD_TABS = {
    "EdgeRaw": [POOL_HEADER, *EDGE_SHEET_ORDER],
    "DK Upload": list(DK_UPLOAD_SHEET_HEADER),
    "Lineups": list(LINEUPS_COLUMN_ORDER),
    "Player Pool": [
        *("Pool", "Name", "Pos.", "Team", "Opp.", "DK Sal"),
        *BUILD_LINKED_EDGE_COLUMNS,
        *("Ceil", "Used"),
    ],
    PLAYER_POOL_RAW_TAB: [
        "Name",
        "Pos.",
        *LINKED_EDGE_COLUMNS,
        *(lu.header for lu in sll.PLAYER_POOL_RAW_LOOKUPS),
    ],
    sll.ODDS_FINAL: list(sll.ODDS_FINAL_COLUMNS[:2]) + [lu.header for lu in sll.ODDS_FINAL_LOOKUPS],
    "Bankroll": [],
    "Results": [
        "Week",
        "Cash Pts",
        "Cash Line",
        RESULTS_FORMULA_HEADERS[0],
        "H2H Entered",
        "H2H Win",
        RESULTS_FORMULA_HEADERS[1],
    ],
    "Season": list(SEASON_HEADER),
    DKSALCLEAN_TAB: ["Position", "Team", "ID", "Name", "Salary", "Team", "OPP"],
    "NameAlias": [],
    "Edge Finder": [],
    "Suggested": [],
    "Contests": [],
    "Stacks": [],
    EXPOSURE_TAB: [],
}

# Lineups' header sits at row 1 (the pool deck that used to sit above it,
# shifting it to row 11, was removed entirely -- Phase 5, 2026-09-16). No
# override is needed any more for list_tabs()'s own header read; the
# per-row column-A check below (_check_lineups_header_repeats) still needs
# every LINEUPS_NAME_BLOCKS row spelled out, including row 1 itself.
_LINEUPS_HEADER_ROWS = [start - 1 for start, _ in LINEUPS_NAME_BLOCKS]
_LINEUPS_HEADER_LAST_ROW = max(_LINEUPS_HEADER_ROWS)


def _good_lineups_rows() -> list[list[str]]:
    rows = [[""] for _ in range(_LINEUPS_HEADER_LAST_ROW)]
    for row_num in _LINEUPS_HEADER_ROWS:
        rows[row_num - 1] = ["Name"]
    return rows


_PLAYER_POOL_HEADER_RANGE = f"A{PLAYER_POOL_HEADER_ROW}:{PLAYER_POOL_HEADER_ROW}"


def _scoreboard_read(header: list[str], *, stale: str | None = None, label_rows=None):
    """The (range, grid) `_check_lineup_scoreboard` reads: every Remaining row's cells from the first
    scoreboard (or retired) column to the last, with the four labels (`stale` in the first retired column)."""
    slots = sim_slots(header)
    retired = stale_slots(header)
    lo, hi = min([*slots, *retired]), max([*slots, *retired])
    first, last = LINEUPS_NAME_BLOCKS[0][1] + 2, LINEUPS_NAME_BLOCKS[-1][1] + 2
    grid = [[""] * (hi - lo + 1) for _ in range(first, last + 1)]
    for _start, end in LINEUPS_NAME_BLOCKS:
        if label_rows is not None and end + 2 not in label_rows:
            continue
        for i, text in zip(slots, labels(), strict=True):
            grid[end + 2 - first][i - lo] = text
        if stale and retired:
            grid[end + 2 - first][retired[0] - lo] = stale
    return (f"{column_letter(lo)}{first}:{column_letter(hi)}{last}"), grid


def _lineups_rows(player_pool_header: list[str] | None = None) -> dict[tuple[str, str], list[list[str]]]:
    # run_doctor re-reads Player Pool's header from PLAYER_POOL_HEADER_ROW
    # (A3: row 1 became the add-a-player control) -- defaults to
    # _ALL_GOOD_TABS' own Player Pool header so every existing call site
    # keeps working without having to know about this override; a test
    # that deliberately varies Player Pool's header passes its own.
    rows = {("Lineups", f"A1:A{_LINEUPS_HEADER_LAST_ROW}"): _good_lineups_rows()}
    rows[("Player Pool", _PLAYER_POOL_HEADER_RANGE)] = [
        player_pool_header if player_pool_header is not None else _ALL_GOOD_TABS["Player Pool"]
    ]
    # Exposure!H1, the lineup-count cell _check_lineup_count_cell reads --
    # default to a valid in-range value so every existing call site stays
    # "all good" without knowing about this check; a test that
    # deliberately wants a bad H1 overrides this entry itself.
    rows[(EXPOSURE_TAB, LINEUP_COUNT_CELL)] = [["6"]]
    rng, grid = _scoreboard_read(_ALL_GOOD_TABS["Lineups"])
    rows[("Lineups", rng)] = grid
    # The Bankroll tab's STAKES block title, which _check_stakes_block reads: present by default.
    rows[("Bankroll", f"{STAKES_FIRST_COLUMN}1:{STAKES_FIRST_COLUMN}1")] = [[STAKES_TITLE]]
    return rows


def _instructions_grid_rows() -> list[list[str]]:
    """The exact [[A, B], ...] shape client.read_range would return for
    an Instructions tab generated by sheet_instructions.py (one entry per
    ACTUAL sheet row, 1..INSTRUCTIONS_LAST_ROW, including the untouched
    divider row -- a real read_range doesn't skip rows the way iterating
    render_instructions_grid()'s own dict would), straight from
    render_instructions_grid so this can never drift from the real
    generator's own idea of "correct"."""
    grid = render_instructions_grid()
    return [list(grid.get(row, ("", ""))) for row in range(1, INSTRUCTIONS_LAST_ROW + 1)]


def test_run_doctor_reports_no_drift_on_a_freshly_generated_instructions_tab():
    tabs = {**_ALL_GOOD_TABS, INSTRUCTIONS_TAB: []}
    rows = _lineups_rows()
    rows[(INSTRUCTIONS_TAB, f"A1:B{INSTRUCTIONS_LAST_ROW}")] = _instructions_grid_rows()
    client = FakeDoctorClient(tabs=tabs, rows=rows)

    issues = run_doctor(client, cfg=_base_config(), title="Week 1")
    assert not any(i.check == "instructions-drift" for i in issues)


def test_run_doctor_flags_instructions_drift_after_one_cell_is_hand_edited():
    # Week 3 follow-ups, Item 2: the whole point -- a hand edit (or a
    # generator change nobody re-ran against the sheet) must not go
    # unnoticed the way the original hand-typed tab did.
    tabs = {**_ALL_GOOD_TABS, INSTRUCTIONS_TAB: []}
    grid_rows = _instructions_grid_rows()
    grid_rows[7][1] = "Someone edited this by hand"  # row 8 ("Board")'s body
    rows = _lineups_rows()
    rows[(INSTRUCTIONS_TAB, f"A1:B{INSTRUCTIONS_LAST_ROW}")] = grid_rows
    client = FakeDoctorClient(tabs=tabs, rows=rows)

    issues = run_doctor(client, cfg=_base_config(), title="Week 1")
    drift_issues = [i for i in issues if i.check == "instructions-drift"]
    assert len(drift_issues) == 1
    assert "8" in drift_issues[0].detail


def test_run_doctor_skips_instructions_drift_when_the_tab_is_absent():
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=_lineups_rows())
    issues = run_doctor(client, cfg=_base_config(), title="Week 1")
    assert not any(i.check == "instructions-drift" for i in issues)


def test_run_doctor_reports_nothing_wrong_on_a_correct_sheet():
    cfg = _base_config()
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=_lineups_rows())
    assert run_doctor(client, cfg, title="Week 1") == []


def test_run_doctor_flags_a_title_that_does_not_parse_as_week_n():
    # Week 3 follow-ups, Item 1: catches Week4/Copy of Template/etc. at
    # doctor time, not at Tuesday's week close (Fix 1).
    cfg = _base_config()
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=_lineups_rows())

    issues = run_doctor(client, cfg, title="Copy of Template")
    assert any(i.check == "sheet-title" for i in issues)


def test_run_doctor_exempts_the_templates_own_title():
    cfg = _base_config()
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=_lineups_rows())

    issues = run_doctor(client, cfg, title="Template")
    assert not any(i.check == "sheet-title" for i in issues)


def test_run_doctor_skips_the_title_check_when_asked():
    # dfs week new's own pre-flight call: the fresh copy isn't renamed
    # yet, so a not-yet-"Week N" title must not be a doctor failure there.
    cfg = _base_config()
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=_lineups_rows())

    issues = run_doctor(client, cfg, title="Copy of Template", check_title=False)
    assert not any(i.check == "sheet-title" for i in issues)


def test_run_doctor_flags_missing_tab():
    tabs = dict(_ALL_GOOD_TABS)
    del tabs["Bankroll"]
    cfg = _base_config()
    client = FakeDoctorClient(tabs=tabs, rows=_lineups_rows())

    issues = run_doctor(client, cfg, title="Week 1")
    assert any(i.check == "tab-exists" and "Bankroll" in i.detail for i in issues)


def test_run_doctor_flags_edgeraw_header_mismatch():
    tabs = dict(_ALL_GOOD_TABS)
    tabs["EdgeRaw"] = [*EDGE_COLUMNS[:-1], "SomethingElse"]
    cfg = _base_config()
    client = FakeDoctorClient(tabs=tabs, rows=_lineups_rows())

    issues = run_doctor(client, cfg, title="Week 1")
    assert any(i.check == "edgeraw-header" for i in issues)


def test_run_doctor_passes_when_edgeraw_pool_column_is_correct():
    tabs = dict(_ALL_GOOD_TABS)
    tabs["EdgeRaw"] = [POOL_HEADER, *EDGE_SHEET_ORDER]
    cfg = _base_config()
    client = FakeDoctorClient(tabs=tabs, rows=_lineups_rows())

    assert run_doctor(client, cfg, title="Week 1") == []


def test_run_doctor_passes_an_edgeraw_header_ending_with_the_one_place_columns_and_fails_one_without():
    # 2026-10-22 (the regroup): the ownership shadow, the sources and the sixteen per-player columns sit in
    # labelled groups after the spine, and the hidden helpers are last again; value plays (2026-12-08)
    # appended `vs Price` after them, so nothing before it moved.
    assert EDGE_SHEET_ORDER[-2:] == ["NameKey", derived.VS_PRICE]
    assert set(derived.ONE_PLACE_COLUMNS) <= set(EDGE_SHEET_ORDER)
    assert EDGE_SHEET_ORDER[EDGE_SHEET_ORDER.index("OWN") + 1 :][:3] == ["GppOwn", "CashOwn", "OurOwn"]
    cfg = _base_config()
    good = dict(_ALL_GOOD_TABS)
    good["EdgeRaw"] = [POOL_HEADER, *EDGE_SHEET_ORDER]
    assert run_doctor(FakeDoctorClient(tabs=good, rows=_lineups_rows()), cfg, title="Week 1") == []
    old = dict(_ALL_GOOD_TABS)
    old["EdgeRaw"] = [  # a sheet from before the one-place columns
        POOL_HEADER,
        *[c for c in EDGE_SHEET_ORDER if c not in derived.ONE_PLACE_COLUMNS],
    ]
    issues = run_doctor(FakeDoctorClient(tabs=old, rows=_lineups_rows()), cfg, title="Week 1")
    assert any(i.check == "edgeraw-header" for i in issues)


def test_run_doctor_flags_a_wrong_label_in_edgeraw_pool_column():
    tabs = dict(_ALL_GOOD_TABS)
    tabs["EdgeRaw"] = ["SomethingElse", *EDGE_COLUMNS]
    cfg = _base_config()
    client = FakeDoctorClient(tabs=tabs, rows=_lineups_rows())

    issues = run_doctor(client, cfg, title="Week 1")
    assert any(i.check == "edgeraw-header" for i in issues)


def test_run_doctor_flags_edgeraw_still_on_the_old_pool_appended_at_the_end_layout():
    # Pool used to be appended after EDGE_COLUMNS, not prepended before it
    # -- a sheet still in that old shape must fail loudly, not be silently
    # tolerated as "close enough".
    tabs = dict(_ALL_GOOD_TABS)
    tabs["EdgeRaw"] = [*EDGE_COLUMNS, POOL_HEADER]
    cfg = _base_config()
    client = FakeDoctorClient(tabs=tabs, rows=_lineups_rows())

    issues = run_doctor(client, cfg, title="Week 1")
    assert any(i.check == "edgeraw-header" for i in issues)


def test_run_doctor_flags_missing_linked_edge_columns():
    tabs = dict(_ALL_GOOD_TABS)
    tabs["Lineups"] = ["Name", "Pos."]  # never linked
    cfg = _base_config()
    client = FakeDoctorClient(tabs=tabs, rows=_lineups_rows())

    issues = run_doctor(client, cfg, title="Week 1")
    assert any(i.check == "linked-edge-columns" and "'Lineups'" in i.detail for i in issues)


def test_run_doctor_flags_duplicated_linked_edge_columns():
    # The exact bug class the idempotency-guard fix targets: two copies of
    # LINKED_EDGE_COLUMNS in the same header.
    tabs = dict(_ALL_GOOD_TABS)
    tabs["Player Pool"] = ["Name", *LINKED_EDGE_COLUMNS, "Venue", "Ceil", *LINKED_EDGE_COLUMNS]
    cfg = _base_config()
    client = FakeDoctorClient(tabs=tabs, rows=_lineups_rows(player_pool_header=tabs["Player Pool"]))

    issues = run_doctor(client, cfg, title="Week 1")
    assert any(
        i.check == "linked-edge-columns" and "'Player Pool'" in i.detail and "2 times" in i.detail
        for i in issues
    )


def test_run_doctor_flags_lineups_header_repeats_drift():
    cfg = _base_config()
    bad_rows = _good_lineups_rows()
    bad_rows[_LINEUPS_HEADER_ROWS[1] - 1] = ["Aaron Rodgers"]  # a stale pick sitting where a header should be
    rows = _lineups_rows()
    rows[("Lineups", f"A1:A{_LINEUPS_HEADER_LAST_ROW}")] = bad_rows
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=rows)

    issues = run_doctor(client, cfg, title="Week 1")
    assert any(i.check == "lineups-header-repeats" for i in issues)


def test_run_doctor_flags_a_scoreboard_label_that_is_missing_stale_or_whose_columns_are_split():
    cfg = _base_config()
    header = _ALL_GOOD_TABS["Lineups"]
    # healthy: nothing reported
    assert not [
        i
        for i in run_doctor(FakeDoctorClient(_ALL_GOOD_TABS, _lineups_rows()), cfg, title="Week 1")
        if i.check == "lineups-scoreboard"
    ]
    # one lineup's Remaining row has lost its labels (and one still carries an old `Typical` where AggPts is)
    for kwargs in ({"label_rows": {12}}, {"stale": "Typical"}):
        rows = _lineups_rows()
        rng, grid = _scoreboard_read(header, **kwargs)
        rows[("Lineups", rng)] = grid
        found = [
            i
            for i in run_doctor(FakeDoctorClient(_ALL_GOOD_TABS, rows), cfg, title="Week 1")
            if i.check == "lineups-scoreboard"
        ]
        assert len(found) == 1 and "dfs setup polish" in found[0].detail
    # neither the four columns nor the older four are all there: the scoreboard has no home
    split = [h for h in header if h not in ("Avail", "Val")]
    tabs = {**_ALL_GOOD_TABS, "Lineups": split}
    found = [
        i
        for i in run_doctor(FakeDoctorClient(tabs, _lineups_rows()), cfg, title="Week 1")
        if i.check == "lineups-scoreboard"
    ]
    assert len(found) == 1 and "does not have each of" in found[0].detail


def _whole_sheet_protection(*unprotected):
    """What `SheetsClient.read_protection` returns for a warning-only whole-tab protection."""
    return [{"whole_sheet": True, "warning_only": True, "unprotected": list(unprotected)}]


def test_run_doctor_flags_a_cash_gpp_marker_that_is_behind_the_lineups_protection():
    """Sam, 2026-10-17: the marker is set on every lineup, so it must be exempt like the Name cells."""
    from dfs.sheet_protection import lineups_unprotected_ranges
    from dfs.weekly_reset import LINEUPS_NAME_BLOCKS

    cfg = _base_config()

    def found(protection):
        client = FakeDoctorClient(_ALL_GOOD_TABS, _lineups_rows())
        client.protection = protection
        return [i for i in run_doctor(client, cfg, title="Week 1") if i.check == "lineups-marker-protected"]

    names_only = [(start - 1, end, 0, 1) for start, end in LINEUPS_NAME_BLOCKS]
    with_markers = [*names_only, *[(end, end + 1, 0, 1) for _s, end in LINEUPS_NAME_BLOCKS]]
    assert not found(None)  # a client that cannot read protection says nothing
    assert not found({"Lineups": []})  # nothing protected: nothing warns
    assert not found({"Lineups": _whole_sheet_protection(*with_markers)})  # healthy
    bad = found({"Lineups": _whole_sheet_protection(*names_only)})  # the marker still warns
    assert len(bad) == 1 and "dfs setup protect" in bad[0].detail
    first_marker = f"A{LINEUPS_NAME_BLOCKS[0][1] + 1}"
    assert first_marker in bad[0].detail
    one_missing = found({"Lineups": _whole_sheet_protection(*with_markers[:-1])})  # the last marker is not
    assert len(one_missing) == 1 and f"A{LINEUPS_NAME_BLOCKS[-1][1] + 1}" in one_missing[0].detail
    assert first_marker not in one_missing[0].detail
    assert len(lineups_unprotected_ranges()) == 2 * len(LINEUPS_NAME_BLOCKS)


@pytest.mark.slow
def test_run_doctor_flags_the_suggested_lock_column_and_decision_cells_behind_the_protection():
    """The lock ticks and the decision cells (the Name column: rules box and typed names too) are typed
    cells."""
    cfg = _base_config()

    def found(protection):
        client = FakeDoctorClient(_ALL_GOOD_TABS, _lineups_rows())
        client.protection = protection
        return {i.check for i in run_doctor(client, cfg, title="Week 1") if i.check.startswith("suggested-")}

    lock_only = (None, None, 1, 2)  # whole-column carve-outs, 0-based half-open: B
    name_only = (None, None, 2, 3)  # C
    assert found(None) == set() and found({"Suggested": []}) == set()
    assert found({"Suggested": _whole_sheet_protection(lock_only, name_only)}) == set()  # healthy
    assert found({"Suggested": _whole_sheet_protection(name_only)}) == {"suggested-lock-protected"}
    assert found({"Suggested": _whole_sheet_protection(lock_only)}) == {"suggested-decision-protected"}
    both = found({"Suggested": _whole_sheet_protection()})
    assert both == {"suggested-lock-protected", "suggested-decision-protected"}
    client = FakeDoctorClient(_ALL_GOOD_TABS, _lineups_rows())
    client.protection = {"Suggested": _whole_sheet_protection()}
    details = [i.detail for i in run_doctor(client, cfg, title="Week 1") if i.check.startswith("suggested-")]
    assert all("dfs setup protect" in d for d in details)


def test_run_doctor_flags_lineups_header_wrong_at_row_one():
    # Row 1 is LINEUPS_NAME_BLOCKS' own first "header row" entry now that
    # the pool deck (which used to sit above it) is gone -- the same
    # header-repeats check catches a wrong row 1 as it would any other.
    cfg = _base_config()
    bad_rows = _good_lineups_rows()
    bad_rows[0] = ["Aaron Rodgers"]  # row 1 should read "Name"
    rows = _lineups_rows()
    rows[("Lineups", f"A1:A{_LINEUPS_HEADER_LAST_ROW}")] = bad_rows
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=rows)

    issues = run_doctor(client, cfg, title="Week 1")
    matches = [i for i in issues if i.check == "lineups-header-repeats"]
    assert any("1" in i.detail for i in matches)


def test_run_doctor_flags_blank_bankroll_header_row():
    cfg = _base_config(
        bankroll={
            "tab": "Bankroll",
            "cash": {"header_row": 16, "first_row": 17, "last_row": 59},
        }
    )
    rows = _lineups_rows()
    rows[("Bankroll", "A16:16")] = []
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=rows)

    issues = run_doctor(client, cfg, title="Week 1")
    assert any(i.check == "bankroll-header-row" and "cash" in i.detail for i in issues)


def test_run_doctor_flags_a_showdown_header_on_dk_upload():
    showdown = [
        "Entry ID",
        "Contest Name",
        "Contest ID",
        "Entry Fee",
        "CPT",
        "FLEX",
        "FLEX",
        "FLEX",
        "FLEX",
        "FLEX",
    ]
    tabs = {**_ALL_GOOD_TABS, "DK Upload": showdown}
    issues = run_doctor(FakeDoctorClient(tabs=tabs, rows=_lineups_rows()), _base_config(), title="Week 1")
    assert any(i.check == "dk-upload-header" and "CPT" in i.detail for i in issues)


def test_run_doctor_passes_the_classic_dk_upload_header():
    issues = run_doctor(
        FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=_lineups_rows()), _base_config(), title="Week 1"
    )
    assert not [i for i in issues if i.check == "dk-upload-header"]
    assert DK_UPLOAD_HEADER[4:] == ("QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "DST")


def test_run_doctor_passes_bankroll_header_row_when_present():
    cfg = _base_config(
        bankroll={
            "tab": "Bankroll",
            "cash": {"header_row": 16, "first_row": 17, "last_row": 59},
        }
    )
    rows = _lineups_rows()
    rows[("Bankroll", "A16:16")] = [["Entry name"]]
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=rows)

    issues = run_doctor(client, cfg, title="Week 1")
    assert not any(i.check == "bankroll-header-row" for i in issues)


def _count_cell_issues(*, formula=None, value="6"):
    rows = _lineups_rows()
    rows[(EXPOSURE_TAB, LINEUP_COUNT_CELL)] = [[value]]
    formulas = (
        {(EXPOSURE_TAB, f"{LINEUP_COUNT_CELL}:{LINEUP_COUNT_CELL}"): [[formula]]}
        if formula is not None
        else None
    )
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=rows, formulas=formulas)
    issues = run_doctor(client, _base_config(), title="Week 1")
    return [i for i in issues if i.check == "lineup-count-cell"]


def test_run_doctor_flags_a_typed_lineup_count_in_h1():
    # 2026-10-20: the typed divisor stayed at 6 through a 15-lineup week and Exposure read 150%.
    found = _count_cell_issues(formula="6")
    assert len(found) == 1 and "typed value" in found[0].detail and "dfs setup build-views" in found[0].detail


def test_run_doctor_flags_a_count_formula_missing_a_lineup_block():
    short = "=" + "+".join(['(COUNTIF(Lineups!$A$2:$A$10,"?*")>0)'] * (len(LINEUPS_NAME_BLOCKS) - 1))
    found = _count_cell_issues(formula=short)
    assert len(found) == 1 and f"expected {len(LINEUPS_NAME_BLOCKS)}" in found[0].detail


def test_run_doctor_flags_a_count_that_is_not_a_number_or_out_of_range():
    assert "not a number" in _count_cell_issues(value="")[0].detail
    over = _count_cell_issues(value=str(len(LINEUPS_NAME_BLOCKS) + 1))
    assert "expected 0.." in over[0].detail


def test_run_doctor_passes_a_counted_h1_including_zero_lineups():
    assert _count_cell_issues() == []
    assert _count_cell_issues(value="0") == []
    assert _count_cell_issues(value="15") == []


def test_run_doctor_skips_lineup_count_cell_when_exposure_tab_absent():
    tabs = dict(_ALL_GOOD_TABS)
    del tabs[EXPOSURE_TAB]
    cfg = _base_config()
    client = FakeDoctorClient(tabs=tabs, rows=_lineups_rows())

    issues = run_doctor(client, cfg, title="Week 1")
    assert not any(i.check == "lineup-count-cell" for i in issues)


def test_run_doctor_skips_dependent_checks_for_a_missing_tab():
    # A missing Lineups tab should report tab-exists once, not also crash
    # or double-report from the header-repeats check.
    tabs = dict(_ALL_GOOD_TABS)
    del tabs["Lineups"]
    cfg = _base_config()
    client = FakeDoctorClient(tabs=tabs)

    issues = run_doctor(client, cfg, title="Week 1")
    assert any(i.check == "tab-exists" and "Lineups" in i.detail for i in issues)
    assert not any(i.check == "lineups-header-repeats" for i in issues)


# --- Round 5 follow-up item 2: per-row formula ranges -------------------------------------


def _formula_check_client(formulas):
    return FakeDoctorClient(_ALL_GOOD_TABS, {**_lineups_rows()}, formulas=formulas)


def _range_for(tab: str):
    (spec,) = [s for s in formula_ranges(_base_config(), dict(_ALL_GOOD_TABS)) if s.tab == tab]
    return spec, f"A{spec.first_row}:{column_letter(max(spec.columns))}{spec.last_row}"


def _good_grid(spec):
    width = max(spec.columns) + 1
    return [[f"=X{r}"] * width for r in range(spec.first_row, spec.last_row + 1)]


def test_run_doctor_flags_a_results_formula_column_with_a_blank_row():
    spec, rng = _range_for("Results")
    grid = _good_grid(spec)
    h2h = [i for i, h in spec.columns.items() if h == RESULTS_FORMULA_HEADERS[1]][0]
    grid[5][h2h] = ""  # row 7
    issues = run_doctor(_formula_check_client({("Results", rng): grid}), _base_config(), title="Week 4")
    (issue,) = [i for i in issues if i.check == "formula-ranges"]
    assert "'Results'" in issue.detail and "row(s) 7 have no formula" in issue.detail


def test_run_doctor_flags_an_unguarded_h2h_percent_but_not_the_guarded_one():
    spec, rng = _range_for("Results")
    h2h = [i for i, h in spec.columns.items() if h == RESULTS_FORMULA_HEADERS[1]][0]
    grid = _good_grid(spec)
    for r in range(spec.first_row, spec.last_row + 1):
        grid[r - spec.first_row][h2h] = f'=IF(E{r}="","",IFERROR(F{r}/E{r},""))'
    clean = run_doctor(_formula_check_client({("Results", rng): grid}), _base_config(), title="Week 4")
    assert [i for i in clean if i.check == "formula-ranges"] == []
    grid[3][h2h] = "=F5/E5"  # row 5 lost its guard
    issues = run_doctor(_formula_check_client({("Results", rng): grid}), _base_config(), title="Week 4")
    (issue,) = [i for i in issues if i.check == "formula-ranges"]
    assert "row(s) 5 divide with no empty-state guard" in issue.detail


def test_run_doctor_flags_unguarded_divisions_on_bankroll_and_season_but_not_results_h2h_twice():
    cfg = _base_config()
    tab = "Bankroll"
    grid = [[f"=X{r}"] for r in range(1, 31)]
    grid[11] = ["=D12/B7"]  # Weekly Cash %: the classic empty-week #DIV/0!
    client = FakeDoctorClient(_ALL_GOOD_TABS, {**_lineups_rows()}, formulas={(tab, "A1:Z30"): grid})
    issues = [i for i in run_doctor(client, cfg, title="Week 4") if i.check == "empty-guards"]
    (issue,) = issues
    assert "'Bankroll' column A: row(s) 12" in issue.detail and "guard-empty-states" in issue.detail


def test_run_doctor_flags_dksalclean_rows_that_are_missing_or_read_another_row():
    spec, rng = _range_for(DKSALCLEAN_TAB)
    grid = _good_grid(spec)
    for r in range(746, 988):
        grid[r - spec.first_row][6] = ""  # OPP missing from 746 on
    for r in range(802, 988):
        grid[r - spec.first_row][0] = f"=DKSalRaw!A{r + 2083}"  # the old row-deletion artifact
    issues = run_doctor(_formula_check_client({(DKSALCLEAN_TAB, rng): grid}), _base_config(), title="Week 4")
    details = [i.detail for i in issues if i.check == "formula-ranges"]
    assert any("column G (OPP): row(s) 746-987 have no formula" in d for d in details)
    assert any(
        "column A (Position): row(s) 802-987 hold a formula pointing at another row" in d for d in details
    )


def test_run_doctor_does_not_flag_playerpoolraws_permuted_identity_columns():
    spec, rng = _range_for(PLAYER_POOL_RAW_TAB)
    grid = _good_grid(spec)
    grid[14][0] = "=DkSalClean!D17"  # row 16 reads DkSalClean row 17 -- deliberate
    issues = run_doctor(
        _formula_check_client({(PLAYER_POOL_RAW_TAB, rng): grid}), _base_config(), title="Week 4"
    )
    assert [i for i in issues if i.check == "formula-ranges"] == []


def test_run_doctor_flags_a_missing_dksalclean_tab():
    tabs = {k: v for k, v in _ALL_GOOD_TABS.items() if k != DKSALCLEAN_TAB}
    issues = run_doctor(FakeDoctorClient(tabs, {**_lineups_rows()}), _base_config(), title="Week 4")
    assert any(i.check == "tab-exists" and DKSALCLEAN_TAB in i.detail for i in issues)


# ---- pct-helpers: the colour steps read hidden within-position percentile columns -------------


def _edge_rows(*, with_helper_values: bool, n: int = 40) -> dict[tuple[str, str], list[list[str]]]:
    """EdgeRaw rows with `n` scored players; the ProjPts%ile column is filled or left blank."""
    header = _ALL_GOOD_TABS["EdgeRaw"]
    proj, pct = header.index("ProjPts"), header.index("ProjPts%ile")
    rows = []
    for i in range(n):
        row = [""] * len(header)
        row[proj] = f"{10 + i / 10:.1f}"
        row[pct] = f"{(i * 100) // n}" if with_helper_values else ""
        rows.append(row)
    # the check reads out to the furthest metric/helper column it needs
    furthest = max(
        header.index(c) for m, h in ALL_PCT_COLUMNS.items() if m in header and h in header for c in (m, h)
    )
    return {("EdgeRaw", f"A2:{column_letter(furthest)}30"): rows}


def _pct_issues(rows):
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows={**_lineups_rows(), **rows})
    return [i for i in run_doctor(client, _base_config(), title="Week 4") if i.check == "pct-helpers"]


def test_run_doctor_passes_when_the_percentile_helpers_are_filled():
    assert _pct_issues(_edge_rows(with_helper_values=True)) == []


def test_run_doctor_flags_a_blank_percentile_helper_next_to_real_metric_values():
    (issue,) = _pct_issues(_edge_rows(with_helper_values=False))
    assert "ProjPts%ile" in issue.detail and "no colour" in issue.detail


def test_run_doctor_ignores_the_percentile_helpers_on_a_tab_with_no_real_data_yet():
    # a fresh template/week: nothing synced, so a blank helper is expected, not a failure
    assert _pct_issues(_edge_rows(with_helper_values=False, n=3)) == []
    assert _pct_issues({}) == []


def test_run_doctor_flags_a_pool_cell_that_holds_a_value_instead_of_the_formula():
    """The Pool cell is a dropdown over a formula; a pick the script did not restore leaves a plain value."""
    from dfs.edge_finder_tab import ID_COL, POOL_COL

    cfg = _base_config()
    tabs = _ALL_GOOD_TABS
    last = 30
    rows = {(("Edge Finder"), f"{ID_COL}1:{ID_COL}{last}"): [["Id"], [""], ["1001"], ["1002"]]}
    formulas = {
        ("Edge Finder", f"{POOL_COL}1:{POOL_COL}{last}"): [
            ["Pool"],
            [""],
            ['=IF($O3="","")'],
            ["Cash"],
        ]
    }
    issues = run_doctor(
        FakeDoctorClient(tabs, rows={**_lineups_rows(), **rows}, formulas=formulas), cfg, title="Week 5"
    )
    plain = [i for i in issues if i.check == "pool-cell-plain-value"]
    assert len(plain) == 1 and "Edge Finder" in plain[0].detail and f"{POOL_COL}4" in plain[0].detail
    # a title in the Pool column has no Id beside it: not a player row, not flagged
    assert not [
        i
        for i in run_doctor(FakeDoctorClient(tabs, rows=_lineups_rows()), cfg, title="Week 5")
        if i.check == "pool-cell-plain-value"
    ]


def test_run_doctor_flags_a_player_rows_empty_pool_cell_as_a_failed_restore():
    """Edge Finder A741 (2026-10-09): the strict dropdown made the script's restore throw, which left the
    cell empty. An empty Pool cell beside a player's Id is as wrong as a typed value, and was not caught."""
    from dfs.edge_finder_tab import ID_COL, POOL_COL

    rows = {("Edge Finder", f"{ID_COL}1:{ID_COL}30"): [["Id"], [""], ["1001"], ["1002"]]}
    formulas = {("Edge Finder", f"{POOL_COL}1:{POOL_COL}30"): [["Pool"], [""], ['=IF($O3="","")'], [""]]}
    issues = run_doctor(
        FakeDoctorClient(_ALL_GOOD_TABS, rows={**_lineups_rows(), **rows}, formulas=formulas),
        _base_config(),
        title="Week 5",
    )
    (found,) = [i for i in issues if i.check == "pool-cell-plain-value"]
    assert f"{POOL_COL}4" in found.detail and "empty" in found.detail


# ---------------------------------------------------------------------------
# column visibility (slice 5 follow-up, 2026-10-09)
# ---------------------------------------------------------------------------


def _visibility_issues(**kw):
    cfg = _base_config()
    client = FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=_lineups_rows(), **kw)
    return [i for i in run_doctor(client, cfg, title="Week 1") if i.check == "column-visibility"]


def test_doctor_accepts_edgeraw_with_exactly_its_helpers_hidden_and_its_groups_in_place():
    assert _visibility_issues() == []


def test_doctor_flags_edgeraw_spine_columns_hidden_outside_any_group_by_name():
    helpers = set(EDGE_HIDDEN_HELPERS)
    issues = _visibility_issues(hidden_names={"EdgeRaw": helpers | {"Avail", "Flags", "Edge"}})
    assert len(issues) == 1
    for name in ("Avail", "Flags", "Edge"):
        assert name in issues[0].detail
    assert "Name" not in issues[0].detail


def test_doctor_flags_a_zone_label_that_is_hidden():
    header = _ALL_GOOD_TABS["EdgeRaw"]
    label = header[edge_group_spans()[1][0] - 1]  # the column just before the second group
    issues = _visibility_issues(hidden_names={"EdgeRaw": set(EDGE_HIDDEN_HELPERS) | {label}})
    assert len(issues) == 1 and label in issues[0].detail


def test_doctor_flags_a_helper_column_that_is_showing():
    issues = _visibility_issues(hidden_names={"EdgeRaw": set(EDGE_HIDDEN_HELPERS) - {"NameKey", "Id"}})
    assert len(issues) == 1 and "NameKey" in issues[0].detail and "Id" in issues[0].detail


def test_doctor_flags_edgeraw_groups_at_the_old_letters():
    stale = [(a - 3, b - 3, True) for a, b in edge_group_spans()]
    issues = _visibility_issues(groups={"EdgeRaw": stale})
    assert any("belong at" in i.detail for i in issues)


def test_a_lineups_helper_inside_an_open_fold_is_fine_but_one_outside_every_group_is_not():
    """December batch item 2: the Lineups / Player Pool fold puts the helpers in USAGE's group, so one shows
    while Sam has that group open. Outside every group, a showing helper is still reported."""
    header = _ALL_GOOD_TABS["Lineups"]
    key = header.index(LINEUP_KEY_HEADER)
    showing = {"Lineups": set(INTERNAL)}  # Player Key showing
    open_fold = {"Lineups": [(key, key, False)]}
    assert _visibility_issues(hidden_names=showing, groups=open_fold) == []
    issues = _visibility_issues(hidden_names=showing)
    assert len(issues) == 1 and LINEUP_KEY_HEADER in issues[0].detail


def test_doctor_leaves_an_expanded_group_alone():
    expanded = [(a, b, False) for a, b in edge_group_spans()]
    assert (
        _visibility_issues(groups={"EdgeRaw": expanded}, hidden_names={"EdgeRaw": set(EDGE_HIDDEN_HELPERS)})
        == []
    )


def test_run_doctor_does_not_flag_a_section_header_row_whose_id_cell_says_id():
    """Week 5 (2026-10-09): the matchup section's header row has an empty Pool cell and "Id" in the Id
    column."""
    from dfs.edge_finder_tab import ID_COL, POOL_COL

    rows = {("Edge Finder", f"{ID_COL}1:{ID_COL}30"): [["Id"], [""], ["1001"]]}
    formulas = {("Edge Finder", f"{POOL_COL}1:{POOL_COL}30"): [[""], [""], ['=IF($O3="","")']]}
    issues = run_doctor(
        FakeDoctorClient(_ALL_GOOD_TABS, rows={**_lineups_rows(), **rows}, formulas=formulas),
        _base_config(),
        title="Week 5",
    )
    assert not [i for i in issues if i.check == "pool-cell-plain-value"]


def test_run_doctor_survives_a_blank_row_in_the_id_column():
    from dfs.edge_finder_tab import ID_COL, POOL_COL

    rows = {("Edge Finder", f"{ID_COL}1:{ID_COL}30"): [[], ["Id"], [], ["1001"]]}  # a blank row reads as []
    formulas = {("Edge Finder", f"{POOL_COL}1:{POOL_COL}30"): [[""], [""], [""], ['=IF($O4="","")']]}
    issues = run_doctor(
        FakeDoctorClient(_ALL_GOOD_TABS, rows={**_lineups_rows(), **rows}, formulas=formulas),
        _base_config(),
        title="Week 5",
    )
    assert not [i for i in issues if i.check == "pool-cell-plain-value"]


def test_a_workbook_not_on_eastern_time_is_reported_because_the_flex_warning_reads_now():
    client = FakeDoctorClient(dict(_ALL_GOOD_TABS))
    client.zone = "America/Mexico_City"
    issues = run_doctor(client, _base_config(), title="Week 6")
    zone = [i for i in issues if i.check == "time-zone"]
    assert len(zone) == 1 and "America/Mexico_City" in zone[0].detail and "America/New_York" in zone[0].detail
    client.zone = "America/New_York"
    assert not [i for i in run_doctor(client, _base_config(), title="Week 6") if i.check == "time-zone"]


def _control_issues(client: FakeDoctorClient) -> list:
    return [i for i in run_doctor(client, _base_config(), title="Week 6") if i.check == "pool-control-row"]


def test_a_healthy_add_a_player_row_is_not_flagged():
    assert _control_issues(FakeDoctorClient(dict(_ALL_GOOD_TABS), rows=_lineups_rows())) == []


def test_a_blank_add_a_player_box_is_reported():
    # Found live on Weeks 5 and 6: a name typed over the old label cell blanked it and the box did nothing.
    rows = _lineups_rows()
    rows[("Player Pool", "A1:1")] = [["GPP"]]
    issues = _control_issues(FakeDoctorClient(dict(_ALL_GOOD_TABS), rows=rows))
    assert len(issues) == 1
    assert "the box B1 is blank" in issues[0].detail
    assert "add-pool-control" in issues[0].detail


def test_a_name_waiting_in_the_box_is_not_a_fault():
    rows = _lineups_rows()
    rows[("Player Pool", "A1:1")] = [["Cash", "Jeremiah Love"]]
    assert _control_issues(FakeDoctorClient(dict(_ALL_GOOD_TABS), rows=rows)) == []


def test_a_type_cell_that_lost_its_dropdown_or_holds_junk_is_reported():
    client = FakeDoctorClient(dict(_ALL_GOOD_TABS), rows=_lineups_rows())
    client.no_dropdown = {("Player Pool", "A1"), ("Player Pool", "B1")}
    detail = _control_issues(client)[0].detail
    assert "A1 has lost its type dropdown" in detail and "B1 has lost its name box dropdown" in detail

    rows = _lineups_rows()
    rows[("Player Pool", "A1:1")] = [["Maybe", "Add a player: type a name"]]
    assert (
        "type in A1 is not Cash or GPP"
        in _control_issues(FakeDoctorClient(dict(_ALL_GOOD_TABS), rows=rows))[0].detail
    )


def test_run_doctor_flags_a_pool_formula_that_looks_up_edgerais_id_where_it_no_longer_is():
    """2026-10-13: `EspnPts`/`PropPts` landed ahead of `Id` on EdgeRaw (BC -> BE) and Player Pool's Pool
    cells still said `EdgeRaw!$BC:$BC`: every pooled player read blank until `dfs setup add-pool-control`
    rewrote them."""
    from dfs.derived import edge_sheet_letter
    from dfs.edge_finder_tab import ID_COL, POOL_COL
    from dfs.sheet_pool_cells import pool_formula

    cfg = _base_config()
    rows = {("Edge Finder", f"{ID_COL}1:{ID_COL}30"): [["Id"], [""], ["1001"]]}
    good = pool_formula(3, "EdgeRaw", id_col=ID_COL)
    old = edge_sheet_letter("Id")
    stale = good.replace(f"${old}:${old}", "$BC:$BC")
    assert stale != good

    def run(formula):
        formulas = {("Edge Finder", f"{POOL_COL}1:{POOL_COL}30"): [["Pool"], [""], [formula]]}
        return run_doctor(
            FakeDoctorClient(_ALL_GOOD_TABS, rows={**_lineups_rows(), **rows}, formulas=formulas),
            cfg,
            title="Week 5",
        )

    assert not [i for i in run(good) if i.check == "pool-cell-stale-id-column"]
    (found,) = [i for i in run(stale) if i.check == "pool-cell-stale-id-column"]
    assert "Edge Finder" in found.detail and f"{POOL_COL}3" in found.detail


# -- DK Upload's entries layout (`dfs entries fill`) --------------------------------------------------------


def _dk_upload_issues(client=None, tab_header=None):
    tabs = {**_ALL_GOOD_TABS, "DK Upload": tab_header or list(DK_UPLOAD_SHEET_HEADER)}
    client = client or FakeDoctorClient(tabs, _lineups_rows())
    client._tabs = tabs
    return [i for i in run_doctor(client, _base_config(), title="Week 1") if i.check.startswith("dk-upload-")]


def test_run_doctor_passes_a_healthy_entries_layout():
    assert _dk_upload_issues() == []


def test_run_doctor_flags_a_dk_upload_that_has_not_had_the_entries_layout_built():
    found = _dk_upload_issues(tab_header=list(DK_UPLOAD_HEADER))
    assert [i.check for i in found] == ["dk-upload-layout"]
    assert "dfs setup dk-upload" in found[0].detail and "Lineup" in found[0].detail


def test_run_doctor_flags_a_lineup_column_that_lost_its_dropdown():
    client = FakeDoctorClient(_ALL_GOOD_TABS, _lineups_rows())
    letter = column_letter(DK_UPLOAD_SHEET_HEADER.index("Lineup"))
    client.no_dropdown.add(("DK Upload", f"{letter}{dku.FIRST_ROW}"))
    found = _dk_upload_issues(client)
    assert [i.check for i in found] == ["dk-upload-lineup-dropdown"]
    assert f"{letter}{dku.FIRST_ROW}" in found[0].detail


def test_run_doctor_flags_a_lineup_column_that_lost_the_typed_cell_cue():
    class WithFormats(FakeDoctorClient):
        fill = INPUT_BG

        def get_cell_formats(self, tab_name, a1_range):
            return [[{"backgroundColor": self.fill}]]

    client = WithFormats(_ALL_GOOD_TABS, _lineups_rows())
    assert _dk_upload_issues(client) == []
    client.fill = {"red": 1, "green": 1, "blue": 1}  # plain white: no cue
    found = _dk_upload_issues(client)
    assert [i.check for i in found] == ["dk-upload-lineup-cue"]


def test_run_doctor_flags_a_lineup_column_that_is_behind_the_dk_upload_protection():
    column = DK_UPLOAD_SHEET_HEADER.index("Lineup")

    def found(protection):
        client = FakeDoctorClient(_ALL_GOOD_TABS, _lineups_rows())
        client.protection = protection
        return _dk_upload_issues(client)

    exempt = (dku.FIRST_ROW - 1, dku.LAST_ROW, column, column + 1)
    assert found(None) == [] and found({"DK Upload": []}) == []  # cannot say / nothing protected
    assert found({"DK Upload": _whole_sheet_protection(exempt)}) == []
    behind = found({"DK Upload": _whole_sheet_protection()})
    assert [i.check for i in behind] == ["dk-upload-lineup-protected"]
    assert "dfs setup protect" in behind[0].detail
    short = (dku.FIRST_ROW - 1, dku.LAST_ROW - 10, column, column + 1)  # stops 10 rows short
    assert [i.check for i in found({"DK Upload": _whole_sheet_protection(short)})] == [
        "dk-upload-lineup-protected"
    ]


def test_run_doctor_flags_a_bankroll_tab_with_no_stakes_block():
    rows = _lineups_rows()
    del rows[("Bankroll", f"{STAKES_FIRST_COLUMN}1:{STAKES_FIRST_COLUMN}1")]
    issues = run_doctor(FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=rows), _base_config(), title="Week 1")
    assert any(i.check == "stakes-block" and "dfs bankroll stakes" in i.detail for i in issues)


def test_run_doctor_passes_a_bankroll_tab_with_the_stakes_block():
    rows = _lineups_rows()
    issues = run_doctor(FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=rows), _base_config(), title="Week 1")
    assert not [i for i in issues if i.check == "stakes-block"]


def test_run_doctor_flags_a_sheet_with_no_stacks_tab_and_passes_one_with_it():
    rows = _lineups_rows()
    without = {t: h for t, h in _ALL_GOOD_TABS.items() if t != "Stacks"}
    issues = run_doctor(FakeDoctorClient(tabs=without, rows=rows), _base_config(), title="Week 1")
    assert any(i.check == "stacks-tab" and "dfs setup stacks" in i.detail for i in issues)
    issues = run_doctor(FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=rows), _base_config(), title="Week 1")
    assert not [i for i in issues if i.check == "stacks-tab"]


def test_run_doctor_says_the_cockpit_is_retired_by_removal_f10():
    rows = _lineups_rows()
    issues = run_doctor(
        FakeDoctorClient(tabs={**_ALL_GOOD_TABS, "Cockpit": []}, rows=rows), _base_config(), title="Week 1"
    )
    (found,) = [i for i in issues if i.check == "retired-tab"]
    assert "'Cockpit'" in found.detail and "removal F10" in found.detail and "template first" in found.detail
    assert not [i for i in issues if i.check == "cockpit-tab"]


def test_run_doctor_flags_a_tab_removal_f9_retired_and_passes_a_sheet_without_them():
    rows = _lineups_rows()
    issues = run_doctor(FakeDoctorClient(tabs=_ALL_GOOD_TABS, rows=rows), _base_config(), title="Week 1")
    assert not [i for i in issues if i.check == "retired-tab"]
    stale = {**_ALL_GOOD_TABS, "Player": [], "Compare": [], "PlayerCardRaw": [], "PlayerCardRows": []}
    issues = run_doctor(FakeDoctorClient(tabs=stale, rows=rows), _base_config(), title="Week 1")
    flagged = [i for i in issues if i.check == "retired-tab"]
    assert len(flagged) == 4 and all("delete the tab by hand" in i.detail for i in flagged)


def _row2(form: str) -> tuple[str, list[str]]:
    """PlayerPoolRaw's row 2 with every hand-built lookup in `form` ("formula" or "legacy")."""
    from dfs.sheets import column_letter

    header = _ALL_GOOD_TABS[PLAYER_POOL_RAW_TAB]
    width = max(header.index(lu.header) for lu in sll.PLAYER_POOL_RAW_LOOKUPS)
    row = ["=X2"] * (width + 1)
    for lu in sll.PLAYER_POOL_RAW_LOOKUPS:
        row[header.index(lu.header)] = getattr(lu, f"{form}_at")(2)
    return f"A2:{column_letter(width)}2", row


def test_a_hand_built_lookup_that_changed_on_the_sheet_is_reported():
    """December batch item 3: PlayerPoolRaw's, oddsFinal's and SoSComb's hand-built lookups are found by
    header; doctor checks the sheet holds exactly those formulas."""
    rng, row = _row2("formula")
    header = _ALL_GOOD_TABS[PLAYER_POOL_RAW_TAB]
    row[header.index("Pts")] = row[header.index("Pts")].replace('"ProjPts"', '"Ceiling"')
    client = FakeDoctorClient(dict(_ALL_GOOD_TABS), formulas={(PLAYER_POOL_RAW_TAB, rng): [row]})
    issues = doctor._check_literal_lookups(client, set(_ALL_GOOD_TABS), dict(_ALL_GOOD_TABS))
    assert [i.check for i in issues] == ["literal-lookups"] and "'Pts'" in issues[0].detail
    healthy = FakeDoctorClient(dict(_ALL_GOOD_TABS))
    assert doctor._check_literal_lookups(healthy, set(_ALL_GOOD_TABS), dict(_ALL_GOOD_TABS)) == []


def test_the_old_typed_column_vlookups_are_named_with_their_fix():
    rng, row = _row2("legacy")
    client = FakeDoctorClient(dict(_ALL_GOOD_TABS), formulas={(PLAYER_POOL_RAW_TAB, rng): [row]})
    (issue,) = doctor._check_literal_lookups(client, set(_ALL_GOOD_TABS), dict(_ALL_GOOD_TABS))
    assert "'PlayerPoolRaw'" in issue.detail and "dfs setup header-lookups" in issue.detail
    assert "Pts" in issue.detail and "OppPosRank" in issue.detail and "template first" in issue.detail


def test_a_matchup_rank_that_reads_the_wrong_team_is_named_with_its_fix():
    rng, row = _row2("formula")
    header = _ALL_GOOD_TABS[PLAYER_POOL_RAW_TAB]
    lookup = next(lu for lu in sll.PLAYER_POOL_RAW_LOOKUPS if lu.header == "OppPosRank")
    for form in lookup.wrong_at(2):
        row[header.index("OppPosRank")] = form
        client = FakeDoctorClient(dict(_ALL_GOOD_TABS), formulas={(PLAYER_POOL_RAW_TAB, rng): [row]})
        (issue,) = doctor._check_literal_lookups(client, set(_ALL_GOOD_TABS), dict(_ALL_GOOD_TABS))
        assert "wrong team's row" in issue.detail and "dfs setup header-lookups" in issue.detail


def test_soscomb_is_read_from_its_own_first_formula_row():
    tabs = {**_ALL_GOOD_TABS, sll.SOS_COMB: ["", "", *sll.SOS_TABS]}
    healthy = FakeDoctorClient(tabs)
    assert doctor._check_literal_lookups(healthy, set(tabs), tabs) == []
    legacy = [["", "", *(lu.legacy_at(3) for lu in sll.SOS_COMB_LOOKUPS)]]
    client = FakeDoctorClient(tabs, formulas={(sll.SOS_COMB, "A3:G3"): legacy})
    (issue,) = doctor._check_literal_lookups(client, set(tabs), tabs)
    assert "'SoSComb' QB, RB, WR, TE, DST" in issue.detail


def test_run_doctor_flags_a_native_lookup_that_reads_the_wrong_raw_column():
    """2026-12-09: the code's PlayerPoolRaw order had a column the sheet's header did not, so every native
    lookup after it read one column too far right and nobody saw it. The check compares each lookup's index
    with the SHEET's own header, never the code's order."""
    from dfs.sheet_native_links import NATIVE_LOOKUP_COLUMNS, native_lookup_formula

    raw_header = [h for h in PLAYER_POOL_RAW_COLUMN_ORDER if h != "AggPts"]
    tabs = {**_ALL_GOOD_TABS, PLAYER_POOL_RAW_TAB: raw_header}
    cfg = _base_config()
    tab = cfg.lineups.builder_tab
    header = tabs[tab]
    first_row = LINEUPS_NAME_BLOCKS[0][0]
    key = (tab, f"A{first_row}:{column_letter(len(header) - 1)}{first_row}")

    def grid(**kw):
        cells = ["=X"] * len(header)
        for name in NATIVE_LOOKUP_COLUMNS:
            cells[header.index(name)] = native_lookup_formula(first_row, name, **kw)
        return [cells]

    def issues_for(formulas):
        client = FakeDoctorClient(tabs=tabs, rows=_lineups_rows(), formulas={key: formulas})
        return [i for i in run_doctor(client, cfg, title="Week 1") if i.check == "lookup-target-wrong"]

    assert issues_for(grid(header=raw_header)) == []
    (issue,) = issues_for(grid())  # the code's order: one column to the right of the sheet's
    assert tab in issue.detail and "native-lookups --all" in issue.detail


@pytest.mark.parametrize("sheet", ["Template", "Week 14"])
def test_doctor_on_the_real_headers_before_and_after_the_build_columns(sheet):
    """The Template's and Week 14's own header rows (`fixtures/sheet_headers.json`). Before `dfs setup
    build-columns`: a warning per tab, never a failure (`dfs week new` stops on any failure). After: silent.
    A column put somewhere else is a failure."""
    from dfs import doctor

    real = json.loads((Path(__file__).parent / "fixtures" / "sheet_headers.json").read_text())[sheet]
    cfg, tabs = _base_config(), set(real)

    def check(headers):
        return doctor._check_linked_edge_columns(cfg, tabs, headers)

    before = check(real)
    assert [i.severity for i in before] == ["warn", "warn"] and doctor.failures(before) == []
    assert all("dfs setup build-columns" in i.detail for i in before)

    def changed(header, at):
        return [*header[:at], "vs Price", "CashOwn", "GppOwn", *header[at:]]

    after = {
        t: changed(h, h.index("CalPts") + 1) if t in ("Player Pool", "Lineups") else h
        for t, h in real.items()
    }
    assert check(after) == []
    wrong = {**after, "Lineups": changed(real["Lineups"], 3)}
    (issue,) = check(wrong)
    assert issue.severity == "fail" and "right after CalPts" in issue.detail
    # any other missing link still fails
    short = {**after, "Player Pool": [h for h in after["Player Pool"] if h != "Edge"]}
    assert doctor.failures(check(short))


def test_doctor_warns_when_the_colour_anchors_are_missing_or_stale():
    """A warning, never a failure: only colours and the sync's speed depend on the `Scales` tab."""
    cfg = _base_config()
    header = ["Name", "O/U"]
    client = FakeDoctorClient({"EdgeRaw": header})
    titles = {"EdgeRaw", "Scales"}
    assert _check_scales(client, cfg, titles, {"EdgeRaw": header}) == []
    (moved,) = _check_scales(client, cfg, titles, {"EdgeRaw": ["Name", "Pool", "O/U"]})
    (gone,) = _check_scales(client, cfg, {"EdgeRaw"}, {"EdgeRaw": header})
    assert moved.severity == gone.severity == "warn"
    assert "O/U low end" in moved.detail and "dfs setup polish" in moved.detail
    assert "No 'Scales' tab" in gone.detail and "dfs setup polish" in gone.detail
    assert _check_scales(client, cfg, {"Board"}, {"Board": ["x"]}) == []

    # The rules themselves: reading `Scales` is fine, working it out in the rule (an older polish) or no rule
    # left at all (a polish that died halfway) is not.
    client.gradients = [['=INDIRECT("Scales!$B$2")', "0", '=INDIRECT("Scales!$B$3")']]
    assert _check_scales(client, cfg, titles, {"EdgeRaw": header}) == []
    client.gradients = [*client.gradients, ["=MIN($B$2:$B$1000)", "", ""]]
    (slow,) = _check_scales(client, cfg, titles, {"EdgeRaw": header})
    client.gradients = []
    (none,) = _check_scales(client, cfg, titles, {"EdgeRaw": header})
    assert "1 colour scale(s) on EdgeRaw" in slow.detail and "has no colour scales" in none.detail
