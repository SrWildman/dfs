"""Derived edge-layer signals (Leverage, CeilVal, GameEnv, ImpliedMove/TotMove/
SpdMove, Avail, Flag) computed locally from already-synced sources -- no
network call of its own.

Registered last in `SOURCES` (see `sources/__init__.py`) so a full `dfs
sync` computes this off the CSVs the earlier sources in that same run just
saved to `data/current/`. `dfs sync --only edge` recomputes offline from
whatever's already on disk and raises a clear `FileNotFoundError` (via
`store.load_current`) if projections or draftkings haven't been synced yet
-- the same "raise, don't return partial data" contract as every other
source.
"""

from __future__ import annotations

import pandas as pd

from dfs import edge_finder, nfl_calendar, store
from dfs.derived import (
    EDGE_SHEET_ORDER,
    build_edge_frame,
    edge_last_letter,
    edge_sheet_letter,
    with_shown_ceiling,
)
from dfs.gps_check import find_gps_mismatches
from dfs.line_movement import LineMovementError, diff_odds
from dfs.log import get_logger
from dfs.paths import CURRENT_DIR
from dfs.player_join import match_rate_report
from dfs.sheets import SheetsClient, column_letter
from dfs.sources.base import Source, SyncContext

log = get_logger("sources.edge")

# Column A -- ahead of EDGE_COLUMNS (which start at EDGE_DATA_OFFSET), not
# appended after them. Ticking is the thing Sam does every week; Id is
# meaningless to look at and gets hidden right next to it (see
# sheet_style.polish_edge), so Pool ends up visually beside Name once Id's
# hidden. Deliberately NOT added to EDGE_COLUMNS itself: every linked
# VLOOKUP elsewhere hardcodes column-index integers against
# EdgeRaw!$<Name>:$<end> (see sheet_links.py's docstring and
# CONTRIBUTING.md's Phase 8 postmortem) -- coupling the tick to that range
# for no reason would coincidentally be harmless today but coupling it
# anyway is the exact hazard class that's bitten this project more than
# once. EDGE_DATA_OFFSET (derived.py) is what every *other* module adds
# when turning an EDGE_COLUMNS index into a real EdgeRaw column letter.
POOL_COLUMN = column_letter(0)
POOL_HEADER = "Pool"
# Fix 2.11: a dropdown, not a checkbox -- blank/Cash/GPP/Both instead of
# FALSE/TRUE, so ticking a player also says which contest type(s) they're
# in the pool for. Any non-blank value means "in the pool" for Player
# Pool's own formulas (sheet_pool_formulas.py); a blank cell still means
# "not pooled", same as an unticked checkbox did. Blank is listed first
# so it's the dropdown's own "clear this" option, not just an absence.
POOL_TYPE_OPTIONS = ["", "Cash", "GPP", "Both"]


def pool_mark(value: object) -> str:
    """What a Pool cell means: Cash, GPP or "" (Sam, 2027-01-01: "its either cash or gpp"; a GPP build uses
    anyone in the pool, so a third mark said nothing). `Both` is no longer written by any code and reads as
    Cash everywhere. The sheet's dropdowns still offer it until the bound script that checks their exact list
    is replaced; a sync rewrites a `Both` left on EdgeRaw as Cash (`EdgeSource.pre_upload`)."""
    text = str(value or "").strip()
    return "Cash" if text == "Both" else text


