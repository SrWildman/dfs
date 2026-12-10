"""Player Pool's empty rows, folded (usability build item 13): each position block shows its players and a few
blank rows; the rest of the block is one collapsed row group, whose + sits on the blank row under the block.

**Never deletes a row and never hides a player.** The fold starts `SPARE_ROWS` below the block's last player
(and never above its `MIN_OPEN_ROWS`th row; a block with no players yet is not folded, so a new week fills up
in sight), worked out from the names the sheet shows. `dfs sync` works it out again (`refresh`), so a player
a sync brings in is always in sight, and leaves a fold Sam opened by hand open. Between syncs the blank rows
take the players he adds; a block that outgrows them says so on the row
under it (`hidden_formula`: "2 hidden: press the + at the left").

`dfs setup pool-rows` sets it up (dry run until `--write`; `--undo` takes it off). `refresh` does nothing on a
sheet that was never set up (no `hidden_formula` under its first block), so a sync never changes a sheet's
layout by itself. Row groups Sam made himself (outside the blocks, or across two) are left alone."""

from __future__ import annotations

from dataclasses import dataclass, field

from dfs.sheets import column_letter
from dfs.weekly_reset import PLAYER_POOL_HEADER_ROW, PLAYER_POOL_NAME_BLOCKS

SPARE_ROWS = 3  # blank rows left open under a block's last player: a player and his separator, and one more
MIN_OPEN_ROWS = 6  # a nearly empty block still shows this many rows
NAME_HEADER = "Name"
SALARY_HEADER = "DK Sal"
HIDDEN_TEXT = " hidden: press the +"

Span = tuple[int, int]


class PoolRowsError(ValueError):
    """The tab is not laid out the way this knows, or the read-back differs; nothing more is written."""


def spare_span(block: Span, names: list[str]) -> Span | None:
    """The rows of one block to fold (first, last), from its names top to bottom; None when it is full or has
    no player yet."""
    start, end = block
    used = max((i for i, name in enumerate(names, start=1) if str(name).strip()), default=0)
    if not used:
        return None
    first = start + max(used + SPARE_ROWS, MIN_OPEN_ROWS)
    return (first, end) if first <= end else None


def hidden_formula(block: Span, salary_col: str) -> str:
    """The cell under a block: how many of its players the fold hides. `SUBTOTAL(102, ...)` counts only the
    rows that show; a player row always has a salary."""
    cells = f"${salary_col}${block[0]}:${salary_col}${block[1]}"
    hidden = f"COUNT({cells})-SUBTOTAL(102,{cells})"
    return f'=IF({hidden}>0,{hidden}&"{HIDDEN_TEXT} at the left","")'


@dataclass
class RowsPlan:
    tab: str
    requests: list[dict] = field(default_factory=list)
    target: list[dict] = field(default_factory=list)  # the groups wanted: {"start", "end", "collapsed"}
    notes: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.requests)

    def line(self) -> str:
        rows = sum(g["end"] - g["start"] + 1 for g in self.target)
        spans = ", ".join(f"{g['start']}-{g['end']}" for g in self.target) or "none"
        return f"{self.tab}: {rows} empty rows folded ({spans})"


def _inside(group: dict, blocks: list[Span]) -> int | None:
    """The block a row group sits inside (its index), or None."""
    return next((i for i, (a, b) in enumerate(blocks) if a <= group["start"] and group["end"] <= b), None)


def plan(
    tab: str,
    *,
    gid: int,
    names: list[list[str]],
    groups: list[dict],
    blocks: list[Span] | None = None,
    undo: bool = False,
) -> RowsPlan:
    """The requests that fold each block's spare rows. `names` is each block's Name cells, `groups` the tab's
    row groups now (`SheetsClient.read_row_groups`). Pure."""
    blocks = list(blocks or PLAYER_POOL_NAME_BLOCKS)
    out = RowsPlan(tab)
    crossing = [
        g
        for g in groups
        if _inside(g, blocks) is None and any(g["start"] <= b and g["end"] >= a for a, b in blocks)
    ]
    if crossing or any(g["depth"] > 1 for g in groups):
        out.notes.append(f"{tab}: has a row group of your own over the players; left alone")
        return out
    ours = {_inside(g, blocks): g for g in groups if _inside(g, blocks) is not None}
    for i, block in enumerate(blocks):
        span = None if undo else spare_span(block, names[i])
        if span:
            opened = i in ours and not ours[i]["collapsed"]  # he opened it: it stays open
            out.target.append({"start": span[0], "end": span[1], "collapsed": not opened})
    now = sorted(
        ({k: g[k] for k in ("start", "end", "collapsed")} for g in ours.values()), key=lambda g: g["start"]
    )
    if now == out.target:
        return out

    def rows(first: int, last: int) -> dict:
        return {"sheetId": gid, "dimension": "ROWS", "startIndex": first - 1, "endIndex": last}

    for group in ours.values():
        span = rows(group["start"], group["end"])
        out.requests.append({"deleteDimensionGroup": {"range": span}})
        # A row hidden by a collapsed group stays hidden when the group goes: show it again.
        out.requests.append(
            {
                "updateDimensionProperties": {
                    "range": span,
                    "properties": {"hiddenByUser": False},
                    "fields": "hiddenByUser",
                }
            }
        )
    out.requests += [{"addDimensionGroup": {"range": rows(g["start"], g["end"])}} for g in out.target]
    out.requests += [
        {
            "updateDimensionGroup": {
                "dimensionGroup": {
                    "range": rows(g["start"], g["end"]),
                    "depth": 1,
                    "collapsed": g["collapsed"],
                },
                "fields": "collapsed",
            }
        }
        for g in out.target
    ]
    return out


