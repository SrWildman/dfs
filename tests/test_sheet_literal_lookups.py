"""The sheet's hand-built lookups (December batch item 3): the header form asks only for headers the writers
write, holds no typed column number, and spans exactly the writer's columns; the legacy VLOOKUPs it replaces
are what the sheet holds today (their typed numbers still land on the columns they mean)."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pandas as pd
import pytest

from dfs import sheet_literal_lookups as sll
from dfs.sheets import column_letter
from dfs.sources import rotowire_odds, tffb_projections, tffb_sos

ROOT = Path(__file__).parent.parent


def _odds_header_rows() -> list[list[str]]:
    row = {"team": "T", "date": "D", "moneyline": "M", "spread": "S", "total": "O", "team_points": "P"}
    return rotowire_odds.RotowireOddsSource().to_sheet_rows(pd.DataFrame([row]))


def test_the_column_lists_are_the_writers_own():
    assert list(sll.TFFB_COLUMNS) == tffb_projections.SHEET_COLUMNS
    rows = _odds_header_rows()
    assert (list(sll.ODDSRAW_HEADER_1), list(sll.ODDSRAW_HEADER_2)) == (rows[0], rows[1])
    assert len(sll.ODDSRAW_HEADER_1) == len(rotowire_odds.ODDSRAW_COLUMNS)
    row = {"name": "N", "team": "T", "overall_rank": 1, "opponent_avg": 2.0}
    assert tuple(tffb_sos._row_to_record(row, 12, "QB")) == sll.SOS_COLUMNS


def test_the_sos_tabs_are_the_configured_names():
    mappings = tomllib.loads((ROOT / "config.example.toml").read_text())["google_sheets"]["tab_mappings"]
    by_position = {"QB": "sos_qb", "RB": "sos_rb", "WR": "sos_wr", "TE": "sos_te", "DST": "sos_dst"}
    assert {p: mappings[k] for p, k in by_position.items()} == sll.SOS_TABS


HEADERS = {
    sll.TFFB_TAB: sll.TFFB_COLUMNS,
    sll.ODDSRAW: sll.ODDSRAW_HEADER_1,
    sll.ODDS_FINAL: sll.ODDS_FINAL_COLUMNS,
    sll.SOS_COMB: ("", "", *sll.SOS_TABS),
    **{tab: sll.SOS_COLUMNS for tab in sll.SOS_TABS.values()},
}


@pytest.mark.parametrize("lookup", sll.ALL_LOOKUPS, ids=lambda lu: f"{lu.tab}.{lu.header}")
def test_the_header_form_has_no_typed_number_and_reads_a_header_written_once(lookup):
    formula = lookup.formula_at(lookup.first_row)
    assert sll.vlookups(formula) == [] and "HLOOKUP" not in formula
    for tab, header in lookup.reads:
        count = list(HEADERS[tab]).count(header)
        assert count == 1, f"{tab} has {header!r} {count} times"
        if lookup.header != "OppPosRank":  # OppPosRank asks for the player's position, not a literal
            assert f'"{header}"' in formula


@pytest.mark.parametrize("lookup", sll.ALL_LOOKUPS, ids=lambda lu: f"{lu.tab}.{lu.header}")
def test_each_range_spans_exactly_the_writers_columns(lookup):
    formula = lookup.formula_at(lookup.first_row)
    spans = re.findall(r"([A-Za-z]+)!\$A:\$([A-Z]+)", formula)
    for tab, last in spans:
        assert last == column_letter(len(HEADERS[tab]) - 1), f"{tab} spans to {last}"
    assert spans or lookup.header == "OppPosRank"


def test_the_key_columns_are_found_by_their_own_headers():
    assert {"Name", "Team"} <= set(sll.TFFB_COLUMNS)
    assert 'IF($B2="DST","Team","Name")' in sll.PLAYER_POOL_RAW_LOOKUPS[0].formula_at(2)
    assert sll.ODDSRAW_HEADER_2[0] == "Team" and "oddsraw!$A$2:$I$2" in sll.ODDS_FINAL_LOOKUPS[0].formula_at(
        2
    )
    assert sll.SOS_COLUMNS[0] == "Team"


def test_rows_are_filled_in_and_both_forms_are_told_apart():
    pts = sll.PLAYER_POOL_RAW_LOOKUPS[0]
    assert "$A17" in pts.formula_at(17) and "$B17" in pts.formula_at(17) and "{r}" not in pts.formula_at(17)
    assert sll.kind(pts, 17, pts.formula_at(17)) == "header"
    assert sll.kind(pts, 17, pts.legacy_at(17)) == "legacy"
    assert sll.kind(pts, 17, pts.legacy_at(18)) == "other"  # the row below's formula is not this row's
    assert sll.kind(pts, 17, "  ") == "blank" and sll.kind(pts, 17, None) == "blank"


# -- the legacy forms: what the sheet holds today ------------------------------------------------------------

LEGACY_TARGETS = {
    sll.TFFB_TAB: list(sll.TFFB_COLUMNS),
    sll.ODDS_FINAL: list(sll.ODDS_FINAL_COLUMNS),
    sll.ODDSRAW: list(rotowire_odds.ODDSRAW_COLUMNS),
    **{tab: list(sll.SOS_COLUMNS) for tab in sll.SOS_TABS.values()},
}
# The header the header form asks for -> what the legacy column number must land on in the writer's list.
LEGACY_MEANS = {
    "ProjPts": "ProjPts",
    "Ceiling": "Ceiling",
    "ProjOwn": "ProjOwn",
    "Venue": "Venue",
    "O/U": "O/U",
    "Spread": "Spread",
    "Implied": "Implied",
    "Cover": "spread",
    "Total Points": "total",
    "Team Points": "team_points",
    "Rank": "Rank",
}


@pytest.mark.parametrize(
    "lookup",
    [lu for lu in sll.ALL_LOOKUPS if lu.header != "OppPosRank"],
    ids=lambda lu: f"{lu.tab}.{lu.header}",
)
def test_the_legacy_vlookup_reads_the_same_column_the_header_form_names(lookup):
    hits = sll.vlookups(lookup.legacy_at(lookup.first_row))
    assert hits
    ((_, header),) = lookup.reads
    for hit in hits:
        assert LEGACY_TARGETS[hit.target][hit.column] == LEGACY_MEANS[header]


def test_vlookups_reads_quoted_tabs_and_both_dollar_styles():
    (hit,) = sll.vlookups("=VLOOKUP(A2,'Some Tab'!B:$E,3,FALSE)")
    assert (hit.target, hit.first, hit.index, hit.column) == ("Some Tab", "B", 3, 3)
