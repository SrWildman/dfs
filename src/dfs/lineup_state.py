"""Where each of Sam's typed lineups stands: finished or not, marked Cash / GPP or not (expert review, 1).

The one place that reads the Lineups tab's lineups (`{"label", "marker", "names"}`, as
`week_inputs.sheet_lineups` saves them and `week_writes.LiveSheet.lineups` reads them fresh) into facts every
view shares: Lock's "Your lineups", the day's "you've got it all" line, the cash card and the GPP view.

**The blank mark.** A lineup with no Cash / GPP mark counts as cash only while no lineup is marked Cash. Once
one is, an unmarked one is not cash (its `kind` is `gpp`, so a swap for it ranks as a GPP's), and every view
says "not marked". This is the rule `entries.suggest_pick` already used.

It informs: nothing here blocks, warns or changes a lineup. Pure: rows in, dataclasses out.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from dfs.models import ROSTER_SLOTS
from dfs.player_join import normalize_name
from dfs.sim.field_gen import SALARY_CAP

CASH, GPP = "cash", "gpp"
MARKS = {"cash": "Cash", "gpp": "GPP"}


def any_cash_mark(markers: Iterable[str]) -> bool:
    """Whether any lineup is marked Cash."""
    return any(str(m or "").strip().lower() == CASH for m in markers)


def kind_of(marker: str, cash_marked: bool) -> str:
    """A typed lineup's kind from its mark: its own mark, else cash only while none is marked Cash."""
    key = str(marker or "").strip().lower()
    if key in MARKS:
        return key
    return GPP if cash_marked else CASH


@dataclass(frozen=True)
class LineupState:
    label: str  # "L2"
    mark: str  # "Cash", "GPP" or "" (not marked)
    kind: str  # "cash" / "gpp": what it counts as (`kind_of`)
    names: tuple[str, ...]  # in DraftKings' slot order; "" in an empty slot
    empty: tuple[str, ...]  # the empty slots, e.g. ("WR", "FLEX")
    left: int | None  # salary left under the cap for the players in it; None when a salary is unknown
    qb: str = ""
    mates: tuple[str, ...] = ()  # his quarterback's own pass catchers and backs in the lineup
    bring_back: tuple[str, ...] = ()  # players from the quarterback's opponent (no defense)
    calpts: float | None = None  # the nine's CalPts; None until finished or when one is unknown

    @property
    def filled(self) -> int:
        return sum(1 for n in self.names if n)

    @property
    def finished(self) -> bool:
        return not self.empty and self.filled == len(ROSTER_SLOTS)

    @property
    def marked(self) -> bool:
        return bool(self.mark)

    @property
    def text(self) -> str:
        """ "9 of 9", or "7 of 9, WR and FLEX empty"."""
        base = f"{self.filled} of {len(ROSTER_SLOTS)}"
        return base if not self.empty else f"{base}, {and_list(self.empty)} empty"


def and_list(items: Sequence[str]) -> str:
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


def _num(value: object) -> float | None:
    try:
        out = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if out != out else out


def states(lineups: Iterable[dict] | None, edge: Sequence[dict] | None) -> list[LineupState]:
    """Every lineup with at least one name, in the tab's order."""
    built = [lu for lu in lineups or [] if any(str(n or "").strip() for n in lu.get("names") or [])]
    cash_marked = any_cash_mark(lu.get("marker", "") for lu in built)
    rows: dict[str, dict] = {}
    for r in edge or []:
        rows.setdefault(normalize_name(r.get("Name")), r)
    out = []
    for lu in built:
        raw = [str(n or "").strip() for n in lu.get("names") or []]
        names = (raw + [""] * len(ROSTER_SLOTS))[: max(len(ROSTER_SLOTS), len(raw))]
        empty = tuple(s for s, n in zip(ROSTER_SLOTS, names, strict=False) if not n)
        found = [rows.get(normalize_name(n)) for n in names if n]
        salaries = [_num((r or {}).get("Salary")) for r in found]
        points = [_num((r or {}).get("CalPts")) for r in found]
        known = all(s is not None for s in salaries)
        qb = names[0]
        team = str((rows.get(normalize_name(qb)) or {}).get("Team") or "") if qb else ""
        opp = str((rows.get(normalize_name(qb)) or {}).get("Opp") or "").lstrip("@ ") if qb else ""
        skill = [r for r in found if r and str(r.get("Position")) in ("RB", "WR", "TE")]
        mark = MARKS.get(str(lu.get("marker") or "").strip().lower(), "")
        out.append(
            LineupState(
                label=str(lu.get("label") or ""),
                mark=mark,
                kind=kind_of(mark, cash_marked),
                names=tuple(names),
                empty=empty,
                left=int(SALARY_CAP - sum(s or 0 for s in salaries)) if known else None,
                qb=qb,
                mates=tuple(str(r["Name"]) for r in skill if team and r.get("Team") == team),
                bring_back=tuple(str(r["Name"]) for r in skill if opp and r.get("Team") == opp),
                calpts=sum(p or 0 for p in points)
                if not empty and all(p is not None for p in points)
                else None,
            )
        )
    return out


def cash(found: Sequence[LineupState]) -> list[LineupState]:
    return [s for s in found if s.kind == CASH]


def gpp(found: Sequence[LineupState]) -> list[LineupState]:
    """His GPP lineups: marked GPP, and the unmarked ones once another is marked Cash (say "not marked")."""
    return [s for s in found if s.kind == GPP]


def unfinished(found: Sequence[LineupState]) -> list[LineupState]:
    return [s for s in found if not s.finished]


def unmarked(found: Sequence[LineupState]) -> list[LineupState]:
    return [s for s in found if not s.marked]


def ready(found: Sequence[LineupState]) -> bool:
    """Every lineup he has started has nine players and a mark (False with none typed)."""
    return bool(found) and all(s.finished and s.marked for s in found)


def summary(found: Sequence[LineupState]) -> str:
    """What is left, in words: "Finish L5, L6 and L8; mark L5, L6, L7 and L8", or "" when nothing is."""
    bits = []
    if todo := unfinished(found):
        bits.append(f"finish {and_list([s.label for s in todo])}")
    if todo := unmarked(found):
        bits.append(f"mark {and_list([s.label for s in todo])}")
    text = "; ".join(bits)
    return text[:1].upper() + text[1:]


# How sure a double-up ownership number is, in a word (expert review, N2: over six weeks, 45%+ really was 30%
# chalk 24 of 24 times, 30-44% 15 of 24, 20-29% 7 of 28). Shares (0.45), not percents.
CHALK_WORDS = ((0.45, "chalk"), (0.30, "likely"), (0.20, "maybe"))


def chalk_word(own: float | None) -> str:
    """ "chalk" (45%+), "likely" (30-44%), "maybe" (20-29%), "" below or unknown."""
    if own is None:
        return ""
    return next((word for cut, word in CHALK_WORDS if own >= cut), "")
