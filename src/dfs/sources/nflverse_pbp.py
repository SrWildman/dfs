"""nflverse's free, unauthenticated play-by-play release -- Part C, C7.

Reads two full-season parquet files every sync (the current season, plus
the prior season for the early-week blend -- see `team_metrics.
PBP_PRIOR_WEIGHT_GAMES`) and reduces them to one small per-team table
(Pace/PROE/Expl%). All the real math -- the neutral-script filter, the
three metrics, the blend -- lives in `team_metrics.py`, pure and
offline-testable; this module is the thin, untested fetch-and-assemble
wrapper `derived.py`'s own docstring says every source should be.

Release-asset URLs only, per PROMPT_PART_C.md's own warning:
`github.com/<org>/<repo>/raw/...` 403s in some environments, confirmed
against this exact pattern (`sources/nflverse_games.py`/`nflverse_snaps.py`
already use the same release-asset host for their own files). Verified
live (2026-09-25): the current (2026) file, three weeks into the season,
is 2.5MB; the completed 2025 season is 19MB. The current one is fetched
fresh on every sync; **the completed one is kept** once it has come down
whole (`_prior_pbp`, 2026-12-10): it never changes, and a slow or cut-off
download of it used to drop Pace/PROE/Expl% to one season for that sync.
Only a file that holds the whole season (`complete_season`) is ever kept
-- see `sources/__init__.py`'s own note on why "pbp" is excluded
from `cli.py`'s `LIVE_SYNC_SOURCES` the same way sleeper/fantasypros/snaps
already are.

What's actually saved under `data/raw/pbp/`/`data/current/pbp.csv` (C8) is
this module's OWN already-computed per-team output (Team/Pace/PROE/Expl%),
not the raw multi-thousand-row play-by-play itself -- the same "a source's
snapshot is the shape the rest of the pipeline consumes" convention every
other Part C source already follows (Sleeper/FantasyPros save their own
already-DK-scored rows, not the source API's raw JSON/HTML). Flagged
explicitly since C7's own text just says "snapshot it": the raw pbp
parquet itself is nflverse's own permanent public archive, not data that
disappears after this week the way a weekly projection does, so there's
no "can't be re-fetched later" reason to duplicate tens of megabytes of it
into this repo's own `data/raw/` on every sync the way there is for
Sleeper/FantasyPros.
"""

from __future__ import annotations

import io
import os
from pathlib import Path

import httpx
import pandas as pd

from dfs.log import get_logger
from dfs.paths import DATA_DIR
from dfs.sources.base import Source, SyncContext
from dfs.sources.nflverse_games import NFLVERSE_TO_DK_TEAM
from dfs.team_metrics import (
    EPA_DECIMALS,
    PBP_PRIOR_WEIGHT_GAMES,
    blend_with_prior,
    defense_epa_pass,
    defense_epa_rush,
    defense_success_pct,
    offense_epa_pass,
    offense_epa_per_play,
    offense_epa_rush,
    team_explosive_pct,
    team_games_played,
    team_pace,
    team_proe,
)

log = get_logger("sources.nflverse_pbp")

PBP_URL_TEMPLATE = (
    "https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{season}.parquet"
)

# A completed season's file, kept (gitignored, like the model's own history files).
CACHE_DIR = DATA_DIR / "model_cache"
REG_GAMES, REG_WEEKS, TEAMS, POST_GAMES = 271, 18, 32, 13  # 272, less one a season may lose (2022)

# Round 5 item 9 appended the four defensive/matchup columns; the usage work (2026-10-02)
# appended `OffEPA/Pass`/`OffEPA/Rush` so Slate Grid's TEAMS section can show an offence's
# own pass/rush efficiency beside the opponent's.
TEAM_METRIC_COLUMNS = [
    "Team",
    "Pace",
    "PROE",
    "Expl%",
    "DefEPA/Pass",
    "DefEPA/Rush",
    "DefSucc%",
    "OffEPA/Play",
    "OffEPA/Pass",
    "OffEPA/Rush",
]


class NflversePbpFetchError(Exception):
    pass


def _parse_pbp(content: bytes, season: int) -> pd.DataFrame:
    try:
        return pd.read_parquet(io.BytesIO(content))
    except Exception as e:  # pyarrow raises its own exception types, not one common base
        raise NflversePbpFetchError(f"Could not parse season {season} play-by-play parquet: {e}") from e


def _download_pbp(season: int) -> bytes:
    url = PBP_URL_TEMPLATE.format(season=season)
    try:
        resp = httpx.get(url, timeout=90, follow_redirects=True)
        resp.raise_for_status()
    except httpx.HTTPError as e:
        raise NflversePbpFetchError(
            f"Request to nflverse for season {season} play-by-play failed: {e}"
        ) from e
    return resp.content


def _fetch_pbp(season: int) -> pd.DataFrame:
    return _parse_pbp(_download_pbp(season), season)


