"""Player Pool's proof row (`proof.py`'s words) in the add-a-player row above the header.

Row 1 is already frozen and holds only the add-a-player control (its type, its box and the hidden helper in
`Id`), so the words sit above their own columns, found by header. A proof cell is marked by its note
(`NOTE_TAG`): only an empty cell or one of ours is ever written, so something typed by hand in row 1 stays.
A column that moved leaves its old words behind; they are cleared by the same tag. Written by `dfs setup
polish` and by every `dfs sync` (the record changes at the close).
"""

from __future__ import annotations

import contextlib
from pathlib import Path

from dfs import proof, week_inputs
from dfs.sheets import SheetsClient, column_letter
from dfs.weekly_reset import PLAYER_POOL_CONTROL_ROW, PLAYER_POOL_HEADER_ROW

NOTE_TAG = "PROOF · "
ROW_HEIGHT = 34
_BASE_FORMAT = {
    "horizontalAlignment": "CENTER",
    "verticalAlignment": "MIDDLE",
    "wrapStrategy": "WRAP",
}
_MUTED = {"red": 0.40, "green": 0.43, "blue": 0.47}
_PROVEN = {"red": 0.07, "green": 0.45, "blue": 0.22}


def latest_cards(season: int | None = None, data_dir: Path | None = None) -> list[dict]:
    """The scorecards of the newest closed week on disk (`data/week/inputs/<season>-wkNN-close.json`), [] with
    none. `season` None takes the newest season there is."""
    pattern = f"{season}-wk*-close.json" if season else "*-wk*-close.json"
    try:
        paths = sorted(week_inputs.inputs_dir(data_dir).glob(pattern), reverse=True)
    except OSError:
        return []
    for path in paths:
        cards = (week_inputs.read_json(path) or {}).get("scorecards")
        if cards:
            return list(cards)
    return []


def write_proof_row(client: SheetsClient, tab: str, cards: list[dict] | None = None) -> str:
    """Write the proof words above their columns on `tab`, the styling sent together (`client.batched()`).
    Returns what it did, naming any column left alone because its row-1 cell holds something that is not
    ours."""
    batched = getattr(client, "batched", None)
    with batched() if batched is not None else contextlib.nullcontext():
        return _write_proof_row(client, tab, cards)


def _write_proof_row(client: SheetsClient, tab: str, cards: list[dict] | None) -> str:
    if not client.tab_exists(tab):
        return f"{tab}: not present -- proof row skipped"
    header_rows = client.read_range(tab, f"A{PLAYER_POOL_HEADER_ROW}:{PLAYER_POOL_HEADER_ROW}")
    header = [str(h).strip() for h in (header_rows[0] if header_rows else [])]
    if "Name" not in header or "Id" not in header:
        return f"{tab}: no Name / Id header on row {PLAYER_POOL_HEADER_ROW} -- proof row skipped"

    words = proof.row_words(latest_cards() if cards is None else cards)
    first, last = header.index("Name") + 1, header.index("Id")  # right of the box, left of its helper
    row = PLAYER_POOL_CONTROL_ROW
    span = f"{column_letter(first)}{row}:{column_letter(last - 1)}{row}"
    shown = client.read_range(tab, span)
    values = list(shown[0]) if shown else []
    values += [""] * (last - first - len(values))
    notes = client.get_cell_notes(tab, span)
    held = list(notes[0]) if notes else []
    held += [""] * (last - first - len(held))

    updates: dict[str, list[list]] = {}
    new_notes: dict[str, str] = {}
    written, kept = [], []
    for offset, index in enumerate(range(first, last)):
        ours = str(held[offset] or "").startswith(NOTE_TAG)
        typed = str(values[offset]).strip() != "" and not ours
        word = words.get(header[index])
        cell = f"{column_letter(index)}{row}"
        if typed:
            if word:
                kept.append(header[index])
            continue
        if word:
            updates[cell] = [[word.cell]]
            new_notes[cell] = NOTE_TAG + word.line
            written.append((cell, word))
        elif ours:  # the column that was here moved away
            updates[cell] = [[""]]
            new_notes[cell] = ""

    client.update_ranges(tab, updates)
    client.set_cell_notes(tab, new_notes)
    for cell, word in written:
        colour = _PROVEN if word.proven else _MUTED
        client.format_range(
            tab, cell, {**_BASE_FORMAT, "textFormat": {"fontSize": 8, "foregroundColor": colour}}
        )
    client.set_row_heights(tab, start_row=row, end_row=row, pixel_size=ROW_HEIGHT)
    left = f"; left alone (something typed there): {', '.join(kept)}" if kept else ""
    return f"{tab}: proof row written over {len(written)} column(s){left}"
