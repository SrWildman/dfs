"""How good each number on the build tabs is, in a few words (usability audit, fixes 2 and 5).

The sheet showed proof only in hover notes, and several were wrong. This is the one place the words live
(three of them: `PROVEN`, `NOT_PROVEN`, or none for a fact):

- `row_words`: Player Pool's proof row (row 1, above each column; `sheet_proof` writes it);
- `first_lines`: the first line of the header notes on EdgeRaw, Player Pool and Lineups
  (`sheet_column_notes.player_tab_notes`).

CalPts' words come from the close's own scorecard (`scorecard.projection_card`, saved with the `close` week
input), so they change when the record does. The rest have no weekly scorecard, so their words are the
standing verdicts of the studies behind them (`docs/CALCULATIONS.md`, `docs/MODEL.md`) and are edited here
when a study changes them. Pure: the cards are passed in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# The only three label words (expert review, item 8), on the page and on the sheet: a prediction is Proven or
# Not proven; a fact (a feed, his own money, what happened) carries none.
PROVEN, NOT_PROVEN, FACT = "Proven", "Not proven", ""


def label(word: str) -> str:
    """The label a verdict shows as, from any older word for it: "Shadow", "Untested", "New", "Within noise
    (n=33)" and the rest are all Not proven; "Data" and "" are no label."""
    text = str(word or "").strip().lower()
    if text in ("", "data"):
        return FACT
    return PROVEN if text == "proven" else NOT_PROVEN


PROJECTION_MODEL = "Projection (CalPts vs TFFB)"


@dataclass(frozen=True)
class Proof:
    cell: str  # the proof row's cell: one or two short lines
    line: str  # one sentence: the cell's note, and the first line of the header note
    proven: bool = False

    @property
    def label(self) -> str:
        """The label word this header carries anywhere it shows one."""
        return PROVEN if self.proven else (NOT_PROVEN if self.cell else FACT)


def calpts(cards: list[dict] | None) -> Proof:
    """CalPts' verdict from the close's projection card; not proven before the first close."""
    card = next((c for c in cards or [] if c.get("model") == PROJECTION_MODEL), None)
    found = re.search(r"(\d+) of (\d+) weeks", str((card or {}).get("baseline") or ""))
    if card is None or found is None:
        return Proof("not\nproven", "NOT PROVEN: no closed week to judge it on yet.")
    better, weeks = int(found.group(1)), int(found.group(2))
    proven = label(str(card.get("status") or "")) == PROVEN
    word = "proven" if proven else "not proven"
    return Proof(
        f"{word}\n{better} of {weeks} wks",
        f"{word.upper()}: better than TFFB's projection in {better} of {weeks} scored weeks.",
        proven,
    )


# The value measures by position, from the value study (V1, docs/research/value/V1_VALUE_PLAYS.md, Weeks
# 2-13 main slates): (mean weekly rank correlation with beating his price, mean points the top 3 beat their
# price by). THE one place the per-position labels come from: the proof row, the header notes, the Explorer's
# and the Board's greying all read it, and the close report's keep-honest line updates it when a rerun moves
# a number.
VALUE_STUDY: dict[str, dict[str, tuple[float, float]]] = {
    "vs Price": {
        "QB": (0.279, 3.59),
        "RB": (0.334, 3.86),
        "WR": (0.185, 1.01),
        "TE": (0.072, 2.56),
        "DST": (0.267, 1.87),
    },
    "ValAdj": {
        "QB": (0.273, 2.46),
        "RB": (0.268, 3.72),
        "WR": (0.121, -0.83),
        "TE": (0.026, 1.28),
        "DST": (0.228, 2.49),
    },
    "Per $1K": {
        "QB": (0.233, 2.77),
        "RB": (0.179, 2.72),
        "WR": (0.075, 1.28),
        "TE": (0.068, 3.61),
        "DST": (0.245, 2.56),
    },
}
# a position is weak for a measure under this rank correlation, or when its top 3 lost to their price
WEAK_BELOW = 0.10
POSITIONS = ("QB", "RB", "WR", "TE", "DST")
# Where the page greys the number (Sam, 2026-12-09): Per $1K and ValAdj at WR and TE; vs Price shows normally
# at WR (it is weak at TE, and labelled so, not greyed).
GREYED_AT: dict[str, tuple[str, ...]] = {"Per $1K": ("WR", "TE"), "ValAdj": ("WR", "TE")}
# The tooltip on a greyed number, from the same table: "value doesn't predict at WR or TE".
VALUE_AT_GREYED = "value doesn't predict at " + " or ".join(
    p for p in POSITIONS if any(p in at for at in GREYED_AT.values())
)


def weak_at(measure: str) -> tuple[str, ...]:
    """The positions where `measure` has been weak, by `VALUE_STUDY`."""
    table = VALUE_STUDY.get(measure, {})
    return tuple(p for p in POSITIONS if p in table and (table[p][0] < WEAK_BELOW or table[p][1] < 0))


