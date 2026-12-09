"""Add a trailing EdgeRaw header the code has appended and the sheet has not got yet.

A new EdgeRaw column is appended last (`derived.EDGE_SHEET_ORDER`; `vs Price` was, 2026-12-08), and a sync
adds it. A sheet nobody has synced since, the Template above all, then has a grid one column too narrow and
`dfs setup polish` failed there ("Cannot update a column that doesn't exist"). So polish first adds the
missing header cell(s): row 1 only, only past the last header the sheet has, only when the sheet's header
is exactly the front of the expected one (anything else is `dfs doctor`'s `edgeraw-header`, never touched).
The column's values stay blank until the next sync; nothing is moved, inserted or deleted.
"""

from __future__ import annotations

from dfs.sheets import SheetsClient, column_letter


def missing_trailing(header: list[str], expected: list[str]) -> list[str]:
    """The expected headers past the sheet's last one, when the sheet's header is exactly the front of
    `expected`; empty when it is complete, empty, or differs anywhere (not this module's to fix)."""
    have = [str(h) for h in header]
    while have and not have[-1].strip():
        have.pop()
    if not have or len(have) >= len(expected) or have != expected[: len(have)]:
        return []
    return expected[len(have) :]


def ensure_trailing_headers(client: SheetsClient, edge_tab: str, expected: list[str]) -> str:
    """Write the missing trailing header cells of `edge_tab` and say so; "" when there was nothing to add."""
    rows = client.read_range(edge_tab, "1:1")
    header = rows[0] if rows else []
    missing = missing_trailing(header, expected)
    if not missing:
        return ""
    start = len(header)
    while start and not str(header[start - 1]).strip():
        start -= 1
    client.ensure_column_capacity(edge_tab, start + len(missing))
    client.update_range(edge_tab, f"{column_letter(start)}1", [missing])
    return f"{edge_tab}: added the missing trailing header(s) {', '.join(missing)} (a sync fills the values)"
