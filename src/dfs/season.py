"""Round 5, item 7d: the Season tab's per-week Cash/GPP/Betting numbers.

Every figure comes from that week's OWN Bankroll tab -- the ledger Sam
actually reconciles (Round 5, 2026-09-29: "Season should follow the ledger;
I sometimes zero things out because of promos"). Cash/GPP net and cost are
read from the weekly summary rows; Betting net/risked/record and the Ending
bankroll are written at `dfs week close` (see `cli.py`'s wiring). The DK
export is no longer used to backfill Season -- it only fills the ledger
itself and Results.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from dfs.config import BankrollConfig, SeasonConfig
from dfs.sheet_bankroll_view import (
    CASH_SUMMARY_ROW,
    GPP_SUMMARY_ROW,
    SUMMARY_COST_COLUMN,
    SUMMARY_NET_COLUMN,
    WeeklyBettingStats,
    compute_weekly_betting_stats,
)
from dfs.sheets import SheetsClient, SheetsError

ENDING_BANKROLL_CELL = "B2"  # Bankroll's Ending Bankroll (= B1 Starting + B9 Weekly Net)

# Season tab's fixed column layout (see sheet_season_view.py for the full
# tab build) -- never hardcoded elsewhere, this module and that one are
# the only two places these letters appear.
WEEK_COLUMN = "A"
CASH_NET_COLUMN = "B"
GPP_NET_COLUMN = "C"
BETTING_NET_COLUMN = "D"
TOTAL_NET_COLUMN = "E"  # formula, never written here
ENDING_BANKROLL_COLUMN = "F"
CASH_RISKED_COLUMN = "G"
GPP_RISKED_COLUMN = "H"
BETTING_RISKED_COLUMN = "I"
BETTING_WINS_COLUMN = "J"
BETTING_LOSSES_COLUMN = "K"
BETTING_PUSHES_COLUMN = "L"
BETTING_EXPECTED_WINS_COLUMN = "M"
# Plan D item 2: DK contests in any sport but NFL, from the Bankroll tab's Other Sports line (row 11).
OTHER_NET_COLUMN = "R"
OTHER_RISKED_COLUMN = "S"
LAST_VALUE_COLUMN = OTHER_RISKED_COLUMN

# `dfs week new` carry-forward (see `extract_season_value_columns`) --
# skips E (Total Net) and N-Q (cumulative), all formulas that recompute
# correctly on the new sheet once the columns below are carried.
SEASON_VALUE_COLUMN_RANGES = ["A", "B:D", "F", "G:M", "R:S"]


@dataclass
class WeekBankrollNet:
    week: int
    cash_net: float
    cash_risked: float
    gpp_net: float
    gpp_risked: float
    other_net: float = 0.0
    other_risked: float = 0.0
    key: str = "main"  # the slate (`slate_chain`): "main" is the row labelled "12", "thu" the row "12 Thu"


_MONEY = re.compile(r"-?\d+(\.\d*)?|-?\.\d+")


def bankroll_number(value: object, where: str) -> float | None:
    """A Bankroll total as a number: None when the cell is truly blank, else the number, also from text such
    as `$1,234.50`, `($5.00)`, `-$5` or `12%`. Anything else (`#VALUE!`, `#REF!`, words) raises SheetsError
    naming the cell: read as 0 it would be written into Season as a real 0."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    text = str(value if value is not None else "").strip()
    if not text:
        return None
    bare = re.sub(r"[$,\s]", "", text.replace("\u2212", "-"))
    negative = bare.startswith("(") and bare.endswith(")")
    bare = bare[1:-1] if negative else bare
    percent = bare.endswith("%")
    bare = bare.removesuffix("%")
    if bare == "-":
        return 0.0  # how an accounting format shows a zero
    if not _MONEY.fullmatch(bare):
        raise SheetsError(f"{where} holds {text!r}, not a number. Fix that cell and run it again")
    number = float(bare) / (100 if percent else 1)
    return -number if negative else number


