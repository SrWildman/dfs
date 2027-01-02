# Sheet reference: every tab, every column

What each tab in the weekly Google Sheet is for, where its data comes from,
and what every column means -- so you don't have to reverse-engineer a
formula to know what a number represents. The sheet's own `Instructions`
tab points here for anything beyond the one-line summary it gives per tab.

Tabs are grouped by role: **synced** (a `dfs sync` source writes the whole
tab), **derived** (formulas inside the sheet, computed from synced tabs),
and **manual** (you type into these, or paste from elsewhere).

If a formula or column here doesn't match what you're actually seeing,
trust the sheet over this doc and let it be known -- this is written by
reading the live formulas, but the sheet can be hand-edited without this
doc knowing.

## Synced tabs (dfs sync writes these)

| Tab (default name) | Source | Command reference |
|---|---|---|
| `TFFBOptoRaw` | The Fantasy Footballers DFS Pass optimizer | `projections` |
| `DKSalRaw` | DraftKings, unauthenticated | `draftkings` |
| `oddsraw` | Rotowire's DK odds feed | `nfl_odds` |
| `GamesRaw` | nflverse, free/unauthenticated | `nflverse_games` |
| `WeatherRaw` | Open-Meteo, free/no key | `weather` |
| `GPSRaw` | TFFB's Pace of Play worksheet (Kyle Borgognoni), weekly only | `tffb_gps` |
| `SleeperRaw` | Sleeper's free, undocumented projections API | `sleeper` |
| `FantasyProsRaw` | FantasyPros' projection pages (needs `dfs auth fantasypros` -- anonymous pages cap at 10 rows/position) | `fantasypros` |
| `SnapsRaw` | nflverse's free snap-count release | `snaps` |
| `TeamMetricsRaw` | One row per team: Pace, PROE, Expl%, DefEPA/Pass, DefEPA/Rush, DefSucc%, OffEPA/Play, OffEPA/Pass, OffEPA/Rush -- nflverse play-by-play, blended with last season (hidden; Slate Grid's TEAMS section reads it) | `pbp` |
| `EdgeRaw` | Computed locally from the above -- no network call | `edge` |

Your `config.toml`'s `[google_sheets.tab_mappings]` controls the actual tab
names; the table above uses the defaults. Run `dfs sync --help` for the
full `dfs sync` reference.

### TFFBOptoRaw

TFFB's own projections for the current week's optimizer, one row per
rosterable player (DST included).

| Column | Meaning |
|---|---|
| `Id` | DraftKings' own player ID. This is the join key everything else uses -- see `docs/SHEET_REFERENCE.md`'s note on EdgeRaw below. |
| `Name` | TFFB's player name. For DST, this is the **full team name** ("Jacksonville Jaguars"), not DK's nickname -- a real gotcha, see EdgeRaw's `Name` note below. |
| `Position` | QB/RB/WR/TE/DST. |
| `Team` | 3-letter team code (already overwritten to DK's DST nickname convention at upload time for DST rows -- e.g. `Team` reads "Chargers" for a DST row even though `Name` reads "Los Angeles Chargers"). |
| `ProjPts` | TFFB's median points projection. |
| `ProjOwn` | TFFB's projected ownership %. **Reads 0 for every player until TFFB computes it, usually midweek** -- this is TFFB's own data timing, not a sync gap. |
| `Opp` | Opponent team code. |
| `Salary` | TFFB's own salary figure (kept for reference; `EdgeRaw`/`PlayerPoolRaw` use DraftKings' own salary as authoritative instead). |
| `Ceiling` | TFFB's ceiling (high-outcome) projection. Populated for most, not all, players. |
| `ImpPts` | Vegas-implied team point total for this player's team. |
| `OU` | This game's over/under total. |
| `Spread` | This game's spread (signed). |
| `Game` | TFFB's own game identifier string. |
| `GameStart` | Kickoff time. |
| `Venue` | `H`/`A` (home/away). |

### DKSalRaw

DraftKings' own salary CSV for the current main slate, unauthenticated.

| Column | Meaning |
|---|---|
| `Position`, `Name`, `ID`, `Salary`, `TeamAbbrev`, `Game Info` | DraftKings' own fields, as exported. `ID` is the same DraftKings player ID as TFFBOptoRaw's `Id`. |
| `AvgPointsPerGame` | DraftKings' own season-average points -- not TFFB's projection. |
| `Status` | `Q`/`OUT`/`IR` when DK flags an injury designation; blank otherwise. Feeds `EdgeRaw`'s `Avail`/`Flag`. |

### oddsraw

Rotowire's DraftKings odds feed, one row per team (two rows per game).

| Column | Meaning |
|---|---|
| `team` | Team nickname (Rotowire's own naming, not DK's team code). |
| `date` | Kickoff. |
| `moneyline`, `spread`, `total` | This team's DK moneyline/spread, and the game's O/U. |
| `team_points` | Vegas-implied point total for this team specifically. |
| `home_away`, `abbr` | Home/away flag and DK-compatible team code. |

### GamesRaw

Per-game context from nflverse's free schedule data, one row per game.

| Column | Meaning |
|---|---|
| `GameId` | nflverse's own game ID. |
| `Away` / `Home` | Team codes, already normalized to DraftKings' convention (nflverse's `LA` becomes `LAR` -- the one confirmed drift between the two naming schemes). |
| `Date` / `Time` | Kickoff date and time, **in US/Eastern regardless of the stadium's own timezone** (nflverse's own convention). |
| `Stadium` | Venue name. |
| `Roof` | `outdoors`/`dome`/blank. Blank means nflverse doesn't know yet (common for retractable-roof stadiums before the roof decision is made) -- not the same as `dome`. |
| `Surface` | Playing surface. |
| `AwayRest` / `HomeRest` | Days of rest since each team's last game. |
| `DivGame` | 1 if a divisional matchup, else 0. |
| `Spread` / `Total` | Vegas closing line at the time of sync (from nflverse, independent of `oddsraw`). |

### WeatherRaw

Open-Meteo forecast for every `GamesRaw` row where `Roof == outdoors`
(dome and unknown-roof games are skipped -- nothing to forecast).

| Column | Meaning |
|---|---|
| `GameId`, `Away`, `Home`, `Stadium` | Matches the `GamesRaw` row this forecast is for. |
| `Temp` | Forecast temperature (°F) at kickoff hour. |
| `Wind` | Forecast sustained wind speed (mph) at kickoff hour. |
| `Gust` | Forecast wind gusts (mph). |
| `Precip` | Forecast precipitation (inches) in that hour. |
| `Flag` | `WIND` if `Wind` is at/above ~20mph, else blank. |

### GPSRaw

Kyle Borgognoni's weekly TFFB "Pace of Play" worksheet (GPS, 2026-09-26)
-- one row per NFL team, discovered via TFFB's own `/dfs/` article
listing each week, never a constructed URL slug (see `sources/
tffb_gps.py`'s module docstring). Weekly-cadence only -- not part of
`dfs sync --live`.

| Column | Meaning |
|---|---|
| `Team` | DK-standard team code. |
| `ImpliedTotal` | This team's own model-implied point total (a pace/EPA model's output, not a market). |
| `GPS` | 1-5, this game's overall score -- includes the author's own judgement, not purely mechanical. |

On a secondary slate's sheet (`--slate thu`), the slate's own teams only
(Thanksgiving: 6): TFFB's slate article links the whole week's CSV, and the
rows are kept to the teams in the slate's DraftKings salaries. The article is
found by the slate's name (Thanksgiving, Black Friday, Saturday, Christmas;
the playoff round on a playoff main slate), or by `[slates.<key>] gps_url`
in config.toml when set.

Blank (the whole tab) if this week's article isn't published yet --
never falls back to last week's file. See `docs/CALCULATIONS.md`'s GPS
section for where each of `ImpliedTotal`/`GPS` shows up elsewhere
(Slate Grid's and Board's own GPS columns) and why `ImpliedTotal` is now
only a sanity check against Vegas, not a model (Round 5 item 5c).

### EdgeRaw

**Column order (actions round, slice 5, 2026-10-09).** The tab is written in `derived.EDGE_SHEET_ORDER`, a designed order that mirrors Player Pool's spine: `Pool`, `Name`, `Position`, `Team`, `Opp`, `Salary`,
`ProjPts`, `AggPts`, `CalPts`, `EspnPts`, `PropPts`, `Val`, `ValAdj`, `Hit3x%`, `Boom%`, `Ceiling`, `CeilVal`, `Own%`, `Avail`, `Flags`, `Edge`; then the collapsed zones GAME (+ `GameID`, `TmRank`), CEIL (`CeilPct`, `Leverage`,
`OwnStatus`, + `Floor`, `CeilM`, `Bust%`), MOVE, WX and USAGE (+ `xFP/G`); then the hidden helpers (`Id`, `Flag`, the `*%ile` columns, `NameKey`); then `vs Price`, last (2026-12-08). `derived.EDGE_COLUMNS` is unchanged and still
append-only: it is the data frame's, `edge.csv`'s and the saved snapshots' order (the shadow columns `EspnPts` and `PropPts`, 2026-10-13, were appended last and placed right after `CalPts` on the tab). Every EdgeRaw column letter and VLOOKUP index comes from `derived.edge_sheet_letter` / `edge_sheet_index` /
`edge_vlookup_index`; `tests/test_edge_sheet_order.py` fails if any other code computes one from `EDGE_COLUMNS`. The column tables below describe what each column means; their order is this one.

