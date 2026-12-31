"""Orchestrates fetch -> local store -> Sheets upload across the source
registry, with a real per-source result instead of a single boolean.

Replaces run_all.py/run_update.py, whose main() return value was discarded
by __main__ (always exit 0), and utils/sheets_uploader.py's overall success
being `any(results.values())` -- one tab out of eight uploading counted as
the whole run succeeding.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pandas as pd

from dfs import news_store, perf, sync_guard
from dfs.config import Config
from dfs.log import get_logger
from dfs.sheets import SheetsClient, SheetsError
from dfs.sources import get_source
from dfs.sources.base import SourcePending, SourceSkipped, SyncContext
from dfs.store import load_current, record_failure, record_pending, record_success, save

log = get_logger("sync")


@dataclass
class SourceResult:
    source: str
    ok: bool
    rows: int | None
    error: str | None
    # What the game-day guard kept instead of taking the feed (`sync_guard`), one line each.
    notes: list[str] = field(default_factory=list)
    # This week's data is not out yet (`SourcePending`): ok, with the reason in `error`, nothing saved.
    pending: bool = False


def _previous(name: str) -> pd.DataFrame | None:
    """The source's last saved copy, for the guard; None when there is none or it cannot be read."""
    if name not in sync_guard.POLICIES:
        return None
    try:
        return load_current(name)
    except (FileNotFoundError, OSError, ValueError, pd.errors.EmptyDataError):
        return None


def _log_news() -> None:
    """After an EdgeRaw snapshot is saved: append what changed since the one before it to the news change
    log (`news_store`, `data/news/changes.csv`; no sheet). A failure is a warning, never the sync's."""
    try:
        rows = news_store.log_latest()
    except Exception as e:  # noqa: BLE001 - the log must never fail a sync
        log.warning("news change log not updated (%s); `dfs news backfill` fills the gap later", e)
        return
    log.info("news change log: %d change(s) since the last snapshot", rows)


class _Fetches:
    """Each source's `fetch`, some of them started early. With two or more sources, one that names a `lane`
    (`Source.lane`) starts now on that lane's own thread; every other fetches when its turn comes. `get` hands
    back the frame, or raises what the fetch raised, exactly as calling it in turn would."""

    def __init__(self, source_names: list[str], ctx: SyncContext) -> None:
        self._ctx = ctx
        self._pools: dict[str, ThreadPoolExecutor] = {}
        self._early: dict[str, Future] = {}
        if len(source_names) < 2:
            return
        for name in source_names:
            try:
                source = get_source(name)
            except KeyError:
                continue  # reported in its turn
            if source.lane is None:
                continue
            if source.lane not in self._pools:
                self._pools[source.lane] = ThreadPoolExecutor(1, thread_name_prefix=f"sync-{source.lane}")
            self._early[name] = self._pools[source.lane].submit(source.fetch, ctx)

    def get(self, name: str, fetch: Callable[[SyncContext], pd.DataFrame]) -> pd.DataFrame:
        early = self._early.pop(name, None)
        return fetch(self._ctx) if early is None else early.result()

    def close(self) -> None:
        for pool in self._pools.values():
            pool.shutdown(wait=False, cancel_futures=True)


def run_sync(
    cfg: Config,
    source_names: list[str],
    ctx: SyncContext,
    *,
    upload: bool = True,
    now: datetime | None = None,
) -> list[SourceResult]:
    """Fetch, guard, save and upload each source in order. The guard (`sync_guard.guard`) merges a feed
    with the last saved copy first, so a game-day sync never blanks a started player or a whole column. A slow
    source with a lane of its own is already being fetched while the ones before it run (`_Fetches`)."""
    now = now or datetime.now(UTC)
    fetches = _Fetches(source_names, ctx)
    try:
        return _run_in_order(cfg, source_names, ctx, fetches, upload=upload, now=now)
    finally:
        fetches.close()


def _run_in_order(
    cfg: Config,
    source_names: list[str],
    ctx: SyncContext,
    fetches: _Fetches,
    *,
    upload: bool,
    now: datetime,
) -> list[SourceResult]:
    client = SheetsClient(cfg.google_sheets) if upload else None
    results: list[SourceResult] = []

    for name in source_names:
        try:
            source = get_source(name)
        except KeyError as e:
            results.append(SourceResult(name, False, None, str(e)))
            continue

        log.info("syncing %s", name)
        try:
            with perf.phase(f"fetch {name}"):
                df = fetches.get(name, source.fetch)
            kickoffs = (
                sync_guard.team_kickoffs(_previous("projections"))
                if name in sync_guard.POLICIES and sync_guard.POLICIES[name].key_from
                else None
            )
            guarded = sync_guard.guard(
                name, df, _previous(name), week=ctx.week, season=ctx.season, now=now, team_kickoffs=kickoffs
            )
            df = guarded.frame
            for note in guarded.notes:
                log.warning("%s", note)
            save(name, df)
            if name == news_store.EDGE_SOURCE:
                _log_news()

            if upload and source.uploads_to_sheet:
                tab = cfg.google_sheets.tab_mappings.get(name)
                if tab is None:
                    raise SheetsError(
                        f"No tab mapped for source {name!r} in config.toml [google_sheets.tab_mappings]."
                    )
                with perf.phase(f"upload {name}"):
                    source.upload(client, tab, df)

            record_success(name, len(df))
            results.append(SourceResult(name, True, len(df), None, guarded.notes))
        except SourcePending as e:
            log.warning("pending %s: %s", name, e)
            record_pending(name, str(e))
            results.append(SourceResult(name, True, 0, str(e), pending=True))
        except SourceSkipped as e:
            log.info("skipped %s: %s", name, e)
            results.append(SourceResult(name, True, 0, f"skipped: {e}"))
        except Exception as e:  # noqa: BLE001 - report every failure, never swallow
            log.error("sync failed for %s: %s", name, e)
            record_failure(name, str(e))
            results.append(SourceResult(name, False, None, str(e)))

    return results