def read_ledger_week_totals(
    client: SheetsClient, bankroll_tab: str, week: int, key: str = "main"
) -> WeekBankrollNet:
    """This week's Cash/GPP net and cost as the sheet's OWN weekly summary shows
    them (`Bankroll!D12/H12` and `D13/H13`), not re-derived from the DK export.

    Round 5 (Sam, 2026-09-29): "Season should follow the ledger. I sometimes
    zero things out because of promos." A DK export knows what DraftKings
    charged; the ledger knows what Sam actually paid. Read UNFORMATTED so a
    currency display format can't turn a number into a string. A blank total is 0; one that is not a number
    raises SheetsError (`bankroll_number`)."""

    def _num(cell: str) -> float:
        rows = client.read_range_unformatted(bankroll_tab, cell)
        return bankroll_number(rows[0][0] if rows and rows[0] else None, f"{bankroll_tab}!{cell}") or 0.0

    cost, net = SUMMARY_COST_COLUMN, SUMMARY_NET_COLUMN
    # Plan D item 2: the Other Sports line (row 11); blank (0) on a sheet from before it existed.
    from dfs.sheet_bankroll_other import OTHER_SUMMARY_ROW

    return WeekBankrollNet(
        week=week,
        cash_net=_num(f"{net}{CASH_SUMMARY_ROW}"),
        cash_risked=_num(f"{cost}{CASH_SUMMARY_ROW}"),
        gpp_net=_num(f"{net}{GPP_SUMMARY_ROW}"),
        gpp_risked=_num(f"{cost}{GPP_SUMMARY_ROW}"),
        other_net=_num(f"{net}{OTHER_SUMMARY_ROW}"),
        other_risked=_num(f"{cost}{OTHER_SUMMARY_ROW}"),
        key=key,
    )


def row_labels(client: SheetsClient, cfg: SeasonConfig) -> dict[tuple[int, str], int]:
    """`{(week, slate key): sheet row}` for every Season row, found by its label in column A ("12" is
    `(12, "main")`, "12 Thu" is `(12, "thu")`; `slate_chain.parse_label`), from `first_row` down to the blank
    row above "Year to date". A secondary slate's row moves every row under it down one, so nothing here
    holds a row number."""
    from dfs import slate_chain
    from dfs.sheet_season_view import label_rows

    out: dict[tuple[int, str], int] = {}
    for r, text in label_rows(client, cfg.tab, cfg.first_row):
        parsed = slate_chain.parse_label(text)
        if parsed is not None:
            out.setdefault(parsed, r)
    return out


def _find_week_row(
    client: SheetsClient, tab: str, cfg: SeasonConfig, week: int, key: str = "main"
) -> int | None:
    if tab != cfg.tab:
        cfg = cfg.model_copy(update={"tab": tab})
    return row_labels(client, cfg).get((week, key))


def ensure_slate_row(
    client: SheetsClient, cfg: SeasonConfig, week: int, key: str
) -> tuple[int | None, list[str]]:
    """The Season row for slate `key` of Week `week`, and what was done to get it. A main week's row is
    pre-built (None when missing: nothing is inserted for it). A secondary slate's row ("12 Thu") is
    inserted in date order the first time (`sheet_season_view.insert_slate_row`). Raises
    `sheet_season_view.SeasonSlateRowError` when the tab is not the layout that insert expects."""
    from dfs import slate
    from dfs.sheet_season_view import insert_slate_row
    from dfs.slate_chain import season_label

    row = _find_week_row(client, cfg.tab, cfg, week, key)
    if row is not None or key == slate.MAIN:
        return row, []
    return insert_slate_row(client, cfg.tab, season_label(week, key), cfg.first_row)


def write_season_cash_gpp(
    client: SheetsClient,
    cfg: SeasonConfig,
    updates: dict[int, WeekBankrollNet],
    *,
    other_columns: bool = True,
) -> list[int]:
    """Writes Cash/GPP net + risked (columns B/C/G/H) into each week's
    already-existing Season row, found by matching column A -- rows are
    pre-built 1-`nfl_calendar.MAX_WEEK` (see `sheet_season_view.py`), never
    inserted. A week present in `updates` with no matching row is silently
    skipped, same convention as `results_autofill.write_results_updates`.
    Also writes Other Net/Risked (R/S) unless `other_columns` is False (a
    Season tab from before Plan D item 2: see `has_other_columns`)."""
    tab = cfg.tab
    rows = row_labels(client, cfg)

    written = []
    for week, stats in sorted(updates.items()):
        row = rows.get((week, stats.key))
        if row is None:
            continue
        client.update_range(
            tab, f"{CASH_NET_COLUMN}{row}:{GPP_NET_COLUMN}{row}", [[stats.cash_net, stats.gpp_net]]
        )
        client.update_range(
            tab,
            f"{CASH_RISKED_COLUMN}{row}:{GPP_RISKED_COLUMN}{row}",
            [[stats.cash_risked, stats.gpp_risked]],
        )
        if other_columns:
            client.update_range(
                tab,
                f"{OTHER_NET_COLUMN}{row}:{OTHER_RISKED_COLUMN}{row}",
                [[stats.other_net, stats.other_risked]],
            )
        written.append(week)
    return written


