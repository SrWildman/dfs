"""Edge Finder: everything the sync adds to EdgeRaw beyond the base edge frame, and the saved outputs the
`Edge Finder` tab and the Board panel read.

`enrich(frame, ctx)` takes the edge frame (`derived.build_edge_frame`'s output) and returns it with the
Edge Finder columns filled: `CalPts`, `Hit3x%`, `Boom%`, `Bust%`, `Floor`, `CeilM`, `xFP/G`, `Edge` and the
two hidden percentile helpers, and moves `ValAdj` and `vs Price` onto CalPts (`derived.rebase_val_adj`,
`[projection] val_adj_on_calpts`). It also writes the signals archive (`data/signals/`) and the tab's source
tables (`data/current/edge_finder/`).

**Fail soft, column by column.** Each input is optional: no results history means `CalPts` is AggPts (Week
1) or blank; no ffopportunity blanks `xFP/G` and
the context tokens; no depth chart falls back to with-or-without; no injuries file blanks the injury
list. An exception anywhere returns the frame unchanged (blank Edge Finder columns) and logs a warning:
the base EdgeRaw sync never fails over this.

**Full sync vs `--live`.** A full sync (`ctx.live` False) refreshes the cached season inputs. `--live`
reuses the cached inputs, never re-downloading history. (UM is no longer inferred here: CalPts is the TFFB /
Sleeper / FantasyPros blend, and UM is scored only in Model Check.)

**No lookahead.** Everything is cut at the slate's week (`signals.build_signals`).
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from dfs import (
    calibration,
    field_own,
    opportunity,
    perf,
    results_loop,
    results_signals,
    signals,
    signals_data,
    small_slate,
    store,
    usage_r6,
)
from dfs.derived import (
    EDGE_FINDER_VALUE_COLUMNS,
    EDGE_SOURCE_COLUMNS,
    KICKOFF_COLUMN,
    LAST5_COLUMNS,
    OPPORTUNITY_COLUMNS,
    SOURCE_PTS_COLUMNS,
    _rosterable_pool_mask,
    attach_edge_finder_columns,
    rebase_chalk,
    rebase_val_adj,
)
from dfs.kickoff import format_et, kickoff_utc, parse_kickoff
from dfs.log import get_logger
from dfs.paths import CURRENT_DIR
from dfs.research_constants import ResearchConstantsError
from dfs.sources.base import SyncContext

log = get_logger("edge_finder")

OUTPUT_DIR = CURRENT_DIR / "edge_finder"


def output_dir() -> Path:
    """`data/current/edge_finder/`; on a secondary slate its own (`slate.py`)."""
    from dfs import slate

    return slate.path(OUTPUT_DIR, "current", "edge_finder")


PLAYERS_FILE = "players.csv"
BENEFICIARIES_FILE = "beneficiaries.csv"
ABSENCES_FILE = "absences.csv"
MATCHUPS_FILE = "matchups.csv"
OUTS_FILE = "outs.csv"
STATUS_FILE = "status.json"
SOURCE_PROJECTION_COLUMNS = ("SleeperPts", "FantasyProsPts")  # saved beside the signals for the Edge Finder


def _try_current(name: str) -> pd.DataFrame | None:
    try:
        return store.load_current(name)
    except FileNotFoundError:
        return None


def dk_level_frame(frame: pd.DataFrame, pool: pd.Series) -> pd.DataFrame:
    """The edge frame reshaped for `signals.build_signals` / the calibration: `Id`, `Name`, `Team`, `Opp`,
    `Position`, `Salary`, `ProjPts`, `AggPts`, `Avail`, `GameStart`, `RosterablePool`, plus Sleeper's,
    FantasyPros' and ESPN's own projections and the props' `PropPts` (the ensemble needs them separately; the
    edge frame keeps only AggPts)."""
    df = pd.DataFrame(
        {
            "Id": frame["Id"],
            "Name": frame["Name"],
            "Team": frame["Team"],
            "Opp": frame["Opp"],
            "Position": frame["Position"],
            "Salary": frame["Salary"],
            "ProjPts": frame["ProjPts"],
            "AggPts": frame["AggPts"],
            "Avail": frame["Avail"],
            "GameStart": frame["GameStart"],
            "RosterablePool": pool.to_numpy(),
        }
    )
    inputs = SimpleNamespace(
        sleeper=_try_current("sleeper"),
        fantasypros=_try_current("fantasypros"),
        espn=_try_current("espn"),
        props=_try_current("odds_props"),
    )
    extra = results_loop.source_projection_columns(df, inputs)
    return df.merge(extra, on="Id", how="left")


def depth_cutoff(frame: pd.DataFrame, now: datetime) -> str:
    """The depth chart's as-of stamp: now, or the slate's first kickoff if that has already passed (a late
    `sync --live` must not read a chart published after the games started)."""
    starts = (
        kickoff_utc(frame["GameStart"]).dropna()
        if "GameStart" in frame.columns
        else pd.Series(dtype="object")
    )
    first = starts.min() if len(starts) else None
    moment = now if first is None or pd.isna(first) or now < first.to_pydatetime() else first.to_pydatetime()
    return signals_data.iso_of(moment)


def enrich(
    frame: pd.DataFrame,
    ctx: SyncContext,
    *,
    now: datetime | None = None,
    scored: pd.DataFrame | None = None,
    data: signals.SeasonData | None = None,
    write: bool = True,
) -> pd.DataFrame:
    """The edge frame with the Edge Finder columns filled; the frame unchanged (blank columns) on any
    failure. `scored`/`data` are injectable for tests; `write` False skips every file write."""
    now = now or datetime.now(UTC)
    try:
        return _enrich(frame, ctx, now=now, scored=scored, data=data, write=write)
    except Exception as e:  # noqa: BLE001 - the base EdgeRaw sync must never fail over this
        log.warning("Edge Finder columns skipped: %s", e)
        return frame


def _enrich(
    frame: pd.DataFrame,
    ctx: SyncContext,
    *,
    now: datetime,
    scored: pd.DataFrame | None,
    data: signals.SeasonData | None,
    write: bool,
) -> pd.DataFrame:
    from dfs import results_update

    notes: list[str] = []
    if data is None:
        with perf.phase("edge finder: season inputs"):
            data, data_notes = signals_data.load_current_data(ctx.season, refresh=not ctx.live)
        notes += data_notes
    if scored is None:
        scored = results_update.load_all_scored(ctx.season)

    pool = _rosterable_pool_mask(pd.to_numeric(frame["ProjPts"], errors="coerce"), frame["Position"])
    df = dk_level_frame(frame, pool)
    df, join = signals.attach_gsis(
        df, signals.identity_for(data, depth_cutoff(df, now)), crosswalk=read_gsis_crosswalk()
    )

    with perf.phase("edge finder: CalPts"):
        residual_signals = (
            calibration.configured_residual()
        )  # `[calibration] residual_signals`: none by default
        if residual_signals:  # the flags the step is fitted on come from the weeks' own signal archives
            scored = results_signals.attach_signal_flags(scored, ctx.season)
        fitted = calibration.fit(
            scored,
            before_week=ctx.week,
            season=ctx.season,
            sources=calibration.CAL_SOURCES,
            shadow=calibration.configured_shadow(),
            residual_signals=residual_signals,
        )
        # The plain CalPts first: the signals below (and the archive) are built on it, and the residual step
        # moves it only once they say who is flagged (`_moved_players`).
        df["CalPts"] = calibration.predict(df, replace(fitted, residual=None))

    r6_features = _r6_features(ctx, notes)
    r6_tokens = _r6_tokens(df, r6_features)
    projections = _try_current("projections")
    dk_snaps = results_signals.week_snapshots("draftkings", ctx.week, ctx.season, now)
    proj_snaps = results_signals.week_snapshots("projections", ctx.week, ctx.season, now)
    with perf.phase("edge finder: signals and probabilities"):
        output = signals.build_signals(
            df,
            data,
            week=ctx.week,
            depth_dt=depth_cutoff(df, now),
            team_metrics=_try_current("pbp"),
            implied=signals.implied_by_team(projections) if projections is not None else None,
            dk_snapshots=dk_snaps,
            projection_snapshots=proj_snaps,
            r6_tokens=r6_tokens,
        )
    shown = _moved_players(output.players, frame, df, fitted)  # CalPts moved by the residual step, if on
    extras = shown.set_index("Id")[[c for c in EDGE_FINDER_VALUE_COLUMNS if c in shown.columns]]
    enriched = attach_edge_finder_columns(frame, extras)
    for column in EDGE_SOURCE_COLUMNS:  # the shadow sources' own projections, from the frame built above
        if column in df.columns:
            enriched[column] = pd.to_numeric(
                enriched["Id"].map(df.drop_duplicates("Id").set_index("Id")[column]), errors="coerce"
            )
    try:  # the ownership shadow: blank columns on any failure, never a failed sync
        small = small_slate.frame_is_small(frame)  # the slate's own players: its own game count
        model = field_own.load()
        enriched = field_own.attach(enriched, model, small=small)
        if small and write:  # small: TFFB's slate ownership shown, the main-slate model kept beside it
            folder = store.current_dir()
            folder.mkdir(parents=True, exist_ok=True)
            field_own.shadow(enriched, model).to_csv(folder / field_own.SHADOW_FILE, index=False)
    except Exception as e:  # noqa: BLE001 - shadow columns must never fail the Edge Finder
        log.warning("Field ownership columns skipped: %s", e)
    try:  # CHALK in Flags by CashOwn, as the Week page says it; the base frame's flags on any failure
        enriched = rebase_chalk(enriched)
    except Exception as e:  # noqa: BLE001 - the base flags stay
        log.warning("CHALK by double-up ownership skipped: %s", e)

    try:  # EdgeRaw's one-place columns: blank on any failure, never a failed sync
        enriched = _attach_one_place(enriched, df, data, ctx, notes)
    except Exception as e:  # noqa: BLE001 - these columns must never fail the Edge Finder
        log.warning("Opportunity and per-player columns skipped: %s", e)

    if val_adj_on_calpts():  # ValAdj and vs Price on CalPts (V1); the base frame's stand on any failure
        try:
            enriched = rebase_val_adj(enriched)
        except Exception as e:  # noqa: BLE001 - the base ValAdj stays
            log.warning("ValAdj on CalPts skipped (kept on ProjPts): %s", e)

    if write:
        _write_outputs(output, ctx, now, fitted, data, df, notes, join, enriched, proj_snaps, shown)
        _save_r6_features(r6_features, ctx)
    return enriched


def val_adj_on_calpts() -> bool:
    """`[projection] val_adj_on_calpts` (default on); on with no usable config (tests, a fresh checkout)."""
    from dfs.config import ConfigError, load_config

    try:
        return bool(load_config().projection.val_adj_on_calpts)
    except (ConfigError, AttributeError):
        return True


def _moved_players(
    players: pd.DataFrame, frame: pd.DataFrame, df: pd.DataFrame, fitted: calibration.Calibration
) -> pd.DataFrame:
    """The signal players with the CalPts residual step applied (`calibration.apply_residual`): CalPts moved,
    the plain one kept in `CalPtsPlain`, and the flags it read (`FadeFlag`, `MatchupBottom4`, `ValAdjTop`,
    `ValAdjBottom`) beside it so the Edge Finder tab can say why. `players` unchanged when the step is off."""
    residual = fitted.residual
    if residual is None or not residual.active:
        return players
    out = players.join(results_signals.live_flags(players))
    if "ValAdj" in frame.columns:
        out["ValAdj"] = out["Id"].map(frame.drop_duplicates("Id").set_index("Id")["ValAdj"])
    if "RosterablePool" in df.columns:
        out["RosterablePool"] = (
            out["Id"]
            .map(df.drop_duplicates("Id").set_index("Id")["RosterablePool"])
            .fillna(False)
            .astype(bool)
        )
    fifths = calibration.term_flags(out, ["valadj_top", "valadj_bottom"])
    out["ValAdjTop"], out["ValAdjBottom"] = fifths["valadj_top"], fifths["valadj_bottom"]
    out["CalPtsPlain"] = out["CalPts"]
    out["CalPts"] = calibration.apply_residual(out, out["CalPtsPlain"], residual)
    return out.drop(columns=["ValAdj", "RosterablePool"], errors="ignore")


def _attach_one_place(
    enriched: pd.DataFrame,
    df: pd.DataFrame,
    data: signals.SeasonData,
    ctx: SyncContext,
    notes: list[str],
) -> pd.DataFrame:
    """EdgeRaw is the one place for every per-player number: the two source projections, the kickoff, the
    last five games' averages and the opportunity-per-dollar measures (`opportunity.py`), all blank where
    unknown."""
    out = enriched.copy()
    by_id = df.drop_duplicates("Id").set_index("Id")
    for column in SOURCE_PTS_COLUMNS:
        if column in by_id.columns:
            out[column] = pd.to_numeric(out["Id"].map(by_id[column]), errors="coerce")
    starts = out["GameStart"].map(parse_kickoff)
    out[KICKOFF_COLUMN] = [format_et(s) if s else "" for s in starts]
    out[LAST5_COLUMNS] = opportunity.attach_last5(out, _try_current("player_log"))

    snaps, pbp, players = opportunity.read_research_frames(ctx.season, notes)
    weeks = data.ffo_weeks if data.ffo_weeks is not None else pd.DataFrame()
    games = opportunity.player_games(weeks, snaps, pbp, players)
    keyed = out.assign(
        GsisId=out["Id"].map(by_id["GsisId"]) if "GsisId" in by_id.columns else float("nan"),
        RosterablePool=out["Id"].map(by_id["RosterablePool"]).fillna(False).astype(bool),
    )
    out[OPPORTUNITY_COLUMNS] = opportunity.attach_features(keyed, games, ctx.season, ctx.week)
    return out


R6_FEATURES_FILE = usage_r6.SAVED_FILE


def _r6_features(ctx: SyncContext, notes: list[str]) -> pd.DataFrame | None:
    """The slate's R6 window features (`usage_r6`): built fresh on a full sync (it refreshes the current
    season's stats, play-by-play and snap counts), and on `--live` reused from the same week's saved file
    (the features of a
    game do not change with that week's results). None when they cannot be had; the rest of the sync
    stands."""
    path = output_dir() / R6_FEATURES_FILE
    try:
        if ctx.live:
            if not path.exists():
                return None
            saved = pd.read_csv(path)
            same = saved["slate_season"].eq(ctx.season).all() and saved["slate_week"].eq(ctx.week).all()
            return saved if same else None
        with perf.phase("edge finder: R6 usage features"):
            feats = usage_r6.build_saved_table(ctx.season, ctx.week, log=log.info)
        return feats.assign(slate_season=ctx.season, slate_week=ctx.week)
    except (usage_r6.R6Error, ResearchConstantsError, OSError, ValueError, KeyError) as e:
        notes.append(f"R6 usage signals skipped: {e}")
        log.warning("R6 usage signals skipped: %s", e)
        return None


def _r6_tokens(df: pd.DataFrame, features: pd.DataFrame | None) -> pd.Series | None:
    """`Id -> Proj ▼ / Proj ▲` (a `?` when only weaker evidence supports it) for the rosterable pool, from the
    research's 12 signals; None without features."""
    if features is None or features.empty or "GsisId" not in df.columns:
        return None
    chips = usage_r6.load_chips()
    by_id = {c.id: c for c in chips}
    pool = df[df["RosterablePool"].astype(bool) & df["GsisId"].notna()]
    found = usage_r6.slate_signals(features, chips, set(pool["GsisId"]))
    tokens = {gsis: usage_r6.proj_token(sig, by_id) for gsis, sig in found.items()}
    tokens = {g: t for g, t in tokens.items() if t}
    mapped = pool.set_index("Id")["GsisId"].map(tokens).dropna()
    return mapped


def _save_r6_features(features: pd.DataFrame | None, ctx: SyncContext) -> None:
    """Keep this slate's features for the Edge Finder tab (its Usage trends and Context signals read them)."""
    if features is None or features.empty:
        return
    output_dir().mkdir(parents=True, exist_ok=True)
    features.to_csv(output_dir() / R6_FEATURES_FILE, index=False)


def _write_outputs(
    output: signals.SignalOutput,
    ctx: SyncContext,
    now: datetime,
    fitted: calibration.Calibration,
    data: signals.SeasonData,
    df: pd.DataFrame,
    notes: list[str],
    join,  # noqa: ANN001 - JoinResult | None
    enriched: pd.DataFrame,
    proj_snaps: list[tuple[str, pd.DataFrame]],
    shown: pd.DataFrame | None = None,
) -> None:
    """The signals archive (`data/signals/`) and the tab's source tables (`data/current/edge_finder/`). The
    archive keeps the plain CalPts the signals were built on (the signal table scores the flags against it);
    the tab's players are `shown`, with the residual step's move and flags."""
    signals_data.write_archive(output.players, ctx.season, ctx.week, now)
    output_dir().mkdir(parents=True, exist_ok=True)
    source_cols = [c for c in SOURCE_PROJECTION_COLUMNS if c in df.columns]
    players = (shown if shown is not None else output.players).drop(columns=source_cols, errors="ignore")
    if source_cols:  # the tab splits CalPts - ProjPts by source, so it needs each source's own projection
        players = players.merge(df[["Id", *source_cols]].drop_duplicates("Id"), on="Id", how="left")
    players.to_csv(output_dir() / PLAYERS_FILE, index=False)
    output.beneficiaries.to_csv(output_dir() / BENEFICIARIES_FILE, index=False)
    output.absences.to_csv(output_dir() / ABSENCES_FILE, index=False)
    output.matchups.to_csv(output_dir() / MATCHUPS_FILE, index=False)
    output.outs.to_csv(output_dir() / OUTS_FILE, index=False)
    weeks = data.ffo_weeks
    through = None
    if weeks is not None and not weeks.empty:
        current = weeks[pd.to_numeric(weeks["season"], errors="coerce") == ctx.season]
        through = int(current["week"].max()) if not current.empty else None
    injuries_week = None
    if data.injuries is not None and not data.injuries.empty:
        inj = data.injuries[pd.to_numeric(data.injuries["season"], errors="coerce") == ctx.season]
        injuries_week = int(inj["week"].max()) if not inj.empty else None
    depth_dt = None
    if data.depth is not None and not data.depth.empty:
        depth_dt = str(depth_cutoff_latest(data.depth, depth_cutoff(df, now)))
    status = {
        "season": ctx.season,
        "week": ctx.week,
        "generated": signals_data.iso_of(now),
        "stats_through_week": through,
        "injury_report_week": injuries_week,
        "injury_report": injury_report_info(data, ctx),
        "depth_chart_dt": depth_dt,
        "projection_snapshot": proj_snaps[-1][0] if proj_snaps else None,
        "calpts_weeks": list(fitted.weeks),
        "calpts_sources": list(fitted.sources),
        "gsis_coverage": list(join_coverage(join)),
        "gsis_unmatched": list(join.unmatched_pool_names) if join is not None else [],
        "live": bool(ctx.live),
        "notes": notes,
    }
    (output_dir() / STATUS_FILE).write_text(json.dumps(status, indent=2))


def injury_report_info(data: signals.SeasonData, ctx: SyncContext) -> dict:
    """What the nflverse injury report held for this slate's week: the source, how many rows, how many carry a
    final status (blank until teams publish Friday's report; before that the rows are practice reports only),
    and when this copy was fetched (the saved file's time). Shown on the Edge Finder tab so a thin report
    reads as a timing fact, not a bug."""
    from dfs import store

    rows = with_status = 0
    if data.injuries is not None and not data.injuries.empty:
        inj = data.injuries
        mine = inj[
            (pd.to_numeric(inj["season"], errors="coerce") == ctx.season)
            & (pd.to_numeric(inj["week"], errors="coerce") == ctx.week)
        ]
        rows, with_status = len(mine), int(mine["report_status"].notna().sum())
    path = store.current_dir() / "nflverse_injuries.csv"
    fetched = (
        datetime.fromtimestamp(path.stat().st_mtime, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if path.exists()
        else None
    )
    return {
        "source": "nflverse-data release `injuries` (injuries_<season>.parquet)",
        "week": ctx.week,
        "rows": rows,
        "with_status": with_status,
        "fetched": fetched,
    }


def read_gsis_crosswalk() -> pd.DataFrame | None:
    """The usage join's DraftKings-id -> gsis map from this sync (`data/current/gsis_crosswalk.csv`), the
    second identity source after the depth chart. None when it does not exist."""
    from dfs import store

    path = store.current_dir() / "gsis_crosswalk.csv"
    if not path.exists():
        return None
    try:
        return pd.read_csv(path, dtype={"Id": str})
    except (OSError, ValueError, pd.errors.ParserError) as e:
        log.warning("gsis crosswalk unreadable (%s) -- identity from the depth chart and stats only", e)
        return None


def join_coverage(join) -> tuple[int, int]:  # noqa: ANN001
    """(matched, rosterable pool) of the gsis join, (0, 0) when there was none."""
    return (join.pool_matched, join.pool_total) if join is not None else (0, 0)


def depth_cutoff_latest(depth: pd.DataFrame, cutoff: str) -> str:
    """The `dt` of the depth-chart snapshot actually used at `cutoff`."""
    from dfs.injury_beneficiaries import latest_depth

    rows = latest_depth(depth, cutoff)
    return rows["dt"].iloc[0] if not rows.empty else ""
