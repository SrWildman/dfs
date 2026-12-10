"""`dfs setup build-columns`: put `vs Price`, `CashOwn` and `GppOwn` (`sheet_columns.BUILD_COLUMNS`) right
after `CalPts` on Player Pool and Lineups (usability build PR C).

**What moves.** Three columns are inserted after `CalPts`, so everything right of it on those two tabs shifts
right by three, and Google shifts every reference to it, on every tab. Nothing looks these two tabs up by a
column NUMBER (checked on the Template and Week 14, 2026-12-10: every formula that reads them is a one-column
range), so no VLOOKUP index goes wrong. **PlayerPoolRaw and EdgeRaw are not touched.**

**One request.** The insert, the header cells (Lineups repeats its header per block), the formulas, the number
formats and the widths go in ONE `batchUpdate` per tab: Google applies all of it or none, so a tab is never
left half done.

**Dry run by default.** It prints the plan; `--write` sends it, then reads back: the header must be the old
one with the three names after `CalPts`, every value that was on the tab must still be there under its own
header, the new cells must match EdgeRaw by name, and the tabs that read these two (`WATCHED_TABS`) must not
have changed. `--undo` deletes the three columns again, found by header (Google shifts every reference back).

Idempotent: a tab that has the three columns plans nothing. A tab with only some of them, or with one of them
somewhere else, is refused (nothing written): that is `dfs setup reorder-columns`' job, with a person looking.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from dfs.derived import edge_sheet_letter
from dfs.sheet_columns import BUILD_ANCHOR, BUILD_COLUMNS, BUILD_WIDTHS
from dfs.sheet_links import build_lookup_formula
from dfs.sheets import column_index, column_letter

# Tabs whose formulas read Player Pool or Lineups: read before and after, and compared.
WATCHED_TABS = ("Board", "Exposure")


class BuildColumnsError(ValueError):
    """The tab is not laid out the way this command knows; nothing is written."""


@dataclass(frozen=True)
class TabSpec:
    tab: str
    header_row: int
    blocks: tuple[tuple[int, int], ...]
    header_repeats: tuple[int, ...] = ()

    @property
    def last_row(self) -> int:
        return max(end for _, end in self.blocks) + 2  # Lineups' Total and Remaining rows


@dataclass
class BuildPlan:
    spec: TabSpec
    state: str  # "insert" | "done" | "undo" | "absent" (nothing to undo)
    at: int = -1  # 0-indexed column of the first build column (there already, or to be)
    requests: list[dict] = field(default_factory=list)
    new_header: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        tab = self.spec.tab
        if self.state == "done":
            return [f"{tab}: {', '.join(BUILD_COLUMNS)} already right after {BUILD_ANCHOR}: nothing to do"]
        if self.state == "absent":
            return [f"{tab}: has none of {', '.join(BUILD_COLUMNS)}: nothing to undo"]
        first, last = column_letter(self.at), column_letter(self.at + len(BUILD_COLUMNS) - 1)
        if self.state == "undo":
            return [f"{tab}: delete columns {first}:{last} ({', '.join(BUILD_COLUMNS)})"]
        rows = sum(end - start + 1 for start, end in self.spec.blocks)
        header_rows = ", ".join(map(str, (self.spec.header_row, *self.spec.header_repeats)))
        return [
            f"{tab}: insert {len(BUILD_COLUMNS)} columns at {first}:{last} (right after {BUILD_ANCHOR}): "
            f"{', '.join(BUILD_COLUMNS)}",
            f"  header text on row(s) {header_rows}",
            f"  formulas on {rows} rows ({', '.join(f'{s}-{e}' for s, e in self.spec.blocks)})",
            f"  every column from {first} on moves right by {len(BUILD_COLUMNS)}: "
            f"{self.new_header[self.at + len(BUILD_COLUMNS)]} is now "
            f"{column_letter(self.at + len(BUILD_COLUMNS))}",
            f"  {len(self.requests)} requests, one batch",
        ]


def locate(header: list[str]) -> tuple[str, int]:
    """("done" | "insert", the index the first build column has or would have). Raises on anything else."""
    names = [str(h).strip() for h in header]
    anchor = [i for i, n in enumerate(names) if n == BUILD_ANCHOR]
    if len(anchor) != 1:
        raise BuildColumnsError(f"expected one {BUILD_ANCHOR!r} column, found {len(anchor)}")
    at = anchor[0] + 1
    present = [c for c in BUILD_COLUMNS if c in names]
    if not present:
        return "insert", at
    if names[at : at + len(BUILD_COLUMNS)] == list(BUILD_COLUMNS) and all(
        names.count(c) == 1 for c in BUILD_COLUMNS
    ):
        return "done", at
    where = ", ".join(f"{c} at {column_letter(names.index(c))}" for c in present)
    raise BuildColumnsError(
        f"has {where}, not all three in order right after {BUILD_ANCHOR}: nothing written "
        "(`dfs setup reorder-columns` puts them there)"
    )


def _cells(rows: list[list[str]]) -> list[dict]:
    out = []
    for row in rows:
        values = []
        for cell in row:
            key = "formulaValue" if cell.startswith("=") else "stringValue"
            values.append({"userEnteredValue": {key: cell}})
        out.append({"values": values})
    return out


def plan_tab(
    spec: TabSpec, header: list[str], *, gid: int, edge_tab: str, formats: dict[str, dict] | None = None
) -> BuildPlan:
    """The requests that put the build columns on one tab, from its header row. Pure."""
    names = [str(h).strip() for h in header]
    if "Name" not in names:
        raise BuildColumnsError(f"{spec.tab!r}: no Name column in row {spec.header_row}; nothing written")
    try:
        state, at = locate(names)
    except BuildColumnsError as e:
        raise BuildColumnsError(f"{spec.tab!r} {e}") from e
    if state == "done":
        return BuildPlan(spec, "done", at, [], names)

    n = len(BUILD_COLUMNS)
    name_index = names.index("Name")
    if name_index >= at:
        raise BuildColumnsError(f"{spec.tab!r}: Name sits right of {BUILD_ANCHOR}; nothing written")
    name_col = column_letter(name_index)

    def grid(first_row: int, last_row: int, offset: int = 0, width: int = n) -> dict:
        return {
            "sheetId": gid,
            "startRowIndex": first_row - 1,
            "endRowIndex": last_row,
            "startColumnIndex": at + offset,
            "endColumnIndex": at + offset + width,
        }

    def columns(offset: int, width: int) -> dict:
        start = at + offset
        return {"sheetId": gid, "dimension": "COLUMNS", "startIndex": start, "endIndex": start + width}

    requests: list[dict] = [{"insertDimension": {"range": columns(0, n), "inheritFromBefore": True}}]
    for row in (spec.header_row, *spec.header_repeats):
        requests.append(
            {
                "updateCells": {
                    "range": grid(row, row),
                    "rows": _cells([list(BUILD_COLUMNS)]),
                    "fields": "userEnteredValue",
                }
            }
        )
    for start, end in spec.blocks:
        rows = [
            [build_lookup_formula(row, edge_tab, c, name_col=name_col) for c in BUILD_COLUMNS]
            for row in range(start, end + 1)
        ]
        requests.append(
            {"updateCells": {"range": grid(start, end), "rows": _cells(rows), "fields": "userEnteredValue"}}
        )
        for i, name in enumerate(BUILD_COLUMNS):
            number = (formats or {}).get(name)
            if number:
                requests.append(
                    {
                        "repeatCell": {
                            "range": grid(start, end, i, 1),
                            "cell": {"userEnteredFormat": number},
                            "fields": "userEnteredFormat.numberFormat",
                        }
                    }
                )
    for i, name in enumerate(BUILD_COLUMNS):
        requests.append(
            {
                "updateDimensionProperties": {
                    "range": columns(i, 1),
                    "properties": {"pixelSize": BUILD_WIDTHS[name], "hiddenByUser": False},
                    "fields": "pixelSize,hiddenByUser",
                }
            }
        )
    return BuildPlan(spec, "insert", at, requests, [*names[:at], *BUILD_COLUMNS, *names[at:]])


def plan_undo(spec: TabSpec, header: list[str], *, gid: int) -> BuildPlan:
    """Delete the three columns (only where all three sit right after `CalPts`). Pure."""
    names = [str(h).strip() for h in header]
    state, at = locate(names)
    if state == "insert":
        return BuildPlan(spec, "absent", -1, [], names)
    n = len(BUILD_COLUMNS)
    request = {
        "deleteDimension": {
            "range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": at, "endIndex": at + n}
        }
    }
    return BuildPlan(spec, "undo", at, [request], [*names[:at], *names[at + n :]])


# -- sheet I/O -----------------------------------------------------------------------------------------------


def specs(cfg) -> list[TabSpec]:  # noqa: ANN001
    from dfs.weekly_reset import LINEUPS_NAME_BLOCKS, PLAYER_POOL_HEADER_ROW, PLAYER_POOL_NAME_BLOCKS

    header_rows = [start - 1 for start, _ in LINEUPS_NAME_BLOCKS]
    return [
        TabSpec(cfg.lineups.player_pool_tab, PLAYER_POOL_HEADER_ROW, tuple(PLAYER_POOL_NAME_BLOCKS)),
        TabSpec(cfg.lineups.builder_tab, header_rows[0], tuple(LINEUPS_NAME_BLOCKS), tuple(header_rows[1:])),
    ]


def read_header(client, spec: TabSpec) -> list[str]:  # noqa: ANN001
    rows = client.read_range(spec.tab, f"A{spec.header_row}:{spec.header_row}")
    return [str(h).strip() for h in (rows[0] if rows else [])]


def make_plan(client, spec: TabSpec, *, edge_tab: str, undo: bool = False) -> BuildPlan:  # noqa: ANN001
    from dfs.sheet_style import FIELD_FORMATS

    header = read_header(client, spec)
    gid = client.tab_gid(spec.tab)
    if undo:
        return plan_undo(spec, header, gid=gid)
    formats = {c: {"numberFormat": FIELD_FORMATS[c]["numberFormat"]} for c in BUILD_COLUMNS}
    return plan_tab(spec, header, gid=gid, edge_tab=edge_tab, formats=formats)


def _grid(client, spec: TabSpec, width: int) -> list[list[str]]:  # noqa: ANN001
    rows = client.read_range(spec.tab, f"A1:{column_letter(width - 1)}{spec.last_row}")
    out = []
    for i in range(spec.last_row):
        row = [str(c) for c in rows[i]] if i < len(rows) else []
        out.append(row + [""] * (width - len(row)))
    return out


def _drop_columns(grid: list[list[str]], at: int, n: int) -> list[list[str]]:
    return [[*row[:at], *row[at + n :]] for row in grid]


def _differences(before: list[list[str]], after: list[list[str]], what: str) -> list[str]:
    out = []
    for r, (a, b) in enumerate(zip(before, after, strict=True), start=1):
        for c, (x, y) in enumerate(zip(a, b, strict=True)):
            if x != y:
                out.append(f"{what}: {column_letter(c)}{r} was {x!r}, reads {y!r}")
    return out


def _rectangle(rows: list[list[str]], height: int, width: int) -> list[list[str]]:
    out = [[str(c) for c in row] + [""] * (width - len(row)) for row in rows]
    return out + [[""] * width for _ in range(height - len(out))]


def _watched(client) -> dict[str, list[list[str]]]:  # noqa: ANN001
    return {tab: client.read_tab(tab) for tab in WATCHED_TABS if client.tab_exists(tab)}


def check_values(client, spec: TabSpec, edge_tab: str) -> list[str]:  # noqa: ANN001
    """Every filled row's build cells against EdgeRaw's own cell for that player, by name. Read only."""
    edge = client.read_tab(edge_tab)
    edge_header = [str(h).strip() for h in edge[0]] if edge else []
    missing = [c for c in BUILD_COLUMNS if c not in edge_header]
    if missing:
        return [f"{edge_tab}: no {', '.join(missing)} column yet (a sync adds it); the cells read blank"]
    name_i = column_index(edge_sheet_letter("Name"))
    by_name = {str(row[name_i]).strip(): row for row in edge[1:] if len(row) > name_i}
    header = read_header(client, spec)
    grid = _grid(client, spec, len(header))
    out = []
    for start, end in spec.blocks:
        for row in range(start, end + 1):
            cells = grid[row - 1]
            player = by_name.get(cells[header.index("Name")].strip())
            if player is None:
                continue
            for c in BUILD_COLUMNS:
                i = edge_header.index(c)
                want, got = (str(player[i]) if i < len(player) else ""), cells[header.index(c)]
                if not _same(want, got):
                    out.append(
                        f"{spec.tab}: {cells[header.index('Name')]} {c} reads {got!r}, EdgeRaw {want!r}"
                    )
    return out


def _same(a: str, b: str) -> bool:
    if a == b:
        return True

    def number(text: str) -> float | None:
        raw = text.replace(",", "").replace("+", "").replace("−", "-").strip()
        try:
            return float(raw[:-1]) / 100 if raw.endswith("%") else float(raw)
        except ValueError:
            return None

    x, y = number(a), number(b)
    return x is not None and y is not None and abs(x - y) < 0.051


def apply(client, plan: BuildPlan, *, edge_tab: str, wait=None) -> list[str]:  # noqa: ANN001
    """Send the plan, then read back. Returns the problems found ([] = every check passed)."""
    import time

    spec, n = plan.spec, len(BUILD_COLUMNS)
    header = read_header(client, spec)  # re-read right before the write
    expected_now = (
        [*plan.new_header[: plan.at], *plan.new_header[plan.at + n :]]
        if plan.state == "insert"
        else [*plan.new_header[: plan.at], *BUILD_COLUMNS, *plan.new_header[plan.at :]]
    )
    if header != expected_now:
        raise BuildColumnsError(f"{spec.tab!r}: the header changed since the plan; nothing written")
    before, watched = _grid(client, spec, len(header)), _watched(client)
    client.send_requests(plan.requests)
    (wait or time.sleep)(4)  # let the sheet recalculate

    def problems() -> list[str]:
        now = read_header(client, spec)
        if now != plan.new_header:
            return [f"{spec.tab}: header reads {now}, expected {plan.new_header}"]
        after = _grid(client, spec, len(now))
        old, new = (
            (before, _drop_columns(after, plan.at, n))
            if plan.state == "insert"
            else (
                _drop_columns(before, plan.at, n),
                after,
            )
        )
        found = _differences(old, new, spec.tab)
        for tab, rows in watched.items():
            again = client.read_tab(tab)
            h = max(len(rows), len(again))
            w = max((len(r) for r in [*rows, *again]), default=0)
            found += _differences(_rectangle(rows, h, w), _rectangle(again, h, w), tab)
        if plan.state == "insert":
            found += check_values(client, spec, edge_tab)
        return found

    found = problems()
    if found:  # a slow recalculation reads as a difference: look once more
        (wait or time.sleep)(10)
        found = problems()
    return found