**The regroup (2026-10-22; Sam: "the ordering feels haphazard"; the second display-order change after slice 5).** After the spine (`Name` .. `Edge`, now without `EspnPts` / `PropPts`) the tab reads in the order you read a player, each concept behind its own always-visible label and collapsed by default: **SRC** (`SleeperPts`, `FantasyProsPts`, `EspnPts`, `PropPts`: the projection sources side by side), **OWN** (`GppOwn`, `CashOwn`, `OurOwn`), **GAME**, **CEIL**, **MOVE** (+ `Kickoff`, the ET text of `GameStart`, beside it), **WX**, **USAGE** (+ `Snap% L5`, `Tgt L5`, `Car L5`, `DK L5`, his last five games), **OPP$** (opportunity per dollar: `PriceGap`, `xFP/$`, `Tgt/$`, `HVT/$`, `xFP Szn`, `xFP trend`, `xFP Rec%`, `TPRR~`, `TPRR~ L3`); then the hidden helpers. `SRC`, `OWN` and `OPP$` are EdgeRaw-only labels (`derived.EDGE_ONLY_LABELS`, appended to `EDGE_COLUMNS`); the others are the zone labels Player Pool and Lineups carry too. The opportunity columns, `PriceGap` and `xFP trend` (signed, white at zero) and the last-five averages are colour-scaled like the older columns (`sheet_color_scales.FIELD_COLOR_SCALES`). `xFP L3` was dropped (it repeated `xFP/G`, which is the last-three figure and reaches back into last season early on); `xFP Rec%` was added (the share of his season xFP that is receiving, RB / WR / TE: a back's carries and targets are worth different points and xFP prices each, so it says where his points come from).

**`EspnPts` and `PropPts`** (2026-10-13) are SHADOW projections shown beside `CalPts` on EdgeRaw only (not linked into Player Pool or Lineups): ESPN's weekly projection and Vegas player props, each scored to DraftKings points (`docs/CALCULATIONS.md`, "`EspnPts` and the shadow gating"). Blank where the source did not rate him (and `PropPts` is blank, never partial, unless every market his position needs is quoted). Model Check scores both from their first week in its SHADOW SOURCES block; neither is in `CalPts` until it has 3 scored weeks. Hover notes on both headers say so.

**The one-place columns** (2026-10-21; Sam: "EdgeRaw is the one place for every per-player number") are the last sixteen on EdgeRaw (`derived.ONE_PLACE_COLUMNS`; first appended after `OurOwn`, then placed by the regroup above; not linked into Player Pool or Lineups; the formats and notes are in `sheet_style` / `sheet_column_notes.ONE_PLACE_NOTES`). `SleeperPts`, `FantasyProsPts` (their own DK-scored projections, the sources behind `AggPts`), `Kickoff` (ET text); then **opportunity per dollar** (`opportunity.py`, shadow: nothing reads it but Model Check and the Edge Finder's PRICE GAP block): `TPRR~` and `TPRR~ L3` (targets per route run, a PROXY: routes = his offensive snaps x his team's dropback rate that game), `xFP Szn` / `xFP L3` (expected points per game this season and over his last three), `xFP trend` (L3 minus season, from four games), `xFP/$`, `Tgt/$` (WR/TE/RB), `HVT/$` (RB) and `PriceGap` (SDs of expected scoring above what his salary buys at his position); then the last-five-game averages `Snap% L5`, `Tgt L5`, `Car L5`, `DK L5`. All are this season only (no prior-season blend) and blank until a player has the games a measure needs. Definitions: `docs/CALCULATIONS.md`, "Opportunity per dollar".

**`GppOwn`, `CashOwn`, `OurOwn`** (2026-10-20) are the SHADOW ownership columns, the last three on EdgeRaw only (appended after `NameKey`; not linked into Player Pool or Lineups; fractions shown as `0.0%` like `Own%`). `GppOwn` is TFFB's `Own%` sharpened for Sam's GPPs; `CashOwn` is the same for his double-ups; `OurOwn` is what his GPPs would own if the field used `CalPts` instead of its own projection (above `GppOwn` = the field is light on a player we like). Blank until a model is fitted (`dfs results update` refits it weekly) and until TFFB publishes ownership; 0 for a player who is OUT, IR or doubtful. Nothing reads them but Model Check (OWNERSHIP and WHEN WE DISAGREE). The model: `docs/CALCULATIONS.md`, "Field ownership shadow". On a small slate (4 games or fewer, `small_slate.py`) `GppOwn` and `OurOwn` follow TFFB's own slate ownership instead of the sharpening, which is kept beside it in `own_shadow.csv` (not on the sheet): `docs/CALCULATIONS.md`, "Small slates".

The derived "which players are actually worth a look" tab -- computed
locally by joining the tabs above, no network call of its own. Rows are
pre-sorted by `Leverage` descending. Full design rationale in
`docs/planning/ROADMAP.md`'s Phase 1/2; summarized here as what each column means.

**The join**: TFFB's `Id` *is* DraftKings' own player ID -- verified an
exact match, no name-matching needed for the projections↔salaries join.
One real fix that had to happen for this to work at all: TFFB's `Name` for
a DST is the full team name, but everything else (DK, and therefore any
manually-typed lineup) uses just the nickname -- `EdgeRaw`'s own `Name`
column is rewritten to the nickname for DST rows specifically so every
downstream Name-keyed lookup (see "linked into Player Pool" below)
actually matches.

| Column | Meaning |
|---|---|
| `Pool` | A dropdown, column A -- blank / `Cash` / `GPP` (Fix 2.11; was a plain checkbox). Any non-blank value puts this player into `Player Pool`'s matching position block, see "Player Pool / Lineups" below -- picking `Cash` or `GPP` specifically is a per-week note to yourself about which contest type(s) you want them in for, not enforced: a GPP build uses anyone in the pool. A player is one or the other: `Both` was a third choice until 2027-01-01, and one left on an older sheet reads as Cash. Survives every `dfs sync` (kept by Id, not row position -- this tab is sorted by `ValAdj`, so row order shifts every sync). Deliberately **not** part of the column list below -- `derived.EDGE_COLUMNS` -- since every VLOOKUP linked into `Player Pool`/`Lineups`/`PlayerPoolRaw` hardcodes column-index integers against that exact list; `Pool` sits ahead of it instead (`derived.EDGE_DATA_OFFSET` is what every column-position calculation elsewhere adds to account for this). |
| `Id` | DraftKings player ID, column B. Hidden by `dfs setup polish` -- never a useful thing to look at, and hiding it (rather than grouping) puts `Pool` and `Name` visually side by side. |
| `Flag` | Hidden (Phase 6, Part 7.9) -- just the single highest-priority matching condition (see `Flags` below for the full list). Kept, not deleted, since other formatting/filtering logic keys off it as a boolean/categorical value; nobody reads this one directly. |
| `Name` | Player name, DK-nickname convention for DST. |
| `Position`, `Team`, `Opp` | As above. |
| `Salary` | DraftKings' own salary (authoritative) -- falls back to TFFB's figure only for the rare player TFFB projects who isn't on DK's main-slate salary list (e.g. a Thursday/Monday-only game). |
| `ProjPts`, `Own%`, `Ceiling` | `ProjPts`/`Ceiling` passed through from TFFBOptoRaw as-is. `Own%` is TFFBOptoRaw's own `ProjOwn`, renamed and rescaled from a 0-100 number to a 0-1 fraction (Phase 6, Part 2) so the name and scale match `Own%` everywhere else on the sheet -- one shared name across `EdgeRaw`/`PlayerPoolRaw`/`Player Pool`/`Lineups`, one scale. Blank (not 0.0%) for every player until TFFB computes real ownership, usually midweek (usability slice 6); every consumer treats blank as "no ownership yet". `ProjPts`/`Ceiling` are highlighted by their within-position steps ("Highlighting", below); `Own%` keeps its own white-to-amber-to-red scale. |
| `AggPts` | Part C, C5 (2026-09-24): equal-weight mean of every DK-scored source with a real projection for this player -- `ProjPts`, Sleeper, FantasyPros (`sources/sleeper_projections.py`/`fantasypros_projections.py`, re-scored to exact DK rules -- see `docs/CALCULATIONS.md`). A missing source (not synced, or a genuine "no projection this week") is excluded from that player's own average, never treated as 0. With only TFFB available, equals `ProjPts` exactly. Feeds nothing else -- a second opinion to read, not an input to `ValAdj`/anything downstream. |
| `Val` | `ProjPts / (Salary / 1000)` -- points per $1k salary. Highlighted as a gradient over the whole column ("Highlighting", below). No longer EdgeRaw's sort key (see `ValAdj`) -- kept for its `>= 3.0` cash-line threshold. |
| `ValAdj` | **EdgeRaw's default sort**, 0-100 within position: half the percentile of his `CalPts`, half the percentile of `vs Price`, both against the position's rosterable pool (on `ProjPts` until the Edge Finder fills `CalPts`, or with `[projection] val_adj_on_calpts = false`; on CalPts since 2026-12-08, V1). Not biased toward cheap players or QBs the way `Val` is. See `docs/CALCULATIONS.md` for the regression and what V1 measured. Banded on its own value (already a 0-100, position-comparable score by construction), not through a percentile helper -- see "Highlighting", below. |
| `vs Price` | **Value plays (2026-12-08)**: `CalPts` minus what his salary buys at his position on this slate (a line of CalPts on salary over the position's rosterable pool), in points, e.g. `+3.1`. "Who is good at his salary" in one number; the input behind ValAdj's price half. EdgeRaw's LAST column (APPENDED to `EDGE_COLUMNS` and `EDGE_SHEET_ORDER`, after the hidden helpers, so no existing EdgeRaw letter or VLOOKUP index moved; Sam, 2026-12-08); on `Player Pool` and `Lineups` right after `CalPts` (`dfs setup build-columns`), never on `PlayerPoolRaw`. Red / white / green around 0. |
| `CeilVal` | `Ceiling / (Salary / 1000)` -- blank wherever `Ceiling` is blank. Highlighted as a gradient over the whole column ("Highlighting", below). |
| `CalPts`, `Hit3x%`, `Boom%`, `Bust%`, `Floor`, `CeilM`, `xFP/G`, `Edge`, `CalPts%ile`, `xFP/G%ile` | **Edge Finder (2026-10-07)**, APPENDED after `NameKey` (`EDGE_COLUMNS` is append-only; `derived.EDGE_FINDER_COLUMNS`), filled by `edge_finder.enrich` after the base build. `CalPts` = the bias-corrected ensemble projection; `Hit3x%`/`Boom%`/`Bust%` = P(actual >= 3x / >= 4x / < 2x salary per $1,000), 0-100; `Floor`/`CeilM` = the 20th/85th percentile; `xFP/G` = expected DK points per game over his last 3 games; `Edge` = the context tokens `INJ+ BUY↑ FADE↓ USAGE↑ USAGE↓` (not part of `Flags`), plus `Props ▲ +x.x` / `Props ▼ -x.x` when `PropPts` is 3.0 or more from `CalPts` (2026-10-17, `signals.props_token`; context only, grey; nothing but Model Check reads it); the two `*%ile` columns are hidden within-position helpers for `CalPts` and `xFP/G`. QBs under 10 projected points are blank on the five model columns; low-projected DSTs are muted. Definitions and every constant: `docs/CALCULATIONS.md` ("Edge Finder"). On `PlayerPoolRaw`, `Player Pool` and `Lineups` they are linked in and placed by `sheet_columns`: `CalPts` right after `AggPts`, `Hit3x%`, `Boom%` and `Bust%` right after `ValAdj` (`Bust%` moved there from the Ceiling detail group on 2026-10-17), `Edge` right after `Flags`, `Floor`/`CeilM` in the Ceiling detail group, `xFP/G` in the USAGE group. |
| `CeilPct` | This player's `Ceiling` percentile rank **within their position** (0-100). The "how often could this player realistically be optimal" proxy. |
| `Leverage` | `CeilPct` minus an internal ownership percentile (computed the same way, from `Own%`) -- both are percentiles, so this is a real gap, roughly −100..100, centered near 0. Blank while `Own%` is unpublished (pre-midweek) -- see `OwnStatus`. Demoted off EdgeRaw's own decision columns into the collapsed Ceiling detail group in Phase 6, Part 2 (Part 7.1). The ownership percentile itself (`OwnPct`) is **not a sheet column any more** -- Part 7.9 dropped it entirely, since this Leverage formula was its only consumer anywhere in the codebase (verified by grep before removing). |
| `OwnStatus` | Renamed from `LevBasis` in Phase 6, Part 7.9 (Leverage's own demotion left this marker gating `Own%`, a spine column, not describing Leverage -- the old name no longer said what it does). `"real"` once TFFB's ownership has published (most of the rosterable pool has an `Own%`, or the slate's `Own%` sums to 600%+: `docs/CALCULATIONS.md`, "Leverage and OwnStatus"), else `"unpublished"`. A data-freshness marker only -- tells you whether `Leverage` has a real number yet. |
| `GameEnv` | Rebuilt Part C, C7 (2026-09-25): 0-100 per-game score, an equal-weight percentile blend of total, spread tightness, combined pace and combined pass-rate-over-expected (`Pace`/`PROE`, below) -- higher total, tighter spread, faster pace and a pass-heavier tendency all score higher. Falls back to the pre-C7 total/spread-only formula automatically if `pbp` hasn't synced (see `docs/CALCULATIONS.md`). |
| `OverUnder`, `Spread` | Straight passthrough of the same TFFB Vegas fields `GameEnv` is computed from. `OverUnder` (not `OU`) so it doesn't collide with Player Pool/Lineups' own `O/U`, sourced from a different tab. |
| `Pace`, `PROE`, `Expl%` | Part C, C7 (2026-09-25): this player's own team's season-to-date offense tempo (mean seconds/snap, neutral script -- lower is faster, so its bands are reversed), pass rate over expected (neutral script), and explosive-play rate (all scrimmage plays, ≥20 pass or ≥10 rush yards) -- all three from nflverse's free play-by-play, blended with last season's full-season value early on. `Pace`/`PROE` feed `GameEnv`; `Expl%` is a readable column on its own, deliberately not one of GameEnv's inputs. See `docs/CALCULATIONS.md` for the full formulas and the early-season blend. |
| `OppEPA` | Round 5 item 9: the opponent's EPA-per-play efficiency, from our own play-by-play -- QB/WR/TE see the opponent defense's EPA allowed per pass play, RB per rush play, DST the opposing offense's EPA/play with the sign flipped. Higher = a softer matchup for every position. Sits beside `OppPosRank` in the Game group. Blank when the opponent is missing from the pbp data, never 0. See `docs/CALCULATIONS.md`'s OppEPA section. (`ModelImplied` used to sit here; removed in item 5c -- GPS's "Implied Total" is Vegas, not a model.) |
| `OppPosRank` | How easy his matchup is at his position this week, TFFB's strength-of-schedule rank (**1 = the EASIEST matchup**: he faces the defense that allows the most fantasy points above average to his position; 32 = the toughest). Read from his OWN team's row: TFFB's row for a team describes the defense that team faces. It was keyed on the opponent until 2026-12-31, which read the other team's schedule. The column is coloured green at the low end). Computed natively in Python from the already-synced `sos_qb`/`sos_rb`/`sos_wr`/`sos_te`/`sos_dst` frames (Phase 5, 2026-09-16, Sam: "all data should be in edge raw") -- the same value `PlayerPoolRaw`'s own `OppPosRank` computes via a `SoSComb` formula, just computed here without a live Sheets lookup. Blank for a position whose TFFB sync hasn't run yet, same graceful-degradation treatment as `Stadium`/`Roof`/`Wind`. |
| `GameID` | Part 7.4: this player's game, `nflverse_games`' own ID format (`"2026_02_DET_BUF"` -- season, week, away, home). Was already computed internally to join `Stadium`/`Roof`/`Wind`, just never surfaced before now. What makes a stack visible: two players sharing this value are in the same game. |
| `TmRank` | Part 7.4: this player's salary rank within his own team AND position -- 1 is the highest-salaried player at that position on that team (read alongside `Position`: "WR1", "RB1"). **A crude proxy for target hierarchy, not a measurement of it** -- salary reflects the market's own belief, not actual target share. No colour scale, deliberately -- see `docs/CALCULATIONS.md`. |
| `Stadium` / `Roof` | From `GamesRaw`, joined by team code. Blank if `nflverse_games` hasn't synced this run. |
| `Wind` | From `WeatherRaw`, joined by game. Blank for dome games or if `weather` hasn't synced. |
| `Avail` | DraftKings' own `Status` (`Q`/`OUT`/`IR`). |
| `Flags` | The one column meant to be read at a glance (renamed from `Flag` in Phase 6, Part 7.9 -- see the hidden `Flag`, above, for the single-highest-priority counterpart). Every matching condition is included, space-separated, in priority order (e.g. `WIND LEVERAGE`) -- not just the first match: `OUT` (from `Avail`) → `WIND` (`Wind` ≥ ~20mph) → `IMPL↑`/`IMPL↓` (`ImpliedMove` past a threshold -- `TotMove`/`SpdMove` don't drive this) → `LEVERAGE` (rosterable-pool member, top 7% of the pool by `Leverage` this week) → `CHALK` (`Own%` ≥ 0.20 (20%), can only fire once ownership is real; on a small slate the slate's own top 10% of `Own%`, never under 20%) → `TFFB↑`/`TFFB↓` (the SPLIT flag; `TFFB↑` = TFFB projects higher than Sleeper/FantasyPros, `TFFB↓` = lower; was `SPLIT↑`/`SPLIT↓` before 2026-09-30, with the arrows pointing the other way; reworked 2026-09-25: rosterable-pool member whose gap vs. Sleeper/FantasyPros is in the top 7% by residual off this position's own trend line, not raw points -- see `docs/CALCULATIONS.md`) → blank. |
| `ImpliedMove`, `TotMove`, `SpdMove` | This player's team's Vegas-implied point total / the game's total / the spread, each changed since the **start of the current NFL week** (not the previous sync -- that was tried first and dropped, since it made the number depend on how often `dfs sync` happened to run rather than reflecting a real move; see `docs/CALCULATIONS.md`). `ImpliedMove` was called `LineMove` before Fix 2.2, when it was the only one of the three surfaced; `TotMove`/`SpdMove` are new. Blank until at least one `nfl_odds` sync has happened this week. Sits in its own collapsed Movement group (Phase 6, Part 2) rather than grouped near `GameEnv` -- see `docs/planning/ROADMAP.md`'s Phase 3 postmortem for why that positioning matters here specifically. `dfs odds movement` is a separate, terminal-only report that still diffs since the last sync. |
| `GameStart` | This player's game's kickoff time (UTC), passed through from TFFBOptoRaw. Backs `dfs lineups late-swap`'s lock-time check -- not something you'd read directly here. |
| `Snap%` | Part C, C6 (2026-09-24): this player's own most recently completed week's offensive snap share, from nflverse's free snap-count release (`sources/nflverse_snaps.py`), joined by name/team/position. Blank for a player nflverse hasn't recorded at all (a rookie, a bye, DST -- defenses have no individual snap share); a real recorded 0% (inactive/DNP) stays a real 0%, not blanked. |
| `Tgt%`, `WOPR`, `Rush%`, `RZ/G`, `HVT/G` | Usage volume over the player's last 3 games played (2026-10-02), from nflverse's `stats_player` file plus the pbp -- see `docs/CALCULATIONS.md`'s "Usage volume" section for the definitions, which positions each applies to (blank elsewhere), why no efficiency stats, and the checks against nflverse's own `target_share`/`wopr`. Joined by gsis id -> name/team/position; blank for a player nflverse has no row for. Coloured within position through five hidden `*%ile` helpers. |
| `GAME`, `CEIL`, `MOVE`, `WX`, `USAGE` (and, EdgeRaw only, `SRC`, `OWN`, `OPP$`) | Zone labels, not data -- one sits immediately before each collapsed group (Game/Ceiling detail/Movement/Weather/Usage) it names, always visible, blank in every row below the header. See the canonical column order section (Player Pool/Lineups, above) for the full rationale; EdgeRaw has the same five for the same reason. |

A basic filter (Data > Create a filter, `dfs setup add-filters`) puts a
visible sort/search arrow in every header cell -- click one to sort or
search that column, the primary and most discoverable mechanism. Four
saved filter views (Data > Filter views, secondary) sort/filter within
the view only, never touching the stored rows: "Pool picking" (the whole
tab, no preset -- a filter view's own column header gets a type-ahead
search box for free), "Leverage plays" (`Flag = LEVERAGE`), "Available
only" (`Avail` blank), "In my pool" (`Pool = TRUE`). `EdgeRaw` itself is
deliberately **not** protected (`dfs setup protect`) -- ticking `Pool` is
the tab's entire reason to exist.

**Highlighting** (Sam, 2026-10-01; replaces the five percentile bands of 2026-09-29): the
player metrics (`ProjPts`/`AggPts`/`Ceiling`/`Val`/`CeilVal`, and the 0-100 `ValAdj`/`CeilPct`/
`GameEnv`) show where a player ranks **within his position** -- plain in the middle 20%, then a
light-to-strong green or red in small steps (every 5 percentile points) to full colour for the top
or bottom 5%, so two nearby numbers look nearly the same. They read five hidden percentile columns
(`ProjPts%ile`, `AggPts%ile`, `Ceiling%ile`, `Val%ile`, `CeilVal%ile`) with formula rules that follow
each row through any sort or filter. Every column with no position (game/team numbers, `Own%`,
`Used`, `Exposure`, `Pace`, `Spread`, `OppPosRank`) is one smooth gradient over the whole column,
white at its median and full colour at its 5th/95th percentile; the signed columns (`ImpliedMove`,
`TotMove`, `SpdMove`, `Leverage`) are white at zero; low-is-good columns are reversed; the ownership columns
(`Own%`, `GppOwn`, `CashOwn`, `OurOwn`) are white -> orange, the Chalk map's colour, light orange at the 20% chalk line. Zeros and blanks are never part of any scale (a zero gets a flat
grey chip). `Salary` is never highlighted anywhere on this sheet. **Player Pool and Lineups (2026-12-10) keep only what decides something**: `vs Price` (red / white / green around 0) and ownership of 20%+ in orange; every other scale is off there (`sheet_style.GROUPED_TAB_SCALED_COLUMNS`). The exact rules and the reason for
each choice are in `docs/CALCULATIONS.md`, "Highlighting: within-position steps and smooth
gradients".

See `docs/CALCULATIONS.md` for the exact formula behind every EdgeRaw column above.

## Derived hub tabs (formulas inside the sheet)

**Canonical column order** (Phase 3, redesigned Phase 6 Part 2 -- see
CONTRIBUTING.md's changelog for both): `PlayerPoolRaw`, `Player Pool`,
and `Lineups` all share the same **shared spine** (Name through Flag,
identical order on all three), with everything else behind collapsed
groups in a fixed left-to-right order -- Game, Ceiling detail, Movement,
Weather -- and `Id` hidden outright at the very end, not part of any
group. Each tab's own extra columns are inserted at a deliberate spot
rather than appended past the end. The exact order lives in
`sheet_columns.py` (`PLAYER_POOL_RAW_COLUMN_ORDER`/
`PLAYER_POOL_COLUMN_ORDER`/`LINEUPS_COLUMN_ORDER`) -- this table mirrors
it for reference, but that module is the source of truth if they ever
disagree:

| Zone | Columns |
|---|---|
| IDENTITY (spine) | `Name` `Pos.` `Team` `Opp.` |
| DECISION (spine) | `DK Sal` `Pts` `AggPts` `CalPts` `EspnPts` `PropPts` `vs Price` `CashOwn` `GppOwn` `Val` `ValAdj` `Hit3x%` `Boom%` `Bust%` `Ceil` `CeilVal` `Own%` `Avail` `Flags` `Edge` |
| — label `GAME` — | (always visible, not part of any group) |
| GAME (collapsed) | `O/U` `Spread` `Team Implied` `GameEnv` `Pace` `PROE` `Expl%` `OppPosRank` `OppEPA` `GameID` `TmRank` |
| — label `CEIL` — | (always visible, not part of any group) |
| CEILING DETAIL (collapsed) | `CeilPct` `Leverage` `OwnStatus` `Floor` `CeilM` |
| — label `MOVE` — | (always visible, not part of any group) |
| MOVEMENT (collapsed) | `ImpliedMove` `TotMove` `SpdMove` `GameStart` |
| — label `WX` — | (always visible, not part of any group) |
| WEATHER (collapsed) | `Venue` `Stadium` `Roof` `Wind` |
| — label `USAGE` — | (always visible, not part of any group) |
| USAGE (collapsed) | `Snap%` `Tgt%` `WOPR` `Rush%` `RZ/G` `HVT/G` |
| INTERNAL (hidden, not grouped) | `Id` `Flag` `ProjPts%ile` `AggPts%ile` `Ceiling%ile` `Val%ile` `CeilVal%ile` `Tgt%ile` `WOPR%ile` `Rush%ile` `RZ/G%ile` `HVT/G%ile` |

**Zone labels** (added the same day as Part 7.9, a usability fix Sam
raised mid-session rather than something in the original spec): each
collapsed zone now has a real, always-visible one-word label column
immediately before it -- `GAME`/`CEIL`/`MOVE`/`WX`/`USAGE` (the fifth,
Part C's C6, 2026-09-24) -- so you can tell which `+`/`-` control is
which without clicking to find out. A label can't sit INSIDE the zone it
names (collapsing hides every cell in a group's range, label included),
and it can't be a blank spacer either (an unlabeled `+` is the exact
"guess and click" problem being fixed). This is also what makes the
zones independently collapsible at all -- verified live (a raw
`addDimensionGroup`/depth-nesting test on the template's Scratch tab)
that Sheets merges any adjacent same-depth column groups into one
regardless of nesting, so a real gap column between zones is the only
way to get separate controls instead of one merged region. No data lives
in a label column below its own header text -- it's a pure visual
divider, styled with a light neutral tint
(`sheet_style._apply_zone_label_style`) so it reads as one rather than an
unexpectedly-blank data column.

`Own%` is the one column that changed **name**, not just position --
`Rstr%` on these three tabs, `ProjOwn` on `EdgeRaw`, both became one
shared `Own%` in Phase 6, Part 2 (a shared spine can't have a column that
means the same thing but is spelled differently per tab). `Leverage`
moved out of DECISION into the new CEILING DETAIL group in that same
pass (Part 7.1) -- it's no longer on the visible spine. `Venue` moved out
of IDENTITY into WEATHER -- demoted the same as everything else off the
spine, deliberately not gridfathered into IDENTITY just because it used
to sit there. Phase 6, Part 7.9 made three further changes: `OwnPct`
(which used to sit in CEILING DETAIL) is dropped entirely, not just
moved -- its only consumer anywhere in the codebase was the Leverage
formula, verified by grep before removing; `LevBasis` renamed to
`OwnStatus`; and `Flag`/`Flags` split for real (verified live that `Flag`
already held every matching condition, not the single first-match value
originally assumed) -- `Flags` (everything that fired) took `Flag`'s old
spine slot, and `Flag` (just the single highest-priority token) moved
into INTERNAL beside `Id`, hidden, kept only because other
formatting/filtering logic keys off it as a boolean value.

`PlayerPoolRaw` is exactly this, 44 columns (37 through Part 7.4 -- see
CONTRIBUTING.md's changelog for that history; Part C, C5 then added
`AggPts`, one more, to 38; Part C, C6 added the `USAGE` label and `Snap%`,
two more, to 40; Part C, C7 added `Pace`/`PROE`/`Expl%`, three more, to
43; GPS added `ModelImplied`, one more, to 44; Round 5 item 5c removed it again, to 43, and item 9 added `OppEPA`, back to 44). `Player
Pool` inserts `Edge ↗` (A3) right after `Opp.` (i.e. right after
IDENTITY, since `Venue` no longer sits there) and appends
`Overflow`/`Used`/`In` near the end, and (actions round, 2026-10-09) **`Pool` is the FIRST column**, left of `Name`, moved from the far right by `dfs setup reorder-columns`
(49 columns; the hidden `Added` column is retired: `sheet_pool_control.retire_added_list`, which refuses to delete it while it still holds a name). `Used`/
`In` are Phase 5B. `Source`, which used to sit right before `Edge ↗`
in that same spot, was removed entirely in Week 3 feedback (A4,
2026-09-22) -- Sam had no use for it. `Lineups` inserts `% of Cap` (renamed from `% of
Own` in Part 7.9, `% of Rstr` before that in Part 2) immediately after
the full spine, then `Issues`, then the two lineup-metrics columns
(`Games`, `Min Unique`, see above), then `Edge ↗` (A3), before the
collapsed groups begin (49 total). (The simulator's four numbers had columns of their own here between 2026-10-08's
V3 round and the usability round; they now sit on the Total rows, see below.)
Lineups also groups
`O/U`/`Spread`/`Team
Implied` (Phase 5D) behind their own +/- control, same idea as the
Game/Ceiling detail/Movement/Weather zones above -- see below. Column
letters aren't given here on purpose -- they move whenever a new column
is inserted (most recently A3's "Edge ↗"); `sheet_columns.py`'s own
lists are the only thing anything in this codebase actually depends on.
`ValAdj`/`CeilVal`/`Avail`/`Flags`/`GameEnv`/the whole CEILING DETAIL/MOVEMENT/
WEATHER zones (all but `Venue`, which is native) plus hidden `Id`/`Flag`
are linked from `EdgeRaw` by `dfs setup link-edge`
(`sheet_links.LINKED_EDGE_COLUMNS`); everything else in the table above
is native to the tab itself. Unlike Phase 3's grammar, `Leverage` is now
itself inside a collapsed group (Ceiling detail) rather than always
visible -- the whole spine-and-groups redesign's point is that nothing
off the spine stays permanently uncollapsed, `EdgeRaw`
included (see CONTRIBUTING.md's Part 2 writeup for the one deliberate
exception this overrode).

This is recorded explicitly here because it's the one thing that's
already drifted once before Phase 3 existed: two sheets built from the
same source (the live sheet and an older copy of the template) ended up
with `Venue`/`Ceil` in different positions after independent hand-edits,
while each stayed internally consistent -- nothing caught it until a
cross-sheet audit compared them directly. Phase 3 exists specifically so
this reorder happens once, to a designed order, rather than needing to
happen again piecemeal (the designed order originally included headroom
for a `SoS 1..4` placeholder block, since removed -- see Phase 5, Section
I in CONTRIBUTING.md's changelog). `dfs
doctor` checks the columns each sheet's formulas actually depend on
(`EdgeRaw`'s header, every `LINKED_EDGE_COLUMNS` name present exactly
once on each of these three tabs, header repeats) but does not check the
NATIVE columns' relative order, since nothing breaks if it moves as long
as both sheets move together. If you ever reorder these again, update
this table and `sheet_columns.py` together.

### PlayerPoolRaw

The sheet's own hub tab: one row per player, aligned 1:1 with `DkSalClean`
(row 2 here = row 2 there), pulling from every raw tab so `Player Pool`
and `Lineups` only ever need one VLOOKUP target. **This is the tab where
the Phase 8 formula-corruption bug happened** (see CONTRIBUTING.md): its
own formulas used hardcoded column-index integers into `TFFBOptoRaw` and
elsewhere, which don't auto-update if a column gets inserted upstream. Since
December 2026 (`dfs setup header-lookups`) they find each column by its
header instead: `INDEX(<tab>, MATCH(<key>, <key column by header>, 0),
MATCH("<header>", <header row>, 0))` (`sheet_literal_lookups`), and so do
oddsFinal's three lookups into `oddsraw` (by row 1, `Cover` / `Total Points` /
`Team Points`, keyed on row 2's `Team`) and SoSComb's five into the SoS tabs
(`Rank` by `Team`). SoSComb's row 2 (the typed numbers 1-6 the old
`OppPosRank` read) is no longer read by anything.

| Column | Source |
|---|---|
| `Name`, `Pos.`, `Team`, `DK Sal` | `DkSalClean` (this week's slate, row-aligned). |
| `O/U`, `Spread`, `Team Implied` | `oddsFinal`, by team (its `O/U` / `Spread` / `Implied` headers). |
| `Opp.` | `DkSalClean`. |
| `Venue` | `TFFBOptoRaw`, looked up by Name (DST rows look up against `TFFBOptoRaw`'s Team column instead of Name, since DK's DST name doesn't match TFFB's own Name field for DST -- the same mismatch `EdgeRaw` fixes at its source instead). |
| `OppPosRank` | `SoSComb`, how easy his matchup is at his position: looked up by his own `Team` and the position's header (`sheet_literal_lookups`), because TFFB's row for a team is the defense that team faces. Keyed on `Opp.` from 2026-09-16 to 2026-12-31, which was wrong; `dfs setup header-lookups` corrects a sheet that still has it. |
| `Pts`, `Ceil` | `TFFBOptoRaw`'s `ProjPts`/`Ceiling`, same DST special-casing as `Venue`. |
| `Val` | `Pts / (DK Sal / 1000)`, computed in-sheet (independent of `EdgeRaw`'s own `Val`, though they should agree). |
| `Own%` | `TFFBOptoRaw`'s `ProjOwn`, already a 0-1 fraction here (unlike `EdgeRaw`'s own `Own%`, which needed a Part 2 rescale to match -- see EdgeRaw's column docs above). |
| `AggPts`, `vs Price`, `ValAdj`, `CeilVal`, `Avail`, `Flags`, `GameEnv`, `Pace`, `PROE`, `Expl%`, `OppEPA`, `GameID`, `TmRank`, `Stadium`, `Roof`, `Wind`, `Snap%`, `ImpliedMove`, `TotMove`, `SpdMove`, `GameStart`, `Id`, `Flag`, `CeilPct`, `Leverage`, `OwnStatus` | **Linked from `EdgeRaw`** by `dfs setup link-edge` (VLOOKUP by Name) -- see EdgeRaw's own column docs above for what each means (`Venue`, listed separately above, is native, not linked, despite sitting in the same Weather group). Interleaved into their designed zones (see the canonical column order above), not appended -- Weather (`Venue`/`Stadium`/`Roof`/`Wind`), Usage (`Snap%`, Part C, C6), Movement (`ImpliedMove`/`TotMove`/`SpdMove`/`GameStart`), and Ceiling detail (`CeilPct`/`Leverage`/`OwnStatus`) are each grouped so they can be collapsed from the sheet UI; `Id`/`Flag` are hidden outright, not grouped. `AggPts`/`ValAdj`/`CeilVal`/`Avail`/`Flags`/`GameEnv`/`Pace`/`PROE`/`Expl%`/`OppEPA`/`GameID`/`TmRank` stay on the visible spine/Game zone. `AggPts`/`ValAdj`/`GameID`/`TmRank`/`Snap%`/`Pace`/`PROE`/`Expl%`/`OppEPA` are linked (not native, unlike `Val`) since each is a whole-slate computation or external join, not a per-row formula. |

### Player Pool / Lineups

**Alignment (one rule, 2026-10-02):** text sits left, numbers sit right, and a column's header
sits the same way as its data. Coloured pills and icon links stay centred, header included
(`Avail`, `Flags`, `Venue`, `Pool`, `OwnStatus`, `Edge ↗` and the GAME / CEIL / MOVE / WX /
USAGE label columns). Which columns are numbers comes from `sheet_style.FIELD_FORMATS` (plus
`Used` and the hidden `*%ile` helpers), never from the values currently in the cells, so a
column that is blank today aligns correctly when it fills (`sheet_style.column_alignment`).
`Issues` is text with chips and is left like any other text. Applies to PlayerPoolRaw too.

**Lineups and Player Pool in one window (audit item 1; reworked in the usability build's PR C, 2026-12-10):** `vs Price`,
`CashOwn` and `GppOwn` sit right after `CalPts` on both tabs (`sheet_columns.BUILD_COLUMNS`, inserted by `dfs setup
build-columns`, looked up on EdgeRaw by player and column **header**, so they follow any move there). `Player Pool` shows
`Pool`, `Name`, `Pos.`, `Team`, `Opp.`, `DK Sal`, `CalPts`, `vs Price`, `CashOwn`, `GppOwn`, `Ceil`, `Used`; `Lineups` shows
`Name`, `Pos.`, `Team`, `Opp.`, `DK Sal`, `CalPts`, `vs Price`, `CashOwn`, `GppOwn`, `Avail`, `Issues`
(`lineup_columns.POOL_VISIBLE` / `VISIBLE`; both under 1,190 px). A sheet without the three columns keeps the earlier fold
(`LEGACY_POOL_VISIBLE` / `LEGACY_VISIBLE`). **Player Pool's spare empty rows are folded too** (`dfs setup pool-rows`,
`sheet_pool_rows`): three blank rows stay open under each position's last player (never fewer than six rows a block; a position with no player yet is not folded), a sync
refits the fold, nothing is deleted, and if a player lands in a folded row the blank row under his block says "N hidden:
press the + at the left". On both, every other column is folded into a collapsed column group, found by header, never by letter
(`lineup_columns.LINEUPS` / `POOL`, `fold_runs`), **one level deep**: the GAME / CEIL / MOVE / WX / USAGE label columns
stay visible and each zone opens with the single + on its label (`set_column_group_control_before`); the columns
between zones open with the + above them. The hidden helpers after USAGE (`Id`, `Flag`, the `%ile` columns, `Player
Key` / `Overflow`) share USAGE's group. CEIL on Lineups is split around `Leverage` (two groups, each with a +). `dfs
setup lineup-columns` and `dfs setup pool-columns` apply it (idempotent, flatten an older nested fold, read it back);
`dfs setup link-edge` / `reorder-columns` re-apply both, since they rebuild the tabs' groups. Display only: no column
moved, renamed or deleted. PlayerPoolRaw is unchanged.

Where you actually build lineups. `Lineups` is still typed: type a
player's name into the `Name` column of a roster slot, and every other
column VLOOKUPs off that name against `PlayerPoolRaw`. `Lineups` repeats
a 9-row roster block (QB, RB, RB, WR, WR, WR, TE, FLEX, DST) once per
lineup you're building, each with its own **totals row** directly below
it (Salary, Pts, Ceil and Own% summed, `Total` labeled at `Opp.`'s
column -- Fix 2.4; `dfs setup polish` writes this via `sheet_style.
polish_lineups_totals_rows`), and one more row directly below THAT
holding `Remaining` (Week 3 feedback, A8, 2026-09-22: Sam wanted it
"under the total, not off to the side" -- previously stranded at
`Venue`'s column with its own label at `Val`'s, both now cleared as
dead) -- value and label both sit in the SAME two columns as `Total`'s
own (`DK Sal`'s column for the number, `Opp.`'s for the label), one row
down. That same new row also holds the average remaining salary per
UNFILLED slot, in `Pts`'s column (otherwise dead there): `=IF(COUNTBLANK
(<9 slots>)=0,"",<remaining>/COUNTBLANK(<9 slots>))`, blank once the
lineup is full rather than a divide-by-zero error. Both are plain,
directly-referenced formulas now, not `INDIRECT`-built ones -- an
earlier version of the average-remaining row was documented as reading
its own totals row via a hardcoded `INDIRECT("E"&(ROW()-1))`, one of the
`moveDimension`-can't-retarget hazards `CLAUDE.md`'s central-hazard
section warns about, but verified live (2026-09-22) that no such
formula actually existed on either sheet -- `sheet_style.
polish_lineups_remaining_per_slot_helper`, the function meant to keep it
correct across a reorder, only ever repaired an EXISTING `INDIRECT`
cell and silently no-op'd every time it ran, since there was never one
to find. Replaced entirely by the direct-reference version above (no
more `INDIRECT`, no more hazard class to guard against here).
`weekly_reset.LINEUPS_TOTALS_ROWS` names the totals row for each block;
the Remaining/average-remaining row is always the one directly below it.

`Player Pool` (A3) has a one-row control strip pinned at the top (rewritten in the actions round): `A1` is a **type dropdown** (`Cash` / `GPP`, default `Cash`; it resets
every week), `B1` (the Name column) the box itself, a live type-ahead search (`ONE_OF_RANGE` validation, non-strict) against `EdgeRaw`'s own `Name` column that reads "Add a player: type a name" while empty (Week 6 fixes: it used to be a label in `B1` with the box in `C1`), and a hidden helper in the
`Id` column of that row holds what the typed text resolves to ("kenneth walker" becomes "Kenneth Walker III"; the sheet's own name resolver). Picking a name sets that player's EdgeRaw
`Pool` to the type and puts the hint back: the bound Apps Script does it the moment the cell is edited (`docs/APPS_SCRIPT.md`), and `dfs sync` does the same for a name left in the box
(`sheet_pool_control.add_typed_player_to_pool`), since an API write never fires the script. This replaced a separate `Pool Picks` tab (removed -- see `CONTRIBUTING.md`'s A3 changelog
entry); the real header sits at row 2.

`Player Pool`'s `Name` column is **not typed** -- it's a `SORT(UNIQUE({...}))` formula per position block that reads **EdgeRaw's `Pool` ticks alone** (the box and the old `Added` list no
longer feed it): whichever players have a non-blank `Pool` value on `EdgeRaw` (see EdgeRaw's column docs above). `Edge ↗` (right after `Opp.`) is a `HYPERLINK` jumping straight to that
player's row on `EdgeRaw`. A `Source` column used to sit here too -- removed entirely in Week 3 feedback (A4, 2026-09-22); Sam had no use for it.

**Removing a player.** Clear his `Pool` cell (Delete): he leaves the pool and the block refills without him. (Before the actions round the only ways were the `Edge ↗` link plus EdgeRaw's Pool, or
`dfs pool remove`; both still work.)

**`Added` (retired, actions round 2026-10-09).** The hidden 50-row list that used to accumulate every name typed into the box (Week 3 feedback, A6) is gone: the box sets EdgeRaw's `Pool` directly, so
nothing needs accumulating. It was empty on the template and on Week 5 when it was removed.

`Pool` (column A) is the control: a Cash / GPP dropdown over a formula that reads that player's `EdgeRaw` `Pool` value by the `Id` in its own row (so it stays right when the Name spill reflows;
the bound Apps Script puts the formula back after an edit). `Used`/`In` (Phase 5B,
appended past `Pool`) answer the one thing a second browser window can't
on its own: `Used` is a plain `COUNTIF` of how many of THIS WEEK's
`Lineups` roster this player (against the whole of `Lineups!A:A`, so a
repeated sub-header row's literal "Name" text can never be mistaken for a
pick); `In` lists WHICH ones (`L1, L3, L7`), one `TEXTJOIN`'d term per
`LINEUPS_NAME_BLOCKS` entry, generated in Python from that constant
(`sheet_pool_usage.py`) rather than hand-typed. `Used` is colour-scaled
like every other count on the tab (zero unstyled -- an unrostered pool
player is normal, not a low value on a scale). The block fills in sorted by **Pool tag group, then Salary descending**
within each group (Part 7.10) --
`Cash`, then `GPP`, per `sources.edge.POOL_TYPE_SORT_ORDER` -- not alphabetically, and
not the dropdown's own `POOL_TYPE_OPTIONS` order; the control cell's half
looks its own Salary, Position AND Pool tag up against `EdgeRaw` by name,
since it carries none of its own, and a typed name with no matching
EdgeRaw tag sorts after every real tag rather than into an arbitrary
position. See `docs/CALCULATIONS.md` for the formula mechanics. Capped at
the block's rows (`weekly_reset.PLAYER_POOL_NAME_BLOCKS`: QB 17, RB 22,
WR 27, TE 17, DST 20; DST grew from 12 on 2026-12-06 into the blank rows
under it, no row inserted). When the players plus the separator
row between Cash and GPP would run past the block's rows, the separator is
dropped (one list in the same order) rather than cut a player (Sheet
repairs Part 2: the separators used to push the last players out). The
`Overflow` column (near the end, before `Used`) holds one warning per
block, at the block's first row only, when the pooled players (the same
deduped union, so a player in both sources counts once) outnumber the
block's rows; its cap and the Name formula's come from one function
(`sheet_pool_formulas.block_cap`), and `dfs doctor`'s `pool-blocks` check
fails a block whose two caps differ, an Overflow cell left at any other
row, or a block row without its Pos. label or Pool formula.
`dfs setup pool-blocks` (dry run unless `--write`) puts all of that
right on an existing sheet. EdgeRaw always has every pooled player.
`Player Pool`'s own `Pool` column gets a light per-tag tint, the page's colours (Cash blue, GPP purple)
(`sheet_style.POOL_TAG_TINTS`) so the two sort groups read as bands at
a glance, not just by scrolling and reading the text. Every other column
still VLOOKUPs off `Name` the same as before. `Player Pool` is protected
everywhere except the Pool column and the add-a-player box
(warning-only, `dfs setup protect`) -- nothing else is meant to be
typed into directly. See `sheet_pool_control.py`/`sheet_pool_formulas.py`/
`sources/edge.py` for the mechanism and `CONTRIBUTING.md`'s changelog for
the block-resize and A3 history.

Columns mirror `PlayerPoolRaw`'s, pulled the same way, plus the same
linked `EdgeRaw` block at the far right (`dfs setup link-edge`).
`Lineups` additionally has `% of Cap` (renamed from `% of Own` in Phase 6,
Part 7.9, `% of Rstr` before that in Part 2) -- this pick's `DK Sal` as a
share of the **salary cap** (`config.toml`'s `[lineups] salary_cap`), not
of the lineup's own running total. Part 7.9 corrected both the name and
the denominator: Sam confirmed the intended meaning is cap allocation,
and the old running-total denominator lurched as slots filled (three
players in, each read ~33%) -- see `docs/CALCULATIONS.md`. Also a
per-lineup salary-remaining row. Each
lineup block's `Name` column (the only typed column on the tab) has a
live dropdown validated against `PlayerPoolRaw`'s real Name column
(non-strict -- a warning, not a hard block) so a typo doesn't silently
propagate as `#N/A` across the whole row; everything else on the tab is
protected (warning-only) except each lineup's Cash/GPP marker (column A of its Total row, exempt since 2026-10-17;
`sheet_protection.lineups_unprotected_ranges`, and `dfs doctor` checks it).

**Player Pool's top row** (`sheet_proof`, written by `dfs setup polish` and every `dfs sync`) says how good each of `CalPts`,
`vs Price`, `ValAdj`, `Ceil`, `Own%`, `Flags` and `Edge` has been, above its column; CalPts' record comes from the latest close. Its cells are
marked by a note starting `PROOF ·`, and a cell typed by hand is left alone.

`Lineups`' `Issues` column (right after `Flags`, `dfs setup polish`) is a
per-lineup guardrail: on each roster slot, `DUPLICATE` if that name
appears twice in the same lineup, else that pick's linked `Avail` flag
(`OUT`/`IR`/`Q`) if it has one; on the totals row, `OVER` the salary cap,
`INCOMPLETE` (fewer than 9 picks), Part 7.4's two stack-rule violations
(`DST/QB` -- your rostered DST is playing against your own rostered QB's
team; `RB/GAME` -- more than one rostered RB shares a game), any
combination of those additively (e.g. `"OVER $500 RB/GAME"` -- a real
violation is never silently masked by an unrelated one), or `OK`. The
two stack checks need `Pos.`/`Team`/`Opp.`/`GameID` all linked -- they
degrade gracefully (skipped, exact prior behaviour) otherwise, never
blocking the cap/completeness check from running. `sheet_style.
polish_guardrails` finds every one of these columns by header name,
never a hardcoded letter -- see CONTRIBUTING.md's Phase 3 changelog
entry for the incident that happened when it didn't. See
`docs/CALCULATIONS.md` for the formula mechanics.

Right after `Issues` sit two lineup-metrics columns
(`sheet_lineup_metrics.py`), one value per lineup on its own totals row:
`Games` (distinct games represented) and `Min Unique` (the smallest count
of this lineup's own picks absent from some other lineup -- how
different is your MOST similar other lineup). `Stack`, `Bring-back`,
`Own% Used` and `Sub-10%` were removed in Round 5 item 1c. See `docs/CALCULATIONS.md`
for the exact formulas. `Exposure`'s own header row (K1:P1) carries the
portfolio-level counterpart: `Distinct QBs`, `Shared QB?` (Yes/No), and
`Distinct games`, across the whole lineup build rather than one lineup.

**The lineup simulator and the Cash/GPP marker (usability round, 2026-10-08).** Each lineup's **Total row** now carries the four
outcome numbers up front, in four columns that are blank there: `vs Price`, `Avail`, `Flags`, `Edge`
(`sheet_lineup_sim.SIM_SLOT_HEADERS`: the one place the position lives; every reader, the writer, the notes row, the labels and
`dfs doctor`'s `lineups-scoreboard` check find them by header, `sim_slots`). **Moved 2026-12-12** (the Total row's `CashOwn` and `GppOwn` now sum the nine players' ownership, like `Own%`; `TOTAL_SUM_HEADERS`) from `vs Price`, `CashOwn`, `GppOwn`, `Avail`, and 2026-12-10 before that from `Val`, `ValAdj`, `Hit3x%`,
`Boom%`, which are folded now (a sheet without the build columns keeps them there, `LEGACY_SLOT_HEADERS`). The Total row's
`CalPts` is the lineup's running total (blank while a typed player has no number), the Remaining row's `CalPts` the average
salary per open slot, and the Total row's `Pos.` repeats `Issues` so it shows without scrolling. Small labels on the **Remaining row** under them: `Typical`, `Big night` (the simulated median and 90th-percentile score),
`Cash chance` (the Week page's own words: the band `under` / `coin flip` / `lean` over how many of the scored cash builds
cashed, never a percentage; **green at `lean`**; `no band` where the page gives none; it was `Cash %`) and `Top 1%` (since Round F
the chance it reaches the large-field **top-1% line**, the field's average + 63.2, which moves with the slate; an average entry has about 1%, so it is **green at 2% or more**, twice that; a lineup marked Cash shows a dash; `[sim] gpp_target`, default 190, is the FIXED line used by `--fixed-lines` and before ownership publishes, when the number is the chance of reaching it; `docs/SIM.md`, "Relative lines"). The label was `190+ %` until Week 6 (it followed `gpp_target`); the four were `Median`, `p90`,
`P(cash)` and `P(190+)` until the Week 6 round (renamed: Sam did not know what they meant). They are written by
`dfs sync` (Python, `sheet_lineup_sim.py`; not formulas). The old far-right `Median`..`P(190+)` columns were retired
(`sheet_reorder.retire_lineup_sim_columns`, a real column delete) and the **portfolio line** moved to the Board's Pool summary.
**Column A of every Total row is the lineup type marker**: a pale-yellow dropdown, `Cash` or `GPP` (blank = both). The number that
matches the type is drawn bold in deep blue, and `dfs lineups late-swap` reads the marker as that lineup's default `--goal` (the
flag still overrides it; both deltas are still shown). The cash line is the median of every typed `Cash Line` in Results this
season (read only; the cash chance label's note and the Board's portfolio line say which, e.g. "cash line 141.3 (season median, 4 weeks)"). 20,000 draws with a fixed seed, so the numbers do not move between syncs unless a lineup does; all built lineups
are simulated together (a player in two lineups is one random variable). A lineup with a blank slot or a name EdgeRaw does not know
stays blank. Not conditioned on games already played. Method: `docs/SIM.md`. The Apps Script's "Clear Lineup Names" never touches the
Total or Remaining rows, so the markers survive it.

**Lineups `Issues`.** It says what is broken. Per player row: `DUPLICATE`, or his `Avail` flag. On the Total row: `OVER $n`,
`INCOMPLETE n/9`, `DST/QB`, `RB/GAME`, or `OK` (it clips at the 110 px Issues width, which Sam kept: every Issues cell has a note
listing the full warnings of its kind, a roster row, the FLEX row or a Total row, as static text). On the row **under** each Total
row, in grey after `notes:`, are the things to weigh that break nothing: `Weak for cash: under` (a lineup marked `Cash` whose cash
chance reads `under`), `Chalk:`, `Overused:`. On the **FLEX row**: **`Move Puka Nacua to FLEX (plays SNF)`** when a player of
the flex position (the one position with a player more than its own slots hold) kicks off later than whoever is in FLEX. It stays quiet
on a tie, when a kickoff is missing, and once either player's game has started (it reads `NOW()`, so the workbook's time zone must be
`America/New_York`, the zone TFFB's kickoffs are written in). Rule and edge cases: `docs/CALCULATIONS.md` "The FLEX rule".

**Header notes (Week 6).** Every header on EdgeRaw, Player Pool, Lineups, the Edge Finder (every header row), the Board's tables and Model
Check carries a hover note. They all come from one registry keyed by header text (`sheet_column_notes.py`: `player_tab_notes()`,
`edge_finder_tab_notes()`, `BOARD_NOTES`, `MODEL_CHECK_NOTES`). Every apply **replaces** the row's notes (`SheetsClient.set_row_notes`, one
request per row), so a note a column move left behind is cleared, and column A of row 1 keeps the tab's own note (`TAB_NOTES`).
`tests/test_sheet_column_notes.py` fails when a header has no note or a note mentions a removed feature (`REMOVED_FEATURES`).

**Colours on Lineups' Name / Pos. / Team cells.** Plain white (the pale-yellow "you type here" fill on Name and
the per-position tint on Pos. were dropped on this tab only; every other tab keeps them) unless the lineup has a
correlation, which `sheet_lineup_tints.py` shows with a soft tint: **blue** = your QB, every player on his team
and that team's DST (the stack); **amber** = non-DST players on the QB's opponent (bring-back); **lavender** = 2+
non-DST players from any other game, or a DST together with its own team's players (a team that wins comfortably
feeds its RB and its defense). A DST that faces one of your players (including your own QB) is a negative
correlation and is never tinted. The three rules cannot overlap (`sheet_lineup_tints`' module docstring says why),
and a red guardrail or typo-guard warning still wins over a tint.

`Lineups`' real header sits at row 1. It didn't always -- a "pool deck"
(frozen rows above the header holding a sortable/filterable window into
Player Pool) occupied that space from 2026-09-06 to 2026-09-16, resized
twice, then removed entirely after a week of real use: Sam found it "a
pain" and, on the one piece worth keeping (a "where is this player"
jump), "doesn't get me much. Cut it." Player Pool's own colour scales/
chips/`Used`/`In` columns (below) now cover the browsing job the deck
existed for. See CONTRIBUTING.md's changelog for the full history (the
one-time `dfs setup remove-pool-deck` repair was removed in Nov 2026).

`dfs lineups clear` wipes `Lineups`' typed-in `Name` columns (and
`DK Upload`, below) at the start of a new week. `Player Pool`'s
`Name` column is skipped -- it's a formula now, not a typed value, and
the actual per-week state (which players are ticked) lives in `EdgeRaw`,
which `dfs sync` already rewrites every week regardless.

On gameday, `dfs lineups late-swap` reads every built lineup's `Name`
column here directly (not `PlayerPoolRaw`, not `DK Upload`) and checks
each rostered player's real kickoff time (`EdgeRaw`'s `GameStart`) against
now: locked players are left alone, and for anyone not locked yet it shows
current `ProjPts`/`Leverage`/`Flags` plus the best still-open alternatives
at that slot, so a late swap is a read of one report instead of manually
cross-referencing kickoff times against your roster.

## Synced / output tabs

### SoSQB / SoSRB / SoSWr / SoSTE / SoSDef

Strength-of-schedule rankings from The Fantasy Footballers' FootClan
Strength of Schedule page -- automated by `dfs sync` (sources `sos_qb`/
`sos_rb`/`sos_wr`/`sos_te`/`sos_dst`, `sources/tffb_sos.py`) as of
2026-09-16; previously hand-pasted. Reuses the same `dfs auth tffb`
session `projections` already depends on -- no separate login. Header is
`Team | Team.1 | Rank | FPA | Opp` (5 columns; the source has no `PAE`
field, and the old `Week N`/`Week N Opp` labels are gone since the sync
always reflects whatever week is current -- no header text to go stale).
`Rank` is colour-scaled REVERSED (a low rank is the good matchup here --
`Player Pool`/`Lineups`/`PlayerPoolRaw`'s own `OppPosRank` is banded on the rank
itself, low = green, see `sheet_color_scales.FIELD_COLOR_SCALES`); `SoSComb`
combines all five into one lookup table keyed by team and position
(`VLOOKUP`ing each tab's column C, unaffected by the header/column
changes above since `Rank` stayed column C), which `PlayerPoolRaw`'s
`OppPosRank` reads. Verified live: 100% `OppPosRank` fill rate across
every real player on the pool once this was wired up.

**"Current week" here is deliberately not `nfl_calendar.current_week()`**
-- this reads TFFB's own page default (the lower bound of its own
"Weeks N-18" filter label) instead, since the two can legitimately
disagree by one week in the Tue/Wed window between one week's Monday
night game and the next week's Thursday kickoff (`nfl_calendar`'s
definition is correct for ITS OWN uses -- contest-history week-sorting,
line-movement baselines -- just not this one). See `tffb_sos.py`'s own
module docstring for the live-verified specifics.

### Board

Landing tab, built/rebuilt by `dfs setup build-views` (`sheet_views.build_board`, styled by `sheet_style.style_board`). **Board = the
games, the stacks and where your pool stands; the Edge Finder = the players** (usability round, slice 4, 2026-10-08: the per-position
leaders, punt finder and "This week's edges" text panel were removed; the Edge Finder's cash/GPP sections and Punt plays cover
them; the Chalk map was kept and rebuilt on real ownership). **Column A is the Pool gutter** (actions round, 2026-10-09): on a player row of the Queue, Pool check or Chalk map it is the live `Pool` cell and its
Cash / GPP dropdown (about 70 px, pale yellow); on every other row (Slate shape, Pool summary, Your stacks, Stack candidates, headers) it is blank, no fill and no
dropdown. Every table starts in column B. Banner (rows 2-3): row 2 is ONE live line in B (`Games 11 · Highest total DET / ARI 54.5 · Max wind 17.1 mph · Injuries 13 out / 68 IR / 52 Q`, plain bold: a formula cell cannot hold rich text, and four label / value pairs ran off a laptop screen), then the ownership note. Six
collapsible row sections, all open by default, in this order (Sam's call):

1. **Slate shape**: games ranked by total (formulas), with Fav, Spread, Pace, PROE, Expl%, GameEnv, Wind, a Shootout flag and GPS. The 16 reserved rows below the last game are **hidden** (`sheet_views.size_slate_shape`, run by polish and every edge sync), so the section is as tall as the slate.
2. **Queue**: pooled players whose numbers changed since the last sync (`dfs sync --live` writes it from `live_diff.diff_queue_changes`; a
   formula cannot see yesterday's values). Every row is a player row: a live `Pool` dropdown, the player, the reason, and a hidden `Id`. The
   rows it does not use are **hidden**, so "no changes" is one line, not twenty empty rows (`sheet_views.apply_queue_visibility`). The Pool dropdown is on the player rows only; the "no changes" line has none (`apply_queue_pool_dropdown`).
3. **Pool check** (live formulas): pooled players whose numbers went bad, each with its reason and a `Pool` cell, so clearing it (Delete) removes him. Triggers:
   listed OUT / D / Q / IR, `Bust%` in the top quartile of his position's rosterable pool, `CalPts` at least 2.0 below `ProjPts`, a `FADE↓` chip.
   Empty states: "Tick players into your pool to see this." / "Nothing in your pool looks worse than when you added it." Up to 10 rows.
4. **Model likes, not in your pool** (`BOARD_LIKES_*`; **the Week page's "data likes" list since the usability audit's fix 3, 2026-12**): the players the board's roles
   and the best `vs Price` at QB / RB / TE / DST like that you have not pooled (`week_likes.data_likes`: healthy, not a FADE↓, at most 3 a position, so at most 15), each with a live `Pool`
   dropdown and a soft-yellow name. Each sync writes the page's list into the Edge Finder's hidden favourites columns (`edge_finder_tab._likes_ids`, from the same edge.csv and
   cash core the page reads), Cash in `Q` and GPP-only in `R`; the Board is a formula over them that drops whoever is pooled, so a pick removes the row at once.
   One spill (Plan N): Cash first, then GPP, filled from the top with no blank rows, 18 rows of room; the hidden helper column beside the Id says which list. A Cash row's Why reads
   "Cash  ·  CalPts, vs Price"; a GPP row's "GPP  ·  N% to reach 4x salary". The row under the last player says "Fewer than 18 qualify: N Cash and M GPP; everyone else the data likes is in
   your pool." Empty state (first row): "Your pool already has every model favourite." Not proven better than your own pool (his pooled players beat CalPts 42%, the left-out favourites 41%).
5. **Pool summary** (live formulas, updating the moment you change the pool, no sync): a gap line ("Cash: need 1 more TE · GPP: enough to fill a
   lineup"), the **portfolio line** (lineups built, expected cashes, P(at least one cash), P(at least one Top 1%); written by the sync from the
   Lineups simulator), a per-position table (Pooled, Cash, GPP; Min / Max / Avg Sal; the cheapest play), and **Your
   stacks** (each pooled QB: how many of his team's WR and TE are pooled, and whether anyone from the opponent is, a bring-back). There are no
   per-position targets (Sam: a week may want 2 QBs or 5); the gap line says only what is missing to fill ONE DraftKings lineup (`sheet_views.ROSTER_MIN`).
6. **Chalk map** (`BOARD_CHALK_*`): the highest-owned players per position (`BOARD_CHALK_POSITION_ROWS`: QB 4, RB 8, WR 8, TE 4, DST 4 (Sam's choice)), sorted by `CashOwn` (2026-12-10: chalk is `CashOwn` of 30%+, `derived.CHALK_CASH_OWN`), nobody listed OUT/IR, with `Sal`, `CashOwn`, `CalPts`, `Hit3x%`, a live `Pool` dropdown and a hidden `Id`. One spill per position block; until ownership has published (EdgeRaw `OwnStatus` is not `real`) the first row says so and the rest stay blank.
7. **Stack candidates**: QB + WR1/WR2/WR3/TE1/RB1 for the 8 highest-total games (formulas).

Columns A-O visible; the hidden helper block past them holds the Slate shape join keys (GameId, Away, Home, a GPS check), each list row's DraftKings
`Id`, and the Pool check's per-position `Bust%` quartile cut (`sheet_views.BOARD_ID_COL`, `BOARD_BUSTCUT_COL`). The bound Apps Script acts on a `Pool`
cell by finding the nearest `Pool` header above it and the `Id` in that header row. Every EdgeRaw-derived section is regenerated against the CURRENT
`derived.EDGE_COLUMNS` layout every time `build-views` runs (`sheet_views._rng`/`_col`): re-run it after any EdgeRaw column reorder. Pool-derived
sections do the same against `sheet_columns.PLAYER_POOL_COLUMN_ORDER`. `style_board` also clears any stale format left by an earlier layout.

### Player and Compare (removed)

Both tabs, and the Player tab's hidden `PlayerCardRaw` / `PlayerCardRows`, were removed in batch F9 (2026-11-17):
nothing writes or reads them, no formula on another tab pointed at them, and `dfs doctor` reports any that are still on
a sheet as `retired-tab` until it is deleted by hand. One player in full is the Week page's player drawer (every source,
ownership, the last five games game by game, matchup, this week's prop lines, the signals with their record) and its
compare tray (`week_compare.SECTIONS`, the Compare tab's rows and directions); every number is also an EdgeRaw column.
Their last layout is on main at `1535519` and in `CONTRIBUTING.md`'s structural changelog.

### Cockpit (removed)

Removed in December 2026 (removal F10): nothing writes or reads the tab, and `dfs doctor` reports it as `retired-tab`
until Sam deletes it by hand (template first, then the live week). The last 90 minutes before lock are the Week page's Lock
view (`dfs week serve`; `docs/WEEK_PAGE.md`): what changed among your players, the inactives with their pivots, the
open slots with the last `late-swap` run's best change, and the checks before lock. The late-swap result is still kept
in `data/cockpit/late_swap.json` (`late_swap_store`; the folder keeps the old name). Every sync, `late-swap` and `week
new` save the Lineups tab's built lineups for the page (`cli._save_sheet_lineups`, live sheet only, never failing the
command); the Cockpit's refresh used to be what saved them. Its last layout is on main at `0b91565` and in
`CONTRIBUTING.md`'s structural changelog.

### Edge Finder

Visible tab right after `Board` (`sheet_style.WEEK_ORDER`), **written by Python on every `dfs sync`** (`edge_finder_tab.build_layout`
from the tables `edge_finder.enrich` saves under `data/current/edge_finder/` plus the weekly usage tables; written by
`sheet_edge_finder.write_tab`). Nothing is typed except the `Pool` dropdown. A template carries only the empty state
(`dfs setup build-views` creates it once and never overwrites a synced one).

**Columns (fixed across sections), actions round 2026-10-09.** `A` **Pool** (the player's pool state and its Cash / GPP dropdown: a formula, EdgeRaw's own tick found by his Id, that the bound
Apps Script `apps_script/Code.gs` puts back after an edit; clear it to remove him, see `docs/APPS_SCRIPT.md`), `B`-`E` Name, Pos, Team, Salary, `F` **Own%** (blank until
ownership publishes; a 0-1 fraction shown as a percent), `G`-`L` section-specific (named by each section's header row; a section's `Edge` chips always sit in `L`, with any
unused slots blank before it), `M` **Do** (a verb), `N` **Why** (last visible, about 60 characters, a reason the row does not already show: `TFFB bias on QBs $4.5-6k`, `Sleeper and FantasyPros both higher`, `targets up 2.2+/game (usually fades back)`, blank rather than repeat CalPts / ProjPts; the **full
reason is the cell's note**, hover to read it; it overflows right), `O` **Id** (his DraftKings id, hidden: the script and every formula find the player by it, never by name) and `P`
(hidden: the key of the row group that starts on the next row). Pool and Name stay frozen (Sam works split-screen): every title, sub-header, note and status row therefore has a SHORT label in A (it overflows into the empty B, inside the frozen pane: `CASH CORE`, `RB · top 10 of 32`, `Thin week at RB`, `Note`) and its longer description starting in column C, which overflows right freely; a description over about 135 characters continues on the next row. Widths (`sheet_edge_finder.fit_widths`): Pool 70, Name 155-170, Pos 44, Team 48, Salary 64, Own% 60, five slots 64 (each may grow to 84 when a real value is cut), Edge (cap 140) and Do (cap 160: the 140 first asked for cut "GPP leverage ★ (Proj ▼)") the width of their longest real value, Why 220-300, Pool through Why within about 1,270 px. The per-row `↗` link and the `Set` column are gone. There is no `Games` column: a row
built on fewer than 3 games is muted and its Why says "2 games". **Do** shows "In pool (Cash)" instead of its verb whenever the player is already pooled (a live formula, no sync).
Column widths are fitted to the written content (`sheet_edge_finder.fit_widths`).

**Status lines (rows 2-5), in Eastern time:** "Stats through Week 4 · Injuries: practice reports only until Friday · Projections updated
Wed 10:46 pm ET"; the injury report's source, rows, final statuses and fetch time; "CalPts trained on Weeks 1-N"; the reminder to run the
final `dfs sync --live` about 90 minutes before kickoff, with the first kickoff.

**Top plays and the repeated headers (Week 6).** The first section is **Top plays**, the model's best plays at a glance, stacked (Cash block, then
GPP block; two blocks side by side would need about 1,700 px because every column below is shared with them): the Cash block lists, per position (QB 3, RB 5, WR 6, TE 3, DST 3 by `Hit3x%`), the rows whose Do is
`Cash add` first (the model's own picks: top 3 `Hit3x%` of a position with `Bust%` under its median), then **greyed `Next up` rows**, the best `Hit3x%` left in the Cash core, to fill the list (a `Next up` is never a pick
and never gets the Consider highlight; a grey row is either a `Next up` or a thin-evidence player, and the section's "What it is" line and the Name header note say so), the GPP
block the `GPP add` and `GPP leverage` rows (QB 3, RB 4, WR 6, TE 3, DST 3 by `Boom%`, with `Lev`). It uses the Do exactly as the detail rows show it (a `Proj ▼` chip
downgrades a `Cash add`, so that player is left out). **Top plays is the GPP view** (its title and "What it is" say so: Hit3x% and Boom% ranks, not proven; the pool list is the Week page's "data likes", which the Board's Model likes shows too). Hidden columns `Q` and `R`
(`edge_finder_tab.FAVOURITE_*`) hold the **data likes list** (`week_likes`, ids Cash then GPP, written by each sync; not the Top plays rows any more) for the Board's list and the Consider highlight. Sheets freezes rows only at the top of a tab, so **every position block after a section's first
repeats the section's column header** in the same dark bar, smaller (`Layout.repeat_header_rows`): the labels are never more than about 12 rows up. (The overflow groups and the
team groups do not repeat it.)

**Every capped list expands.** Wherever a list shows only its first rows (Leverage 5, Chalk 3, Punt 5, Disagreements 2 per direction, Beneficiaries 12 confirmed / 6 questionable, each R6 signal 8, each context token 6, Usage trends 8), the rest sit under a collapsed "▸ N more" row (click + to show; `_Builder.folded`, up to 40 per block), as the position blocks always did. Disagreements' fold holds only gaps of at least `GAP_WORTH_EXPLAINING` (0.5 pts) in the stated direction.

**Consider (soft yellow).** A player whose Do is `Cash add`, `GPP add` or `GPP leverage` and who is not in your pool has a soft-yellow Name, on the Edge Finder (from the row's own `Pool` and
`Do`), the Board's Chalk map and Model likes lists, and EdgeRaw (from the hidden lists above, read through `INDIRECT`: `sheet_consider.py`). It goes away the moment he is pooled; the lists
themselves refresh with each sync. Player Pool lists only pooled players, so nothing is ever yellow there. The `Name` header notes say so.

**Sections, top to bottom.** Each opens with a title bar (with an **All ↗** link to the matching EdgeRaw filter view on Cash core and GPP
upside) and a second line, "what it is · what to do".
- **Cash core**: per position, the rosterable, available players with `CalPts` at least the position median, best `Hit3x%` first.
  Columns `CalPts`, `Hit3x%`, `Bust%`, `ProjPts`, `Floor` (his 20th-percentile points, the cash-relevant number), `Edge` (there is no Rank column: the rows are in order and the sub-header says "top 10 of 32"). Do: `Cash add` (top 3 `Hit3x%` at the position AND `Bust%`
  below the position median) or `Cash option`. A **thin week** line sits under a position's header when the block's best `Hit3x%` is below
  the median best of earlier weeks (no history, no line).
- **GPP upside**: best `Boom%` per position; `CalPts`, `Boom%`, `Bust%` (took `CeilM`'s slot, 2026-10-17), `Lev`, `ValAdj`, `Edge` (`Own%` is column F). `Lev` = his `Boom%` percentile rank minus his `Own%` percentile rank within his
  position (the rosterable, available players), a signed whole number coloured within the position block; blank until ownership is out. Do: `GPP leverage` (`Lev` at least +25 AND `Boom%` in the top half of
  the position), `GPP add` (`Boom%` in the top quartile), else `GPP option`. A **★** is appended when his `Boom%` is top-quartile AND his ownership is below the position's median (the original definition, unchanged).
- **Leverage plays**: the top 5 per position by `Lev` among players with `Boom%` in the top half; `CalPts`, `Boom%`, `Bust%`, `Lev`, `ValAdj`, `Edge`. Do: `GPP leverage` or `GPP option`. A note says "Ownership not out yet; GPP leverage appears when it does." until `OwnStatus` is real.
- **Chalk to fade or eat**: the 3 highest-owned per position with `Boom%`, `Bust%`, `ProjPts` and `ValAdj`. Do: `Chalk: eat` (his `Bust%` rank in the position's bottom third), `Chalk: fade candidate` (top third), else `Chalk`. TFFB's ownership is a large-field projection, so it is
  directional for small-field GPPs and is ignored in cash: the Cash sections show `Own%` uncoloured and their Why never mentions it. Ownership never changes `CalPts` or any probability.
- **Price gap** (removed in the Dec batch, item 4: a dead signal; EdgeRaw keeps the `OPP$` columns, folded. As it was, after Punt plays, 2026-10-21): the top 10 rosterable, available players by `PriceGap` (at least +0.5 SD), all positions, each with the Pool cue left of the name, Own%, and `CalPts`, `PriceGap`, `xFP/$`, `TPRR~` (a proxy), `xFP trend`, `Edge`. Do: `Price check` (a look, not a pick). The block opens with a **Track record** line from Model Check ("Not proven: PriceGap ≥ +1 ran −0.58 vs CalPts, Weeks 4-6, n 66"; `results_signals.price_gap_record_line`, read from `data/results/opportunity_table_<season>.csv`, which `dfs results update` saves; blank until it has run), so the block reads as information, not an edge. Empty until a player has three games this season (Week 4). Shadow: Model Check's OPPORTUNITY PER DOLLAR scores it against CalPts.
- **Punt plays**: best `ValAdj` within $1,000 of each position's cheapest salary on the slate (top 5 per position). Columns `CalPts`, `ValAdj`, `Hit3x%`, `Boom%` (a GPP dart), `Floor` (a cash floor), `Edge`. Do: `Punt option`.
- **Projection disagreements**: largest |CalPts - ProjPts| per position, both directions; columns TFFB, Sleeper, FantPros, CalPts, Diff,
  `Edge`. Why splits the gap into the measured bias (the applied, shrunk amount, with its n) and the other sources. Do: `Look closer ▲` /
  `Caution ▼`.
- **Injury beneficiaries**: carries only (columns `CalPts` first, so you can see whether the bump is already in his projection, then `+Car/G`, `+xFP/G`, `Method`, `Priced?`, `Edge`); confirmed out (`Bump ▲`) only (a questionable back's beneficiaries were removed in the Dec batch: not proven); then **Absent regulars** as muted
  context (Do is blank: nothing to do, the section says so). No points are moved for targets.
- **Usage trends** (context, no chips): per position, the players whose last-3-games usage moved beyond R6's measured band against the 6
  games before (arrow thresholds in `models/research/trend_bands.json`; none for a player with fewer than 9 earlier games), one row per
  player (his biggest move; the others are named in Why), the first `TREND_ROWS_PER_POSITION` (8) shown and up to 40 in all, the rest in a collapsed "▸ N more" group like the other sections. Do: `Watch`. Last 3 / Earlier / Change are numbers, right-aligned and formatted by the row's metric (shares as `43%` with the change in points, `+9 pts`; WOPR to two places; per-game rows to one).
- **Matchups (context)**: a row per team reading `Matchup | Pos | Grade | Players` (every offense on the slate, softest first, the bottom 4 graded `Tough` (the `Soft` top-8 grade was removed in the Dec batch: not proven); the top 3 players by `CalPts` are named in one left-aligned cell that overflows right), the reasons and score in
  Why (the full text is the note). The team's players sit in a collapsed row group under it, which opens on its own small header over the standard player columns (`Pool | Name | Pos | Team | Salary | Own% | CalPts | Hit3x% | Boom%`), so their Salary, Own% and numbers carry the sheet-wide formats. Feeds nothing.
- **Context signals**: `FADE↓` (TE only; its `xFP/G` and `DK/G L3` are left uncoloured because a high DK/G against xFP/G is the warning there), `USAGE↑ USAGE↓` (RB carry share only), muted, unproven; then **R6 usage signals**, each of the 12
  as its own sub-block (who is flagged, the measured effect, the evidence tier). Every player row's Why also names the R6 signals behind his
  single `Proj ▼` / `Proj ▲` chip (`Proj ▼?` / `Proj ▲?`, grey, when only weaker evidence supports it), and Do shows it beside the one verb: `Proj ▼` downgrades "Cash add" to "Cash option (Proj ▼)", `Proj ▲` never upgrades ("Cash option (Proj ▲)"). Each R6 block opens with a small header naming its columns (`Read | CalPts | ProjPts`).

**Colour (polish round slice 3).** Every number column in every player section is coloured within its position block (the rows under one sub-header, team groups and overflow rows included; a block of one player has no scale), by one scheme: good-high (`CalPts`, `ProjPts`, `Hit3x%`, `Boom%`, `CeilM`, `Lev`, `+Car/G`, `+xFP/G`, `ValAdj`, `TFFB`, `Sleeper`, `FantPros`, `xFP/G`, `DK/G L3`, `Tgt/G`, `Car/G`) is white up to the median and then green; bad-high (`Bust%`) is white then red; `Own%` is white to orange (context, not good or bad); `Diff` is red / white / green around 0; a usage trend's `Change` is green when up and red when down. Not coloured: `Salary`, `Team`, `Pos`, text, a trend's `Last 3` / `Earlier` (a percent in one row, a per-game number in the next) and `Missed` (a count). The Board's Chalk map uses the same scale per position block. The rules are written with the tab (`edge_finder_tab._mark_colours`, `sheet_style.apply_block_scale`), so a sync rewrites them with the rows.

**Row groups.** Each section's body is a level-1 group; in Cash core, GPP upside and punt plays every rosterable player is written (up to
40 per position) and the rows past the visible count (QB 6, RB 10, WR 12, TE 6, DST 6) sit in a collapsed level-2 group under "▸ 34 more
RBs (click + to show)"; each matchup team has its own. The +/- toggles sit on the row above the group. **Your open/closed choices survive
every sync**: the sheet's own `rowGroups` are read before the rewrite and re-applied by group key (hidden column `P`); a key not seen before
gets the default (sections open, overflow and team groups shut).

Every conditional format is relative to its own cells; the probability colour is a gradient per position block (best green, never red).
No basic filter is set. Definitions: `docs/CALCULATIONS.md` ("Edge Finder", "Edge Finder tab"). Saved filter views on EdgeRaw: the original
four plus **Cash** (Avail blank, `Hit3x%` not blank, sorted `Hit3x%` high to low) and **GPP** (Avail blank, `Boom%` not blank, sorted
`Boom%` high to low); a filter view cannot hide columns, so `Boom%` and `Bust%` stay visible in both.

### Suggested

Written by `dfs lineups suggest` (`lineup_suggest.py`, `sheet_suggested.py`); created empty by `dfs setup build-views`, between Player Pool and Lineups in the tab strip, warning-only
protection except the lock and Name columns (see Iterate layout below). Three lines on top (what it is, the projection / pool sizes (every defense on the slate counts: a build may use ANY DST, pooled or not, never against its own QB) / cash line / GPP target / seconds taken, how to use a build), then one block per build,
all stacked, Cash builds first then GPP, each by quarterback (name A-Z) and then the highest `CalPts` total first, numbered 1..N down the tab (2026-10-17): a dark bar (`Build 4 | GPP | NO stack + NYG bring-back`), a column header (`Slot | Name | Team | Opp | Salary | CalPts | Kickoff | Own% |
Typical | Big night | Top 1%`; `CalPts` is the projection used), nine player rows in roster-slot order with the FLEX on the latest kickoff, and a Total row
(salary, projection, Typical, Big night and, a GPP build only, Top 1% green at 2%). **No Cash % column** (blueprint Phase A,
2026-11): one cash build by default, the Default (top projection); the status line ends with its band ("Default cash lineup: lean:
cash builds have cashed 14 of 25"), and an **OPEN SPOTS** block between the rules box and the first build lists its core and each
open spot with its candidates as differences (label in Slot, text in Team; read-only, never parsed back). It is rewritten from scratch each run and **never touches Lineups**:
**Lineup Tools > Copy builds to Lineups** (`Code.gs`) asks which builds (`1,4,6` or `all`, in the order typed) and copies each one's nine names into the next lineup block with no name in it, in block order, setting that block's Cash / GPP marker; it asks before it writes and then reports which build went into which lineup and which had no empty block left. How the
builds are chosen: `docs/CALCULATIONS.md` ("Suggested lineups"). `dfs sync --live` does not refresh it (Sam: only when he asks).

**Iterate layout (Week 7; Cash % dropped in Phase A).** Columns: `Slot | 🔒 | Name | Team | Opp | Salary | CalPts | Kickoff | Own% | Typical | Big night | Top 1%`, then two hidden helpers (`GameID`, `Yours`); every position derives from `sheet_suggested.COLUMNS` (`LOCK_INDEX`, `NAME_INDEX`, `TITLE_INDEX`), and Code.gs v7 keeps copies a test compares. A build's bar is `Build N | Cash/GPP (over the lock column) | decision (over Name) | title`; a note row under the Total says what changed (red when an edit was refused). Above the builds: the status line (`Round N  ·  ...`), the how-to and the RULES box (one row per label in column A, the typed text in the Name column). Below: the run's notes and a History block (one line per round). Typed cells (pale yellow): the lock ticks, the decision cells, the rules lines and any name typed over a player; the lock column and the Name column are carved out of the tab's warning-only protection as whole columns (`dfs setup protect` / `dfs setup suggested-controls`; `dfs doctor` checks `suggested-lock-protected` and `suggested-decision-protected`). A typed-in name is tinted mint (`YOUR_PICK_TINT`, a rule of its own above the correlation tints). **Rules box** (eight typed lines above the builds; items separated by commas, semicolons or line breaks; a name is a full name or any part that matches one player): `Always use` (`Bijan, Nacua`: every new or rebuilt build holds them, unless the locks leave no room), `Never use` (`Kyren`), `Max exposure` (`Stafford: 4`: in at most 4 GPP builds and new ones are steered to reach 4; `>= 3`: at least 3; `more Stafford`: no cap, preferred; `any QB: 3`: no quarterback in more than 3), `Stack rules` (`LAR: no bring-back`, `DET: QB+RB ok` = DET stacks must be exactly that make-up, several allowed on separate items, `no stacks from GB`) and `Builds wanted` (`cash 3, gpp 8`; blank = as many of each as the tab holds, an empty tab 3 cash and 8 GPP). An item it cannot read is printed and written under the builds, never guessed. **Your projections and builder rules (three more lines, `my_frame.py`):** `Adjust` (`Nacua +2` adds points, `Kyren -15%` takes a percent of his projection (the sign is required), `Stafford 24` sets the value; never below 0) changes his **MyPts**, the projection every build, the simulator and `late-swap` use (`CalPts`, `ProjPts` where CalPts is blank); `Ownership` (`Kyren 40%`) replaces his projected Own% for the builds, the duplicate estimates, the field the odds are measured against, and chalk watch (it waits, with a note, while Own% has not published for the slate); `Build rules` holds `min unique 2` (a new build differs from every other build by at least 2 players; the default is 3, and the rule is never relaxed) and `max from one game 5` (no new build holds more than 5 players from one game). Adjust and Ownership are your view of the slate, so every run applies them (a plain `suggest` included, and `late-swap` and the Cockpit read them off this tab); the other lines steer only `--iterate`. A build's note names who in it is yours (`Nacua +2 (yours)`), the status notes list the active frame, and the Cockpit's top line (`YOUR FRAME`) does too. Model Check and EdgeRaw keep the raw numbers.

### Stacks

The QB stack ranker on one **read-only** page, right after `Suggested` (`sheet_style.WEEK_ORDER`, family `build`). Nothing on it is typed and it holds no formula: Python rewrites it
whole (`stacks_tab.build_layout`, pure; `sheet_stacks` computes and writes it), with warning-only protection (`sheet_protection.FULLY_PROTECTED_TABS`). **Created by `dfs setup stacks`** (template first,
then the live week; `dfs doctor` flags a sheet without the tab, check `stacks-tab`); **rebuilt** by `dfs stacks` and a plain `dfs sync` (never `--live`), only on a sheet that already has it (a refresh never creates or
moves a tab and never fails the command that ran it: a problem prints a yellow line and `dfs stacks` rebuilds it).

**Layout.** Row 1 the title, row 2 the status (sheet, time, whether ownership is published, the weeks the field was fitted on, the draws), row 3 the **colour legend** (`stacks_tab.legend_text`, frozen with rows 1-2),
row 4 the **track record** (the retro, with its verdict). Then **TOP 20 QB STACKS**:
`A` is blank (it held the `BUILD` cue until Removal F8, the design pass, 2026-11-17: the tab is information, and no row is cued or tinted); `Top 1%` and `Lift` carry the sheet's red -> white -> green gradient and `Lev` the diverging one around 0 (`stacks_tab.SCALED`, drawn by `sheet_color_scales._scale_rule_specs`; `Lev` only once ownership is published). Nothing else on the tab is coloured. Columns: `QB`, `Teammates`, `Game`, `Salary`, `Proj` (CalPts, summed), `Top 1%` (the chance a lineup built on the stack,
the rest filled the way the field fills it, finishes in the generated field's top 1%; 1% is an average lineup), `Lift` (Top 1% over 1%), `Field %` (the share of the generated field that plays exactly this stack), `Boom %` (the stack's
share of the simulated top 1%: Top 1% x Field % / 1%), `Lev` (Boom % minus Field %, in points of the field), `BB edge` (Top 1% with a bring-back minus without) and a blank `M` (the `Always use:` line until Removal F8). Then
**TOP 8 GAMES**: total, pace, spread, the share of the field stacking either QB (`Stack %`), the share stacking with a bring-back from the same game, and the game's best stack Lev. The Lev header says `(weak signal)` or `(untested)`
until the retro has shown it beats stacks picked at random; an untested signal sorts the list by Boom % instead. Before TFFB publishes ownership the field is generated from a CalPts stand-in, so `Field %`, `Boom %`, `Lev`
and the games' stack rates read `-` and the list sorts by Top 1%. The calculation is in `docs/CALCULATIONS.md` ("Stack ranker").

### Slate Grid

Read-only, built/rebuilt by `dfs setup build-views` (`sheet_views.
build_slate_grid`), styled by `dfs setup polish` (`sheet_style.
style_slate_grid`). One row per game (up to 18), instead of one row per
player -- everything here comes straight off `GamesRaw`/`WeatherRaw`/
`EdgeRaw`/`GPSRaw`, nothing computed locally. **Every game of the week stays
listed**; a game with no players on `EdgeRaw` (not on the DraftKings main
slate -- Week 4: PIT@CLE, IND@WAS, DET@CAR, ATL@NO) is dimmed in muted italics,
driven by a hidden `On DK slate` helper column (the last column, hidden along
with `GPS off Vegas`; TRUE when either team has a player). The Board's Slate
shape drops those games instead.

| Column | Meaning |
|---|---|
| `Matchup` | `Away @ Home`, from `GamesRaw`. |
| `Kickoff` | Day + local kickoff time, from `GamesRaw`'s `Date`/`Time`. |
| `Total` / `Spread` | `GamesRaw`'s own closing line (nflverse), independent of `oddsraw`. |
| `Roof` | As `GamesRaw`. |
| `Wind` / `Gust` | From `WeatherRaw`, joined by `GameId` -- both column indices derived from `sources.weather.WEATHER_COLUMNS` (A9, 2026-09-22), not hardcoded, after the hardcoded-index version of this exact lookup was found and fixed. Blank for dome games. |
| `Rest (A/H)` | `GamesRaw`'s `AwayRest`/`HomeRest`, as `"A / H"`. |
| `Div` | `DIV` if `GamesRaw.DivGame = 1`, else blank. |
| `Stadium` | As `GamesRaw`. |
| `Total move` / `Spread move` | A9 (2026-09-22): this game's `TotMove`/`SpdMove` off `EdgeRaw`, looked up by the HOME team (both are actually team-level joins keyed by `Team` -- any player on that team carries the same value; the home team's row is used consistently, matching `Spread`'s own home-team-perspective convention). `TotMove` is the same number either way; `SpdMove` is directional, so the choice of team matters. Blank until at least one `nfl_odds` sync has moved a line since the week started. |
| `GameEnv` / `Pace` / `PROE` / `Expl%` | Usage work (2026-10-02): the mean of both teams' EdgeRaw value, via the same helper the Board's Slate shape uses (`sheet_views._edge_team_pair_mean`), so the two tabs agree. |
| `GPS` | Kyle Borgognoni's TFFB Pace of Play 1-5 score, off `GPSRaw` (one row per team) via the home team's row. A muted amber chip marks a game whose worksheet implied totals are more than 1.5 pts off Vegas (a swapped row in the source), driven by a hidden `GPS off Vegas` helper column. `Model Tot`/`Tot Δ`/`Model Spd`/`Spd Δ` were removed in Round 5 item 5c: the worksheet's "Implied Total" is Vegas, not a model. See `docs/CALCULATIONS.md`'s GPS section. |

No empty-state guard beyond a blank `IF($A{row}="",...)` per cell --
unlike `Board`/`Movement`, there's no "not synced yet" message here,
just blank rows once `GamesRaw` runs out of games.

**TEAMS section** (2026-10-02), below the games: a title row, a column-header row, then one row per
team on the week's schedule (36 slots, 32 in a normal week), sorted by implied total, highest first.
`Team` / `Opp` / `Implied` come from one sorted spill off `GamesRaw` (the spill owns columns A:C of the
rows below it, so nothing may be typed there); every other column is a lookup into the hidden
`TeamMetricsRaw` by header name (`sheet_views.SLATE_TEAMS_LOOKUPS`), never a column number. `Opp Def
EPA/pass` / `Opp Def EPA/rush` look up the OPPONENT's row: what that defense allows, so higher = softer
= green. A team with no player on EdgeRaw is dimmed, off the same hidden `On DK slate` column the game
rows use. The TEAMS rows share Slate Grid's columns with the game rows above them, so their number
formats are reset first and set again per column. See `docs/CALCULATIONS.md`.

### DK Upload

Where you pair a finished lineup to a real DK contest entry: DraftKings'
own "bulk edit entries" layout (Entry ID, Contest Name, Contest ID, Entry
Fee, then the 9 roster-slot columns). Row 1 is DK Classic's header (`lineups.DK_UPLOAD_HEADER`: `Entry ID, Contest Name, Contest ID, Entry Fee, QB, RB, RB, WR, WR, WR, TE, FLEX, DST`); `dfs setup polish` restores it and `dfs doctor` checks it (every sheet once carried a Showdown `CPT / FLEX x5` header by hand; `dfs export` reads the slots by position, so it never broke, but it misled). `dfs export` reads this tab as-is,
validates it against the current salary data, and writes DK's own
upload-ready CSV.

**The entries layout** (2026-10-18, `dfs setup dk-upload`; `lineups.DK_UPLOAD_SHEET_HEADER`): DK's 13 columns stay first and in
DK's order, then four more -- `Format` (the contest's series format, `dfs.contests.series`), **`Lineup`** (a dropdown, `L1`..`L20`,
pale-yellow: the one cell on the tab you type, and the one exempt from its warning-only protection), `Suggested` and `Why` (grey,
read-only: the tool's hint by format, never copied into `Lineup`, never read by the export). `dfs entries fill` writes one row per
Classic main-slate entry in DraftKings' entries file (Showdown and other-slate entries skipped), keeps every `Lineup` you set
(matched by Entry ID) and fills the nine slots of each entry you set from its lineup (FLEX = latest kickoff, a started player
never touched). **You choose every entry's lineup; the tool never assigns one.** `dfs doctor` checks the layout, the dropdown, the
typed-cell cue and the protection exemption.

`Scratch` (a blank drafting grid) and `EntriesRaw`/`GPPin`/`DKLineupsRaw`/
`DKLineupsFinal` (the hand-paste DK contest-history chain) were removed
entirely in Part 4b (2026-09-22) -- see CONTRIBUTING.md's structural
changelog for what each did and why. Roster-slot detail for past contest
entries now lives only in the DK export CSVs on disk (`data/raw/`),
nowhere in the sheet.

### Exposure

Built/rebuilt by `dfs setup build-views` (`sheet_views.build_exposure`) --
a pivot-style count of how many times each `EdgeRaw`-sourced player name
appears across `Lineups`, how concentrated your week's lineups are on a
given player. `Exposure = # Lineups / MAX(1, H1)`, and **`H1` is the number of lineups you have built,
counted by a formula** (`sheet_views.lineups_built_formula`: one `COUNTIF(<block's nine name cells>, "?*") > 0` term per
`weekly_reset.LINEUPS_NAME_BLOCKS` entry, so a lineup counts the moment you type a player into it;
`entries.SheetLineup.built` counts the same way). An empty Lineups tab reads 0%, never `#DIV/0!`.

`H1` was a typed number ("how many lineups this week", default 6) until 2026-10-20. It stayed at 6 while Week 6
grew to 15 lineups, so a player in 9 of 15 read 150%; a typed divisor can go stale, a counted one cannot, so the
typed cell and its 1..20 rule are gone (a note on `H1` says it is counted). `dfs setup build-views` rewrites a typed `H1`
left on an older sheet; `dfs doctor` flags one (check `lineup-count-cell`) and a formula that no longer has a term
per lineup block. There is no override. Exposure's **only** typed input is now `Target` (column F; typed as `60%`,
`0.6` or `60`, all read as 60%), read back before `build-views` rewrites the
tab and re-placed into the fresh copy by player name. The tab's protection is whole-tab except column F.

### Instructions

Sam's playbook (usability slice 7), generated by `sheet_instructions.py` and rewritten by `dfs setup instructions` (and `dfs setup
polish`); `dfs doctor` warns when the tab differs from what the code renders (`instructions-drift`). Two columns: a label and a wrapped
line of text, in four parts under dark section bands: **Read this first** (what you type, the one thing to run first, the Pool dropdown),
**The week, step by step** (start of week, Tue/Wed, Thu-Sat, Sunday final sync and lineups, Sunday late swap, Mon/Tue close; each names the
tab, what to look at, what to do and the command), **Reading the numbers** (CalPts, Hit3x%, Boom%, Bust%, CeilM, ValAdj, Cash %,
Top 1%, the chips, the trend arrows, the colours) and **The tabs** (one line each), then a pointer to these docs. Plain English: no
backticks, no source names, no function names (a test enforces it). Facts with a constant behind them (pool caps, roster slots, block
count, the Pool options, the Top 1% label and green lines) are derived, not retyped. The tab's length is no longer fixed: the writer clears A1:B120
first, sets the column widths and sets each row's height from its text length (a wrapped row does not reliably auto-fit through the API).

### Movement

Built by `dfs setup build-views` (`sheet_views.build_movement`), styled by `dfs setup polish`
(`sheet_style.style_movement`, header-name-driven). **One row per team**, not per player (usability slice 6),
sorted by the absolute change in the team's implied total since the start of the current NFL week. Header on row
3, first team on row 4 (`MOVEMENT_HEADER_ROW`, `MOVEMENT_FIRST_ROW`), up to `MOVEMENT_ROWS` = 32 rows.

| Column | Meaning |
|---|---|
| `Team`, `Opp` | The team and its opponent. |
| `Implied now` | The team's implied total now, `(OverUnder - Spread) / 2` from EdgeRaw. |
| `Implied move`, `Total move`, `Spread move` | Changes since the week opened (EdgeRaw `ImpliedMove`, `TotMove`, `SpdMove`); signed, colour-scaled around zero. |
| `Kickoff (ET)` | TFFB's `GameStart`, which is Eastern wall-clock time labelled "Z"; the text is formatted as written and never converted (it never says UTC). |
| `Top players` | The team's top three players by `ProjPts` (`MOVEMENT_TOP_PLAYERS`). |
| `What it means` | One short line, e.g. "Their players project lower than at the open" (Team and Implied move beside it say who and how much). The table is about 1,230 px wide. |

Shows "No line movement recorded yet" rather than a page of `0.0`s until at least one odds sync has happened this
week. Every column is found by header name, so a reorder cannot break the styling.

### Bankroll

Alignment follows the same rule as Player Pool: in the summary block (rows 1-14) the dollar and
percent figures are right-aligned and everything else -- labels and the W-L-P record text -- is
left; in each of the three ledgers the first column (the entry name) is left and every column
after it is right, header row included (`sheet_style.BANKROLL_VALUE_CELLS`,
`BANKROLL_LEDGER_LAST_COLUMN`).

Top to bottom: the starting/ending bankroll summary (rows 1-13, including
the DK/PP/UD "parallel bankrolls" `week.BANKROLL_CARRYOVER_CELLS` carries
forward (along with the typed Budget, Deposited, Withdrawn and Weekly Budget inputs) and the Weekly Cash/GPP/Betting summary row), then the **Betting**
ledger, then **Cash**, then **GPP** -- Betting sits above Cash (not below
GPP) so GPP, the bottom-most block, can grow downward without ever having
to move anything else out of the way again (Round 5 item 7, 2026-09-28;
see `sheet_bankroll_view.py`'s module docstring for the full reasoning and
before/after row numbers).

**Other Sports** (`[bankroll.other]`, default header row 151, data rows 152-171, two rows under GPP; Plan D
item 2, 2026-11): DK contests in any sport but NFL, written by `dfs bankroll sync` / `dfs week close` (by the
export's `Sport`), same columns as GPP through `Place %`, deduped by the hidden Entry_Key column `L`. Its
weekly line is row 11 (`Weekly Other %`, Cost `D11`, Winnings `F11`, Net `H11`), and Weekly Cost / Weekly
Net (`B7`, `B9`) sum rows 11-14, so Ending Bankroll counts it; the GPP line's sums (`D13`/`F13`) cover GPP's
own rows only. `dfs setup other-sports` builds it; `dfs doctor` checks it (`bankroll-other`).

**Betting** (`[bankroll.bets]`, header row 16, data rows 17-36 -- 20 bet
slots, Sam: "max 20 spots for bets"): a hand-entered ledger for Sam's DK
Sportsbook bets -- Name, Odds % (typed as a percent, `53.3%`; a true percent column since Plan N, 2026-11-06, so
the stored value is the probability and `0.7%` can never be read as 70%; a bare `53.3` shows "type it as 46%" in
Odds), Odds (formula, American odds
derived from Odds %), Entered (typed stake -- **0 for a promo/free bet**,
Sam's own convention, and blank behaves identically since every formula
treats a blank Entered as 0), Won (typed payout -- **blank means still
pending**, excluded from every total; a push writes Won = Entered). A
$0-entered bet that pays out $0 is a **loss**, not a push ("loss, but no
money lost") -- a push only means a real stake (Entered > 0) came back
even. Net (formula, `Won - Entered`, blank while pending). No CSV sync or
dedupe key -- there is no DK Sportsbook export, so Sam types every row by
hand; `dfs week new` clears only the typed columns (A, B, D, E), never
the Odds/Net formulas.

Row 14 (Weekly Betting summary) mirrors row 12/13's own shape and formula
pattern exactly -- `%`/Cost/Winnings/Net in columns A-H (`B14=D14/B7`,
`H14=F14-D14`, same as Cash/GPP's `B12=D12/B7`/`H12=F12-D12`), plus the
W-L-P record in I/J, the one addition Cash/GPP don't have. `B7` (Weekly
Cost, the `%` denominator) was widened from `SUM(D12:D13)` to
`SUM(D12:D14)` so Betting's own `%` isn't `#DIV/0!` on a week with no
Cash/GPP activity, and so Cash/GPP's own `%` readings reflect a true
three-way split. Row 15 is a one-line note explaining the pending
convention.  The Weekly Net rollup (`B9`) sums Cash + GPP + Betting
(`H12:H14`), so `B2`'s Ending Bankroll includes Betting automatically.

**Cash/GPP** (`[bankroll.cash]`/`[bankroll.gpp]`): ledgers plus their own
`% Paid`/`Place %` formula columns per row. `dfs week new` clears each
bucket's typed entry columns (A-H) and its dedupe-key column when moving
to a new week (Fix 5H) -- the two formula columns per row and the
Starting/Ending balance cells are never touched. `dfs bankroll sync --csv
<file>` (or `dfs week close --csv <file>`, a thin wrapper over it)
classifies each contest entry as Cash or GPP by its contest format (a Classic Double Up, 50/50 or
straight head-to-head counts as Cash; everything else is GPP, and so is every $0-fee freeroll, Discord-Only
or Discord contest, Private contest, Single Stat, Showdown or Best Ball contest whatever its payout
shape: they never feed Results' Cash Pts) and appends new rows here -- it only ever writes into its
configured row range and dedupe-key column (`[bankroll.cash]`/
`[bankroll.gpp]`'s `entry_key_column` in `config.toml`), never touching
the summary figures or any other formula, and re-running is safe since
entries are deduped by that key. If your sheet has no ledger tables shaped
like this, leave `[bankroll.cash]`/`[bankroll.gpp]` out of `config.toml`
and the command says what's missing rather than guessing where to write.

GPP's real extent can outgrow its configured `last_row` over time (Sam:
"GPP could grow") -- when it does, insert real rows at the bottom (never
rewrite the tab), fill down its `% Paid`/`Place %` formulas onto the new
rows, and bump `[bankroll.gpp].last_row` in `config.toml` to match.

**STAKES** (columns `sheet_stakes.STAKES_FIRST_COLUMN` (N) to the right, from row 1; `dfs bankroll stakes`, and `dfs week new` on
the new sheet): a block to the RIGHT of the ledgers, so no row is inserted and nothing above moves (the
Betting/Cash/GPP ledgers and the KPI block sit in A:J, L is the hidden dedupe key). Rebuilt from scratch on every run
from `data/contests/contest_log.csv`, the tab's own Starting Bankroll and Weekly Budget cells
(`week.BANKROLL_STARTING_CELL`, `BANKROLL_WEEKLY_BUDGET_CELL`) and `[stakes]` in config; nothing is typed in it, and
the writer refuses (writes nothing) when its area holds anything that is not a previous STAKES block. Three
sections, top to bottom:

1. **Your numbers by format**: one row per format in the log, then Cash (H2H, 50/50, Double Up), GPP (every other
   format) and All formats. For this season and for every season in the log: `Entries`, `ROI` (winnings minus fees,
   over fees), `Cash rate` (finished in a paid place) and `Weekly SD` (the standard deviation of the weekly net, from
   2 weeks). A figure the data cannot support is `–` (a freeroll has no ROI; one week has no SD), never a guess.
2. **This week's plan**: the Weekly Budget (B6) and Starting Bankroll (B1) as read, the two rules and the split, and
   the arithmetic sentence "Your rules give: cash $X, GPP $Y; largest entry $Z". A rule left out of `[stakes]` says
   `not set` and the plan is the arithmetic without it. A `WARNING:` line (red) appears when the plan breaks one of
   your rules: the budget above `max_pct_bankroll_per_week`, this week's ledgers already over the planned spend, the
   largest entry over `max_entry_fee_pct`, or your own `split` funding a bucket the default would leave out.
3. **How the default split is worked out**: per bucket its entries, ROI, weight, ROI share, even share and share,
   with the formula and the floor in a note (math: docs/CALCULATIONS.md "Stake sizing").

Header hover notes are `sheet_column_notes.STAKES_NOTES`. The weekly budget is not a config key: it already lives in
B6 and is carried by `dfs week new`. `dfs doctor` reports a Bankroll tab with no STAKES block (`stakes-block`).
Arithmetic on your own history and rules, not financial advice.

### Results

A season-level results log (Week, Cash Pts/Line, H2H Entered/Win, then three
team-colour columns H:J -- the template calls them Red/Blue/Black, Sam renames them to the colours he really plays),
one row per week -- unlike every other tab here, this one is
**not** reset by a new weekly sheet copy. Each row's `Cash Results`
(column D) and `H2H %` (column G) are formulas already built in
(`=IF(B, IF(C="", "", B>=C), "")`: blank with no Cash Line, since a week with no double-up neither cashed nor missed; a score equal to the line cashed, DK pays ties at the last paid place. A cell cleared by hand on such a week stays empty: no repair refills it) / `=IF(E="","",IFERROR(F/E,""))` -- blank, not `#DIV/0!`, on a week with no
H2H entries); every other column is typed by hand. `dfs
week new` copies the typed-value columns from the outgoing sheet to the
new one (config.toml's `[results]` table controls the row range) -- and the team-colour columns' header names
too (`dfs.week.carry_team_colour_headers`; no other Results header is touched) -- so this
log keeps accumulating across weekly copies instead of resetting to empty
every week -- see `dfs.week.extract_results_value_columns` and `dfs week
new`'s own docstring for exactly which columns are carried and which
formula columns are deliberately left alone.

**Auto-fill (Fix 2.16/2.17):** `dfs bankroll sync --csv <file>` / `dfs
week close --csv <file>` also derive `Week`, `Cash Pts`, `H2H Entered`
and `H2H Win` from that same DK contest-history export and write them
straight into Results -- `results_autofill.compute_week_results` sorts
every entry into the NFL week its own contest date falls in (not by
assuming the file covers one week), so a season-long export backfills
every past week it has real data for in one pass. `Cash Line` (column C)
and the three team-colour columns (H/I/J) stay yours to maintain by hand;
`write_results_updates` never touches them, and never blanks `Cash Pts`
for a week that hasn't finished scoring yet.

**A secondary slate's row.** A week with a second slate (Thanksgiving) gets a Results row of its own, labelled
`12 Thu`, inserted in date order between `11` and `12` by a real row insert, with the week rows' two formulas;
the averages row's ranges grow to take it in. Its slate's close fills it from that slate's own entries; `dfs
week new` carries it forward by label (`results_rows.copy_rows`), and a later close re-reads it from the slate's
own sheet. Rows are found by their label in `A`, never by a row number (`results_rows.label_rows`).

### Header notes (one-hover definitions)

The newer columns carry a plain-English definition as a **cell note on their header** (hover the little corner
mark): the five usage columns on EdgeRaw / Player Pool / Lineups / PlayerPoolRaw (what it measures, which positions
it applies to, the last-3-games-played window, and "data through Week N" as of the last sync), Slate Grid's game
metrics and every TEAMS column (including that `Opp Def` is what the OPPONENT's defense allows), and every
`Model Check` metric. The text lives in one place, `sheet_column_notes.py` (`USAGE_NOTES`, `SLATE_GAME_NOTES`,
`SLATE_TEAMS_NOTES`, `MODEL_CHECK_NOTES`), is matched by header text, and is applied by `dfs setup polish` (and by
`dfs results update` for Model Check). A test fails if a usage column, TEAMS header or Model Check header has no
note, so a new column cannot ship unexplained.

### Model Check

Season-level, read-only, **rebuilt from `data/results/` every time `dfs results update` runs** (also at the end of
`dfs week close`, which never fails over it). Nothing is typed. Ten blocks, top to bottom (plus, since 2026-10-20, the shadow **OWNERSHIP** and **WHEN WE DISAGREE** blocks after SHADOW SOURCES; see CALCULATIONS.md, "Field ownership shadow"): a status line (weeks
scored, rosterable-pool players scored / did not play / not found), the **Projection Race** (2026-10-07: TFFB, AggPts and CalPts on everyone, then with UM as its own row on the players UM rates, judged on weeks they never trained on; by position plus a per-week trend -- the table Sam uses to choose a default projection), **Reliability** (predicted decile against realized for `Hit3x%`, `Boom%` and `Bust%`, n shown, a decile more than 8 points off with n >= 30 flagged), **Ceiling** (how often a player beat his
published `Ceiling`, with its 90% interval, `Ceiling is really the Nth percentile` and `Ceiling skill (80th/85th/90th pct)` -- the headline), **Projection accuracy** (bias, MAE,
calibration slope, R squared, Spearman, calibration buckets), **ValAdj** quintiles, **Sources compared** (labelled
with the weeks it covers) and the AggPts-vs-TFFB head-to-head, **Salary multiple** hit rates, **Flags**, and **Signals** (`FADE↓`, `USAGE↑`, `USAGE↓`, `INJ+` confirmed and questionable, matchup top 8 against bottom 4, the two Props chips (`Props ▲ (3+ above CalPts)` / `Props ▼ (3+ below CalPts)`, 2026-10-17: n, residual against ProjPts and CalPts, a hit when he lands on the side the chip points to; a chipped player is not in a baseline), then an `Unflagged QB/RB/WR/TE` baseline row per position: n, mean actual minus ProjPts and minus CalPts, hit rate; a baseline has no direction, so no hit rate). **Every block opens with one bold computed sentence** (usability slice 6; `sheet_model_check.race_verdict` /
`reliability_verdict` / `signals_verdict` and the one-liners beside them): the race leads with Sam's question, CalPts against TFFB, per position ("RB: CalPts beats TFFB clearly, MAE 4.69 vs 5.23."), and says
"clearly" only at an MAE gap of `RACE_CLEAR_GAP` = 0.15 with n >= `RACE_CLEAR_MIN_N` = 50 (else "too close to call", or "too early to call" under 50 players); a second
sentence names the lowest-MAE source overall only when it is a third one (AggPts, say); the reliability line
says which way each probability runs (n-weighted gap, in points) and "no adjustment until ~Week 8"; the signals line compares each
signal with n >= `VERDICT_MIN_N` = 30 against its position's unflagged baseline. Every
table shows n; a row with n < 30 is "thin" and drawn in muted italic. Sits after Season and Results in the tab strip
(`sheet_style.WEEK_ORDER`: Season, Results, Model Check); built by `sheet_model_check.build_layout` / `write_model_check`. The definitions behind
every number are in `docs/CALCULATIONS.md`'s "The results loop and `Model Check`". Every metric header carries a
cell note (hover the corner mark) with its plain-English definition (`sheet_column_notes.MODEL_CHECK_NOTES`).

### Contests

Season-level, read-only, **rebuilt from `data/contests/` by `dfs week close` and `dfs contests update`**; nothing is typed, and a
whole-tab warning protection (`sheet_protection.FULLY_PROTECTED_TABS`) says so. It sits after Model Check
(`sheet_style.WEEK_ORDER`); built by `sheet_contests.build_layout` / `write_contests` from the CSVs the contests engine writes
(`docs/CONTESTS.md`). Two blocks added 2026-10-18 and five older ones, top to bottom:

0. **This week, your decisions** (top of the tab, `sheet_contests._add_decisions`, from `contests/decisions.py`) -- the Monday
   post-mortem of your own choices in five lines, numbers first: cash (your lineup's score against each double-up's cash line, and its
   copies in the field), GPP (each entry's finish, the average), the biggest swing (your player against the field's most-owned player at
   the same position within $400 of his salary), the pool hit rate (your pooled players, and the Board's Model likes you left out,
   against their CalPts; logged at the close because it needs your live pool), and contest choice (the same lineups in the other
   contests of your standings files). Everything comes from the standings files and actual stats; a missing measure reads `-`. A
   season block under it adds the same measures up. Written by `dfs week close` (which now scores the week first).

1. **Series you play, this season** -- one row per series in H2H, 50/50, Double Up, Multiplier, SE GPP and N-max GPP, by format.
   `Fee`, `Field` (typical entrants), `Paid %`, `Played` (this season), `ROI` (winnings less fees over fees; freerolls are not here),
   `Cash rate` (share that finished in a paid place), `Avg finish` (place / entries, lower is better; blank for head-to-head),
   `Cash line (avg slate)` (the score at the series' paid share on the format's curve, an average week), `Latest cash line` (the real
   one, from your newest standings file, with its week) and `Cash line vs same-format peers` (this series' real cash line minus the
   other series of its format **in the same weeks**, averaged; above 0 = it took a higher score to cash = tougher) with `Weeks behind it`.
   The engine's own series toughness is not shown as a number: with the data so far its leave-one-week-out check finds a series no
   different from its format (`docs/CONTESTS.md`), so the within-week gap, a measured number, is shown instead.
2. **Cash lines from your standings files** -- per contest and week: entrants, share paid, the cash line (score at the last paid
   place), top 10 %, top 1 %, winner and median. Newest week first.
3. **How the field builds** -- per format, averaged over the contests logged: for the field, the top 10 % and you: QB + 1 / + 2
   catchers, bring-back, salary left, share leaving $1,000+, FLEX position, chalk (how many of the contest's five most-owned players a
   lineup holds), DST with / against the QB, and the share of duplicate lineups.
3b. **What wins in your contests** (`sheet_contests._add_winners`, from `contests/winners.py`) -- the top 1 % of your large GPPs (700+
   entries) beside every lineup in them: QB + 1 / + 2 teammates at any position (and the older WR/TE-only count), stack + bring-back, game
   stack, a RB with his own DST, ownership sum and (median) product, salary left, DST ownership, with the lineup counts and the biggest
   gaps called out. Directional until more weeks pile up.
4. **Head to head** -- your win rate by score band, and your record against the 15 opponents you have met most (2 or more times), with
   the one-line use: favour opponents you beat; skip the ones who beat you.
5. **Left out of the ROI above** -- freerolls, Showdown, private and unrecognised contests: entries and net this season and overall,
   and cash rate.

Colours: ROI and nets diverge red / white / green about 0; cash rate and win rate go white to green; average finish is green when low;
the cash-line gap is red above 0 (tougher) and green below. Every header carries a hover note (`sheet_column_notes.CONTESTS_NOTES`; a test
fails if a header has none).

`dfs week close` also fills Results' blank `Cash Line` from the standings of `[contests] cash_line_series` (default
`NFL GIANT $25 Double Up [Single Entry]`, the series whose cash line you type; your typed values 105.98 and 153.06 match it). A typed
value is never overwritten; when the standings disagree by more than half a point, both numbers are printed.

### Season

Round 5, item 7d (2026-09-28). A year-at-a-glance rollup -- one pre-built
row per NFL week 1-`nfl_calendar.MAX_WEEK` (`sheet_season_view.py`), plus a
year-to-date block and a cumulative-net-by-week line chart. Same "not
reset by a new weekly copy, carried forward by `dfs week new`" rule as
Results (`season.extract_season_value_columns`).

Columns: `Week` | `Cash Net` | `GPP Net` | `Betting Net` | `Total Net`
(formula, `=B+C+D+R`) | `Ending Bankroll` | `Cash Risked` | `GPP Risked` |
`Betting Risked` | `Betting Wins`/`Losses`/`Pushes` | `Betting Exp. Wins`
| four cumulative columns (`Cum. Cash`/`GPP`/`Betting`/`Total`, running
`SUM`s -- chart source only, not meant to be read directly) | `Other Net` | `Other Risked` (`R`/`S`,
Plan D item 2, 2026-11: non-NFL DK contests, from the Bankroll tab's Other Sports ledger, so `Cash Net` and
`GPP Net` are NFL only while `Total Net`, `Cum. Total` and `Ending Bankroll` still count every dollar; the
year-to-date block gains an `Other sports` row, 27). The chart's own helper block,
`T:X` (moved from `S:W` by the `Other Risked` insert; Week 0 baseline, then each week's cumulative net, `#N/A` for weeks not played yet), is
hidden; the chart is set to plot hidden data so it still draws.

**Cash/GPP** (`B`/`C`, plus `G`/`H` risked): backfilled the same way
Results is, from the same DK contest-history export -- `dfs bankroll sync
--csv`/`dfs week close --csv` call `season.compute_week_bankroll_net`
(same `nfl_calendar.week_for_date` bucketing as
`results_autofill.compute_week_results`) and `season.write_season_cash_gpp`
every time, regardless of which command.

**Betting** (`D`, `F`, `I`-`M`): there is no DK Sportsbook export, so
these are only ever written at `dfs week close` (never a plain `bankroll
sync`) -- `season.write_season_betting_and_ending`, fed by
`sheet_bankroll_view.compute_weekly_betting_stats` reading the closing
week's own Bankroll tab (its Betting ledger's raw Odds %/Entered/Won, and
`B2` for Ending Bankroll). A week with no bets, or an Ending balance not
yet known, is left blank -- never invented. A $0-entered bet that pays
out $0 (a promo/free bet that didn't hit) counts toward `Losses`, not
`Pushes` -- see the Bankroll tab's own Betting section above.

**Past weeks with no Betting ledger of their own** (weeks before this
Round 5 change): recorded by hand from the confirmed misfiled-bet list
(item 7c) directly into the Season row -- e.g. Week 2's one bet
("Predictionns" in the Cash ledger, Entered $19.66 / Won $22.00), net
$2.34, Ending read from that week's own `Bankroll!B2` ($196.45, matching
Week 3's Starting balance). The old sheet itself is never edited.

**A secondary slate's row** (`slate_chain`, Nov 2026): every slate is a ledger of its own, so a Thanksgiving
slate has a row of its own, labelled `12 Thu`, between `11` and `12`. It is inserted by a real row insert the
first time that slate's sheet is set up or closed (`sheet_season_view.insert_slate_row`), with its own `E` and
`N:Q` formulas; Sheets moves every formula range under it, the year-to-date block is rewritten over every row
and the chart block gets one point per row. Nothing in the code holds a Season row number: rows are found by
their label in `A` (`season.row_labels`), down to the blank row above "Year to date". `dfs week new` inserts
the rows the previous sheet has before it copies, so both tabs hold the same rows. A tab without one is exactly
as before.

**Year-to-date block** (rows 21-26 with no slate row, formulas only): per bucket (Cash,
GPP, Betting, Total) -- Net, amount Risked, ROI (`Net/Risked`); Betting
also shows its W-L-P record and expected-vs-actual wins (`SUM` of the
weekly wins/losses/pushes/expected-wins columns).

## Hidden helpers added in Round 5 (2026-09-29)

- **`ProjPts%ile`, `AggPts%ile`, `Ceiling%ile`, `Val%ile`, `CeilVal%ile`** --
  EdgeRaw columns, linked (hidden, INTERNAL) onto Player Pool, Lineups and
  PlayerPoolRaw. Each is that player's percentile within his position over the
  rosterable pool, zeros/blanks excluded; the colour steps read them (see
  `docs/CALCULATIONS.md`, "Highlighting: within-position steps and smooth gradients"),
  and `dfs doctor` fails if one is blank next to real metric values. Never sort or
  type in them.
- **`NameKey`** -- EdgeRaw's last column, hidden: `player_join.normalize_name(Name)`.
  Typed names (Lineups, Player Pool's add-a-player box) are normalised the same
  way and matched against it, so "Amon-Ra St Brown" or "Kenneth Walker" resolves
  to the DK spelling.
- **`NameAlias`** (hidden tab) -- DST spellings ("Broncos", "Denver D/ST") ->
  the DK name, built by `dfs setup build-views` (`sheet_names.build_name_alias_tab`).
- **`Scales`** (hidden tab) -- where each colour scale on EdgeRaw and PlayerPoolRaw starts, turns and ends:
  one pair of columns a tab (label, formula), written by `dfs setup polish` (`sheet_scales.store_anchors`).
  The colour rules read these cells instead of working the same percentile out for every cell, which is what
  kept a sync waiting. Nothing else reads it; delete it only with a `dfs setup polish` after.
- **`Player Key`** -- Lineups' last column, hidden: DK's canonical name for
  whatever is typed in column A of that row (`sheet_names.resolve_name_expr`),
  or the typed text when nothing matches. The DUPLICATE flag, `Min Unique`,
  Exposure and Player Pool's `Used`/`In` compare it instead of the typed text
  (`sheet_lineup_keys.py`); written by `dfs setup polish`, provisioned by
  `dfs setup reorder-columns`.
- **Slate Grid** -- hidden `GPS off Vegas` and `On DK slate` columns.
- **Board** -- two hidden helper columns past the join keys: the GPS-vs-Vegas
  check (`BOARD_SLATE_GPSCHK_COL_INDEX`) and the leaders' `ProjPts%ile` lookup
  (`BOARD_LEADERS_PCT_COL_INDEX`).
