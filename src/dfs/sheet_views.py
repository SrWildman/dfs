"""Read-only view tabs built on top of what the sheet already holds:
Board, Slate Grid, Exposure and Movement.

Every tab here is additive and derived. They read EdgeRaw / GamesRaw /
WeatherRaw / Lineups through formulas and are written to by nothing --
not by `dfs sync`, not by `link-edge`, not by `weekly_reset`. No existing
cell, column, row or tab is touched when these are created, so none of the
hardcoded positions elsewhere in the codebase can be invalidated by them.

Like `sheet_style.py`, EdgeRaw column references are derived from
`derived.EDGE_COLUMNS` rather than written as literal letters, so a change
to that list moves these formulas with it instead of silently pointing them
at the wrong column.

Re-runnable: each builder overwrites its own tab. The one piece of typed user input across all four,
Exposure's Target column, is read back and restored before the rewrite, so re-running never costs it.
(`LINEUP_COUNT_CELL` below was a second typed input until 2026-10-20; a formula counts it now.)
"""

from __future__ import annotations

import pandas as pd

from dfs import edge_finder_tab as eft
from dfs import sheet_pool_cells as pc
from dfs.derived import (
    EDGE_SHEET_ORDER,
    SHOOTOUT_TOTAL_THRESHOLD,
    VAL_ADJ_ROSTERABLE_TOP_N,
    VS_PRICE,
    edge_sheet_letter,
    edge_vlookup_index,
)
from dfs.gps_check import GPS_IMPLIED_MISMATCH_PTS
from dfs.sheet_columns import PLAYER_POOL_COLUMN_ORDER
from dfs.sheet_lineup_keys import LINEUP_KEY_HEADER
from dfs.sheets import SheetsClient, column_letter
from dfs.sources.edge import POOL_COLUMN, _canonical_id
from dfs.sources.nflverse_games import GAMES_COLUMNS
from dfs.sources.nflverse_pbp import TEAM_METRIC_COLUMNS
from dfs.sources.tffb_gps import GPS_COLUMNS
from dfs.sources.weather import WEATHER_COLUMNS
from dfs.weekly_reset import LINEUPS_NAME_BLOCKS, PLAYER_POOL_HEADER_ROW, PLAYER_POOL_NAME_BLOCKS

# PROMPT_BOARD_FIXES.md item 1: GamesRaw's own column order, for anything
# that needs a GamesRaw letter without hardcoding one -- `GAMES_COLUMNS`
# is keyed by nflverse's raw field name; this is keyed by the tab's own
# header text (what every caller here actually has in hand), in the same
# order.
_GAMES_HEADER = list(GAMES_COLUMNS.values())


def _games_col(name: str) -> str:
    if name not in _GAMES_HEADER:
        raise KeyError(f"{name!r} is not in GAMES_COLUMNS -- cannot build a view referencing it.")
    return column_letter(_GAMES_HEADER.index(name))


BOARD_TAB = "Board"
SLATE_TAB = "Slate Grid"
EXPOSURE_TAB = "Exposure"
MOVEMENT_TAB = "Movement"

# How far down the source tabs the formulas look. EdgeRaw runs ~743 rows.
_EXPOSURE_ROWS = 180

# "How many lineups did you build": Exposure's own divisor, in H1 (row 1 is all column headers, A "Name"
# through G "vs Target", I "Slots filled"; H sits between G and I with nothing of its own). Originally a
# typed number (Phase 5A, on the pool deck; moved here in Phase 5-removal) that stayed at 6 while Week 6
# grew to 15 lineups, so Exposure showed a player in 9 of 15 lineups at 150% (2026-10-20). It is now a
# FORMULA, never typed: the number of Lineups name blocks that hold at least one player
# (`lineups_built_formula`), the same count the Week page divides by (`entries.SheetLineup.built`).
LINEUP_COUNT_CELL = "H1"


def _q(tab: str) -> str:
    """Quote a tab name for use in a formula if it needs it."""
    return f"'{tab}'" if (" " in tab or "-" in tab) else tab


def _col(name: str) -> str | None:
    if name not in EDGE_SHEET_ORDER:
        return None
    return edge_sheet_letter(name)


def _rng(edge_tab: str, name: str) -> str:
    """`EdgeRaw!$M$2:$M` for a named EdgeRaw column."""
    letter = _col(name)
    if letter is None:
        raise KeyError(f"{name!r} is not an EdgeRaw column -- cannot build a view referencing it.")
    return f"{_q(edge_tab)}!${letter}$2:${letter}"


def _gps_mismatch_formula(away_implied: str, home_implied: str, *, total_ref: str, spread_ref: str) -> str:
    """TRUE when either team's GPS worksheet implied total is more than
    `GPS_IMPLIED_MISMATCH_PTS` off its Vegas implied total, blank when GPS
    (or the line) is missing -- the sheet-side twin of
    `gps_check.find_gps_mismatches`. `spread_ref` is the SIGNED spread from the
    home team's perspective (positive = home favoured), so Vegas implied is
    (total - spread)/2 for the away team and (total + spread)/2 for home."""
    t = GPS_IMPLIED_MISMATCH_PTS
    return (
        f'IF(OR({away_implied}="",{home_implied}="",{total_ref}="",{spread_ref}=""),"",'
        f"OR(ABS({away_implied}-({total_ref}-{spread_ref})/2)>{t},"
        f"ABS({home_implied}-({total_ref}+{spread_ref})/2)>{t}))"
    )


def _edge_team_pair_mean(edge_tab: str, metric: str, away_ref: str, home_ref: str) -> str:
    """Mean of both teams' EdgeRaw value for `metric` (Pace/PROE/Expl%/GameEnv are per-team columns
    there, so both sides are looked up and averaged -- "combined per game"). The column letter and
    VLOOKUP index are derived from EDGE_COLUMNS, never typed. One helper for the Board's Slate
    shape and Slate Grid's game rows, so the two can never disagree."""
    e = _q(edge_tab)
    team_col = edge_sheet_letter("Team")
    metric_col = edge_sheet_letter(metric)
    idx = edge_vlookup_index(metric, "Team")
    return (
        f"IFERROR(AVERAGE("
        f"VLOOKUP({away_ref},{e}!${team_col}:${metric_col},{idx},FALSE),"
        f'VLOOKUP({home_ref},{e}!${team_col}:${metric_col},{idx},FALSE)),"")'
    )


# ---------------------------------------------------------------------------
# Board (Phase 6, Part 3 + 7.6 rebuild)
# ---------------------------------------------------------------------------

# One shared source of truth for the Board's row layout -- both
# `build_board` (what gets written) and `sheet_style.style_board` (how
# it's grouped/coloured) import these, so the two can't silently drift
# the way EdgeRaw's own column order once did (CONTRIBUTING.md's Phase 8
# postmortem). Every section is: one always-visible header row, one
# column-header row, then a collapsible body -- each row number computed
# from the one before it, never re-counted by hand.
BOARD_TITLE_ROW = 1
BOARD_BANNER_ROW = 2
BANNER_START_COL = 1  # the banner's label/value pairs start in B; A is the Pool gutter
BOARD_FRESHNESS_ROW = 3

# Sections, top to bottom (Sam's ruling, 2026-10-08: Slate shape first, then the pool's state, then the
# stacks): Slate shape, Queue, Pool check, Pool summary (with Your stacks), Chalk map, Stack
# candidates. Each is one always-visible
# header row, one column-header row, then the body. Every row number is computed from the one before it,
# never counted by hand.
BOARD_SLATE_HEADER_ROW = 5
BOARD_SLATE_COLHEADER_ROW = BOARD_SLATE_HEADER_ROW + 1
BOARD_SLATE_FIRST_ROW = BOARD_SLATE_COLHEADER_ROW + 1
BOARD_SLATE_ROWS = 16
BOARD_SLATE_LAST_ROW = BOARD_SLATE_FIRST_ROW + BOARD_SLATE_ROWS - 1
# PROMPT_BOARD_FIXES.md item 1: `Fav`/`Spread` inserted right after `Total` -- two columns, not one "KC -3.5"
# text cell, since text can't be colour-scaled. Round 5 item 5b: `PROE`/`Expl%`/`GameEnv` join `Pace`
# (each the mean of both teams' values) and item 5c dropped `Tot Δ`. Total stays the sort key.
# Column A is the Pool gutter (actions round, 2026-10-09): on a player row it is the live `Pool` dropdown; on
# a row that is not a single player (Slate shape, Pool summary, Your stacks, Stack candidates) it stays
# blank, no fill and no dropdown. Every table's header therefore starts with the gutter cell.
BOARD_GUTTER = ""
BOARD_POOL_HEADER = "Pool"
BOARD_SLATE_COLHEADER = [
    BOARD_GUTTER,
    "Matchup",
    "Total",
    "Fav",
    "Spread",
    "Pace",
    "PROE",
    "Expl%",
    "GameEnv",
    "Wind",
    "Shootout?",
    "GPS",
]

# The two player lists (Queue, Pool check) share one column layout: `Pool` (the live pool state and its
# dropdown) in the gutter, then the player, and the reason as text in E that overflows right across the empty
# F-H. The DraftKings id the Apps Script and the formulas find the player by sits in a hidden helper column
# (`BOARD_ID_COL`).
BOARD_LIST_COLHEADER = [BOARD_POOL_HEADER, "Player", "Pos", "Team", "", "", "", ""]
BOARD_QUEUE_COLHEADER = [BOARD_POOL_HEADER, "Player", "Pos", "Team", "What changed", "", "", ""]
BOARD_CHECK_COLHEADER = [BOARD_POOL_HEADER, "Player", "Pos", "Team", "Why", "", "", ""]
# Before the gutter the Queue read Player, Pos, Team, What changed in A:D with Pool and Set at H:I; a
# rebuild re-emits those rows in the new order (see `build_board`).
BOARD_QUEUE_COLHEADER_LEGACY = ["Player", "Pos", "Team", "What changed", "", "", "", "Pool", "Set"]
BOARD_LIST_POOL_COL = column_letter(BOARD_LIST_COLHEADER.index(BOARD_POOL_HEADER))
BOARD_LIST_NAME_COL = column_letter(BOARD_LIST_COLHEADER.index("Player"))
BOARD_LIST_REASON_INDEX = 4
BOARD_ID_HEADER = "Id"

BOARD_QUEUE_HEADER_ROW = BOARD_SLATE_LAST_ROW + 2
BOARD_QUEUE_COLHEADER_ROW = BOARD_QUEUE_HEADER_ROW + 1
BOARD_QUEUE_FIRST_ROW = BOARD_QUEUE_COLHEADER_ROW + 1
BOARD_QUEUE_ROWS = 20
BOARD_QUEUE_LAST_ROW = BOARD_QUEUE_FIRST_ROW + BOARD_QUEUE_ROWS - 1
BOARD_QUEUE_EMPTY = "No changes since the last sync for pooled players."

BOARD_CHECK_HEADER_ROW = BOARD_QUEUE_LAST_ROW + 2
BOARD_CHECK_COLHEADER_ROW = BOARD_CHECK_HEADER_ROW + 1
BOARD_CHECK_FIRST_ROW = BOARD_CHECK_COLHEADER_ROW + 1
BOARD_CHECK_ROWS = 10
BOARD_CHECK_LAST_ROW = BOARD_CHECK_FIRST_ROW + BOARD_CHECK_ROWS - 1
BOARD_CHECK_NOTHING = "Nothing in your pool looks worse than when you added it."
BOARD_CHECK_EMPTY_POOL = "Tick players into your pool to see this."
# What turns a pooled player into a Pool check row (PROMPT_USABILITY.md slice 4).
CHECK_AVAIL_STATUSES = ("OUT", "D", "Q", "IR")
CHECK_BUST_QUANTILE = 0.75  # Bust% at or above the top quartile of his position's rosterable pool
CHECK_CALPTS_BELOW_PROJPTS = 2.0  # CalPts at least this far below ProjPts
CHECK_FADE_CHIP = "FADE↓"

_POSITIONS = ("QB", "RB", "WR", "TE", "DST")
# DraftKings' classic roster: QB, 2 RB, 3 WR, TE, FLEX (a RB, WR or TE), DST. The fewest players of each
# position a pool needs to fill one lineup; Sam sets no per-position target (a week may want 2 QBs or 5),
# so the gap line says only what is missing to build a lineup at all.
ROSTER_MIN = {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "DST": 1}
ROSTER_FLEX_POSITIONS = ("RB", "WR", "TE")
ROSTER_MIN_FLEX_POOL = sum(ROSTER_MIN[p] for p in ROSTER_FLEX_POSITIONS) + 1

