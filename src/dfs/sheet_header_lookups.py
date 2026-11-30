"""`dfs setup header-lookups`: rewrite the sheet's hand-built VLOOKUPs as header lookups
(`sheet_literal_lookups`), proving every resolved value is unchanged.

Per tab, upstream first (oddsFinal, SoSComb, then PlayerPoolRaw):

1. find each lookup's column by its row-1 header and read the column's formulas and values;
2. plan: a cell holding the legacy VLOOKUP is rewritten, one already in the header form is left alone, a blank
   one is left blank; **any other formula stops the tab** (nothing on it is written: a hand edit always wins);
3. re-read the formulas and refuse if anything changed since step 1;
4. write every planned cell in one request (`update_ranges`);
5. read back: the formulas must be the header form and every value must equal its value before. On any
   difference the tab's cells are written back to the legacy formulas and the command stops there.

Idempotent: a sheet already rewritten plans nothing and writes nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from dfs import sheet_literal_lookups as sll
from dfs.sheets import column_letter


class HeaderLookupError(Exception):
    pass


@dataclass
class TabResult:
    tab: str
    rewritten: dict[str, int] = field(default_factory=dict)  # header -> cells rewritten
    already: dict[str, int] = field(default_factory=dict)  # header -> cells already in the header form
    skipped: str = ""  # why the tab was left alone, if it was

    def line(self) -> str:
        if self.skipped:
            return f"{self.tab}: left alone ({self.skipped})"
        done = sum(self.rewritten.values())
        if not done:
            return f"{self.tab}: already by header ({sum(self.already.values())} cells), nothing written"
        cols = ", ".join(f"{h} {n}" for h, n in self.rewritten.items())
        return f"{self.tab}: {done} cells rewritten by header ({cols}); every value read back unchanged"


def _read(
    client, tab: str, columns: dict[str, tuple[int, sll.HeaderLookup]], last_row: int, *, formulas: bool
):
    """Each lookup column's cells from its first formula row to `last_row`, in one read of the span they
    cover (formula text or resolved values)."""
    first_row = min(lu.first_row for _, lu in columns.values())
    lo = min(i for i, _ in columns.values())
    hi = max(i for i, _ in columns.values())
    rng = f"{column_letter(lo)}{first_row}:{column_letter(hi)}{last_row}"
    grid = client.read_formula(tab, rng) if formulas else client.read_range(tab, rng)
    out = {}
    for head, (i, lookup) in columns.items():
        cells = [str(row[i - lo]) if i - lo < len(row) else "" for row in grid]
        cells += [""] * (last_row - first_row + 1 - len(cells))
        out[head] = cells[lookup.first_row - first_row :]
    return out


def rewrite_tab(client, tab: str) -> TabResult:
    result = TabResult(tab)
    lookups = sll.lookups_for(tab)
    top = client.read_range(tab, "A1:1")
    header = [str(h).strip() for h in (top[0] if top else [])]
    missing = [lu.header for lu in lookups if lu.header not in header]
    if missing:
        result.skipped = f"no {', '.join(repr(m) for m in missing)} column in row 1"
        return result
    columns = {lu.header: (header.index(lu.header), lu) for lu in lookups}
    last_row = client.row_count(tab)
    before_f = _read(client, tab, columns, last_row, formulas=True)
    before_v = _read(client, tab, columns, last_row, formulas=False)

    planned: dict[str, list[list[str]]] = {}
    legacy_back: dict[str, list[list[str]]] = {}
    for head, (index, lookup) in columns.items():
        letter = column_letter(index)
        kinds = [sll.kind(lookup, lookup.first_row + i, f) for i, f in enumerate(before_f[head])]
        others = [lookup.first_row + i for i, k in enumerate(kinds) if k == "other"]
        if others:
            shown = ", ".join(f"{letter}{r}" for r in others[:5]) + (" ..." if len(others) > 5 else "")
            result.skipped = f"{head!r} holds a formula that is neither form at {shown}: a hand edit wins"
            return result
        result.already[head] = kinds.count("header")
        rows = [i for i, k in enumerate(kinds) if k == "legacy"]
        result.rewritten[head] = len(rows)
        for i in rows:
            r = lookup.first_row + i
            planned[f"{letter}{r}"] = [[lookup.formula_at(r)]]
            legacy_back[f"{letter}{r}"] = [[lookup.legacy_at(r)]]
    if not planned:
        return result

    if _read(client, tab, columns, last_row, formulas=True) != before_f:
        raise HeaderLookupError(f"{tab} changed while it was being read; nothing written. Run it again.")
    client.update_ranges(tab, planned)

    after_f = _read(client, tab, columns, last_row, formulas=True)
    after_v = _read(client, tab, columns, last_row, formulas=False)
    wrong_formula = [
        f"{column_letter(index)}{lookup.first_row + i}"
        for head, (index, lookup) in columns.items()
        for i, f in enumerate(after_f[head])
        if f"{column_letter(index)}{lookup.first_row + i}" in planned
        and f != lookup.formula_at(lookup.first_row + i)
    ]
    changed = [
        f"{column_letter(index)}{lookup.first_row + i} {before_v[head][i]!r} -> {v!r}"
        for head, (index, lookup) in columns.items()
        for i, v in enumerate(after_v[head])
        if v != before_v[head][i]
    ]
    if wrong_formula or changed:
        client.update_ranges(tab, legacy_back)
        detail = "; ".join([*(f"{c} did not take" for c in wrong_formula[:3]), *changed[:5]])
        raise HeaderLookupError(
            f"{tab}: the read-back did not match ({len(wrong_formula)} formula(s), {len(changed)} value(s): "
            f"{detail}); its cells were written back to the VLOOKUPs. Nothing else was written after it."
        )
    return result


def rewrite(client) -> list[TabResult]:
    """Every tab in `sll.LOOKUP_TABS` that the sheet has, upstream first. Stops at the first error."""
    titles = {t.title for t in client.list_tabs()}
    return [rewrite_tab(client, tab) for tab in sll.LOOKUP_TABS if tab in titles]