def complete_season(pbp: pd.DataFrame) -> bool:
    """The file holds a whole, finished season: every team, all 18 weeks, every regular-season game and the
    playoffs through the Super Bowl. Anything else is not kept."""
    if not {"season_type", "week", "game_id", "home_team"} <= set(pbp.columns):
        return False
    reg, post = pbp[pbp["season_type"] == "REG"], pbp[pbp["season_type"] == "POST"]
    return (
        reg["game_id"].nunique() >= REG_GAMES
        and set(range(1, REG_WEEKS + 1)) <= {int(w) for w in reg["week"].dropna().unique()}
        and reg["home_team"].nunique() == TEAMS
        and post["game_id"].nunique() >= POST_GAMES
    )


def prior_path(season: int) -> Path:
    return CACHE_DIR / f"play_by_play_{season}.parquet"


def _prior_pbp(season: int) -> pd.DataFrame:
    """A finished season's play-by-play: the kept copy when there is a whole one, else downloaded, and kept
    if it is whole. A copy that does not read or is not whole is ignored and replaced."""
    path = prior_path(season)
    try:
        kept = _parse_pbp(path.read_bytes(), season) if path.exists() else None
    except (OSError, NflversePbpFetchError) as e:
        log.warning("the kept %s play-by-play does not read (%s): downloading it again", season, e)
        kept = None
    if kept is not None and complete_season(kept):
        return kept
    content = _download_pbp(season)
    frame = _parse_pbp(content, season)
    if complete_season(frame):
        part = path.with_suffix(f".{os.getpid()}.part")
        try:  # whole or not at all: written beside it, then renamed over it
            path.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(content)
            os.replace(part, path)
        except OSError as e:
            part.unlink(missing_ok=True)
            log.warning("could not keep the %s play-by-play: %s", season, e)
    else:
        log.warning("the %s play-by-play is not a whole season yet: used, not kept", season)
    return frame


def build_team_metrics(current_pbp: pd.DataFrame, prior_pbp: pd.DataFrame | None) -> pd.DataFrame:
    """Per-team Pace/PROE/Expl% from `current_pbp`, blended with
    `prior_pbp`'s own full-season value (or current-season alone if
    `prior_pbp` is unavailable -- fail soft, same as every other optional
    Part C input), remapped from nflverse's own team codes to
    DraftKings' via the single confirmed drift `nflverse_games.py` already
    found (`{"LA": "LAR"}`) -- imported from there rather than
    re-verified, since it's the same underlying fact about the same
    upstream data, not a second independent finding."""
    games_played = team_games_played(current_pbp)

    # (column, function, decimals): offensive Pace/PROE/Expl% (Part C, C7) plus
    # Round 5 item 9's defensive matchup metrics. Every one is blended with
    # last season's full-season value the same way (`blend_with_prior`,
    # `PBP_PRIOR_WEIGHT_GAMES`).
    metrics = [
        ("Pace", team_pace, 2),
        ("PROE", team_proe, 2),
        ("Expl%", team_explosive_pct, 2),
        ("DefEPA/Pass", defense_epa_pass, EPA_DECIMALS),
        ("DefEPA/Rush", defense_epa_rush, EPA_DECIMALS),
        ("DefSucc%", defense_success_pct, 2),
        ("OffEPA/Play", offense_epa_per_play, EPA_DECIMALS),
        ("OffEPA/Pass", offense_epa_pass, EPA_DECIMALS),
        ("OffEPA/Rush", offense_epa_rush, EPA_DECIMALS),
    ]
    columns: dict[str, pd.Series] = {}
    for column, fn, decimals in metrics:
        current = fn(current_pbp)
        if prior_pbp is not None:
            columns[column] = blend_with_prior(
                current, fn(prior_pbp), games_played, PBP_PRIOR_WEIGHT_GAMES, decimals=decimals
            )
        else:
            columns[column] = current

    frame = pd.DataFrame(columns)
    frame.index.name = "Team"
    frame = frame.reset_index()
    frame["Team"] = frame["Team"].replace(NFLVERSE_TO_DK_TEAM)
    return frame[TEAM_METRIC_COLUMNS]


class NflversePbpSource(Source):
    name = "pbp"
    # Hidden `TeamMetricsRaw` (one row per team): Slate Grid's TEAMS section reads team-level
    # values straight from it. The same numbers still reach EdgeRaw per player (Pace/PROE/
    # Expl%/OppEPA via `derived`), which is what the player tabs read.
    uploads_to_sheet = True

    def fetch(self, ctx: SyncContext) -> pd.DataFrame:
        log.info("fetching nflverse play-by-play for season %s", ctx.season)
        current_pbp = _fetch_pbp(ctx.season)
        try:
            prior_pbp = _prior_pbp(ctx.season - 1)
        except NflversePbpFetchError as e:
            log.warning(
                "prior-season play-by-play unavailable (%s) -- Pace/PROE/Expl%% blend with the "
                "current season alone this run",
                e,
            )
            prior_pbp = None
        return build_team_metrics(current_pbp, prior_pbp)