def write_season_betting_and_ending(
    client: SheetsClient,
    cfg: SeasonConfig,
    week: int,
    *,
    betting_stats: WeeklyBettingStats | None = None,
    ending_bankroll: float | None = None,
    key: str = "main",
) -> bool:
    """Writes this week's Betting net/risked/wins/losses/pushes/expected
    wins (columns D, I, J, K, L, M) and Ending bankroll (column F) --
    called at `dfs week close` time with `betting_stats` computed by
    `sheet_bankroll_view.compute_weekly_betting_stats` off the closing
    week's own Bankroll tab, and `ending_bankroll` read straight from that
    tab's B2. Never computed here -- there is no DK Sportsbook export to
    derive either from. `None` leaves those cells untouched rather than
    blanking them (a week with no bets yet, or an Ending balance not yet
    known, must not overwrite a real prior value with blank -- same
    "don't invent it, don't erase it" convention
    `results_autofill.write_results_updates` uses for Cash Pts). Returns
    False if `week` has no matching row (nothing written)."""
    tab = cfg.tab
    row = _find_week_row(client, tab, cfg, week, key)
    if row is None:
        return False
    if betting_stats is not None:
        client.update_range(
            tab,
            f"{BETTING_NET_COLUMN}{row}",
            [[betting_stats.net]],
        )
        client.update_range(tab, f"{BETTING_RISKED_COLUMN}{row}", [[betting_stats.entered]])
        client.update_range(
            tab,
            f"{BETTING_WINS_COLUMN}{row}:{BETTING_EXPECTED_WINS_COLUMN}{row}",
            [[betting_stats.wins, betting_stats.losses, betting_stats.pushes, betting_stats.expected_wins]],
        )
    if ending_bankroll is not None:
        client.update_range(tab, f"{ENDING_BANKROLL_COLUMN}{row}", [[ending_bankroll]])
    return True


def has_other_columns(client: SheetsClient, cfg: SeasonConfig) -> bool:
    """True when the Season tab has the Other Net / Other Risked columns (R/S, Plan D item 2)."""
    from dfs.sheet_season_view import OTHER_NET_HEADER, OTHER_RISKED_HEADER

    rows = client.read_range(
        cfg.tab, f"{OTHER_NET_COLUMN}{cfg.header_row}:{OTHER_RISKED_COLUMN}{cfg.header_row}"
    )
    found = [str(v).strip() for v in (rows[0] if rows else [])]
    return found == [OTHER_NET_HEADER, OTHER_RISKED_HEADER]


def extract_season_value_columns(rows: list[list[str]]) -> dict[str, list[list[str]]]:
    """`rows` is the Season tab's A:S data range (one inner list per row,
    0-indexed A=0 .. S=18; R:S are Other Net/Risked, Plan D item 2). Returns the same rows split into the
    column-groups in SEASON_VALUE_COLUMN_RANGES for `dfs week new`'s
    carry-forward -- skipping column E (Total Net, a formula) entirely, so
    a carryover write never overwrites a formula with a stale literal
    value. Mirrors `week.extract_results_value_columns` exactly."""

    def cell(row: list[str], idx: int) -> str:
        return row[idx] if idx < len(row) else ""

    return {
        "A": [[cell(r, 0)] for r in rows],
        "B:D": [[cell(r, 1), cell(r, 2), cell(r, 3)] for r in rows],
        "F": [[cell(r, 5)] for r in rows],
        "G:M": [[cell(r, i) for i in range(6, 13)] for r in rows],
        "R:S": [[cell(r, 17), cell(r, 18)] for r in rows],
    }


# --- a closed week's whole Season row, read from its own Bankroll tab
# -------------------------------------------


@dataclass
class WeekClose:
    """Everything a week's Season row holds, as that week's own Bankroll tab shows it now."""

    totals: WeekBankrollNet
    betting: WeeklyBettingStats | None
    ending_bankroll: float | None


