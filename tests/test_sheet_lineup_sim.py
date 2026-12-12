"""Typical / Big night / Cash % / Top 1% on the Lineups Total rows: what is written where, the labels,
determinism, the Cash/GPP marker, and the retired far-right columns."""

from contextlib import contextmanager

import numpy as np
import pandas as pd
import pytest

from dfs import sheet_lineup_sim as sls
from dfs.sheets import column_letter

BLOCKS = [(2, 10), (15, 23)]
REPEATS = [14]
HEADER = [
    "Name",
    "Pos.",
    "Team",
    "Opp.",
    "DK Sal",
    "Pts",
    "AggPts",
    "CalPts",
    "EspnPts",
    "PropPts",
    "CashOwn",
    "GppOwn",
    *sls.SIM_SLOT_HEADERS,
    "Own%",
    "Edge ↗",
]
RESULTS = [
    ["Week", "Cash Pts", "Cash Line"],
    ["1", "131", "147.56"],
    ["2", "170", "140.16"],
    ["3", "166", "158.7"],
    ["4", "344", "105.98"],
    ["5"],
]
ROSTER = [  # name, position, team, opp, projection
    ("QB One", "QB", "DEN", "KC", 20.0),
    ("RB One", "RB", "DEN", "KC", 16.0),
    ("RB Two", "RB", "KC", "DEN", 13.0),
    ("WR One", "WR", "DEN", "KC", 15.0),
    ("WR Two", "WR", "DEN", "KC", 12.0),
    ("WR Three", "WR", "KC", "DEN", 14.0),
    ("TE One", "TE", "KC", "DEN", 9.0),
    ("Flex Rb", "RB", "KC", "DEN", 10.0),
    ("Broncos", "DST", "DEN", "KC", 7.0),
    ("Alt Qb", "QB", "KC", "DEN", 19.0),
    ("Alt Wr", "WR", "KC", "DEN", 13.0),
]


def _edge():
    return pd.DataFrame(
        [
            {
                "Id": i,
                "Name": n,
                "Position": p,
                "Team": t,
                "Opp": o,
                "Salary": 5000,
                "ProjPts": pts,
                "CalPts": np.nan,
                "GameID": "G1",
                "Avail": "",
                "Tgt%": 0.1,
                "Rush%": 0.1,
            }
            for i, (n, p, t, o, pts) in enumerate(ROSTER)
        ]
    )


class FakeClient:
    def __init__(self, names, header=HEADER, results=RESULTS):
        self.header = list(header)
        self.names = names  # list of 9-name lists (or None) per block
        self.results = results
        self.updates = {}
        self.single = []
        self.notes = []
        self.formats = []
        self.widths = []
        self.reads = 0

    def tab_exists(self, tab):
        return True

    def batch_read_ranges(self, specs):
        self.reads += 1
        rows = [[""] for _ in range(25)]  # A2:A27
        for (start, end), names in zip(BLOCKS, self.names, strict=True):
            for offset, name in enumerate(names or [""] * (end - start + 1)):
                rows[start - 2 + offset] = [name]
        return [[self.header], rows, self.results]

    def read_range(self, tab, rng):
        return [self.header]

    def update_ranges(self, tab, updates):
        self.updates.update(updates)

    def update_range(self, tab, rng, rows):
        self.single.append((rng, rows))
        if rng.endswith("1") and len(rows) == 1 and rng[0].isalpha() and rng[1:] == "1":
            self.header[ord(rng[0]) - ord("A")] = rows[0][0]

    def set_note(self, tab, cell, text):
        self.notes.append((cell, text))

    def set_row_notes(self, tab, row, notes, *, first_col=0):
        from dfs.sheets import column_letter

        for i, text in enumerate(notes):
            if text:
                self.set_note(tab, f"{column_letter(first_col + i)}{row}", text)

    def format_range(self, tab, rng, fmt):
        self.formats.append((rng, fmt))

    def set_column_widths(self, tab, widths):
        self.widths.append(widths)

    @contextmanager
    def batched(self):
        yield self


def _lineup(*names):
    return list(names)