def greyed(measure: str, position: str) -> bool:
    """Whether the page greys `measure` for a player at `position`."""
    return position in GREYED_AT.get(measure, ())


def _weak_words(measure: str) -> str:
    weak = weak_at(measure)
    return ("weak at " + ", ".join(weak)) if weak else "no weak spot"


def _study_line(measure: str) -> str:
    table = VALUE_STUDY[measure]
    return "; ".join(f"{p} {table[p][0]:+.3f}" for p in POSITIONS if p in table)


_VALUE = Proof(
    f"proven\n{_weak_words('ValAdj')}",
    "PROVEN: on CalPts it ranks who beats his price better than the old version (V1, 11 of 11 weeks). "
    f"Rank correlation by position: {_study_line('ValAdj')}; its top WRs lost to their price "
    f"({VALUE_STUDY['ValAdj']['WR'][1]:+.1f} pts).",
    True,
)
_VS_PRICE = Proof(
    f"proven\n{_weak_words('vs Price')}",
    "PROVEN: the best value measure in V1's 11 scored weeks (CalPts minus what his salary buys). "
    f"Rank correlation by position: {_study_line('vs Price')}.",
    True,
)
# The verdicts with no weekly card, by the header they sit on (both spellings where the tabs differ).
_VAL = Proof(
    "not\nproven",
    "NOT PROVEN: TFFB's points per $1,000 of salary. vs Price ranks who beats his price better.",
)
_CEIL = Proof("not\nproven", "NOT PROVEN: TFFB's ceiling. A way to look, not a rule.")
_OWN = Proof(
    "not\nproven",
    "NOT PROVEN: TFFB's own guess. It runs light on the chalk, far light in double-ups. EdgeRaw's CashOwn is "
    "closer there.",
)
_FLAGS = Proof("", "States and tags (status, wind, chalk): facts, not predictions.")
_EDGE = Proof(
    "not\nproven", "NOT PROVEN: no chip beats the projections by enough yet. Model Check scores each one."
)
_PTS = Proof("", "TFFB's projection, to compare. CalPts is the one the tool uses.")
_HIT = Proof("not\nproven", "NOT PROVEN: the odds are roughly right; not proven to help you pick.")
_ODDS = Proof("not\nproven", "NOT PROVEN: outcome odds from the model; not proven to help you pick.")
_UPSIDE = Proof("not\nproven", "NOT PROVEN: upside and leverage have not been shown to help you pick.")
# The ownership estimates (EdgeRaw and the Week page; Player Pool has TFFB's Own%).
_CASH_OWN = Proof(
    "not\nproven",
    "NOT PROVEN: better than TFFB's in your double-ups; not proven against the simple double-up curve.",
)
_GPP_OWN = Proof("not\nproven", "NOT PROVEN: about as close as TFFB's own, though less light on the chalk.")
_PER_K = Proof(
    "not\nproven",
    f"NOT PROVEN: CalPts per $1,000 of salary. vs Price ranks who beats his price better; {VALUE_AT_GREYED}.",
)

STANDING: dict[str, Proof] = {
    "vs Price": _VS_PRICE,
    "ValAdj": _VALUE,
    "Val": _VAL,
    "CeilVal": _CEIL,
    "Ceil": _CEIL,
    "Ceiling": _CEIL,
    "Own%": _OWN,
    "Flags": _FLAGS,
    "Edge": _EDGE,
    "Pts": _PTS,
    "ProjPts": _PTS,
    "Hit3x%": _HIT,
    "Bust%": _ODDS,
    "Floor": _ODDS,
    "Boom%": _UPSIDE,
    "CeilM": _UPSIDE,
    "Leverage": _UPSIDE,
}

# Player Pool's proof row: the columns he builds from that carry a prediction or a tag.
# The page's own columns that have no note on the sheet, by the name the Explorer uses.
PAGE_ONLY: dict[str, Proof] = {
    "Per $1K": _PER_K,
    "CashOwn": _CASH_OWN,
    "Chalk": _CASH_OWN,
    "GppOwn": _GPP_OWN,
}


def standing(header: str) -> Proof | None:
    """The standing verdict on a column, by the sheet's or the page's name for it; None for a column that
    carries none."""
    return STANDING.get(header) or PAGE_ONLY.get(header)


ROW_HEADERS = ("CalPts", "vs Price", "ValAdj", "Ceil", "Own%", "Flags", "Edge")


def row_words(cards: list[dict] | None) -> dict[str, Proof]:
    """Header -> proof for Player Pool's proof row."""
    return {name: calpts(cards) if name == "CalPts" else STANDING[name] for name in ROW_HEADERS}


def first_lines(cards: list[dict] | None) -> dict[str, str]:
    """Header -> the sentence that opens that header's note."""
    return {"CalPts": calpts(cards).line, **{name: p.line for name, p in STANDING.items()}}