# Part 7.10 (2026-09-18), Sam: "The pool should order players by position
# by salary high to low, but grouped by Both, Cash, GPP." Deliberately a
# SEPARATE constant from POOL_TYPE_OPTIONS above, not a re-sort of it --
# that one is the dropdown's own order, this is Player Pool's own display/
# grouping order (a `Both` player is usable in either lineup type, so he's
# core and sits first within his position). `"Both" < "Cash" < "GPP"` is
# alphabetically true too, by coincidence -- do not rely on that; rename a
# tag or add a fourth and alphabetical order silently stops matching this
# one with nothing to indicate it broke. Consumed by
# `sheet_pool_formulas.py`, which builds a Sheets MATCH() rank against
# this list's own order -- never hand-write the array into a formula
# string, so this one list is still the only place the order is decided.
POOL_TYPE_SORT_ORDER = ["Both", "Cash", "GPP"]
_ID_COLUMN = edge_sheet_letter("Id")
# Matches write_tab's default worksheet sizing (see cli.py's
# _EDGE_FORMAT_LAST_ROW) -- the range every EdgeRaw column operation uses.
_LAST_ROW = 1000
# Same range `sheet_filters.add_basic_filters` gives EdgeRaw's basic filter
# -- duplicated here rather than imported (sheet_filters/sheet_style both
# import FROM this module, so the reverse import would be circular) but
# derived the same way, never a separate literal.
_FILTER_RANGE = f"A1:{edge_last_letter()}{_LAST_ROW}"

# Matches sources/tffb_sos.py's own SOURCES registry keys -- one optional
# input per position, same graceful-degradation treatment as games/weather
# (see _try_load_current): a position whose TFFB sync failed or hasn't run
# yet just blanks that position's players in OppPosRank, not the column.
_SOS_SOURCE_BY_POSITION = {"QB": "sos_qb", "RB": "sos_rb", "WR": "sos_wr", "TE": "sos_te", "DST": "sos_dst"}


def _canonical_id(raw: object) -> str:
    """Normalizes one raw (UNFORMATTED_VALUE) Id cell reading to a stable
    string key. Google returns a purely-numeric-looking cell as an actual
    JSON number once it's been written, and a whole-number float round-
    trips through Python with a stray `.0` -- stripped here so
    `pre_upload`'s and `post_upload`'s reads of the SAME Id always
    produce the SAME key, even though they read it from two different
    physical columns (Id's position before vs. after this sync's own
    `write_tab` rewrite -- see `pre_upload`'s own docstring for why that
    matters) that may carry different inherited cell formats."""
    if raw is None or raw == "":
        return ""
    if isinstance(raw, float):
        return str(int(raw)) if raw.is_integer() else str(raw)
    return str(raw).strip()


def _try_load_current(source_name: str) -> pd.DataFrame | None:
    """Like store.load_current, but None (not a raised error) when that
    source hasn't been synced -- games/weather are optional enhancements to
    the edge layer, not required inputs (unlike projections/draftkings)."""
    try:
        return store.load_current(source_name)
    except FileNotFoundError:
        log.info("%s not synced yet -- edge will compute without it", source_name)
        return None


def _try_diff_odds(ctx: SyncContext) -> pd.DataFrame | None:
    """ImpliedMove/TotMove/SpdMove: since the start of the current NFL week, not since the
    last sync -- diffing against the last sync made the number depend on
    how often `dfs sync` happens to get run, which isn't a real signal.
    `store.load_since` falls back to the earliest snapshot on disk when
    the week just started, so this only returns None when there's no
    nfl_odds data at all yet."""
    try:
        baseline = store.load_since("nfl_odds", nfl_calendar.week_start_date(ctx.week, ctx.season))
        current = store.load_current("nfl_odds")
    except FileNotFoundError:
        log.info("no nfl_odds snapshots yet for line movement -- edge will compute without it")
        return None
    try:
        return diff_odds(baseline, current)
    except LineMovementError as e:
        log.warning("line movement diff failed: %s -- edge will compute without it", e)
        return None


def _report_source_joins(source_joins: dict) -> None:
    """Part C, C1's own "never fail silently" rule: print the match rate
    per source per position over the rosterable pool on every sync, and
    write each source's unmatched rosterable players to a file -- a
    missed third-string TE is noise, a missed starter is a bug, and
    nobody notices a quiet 80% match rate unless it's printed every time.
    A no-op when neither source synced this run (`source_joins` empty)."""
    if not source_joins:
        return
    report = match_rate_report(source_joins)
    if not report.empty:
        log.info("Part C match rates (rosterable pool):\n%s", report.to_string(index=False))
    for source, result in source_joins.items():
        if result.unmatched_pool_names:
            log.warning(
                "%s: %d rosterable pool player(s) with no match: %s",
                source,
                len(result.unmatched_pool_names),
                ", ".join(result.unmatched_pool_names),
            )
        pd.DataFrame({"Name": result.unmatched_pool_names}).to_csv(
            CURRENT_DIR / f"unmatched_{source}.csv", index=False
        )