FULL_A = ["QB One", "RB One", "RB Two", "WR One", "WR Two", "WR Three", "TE One", "Flex Rb", "Broncos"]
FULL_B = ["Alt Qb", "RB One", "RB Two", "WR One", "WR Two", "Alt Wr", "TE One", "Flex Rb", "Broncos"]


def _run(client, **kw):
    args = {
        "header_row": 1,
        "name_blocks": BLOCKS,
        "header_repeats_at": REPEATS,
        "edge": _edge(),
        "depth_rows": None,
        "gsis_by_id": None,
        "results_tab": "Results",
        "week": 5,
        "gpp_target": 190.0,
    }
    return sls.write_lineup_sim(client, "Lineups", **{**args, **kw})


def _slot_letters():
    return [column_letter(HEADER.index(h)) for h in sls.SIM_SLOT_HEADERS]


def _scoreboard(updates: dict, row: int) -> list:
    """The four values written on `row`, in slot order, wherever their columns sit (one range per run)."""
    import re

    found = {}
    for key, rows in updates.items():
        m = re.fullmatch(rf"([A-Z]+){row}(?::([A-Z]+){row})?", key)
        if m:
            lo = m.group(1)
            for k, value in enumerate(rows[0]):
                found[column_letter(_index(lo) + k)] = value
    return [found.get(letter) for letter in _slot_letters()]


def _index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _scoreboard_in(updates: dict, row: int, slots: list[int]) -> list:
    """The values written on `row` in the given column indices."""
    import re

    found = {}
    for key, rows in updates.items():
        m = re.fullmatch(rf"([A-Z]+){row}(?::([A-Z]+){row})?", key)
        if m:
            for k, value in enumerate(rows[0]):
                found[_index(m.group(1)) + k] = value
    return [found.get(i) for i in slots]


def _top1(cell: str) -> float:
    """The number inside the Top 1% cell's formula."""
    return float(cell.rstrip(")").rsplit(",", 1)[1])


def test_each_built_lineup_gets_its_four_numbers_on_its_total_row_and_a_blank_for_an_unbuilt_one():
    client = FakeClient([FULL_A, None])
    report = _run(client)
    assert report.simulated == 1 and report.skipped == 1
    # vs Price, then Avail, Flags, Edge: never CashOwn or GppOwn, which hold the ownership sums
    assert _slot_letters() == [column_letter(HEADER.index(h)) for h in ("vs Price", "Avail", "Flags", "Edge")]
    row_a = _scoreboard(client.updates, 11)  # block 1's Total row is end + 1
    assert row_a[0] > 0 and row_a[1] > row_a[0]
    # no ownership and no calibration here, so no word, as on the page; Top 1% dashes on a Cash lineup
    assert row_a[2] == "no band\nnone scored"
    assert row_a[3].startswith('=IF($A$11="Cash","–",') and 0 <= _top1(row_a[3]) <= 1
    assert _scoreboard(client.updates, 24) == ["", "", "", ""]  # the unbuilt block is cleared


def test_the_labels_go_on_every_remaining_row_whatever_the_configured_target():
    client = FakeClient([FULL_A, None])
    _run(client, gpp_target=200.0)
    assert _scoreboard(client.updates, 12) == ["Typical", "Big night", "Cash chance", "Top 1%"]
    assert _scoreboard(client.updates, 25) == ["Typical", "Big night", "Cash chance", "Top 1%"]


def test_the_portfolio_is_in_the_report_for_the_board_not_written_to_lineups():
    client = FakeClient([FULL_A, FULL_B])
    report = _run(client)
    single = [_scoreboard(client.updates, r) for r in (11, 24)]
    p = report.portfolio
    assert 0 <= p["p_any_cash"] <= p["expected_cashes"] <= 2
    assert p["p_any_gpp"] >= max(_top1(single[0][3]), _top1(single[1][3])) - 1e-4
    assert not any("Portfolio" in str(v) for v in client.updates.values())  # the old far-right line is gone