# Model likes, not in your pool (Week 6): the model's favourites (the Edge Finder's Cash add and GPP add /
# leverage players, `edge_finder_tab.favourites`) that are not in the pool yet, up to 6 Cash then up to 12
# GPP (Sam's counts), each with the live Pool dropdown. A formula over the Edge Finder's hidden favourites
# lists, so a pick makes the row go away at once. A player on both lists shows once, in the Cash part.
# Plan N item 15 (2026-11-06): ONE spill for both parts (hidden Id + its list in the next helper column), so
# the rows are always contiguous: with every Cash favourite pooled, the Cash part used to leave six blank rows
# above the GPP part. The first row after the list says how many qualified (`BOARD_LIKES_FEWER`).
BOARD_LIKES_COLHEADER = [BOARD_POOL_HEADER, "Player", "Pos", "Team", "Why", "", "", ""]
BOARD_LIKES_HEADER_ROW = BOARD_CHECK_LAST_ROW + 2
BOARD_LIKES_COLHEADER_ROW = BOARD_LIKES_HEADER_ROW + 1
BOARD_LIKES_FIRST_ROW = BOARD_LIKES_COLHEADER_ROW + 1
BOARD_LIKES_ROWS = 18  # the block's height; the list (`week_likes.MAX_ROWS`, 15) fits in it
BOARD_LIKES_CASH_ROWS = BOARD_LIKES_GPP_ROWS = (
    BOARD_LIKES_ROWS  # each list may fill the block, together they may not
)
BOARD_LIKES_LAST_ROW = BOARD_LIKES_FIRST_ROW + BOARD_LIKES_ROWS - 1
BOARD_LIKES_EMPTY = "Your pool already has every model favourite."
BOARD_LIKES_FEWER = (
    "Fewer than {total} qualify: {cash} Cash and {gpp} GPP; everyone else the data likes is in your pool."
)
LIKES_FAVOURITE_ROWS = 200  # how far down the Edge Finder's favourites columns the formulas read

BOARD_POOL_HEADER_ROW = BOARD_LIKES_LAST_ROW + 2
BOARD_POOL_GAP_ROW = BOARD_POOL_HEADER_ROW + 1
BOARD_PORTFOLIO_ROW = BOARD_POOL_GAP_ROW + 1
BOARD_POOL_COLHEADER_ROW = BOARD_PORTFOLIO_ROW + 1
BOARD_POOL_FIRST_ROW = BOARD_POOL_COLHEADER_ROW + 1
BOARD_POOL_POSITION_ROWS = len(_POSITIONS)
BOARD_POOL_LAST_ROW = BOARD_POOL_FIRST_ROW + BOARD_POOL_POSITION_ROWS - 1
BOARD_POOL_COLHEADER = [
    BOARD_GUTTER,
    "Pos",
    "Pooled",
    "Cash",
    "GPP",
    "Min Sal",
    "Max Sal",
    "Avg Sal",
    "Cheapest",
    "Cheapest Sal",
]
BOARD_POOL_COL = {name: column_letter(i) for i, name in enumerate(BOARD_POOL_COLHEADER) if name}
BOARD_STACKS_HEADER_ROW = BOARD_POOL_LAST_ROW + 2
BOARD_STACKS_COLHEADER_ROW = BOARD_STACKS_HEADER_ROW + 1
BOARD_STACKS_FIRST_ROW = BOARD_STACKS_COLHEADER_ROW + 1
BOARD_STACKS_ROWS = 8
BOARD_STACKS_LAST_ROW = BOARD_STACKS_FIRST_ROW + BOARD_STACKS_ROWS - 1
BOARD_STACKS_COLHEADER = [BOARD_GUTTER, "QB", "Team", "Opp", "Pass catchers", "Bring-back"]
BOARD_PORTFOLIO_PREFIX = "Portfolio:"
BOARD_PORTFOLIO_PLACEHOLDER = "Portfolio: fill the lineups on Lineups to see the odds (written by dfs sync)."

# Chalk map (Sam: "chalk map is important to still have", 2026-10-08): the highest-owned players per position,
# with what they cost and what they project, once ownership has published. Player rows (Pool and Set beside
# each, a hidden Id), so a chalk player is one click from the pool or from Remove.
BOARD_CHALK_HEADER_ROW = BOARD_STACKS_LAST_ROW + 2
BOARD_CHALK_COLHEADER_ROW = BOARD_CHALK_HEADER_ROW + 1
BOARD_CHALK_FIRST_ROW = BOARD_CHALK_COLHEADER_ROW + 1
BOARD_CHALK_POSITION_ROWS = {"QB": 4, "RB": 8, "WR": 8, "TE": 4, "DST": 4}  # Sam, 2026-10-08
BOARD_CHALK_ROWS = sum(BOARD_CHALK_POSITION_ROWS.values())
BOARD_CHALK_LAST_ROW = BOARD_CHALK_FIRST_ROW + BOARD_CHALK_ROWS - 1
BOARD_CHALK_COLHEADER = [BOARD_POOL_HEADER, "Player", "Pos", "Team", "Sal", "CashOwn", "CalPts", "Hit3x%"]
BOARD_CHALK_EMPTY = "Ownership isn't published yet; the chalk fills in when it is."
BOARD_CHALK_STATS = ("Salary", "CashOwn", "CalPts", "Hit3x%")  # EdgeRaw columns behind Sal..Hit3x%, in order

BOARD_STACK_HEADER_ROW = BOARD_CHALK_LAST_ROW + 2
BOARD_STACK_COLHEADER_ROW = BOARD_STACK_HEADER_ROW + 1
BOARD_STACK_FIRST_ROW = BOARD_STACK_COLHEADER_ROW + 1
# PROMPT_BOARD_FIXES.md item 3: "at least 8 games (16 teams); all games if the slate is smaller." A
# smaller slate leaves the tail blank; a bigger one shows the 8 highest-total games.
_STACK_GAMES = 8
BOARD_STACK_COLHEADER = [
    BOARD_GUTTER,
    "Team",
    "Total",
    "QB",
    "Sal",
    "WR1",
    "Sal",
    "WR2",
    "Sal",
    "WR3",
    "Sal",
    "TE1",
    "Sal",
    "RB1",
    "Sal",
]
BOARD_STACK_ROWS = _STACK_GAMES * 2  # two teams per game
# One letter per header name, for the code and the styling that must not type a column letter.
BOARD_SLATE_COL = {name: column_letter(i) for i, name in enumerate(BOARD_SLATE_COLHEADER) if name}
BOARD_STACKS_COL = {name: column_letter(i) for i, name in enumerate(BOARD_STACKS_COLHEADER) if name}
BOARD_CHALK_COL = {name: column_letter(i) for i, name in enumerate(BOARD_CHALK_COLHEADER) if name}
BOARD_STACK_COL = {name: column_letter(i) for i, name in enumerate(BOARD_STACK_COLHEADER) if name}
# Stack candidates repeats `Sal` after each player: the letters of the salary columns, left to right.
BOARD_STACK_SALARY_COLS = [column_letter(i) for i, name in enumerate(BOARD_STACK_COLHEADER) if name == "Sal"]
BOARD_STACK_LAST_ROW = BOARD_STACK_FIRST_ROW + BOARD_STACK_ROWS - 1
BOARD_LAST_ROW = BOARD_STACK_LAST_ROW

# PROMPT_BOARD_FIXES.md item 5: the hidden helper columns must sit past the rightmost column ANY section uses.
# Derived from every section's own header width, so a width change anywhere just moves this automatically.
BOARD_MAX_VISIBLE_COL_INDEX = (
    max(
        len(BOARD_SLATE_COLHEADER),
        len(BOARD_LIST_COLHEADER),
        len(BOARD_CHALK_COLHEADER),
        len(BOARD_STACK_COLHEADER),
        len(BOARD_POOL_COLHEADER),
        len(BOARD_STACKS_COLHEADER),
    )
    - 1
)
BOARD_SLATE_GAMEID_COL_INDEX = BOARD_MAX_VISIBLE_COL_INDEX + 1
BOARD_SLATE_AWAY_COL_INDEX = BOARD_SLATE_GAMEID_COL_INDEX + 1
BOARD_SLATE_HOME_COL_INDEX = BOARD_SLATE_GAMEID_COL_INDEX + 2
# Hidden per-row helper: TRUE when this game's GPS worksheet implied totals are more than
# `GPS_IMPLIED_MISMATCH_PTS` off Vegas (a conditional-format rule on the visible GPS cell reads it).
BOARD_SLATE_GPSCHK_COL_INDEX = BOARD_SLATE_GAMEID_COL_INDEX + 3
# Hidden: the DraftKings id of each Queue / Pool check row, and (on the Pool summary's position rows) the
# position's Bust% quartile cut the Pool check compares against.
BOARD_ID_COL_INDEX = BOARD_SLATE_GPSCHK_COL_INDEX + 1
BOARD_BUSTCUT_COL_INDEX = BOARD_SLATE_GPSCHK_COL_INDEX + 2
BOARD_SLATE_GAMEID_COL = column_letter(BOARD_SLATE_GAMEID_COL_INDEX)
BOARD_SLATE_AWAY_COL = column_letter(BOARD_SLATE_AWAY_COL_INDEX)
BOARD_SLATE_HOME_COL = column_letter(BOARD_SLATE_HOME_COL_INDEX)
BOARD_SLATE_GPSCHK_COL = column_letter(BOARD_SLATE_GPSCHK_COL_INDEX)
BOARD_ID_COL = column_letter(BOARD_ID_COL_INDEX)
BOARD_BUSTCUT_COL = column_letter(BOARD_BUSTCUT_COL_INDEX)
BOARD_LAST_HELPER_COL_INDEX = BOARD_BUSTCUT_COL_INDEX
# Model likes' list (Cash / GPP) spills beside its hidden Id, into the Bust-cut helper column: that column's
# own cells are only on the Pool summary rows, so the two never share a row (Plan N item 15).
BOARD_LIKES_KIND_COL_INDEX = BOARD_ID_COL_INDEX + 1
assert BOARD_LIKES_KIND_COL_INDEX == BOARD_BUSTCUT_COL_INDEX


# Slate Grid's hidden GPS sanity-check column (see `build_slate_grid`).
SLATE_GPS_CHECK_HEADER = "GPS off Vegas"
# Round 5 follow-up item 1: TRUE when at least one of the game's teams has a player on
# EdgeRaw (i.e. the game is on the DK salary file's slate). Hidden helper; the dimming
# rule on every other Slate Grid cell reads it (a rule can't look at another tab).
SLATE_ON_SLATE_HEADER = "On DK slate"
SLATE_HEADER = [
    "Matchup",
    "Kickoff",
    "Total",
    "Spread",
    "Roof",
    "Wind",
    "Gust",
    "Rest (A/H)",
    "Div",
    "Stadium",
    "Total move",
    "Spread move",
    "GPS",
    # Usage work (2026-10-02): the same combined-game values the Board's Slate shape shows
    # (`_edge_team_pair_mean`: both teams' EdgeRaw value, averaged), so the two tabs agree.
    "GameEnv",
    "Pace",
    "PROE",
    "Expl%",
    SLATE_GPS_CHECK_HEADER,
    SLATE_ON_SLATE_HEADER,
]
SLATE_GPS_CHECK_COL_INDEX = SLATE_HEADER.index(SLATE_GPS_CHECK_HEADER)
SLATE_ON_SLATE_COL_INDEX = SLATE_HEADER.index(SLATE_ON_SLATE_HEADER)
SLATE_ON_SLATE_COL = column_letter(SLATE_ON_SLATE_COL_INDEX)
SLATE_GPS_CHECK_COL = column_letter(SLATE_GPS_CHECK_COL_INDEX)
# One letter per header name, for styling code that must not type a column letter.
SLATE_COL = {name: column_letter(i) for i, name in enumerate(SLATE_HEADER)}

# Slate Grid's game rows (one per GamesRaw row, unsorted), then the TEAMS section below.
SLATE_GAME_FIRST_ROW = 2
SLATE_GAME_ROWS = 18
SLATE_GAME_LAST_ROW = SLATE_GAME_FIRST_ROW + SLATE_GAME_ROWS - 1
# TEAMS: one row per team on the week's schedule, sorted by implied total, highest first. Two
# teams per game, so the slot count is twice the game slots (32 teams in a normal week).
SLATE_TEAMS_HEADER_ROW = SLATE_GAME_LAST_ROW + 2
SLATE_TEAMS_COLHEADER_ROW = SLATE_TEAMS_HEADER_ROW + 1
SLATE_TEAMS_FIRST_ROW = SLATE_TEAMS_COLHEADER_ROW + 1
SLATE_TEAM_ROWS = 2 * SLATE_GAME_ROWS
SLATE_TEAMS_LAST_ROW = SLATE_TEAMS_FIRST_ROW + SLATE_TEAM_ROWS - 1
# Team, Opp and Implied come from ONE sorted spill (columns A:C, in this order); every other
# column looks the team (or, for the "Opp Def" columns, the opponent) up in `TeamMetricsRaw`.
# Header text -> the `TEAM_METRIC_COLUMNS` field it reads, and whose team (own or opponent's).
SLATE_TEAMS_COLHEADER = [
    "Team",
    "Opp",
    "Implied",
    "Pace",
    "PROE",
    "Expl%",
    "Off EPA/play",
    "Off EPA/pass",
    "Off EPA/rush",
    "Opp Def EPA/pass",
    "Opp Def EPA/rush",
]
SLATE_TEAMS_LOOKUPS = {
    "Pace": ("Pace", "own"),
    "PROE": ("PROE", "own"),
    "Expl%": ("Expl%", "own"),
    "Off EPA/play": ("OffEPA/Play", "own"),
    "Off EPA/pass": ("OffEPA/Pass", "own"),
    "Off EPA/rush": ("OffEPA/Rush", "own"),
    "Opp Def EPA/pass": ("DefEPA/Pass", "opp"),
    "Opp Def EPA/rush": ("DefEPA/Rush", "opp"),
}
SLATE_TEAMS_TITLE = (
    "TEAMS  —  every team on the schedule, by implied total (Opp Def = what the opponent's defense allows)"
)


