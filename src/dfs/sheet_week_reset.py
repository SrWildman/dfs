"""Sheet I/O for the week-specific inventory (`weekly_reset.WEEK_SPECIFIC`): what `dfs week new` was handed
(a copy of the Template or of last week's sheet), the reset of every range on the inventory, and the read-back
that stops `week new` before config.toml changes when any range still holds something.

Every position comes from a header, a label, config.toml or a named constant (`weekly_reset`,
`sheet_views`); nothing here types a row or column number. `reset_views` writes only the sheet it is given;
nothing here writes a local file (the Stacks tab is not written through `sheet_stacks.write_stacks`, which
saves the Week page's copy).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from dfs.config import Config
from dfs.sheets import SheetsClient, column_letter
from dfs.weekly_reset import (
    DK_UPLOAD_RANGE,
    LINEUPS_TOTALS_ROWS,
    PLAYER_POOL_CONTROL_DEFAULT_TYPE,
    PLAYER_POOL_CONTROL_HINT,
    PLAYER_POOL_CONTROL_ROW,
    PLAYER_POOL_HEADER_ROW,
    PLAYER_POOL_NAME_BLOCKS,
    WEEK_SPECIFIC,
    SheetSource,
    bankroll_ledger_ranges,
    detect_source,
    filled_cells,
    filled_row_label,
    lineups_typed_ranges,
)

TARGET_HEADER = "Target"
DECISIONS_HEADING = "THIS WEEK, YOUR DECISIONS"
STACKS_PLACEHOLDER = [
    ["STACKS"],
    ["Not built for this week yet: `dfs sync` builds it (or `dfs stacks`). Nothing here is typed."],
]
_WHY = {r.key: r.why for r in WEEK_SPECIFIC}


@dataclass(frozen=True)
class Leftover:
    """A cell the read-back found still holding last week's value."""

    key: str  # the `WEEK_SPECIFIC` entry
    cell: str  # Tab!A1
    value: str

    def line(self) -> str:
        return f"{self.cell} still holds {self.value[:60]!r} ({_WHY[self.key]})"


def _ledgers(cfg: Config) -> list[tuple[str, str]]:
    b = cfg.bankroll
    return bankroll_ledger_ranges(b.cash, b.gpp, b.bets, b.other_table())


def _first_filled(rows: list[list], first_row: int, first_col: int = 0) -> tuple[str, str] | None:
    """(A1 cell, value) of the first non-blank cell of `rows` read from `first_row`/`first_col`."""
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            if str(value).strip():
                return f"{column_letter(first_col + j)}{first_row + i}", str(value)
    return None


def _start(a1: str) -> tuple[int, int]:
    """Row and 0-based column of a range's top-left cell ("D17:E101" -> (17, 3))."""
    head = a1.split(":")[0]
    letters = "".join(c for c in head if c.isalpha())
    digits = "".join(c for c in head if c.isdigit())
    col = 0
    for c in letters.upper():
        col = col * 26 + (ord(c) - 64)
    return int(digits or 1), col - 1


def _header(client: SheetsClient, tab: str, row: int = 1) -> list[str]:
    got = client.read_range(tab, f"A{row}:{row}")
    return [str(h).strip() for h in (got[0] if got else [])]


# --- detection ----------------------------------------------------------------------------------------------


def read_source(client: SheetsClient, cfg: Config, title: str, week: int) -> SheetSource:
    """Read the three signals `weekly_reset.detect_source` decides on. Read only."""
    from dfs.sheet_week_carry import read_results, read_season, results_value_names, season_value_names

    ledgers = _ledgers(cfg)
    ledger_cells: dict[str, int] = {}
    if ledgers and client.tab_exists(cfg.bankroll.tab):
        got = client.batch_read_ranges([(cfg.bankroll.tab, rng) for _, rng in ledgers])
        for (label, _), rows in zip(ledgers, got, strict=True):
            label = label.removesuffix(" key")
            ledger_cells[label] = ledger_cells.get(label, 0) + filled_cells(rows)
    previous: dict[str, str] = {}
    label = str(week - 1)
    results, season = read_results(client, cfg), read_season(client, cfg)
    for tab, names in (
        (results, results_value_names(results, results) if results else []),
        (season, season_value_names(season, season) if season else []),
    ):
        if tab is not None and filled_row_label(tab.rows, tab.cols, names, label):
            previous[tab.tab] = f"Week {label}"
    return detect_source(title, week, ledger_cells=ledger_cells, previous_rows=previous)


