"""Does the Season tab say what the Bankroll tab says? And which bets have no result yet?

A closed week's Season row is copied from its own Bankroll tab at the close (`season.read_week_close`). Sam
goes on correcting that ledger afterwards (a bet's Won cell, a promo, a boost), and Season then shows the old
numbers until something reads the ledger again: Weeks 12, 14, 15 and 16 all did (Week 16: Season $364.73,
Bankroll $370.13). `dfs week close --money-only` reads it again in seconds; this module says when it is
needed, at the end of a close and in `dfs doctor`.

Reads only. Sam's hand edits on Season (`season_edits`) are never a mistake: they are listed as his.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from dfs import season as season_tab
from dfs import season_edits
from dfs.config import BankrollConfig, SeasonConfig
from dfs.sheets import column_index
from dfs.slate_chain import season_label

REFRESH_COMMAND = "dfs week close --money-only"

# -- Season against Bankroll ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Difference:
    """One money cell of a Season row that is not what the week's Bankroll tab says."""

    column: str
    season: object
    bankroll: object
    yours: bool  # Sam changed it on Season by hand: a refresh leaves it

    def text(self) -> str:
        return f"{season_edits.HEADERS[self.column]} {_money(self.season)} against {_money(self.bankroll)}"


@dataclass
class Check:
    label: str  # the Season row ("16", "12 Thu")
    ending: object  # the Bankroll tab's Ending Bankroll
    differences: list[Difference] = field(default_factory=list)

    @property
    def stale(self) -> list[Difference]:
        """What a refresh would fix (everything but his own Season edits)."""
        return [d for d in self.differences if not d.yours]

    @property
    def no_ending(self) -> bool:
        return season_edits.number_of(self.ending) is None

    def lines(self) -> list[str]:
        """What to print: one line when they agree, else what differs and what fixes it. Never "agree" when
        the Bankroll tab has no Ending to compare."""
        out = []
        if self.no_ending:
            out.append(
                f"Week {self.label}'s Bankroll has a blank Ending Bankroll, so Season's cannot be checked: "
                f"fix that cell, then run `{REFRESH_COMMAND}`."
            )
        elif not self.differences:
            return [f"Season and Bankroll agree on Week {self.label} (ending {_money(self.ending)})."]
        if self.stale:
            what = "; ".join(d.text() for d in self.stale)
            out.append(
                f"Season and Bankroll DIFFER on Week {self.label} (Season against Bankroll): {what}. "
                f"`{REFRESH_COMMAND}` copies the Bankroll into Season in seconds."
            )
        mine = [d for d in self.differences if d.yours]
        if mine:
            what = "; ".join(d.text() for d in mine)
            out.append(
                f"Season and Bankroll differ on Week {self.label} where the Season cell was not written by "
                f"the tool, so it is kept (Season against Bankroll): {what}. Clear the cell to take the "
                "Bankroll's."
            )
        return out


def _money(value: object) -> str:
    number = season_edits.number_of(value)
    if number is None:
        return "blank" if season_edits.is_blank(value) else repr(str(value))
    return f"{number:.2f}"


def _same_money(season: object, bankroll: object) -> bool:
    """The same number, a blank counting as 0. A Season cell holding an error or words never is."""
    number = season_edits.number_of(season)
    if number is None and not season_edits.is_blank(season):
        return False
    return season_edits.same(number or 0.0, season_edits.number_of(bankroll) or 0.0)


def was_closed(row: list, season: int, week: int, key: str = "main") -> bool:
    """A week that has been closed: its close record is saved (`closed_week.record`), or its Season row has an
    Ending Bankroll (only a close writes one). Both, since either can be missing on a closed week: he clears a
    Season cell to take the Bankroll's number, and a record can fail to save. An open week's row is still
    being filled, so it is neither compared nor written. The saved `close` page input says nothing here:
    `dfs week review` writes it for an open week too."""
    from dfs import closed_week

    index = column_index(season_tab.ENDING_BANKROLL_COLUMN)
    if index < len(row) and season_edits.number_of(row[index]) is not None:
        return True
    return closed_week.record_path(season, week, key).exists()


