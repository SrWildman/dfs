"""The hidden `Scales` tab: a colour scale's ends and middle worked out once, and the rules that read them."""

import re

from dfs import sheet_scales
from dfs.derived import EDGE_SHEET_ORDER
from dfs.sheet_style import EDGE_ROWS, apply_field_color_scales, stored_anchor_rows
from dfs.sheets import column_index

EDGE = ["Pool", *EDGE_SHEET_ORDER]


class Sheet:
    """Just enough of a spreadsheet: tabs of cells, and the rules added."""

    def __init__(self):
        self.tabs = {"EdgeRaw": {}, "PlayerPoolRaw": {}}
        self.hidden, self.order, self.gradients = set(), [], {}

    def tab_exists(self, tab):
        return tab in self.tabs

    def write_tab(self, tab, rows):
        self.order.append("make")
        self.tabs[tab] = {}

    def set_tab_properties(self, tab, *, hidden=None):
        if hidden:
            self.hidden.add(tab)

    def set_note(self, tab, cell, text):
        pass

    def update_range(self, tab, a1, rows):
        self.order.append("anchors")
        first = re.match(r"([A-Z]+)(\d+)", a1)
        col, top = column_index(first[0]), int(first[2])
        for i, row in enumerate(rows):
            for j, cell in enumerate(row):
                self.tabs[tab][(top + i, col + j)] = cell

    def read_range(self, tab, a1):
        cells = {k: v for k, v in self.tabs[tab].items() if v != ""}
        last = 1 if a1.endswith("1") else max((r for r, _ in cells), default=0)
        width = max((c for r, c in cells if r <= last), default=-1) + 1
        return [[cells.get((r, c), "") for c in range(width)] for r in range(1, last + 1)]

    def read_formula(self, tab, a1):
        (a, top), (b, last) = re.findall(r"([A-Z]+)(\d*)", a1)
        last = last or max([r for r, _ in self.tabs[tab]], default=1)  # an open end: to the last row used
        cols = range(column_index(a + "1"), column_index(b + "1") + 1)
        return [[self.tabs[tab].get((r, c), "") for c in cols] for r in range(int(top), int(last) + 1)]

    def clear_conditional_formats_for(self, tab, targets):
        pass

    def add_color_scales(self, tab, specs):
        self.order.append("rules")
        self.gradients[tab] = specs

    def add_boolean_rules(self, tab, specs):
        pass

    def behind(self, text):
        """The formula in the one cell a rule's `=INDIRECT("Scales!$B$7")` reads."""
        cell = re.fullmatch(r'=INDIRECT\("Scales!\$([A-Z]+)\$(\d+)"\)', text)
        return self.tabs["Scales"][(int(cell[2]), column_index(cell[1] + "1"))]


def paint(sheet, tab="EdgeRaw", header=EDGE, *, stored=True):
    apply_field_color_scales(sheet, tab, header, header_row=1, last_row=EDGE_ROWS, store_anchors=stored)
    return sheet.gradients[tab]


def test_every_rule_reads_the_very_formula_it_used_to_hold():
    """Same formula, so same colour: the stored rules are the plain ones with each formula moved to a cell."""
    sheet = Sheet()
    stored, plain = paint(sheet), paint(Sheet(), stored=False)
    assert len(stored) == len(plain) > 25
    moved = 0
    for new, old in zip(stored, plain, strict=True):
        assert {k: v for k, v in new.items() if k not in sheet_scales.ANCHOR_KEYS} == {
            k: v for k, v in old.items() if k not in sheet_scales.ANCHOR_KEYS
        }
        for key in sheet_scales.ANCHOR_KEYS:
            if str(old.get(key) or "").startswith("="):
                assert sheet.behind(new[key]).replace("EdgeRaw!", "") == old[key]
                moved += 1
            else:
                assert new.get(key) == old.get(key)  # a plain 0 or the 20% chalk line stays in the rule
    assert moved == len(stored_anchor_rows("EdgeRaw", EDGE, EDGE_ROWS))
    assert not [v for s in stored for v in map(str, s.values()) if "FILTER(" in v]


def test_the_cells_are_written_before_the_rules_that_read_them_on_a_hidden_tab():
    sheet = Sheet()
    paint(sheet)
    assert sheet.order == ["make", "anchors", "rules"] and sheet.hidden == {"Scales"}


def test_two_tabs_keep_their_own_columns_and_a_second_run_changes_nothing():
    sheet = Sheet()
    paint(sheet)
    paint(sheet, "PlayerPoolRaw", ["Name", "O/U", "GPS"])
    first, rules = dict(sheet.tabs["Scales"]), dict(sheet.gradients)
    assert sheet.read_range("Scales", "A1:Z1") == [["EdgeRaw", "Value", "PlayerPoolRaw", "Value"]]
    assert "PlayerPoolRaw!$B$2" in sheet.behind(sheet.gradients["PlayerPoolRaw"][0]["min_value"])
    paint(sheet)
    paint(sheet, "PlayerPoolRaw", ["Name", "O/U", "GPS"])
    assert sheet.tabs["Scales"] == first and sheet.gradients == rules


def test_a_shorter_list_leaves_nothing_behind():
    sheet = Sheet()
    paint(sheet)
    paint(sheet, header=["Name", "O/U"])
    left = [v for (r, c), v in sheet.tabs["Scales"].items() if c < 2 and r > 4 and v]
    assert left == []


def test_drift_is_silent_on_a_healthy_tab_and_names_what_moved():
    sheet = Sheet()
    want = stored_anchor_rows("EdgeRaw", EDGE, EDGE_ROWS)
    paint(sheet)
    assert sheet_scales.drift(sheet, "EdgeRaw", want) is None
    assert sheet_scales.drift(sheet, "PlayerPoolRaw", want) == "has no column for PlayerPoolRaw"
    sheet.tabs["Scales"][(2, 1)] = "=1"
    assert want[0][0] in sheet_scales.drift(sheet, "EdgeRaw", want)


def test_drift_is_silent_after_a_scaled_column_is_dropped():
    """The dropped column's cells stay until the next polish; the other columns' still read right."""
    sheet = Sheet()
    paint(sheet)
    want = stored_anchor_rows("EdgeRaw", EDGE, EDGE_ROWS)
    assert sheet_scales.drift(sheet, "EdgeRaw", want[:3] + want[5:]) is None


def test_a_tab_name_is_quoted_only_when_it_needs_it():
    assert sheet_scales.quoted("EdgeRaw") == "EdgeRaw"
    assert sheet_scales.quoted("Player Pool") == "'Player Pool'"
