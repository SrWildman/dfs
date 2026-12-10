"""The one list of "the data likes, not in your pool" (usability audit, fix 3; pure).

Four lists used to answer "who does the model like?" and disagreed (Edge Finder's Top plays, the sheet
Board's Model likes, the page's board roles, the page's one-line gap list). This is the one list, and both
places draw it:

- the page's Build view (open before the slate's build day, folded to its count on it), each row one click
  from the pool;
- the sheet Board's "Model likes, not in your pool" (the sync writes this list's ids into Edge Finder's two
  hidden favourites columns, `sheet_edge_finder.tab_rows`, and the Board filters out whoever is pooled live).

What is on it: the board's players (a Value, Cash core, Chalk core or Upside role, `week_board.board_of`)
plus the top `VS_PRICE_TOP` by `vs Price` at QB / RB / TE / DST (CalPts minus what his salary buys), healthy,
not a FADE↓, not in the pool, at most `PER_POSITION` per position; then only those at `MIN_CALPTS` or more
(every defense stays), most owned first, defenses last. Nothing here is a pick: it is a check for someone he
forgot, no better than his own picks so far.
"""

from __future__ import annotations

from dataclasses import dataclass

from dfs import week_board as wb
from dfs import week_plays
from dfs.week_board import Board, kind_of, pid
from dfs.week_plays import POSITIONS, STATUS_WORD, num

PER_POSITION = 3  # the most one position adds to the list
VS_PRICE_TOP = 3  # the top by vs Price at each of VS_PRICE_POSITIONS
VS_PRICE_POSITIONS = ("QB", "RB", "TE", "DST")  # not WR: value does not predict there (`proof.GREYED_AT`)
MIN_CALPTS = 8.0  # under this a name is a cheap backup, not someone he forgot (a defense is kept at any)
MAX_ROWS = PER_POSITION * len(POSITIONS)  # what the sheet Board's block holds


@dataclass
class Like:
    row: dict  # the EdgeRaw row
    # the board roles he has (Value, Cash core, Chalk core, Upside); empty for a vs Price only
    roles: list[str]
    vs_price: float | None
    on_price: bool  # he is among the top `VS_PRICE_TOP` by vs Price at his position
    why: str  # the board's facts about him (game, totals, usage)

    @property
    def id(self) -> str:
        return pid(self.row)

    @property
    def name(self) -> str:
        return str(self.row.get("Name", ""))

    @property
    def pos(self) -> str:
        return str(self.row.get("Position", ""))

    @property
    def calpts(self) -> float:
        return num(self.row.get("CalPts")) or 0.0

    @property
    def own(self) -> float | None:
        return num(self.row.get("CashOwn"))

    @property
    def kind(self) -> str:
        """The pool kind the roles point to (`week_board.kind_of`); a vs Price only player is a Cash."""
        return kind_of(self.roles) if self.roles else "Cash"

    @property
    def reasons(self) -> list[str]:
        out = list(self.roles)
        if self.on_price:
            out.append("vs Price")
        return out


def _healthy(row: dict) -> bool:
    return week_plays.avail(row) not in STATUS_WORD


def _rank(like: Like) -> tuple:
    return (
        -len(like.reasons),
        -(like.vs_price if like.vs_price is not None else -1e9),
        -like.calpts,
    )


def data_likes(b: Board, edge: list[dict], pool: dict[str, str]) -> list[Like]:
    """The list, most owned first, defenses last. `pool` is by name (`week_board.pool_by_name`); the sheet
    passes `{}` and its Board drops whoever is pooled."""
    found: dict[str, Like] = {}
    for r in b.rows():
        if not r.shown or r.fade or r.name in pool or not _healthy(r.row):
            continue
        found[r.id] = Like(r.row, list(r.roles), week_plays.vs_price(r.row), False, r.why)
    ranks = wb.game_rank(edge)
    for pos in VS_PRICE_POSITIONS:
        at = [
            r
            for r in week_plays.rosterable(edge)
            if r.get("Position") == pos
            and (week_plays.vs_price(r) or 0) > 0
            and not week_plays.has_token(r, week_plays.FADE)
            and _healthy(r)
            and str(r.get("Name", "")) not in pool
        ]
        at.sort(key=lambda r: -(week_plays.vs_price(r) or 0))
        for row in at[:VS_PRICE_TOP]:
            key = pid(row)
            if key in found:
                found[key].on_price = True
                continue
            found[key] = Like(row, [], week_plays.vs_price(row), True, wb.why_facts(row, ranks))
    out: list[Like] = []
    for pos in POSITIONS:
        at = sorted((like for like in found.values() if like.pos == pos), key=_rank)
        out.extend(like for like in at[:PER_POSITION] if pos == "DST" or like.calpts >= MIN_CALPTS)
    return sorted(out, key=lambda like: (like.pos == "DST", -(like.own or 0.0), -like.calpts))


def sheet_ids(likes: list[Like]) -> tuple[list[str], list[str]]:
    """The two id lists Edge Finder's hidden favourites columns hold: Cash (Cash and Both) and GPP (GPP only),
    each in the list's order. The Board shows Cash first then GPP, and drops whoever is already pooled."""
    cash = [like.id for like in likes if like.kind in ("Cash", "Both") and like.id]
    gpp = [like.id for like in likes if like.kind == "GPP" and like.id]
    return cash, gpp