# --- the reset of the ranges `clear_previous_week` and `clear_synced_tabs` do not cover -------------------


def reset_views(client: SheetsClient, cfg: Config) -> list[str]:
    """The Lineups scoreboard, Exposure's Target, the Edge Finder, the Board's Queue and Portfolio line, the
    Stacks tab and the Contests decisions block, each back to what a new week starts with. A tab the sheet
    does not have is skipped and said. Raises on a Sheets error (the read-back would stop `week new`
    anyway)."""
    from dfs import edge_finder_tab as eft
    from dfs import sheet_edge_finder
    from dfs import sheet_views as sv
    from dfs.sheet_contests import CONTESTS_TAB
    from dfs.stacks_tab import STACKS_TAB

    edge_tab = cfg.google_sheets.tab_mappings.get("edge", "EdgeRaw")
    done: list[str] = []

    lineups = cfg.lineups.builder_tab
    if client.tab_exists(lineups):
        cells = _scoreboard_cells(client, lineups)
        if cells:
            client.clear_ranges(lineups, cells)
            done.append(f"{lineups}: cleared the scoreboard on {len(LINEUPS_TOTALS_ROWS)} Total rows")
        else:
            done.append(f"{lineups}: no scoreboard columns -- left as it is")

    if client.tab_exists(sv.EXPOSURE_TAB):
        header = _header(client, sv.EXPOSURE_TAB)
        if TARGET_HEADER in header:
            col = column_letter(header.index(TARGET_HEADER))
            client.clear_ranges(sv.EXPOSURE_TAB, [f"{col}2:{col}"])
            done.append(f"{sv.EXPOSURE_TAB}: cleared {TARGET_HEADER} ({col})")
        else:
            done.append(f"{sv.EXPOSURE_TAB}: no {TARGET_HEADER} column -- left as it is")
    else:
        done.append(f"{sv.EXPOSURE_TAB}: not present -- skipped")

    if client.tab_exists(eft.EDGE_FINDER_TAB):
        sheet_edge_finder.write_tab(client, None, edge_tab=edge_tab)
        done.append(f"{eft.EDGE_FINDER_TAB}: written in its empty state (the sync fills it)")
    else:
        done.append(f"{eft.EDGE_FINDER_TAB}: not present -- skipped")

    if client.tab_exists(sv.BOARD_TAB):
        body = sv.queue_body(_no_changes(), set(), edge_tab=edge_tab)
        client.update_range(
            sv.BOARD_TAB, f"A{sv.BOARD_QUEUE_FIRST_ROW}:{sv.BOARD_ID_COL}{sv.BOARD_QUEUE_LAST_ROW}", body
        )
        sv.apply_queue_visibility(client, sv.used_queue_rows(body))
        sv.apply_queue_pool_dropdown(client, 0)
        client.update_range(sv.BOARD_TAB, f"A{sv.BOARD_PORTFOLIO_ROW}", [[sv.BOARD_PORTFOLIO_PLACEHOLDER]])
        done.append(f"{sv.BOARD_TAB}: Queue emptied, Portfolio line back to its placeholder")
    else:
        done.append(f"{sv.BOARD_TAB}: not present -- skipped")

    if client.tab_exists(STACKS_TAB):
        client.write_tab(STACKS_TAB, STACKS_PLACEHOLDER)
        client.clear_notes(STACKS_TAB, "A1:Z200")
        client.clear_conditional_formats(STACKS_TAB)
        done.append(f"{STACKS_TAB}: emptied (the sync rebuilds it)")
    else:
        done.append(f"{STACKS_TAB}: not present -- skipped")

    if client.tab_exists(CONTESTS_TAB):
        block = _decisions_block(client.read_tab(CONTESTS_TAB))
        if block is None:
            done.append(f"{CONTESTS_TAB}: no decisions block -- nothing to clear")
        else:
            first, last, width = block
            client.clear_ranges(CONTESTS_TAB, [f"A{first}:{column_letter(width - 1)}{last}"])
            done.append(f"{CONTESTS_TAB}: cleared last week's decisions block (rows {first}-{last})")
    else:
        done.append(f"{CONTESTS_TAB}: not present -- skipped")
    return done