def _pp_col(name: str, header: list[str] | None = None) -> str:
    """A Player Pool column's letter, from the sheet's own `header` when the caller read one (the code's order
    can know a column the sheet does not have yet), else from the designed order."""
    order = header or PLAYER_POOL_COLUMN_ORDER
    if name not in order:
        raise KeyError(f"Player Pool has no {name!r} column -- cannot build a view referencing it.")
    return column_letter(order.index(name))


def _pool_header(client: SheetsClient, pool_tab: str) -> list[str]:
    """Player Pool's header row as the sheet has it today; [] when it cannot be read as one."""
    if not client.tab_exists(pool_tab):
        return []
    rows = client.read_range(pool_tab, f"A{PLAYER_POOL_HEADER_ROW}:{PLAYER_POOL_HEADER_ROW}")
    header = [str(h).strip() for h in rows[0]] if rows else []
    return header if "Name" in header and "Id" in header else []


def _pp_rng(pool_tab: str, name: str, start_row: int, end_row: int, header: list[str] | None = None) -> str:
    """`Player Pool!$D$3:$D$12` for a named Player Pool column, restricted
    to one position's own fixed row block (`weekly_reset.
    PLAYER_POOL_NAME_BLOCKS`) -- Player Pool's header names differ from
    EdgeRaw's own for the native columns (`DK Sal` not `Salary`, `Pts` not
    `ProjPts`), so this is a separate lookup from `_rng`/`_col`, not a
    reuse of them."""
    letter = _pp_col(name, header)
    return f"{_q(pool_tab)}!${letter}${start_row}:${letter}${end_row}"


def board_list_row(row: int, name: str, pos: str, team: str, reason: str, pid, *, edge_tab: str) -> list:
    """One Queue / Pool check player row, `A` through the hidden Id column: the live `Pool` cell in the
    gutter, the player, his position and team, the reason (text in E that overflows right), and his
    DraftKings id."""
    cells: list = [""] * (BOARD_ID_COL_INDEX + 1)
    cells[BOARD_LIST_COLHEADER.index(BOARD_POOL_HEADER)] = pc.pool_formula(row, edge_tab, id_col=BOARD_ID_COL)
    first = BOARD_LIST_COLHEADER.index("Player")
    cells[first : first + 3] = [_text_cell(str(name)), pos, team]
    cells[BOARD_LIST_REASON_INDEX] = _text_cell(str(reason))
    cells[BOARD_ID_COL_INDEX] = pid
    return cells


def _roster_gap_formula(count_col: str) -> str:
    """The gap line for one pool type: what is missing, by position, to fill one DraftKings lineup."""
    row_of = {p: BOARD_POOL_FIRST_ROW + i for i, p in enumerate(_POSITIONS)}
    ref = {p: f"${count_col}${row_of[p]}" for p in _POSITIONS}
    parts = [f'IF({ref[p]}<{ROSTER_MIN[p]},({ROSTER_MIN[p]}-{ref[p]})&" more {p}","")' for p in _POSITIONS]
    flex_total = "+".join(ref[p] for p in ROSTER_FLEX_POSITIONS)
    flex_ok = ",".join(f"{ref[p]}>={ROSTER_MIN[p]}" for p in ROSTER_FLEX_POSITIONS)
    parts.append(
        f"IF(AND({flex_ok},{flex_total}<{ROSTER_MIN_FLEX_POOL}),"
        f'({ROSTER_MIN_FLEX_POOL}-({flex_total}))&" more RB/WR/TE (for the FLEX)","")'
    )
    missing = f'TEXTJOIN(", ",TRUE,{",".join(parts)})'
    return f'IF({missing}="","enough to fill a lineup","need "&{missing})'