def read_week_close(
    client: SheetsClient, bankroll: BankrollConfig, week: int, key: str = "main"
) -> WeekClose:
    """Reads the ledger's weekly summary rows (Cash/GPP/Other), the Betting ledger (as
    `compute_weekly_betting_stats` numbers) and Ending Bankroll (B2), all unformatted. Used by `dfs week
    close` for the week it closes, and by `dfs week new` / the next `week close` to rewrite the PREVIOUS
    week's row: Sam edits a closed week's ledger after the close (Week 8: a $3 promo fee zeroed, a $10 win
    corrected to $12.50, the betting ledger settled), and the Season row taken at the close then disagrees
    with the next week's Starting Bankroll (the $16.33 gap, Plan D item 2)."""
    totals = read_ledger_week_totals(client, bankroll.tab, week, key)
    betting = None
    if bankroll.bets is not None:
        rows = client.read_range_unformatted(
            bankroll.tab, f"B{bankroll.bets.first_row}:E{bankroll.bets.last_row}"
        )

        first = bankroll.bets.first_row

        def _cell(at: int, row: list, idx: int) -> float | None:
            v = row[idx] if idx < len(row) else None
            if isinstance(v, str) and v.strip().startswith("#"):  # an error value, never a bet with no number
                bankroll_number(v, f"{bankroll.tab}!{'BCDE'[idx]}{first + at}")
            return v if isinstance(v, (int, float)) else None

        from dfs.sheet_bankroll_view import odds_cells_are_percent

        betting = compute_weekly_betting_stats(
            [(_cell(i, r, 0), _cell(i, r, 2), _cell(i, r, 3)) for i, r in enumerate(rows)],
            percent_cells=odds_cells_are_percent(client, bankroll.tab, bankroll.bets.first_row),
        )
    ending_rows = client.read_range_unformatted(bankroll.tab, ENDING_BANKROLL_CELL)
    ending = ending_rows[0][0] if ending_rows and ending_rows[0] else None
    where = f"{bankroll.tab}!{ENDING_BANKROLL_CELL}"
    return WeekClose(totals, betting, bankroll_number(ending, where))


def close_cells(close: WeekClose, *, other_columns: bool) -> dict[str, object]:
    """Column letter -> the value `write_week_close` puts there (only the cells it writes)."""
    t = close.totals
    cells: dict[str, object] = {
        CASH_NET_COLUMN: t.cash_net,
        GPP_NET_COLUMN: t.gpp_net,
        CASH_RISKED_COLUMN: t.cash_risked,
        GPP_RISKED_COLUMN: t.gpp_risked,
    }
    if other_columns:
        cells[OTHER_NET_COLUMN] = t.other_net
        cells[OTHER_RISKED_COLUMN] = t.other_risked
    if close.betting is not None:
        b = close.betting
        cells[BETTING_NET_COLUMN] = b.net
        cells[BETTING_RISKED_COLUMN] = b.entered
        cells[BETTING_WINS_COLUMN] = b.wins
        cells[BETTING_LOSSES_COLUMN] = b.losses
        cells[BETTING_PUSHES_COLUMN] = b.pushes
        cells[BETTING_EXPECTED_WINS_COLUMN] = b.expected_wins
    if close.ending_bankroll is not None:
        cells[ENDING_BANKROLL_COLUMN] = close.ending_bankroll
    return cells


def _guarded(
    client: SheetsClient,
    cfg: SeasonConfig,
    close: WeekClose,
    *,
    other_columns: bool,
    season: int,
    kept: list,
) -> WeekClose | None:
    """`close` with every Season cell Sam changed by hand put back to what he typed (`season_edits`), so the
    write leaves it as it is; each such cell is added to `kept`. Records what the tool now holds in the row.
    None when the tab has no row for the week."""
    import dataclasses

    from dfs import season_edits
    from dfs.sheets import column_index
    from dfs.slate_chain import season_label

    t = close.totals
    row = read_season_row(client, cfg, t.week, t.key)
    if not row:
        return None
    label = str(row[0]).strip() if str(row[0]).strip() else season_label(t.week, t.key)
    if label.endswith(".0"):
        label = label[:-2]
    current = {c: (row[column_index(c)] if column_index(c) < len(row) else "") for c in season_edits.HEADERS}
    record = season_edits.load()
    _, edits = season_edits.decide(
        label,
        current,
        close_cells(close, other_columns=other_columns),
        record.get(season_edits.key(season, label)),
    )
    kept.extend(edits)
    keep = {e.column: e.yours for e in edits}

    def value(column: str, default: object) -> object:
        return keep.get(column, default)

    totals = dataclasses.replace(
        t,
        cash_net=value(CASH_NET_COLUMN, t.cash_net),
        gpp_net=value(GPP_NET_COLUMN, t.gpp_net),
        cash_risked=value(CASH_RISKED_COLUMN, t.cash_risked),
        gpp_risked=value(GPP_RISKED_COLUMN, t.gpp_risked),
        other_net=value(OTHER_NET_COLUMN, t.other_net),
        other_risked=value(OTHER_RISKED_COLUMN, t.other_risked),
    )
    betting = close.betting
    if betting is not None:
        betting = dataclasses.replace(
            betting,
            net=value(BETTING_NET_COLUMN, betting.net),
            entered=value(BETTING_RISKED_COLUMN, betting.entered),
            wins=value(BETTING_WINS_COLUMN, betting.wins),
            losses=value(BETTING_LOSSES_COLUMN, betting.losses),
            pushes=value(BETTING_PUSHES_COLUMN, betting.pushes),
            expected_wins=value(BETTING_EXPECTED_WINS_COLUMN, betting.expected_wins),
        )
    guarded = WeekClose(totals, betting, value(ENDING_BANKROLL_COLUMN, close.ending_bankroll))
    holds = {c: v for c, v in close_cells(guarded, other_columns=other_columns).items() if c not in keep}
    season_edits.save(season_edits.remember(record, season, label, holds))
    return guarded