def _scoreboard_cells(client: SheetsClient, tab: str) -> list[str]:
    """The simulator's cells on every Total row, by header (`sheet_lineup_sim.sim_slots`); [] without them."""
    from dfs.sheet_lineup_sim import sim_slots

    slots = sim_slots(_header(client, tab)) or []
    return [f"{column_letter(i)}{row}" for row in LINEUPS_TOTALS_ROWS for i in slots]


def _no_changes() -> pd.DataFrame:
    return pd.DataFrame({"Id": [], "Name": [], "Position": [], "Team": [], "Reason": []})


def _decisions_block(rows: list[list]) -> tuple[int, int, int] | None:
    """(first row, last row, width) of the decisions block: its heading down to the row before the first
    blank one, found by the heading's text. None when the tab has no such heading."""
    for i, row in enumerate(rows):
        if any(str(c).startswith(DECISIONS_HEADING) for c in row):
            last = i
            for j in range(i + 1, len(rows)):
                if not any(str(c).strip() for c in rows[j]):
                    break
                last = j
            width = max(len(r) for r in rows[i : last + 1]) or 1
            return i + 1, last + 1, width
    return None


# --- the read-back ------------------------------------------------------------------------------------------


def verify(client: SheetsClient, cfg: Config, source_names: list[str]) -> list[Leftover]:
    """Read back every range on `weekly_reset.WEEK_SPECIFIC`: an empty list when each holds what a new week
    starts with, else the cells that do not (at most the first per range). Read only."""
    out: list[Leftover] = []
    for check in _CHECKS.values():
        out += check(client, cfg, source_names)
    return out


def _check_lineups(client, cfg, _names) -> list[Leftover]:  # noqa: ANN001
    tab = cfg.lineups.builder_tab
    if not client.tab_exists(tab):
        return []
    ranges = lineups_typed_ranges()
    for rng, rows in zip(ranges, client.batch_read_ranges([(tab, r) for r in ranges]), strict=True):
        row, col = _start(rng)
        hit = _first_filled(rows, row, col)
        if hit:
            return [Leftover("lineups", f"{tab}!{hit[0]}", hit[1])]
    return []


def _check_scoreboard(client, cfg, _names) -> list[Leftover]:  # noqa: ANN001
    tab = cfg.lineups.builder_tab
    if not client.tab_exists(tab):
        return []
    cells = _scoreboard_cells(client, tab)
    if not cells:
        return []
    for cell, rows in zip(cells, client.batch_read_ranges([(tab, c) for c in cells]), strict=True):
        if filled_cells(rows):
            return [Leftover("lineups-scoreboard", f"{tab}!{cell}", str(rows[0][0]))]
    return []


def _check_pool_box(client, cfg, _names) -> list[Leftover]:  # noqa: ANN001
    tab = cfg.lineups.player_pool_tab
    if not client.tab_exists(tab):
        return []
    header = _header(client, tab, PLAYER_POOL_HEADER_ROW)
    if "Name" not in header:
        return []
    i = header.index("Name")
    row = client.read_range(tab, f"A{PLAYER_POOL_CONTROL_ROW}:{column_letter(i)}{PLAYER_POOL_CONTROL_ROW}")
    cells = list(row[0]) if row else []
    cells += [""] * (i + 1 - len(cells))
    out = []
    box = str(cells[i]).strip()
    if box != PLAYER_POOL_CONTROL_HINT:
        out.append(Leftover("pool-box", f"{tab}!{column_letter(i)}{PLAYER_POOL_CONTROL_ROW}", box))
    if i > 0 and str(cells[i - 1]).strip() != PLAYER_POOL_CONTROL_DEFAULT_TYPE:
        out.append(
            Leftover("pool-box", f"{tab}!{column_letter(i - 1)}{PLAYER_POOL_CONTROL_ROW}", str(cells[i - 1]))
        )
    return out


