"""`dfs setup header-lookups` (`sheet_header_lookups`): rewrites only the legacy VLOOKUPs, leaves a hand
edit's tab alone, refuses a sheet that changed while it read, and writes a tab back when a value differs
afterwards."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from dfs import sheet_header_lookups as shl
from dfs import sheet_literal_lookups as sll
from dfs.sheets import column_index

ROWS = 4  # rows of each fake tab (row 1 the header)


class Sheet:
    """Tabs as {tab: {(row, col): (formula, value)}}; a value survives a rewrite unless `drift` says not."""

    def __init__(self, form="legacy"):
        self.cells: dict[str, dict[tuple[int, int], tuple[str, str]]] = {}
        self.headers: dict[str, list[str]] = {}
        for tab in sll.LOOKUP_TABS:
            lookups = sll.lookups_for(tab)
            header = ["key", "", *(lu.header for lu in lookups)]
            self.headers[tab] = header
            self.cells[tab] = {}
            for lu in lookups:
                c = header.index(lu.header)
                for r in range(lu.first_row, ROWS + 1):
                    self.cells[tab][(r, c)] = (getattr(lu, f"{form}_at")(r), f"{lu.header}-{r}")
        self.writes: list[tuple[str, dict]] = []
        self.drift: set[tuple[str, int, int]] = set()  # cells whose value changes once rewritten
        self.on_read = None  # called on every formula read (to simulate a hand edit mid-run)

    def list_tabs(self):
        return [SimpleNamespace(title=t) for t in self.cells]

    def row_count(self, tab):
        return ROWS

    def _grid(self, tab, a1, index):
        m = re.fullmatch(r"([A-Z]+)(\d+):([A-Z]*)(\d*)", a1)
        c0, r0 = column_index(m.group(1)), int(m.group(2))
        if a1 == "A1:1":
            return [self.headers[tab]]
        c1, r1 = column_index(m.group(3)), int(m.group(4))
        return [
            [self.cells[tab].get((r, c), ("", ""))[index] for c in range(c0, c1 + 1)]
            for r in range(r0, r1 + 1)
        ]

    def read_range(self, tab, a1):
        return self._grid(tab, a1, 1)

    def read_formula(self, tab, a1):
        if self.on_read:
            self.on_read(self, tab)
        return self._grid(tab, a1, 0)

    def update_ranges(self, tab, updates):
        self.writes.append((tab, dict(updates)))
        for a1, [[formula]] in updates.items():
            m = re.fullmatch(r"([A-Z]+)(\d+)", a1)
            r, c = int(m.group(2)), column_index(m.group(1))
            value = self.cells[tab][(r, c)][1]
            if (tab, r, c) in self.drift and "INDEX" in formula:
                value = "#N/A"
            self.cells[tab][(r, c)] = (formula, value)


def test_every_legacy_cell_is_rewritten_by_header_and_a_second_run_writes_nothing():
    sheet = Sheet("legacy")
    results = shl.rewrite(sheet)
    assert [r.tab for r in results] == list(sll.LOOKUP_TABS) and not any(r.skipped for r in results)
    assert [tab for tab, _ in sheet.writes] == list(sll.LOOKUP_TABS)  # one request per tab, upstream first
    for tab in sll.LOOKUP_TABS:
        for lu in sll.lookups_for(tab):
            c = sheet.headers[tab].index(lu.header)
            for r in range(lu.first_row, ROWS + 1):
                assert sheet.cells[tab][(r, c)][0] == lu.formula_at(r)
    assert "every value read back unchanged" in results[-1].line()
    sheet.writes.clear()
    again = shl.rewrite(sheet)
    assert sheet.writes == [] and all("nothing written" in r.line() for r in again)


def test_a_hand_edited_formula_leaves_its_tab_alone():
    sheet = Sheet("legacy")
    c = sheet.headers[sll.PLAYER_POOL_RAW].index("Ceil")
    sheet.cells[sll.PLAYER_POOL_RAW][(3, c)] = ("=33.3", "33.3")
    results = {r.tab: r for r in shl.rewrite(sheet)}
    assert "hand edit wins" in results[sll.PLAYER_POOL_RAW].skipped
    assert sll.PLAYER_POOL_RAW not in [tab for tab, _ in sheet.writes]
    assert sheet.cells[sll.PLAYER_POOL_RAW][(3, c)] == ("=33.3", "33.3")


def test_a_blank_cell_stays_blank():
    sheet = Sheet("legacy")
    c = sheet.headers[sll.ODDS_FINAL].index("O/U")
    sheet.cells[sll.ODDS_FINAL][(4, c)] = ("", "")
    shl.rewrite(sheet)
    assert sheet.cells[sll.ODDS_FINAL][(4, c)] == ("", "")


def test_a_value_that_changes_writes_the_tab_back_and_stops():
    sheet = Sheet("legacy")
    c = sheet.headers[sll.SOS_COMB].index("RB")
    sheet.drift.add((sll.SOS_COMB, 3, c))
    with pytest.raises(shl.HeaderLookupError, match="written back to what they held"):
        shl.rewrite(sheet)
    lu = next(lu for lu in sll.SOS_COMB_LOOKUPS if lu.header == "RB")
    assert sheet.cells[sll.SOS_COMB][(3, c)][0] == lu.legacy_at(3)
    assert sll.PLAYER_POOL_RAW not in [tab for tab, _ in sheet.writes]  # stopped before the next tab


def test_a_sheet_that_changes_while_it_is_read_is_refused():
    sheet = Sheet("legacy")
    reads = {"n": 0}

    def edit(s, tab):
        reads["n"] += 1
        if tab == sll.ODDS_FINAL and reads["n"] == 2:  # between the plan and the write
            c = s.headers[tab].index("Spread")
            s.cells[tab][(2, c)] = ("=-3.5", "-3.5")

    sheet.on_read = edit
    with pytest.raises(shl.HeaderLookupError, match="changed while it was being read"):
        shl.rewrite(sheet)
    assert sheet.writes == []


def test_a_tab_without_a_lookup_column_is_named_not_guessed():
    sheet = Sheet("legacy")
    sheet.headers[sll.ODDS_FINAL][sheet.headers[sll.ODDS_FINAL].index("Implied")] = "Implied (typed)"
    results = {r.tab: r for r in shl.rewrite(sheet)}
    assert "no 'Implied' column" in results[sll.ODDS_FINAL].skipped


class RankSheet(Sheet):
    """PlayerPoolRaw and SoSComb with real teams: OppPosRank resolves the way the sheet would."""

    COMB = (
        ["", "", "QB", "RB", "WR", "TE", "DST"],
        ["", "", "1", "2", "3", "4", "5"],
        ["Lions", "DET", "9", "30", "7", "8", "6"],
        ["Saints", "NO", "5", "4", "3", "2", "1"],
    )
    PLAYERS = {2: ("RB", "DET", "NO"), 3: ("WR", "NO", "DET"), 4: ("", "", "")}

    def __init__(self, broken=False):
        super().__init__("formula")
        self.broken = broken
        tab = sll.PLAYER_POOL_RAW
        lu = next(x for x in sll.PLAYER_POOL_RAW_LOOKUPS if x.header == "OppPosRank")
        self.headers[tab] = ["Name", "Pos.", "Team", "Opp.", *(x.header for x in sll.PLAYER_POOL_RAW_LOOKUPS)]
        old, self.cells[tab] = self.cells[tab], {}
        for (r, c), cell in old.items():
            self.cells[tab][(r, c + 2)] = cell
        self.c = self.headers[tab].index("OppPosRank")
        for r, who in self.PLAYERS.items():
            for i, v in enumerate(who):
                self.cells[tab][(r, i + 1)] = (v, v)
            self.cells[tab][(r, self.c)] = (lu.wrong_at(r)[1], self.rank(r, 2))
        self.lookup = lu

    def rank(self, r, team_index):
        position, team = self.PLAYERS[r][0], self.PLAYERS[r][team_index]
        row = next((x for x in self.COMB if x[1] == team and team), None)
        return row[self.COMB[0].index(position)] if row else "#N/A"

    def read_range(self, tab, a1):
        if tab == sll.SOS_COMB and a1.startswith("A1:G"):
            return [list(r) for r in self.COMB]
        if tab == sll.PLAYER_POOL_RAW and a1.startswith("A1:C"):
            return [self.headers[tab][:3], *(["P", *who[:2]] for who in self.PLAYERS.values())]
        return super().read_range(tab, a1)

    def update_ranges(self, tab, updates):
        super().update_ranges(tab, updates)
        for a1 in updates:
            r = int(re.sub(r"\D", "", a1))
            formula = self.cells[tab][(r, self.c)][0]
            right = formula == self.lookup.formula_at(r) and not self.broken
            self.cells[tab][(r, self.c)] = (formula, self.rank(r, 1 if right else 2))


def test_the_rank_that_read_the_other_teams_row_is_corrected_and_checked_against_soscomb():
    sheet = RankSheet()
    before = [sheet.cells[sll.PLAYER_POOL_RAW][(r, sheet.c)][1] for r in (2, 3, 4)]
    result = next(r for r in shl.rewrite(sheet) if r.tab == sll.PLAYER_POOL_RAW)
    after = [sheet.cells[sll.PLAYER_POOL_RAW][(r, sheet.c)] for r in (2, 3, 4)]
    assert before == ["4", "7", "#N/A"] and [v for _, v in after] == ["30", "3", "#N/A"]
    assert [f for f, _ in after] == [sheet.lookup.formula_at(r) for r in (2, 3, 4)]
    assert "corrected and checked: OppPosRank 3" in result.line()
    sheet.writes.clear()
    shl.rewrite(sheet)
    assert sheet.writes == []


def test_a_corrected_rank_that_does_not_match_soscomb_is_put_back():
    sheet = RankSheet(broken=True)
    with pytest.raises(shl.HeaderLookupError, match="SoSComb has '30'"):
        shl.rewrite(sheet)
    assert sheet.cells[sll.PLAYER_POOL_RAW][(2, sheet.c)][0] == sheet.lookup.wrong_at(2)[1]