GSIS_CROSSWALK_FILE = CURRENT_DIR / "gsis_crosswalk.csv"


def _write_gsis_crosswalk(usage_join) -> None:  # noqa: ANN001 - a JoinResult or None
    """nflverse gsis id -> DraftKings `Id`, for every DK player the usage join matched (name +
    team + position through `player_join`, the same join every other source uses). Written every
    sync as `data/current/gsis_crosswalk.csv`; the results loop reuses it to score actual points
    by DK player. Offensive players with a stats_player row only -- defenses have no gsis id."""
    if usage_join is None or usage_join.matched.empty or "GsisId" not in usage_join.matched.columns:
        return
    matched = usage_join.matched
    columns = [c for c in ("Id", "GsisId", "Name", "Team", "Position") if c in matched.columns]
    matched[columns].drop_duplicates(subset="Id").to_csv(GSIS_CROSSWALK_FILE, index=False)


def _with_pool(rows: list[list], preserved: dict[str, str]) -> list[list]:
    """`to_sheet_rows`' rows with each player's kept Pool value in the Pool column, matched by Id."""
    header, *data = rows
    id_at, pool_at = header.index("Id"), header.index(POOL_HEADER)
    for row in data:
        row[pool_at] = preserved.get(_canonical_id(row[id_at]), "")
    return [header, *data]