def build_board(
    client: SheetsClient,
    *,
    edge_tab: str,
    games_tab: str,
    weather_tab: str,
    gps_tab: str,
    player_pool_tab: str,
) -> str:
    """The Board (usability round, slice 4): games, stacks and where the pool stands. The Edge Finder is the
    players' tab, so the old per-position leaders, punt finder, chalk map and "this week's edges" panel are
    gone (the Edge Finder's cash and GPP sections and its Punt plays cover them).

    Sections, top to bottom (row positions come from the `BOARD_*` constants above, shared with
    `sheet_style.style_board`):

    - **Slate shape**: games by total (formulas).
    - **Queue**: pooled players whose numbers changed since the last sync. Written by `write_queue_section`
      (a formula cannot see yesterday's values), unused rows hidden so "nothing changed" is one line; every
      row is a player row with a live `Pool` dropdown and a hidden `Id`. Read back and
      re-emitted here so a `dfs setup build-views` re-run does not blank it.
    - **Pool check** (live formulas): pooled players whose numbers went bad (listed OUT / D / Q, `Bust%` in
      the top quartile of his position, `CalPts` at least 2.0 below `ProjPts`, a `FADE↓` chip), each with
      its reason and a `Pool` cell (clear it to remove).
    - **Pool summary** (live formulas, no sync needed): per position how many are pooled for Cash and for GPP
      (Both counts for each), what is missing to fill a lineup, the portfolio line (written by the sync from
      the Lineups simulator), each pooled QB's stack, and the salary spread and cheapest play.
    - **Chalk map** (formulas, once ownership has published): the players most owned in double-ups per
      position (`BOARD_CHALK_POSITION_ROWS`) with salary, `CashOwn` (30%+ is chalk, as everywhere), `CalPts`
      and `Hit3x%`, a live `Pool` dropdown each; one line says so until ownership is out.
    - **Stack candidates**: the highest-total games' QB + top pass catchers (formulas).

    Every EdgeRaw-derived panel is regenerated against the CURRENT `EDGE_COLUMNS` layout via `_rng`/`_col`
    (re-run `dfs setup build-views` after any EdgeRaw column reorder); Player Pool-derived panels are the same
    idea against Player Pool's own header row via `_pp_rng`."""
    pool_header = _pool_header(client, player_pool_tab)
    existing_queue: list[tuple] = []  # (name, pos, team, reason, id), whichever layout the Board had
    existing_portfolio = ""
    if client.tab_exists(BOARD_TAB):
        wide = f"{BOARD_ID_COL}{BOARD_QUEUE_COLHEADER_ROW}"
        colheader_rows = client.read_range(BOARD_TAB, f"A{BOARD_QUEUE_COLHEADER_ROW}:{wide}")
        found = list(colheader_rows[0]) if colheader_rows else []
        body = f"A{BOARD_QUEUE_FIRST_ROW}:{BOARD_ID_COL}{BOARD_QUEUE_LAST_ROW}"
        if found[: len(BOARD_QUEUE_COLHEADER)] == BOARD_QUEUE_COLHEADER:
            first = BOARD_QUEUE_COLHEADER.index("Player")
            existing_queue = [
                (r[first], r[first + 1], r[first + 2], r[BOARD_LIST_REASON_INDEX], r[BOARD_ID_COL_INDEX])
                for r in client.read_range(BOARD_TAB, body)
                if len(r) > BOARD_ID_COL_INDEX and str(r[BOARD_ID_COL_INDEX]).strip()
            ]
        elif found[: len(BOARD_QUEUE_COLHEADER_LEGACY)] == BOARD_QUEUE_COLHEADER_LEGACY:
            # the layout before the Pool gutter: Player..reason in A:D, the Id one column further left
            legacy_id = BOARD_ID_COL_INDEX - 1
            existing_queue = [
                (r[0], r[1], r[2], r[3], r[legacy_id])
                for r in client.read_range(
                    BOARD_TAB, f"A{BOARD_QUEUE_FIRST_ROW}:{column_letter(legacy_id)}{BOARD_QUEUE_LAST_ROW}"
                )
                if len(r) > legacy_id and str(r[legacy_id]).strip()
            ]
        portfolio = client.read_range(BOARD_TAB, f"A{BOARD_PORTFOLIO_ROW}")
        kept_text = portfolio[0][0] if portfolio and portfolio[0] else ""
        # only a line the sync wrote: an older Board layout has something else on this row
        existing_portfolio = kept_text if str(kept_text).startswith(BOARD_PORTFOLIO_PREFIX) else ""

    name = _rng(edge_tab, "Name")
    pos = _rng(edge_tab, "Position")
    team = _rng(edge_tab, "Team")
    salary = _rng(edge_tab, "Salary")
    projpts = _rng(edge_tab, "ProjPts")
    avail = _rng(edge_tab, "Avail")
    basis = _rng(edge_tab, "OwnStatus")
    overunder = _rng(edge_tab, "OverUnder")
    tmrank = _rng(edge_tab, "TmRank")

    g = _q(games_tab)
    w = _q(weather_tab)
    gp = _q(gps_tab)

    live = f'{name}<>""'

    # ---- Summary banner (rows 2-3, unchanged from the pre-rebuild Board) --
    # NOT `COUNTA(FILTER(...))` -- verified live (2026-09-22, template
    # sheet, empty GamesRaw): when FILTER finds zero matching rows it
    # returns #N/A, and COUNTA/COUNTIF do NOT propagate that error the
    # way MIN/MAX/AVERAGE/ARRAY_CONSTRAIN do -- they count a single
    # error value as "1 item present," so `IFERROR(COUNTA(FILTER(...)),
    # 0)` never actually reaches its 0 fallback and reads "1" on a
    # genuinely empty GamesRaw. SUMPRODUCT never errors in the first
    # place (it multiplies a boolean array, never touches FILTER), so
    # this is the correct empty-safe row count -- same fix applied below
    # to `pool_empty_notice`/`pool_concentration`, which hit the exact
    # same COUNTA/COUNTIF-on-an-erroring-FILTER trap.
    # PROMPT_BOARD_FIXES.md item 1: every GamesRaw letter below is derived
    # from `GAMES_COLUMNS` (via `_games_col`) rather than hardcoded --
    # `$B`/`$C`/`$M` happened to be Away/Home/Total today, but nothing
    # tied them to those fields; a future GamesRaw column insert would
    # have silently pointed these at the wrong data with no error.
    games_id_col = _games_col("GameId")
    games_away_col = _games_col("Away")
    games_home_col = _games_col("Home")
    games_total_col = _games_col("Total")
    games_spread_col = _games_col("Spread")
    games_id_range = f"{g}!${games_id_col}$2:${games_id_col}$40"
    games_away_range = f"{g}!${games_away_col}$2:${games_away_col}$40"
    games_home_range = f"{g}!${games_home_col}$2:${games_home_col}$40"
    games_total_range = f"{g}!${games_total_col}$2:${games_total_col}$40"
    games_spread_range = f"{g}!${games_spread_col}$2:${games_spread_col}$40"
    games_live = f'{games_id_range}<>""'
    # Round 5 follow-up item 1: a game with no players on EdgeRaw isn't on the DK slate, so
    # it doesn't belong in Slate shape -- and the banner above it describes the same set
    # (Games, Highest total, Max wind), or the header would contradict the table under it.
    # ONE condition, shared by the banner and all four Slate shape spills so they can never
    # disagree about which games count. Slate Grid keeps every game, dimmed.
    slate_live = (
        f"({games_live})*"
        f"((ISNUMBER(MATCH({games_away_range},{team},0))"
        f"+ISNUMBER(MATCH({games_home_range},{team},0)))>0)"
    )

    games = f"=SUMPRODUCT({slate_live}*1)"
    top_total = (
        f'=IFERROR(INDEX(SORT(FILTER({{{games_away_range}&" / "&{games_home_range},{games_total_range}}},'
        f'{slate_live}),2,FALSE),1,1)&"  "&'
        f'TEXT(MAX(FILTER({games_total_range},{slate_live})),"0.0"),"--")'
    )
    # WeatherRaw is keyed on GameId: only the slate's own games count toward the max.
    slate_gameids = f"FILTER({games_id_range},{slate_live})"
    max_wind = (
        f'=IFERROR(MAX(FILTER({w}!$F$2:$F$40,{w}!$A$2:$A$40<>"",'
        f'ISNUMBER(MATCH({w}!$A$2:$A$40,{slate_gameids},0))))&" mph","--")'
    )
    injuries = (
        f'=COUNTIF({avail},"OUT")&" out  /  "&COUNTIF({avail},"IR")&" IR  /  "&COUNTIF({avail},"Q")&" Q"'
    )
    # Fix 6.1 (Week 3 fixes, 2026-09-23): the old text described a ranked
    # leverage panel that Part 7.6's Board rebuild removed entirely
    # ("ranked by ceiling percentile instead" no longer describes
    # anything on this tab). Replaced with Part 7.1's own caveat, present
    # regardless of publish status: TFFB's ownership projection is
    # large-field, Sam plays small-field, so Leverage (wherever it's
    # still shown, e.g. Per-position leaders) is directional at best --
    # see docs/CALCULATIONS.md's "Sort order" note for the same wording.
    freshness_banner = (
        f'=IF(COUNTIF({basis},"unpublished")>0,'
        f'"UNPUBLISHED  —  ownership not out yet, so Leverage is blank. Once it is, '
        f"remember ownership is a large-field projection used in small-field contests "
        f'— treat it as directional.",'
        f'"Leverage is running on real ownership — still a large-field projection used '
        f'in small-field contests, so treat it as directional.")'
    )

    # ---- Section 5: stack candidates (replaces the old leverage panel, 7.6) --
    # Two teams sharing a game share the identical OverUnder value, so
    # sorting individual teams by it is enough to keep them adjacent --
    # no need to join back through GamesRaw for a game grouping.
    # PROMPT_BOARD_FIXES.md item 5: constrained to 2 columns now (not 1) so
    # the same spilling-array trick Slate shape uses fills `Total` (the
    # game's own OverUnder, sorted descending) directly into column B,
    # rather than discarding it after sorting by it.
    team_list = (
        f"=IFERROR(ARRAY_CONSTRAIN(SORT(UNIQUE(FILTER({{{team},{overunder}}},{live})),2,FALSE),"
        f'{BOARD_STACK_ROWS},2),"")'
    )

    def _stack_row_formulas(row: int) -> list[str]:
        # PROMPT_BOARD_FIXES.md item 5: WR2/WR3 (TmRank 2/3) and RB1 (RB,
        # TmRank 1) join WR1/TE1 -- RB1 is display only, no guardrail (Part
        # 7.4's "no QB+RB stack rule" still stands).
        team_cell = f"${BOARD_STACK_COL['Team']}{row}"

        def _slot_filter(position: str, tm_rank: int) -> str:
            return f'({team}={team_cell})*({pos}="{position}")*({tmrank}={tm_rank})'

        slots = [
            _slot_filter("QB", 1),
            _slot_filter("WR", 1),
            _slot_filter("WR", 2),
            _slot_filter("WR", 3),
            _slot_filter("TE", 1),
            _slot_filter("RB", 1),
        ]
        formulas = []
        for slot_filter in slots:
            formulas.append(f'=IFERROR(INDEX(FILTER({name},{slot_filter}),1),"")')
            formulas.append(f'=IFERROR(INDEX(FILTER({salary},{slot_filter}),1),"")')
        return formulas

    # ---- Pool check and Pool summary (read Player Pool, not EdgeRaw) ----
    def pp_all(column: str) -> str:
        """One Player Pool column across the five position blocks, stacked as one array."""
        return (
            "{"
            + ";".join(
                _pp_rng(player_pool_tab, column, s, e, pool_header) for s, e in PLAYER_POOL_NAME_BLOCKS
            )
            + "}"
        )

    p_name, p_pos, p_team = pp_all("Name"), pp_all("Pos."), pp_all("Team")
    p_proj, p_cal, p_avail = pp_all("Pts"), pp_all("CalPts"), pp_all("Avail")
    p_bust, p_edge, p_id = pp_all("Bust%"), pp_all("Edge"), pp_all("Id")
    bust_cut_ref = {p: f"${BOARD_BUSTCUT_COL}${BOARD_POOL_FIRST_ROW + i}" for i, p in enumerate(_POSITIONS)}
    cut_expr = bust_cut_ref[_POSITIONS[-1]]
    for position in reversed(_POSITIONS[:-1]):
        cut_expr = f'IF({p_pos}="{position}",{bust_cut_ref[position]},{cut_expr})'
    avail_set = "|".join(CHECK_AVAIL_STATUSES)
    c_avail = f'REGEXMATCH({p_avail}&"","^({avail_set})$")'
    c_bust = f"IFERROR(ISNUMBER({p_bust})*ISNUMBER({cut_expr})*({p_bust}>={cut_expr}),0)"
    c_cal = (
        f"IFERROR(ISNUMBER({p_cal})*ISNUMBER({p_proj})*({p_cal}<={p_proj}-{CHECK_CALPTS_BELOW_PROJPTS:g}),0)"
    )
    c_fade = f'REGEXMATCH({p_edge}&"","{CHECK_FADE_CHIP}")'
    # IFERROR keeps one broken Player Pool row (an #N/A from the hub tabs) from taking the whole list down.
    check_cond = f'IFERROR(({p_name}<>"")*(({c_avail}+{c_bust}+{c_cal}+{c_fade})>0),0)'
    check_reason = (
        f'IFERROR(TRIM(IF({c_avail},"Listed "&{p_avail}&". ","")'
        f'&IF({c_bust}>0,"Bust odds "&TEXT({p_bust},"0")&"% (top quartile for "&{p_pos}&"). ","")'
        f'&IF({c_cal}>0,"CalPts "&IFERROR(TEXT({p_proj}-{p_cal},"0.0"),"")&" below TFFB. ","")'
        f'&IF({c_fade},"{CHECK_FADE_CHIP} chip. ","")),"")'
    )
    # NOT COUNTA: a block's name cells are formulas that can resolve to "" and still count as present.
    pool_is_empty = f'SUMPRODUCT(({p_name}<>"")*1)=0'
    check_nothing = f'IF({pool_is_empty},"{BOARD_CHECK_EMPTY_POOL}","{BOARD_CHECK_NOTHING}")'
    # The fallback is one cell wide on purpose: a spilled "" in B-D would block the message's text overflow.
    # NOT an IFERROR around the whole spill: it would replace each errored cell with the message.
    check_main = (
        f"=IF(SUMPRODUCT({check_cond})=0,{check_nothing},ARRAY_CONSTRAIN(ARRAYFORMULA(FILTER("
        f"{{{p_name},{p_pos},{p_team},{check_reason}}},{check_cond})),{BOARD_CHECK_ROWS},4))"
    )
    check_ids = (
        f'=IF(SUMPRODUCT({check_cond})=0,"",ARRAY_CONSTRAIN(ARRAYFORMULA(FILTER({{{p_id}}},{check_cond})),'
        f"{BOARD_CHECK_ROWS},1))"
    )

    def _pool_summary_row(position: str, start: int, end: int) -> list[str]:
        pp_name = _pp_rng(player_pool_tab, "Name", start, end, pool_header)
        pp_salary = _pp_rng(player_pool_tab, "DK Sal", start, end, pool_header)
        pp_tag = _pp_rng(player_pool_tab, "Pool", start, end, pool_header)
        pooled = f'{pp_name}<>""'
        cheapest = f"SORT(FILTER({{{pp_name},{pp_salary}}},{pooled}),2,TRUE)"
        return [
            position,
            f"=SUMPRODUCT(({pooled})*1)",
            f'=COUNTIF({pp_tag},"Cash")+COUNTIF({pp_tag},"Both")',
            f'=COUNTIF({pp_tag},"GPP")+COUNTIF({pp_tag},"Both")',
            f'=IFERROR(MIN(IFERROR(FILTER({pp_salary},{pooled}),"")),"")',
            f'=IFERROR(MAX(IFERROR(FILTER({pp_salary},{pooled}),"")),"")',
            f'=IFERROR(AVERAGE(IFERROR(FILTER({pp_salary},{pooled}),"")),"")',
            f'=IFERROR(INDEX({cheapest},1,1),"")',
            f'=IFERROR(INDEX({cheapest},1,2),"")',
        ]

    def _bust_cut(position: str) -> str:
        """The position's Bust% top-quartile cut among its rosterable players (the top
        `VAL_ADJ_ROSTERABLE_TOP_N` by ProjPts, the pool every other "rosterable" count uses)."""
        at_position = f'{pos}="{position}"'
        n = VAL_ADJ_ROSTERABLE_TOP_N[position]
        floor = f"IFERROR(LARGE(FILTER({projpts},{at_position}),{n}),-1000000)"
        return (
            f"=IFERROR(PERCENTILE(FILTER({_rng(edge_tab, 'Bust%')},{at_position},{projpts}>={floor}),"
            f'{CHECK_BUST_QUANTILE:g}),"")'
        )

    # Your stacks: each pooled QB, how many of his team's pass catchers are pooled, and whether anyone
    # from the other side of the game is (a bring-back).
    qb_block, wr_block, te_block = (PLAYER_POOL_NAME_BLOCKS[_POSITIONS.index(p)] for p in ("QB", "WR", "TE"))

    def _pp(column: str, block: tuple[int, int]) -> str:
        return _pp_rng(player_pool_tab, column, block[0], block[1], pool_header)

    qb_names, qb_teams, qb_opps = _pp("Name", qb_block), _pp("Team", qb_block), _pp("Opp.", qb_block)
    stacks_spill = (
        f'=IF(SUMPRODUCT(({qb_names}<>"")*1)=0,"No QB in your pool yet.",'
        f'ARRAY_CONSTRAIN(FILTER({{{qb_names},{qb_teams},{qb_opps}}},{qb_names}<>""),{BOARD_STACKS_ROWS},3))'
    )

    def _catchers_on(team_cell: str) -> str:
        return f"(COUNTIF({_pp('Team', wr_block)},{team_cell})+COUNTIF({_pp('Team', te_block)},{team_cell}))"

    def _stack_pool_row(row: int) -> list[str]:
        qb, team, opp = (f"${BOARD_STACKS_COL[name]}{row}" for name in ("QB", "Team", "Opp"))
        guard = f'OR({qb}="",{team}="")'
        return [
            f'=IF({guard},"",{_catchers_on(team)})',
            f'=IF({guard},"",IF({_catchers_on(opp)}>0,"Yes ("&{_catchers_on(opp)}&")","No"))',
        ]

    # ---- Assemble ---------------------------------------------------------
    rows: list[list[str]] = [[] for _ in range(BOARD_LAST_ROW)]

    def _set(row: int, values: list, start_col: int = 0) -> None:
        r = rows[row - 1]
        needed = start_col + len(values)
        if len(r) < needed:
            r.extend([""] * (needed - len(r)))
        for i, v in enumerate(values):
            r[start_col + i] = v

    _set(BOARD_TITLE_ROW, ["THIS WEEK'S BOARD"])
    # One live line in B (Sam, 2026-10-09): the four label / value pairs used to span B to K and the last was
    # cut off at laptop width. A formula cell cannot hold rich text, so the whole line is plain bold. The
    # text overflows right across the empty cells after it.
    pieces = [("Games", games), ("Highest total", top_total), ("Max wind", max_wind), ("Injuries", injuries)]
    separator = '&"   ·   "&'
    banner = "=" + separator.join(f'"{label} "&({formula.removeprefix("=")})' for label, formula in pieces)
    _set(BOARD_BANNER_ROW, [banner], start_col=BANNER_START_COL)
    _set(BOARD_FRESHNESS_ROW, [freshness_banner])

    _set(BOARD_SLATE_HEADER_ROW, ["SLATE SHAPE  —  where do I want exposure this week"])
    _set(BOARD_SLATE_COLHEADER_ROW, BOARD_SLATE_COLHEADER)
    wind_end_col = column_letter(WEATHER_COLUMNS.index("Wind"))
    wind_idx = WEATHER_COLUMNS.index("Wind") + 1

    wind_end_col = column_letter(WEATHER_COLUMNS.index("Wind"))
    wind_idx = WEATHER_COLUMNS.index("Wind") + 1

    # Part C, C7 (2026-09-25): "the Board's Slate shape section ranks games
    # by total 'and pace'; it can now use real pace. Update it" -- read as
    # "surface the newly-available Pace signal," not "change the sort key"
    # (Total stays the sort, unchanged; PROMPT_BOARD_FIXES.md's own item 1
    # keeps building on top of Total too). Each game's own combined Pace
    # (mean of both teams' EdgeRaw Pace, the same "combined pace of both
    # offenses" _game_env_scores already computes) is looked up via two
    # more VLOOKUPs against EdgeRaw, keyed by team code -- Pace is a
    # per-TEAM column there, shared identically by both teams' rows isn't
    # true (each team has its OWN Pace), so both sides are looked up and
    # averaged, unlike Wind below (one game-level value, keyed by GameId).
    def _team_pair_mean(metric: str, away_ref: str, home_ref: str) -> str:
        return _edge_team_pair_mean(edge_tab, metric, away_ref, home_ref)

    # GPS's 1-5 score (and the sanity-check inputs) read GPSRaw directly (one
    # row per team, `sources/tffb_gps.py`) -- GPS is a per-GAME score and was
    # never an EdgeRaw column.
    gps_end_col = column_letter(len(GPS_COLUMNS) - 1)
    gps_implied_idx = GPS_COLUMNS.index("ImpliedTotal") + 1
    gps_score_idx = GPS_COLUMNS.index("GPS") + 1
    # PROMPT_BOARD_FIXES.md item 1: `Fav`/`Spread` sourced from the SAME
    # place `Total` already is (GamesRaw, nflverse `spread_line` -- positive
    # means the HOME team is favoured, confirmed against `nflverse_games.py`'s
    # own module docstring) so the three agree. `Fav` is computed
    # elementwise inside the array literal below (a team code, or "PK" for
    # a pick'em); `Spread` itself displays the absolute line (e.g. 3.5),
    # per Sam's own spec -- the sign only decides who's favoured.
    fav_expr = (
        f'IF({games_spread_range}=0,"PK",IF({games_spread_range}>0,{games_home_range},{games_away_range}))'
    )
    abs_spread_expr = f"ABS({games_spread_range})"
    # One spilling SORT (now four columns: Matchup/Total/Fav/Spread), not a
    # per-row passthrough of GamesRaw's own (unsorted) row order -- "games
    # ranked by total" is the actual ask. Three more independent SORTs on
    # the exact same key (Total) fill parallel GameId/Away/Home columns
    # starting at BOARD_SLATE_GAMEID_COL, well past every other section's
    # rightmost visible column so hiding them (style_board) can't hide
    # real content elsewhere -- GameId is the join key for the per-row
    # Wind lookup below (WeatherRaw is keyed on GameId, not the sorted
    # Matchup text); Away/Home are the join keys for the per-row Pace
    # lookup (EdgeRaw is keyed on Team). Verified live (2026-09-22,
    # template) that multiple SORTs on the same key preserve identical
    # relative order for tied values, so all four formulas stay row-aligned.
    # `slate_live` (defined with the banner above) is the one shared filter for all four
    # spills, so Matchup/GameId/Away/Home can never disagree about which rows survive.
    slate_sorted = (
        f"=IFERROR(ARRAY_CONSTRAIN(SORT(FILTER("
        f'{{{games_away_range}&" @ "&{games_home_range},{games_total_range},'
        f"{fav_expr},{abs_spread_expr}}},"
        f'{slate_live}),2,FALSE),{BOARD_SLATE_ROWS},4),"")'
    )
    slate_gameid = (
        f"=IFERROR(ARRAY_CONSTRAIN(SORT(FILTER("
        f"{{{games_id_range},{games_total_range}}},"
        f'{slate_live}),2,FALSE),{BOARD_SLATE_ROWS},1),"")'
    )
    slate_away = (
        f"=IFERROR(ARRAY_CONSTRAIN(SORT(FILTER("
        f"{{{games_away_range},{games_total_range}}},"
        f'{slate_live}),2,FALSE),{BOARD_SLATE_ROWS},1),"")'
    )
    slate_home = (
        f"=IFERROR(ARRAY_CONSTRAIN(SORT(FILTER("
        f"{{{games_home_range},{games_total_range}}},"
        f'{slate_live}),2,FALSE),{BOARD_SLATE_ROWS},1),"")'
    )
    _set(BOARD_SLATE_FIRST_ROW, [slate_sorted], start_col=BOARD_SLATE_COLHEADER.index("Matchup"))
    _set(BOARD_SLATE_FIRST_ROW, [slate_gameid], start_col=BOARD_SLATE_GAMEID_COL_INDEX)
    _set(BOARD_SLATE_FIRST_ROW, [slate_away], start_col=BOARD_SLATE_AWAY_COL_INDEX)
    _set(BOARD_SLATE_FIRST_ROW, [slate_home], start_col=BOARD_SLATE_HOME_COL_INDEX)
    for i in range(BOARD_SLATE_ROWS):
        r = BOARD_SLATE_FIRST_ROW + i
        sc = BOARD_SLATE_COL
        guard = f'IF(${sc["Matchup"]}{r}="","",'
        away_ref, home_ref = f"${BOARD_SLATE_AWAY_COL}{r}", f"${BOARD_SLATE_HOME_COL}{r}"
        away_implied = f'IFERROR(VLOOKUP({away_ref},{gp}!$A:${gps_end_col},{gps_implied_idx},FALSE),"")'
        home_implied = f'IFERROR(VLOOKUP({home_ref},{gp}!$A:${gps_end_col},{gps_implied_idx},FALSE),"")'
        # The Board shows |spread| (col D) and the favourite (col C), so the
        # signed home-perspective spread `gps_check.py` needs is rebuilt from
        # them: +|spread| when the home team is the favourite, -|spread| when
        # the away team is, 0 for a pick'em.
        fav, spread_abs, total = f"${sc['Fav']}{r}", f"${sc['Spread']}{r}", f"${sc['Total']}{r}"
        home_spread = f"IF({fav}={home_ref},{spread_abs},IF({fav}={away_ref},-{spread_abs},0))"
        _set(
            r,
            [
                f"={guard}{_team_pair_mean('Pace', away_ref, home_ref)})",
                f"={guard}{_team_pair_mean('PROE', away_ref, home_ref)})",
                f"={guard}{_team_pair_mean('Expl%', away_ref, home_ref)})",
                f"={guard}{_team_pair_mean('GameEnv', away_ref, home_ref)})",
                f"={guard}IFERROR(VLOOKUP(${BOARD_SLATE_GAMEID_COL}{r},{w}!$A:${wind_end_col},"
                f'{wind_idx},FALSE),""))',
                f'={guard}IF({total}>={SHOOTOUT_TOTAL_THRESHOLD},"Shootout",""))',
                f'={guard}IFERROR(VLOOKUP({home_ref},{gp}!$A:${gps_end_col},{gps_score_idx},FALSE),""))',
            ],
            start_col=BOARD_SLATE_COLHEADER.index("Pace"),
        )
        _set(
            r,
            [
                f"={guard}"
                + _gps_mismatch_formula(away_implied, home_implied, total_ref=total, spread_ref=home_spread)
                + ")"
            ],
            start_col=BOARD_SLATE_GPSCHK_COL_INDEX,
        )

    _set(BOARD_QUEUE_HEADER_ROW, ["QUEUE  —  pooled players whose numbers changed since the last sync"])
    _set(BOARD_QUEUE_COLHEADER_ROW, BOARD_QUEUE_COLHEADER)
    _set(BOARD_QUEUE_COLHEADER_ROW, [BOARD_ID_HEADER], start_col=BOARD_ID_COL_INDEX)
    kept = existing_queue
    for i, (old_name, old_pos, old_team, old_reason, old_id) in enumerate(kept[:BOARD_QUEUE_ROWS]):
        row = BOARD_QUEUE_FIRST_ROW + i
        _set(row, board_list_row(row, old_name, old_pos, old_team, old_reason, old_id, edge_tab=edge_tab))
    if not kept:
        _set(BOARD_QUEUE_FIRST_ROW, [BOARD_QUEUE_EMPTY], start_col=BOARD_LIST_COLHEADER.index("Player"))

    _set(
        BOARD_CHECK_HEADER_ROW,
        ["POOL CHECK  —  pooled players whose numbers went bad (clear Pool to remove)"],
    )
    _set(BOARD_CHECK_COLHEADER_ROW, BOARD_CHECK_COLHEADER)
    _set(BOARD_CHECK_COLHEADER_ROW, [BOARD_ID_HEADER], start_col=BOARD_ID_COL_INDEX)
    _set(BOARD_CHECK_FIRST_ROW, [check_main], start_col=BOARD_LIST_COLHEADER.index("Player"))
    _set(BOARD_CHECK_FIRST_ROW, [check_ids], start_col=BOARD_ID_COL_INDEX)
    pool_col_index = BOARD_LIST_COLHEADER.index(BOARD_POOL_HEADER)
    for i in range(BOARD_CHECK_ROWS):
        row = BOARD_CHECK_FIRST_ROW + i
        _set(row, [pc.pool_formula(row, edge_tab, id_col=BOARD_ID_COL)], start_col=pool_col_index)

    _set(
        BOARD_LIKES_HEADER_ROW,
        ["MODEL LIKES, NOT IN YOUR POOL  —  the Week page's list: roles and best vs Price (pick Pool)"],
    )
    _set(BOARD_LIKES_COLHEADER_ROW, BOARD_LIKES_COLHEADER)
    _set(BOARD_LIKES_COLHEADER_ROW, [BOARD_ID_HEADER], start_col=BOARD_ID_COL_INDEX)
    edge_id = _rng(edge_tab, "Id")
    edge_pool = (
        f"{_q(edge_tab)}!${POOL_COLUMN}$2:${POOL_COLUMN}"  # EdgeRaw's typed Pool column (not a frame column)
    )
    edge_cal, edge_vs, edge_boom = _rng(edge_tab, "CalPts"), _rng(edge_tab, VS_PRICE), _rng(edge_tab, "Boom%")
    fav_cash = _favourites_range(eft.FAVOURITE_CASH_COL)
    fav_gpp = _favourites_range(eft.FAVOURITE_GPP_COL)
    first, last = BOARD_LIKES_FIRST_ROW, BOARD_LIKES_LAST_ROW
    kind_col = column_letter(BOARD_LIKES_KIND_COL_INDEX)
    unpooled = f'ARRAYFORMULA(COUNTIFS({edge_id},{{fav}},{edge_pool},"<>"))=0'
    cash = (
        f'IFERROR(ARRAY_CONSTRAIN(FILTER({fav_cash},{fav_cash}<>"",{unpooled.format(fav=fav_cash)}),'
        f'{BOARD_LIKES_CASH_ROWS},1),"")'
    )
    gpp = (
        f'IFERROR(ARRAY_CONSTRAIN(FILTER({fav_gpp},{fav_gpp}<>"",{unpooled.format(fav=fav_gpp)},'
        f'ARRAYFORMULA(ISNA(MATCH({fav_gpp},c,0)))),{BOARD_LIKES_GPP_ROWS},1),"")'
    )
    # Id and list, Cash first then GPP, blanks dropped: the rows below fill from the top with no gap.
    spill = (
        f"=IFERROR(LET(c,{cash},g,{gpp},ids,VSTACK(c,g),"
        f'kinds,VSTACK(ARRAYFORMULA(IF(LEN(c),"Cash","")),ARRAYFORMULA(IF(LEN(g),"GPP",""))),'
        f'ARRAY_CONSTRAIN(FILTER(HSTACK(ids,kinds),ids<>""),{BOARD_LIKES_ROWS},2)),"")'
    )
    _set(first, [spill], start_col=BOARD_ID_COL_INDEX)
    kinds = f"${kind_col}${first}:${kind_col}${last}"
    fewer = BOARD_LIKES_FEWER.format(
        total=BOARD_LIKES_ROWS,
        cash=f'"&COUNTIF({kinds},"Cash")&"',
        gpp=f'"&COUNTIF({kinds},"GPP")&"',
    )
    for i in range(BOARD_LIKES_ROWS):
        row = first + i
        id_ref = f"${BOARD_ID_COL}{row}"
        at = f"MATCH({id_ref},{edge_id},0)"

        def _pick(column: str, at: str = at) -> str:
            return f"INDEX({column},{at})"

        # The first empty row says why the list stops: nobody at all, or fewer than the block holds.
        if row == first:
            note = f'"{BOARD_LIKES_EMPTY}"'
        else:
            note = f'IF(${BOARD_ID_COL}{row - 1}<>"","{fewer}","")'
        player = f'=IF({id_ref}="",{note},IFERROR({_pick(name)},""))'
        why = (
            f'IF(${kind_col}{row}="Cash",'
            f'IFERROR("Cash  ·  "&TEXT({_pick(edge_cal)},"0.0")&" pts, "'
            f'&TEXT({_pick(edge_vs)},"+0.0;-0.0")&" vs price",""),'
            f'IFERROR("GPP  ·  "&TEXT({_pick(edge_boom)},"0")&"% to reach 4x salary",""))'
        )
        _set(
            row,
            [
                pc.pool_formula(row, edge_tab, id_col=BOARD_ID_COL),
                player,
                f'=IF({id_ref}="","",IFERROR({_pick(pos)},""))',
                f'=IF({id_ref}="","",IFERROR({_pick(team)},""))',
                f'=IF({id_ref}="","",{why})',
            ],
        )

    _set(BOARD_POOL_HEADER_ROW, ["POOL SUMMARY  —  your pool right now (live, no sync needed)"])
    cash_col, gpp_col = BOARD_POOL_COL["Cash"], BOARD_POOL_COL["GPP"]
    _set(
        BOARD_POOL_GAP_ROW,
        [f'="Cash: "&{_roster_gap_formula(cash_col)}&"   ·   GPP: "&{_roster_gap_formula(gpp_col)}'],
    )
    _set(BOARD_PORTFOLIO_ROW, [existing_portfolio or BOARD_PORTFOLIO_PLACEHOLDER])
    _set(BOARD_POOL_COLHEADER_ROW, BOARD_POOL_COLHEADER)
    for i, (position, (start, end)) in enumerate(zip(_POSITIONS, PLAYER_POOL_NAME_BLOCKS, strict=True)):
        row = BOARD_POOL_FIRST_ROW + i
        _set(row, _pool_summary_row(position, start, end), start_col=BOARD_POOL_COLHEADER.index("Pos"))
        _set(row, [_bust_cut(position)], start_col=BOARD_BUSTCUT_COL_INDEX)
    _set(BOARD_STACKS_HEADER_ROW, ["YOUR STACKS  —  each pooled QB's pass catchers and bring-back"])
    _set(BOARD_STACKS_COLHEADER_ROW, BOARD_STACKS_COLHEADER)
    _set(BOARD_STACKS_FIRST_ROW, [stacks_spill], start_col=BOARD_STACKS_COLHEADER.index("QB"))
    for i in range(BOARD_STACKS_ROWS):
        row = BOARD_STACKS_FIRST_ROW + i
        _set(row, _stack_pool_row(row), start_col=BOARD_STACKS_COLHEADER.index("Pass catchers"))

    # Chalk map: per position, the highest `CashOwn` players who are not listed OUT / IR. One spill per
    # position block (sized by BOARD_CHALK_POSITION_ROWS), the DK ids spilled beside it into the hidden Id
    # column.
    own, stat_ranges = _rng(edge_tab, "CashOwn"), [_rng(edge_tab, c) for c in BOARD_CHALK_STATS]
    unpublished = f'COUNTIF({basis},"real")=0'
    edge_id = _rng(edge_tab, "Id")
    _set(
        BOARD_CHALK_HEADER_ROW,
        ["CHALK MAP  —  the most owned in double-ups at each position; 30%+ is chalk (pick Pool)"],
    )
    _set(BOARD_CHALK_COLHEADER_ROW, BOARD_CHALK_COLHEADER)
    _set(BOARD_CHALK_COLHEADER_ROW, [BOARD_ID_HEADER], start_col=BOARD_ID_COL_INDEX)
    chalk_row = BOARD_CHALK_FIRST_ROW
    for position, count in BOARD_CHALK_POSITION_ROWS.items():
        cond = (
            f'({pos}="{position}")*ISNUMBER({own})*IFERROR({own}>0,0)*({name}<>"")'
            f'*(1-REGEXMATCH({avail}&"","^(OUT|IR)$"))'
        )
        message = f'"{BOARD_CHALK_EMPTY}"' if position == next(iter(BOARD_CHALK_POSITION_ROWS)) else '""'
        main = (
            f'=IF({unpublished},{message},IF(SUMPRODUCT({cond})=0,"",'
            f"ARRAY_CONSTRAIN(SORT(FILTER({{{name},{pos},{team},{','.join(stat_ranges)}}},{cond}),5,FALSE),"
            f"{count},{len(BOARD_CHALK_STATS) + 3})))"
        )
        ids = (
            f'=IF({unpublished},"",IF(SUMPRODUCT({cond})=0,"",'
            f"ARRAY_CONSTRAIN(INDEX(SORT(FILTER({{{own},{edge_id}}},{cond}),1,FALSE),0,2),{count},1)))"
        )
        _set(chalk_row, [main], start_col=BOARD_CHALK_COLHEADER.index("Player"))
        _set(chalk_row, [ids], start_col=BOARD_ID_COL_INDEX)
        for i in range(count):
            row = chalk_row + i
            _set(
                row,
                [pc.pool_formula(row, edge_tab, id_col=BOARD_ID_COL)],
                start_col=BOARD_CHALK_COLHEADER.index(BOARD_POOL_HEADER),
            )
        chalk_row += count

    _set(BOARD_STACK_HEADER_ROW, ["STACK CANDIDATES  —  QB + top pass-catchers, highest-total games first"])
    _set(BOARD_STACK_COLHEADER_ROW, BOARD_STACK_COLHEADER)
    _set(BOARD_STACK_FIRST_ROW, [team_list], start_col=BOARD_STACK_COLHEADER.index("Team"))
    for i in range(BOARD_STACK_ROWS):
        r = BOARD_STACK_FIRST_ROW + i
        _set(r, _stack_row_formulas(r), start_col=BOARD_STACK_COLHEADER.index("QB"))

    client.write_tab(BOARD_TAB, rows)
    return (
        f"{BOARD_TAB}: built (Slate shape, Queue, Pool check, Model likes, Pool summary, Chalk map, "
        "Stack candidates)"
    )