# -- sheet I/O -----------------------------------------------------------------------------------------------


def _header(client, tab: str) -> list[str]:  # noqa: ANN001
    rows = client.read_range(tab, f"A{PLAYER_POOL_HEADER_ROW}:{PLAYER_POOL_HEADER_ROW}")
    return [str(h).strip() for h in (rows[0] if rows else [])]


def read_names(client, tab: str) -> list[list[str]]:  # noqa: ANN001
    """Each block's Name cells, top to bottom."""
    header = _header(client, tab)
    if NAME_HEADER not in header:
        raise PoolRowsError(f"{tab!r}: no {NAME_HEADER} column in row {PLAYER_POOL_HEADER_ROW}")
    letter = column_letter(header.index(NAME_HEADER))
    first, last = PLAYER_POOL_NAME_BLOCKS[0][0], PLAYER_POOL_NAME_BLOCKS[-1][1]
    cells = client.read_range(tab, f"{letter}{first}:{letter}{last}")

    def name(row: int) -> str:
        line = cells[row - first] if row - first < len(cells) else []
        return str(line[0]).strip() if line else ""

    return [[name(r) for r in range(start, end + 1)] for start, end in PLAYER_POOL_NAME_BLOCKS]


def make_plan(client, tab: str, *, undo: bool = False) -> RowsPlan:  # noqa: ANN001
    return plan(
        tab,
        gid=client.tab_gid(tab),
        names=read_names(client, tab),
        groups=client.read_row_groups(tab),
        undo=undo,
    )


def apply(client, p: RowsPlan) -> None:  # noqa: ANN001
    """Send the plan (one batch: all of it or none) and read the groups back."""
    if not p.changed:
        return
    client.send_requests(p.requests)
    blocks = list(PLAYER_POOL_NAME_BLOCKS)
    now = [
        {k: g[k] for k in ("start", "end", "collapsed")}
        for g in client.read_row_groups(p.tab)
        if _inside(g, blocks) is not None
    ]
    if sorted(now, key=lambda g: g["start"]) != p.target:
        raise PoolRowsError(f"{p.tab!r}: the folded rows read back as {now}, expected {p.target}")


def refresh(client, tab: str) -> str | None:  # noqa: ANN001
    """After a sync: fold to the pool as it is now. None when there is nothing to do (the sheet was never set
    up, or the folds already fit)."""
    if not is_set_up(client, tab):
        return None
    p = make_plan(client, tab)
    if not p.changed:
        return p.notes[0] if p.notes else None
    apply(client, p)
    return p.line()


def is_set_up(client, tab: str) -> bool:  # noqa: ANN001
    """`dfs setup pool-rows --write` ran on this sheet: its line sits under the first block."""
    header = _header(client, tab)
    if NAME_HEADER not in header:
        return False
    cell = f"{column_letter(header.index(NAME_HEADER))}{PLAYER_POOL_NAME_BLOCKS[0][1] + 1}"
    rows = client.read_formula(tab, f"{cell}:{cell}")
    return bool(rows and rows[0] and HIDDEN_TEXT in str(rows[0][0]))


def hidden_cells(client, tab: str) -> dict[str, str]:  # noqa: ANN001
    """The cell under each block -> its `hidden_formula`, by the sheet's own header."""
    header = _header(client, tab)
    missing = [h for h in (NAME_HEADER, SALARY_HEADER) if h not in header]
    if missing:
        raise PoolRowsError(f"{tab!r}: no {', '.join(missing)} column in row {PLAYER_POOL_HEADER_ROW}")
    name, salary = (column_letter(header.index(h)) for h in (NAME_HEADER, SALARY_HEADER))
    return {
        f"{name}{end + 1}": hidden_formula((start, end), salary) for start, end in PLAYER_POOL_NAME_BLOCKS
    }


def write_hidden_cells(client, tab: str, *, undo: bool = False) -> str:  # noqa: ANN001
    """Write (or clear) the "N hidden" cell under each block. A cell holding anything else stops it."""
    wanted = hidden_cells(client, tab)
    for cell in wanted:
        rows = client.read_formula(tab, f"{cell}:{cell}")
        text = str(rows[0][0]).strip() if rows and rows[0] else ""
        if text and HIDDEN_TEXT not in text:
            raise PoolRowsError(f"{tab!r}: {cell} holds {text!r}; nothing written there")
    client.update_ranges(tab, {cell: [["" if undo else formula]] for cell, formula in wanted.items()})
    if not undo:
        from dfs.sheet_style import CRIT_FG

        for cell in wanted:
            client.format_range(tab, cell, {"textFormat": {"bold": True, "foregroundColor": CRIT_FG}})
    return f"{tab}: {'cleared' if undo else 'wrote'} the hidden-player line under {len(wanted)} positions"
