"""Sam's hand edits to the Season tab always win (Sam, Nov 24): no sync, close, carry or re-read overwrites a
Season cell he changed. The difference is reported instead.

How a hand edit is told apart from the tool's own number: every Season money cell the tool writes is recorded
(`WRITTEN_FILE`, by season and row label: "11", "12 Thu"), with each value it has written there on any sheet
(`dfs week new` copies the tab to the next sheet, so the same label carries the tool's value from sheet to
sheet). Before the tool writes a cell again (the next week's re-read of a closed week, a mid-week `bankroll
sync`, the close):

- the cell already holds the new value: nothing to write;
- it is blank or 0 (a new row, a week not played yet): written;
- it holds a value the tool wrote there before: written (the ledger moved, Sam edited the Bankroll tab);
- it holds anything else: **kept**, and the close prints "Season 11 Betting Net: yours 40.00, the Bankroll
  says 39.30 (kept yours)".

A cell the tool has no record of writing (its row written before this record existed, or a cell kept
before) is **kept** too, never overwritten (Sam, Dec 1: his hand edits always win, Week 8's promos
included), and said: "Season 8 GPP Net: yours -48.00, the Bankroll says -53.50 (kept: no record the tool
wrote it; clear the cell to take the Bankroll's)". The close prints the whole keep-list, so Sam clears a
stale tool value himself: a blank cell is written at the next re-read, and recorded from then on. Pure
apart from `load` / `save`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from dfs.paths import CONTESTS_DIR

WRITTEN_FILE = CONTESTS_DIR / "season_written.json"
TOLERANCE = 0.005  # cents: a value read back from the sheet is the same number
KEEP_VALUES = 8  # the last values the tool wrote per cell (a week is re-read a few times at most)

# The money and count cells the tool writes on a Season row, by column letter (see `season.py`'s layout).
HEADERS = {
    "B": "Cash Net",
    "C": "GPP Net",
    "D": "Betting Net",
    "F": "Ending Bankroll",
    "G": "Cash Risked",
    "H": "GPP Risked",
    "I": "Betting Risked",
    "J": "Betting Wins",
    "K": "Betting Losses",
    "L": "Betting Pushes",
    "M": "Betting Exp. Wins",
    "R": "Other Net",
    "S": "Other Risked",
}


@dataclass(frozen=True)
class KeptEdit:
    """A Season cell Sam changed by hand, left as he typed it."""

    label: str  # the row's label ("11", "12 Thu")
    column: str  # its letter
    yours: object  # what the cell holds
    ledger: object  # what the tool would have written
    unrecorded: bool = False  # no record the tool wrote this cell: a hand edit, or a stale tool value

    def line(self) -> str:
        why = (
            "kept: no record the tool wrote it; clear the cell to take the Bankroll's"
            if self.unrecorded
            else "kept yours"
        )
        return (
            f"Season {self.label} {HEADERS.get(self.column, self.column)}: yours {_text(self.yours)}, the "
            f"Bankroll says {_text(self.ledger)} ({why})"
        )


def _text(value: object) -> str:
    number = number_of(value)
    return f"{number:.2f}" if number is not None else ("blank" if is_blank(value) else str(value))


def number_of(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    text = str(value if value is not None else "").replace("$", "").replace(",", "").strip()
    try:
        return float(text) if text else None
    except ValueError:
        return None


def is_blank(value: object) -> bool:
    return value is None or str(value).strip() == ""


def same(a: object, b: object) -> bool:
    """The same cell value: numbers within a cent, blanks alike, else the same text."""
    na, nb = number_of(a), number_of(b)
    if na is not None and nb is not None:
        return abs(na - nb) < TOLERANCE
    if is_blank(a) and is_blank(b):
        return True
    return str(a).strip() == str(b).strip()


def key(season: int, label: str) -> str:
    return f"{season}|{str(label).strip()}"


def decide(
    label: str,
    current: dict[str, object],
    new: dict[str, object],
    written: dict[str, list] | None,
) -> tuple[dict[str, object], list[KeptEdit]]:
    """Which of `new` (column -> value) may be written over `current` (column -> what the row holds), given
    what the tool wrote there before (`written`, column -> values; None when the row has no record). Returns
    the cells to write and the hand edits kept."""
    write: dict[str, object] = {}
    kept: list[KeptEdit] = []
    for column, value in new.items():
        cur = current.get(column)
        if same(cur, value):
            continue
        if is_blank(cur) or (number_of(cur) == 0.0):
            write[column] = value
            continue
        history = (written or {}).get(column, [])
        if any(same(cur, before) for before in history):
            write[column] = value
            continue
        kept.append(KeptEdit(str(label), column, cur, value, unrecorded=not history))
    return write, kept


def remember(record: dict, season: int, label: str, values: dict[str, object]) -> dict:
    """`record` with `values` (column -> value the tool now holds in that cell) added for the row."""
    row = record.setdefault(key(season, label), {})
    for column, value in values.items():
        number = number_of(value)
        stored = round(number, 2) if number is not None else value
        history = [v for v in row.get(column, []) if not same(v, stored)]
        row[column] = (history + [stored])[-KEEP_VALUES:]
    return record


def load(path: Path = WRITTEN_FILE) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save(record: dict, path: Path = WRITTEN_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