def write_week_close(
    client: SheetsClient,
    cfg: SeasonConfig,
    close: WeekClose,
    *,
    other_columns: bool,
    season: int | None = None,
    kept: list | None = None,
) -> bool:
    """Writes the whole row for `close.totals.week` (B:D, F:M, and R:S when the tab has them). False when the
    tab has no row for that week.

    With `season` and `kept` (a list), Sam's hand edits win (`season_edits`): a Season cell he changed by hand
    is left as he typed it and added to `kept` (`season_edits.KeptEdit`) for the caller to report."""
    if season is not None and kept is not None:
        guarded = _guarded(client, cfg, close, other_columns=other_columns, season=season, kept=kept)
        if guarded is None:
            return False
        close = guarded
    written = write_season_cash_gpp(
        client, cfg, {close.totals.week: close.totals}, other_columns=other_columns
    )
    if not written:
        return False
    write_season_betting_and_ending(
        client,
        cfg,
        close.totals.week,
        betting_stats=close.betting,
        ending_bankroll=close.ending_bankroll,
        key=close.totals.key,
    )
    return True


def read_season_row(client: SheetsClient, cfg: SeasonConfig, week: int, key: str = "main") -> list:
    """The slate's Season row A:S, unformatted (empty when the tab has no row for it)."""
    row = _find_week_row(client, cfg.tab, cfg, week, key)
    if row is None:
        return []
    rows = client.read_range_unformatted(cfg.tab, f"{WEEK_COLUMN}{row}:{LAST_VALUE_COLUMN}{row}")
    return list(rows[0]) if rows else []


SEASON_ROW_LABELS = {
    1: "Cash Net",
    2: "GPP Net",
    3: "Betting Net",
    5: "Ending Bankroll",
    6: "Cash Risked",
    7: "GPP Risked",
    8: "Betting Risked",
    17: "Other Net",
    18: "Other Risked",
}


def season_row_changes(before: list, after: list) -> list[str]:
    """ "GPP Net -53.50 -> -48.00"-style lines for the money cells that differ between two reads of a row."""

    def num(row: list, i: int) -> float | None:
        v = row[i] if i < len(row) else None
        return float(v) if isinstance(v, (int, float)) else None

    out = []
    for i, label in SEASON_ROW_LABELS.items():
        a, b = num(before, i), num(after, i)
        if (a or 0.0) != (b or 0.0) and not (a is None and b is None):
            fa = "blank" if a is None else f"{a:.2f}"
            fb = "blank" if b is None else f"{b:.2f}"
            out.append(f"{label} {fa} -> {fb}")
    return out


@dataclass(frozen=True)
class OtherSplit:
    week: int
    gpp_net: tuple[float, float]  # before, after
    gpp_risked: tuple[float, float]
    other_net: float
    other_risked: float


