"""Typed config, loaded from config.toml.

Replaces utils/config.py + config.json. The old config.json was ~70% dead:
file_management, advanced, workflows, and google_sheets.update_behavior had
zero readers anywhere in the codebase, and scrapers.nfl_odds used key names
(base_url, min_week, max_week) that the code never actually looked up (it
read its own hardcoded SCRAPER_SETTINGS instead) -- the two had silently
drifted apart. Pydantic's `extra="forbid"` here means a typo'd or dead key
is a load-time error instead of a silent no-op, and a missing required key
is a clear validation error instead of a KeyError three calls deep.
"""

from __future__ import annotations

import sys
import tomllib
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from dfs.paths import CONFIG_EXAMPLE_FILE, CONFIG_FILE


class ConfigError(Exception):
    """Raised for any problem loading or validating config.toml."""


class GoogleSheetsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sheet_id: str
    credentials_file: str
    tab_mappings: dict[str, str]

    # Set automatically by `dfs week new` when it rewrites sheet_id above --
    # the sheet that was current *before* that rewrite, so bankroll carryover
    # and any other "diff against last week" logic doesn't need the user to
    # paste last week's URL a second time. Not meant to be hand-edited.
    previous_sheet_id: str | None = None


class NflOddsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_week: int | None = None
    default_season: int | None = None


class LineupsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The tab where you pair finished lineups to DK contest entries (DK's
    # own "bulk edit entries" layout: Entry ID, Contest Name, Contest ID,
    # Entry Fee, then the 9 roster slot columns). dfs export reads this
    # tab as-is -- pairing lineups to entries stays a manual step in the
    # sheet, per your workflow.
    upload_tab: str = "DK Upload"
    salary_cap: int = 50000

    # Tabs `dfs lineups clear` resets at the start of a new week -- typed
    # values (names/picks), not formulas, so they don't reset on their own
    # when the sheet is duplicated from the template. See weekly_reset.py.
    builder_tab: str = "Lineups"
    player_pool_tab: str = "Player Pool"


class EntryTableConfig(BaseModel):
    """One append-only entry ledger inside the bankroll tab: a header row,
    a fixed range of data rows with pre-built per-row formulas already in
    place (e.g. "% Paid"/"Place %"), and a spare column for our dedupe key.
    Row numbers are sheet-specific -- set these to match your own tab."""

    model_config = ConfigDict(extra="forbid")

    header_row: int
    first_row: int
    last_row: int
    entry_key_column: str = "L"


class BankrollConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tab: str = "Bankroll"
    cash: EntryTableConfig | None = None
    gpp: EntryTableConfig | None = None
    # Round 5, item 7: the hand-entered Betting ledger, above Cash on the
    # tab (see sheet_bankroll_view.py's module docstring for why). Reuses
    # EntryTableConfig for its header/first/last row shape even though
    # there's no CSV sync or dedupe key for hand-typed bets --
    # `entry_key_column` is simply unused for this bucket.
    bets: EntryTableConfig | None = None
    # Plan D item 2 (Sam, 2026-11-03: "own category, but it's the same total bankroll"): DK entries in any
    # sport but NFL (MLB, NHL, UFC, CFB, ...) go to their own "Other Sports Entry" ledger, so Cash and GPP
    # are NFL-only. Leave it out and it sits right under the GPP ledger (`other_table`).
    other: EntryTableConfig | None = None

    def other_table(self) -> EntryTableConfig | None:
        """The Other Sports ledger: `[bankroll.other]` when set, else derived from the GPP ledger (header one
        blank row below GPP's last row, `OTHER_LEDGER_ROWS` data rows, the same dedupe-key column)."""
        if self.other is not None:
            return self.other
        if self.gpp is None:
            return None
        header = self.gpp.last_row + 2
        return EntryTableConfig(
            header_row=header,
            first_row=header + 1,
            last_row=header + OTHER_LEDGER_ROWS,
            entry_key_column=self.gpp.entry_key_column,
        )


OTHER_LEDGER_ROWS = 20


class ResultsConfig(BaseModel):
    """The season-level Results log: a header row plus a fixed range of
    data rows with two formula columns already built into every row
    (`Cash Results`, `H2H %` -- columns D and G, see
    `week.RESULTS_VALUE_COLUMN_RANGES`). Unlike Bankroll's per-week
    entries, this tab isn't reset by a new weekly sheet copy at all --
    `dfs week new` copies its typed-value columns from the outgoing sheet
    to the new one so the season log keeps accumulating across copies
    instead of resetting to empty every week."""

    model_config = ConfigDict(extra="forbid")

    tab: str = "Results"
    header_row: int = 1
    first_row: int = 2
    last_row: int = 20


class SeasonConfig(BaseModel):
    """Round 5, item 7d: the season-level Betting/Cash/GPP net rollup --
    one pre-built row per NFL week (1-`nfl_calendar.MAX_WEEK`), found by
    matching column A against the week number, same convention as
    `ResultsConfig`/`results_autofill.py`. Also not reset by a new weekly
    sheet copy -- see `sheet_season_view.py`'s module docstring for the
    full column layout."""

    model_config = ConfigDict(extra="forbid")

    tab: str = "Season"
    header_row: int = 1
    first_row: int = 2
    last_row: int = 19


# The GPP target the simulator's P(GPP) column uses until config.toml says otherwise. A tournament-winning
# neighbourhood for a small field, not advice: Sam sets his own with `[sim] gpp_target`.
SIM_GPP_TARGET_DEFAULT = 190.0


# Where each contest line sits relative to that contest's FIELD MEAN (the mean entry score, which is exactly
# the ownership-weighted sum of the players' points), measured on Sam's 20 real standings files (Weeks 2, 4
# and 5, 2026); see docs/SIM.md "Relative lines". Points above the field mean.
SIM_DOUBLE_UP_OFFSET = 0.6  # the double-up cash line (7 contests, sd 4.9)
SIM_GPP_CASH_OFFSET = 17.9  # a GPP's min-cash line, 21-26% paid (13 contests, sd 1.9)
SIM_GPP_TOP10_OFFSET = 31.9  # the GPP top-10% line (9 contests, sd 1.2)
SIM_GPP_TOP1_OFFSET = 63.2  # the GPP top-1% line, fields of 700+ (9 contests, sd 5.7)
SIM_OWN_COVERAGE = 0.95  # the simulated field players hold at least this share of the total ownership


class SimLinesConfig(BaseModel):
    """`[sim.lines]`: the lines the lineup simulator scores against, as offsets from the field mean.

    Cash % is P(lineup >= field mean + `double_up_offset`) and Top 1% is P(lineup >= field mean +
    `gpp_top1_offset`); the other two offsets are the measured min-cash and top-10% lines, kept here for
    reference (the simulator does not report them yet). Before ownership publishes (Own% is blank) there is no
    field to measure against, and the simulator falls back to FIXED lines: `fallback_cash_line` /
    `fallback_top1_line`, which left unset mean the old fixed numbers (the season median of the Cash Lines Sam
    typed on Results, and `[sim] gpp_target`).

    `cash_own_field` builds the double-up field from `CashOwn` where it is published (see its comment below).

    `double_up_own_curve` / `gpp_own_curve` map PROJECTED Own% to the Own% a contest type is expected to have:
    a list of `[projected, expected]` points (fractions), piecewise-linear, anchored at (0, 0) and (1, 1);
    empty (the default) is the identity. Double-ups are chalkier than the large-field projection (players
    projected over 15% were owned about 39% in Sam's files), so the local session fits that curve."""

    model_config = ConfigDict(extra="forbid")

    double_up_offset: float = SIM_DOUBLE_UP_OFFSET
    gpp_cash_offset: float = SIM_GPP_CASH_OFFSET
    gpp_top10_offset: float = SIM_GPP_TOP10_OFFSET
    gpp_top1_offset: float = SIM_GPP_TOP1_OFFSET
    fallback_cash_line: float | None = None
    fallback_top1_line: float | None = None
    double_up_own_curve: list[tuple[float, float]] = []
    gpp_own_curve: list[tuple[float, float]] = []
    own_coverage: float = Field(SIM_OWN_COVERAGE, gt=0.0, le=1.0)
    # The SHOWN cash chance (the Default cash lineup's band, and Lineups' Cash %) against field average + the
    # offset measured on his real double-ups (`data/model_cache/du_line.json`, refitted at every `dfs week
    # close`; docs/SIM.md "The double-up cash line"), instead of + `double_up_offset`. Display only: late swap
    # keeps today's line, and no Cash % ranks a cash build any more (blueprint Phase A). Default on.
    calibrated_cash_offset: bool = True
    # The double-up field (Cash %, the cash line, the cash duplicate estimate, the chalk warning) is built
    # from `CashOwn`, our double-up ownership model (`field_own`), wherever it is published; `Own%` (TFFB's
    # projected ownership) stands in where it is blank and always on a small slate. Off: TFFB's `Own%` as it
    # was before CashOwn went live. GPP numbers are not affected either way.
    cash_own_field: bool = True

    @field_validator("double_up_own_curve", "gpp_own_curve")
    @classmethod
    def _curve_is_monotone(cls, curve: list[tuple[float, float]]) -> list[tuple[float, float]]:
        points = sorted(curve)
        if any(not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0) for x, y in points):
            raise ValueError("ownership curve points are fractions between 0 and 1")
        if any(b[0] <= a[0] for a, b in zip(points, points[1:], strict=False)):
            raise ValueError("ownership curve: the projected values must be strictly increasing")
        if any(b[1] < a[1] for a, b in zip(points, points[1:], strict=False)):
            raise ValueError("ownership curve: the expected values must not decrease")
        return curve