def test_the_cash_line_is_the_typed_median_and_is_reported():
    client = FakeClient([FULL_A, None])
    report = _run(client)
    assert report.cash_line.value == 143.86 and report.cash_line.weeks == (
        1,
        2,
        3,
        4,
    )  # the whole season so far
    assert "Weeks 1, 2, 3, 4" in report.line() and "143.86" in report.line()
    default = _run(FakeClient([FULL_A, None], results=[["Week", "Cash Line"], ["1", ""]]))
    assert default.cash_line.is_default


def test_the_numbers_are_deterministic_under_the_fixed_seed():
    one, two = FakeClient([FULL_A, FULL_B]), FakeClient([FULL_A, FULL_B])
    _run(one)
    _run(two)
    assert one.updates == two.updates  # no jitter between syncs


def test_an_incomplete_lineup_or_an_unknown_name_is_left_blank():
    partial = FULL_A[:8] + [""]
    unknown = [*FULL_A[:8], "Not In Edge"]
    for names in (partial, unknown):
        client = FakeClient([names, None])
        report = _run(client)
        assert report.simulated == 0 and "nothing to simulate" in report.line()


def test_a_sheet_without_the_four_slot_columns_is_skipped_with_a_message():
    for header in (
        ["Name", "Pos.", "Games"],
        ["Name", "Pos.", "AggPts", "Edge ↗", "CalPts", "Val", "ValAdj"],
    ):
        client = FakeClient([FULL_A, None], header=header)
        message = _run(client)
        assert isinstance(message, str) and "not found" in message
        assert not client.updates


def test_only_one_batched_read_and_one_batched_write_are_needed():
    client = FakeClient([FULL_A, FULL_B])
    _run(client)
    assert client.reads == 1 and len(client.single) == 0  # no per-cell writes


def test_the_top_label_is_fixed_its_fixed_line_note_carries_the_target_and_retired_headers_are_recognised():
    assert sls.TOP1_HEADER == "Top 1%"
    assert sls.labels() == ["Typical", "Big night", "Cash chance", "Top 1%"]
    notes = sls.lineup_sim_notes(200.0, "cash line 141.3 (season median, 4 weeks)")
    assert set(notes) == set(sls.labels()) and "200" in notes["Top 1%"] and "fixed" in notes["Top 1%"]
    assert (
        "No percentage" in notes["Cash chance"]
        and "cash line 141.3 (season median, 4 weeks)" in notes["Cash chance"]
    )
    assert all(sls.is_retired_sim_header(h) for h in ("Median", "p90", "P(cash)", "P(190+)", "P(187.5+)"))
    assert not sls.is_retired_sim_header("Edge ↗") and not sls.is_retired_sim_header("P(GPP)")


def test_the_lineups_column_order_no_longer_has_the_four_columns():
    from dfs.sheet_columns import LINEUPS_COLUMN_ORDER

    assert not [h for h in LINEUPS_COLUMN_ORDER if sls.is_retired_sim_header(h)]
    assert all(h in LINEUPS_COLUMN_ORDER for h in sls.SIM_SLOT_HEADERS)
    # CashOwn and GppOwn sit beside CalPts and hold the ownership sums; the scoreboard is in vs Price and
    # then Avail, Flags, Edge, which are contiguous and come before Issues
    i = LINEUPS_COLUMN_ORDER.index("CalPts")
    assert LINEUPS_COLUMN_ORDER[i + 1 : i + 4] == ["vs Price", "CashOwn", "GppOwn"]
    assert not {"CashOwn", "GppOwn"} & set(sls.SIM_SLOT_HEADERS)
    j = LINEUPS_COLUMN_ORDER.index("Avail")
    assert LINEUPS_COLUMN_ORDER[j : j + 3] == list(sls.SIM_SLOT_HEADERS[1:])


def test_a_sheet_without_the_build_columns_keeps_the_scoreboard_where_it_was():
    """Code merged, sheet not changed yet: a sync writes, reads and labels the old four columns."""
    old = [h for h in HEADER if h not in ("vs Price", "CashOwn", "GppOwn")]
    old[old.index("PropPts") + 1 : old.index("PropPts") + 1] = list(sls.LEGACY_SLOT_HEADERS)
    assert sls.slot_headers(old) == sls.LEGACY_SLOT_HEADERS
    assert [old[i] for i in sls.sim_slots(old)] == list(sls.LEGACY_SLOT_HEADERS)
    assert sls.stale_cells(old, BLOCKS) == {}
    # a half-changed sheet (one new column) is still the old layout, never a mix
    assert sls.slot_headers([*old, "vs Price"]) == sls.LEGACY_SLOT_HEADERS


