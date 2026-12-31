"""Shared shape for every data source."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd

from dfs import nfl_calendar
from dfs.sheets import SheetsClient


@dataclass
class SyncContext:
    week: int
    season: int
    # True for `dfs sync --live`: the Edge Finder step then reuses cached season inputs and never re-downloads
    # history (it must stay fast).
    live: bool = False
    # The Odds API pull (`sources/odds_props.py`) is the one source that spends a budget: `props_kind` says
    # why it runs ("auto": the week's one automatic pull, "forced": `--props`/`--only`, "refresh": `--live
    # --props`) and `props_teams`, for a refresh, the teams whose games changed (None = every game).
    props_kind: str = "forced"
    props_teams: frozenset[str] | None = None

    @classmethod
    def current(cls, *, week: int | None = None, season: int | None = None) -> SyncContext:
        return cls(
            week=week if week is not None else nfl_calendar.current_week(),
            season=season if season is not None else nfl_calendar.current_season(),
        )


class SourceSkipped(Exception):
    """A source that chose not to run this time (a budget guard, nothing changed): not a failure. `run_sync`
    reports it as a skip, saves nothing and leaves the source's last data as it was."""


class SourcePending(Exception):
    """A source whose data for this week is not out yet (TFFB's Pace of Play article goes up on Wednesday):
    neither a failure nor a skip. `run_sync` reports it as pending (exit code 0), saves nothing and leaves
    the source's last data as it was. A real error (login expired, page changed, bad file) is not this."""


class Source(ABC):
    name: str
    needs_auth: bool = False
    # False for a source that feeds other sources straight from its saved
    # `data/current/<name>.csv` and has no sheet tab (`usage`: per-player Tgt%/WOPR/
    # Rush%/RZ/HVT reach the sheet through EdgeRaw, never as raw rows). `run_sync`
    # skips the upload and records success; no `tab_mappings` entry needed.
    uploads_to_sheet: bool = True
    # A slow source whose `fetch` reads NOTHING another source of the same sync writes may name a lane: a sync
    # of several sources starts it at once, on that lane's thread, instead of when its turn comes. One lane
    # per site, in registry order, so a site never sees two of our requests at a time (FantasyPros' crawl
    # delay is inside its one `fetch`). Only the fetch moves: guarding, saving and uploading stay in order.
    lane: str | None = None

    @abstractmethod
    def fetch(self, ctx: SyncContext) -> pd.DataFrame:
        """Return this source's data as a tidy DataFrame. Raise on failure --
        never return an empty/partial frame to signal an error."""
        raise NotImplementedError

    def to_sheet_rows(self, df: pd.DataFrame) -> list[list]:
        """Shape the DataFrame into rows to write to this source's sheet tab
        (header row included). Override for tabs with unusual layouts (e.g.
        nfl_odds' legacy 2-row header)."""
        return [list(df.columns)] + df.astype(object).where(df.notna(), "").values.tolist()

    def upload(self, client: SheetsClient, tab: str, df: pd.DataFrame) -> None:
        """Put `df` on this source's tab: capture what the rewrite would destroy, rewrite, restore."""
        preserved = self.pre_upload(client, tab)
        client.write_tab(tab, self.to_sheet_rows(df))
        self.post_upload(client, tab, df, preserved)

    def pre_upload(self, client: SheetsClient, tab: str) -> object | None:  # noqa: B027
        """Hook to capture anything from the live sheet that write_tab's
        `ws.clear()` would otherwise destroy -- e.g. EdgeSource preserving
        the Pool tick column, keyed by Id rather than row position so a
        row-order change between syncs doesn't lose anything (the same
        pattern `sheet_views.build_exposure` uses for Exposure's Target
        column, just via this hook instead of being called directly).
        Default: nothing to preserve. Called before write_tab; whatever
        this returns is passed to `post_upload` unchanged."""
        return None

    def post_upload(self, client: SheetsClient, tab: str, df: pd.DataFrame, preserved: object | None) -> None:  # noqa: B027
        """Hook for anything beyond writing cell values (number formats,
        restoring what `pre_upload` captured, etc). Default: nothing --
        overriding this is optional, not required, so it's intentionally
        not abstract. Called after write_tab succeeds."""
