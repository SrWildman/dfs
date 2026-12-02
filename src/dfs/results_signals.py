"""Backfill the signals for every scored week, and join them to what happened so Model Check can score them.

For a completed week this rebuilds, from the raw snapshots and the free files, exactly what
`signals.build_signals` would have said at that week's reference moment (`results_loop.reference_time`):
`CalPts` fitted on earlier weeks only, the context tokens, injury beneficiaries and matchups. The result is
written as one archive (`signals_data.write_archive`) stamped at the reference moment, so scoring treats a
backfilled week and a live one the same way.

**No lookahead** is the whole point. `calibration.calpts_for_week` fits on weeks before the week;
`signals.build_signals` cuts every file at the week; the depth chart is the latest snapshot at or before
the reference moment; "priced in" reads only snapshots before it. `tests/test_results_signals.py` adds the
week's own actuals to every input and asserts nothing in that week's signals moves.
"""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd

from dfs import calibration, nfl_calendar, probabilities, results_loop, signals, signals_data, usage_r6
from dfs.log import get_logger
from dfs.results_analysis import is_thin, usable

log = get_logger("results_signals")

PROPS_UP_GROUP = f"Props ▲ ({signals.PROPS_CHIP_MIN_GAP:g}+ above CalPts)"
PROPS_DOWN_GROUP = f"Props ▼ ({signals.PROPS_CHIP_MIN_GAP:g}+ below CalPts)"
SIGNAL_GROUPS = [
    ("FADE↓", "down"),
    ("USAGE↑", "up"),
    ("USAGE↓", "down"),
    ("INJ+ confirmed", "up"),
    # Removed (Dec batch, item 4): "INJ+ questionable" and "Matchup top 8", dead after 11 weeks. Their data
    # (`InjFrom`, `MatchupGroup`) stays on EdgeRaw.
    ("Matchup bottom 4", "down"),
    (PROPS_UP_GROUP, "up"),
    (PROPS_DOWN_GROUP, "down"),
]
BASELINE_POSITIONS = ("QB", "RB", "WR", "TE")
BASELINE_PREFIX = "Unflagged "  # "Unflagged RB": the rosterable pool at that position in no signal group
SIGNAL_COLUMNS = ["Signal", "n", "VsProj", "VsCal", "HitProj", "HitCal", "Thin"]


def _stamped(snapshots: list[tuple[datetime, pd.DataFrame]]) -> list[tuple[str, pd.DataFrame]]:
    return [(signals_data.stamp_of(ts), frame) for ts, frame in snapshots]


def week_snapshots(source: str, week: int, season: int, until: datetime) -> list[tuple[str, pd.DataFrame]]:
    """The raw snapshots of `source` taken since the week's start and at or before `until`, oldest first."""
    start = nfl_calendar.week_start_date(week, season)
    out = []
    for ts, path in results_loop.snapshot_files(source):
        if ts.date() >= start and ts <= until:
            frame = results_loop.read_snapshot(path)
            if frame is not None:
                out.append((ts, frame))
    return _stamped(out)