def test_once_the_columns_are_there_the_old_cells_are_blanked_on_both_rows():
    header = [*HEADER, *sls.LEGACY_SLOT_HEADERS]
    first, last = column_letter(len(HEADER)), column_letter(len(HEADER) + 3)
    cash, gpp = column_letter(HEADER.index("CashOwn")), column_letter(HEADER.index("GppOwn"))
    assert sls.stale_cells(header, [(2, 10)]) == {
        f"{first}11:{last}11": [["", "", "", ""]],
        f"{first}12:{last}12": [["", "", "", ""]],
        # where the scoreboard sat until 2026-12-12: the labels go, the Total row is the sums' (never blanked)
        f"{cash}12:{gpp}12": [["", ""]],
    }


def test_slots_that_do_not_touch_are_written_one_range_per_run():
    assert sls.slot_cells([8, 9, 10, 21], 11, ["a", "b", "c", "d"]) == {
        "I11:K11": [["a", "b", "c"]],
        "V11": [["d"]],
    }


class _ScoreboardClient(FakeClient):
    def __init__(self):
        super().__init__([FULL_A, None])
        self.rules, self.validations = [], []

    def read_range(self, tab, rng):
        return [self.header]

    def add_boolean_rule(self, tab, rng, *, condition_type, values, fmt):
        self.rules.append((rng, condition_type, values))

    def set_dropdown_validation(self, tab, rng, options):
        self.validations.append((rng, options))


def test_the_scoreboard_formats_the_marker_the_greens_and_the_matching_highlight():
    client = _ScoreboardClient()
    sls.format_sim_columns(client, "Lineups", header_row=1, name_blocks=BLOCKS)
    assert client.validations == [
        ("A11", ["Cash", "GPP"]),
        ("A24", ["Cash", "GPP"]),
    ]  # column A of each Total row
    typical, big, cash, top1 = _slot_letters()
    green = {(rng, v[0]) for rng, kind, v in client.rules if kind == "NUMBER_GREATER_THAN_EQ"}
    assert (f"{top1}11", "0.02") in green  # Top 1% 2%
    words = {(rng, v[0]) for rng, kind, v in client.rules if kind == "TEXT_STARTS_WITH"}
    assert (f"{cash}11", "lean") in words  # the cash chance is words, green at lean
    highlight = {(rng, v[0]) for rng, kind, v in client.rules if kind == "CUSTOM_FORMULA"}
    assert (f"{cash}11", '=$A$11="Cash"') in highlight and (f"{top1}11", '=$A$11="GPP"') in highlight
    formats = dict(client.formats)
    assert all(formats[f"{c}11"]["numberFormat"]["pattern"] == "0.0" for c in (typical, big))
    assert formats[f"{cash}11"]["wrapStrategy"] == "WRAP"  # the band over the record, two lines
    assert formats[f"{top1}11"]["numberFormat"]["type"] == "PERCENT"
    assert all(formats[f"{c}12"]["textFormat"]["fontSize"] == 8 for c in _slot_letters())  # the labels
    assert "backgroundColor" in formats["A11"]  # the pale-yellow input look


def test_label_notes_land_on_the_first_lineups_remaining_row():
    client = _ScoreboardClient()
    assert sls.apply_label_notes(client, "Lineups", header_row=1, name_blocks=BLOCKS, target=190.0) == 4
    assert [cell for cell, _ in client.notes] == [f"{c}12" for c in _slot_letters()]


def test_lineup_types_reads_column_a_of_each_total_row_and_blank_means_both():
    class C:
        def batch_read_ranges(self, specs):
            assert [s[1] for s in specs] == ["A11", "A24"]
            return [[["Cash"]], [[]]]

    assert sls.lineup_types(C(), "Lineups", BLOCKS) == ["Cash", ""]