def _check_pool_names(client, cfg, _names) -> list[Leftover]:  # noqa: ANN001
    tab = cfg.lineups.player_pool_tab
    if not client.tab_exists(tab):
        return []
    header = _header(client, tab, PLAYER_POOL_HEADER_ROW)
    if "Name" not in header:
        return []
    col = column_letter(header.index("Name"))
    first, last = PLAYER_POOL_NAME_BLOCKS[0][0], PLAYER_POOL_NAME_BLOCKS[-1][1]
    rows = client.read_formula(tab, f"{col}{first}:{col}{last}")
    for i, row in enumerate(rows):
        value = str(row[0]).strip() if row else ""
        if value and not value.startswith("="):
            return [Leftover("pool-names", f"{tab}!{col}{first + i}", value)]
    return []


def _check_whole_range(key: str, tab: str, rng: str):  # noqa: ANN202
    def check(client, _cfg, _names) -> list[Leftover]:  # noqa: ANN001
        if not client.tab_exists(tab):
            return []
        row, col = _start(rng)
        hit = _first_filled(client.read_range(tab, rng), row, col)
        return [Leftover(key, f"{tab}!{hit[0]}", hit[1])] if hit else []

    return check


def _check_dk_upload(client, cfg, names) -> list[Leftover]:  # noqa: ANN001
    return _check_whole_range("dk-upload", cfg.lineups.upload_tab, DK_UPLOAD_RANGE)(client, cfg, names)


def _check_edge_pool(client, cfg, _names) -> list[Leftover]:  # noqa: ANN001
    from dfs.sources.edge import POOL_COLUMN, POOL_HEADER

    tab = cfg.google_sheets.tab_mappings.get("edge")
    if not tab or not client.tab_exists(tab):
        return []
    header = _header(client, tab)
    col = column_letter(header.index(POOL_HEADER)) if POOL_HEADER in header else POOL_COLUMN
    return _check_whole_range("edge-pool", tab, f"{col}2:{col}")(client, cfg, _names)


def _check_exposure(client, cfg, _names) -> list[Leftover]:  # noqa: ANN001
    from dfs.sheet_views import EXPOSURE_TAB

    if not client.tab_exists(EXPOSURE_TAB):
        return []
    header = _header(client, EXPOSURE_TAB)
    if TARGET_HEADER not in header:
        return []
    col = column_letter(header.index(TARGET_HEADER))
    return _check_whole_range("exposure-target", EXPOSURE_TAB, f"{col}2:{col}")(client, cfg, _names)


def _check_ledgers(client, cfg, _names) -> list[Leftover]:  # noqa: ANN001
    tab, ranges = cfg.bankroll.tab, [rng for _, rng in _ledgers(cfg)]
    if not ranges or not client.tab_exists(tab):
        return []
    for rng, rows in zip(ranges, client.batch_read_ranges([(tab, r) for r in ranges]), strict=True):
        row, col = _start(rng)
        hit = _first_filled(rows, row, col)
        if hit:
            return [Leftover("bankroll-ledgers", f"{tab}!{hit[0]}", hit[1])]
    return []


def _check_suggested(client, _cfg, _names) -> list[Leftover]:  # noqa: ANN001
    from dfs.sheet_suggested import TAB, read_state

    if not client.tab_exists(TAB):
        return []
    state = read_state(client)
    if state.builds:
        return [Leftover("suggested", f"{TAB}!(builds)", f"{len(state.builds)} build(s)")]
    typed = {k: v for k, v in state.rules.by_label().items() if str(v).strip()}
    if typed:
        label, value = next(iter(typed.items()))
        return [Leftover("suggested", f"{TAB}!(rules box, {label})", value)]
    if state.layout_problem:
        return [Leftover("suggested", f"{TAB}!(layout)", state.layout_problem)]
    return []


def _check_edge_finder(client, cfg, _names) -> list[Leftover]:  # noqa: ANN001
    from dfs import edge_finder_tab as eft
    from dfs.sheet_edge_finder import tab_rows

    tab = eft.EDGE_FINDER_TAB
    if not client.tab_exists(tab):
        return []
    edge_tab = cfg.google_sheets.tab_mappings.get("edge", "EdgeRaw")
    allowed = {
        str(c).strip()
        for row in tab_rows(eft.build_layout(None, edge_tab_name=edge_tab), edge_tab)
        for c in row
    }
    allowed.add("All ↗")  # a view link, rendered
    for i, row in enumerate(client.read_tab(tab)):
        for j, value in enumerate(row):
            text = str(value).strip()
            if text and text not in allowed:
                return [Leftover("edge-finder", f"{tab}!{column_letter(j)}{i + 1}", text)]
    return []