class EdgeSource(Source):
    name = "edge"

    def fetch(self, ctx: SyncContext) -> pd.DataFrame:
        projections = store.load_current("projections")
        salaries = store.load_current("draftkings")
        games = _try_load_current("nflverse_games")
        weather = _try_load_current("weather")
        line_movement = _try_diff_odds(ctx)
        sos_by_position = {
            position: df
            for position, source_name in _SOS_SOURCE_BY_POSITION.items()
            if (df := _try_load_current(source_name)) is not None
        }
        sleeper = _try_load_current("sleeper")
        fantasypros = _try_load_current("fantasypros")
        snaps = _try_load_current("snaps")
        team_metrics = _try_load_current("pbp")
        if team_metrics is None:
            log.warning(
                "pbp not synced yet -- Pace/PROE/Expl%% will be blank and GameEnv falls back to "
                "its Vegas-only formula"
            )
        if team_metrics is not None and "DefEPA/Pass" not in team_metrics.columns:
            log.warning(
                "pbp snapshot predates OppEPA (no DefEPA/Pass column) -- run `dfs sync --only pbp`; "
                "OppEPA will be blank until then"
            )
        usage = _try_load_current("usage")
        if usage is None or usage.empty:
            log.warning(
                "usage not synced (or no games played yet) -- Tgt%%/WOPR/Rush%%/RZ/G/HVT/G will be blank"
            )
        gps = _try_load_current("tffb_gps")
        if gps is None:
            log.warning("tffb_gps not synced yet (not published, or the fetch failed) -- no GPS this run")
        elif games is not None:
            # GPS's "Implied Total" is Vegas, not a model (`gps_check.py`); a big
            # miss against our own odds means a swapped row in the source.
            for m in find_gps_mismatches(gps, games):
                log.warning(
                    "GPS: %s -- worksheet implied totals (%.1f / %.1f) are %.1f pts off Vegas "
                    "(%.1f / %.1f); the article may have swapped rows, so treat this game's GPS as suspect",
                    m.game,
                    m.away_gps,
                    m.home_gps,
                    m.worst_miss,
                    m.away_vegas,
                    m.home_vegas,
                )

        result = build_edge_frame(
            projections,
            salaries,
            games=games,
            weather=weather,
            line_movement=line_movement,
            sos_by_position=sos_by_position,
            sleeper=sleeper,
            fantasypros=fantasypros,
            snaps=snaps,
            team_metrics=team_metrics,
            usage=usage,
        )
        _write_gsis_crosswalk(result.source_joins.get("usage"))
        frame = edge_finder.enrich(result.frame, ctx)
        if result.unmatched_names:
            log.warning(
                "%d projected player(s) had no DraftKings salary match on the current "
                "main slate (e.g. a Thursday/Monday-only player TFFB still projects): %s",
                len(result.unmatched_names),
                ", ".join(result.unmatched_names),
            )
        _report_source_joins(result.source_joins)
        if result.split_skipped_positions:
            log.warning(
                "SPLIT: skipped %s -- fewer than the required rosterable-pool players with a "
                "source to fit a line (no flags possible there this run)",
                ", ".join(result.split_skipped_positions),
            )
        return frame

    def to_sheet_rows(self, df: pd.DataFrame) -> list[list]:
        """Pool prepended ahead of EDGE_SHEET_ORDER on every row -- header gets
        the real label, every data row gets an explicit blank Pool cell
        (not simply a shorter row relying on Sheets' implicit trailing
        blank, the way an *appended* column could -- a column at the
        front needs every subsequent value pushed over for real, or Id's
        value would silently land in column A under Pool's header).
        Values are never the real tick here (`upload` puts each one in
        by Id, `_with_pool`), only the blank placeholder, so the column exists and is labeled even on a
        brand-new EdgeRaw tab."""
        # The tab is written in `EDGE_SHEET_ORDER` (a permutation of the frame's own `EDGE_COLUMNS` order).
        # The display boundary for the shown TE Ceiling (`derived.with_shown_ceiling`): the frame and
        # edge.csv keep TFFB's raw value.
        rows = super().to_sheet_rows(with_shown_ceiling(df)[EDGE_SHEET_ORDER])
        header, *data = rows
        return [[POOL_HEADER, *header]] + [["", *row] for row in data]

    def pre_upload(self, client: SheetsClient, tab: str) -> dict[str, str]:
        """Read each player's current Pool value (Fix 2.11: blank/Cash/
        GPP/Both, not a TRUE/FALSE checkbox), keyed by Id (not row
        position or Name -- DST names aren't unique, see derived.py's own
        docstring, and EdgeRaw is sorted by ValAdj so row order shifts
        between syncs) before write_tab's `ws.clear()` wipes both the Id
        and Pool columns. Same preserve-by-key pattern as
        sheet_views.build_exposure's Target column.

        Migrates a still-live TRUE/FALSE checkbox value from before Fix
        2.11 (found on a sheet copied from a template last rebuilt before
        this shipped): TRUE -> "Cash" (a GPP build uses anyone in the pool);
        "Both" -> "Cash" too (`pool_mark`); FALSE is dropped, not preserved -- an unticked box
        meant "not pooled", not a real dropdown selection, and preserving
        the literal string "FALSE" forever would silently perpetuate a
        value that was never one of POOL_TYPE_OPTIONS. Confirmed live:
        exactly this was found on the template's own EdgeRaw.

        Deliberately does NOT catch a broad `Exception` around the reads
        below (a prior version did, "so a malformed/missing prior tab
        can't block a sync") -- that also silently swallowed a real
        Sheets API failure (a rate limit, mid-request network blip, etc.)
        as if the tab were merely empty, which on a real sync silently
        WIPED every Pool tick with no error and no warning (found live,
        2026-09-16: a `dfs setup link-edge --force` immediately followed
        by a second `dfs sync --only edge` lost two real ticks this way).
        The two legitimate "nothing to preserve yet" cases -- tab doesn't
        exist, or exists but has no `Id` column yet -- are both already
        handled explicitly above/below with their own early return; a
        real exception past those two checks means something is actually
        wrong and should fail the sync loudly, the same "raise, don't
        return partial data" contract this module's own docstring
        already claims for itself.

        Reads Id via `read_range_unformatted`, not `read_range` -- found
        live the SAME day, a second, independent way this exact join
        silently loses ticks: a plain formatted read bakes in whatever
        number format Id's PHYSICAL column happens to carry, which can
        turn a clean numeric Id into `"+44132966.0"` if that column
        inherited a stale signed/decimal format left over from a
        different field that used to sit at the same physical position
        before an EdgeRaw reorder (`dfs sync` rewrites values, never
        formatting). `post_upload` reads Id from a DIFFERENT physical
        column (its position AFTER this sync's reorder), which may or may
        not carry the same stale format -- when it doesn't, the two reads
        of the "same" Id mangle differently and the join silently misses,
        exactly what happened live re-syncing right after adding
        `OppPosRank` to `EDGE_COLUMNS`. `_canonical_id` normalizes both
        sides so this can't recur regardless of either column's format."""
        if not client.tab_exists(tab):
            return {}
        # Found by reading the sheet's OWN current header, never
        # `_ID_COLUMN` -- that constant reflects EDGE_COLUMNS' TARGET
        # order, which is exactly wrong here the moment that order
        # changes: `pre_upload` runs BEFORE `write_tab` rewrites the
        # tab to match, so the sheet still has Id at its OLD position
        # at the instant this reads. Trusting the target position
        # here silently harvested a real live-sheet incident: every
        # Pool tick was captured as blank (the module-level constant
        # pointed at whatever field used to sit at Id's NEW position
        # under the OLD layout) and none were restored after the
        # rewrite. See CONTRIBUTING.md's Phase 3 changelog entry.
        header_rows = client.read_range(tab, "A1:1")
        header = header_rows[0] if header_rows else []
        if "Id" not in header:
            return {}
        id_col = column_letter(header.index("Id"))
        ids = client.read_range_unformatted(tab, f"{id_col}2:{id_col}{_LAST_ROW}")
        ticks = client.read_range(tab, f"{POOL_COLUMN}2:{POOL_COLUMN}{_LAST_ROW}")
        preserved: dict[str, str] = {}
        for i, id_row in enumerate(ids):
            player_id = _canonical_id(id_row[0]) if id_row else ""
            if not player_id:
                continue
            tick = ticks[i][0] if i < len(ticks) and ticks[i] else ""
            value = str(tick).strip()
            if value.upper() == "FALSE":
                continue
            if value.upper() == "TRUE":
                value = "Cash"
            if value:
                preserved[player_id] = pool_mark(value)
        return preserved

    def upload(self, client: SheetsClient, tab: str, df: pd.DataFrame) -> None:
        """EdgeRaw rewritten in ONE value write, each player's Pool value (`pre_upload`, by Id) already in its
        row. About 71,000 cells across the sheet read this tab, and Sheets recalculates them after every value
        write (about 40 s a round, Dec 30 2026); clearing, writing and then restoring Pool paid for that more
        than once, and left the pool empty on the sheet in between. A player no longer on the slate drops out
        with his row; a new one starts blank.

        The dropdown and the basic filter go on BEFORE the write, while the sheet is settled: sent right after
        it, that request waited two to three minutes for the recalculation. The filter is reset (clearing any
        sort or hidden rows a person left) before the validation: a `setDataValidation` silently no-ops on
        most of its range while the tab's basic filter has an active sort (found live; see CONTRIBUTING.md's
        changelog)."""
        if not client.tab_exists(tab):
            client.write_tab(tab, [])  # a first sync: creates the tab
        preserved = self.pre_upload(client, tab)
        last_row = len(df) + 1
        if last_row >= 2:
            client.set_basic_filter(tab, _FILTER_RANGE)
            client.set_dropdown_validation(tab, f"{POOL_COLUMN}2:{POOL_COLUMN}{last_row}", POOL_TYPE_OPTIONS)
        client.replace_tab(tab, _with_pool(self.to_sheet_rows(df), preserved))