def test_the_late_swap_goal_is_the_flag_else_the_lineups_marker_else_cash():
    assert sls.resolve_goal(None, "GPP") == "gpp" and sls.resolve_goal(None, "Cash") == "cash"
    assert sls.resolve_goal(None, "") == "cash"  # no lineup is marked Cash: a blank one still is
    assert sls.resolve_goal(None, "", cash_marked=True) == "gpp"  # one is: a blank one is not (expert review)
    assert sls.resolve_goal("cash", "", cash_marked=True) == "cash"  # the flag still wins
    assert sls.resolve_goal("cash", "GPP") == "cash" and sls.resolve_goal("gpp", "") == "gpp"  # the flag wins


class _EmptyLineupsClient(FakeClient):
    """No lineup has a player; `stale` is what the four sim columns still hold from an earlier sync."""

    def __init__(self, stale=None, labels=None):
        super().__init__([None, None])
        self.stale = stale
        self.shown_labels = labels  # what the first Remaining row (row 12) currently says

    def read_range(self, tab, rng):
        if rng.startswith("A"):  # the header row
            return [self.header]
        # the scoreboard's columns from row 2: lineup 1's Total row is 11, its Remaining row 12
        rows = [[""] * 4 for _ in range(30)]
        rows[11 - 2] = list(self.stale or [""] * 4)
        rows[12 - 2] = list(self.shown_labels or [""] * 4)
        return rows


def test_a_sync_with_no_players_on_any_lineup_writes_nothing_at_all():
    """Week 5's Lineups was empty and the sync still wrote ~40 ranges (and once hung there)."""
    client = _EmptyLineupsClient(labels=sls.labels())  # the labels are already the current wording
    message = _run(client)
    assert isinstance(message, str) and "no lineup has players yet" in message
    assert client.updates == {} and client.single == [] and client.notes == []


@pytest.mark.parametrize(
    "older", [["Median", "p90", "P(cash)", "P(190+)"], ["Typical", "Big night", "Cash %", "190+ %"]]
)
def test_an_older_wording_on_the_labels_is_replaced_even_when_no_lineup_has_players(older):
    """The Week 6 renames (Median -> Typical ..., then 190+ % -> Top 1%) must reach a sheet whose lineups are
    still empty."""
    client = _EmptyLineupsClient(labels=older)
    message = _run(client)
    assert isinstance(message, str) and "labels updated" in message
    assert _scoreboard(client.updates, 12) == ["Typical", "Big night", "Cash chance", "Top 1%"]
    assert _scoreboard(client.updates, 25) == ["Typical", "Big night", "Cash chance", "Top 1%"]
    assert client.notes  # and their notes


def test_write_labels_puts_the_current_wording_on_every_remaining_row_and_nothing_else():
    """`polish` runs it: the template never syncs, so its `190+ %` labels only change here."""
    client = _EmptyLineupsClient(labels=["Typical", "Big night", "Cash %", "190+ %"])
    message = sls.write_labels(client, "Lineups", header_row=1, name_blocks=BLOCKS)
    for _start, end in BLOCKS:
        assert _scoreboard(client.updates, end + 2) == sls.labels()
        assert _scoreboard(client.updates, end + 1) == [None] * 4  # the Total row is not touched
    assert "labels written" in message and client.single == [] and client.notes == []