class SimConfig(BaseModel):
    """`[sim]`: the lineup simulator's settings. `gpp_target` is the FIXED top-end line (the old `190+ %`;
    used with `--fixed-lines` and as the fallback before ownership publishes). The fixed cash line is NOT
    here: it is Sam's typed `Cash Line` in Results (the median of every typed week this season), read from
    the sheet each time. The lines that move with the slate are `[sim.lines]`."""

    model_config = ConfigDict(extra="forbid")

    gpp_target: float = SIM_GPP_TARGET_DEFAULT
    lines: SimLinesConfig = SimLinesConfig()


PROJECTION_CHOICES = ("CalPts", "ProjPts", "AggPts")

# Shadow projection sources (`calibration.py`): scored by Model Check from their first week, but kept out
# of the CalPts blend until they have `shadow_min_weeks` scored weeks. A source named here that has no
# column yet (ESPN's is still being wired up) is simply never active, so listing it early is harmless.
SHADOW_SOURCES_DEFAULT = ("EspnPts", "PropPts")
SHADOW_MIN_WEEKS_DEFAULT = 3


class ProjectionConfig(BaseModel):
    """`[projection]`: which projection the model-driven tools act on (late swap, the Lineups simulator, the
    Suggested builds, the Board's portfolio line). `CalPts` is our corrected projection (Sam, Week 6: after
    five weeks it beats TFFB clearly at RB and WR and ties at QB and TE); wherever CalPts is blank the tools
    fall back to TFFB's `ProjPts`. TFFB stays visible on every tab for comparison."""

    model_config = ConfigDict(extra="forbid")

    default: Literal["CalPts", "ProjPts", "AggPts"] = "CalPts"
    # Columns of the scored table that are tracked but not yet blended into CalPts. A shadow source joins
    # the blend (through the same inverse-error weighting and shrinkage as the others) once it has
    # `shadow_min_weeks` scored weeks; see `calibration.ShadowPolicy`.
    shadow_sources: list[str] = list(SHADOW_SOURCES_DEFAULT)
    shadow_min_weeks: int = Field(SHADOW_MIN_WEEKS_DEFAULT, ge=1)
    # V1 (2026-12-08): ValAdj and vs Price on CalPts (the same blend on TFFB's ProjPts when false). On by
    # default: it ranked who beats his price better in 11 of 11 weeks; the close report's "Models in use"
    # line keeps it honest, and switching it off is Sam's call.
    val_adj_on_calpts: bool = True


class OddsApiConfig(BaseModel):
    """`[odds_api]`: Sam's key for the-odds-api.com (player props). The key lives only in config.toml
    (gitignored) or the environment and is never printed or committed. The pull itself is built in the sources
    round; this section is here so a config that already holds the key still loads."""

    model_config = ConfigDict(extra="forbid")

    key: str | None = None
    # The day of the month the monthly quota renews (your account page on the-odds-api.com). The budget guard
    # spreads the credits left over the NFL weekends before it (`odds_props.weekends_left`).
    reset_day: int = Field(1, ge=1, le=28)