def _favourites_range(column: str) -> str:
    """One of the Edge Finder's hidden favourites columns (ids in rank order, from row 2) as a range."""
    return f"'{eft.EDGE_FINDER_TAB}'!${column}$2:${column}${LIKES_FAVOURITE_ROWS}"


def _text_cell(text: str) -> str:
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def queue_body(changes: pd.DataFrame, pooled_ids: set[str], *, edge_tab: str) -> list[list]:
    """The Queue's rows, `A` through the hidden Id column, for the pooled players in `changes` (at most
    `BOARD_QUEUE_ROWS`; the last row says how many more there were). One line saying nothing changed when
    none.
    `changes` carries `Id`/`Name`/`Position`/`Team`/`Reason`, `live_diff.diff_queue_changes`' own output."""
    width = BOARD_ID_COL_INDEX + 1
    if changes.empty:
        pooled = changes
    else:
        pooled = changes[changes["Id"].map(_canonical_id).isin(pooled_ids)]
    shown = pooled.head(BOARD_QUEUE_ROWS)
    overflow = len(pooled) - len(shown)
    body = []
    for i, (_, r) in enumerate(shown.iterrows()):
        reason = str(r["Reason"])
        if overflow > 0 and i == len(shown) - 1:
            reason = f"{reason} (+{overflow} more not shown)"
        body.append(
            board_list_row(
                BOARD_QUEUE_FIRST_ROW + i,
                r["Name"],
                r["Position"],
                r["Team"],
                reason,
                r["Id"],
                edge_tab=edge_tab,
            )
        )
    if not body:
        empty = [""] * width
        empty[BOARD_LIST_COLHEADER.index("Player")] = BOARD_QUEUE_EMPTY
        body = [empty]
    while len(body) < BOARD_QUEUE_ROWS:
        body.append([""] * width)
    return body


