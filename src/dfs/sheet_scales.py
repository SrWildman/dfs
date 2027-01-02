"""The hidden `Scales` tab: every colour-scale anchor of the big tabs, worked out once.

A gradient rule's ends and midpoint are formulas (a percentile or a median of the column,
`sheet_color_scales`), and Google Sheets works them out again for every cell the rule colours. On EdgeRaw that
is 32 rules over about 1,000 rows, each re-reading its whole column, so every write to EdgeRaw kept the sheet
busy for over a minute and whatever read the sheet next waited for it (2027-01-01).

Here each anchor formula sits in one cell of `Scales`, and the rule reads that cell. Same formula, same
number, same colour; it is only worked out once. A rule can read another tab only through `INDIRECT`, so its
text holds a literal cell of `Scales`; nothing ever inserts a row or column there, and `store_anchors` writes
the cells and hands back the rules that read them together, so the two can't drift apart. The formulas ON
`Scales` are ordinary references, which Sheets moves itself when a column is inserted on EdgeRaw.

Each tab owns a pair of columns, label and formula, found by the tab's name in row 1.
"""

from __future__ import annotations

from dfs.sheets import SheetsClient, column_letter

SCALES_TAB = "Scales"
READS = f'=INDIRECT("{SCALES_TAB}'  # how every rule that reads the tab begins
ANCHOR_KEYS = ("min_value", "mid_value", "max_value")
_WORDS = {"min_value": "low end", "mid_value": "middle", "max_value": "high end"}
NOTE = "Where each colour scale starts, turns and ends. The colours on EdgeRaw and PlayerPoolRaw read these."


def quoted(tab: str) -> str:
    """`tab` as a formula names it: in quotes only when it needs them."""
    return tab if tab.isalnum() else "'" + tab.replace("'", "''") + "'"


def anchor_rows(specs: list[dict], names: list[str]) -> list[list[str]]:
    """`[label, formula]` for every formula anchor of `specs` (`names` is each spec's column name), in the
    order the rules read them. An anchor that is a plain number stays in its rule."""
    return [
        [f"{name} {_WORDS[key]}", spec[key]]
        for spec, name in zip(specs, names, strict=True)
        for key in ANCHOR_KEYS
        if str(spec.get(key) or "").startswith("=")
    ]


def _pair_for(tab: str, header: list[str]) -> int:
    """The 0-based label column of `tab`'s pair: the one it has, else the first free one."""
    if tab in header:
        return header.index(tab)
    used = [i for i, cell in enumerate(header) if str(cell).strip()]
    return 0 if not used else (max(used) // 2 + 1) * 2


def _header(client: SheetsClient) -> list[str]:
    rows = client.read_range(SCALES_TAB, "A1:Z1")
    return list(rows[0]) if rows else []


def store_anchors(client: SheetsClient, tab: str, specs: list[dict], names: list[str]) -> list[dict]:
    """Write `tab`'s anchors to `Scales` (made, and hidden, if the sheet has none) and return `specs` reading
    them from there. Anything left below from a longer list is blanked."""
    rows = anchor_rows(specs, names)
    if not rows:
        return specs
    if client.tab_exists(SCALES_TAB):
        header, filled = _header(client), len(client.read_range(SCALES_TAB, "A1:Z"))
    else:
        client.write_tab(SCALES_TAB, [[""]])
        client.set_tab_properties(SCALES_TAB, hidden=True)
        client.set_note(SCALES_TAB, "A1", NOTE)
        header, filled = [], 0
    first = _pair_for(tab, header)
    label, value = column_letter(first), column_letter(first + 1)
    grid = [[tab, "Value"], *rows]
    last = max(filled, len(grid))
    client.update_range(
        SCALES_TAB, f"{label}1:{value}{last}", grid + [["", ""] for _ in range(last - len(grid))]
    )
    out, row = [], 1
    for spec in specs:
        spec = dict(spec)
        for key in ANCHOR_KEYS:
            if str(spec.get(key) or "").startswith("="):
                row += 1
                spec[key] = f'{READS}!${value}${row}")'
        out.append(spec)
    return out


def drift(client, tab: str, want: list[list[str]]) -> str | None:
    """What is wrong with `tab`'s anchors on the sheet, or None. `want` is `anchor_rows` for its columns. The
    cells are matched by label, not by place: a column moved on `tab` takes its formula along, and the rule
    still reads the right cell."""
    header = _header(client)
    if tab not in header:
        return f"has no column for {tab}"
    first = header.index(tab)
    label, value = column_letter(first), column_letter(first + 1)
    rows = client.read_formula(SCALES_TAB, f"{label}2:{value}")  # to the end: a dropped column leaves spares
    got = {str(r[0]): _plain(str(r[1])) for r in rows if len(r) > 1}
    wrong = [name for name, formula in want if got.get(name) != _plain(formula)]
    if wrong:
        return f"does not hold {tab}'s {wrong[0]}" + (f" and {len(wrong) - 1} more" if len(wrong) > 1 else "")
    return None


def rules_drift(client, tab: str) -> str | None:
    """What is wrong with `tab`'s colour rules, or None: gone (a `dfs setup polish` that stopped halfway), or
    working an anchor out themselves again (an older version's polish), which is the slow way."""
    rules = client.gradient_anchors(tab)
    if rules is None:
        return None
    if not rules:
        return f"{tab} has no colour scales"
    own = sum(any(v.startswith("=") and not v.startswith(READS) for v in rule) for rule in rules)
    if own:
        return f"{own} colour scale(s) on {tab} work themselves out cell by cell, which makes a sync wait"
    return None


def _plain(formula: str) -> str:
    """Sheets drops the quotes round a tab name that does not need them, and spaces after a comma."""
    return formula.replace("'", "").replace(" ", "").upper()


__all__ = ["SCALES_TAB", "anchor_rows", "drift", "quoted", "rules_drift", "store_anchors"]