def test_the_scoreboard_is_found_by_label_wherever_the_columns_sit():
    """Everything that reads the four numbers goes through `sim_slots` (header names), so moving the run, as
    the shadow-projection columns did, changes nothing but where the letters land."""
    base = ["Name", "Pos.", "Team", "Opp.", "DK Sal", "Pts"]
    for header in (
        [*base, "AggPts", "CalPts", "CashOwn", "GppOwn", *sls.SIM_SLOT_HEADERS, "Edge ↗"],
        [
            *base,
            "AggPts",
            "CalPts",
            "EspnPts",
            "PropPts",
            "CashOwn",
            "GppOwn",
            *sls.SIM_SLOT_HEADERS,
            "Edge ↗",
        ],
        ["Note", *base, "x", "y", "z", "CashOwn", "GppOwn", *sls.SIM_SLOT_HEADERS],
    ):
        slots = sls.sim_slots(header)
        assert slots is not None and [header[i] for i in slots] == list(sls.SIM_SLOT_HEADERS)
        client = _ScoreboardClient()
        client.header = header
        assert sls.write_labels(client, "Lineups", header_row=1, name_blocks=BLOCKS)
        assert _scoreboard_in(client.updates, 12, slots) == sls.labels()
        assert sls.apply_label_notes(client, "Lineups", header_row=1, name_blocks=BLOCKS, target=190.0) == 4
        assert [cell for cell, _ in client.notes] == [f"{column_letter(i)}12" for i in slots]
    # the four need not touch; a missing or doubled one is not a scoreboard
    split = [*base, "CashOwn", "GppOwn", sls.SIM_SLOT_HEADERS[0], "EspnPts", *sls.SIM_SLOT_HEADERS[1:]]
    assert [split[i] for i in sls.sim_slots(split)] == list(sls.SIM_SLOT_HEADERS)
    assert sls.sim_slots([*base, *sls.SIM_SLOT_HEADERS[:3]]) is None
    assert sls.sim_slots([*base, *sls.SIM_SLOT_HEADERS, "Avail"]) is None


def test_old_numbers_left_on_cleared_lineups_are_blanked_not_skipped():
    client = _EmptyLineupsClient(stale=["150.2", "180.1", "0.5", "0.04"])
    report = _run(client)
    assert report.simulated == 0 and client.updates  # the blanks are written
    letters = _slot_letters()
    assert client.updates[f"{letters[0]}11:{letters[-1]}11"] == [["", "", "", ""]]


def test_polish_draws_the_scoreboard_after_the_totals_rows_wipe_column_a():
    """Week 5: the Cash / GPP marker was missing on every Total row. `polish_lineups_totals_rows` clears the
    typo-guard dropdown and the fill from column A of each Total row, and the scoreboard (which puts the
    marker there) ran BEFORE it, so the marker never survived a polish."""
    import inspect

    import dfs.cli

    source = inspect.getsource(dfs.cli.sheets_polish)
    assert source.index("polish_lineups_totals_rows(") < source.index("format_sim_columns(")


def test_the_cash_chance_is_the_pages_band_and_record_never_a_percentage():
    from types import SimpleNamespace

    stats = SimpleNamespace(quantiles={0.5: 131.44, 0.9: 162.0}, p_cash=0.61, p_gpp=0.01234)
    calibrated = SimpleNamespace(display_field=object(), small=False)
    row = sls._values_for(stats, (19, 33), calibrated, 11, "A")
    assert row == [131.4, 162.0, "lean\n19 of 33", '=IF($A$11="Cash","–",0.0123)']
    stats.p_cash = 0.30
    assert sls._values_for(stats, None, calibrated, 11, "A")[2] == "under\nnone scored"
    # the page gives no word without the calibrated line, or on a small slate
    for lines in (None, SimpleNamespace(display_field=None, small=False)):
        assert sls._values_for(stats, (19, 33), lines, 11, "A")[2] == "no band\n19 of 33"
    small = SimpleNamespace(display_field=object(), small=True)
    assert sls._values_for(stats, (19, 33), small, 11, "A")[2] == "no band\n19 of 33"


# --- the Total row: the scoreboard and the ownership sums share it without a collision -------------------


class _TotalsRecorder:
    """Just enough client for `polish_lineups_totals_rows`: records every single-cell write in order."""

    def __init__(self, header):
        self.header = header
        self.writes: list[tuple[str, list[list]]] = []

    def tab_exists(self, tab):
        return True

    def read_range(self, tab, rng):
        return [self.header]

    def update_range(self, tab, rng, rows):
        self.writes.append((rng, rows))

    def format_range(self, tab, rng, fmt):
        pass

    def clear_data_validation(self, tab, rng):
        pass