def used_queue_rows(body: list[list]) -> int:
    """How many Queue rows hold something (a player, or the one "nothing changed" line)."""
    used = 0
    for i, row in enumerate(body):
        if any(str(c).strip() for c in row):
            used = i + 1
    return max(used, 1)


def write_queue_section(client: SheetsClient, changes: pd.DataFrame, edge_tab: str) -> str:
    """Populates Board's Queue body from `live_diff.diff_queue_changes`' output, filtered to the players
    currently ticked into the pool. Called from `dfs sync --live` right after the diff is computed
    -- NOT from `build_board`, since a Sheets formula can't see yesterday's values, only this Python diff
    can. Every row is a player row (name, reason, a live `Pool` dropdown, a hidden `Id`); the
    rows it did not use are hidden, so "nothing changed" is one line instead of twenty empty rows.

    The pool tick lives only on the live sheet, never in the local diff (`sources/edge.py`'s `fetch()` never
    includes it), so it is read here the way `pre_upload` reads it: by Id, off EdgeRaw's own current header
    and Pool column, never assumed from `EDGE_DATA_OFFSET`'s TARGET layout (this can run between an EdgeRaw
    reorder's
    `write_tab` and the next `dfs setup polish`)."""
    if not client.tab_exists(BOARD_TAB):
        return f"{BOARD_TAB}: not present -- skipped"
    if not client.tab_exists(edge_tab):
        return f"{BOARD_TAB}: Queue skipped -- {edge_tab} not present"

    header_rows = client.read_range(edge_tab, "A1:1")
    header = header_rows[0] if header_rows else []
    if "Id" not in header:
        return f"{BOARD_TAB}: Queue skipped -- {edge_tab} has no Id column yet"
    id_col = column_letter(header.index("Id"))
    ids = client.read_range_unformatted(edge_tab, f"{id_col}2:{id_col}1000")
    ticks = client.read_range(edge_tab, f"{POOL_COLUMN}2:{POOL_COLUMN}1000")
    pooled_ids = {
        _canonical_id(ids[i][0])
        for i in range(len(ids))
        if ids[i] and ids[i][0] != "" and i < len(ticks) and ticks[i] and ticks[i][0]
    }
    body = queue_body(changes, pooled_ids, edge_tab=edge_tab)
    client.update_range(BOARD_TAB, f"A{BOARD_QUEUE_FIRST_ROW}:{BOARD_ID_COL}{BOARD_QUEUE_LAST_ROW}", body)
    used = used_queue_rows(body)
    apply_queue_visibility(client, used)
    apply_queue_pool_dropdown(client, queue_player_count(body))
    shown = used if any(str(c).strip() for c in body[0][1:]) else 0
    return f"{BOARD_TAB}: Queue updated ({shown} pooled change(s))"


def queue_player_count(body: list[list]) -> int:
    """How many leading Queue rows are players (they carry the hidden `Id`); the empty-state line does not."""
    count = 0
    for row in body:
        if len(row) > BOARD_ID_COL_INDEX and str(row[BOARD_ID_COL_INDEX]).strip():
            count += 1
        else:
            break
    return count


def apply_queue_pool_dropdown(client: SheetsClient, players: int) -> None:
    """The Pool dropdown on the Queue's player rows only: the "nothing changed" line and the unused rows
    have no player to pool, so they carry no validation (Sam, 2026-10-10)."""
    pool = f"{BOARD_LIST_POOL_COL}{BOARD_QUEUE_FIRST_ROW}:{BOARD_LIST_POOL_COL}{BOARD_QUEUE_LAST_ROW}"
    client.clear_data_validation(BOARD_TAB, pool)
    if players > 0:
        last = BOARD_QUEUE_FIRST_ROW + players - 1
        shown = f"{BOARD_LIST_POOL_COL}{BOARD_QUEUE_FIRST_ROW}:{BOARD_LIST_POOL_COL}{last}"
        client.set_dropdown_validation(BOARD_TAB, shown, pc.POOL_OPTIONS, strict=False)


def size_slate_shape(client: SheetsClient) -> str:
    """Show only as many Slate shape rows as there are games; hide the reserved rest. The section reserves
    `BOARD_SLATE_ROWS` rows (a full slate), and a short slate left blank ones under the last game. Called by
    polish and by every edge sync (the games arrive with the sync), so a longer slate next week opens up."""
    if not client.tab_exists(BOARD_TAB):
        return f"{BOARD_TAB}: not present -- skipped"
    last_col = column_letter(len(BOARD_SLATE_COLHEADER) - 1)
    rows = client.read_range(BOARD_TAB, f"A{BOARD_SLATE_FIRST_ROW}:{last_col}{BOARD_SLATE_LAST_ROW}")
    used = 1
    for i, row in enumerate(rows):
        if any(str(c).strip() for c in row):
            used = i + 1
    first_hidden = BOARD_SLATE_FIRST_ROW + used
    client.unhide_rows(BOARD_TAB, BOARD_SLATE_FIRST_ROW, BOARD_SLATE_LAST_ROW)
    if first_hidden <= BOARD_SLATE_LAST_ROW:
        client.hide_rows(BOARD_TAB, first_hidden, BOARD_SLATE_LAST_ROW)
    return f"{BOARD_TAB}: Slate shape shows {used} game row(s)"


def apply_queue_visibility(client: SheetsClient, used: int) -> None:
    """Show the Queue's first `used` body rows and hide the rest."""
    first_hidden = BOARD_QUEUE_FIRST_ROW + used
    client.unhide_rows(BOARD_TAB, BOARD_QUEUE_FIRST_ROW, first_hidden - 1)
    if first_hidden <= BOARD_QUEUE_LAST_ROW:
        client.hide_rows(BOARD_TAB, first_hidden, BOARD_QUEUE_LAST_ROW)


def board_portfolio_text(
    portfolio: dict[str, float] | None,
    lineups: int,
    gpp_target: float,
    cash_basis: str | None = None,
    top_label: str | None = None,
) -> str:
    """The Pool summary's portfolio line from the Lineups simulator's summary: lineups built, expected cashes,
    P(at least one cash) and P(at least one lineup at the GPP target, or `top_label` when the top-end line
    moves with the slate: "Top 1%"), then the cash line's basis ("cash line 141.3 (season median, 4 weeks)");
    the placeholder when none are built."""
    if not portfolio or lineups <= 0:
        return BOARD_PORTFOLIO_PLACEHOLDER
    return (
        f"{BOARD_PORTFOLIO_PREFIX} {lineups} lineup{'s' if lineups != 1 else ''}  ·  "
        f"{portfolio['expected_cashes']:.1f} expected cashes  ·  "
        f"P(at least one cash) {portfolio['p_any_cash']:.0%}  ·  "
        f"P(at least one {top_label or f'{gpp_target:g}+'}) {portfolio['p_any_gpp']:.0%}"
        + (f"  ·  {cash_basis}" if cash_basis else "")
    )