# "The" double-up whose cash line Sam types into Results each week (his typed values match its standings).
CASH_LINE_SERIES_DEFAULT = "NFL GIANT $25 Double Up [Single Entry]"


class ContestsConfig(BaseModel):
    """`[contests]`: where `dfs week close` looks for the two DraftKings downloads, and which double-up's
    standings fill Results' blank `Cash Line`."""

    model_config = ConfigDict(extra="forbid")

    downloads_dir: str = "~/Downloads"
    cash_line_series: str = CASH_LINE_SERIES_DEFAULT
    tab: str = "Contests"


class StakesSplitConfig(BaseModel):
    """`[stakes] split`: your own cash/GPP split of the weekly spend, in percent (overrides the default)."""

    model_config = ConfigDict(extra="forbid")

    cash: float = Field(ge=0, le=100)
    gpp: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _adds_to_100(self) -> StakesSplitConfig:
        if abs(self.cash + self.gpp - 100) > 0.01:
            raise ValueError(f"split must add up to 100 (cash {self.cash:g} + gpp {self.gpp:g})")
        return self


class StakesConfig(BaseModel):
    """`[stakes]`: the staking rules you set for the Bankroll tab's STAKES block (`stakes.py`). Every rule is
    optional and OFF until set; the block then says so and shows the arithmetic without it. The weekly budget
    is not here: it already lives on the Bankroll tab (its Weekly Budget cell, carried week to week), and the
    block reads it from there. Percentages are percent (5 means 5%), of the week's Starting Bankroll."""

    model_config = ConfigDict(extra="forbid")

    max_pct_bankroll_per_week: float | None = Field(default=None, gt=0, le=100)
    max_entry_fee_pct: float | None = Field(default=None, gt=0, le=100)
    split: StakesSplitConfig | None = None
    # Share of the weekly budget set aside for betting, as its own budget line (percent; Sam, 2026-10-20: 20).
    # Only a line in the plan: nothing here tracks a bet or talks to a sportsbook. The rest is split between
    # Double Up and single-entry GPP as before.
    betting_pct: float = Field(default=20.0, ge=0, le=100)


class ContestPlanConfig(BaseModel):
    """`[contest_plan]`: the weekly contest plan `dfs contests plan` shows and `week close` checks (Plan D
    item 3). Dollars a week; field sizes in entrants. The weekly total is the Bankroll tab's Weekly
    Budget."""

    model_config = ConfigDict(extra="forbid")

    showdown_max: float = Field(default=5.0, ge=0)
    big_nmax_max: float = Field(default=10.0, ge=0)
    big_field_entrants: int = Field(default=2000, gt=0)
    small_field_entrants: int = Field(default=1000, gt=0)
    # DraftKings' Beginner / Casual contests (Tier A where they exist) are for players without an experience
    # badge. Sam checked on Nov 4: he is not eligible, so they are never counted or suggested.
    casual_eligible: bool = False


class LedgerConfig(BaseModel):
    """`[ledger]`: the Week page's ledger (blueprint Phase B). Nothing here caps or warns."""

    model_config = ConfigDict(extra="forbid")

    # The dollars a week Sam sets aside for the fun formats (Showdown, 3-max/5-max and bigger multi-entry
    # GPPs, paid Discord games). Unset: the page says "no number set" beside the spend.
    fun_per_week: float | None = Field(default=None, ge=0)


class SuggestConfig(BaseModel):
    """`[suggest]`: how `dfs lineups suggest --iterate` treats what Sam decided."""

    model_config = ConfigDict(extra="forbid")

    # When Sam removed a build's bring-back, a rebuild of it keeps none unless the best build WITH one beats
    # the best without by more than this share (relative: 0.25 = 25% better on the probability that build's
    # kind is ranked by, Cash % or Top 1%).
    bring_back_gain: float = Field(0.25, ge=0.0)


class BuildsConfig(BaseModel):
    """`[builds]`: how `dfs lineups suggest` searches for its candidate lineups (`build_exact.py`)."""

    model_config = ConfigDict(extra="forbid")

    # "search" (the default): the budgeted branch-and-bound, which `--seconds` can cut short. "exact": the
    # same search split so that it finishes, in seconds, with no budget (blueprint Phase E; off until Sam
    # turns it on). "milp": the HiGHS checker, exact but minutes a week: for checking, not for building.
    solver: Literal["search", "exact", "milp"] = "search"