def _apply(grid: dict, key: str, rows: list[list]) -> None:
    """Write one `A1` / `A1:B1` range of values into `grid[(row, column index)]`."""
    import re

    m = re.fullmatch(r"([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?", key)
    assert m, key
    col, row = _index(m.group(1)), int(m.group(2))
    for r, line in enumerate(rows):
        for c, value in enumerate(line):
            grid[(row + r, col + c)] = value


def _sum_of(grid: dict, formula: str):
    import re

    m = re.fullmatch(r"=SUM\(([A-Z]+)(\d+):\1(\d+)\)", formula)
    assert m, formula
    col = _index(m.group(1))
    return sum(grid.get((r, col), 0) for r in range(int(m.group(2)), int(m.group(3)) + 1))


@pytest.mark.parametrize("sim_first", [True, False])
def test_each_total_row_sums_cashown_gppown_and_own_while_the_scoreboard_sits_in_its_own_columns(sim_first):
    """Both writers run on one sheet, in either order: every Total cell ends up holding what its header says,
    found by header name, and no cell is written by both."""
    from dfs.sheet_style import polish_lineups_totals_rows

    block_a = FULL_A  # block 1 is built; block 2 is not
    sim = FakeClient([block_a, None])
    report = _run(sim)
    assert report.simulated == 1
    recorder = _TotalsRecorder(list(HEADER))
    polish_lineups_totals_rows(recorder, "Lineups", header_row=1, name_blocks=BLOCKS, salary_cap=50000)

    column = {h: i for i, h in enumerate(HEADER)}
    grid: dict = {}
    for start, end in BLOCKS:  # the nine players' own numbers: 0.10 .. 0.18 CashOwn, 0.01 .. GppOwn, ...
        for r in range(start, end + 1):
            n = r - start + 1
            grid[(r, column["CashOwn"])] = n / 10
            grid[(r, column["GppOwn"])] = n / 100
            grid[(r, column["Own%"])] = n / 50

    sim_writes = [(k, v) for k, v in sim.updates.items()]
    sheet_writes = [(k, v) for k, v in recorder.writes]
    order = [sim_writes, sheet_writes] if sim_first else [sheet_writes, sim_writes]
    written_by: dict[tuple[int, int], set[str]] = {}
    for source, writes in zip(("sim", "sheet"), (sim_writes, sheet_writes), strict=True):
        probe: dict = {}
        for key, rows in writes:
            _apply(probe, key, rows)
        for cell in probe:
            written_by.setdefault(cell, set()).add(source)
    for writes in order:
        for key, rows in writes:
            _apply(grid, key, rows)

    for start, end in BLOCKS:
        total = end + 1
        for name in ("CashOwn", "GppOwn", "Own%"):
            assert (
                grid[(total, column[name])]
                == f"=SUM({column_letter(column[name])}{start}:{column_letter(column[name])}{end})"
            )
            assert written_by[(total, column[name])] == {"sheet"}  # the scoreboard never writes here
            expected = sum(grid[(r, column[name])] for r in range(start, end + 1))
            assert _sum_of(grid, grid[(total, column[name])]) == pytest.approx(expected)
        for h in sls.SIM_SLOT_HEADERS:  # the scoreboard's cells: written by the simulator alone
            assert written_by[(total, column[h])] == {"sim"}
            assert written_by[(end + 2, column[h])] == {"sim"}
    # block 1's numbers are the lineup's; block 2 (unbuilt) is blank; the labels sit under them
    typical, big_night, cash_chance, top1 = (grid[(11, column[h])] for h in sls.SIM_SLOT_HEADERS)
    assert typical > 0 and big_night > typical and cash_chance.startswith("no band")
    assert str(top1).startswith("=IF(")
    assert [grid[(12, column[h])] for h in sls.SIM_SLOT_HEADERS] == sls.labels()
    assert [grid[(24, column[h])] for h in sls.SIM_SLOT_HEADERS] == ["", "", "", ""]
    # nothing is left in the cells the scoreboard used to occupy (Remaining row of CashOwn / GppOwn is blank)
    assert grid.get((12, column["CashOwn"]), "") == "" and grid.get((12, column["GppOwn"]), "") == ""