def week_signals(
    scored: pd.DataFrame,
    data: signals.SeasonData,
    *,
    week: int,
    season: int,
    sources: tuple[str, ...] = calibration.CAL_SOURCES,
) -> tuple[signals.SignalOutput, datetime] | None:
    """The signals for one scored week as of its reference moment, or None when the week has no rows or no
    reference. `scored` is every scored table (the calibration needs the earlier weeks)."""
    rows, _fit = calibration.calpts_for_week(
        scored, week, season=season, sources=sources, shadow=calibration.configured_shadow()
    )
    if rows.empty:
        return None
    reference = datetime.strptime(str(rows["RefSnapshot"].iloc[0]), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    projections = results_loop.as_of("projections", reference)
    frame = rows.copy()
    if projections is not None and "GameStart" in projections.columns:
        starts = projections.drop_duplicates("Id").set_index("Id")["GameStart"]
        frame["GameStart"] = frame["Id"].map(starts)
    frame["GsisId"] = frame["GsisId"].replace("", np.nan)
    output = signals.build_signals(
        frame,
        data,
        week=week,
        depth_dt=signals_data.iso_of(reference),
        team_metrics=results_loop.as_of("pbp", reference),
        implied=signals.implied_by_team(projections) if projections is not None else None,
        dk_snapshots=week_snapshots("draftkings", week, season, reference),
        projection_snapshots=week_snapshots("projections", week, season, reference),
    )
    return output, reference


def backfill(
    scored: pd.DataFrame,
    data: signals.SeasonData,
    *,
    season: int,
    weeks: list[int],
    sources: tuple[str, ...] = calibration.CAL_SOURCES,
) -> dict[int, str]:
    """Write one archive per week in `weeks` (replacing an earlier backfill archive of the same stamp).
    Returns week -> archive file name. A week that cannot be built is skipped with a warning."""
    written = {}
    for week in weeks:
        built = week_signals(scored, data, week=week, season=season, sources=sources)
        if built is None:
            log.warning("week %s: no scored rows to build signals from -- skipped", week)
            continue
        output, reference = built
        path = signals_data.write_archive(output.players, season, week, reference)
        written[week] = path.name
    return written


# ---------------------------------------------------------------------------------------------
# Joining signals to actuals
# ---------------------------------------------------------------------------------------------


PROJ_DOWN_GROUP = "Proj ▼ (any R6 signal)"
PROJ_UP_GROUP = "Proj ▲ (any R6 signal)"
R6_COLUMN_PREFIX = "R6:"
R6_MIN_VERDICT_N = 30  # the verdict line waits for this many flagged player-games


def r6_group_defs() -> list[tuple[str, str, str]]:
    """The R6 rows of the signals table: (row name, mask column, direction), one per recommended signal and
    then
    the combined `Proj ▼` / `Proj ▲`. Empty when the research files cannot be read."""
    try:
        chips = usage_r6.load_chips()
    except usage_r6.ResearchConstantsError:
        return []
    defs = [
        (
            f"R6 {usage_r6.chip_label(c)}",
            f"{R6_COLUMN_PREFIX}{c.id}",
            "down" if c.direction == usage_r6.FADE else "up",
        )
        for c in chips
    ]
    return [
        *defs,
        (PROJ_DOWN_GROUP, f"{R6_COLUMN_PREFIX}{usage_r6.PROJ_DOWN}", "down"),
        (PROJ_UP_GROUP, f"{R6_COLUMN_PREFIX}{usage_r6.PROJ_UP}", "up"),
    ]


def attach_r6(frame: pd.DataFrame, flags: pd.DataFrame | None) -> pd.DataFrame:
    """Add a bool column per R6 signal (and the combined Proj ▼ / Proj ▲) to the evaluation frame: which
    signals
    would have fired for each row's player before that game. `flags` is `usage_r6.history_flags`."""
    if flags is None or flags.empty or frame.empty or "GsisId" not in frame.columns:
        return frame
    chips = {c.id: c for c in usage_r6.load_chips()}
    keyed = flags.rename(columns={"gsis_id": "GsisId"}).drop_duplicates(["GsisId", "season", "week"])
    out = frame.merge(keyed, on=["GsisId", "season", "week"], how="left")
    ids = [c for c in chips if c in out.columns]
    for chip_id in ids:
        out[chip_id] = out[chip_id].fillna(False).astype(bool)
    fade = [c for c in ids if chips[c].direction == usage_r6.FADE]
    bump = [c for c in ids if chips[c].direction == usage_r6.BUMP]
    fade_any = out[fade].any(axis=1) if fade else pd.Series(False, index=out.index)
    bump_any = out[bump].any(axis=1) if bump else pd.Series(False, index=out.index)
    out[f"{R6_COLUMN_PREFIX}{usage_r6.PROJ_DOWN}"] = fade_any & ~bump_any
    out[f"{R6_COLUMN_PREFIX}{usage_r6.PROJ_UP}"] = bump_any & ~fade_any
    for chip_id in ids:
        out[f"{R6_COLUMN_PREFIX}{chip_id}"] = out.pop(chip_id)
    return out


def evaluation_frame(scored: pd.DataFrame, season: int, r6_flags: pd.DataFrame | None = None) -> pd.DataFrame:
    """Scored rows (rosterable pool, real stat line, ProjPts > 0) joined to the signals that would have
    been seen: per player the LAST archive taken before his own kickoff. Columns added: `CalPts`, `Edge`,
    `InjFrom`, `MatchupGroup`, `MatchupRank`, `MatchupTop`, `ArchiveStamp`. Weeks with no archive are
    absent."""
    pieces = []
    base = usable(scored, "pool")
    for week in sorted(int(w) for w in base["week"].unique()):
        archives = signals_data.load_archives(season, week)
        if not archives:
            continue
        week_rows = base[base["week"] == week]
        cutoff = None
        if "RefSnapshot" in week_rows.columns and week_rows["RefSnapshot"].notna().any():
            cutoff = datetime.strptime(
                str(week_rows["RefSnapshot"].dropna().iloc[0]), "%Y%m%dT%H%M%SZ"
            ).replace(tzinfo=UTC)
        chosen = signals_data.select_archive_rows(archives, cutoff)
        if chosen.empty:
            continue
        keep = [
            "Id",
            "CalPts",
            "Hit3x%",
            "Boom%",
            "Bust%",
            "LowConf",
            "Edge",
            "InjFrom",
            "MatchupGroup",
            "MatchupRank",
            "ArchiveStamp",
        ]
        merged = week_rows.drop(columns=[c for c in keep if c != "Id" and c in week_rows.columns]).merge(
            chosen[[c for c in keep if c in chosen.columns]], on="Id", how="inner"
        )
        pieces.append(merged)
    if not pieces:
        return pd.DataFrame()
    out = pd.concat(pieces, ignore_index=True)
    out["Edge"] = out["Edge"].fillna("")
    out["InjFrom"] = out["InjFrom"].fillna("")
    out["MatchupGroup"] = out["MatchupGroup"].fillna("")
    out["MatchupTop"] = matchup_top(out)
    return attach_r6(out, r6_flags)


def matchup_top(frame: pd.DataFrame) -> pd.Series:
    """Whether each row is in the top two at his position on his team (CalPts, else ProjPts; within week when
    the frame has one): the players the matchup group is about."""
    score = pd.to_numeric(frame.get("CalPts"), errors="coerce").fillna(
        pd.to_numeric(frame["ProjPts"], errors="coerce")
    )
    if frame.empty:
        return score <= 2
    keys = ([frame["week"]] if "week" in frame.columns else []) + [frame["Team"], frame["Position"]]
    return score.groupby(keys).rank(ascending=False, method="first") <= 2


def live_flags(players: pd.DataFrame) -> pd.DataFrame:
    """`FadeFlag` and `MatchupBottom4` for a live slate's signal rows (`signals.build_signals`' players):
    the same two definitions `attach_signal_flags` reads from a week's archive, so a flag means the same on
    a live slate and in the weeks the residual was fitted on."""
    has = (
        _tokens(players["Edge"].fillna(""))
        if "Edge" in players.columns
        else pd.Series([()] * len(players), index=players.index)
    )
    group = players["MatchupGroup"].fillna("") if "MatchupGroup" in players.columns else ""
    return pd.DataFrame(
        {
            calibration.FADE_COLUMN: has.map(lambda parts: "FADE↓" in parts).astype(bool),
            calibration.MATCHUP_COLUMN: ((group == "bottom") & matchup_top(players)).astype(bool),
        },
        index=players.index,
    )


def _tokens(edge: pd.Series) -> pd.Series:
    return edge.fillna("").astype(str).map(usage_r6.edge_tokens)


def r6_verdict_lines(table: pd.DataFrame | None) -> list[str]:
    """One verdict per combined R6 chip once it has `R6_MIN_VERDICT_N` flagged player-games: how its players
    did against CalPts, and whether that points the way the research said (`Proj ▼` below, `Proj ▲` above).
    The research measured against UM, so "matches history" is a sign check on CalPts, nothing stronger."""
    if table is None or table.empty:
        return []
    rows = table.set_index("Signal")
    lines = []
    for name, label, expected in (
        (PROJ_DOWN_GROUP, usage_r6.PROJ_DOWN, -1),
        (PROJ_UP_GROUP, usage_r6.PROJ_UP, 1),
    ):
        if name not in rows.index:
            continue
        row = rows.loc[name]
        n = int(row["n"])
        value = row["VsCal"] if pd.notna(row["VsCal"]) else row["VsProj"]
        if n < R6_MIN_VERDICT_N or pd.isna(value):
            continue
        against = "CalPts" if pd.notna(row["VsCal"]) else "ProjPts"
        verdict = (
            "matches history" if (value > 0) == (expected > 0) and value != 0 else "not matching history yet"
        )
        lines.append(f"{label} players: {value:+.1f} vs {against} (n={n}), {verdict}".replace("-", "−"))
    return lines


def signal_masks(frame: pd.DataFrame) -> dict[str, pd.Series]:
    """Which rows belong to each signal group (`SIGNAL_GROUPS`), then one UNFLAGGED BASELINE group per
    position: the rows at that position that are in no signal group at all."""
    has = _tokens(frame["Edge"])

    def token(t: str) -> pd.Series:
        return has.map(lambda parts, t=t: t in parts)

    groups = {
        "FADE↓": token("FADE↓"),
        "USAGE↑": token("USAGE↑"),
        "USAGE↓": token("USAGE↓"),
        "INJ+ confirmed": token("INJ+"),
        "Matchup bottom 4": (frame["MatchupGroup"] == "bottom") & frame["MatchupTop"],
        PROPS_UP_GROUP: has.map(lambda parts: any(t.startswith(usage_r6.PROPS_UP) for t in parts)),
        PROPS_DOWN_GROUP: has.map(lambda parts: any(t.startswith(usage_r6.PROPS_DOWN) for t in parts)),
    }
    r6_masks = {
        name: frame[column].fillna(False).astype(bool)
        for name, column, _direction in r6_group_defs()
        if column in frame.columns
    }
    groups.update(r6_masks)
    flagged = pd.concat(groups.values(), axis=1).any(axis=1) | (has.map(len) > 0)
    baselines = {
        f"{BASELINE_PREFIX}{pos}": (frame["Position"] == pos) & ~flagged for pos in BASELINE_POSITIONS
    }
    return {**groups, **baselines}


def attach_signal_flags(
    scored: pd.DataFrame, season: int, r6_flags: pd.DataFrame | None = None
) -> pd.DataFrame:
    """`scored` with the two flags the CalPts residual step reads (`calibration.FADE_COLUMN` and
    `MATCHUP_COLUMN`): whether FADE↓ was on the player's Edge chips, and whether he was in the bottom-4
    matchup group and his team's top 2 at his position, as the week's own archive said BEFORE his kickoff
    (`evaluation_frame`'s join, the flags the signal table scores). A row with no archive is False. Rows are
    never dropped or reordered."""
    out = scored.copy()
    fade_col, matchup_col = calibration.FADE_COLUMN, calibration.MATCHUP_COLUMN
    out[fade_col] = False
    out[matchup_col] = False
    seasons = pd.to_numeric(out["season"], errors="coerce") if "season" in out.columns else None
    mine = out if seasons is None else out[seasons == season]
    frame = evaluation_frame(mine, season, r6_flags)
    if frame.empty:
        return out
    masks = signal_masks(frame)
    flagged = pd.DataFrame(
        {
            "week": frame["week"].to_numpy(),
            "Id": frame["Id"].to_numpy(),
            fade_col: masks["FADE↓"].to_numpy(),
            matchup_col: masks["Matchup bottom 4"].to_numpy(),
        }
    ).drop_duplicates(["week", "Id"])
    keys = pd.MultiIndex.from_frame(out[["week", "Id"]])
    lookup = flagged.set_index(["week", "Id"])
    for column in (fade_col, matchup_col):
        out[column] = (
            pd.Series(keys.map(lookup[column].to_dict()), index=out.index).fillna(False).astype(bool)
        )
    return out


def signal_report(frame: pd.DataFrame) -> pd.DataFrame:
    """Per signal group: n, mean (actual - ProjPts), mean (actual - CalPts), and the hit rate against each
    (share on the right side of the projection: above it for an "up" signal, below it for a "down" one).
    A group with no rows is listed with n = 0, never dropped, so the reader sees it has not fired.

    After the signals come one UNFLAGGED BASELINE row per position (the pool at that position in no signal
    group at all): its mean residual is what "no signal" looks like, so each signal reads as flagged against
    unflagged. A baseline has no direction, so its hit rates are blank."""
    if frame is None or frame.empty:
        return pd.DataFrame(columns=SIGNAL_COLUMNS)
    masks = signal_masks(frame)
    proj = pd.to_numeric(frame["ProjPts"], errors="coerce")
    cal = pd.to_numeric(frame["CalPts"], errors="coerce")
    actual = pd.to_numeric(frame["DkActual"], errors="coerce")
    rows = []
    baseline_names = [f"{BASELINE_PREFIX}{pos}" for pos in BASELINE_POSITIONS]
    r6_groups = [(name, direction) for name, column, direction in r6_group_defs() if column in frame.columns]
    for name, direction in [*SIGNAL_GROUPS, *r6_groups, *((b, None) for b in baseline_names)]:
        mask = masks[name]
        n = int(mask.sum())
        if n == 0:
            rows.append(
                {
                    "Signal": name,
                    "n": 0,
                    "VsProj": np.nan,
                    "VsCal": np.nan,
                    "HitProj": np.nan,
                    "HitCal": np.nan,
                    "Thin": True,
                }
            )
            continue
        vs_proj = (actual - proj)[mask]
        vs_cal = (actual - cal)[mask]
        sign = 1.0 if direction == "up" else -1.0
        directed = direction is not None
        rows.append(
            {
                "Signal": name,
                "n": n,
                "VsProj": round(float(vs_proj.mean()), 2),
                "VsCal": round(float(vs_cal.dropna().mean()), 2) if vs_cal.notna().any() else np.nan,
                "HitProj": round(float((sign * vs_proj > 0).mean()), 3) if directed else np.nan,
                "HitCal": round(float((sign * vs_cal.dropna() > 0).mean()), 3)
                if directed and vs_cal.notna().any()
                else np.nan,
                "Thin": is_thin(n),
            }
        )
    return pd.DataFrame(rows, columns=SIGNAL_COLUMNS)


# ---------------------------------------------------------------------------------------------
# UM for scored weeks
# ---------------------------------------------------------------------------------------------


def _reference_iso(scored_week: pd.DataFrame) -> str | None:
    """The week's reference moment as the depth chart's stamp (None when the rows carry none)."""
    ref = (
        scored_week["RefSnapshot"].dropna()
        if "RefSnapshot" in scored_week.columns
        else pd.Series(dtype=object)
    )
    if ref.empty:
        return None
    when = datetime.strptime(str(ref.iloc[0]), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    return signals_data.iso_of(when)


def attach_um(
    scored_week: pd.DataFrame,
    data: signals.SeasonData,
    *,
    season: int,
    week: int,
    games: pd.DataFrame | None = None,
    history=None,  # noqa: ANN001 - dfs.model.history.History
    artifacts=None,  # noqa: ANN001 - dfs.model.artifacts.Artifacts
) -> pd.DataFrame:
    """`scored_week` with `UmPts` filled in: the UM model's mean for each player, from games before `week`
    only. The gsis id is attached with the project's one join when the row has none."""
    identity = signals.identity_for(data, _reference_iso(scored_week))
    frame, _ = signals.attach_gsis(
        scored_week.assign(GsisId=scored_week["GsisId"].replace("", np.nan)), identity
    )
    um = probabilities.um_projections(
        frame, season=season, week=week, games=games, history=history, artifacts=artifacts
    )
    out = scored_week.copy()
    out["UmPts"] = um.reindex(out.index).to_numpy()
    return out


# ---------------------------------------------------------------------------------------------
# Reliability of the probability columns
# ---------------------------------------------------------------------------------------------

RELIABILITY_BINS = 10
RELIABILITY_FLAG_POINTS = 8.0
RELIABILITY_MIN_N = 30
RELIABILITY_MEASURES = [
    ("Hit3x%", "Hit 3x", probabilities.HIT_MULTIPLE, "at_least"),
    ("Boom%", "Boom 4x", probabilities.BOOM_MULTIPLE, "at_least"),
    ("Bust%", "Bust under 2x", probabilities.BUST_MULTIPLE, "below"),
]
RELIABILITY_COLUMNS = ["Measure", "Decile", "n", "Predicted", "Realized", "Gap", "Flag", "Thin"]


def reliability_report(frame: pd.DataFrame) -> pd.DataFrame:
    """Predicted decile against realized, for each probability column: players with a value are ranked by
    it and cut into ten equal-count bins; per bin the mean predicted probability, the realized share (did
    the actual reach 3x / 4x salary per $1,000, or fall under 2x) and the gap in points. `Flag` is "off"
    when the gap exceeds `RELIABILITY_FLAG_POINTS` with n >= `RELIABILITY_MIN_N` (reported, never
    adjusted); with few weeks the bins are thin and n is shown."""
    if frame is None or frame.empty:
        return pd.DataFrame(columns=RELIABILITY_COLUMNS)
    actual = pd.to_numeric(frame["DkActual"], errors="coerce")
    per_thousand = pd.to_numeric(frame["Salary"], errors="coerce") / 1000.0
    rows = []
    for column, label, multiple, kind in RELIABILITY_MEASURES:
        if column not in frame.columns:
            continue
        predicted = pd.to_numeric(frame[column], errors="coerce")
        ok = predicted.notna() & actual.notna() & (per_thousand > 0)
        if ok.sum() < RELIABILITY_BINS:
            continue
        threshold = multiple * per_thousand[ok]
        happened = (actual[ok] >= threshold) if kind == "at_least" else (actual[ok] < threshold)
        bins = pd.qcut(predicted[ok].rank(method="first"), RELIABILITY_BINS, labels=False)
        for decile in range(RELIABILITY_BINS):
            mask = bins == decile
            n = int(mask.sum())
            if n == 0:
                continue
            mean_pred = float(predicted[ok][mask].mean())
            realized = 100.0 * float(happened[mask].mean())
            gap = realized - mean_pred
            rows.append(
                {
                    "Measure": label,
                    "Decile": decile + 1,
                    "n": n,
                    "Predicted": round(mean_pred, 1),
                    "Realized": round(realized, 1),
                    "Gap": round(gap, 1),
                    "Flag": "off" if abs(gap) > RELIABILITY_FLAG_POINTS and n >= RELIABILITY_MIN_N else "",
                    "Thin": is_thin(n),
                }
            )
    return pd.DataFrame(rows, columns=RELIABILITY_COLUMNS)


# ---------------------------------------------------------------------------------------------
# Opportunity per dollar (shadow; `opportunity.py`)
# ---------------------------------------------------------------------------------------------

OPP_GAP_FLAG = 1.0  # PriceGap at or above +1.0 SD (or at or below -1.0) is a flagged player-game
OPP_TOP_SHARE = 1 / 3  # "top third" within the week's position
OPP_MIN_GROUP = 6  # players with a value in a week-position before "top third" means anything
SALARY_FIT_MIN_ROWS = 30  # earlier player-games at a position before a salary-expected line is fitted
OPPORTUNITY_REPORT_COLUMNS = [
    "Signal",
    "n",
    "VsProj",
    "VsCal",
    "VsSal",
    "SE",
    "Z",
    "HitCal",
    "Weeks",
    "WeeksUp",
    "FirstWeek",
    "LastWeek",
    "Thin",
]
PRICE_GAP_RECORD_GROUP = f"PriceGap +{OPP_GAP_FLAG:g} or more"  # the group the Edge Finder quotes
OPPORTUNITY_GROUPS = [
    # (name, feature column, positions, direction): thresholds fixed here before any score was read
    (f"PriceGap +{OPP_GAP_FLAG:g} or more", "PriceGap", None, "up"),
    (f"PriceGap -{OPP_GAP_FLAG:g} or less", "PriceGap", None, "down"),
    ("xFP/$ top third of position", "xFP/$", ("QB", "RB", "WR", "TE"), "up"),
    ("TPRR~ top third (RB/WR/TE)", "TPRR~", ("RB", "WR", "TE"), "up"),
    ("Tgt/$ top third (RB/WR/TE)", "Tgt/$", ("RB", "WR", "TE"), "up"),
    ("HVT/$ top third (RB)", "HVT/$", ("RB",), "up"),
    ("xFP Rec% top third (RB)", "xFP Rec%", ("RB",), "up"),  # the pass-game backs
]
OPPORTUNITY_BASELINE = "Everyone with a PriceGap"


def attach_opportunity(frame: pd.DataFrame, games: pd.DataFrame | None, season: int) -> pd.DataFrame:
    """The evaluation frame with `opportunity.FEATURE_COLUMNS` as the sheet would have shown them for each
    row's week: built from games before that week only (`opportunity.attach_features`). The salary and
    position are the ones the week's own snapshot carried; nothing from the week itself reaches a feature."""
    from dfs import opportunity

    if frame is None or frame.empty or games is None or games.empty:
        return frame
    out = frame.reset_index(drop=True)
    parts = []
    for week in sorted(int(w) for w in out["week"].unique()):
        rows = out[out["week"] == week]
        pool = (
            rows["RosterablePool"] if "RosterablePool" in rows.columns else pd.Series(True, index=rows.index)
        )
        keyed = rows.assign(GsisId=rows["GsisId"].replace("", np.nan), RosterablePool=pool.astype(bool))
        parts.append(opportunity.attach_features(keyed, games, season, week))
    features = pd.concat(parts).reindex(out.index)
    return pd.concat([out.drop(columns=[c for c in features.columns if c in out.columns]), features], axis=1)


def salary_expected(frame: pd.DataFrame) -> pd.Series:
    """What a player at this salary and position scored on average in the weeks BEFORE his row's week: a
    straight-line fit of actual DK points on salary per position (rosterable rows only). NaN when fewer than
    `SALARY_FIT_MIN_ROWS` earlier player-games exist (week 1, a thin position)."""
    out = pd.Series(np.nan, index=frame.index, dtype=float)
    actual = pd.to_numeric(frame["DkActual"], errors="coerce")
    salary = pd.to_numeric(frame["Salary"], errors="coerce") / 1000.0
    for position in BASELINE_POSITIONS:
        at = (frame["Position"] == position) & actual.notna() & salary.notna()
        for week in sorted(int(w) for w in frame.loc[at, "week"].unique()):
            history = at & (frame["week"] < week)
            if history.sum() < SALARY_FIT_MIN_ROWS:
                continue
            slope, intercept = np.polyfit(salary[history], actual[history], 1)
            now = at & (frame["week"] == week)
            out[now] = slope * salary[now] + intercept
    return out


def opportunity_masks(frame: pd.DataFrame) -> dict[str, tuple[pd.Series, str]]:
    """`name -> (mask, direction)` for each `OPPORTUNITY_GROUPS` row present in `frame`, then the baseline."""
    masks: dict[str, tuple[pd.Series, str]] = {}
    for name, column, positions, direction in OPPORTUNITY_GROUPS:
        if column not in frame.columns:
            continue
        values = pd.to_numeric(frame[column], errors="coerce")
        in_scope = values.notna() & (frame["Position"].isin(positions) if positions else True)
        if column == "PriceGap":
            masks[name] = (
                (in_scope & (values >= OPP_GAP_FLAG))
                if direction == "up"
                else (in_scope & (values <= -OPP_GAP_FLAG)),
                direction,
            )
            continue
        keys = [frame["week"], frame["Position"]]
        scoped = values.where(in_scope)
        size = scoped.groupby(keys).transform("count")
        pct = scoped.groupby(keys).rank(pct=True, method="first")
        masks[name] = (in_scope & (size >= OPP_MIN_GROUP) & (pct > 1 - OPP_TOP_SHARE), direction)
    if "PriceGap" in frame.columns:
        masks[OPPORTUNITY_BASELINE] = (pd.to_numeric(frame["PriceGap"], errors="coerce").notna(), "")
    return masks


def opportunity_report(frame: pd.DataFrame) -> pd.DataFrame:
    """The opportunity-per-dollar signals scored like the others: per group, n, mean (actual - ProjPts), mean
    (actual - CalPts), mean (actual - salary-expected), the standard error of the CalPts mean and its z
    (positive = the signal pointed the right way), the hit rate against CalPts, and the weeks it fired in
    and how many of those it beat CalPts in. Every feature is built from earlier games only, so every row is
    out of sample; the standard error treats player-games as independent (a player reappears week to week), so
    read it as generous. A group that never fired is listed with n = 0."""
    if frame is None or frame.empty or "week" not in frame.columns:
        return pd.DataFrame(columns=OPPORTUNITY_REPORT_COLUMNS)
    proj = pd.to_numeric(frame["ProjPts"], errors="coerce")
    cal = pd.to_numeric(frame.get("CalPts"), errors="coerce")
    actual = pd.to_numeric(frame["DkActual"], errors="coerce")
    expected = salary_expected(frame)
    rows = []
    for name, (mask, direction) in opportunity_masks(frame).items():
        sign = {"up": 1.0, "down": -1.0}.get(direction, 1.0)
        n = int(mask.sum())
        vs_cal = (actual - cal)[mask].dropna()
        if n == 0 or vs_cal.empty:
            rows.append(
                {
                    "Signal": name,
                    "n": n,
                    **dict.fromkeys(OPPORTUNITY_REPORT_COLUMNS[2:-1], np.nan),
                    "Thin": True,
                }
            )
            continue
        vs_sal = (actual - expected)[mask].dropna()
        se = float(vs_cal.std(ddof=1) / np.sqrt(len(vs_cal))) if len(vs_cal) > 1 else np.nan
        by_week = (actual - cal)[mask].groupby(frame["week"][mask]).mean().dropna()
        rows.append(
            {
                "Signal": name,
                "n": n,
                "VsProj": round(float((actual - proj)[mask].mean()), 2),
                "VsCal": round(float(vs_cal.mean()), 2),
                "VsSal": round(float(vs_sal.mean()), 2) if len(vs_sal) else np.nan,
                "SE": round(se, 2) if not np.isnan(se) else np.nan,
                "Z": round(sign * float(vs_cal.mean()) / se, 2) if se and not np.isnan(se) else np.nan,
                "HitCal": round(float((sign * vs_cal > 0).mean()), 3) if direction else np.nan,
                "Weeks": int(len(by_week)),
                "WeeksUp": int((sign * by_week > 0).sum()) if direction else np.nan,
                "FirstWeek": int(by_week.index.min()),
                "LastWeek": int(by_week.index.max()),
                "Thin": is_thin(n),
            }
        )
    return pd.DataFrame(rows, columns=OPPORTUNITY_REPORT_COLUMNS)


def price_gap_record_line(table: pd.DataFrame | None) -> str:
    """One line for the top of the Edge Finder's PRICE GAP block, from the saved opportunity report: how the
    flagged group ran against CalPts, so the block reads as information and not an edge. Empty when the report
    has not been saved or the group never fired. "Not proven" unless it beat CalPts by 2+ SE."""
    if table is None or table.empty or "Signal" not in table.columns:
        return ""
    row = table[table["Signal"] == PRICE_GAP_RECORD_GROUP]
    if row.empty or not int(row.iloc[0]["n"]) or pd.isna(row.iloc[0]["VsCal"]):
        return ""
    r = row.iloc[0]
    z = r["Z"]
    verdict = "Beat CalPts so far" if pd.notna(z) and z >= 2 else "Not proven"
    first, last = r.get("FirstWeek"), r.get("LastWeek")
    weeks = f"Week {int(first)}" if first == last else f"Weeks {int(first)}-{int(last)}"
    ran = f"{float(r['VsCal']):+.2f}".replace("-", "\u2212")
    return f"{verdict}: PriceGap \u2265 +{OPP_GAP_FLAG:g} ran {ran} vs CalPts, {weeks}, n {int(r['n'])}"