def _check_board_queue(client, _cfg, _names) -> list[Leftover]:  # noqa: ANN001
    from dfs import sheet_views as sv

    if not client.tab_exists(sv.BOARD_TAB):
        return []
    rng = f"A{sv.BOARD_QUEUE_FIRST_ROW}:{sv.BOARD_ID_COL}{sv.BOARD_QUEUE_LAST_ROW}"
    for i, row in enumerate(client.read_range(sv.BOARD_TAB, rng)):
        for j, value in enumerate(row):
            text = str(value).strip()
            if text and text != sv.BOARD_QUEUE_EMPTY:
                cell = f"{sv.BOARD_TAB}!{column_letter(j)}{sv.BOARD_QUEUE_FIRST_ROW + i}"
                return [Leftover("board-queue", cell, text)]
    return []


def _check_board_portfolio(client, _cfg, _names) -> list[Leftover]:  # noqa: ANN001
    from dfs import sheet_views as sv

    if not client.tab_exists(sv.BOARD_TAB):
        return []
    got = client.read_range(sv.BOARD_TAB, f"A{sv.BOARD_PORTFOLIO_ROW}")
    portfolio = str(got[0][0]).strip() if got and got[0] else ""
    if portfolio != sv.BOARD_PORTFOLIO_PLACEHOLDER:
        return [Leftover("board-portfolio", f"{sv.BOARD_TAB}!A{sv.BOARD_PORTFOLIO_ROW}", portfolio)]
    return []


def _check_stacks(client, _cfg, _names) -> list[Leftover]:  # noqa: ANN001
    from dfs.stacks_tab import STACKS_TAB

    if not client.tab_exists(STACKS_TAB):
        return []
    want = [[str(c) for c in row] for row in STACKS_PLACEHOLDER]
    for i, row in enumerate(client.read_tab(STACKS_TAB)):
        for j, value in enumerate(row):
            text = str(value).strip()
            expected = want[i][j] if i < len(want) and j < len(want[i]) else ""
            if text != expected:
                return [Leftover("stacks", f"{STACKS_TAB}!{column_letter(j)}{i + 1}", text)]
    return []


def _check_contests(client, _cfg, _names) -> list[Leftover]:  # noqa: ANN001
    from dfs.sheet_contests import CONTESTS_TAB

    if not client.tab_exists(CONTESTS_TAB):
        return []
    rows = client.read_tab(CONTESTS_TAB)
    block = _decisions_block(rows)
    if block is None:
        return []
    first = block[0]
    heading = next(str(c) for c in rows[first - 1] if str(c).startswith(DECISIONS_HEADING))
    return [Leftover("contests-decisions", f"{CONTESTS_TAB}!A{first}", heading)]


def _check_synced(client, cfg, source_names) -> list[Leftover]:  # noqa: ANN001
    mappings = cfg.google_sheets.tab_mappings
    for name in source_names:
        tab = mappings.get(name)
        if not tab or not client.tab_exists(tab):
            continue
        rows = client.read_tab(tab)
        hit = _first_filled(rows[1:], 2) if name == "edge" else _first_filled(rows, 1)  # its header stays
        if hit:
            return [Leftover("synced-tabs", f"{tab}!{hit[0]}", hit[1])]
    return []


_CHECKS = {
    "lineups": _check_lineups,
    "lineups-scoreboard": _check_scoreboard,
    "pool-box": _check_pool_box,
    "pool-names": _check_pool_names,
    "dk-upload": _check_dk_upload,
    "edge-pool": _check_edge_pool,
    "exposure-target": _check_exposure,
    "bankroll-ledgers": _check_ledgers,
    "suggested": _check_suggested,
    "edge-finder": _check_edge_finder,
    "board-queue": _check_board_queue,
    "board-portfolio": _check_board_portfolio,
    "stacks": _check_stacks,
    "contests-decisions": _check_contests,
    "synced-tabs": _check_synced,
}