def write_board_portfolio(
    client: SheetsClient,
    portfolio: dict[str, float] | None,
    lineups: int,
    gpp_target: float,
    cash_basis: str | None = None,
    top_label: str | None = None,
) -> str:
    """Write the portfolio line on the Board (the same numbers as the Lineups simulator's portfolio line)."""
    if not client.tab_exists(BOARD_TAB):
        return f"{BOARD_TAB}: not present -- portfolio skipped"
    text = board_portfolio_text(portfolio, lineups, gpp_target, cash_basis, top_label)
    client.update_range(BOARD_TAB, f"A{BOARD_PORTFOLIO_ROW}", [[text]])
    return f"{BOARD_TAB}: portfolio line written"


# ---------------------------------------------------------------------------
# Slate Grid (Direction F)
# ---------------------------------------------------------------------------


def build_slate_grid(
    client: SheetsClient,
    *,
    games_tab: str,
    weather_tab: str,
    edge_tab: str,
    gps_tab: str,
    team_metrics_tab: str,
) -> str:
    """One row per game instead of one row per player.

    Surfaces AwayRest/HomeRest and DivGame, which `nflverse_games` already
    syncs into GamesRaw and which nothing in the sheet currently displays
    anywhere.

    A9 (2026-09-22): the Wind/Gust VLOOKUPs against `weather_tab` used to
    hardcode both the lookup RANGE's end column and the result INDEX (6
    and 7) -- the last surviving instance of the hardcoded-index bug class
    CLAUDE.md's central hazard section warns about (correct only because
    `sources.weather.WEATHER_COLUMNS`' order happens to match today; a
    reorder there would silently pull the wrong field with no error).
    Both are now derived from `WEATHER_COLUMNS` itself.

    A9's second ask, same day: per-game line movement, appended as `Total
    move`/`Spread move` (same header text `style_movement`'s own
    `_MOVEMENT_SCALED_COLUMNS` already uses). Sourced from `edge_tab`'s
    already-computed per-PLAYER `TotMove`/`SpdMove` -- both are actually
    team-level joins (`derived._attach_line_movement`, keyed by `Team`),
    so any one player on a team carries that team's own value; the HOME
    team's row is used for both, consistently, since `SpdMove` is
    directional (a team's own spread moving one way is the opponent's
    moving the other) and `GamesRaw!$L` (`Spread`, this tab's existing
    column) is already reported from the home team's perspective --
    matching that convention rather than picking a side arbitrarily.
    `TotMove` (the game's total) is identical either way. Confirmed with
    Sam (2026-09-22) that "over the week" means since the slate opened,
    not since the last sync -- which this inherits for free: `edge_tab`'s
    own `TotMove`/`SpdMove` already diff against `nfl_calendar.
    week_start_date` (`sources/edge.py`), not the last sync, so nothing
    new needed building here beyond surfacing the existing columns.

    GPS: `GPS` (the 1-5 score) is read per game from `gps_tab` (`sources/
    tffb_gps.py`'s `GPSRaw`, one row per team) via the HOME team's row --
    it is a per-GAME score, never an EdgeRaw column. Round 5 item 5c REMOVED
    `Model Tot`/`Tot Δ`/`Model Spd`/`Spd Δ`: the worksheet's `Implied Total`
    is Vegas, not a model (see `gps_check.py`), so those four columns only
    ever restated the market. The implied totals are kept as a SANITY
    CHECK: a hidden `GPS off Vegas` column is TRUE when either team's
    implied total is more than `GPS_IMPLIED_MISMATCH_PTS` off Vegas, and a
    conditional-format chip on the visible `GPS` cell reads it (a row swap
    in the source means that game's GPS describes the wrong game).
    """
    g, w, e, gp = _q(games_tab), _q(weather_tab), _q(edge_tab), _q(gps_tab)
    wind_end_col = column_letter(WEATHER_COLUMNS.index("Wind"))
    wind_idx = WEATHER_COLUMNS.index("Wind") + 1
    gust_end_col = column_letter(WEATHER_COLUMNS.index("Gust"))
    gust_idx = WEATHER_COLUMNS.index("Gust") + 1
    team_col = edge_sheet_letter("Team")
    tot_move_end_col = edge_sheet_letter("TotMove")
    tot_move_idx = edge_vlookup_index("TotMove", "Team")
    spd_move_end_col = edge_sheet_letter("SpdMove")
    spd_move_idx = edge_vlookup_index("SpdMove", "Team")
    gps_end_col = column_letter(len(GPS_COLUMNS) - 1)
    gps_implied_idx = GPS_COLUMNS.index("ImpliedTotal") + 1
    gps_score_idx = GPS_COLUMNS.index("GPS") + 1
    games_total_col = _games_col("Total")
    games_spread_col = _games_col("Spread")
    rows = [list(SLATE_HEADER)]
    for r in range(SLATE_GAME_FIRST_ROW, SLATE_GAME_LAST_ROW + 1):
        guard = f'IF({g}!$A{r}="","",'
        away_implied = f'IFERROR(VLOOKUP({g}!$B{r},{gp}!$A:${gps_end_col},{gps_implied_idx},FALSE),"")'
        home_implied = f'IFERROR(VLOOKUP({g}!$C{r},{gp}!$A:${gps_end_col},{gps_implied_idx},FALSE),"")'
        rows.append(
            [
                f'={guard}{g}!$B{r}&" @ "&{g}!$C{r})',
                f"={guard}"
                f'IFERROR(TEXT({g}!$D{r},"ddd")&" "&TEXT({g}!$E{r},"h:mm am/pm"),'
                f'{g}!$D{r}&" "&{g}!$E{r}))',
                f"={guard}{g}!${games_total_col}{r})",
                f"={guard}{g}!${games_spread_col}{r})",
                f"={guard}{g}!$G{r})",
                f'={guard}IFERROR(VLOOKUP({g}!$A{r},{w}!$A:${wind_end_col},{wind_idx},FALSE),""))',
                f'={guard}IFERROR(VLOOKUP({g}!$A{r},{w}!$A:${gust_end_col},{gust_idx},FALSE),""))',
                f'={guard}{g}!$I{r}&" / "&{g}!$J{r})',
                f'={guard}IF({g}!$K{r}=1,"DIV",""))',
                f"={guard}{g}!$F{r})",
                f"={guard}IFERROR(VLOOKUP({g}!$C{r},{e}!${team_col}:${tot_move_end_col},"
                f'{tot_move_idx},FALSE),""))',
                f"={guard}IFERROR(VLOOKUP({g}!$C{r},{e}!${team_col}:${spd_move_end_col},"
                f'{spd_move_idx},FALSE),""))',
                f'={guard}IFERROR(VLOOKUP({g}!$C{r},{gp}!$A:${gps_end_col},{gps_score_idx},FALSE),""))',
                # GameEnv / Pace / PROE / Expl%: both teams' values averaged, the same helper the
                # Board's Slate shape uses (`_edge_team_pair_mean`), away team then home team.
                *[
                    f"={guard}{_edge_team_pair_mean(edge_tab, metric, f'{g}!$B{r}', f'{g}!$C{r}')})"
                    for metric in ("GameEnv", "Pace", "PROE", "Expl%")
                ],
                f"={guard}"
                + _gps_mismatch_formula(
                    away_implied,
                    home_implied,
                    total_ref=f"{g}!${games_total_col}{r}",
                    spread_ref=f"{g}!${games_spread_col}{r}",
                )
                + ")",
                # Round 5 follow-up item 1: on the DK slate iff either team has a player.
                f"={guard}(COUNTIF({e}!${team_col}:${team_col},{g}!$B{r})"
                f"+COUNTIF({e}!${team_col}:${team_col},{g}!$C{r}))>0)",
            ]
        )

    # ---- TEAMS (below the games): one row per team on the week's schedule -------------------
    tm = _q(team_metrics_tab)
    tm_end_col = column_letter(len(TEAM_METRIC_COLUMNS) - 1)
    games_id_range = f"{g}!$A$2:$A$40"
    away_rng = f"{g}!${_games_col('Away')}$2:${_games_col('Away')}$40"
    home_rng = f"{g}!${_games_col('Home')}$2:${_games_col('Home')}$40"
    total_rng = f"{g}!${games_total_col}$2:${games_total_col}$40"
    spread_rng = f"{g}!${games_spread_col}$2:${games_spread_col}$40"
    live = f'{games_id_range}<>""'
    # Vegas implied totals, the same convention `_gps_mismatch_formula` documents: spread is
    # signed from the HOME team's view (positive = home favoured), so home = (total + spread)/2
    # and away = (total - spread)/2. Each game contributes two rows (away block stacked on home
    # block), then one SORT by implied total, highest first, spills Team | Opp | Implied.
    team_pairs = (
        f"{{{away_rng},{home_rng},({total_rng}-{spread_rng})/2;"
        f"{home_rng},{away_rng},({total_rng}+{spread_rng})/2}}"
    )
    teams_spill = (
        f"=IFERROR(ARRAY_CONSTRAIN(SORT(FILTER({team_pairs},{{{live};{live}}}),3,FALSE),"
        f'{SLATE_TEAM_ROWS},3),"")'
    )
    while len(rows) < SLATE_TEAMS_HEADER_ROW - 1:  # blank spacer row(s) under the last game row
        rows.append([""] * len(SLATE_HEADER))
    rows.append([SLATE_TEAMS_TITLE])
    rows.append(list(SLATE_TEAMS_COLHEADER))
    on_slate_col = SLATE_ON_SLATE_COL_INDEX
    for i in range(SLATE_TEAM_ROWS):
        r = SLATE_TEAMS_FIRST_ROW + i
        row = [""] * len(SLATE_HEADER)
        if i == 0:
            row[0] = teams_spill  # spills over A:C of every row below
        for header, (field, whose) in SLATE_TEAMS_LOOKUPS.items():
            key = f"$B{r}" if whose == "opp" else f"$A{r}"
            idx = TEAM_METRIC_COLUMNS.index(field) + 1
            row[SLATE_TEAMS_COLHEADER.index(header)] = (
                f'=IF($A{r}="","",IFERROR(VLOOKUP({key},{tm}!$A:${tm_end_col},{idx},FALSE),""))'
            )
        # On the DK slate iff the team has a player on EdgeRaw (hidden helper the dimming rule reads).
        row[on_slate_col] = f'=IF($A{r}="","",COUNTIF({e}!${team_col}:${team_col},$A{r})>0)'
        rows.append(row)

    client.write_tab(SLATE_TAB, rows)
    return (
        f"{SLATE_TAB}: built ({SLATE_GAME_ROWS} game rows off GamesRaw + WeatherRaw + EdgeRaw + GPSRaw, "
        f"and a TEAMS section off GamesRaw + {team_metrics_tab})"
    )


# ---------------------------------------------------------------------------
# Exposure (Direction E)
# ---------------------------------------------------------------------------


def lineups_built_formula(lineups_tab: str, name_blocks=LINEUPS_NAME_BLOCKS) -> str:
    """`Exposure!H1`: how many lineup blocks hold at least one player. One term per block in `name_blocks`
    (the nine player rows of each; the Total row is not in it), so the divisor follows the blocks and counts
    a lineup the moment Sam types a player into it. Range references shift with the sheet when rows move;
    nothing here is a hardcoded row or position beyond the block table itself."""
    q = _q(lineups_tab)
    terms = [f'(COUNTIF({q}!$A${start}:$A${end},"?*")>0)' for start, end in name_blocks]
    return "=" + "+".join(terms)