class CashConfig(BaseModel):
    """`[cash]`: the cash Default's cheap-pair rule (`cash_pairs.py`, Sam's Week 11 note)."""

    model_config = ConfigDict(extra="forbid")

    # two RB/WR/TE from one team who both cost under this are a "cheap pair" (0 turns the rule off)
    cheap_salary: int = Field(6000, ge=0)
    # the Default keeps a cheap pair only when its lineup beats the best one without by more than this many
    # points
    cheap_pair_margin: float = Field(1.5, ge=0.0)


class SmallSlateConfig(BaseModel):
    """`[small_slate]`: what changes when a slate is small (`small_slate.py`): its game count, not its day."""

    model_config = ConfigDict(extra="forbid")

    # a slate of this many games or fewer is small (Thanksgiving 3, Saturdays 2-3, every playoff slate)
    max_games: int = Field(4, ge=1)
    # the cash Default's cheap-pair rule on a small slate (off: 6-8 teams make same-team pairs routine; the
    # pair is still flagged)
    cheap_pair: bool = False
    # the builders' one-RB-a-game and no-DST-against-his-QB rules on a small slate (off by default)
    hard_rules: bool = False


# The only site `[slates.<key>] gps_url` may point at: the TFFB login profile reads it.
TFFB_URL_PREFIX = "https://www.thefantasyfootballers.com/"


class SlateSheetConfig(BaseModel):
    """`[slates.<key>]`: a secondary slate's sheet (`slate.py`)."""

    model_config = ConfigDict(extra="forbid")

    sheet_id: str
    # The NFL week the sheet is for (`dfs week new --slate` writes it): which week's entries are this slate's
    # (`slate_chain`). Left out (a sheet set up before it existed), the sheet's own title says.
    week: int | None = None
    # TFFB's Pace of Play article for this slate (`sources/tffb_gps.py`), used as is instead of searching the
    # listing: for a title the search doesn't recognise. A TFFB page only (read through Sam's TFFB login).
    gps_url: str | None = None

    @field_validator("gps_url")
    @classmethod
    def _tffb_gps_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith(TFFB_URL_PREFIX):
            raise ValueError(f"gps_url must be a TFFB article ({TFFB_URL_PREFIX}...), got {value!r}")
        return value


class LearningConfig(BaseModel):
    """`[learning]`: what the fitted models train on. Every slate keeps its own records (`slate.py`); the fits
    (the cash line offset, the ownership fits, the calls weights, the copies estimate, the calibration) are
    the main slate's and train on main slates only unless `fit_secondary_slates` is true (Sam, Nov 23: a
    3-game slate's ownership and cash lines behave differently from a 12-game slate's)."""

    model_config = ConfigDict(extra="forbid")

    fit_secondary_slates: bool = False