def plan_other_split(rows: list[list], by_week: dict[int, tuple[float, float]]) -> list[OtherSplit]:
    """The one-time history split (Plan D item 2): for each Season row (A:S, unformatted) whose week had
    non-NFL entries and whose Other Net (R) is still blank, move those entries' net and fees out of GPP
    (C/H) into Other (R/S). Every past ledger filed them as GPP (`bankroll.classify_entry`), so that is
    where they are. A row with R already written is skipped, so a re-run moves nothing twice."""

    def num(row: list, i: int) -> float | None:
        v = row[i] if i < len(row) else None
        return float(v) if isinstance(v, (int, float)) else None

    plan = []
    for row in rows:
        week = num(row, 0)
        if week is None or int(week) not in by_week or num(row, 17) is not None:
            continue
        gpp_net, gpp_risked = num(row, 2), num(row, 7)
        if gpp_net is None:
            continue
        net, fees = by_week[int(week)]
        plan.append(
            OtherSplit(
                week=int(week),
                gpp_net=(gpp_net, round(gpp_net - net, 2)),
                gpp_risked=(gpp_risked or 0.0, round((gpp_risked or 0.0) - fees, 2)),
                other_net=round(net, 2),
                other_risked=round(fees, 2),
            )
        )
    return plan


def apply_other_split(client: SheetsClient, cfg: SeasonConfig, plan: list[OtherSplit]) -> None:
    for item in plan:
        row = _find_week_row(client, cfg.tab, cfg, item.week)
        if row is None:
            continue
        client.update_ranges(
            cfg.tab,
            {
                f"{GPP_NET_COLUMN}{row}": [[item.gpp_net[1]]],
                f"{GPP_RISKED_COLUMN}{row}": [[item.gpp_risked[1]]],
                f"{OTHER_NET_COLUMN}{row}:{OTHER_RISKED_COLUMN}{row}": [[item.other_net, item.other_risked]],
            },
        )


def read_season_rows(client: SheetsClient, cfg: SeasonConfig) -> list[list]:
    return client.read_range_unformatted(
        cfg.tab, f"{WEEK_COLUMN}{cfg.first_row}:{LAST_VALUE_COLUMN}{cfg.last_row}"
    )


def has_slate_rows(rows: list[list]) -> bool:
    """True when Season rows (A first, as `dfs week new` reads them) hold a secondary slate row ("12 Thu")."""
    from dfs import slate, slate_chain

    for row in rows:
        parsed = slate_chain.parse_label(row[0] if row else "")
        if parsed is not None and parsed[1] != slate.MAIN:
            return True
    return False


def carry_season(
    source: SheetsClient, target: SheetsClient, cfg: SeasonConfig, *, other_columns: bool
) -> tuple[int, list[str]]:
    """`dfs week new`'s Season carry-forward when a slate row is involved (`slate_chain`): every secondary
    slate's row the source has and the target lacks is inserted on the target first, in date order
    (`sheet_season_view.insert_slate_row`), so both tabs hold the same labels in the same order; then the
    value columns (`extract_season_value_columns`, never a formula column) are copied row for row. Returns the
    rows copied and what was done. Raises `sheet_season_view.SeasonSlateRowError` when the two tabs' labels
    still differ (nothing copied)."""
    from dfs import slate_chain
    from dfs.sheet_season_view import SeasonSlateRowError, insert_slate_row, label_rows

    done: list[str] = []
    src = label_rows(source, cfg.tab, cfg.first_row)
    have = {slate_chain.parse_label(text) for _, text in label_rows(target, cfg.tab, cfg.first_row)}
    for _, text in src:
        if slate_chain.parse_label(text) not in have:
            _, lines = insert_slate_row(target, cfg.tab, text, cfg.first_row)
            done.extend(lines)
    dst = label_rows(target, cfg.tab, cfg.first_row)
    src_keys = [slate_chain.parse_label(t) for _, t in src]
    if [slate_chain.parse_label(t) for _, t in dst] != src_keys:
        found = ([t for _, t in src], [t for _, t in dst])
        raise SeasonSlateRowError(f"{cfg.tab}: the rows differ after the inserts {found} -- nothing copied")
    last_col = LAST_VALUE_COLUMN if other_columns else BETTING_EXPECTED_WINS_COLUMN
    first, last = cfg.first_row, cfg.first_row + len(src) - 1
    rows = source.read_range(cfg.tab, f"{WEEK_COLUMN}{first}:{last_col}{last}")
    rows = (rows + [[] for _ in range(len(src))])[: len(src)]
    updates = {}
    for col_range, values in extract_season_value_columns(rows).items():
        if col_range == f"{OTHER_NET_COLUMN}:{LAST_VALUE_COLUMN}" and not other_columns:
            continue
        start, _, end = col_range.partition(":")
        updates[f"{start}{first}:{end or start}{last}"] = values
    target.update_ranges(cfg.tab, updates)
    return len(src), done