def build_exposure(
    client: SheetsClient,
    *,
    edge_tab: str,
    lineups_tab: str,
    lineups_header_row: int = 1,
) -> str:
    """Fills the Exposure tab, which has been a documented feature and a
    single empty cell since the sheet was built.

    Counts each player across the whole of Lineups column A, which holds
    only typed names plus the repeated "Name" header -- a literal string
    that can never collide with a real player name, so this works
    regardless of how the twenty blocks are laid out or move.

    One typed input survives a rebuild: Target (column F, read back and restored before the rewrite).

    Exposure's divisor is `LINEUP_COUNT_CELL` (`H1`), a formula (`lineups_built_formula`): the number of
    Lineups blocks that hold a player. It was a typed number until 2026-10-20, when it stayed at 6 through
    a 15-lineup week and Exposure read 150%; a typed divisor can go stale, a counted one cannot. The share
    is `# Lineups / MAX(1, H1)`, so an empty Lineups tab reads 0%, never `#DIV/0!`. Rebuilding replaces a
    typed H1 left by an older build.

    Part 7.5's portfolio-level headline: distinct QBs used and distinct
    games represented, across the WHOLE build (not per-lineup, which is
    Part 7.5's other half, `sheet_lineup_metrics.py`), plus a plain
    Yes/No flag when two lineups share a QB. Found by reading `Lineups`'
    OWN header (`lineups_header_row`) for its real `Pos.`/`GameID`
    column letters -- never assumed to be EdgeRaw's own letters, since
    the two tabs' column orders differ.
    """
    name = _rng(edge_tab, "Name")
    pos = _rng(edge_tab, "Position")
    salary = _rng(edge_tab, "Salary")
    lu_typed = f"{_q(lineups_tab)}!$A$1:$A"

    lineups_header = client.read_range(lineups_tab, f"A{lineups_header_row}:{lineups_header_row}")
    lineups_header = lineups_header[0] if lineups_header else []
    # Round 5 follow-up item 3: every "is this the same player?" count reads the hidden
    # `Player Key` (DK's canonical name for whatever was typed), so two spellings of one
    # player are one player. Falls back to the typed column when the key column doesn't
    # exist yet. Emptiness tests below stay on the typed column, which is genuinely blank.
    lu = (
        f"{_q(lineups_tab)}!${column_letter(lineups_header.index(LINEUP_KEY_HEADER))}$1:"
        f"${column_letter(lineups_header.index(LINEUP_KEY_HEADER))}"
        if LINEUP_KEY_HEADER in lineups_header
        else lu_typed
    )
    portfolio_cols: dict[str, str] = {}
    if lineups_header:
        for col_name in ("Pos.", "GameID"):
            if col_name in lineups_header:
                portfolio_cols[col_name] = column_letter(lineups_header.index(col_name))

    usage_cell = f"${LINEUP_COUNT_CELL[0]}${LINEUP_COUNT_CELL[1:]}"
    divisor = f"MAX(1,N({usage_cell}))"

    # Preserve any targets already typed, keyed by player name: read back before the rewrite below.
    existing: dict[str, str] = {}
    if client.tab_exists(EXPOSURE_TAB):
        try:
            current = client.read_range(EXPOSURE_TAB, f"A2:F{_EXPOSURE_ROWS}")
            for row in current:
                if len(row) >= 6 and row[0] and row[5]:
                    existing[row[0].strip()] = row[5]
        except Exception:  # noqa: BLE001 - a malformed old tab must not block a rebuild
            existing = {}

    roster = f'=IFERROR(SORT(FILTER({{{name},{pos},{salary}}},{name}<>"",COUNTIF({lu},{name})>0),3,FALSE),"")'

    # Part 7.5: portfolio headline, K1:P1 -- blank (not a broken formula)
    # if Lineups hasn't been through `dfs setup reorder-columns` yet and
    # doesn't have Pos./GameID linked.
    if "Pos." in portfolio_cols and "GameID" in portfolio_cols:
        lu_pos = f"{_q(lineups_tab)}!${portfolio_cols['Pos.']}$1:${portfolio_cols['Pos.']}"
        lu_gameid = f"{_q(lineups_tab)}!${portfolio_cols['GameID']}$1:${portfolio_cols['GameID']}"
        # `key<>""` because the key column holds formula-blanks, which COUNTA would count;
        # ROWS (not COUNTA) so a FILTER of nothing degrades to 0 instead of counting #N/A.
        distinct_qb_count = f'IFERROR(ROWS(UNIQUE(FILTER({lu},{lu_pos}="QB",{lu}<>""))),0)'
        distinct_qbs = f"={distinct_qb_count}"
        # Found live (2026-09-19), same static-label pitfall as Lineups'
        # stale "DEF" bug: `Pos.` is the FIXED slot label, always "QB" for
        # one row per block regardless of whether a name is typed there,
        # so `COUNTIF(lu_pos,"QB")` was always 20 (the block count), never
        # "how many QB slots are actually filled." That made `shared_qb`
        # read "Yes" even with zero real QBs rostered anywhere (20 > 0).
        # `lu,"<>"` requires the Name cell itself (typed by hand, so
        # genuinely blank when empty -- not a formula-blank like GameID)
        # to be non-blank too.
        qb_slots_filled = f'COUNTIFS({lu_pos},"QB",{lu_typed},"<>")'
        shared_qb = f'=IF({qb_slots_filled}>{distinct_qb_count},"Yes","No")'
        # Same header-repeat-text gotcha "Slots filled" (above) already
        # guards against: `lu_gameid` spans every block including each
        # one's own repeated header row, whose GameID cell reads the
        # literal text "GameID" -- a real, non-blank string that passed
        # the old `<>""` filter and always counted as one phantom
        # "distinct game" even with zero real lineups built. Found live
        # (2026-09-19) right after fixing that: with the header text
        # correctly excluded, zero real games in progress makes FILTER's
        # own result set genuinely empty, which FILTER errors on (`#N/A`)
        # rather than returning nothing -- and plain `IFERROR(COUNTA(...),
        # 0)` does NOT catch it, since `COUNTA` absorbs the error into a
        # valid count of 1 (an error value still "counts" as present)
        # *before* IFERROR ever sees an error to catch -- confirmed this
        # was ALSO silently wrong in the already-shipped per-lineup
        # version of this exact idiom (`sheet_lineup_metrics.
        # distinct_games_formula`), fixed there too. `ROWS` does not
        # absorb the error -- it propagates it, so `IFERROR(ROWS(...),0)`
        # genuinely degrades to 0.
        distinct_games = (
            f'=IFERROR(ROWS(UNIQUE(FILTER({lu_gameid},{lu_gameid}<>"",{lu_gameid}<>"GameID"))),0)'
        )
    else:
        distinct_qbs = shared_qb = distinct_games = ""

    rows = [
        [
            "Name",
            "Pos",
            "Salary",
            "# Lineups",
            "Exposure",
            "Target",
            "vs Target",
            lineups_built_formula(lineups_tab),
            "Slots filled",
            f'=COUNTIF({lu_typed},"?*")-COUNTIF({lu_typed},"Name")',
            "Distinct QBs",
            distinct_qbs,
            "Shared QB?",
            shared_qb,
            "Distinct games",
            distinct_games,
        ],
        [roster, "", "", f'=IF($A2="","",COUNTIF({lu},$A2))', f'=IF($A2="","",D2/({divisor}))', "", ""],
    ]
    for r in range(3, _EXPOSURE_ROWS + 1):
        rows.append(
            [
                "",
                "",
                "",
                f'=IF($A{r}="","",COUNTIF({lu},$A{r}))',
                f'=IF($A{r}="","",D{r}/({divisor}))',
                "",
                "",
            ]
        )

    # Re-apply preserved targets and the vs-Target formula.
    for i, row in enumerate(rows[1:], start=2):
        row[6] = f'=IF(OR($A{i}="",$F{i}=""),"",E{i}-F{i})'
    client.write_tab(EXPOSURE_TAB, rows)

    if existing:
        names = client.read_range(EXPOSURE_TAB, f"A2:A{_EXPOSURE_ROWS}")
        restored = [[existing.get((r[0] if r else "").strip(), "")] for r in names]
        while len(restored) < _EXPOSURE_ROWS - 1:
            restored.append([""])
        client.update_range(EXPOSURE_TAB, f"F2:F{_EXPOSURE_ROWS}", restored)

    # H1 has no room for a separate label cell in this header row -- a note stands in for one. An older build
    # left a "typed number" rule on the cell: clear it, the cell is a formula now.
    client.set_note(
        EXPOSURE_TAB,
        LINEUP_COUNT_CELL,
        "Lineups built: how many Lineups blocks hold a player (counted, not typed). "
        "Exposure divides by this.",
    )
    client.clear_data_validation(EXPOSURE_TAB, LINEUP_COUNT_CELL)

    note = f", {len(existing)} target(s) preserved" if existing else ""
    portfolio_note = (
        ", portfolio headline (Distinct QBs/Shared QB?/Distinct games)"
        if distinct_qbs
        else ", portfolio headline skipped -- Lineups' Pos./GameID not linked yet"
    )
    return (
        f"{EXPOSURE_TAB}: built off {lineups_tab} "
        f"(divisor: {EXPOSURE_TAB}!{LINEUP_COUNT_CELL}, the number of built lineups, counted)"
        f"{note}{portfolio_note}"
    )


# ---------------------------------------------------------------------------
# Movement (Direction H)
# ---------------------------------------------------------------------------


MOVEMENT_ROWS = 32  # one row per team on the schedule
MOVEMENT_HEADER_ROW = 3
MOVEMENT_FIRST_ROW = MOVEMENT_HEADER_ROW + 1
MOVEMENT_TOP_PLAYERS = 3
MOVEMENT_HEADER = [
    "Team",
    "Opp",
    "Implied now",
    "Implied move",
    "Total move",
    "Spread move",
    "Kickoff (ET)",
    "Top players",
    "What it means",
]
MOVEMENT_EMPTY = "No line movement recorded yet — run dfs sync at least once this week."


def build_movement(client: SheetsClient, *, edge_tab: str) -> str:
    """The hour before lock: one row per TEAM, ranked by how far its implied total has moved since the start
    of the NFL week (usability round, slice 6: it used to repeat one team's move on every player, TEN -2.0
    about 25 times).

    Columns: Team, Opp, Implied now, Implied move, Total move, Spread move, Kickoff (ET), the team's top 3
    players by projection, and `What it means` ("Their players project lower than at the open"). Sorted by
    |Implied move|; a team whose implied total has not moved is not listed (an unmoved line is 0.0, not
    blank, so filtering on non-blank alone lets a page of zeros through). `Implied now` is
    `(OverUnder - Spread) / 2` from EdgeRaw's own team-perspective Spread (negative = favourite).

    Kickoff is shown in Eastern time: TFFB's `GameStart` is Eastern wall-clock time labelled "Z" (see
    `kickoff.py`), so the text is formatted AS WRITTEN and never converted; there is no "UTC" anywhere on this
    tab. ImpliedMove is blank until at least one `nfl_odds` sync has happened this week, so an unsynced sheet
    says so rather than showing a page of convincing-looking zeros.
    """
    if "ImpliedMove" not in EDGE_SHEET_ORDER:
        return f"{MOVEMENT_TAB}: skipped -- this version has no EdgeRaw ImpliedMove column"

    name = _rng(edge_tab, "Name")
    team = _rng(edge_tab, "Team")
    opp = _rng(edge_tab, "Opp")
    total = _rng(edge_tab, "OverUnder")
    spread = _rng(edge_tab, "Spread")
    move = _rng(edge_tab, "ImpliedMove")
    tot_move = _rng(edge_tab, "TotMove")
    spd_move = _rng(edge_tab, "SpdMove")
    start = _rng(edge_tab, "GameStart")
    projpts = _rng(edge_tab, "ProjPts")

    cond = f'{team}<>"",{move}<>"",ABS({move})>0'
    implied_now = f'IFERROR(({total}-{spread})/2,"")'
    kickoff = (
        f'IFERROR(TEXT(DATEVALUE(LEFT({start},10))+TIMEVALUE(MID({start},12,8)),"ddd h:mm AM/PM")&" ET","")'
    )
    cols = "{" + ",".join([team, opp, implied_now, move, tot_move, spd_move, kickoff]) + "}"
    teams = f"UNIQUE(FILTER({cols},{cond}))"
    body = (
        f"=IFERROR(ARRAY_CONSTRAIN(SORT({teams},ARRAYFORMULA(ABS(INDEX({teams},0,4))),FALSE),"
        f'{MOVEMENT_ROWS},7),"{MOVEMENT_EMPTY}")'
    )
    rows = [
        ["MOVEMENT DESK — how each team's line has moved since the start of the NFL week"],
        [],
        MOVEMENT_HEADER,
        [body],
    ]
    for i in range(MOVEMENT_ROWS):
        r = MOVEMENT_FIRST_ROW + i
        top = (
            f"ARRAY_CONSTRAIN(SORT(FILTER({{{name},{projpts}}},{team}=$A{r},{projpts}>0),2,FALSE),"
            f"{MOVEMENT_TOP_PLAYERS},1)"
        )
        # short: the Team and Implied move columns beside it already say who and by how much
        means = (
            f'IF($D{r}>0,"Their players project higher than at the open",'
            f'"Their players project lower than at the open")'
        )
        cells = [
            f'=IF($A{r}="","",IFERROR(TEXTJOIN(", ",TRUE,{top}),""))',
            f'=IF($A{r}="","",{means})',
        ]
        if r == MOVEMENT_FIRST_ROW:
            rows[r - 1] = [body, "", "", "", "", "", "", *cells]
        else:
            rows.append(["", "", "", "", "", "", "", *cells])
    client.write_tab(MOVEMENT_TAB, rows)
    return (
        f"{MOVEMENT_TAB}: built (one row per team by absolute implied-move, {len(MOVEMENT_HEADER)} columns)"
    )