class CalibrationConfig(BaseModel):
    """`[calibration]`: optional corrections on top of CalPts (`calibration.py`).

    `residual_signals` names the measured misses CalPts is moved by, each fitted only on the weeks before the
    one it is applied to: `"fade"` (FADE↓ players ran about 2.4 points under CalPts), `"matchup"` (bottom-4
    matchups about 1.0 under) and `"valadj"` (ValAdj's top fifth over, bottom fifth under). Empty (the
    default) is CalPts as it always was. A signal is switched on only after it beats plain CalPts on the
    walk-forward scorecard and does not hurt the builder backtest (docs/RESEARCH.md)."""

    model_config = ConfigDict(extra="forbid")

    residual_signals: list[Literal["fade", "matchup", "valadj"]] = []


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    google_sheets: GoogleSheetsConfig
    nfl_odds: NflOddsConfig = NflOddsConfig()
    lineups: LineupsConfig = LineupsConfig()
    bankroll: BankrollConfig = BankrollConfig()
    results: ResultsConfig = ResultsConfig()
    season: SeasonConfig = SeasonConfig()
    sim: SimConfig = SimConfig()
    projection: ProjectionConfig = ProjectionConfig()
    calibration: CalibrationConfig = CalibrationConfig()
    contests: ContestsConfig = ContestsConfig()
    odds_api: OddsApiConfig = OddsApiConfig()
    stakes: StakesConfig = StakesConfig()
    suggest: SuggestConfig = SuggestConfig()
    builds: BuildsConfig = BuildsConfig()
    cash: CashConfig = CashConfig()
    contest_plan: ContestPlanConfig = ContestPlanConfig()
    ledger: LedgerConfig = LedgerConfig()
    small_slate: SmallSlateConfig = SmallSlateConfig()
    # A secondary slate's own sheet, by slate key (`slate.py`): `[slates.thu] sheet_id = "..."`, written by
    # `dfs week new --slate thu <url>`. Never the main slate's `google_sheets.sheet_id`.
    slates: dict[str, SlateSheetConfig] = {}
    learning: LearningConfig = LearningConfig()
    # The DraftKings draft group a slate's salaries come from, by slate key (`main`, `sat`, ...): Sam's answer
    # when the picker finds more than one that fits (`sources.dk_salaries.pick_day_draft_group`). Used only
    # while that group is upcoming, so last week's never picks this week's.
    draft_groups: dict[str, int] = {}

    @field_validator("slates")
    @classmethod
    def _known_slates(cls, value: dict[str, SlateSheetConfig]) -> dict[str, SlateSheetConfig]:
        from dfs import slate

        for key in value:
            if key == slate.MAIN or key not in slate.KEYS:
                raise ValueError(f"[slates.{key}]: a secondary slate is one of {', '.join(slate.DAYS)}")
        return value

    @field_validator("draft_groups")
    @classmethod
    def _known_slate_keys(cls, value: dict[str, int]) -> dict[str, int]:
        from dfs import slate

        for key in value:
            if key not in slate.KEYS:
                raise ValueError(f"[draft_groups] {key}: a slate key is one of {', '.join(slate.KEYS)}")
        return value


def _missing_config_message() -> str:
    example = CONFIG_EXAMPLE_FILE.name if CONFIG_EXAMPLE_FILE.exists() else "config.example.toml"
    return (
        f"No config.toml found at {CONFIG_FILE}.\n"
        f"Copy {example} to config.toml and fill in your sheet_id and "
        f"credentials_file."
    )


def load_config() -> Config:
    """config.toml, as the running command's slate sees it (`slate.py`). On the main slate this is exactly the
    file (the same cached object as always); on a secondary slate, `google_sheets.sheet_id` is that slate's
    `[slates.<key>] sheet_id` and `previous_sheet_id` is None, so nothing it runs can reach a main sheet."""
    from dfs import slate

    cfg = load_base_config()
    key = slate.current()
    return cfg if key == slate.MAIN else for_slate(cfg, key)


def for_slate(cfg: Config, key: str) -> Config:
    """`cfg` pointed at slate `key`'s own sheet. Raises ConfigError when the slate has no sheet yet, or when
    its
    sheet is one of the main slate's."""
    entry = cfg.slates.get(key)
    if entry is None:
        raise ConfigError(
            f"No sheet for the {key} slate yet: copy the template, share it with the service account, then "
            f'`dfs week new --slate {key} "<url>"`.'
        )
    gs = cfg.google_sheets
    if entry.sheet_id in {gs.sheet_id, gs.previous_sheet_id}:
        raise ConfigError(
            f"[slates.{key}] sheet_id is the main slate's sheet: a secondary slate needs its own copy."
        )
    return cfg.model_copy(
        update={
            "google_sheets": gs.model_copy(update={"sheet_id": entry.sheet_id, "previous_sheet_id": None})
        }
    )


@lru_cache(maxsize=1)
def load_base_config() -> Config:
    """config.toml as written, whatever slate is active (`dfs week new --slate` reads the main sheet's id here
    to refuse it)."""
    if not CONFIG_FILE.exists():
        raise ConfigError(_missing_config_message())

    try:
        with CONFIG_FILE.open("rb") as f:
            raw = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"config.toml is not valid TOML: {e}") from e

    try:
        return Config.model_validate(raw)
    except ValidationError as e:
        raise ConfigError(f"config.toml is invalid:\n{e}") from e


load_config.cache_clear = load_base_config.cache_clear  # type: ignore[attr-defined] - callers clear it after a rewrite


if __name__ == "__main__":  # pragma: no cover
    try:
        cfg = load_config()
    except ConfigError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    print(cfg.model_dump_json(indent=2))