def differences(
    row: list, close: season_tab.WeekClose, written: dict[str, list] | None, *, other_columns: bool
) -> list[Difference]:
    """The money cells of Season row `row` (A first, unformatted) that differ from `close` (the week's
    Bankroll tab now). A blank cell and a 0 are the same. `written`: the tool's record for the row."""
    money = {c for c in season_edits.HEADERS if column_index(c) in season_tab.SEASON_ROW_LABELS}
    new = {c: v for c, v in season_tab.close_cells(close, other_columns=other_columns).items() if c in money}
    current = {c: (row[column_index(c)] if column_index(c) < len(row) else "") for c in new}
    _, kept = season_edits.decide("", current, new, written)
    mine = {k.column for k in kept}
    return [Difference(c, current[c], v, c in mine) for c, v in new.items() if not _same_money(current[c], v)]


def check(
    season_client,  # noqa: ANN001 - SheetsClient: the sheet whose Season tab is read
    bankroll_client,  # noqa: ANN001 - SheetsClient: the week's own sheet
    season_cfg: SeasonConfig,
    bankroll_cfg: BankrollConfig,
    week: int,
    *,
    season: int,
    key: str = "main",
) -> Check | None:
    """Week `week`'s Season row against its Bankroll tab; None when the row is missing or the week was never
    closed. Reads only."""
    row = season_tab.read_season_row(season_client, season_cfg, week, key)
    if not row or not was_closed(row, season, week, key):
        return None
    close = season_tab.read_week_close(bankroll_client, bankroll_cfg, week, key)
    label = season_label(week, key)
    written = season_edits.load().get(season_edits.key(season, label))
    other = season_tab.has_other_columns(season_client, season_cfg)
    return Check(label, close.ending_bankroll, differences(row, close, written, other_columns=other))


# -- bets with no result -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class OpenBet:
    """A bet on the Betting ledger whose Won cell is blank."""

    row: int
    name: str
    entered: float | None

    def text(self) -> str:
        stake = "no stake typed" if self.entered is None else f"${self.entered:.2f}"
        return f"row {self.row}: {self.name or '(no name)'}, {stake}"


def open_bets(client, cfg: BankrollConfig) -> list[OpenBet]:  # noqa: ANN001 - SheetsClient
    """Every bet with a blank Won cell. The columns are found by header (`Name`, `Entered`, `Won`); a row
    with neither a name nor a stake is an empty row, not a bet. [] on a sheet without the ledger."""
    table = cfg.bets
    if table is None:
        return []
    head = client.read_range(cfg.tab, f"A{table.header_row}:F{table.header_row}")
    header = [str(h).strip() for h in (head[0] if head else [])]
    if not {"Name", "Entered", "Won"} <= set(header):
        return []
    name_at, entered_at, won_at = (header.index(h) for h in ("Name", "Entered", "Won"))
    rows = client.read_range_unformatted(cfg.tab, f"A{table.first_row}:F{table.last_row}")

    def cell(row: list, i: int) -> object:
        return row[i] if i < len(row) else ""

    out = []
    for i, row in enumerate(rows):
        name = str(cell(row, name_at) or "").strip()
        entered = season_edits.number_of(cell(row, entered_at))
        if (name or entered is not None) and season_edits.is_blank(cell(row, won_at)):
            out.append(OpenBet(table.first_row + i, name, entered))
    return out


def open_bets_lines(bets: list[OpenBet]) -> list[str]:
    """The close's warning, one line per bet ([] when every bet has a result)."""
    if not bets:
        return []
    one = len(bets) == 1
    staked = sum(b.entered or 0.0 for b in bets)
    return [
        f"{len(bets)} bet{'' if one else 's'} (${staked:.2f}) {'has' if one else 'have'} a blank Won cell, "
        f"so {'it is' if one else 'they are'} left out of the week's totals:",
        *(f"  {b.text()}" for b in bets),
        f"Carrying on. If settled, type Won on Bankroll (0 for a loss), then run `{REFRESH_COMMAND}`.",
    ]
