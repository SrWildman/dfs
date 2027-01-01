"""The sheet's hand-built lookups, by header (December batch item 3, audit item 5).

Google Sheets shifts a range reference when a column moves, but never the integer index inside
`VLOOKUP(key, range, n, false)` (CONTRIBUTING.md's "central hazard"; the Phase 8 incident was exactly this,
on PlayerPoolRaw). These formulas were built by hand on the sheet, not by this repo. Plan D item 7 pinned
them (a test tied each typed number to the writer's column order, and `dfs doctor` checked the sheet still
held them). This module replaces the typed numbers with header lookups:

    INDEX(<tab>, MATCH(<key>, <key column, by header>, 0), MATCH("<header>", <header row>, 0))

so a column moved, inserted or reordered by a writer is still found by its name. Where the key column has
no header (oddsFinal's team abbreviation, SoSComb's), it stays a column reference, which Sheets shifts with
the sheet; those two tabs are hand-built and no writer moves their columns. A missing key or header reads
`#N/A`, exactly as the VLOOKUP did.

Each `HeaderLookup` holds both forms per row (`legacy_at`, `formula_at`): `dfs setup header-lookups`
(`sheet_header_lookups`) rewrites a cell only when it still holds the legacy formula, and checks that every
resolved value is unchanged afterwards. `dfs doctor` (check `literal-lookups`) checks the first formula row
of each holds the header form, and names the legacy form as "run `dfs setup header-lookups`". A form that
read the wrong value (`HeaderLookup.wrong`: OppPosRank keyed on `Opp.`) is rewritten too; its number is meant
to change, so it is checked against SoSComb's own cells instead.

The width of each looked-up range (`$A:$O` on TFFBOptoRaw) comes from the writer's own column list
(`TFFB_COLUMNS` is `tffb_projections.SHEET_COLUMNS`, `ODDSRAW_HEADER_1` / `_2` are what
`rotowire_odds.RotowireOddsSource.to_sheet_rows` writes, `SOS_COLUMNS` what `tffb_sos` writes; tests keep
them equal), and a test checks every header these formulas ask for is one that writer writes.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from dfs.sheets import column_index, column_letter

PLAYER_POOL_RAW = "PlayerPoolRaw"
TFFB_TAB = "TFFBOptoRaw"
ODDS_FINAL = "oddsFinal"
ODDSRAW = "oddsraw"
SOS_COMB = "SoSComb"
FORMULA_ROW = (
    2  # PlayerPoolRaw's and oddsFinal's first formula row (SoSComb's is 3: row 2 holds typed numbers)
)

TFFB_COLUMNS = (
    "Id", "Name", "Position", "Team", "ProjPts", "ProjOwn", "Opp", "Salary", "Ceiling", "ImpPts", "OU",
    "Spread", "Game", "GameStart", "Venue",
)  # fmt: skip
# oddsraw's two header rows: row 1 names the market, row 2 the line. The values are found by row 1 ("Cover"
# is the spread), the key by row 2 ("Team").
ODDSRAW_HEADER_1 = (
    "", "", "Win", "Cover", "Total Points", "Total Touchdowns", "Team Points", "Team TDs", "Team TDs",
)  # fmt: skip
ODDSRAW_HEADER_2 = (
    "Team", "Date", "Moneyline", "Spread", "Over-Under", "Over-Under", "Over-Under", "Over-Under",
    "Over-Under",
)  # fmt: skip
# oddsFinal (hand-built): A the team nickname, B its abbreviation (no header), then the three lookups.
ODDS_FINAL_COLUMNS = ("", "", "Spread", "O/U", "Implied")
SOS_COLUMNS = ("Team", "Team.1", "Rank", "FPA", "Opp")
# SoSComb's position columns (row 1, C onward) and the SoS tab each reads (`[google_sheets.tab_mappings]`
# sos_qb .. sos_dst, as the sheet names them).
SOS_TABS = {"QB": "SoSQB", "RB": "SoSRB", "WR": "SoSWr", "TE": "SoSTE", "DST": "SoSDef"}


def _keyed(
    tab: str,
    columns: Sequence[str],
    key_cell: str,
    key_header: str,
    value_header: str,
    *,
    key_row: int = 1,
    value_row: int = 1,
) -> str:
    """The value under `value_header` on the row whose `key_header` column holds `key_cell`; both columns
    found by header (`key_header` is an expression: a quoted name, or an `IF(...)` choosing one)."""
    last = column_letter(len(columns) - 1)
    table = f"{tab}!$A:${last}"
    key_head = f"{tab}!$A${key_row}:${last}${key_row}"
    value_head = f"{tab}!$A${value_row}:${last}${value_row}"
    if key_head == value_head:
        return (
            f"LET(t,{table},h,{value_head},"
            f'INDEX(t,MATCH({key_cell},INDEX(t,0,MATCH({key_header},h,0)),0),MATCH("{value_header}",h,0)))'
        )
    return (
        f"LET(t,{table},INDEX(t,MATCH({key_cell},INDEX(t,0,MATCH({key_header},{key_head},0)),0),"
        f'MATCH("{value_header}",{value_head},0)))'
    )


def _tffb(value_header: str) -> str:
    """PlayerPoolRaw's TFFB lookup: a DST by `Team` (DraftKings names a defense by its team), anyone else by
    `Name`, as the two VLOOKUPs did."""
    return _keyed(TFFB_TAB, TFFB_COLUMNS, "$A{r}", 'IF($B{r}="DST","Team","Name")', value_header)


def _odds_final(value_header: str) -> str:
    last = column_letter(len(ODDS_FINAL_COLUMNS) - 1)
    return (
        f"INDEX({ODDS_FINAL}!$A:${last},MATCH($C{{r}},{ODDS_FINAL}!$B:$B,0),"
        f'MATCH("{value_header}",{ODDS_FINAL}!$A$1:${last}$1,0))'
    )


def _oddsraw(value_header: str) -> str:
    return _keyed(ODDSRAW, ODDSRAW_HEADER_1, "$A{r}", '"Team"', value_header, key_row=2, value_row=1)


def _opp_pos_rank(team_cell: str) -> str:
    return (
        f"=LET(c,MATCH($B{{r}},{SOS_COMB}!$C$1:$G$1,0),IF(ISERROR(c),c,"
        f"INDEX({SOS_COMB}!$C:$G,MATCH({team_cell},{SOS_COMB}!$B:$B,0),c)))"
    )


@dataclass(frozen=True)
class HeaderLookup:
    tab: str  # where the formula lives
    header: str  # the column it sits under there (row 1)
    legacy: str  # the hand-typed VLOOKUP it replaces, `{r}` for the row
    formula: str  # the header lookup, `{r}` for the row
    reads: tuple[tuple[str, str], ...]  # (tab, header) each lookup in it reads, for the tests
    first_row: int = FORMULA_ROW
    wrong: tuple[str, ...] = ()  # earlier forms that read the WRONG value, so a rewrite changes the number

    def legacy_at(self, row: int) -> str:
        return self.legacy.replace("{r}", str(row))

    def formula_at(self, row: int) -> str:
        return self.formula.replace("{r}", str(row))

    def wrong_at(self, row: int) -> tuple[str, ...]:
        return tuple(w.replace("{r}", str(row)) for w in self.wrong)


PLAYER_POOL_RAW_LOOKUPS = (
    HeaderLookup(
        PLAYER_POOL_RAW,
        "Pts",
        '=IF($B{r}="DST",VLOOKUP($A{r},TFFBOptoRaw!$D:F,2,false),VLOOKUP($A{r},TFFBOptoRaw!$B:F,4,false))',
        "=" + _tffb("ProjPts"),
        ((TFFB_TAB, "ProjPts"),),
    ),
    HeaderLookup(
        PLAYER_POOL_RAW,
        "Ceil",
        '=IF($B{r}="DST",VLOOKUP($A{r},TFFBOptoRaw!$D:I,6,false),VLOOKUP($A{r},TFFBOptoRaw!$B:I,8,false))',
        "=" + _tffb("Ceiling"),
        ((TFFB_TAB, "Ceiling"),),
    ),
    HeaderLookup(
        PLAYER_POOL_RAW,
        "Own%",
        '=(IF($B{r}="DST",VLOOKUP($A{r},TFFBOptoRaw!$D:F,3,false),VLOOKUP($A{r},TFFBOptoRaw!$B:F,5,false))/100)',
        "=" + _tffb("ProjOwn") + "/100",
        ((TFFB_TAB, "ProjOwn"),),
    ),
    HeaderLookup(
        PLAYER_POOL_RAW,
        "Venue",
        '=IF($B{r}="DST",VLOOKUP($A{r},TFFBOptoRaw!$D:O,12,false),VLOOKUP($A{r},TFFBOptoRaw!$B:O,14,false))',
        "=" + _tffb("Venue"),
        ((TFFB_TAB, "Venue"),),
    ),
    HeaderLookup(
        PLAYER_POOL_RAW,
        "O/U",
        "=VLOOKUP($C{r},oddsFinal!$B:$E,3,false)",
        "=" + _odds_final("O/U"),
        ((ODDS_FINAL, "O/U"),),
    ),
    HeaderLookup(
        PLAYER_POOL_RAW,
        "Spread",
        "=VLOOKUP($C{r},oddsFinal!$B:$E,2,false)",
        "=" + _odds_final("Spread"),
        ((ODDS_FINAL, "Spread"),),
    ),
    HeaderLookup(
        PLAYER_POOL_RAW,
        "Team Implied",
        "=VLOOKUP($C{r},oddsFinal!$B:$E,4,false)",
        "=" + _odds_final("Implied"),
        ((ODDS_FINAL, "Implied"),),
    ),
    HeaderLookup(
        PLAYER_POOL_RAW,
        "OppPosRank",
        # The legacy form took the column number for the player's position from SoSComb's typed row 2. The
        # position is matched first and its error returned as is: on a blank row (Pos. blank, Opp. #VALUE!)
        # the VLOOKUP read #N/A, and so does this, so an IFNA reading the column still sees #N/A there.
        # Keyed on `Team` ($C): TFFB's row for a team is the defense THAT TEAM faces this week (2026-12-31).
        # Both earlier forms keyed on `Opp.` ($D), which reads the schedule of the other team.
        "=VLOOKUP($C{r},SoSComb!$B:$G,HLOOKUP($B{r},SoSComb!$C$1:$G$2,2,false),false)",
        _opp_pos_rank("$C{r}"),
        tuple((SOS_COMB, position) for position in SOS_TABS),
        wrong=(
            "=VLOOKUP($D{r},SoSComb!$B:$G,HLOOKUP($B{r},SoSComb!$C$1:$G$2,2,false),false)",
            _opp_pos_rank("$D{r}"),
        ),
    ),
)

ODDS_FINAL_LOOKUPS = (
    HeaderLookup(
        ODDS_FINAL,
        "Spread",
        "=VLOOKUP($A{r},oddsraw!$A:$J,4,false)",
        "=" + _oddsraw("Cover"),
        ((ODDSRAW, "Cover"),),
    ),
    HeaderLookup(
        ODDS_FINAL,
        "O/U",
        "=VLOOKUP($A{r},oddsraw!$A:$J,5,false)",
        "=" + _oddsraw("Total Points"),
        ((ODDSRAW, "Total Points"),),
    ),
    HeaderLookup(
        ODDS_FINAL,
        "Implied",
        "=VLOOKUP($A{r},oddsraw!$A:$J,7,false)",
        "=" + _oddsraw("Team Points"),
        ((ODDSRAW, "Team Points"),),
    ),
)

SOS_COMB_LOOKUPS = tuple(
    HeaderLookup(
        SOS_COMB,
        position,
        f"=VLOOKUP($A{{r}},{tab}!$A:$C,3,false)",
        "=" + _keyed(tab, SOS_COLUMNS, "$A{r}", '"Team"', "Rank"),
        ((tab, "Rank"),),
        first_row=3,
    )
    for position, tab in SOS_TABS.items()
)

ALL_LOOKUPS = PLAYER_POOL_RAW_LOOKUPS + ODDS_FINAL_LOOKUPS + SOS_COMB_LOOKUPS
LOOKUP_TABS = (ODDS_FINAL, SOS_COMB, PLAYER_POOL_RAW)  # upstream first


def lookups_for(tab: str) -> tuple[HeaderLookup, ...]:
    return tuple(lu for lu in ALL_LOOKUPS if lu.tab == tab)


def kind(lookup: HeaderLookup, row: int, found: object) -> str:
    """What a cell holds: `header` (the right form), `legacy` (the typed VLOOKUP), `wrong` (an earlier form
    that read the wrong value), `blank` or `other`."""
    text = str(found if found is not None else "").strip()
    if not text:
        return "blank"
    if text == lookup.formula_at(row):
        return "header"
    if text == lookup.legacy_at(row):
        return "legacy"
    if text in lookup.wrong_at(row):
        return "wrong"
    return "other"


# -- typed column numbers in a formula -----------------------------------------------------------------------

_VLOOKUP = re.compile(
    r"VLOOKUP\(\s*[^,]+,\s*'?([A-Za-z0-9 _%]+?)'?!\$?([A-Z]+):\$?([A-Z]+)\s*,\s*(\d+)\s*,", re.IGNORECASE
)


@dataclass(frozen=True)
class Hit:
    target: str  # the tab looked up
    first: str  # the range's first column letter
    index: int  # the typed column number

    @property
    def column(self) -> int:
        """0-based column of the target tab the lookup returns."""
        return column_index(self.first) + self.index - 1


def vlookups(formula: str) -> list[Hit]:
    """Every `VLOOKUP(key, Tab!X:Y, n, ...)` with a typed column number in `formula`."""
    return [Hit(m.group(1), m.group(2), int(m.group(4))) for m in _VLOOKUP.finditer(formula)]
