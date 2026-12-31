"""Data source registry.

Replaces the old hardcoded scraper lists (utils/config.py's
get_scraper_configs()/get_update_scrapers()), which meant adding a source
touched six different places across the codebase (see the rebuild plan's
"Sources are a registry, not six hardcoded lists"). Adding a source here
means adding one entry to SOURCES.
"""

from __future__ import annotations

from dfs.sources.base import Source
from dfs.sources.dk_salaries import DkSalariesSource
from dfs.sources.edge import EdgeSource
from dfs.sources.espn_projections import EspnProjectionsSource
from dfs.sources.fantasypros_projections import FantasyProsProjectionsSource
from dfs.sources.ffopportunity import FfopportunitySource
from dfs.sources.nflverse_depth import NflverseDepthSource
from dfs.sources.nflverse_games import NflverseGamesSource
from dfs.sources.nflverse_injuries import NflverseInjuriesSource
from dfs.sources.nflverse_pbp import NflversePbpSource
from dfs.sources.nflverse_snaps import NflverseSnapsSource
from dfs.sources.nflverse_usage import NflverseUsageSource
from dfs.sources.odds_props import OddsPropsSource
from dfs.sources.player_log import PlayerLogSource
from dfs.sources.rotowire_odds import RotowireOddsSource
from dfs.sources.sleeper_projections import SleeperProjectionsSource
from dfs.sources.tffb_gps import TffbGpsSource
from dfs.sources.tffb_projections import TffbProjectionsSource
from dfs.sources.tffb_sos import TffbSosSource
from dfs.sources.usage_weeks import TeamWeeksSource, UsageWeeksSource
from dfs.sources.weather import WeatherSource

# Order matters: run_sync iterates SOURCES in this insertion order.
# "weather" reads the GamesRaw CSV "nflverse_games" just saved, and "edge"
# reads the CSVs "projections"/"draftkings"/"sleeper" just saved -- all
# three must run after their inputs. The five "sos_*" sources write
# straight to their own hand-pasted-turned-synced tabs (SoSQB/RB/Wr/TE/
# Def) and feed nothing else in this list -- `edge`/`OppPosRank` still
# reach them the same way they always have, a live sheet formula (VLOOKUP
# chain) reading real data now instead of a blank paste.
#
# (2026-10-04: "projections" -- TFFB's own -- IS in LIVE_SYNC_SOURCES now; see the note beside it in cli.py.)
#
# Part C, C3/C4: "sleeper"/"fantasypros" are deliberately NOT in cli.py's
# LIVE_SYNC_SOURCES -- a full `dfs sync` includes them, `dfs sync --live`
# doesn't, which is each one's own "make it skippable" instruction
# satisfied with no new flag (FantasyPros' own ~25s Crawl-delay makes this
# doubly important for it). "snaps" (C6) is the same -- a snap-count
# release only changes once a week's games are actually played, not
# worth re-fetching on every fast live-sync pass. "pbp" (C7) gets the same
# treatment for the same reason, plus its own: it fetches two full-season
# parquet files (~20-40MB combined, verified live 2026-09-25) every run,
# real bandwidth/time `dfs sync --live`'s whole "fast pass" purpose
# shouldn't pay for on every quick re-sync. "tffb_gps" (GPS, 2026-09-26)
# gets the same treatment for the same reason -- "usage" (2026-10-02: Tgt%/WOPR/Rush%/RZ/HVT, one
# stats_player parquet plus the current-season pbp) changes only when a week's games are played,
# so a fast live-sync pass has nothing to gain from it either. Kyle Borg's Pace of Play
# article only changes once a week (published Wednesday), so a fast
# live-sync pass has nothing new to gain from re-fetching it.
#
# Edge Finder (2026-10-07): "ffopportunity" (xFP, weekly) follows the same rule as "usage" and is left
# out of `--live`. "nflverse_injuries" and "nflverse_depth" change DAILY and matter most close to kickoff
# (a beneficiary appears when an out is designated), so both are in LIVE_SYNC_SOURCES (cli.py). All
# three feed `signals.py` only (no sheet tab) and fail soft: an unavailable file gives an empty frame.
SOURCES: dict[str, Source] = {
    "nfl_odds": RotowireOddsSource(),
    "draftkings": DkSalariesSource(),
    "projections": TffbProjectionsSource(),
    "sleeper": SleeperProjectionsSource(),
    "espn": EspnProjectionsSource(),
    "odds_props": OddsPropsSource(),
    "snaps": NflverseSnapsSource(),
    "pbp": NflversePbpSource(),
    "usage": NflverseUsageSource(),
    # Each player's last five games (EdgeRaw's L5 columns, the page's drawer); reads `usage`'s stats snapshot.
    "player_log": PlayerLogSource(),
    # The Week page's usage view (Plan O item 6): every game per player and per team; no sheet tab.
    "usage_weeks": UsageWeeksSource(),
    "team_weeks": TeamWeeksSource(),
    "ffopportunity": FfopportunitySource(),
    "nflverse_injuries": NflverseInjuriesSource(),
    "nflverse_depth": NflverseDepthSource(),
    "tffb_gps": TffbGpsSource(),
    "sos_qb": TffbSosSource("QB"),
    "sos_rb": TffbSosSource("RB"),
    "sos_wr": TffbSosSource("WR"),
    "sos_te": TffbSosSource("TE"),
    "sos_dst": TffbSosSource("DST"),
    "nflverse_games": NflverseGamesSource(),
    "weather": WeatherSource(),
    # About 40 s of crawl delay, fetched on its own lane from the start (`Source.lane`); only "edge" reads it,
    # so its turn comes last and nothing waits behind it.
    "fantasypros": FantasyProsProjectionsSource(),
    "edge": EdgeSource(),
}


def get_source(name: str) -> Source:
    try:
        return SOURCES[name]
    except KeyError:
        raise KeyError(f"Unknown source {name!r}. Known sources: {', '.join(sorted(SOURCES))}") from None
