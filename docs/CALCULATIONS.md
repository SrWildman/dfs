# Calculations reference

Every formula, threshold, and piece of decision logic this project
computes, in one place. `docs/SHEET_REFERENCE.md` tells you what each tab
and column *is*; this doc tells you exactly *how* each derived number is
calculated, so you can verify a number instead of taking its description
on faith. Source of truth is the code -- every section below names the
function it documents, so if this doc and the code ever disagree, the
code is right and this doc is stale (please fix it, or flag it -- see
`CONTRIBUTING.md`'s doc-sync checklist).

Everything here is pure, offline-testable Python in `src/dfs/derived.py`,
`src/dfs/line_movement.py`, and `src/dfs/late_swap.py`, with corresponding
tests in `tests/test_derived.py`, `tests/test_line_movement.py`, and
`tests/test_late_swap.py` -- if you want to see the exact behavior at an
edge case (a missing value, a tie, a blank slot), the tests are the most
precise spec available.

## The projections↔salaries join

TFFB's projections and DraftKings' salaries are joined on `Id`, which is
DraftKings' own player ID -- TFFB's optimizer already reports it directly,
so this is an **exact ID join, not name-matching** (verified 742/742 exact
overlap on a real slate). A TFFB row with no DK salary match isn't
dropped; it's reported back as `EdgeBuildResult.unmatched_names` and
logged as a warning by `dfs sync` -- this can legitimately happen because
TFFB's optimizer isn't scoped to "DK's main Sunday slate only" the way the
salary source is, so a Thursday/Monday-only player can appear projected
with nothing to join against that week.

One correction happens as part of this join: TFFB's own `Name` field for
a DST is the full team name ("Jacksonville Jaguars"), but DraftKings' (and
therefore every hand-typed lineup, and `DkSalClean`/`PlayerPoolRaw`) uses
just the nickname ("Jaguars"). `EdgeRaw`'s `Name` column is rewritten to
the nickname for DST rows specifically (`derived._dst_nickname`, which
just takes the last space-separated word -- every NFL nickname is one
word) so every downstream Name-keyed lookup actually matches.

## Val

`Val = ProjPts / (Salary / 1000)`

Points per $1,000 of salary -- the standard median-value stat. Uses DK's
own salary, which is authoritative here: DK's number replaces TFFB's own
`Salary` figure wherever both exist, falling back to TFFB's only for the
rare player TFFB projects who isn't on DK's main-slate salary list.

## CeilVal

`CeilVal = Ceiling / (Salary / 1000)`

Same idea as `Val`, using TFFB's ceiling (high-outcome) projection instead
of the median. **Blank wherever `Ceiling` is blank** -- TFFB doesn't
populate `Ceiling` for every player (roughly 40-60% coverage depending on
the week), and a blank is left blank rather than treated as zero, since a
missing ceiling isn't the same claim as "this player has no ceiling."

**What `Ceiling` actually is (measured, PROVISIONAL -- Weeks 1-3, rosterable pool, n = 677).** 14.3% of
players scored more than their published `Ceiling` (90% interval 12.3%-16.7%), so it behaves like roughly the
**86th percentile** -- close to FantasyLabs' own definition (top 15% of outcomes), which was the hypothesis,
not an assumption. By position (n in brackets): QB 14.1% (78), RB 9.2% (174), WR 13.1% (259), TE 25.6% (90),
DST 17.1% (76) -- so RB ceilings look too high and TE ceilings too low, but each is a few dozen to a few hundred
players; read it as "not enough data yet" for any single position. Scored as a quantile with pinball loss
(never RMSE) the overall fit is best at tau = 0.85. Re-measured by `dfs results update`; the live numbers are on
the `Model Check` tab, and this paragraph should be refreshed from it as weeks accumulate.

## ValAdj (Part 7.2, 2026-09-18; reworked Week 3 feedback A3, 2026-09-22; reference population fixed Week 3 fixes Fix 2, 2026-09-23) -- EdgeRaw's default sort

```
pool          = top VAL_ADJ_ROSTERABLE_TOP_N[position] players by ProjPts,
                within position (or everyone, if the position has fewer)   (derived._rosterable_pool_mask)
residual      = ProjPts - E[ProjPts | Salary, Position],
                the line fit on POOL rows only, scored for every row       (derived._val_adj_residual_within_position)
PtsPct_pos    = percentile rank of ProjPts against the POOL, within
                position -- every row scored, pool member or not          (derived._percentile_against_pool)
EdgePct_pos   = percentile rank of residual against the POOL, within
                position -- every row scored, pool member or not          (derived._percentile_against_pool)
ValAdj        = VAL_ADJ_PROJECTION_WEIGHT * PtsPct_pos
              + (1 - VAL_ADJ_PROJECTION_WEIGHT) * EdgePct_pos              (derived._val_adj_blend)
```

**On CalPts since 2026-12-08 (V1, `research/registry.toml`).** The base
frame computes the lines above on TFFB's `ProjPts`; once the Edge Finder
has `CalPts`, `derived.rebase_val_adj` recomputes the same blend with
`CalPts` in place of `ProjPts` (`derived.val_adj`), the same scale and the
same pool (still the top N by `ProjPts`), minus the players who are not
playing (`derived.calpts_pool`, 2026-12-29): their `CalPts` is 0 whatever
they cost, so an expensive OUT player would tilt the price line and the
percentiles for everyone else. They are still scored against it. A player
with no `CalPts` uses his `ProjPts`. EdgeRaw is re-sorted by the new `ValAdj`. `[projection]
val_adj_on_calpts = false` keeps both on `ProjPts`. The CalPts residual
step (off by default) still reads the base frame's ValAdj, the one it was
fitted on.

```
vs Price      = CalPts - E[CalPts | Salary, Position],
                the same pool-scoped line as `residual` above, refit on CalPts,
                in points, one decimal                                       (derived.vs_price)
```

`vs Price` is "who is good at his salary" in points: +3.1 means CalPts
says he scores 3.1 more than what his salary buys at his position on
this slate. It is the `EdgePct_pos` input before its percentile.

**Flex value** (the redesigned page's FLEX view only; `week_next.board.flex_line`) compares RB, WR and TE with each
other, which `vs Price` cannot: each position has its own line. It is one straight line of CalPts on salary through the
three positions together, fitted on the same rosterable pool `vs Price` uses, and a player's flex value is his CalPts
minus what that line says his salary buys. Sam approved comparing flex on one line (2026-12-31). It is not tested against
results, it is not in the sheet, and nothing builds from it.

**What V1 measured** (Weeks 2-13 except 10, which has no scored file;
n = 2,409 rosterable players; CalPts walk-forward). Beat-price = DK points
minus a pooled within-position line of points on salary. Mean
within-position rank correlation with it: ValAdj on CalPts +0.183, the old
ValAdj +0.147 (+0.037 by week, SE 0.009, ahead in 11 of 11 weeks; the bar
was 2 SE), `vs Price` +0.228 (+0.081, 8.1 SE), CalPts per $1K +0.160.
Top 3 per position per week: new +1.82 vs old +1.90 beat-price (-0.08,
SE 0.46: a wash); top 2: +2.29 vs +2.25. The cheap top 8 ($6,000 or less)
by `vs Price`: +3.86, 51% hit 3x, against +2.71 / 42% for the old ValAdj.
By position the gain is QB, RB and DST; WR and TE barely move (and at WR
the new ValAdj's top 3 beat their price by less than the old one's, -0.83
vs +2.06, n = 33). The report: `python -m dfs.research.value_plays --write`
(`docs/research/value/`, gitignored).

`VAL_ADJ_PROJECTION_WEIGHT = 0.5`, a named module constant in
`derived.py` rather than a literal -- Sam may want to shift it toward
projection later without a code review to find the number.

**The reference population (Fix 2, 2026-09-23).** `VAL_ADJ_ROSTERABLE_TOP_N
= {"QB": 32, "RB": 64, "WR": 96, "TE": 32, "DST": 32}` -- roughly the
starters league-wide at each position. Both percentiles above, and the
residual's own regression line, used to be computed across **every**
player DraftKings lists at the position, including backups projecting
near zero. Found live: the deeper a position's backup pile, the more its
mid-tier players got inflated, because the percentile was really
measuring "better than the backup pile," not "a good play." Measured on
the 2026-09-23 snapshot:

| Pos | Players | Projecting < 2 pts | A 5.7-pt player's percentile | A 13-pt player's percentile |
|---|---|---|---|---|
| QB | 85 | 61% | 68th | 69th |
| RB | 153 | 46% | 64th | 88th |
| WR | 247 | 57% | 66th | 90th |
| TE | 147 | 71% | 82nd | 98th |
| DST | 26 | 0% | 35th | 100th |

TE's deep backup pile (71% projecting under 2 points) is why a $2,500 TE
projecting 5.7 points sat 14th on EdgeRaw's default sort, ahead of nearly
every real play on the slate. Restricting the reference population to
`VAL_ADJ_ROSTERABLE_TOP_N` fixes this without changing the 50/50 blend
weight -- a true backup outside the pool still gets a `ValAdj` (never
blank), scored against the pool's distribution, so it sorts naturally to
the bottom instead of inflating anyone above it. If a position has fewer
players than its own N (DST had 26 that week), the pool is simply all of
them.

**Why this changed.** `Val` (points per $1,000) is salary- and
position-biased -- a cheap player outranks a better, pricier one just for
being cheap, and QBs dominate any points-per-dollar leaderboard
regardless of slate. Part 7.2's `ValAdj` (the `residual` line above, used
alone, unblended) fixed the position bias by regressing within position,
but introduced a subtler version of the same salary problem: a residual
is scale-free, so a $3,200 RB projected 9.0 against a 7.7 par (residual
+1.3) outranked an $8,200 RB projected 19.5 against a 19.7 par (residual
-0.2) -- the cheap player "beats his price" by more, but can't plausibly
win a lineup the way the expensive one can. Found live 2026-09-22 (Sam:
"cheap players float too high").

**The fix blends in scale.** `PtsPct_pos` (a straight percentile rank of
raw `ProjPts` within position) restores the "bigger number is better"
signal `EdgePct_pos` alone was missing, at a 50/50 weight by default.
Worked example (illustrative, not a real slate):

| Player | ProjPts | Residual | PtsPct | EdgePct | ValAdj |
|---|---|---|---|---|---|
| RB $8,200 | 19.5 | -0.2 | 98 | 45 | **71.5** |
| RB $3,200 | 9.0 | +1.3 | 30 | 85 | **57.5** |

The expensive back now wins, which is the intended behaviour.

**Version 2** of the residual itself, refitting against realized points
once the results-tracking loop exists (additionally surfacing where the
market is systematically wrong), is still a deliberate later step, not
built yet -- unaffected by this rework, since it only changes the input
to `EdgePct_pos`.

**`ValAdj` is EdgeRaw's default sort** (`build_edge_frame` sorts
descending by it, unconditionally). This replaces the old Leverage-
descending sort (with a CeilPct fallback while ownership was unpublished)
-- see "Leverage and OwnStatus" below for why Leverage was demoted off
every primary sort in the first place. Unlike that old sort, `ValAdj`
never depends on whether TFFB has published real ownership yet, so there
is no fallback branch any more.

**Keep `Val`.** It didn't go away -- `Val >= 3.0` (3 points per $1,000,
roughly 150 points, which wins DK cash lineups about 90% of the time) is
a real, useful cash threshold. Bad sort key, good filter line.

**Within-position, not cross-position.** Both percentiles feeding the
blend are ranked within each player's own position (same convention as
`CeilPct`) -- so `ValAdj` is already comparable across positions and is
stepped on its own value (see "Highlighting: within-position steps and smooth gradients"
below). This also means a thin
position's best player can post a very high `ValAdj` on a raw production
level an average player at a deeper position would beat easily -- the
fix targeted comparing players WITHIN the same position fairly, and does
not promise `ValAdj` is a fair cross-position ranking. (A previous, more
extreme version of this -- several $3,200-3,900 TEs projected ~10-11
points outranking a $6,400 QB projected 26.0 -- was actually the Fix 2
backup-pile-inflation bug above, not this structural point on its own;
that specific case is fixed. This paragraph's weaker claim, that a thin
position's TOP player can still rank ahead of a deeper position's
average one on raw production, remains true by design.)

## Highlighting: within-position steps and smooth gradients (Sam, 2026-10-01)

Every scaled column is coloured, and **zeros and blanks are never part of it**. A
real zero gets only the flat grey chip (`ZERO_GREY_BG`, added last so it wins); Sam
zeroes promo/bonus rows by hand and they must not skew the real numbers.

It replaces Round 5 item 3's five wide percentile bands (2026-09-29). Sam: "visually
it's hard to understand why 3 is white and 3.14 is light green", "I like the position
stuff", "I don't want anything fixed". Two shapes, set per column by
`sheet_color_scales.FIELD_COLOR_SCALES`:

**Steps -- the player metrics, compared within position.** `ProjPts`, `AggPts`, `Pts`,
`Ceiling`/`Ceil`, `Val`, `CeilVal` read a hidden within-position percentile helper
(`derived.PLAYER_METRIC_PCT_COLUMNS`: `ProjPts%ile`, ..., computed once in `derived.py`
over the rosterable pool, zeros/blanks excluded, then linked onto Player Pool, Lineups and
PlayerPoolRaw through the INTERNAL group), so a QB is compared with QBs only and a player is
the same colour on every tab. `ValAdj`, `CeilPct` and `GameEnv` are already 0-100 percentile
scores and step on their own value. A percentile `p` is shaded like this:

| p | shade |
|---|---|
| 40 to 60 | plain |
| 60-65, 65-70, 70-75 | 3 light greens, one per 5 points |
| 75 to 97.5 | 9 greens, one per 2.5 points (finest where the top players live) |
| >= 97.5 | full green (`GRAD_MAX`) |
| 25-40 and below | the same ladder in reds, down to full red (`GRAD_MIN`) at <= 2.5 |

(`STEP_EDGES`: 13 shades per side, the distance from the middle `d = |p - 50|` growing by 5 out to
25 and by 2.5 from there to 47.5, then one open-ended shade; `STEP_PLAIN_HALF` = 10.) Each shade is a
straight blend from white to the strong colour, `amount` rising linearly with `d` from 12% to 100%,
so neighbouring steps differ by a soft tint -- no 3.00-vs-3.14 cliff -- and the half-size steps
spread a tight group of near-top players over distinguishable shades (Sam, 2026-10-02: the top 10
WRs "all projected within 5 points of each other" were hard to tell apart). The palette is the old
pastel gradient nudged about 15% of the way toward Sheets' default scale (`GRAD_MIN` ~#F2C0BF,
`GRAD_MAX` ~#A8DBB0): Sam found the default "way too much to stare at a whole sheet of" and a first
try at 40% too strong, but wanted a very slightly more prominent colour than the old pastels. The rules are CUSTOM_FORMULA rules with a *relative* row
reference (`=AND(ISNUMBER($AS2),$AS2>=60,$AS2<65)`), so a colour follows its row through any sort
or filter. (A true colour-scale gradient cannot do that per position: it only sees its own
range, so a per-position gradient is tied to fixed row runs and breaks as soon as the sheet is
sorted -- which is why the within-position colouring goes through the helpers.)
`dfs doctor`'s `pct-helpers` check fails if a tab has metric values but a completely blank
helper column, since the steps would then silently show no colour.

**Gradient -- everything without a position.** Game and team metrics (`PROE`, `Expl%`,
`Team Implied`, `O/U`/`OverUnder`/`Total`, `GPS`, `OppEPA`), `Own%`, `Used`, `Pace`, `Spread`,
`OppPosRank`, `Exposure` and the zero-centred columns are ONE smooth gradient over the column:

| Point | Value | Colour |
|---|---|---|
| low end | the 5th percentile of the column's NON-ZERO values | strong red |
| midpoint | the MEDIAN of the column's non-zero values | white |
| high end | the 95th percentile of the column's non-zero values | strong green |

All three are live formulas over the column itself (`_zero_exclude_formula`:
`PERCENTILE(FILTER(range,range<>0),q)` and `MEDIAN(FILTER(...))`, absolute references; a
column in several row blocks combines every block into one computation). Values beyond the
5th/95th percentile stay at the end colour. `Pace`, `Spread`, `OppPosRank` and `Exposure` are
reversed (LOW is good: green at the low end); `Spread` keeps zero as a real value (a pick'em),
so it has no grey chip. `ImpliedMove`, `TotMove`, `SpdMove` and `Leverage` (CeilPct - OwnPct,
-100..+100) are *diverging*: white AT ZERO with symmetric ends (`diverging_anchor_kwargs`), no
grey zero. The ownership columns (`Own%`, `GppOwn`, `CashOwn`, `OurOwn`) are the ones NOT anchored to their own
median: white -> light orange -> the Chalk map's orange (`#FCD9A8`; Plan N, Sam 2026-11-06: the old amber -> pale
red read almost white) with the light orange at the 20% CHALK line, the low end the lowest non-zero value and the
high end the real maximum. Every anchor reads the column through `IFERROR` (`_numbers`): one `#N/A` cell used to
error the anchor, and Sheets then draws no colour at all (Week 9's Player Pool `Own%`); `dfs setup audit-style`
checks the colour the sheet actually renders on every ownership column (`sheet_audit.ownership_colour_issues`). Ownership is right-skewed, so a median midpoint (~5%)
crushes nearly every value into one pale amber -- Week 3 feedback A2, and again 2026-10-02 ("really
flat in terms of colour spread") when I had moved it to the median under "nothing fixed".

On Player Pool and Lineups a gradient column's blocks (one per position / lineup) are ONE rule
over the union of the blocks, so totals and header rows between them stay out of it
(`grouped_column_rule_specs`); Lineups carries about 21 gradient rules plus the steps instead of
hundreds of per-block rules. The five-band machinery (`band_rule_specs`, `LEVERAGE_BANDS`,
`RANK_BANDS`, `PERCENTRANK` rules for the game metrics) is deleted.

**Known limitation.** A Slate Grid `Spread` column is signed
home-perspective and is not banded.

`Salary`/`DK Sal` are never colour-scaled anywhere on any tab -- a
constraint on a lineup, not a quality worth ranking; colouring it would
imply cheap is inherently good.

## CeilPct

This player's `Ceiling` percentile rank **within their position** (QB vs
QB, RB vs RB, etc.), 0-100. Implementation
(`derived._percentile_within`): `series.groupby(position).rank(pct=True) *
100`. Reads as "how often would this player realistically be the optimal
play at his position" -- a proxy for upside independent of ownership.
`NaN` (missing `Ceiling`) stays `NaN` here too; pandas' `rank()` already
excludes them from the ranking rather than treating them as the lowest
value. `OwnPct` (below) is the same computation applied to `ProjOwn`.

## Leverage and OwnStatus

**A note on names, Phase 6, Parts 2 and 7.9 (2026-09-17):** this section
(and `CeilPct`'s own note above) still says `ProjOwn`/`OwnPct` throughout,
because those are `build_edge_frame`'s own internal pandas column names
for TFFB's raw projected-ownership figure and its percentile rank --
`OwnPct` is still computed exactly this way internally, right up until
the function's very last line, and used for nothing except the Leverage
subtraction below. **`OwnPct` itself is not written to `EdgeRaw` any
more** -- Part 7.9 dropped it from the sheet-facing output entirely,
since this Leverage formula was its only consumer anywhere in the
codebase (verified by grep before removing). `LevBasis` (further below)
was renamed to `OwnStatus` in that same pass, once Leverage's own
demotion (Part 7.1) left it gating `Own%`, a spine column, rather than
describing Leverage.

The column actually written to `EdgeRaw` for ownership itself is called
`Own%`, rescaled from `ProjOwn`'s original 0-100 number to a 0-1 fraction
(`merged["ProjOwn"] = merged["ProjOwn"] / 100`, then renamed) so it
matches the already-0-1 `Own%` on `PlayerPoolRaw`/`Player Pool`/`Lineups`
-- one shared name, one shared scale, across every tab. `_percentile_
within` (what computes `OwnPct`, just below) is scale-invariant by
construction, so this rescale changed nothing about `OwnPct`/`Leverage`'s
own math -- only `CHALK_OWNERSHIP_THRESHOLD` (see the `Flags` section
below) needed a matching unit change.

`OwnPct` is `ProjOwn`'s percentile rank **within position**, computed the
same way `CeilPct` is (`derived._percentile_within`). `Leverage = CeilPct
− OwnPct` -- both sides are now the same kind of number (a 0-100
percentile), so the subtraction is a real gap, roughly **-100..100**,
centered near 0. A positive number means "this player's ceiling rank
outpaces how much he'll be owned" -- genuine leverage.

**This replaced a scale bug.** The original formula was `CeilPct −
ProjOwn` -- subtracting `ProjOwn` *unranked*, as a raw ownership
percentage. `CeilPct` is uniform 0-100 with mean 50; raw `ProjOwn` is
heavily right-skewed, with most of a 743-player slate under 5% and a
handful of chalk plays at 25-40%. Subtracting a raw percentage from a
percentile doesn't cancel scales the way it looks like it should -- on a
real slate the result centered near 45, not 0, so the `Flag` column's
threshold of 15 was effectively flagging anyone above roughly the 15th
percentile of ceiling: "just about every cell gets marked as leverage,"
as reported against a real week with ownership published. The fix is to
rank-normalize `ProjOwn` onto the same percentile scale before
subtracting, exactly as `CeilPct` already does for `Ceiling`.

TFFB's `ProjOwn` reads **0 for every player** until TFFB computes real
ownership, which usually happens midweek. In that window there is no real
ownership signal to rank against -- `OwnPct` and `Leverage` are left
**BLANK** rather than showing a number that looks like leverage but
isn't; a confident wrong number is worse than an empty cell. `EdgeRaw`'s
row order still ranks usefully in that window (see below), it's only the
`Leverage`/`OwnPct` *columns* that go blank.

`OwnStatus` (`LevBasis` before Part 7.9's rename) names which case is in
effect, computed once for the whole frame (not per player): `"real"` once
ownership is published for **more than half of the rosterable pool**
(`OWNERSHIP_PUBLISHED_SHARE_THRESHOLD = 0.5`, measured over
`VAL_ADJ_ROSTERABLE_TOP_N`, the same reference population `ValAdj` uses),
**or** once the slate's `ProjOwn` (fractions) sums to at least
`OWNERSHIP_PUBLISHED_SUM_THRESHOLD = 6.0` (two-thirds of DraftKings' 900%),
else `"unpublished"` (`derived.ownership_published`). The sum is for a small
slate, whose pool is nearly every player listed while TFFB publishes only for
the likely-rostered: Thanksgiving 2026 had 73 of 148 owned (49%, under the
share rule) summing to 933%. A partial early publish (10 players, 120%) stays
unpublished; on every 2026 main-slate snapshot the result is unchanged. It has exactly one job now: a data-freshness marker
telling you whether ownership has been published yet, not a second
formula to reason about.

**Phase 6, Part 1.4 (2026-09-17):** this used to be `.any()` -- a single
non-zero `ProjOwn` (one early-published player, a data glitch, a bye-week
artifact) flipped the WHOLE slate to `"real"`, computing `OwnPct`/
`Leverage` as a percentile over a column that was still ~99% zeros for
everyone else. Reproduced live before the fix: this marker (`LevBasis` at
the time) read `"real"` while every `ProjOwn` on `EdgeRaw` still read
`0.0%` and every `Leverage` cell was blank. A share threshold requires
ownership to be genuinely published for a majority of the slate, not just
present for one player.

**Week 3 follow-ups, Item 4 (2026-09-23):** "majority of the slate" was
still measured over every player DraftKings lists, not the rosterable
pool -- but TFFB only ever publishes ownership for players who'll
actually be rostered, so that share tops out around 38% and can never
cross 0.5. Live symptom, all season: `OwnStatus` read `"unpublished"` and
`Leverage` was blank even on a Sunday with ownership clearly out.
Verified on the real 2026-09-20 snapshot: 38% over the whole 668-player
list (reads unpublished) vs. 90% over the 250-player rosterable pool
(clearly published). Same denominator mistake as `ValAdj` (Fix 2), same
fix: measure the share against the pool.

**Sort order.** `Leverage` is no longer a primary sort anywhere (Part
7.1) -- `build_edge_frame` sorts the frame by `ValAdj` descending instead
(Part 7.2, see "ValAdj" above), unconditionally, regardless of whether
`OwnStatus` is `"real"` or `"unpublished"`. Its demotion is indefinite,
not "revisit after a full season of ownership logs" -- that revisit
condition depended on hand-logged DK ownership CSVs that aren't coming
(Week 3 follow-ups, Item 3; see `docs/planning/ROADMAP.md`'s "Deliberately
not doing" section). Treat `Leverage` as directional at best.

## GameEnv (rebuilt Part C, C7, 2026-09-25)

Computed once per unique game (`derived._game_env_scores`), then broadcast
to every player in it. Originally pure Vegas (total + spread tightness);
C7 adds two real game-environment inputs now that they're computed
(`Pace`/`PROE`, below), an equal-weight percentile blend of four inputs:

```
ou_pct        = this game's Over/Under, percentile rank across every game on the slate
tightness_pct = (1 − |Spread| percentile rank across every game on the slate)
pace_pct      = (1 − combined Pace percentile rank across every game on the slate)  -- faster = higher
proe_pct      = combined PROE percentile rank across every game on the slate         -- pass-heavier = higher
GameEnv       = weighted mean of the four above, GAME_ENV_WEIGHTS = 0.25 each, renormalized over
                whichever inputs aren't blank for a given game
```

"Combined" Pace/PROE is the mean of both teams' own value in that game
(`team_metrics.combined_by_game`) -- never player-count-weighted (a team
with 20 rostered players and a team with 15 both count once). Equal
weighting is the starting point Sam asked for, not a tuned result.

**Fail-soft, by construction, not a special case:** `derived.
_game_env_scores` renormalizes the weighted mean over whatever inputs
aren't `NaN` for a given game (`team_metrics.weighted_mean_skipna`). If
`pbp` didn't sync this run, `Pace`/`PROE` are blank for every game, and
the renormalized mean of just `total`/`spread_tightness` **is** the exact
pre-C7 formula -- no separate fallback branch needed, and no printed
warning needed beyond the one `sources/edge.py` already prints when `pbp`
itself fails to load.

Higher total (more expected scoring), a tighter spread (more competitive,
more reason for the trailing team to keep throwing), faster pace and a
higher pass rate over expected all push `GameEnv` up. `OU`/`Spread` are
still the Vegas context TFFB already attaches to each player
(`projections.csv`) -- deliberately *not* cross-referenced against the
separately-synced `nfl_odds` source, for the reason already given before
C7: that source is keyed by team nickname/abbreviation rather than DK's
team codes, and a name-matching layer just to double-check numbers TFFB
already provides isn't worth the join risk.

`Expl%` (below) is deliberately **not** one of GameEnv's four inputs --
Sam's own instruction: it stays a readable column on its own.

## Pace, PROE, Expl% (Part C, C7, 2026-09-25)

Season-to-date per-TEAM offense metrics from nflverse's free play-by-play
release (`sources/nflverse_pbp.py`, pure math in `team_metrics.py`), one
value per team broadcast to every player on it (`derived.
_attach_team_metrics`). Placed in the collapsed **Game** group,
immediately after `GameEnv` (all three feed it except `Expl%`, which
doesn't feed anything -- see above).

**Neutral-script filter**, for `Pace`/`PROE` only: `0.2 ≤ wp ≤ 0.8` (the
*possession* team's own win probability -- verified live that a road
team's own early-game snap reads close to 0.5, not the home team's
complement), `qtr ≤ 3`, and `half_seconds_remaining > 120` (excludes the
hurry-up/clock-killing final two minutes of a half). Blowouts and
two-minute drills distort both pace and play-calling independent of a
team's real identity.

```
Pace  = mean seconds between consecutive real offensive snaps (play_type in {pass, run})
        within the same drive, neutral script only. Lower is faster, so its bands are reversed
        (the fastest teams are green -- see "Highlighting: within-position steps and smooth gradients").
PROE  = mean pass_oe (nflverse's own pass-rate-over-expected model) over the same
        neutral-script scrimmage plays. Higher = pass-heavier than the situation implies.
Expl% = share of ALL scrimmage plays (every game state) gaining ≥20 yards on a pass
        (nflverse's own `pass` indicator, not a play_type string match) or ≥10 on a rush
        (`rush` indicator). Naturally excludes kneels/spikes/no-play penalties, since
        none of those are `play_type in {pass, run}`.
```

**Early-season blend**, all three metrics, per team:

```
weight_current = games_played / (games_played + PBP_PRIOR_WEIGHT_GAMES)
value          = weight_current * this_season + (1 − weight_current) * last_season_full_season_value
```

`PBP_PRIOR_WEIGHT_GAMES = 4.0` -- a defensible starting value, not fit to
anything (only one week of this data exists so far): at 2 games played
(most teams, week 3), `weight_current` = 2/6 = 33%, mostly last season's
shape; at 8 games (roughly mid-season) it's already 67%; it never fully
reaches 100% (81% at a full 17-game season), which is the right shape --
a small-sample current season should never fully drown out the prior one,
even late. A team missing one side of the blend (no current-season
neutral-script sample yet; or, not expected for an existing franchise but
handled anyway, no prior-season row) falls back to whichever side it has,
never a fabricated average against a 0. **Known limitation, stated rather
than hidden:** a team with major coaching/scheme turnover makes last
season a poor prior for *this* team specifically -- not detectable from
the data itself, so this blend can't correct for it. Re-tune
`PBP_PRIOR_WEIGHT_GAMES` once a full season of real week-over-week data
exists, the same way `LEVERAGE_FLAG_TOP_SHARE`/`LINE_MOVE_FLAG_THRESHOLD`
were.

**Fail-soft:** `pbp` failing to fetch this run blanks all three columns
for every row (never a fabricated value), and `sources/edge.py` prints a
warning; `GameEnv` degrades as described above rather than going blank in
turn.

Data source: nflverse's play-by-play parquet release (`https://github.com/
nflverse/nflverse-data/releases/download/pbp/play_by_play_{season}.parquet`),
current season plus the prior season for the blend above -- release-asset
URLs only (a `.../raw/...` URL 403s in some environments). Verified live
(2026-09-25): the 2026 file, three weeks in, is 2.5MB; the completed 2025
season is 19MB. Refetched in full on every `dfs sync`, same as every other
Part C source -- `pbp` is deliberately excluded from `dfs sync --live`'s
source list (`sources/__init__.py`), same treatment `sleeper`/
`fantasypros`/`snaps` already get, since a season-to-date team aggregate
barely changes between two live-sync passes on the same day and isn't
worth the extra bandwidth/time on the "fast pass."

## GPS (2026-09-26; corrected Round 5 item 5c, 2026-09-29)

Kyle Borgognoni's (@kyle_borg) weekly "Pace of Play: Matchups & Stacks for
Week N" article on TFFB (Sam's existing subscription -- not a new paid
source). Each week he publishes a CSV alongside the article, one row per
team (`sources/tffb_gps.py`). Two numbers matter here:

```
GPS          = 1-5, this game's overall pace/scoring-environment score.
ImpliedTotal = this team's "Implied Total" column.
```

**`Implied Total` is Vegas, not a model.** The original build treated it as
a pace/EPA model's own team score and surfaced `ModelImplied` (EdgeRaw) and
`Model Tot`/`Tot Δ`/`Model Spd`/`Spd Δ` (Slate Grid/Board) as a "model vs
market" comparison. Checked against the Week 3 worksheet: it matches the
Vegas total and spread exactly for 12 of 16 games, and the other four are
two PAIRS OF ROWS SWAPPED in the source (NE@JAX ↔ KC@MIA, TEN@NYG ↔
SEA@WAS) -- our own odds snapshots had those lines set since Monday,
before the article went up. So there was never a model signal in it, and
the deltas only measured how out of date Vegas was. **All five columns
were removed.** `GPS` itself stays.

**GPS is not purely mechanical.** It blends team implied totals, neutral
pace, EPA per dropback and per rush, and PROE, but the published 1-5 score
also folds in the author's own judgement -- treat it the way you'd treat
any expert's rating, not a formula you could reproduce from the raw inputs
alone.

**Where it shows.** Slate Grid's `GPS` and the Board's Slate shape `GPS`
read `GPSRaw` directly, off the HOME team's row (`GPS` is a per-GAME score,
never an EdgeRaw column). Both are banded like `Total` (the `game` bands: a live
`PERCENTRANK` against the column's own range -- see "Highlighting: within-position steps and smooth gradients").

**`ImpliedTotal` stays in the snapshot as a sanity check only**
(`gps_check.py`). A row swap in the source means a game's `GPS` describes
the wrong game, and it shows up as a big miss against our own odds. Vegas
implied points come from GamesRaw's `Total`/`Spread` (positive `Spread` =
home favoured):

```
home implied = (Total + Spread) / 2        away implied = (Total - Spread) / 2
```

A game is flagged when EITHER team's `ImpliedTotal` is off its Vegas
implied total by more than **`GPS_IMPLIED_MISMATCH_PTS = 1.5`** points:

- `dfs sync` logs a warning naming the game (`sources/edge.py`,
  `gps_check.find_gps_mismatches`);
- the game's `GPS` cell gets a muted amber chip. The chip reads a hidden
  helper (`GPS off Vegas` on Slate Grid, a hidden column past the Board's
  join keys) because a conditional-format rule can't reference `GPSRaw`
  directly; the helper is the sheet-side twin of the Python check
  (`sheet_views._gps_mismatch_formula`). It is blank -- never a fabricated
  0 -- when GPS or the line is missing.

**Fail-soft, timing.** The article publishes Wednesday; if this week's
isn't up yet, `tffb_gps.py` raises (never guesses a slug, never falls back
to last week's file -- `dfs week new` already clears `data/current/`),
`sync.py`'s normal failure path logs it and moves on, and `GPS` simply reads
blank until the next sync after publication. Not in `LIVE_SYNC_SOURCES` --
like `sos_*`/`snaps`/`pbp`, a weekly-cadence source has nothing new to gain
from a fast live-sync pass.

**A named slate.** Thanksgiving's article has no week number, so a secondary
slate's article is the one that names it: its day word (`saturday`) or a
holiday that falls on its date (Thanksgiving, the fourth Thursday of November;
Black Friday, the day after; Christmas, December 25). An article that also
names a week must name this week. The main slate keeps the `week N` match and
never takes an article naming a secondary slate; in the playoffs (no week
number: `nfl_calendar` stops at week 18) it takes the round of today's date,
counted in whole weeks from week 18's Tuesday (1 Wild Card, 2 Divisional, 3
Conference/Championship, 5 Super Bowl). `[slates.<key>] gps_url` overrides the
search. A secondary slate keeps the CSV rows of its own DraftKings teams; a
slate team the CSV lacks is a warning, and a CSV with none of them fails
(another slate's article).

## OppEPA (Round 5 item 9, 2026-09-29)

`OppPosRank` is TFFB's fantasy-points-allowed rank, and after three weeks
it is very noisy. `OppEPA` is a steadier matchup signal from the SAME
nflverse play-by-play the offensive metrics already use -- no new source.
One column, in the collapsed **Game** group right beside `OppPosRank`;
`OppPosRank` stays.

**Per-defense inputs** (`team_metrics.py`, per `defteam`, season to date):

```
DefEPA/Pass = mean epa on pass plays allowed   (pass == 1)
DefEPA/Rush = mean epa on rush plays allowed   (rush == 1)
DefSucc%    = mean success allowed, as 0-100
OffEPA/Play = mean epa per scrimmage play an OFFENSE produced (posteam)
```

Same real-scrimmage-snap filter as the offensive metrics (`play_type` in
{pass, run}: no kneels, spikes or no-plays). Unlike `Pace`/`PROE` these use
**all game states** -- no neutral-script filter -- because a defense's
efficiency allowed is what it is regardless of the score. Each is blended
with last season's full-season value exactly as `Pace`/`PROE` are
(`blend_with_prior`, `PBP_PRIOR_WEIGHT_GAMES = 4`); EPA keeps three decimals
(`EPA_DECIMALS`), success/pace two.

**Each player's row takes his opponent's value -- higher always means a
softer matchup:**

| Position | `OppEPA` is |
|---|---|
| QB, WR, TE | the opponent defense's `DefEPA/Pass` |
| RB | the opponent defense's `DefEPA/Rush` |
| DST | **minus** the opposing OFFENSE's `OffEPA/Play` |

A bad offense (negative EPA/play) is a good matchup for a defense, so the
DST's sign is flipped to keep "higher = better matchup" for every position.
A team missing from the pbp data -- or pbp not synced at all -- leaves
`OppEPA` blank, never 0. Coloured with the `game` bands, like `PROE`/`Expl%`
(`FIELD_COLOR_SCALES["OppEPA"]`; higher = greener -- see "Highlighting: within-position steps and
smooth gradients"), formatted to three decimals.

**One-time cross-check against a public team-stats site** (2026-09-29, current season
through Week 3, unblended, all plays): our EPA/play tracks theirs closely
in rank (r = 0.99 for offense and defense, 0.96 for success %) but sits a
near-constant **+0.04 EPA/play higher** for every team, almost all of it on
pass plays (+0.065 EPA/pass; EPA/rush is -0.01). After removing that offset
the largest miss is 0.046. Our league mean is +0.007 (as expected for
scrimmage plays); theirs is -0.033. Including penalty (`no_play`) snaps,
kneels and spikes did NOT reproduce their per-team totals, so the offset is
not explained by those filters alone (likely a different EPA model/
population on their side). The filters were deliberately not tuned to match.
Because `OppEPA` is only ever compared across the slate, a uniform offset
doesn't change what it says.

## OverUnder, Spread

Straight passthrough from the same Vegas context `GameEnv` already
computes from (TFFB's `OU`/`Spread` fields on `projections.csv`) --
computed into `GameEnv` since the start, but never surfaced as their own
columns until Fix 2.3. Named `OverUnder`, not `OU`, so its header doesn't
collide with Player Pool/Lineups' own `O/U` column, which is sourced from
a different tab (`oddsFinal` via `PlayerPoolRaw`) and isn't guaranteed to
agree number-for-number with TFFB's figure.

## Board's "Shootout?" flag (Slate shape, Part 3, 2026-09-22)

`derived.SHOOTOUT_TOTAL_THRESHOLD = 48.0` -- a game's Vegas total (the
same `Total`/`OverUnder` figure documented above, read off `GamesRaw` for
this panel) at or above this reads "Shootout" on the Board's Slate shape
section. A standard DFS heuristic, **not** empirically tuned against a
real slate the way `LEVERAGE_FLAG_THRESHOLD` below was -- a first-pass
number Sam should sanity-check once he's looked at a few real weeks and
compared "flagged as a shootout" against how those games actually played.

## Board's Punt finder / Stack candidates / per-position row counts (Board Fixes, 2026-09-25)

**Punt finder** used to flag `Salary < PUNT_SALARY_CEILING = 4000` flat --
a ceiling DK's own QB/RB pricing floor sits above, so it could never fire
for those two positions. `sheet_views.PUNT_SALARY_WINDOW = 1000` replaces
it: a play is a punt if its `Salary` is within `PUNT_SALARY_WINDOW` of
**that position's own** live per-slate minimum salary (`MINIFS` over
EdgeRaw's pooled rows for the position), so the window moves with
whatever the slate actually costs at each position instead of a single
number tuned for RB/WR/TE/DST. Pool diagnostics' `Gap` column ("No <POS>
within $1,000 of the slate min") uses the same threshold, same reasoning.

**Stack candidates** covers `sheet_views._STACK_GAMES = 8` games (the
highest-`OverUnder` games on the slate, same source as Slate shape's own
sort), two rows per game (one per team): QB, WR1/WR2/WR3 (by `TmRank`
within the team's own WRs), TE1, RB1, and a `Total` column repeating that
game's OverUnder for at-a-glance sorting -- 14 columns (`BOARD_STACK_COLHEADER`),
up from the original QB+WR1+TE1 3-slot version. The hidden Slate-shape
join-key columns (`BOARD_SLATE_GAMEID_COL_INDEX`/`AWAY_COL_INDEX`/
`HOME_COL_INDEX`) sit past this block's width, derived from
`BOARD_MAX_VISIBLE_COL_INDEX` rather than a hardcoded column letter, so a
future width change can't silently collide with them again.

**Per-position leaders / Punt finder row counts** used to be a flat 5 rows
per position for Leaders (Punt finder inherited whatever Leaders used).
`sheet_views.BOARD_ROWS_PER_POSITION = {"QB": 5, "RB": 8, "WR": 10, "TE":
5, "DST": 5}` replaces the flat count for both panels -- deeper for
RB/WR since those positions have more real rostering options per slate
than QB/TE/DST -- with a thin top border between each position's block so
the boundary reads at a glance without needing the sub-label row (below)
for it.

A sub-label row above each Per-position leaders block now names its own
sort ("Best ValAdj" / "Highest ProjPts") -- Leaders stacks two
differently-sorted blocks side by side and there was previously no way to
tell which was which without checking column headers across the tab.

## Stadium, Roof, Wind

`Stadium`/`Roof` are looked up from `GamesRaw` by team code (each team's
row appears once whether it played home or away that week) -- blank if
`nflverse_games` hasn't been synced this run. `Wind` is then looked up
from `WeatherRaw` by that game's `GameId` -- blank for dome games (weather
is only fetched for `Roof == outdoors` games in the first place) or if
`weather` hasn't synced.

## ImpliedMove, TotMove, SpdMove

`ImpliedMove`/`TotMove`/`SpdMove` = `line_movement.diff_odds()`'s
`TeamPointsDelta`/`TotalDelta`/`SpreadDelta` for this player's team,
joined onto `EdgeRaw` by team code. All three were always computed by
`diff_odds()`; before Fix 2.2 only `TeamPointsDelta` reached `EdgeRaw`,
under the name `LineMove` -- a name that didn't say *which* line had
moved once two more were added alongside it. `ImpliedMove` is the direct
rename (team implied points, same number `LineMove` always was);
`TotMove` (game total) and `SpdMove` (spread) are newly surfaced. The
`Flags` column's `IMPL↑`/`IMPL↓` keys off `ImpliedMove` specifically --
`TotMove`/`SpdMove` are shown for context but don't drive that flag.

**Baseline**: the diff is `(current nfl_odds sync) − (the first nfl_odds
snapshot of the current NFL week)`. This was originally diffed against
just *the previous sync* -- reverted because that baseline depends
entirely on how often `dfs sync` happens to run: the exact same real
Vegas move could show as a big number or nothing at all depending on sync
cadence, which is noise, not signal. Diffing against a fixed week-start
baseline (`nfl_calendar.week_start_date` + `store.load_since`) means the
same real-world move always produces the same number regardless of how
many times you've synced since. `dfs odds movement` is a separate,
terminal-only report that still answers the different question "what
moved since I last ran a sync" -- useful before deciding whether to
re-sync, but not the same numbers as `EdgeRaw`'s `ImpliedMove`/`TotMove`/
`SpdMove`.

**`diff_odds()` internals** (`line_movement.py`): joins two `nfl_odds`
snapshots on `abbr` (Rotowire's own DK-compatible team code); computes
`SpreadDelta`, `TotalDelta`, `TeamPointsDelta` as `current − baseline` for
each; sorts by `|TeamPointsDelta|` descending. A team present in only one
of the two snapshots (a bye week resolving, a rare mid-week schedule
change) is dropped from the diff rather than guessed at.

`TeamPointsDelta` (`ImpliedMove`) specifically is the delta in this team's
Vegas-implied point total (`total/2 ± spread/2`, computed upstream by
Rotowire, not by this project) -- a team's *own* expected points
changing, not just the game's total or spread moving in the abstract.

## GameStart

No calculation -- a straight passthrough. TFFB's `projections.csv`
already carries each player's game kickoff time as an ISO-8601 UTC
timestamp; it's just included in `EdgeRaw`'s final column selection so
`dfs lineups late-swap` (below) can read it without reaching back into a
different CSV.

## Avail

DraftKings' own `Status` field, verbatim (`Q`/`OUT`/`IR`/blank). No
transformation.

## GameID and TmRank (Part 7.4, 2026-09-18) -- making stacks visible

`GameID` is `nflverse_games`' own game identifier (`"2026_02_DET_BUF"`),
already computed internally (as the join key that attaches `Stadium`/
`Roof`/`Wind`) but never surfaced before this -- kept now, renamed to
this column's own header text. Two players sharing this value are in the
same game, which is what makes a stack (or a same-game guardrail
violation) computable at all.

`TmRank = ` this player's rank by `Salary` descending within his own
`Team` AND `Position`, ties broken by `Name` ascending for a
deterministic result regardless of the frame's own row order (which
changes every sync, since `EdgeRaw` sorts by `ValAdj`). 1 is the
highest-salaried player at that position on that team -- read alongside
`Position`, a `TmRank` of 1 at `WR` means "this team's WR1."

**This is a proxy, not a measurement.** Salary reflects the market's own
belief about a player's usage, not his actual target share -- two
different things that happen to correlate loosely. Never read `TmRank`
as "this player gets N% of targets"; it answers "how does the market
price this player relative to his own teammates at the position," which
is a usable stand-in for target hierarchy but not the same claim. This is
also why `TmRank` gets no colour scale (`sheet_style.FIELD_COLOR_SCALES`)
-- scaling it would visually imply it's a ranked quality worth optimizing
toward, the exact framing this section warns against.

## Lineups guardrails: DST vs. own QB, and one RB per game (Part 7.4)

Two of Part 7.4's three stacking rules are simply correct for both cash
and GPP lineups alike, so they're real `Issues`-column warnings (the
third, stack SHAPE -- QB+1 vs QB+2 vs QB+3 -- is a judgment call that
depends on contest type Sam doesn't tag per lineup, so it's REPORTED in
the lineup-metrics block instead, never warned about -- see Part 7.5).

**1. Never roster a DST against your own QB's team.** Correlation -0.46
in the underlying review -- the single largest coefficient anywhere in
it. When this DST scores well (sacks, turnovers, a defensive/special-
teams score), it is specifically at the expense of the offense it just
beat, which is exactly the QB you rostered if he plays for that
opponent.

```
qb_team = INDEX(Team_range, MATCH("QB", Position_range, 0))
dst_opp = INDEX(Opp_range, MATCH("DST", Position_range, 0))
violation = qb_team <> "" AND dst_opp <> "" AND qb_team = dst_opp
```

Both `INDEX`/`MATCH` lookups are wrapped in `IFERROR` -- a still-partial
lineup missing a QB or a DST degrades to "no violation possible yet,"
never a broken `#N/A` cell.

**2. Max one RB per game.** A self-referential `COUNTIFS` inside
`SUMPRODUCT` -- for every RB row, count how many RB rows (including
itself) share its `GameID`; a violation exists if any such count exceeds
1:

```
= SUMPRODUCT((Position_range="RB") * (GameID_range<>"") * (COUNTIFS(Position_range,"RB",GameID_range,GameID_range) > 1)) > 0
```

The `GameID_range<>""` term is load-bearing, not defensive filler: found
live (2026-09-19) that Lineups' `GameID` is always a FORMULA cell
(`=IF($A="","",VLOOKUP(...))`), so an unfilled slot's `GameID` is a
formula-produced `""`, not a genuinely blank cell -- and `COUNTIFS`
treats two formula-blank `""` cells as matching each other, unlike two
truly-blank (never-typed) cells, which don't match. Without this term,
the check fired on almost every incomplete lineup with 2+ unfilled RB
slots (the two fixed RB-slot rows, both blank). An earlier verification
pass on the template's Scratch tab had tested the wrong shape (both
`Position` and `GameID` genuinely blank, which trivially can't match
since `Position="RB"` is already false for a blank cell) and wrongly
concluded the un-guarded formula was safe.

Both formulas were confirmed empirically on the template's Scratch tab
before shipping -- a violating lineup shape and a clean one, read back
both directions -- since `COUNTIFS` accepting a RANGE (not a single
value) as its own criteria argument, correctly broadcasting elementwise
inside `SUMPRODUCT`, was worth verifying rather than assuming, the same
"verify live" discipline this project applies to any new Sheets-formula
mechanism (see `sheet_pool_formulas.py`'s own `MATCH`-broadcast note for
a case where the equivalent assumption would have been WRONG).

**Combining with the existing cap/completeness check.** A real stack
violation is appended alongside whatever `OVER`/`INCOMPLETE`/`OK` the
totals row already resolved to -- e.g. `"OVER $500 RB/GAME"` -- rather
than replacing it, so one real problem can never silently hide another
(the same principle `Flags` already established, after Part 1.1's
`LINE_MOVE_FLAG_THRESHOLD` bug suppressed every other flag on ~95% of a
real slate). `"OK"` specifically IS replaced by a real violation (there's
nothing to combine it with -- "OK" just means nothing else fired).

**Deliberately not built: a QB+RB stack rule.** Sources in the
underlying review disagree wildly on this correlation (0.07 to 0.43),
and the two sources that measured it most carefully both call it
functionally zero -- not worth a rule that would flag real, harmless
lineups.

## The FLEX rule, and the weak-cash warning (Week 6)

**The FLEX rule** (`flex_order.py`; Sam: "the player with the latest start time should be in the flex"). DraftKings locks a slot when
its player's game starts, so the FLEX should hold the player who kicks off last. A legal lineup has one RB/WR/TE more than the base
slots (RB beyond 2, WR beyond 3, TE beyond 1): that is the **flex position**. Among its players the one with the **latest kickoff**
goes in FLEX and the others fill the position's slots. Only two names ever swap (the new FLEX player and the old one); no other slot moves.
It leaves a lineup alone, and says why, when:

| Case | What happens |
|---|---|
| the latest kickoff is shared by two or more players (a tie) | left as it is |
| either of the two games has started (`kickoff <= now`) | left as it is: a started player is never moved |
| a kickoff is missing for a player at the flex position | not checked |
| fewer than nine players, or no single surplus position | not checked |

Three places use it, and the same cases are pinned in each: **`dfs export`** reorders the exported rows before it writes the file
(`lineups.reorder_flex`, kickoffs from the synced edge frame by DraftKings id) and prints what it moved; the Lineups **`Issues`** FLEX
row says "Move X to FLEX (plays SNF)" (`sheet_style._flex_order_formula`, `NOW()` against `GameStart`, so the workbook's time zone is
`America/New_York`); **Lineup Tools > Fix FLEX order** in `Code.gs` (`planFlexSwap`) applies it to every block, kickoffs from EdgeRaw
`GameStart` by name, "now" read in Eastern time. TFFB's `GameStart` is Eastern wall-clock time labelled `Z` (`kickoff.py`), never UTC.
`plays_label`: Thursday `TNF`, Monday `MNF`, a Sunday kickoff at 7 pm Eastern or later `SNF`, otherwise `Sun 4:25 pm`.

**The weak-cash note.** A lineup whose Total-row marker is `Cash` and whose cash chance reads `under` (the band word,
`cash_core.UNDER`: a simulated chance below 45% on the calibrated line) gets `Weak for cash: under` in the grey `notes:`
on the row under its Total (`sheet_style._weak_cash_formula`, `_notes_formula`). The Total row's `Issues` cell holds only
what is broken (cap, completeness, DST/QB, RB/GAME). Quiet while the cell is blank and for a `GPP` or unmarked lineup. The cash chance cell
turns green at `lean`.

## Suggested lineups (`lineup_suggest.py`, Week 6)

`dfs lineups suggest` builds complete lineups from Sam's pool; nothing is random. **Candidates:** pool players tagged `Cash`/`Both` (cash builds) or `GPP`/`Both` (GPP builds) **plus every defense on the slate, pooled or not** (2026-10-17: `pool_for(any_dst=True)`; an empty pool stays empty; an unpooled DST does not count toward the GPP rule that a build is never all Cash-marked players), not OUT or IR,
game not started (`late_swap_search.swap_pool`), valued at the configured projection (`[projection] default`, `CalPts`, `ProjPts` where CalPts is blank). **Rules** (late swap's): salary cap, nine
slots with FLEX taking an RB, WR or TE, nobody twice, no DST against his own QB, at most one RB per game. **Cash builds** (default 1, blueprint Phase A): the best `CASH_TOP_K = 300` lineups by projection
(`late_swap_search.top_lineups`, branch-and-bound with the Lagrangian salary bound, exact); the builds are the top by **projection**
(`cash_key`: projection, then the cheaper, then the sorted names), so build 1 is the **Default**, and only the chosen builds are
simulated (`sim_inputs.N_SIMS = 20,000` draws, seed 0). **The core and the open spots** (`cash_core.cash_core`, pure): the
near-optimal set is every searched lineup within `NEAR_POINTS = 1.5` of the Default (all 300 inside means more may exist: shown as
"300+"); a Default player in at least `CORE_SHARE = 70%` of the set is core, every other slot is an open spot; a spot's candidates
are single swaps from the cash pool (the slot's positions, under the cap with the salary freed, every lineup rule kept, within 1.5
points of the Default), best projection first, at most `MAX_ALTERNATIVES = 2`, each shown as a difference (points, salary freed,
cash ownership, status) and "in N of M" (how many near lineups hold him). **The band:** the simulated chance against the field
average + the measured double-up offset (`data/model_cache/du_line.json`, refitted at every `dfs week close`), worded `under`
(< 45%), `coin flip` (45-55%) or `lean` (55%+), with the record of every cash build scored (`data/contests/cash_shown.csv`):
"lean: cash builds have cashed 14 of 25". The percentage itself is kept in the round's record for the calibration and never shown. **The cheap same-team pair** (`cash_pairs.py`, Sam's Week 11 note; cash only): two RB / WR / TE from one team who both cost under `[cash] cheap_salary` (default $6,000, never the QB or the DST: Sam's calls after Week 11's Default held Ayomanor $3,700 and Tate $5,500). When the best cash lineup holds one, the search runs again with "no cheap pair" as a rule and the pair's most-owned player in cash kept (`CashOwn`, else `Own%`; with no ownership yet, the best pair-free lineup; a branch dies the moment it holds a pair, and the exact search and the MILP checker hold the same rule, `LeafRules.cheap_salary`, one row per team). The Default keeps the pair only when its lineup beats that lineup by MORE than `[cash] cheap_pair_margin` (default 1.5 points); otherwise those lineups are the cash candidates, and the Default, its core and its open spots come from them. Both outcomes are flagged on the cash board: a pair kept ("Two cheap TEN WRs (...): +2.1 pts over the best lineup without Elic Ayomanor", that lineup behind it as a difference), a pair avoided ("...: Elic Ayomanor out, Carnell Tate kept (cash own Carnell Tate 60%, Elic Ayomanor 35%); the pair was only +0.2 pts over the best lineup without Elic Ayomanor", what changed behind it); a pair Sam made (one of them on Always use: an open-spot pick, "Someone else") is kept and flagged as his pick. The Sunday view's fifth check flags a pair in any cash lineup on the Lineups tab. `cheap_salary = 0` turns it off. **GPP builds** (which candidates are taken: "Filling the GPP count" below; a GPP build may use ANY pool player, whatever the mark, but never nine Cash-marked ones, `GPP_MIN_NOT_CASH_ONLY`): every candidate is one of the SHAPES in `lineup_shapes.py` (exact branch-and-bound with the shape as a rule on the finished lineup and a prune on the partial one, never a hard-coded pick). **A stack is the QB and one to three of his teammates at any skill position** (RB, WR or TE in any mix), **with or without a bring-back** (Sam, 2026-10-18: not forced, the simulator decides): `stack` (with a bring-back, a RB / WR / TE of the other team), `naked` (without), `rb_stack` (holds a RB of the QB's team), `game` (a stack and at least two RB / WR / TE of the other team), `rb_dst` (a stack and a RB with his own team's DST) and `contrarian` (a stack whose summed ownership is in the bottom third of the stacks the earlier searches found). Each QB is searched on his own, per shape for his best 40 (`stack`), 20 (`naked`, `rb_stack`) or 10 lineups (`GPP_PLAN`; a QB who cannot reach the shape in the pool, e.g. with no teammate in it, is skipped: `can_stack` / `can_reach`; the search cannot see that and used to spend his whole share of the time limit on it), cutting branches that can no longer reach the shape (`lineup_shapes.feasible_for`: it never rejects a lineup that can pass). `rb_dst` also fixes each QB's best `RB_DST_OPTIONS = 3` DSTs and a RB of the DST's team, `contrarian` his best `CONTRARIAN_CORES = 3` stack cores under the ownership cut, because a rule the search's bound cannot see makes a plain search slow. The searches run in the `GPP_PLAN` order and each gets its weight's share of the time left (the stack with a bring-back first, the biggest share), each other shape best-effort inside its time box (a note says when one is cut). A lineup that matches several shapes is kept once and tagged with all; its name says its make-up ("DET naked stack QB+RB+WR", "DET stack QB+2WR + ARI bring-back"). Candidates are ranked by `--rank`: `top1` (the default) by `p_gpp` alone, then projection, salary, names; `share` (Sam: not the default until it is retro-tested on his weeks) by their **Top 1% share**, `p_gpp / (1 + E[dups])` (`sim/dups.py`: `E[dups] = N * product(ownership) ** 0.5`, N = `--gpp-entries`, default 1,000; the exponent is a stated correction to the independence estimate, see `docs/SIM.md`, "Duplicates, the Top 1% share and build shapes"), then by `p_gpp`; without published ownership both ranks are `p_gpp` alone. Every build reports its ownership sum and product and its E[dups] whichever way it is ranked. A cash build also reports E[dups] in a double-up (`--double-up-entries`, default 3,000) and gets a warning at 25 or more, never a different pick. **Diversity:** each build differs from the earlier ones of its kind by at least `MIN_DIFFERENCE = 3` players.
The CASH builds use `choose`: greedy by rank, and when the exposure cap leaves it short it searches EVERY candidate for the first set (in rank order) that fits - exactly, so the limit is a count of placements (`BACKTRACK_NODES = 20,000`), never the clock. **Ties are canonical:** chances are counts of draws (on a quiet slate most GPP lineups reach the target in 0-5 of 1,500), so every ordering compares probabilities at `PROB_DECIMALS = 9` and ends in the lineup's sorted names, never in input order or the last bits of a float sum. **FLEX:** the latest kickoff of the surplus position (`flex_order`), ties to the lowest projection. **Exact search (off by default):** with `[builds] solver = "exact"` in config.toml (or in a `dfs backtest` settings file) the same searches run to the end with no budget, in seconds: each quarterback's stack search is split into cases in which the shape holds by construction (his first teammate, the first bring-back(s)), so the bound is tight and nothing dies at a leaf (`build_exact.py`; the rules, the objective, the anchors of `rb_dst` / `contrarian`, the simulator and the selection are unchanged; `docs/SIM.md`, "Exact search"). `solver = "milp"` is its independent checker (HiGHS, every rule a linear constraint, the next lineup from a no-good cut: `build_milp.py`), exact too but minutes a week. **Time:** a 120 s budget (`dfs lineups suggest --seconds N` changes it) (cash 40%, GPP the
rest, shared evenly between QBs); a 60-player pool takes about 4 s for the plain stacks (more on a real slate, see the phase times `dfs lineups suggest` prints) and the other shapes use what time is left; a cut-short search says so on the tab. Titles: `GPP build 4  ·  NO stack QB+2WR + NYG bring-back  ·  ~0.3 dupes`, `GPP build 5  ·  DET naked stack QB+RB+WR  ·  ~0.1 dupes`. **Order (2026-10-17):** the chosen lineups are listed Cash then GPP, each by quarterback (name A-Z) and then the highest `CalPts` total first (`display_key`), and numbered 1..n down that order (`number_builds`, so the title's number is the listed number); which lineups are chosen is still decided by the odds above. **Phase times:** the run prints how long each phase took (`SuggestReport.phases`: candidates, search, simulate, choose; the command adds the sheet read, simulator set-up, tab write and format).

**Filling the GPP count (`gpp_fill.py`; `--gpp N`, else the rules box's Builds wanted, else `BUILDS_PER_QB = 2` for every QB with a stack).** One build at a time, each the best candidate by the run's rank that fits everything already on the tab, under the whole rules box:

- **Quarterbacks:** every pooled QB with a legal stack gets one build, then every one a second, before anyone gets a third. At most `MAX_PER_QB = 3` each (`--max-per-qb K`, else `any QB: K` on Max exposure; a QB's own line, `Geno: 5`, wins over both). When QBs x K is less than N, K is raised just enough and a note says so. With more QBs than N, the N with the best first builds are used and the rest are named.
- **Caps:** a player is in at most `exposure_cap(n) = max(1, round(0.6 n))` of the n GPP builds (15 builds: 9), first builds and kept builds included. A cap in the rules wins; Always use and `more` have none; a typed floor above the 60% wins over it. A typed cap under a typed floor wins, and is reported.
- **Floors** (`Brown: >= 3`): until a floor is met the next build must hold one of those players (several when the builds left are too few for one each). A floor that is not met gets a note with the reason. Never use wins over a floor (reported as a problem before the search), and only a name typed in the rules box is ever used from outside the pool (any defense aside).
- **Supply:** a pick is passed over when it would leave a position without enough uncapped players for the builds to come; this gives way before anything is loosened.
- **Inside the search:** when a QB has no candidate left that fits, he is searched again (`lineup_suggest.gpp_search`, plan `FILL_PLAN`, always the exact search unless the solver is `milp`) with the players at their cap out of the pool, the floor player fixed in and every lineup too close to a build already taken cut off. These searches share a budget of `FILL_SECONDS = 120` (work, not wall seconds, like the main search's), and all simulations of a run use one set of draws.
- **Still short**, in this order, each step printed: the difference 3 to 2 (never when `min unique N` is typed), then the player cap 60% to 70% to 80%. What is typed in the rules box is never loosened (`any QB: K` is raised only when it cannot fill the count). Still short after that: a note names the players and the rules in the way.
- The run ends with one line on the spread: pooled players used, the most used, builds per QB.

**MyPts (`my_frame.py`).** The rules box's `Adjust` and `Ownership` lines turn the synced EdgeRaw frame into a copy ("your" frame) before anything builds or judges a lineup. MyPts = the run's projection (`CalPts`; TFFB's `ProjPts` where CalPts is blank; or the run's `--metric`) with the adjustment: `+x` adds x points, `-p%` / `+p%` multiplies by `1 +/- p/100`, a bare number replaces it; the result is floored at 0. The copy carries MyPts in its own column and in the projection columns the builders read (`CalPts`, and the run's metric) for adjusted players only, so `build_specs` (the simulator's projections), `late_swap_search`, the build search and chalk watch need no change. An `Ownership` line sets that player's `Own%` (a fraction) in the copy; the field model, `ownership_shares` (duplicates) and the Lineups-style meters read it from there, and it is ignored (with a note) while Own% is blank for the whole slate, because one player's share is not a field. The copy is never saved: `data/current/edge.csv`, EdgeRaw and Model Check score the raw CalPts, so the track record measures the model, not the adjustments. Derived columns computed upstream (Leverage, value, ceiling) are not recomputed for an adjusted player.

**Build rules.** `min unique N` replaces `MIN_DIFFERENCE` (3) as the number of players a new or rebuilt build must differ from every other build by (1 to 8; never relaxed, so a build that cannot be made is reported instead); `max from one game N` (2 to 9) rejects any candidate with more than N players from one game, cash and GPP alike. Both apply to every GPP build and to `--iterate`'s cash builds; a fresh run's cash build does not read them.

**Iterate (`dfs lineups suggest --iterate`, `lineup_iterate.py`).** A rerun reads the Suggested tab (decision per build, lock ticks, typed-over names, the rules box) and the last round in `data/suggest_state/<week>.json`. A name typed over a player is an edit when it differs from the last round's name at that slot; it must be a player on the slate in a slot of his position, nobody twice, no DST against his QB, one RB per game, and the nine under the cap, else the whole build is left as it was and says why. Keep builds are rescored; Rebuild, Vary N and top-ups are searched with the locked (and Always-use) players fixed (`top_lineups(fixed)`, `shape_lineups(fixed=...)`, the exact searches of a fresh run, a halved per-QB plan when no QB is fixed), all candidates are simulated in one pass and the chosen builds plus the kept ones are rescored together. A new build differs from every other build by `MIN_DIFFERENCE` (a variation from its build and its siblings by `VARY_MIN_DIFFERENCE` = 2), respects the player caps and the QB limit (of the GPP builds planned, kept ones counted; locks exempt). GPP top-ups are filled exactly as a fresh run's count is (`gpp_fill.fill`, above); a GPP rebuild or variation whose candidates are used up, or hold no player still short of his floor, is searched again the same way, then may differ by 2, and by less only when something is locked. A removed bring-back stays removed unless the best build with one beats the best without by more than `[suggest] bring_back_gain` (default 0.25, relative, on Cash % for cash and Top 1% (Top 1% share with `--rank share`) for GPP). Order: kept, rebuilt, new; inside a group Cash first, then by QB and CalPts total. Deterministic.

## Top plays and Consider (Edge Finder, Week 6)

Top plays lists, in its Cash block, the rows whose displayed Do (after the R6 `Proj` chip) is `Cash add`, then fills each position up to `edge_finder_tab.TOP_CASH_PER_POSITION` with the next-best Cash core rows by `Hit3x%`, shown as a greyed `Next up` (not a model pick, no Consider highlight); its GPP block lists `GPP add` / `GPP leverage` (`TOP_GPP_PER_POSITION`), best
`Hit3x%` / `Boom%` first within each position; the verbs are the Cash core's and GPP upside's own (`_cash_row`, `_gpp_row` are shared, so the two cannot drift). `favourites()` is the same selection
across positions without the per-position caps, in `Hit3x%` / `Boom%` order. **Consider** = Pool blank AND the id on a favourites list (Do starts with one of `CONSIDER_VERBS` on the Edge Finder itself).

## Flags (and Flag)

The one column meant to be read at a glance. Evaluated in order
(`derived._flags_for_row`), and **every condition that matches is
included** -- space-separated, in priority order (e.g. a windy game with
a leveraged player reads `WIND LEVERAGE`, not just `WIND`). This replaced
a first-match-wins rule that silently hid every condition but the most
urgent one; `sheet_style.FLAG_CHIPS` matches on `TEXT_CONTAINS` rather
than `TEXT_EQ` accordingly (none of the six tokens below is a substring
of another, so this can't cross-match).

**Phase 6, Part 7.9 (2026-09-17): split into two sheet columns.** 7.9's
own spec assumed `Flag` was still the old first-match-only value and
asked to hide it in favor of a new all-matches `Flags` column -- verified
live first, per Rule Zero, and found that premise was already false
(`_flags_for_row`'s "every condition that matches" behavior above
predates this Part). Resolved with Sam directly: split for real rather
than just renaming. `Flags` (every matching token, exactly the behavior
described above) took over the visible spine slot; `Flag` (just
`flags[0]`, the single highest-priority token, empty string when nothing
fired) moved to the hidden zone beside `Id` -- kept, not deleted, since
`sheet_style._apply_name_flag_style`'s Name-bold-on-Flag check and a few
other boolean/categorical lookups still key off it. Every reading
consumer at the time (Board's `LANDMINES` panel -- since replaced
entirely by the Part 3/7.6 Board rebuild, see `CONTRIBUTING.md`'s
changelog -- plus the Movement view, the old `dfs edge` terminal report,
`dfs lineups late-swap`, `dfs sync --live`'s diff report, the "Leverage
plays" filter view) was repointed at `Flags`;
nothing needed the single-token `Flag` for anything except that one
boolean check.

| Priority | Flag | Condition |
|---|---|---|
| 1 | `OUT` | `Avail` is `OUT` or `IR` |
| 2 | `WIND` | `Wind ≥ 15` mph (was 20 until 2026-10-08: the research found QBs lose about a point from 10 mph and the 20 mph line fired on 2.5% of outdoor QB games, 15 on 11%) |
| 3 | `IMPL↑` (was `LINE↑` until 2026-09-30) | `ImpliedMove ≥ +6.0` |
| 3 | `IMPL↓` (was `LINE↓` until 2026-09-30) | `ImpliedMove ≤ −6.0` |
| 4 | `CHALK` | `Own% ≥ 0.20` (20%) -- can only fire once ownership is real; `Own%` reads 0 for everyone until then |
| 5 | `TFFB↑` / `TFFB↓` (SPLIT) | rosterable-pool member with at least one of Sleeper/FantasyPros available, in the top `SPLIT_FLAG_TOP_SHARE` (7%) of the pool by `\|residual\|` (gap vs. this position's own trend line, not raw points) AND `\|residual\| ≥ SPLIT_MIN_RESIDUAL` -- see Part C's own section below |
| 6 | `LEVERAGE` | rosterable-pool member, in the top `LEVERAGE_FLAG_TOP_SHARE` (7%) of the pool by `Leverage` this week (blank `Leverage` while unpublished can never clear this). Demoted to the lowest priority in the Dec batch (item 7): `GppOwn` is the ownership number to read, so `LEVERAGE` never takes the singular `Flag` from another flag |
| — | *(blank)* | none of the above |

`WIND_FLAG_THRESHOLD_MPH = 15.0` is the research's measured line (docs/RESEARCH.md R4; it was a
hand-set 20.0 before). `LINE_MOVE_FLAG_THRESHOLD = 6.0` **was** retuned (Phase 6, Part
1.1, 2026-09-17) the same way `LEVERAGE_FLAG_THRESHOLD` below was: the old
flat `1.0` fired on **95.7% of the real live Week 2 slate** (605 players
with a real `ImpliedMove`) -- because `_flag_for_row` returns every
matching flag but the `IMPL` flag (was LINE) sits above LEVERAGE/CHALK in read priority, this
was drowning out every other flag. Retuned against the real odds-snapshot
history in `data/raw/nfl_odds/` (30 real per-team `|TeamPointsDelta|`
values: mean 2.87, std 1.94, quartiles 1.0/3.0/4.0, a real gap between 5
and 7 with nothing at 6) to `6.0`, which re-synced live to **4.5%** --
just under the 5-10% target band on that one day's real pull (6.7% on the
historical sample used to pick it), which is expected day-to-day variance
around a threshold tuned from history, not a sign it needs re-tuning
again from a single moment's read.

`LEVERAGE_FLAG_THRESHOLD = 30.0` (a fixed threshold on `Leverage`, no pool
restriction) **was replaced, 2026-09-24, with `LEVERAGE_FLAG_TOP_SHARE =
0.07`** (see `PROMPT_LEVERAGE_FLAG.md`). Two problems with the fixed
threshold, both found live: `CeilPct`/`OwnPct` (and so `Leverage`) are
percentiles over *every* player DK lists, not just the rosterable pool
(`VAL_ADJ_ROSTERABLE_TOP_N`) -- so on the 2026-09-20 snapshot, 10 of 30
flags at threshold 30 were players outside the pool (nine $2,500-$2,800
backup TEs plus one injury-limited player projecting ~4.5 points, whose
tiny ceiling still looked like a ~75th-percentile ceiling against the
league-wide backup pile). And even restricted to the pool, a fixed
threshold drifted week to week: at 30, the pool fire rate was 12-15% in
Week 1 (9/10-9/15 snapshots) and 5-8% in Week 2 (9/19-9/20 snapshots) --
the same failure mode `LINE_MOVE_FLAG_THRESHOLD` had before it was
retuned.

The fix: only rosterable-pool members are eligible for `LEVERAGE` at all,
and among them the flag goes to the top `LEVERAGE_FLAG_TOP_SHARE` (7%) by
`Leverage` each week, not a fixed number -- self-correcting by
construction rather than something that needs re-tuning as the slate's
`Leverage` distribution shifts. Ties at the cutoff are included (so the
flagged count can run slightly above the nominal 7%, not below it).
Verified against two real snapshots after the fix: 19 flagged on both
`data/raw/edge/20260920T155118Z.csv` (250-player pool) and
`data/raw/edge/20260913T152236Z.csv` (248-player pool), zero outside the
pool either time -- both slates had several genuine ties right at the
cutoff, which is why the count reads 19 rather than exactly 17-18.

`CHALK_OWNERSHIP_THRESHOLD = 0.20` was checked against a real 744-player
Week 1 slate with real ownership published, after the `Leverage` scale
fix that predates the change above: that slate's `Leverage` distribution
was mean -0.01, std 16.7, min -56.2, max 68.7 (quartiles -9.4 / -3.1 /
+6.1, 90th percentile +27.0), and `CHALK_OWNERSHIP_THRESHOLD` flagged
5/744 players (0.7%) on it -- it's an absolute ownership percentage, not
a percentile, so it's untouched by either the pool restriction or the
top-share change above. **Phase 6, Part 2 (2026-09-17):** the constant
itself changed from `20.0` to `0.20` when `Own%` (the sheet-facing name
for what this section still calls `ProjOwn` -- see the note at the top of
the `Leverage and OwnStatus` section) was rescaled from a 0-100 number to
a 0-1 fraction to match its already-0-1 scale on `PlayerPoolRaw`/`Player
Pool`/`Lineups`. The threshold's real-world meaning (20% ownership) and
the 5/744 flag rate above are both unchanged -- only the number's own
units moved.

## Part C: `AggPts` and `SPLIT` (second projection sources, 2026-09-24)

`docs/planning/PROMPT_PART_C.md`. Two free sources (Sleeper, FantasyPros)
are re-scored to exact DraftKings rules (`dk_scoring.py`) and joined onto
DK's own player Id by normalized name/team/position (`player_join.py`,
DSTs by team alone). Every source's own fantasy-point total is discarded
-- only its component stats (yards, TDs, receptions, ...) are re-scored,
so DK's real rules (including the 300/100/100-yard bonuses, treated as an
expected value rather than a hard cliff -- see `dk_scoring.py`'s own
`YARDAGE_CV`/`expected_yardage_bonus` docstrings) apply uniformly no
matter which source a number came from.

**`AggPts`** (EdgeRaw, Player Pool, Lineups -- immediately after
`Pts`/`ProjPts`) is the equal-weight mean of every source with a real
projection for that player: TFFB, Sleeper, FantasyPros. A source missing
this player (not synced, or a genuine "no real projection this week" --
both Sleeper and FantasyPros pad their player lists past what they
actually project, see their own source-module docstrings for how each is
detected and blanked to `NaN` rather than scored as a fabricated 0) is
excluded from that player's own average, not treated as a 0. With only
TFFB available, `AggPts` equals `ProjPts` exactly. It feeds nothing else
-- `ValAdj`/`Val`/`CeilVal`/the Board/every guardrail still key off
`ProjPts` alone; `AggPts` is a column Sam reads, not an input to anything
computed.

**Honest caveat on the blend itself:** the published research behind
"average several projection sources" is that the gain is *consistency*
(fewer wild single-source misses), not a large accuracy improvement over
any one good source. Don't read `AggPts` as more accurate than `ProjPts`
by construction -- it's a second opinion, not a better one.

**RB/WR calibration gap, not a scoring bug.** C2's own required
calibration check (compare each source to TFFB per position over the
rosterable pool after re-scoring) found QB/TE/DST agree with TFFB within
about a point on the real 2026-09-20 snapshot, but RB and WR run
systematically **1.5-2 points below** TFFB on both Sleeper and
FantasyPros independently (mean diff -1.55/-1.78 respectively for RB,
-1.95/-1.56 for WR; 71-87% of individual players negative, not a few
outliers dragging the mean). Hand-verified several players' scoring
arithmetic directly -- it's correct. This reads as TFFB genuinely
projecting more RB/WR volume than the market consensus, not a bug in
either scoring engine. Sam's call when this was reported: ship it as-is
and document the caveat here, rather than exclude either source from the
RB/WR aggregate. Practical effect: `AggPts` for a RB/WR pulls slightly
below `ProjPts` more often than not -- and, as first built, `SPLIT`
(below) fired on this backup-pile difference almost exclusively, which is
exactly what the 2026-09-25 rework fixes.

**`TFFB↑`/`TFFB↓`** (the SPLIT flag; named `SPLIT↑`/`SPLIT↓` until 2026-09-30, see below; in `Flags`, lowest priority in the hidden `Flag`,
below `CHALK`) flags disagreement **beyond the usual gap for a position
and projection level**, not raw points -- reworked 2026-09-25 after the
original raw-gap rule (`SPLIT_ABS_FLOOR`/`SPLIT_REL_THRESHOLD`, both now
removed) turned out to fire almost entirely on the RB/WR calibration gap
above: 15 fires on `data/raw/edge/20260925T191419Z.csv`, 12 of them
`SPLIT↓` on $3,400-$4,800 backups -- the same handful of players every
week, not a "look closer" signal.

```
gap       = mean(Sleeper, FantasyPros) − ProjPts                     (unchanged)
resid     = gap − fitted(ProjPts)   -- OLS line of gap~ProjPts, fit PER POSITION
                                        over rosterable-pool players with a source
fires if  |resid| is in the top SPLIT_FLAG_TOP_SHARE (7%) of the pool by |resid|
          AND |resid| ≥ SPLIT_MIN_RESIDUAL (2.0 points)
```

Same idea as `ValAdj`'s own price-edge residual (`_val_adj_residual_
within_position`): fit what "normal" looks like for this position at this
projection level, then flag departures from THAT, not from zero. A
position with fewer than `SPLIT_MIN_FIT_PLAYERS` (8) rosterable-pool
players carrying a source doesn't get a fitted line at all -- too few
points to trust a slope, so it's skipped entirely (no flag, a printed
warning) rather than fit against a handful of players. Still rosterable-
pool only (same restriction `LEVERAGE` got: a $2,500 backup's
disagreement is noise); still no flag when neither other source has a
real number for that player. Direction comes from the sign of `resid`:
`TFFB↑` means TFFB is HIGHER than the other sources are, for a player at
this position/level (`resid < 0`); `TFFB↓` means TFFB is lower (`resid > 0`).
**Renamed 2026-09-30** (Sam: "say what they mean"): the old `SPLIT↑`/`SPLIT↓`
arrows pointed at the OTHER sources, so the old `SPLIT↑` is now `TFFB↓` and
the old `SPLIT↓` is now `TFFB↑`. The next `dfs sync` rewrites EdgeRaw's `Flags`
with the new text; the tokens are `derived.SPLIT_TFFB_HIGH`/`SPLIT_TFFB_LOW`.

**Why both a quantile AND a floor:** the quantile alone would flag ~7% of
the pool even in a week where every source agrees closely (manufacturing
noise); the floor alone would flag however many players clear 2 points
in a week with unusually wide disagreement (no longer "look closer,"
"look at almost everyone"). Both conditions together, same discipline
`LEVERAGE_FLAG_TOP_SHARE`'s own tuning used.

Verified against the real 2026-09-23/24 inputs feeding EdgeRaw's
2026-09-25 sync (`data/raw/projections/20260923T041654Z.csv`,
`data/raw/draftkings/20260923T115552Z.csv`, and the one Sleeper/
FantasyPros snapshot each has, `20260924T...`): **19 fires (10 old-`SPLIT↑`
= `TFFB↓`, 9 old-`SPLIT↓` = `TFFB↑`)** across a 250-player rosterable pool, zero outside it, every
position had >= `SPLIT_MIN_FIT_PLAYERS` and got a real fit (`split_
skipped_positions` empty). Match rates: Sleeper 96.9-100% and FantasyPros
96.9-100% per position over the pool (DST/QB/TE/WR all 100% or 96.9-100%,
RB 98.4% both sources) -- see C1's own match-rate table for the exact
per-position numbers. Includes real starters the old raw-gap rule missed
entirely (`Jonathan Taylor ↑`, `De'Von Achane ↑`, `DJ Moore ↑`, `Kenneth
Walker III ↓`) while keeping the obvious news-driven cases (`Tyrone Tracy
Jr. ↓`, `Sam Darnold ↑`, `Rico Dowdle ↑`) -- all seven cross-checked
against Sam's own independent rough run (16 fires, 9↑/7↓) beforehand, and
all seven landed with the same direction here. Sleeper's QB match rate is
a clean 32/32 (100%) -- the four QBs Sam's own rough pass found missing
Sleeper data (Darnold, Jayden Daniels, Carson Wentz, Shedeur Sanders) are
real rows in Sleeper's own file with a correct name/team/position match,
just a genuinely blank projection (Sleeper simply hasn't projected them
this week) -- confirmed **not** a join miss.

## `Snap%` (Part C, C6, 2026-09-24)

Offensive snap share from nflverse's free `snap_counts_{season}.csv`
release (`sources/nflverse_snaps.py`), joined onto DK's Id the same way
as every other Part C source (`player_join.join_source_to_dk`, by
normalized name/team/position -- no separate crosswalk step turned out
to be needed; the release already carries name/team/position directly).

**"Most recent completed week" is per player, not one global week
number.** Confirmed live (2026-09-25, week 3): the release already
carried a lone Thursday-night week-3 game alongside every other team's
week-1/2 rows -- a single "current week minus one" filter would have
served that game's own players stale week-2 data. Grouped by
`pfr_player_id`, each player's own latest available week wins.

**Blank vs. zero, same rule as everywhere else in this codebase:** a
player nflverse has never recorded (a rookie, a bye week, DST -- defenses
have no individual snap share) reads blank, never a fabricated 0. A
player with a real recorded 0% (inactive/DNP in their own latest game)
keeps that real 0% -- it's a known fact, not missing data.

Placed in its own collapsed **Usage** group, positioned after Weather,
on EdgeRaw/Player Pool/Lineups. Feeds nothing else computed on this
sheet -- a read-only usage signal, not an input to any flag or score.

## Usage volume: `Tgt%`, `WOPR`, `Rush%`, `RZ/G`, `HVT/G` (2026-10-02)

Five columns in the USAGE group beside `Snap%`, from nflverse's free `stats_player_week_{season}`
parquet plus the current season's play-by-play (`sources/nflverse_usage.py`, source `usage`; all
the maths is in `usage_metrics.py`). They are for you to read alongside the projection -- **not
inputs to `ProjPts`, `ValAdj` or any flag**.

**Why volume, not efficiency.** Published research is consistent that usage holds up from week
to week and efficiency regresses. In one multi-season study the best predictors of future points
were target share (WR +0.22, TE +0.34), WOPR, and snap share and carries for RBs; receiving TDs,
receiving EPA and yards per target were *negative* predictors; for QBs only rushing usage
predicted anything. So this sheet adds volume columns and deliberately does **not** add player
efficiency stats (player EPA, RACR, yards per target, YAC over expected). Do not add them.

| Column | Definition | Applies to |
|---|---|---|
| `Tgt%` | the player's targets / his team's targets, over the window | WR, TE, RB |
| `WOPR` | 1.5 x target share + 0.7 x air-yards share, over the window | WR, TE |
| `Rush%` | the player's carries / his team's carries (QB scrambles included), over the window | RB, QB |
| `RZ/G` | targets + carries from inside the opponent's 20, per game | RB, WR, TE, QB |
| `HVT/G` | "high-value touches": targets + carries from inside the opponent's 10, per game | RB |

Blank (never 0) outside a metric's positions, for a player nflverse has no row for, and for
everyone in Week 1 or when the file can't be fetched. A real 0 (a player who played and had no
red-zone looks) stays 0 and gets the grey zero chip.

- **Window: each player's last 3 games played** (fewer if he has fewer). Shares are ratios of
  window *sums* (not a mean of weekly ratios), computed only over the games he played, so a
  missed game never counts as a zero and an earlier game fills the window instead. A game counts
  as played when the player has a row in `stats_player` that week; a player who suited up but
  recorded no stat at all has no row and is skipped the same way. The header notes and the
  Instructions tab state the window and the week the data runs through (the latest week with a
  near-full slate, so a lone Thursday game does not move it; those players still carry that game
  in their own window).
- **A short window is a noisy number.** A player with fewer than 3 games is shown from the games he
  has, as decided. Week 4 (data through Week 3): 270 players have 3 games, 99 have 2 and 92 have 1 --
  e.g. Brock Bowers and Puka Nacua read from a single game. The window length is not on the sheet; it
  is in the `Games` column of `data/current/usage.csv`. A minimum-games rule or a shown window length is
  the obvious next step if this proves misleading.
- **Team totals** are summed per team-week over every player in the file. Checked against
  nflverse's own `target_share` for every WR/TE/RB row of the 2026 file (987 rows): our single-week
  share matches with a **maximum difference of 0.0**.
- **WOPR's air-yards share divides by the team's PASSING air yards** (the sum of its passers'
  `passing_air_yards`), which is what nflverse's own `air_yards_share` divides by. Dividing by the
  sum of receivers' `receiving_air_yards` instead was tried first and is wrong by up to 0.09
  (throwaways and spikes carry air yards no receiver is credited with). With the passing
  denominator our single-week WOPR matches nflverse's `wopr` on all 707 WR/TE rows, **maximum
  difference 0.0**.
- **Red zone** comes from the pbp, not the stats file: `yardline_100 <= 20` (`<= 10` for
  `HVT/G`) on real scrimmage plays (`play_type` pass/run, the same allowlist `team_metrics` uses),
  counting `receiver_player_id` on pass plays and `rusher_player_id` on rush plays (scrambles are
  rushes), excluding two-point-conversion attempts and deleted plays. Both are gsis ids, matching
  the stats file's `player_id`. A game with none counts as a 0 over the same game count.
- **No prior-season blend** (roles change between seasons) and no fall back to last season:
  if the stats file cannot be fetched the columns go blank, the sync carries on with a warning,
  and the empty result also overwrites any stale `data/current/usage.csv`. A pbp failure alone
  blanks only `RZ/G`/`HVT/G`.
- **Join to DraftKings:** nflverse gsis id -> DK `Id` through `player_join` on display name +
  team + position (FB/HB read as RB, like every other source). Every sync prints the rosterable-pool
  coverage, writes the unmatched list to `data/current/unmatched_usage.csv` and the matched pairs
  to `data/current/gsis_crosswalk.csv` (reused by the results loop). A player nflverse has no row for
  (a QB who has not played) is legitimately unmatched; Travis Hunter is a CB in nflverse (a two-way
  player), deliberately not joined, as for Sleeper.
- **Colouring:** within position, through five more hidden `*%ile` helper columns (`Tgt%ile`,
  `WOPR%ile`, `Rush%ile`, `RZ/G%ile`, `HVT/G%ile`), exactly like `ProjPts` -- the same 26 steps, the
  same zero chip, and covered by the same `pct-helpers` doctor check.

## Slate Grid: game environment columns and the TEAMS section (2026-10-02)

**Game rows** gain `GameEnv`, `Pace`, `PROE` and `Expl%`: each is the mean of both teams' EdgeRaw
value (`sheet_views._edge_team_pair_mean`, the same helper the Board's Slate shape uses, so the two
tabs cannot disagree), coloured with the same game-metric rules.

**TEAMS** (below the games) has one row per team on the week's schedule, sorted by implied total,
highest first: `Team`, `Opp`, `Implied`, `Pace`, `PROE`, `Expl%`, `Off EPA/play`, `Off EPA/pass`,
`Off EPA/rush`, `Opp Def EPA/pass`, `Opp Def EPA/rush`.

- `Implied` is the Vegas implied team total from `GamesRaw`: home = (Total + Spread) / 2, away =
  (Total - Spread) / 2 (Spread is signed from the home team's view, positive = home favoured),
  the same convention `gps_check` uses.
- The offence columns are the team's own values; **`Opp Def` is what the opponent's defense
  allows** (the opponent's `DefEPA/Pass` / `DefEPA/Rush`), so a higher number is a softer defense
  and reads green. `Pace` is seconds per snap, so lower is faster and reads green.
- All of them are the `team_metrics` values (`TeamMetricsRaw`, one row per team, written by the
  `pbp` source) with the usual prior-season blend (`PBP_PRIOR_WEIGHT_GAMES`).
  `OffEPA/Pass` and `OffEPA/Rush` are new: mean EPA over pass plays (a scramble is a pass) and over
  rush plays, all game states, real scrimmage plays only, the same filters as the defensive
  `DefEPA/*` columns.
- Each column is coloured as one smooth gradient against the other teams (white at the median,
  zeros excluded); the rows are formula-sorted in place, so the colours stay attached.
- A team with no player on the DK main slate is dimmed, the same way its game is.

## The results loop and `Model Check` (2026-10-02)

`dfs results update` scores every completed week against what actually happened and rebuilds the `Model Check`
tab from `data/results/` (it also runs at the end of `dfs week close`, and never fails that command). Nothing on
the tab is typed, and nothing is part of `dfs sync`. Its second row opens "As of Week N" (the latest week it scored), and the
Contests tab's does too (the latest week with an entry of this season on it): a new week's sheet is a copy, so a tab not
rebuilt since says how old it is.

**Which projection.** Each player's projection is the **last TFFB snapshot taken before his own kickoff**
(`GameStart`), not before the Sunday 1 pm games; `Snapshot` in `data/results/scored_<season>_wNN.csv` records which.
TFFB only projects the Sunday main slate, so in practice one snapshot serves a whole week.
**TFFB's `GameStart` is Eastern wall-clock time with a trailing "Z"** (`...T16:05:00Z` is the 4:05 pm ET game --
checked against nflverse's own kickoff times, which match TFFB's strings exactly), so it is localised to
`America/New_York` (DST-aware) before comparing it with a UTC snapshot time. Read as true UTC it discards every
Sunday-morning snapshot. The same conversion (`kickoff.py`) now drives `dfs lineups late-swap`'s locked/open status
and swap candidates and the launcher's "games started / finished" state, which used to read the column as UTC.

**Derived fields are recomputed, never read.** `ValAdj`, `Flags` and the rosterable pool come from
`derived.build_edge_frame` over the week's selected projections and every other source *as of* the week's reference
time (the snapshot most players used), with today's code. A source with no snapshot that early is absent for that
week (pbp before 9/25, Sleeper/FantasyPros before 9/24), exactly as on a live sync, so older weeks carry fewer flags.

**Actual DK points** come from nflverse's free `stats_player` / `stats_team` files and the schedule's final scores
(`results_actual.py`, scoring in `dk_scoring.score_offense_actual_row` / `score_dst_actual_row`):

- *Offense:* the DK Classic table with the REAL yardage bonuses (a hard +3 at 300 passing / 100 rushing / 100
  receiving yards, not the projection path's expected value), -1 per interception and lost fumble, +2 per
  two-point conversion, +6 per kick/punt/FG return TD and per offensive fumble-recovery TD.
- *Defense* (not in `stats_player`): sacks +1, interceptions +2, fumble recoveries +2, safeties +2, blocked kicks +2,
  2-point/extra-point returns +2, and +6 for every defensive or special-teams TD (`def_tds` + `special_teams_tds` + the
  defenders' `fumble_recovery_tds`, which nflverse reports separately from `def_tds`), plus the points-allowed tier
  (0 -> +10, 1-6 -> +7, 7-13 -> +4, 14-20 -> +1, 21-27 -> 0, 28-34 -> -1, 35+ -> -4) on the opponent's final score.
- **Which points count as "allowed" is not stated on DK's scoring table**, and DK's help pages could not be read
  here. `dk_scoring.DST_POINTS_ALLOWED_EXCLUDES_OPP_DEF_ST_TDS = True` charges a defense the opponent's score LESS
  the opponent's own defensive/special-teams TDs (the common convention). Over Weeks 1-3 flipping it changes **4 of
  96** team-games by exactly 1 point; none of the 23 defenses in Sam's real DK file is affected, so the data cannot
  settle it.
- **Checked against nflverse and against DK itself.** nflverse's `fantasy_points_ppr` scores interceptions and lost
  fumbles at -2 and has no bonuses, so `DK - fantasy_points_ppr = bonuses + interceptions + lost fumbles` for every
  player-week: **0 of 1,114 offensive player-weeks break the identity** (`results_actual.identity_breaks`). Against
  the real DK contest-standings file in `data/ownership_log.csv`: **102 of 102 offensive players** match DK's own
  `FPTS` to the hundredth and **22 of 23 defenses** (the 23rd, the Panthers, is one point off, unexplained). That file
  is logged as "Week 3" but its points match Week 2 -- it was exported on a Tuesday, after the calendar had rolled.

**Join and coverage.** Offense joins to DraftKings by name + team + position through `player_join` (the same join as
every other source); a defense joins by team. Each main-slate player is `scored` (found a stat line that week),
`dnp` (no stat line that week but present elsewhere in the season file: inactive, injured or benched -- counted as
joined, **never as an actual of 0**) or `unmatched` (found nowhere; written to `data/results/unmatched_<season>_wNN.csv`).
Coverage is reported for both populations (the rosterable pool, and everyone with `ProjPts` > 0). Nearly all
unmatched rosterable players are backup QBs and rookies with no stat line anywhere in the file, plus Travis Hunter
(a CB in nflverse, deliberately not joined).

**The tables** (`results_analysis.py`; every one shows n, any cell with n < 30 is "thin", every rate carries a 90%
Wilson interval, and an empty answer says "not enough data yet"):

- *Accuracy:* bias = actual minus projected (negative = the projection ran high), MAE, calibration slope (OLS of
  actual on projected; 1.0 = calibrated, below 1 = too extreme), R squared, Spearman within position, calibration
  buckets (0-5 .. 20+) and a position x salary-tier split. R squared is expected to be low (public studies find 3-23%).
- *Sources compared:* TFFB, Sleeper, FantasyPros and `AggPts` on the rows where all three exist (Week 3 only so far,
  labelled), plus the head-to-head: for each player, whether `AggPts` or TFFB landed closer (exact ties are not
  decided). Week 3: `AggPts` wins 142 of 230 = 61.7% (public study: about 63%).
- *Ceiling:* hit rate, implied quantile (1 - hit rate) and pinball loss at tau = 0.80 / 0.85 / 0.90. Raw pinball loss
  shrinks as tau rises, so comparing raw losses across tau always favours the highest; the reported "best tau" is
  the highest pinball SKILL (1 - loss / loss of the best constant quantile), which is scale-free.
- *ValAdj:* quintiles within position, pooled; the mean of actual minus salary-expected points (salary-expected is
  fit on ACTUAL points against salary, per position, over the weeks scored) and the rank correlation of `ValAdj` with
  that residual.
- *Salary multiple:* the share reaching 3x (cash line) and 4x (GPP line) salary per $1,000, by projected `Val` band.
- *Flags:* per flag, n, mean actual minus projected and the unflagged same-position comparison. Reported, not judged.
- *Consistency over time:* each source's week-by-week MAE and its coefficient of variation once there are 4+ weeks.


## Edge Finder: `CalPts`, outcome odds, context signals, matchups (2026-10-07)

`docs/planning/PROMPT_EDGE_FINDER.md`. Everything here is computed locally from data the tool already holds plus
three free files (ffopportunity, nflverse injuries, nflverse depth charts) and, for the outcome odds, the model
package's distribution tables (`docs/MODEL.md`). **None of it changes `ProjPts`, `ValAdj`, `Val`, the flags or any default sort**: `CalPts` is
tracked in Model Check and Sam decides.

### Why: what the planning session found (Weeks 1-4, the rosterable pool)

| Finding | Numbers | What it means |
|---|---|---|
| TFFB **ranks** players best | within position-week Spearman rho: TFFB .48, UM .38, AggPts .48 | Hard to beat at ordering. Don't try to replace it. |
| TFFB's error is mostly a **level bias** | Bias-correcting TFFB alone cuts MAE from 5.70 to 5.31 | Calibration is the cheapest big win. |
| The bias depends on **position x salary** | Mean (actual - TFFB): RB under $4.5k -3.1 (n=67); WR under $4.5k -2.1 (n=156); RB $4.5-6k -1.9; WR $7.5k+ +4.8 (n=10) | TFFB is too high on **cheap** players. Cash value plays (`Val >= 3`) lean on exactly those. |
| Stacking sources helps a little | TFFB+Sleeper+FP+UM: rho .588 against TFFB .586, MAE 5.10 against 5.66 | Gains are mostly level, slightly ranking. |
| Public "regression" and "usage jump" signals don't beat TFFB | corr(xFP - actual over L3, actual - TFFB) = -.015; usage jump -.095 | TFFB already prices them in. Shown as **context**, not edges, and tracked. |
| TFFB Ceiling is well calibrated | beaten 14% of the time | Keep it. The model's distribution adds probabilities, not a better single ceiling. |

### `CalPts` (`calibration.py`, pure)

Per player, from whichever of TFFB `ProjPts`, Sleeper and FantasyPros he has (`CAL_SOURCES`; UM was dropped from the
blend on 2026-10-08):

1. **Salary tiers** (`CAL_SALARY_TIERS`; a salary equal to an edge belongs to the higher tier): QB under $5.5k /
   5.5-6.5k / 6.5k+; RB and WR under $4.5k / 4.5-6k / 6-7.5k / 7.5k+; TE under $3.5k / 3.5-5k / 5k+; DST under
   $2.8k / 2.8k+. A cell is (position, tier).
2. **Per-source bias by cell**, shrunk toward 0: `bias = sum(actual - source) / (n + CAL_SHRINK_K)`,
   `CAL_SHRINK_K = 30` (empirical-Bayes, the same for every source: n=0 keeps nothing, n=10 keeps 25% of the raw
   mean, n=30 keeps 50%, n=160 keeps 84%). It was 40 until the usability round; Weeks 2-4 walk-forward MAE moved
   4.99 -> 4.97 with rho unchanged.
   `calibrated_source = source + bias`.
3. **Source weights per position**: inverse mean squared error of each calibrated source, shrunk toward equal weights:
   `w = (n * w_invmse + CAL_WEIGHT_K * w_equal) / (n + CAL_WEIGHT_K)`, `CAL_WEIGHT_K = 100`. The MSE is measured on
   the training rows where EVERY source exists (comparing sources on different players would compare players), and n
   is that row count. A player's weights are renormalised over the sources he actually has.
4. `CalPts = sum(w * calibrated_source)`, rounded to 0.1. **Week 1 has no history, so `CalPts = AggPts`.** Players
   outside the rosterable pool get the same cell bias (same salary distribution).
5. **`CalPts = 0` for a player who is not playing** (`calibration.not_playing`, 2026-12-29): `Avail` is OUT or IR, or
   `ProjPts` and `AggPts` are both 0. The bias in step 2 is measured on players who played, so adding it to nothing made
   points up (Week 13: Tuten 8.4, Strange 4.7, Gainwell 4.2, all OUT or on IR). A blank projection is not a 0 and stays
   blank; and a player who is not OUT or IR keeps his blend while ESPN or the props have him above 0, because TFFB also
   lists a player it has not projected yet at 0. The residual step below never moves such a player.

**Training data and the no-lookahead rule.** The results loop's scored files, rosterable pool, `Status == scored`,
weeks **strictly before** the week being predicted (`calibration.training_rows` is the one place that is enforced).
`tests/test_calibration.py` changes the week's own actuals and asserts nothing in that week's `CalPts` moves.

**Backtest** (expanding window: for k = 2..N fit on weeks < k, predict week k; rho is the mean Spearman within
position-week, weighted by n; bias is actual minus projected). Through Week 4, n = rosterable players with a real stat
line:

**All rosterable players, weeks 2-4, each predicted by a fit on earlier weeks** (CalPts is TFFB + Sleeper +
FantasyPros; UM is no longer a source)

| Position | Projection | n | rho | MAE | Bias |
|---|---|---|---|---|---|
| All | TFFB | 689 | 0.516 | 5.33 | -1.26 |
| All | AggPts | 689 | 0.516 | 5.08 | -0.81 |
| All | CalPts | 689 | 0.517 | 4.99 | -0.54 |
| QB | TFFB | 78 | 0.332 | 5.74 | -0.98 |
| QB | AggPts | 78 | 0.318 | 5.81 | -0.96 |
| QB | CalPts | 78 | 0.316 | 5.84 | -1.05 |
| RB | TFFB | 182 | 0.646 | 5.23 | -2.35 |
| RB | AggPts | 182 | 0.644 | 4.84 | -1.59 |
| RB | CalPts | 182 | 0.640 | 4.70 | -1.07 |
| WR | TFFB | 266 | 0.622 | 5.57 | -1.50 |
| WR | AggPts | 266 | 0.623 | 5.22 | -0.83 |
| WR | CalPts | 266 | 0.626 | 5.07 | -0.44 |
| TE | TFFB | 87 | 0.307 | 5.83 | +0.79 |
| TE | AggPts | 87 | 0.297 | 5.72 | +0.66 |
| TE | CalPts | 87 | 0.291 | 5.74 | +0.48 |
| DST | TFFB | 76 | 0.257 | 3.77 | -0.48 |
| DST | AggPts | 76 | 0.288 | 3.68 | -0.36 |
| DST | CalPts | 76 | 0.307 | 3.62 | -0.28 |

**The players UM rates** (UM is a race row beside them, not an ingredient):

| Position | Projection | n | rho | MAE | Bias |
|---|---|---|---|---|---|
| All | TFFB | 580 | 0.442 | 5.51 | -1.07 |
| All | AggPts | 580 | 0.443 | 5.36 | -0.74 |
| All | UM | 580 | 0.374 | 5.38 | -0.20 |
| All | CalPts | 580 | 0.446 | 5.29 | -0.51 |
| QB | TFFB | 74 | 0.288 | 5.82 | -0.99 |
| QB | AggPts | 74 | 0.282 | 5.88 | -0.96 |
| QB | UM | 74 | 0.187 | 6.10 | -0.07 |
| QB | CalPts | 74 | 0.277 | 5.88 | -1.02 |
| RB | TFFB | 139 | 0.583 | 5.38 | -2.17 |
| RB | AggPts | 139 | 0.593 | 5.16 | -1.63 |
| RB | UM | 139 | 0.535 | 5.21 | -1.06 |
| RB | CalPts | 139 | 0.589 | 5.06 | -1.12 |
| WR | TFFB | 216 | 0.535 | 5.91 | -1.31 |
| WR | AggPts | 216 | 0.529 | 5.67 | -0.75 |
| WR | UM | 216 | 0.484 | 5.50 | +0.17 |
| WR | CalPts | 216 | 0.535 | 5.56 | -0.41 |
| TE | TFFB | 75 | 0.253 | 6.08 | +0.98 |
| TE | AggPts | 75 | 0.230 | 6.03 | +0.74 |
| TE | UM | 75 | 0.117 | 6.20 | +0.57 |
| TE | CalPts | 75 | 0.230 | 6.02 | +0.57 |
| DST | TFFB | 76 | 0.257 | 3.77 | -0.48 |
| DST | AggPts | 76 | 0.288 | 3.68 | -0.36 |
| DST | UM | 76 | 0.201 | 3.85 | -0.58 |
| DST | CalPts | 76 | 0.307 | 3.62 | -0.28 |

**Before / after removing UM from the blend** (PROMPT_EDGE_V3 Part 1, 2026-10-08; same walk-forward, all 689
rosterable player-weeks): CalPts with UM had rho .515, MAE 4.96, bias -0.42; CalPts without UM has rho .517, MAE 4.99,
bias -0.54. Per position (MAE before to after): QB 5.82 to 5.84, RB 4.72 to 4.70, WR 4.97 to 5.07, TE 5.78 to 5.74, DST
3.66 to 3.62. The research's 12-season test found the same (MAE 5.29 to 5.26, rho .446 to .442 on UM-rated rows, i.e.
UM adds nothing), so it is out of the blend and still tracked as its own Model Check row. No reliability
recalibration yet (revisit around Week 8).

**QB CalPts is AggPts** (Dec batch, item 9; `calibration.AGGPTS_POSITIONS`). Sam's rule: AggPts (the plain mean of
the DK-scored sources) for QB and TE unless it is worse by 1 SE walk-forward. Pre-lock CalPts against AggPts, Weeks
2-11 (9 weeks, each fitted on the weeks before; SE clustered by week; negative = AggPts better):

| Position | n | MAE | rank ρ | squared error | AggPts better | Verdict |
|---|---|---|---|---|---|---|
| QB | 217 | -0.060 (SE 0.027) | +0.004 (SE 0.012) | -0.68 (SE 0.40) | 7 of 9 weeks | not worse: **ships** |
| TE | 269 | -0.040 (SE 0.042) | +0.004 (SE 0.008) | +0.62 (SE 0.41) | 2 of 9 weeks | worse by 1.5 SE on squared error: **held for Sam** |

A QB's gap explanation has no bias part (AggPts carries no correction). RB and WR stay the blend (AggPts worse on MAE
by 0.106 and 0.130); DST is flat.

**Hit3x% / Boom% / Bust% recalibration rerun** (Dec batch, item 8; the removed `prob_recal` of 42e3362). Weeks with
scored data: 1-9 and 11 (Week 10 unscored, Week 12 not closed), 2,185 rated rows. Shown against realized: Hit3x
23.8% / 22.2%, Boom 12.7% / 11.7%, Bust 58.7% / 58.7%. Rolling held-out (1,740 rows), Brier change from each
correction (negative = better): scaling Hit3x -0.0002 (SE 0.0004), Boom -0.0002 (SE 0.0002), Bust -0.0006 (SE
0.0006); Platt on Bust -0.0009 (SE 0.0004); a split fit on 1-6, tested on 7-11 (853 rows), improves nothing. No
correction clears 2 SE: **fails the bar, nothing ships**; the shown odds are already close.

**The Lineups tab shows no cash percentage** (usability audit, fix 4). Each Total row's cash chance is the Week page's
band over the record: the word (`under` below 45%, `coin flip` to 55%, `lean` above; `cash_core.band`) from the
lineup's simulated chance against the calibrated display line, and under it how many of the scored cash builds in
`data/contests/cash_shown.csv` cashed. No word before ownership publishes, without a saved calibration, or on a small
slate, exactly where the page gives none. The percentage is still saved with each build (`p_cash_shown`) and scored by
the close's calibration card. The Dec batch's haircut on the shown percentage is gone with the percentage.

*Read:* the correction closes most of TFFB's level bias (overall bias -1.26 to -0.54, MAE 5.33 to 4.99) and leaves
ranking where it was (rho .516 to .517): exactly what the planning session predicted. It helps RB, WR and DST; it does
not help QB or TE (small n, and TFFB's QB/TE bias is small). UM trails the others on rho and is not part of the blend. These are three small weeks; Model Check's Projection
Race rebuilds this table every week.

### The residual step (`calibration.fit_residual`, `[calibration] residual_signals`, default none)

Optional, after step 4 above. Two flags keep missing in the same direction against CalPts: FADE↓ players (-2.4 points,
hit 65%, n 57) and the bottom-4 matchups (-1.0, n 259); ValAdj's top and bottom fifths run +1.13 and -1.55. For the target week
`k`, with each signal's terms `fade`, `matchup`, `valadj_top`, `valadj_bottom`:

1. **Residuals** are measured on weeks `< k` only, each against the CalPts THAT week really had (fitted on the weeks before
   it; week 1 has none and is left out): `r = DkActual - CalPts_j`.
2. **Joint ridge**: `beta = (X'X + K I)^-1 X'r`, `X` the 0/1 flags of the named terms, `K = RESIDUAL_SHRINK_K = 30` (the cell
   biases' own shrinkage). With no overlap `beta = sum(r) / (n + 30)`; with overlap the flags share the miss instead of each
   taking all of it.
3. **Bounds**: each offset is clipped to the sign and size it was measured at (`RESIDUAL_BOUNDS`: fade `[-2.4, 0]`, matchup
   `[-1.0, 0]`, valadj top `[0, +1.13]`, bottom `[-1.55, 0]`), so a flag whose shrunk mean came out the other way is 0.
4. `CalPts = max(0, plain CalPts + sum(offset * flag))`, rounded to 0.1. The plain value is kept (`CalPtsPlain` in
   `calpts_for_week`'s rows and the Edge Finder tab's players) and the signals archive keeps the plain CalPts the flags were
   built on. The flags are the week's own archive's, before kickoff: `FadeFlag` = FADE↓ on the Edge chips, `MatchupBottom4` =
   `MatchupGroup == bottom` and top 2 at his position on his team by CalPts, `ValAdj` fifths = ranked within position (and week)
   among the rosterable pool.
5. A player the step moved by `RESIDUAL_MIN_MOVE` (0.5) or more gets the reason in the Edge Finder tab's "why" text
   (`-1.2 FADE history`); the part is taken out of the "other sources" part so the three still add up to the gap.

Hit3x%, Boom%, Bust%, Floor and CeilM are built on the plain CalPts and are not moved. `tests/test_calpts_residual.py` checks
that nothing at or after `k` (its actuals, its later weeks) moves an offset, and that with the switch empty CalPts is
byte-identical.

**Walk-forward evidence** (Weeks 2, 4-9, 11, 12; MAE of CalPts against DK points, weeks as the unit, gain = plain minus the
step; the bar it was judged by was more than 2 SE):

| Signals | MAE | gain a week | SE | z | better / worse / tied weeks |
|---|---|---|---|---|---|
| plain CalPts | 4.761 | | | | |
| fade | 4.757 | +0.0044 | 0.0024 | 1.8 | 3 / 0 / 6 |
| matchup | 4.741 | +0.0200 | 0.0067 | 3.0 | 7 / 1 / 1 |
| valadj | 4.753 | +0.0078 | 0.0043 | 1.8 | 4 / 0 / 5 |
| fade + matchup | 4.737 | +0.0244 | 0.0071 | 3.4 | 7 / 1 / 1 |
| all three | 4.731 | +0.0300 | 0.0083 | 3.6 | 7 / 1 / 1 |

and against TFFB (the scorecard's +0.49 pts/wk) 0.493 -> 0.523 with all three. `valadj_top` is always 0: the top fifth ran
UNDER CalPts in these weeks, the opposite of its measured +1.13, so its bound holds it at 0. The FADE and matchup flags overlap on 8 rows
(61 and 318 flagged), so the joint fit hardly differs from separate ones.

### Shadow sources (`calibration.ShadowPolicy`, `[projection] shadow_sources`, `shadow_min_weeks`)

A projection source can be **tracked before it is trusted**. A column named in `[projection] shadow_sources`
(default `["EspnPts", "PropPts"]`) is scored by Model Check from its first week, but is **left out of the CalPts
blend** until the training rows hold `shadow_min_weeks` (default 3) scored weeks in which it rated at least
`SHADOW_MIN_ROWS_PER_WEEK` (20) players. Once it has them it joins exactly like TFFB, Sleeper and FantasyPros: the same
cell biases (`CAL_SHRINK_K`) and the same inverse-error weights shrunk toward equal (`CAL_WEIGHT_K`), and a player it
did not rate is renormalised over the sources he has. `calibration.resolve_sources` drops an inactive shadow source
before any maths runs, so **while it is in shadow `CalPts` is byte-identical to a table without the column**
(`tests/test_calibration.py::test_calpts_is_byte_identical_...`). A name with no column is never active; the week that
counts is a week strictly before the one being predicted (no lookahead). Model Check's weights table shows a shadow
source from the week it joins (`sheet_model_check.shown_sources`) so the displayed weights still add to 100%.

### `PropPts` (`props.py`, pure; a shadow source)

Vegas player props turned into an expected DraftKings score, as an independent signal beside TFFB, Sleeper and
FantasyPros (FantasyPros is already a consensus of many sites; props are a market). `props.py` is the maths and the response
parser (pure, no network); `sources/odds_props.py` is the pull with Sam's key and the credit rules, and `PropPts` is a column
on EdgeRaw (beside `CalPts`) and a row in Model Check's shadow block.

**Status of the parser: verified on a real response (2026-10-13).** It was first written without access to
the-odds-api.com; `tests/fixtures/odds_api/event_odds_sample.json` is now a real recorded response (Texans at Jaguars, six
US books, seven markets) and `test_recorded_sample_parses` reads every market key in `props.MARKETS` from it. Prices come
back **American** (-115, +110, +320): `parse_event_odds(odds_format="auto")`, the default, reads them as American if any
price is negative or at least 100 in size, else decimal, logs which, and keeps it in `quotes.attrs["odds_format"]`;
`"decimal"`/`"american"` force it. Read as decimal, every negative American price is skipped and whole markets vanish
(`tests/fixtures/odds_api/synthetic_event_odds_american.json` pins this). Every anytime-TD quote is Yes-only, so the
`ANYTD_YES_ONLY_VIG` haircut (below) is the path real data takes. The parser stays tolerant (it skips and counts what it
cannot read, `quotes.attrs["skipped"]`). **The pull** (`sources/odds_props.py`): the free `/events` list, then one
`/events/{id}/odds` call per unstarted game on the DraftKings slate for six markets (`PULL_MARKETS`: `player_pass_yds`,
`player_pass_tds`, `player_rush_yds`, `player_receptions`, `player_reception_yds`, `player_anytime_td`; interceptions are
left out, the QB's season rate stands in), `regions=us`, every book. A call costs (markets that return data) x (regions);
the bookmaker list does not change it (measured: 1 market x 3 books = 1 credit; 7 x 6 = 7).

1. **De-vig** each book's pair multiplicatively: `p_over = (1/o_over) / (1/o_over + 1/o_under)` on decimal prices
   (1.91/1.91 -> 0.5; 1.80/2.00 -> 0.5263; -150/+130 -> 0.5798). Anytime TD: the Yes/No pair the same way; a **Yes-only**
   quote is `(1/price) / (1 + ANYTD_YES_ONLY_VIG)`, `ANYTD_YES_ONLY_VIG = 0.08`, **a guess** (flagged `td:yes_only` on
   the row; Model Check's PropPts bias is what corrects it). A book with several lines keeps the one nearest a coin flip.
2. **Across books**: the **median line**, then the **median de-vigged Over probability at that line**. A book quoting a
   different line is first moved onto it, `p' = Phi((line_b - line*)/sd + Phi^-1(p_b))`, `sd = sqrt(phi * line*)` (the
   stated interpolation; a book already on the line is untouched, an even number of lines gives a median that
   nobody quotes, so every book is moved).
3. **Expected stat from (line, p)**: the line is roughly the median, not the mean. `mean_from_line` finds the mean
   whose distribution puts `p` above `line`:

   | Stat | Distribution (variance = phi * mean) |
   |---|---|
   | Passing yards | normal (nearly symmetric) |
   | Rushing, receiving yards | gamma, shape = mean/phi, scale = phi (right-skewed: mean above median) |
   | Receptions, pass TDs, INTs | Poisson if phi <= 1, else negative binomial |
   | Anytime TD | Poisson: `E[TDs] = -ln(1 - p)`; p = 0.5 -> 0.693 TDs -> 4.16 points. One TD bucket (DK pays rush and receiving TDs the same 6) |

   `p` is clipped to [0.02, 0.98]. An integer count line excludes the push: `P(X > L) / (1 - P(X = L))`.
4. **Bonuses**: `YARDAGE_BONUS_POINTS * P(yards >= threshold)` for 300 pass / 100 rush / 100 receiving yards
   (`dk_scoring.YARDAGE_BONUS_THRESHOLDS`), under the same distribution, threshold less 0.5 (yards are whole numbers).
5. **Score** with `dk_scoring.DK_OFFENSE_SCORING` (never retyped): `0.04 pass yd + 4 pass TD - 1 INT + 0.1 rush yd + 1 rec
   + 0.1 rec yd + 6 TD + bonuses`, rounded to 0.01. **Fumbles lost and 2-point conversions have no prop market and are
   not in it.** INTs: the market if there is one, else the QB's shrunk season rate (`season_int_rates`,
   `(INTs + 4 * league) / (games + 4)`, flagged `int:rate`), else the league rate 0.7362 (flagged `int:league`).
6. **No partial PropPts.** A player missing a market his position needs is **blank**, never a score from the markets that
   exist: QB `pass_yd` + `pass_td`; RB `rush_yd` + `td`; WR/TE `rec` + `rec_yd` + `td`. DST (and K) get none. Markets
   beyond the required set (a QB's rushing yards and anytime TD, an RB's receptions and receiving yards) are used when
   quoted. **An RB with no receiving markets is scored without receiving**, flagged `no:rec no:rec_yd`; that is the brief's
   rule but understates a pass-catching back (open question, below).

**Dispersion** (`props.DISPERSION`, a fixed table; it was fitted by `python -m dfs.props_history --last 2025
--test-from 2023`, a one-off script removed in batch F6 and last on main at `1535519`). No free historical props lines exist, so `phi = sum((actual - fitted)^2) / sum(fitted)`
is fitted per (position, stat) to the **proxy a bettor had**: `fitted` is the game's stat regressed on the mean of the
player's previous eight games (at least six), regular seasons 2018-2025. Because the market also knows injuries and
matchup, this is an **upper bound** on the market's own dispersion.

| Position | Stat | phi | n |
|---|---|---|---|
| QB | pass yards / pass TDs / INTs / rush yards | 22.4 / 0.83 / 1.05 / 16.8 | 3,526 / 3,503 / 3,144 / 1,525 |
| RB | rush yards / receptions / rec yards | 23.8 / 1.51 / 19.8 | 6,312 / 7,048 / 5,468 |
| WR | receptions / rec yards | 1.39 / 25.9 | 11,699 / 10,990 |
| TE | receptions / rec yards | 1.31 / 20.4 | 5,181 / 5,044 |

Variance grows with the mean (var/mean is roughly flat across levels: WR receiving yards about 24 in the bottom quartile
of projected yards and 23 in the top), which is why the model is `variance = phi * mean` and not a fixed CV. TD counts are under-dispersed
(0.83), so a Poisson (phi = 1) is used.

**Evidence on history** (from the same script, fit on 2018-22, tested on 2023-25 unless stated):

* *Does the distribution give the right tail probabilities?* (it is what `mean_from_line` inverts.) For thresholds at
  0.6-1.4 times each player's fitted mean, the model's `P(X > t)` against how often the stat really exceeded it differs by
  at most 0.012-0.018 for receptions, TDs and INTs, and 0.02-0.05 for yardage, where the gamma is a little *under* the
  realised exceedance for rushing and receiving (the real distribution is slightly less skewed than a gamma) and the
  normal over-states it for passing yards (2023-25 passing yards ran below the earlier seasons).
* *Does a mean from a line beat "expected = line"?* A median line is built without the model (median regression of the
  stat on the proxy, odd weeks), converted at `p = 0.5`, and judged on even weeks (interleaved, so era drift cannot
  masquerade as skew):

  | Position, stat | n | Bias if expected = line | Bias, mean from line | RMSE, line -> mean |
  |---|---|---|---|---|
  | QB rush yards | 744 | +4.90 | -0.39 | 22.12 -> 21.59 |
  | RB rush yards | 3,076 | +7.70 | +0.31 | 35.42 -> 34.57 |
  | RB rec yards | 2,672 | +4.88 | -1.04 | 19.83 -> 19.24 |
  | WR rec yards | 5,349 | +7.34 | -1.10 | 35.04 -> 34.28 |
  | TE rec yards | 2,473 | +3.27 | -3.27 | 25.11 -> 25.12 (a tie: that line sat 3.5% high) |
  | QB pass yards | 1,726 | -1.59 | -1.59 | normal: a coin-flip line *is* the mean, so no change at p = 0.5 |

  A gamma for passing yards was tried and over-corrected (bias -9.1 against -1.6), which is why passing yards are normal.
  At 60-70 receiving yards the skew is worth about 7-8 yards = 0.7-0.8 points. **What this does not test:** the effect of `p`
  away from 0.5 (no historical prices are available), which is checked only through the tail-probability test above.
* *A backtest against real props*: none. The Odds API's history is paid (May 2023 onward) and no free, login-free
  dataset was found; nothing was bought or scraped. The real test is Model Check, with `PropPts` in shadow.

**Worked by hand on the synthetic fixture** (`tests/test_props.py::test_the_fixture_worked_through_independently_...`
repeats it with scipy):

*Patrick Mahomes (QB).* Passing yards: DraftKings 275.5 at 1.91/1.91 -> 0.5000, BetMGM the same, FanDuel 274.5 at
1.87/1.95 -> 0.5105 (moved to 275.5: 0.5000); median line 275.5, p = 0.5000, so the mean is 275.5 (normal, symmetric) and
`0.04 x 275.5 = 11.02`. Pass TDs: median line 1.5, p = 0.5263 (DK 1.80/2.00 = 10/19); a Poisson with P(X >= 2) = 0.5263 has
mean 1.764, `4 x 1.764 = 7.06`. INTs: 0.5 at p = 0.4273, mean 0.570, `-0.57`. Rushing yards: books at 15.5 and 16.5, median
16.0, p = 0.5, gamma (phi 16.8) mean 21.3, `0.1 x 21.3 = 2.13`. Anytime TD: one Yes-only book at 4.50 ->
(1/4.5)/1.08 = 0.2058, `-ln(1 - 0.2058) = 0.2304` TDs, `x 6 = 1.38`. Bonuses: `3 x P(pass yards >= 300) + 3 x P(rush
yards >= 100)` = 1.15. **PropPts = 11.02 + 7.06 - 0.57 + 2.13 + 1.38 + 1.15 = 22.17.**

*Rashee Rice (WR).* Receptions: median line 5.5, p = 0.5197 over 5.5, negative binomial (phi 1.39) with P(X >= 6) = 0.5197
has mean 5.94, `5.94`. Receiving yards: 63.5 / 62.5 / 61.5, median 62.5, p = 0.4998, gamma (phi 25.9) mean 70.9, `0.1 x 70.9 =
7.09`. Anytime TD: DraftKings Yes-only 3.10 -> 0.2987, FanDuel Yes/No 3.00/1.38 -> 0.3151, BetMGM Yes-only 3.20 -> 0.2894;
median p 0.2987, `-ln(1 - 0.2987) = 0.3548`, `x 6 = 2.13`. Bonus `3 x P(rec yards >= 100)` = 0.64.
**PropPts = 5.94 + 7.09 + 2.13 + 0.64 = 15.80.**

**Open questions for Sam / the local session**

1. The parser and market keys need the first real response (above).
2. `ANYTD_YES_ONLY_VIG = 0.08` is a guess; if real books quote "No" for anytime TD the guess is not used.
3. An RB without receiving props is scored without receiving (the brief's rule). Alternatives: require them for RBs, or fill
   from nflverse. Model Check's PropPts bias by position will show how much it matters.
4. The Odds API names no team or position for a player; `props.attach_players` matches on name plus a team in the event and
   refuses an ambiguous match, returning those rows to the caller.

### Outcome probabilities (`probabilities.py`; the engine is `docs/MODEL.md`)

The model package's outcome-ratio tables are applied to **`CalPts`**: `Hit3x%` = P(actual >= 3 x
Salary/1000) (the 3x line behind the `Val >= 3` cash rule, as a probability), `Boom%` = P(>= 4x) (GPP upside),
`Bust%` = P(< 2x) (cash risk), `Floor` = 20th percentile, `CeilM` = 85th percentile (the model's ceiling, beside
TFFB's `Ceil`). Probabilities are stored 0-100. A player with no `CalPts` or no salary is blank, never 0. So is one who
is not playing (`calibration.not_playing`): a `Bust%` of 100 would raise the position's top-quartile cut for the others.

**Review notes (planning, 2026-10-07).** The engine passes coverage everywhere and reliability everywhere except the
lowest projection decile for QB and DST (realized beats predicted by about 6 points):

- **QB with `CalPts` under `PROB_QB_MIN_CALPTS` = 10**: all five columns blank, header note "not rated below 10 pts".
- **DST with `CalPts` under `PROB_DST_LOW_CONFIDENCE_BELOW` = 4** (about the lowest decile): values shown, drawn
  muted/italic. They **understate upside**.
- The tables were learned from UM's errors and are applied to `CalPts`, which is built on TFFB (it ranks better), so
  the real spread around it may be narrower: `Boom%` and `Bust%` could run slightly too wide. **Nothing is adjusted.**
  Model Check's RELIABILITY section (predicted decile against realized, n shown) is the check, and it flags any decile
  more than `RELIABILITY_FLAG_POINTS` = 8 points off with n >= `RELIABILITY_MIN_N` = 30.

### xFP and the `Edge` tokens (`xfp.py`, `signals.py`, `research_constants.py`)

`xFP` is ffopportunity's expected components in DK scoring (`dfs.model.history.XFP_WEIGHTS`, imported, not copied;
`tests/test_xfp.py` asserts equality). `xFP/G` is the player's last `XFP_WINDOW_GAMES` = 3 games PLAYED before the
slate's week, **continuing across the season boundary** (as the research's windows do). The tokens are **context, not
proven to beat projections; tracked in Model Check**. Since PROMPT_EDGE_V3 (2026-10-08) their definitions and
thresholds are the research pack's (`docs/RESEARCH.md` R3, 12 seasons, fit 2014-2021 and tested 2022-2025), **read at run
time from `models/research/signal_thresholds.json`** by `research_constants.signal_thresholds()` (never typed into the
code; re-running the research and committing the file changes them):

| Token | Fires when | Notes |
|---|---|---|
| `BUY↑` | **removed** | Wrong-signed out of sample (code, chip, notes, docs, section and Model Check row all gone). |
| `FADE↓` | **TE only**: last-3 DK/G is at least 2.0 points above last-3 xFP/G, with xFP/G in the top half of his position (rosterable pool) and a full 3-game window | No touchdown-excess condition. The top-half condition is the measured version (Sam, 2026-10-08). |
| `USAGE↑` / `USAGE↓` | **RB carry share only**: the mean carry share of his last 2 games minus the mean of the 6 games before them is at least +10 points (`↑`) or at most -5 points (`↓`) | Needs all 8 prior games (across seasons); the target-share and red-zone jumps are dropped. A carry share is his carries over his team's carries that game. |
| `INJ+` | a confirmed-out **back's carries** go to him: gained rushing xFP/G at least `INJ_MIN_GAINED_XFP` | Never fires from a target gain (below). |

`Edge` holds the tokens space-separated, **not** merged into `Flags`, so bold names and flag priority are unchanged.
Sources: `ffopportunity` (this and last season, each with real DK points from `stats_player`), joined to DraftKings
players by the same name/team/position join every source uses (`player_join`); join coverage is printed by the sync
and in `data/current/edge_finder/status.json`. Float-equal thresholds fire (`_EPS`): exactly +10 points is a jump.

### Injury beneficiaries (`injury_beneficiaries.py`), rebuilt on the measured table

The hand-set "next man up gets 60%" rule is gone (`NEXT_UP_SHARE`, `SPILL_SHARE`, `RB_TARGET_TO_RB_SHARE` deleted). The
research (`docs/RESEARCH.md` R1) found it wrong for targets (out of sample it predicted targets worse than doing nothing,
MAE 3.39 against 2.41) and only roughly right for carries.

- **Out** = DraftKings' `Avail` (`OUT`/`IR`, or `D` doubtful) when set, otherwise this week's nflverse report (`Out`,
  `Doubtful`). DraftKings wins on conflict. **Questionable** (`Q`, or the report's `Questionable`) goes in a separate,
  muted list and is assumed to play.
- **Regulars only.** The research counted an absence only when the player had a prior-3-game target share of at least
  0.15 or carry share of at least 0.30 (`research_constants.regular_thresholds`, parsed from the JSON).
- **Carries (a back is out): the measured table.** The fractions of the vacated carries are loaded at run time from
  `models/research/redistribution_constants.json` (cross-checked against `redistribution.csv`): RB1 out -> RB2 gets
  47%, each further back 22%, **19% goes to nobody and stays unassigned**; RB2 out -> RB1 52%, each RB3+ 20%, 14%
  unassigned. The shares are scaled down together **only** if they would sum above `1 - unassigned` (a deep
  rotation). An RB3+ out has no cell (n=2) and is not redistributed. The gained carries are valued at the out back's
  own rushing xFP per carry, which is what `INJ+` reads (at least 1.0 expected points a game).
- **With-or-without** (Sam's ruling stands) **overrides the table for carries** when he missed at least
  `WITH_WITHOUT_MIN_GAMES` = 2 games with the same team (this or last season) that a teammate played: each
  teammate's per-game carry change without him minus with him, clipped at 0 and scaled so the total never exceeds
  what he vacated.
- **Targets (any position out): no redistribution.** A target absence never produces points and never fires `INJ+`.
  The Edge Finder tab lists every confirmed absence of a regular as muted, labelled context (`Absent regulars`): his
  role (WR1, TE1, RB1...), what he vacated, games missed, the teammates' with-or-without split when it exists
  (display only for targets) and the historical line "no single teammate gains much: WR2 +13% of the vacated targets,
  ~27% goes nowhere" (numbers from the JSON's `recommended` block; omitted when the study has no usable cell).
- **A QB out** is listed but not redistributed.
- **Priced in?** `yes` when TFFB's `ProjPts` for the beneficiary rose at least `PRICED_IN_SHARE` = 70% of the gained
  xFP between the last projection snapshot BEFORE the out designation appeared (DraftKings' own status change, seen
  in `data/raw/draftkings/`) and now. It is **blank** (it read "unknown" before) whenever that cannot be established.
  On Week 5 that was every row: the DK snapshots start 2026-10-06 and every `OUT`/`IR`/`D` designation predates the
  first one, so there is no snapshot from before it. It will fill in for designations made after a snapshot exists.
- **The nflverse injury report and timing.** The Edge Finder tab's status line states the source (nflverse-data
  `injuries` release), the rows it held for the slate's week, how many carried a final `report_status`, and when this
  copy was fetched. Before Friday the Week's rows are practice reports only (statuses blank); outs then come from
  DraftKings' `Avail`. That is a timing fact, not a fault.

### Identity: DraftKings player to nflverse gsis id (`signals.attach_gsis`)

Order: the depth chart (each player's current team), then this and last season's ffopportunity players, then the injury
report, all through the project's one join (normalised name + team + position; the nickname fallback also needs a
compatible first name, never a last name alone); then the usage join's DraftKings-id crosswalk
(`data/current/gsis_crosswalk.csv`) fills only the players still missing, **by DraftKings `Id`, never by name**. DSTs have
no gsis id and are not in the denominator. On Week 5 (2026-10-08) the rosterable pool is 224 players ex-DST (246 with the
22 DSTs): identity sources alone matched 223 (99.6%; with at least one 2026 offensive snap: 208 of 209, 99.5%); the
crosswalk rescued the one miss (Nick Westbrook-Ikhine, whose identity-file team was still MIA, DraftKings has him at IND),
so 224 of 224 and 209 of 209. The 83.9% quoted when the depth chart became the first source was measured on a different
state and on a denominator that included the DSTs (today the same denominator reads 224/246 = 91.1%). The sync's
`status.json` lists any unmatched pool player under `gsis_unmatched`.

### Matchups (context) (`matchups.py`)

**Context only.** The research (R2) found matchups add at most 0.04 points of MAE beyond the projection, so the Edge
Finder tab titles the section "Matchups (context)" and **nothing from it flows into `CalPts`** (or any flag):
`CalPts` is fitted from the TFFB / Sleeper / FantasyPros columns before any matchup is computed, `build_signals` only
*attaches* `MatchupGroup`/`MatchupRank` to the output, and `tests/test_signals.py` pins both facts. The research's
preferred lookbacks (L4 for QB/RB/TE, a season-plus-prior blend for WR, L8 for DST) are a window change in
`matchups.py`, not a constant, and the variants differ by at most 0.025 MAE, so they are **not** adopted; the
current "all games before the slate, blended with last season" rule stands.

- **Adjusted points allowed**: for each defense and position (QB, RB, WR, TE) the DK points its opponents scored at
  the position minus what each of those offenses scored at the position in its OTHER games, averaged over the
  defense's games ("allowed above expectation"; an offense with one game falls back to the league mean). Current
  season blended with last season through `team_metrics.blend_with_prior` and `PBP_PRIOR_WEIGHT_GAMES` = 4. Only
  games before the slate's week. **DST** is the mirror: each offense's adjusted DST points allowed.
- **Score** per (offense, position) = the weighted mean (`MATCHUP_WEIGHTS`, equal to start: 1.0 each) of z-scores,
  across the teams on the slate, of the opponent's adjusted points allowed, `OppEPA` (pass for QB/WR/TE, rush for RB),
  team implied total, pace (faster is better) and PROE (+ for QB/WR/TE, - for RB). **DST**: the opponent offense's
  adjusted DST points allowed plus the opponent's implied total, inverted. A missing input drops out and the weights
  renormalise. Output: every scored offense per position in score order, the top `MATCHUP_TOP_N` = 8 as `top` (Soft), the bottom `MATCHUP_BOTTOM_N` = 4 as `bottom` (Tough) and the rest as `middle` (only top and bottom feed Model Check), each with its two biggest
  reasons in words and the team's top 2 players by `CalPts`.

### No lookahead, everywhere

`CalPts` for week k uses weeks < k; the xFP windows, usage jumps, with-or-without history and matchup tables use games
before k; the injury report is that week's and the depth chart is the latest snapshot at or before the slate's first
kickoff; "priced in" reads only snapshots before the designation. `results_signals.backfill` rebuilds every scored
week's signals this way (`dfs results update`), writing `data/signals/signals_<season>_wNN_<stamp>.csv`; Model Check
scores each player from the LAST archive taken before his own kickoff (the results loop's rule). `tests/test_signals.py`,
`tests/test_results_signals.py`, `tests/test_calibration.py` and `tests/test_edge_finder.py` add the week's own actuals,
a later week's games and a later depth chart to every input and assert nothing in that week's signal moves.

### Every new named constant (starting values)

`CAL_SHRINK_K` 30, `CAL_WEIGHT_K` 100, `CAL_DECIMALS` 1, `CAL_SALARY_TIERS` (above), `HIT_MULTIPLE` 3, `BOOM_MULTIPLE` 4,
`BUST_MULTIPLE` 2, `PROB_QB_MIN_CALPTS` 10, `PROB_DST_LOW_CONFIDENCE_BELOW` 4, `PROB_DECIMALS` 1, `XFP_WINDOW_GAMES` 3,
`XFP_TOP_HALF_PCT` 0.5 (the FADE/USAGE thresholds, the regular definition and the carry fractions are NOT constants:
they are read from `models/research/`), `PRICED_IN_SHARE` 0.7,
`INJ_MIN_GAINED_XFP` 1.0, `WITH_WITHOUT_MIN_GAMES` 2, `MATCHUP_WEIGHTS` equal, `MATCHUP_TOP_N` 8, `MATCHUP_BOTTOM_N` 4,
`MATCHUP_PLAYERS_PER_TEAM` 2, `MIN_SLATE_TEAMS` 3, `RELIABILITY_BINS` 10, `RELIABILITY_FLAG_POINTS` 8,
`RELIABILITY_MIN_N` 30, `KEEP_DAYS` 10 (the depth-chart source), and the Edge Finder tab's `SECTION_TOP_N` 5 (the Board panel),
`DISAGREEMENT_PER_DIRECTION` 2, `BENEFICIARY_CONFIRMED_N` 12, `BENEFICIARY_QUESTIONABLE_N` 6, `SIGNALS_PER_TOKEN` 6,
`MUTED_BELOW_GAMES` 3, `CASH_CORE_MIN_CALPTS_PCT` 50, `BOOM_STAR_TOP_QUARTILE` 0.75, `OWN_STAR_BOTTOM_HALF` 0.5.

## Edge Finder tab: ranks, verbs, trends, punt plays (usability round, 2026-10-08)

Everything below is presentation of numbers computed elsewhere; nothing here moves a projection. Constants live in `edge_finder_tab.py` and
`usage_trends.py` and are named, never typed in the layout.

- **Pools and counts.** "Top N of M" counts only the rosterable pool (`derived._rosterable_pool_mask`: the top 32 QB / 64 RB / 96 WR / 32 TE / 32
  DST by `ProjPts`), never every DraftKings listing. Cash core further needs `CalPts%ile >= 50` (`CASH_CORE_MIN_CALPTS_PCT`) and a `Hit3x%`.
  Visible rows per position `VISIBLE_PER_POSITION` QB 6, RB 10, WR 12, TE 6, DST 6; at most `MAX_PER_POSITION` 40 are written. `Rank` is
  "#i of M" within that same block, by the section's sort column (`Hit3x%`, `Boom%`, `ValAdj`).
- **Do verbs.** `Cash add`: rank <= `CASH_ADD_TOP_N` (3) AND `Bust%` strictly below the block's median `Bust%`; else `Cash option`.
  `GPP leverage`: `Lev` at least `LEVERAGE_MIN_LEV` (25) AND `Boom%` at or above the position's median; else `GPP add`: `Boom%` at or above the
  block's `GPP_ADD_TOP_QUARTILE` (0.75) quantile; else `GPP option`. A **★** is appended to any of them when the player is *starred*: ownership
  published, `Boom%` top-quartile and `Own%` at or below the block's median (`OWN_STAR_BOTTOM_HALF`, the original definition, unchanged).
  Disagreements: `Look closer ▲` where CalPts > TFFB, `Caution ▼` where lower. Injury: `Bump ▲` confirmed out, `Watch` questionable.
  Pooled players read `In pool (Cash|GPP|Both)` instead (a formula on `Pool`).
- **`Lev`, Leverage plays, Chalk (actions round, 2026-10-09).** Ownership (`Own%`, TFFB's `ProjOwn`) is a *large-field* projection: directional for small-field
  GPPs, ignored in cash. `edge_finder_tab.with_leverage` takes, within each position, the rosterable, available players with both a `Boom%` and a real `Own%`
  (`OwnStatus == "real"`), ranks each as a percentile (0-100, `rank(pct=True)`), and sets `Lev = round(Boom% rank - Own% rank)`; `BoomHalf` is `Boom%` at or
  above the position median. **Leverage plays** = the top `LEVERAGE_ROWS_PER_POSITION` (5) per position by `Lev` among `BoomHalf` players. **Chalk to fade
  or eat** = the `CHALK_ROWS_PER_POSITION` (3) highest-owned per position; `chalk_verb` reads his `Bust%` rank within the position (0-1, 1 = most bust-prone):
  at or below `CHALK_THIRD` (1/3) -> `Chalk: eat`, at or above 2/3 -> `Chalk: fade candidate`, else `Chalk`. All three are blank until ownership publishes. Nothing
  here is an input to `CalPts`, `Hit3x%`, `Boom%`, `Bust%`, `Floor` or `CeilM` (`tests/test_edge_finder_tab.py` pins that, and that no projection module mentions ownership).
- **The shown `Why`.** At most `SHORT_WHY_CHARS` (60) characters: the one fact the row's other columns do not state, number first ("CalPts 1.8 under TFFB", "Boom 85th pct,
  owned 45th pct", "$300 above the cheapest RB", "-1.2 other sources, +0.4 bias"); the full reason is the cell's note (`edge_finder_tab.short_why` cuts a long text at its first clause and a
  word boundary).
- **Thin-week verdict.** For each position, the median across earlier weeks of that week's best cash-core `Hit3x%` (each week read the way Sam saw
  it: the last signals archive before each player's own kickoff, `signals_data.select_archive_rows`; `typical_best_hit3x`). If this week's best
  is below it: "Thin week at RB: best cash odds 34% (typical best ~41%, 4 earlier weeks)". No earlier week, no line.
- **Disagreement Why.** `calibration.explain_gap` splits `CalPts - ProjPts` into the weight-averaged, shrunk cell biases (what was actually
  applied) and the remainder (the other sources disagreeing with TFFB); the two add to the gap. A source the player lacks is named.
- **Punt plays.** Floor = the position's minimum `Salary` over every DraftKings listing on the slate; candidates are rosterable, available players
  within `PUNT_SALARY_WINDOW` ($1,000) of it, best `ValAdj` first, top `PUNT_ROWS_PER_POSITION` 5. (The Board's old Punt finder, ported.)
- **Usage trends** (`usage_r6.py`, context only; replaces the season-SD band of the first usability cut). R6's own windows
  (`dfs.research.r6_features.window_features`, imported): L3 = the last 3 games played, prior6 = the 6 before, across seasons
  (a week-1 L3 uses last season's games), byes skipped. `▲` when `L3 - prior6 >= +threshold`, `▼` when `<= -threshold`, the
  threshold per metric and position from `models/research/trend_bands.json` (`recommended.per_position`, the value whose flag
  rate is closest to 15% over the UM-projected player-games); **no arrow with fewer than 9 earlier games** (the tab counts
  them: "Not enough games: N pool players..."). Metrics: Tgt% (WR/TE/RB), WOPR and air-yards share (WR/TE), Rush% and Rec/G
  (RB), RZ/G and HVT/G (RB/WR/TE), Snap% (RB/WR/TE). The Why says how rare the move is ("a bigger jump than 85% of weeks") and
  that projections historically over-react to jumps / cut too deep after drops. **Routes run are not available from any free
  source; snaps are not a stand-in for them.**
- **The 12 R6 signals and the `Proj ▲ / Proj ▼` chip** (`usage_r6.py`). Exactly the `recommended_chips` of
  `models/research/usage_signals.json` (formula, window and threshold from the file, `1e-9` tolerance on the boundary), applied to the
  rosterable pool. A FADE-direction signal firing gives `Proj ▼` (soft red), a BUMP-direction one `Proj ▲` (soft green); both
  directions on one player: no chip, and the Why says so. A chip resting only on the five test-led rows (WR aDOT level, RB snap share
  down, TE deep-target drop, both WR end-zone rows; the fit interval does not exclude 0) is `Proj ▼?` / `Proj ▲?`, drawn flat grey,
  with "weaker evidence" in the Why. The Why names every signal that fired with its UM-matched measured effect ("TE targets up
  2.2+/game over the last 3 (usually fades back: −0.8 pts vs the research model's projection, 2022–25)"). `Do` keeps ONE verb per row and shows the chip beside it:
  a `Proj ▼` downgrades "Cash add" to "Cash option (Proj ▼)", a `Proj ▲` never upgrades anything ("Cash option (Proj ▲)"). **These were measured against UM, not TFFB or CalPts, and a ▲ is not a reason to bump anyone: they
  are context, scored in Model Check** (a row per signal, the combined chips, and one verdict line once n >= 30 saying whether the
  players' result against CalPts points the way the research said). Inputs: `stats_player` (the `dfs.model` cache), reduced
  play-by-play, snap counts and the PFR crosswalk (`data/research_cache/`); `dfs sync` refreshes the current season, `--live` reuses the
  week's saved `data/current/edge_finder/r6_features.csv`.

## Player Pool ordering: tag group, then salary (Part 7.10)

Sam, 2026-09-17: *"The pool should order players by position by salary
high to low, but grouped by Both, Cash, GPP."*

Each of Player Pool's five position blocks sorts on two keys, in this
order:

1. **Pool tag rank**, ascending -- `Both`, then `Cash`, then `GPP`, per
   `sources.edge.POOL_TYPE_SORT_ORDER`. A `Both` player is usable in
   either contest type, so he's core and sits first.
2. **Salary**, descending -- within each tag group.

Mechanically, `sheet_pool_formulas._union_array` builds each row as a
(Name, Salary, TagRank) triple, and `_name_formula` sorts on it:

```
SORT(UNIQUE(union), 3, TRUE, 2, FALSE)
```

`TagRank` comes from `MATCH(pool_tag, {"Both","Cash","GPP"}, 0)` --
generated from `POOL_TYPE_SORT_ORDER`, never hand-written into the
formula string, so renaming or adding a tag only ever means editing that
one Python list. **This is deliberately a separate list from
`POOL_TYPE_OPTIONS`** (the dropdown's own order, `["", "Cash", "GPP",
"Both"]`): `"Both" < "Cash" < "GPP"` sorts correctly alphabetically too,
by coincidence -- relying on that would silently break the moment a tag
is renamed or a fourth one added, with nothing to indicate it broke.

Between non-empty tag groups the block shows one blank separator row. A block holds
`block_cap(start, end)` = its row count (`weekly_reset.PLAYER_POOL_NAME_BLOCKS`), applied by
`ARRAY_CONSTRAIN(..., cap, 1)`. When the players plus their separators need more rows than that, the
formula shows the flat `SORT(uArr, 3, TRUE, 2, FALSE)` instead: the same order with no separators
(Sheet repairs Part 2, 2026-12-06), so a player is hidden only when the players alone outnumber the
rows. The block's `Overflow` warning, at its first row, fires on exactly that: the deduped pooled count
(`SUMPRODUCT((INDEX(UNIQUE(union),0,1)<>"")*1)`) greater than the same `cap`, and says how many are hidden.

A row whose Pool tag doesn't match any of the three (the control cell's
typed name, when its EdgeRaw lookup comes back blank or the player isn't
in EdgeRaw at all) gets `_UNKNOWN_TAG_RANK` (`len(POOL_TYPE_SORT_ORDER) +
1` = 4) -- sorts after every real tag group, never into an arbitrary
position among them.

**A Sheets-formula subtlety worth knowing before touching this again:**
`MATCH` does not broadcast elementwise against a multi-cell range on its
own -- `{range, MATCH(range, {...}, 0)}` resolves to `#REF!`. It only
broadcasts correctly when it's itself one of `FILTER`'s own array
arguments (confirmed empirically on the template's Scratch tab before
this shipped), which is why the tag-rank column is computed INSIDE
`_union_array`'s existing `FILTER(...)` call rather than joined on
afterward. The control cell's own tag lookup is a scalar (one cell, not a
range), so it needs no such handling.

## % of Cap (Lineups only)

`Lineups`' `% of Cap` (renamed from `% of Own` in Phase 6, Part 7.9,
`% of Rstr` before that in Part 2) is this player's `DK Sal` as a share
of the **salary cap** -- `config.toml`'s `[lineups] salary_cap`, never
hardcoded 50000:

```
= IF($A<row>="", "", <DK Sal cell> / <salary_cap>)
```

This column had never been documented anywhere before Part 7.9, which is
how it stayed mislabeled this long. It is **not** derived from `Own%` or
rostership despite its old names implying that -- Sam confirmed live,
2026-09-17, that the intended meaning is cap allocation: "what percentage
of my total lineup salary is this player taking up." The original
formula (`=F<row>/F$<totals_row>`, Part 1.2) divided by the block's own
running salary TOTAL instead of the cap -- correct only once a lineup was
complete, and actively misleading before then: three players typed in, a
$24,000 combined salary, each read `~33%` of that partial total rather
than its true `~16%` share of a $50,000 cap. Dividing by the cap constant
also removes the `#DIV/0!` Part 1.2 previously guarded against at the
source (a fixed denominator can't divide by zero) -- the only guard still
needed is the blank-slot case (`$A<row>=""`), not the whole-block-empty
case.

## Lineup-level metrics block (Part 7.5, 2026-09-18)

Sam's own spec: "the highest impact-per-effort item available" -- every
published DFS target is a LINEUP property, and the tool had been
entirely player-level. Two columns remain, `sheet_lineup_metrics.py`,
each written once per lineup block onto its own TOTALS row.

**Removed, Round 5 item 1c (2026-09-29):** `Stack`, `Bring-back`,
`Own% Used` and `Sub-10%` (Sam doesn't use them; `Sub-10%` never worked
to his eye). Stack shape is shown by subtle correlation tints on the
pick rows instead (item 4).

**`Games`** -- `IFERROR(ROWS(UNIQUE(FILTER(GameID_range, GameID_range<>""))),0)`,
distinct `GameID`s across the 9 picks. `ROWS`, not `COUNTA`, and the
`IFERROR(...,0)` wrapper are both load-bearing: found live (2026-09-19)
that with zero real `GameID`s in the block (nothing rostered yet),
`FILTER`'s result set is genuinely empty, which `FILTER` errors on
(`#N/A`) rather than returning nothing -- and `COUNTA` silently absorbs
that error into a valid count of 1 (an error value still "counts" as
present to `COUNTA`) *before* `IFERROR` ever sees an error to catch, so
`IFERROR(COUNTA(...),0)` never actually degrades to 0. `ROWS` does not
absorb the error -- it propagates it, so `IFERROR(ROWS(...),0)`
genuinely degrades to 0 for an empty block while still counting real
distinct games correctly once any exist.

**`Min Unique`** -- the smallest count of this lineup's own picks absent
from some OTHER lineup, minimized over every other lineup in the build:

```
= MIN( (9 - SUMPRODUCT(COUNTIF(other_lineup_1_range, this_range) > 0)),
       (9 - SUMPRODUCT(COUNTIF(other_lineup_2_range, this_range) > 0)),
       ... one term per other lineup block )
```

"This lineup's picks" and "that lineup's picks" are compared on Lineups' hidden
`Player Key` (DK's canonical name for whatever was typed -- Round 5 follow-up item 3),
so `kenneth walker` in one lineup and `Kenneth Walker III` in another are the same
player and two lineups that differ only by spelling read `Min Unique = 0`. The
"is this block empty?" test still reads the typed column: a formula-blank key cell
would count as non-empty. The same key drives the in-lineup `DUPLICATE` flag,
Exposure's counts and `Distinct QBs`, and Player Pool's `Used`/`In`; where nothing
resolves the key is the typed text itself, so two identical unresolved names still
count as duplicates. Note the counts are per SLOT: a player entered twice in one
lineup (which `DUPLICATE` flags) counts twice.

Answers "how different is my most similar other lineup" -- a portfolio-
diversification question a simple "how many total distinct players
across all lineups" count can't answer (two 9-player lineups sharing 8
picks and differing in exactly 1 slot look identical to that simpler
count as two lineups that share nothing at all, if the totals happen to
match). `O(lineups^2)` in the number of lineup blocks (each lineup's own
formula names every OTHER block's range once) -- fine at the 20-lineup
scale this sheet is built for, not something to scale past without
reconsidering the approach.

**Portfolio-level, on `Exposure`** (not `Lineups` -- Exposure is already
the portfolio-analysis tab, `sheet_views.build_exposure`): `Distinct QBs`
and `Distinct games` used across the WHOLE lineup build, plus a plain
`Shared QB?` Yes/No (a QB rostered in more than one lineup):

```
qb_names       = UNIQUE(FILTER(Lineups!Name, Lineups!Pos.="QB"))
Distinct QBs   = COUNTA(qb_names)
Shared QB?     = IF(COUNTIFS(Lineups!Pos.,"QB",Lineups!Name,"<>") > COUNTA(qb_names), "Yes", "No")
Distinct games = IFERROR(ROWS(UNIQUE(FILTER(Lineups!GameID, Lineups!GameID<>"", Lineups!GameID<>"GameID"))),0)
```

`Shared QB?` compares the count of FILLED QB slots against the count of
DISTINCT QB names -- if fewer distinct names than filled slots, at least
one QB repeats across lineups. Deliberately doesn't name WHICH QB
repeats -- Part 7.5's own spec text just asks for a flag ("Flag when two
lineups share a QB"), and a plain Yes/No is simpler and more robust than
enumerating names via a second array formula for a fact Sam can see at a
glance by scanning `Lineups`' own QB rows once flagged.

Both formulas needed a second pass, found live (2026-09-19) auditing this
exact section: `Lineups!Pos.` is the FIXED slot label, one "QB" row per
block regardless of whether a name is typed there, so a bare
`COUNTIF(Lineups!Pos.,"QB")` was always the block count (e.g. 20), never
"how many QB slots are actually filled" -- `Shared QB?` read "Yes" even
with zero real QBs rostered anywhere (20 > 0). The `Lineups!Name,"<>"`
criterion fixes it, since `Name` is typed by hand and genuinely blank
when empty (unlike `GameID`, a formula cell). Separately, `Distinct
games` needed BOTH the same header-repeat exclusion as `Games` above
(`Lineups!GameID<>"GameID"`, since every lineup block repeats its own
header row and that repeat's `GameID` cell reads the literal text
"GameID") AND the same `ROWS`-instead-of-`COUNTA` fix for the
FILTER-empty-result/`IFERROR` issue described under `Games`.

**Deliberately NOT built** (Part 7.4's own text, restated since 7.5 is
where a reader would look for it): player-level exposure caps -- "at
4-8 lineups they are actively harmful, they force Sam off his best plays
for no portfolio benefit." Exposure stays a REPORT, never a constraint.

## Late-swap lock check (`dfs lineups late-swap`)

Not a column in `EdgeRaw` -- computed on demand, reading `EdgeRaw` plus
the `Lineups` tab's typed names (`late_swap.py`).

**Lock status** (`lineup_slot_status`): for each of the 9 roster slots in
a lineup, the typed name is looked up in `EdgeRaw` by `Name`. A player is
`locked` once `now (UTC) ≥ GameStart`; `open` otherwise. A blank slot or
an unmatched name (typo, bye-week leftover) comes back as
`found=False`/`locked=None` rather than raising -- checking a half-built
lineup mid-week is a normal thing to do, not an error. A matched player
with no parseable `GameStart` also comes back `locked=None` (unknown, not
assumed either way).

**Swap suggestions** (`late_swap_search.py`, text by `late_swap_report.py`): the open slots of a lineup are
those whose player is found and not yet kicked off, plus any empty slot or name EdgeRaw cannot find; every other
slot is locked and never moves (a player whose kickoff cannot be read counts as locked). The pool of players who
can come in is: kickoff parseable and in the future, `Avail` not `OUT`/`IR` (`Q` stays, shown beside the name), and
in Sam's Player Pool -- or, with `--all-players`, also in the rosterable pool (`derived._rosterable_pool_mask`,
the top 32 QB / 64 RB / 96 WR / 32 TE / 32 DST by ProjPts). The ranking metric is `ProjPts` (`--metric AggPts`);
never Leverage.

Constraints, applied to the whole lineup: total salary <= `lineups.salary_cap` counting the locked players;
QB/RB/RB/WR/WR/WR/TE/FLEX/DST with FLEX taking an RB, WR or TE; no player twice; no DST whose opponent is your
QB's team (same as the `DST/QB` guardrail); at most one RB per game, a FLEX RB included (same as `RB/GAME`). A
pair of players who are both already in the lineup and untouched is not re-judged (that is the `Issues` column's
job).

Three searches, each showing only improvements: **(a) best full re-fill** -- the best combination for all open
slots at once (exact branch-and-bound; every branch is cut with a Lagrangian bound on the salary cap, no solver
library; under 2 s at nine open slots over the full rosterable pool, pinned by a test); **(b) best 2-for-2** -- the
top 3 swaps that change exactly two open slots (two swaps that differ only in which of two interchangeable slots
a player takes count once); **(c) best 1-for-1** -- the top 3 per open slot. Each carries a correlation note when it
adds or breaks the QB stack (his non-DST teammates and his team's DST), the bring-back (non-DST players on his
opponent) or a DST/same-team pair (a DST on neither the QB's team nor his opponent, with its own team's players) --
the same groups the Lineups tints show.

## Betting ledger (`sheet_bankroll_view.py`, Round 5 item 7, 2026-09-28)

**Odds** (American odds from Odds %, a per-row Sheet formula, `column C`):
`p` is the Odds % cell itself: the column is a true percent column (Plan N, 2026-11-06), so typing `53.3%` stores
`0.533` and `0.7%` stores `0.007`. A value that is not a probability (blank aside: `53.3` typed with no `%`, `1`,
`0`, text) shows "type it as 46%" instead of odds, never a guess. (Before, `IF(x>1, x/100, x)` read a stored `0.7`
-- shown as "0.7%" by a literal-suffix format -- as 70% and gave -233 for a +14,186 bet; the one-time
`dfs bankroll fix-odds`, since removed, converted the old columns.)

- `p > 0.5` (favorite): `-ROUND(100 * p / (1 - p))`
- `p < 0.5` (underdog): `+ROUND(100 * (1 - p) / p)`
- `p = 0.5`: `+100`

Worked examples (matches `tests/test_sheet_bankroll_view.py`): 53.3% ->
-114, 50% -> +100, 40% -> +150, 75% -> -300, 20% -> +400, 0.7% -> +14,186. Blank when
Odds % is blank. The weekly expected wins count a stored `p` only when it is in (0, 1) on a repaired column; a
closed week's unrepaired column keeps its old reading (`odds_cells_are_percent`).

**Net** (`column F`): `Won - Entered`, blank while `Won` is blank
(pending). A loss writes `Won = 0`.

**Win / loss / push classification** (row 14's Record, and
`sheet_bankroll_view.compute_weekly_betting_stats`' Python equivalent for
the Season tab): a settled bet (`Won` non-blank) is a **win** if
`Won > Entered`; a **push** if `Won = Entered` AND `Entered > 0` (a real
stake came back even); a **loss** otherwise -- `Won < Entered`, OR
`Won = Entered = 0` (Sam, 2026-09-28: "loss, but no money lost" -- a
$0-entered promo/free bet that pays out $0 has no real stake to "push"
back, so it's scored as not having won, not as a tie). `Entered = 0` can
never itself satisfy `Won < Entered` (no negative payout), which is why
this needs its own clause rather than falling out by exclusion.

**Weekly Betting summary** (row 14) is built to the EXACT shape and
formula pattern rows 12/13 (Weekly Cash %/GPP %) already use, not a
separately-invented one (Sam, 2026-09-28: "I want to see the same
metrics... don't reinvent the wheel"):

- **%** (`B14 = D14/B7`): Betting Cost's share of `B7` (Weekly Cost) --
  same pattern as `B12 = D12/B7`.
- **Cost** (`D14`): `SUM` of settled bets' `Entered`, same `SUMPRODUCT`
  guard `entered_formula` always used.
- **Winnings** (`F14`): plain `SUM` of the ledger's `Won` column --
  blank (pending) cells are skipped by `SUM` itself, no guard needed,
  same as Cash/GPP's own `F12 = SUM(D17:D59)`-shaped Winnings cell.
- **Net** (`H14 = F14 - D14`): Winnings minus Cost, same pattern as
  `H12 = F12 - D12` -- not a `SUM` of the ledger's own `Net` column
  (mathematically equal, but this matches Cash/GPP's own formula shape
  exactly rather than an equivalent-but-different one).
- **Record** (`I14`/`J14`, `W-L-P`): the one field Cash/GPP don't have,
  placed immediately after the four that match. ROI and expected-vs-
  actual wins were dropped from this row entirely -- Sam: "Dont need roi
  and expected" (both still exist on the Season tab's year-to-date
  block, where they're meaningful across a whole season rather than one
  week).

**Wired into the existing Weekly Cost and Weekly Net rollups, not a
separate bankroll**: `B7` (Weekly Cost, the `%` denominator every row's
`%` cell divides by) was widened from `SUM(D12:D13)` to `SUM(D12:D14)` --
without this, `B14`'s own `%` is `#DIV/0!` on any week with no Cash/GPP
activity yet, and Cash/GPP's `%` readings would keep excluding a real
category of spend. `B9` (Weekly Net) was separately widened from
`SUM(H12:H13)` to `SUM(H12:H14)`. `B2` (Ending Bankroll = `B1 + B9`)
picks up Betting automatically with no change of its own. The separate
DK/PP/UD "parallel bankroll" carryover (`week.BANKROLL_CARRYOVER_CELLS`)
is untouched -- Betting is the same DK wallet as Cash/GPP, not a fourth
account.

## Season tab (Round 5, item 7d, 2026-09-28)

**Total Net** (`E`, per week): `=B+C+D+R` (Cash + GPP + Betting + Other
sports Net; `R` since Plan D item 2, 2026-11, when non-NFL contests left the
GPP column). Blank inputs act as 0 in Sheets' own `+`, so a week with no
bets yet still totals correctly from just Cash/GPP.

**Cumulative columns** (`N`-`Q`, chart source only): each a running
`SUM($col$2:col{row})` -- e.g. `N5 = SUM($B$2:B5)`. `Cum. Total` is the
running sum of `Total Net` (`=SUM($E$2:E{row})`, since Plan D item 2) so it
includes other sports, which have no cumulative column of their own; before,
it was `=N+O+P`.

**Year-to-date ROI** (`D23:D26`): `Net / Risked` for that bucket, over
the full season range (`SUM(B2:B19)/SUM(G2:G19)` for Cash, etc.) --
blank before any risked amount exists (`=IF(C23="","",IFERROR(B23/C23,""))`) --
see "Empty weeks read blank" below.

**Betting's YTD record/expected-vs-actual** (`E25`/`F25`): `SUM` of the
weekly `Wins`/`Losses`/`Pushes`/`Exp. Wins` columns (`J`-`M`) -- these are
NUMBERS, unlike the Bankroll tab's own weekly summary row (which only
ever holds the formatted TEXT `"1-1-1"`/`"1.5 vs 1"` and can't be summed
across weeks). `sheet_bankroll_view.compute_weekly_betting_stats` is what
turns the closing week's raw ledger rows into those numbers at `dfs week
close` time -- a pure-Python re-derivation of the same arithmetic
`record_formula`/`expected_vs_actual_formula` compute on the sheet,
verified against the same real 4-bet example (win/loss/push/pending) used
to verify those formulas live.

**A closed week's row is re-read from its own Bankroll** (Plan D item 2): the row
`dfs week close` writes is a snapshot, and hand edits to that week's ledger afterwards
(a promo fee zeroed, a win corrected, bets settled) used to leave Season behind the
Bankroll tab (Week 8: $16.33). `dfs week new` and the next `dfs week close` re-read the
previous week's Bankroll (`season.read_week_close`) and rewrite its row, printing what
moved (`season.season_row_changes`). `dfs week close --money-only` does only that, in seconds, for the live
sheet's week (once it is closed) and the week before it. The close's last step and `dfs doctor` compare the two
tabs and say so when they differ (`season_check.differences`: more than half a cent, by cell).

**Sam's hand edits to Season win** (Dec batch, item 2; `season_edits.py`). Every Season cell the tool writes is
recorded (`data/contests/season_written.json`, by season and row label, each value it has written there on any
sheet). A later write leaves a cell alone when it holds anything else (not blank, not 0, not a value the tool
wrote): "Season 11 Betting Net: yours 40.00, the Bankroll says 39.30 (kept yours)". A cell the tool has no
record of writing (its row written before the record existed) is kept too, never overwritten (Sam, Dec 1):
"Season 8 GPP Net: yours -48.00, the Bankroll says -53.50 (kept: no record the tool wrote it; clear the cell to
take the Bankroll's)". The close prints the whole keep-list; Sam clears a stale tool value himself, and the next
re-read fills the blank cell. `dfs bankroll carry` re-reads the slate it
carried from onto this sheet's Season tab (Week 12 main's `"12 Thu"` row), the same way.

**The reconcile, Weeks 1-12 (Nov 29).** The Season tab and the contest log agree on Cash every week. GPP differs on
one week: Week 8, Season -$48.00 on $101.00 against the log's -$53.50 on $104.00 (Sam zeroed a $3 promo fee and
corrected a $10 win to $12.50 on his Bankroll tab: his numbers win). What looked like disagreements were timing:
Week 11's own STAKES block said cash -24.6% because it was built at `week new` from the log through Week 10 and
nothing rebuilt it at the close (the close now does), beside a Season tab at -10.6%; Week 11's Season row said
$383.40 because the close took it before Sam settled and added bets on Week 11's Bankroll (betting 27.58 ->
39.30, GPP 83.00 -> 82.00: $394.12), which the next `week new` re-read; Week 10's $1.80 betting gap was the same
(the close's -11.22, the Bankroll's -9.42 after his edit), fixed by that re-read.

## Contest plan and effective rake (`contest_plan.py`, `dfs contests plan`; Plan D item 3)

Each paid NFL entry in the contest log falls under one plan line (`plan_bucket`): **Showdown**;
**Big N-max GPP** (N-max GPP with `big_field_entrants`, 2,000, or more entrants); **Cash + small SE
GPP** (Double Up, 50/50, H2H, and SE GPP under `small_field_entrants`, 1,000); **Outside the plan**
(everything else). Caps: `showdown_max` ($5), `big_nmax_max` ($10), the rest of the Bankroll tab's
Weekly Budget for the preferred line, $0 outside it, and the week's total at most the budget.
`week close` prints `spent $X vs plan $Y (format $A, ...)`: facts only. Since blueprint Phase B nothing
calls a line "over" and the caps are no longer shown on the Week page (the `[contest_plan]` keys stay,
so no config breaks).

## The ledger (`ledger.py`; blueprint Phase B)

**Formats**: the thirteen ground-truth buckets, checked in this order (`bucket_of`, ported line for line
from the ground-truth pack's `gt_common.bucket`): Discord (a `Private` format, or "discord" in the
contest name, paid or free), Free (fee $0), Showdown, any other non-Classic game type ("Other game
types"), then the log's own format: H2H, Double-up, 50/50, SE GPP, Multiplier, and an N-max GPP by the
"[N Entry Max]" in its name (under 20: "3-max/5-max"; 20 and up; no max in the name); anything else is
"Other Classic GPP". **Groups**: Cash (H2H, Double-up, 50/50), Small GPP (SE GPP), Fun (Showdown,
3-max/5-max, 20-max and up, N-max with no max in the name, Discord with a fee), Free (Free, Discord at
$0), Other (Multiplier, Other Classic GPP, Other game types; one grey line on the page).

Per format, over the five seasons shown (this one and the four before) and this season: n, fees,
net = winnings (cash + tickets) - fee, **ROI = net / fees**, the cash rate (winnings > 0), and the
**ROI's standard error** by resampling whole season-weeks (`cluster_se`: 2,000 draws with
`numpy.random.default_rng(0)`, ROI of each draw = summed net / summed fees, the population SD times 100;
entries in one week share a lineup, so they are not independent; none under two weeks). The page draws
ROI +/- 2 SE on a fixed -120..+120 scale. **Rake** = the median of `1 - prize pool / (entries x fee)`
over the format's paid entries.

**H2H**: a regular is an opponent met 5+ times in the seasons shown; a win pays more than the fee, a
tie pays something up to the fee, else a loss. Games with no opponent in the contest name are counted
apart. Counts only: the payload holds no name.

**Plan and entered, by group**: Cash and Small GPP = the Bankroll tab's Weekly Budget, split by its STAKES block
("The week's planned dollars" below); Fun = `[ledger] fun_per_week` (unset: "no number set"). Entered = fee x
entries of each contest in `data/entered` (lineups and the entries with no lineup yet), plus
`skipped_fees` (a Showdown or another slate's entries the file held). At lock the ledger covers the log
through the week before; at the close, through the closed week.

**Effective rake** per contest: `1 - prize_pool / (entrants x fee)` (negative when a contest
overlaid); the table shows its median over the distinct contests played, by format and, for Classic
GPPs, by field size (up to 200, 201-1,000, 1,001-5,000, 5,001+), beside the ROI of those entries.

**H2H opponents to avoid** (`h2h_avoid`, from `data/contests/h2h_opponents.csv`): winless at 0-3 or
worse, or under 30% wins over 5 or more games.

## Cash post-mortem (`cash_postmortem.py`, `dfs week close`; Plan D item 8)

Over every lineup in the week's Double Up standings (`contest_retro.load_real_contests`), a lineup
**cashed** when its points are at least its contest's cash line. For each player in at least 8% of
those lineups: `in cashers` = share of cashing lineups holding him, `in non-cashers` likewise, and the
**gap** is the difference; the 10 biggest gaps are listed. Tags: **in N cash builds** (the week's
distinct cash builds, every round of `data/suggest_state/<week>.json`), **pool only** (in the saved
pool before the lock, `pool_store.pool_at`, as Cash or GPP), **missed entirely**; with no build record
the tag says so. Ranks are within position on the last pre-lock EdgeRaw (CalPts, and Value =
CalPts / Salary x 1000); `CashOwn` predicted against actual double-up ownership (his share of the
lineups). Each distinct cash build is scored with the players' real DK points from the standings
against the lowest double-up cash line. The entered cash lineup (`data/entered/`, else the standings'
`srwildman` rows) is compared to the build sharing most players: who is out, who is in, and the points
that cost. Rows go to `data/contests/cash_postmortem.csv` (one per listed player; a rerun replaces the
week).

**Cash chalk check** (`dfs lineups suggest`): every player with `CashOwn` of 30% or more and how many of
the round's cash builds hold him. Display only.

## Stake sizing (`stakes.py`, the Bankroll tab's STAKES block)

Arithmetic on Sam's own contest log and his own `[stakes]` rules; nothing here predicts anything and nothing is advice.

**One source of truth** (Dec batch, item 2): the money is the Season tab's. The table's THIS SEASON Cash, GPP and All
formats rows take Net and Risked from the Season tab's played rows (found by header; ROI = Net / Risked); entries,
cash rate and weekly SD, and every format row, stay the contest log's. Every played Season row whose Cash or GPP net
or risked differs from the log's by a cent is listed under the table (the Season tab is kept), and the log's
labels with paid entries and no played Season row ("12 Thu" before its row is filled) are named. With no Season tab
the block is the log alone, as before.

**Spend against the limits** (Dec batch, item 3; `stakes.spend_lines`): the week's spend (the Weekly Cost cell) and
its largest entry, each against `max_pct_bankroll_per_week` / `max_entry_fee_pct` of the Starting Bankroll when the
rule is set, else against the proposal's value labelled "proposed, not set". Information only: a rule a week
breaks is a plain note (never a red WARNING row), and nothing is capped.

**His numbers**, per format and for the Cash and GPP totals (Cash = `series.CASH_FORMATS`: H2H, 50/50, Double Up), over
the current season and over every season in `data/contests/contest_log.csv`: `ROI = (winnings - fees) / fees` (blank when
no fee was paid), `cash rate` = the share of entries that finished in a paid place (`sheet_contests._cashed`), `weekly SD` =
the sample standard deviation (n-1) of the weekly net, one number per `(season, week)` with an entry in that group, blank
under 2 weeks. An entry with no NFL week (playoffs, off-season) counts in ROI and cash rate but not in a week.

**The plan.** `week_cap = max_pct_bankroll_per_week% x Starting Bankroll` (B1), `spend = min(Weekly Budget (B6), week_cap)`,
`entry_cap = max_entry_fee_pct% x Starting Bankroll`. A rule that is unset is off. Warnings: budget above the weekly cap;
this week's ledgers already above `spend` or above `entry_cap`; a `split` that funds a bucket the default would leave out.

**The default split** between Cash and GPP (the two bankrolls the tab keeps):

    eligible   entries > 0 and all-seasons ROI >= ROI_FLOOR (0%)       (below the floor, or no history: $0)
    w_b        = min(1, entries_b / 100)                                (SHRINK_ENTRIES)
    roi_share  = roi_b / sum(roi_eligible)                              (an even share when that sum is 0)
    raw_b      = w_b * roi_share_b + (1 - w_b) / k                      (k = eligible buckets)
    share_b    = raw_b / sum(raw)                                       (renormalised: the weights differ)

so a bucket under 100 entries is pulled toward an even split by how far it is from 100, and at 100+ it is split purely by
ROI. **"Floor" is a 0% ROI over every season in the log** (the most conservative reading of "never a format with negative
5-season ROI above its floor": the allocation above the floor is nothing). Sam's own `[stakes] split` overrides the lot.

**The proposal** (`dfs bankroll stakes --propose`, read-only), for the two rules he has not set: `k = weekly SD of net /
average weekly entry fees` over every week with fees paid; a bad week is `BAD_WEEK_Z = 2` standard deviations, costing
`2k` of the spend; allowing that at most `BAD_WEEK_LOSS_PCT = 10`% of the bankroll gives `max_pct_bankroll_per_week =
10 / (2k)` (capped at 100, rounded DOWN to 0.5); `max_entry_fee_pct = that / MIN_ENTRIES_PER_WEEK (5)` (rounded DOWN to 0.1).
The 2, the 10% and the 5 are the proposal's own assumptions, not findings. Needs 8 weeks of entries.

## The Week page's cash core (`week_plays.cash_core`; Plan N item 11)

Per position, among the healthy players whose `CalPts` is in the top half of the position (at least the median), the
best `Floor / (Salary / 1000)` (`floor_per_k`) first, at most `CASH_CORE_CAP` of them: **4 QB, 4 TE, 4 DST, 8 RB, 8 WR**
(Sam, 2026-11-05). Every player at **30%+ `CashOwn`** joins as well, beyond the caps, tagged **Chalk core** and shown
once (always shown, never behind Show more). The header tooltip is `CASH_CORE_RULE`.

The **chalk check** (Cash section) lists everyone at 30%+ `CashOwn` (`CHALK_CHECK_HEADER`, with the count) and how
many of the last round's cash builds hold each, then the next `CLOSE_COUNT = 3` under the line, tagged "close".

The **consensus lineup** (`consensus.py`) is shown in DK's roster order (`dk_order`: QB, RB, RB, WR, WR, WR, TE, FLEX,
DST; the FLEX holds the extra RB / WR / TE with the latest kickoff, `flex_order`'s rule).

## Bankroll health (`bankroll_health.py`, Week page; Plan K item 1)

Read from the sheet by header and label, never by position: the Season tab's `Week`, `Cash Net`, `GPP Net`, `Betting Net`,
`Other Net`, `Ending Bankroll` and the four `... Risked` columns; the Bankroll tab's `Starting Bankroll`, `Weekly Budget`,
`Weekly Cost`, `% Budget Remaining` (the value in the cell to the right of each label, looked for in `A1:L20`).

- **The curve**: per week, `NFL DFS = Cash Net + GPP Net`, `Betting`, `Other sports`, `Total = their sum`, each cumulative
  from Week 1. A week with no net and no Ending Bankroll is left out.
- **Spend share**: `(Cash + GPP + Betting + Other Risked) / the previous week's Ending Bankroll` (blank for the first week).
- **Stake guide**: with `[stakes]` rules set ("your rules"), `week = max_pct_bankroll_per_week% x Starting Bankroll` and
  **over the guide** is one sentence when the Weekly Budget is above it (with the multiple when it is 2x or more).
  Without them (Sam, 2026-11-06) the guide is the **Weekly Budget** on the Bankroll tab itself, shown with
  `Weekly Budget / Starting Bankroll` as a percent; there is then no over sentence and `stakes.propose` is not used.
  `largest entry = max_entry_fee_pct% x Starting Bankroll` when that rule is set. The week splits into cash, GPPs and
  betting as the STAKES block does ("The week's planned dollars" below). No new rule.
- **Budget left this week**: `Weekly Budget - Weekly Cost`; the season's `% Budget Remaining` is shown beside it.

## Sunday inactives and pivots (`inactives.py`; Week page; Plan K item 2)

Lineups: `data/entered/<season>-wk<NN>.json` (`dfs entries record`), else the Lineups tab's built lineups. Flagged: `Avail` in
OUT / IR / D / Q from the last sync, game not started (`GameStart` read as Eastern wall time). A lineup's kind:
entered, cash when any of its contests is a double-up, 50/50 or H2H (even if it is also in a GPP), GPP when none is, else its
build's. On the Lineups tab, its mark; with no mark, cash only while no lineup is marked Cash (`lineup_state.kind_of`).

Pivots, all at once: fits the slot (his position; FLEX takes RB / WR / TE; the slot comes from DraftKings' order of the nine
names), `Salary <= his salary + (50,000 - the lineup's salary)` (only his salary when one of the nine is not on the slate),
clean `Avail`, game not started, not already in the lineup. Ranked by `CalPts` for both; a GPP
pivot shows his `GppOwn` beside it, the lower first on a tie. Three each.

## The line that pays (`late_swap_position.paid_standing`; Week page, Sunday's late games)

The median, over the live draws, of the lineup's score minus the line. Cash: the cash line. GPP: the score at the share its
contests pay (the median `Places_Paid / Contest_Entries` of the same series this season, else of his GPPs this season, else
22%), from a live export's places, else the top-1% line less the measured offset (47.7 points at 22%), marked "about".

## The week's planned dollars (`stakes.week_money`)

One source for every planned dollar figure on the Week page (the ledger, the contest plan, the entry plan, bankroll health):
the Bankroll tab's `Weekly Budget` (B6) and its STAKES block's split of it (`Cash amount`, `GPP amount`, `Betting amount`, read
by label at a sync, `bankroll_health.read_stakes`). If the block was built on another budget, its shares are applied to B6:
`cash = B6 x block cash / block budget`. Before a sync has read the block, only B6 is shown. The tiers (A / B / C) say what to
look for in the lobby and add up what was spent; they carry no planned dollars.

## The GPP section (`week_gpp.py`; Week page; expert review, item 3)

**Your GPP lineups**: the recorded entries once there are any (`data/entered/`), else the Lineups tab. CalPts = the nine's
CalPts, whole points, with the gap to his best. Under 5% = players whose `GppOwn` is under 0.05. Also in cash = players shared
with his first cash lineup.

**What each contest has paid you**: the ledger's rows (`ledger.py`), his own paid entries over the seasons shown: ROI = net /
fees, SE by resampling whole season-weeks, this season's net in dollars. The words: within 2 SE of zero "too close to call",
else "losing" or "winning". Information only: nothing is reordered or hidden. The page `dfs week serve` opens says it in more
steps (`season.js`, `contestsTab`): fewer than 5 weeks or 30 entries "too few to say"; within 2 SE of zero "could be luck"; past it
"winning" or "losing, probably not just luck"; a loss past 3 SE "losing, more than bad luck".

**The stacking line**: over the standings saved for his 2026 GPPs (52 contests, 165,000 lineups, Weeks 2, 4-9 and 11-13), the
share of lineups in their contest's top 10%: 12.0% of those with the quarterback and two or more of his WR / TE, 9.1% of the
rest. By week +2.8 points (SE 0.8), ahead in 8 of 10 weeks. One of about 30 splits looked at, so it reads "leans, not proven".
Measured 2026-12-10; the constants are `week_gpp.STACK_*`.

## The Lock state's change list (`lock_state.py`; Week page, Sunday view; blueprint Phase C2)

**Clock** (`state`): `lock` from 13 hours before the main slate's first kickoff (`GameStart`) until 3.5 hours after its last; `close`
after that or on a closed week; `build` otherwise. **Baseline** (`baseline`): the newest saved suggest round (`data/suggest_state`) that one of the
lineups matches 8+ of 9 players in (a tie goes to the newer round); none matched, the newest round; no round, Saturday 9 pm ET. Rounds
saved after now are ignored. **Lineups**: before lock the Lineups tab (the served page reads it live; else the last read the sync
saved); after lock the recorded entries once they exist and were recorded before now, else the Lineups tab.

**Netting** (`net_changes`): every `changes.csv` row after the baseline, per player and field, first `before` to last `after`; a field
that ends where it began drops. Fields: `status`, `calpts`, `cash_own`, `gpp_own`. A row needs a net move of 1.0 CalPts or 5 points of
ownership, or a status change; a status change for a player projected under 5 (before and now) or to / from IR is counted, not shown.
**Sticky**: a player in a lineup, the Default or the pool whose current `Avail` is OUT / IR / D / Q is a row whatever the time.

**Teammates**: a status row lists up to three teammates whose net move since the baseline is 0.8+ CalPts or 8+ points of ownership
(by size); it touches their lineups too, and they get no row of their own. **Swap** (`best_swap`): only on the lineups a move went
against (worse status: all that hold him; a drop of 0.5+ CalPts: all; ownership up 5+ points: the GPP ones), the inactives check's
pivots for his slot and budget (CalPts for cash; CalPts then the lower GppOwn for GPP), the first that beats his current CalPts (0 when OUT / IR) by 0.5+;
searched past the check's top three (they are often punts below him). When only his ownership rose, the pivot must also be owned less than he now is. For a status row whose player is in no lineup, the best such swap on a teammate; a teammate's swap shows once, on the first row in the order below (on a tie, the worse status first). **Stake** = the swap's CalPts gain, else the absolute
CalPts move. **Order**: rows with a swap first ("act"), then the rest ("no action needed"); each: in a lineup before pool only, stake,
newest first.

**Checklist** (`checklist`): no OUT / IR / D in a lineup (Q is the change list's job); each lineup's latest-kickoff RB / WR / TE in FLEX
when a swap keeps it legal (`flex_order.plan_flex`); every recorded contest has a lineup (unknown, `?`, before entries exist); every
lineup at or under $50,000 and leaving less than $1,500 (`SALARY_SLACK`). None blocks anything.

## The Close view (`close_view.py`, `scorecard.scorecards`, `edge_at_lock.py`; Week page, Tuesday view; blueprint Phase D)

**Edge at lock** (`data/contests/edge_at_lock.csv`, rebuilt per week by `dfs week review`). The projections at lock are DraftKings'
main slate (`contests.week_frames.week_frame`) joined by normalised name to the last EdgeRaw snapshot before the Sunday 1 pm ET lock
(`sim.retro.edge_snapshot_before`; CalPts from `with_calpts` where the snapshot had none). The **consensus** is the plain mean of
`ProjPts` (TFFB), `SleeperPts`, `FantasyProsPts` and `EspnPts`, skipping blanks; a source the snapshot lacks is filled from the
scored rows stamped at or before the lock; props are not in it. `n_src` is the fewest sources any of his nine had; a player the frame
lacks counts 0 and sets it to 0. A snapshot older than the previous week's lock is not this week's: the week is skipped. Per contest
with standings, for each distinct lineup of his: `proj_consensus` (his nine summed), `field_mean_consensus` (every lineup of the
field, computed in full), `edge = proj_consensus - field_mean_consensus`, `pct_in_field` = the share of the field with a lower sum,
`cut_proj` = the field's sum at the paid share's quantile, `modal_share`, `copies_exact` (others with his nine),
`within_2_swaps` (share sharing 7+ of his nine), and `realized`, `line`, `margin = realized - line`. The tile (`summary`) is over
cash formats only (`field_review.CASH_FORMATS`): the mean edge, percentile and realized margin (`realized - field_mean_pts`)
this week, and the mean of the weekly means. The projected edge is a tripwire, not proof it pays (R4): the scorecard's status
comes from the realized margin.

**The week line** (`close_view.cash_line`, `week_line`): his Double Up rows of `data/contests/decisions.csv` for the week: points
(min-max), the cash lines (min-max), how many cashed (`points >= line`), the share of the field beaten = the median over them of
`1 - pct`, the copies (min-max). The net and its groups are `ledger.load` over the contest log (the history export). "N of M
double-ups with standings" when the log has more Double Up rows than standings.

**What decided it** (`close_view.decided`): the cash post-mortem's five biggest casher / non-casher gaps. `you had him` = in a cash
lineup he entered (`cash_postmortem`'s entered lineups); `a choice` = in a cash build or the pool and not entered (`IN_BUILDS`,
`POOL_ONLY`); `variance` = neither.

**You against the build** (`close_view.vs_default`): `data/contests/scorecard.csv` (`scorecard.override`), this week's row and the
sum over the season's: lineups, overrides, the points gained and lost; net = gain + loss. Under 12 weeks a chip says it is too few to
call.

**The four scorecards** (`scorecard.scorecards`), each `{model, week, season, baseline, weeks, status}`. The weekly gain is the
baseline's error minus ours (positive: ours better), weeks as the unit; with `m` its mean and `se` its standard error,
**Proven** when `m > 2 se`, **New** under 3 weeks, else **Not proven**.

| Card | Ours | Baseline | Per week |
|---|---|---|---|
| Projection | CalPts MAE | TFFB MAE (`numbers.projection_by_week`) | TFFB MAE - CalPts MAE |
| Ownership | our ownership MAE (`field_own.score_weeks`) | GPP: TFFB's Own%; cash: the double-up curve | baseline MAE - ours, per format; the status is the weaker format's |
| Calibration | the mean Cash % shown | the share cashed (`data/contests/cash_shown.csv`) | not by week: gap = shown - cashed, `se = sqrt(c (1 - c) / n)` |
| Edge at lock | his cash lineups' actual points | the double-up field's mean actual points | the week's mean realized margin, `realized - field_mean_pts` |

Edge at lock's status comes from the **realized** margin (Sam, 2026-11-17); the projected edge on the consensus and its
percentile are the card's text ("on paper: +5.8 pts, 85th percentile").

**His GPP lineups on CalPts** (`edge_at_lock.gpp_lineups`, the Close view's "Your GPP lineups against their fields"; Sam,
2026-12-30). The same file's last columns: `field_p25_calpts` / `field_p50_calpts` / `field_p75_calpts` (the quartiles of every
field lineup's CalPts sum at lock), `pct_calpts` (the share of the field with a lower sum), `finish` (the share with fewer actual
points), `qb` and `nine` (the nine normalised names, sorted). Rows of one nine in one week are averaged into one lineup; formats
`SE GPP` and `N-max GPP` with a fee over $1 only (`FUN_FEE`). **Started below the middle** = its CalPts under the mean of its
contests' `field_p50_calpts`. Cashed = the share of its contests with `margin >= 0`. A row saved before these columns existed is
left out until `dfs week review --week N --only edge_at_lock` is run for its week.

**The field before lock** (`field_shape.py`, the Week page's "Your lineups against the field"). With `own` = `GppOwn` for a GPP
lineup, `CashOwn` for a cash one, scaled by `9 / sum(own)`: middle points = `sum(own_i x CalPts_i) + shift`; ownership added up =
`sum(own_i x own_i) + shift`; players under 5% = `sum(own_i where own_i < 0.05) + shift`. The shifts (bottom quarter / middle / top
quarter), each week one vote, Weeks 7-9 and 11-14 of 2026, 28 GPPs (21,048 lineups) and 35 double-ups (91,243):

| Field | Points | Ownership added up | Under 5% |
|---|---|---|---|
| GPP | -3.1 / +1.5 / +5.8 | -43% / -6% / +32% | -0.9 / +0.1 / +1.3 |
| Double-up | -4.2 / +0.9 / +3.8 | -51% / +34% / +83% | -0.9 / -0.2 / +1.1 |

Leaving one week out, the middle misses by 1.2 points on average for a GPP (3.4 at worst) and 2.5 for a double-up (5.2 at worst).
Those are at lock. The same forecast from the week's earlier syncs: 2.6 / 3.1 points off 6 to 48 hours before the first kickoff, and 5
to 8 points too low before that (early ownership is too flat). So until 48 hours before it (`field_shape.SETTLED`), or until ownership
is out (`derived.OWNERSHIP_PUBLISHED_SUM_THRESHOLD`), the middle is the Default's CalPts now minus 12 (GPP) or 4.5
(double-up), its mean gap at lock over the same weeks, and the card calls it a rough guess. Measured on main slates only.

What a projected point has been worth: over the standings of his 2026 GPPs above $1 (Weeks 2, 4-9 and 11-14; 43 contests, about
36,000 lineups), the slope of actual on projected points within one contest, quarterback and stack is +0.80 (SE 0.23 by week, above
zero in 10 of 11 weeks); cashing +0.7 points of rate (SE 0.3), top 10% +0.5 (SE 0.24). It is what past lineups did, not a proof
that a swap pays: the best one or two swaps to his own 23 lineups projected lowest gained 1.6 actual points (SE 2.2).

**The bar is 3 standard errors** (`scorecard.BAR_SE`; expert review item 18; it was 2): Proven is a mean gain past 3 SE, and the
signals' FADE↓ dropped to Not proven with it (-2.21 points a play, 2.8 SE). It sets labels and scorecards only: no model is
switched on or off by it and no shown number moves.

Calibration's status: **Overstated** when `gap > 3 se`; when `|gap| <= 3 se`, **Proven** only once the builds are
enough to see a 5-point gap (`n >= c (1 - c) (3 / 0.05)^2`, `scorecard.detect_n`: about 900 at a 50% cash rate), else
**Within noise (n=30)**, which means it cannot tell yet (December batch A: "Proven" on 30 builds meant that); New
under 3 weeks; else Not proven.

**Three labels** (`proof.label`, the one source for the page and the sheet; expert review item 8): **Proven**, **Not proven**, or
no label on a fact. Every older word (Shadow, Untested, New, Within noise, Overstated) shows as Not proven, and its hover
says which (`scorecard.STATUS_WHY`).

**The tiles**: edge at lock, labelled "on paper" (the projected edge above: an early warning, never the proof; the
scorecard's status is the realized margin); avoidable errors = blank entries (`data/entered/*.json` `blank`), this week and the season's
recorded weeks; the calibration gap; the cash percentile by week (the median share of the double-up field beaten).

**The one thing** (`close_view.one_thing`), the first of blueprint 13.3's triggers that fires, else "Nothing": CalPts behind TFFB 4
weeks running; our cash or GPP ownership behind its baseline 4 weeks running; edge at lock ON PAPER (the projected edge, said as such) at or under 0 in 3 of the last 4 weeks;
the cash word too high (the calibration gap over 10 points AND its own scorecard Overstated, so a gap within noise changes
nothing; it quotes no percentage, because the cash chance is no longer shown); the Fun group's fees over `[ledger] fun_per_week` 3 weeks running. Information only. A
close saved before this (Week 13's "The cash chance shown runs 15 points above...") reads through `one_thing_text`: Nothing,
unless its saved scorecard says Overstated.

**Tuesday's lines** (`close_view.kinds`, `cash_text`, `gpp_text`): cash and GPP apart, from the process scorecard's `overrides`
for the closed week. Cash: his points against the build they came from, called the Default when its nine are the week's
Default cash lineup; "on paper" is his CalPts at lock (`data/contests/edge_at_lock.csv`) against the Default's projection.
Week 13: "you 101.3, Default 108.7; on paper 133.7 against 138.7". GPP: the lineups, the best score, and the points his
changes won or lost in all against the nearest saved builds; a cash lineup (or the cash build itself) also entered in a GPP is
left out, told by its score.

## Consensus lineup and expected copies (`consensus.py`, `sim/dup_calibration.py`; Plan K item 3)

**The field's lineup** is the legal DraftKings lineup (QB, 2 RB, 3 WR, TE, FLEX, DST, salary <= 50,000) maximising the sum of
`CashOwn` (double-ups) or `GppOwn` (GPPs), solved exactly by `field_gen.chalk_lineups(objective="sum")`; OUT / IR / Doubtful
players are left out. On Weeks 5-8 the max-sum and max-product lineups were the same in all 38 of Sam's contests.

**Copies** `E = scale x entries x product ^ exponent`, `product` = the nine ownership shares multiplied, one `(scale,
exponent)` per format fitted by Poisson maximum likelihood (`dups.fit_dup_model`) on every entry of Sam's saved paid Classic
standings (observed copies = other entries with the same nine). Held out by week: each week is scored on a fit without it,
with `CashOwn` / `GppOwn` also refitted without it (`field_own`). Reported: `log error = sqrt(mean((log(1+obs) -
log(1+pred))^2))` weighted by entries, shown as a factor `e^error`; the most-duplicated lineup per contest and Sam's own
entries, observed against predicted. Weeks 4-8 (first fit): double-ups `6.38 x entries x product^0.508`, factor 7.7, Sam's
own cash entries off by about 3x to 280x in single weeks (the herd lineup is not smooth in ownership: a rough guide only); GPPs
`0.38 x entries x product^0.522`, factor 1.5. Contest size: the series' median field in the contest log, else his typical
paid double-up / GPP field this season. Cash is never flagged; a GPP lineup at `GPP_COPIES_FLAG` (5) or more is.

## Entry plan checks (`entry_plan.py`; Plan K item 4)

From the entered record: (1) a GPP build in a cash contest (`series.CASH_FORMATS`) is named; a cash build in a GPP is a plain
note, never a problem; a lineup of his own is not judged; (2) entries per contest (with the ones the file held empty) against `contest_tiers.entry_max_from_name`, an SE
GPP or H2H counting as 1; (3) fees by tier (`contest_tiers.classify_entered`) , shown and not judged;
(4) entries with no lineup. Hint: `entries.suggest_pick` on the latest Suggested round (Cash %
for cash formats, Top 1% for GPPs), Not proven.

## Practice trends (`practice.py`; Plan K item 5)

From our own snapshots of nflverse's injury report (`data/raw/nflverse_injuries/<UTC stamp>.csv`, one per sync) whose
Eastern date falls in the week (its Tuesday to the following Monday) and whose rows are that season-week: per player
(name normalised + team), the last status seen each Eastern day (DNP / Limited / Full), collapsed to the changes, e.g.
`DNP Wed · Limited Thu`. Direction up / down / flat compares the first and last. A Wed / Thu / Fri up to today with no sync
is named, because a change that day shows on the next sync's day.

## What won last week (`field_review.py`; Week page; Plan K item 6)

From the closed week's saved standings (Classic double-ups, 50/50s, multipliers and GPPs with a contest-log row,
`sim.contest_retro.load_real_contests`) and each contest's `contests.field` features, grouped by the log's Format.
**Winner** = the highest score of the type's largest contest (most entries); **last paid place** = the lineup at
place `Places_Paid` of that contest (scores sorted high to low). Each with its **own sum** (the nine players'
`%Drafted` in that contest as fractions, added up; a player the table does not list adds nothing and `own_known`
says how many it had), **salary left** (`$50,000 - the nine salaries`) and **shape** (`TEAM QB + 1` / `+ 2+ WR/TE`,
`, bring-back` when any player is from the QB's opponent; `no QB stack`). **Field tendencies** pool every lineup of
every contest of the type: QB stack = `field.py`'s `stack1` (the QB and one or more of his WR / TE), QB + 2 =
`stack2`, bring-back = `bringback`, salary left = mean `unspent`, RB in FLEX = share with a RB in the FLEX slot,
top stacks = the QB teams of the stacked lineups as a share of the resolved ones. **You** = the same over the rows
whose entry name is `srwildman`.

## The process scorecard (`scorecard.py`; Last week and the close output; Plan K item 7)

- **Spend by tier**: the `tier_week` line `week close` saved (`contest_plan.check_week_tiers`); none without a
  Weekly Budget.
- **Chalk decisions**: every `cash: Name` item on the last round's Always use (Play) / Never use (Fade) lines in
  `data/suggest_state/<week>.json`. Kept = a Play's player is in one of his cash lineups, a Fade's in none.
- **Overrides**: his distinct lineups by kind (cash = double-up, 50/50, multiplier; else GPP) from his own rows in the
  standings, each against the saved build of the same kind (any round; first round seen labels a build) that
  shares the most players (the earlier one on a tie). `delta = sum(his nine actual DK points) - sum(the build's)`.
  Identical = no override. 8+ shared (`entered.MATCH_MIN`) = an edited build, fewer = his own lineup.
- **Season line**: over the weeks in `data/contests/scorecard.csv` with lineups, `+sum(positive deltas) /
  sum(negative deltas)`.

## Exposure against the field (`exposure.py`; Plan K item 8)

GPP only. Exposure = entries holding the player / GPP entries (each contest entry counts). Field = `GppOwn` before
the close (this week's recorded entries) or, after it, the actual `%Drafted` averaged over the GPPs he entered
weighted by their entries. Gap = exposure - field; **overweight** at +15 points or more, **underweight** at -15 or
less (a player the field owns at 15%+ that he has none of is included at 0%).

## How good are our numbers (`numbers.py`; Plan K item 9)

- **CalPts vs TFFB**: `calibration.backtest_by_week` (CalPts refit on earlier weeks only), MAE over the scored
  players of each week, "All" positions.
- **Cash % shown vs cashed**: each distinct cash build of a closed week (`cash_postmortem.cash_builds_of`), its
  shown Cash % (`p_cash`) and whether the sum of its nine actual scores reached that week's lowest double-up cash
  line (`cash_postmortem.postmortem`); `data/contests/cash_shown.csv`. Shown = mean `p_cash`, cashed = share. The
  page flags a gap of 10 points or more that is also past 3 SE.
- **Signals**: `results/signal_table_<season>.csv` without the `Unflagged` baselines or signals that never fired;
  hit = `HitCal` (else `HitProj`); label Not proven for every one (none is past 3 SE); thin = Model Check's `Thin`.

## Salary watch (`salary_watch.py`; Plan K item 10)

Change = this week's EdgeRaw `Salary` - last week's (the main-slate DraftKings file `contests.week_frames` picks for
last week), matched on normalised name and team. **Flag**: a drop of $300+ and a steady role: over his last three
games in the game log (`data/current/player_log.csv`), `Snap%` (else targets) each within 10% of their own mean. A drop without one is
listed apart ("moved", or "no game log" for a player with none, e.g. a DST).

## Opportunity per dollar (`opportunity.py`, 2026-10-21; shadow)

Sam's question: "targets per route run, weighted opportunities, targets per dollar ... help identify good plays for their price." Our research says a usage model does not beat TFFB as a projection and `USAGE↑` is weak, so this is the PRICE angle, not a projection: nothing feeds `CalPts` or a build. Everything is this season only, over the games a player PLAYED strictly before the slate week (a missed game is skipped, never a zero), with no prior-season blend (roles change between seasons); a player with no game yet is blank.

| Column | Definition | Applies to | Needs |
|---|---|---|---|
| `xFP Szn` | mean ffopportunity expected DK points per game (`xfp.py`) over the season so far | QB RB WR TE | 1 game |
| `xFP trend` | his last 3 games' mean xFP minus `xFP Szn`, both this season only (`xFP/G` is the last-3 figure alone and reaches back into last season early on, so it is not repeated) | QB RB WR TE | 4 games |
| `xFP Rec%` | sum of the season's receiving xFP (`rec_xfp`) / sum of its xFP: the share of his expected points that is receiving. Carries and targets are worth different points and xFP prices each; this says where they come from (about 60% = a pass-game back, 15% = a pure rusher) | RB WR TE | 1 game |
| `TPRR~`, `TPRR~ L3` | sum of targets / sum of estimated routes over the season / last 3 games; **a proxy**: routes of a game = his offensive snaps (nflverse snap counts, through the PFR-gsis crosswalk) x his team's dropback rate that game (quarterback dropbacks, sacks and scrambles included, over scrimmage pass and run plays, two-point tries out). Overstates routes for a back or tight end who stays in to block. A game with no snap row is skipped, not counted as zero routes | RB WR TE | `MIN_ROUTES` = 40 estimated routes |
| `xFP/$` | `xFP Szn` / (salary / 1000) | QB RB WR TE | `MIN_GAMES` = 3 |
| `Tgt/$` | targets per game / (salary / 1000) | RB WR TE | 3 games |
| `HVT/$` | high-value touches (targets + carries inside the opponent's 10, the `HVT/G` definition) per game / (salary / 1000) | RB | 3 games |
| `PriceGap` | within a position's rosterable pool (players with an `xFP/$`, at least 8), fit `xFP Szn` on salary in $1k with a straight line; the gap is the player's residual over the residual SD (ddof 2). +1.0 = one SD more expected scoring than a typical player at his price | QB RB WR TE | 3 games; 8 fitted players |
| `Snap% L5`, `Tgt L5`, `Car L5`, `DK L5` | mean over his last five games played of the game log (`sources.player_log.usage_log`, `data/current/player_log.csv`): offensive snap share, targets, carries, real DK points | QB RB WR TE (a QB's targets are blank) | 1 game |

`SleeperPts`, `FantasyProsPts` and `Kickoff` (ET text of `GameStart`) are the other per-player fields that used to live only on the Player card's hidden `PlayerCardRaw` (both removed in batch F9); they are EdgeRaw columns.

**Off Model Check and the Edge Finder (Dec batch, item 4: dead after 11 weeks).** The OPPORTUNITY PER DOLLAR section and the Edge Finder's PRICE GAP block are no longer shown; `dfs results update` still saves the table and EdgeRaw keeps the `OPP$` columns, folded. Also removed as dead: Model Check's "INJ+ questionable" and "Matchup top 8" signal rows (the Edge Finder no longer lists a questionable back's beneficiaries or grades the softest 8 matchups "Soft"), and its teammate-bump and RB1-spread shadow rows. Kept: FADE↓, Matchup bottom 4 (graded "Tough"), ValAdj.

**Scoring (Model Check, "OPPORTUNITY PER DOLLAR", until the Dec batch).** `results_signals.attach_opportunity` rebuilds every feature for each scored week from games before that week only (`tests/test_opportunity.py` rewrites the week's own and later games and asserts nothing moves); salary and position are the week's own snapshot's. Groups (thresholds fixed before any score was read): `PriceGap` at or above +1.0 (up) and at or below -1.0 (down); top third of the week's position (rosterable, at least 6 players) on `xFP/$` (QB RB WR TE), `TPRR~` and `Tgt/$` (RB WR TE), `HVT/$` and `xFP Rec%` (RB, the pass-game backs, added 2026-10-22); and the baseline "everyone with a PriceGap". Per group: `n`, mean actual minus ProjPts, minus CalPts, minus the salary-expected score (a straight line of actual points on salary per position, fit on EARLIER weeks only), the standard error of the CalPts mean, `Z = sign x mean / SE` (positive = the signal pointed the right way; player-games are treated as independent, so it reads generous), the hit rate against CalPts, the weeks it fired in and how many of them beat CalPts. Every row is out of sample by construction (no parameter is fitted to the scores). Ship bar for any promotion: beats CalPts by more than 2 SE on held-out weeks and in most weeks, and Sam says so.

## Field ownership (`field_own.py`, 2026-10-20; out of shadow in the Dec batch)

Three EdgeRaw columns, scored in Model Check every week. **Out of shadow** (Dec batch, item 7, Sam's yes), on the
walk-forward record against his own standings (Weeks 4-11, each week from a fit on the weeks before it):

| Format | Model | Weeks | MAE (share) | Chalk bias | Better than TFFB |
|---|---|---|---|---|---|
| GPP | TFFB `Own%` | 7 | 0.0342 | -0.047 | |
| GPP | `GppOwn` | 7 | 0.0345 | +0.013 | 4 of 7 weeks (MAE within 1 SE: a tie) |
| Cash | TFFB `Own%` | 6 | 0.0917 | -0.301 | |
| Cash | `CashOwn` | 6 | 0.0626 | -0.113 | 6 of 6 weeks |

A GPP pivot in the inactives check, the lock-state rows and late swap's pivots ranks by `CalPts` (the lower `GppOwn`
first on a tie) and shows `GppOwn`, in place of `Leverage`; before ownership publishes it ranks by `CalPts` alone and
says so. The `LEVERAGE` flag is demoted to the lowest priority (it never takes the singular `Flag` from another flag);
the `Leverage` column stays. The simulator's field and the builds still read TFFB's `Own%` and the double-up curve.
On a small slate `GppOwn` stays TFFB's slate ownership (below). Research: `docs/planning/RESEARCH_OWNERSHIP_2026-10-20.md`.

- **`GppOwn`**: TFFB's projected `Own%`, sharpened for Sam's GPPs. TFFB understates the chalk (players who finished at 20%+
  were about 5.5 points light in every test week).
- **`CashOwn`**: the same for his double-ups, where the chalk is much heavier (the role `dups.DOUBLE_UP_OWN_CURVE` plays today).
- **`OurOwn`**: what his GPPs would own if the field used `CalPts` instead of its own projection. `OurOwn - GppOwn` is where we
  disagree with the field.

**The model.** Within each position a player's share is `exp(score) / sum(exp(score))` over the eligible players (not OUT, IR
or doubtful), times the position's average total ownership in that format. `score = k * log(Own%)` with one `k` per format
(`field_own.fit_exponent`: within-position cross-entropy against his standings' `%Drafted`, the mean over a week's contests of
that format; `Own%` below `OWN_FLOOR` counts as 0.2%). For `OurOwn` the GPP score gains `r * (log CalPts - log ProjPts)`, where
`r` (`fit_response`) is the field's response to its own projection at a fixed salary. No player shows above `MAX_OWN` (95%).
The fit is `data/model_cache/field_own.json` (gitignored), refitted by every `dfs results update` (so by `dfs week close`);
`dfs sync` only reads it. No lookahead: the fit uses each week's last EdgeRaw snapshot before the lock, with `CalPts` fitted on
earlier weeks only.

**Model Check.** OWNERSHIP: per format and model, the mean absolute miss on players owned 5%+ (actual or TFFB's projection) and the
chalk bias (projected minus actual on players drafted 20%+ GPP / 30%+ cash), each week judged on a fit from the weeks before it
(`score_weeks`, `score_summary`; the cash rows include the double-up curve). WHEN WE DISAGREE (`disagreement`): the share of the
`CalPts - ProjPts` gap that came true (the slope of actual minus `ProjPts` on the gap), and actual minus `ProjPts` for the fifth
we liked most and least, on rosterable players projected at 1%+ who played.

## Empty weeks read blank, not an error (Round 5 cleanup, 2026-09-29)

Every division and average on Results, Bankroll and Season carries a guard that returns
`""` when its inputs are empty, so a fresh week or an empty ledger shows blanks instead of
`#DIV/0!`:

- a division by a cell, `a/b`, is `=IF(b="","",IFERROR(a/b,""))` -- a blank denominator gives
  a blank, and a denominator that is 0 falls through to the `IFERROR`
  (Results `H2H %`, Bankroll `Weekly Net %`/`Weekly Cash %`/`Weekly GPP %`/`Weekly Betting %`,
  the ledgers' `% Paid`/`Place %`, Season's YTD `ROI`);
- a bare average is `=IF(COUNT(rng)=0,"",AVERAGE(rng))` (Results' totals row).

The one deliberate exception is Season's chart helper block `S:W`: `#N/A` there is what makes
the line chart stop at the last played week instead of drawing a flat line, so it stays, but
the block is hidden and the chart plots hidden data. `dfs doctor` flags a division that has
lost its guard (`empty-guards`, and `formula-ranges` for Results' `H2H %` rows);
`dfs setup guard-empty-states` puts it back.

## The Contests tab (`sheet_contests.py`, 2026-10-13)

Per series, this season (`Season` from the contest date): **ROI** = (winnings including tickets − fees) / fees. **Cash rate** = the share
of entries with `place <= places_paid` (any winnings when either is unknown). **Avg finish** = the mean of `place / entries` (head-to-head
left blank). **Paid %** is the median `places_paid / entries` over the series' whole history. **Cash line (avg slate)** is the format
curve's score at the series' paid share in an average week (`docs/CONTESTS.md`). **Latest cash line** is the score at the last paid place
in the newest standings file. **Cash line vs same-format peers** = for each week with standings files for at least two series of the
format, the series' mean cash line minus the mean cash line of the *other* series in that week; averaged over those weeks
(`sheet_contests.peer_gaps`). Positive = it took a higher score to cash. No shrinkage: `Weeks behind it` is the evidence.

### The Props chip (2026-10-17, `signals.props_token`)

`Props ▲ +x.x` / `Props ▼ -x.x` goes in a player's `Edge` cell when `PropPts - CalPts` is at least **3.0** either way
(`signals.PROPS_CHIP_MIN_GAP`; the number is the gap to one decimal, `+` when the props are higher). It needs both numbers: a
player with no `PropPts` (every DST, anyone missing a market) or no `CalPts` has no chip. It is **context only**: it is added
to the joined `Edge` tokens after everything else is computed, so `CalPts`, every probability, `Flags`, the Edge Finder's
`Do` verbs and Lineups' numbers are exactly what they were without it (`tests/test_signals.py` compares the two frames).
The chip is grey both ways (`sheet_style.EDGE_CHIPS`): it says the props see him differently, not that either number is
right. Model Check tracks it like the other chips, as two signal rows (`Props ▲ (3+ above CalPts)`, `Props ▼ (3+ below
CalPts)`): n, the mean of actual minus `ProjPts` and minus `CalPts`, and a hit when he lands on the side the chip points
to. A chipped player is not in an `Unflagged` baseline (any `Edge` token takes him out, as for the older chips). 3.0 is
Sam's first-pass threshold, not fitted to anything; revisit it with the Model Check rows once a few weeks of them exist.

**Lineups totals.** `EspnPts` and `PropPts` sit right after `CalPts` on Player Pool, PlayerPoolRaw and Lineups. A Lineups Total
row shows the sum of `AggPts`, `CalPts` (the headline one), `EspnPts` or `PropPts` only when **all nine slots have a number**
(`sheet_style._nine_slot_total_formula`: `=IF(COUNT(range)=9,SUM(range),"")`, the 9 from the block), else blank, never a
partial sum: a DST never has `PropPts`, so a `PropPts` Total is blank for every lineup that has a DST. The four cells carry the
same number format as the `Pts` total (`FIELD_FORMATS["Pts"]`, `0.0`). (`AggPts` and `CalPts` were free there once the
scoreboard moved to `Val`..`Boom%`; 2026-10-17, same day.)

### `EspnPts` and the shadow gating (2026-10-13)

**`EspnPts`** (`sources/espn_projections.py`) is ESPN's own weekly projection from its public fantasy API
(`kona_player_info`, no cookies; personal use, see the module docstring for the access check and the terms), scored to
DraftKings rules from its COMPONENT stats with `dk_scoring` (ESPN's `appliedTotal` is its own fantasy scoring and is never
used). A player ESPN has no weekly projection for (an empty `stats` dict: bye, out) has no `EspnPts`, never zeros. The stat
ids were checked against nflverse (Week 5 actuals for 130+ players; the defenses over Weeks 1-5): pass yards 3, pass TDs 4,
INTs 20, rush yards 24, rush TDs 25, receptions 53 (41 in a game log), receiving yards 42, receiving TDs 43, fumbles lost
72, 2-point 19/26/44; DST sacks 99, INTs 95, fumble recoveries 96, blocked kicks 97, safeties 98 (one occurrence), defensive
TDs 105, points allowed 120. Rush 2-pt (26), safeties (98) and the 2-point return were weakly or never observed; they move
a projection by hundredths. Coverage of the Week 6 DraftKings slate (name + position, team always agreed): 97% of players at
$6,000+, 92% at $5,000+, 52% at $4,000+, every defense.

**Shadow gating.** `EspnPts` and `PropPts` are scored by Model Check from their first week (the `SHADOW SOURCES` block: each
source beside TFFB and CalPts on the players it rated, marked "(shadow)", with how many of the 3 weeks it has) and are kept
out of the CalPts blend until they have `[projection] shadow_min_weeks` (3) scored weeks (`calibration.ShadowPolicy`, tested
byte-identical). A week counts when the source rated at least 20 players. `PropPts` is scored through the same rule as
TFFB's projections: each player's row is from the **last props snapshot taken before his own kickoff**
(`results_loop.props_for_week`); `EspnPts` through the snapshot at the week's reference time, like Sleeper's.

## Props shadow (removed 2026-11-17)

The study that asked whether ESPN's stat projections beat the prop market's price (`props_edge.py`, Model Check's
PROPS SHADOW block and `dfs research refresh`'s `props` study) was removed in removal batch F6: it never reached a
verdict and nothing read it. Its method is last on main at `1535519`. The props pull, `PropPts` and its place in the
CalPts blend are unchanged ("PropPts" above).


## Stack ranker (`stacks.py`, 2026-10-21)

Question: for each QB, which stacks of one or two teammates give the best chance of a top-1% GPP finish, and how
much of the field already plays them? Everything runs on the contest simulator's pieces (`sim/contest_sim.py`,
`sim/field_gen.py`); nothing is fitted to the stacks themselves.

**A stack** is a QB plus exactly the teammates named (no other RB / WR / TE of his team), with a bring-back (at
least one RB / WR / TE of the QB's opponent) or without one (none). Exact, so two stacks never overlap. Mates:
the team's `CATCHERS_PER_TEAM` (5) best WR / TE by CalPts and up to `RBS_PER_TEAM` (2) running backs who catch
(RB1 / RB2 whose `Tgt%` is in the top third of the slate's RB1 / RB2: the third the shape research found moves
with its QB, `docs/SIM.md` "Team shape"), never two backs. The best QB of each team, at most `MAX_QBS` (24).

**Top 1% rate.** 4,000 correlated draws of the whole slate. Each draw's *top-1% line* is the score with 1% of the
field's weight above it (the generated GPP field: the chalk herd at its per-draw shares plus the structured
sampler, raked to the projected ownership). A lineup is built on the stack by the field's own sampler with the
stack forced (the QB's other RB / WR / TE and, without a bring-back, all of the opponent's offence barred; with
one, one opposing RB / WR / TE forced), `LINEUPS_PER_VARIANT` (60) lineups per variant. `top1` is the share of
(draw, lineup) pairs above the line, mixing the with- and without-bring-back variants at the rate real stacked
fields carry one (`FieldRates.bringback_stacked`). `lift = top1 / 1%`.

**Field rate.** The share of 12,000 generated field lineups plus the herd's expected holdings that play exactly
the stack. A stack with 6 or fewer lineups behind it uses the product of its players' projected ownership and
says so (`field_src` `own`).

**Boom share and leverage.** `boom_share = top1 x field / 1%`: the share of the field's top 1% that plays the
stack. `lev = boom_share - field`, in points of the field (the arithmetic of `SimLev` for a player).

**Retro (`sim/stacks_retro.py`).** From each past week's pre-lock inputs (the last EdgeRaw snapshot, CalPts,
published ownership; the field's construction rates and chalk herd fitted on the OTHER weeks' real fields), take
the 20 stacks with the highest leverage and count them in the real top-1% lineups of that week's big GPPs
(700+ entries) against the real field. `lift` = top-1% share on those stacks over their share of the field.
Winning lineups are stacked more often than the field, so any stack set has a lift above 1: the baseline is the
lift of every candidate stack (`lift_all`) and the position of the flagged set among 300 random sets of the same
size (`pctile`). The weeks' percentiles combine as normal scores (Stouffer); **tested** needs a one-sided p below
0.05 and a lift above the baseline's, **weak** a lift above the baseline's in most weeks without that, otherwise
**untested**. Result (2026-10-21, weeks 4-6; week 2 has no GPP of 700): see `data/model_cache/stacks_retro.json`
and the tab's track-record row.

**Speed.** About a minute on a full slate (`dfs stacks`). `field_gen._Batch.fits` was rewritten for it (the same
rule laid out per player by gather, tested against the original in `tests/sim/test_field_gen.py`: same lineups
for the same seed, about twice as fast).

## The plays model's calls (`plays.py`, `sim/plays_sim.py`, Plan M M1, 2026-11-05; shadow)

Two calls per rosterable player and week (`plays.rosterable`: per position the top
`VAL_ADJ_ROSTERABLE_TOP_N` by ProjPts, not OUT / IR / Doubtful). Each call has a score, a label and one reason.
The inputs come only from `plays.INPUT_COLUMNS`, every one of them known before the lock.

**The slate's simulation** (`plays_sim.simulate_slate`): `N_SIMS = 3000` correlated draws of every playing
player (`contest_sim.draw_points`, the specs of `sim_inputs.build_specs`). Each role's tails are stretched by
the tails study's per-role delta (`TAIL_DELTA`: RB2 -0.053, WR4 -0.215, DST -0.001; the only roles that cleared
2 SE). Every draw is judged by its own lines: the double-up line is the field model's
`sum(cash_weights * draws) + cash_offset`, the top-1% line is likewise. Before ownership publishes, the fixed
lines are used instead.

**Cash input `sim`** (`plays_sim.cash_scores`): the reference set is the 30 best cash lineups by Cash %
(`lineup_suggest.cash_lineups` on the top `CASH_POOL_COUNTS` by CalPts). For each lineup and each slot, every
eligible candidate is put in the slot and Cash % is recomputed on the same draws. The slate's price of $1K
`lam` is the median OLS slope of Cash % on salary within those refills. A player's priced value in a lineup is
`Cash % - lam x salary / 1000`, taken in his best slot. `cash_value` is that number averaged over the reference
lineups, in points of Cash %.

**GPP input `lev`** (`plays_sim.gpp_scores`): 4,000 field lineups are generated against our ownership
(`field_gen`, the construction rates fitted on earlier weeks' real GPP fields; no herd). In each draw the top 1%
of them is taken. `lift = (hits + 20) / (expected + 20)`, `opt_pct = own x lift`, and `lev = opt_pct - own`. A
quarterback's stack is the two teammates in 25%+ of his top-1% lineups, plus a bring-back in 25%+.

**The other inputs:**
- `value` is CalPts per $1K.
- `floor` and `ceiling` are the draws' 10th and 90th percentiles per $1K.
- `own` is CashOwn for cash and GppOwn for GPP. Either falls back to TFFB Own% before Plan D's model existed.
- `bump` is the applied teammate bump divided by 5.
- `qb` (M1.6) is the applied QB downgrade (below) divided by 5.
- `tail` is the role's delta.

Every input except bump, qb and tail is standardised within position and week. Since M1.6 FADE↓ is not an
input: its measured effect is in the projection the sim reads (below).

**The score** is the sum of weight times input, with weights per kind and position. The weights come from a
ridge fit shrunk toward the prior: `w = (X'X + 150 I)^-1 (X'y + 150 w0)`. The prior `w0` is cash sim +0.25, the
rest 0; GPP lev +0.20, the rest 0 (the news inputs start at 0 because their measured points are already in the
projection; a weight away from 0 is what the walk-forward fit finds the sim still misses). Positions with fewer
than 5 rows keep the prior.
- The fit uses only the relevant players: the top `RELEVANT_TOP` by CalPts, or owned 5%+ in either format.
- The cash target is realized DK points per $1K. The GPP target is his share of the real top-1% lineups minus
  his real ownership, averaged over the week's GPPs of 700+ entries.
- Both targets are standardised within position and week and clipped at 3 SD.
- Week N is always scored on weights fitted through week N-1, saved as
  `data/research/calls_weights/<season>-wkNN.json` (NN = the week fitted through).

**Alternatives** (`plays.alternatives`, M1.6): a player's alternatives are the other players at his position
within $500 of his salary with a `cash_value`. `alt_gap` is the best alternative's `cash_value` minus his;
`chalk_gap` is the same over the NON-chalk alternatives only (CashOwn under 30%).

**Cash labels** (`plays.cash_labels`), per position, in this order (M1.6):
1. By score: the top `CORE_N` (QB 1, RB 2, WR 3, TE 1, DST 1) are CORE, the next `PLAY_N` (2 / 4 / 6 / 2 / 2)
   PLAY.
2. The chalk rule: a player at CashOwn 30%+ is CORE unless `chalk_gap` is 2.0+ points (a non-chalk player at
   his price is clearly better). Two chalk players close in price never knock each other down. A chalk player
   beaten that way is never CORE: a score CORE drops to PLAY.
3. AVOID: the bottom 30% by score of the position's relevant players (counted within the position, after the
   chalk rule) among those still NEUTRAL, and only a player with `alt_gap` of 0.05+ points (`GAP_EPS`: a
   smaller gap reads 0.0). A player whose Cash % is better than or equal to every alternative's, or who has no
   alternative, is never AVOID: he stays NEUTRAL, and the cut is not refilled.

**FADE↓ as its measured effect** (`plays.FadeEffect`, Sam 2026-11-09): FADE↓ is no longer an override. Model
Check's record for the signal (mean DK points against CalPts and the hit rate over the scored weeks BEFORE the
week: the live calls read `results/signal_table_<season>.csv`, the backtest rebuilds it walk-forward with
`results_signals.signal_report`) is added to the flagged player's CalPts before the simulation, so his
Cash % and his labels come out of the corrected numbers. A thin record (under 30 flagged games,
`results_analysis.is_thin`) moves nothing. The reason line says both: "FADE↓ (67% hit, -2.5 pts) applied;
still beats his price alternatives by X points of Cash %" or "...; now costs Y points of Cash % against Z".

**GPP labels** (`plays.gpp_labels`), per position:
- TARGET is the top `TARGET_N` (2 / 3 / 4 / 2 / 2) by `opt_pct` among players with `lev >= -0.01`.
- LEVERAGE is the next `LEVERAGE_N` by score with `lev > 0`.
- FADE is the bottom 30% by score of those owned 8%+, and only a player with `lev < 0` (his top-1% share below
  his ownership: the reason says "over-owned"). FADE↓ is not an override (above).

**No label contradicts its reason** (`plays.contradictions`, M1.6): every number in a reason line is checked
against its label (a gap a reason calls a cost must be positive; an AVOID never has a play reason or a CORE /
PLAY a fade reason; a chalk player is CORE exactly when no non-chalk player at his price beats him by 2.0+;
a GPP FADE's top-1% share is below his ownership and a LEVERAGE's above). The backtest counts them over every
call of every week and exits 1 on any. **The Week page holds back** (`plays.held_back`, until the new labels
clear the bar): no cash AVOID on a 30%+ CashOwn player and no label its own reason contradicts; the Overview and
Model vs sources show "no call: label under review" instead.

**News** (`plays.week_news`):
- A regular (Tgt% 15%+ or Rush% 30%+) listed OUT or Doubtful is news when he was not out on the week's first
  snapshot nor on the last snapshot before the week began (`carried_out`).
- When exactly one such regular is out on a team, each teammate gets `teammate_bump.load_table()`'s
  `(absent role, his role)` points, minus however far his projection has already moved up since the last
  snapshot before the news, never below 0. The result is added to CalPts before the simulation.
- **The QB downgrade** (`plays.qb_news`, M1.6): `news_context`'s "QB downgrade" fact (the starter of the team's
  most recent game is OUT / IR / Doubtful now; DraftKings' `Avail`) on a pass catcher adds
  `research/r8_qb_downgrade.load_table()`'s points for his position to CalPts before the simulation. R8
  measured them on 2018-2025: 162 team-games where the regular starter (the previous game's starter, who
  started 2+ of the last 3) missed the game, no regular pass catcher or back out, against games he started;
  DK points minus UM's out-of-fold projection, demeaned within (position, season), game-clustered. Pass
  catchers (WR + TE) -0.64 (SE 0.28; fit -0.44, test -0.83) ship to WR and TE; RBs (-0.40, halves disagree in
  sign) get 0. UM reads the Vegas total, so the number is what a projection that already knows the market's
  move still misses: it is added as measured, not netted against CalPts' own move.
- News is late when ownership had already published before it. A late beneficiary's ownership is multiplied by
  `own_lag`: the geometric mean of real / shown ownership over earlier weeks' late beneficiaries, shrunk toward
  1 with 5 pseudo-players.

**The record:** `data/week/inputs/<season>-wkNN-calls.json` holds the latest calls, `versions` (each sync's
calls with its time, at most 60) and `moved_up` (each call whose level rose since the previous version). The
levels are AVOID < NEUTRAL < PLAY < CORE and FADE < NEUTRAL < LEVERAGE = TARGET.

**The backtest** (`research/plays_backtest.py`) runs on weeks 2 and 4-8, each from its last pre-lock snapshot.
GppOwn and CashOwn come from the field-ownership model fitted on earlier weeks, and FADE↓ from the last pre-lock
signal archive.
- Cash: the CORE+PLAY minus AVOID gap in realized points per $1K, paired by week against the same label counts
  applied to CalPts value and to TFFB ProjPts value. It ships at more than 2 SE of the paired difference and
  better in most weeks.
- GPP: the TARGET+LEVERAGE real top-1% excess minus that of the unchosen players at the same position within
  $500, combined across weeks by Stouffer. It ships at one-sided p < 0.05 and above both baselines in most
  weeks.
- Flashback flag `calls` (`plays_flag.py`), with three values:
  - `true`: CORE locked and AVOID banned, cash builds only (`research/settings/calls_cash.toml` against
    `today_cash.toml`).
  - `"avoid"` (M1.5): every cash AVOID out of the pool and nothing locked (`calls_avoid_cash.toml` against
    `today_cash.toml`).
  - `"fade"` (M1.5): every GPP FADE out of the pool and nothing locked (`calls_fade_gpp.toml` against
    `today_gpp.toml`).

  The two ban-only values run today's builder unchanged on the smaller pool.

`dfs week close --research`'s `calls` stage scores the week's last live version before the lock (else the
rebuilt calls). It appends the rows to `data/research/calls_history.csv` and refits the weights through the
week.


## The Week page's usage view (`usage_weeks.py`, `sources/usage_weeks.py`; Plan O item 6)

Saved by a full `dfs sync` (never `--live`) as `data/current/usage_weeks.csv` and `team_weeks.csv`; nothing reaches a sheet.

- **Per player, per game played** (QB / RB / WR / TE; a game counts when he has a stats row, so a missed game is skipped, never a 0):
  `Snap%` = offensive snap share (nflverse snap counts, joined by name key); `Tgt`, `Car`; `Tgt%` = his targets / the team's targets
  that game; `Air%` = his receiving air yards / the team's PASSING air yards (the denominator nflverse's `air_yards_share` uses, see
  `usage_metrics`); `WOPR` = 1.5 x `Tgt%` + 0.7 x `Air%`; `RZ` = targets + carries from inside the opponent's 20, `HVT` = from inside
  the 10 (`usage_metrics.red_zone_counts`: real pass / run plays, no two-point tries, no deleted plays); `DK` = the real DK points
  (`results_actual`). A quarterback's targets, shares and WOPR are blank. Team codes are DraftKings' (LA = LAR).
- **Per team, per game:** `Plays` = pass and run plays (no two-point tries, no deleted plays); `Pass%` = plays with `pass` = 1 (sacks
  and scrambles count as dropbacks) / plays; `PROE` and `Pace` = `team_metrics.team_proe` / `team_pace` on that week's plays alone
  (neutral script); `RZTrips` = distinct drives with a snap from inside the opponent's 20; `Tgt` / `Car` = the team's totals.
- **On the page:** a window (season, last 5, last 3) averages the per-game values (a share is the mean of the game shares); the trend
  line is the last five games of the chosen metric against the season mean; the scatters label the eight players furthest from the
  straight-line fit; a team's bars split its targets (carries) over the window among the slate's players (2%+), the rest grey.

## Our model against the sources (`week_views.compared`; Plan O item 9)

For every rosterable player with CalPts and at least two of TFFB (`ProjPts`), Sleeper, FantasyPros, ESPN and props: Sources = the
median of those that rate him, vs sources = CalPts minus that median. The disagreements list, per position, the five furthest above
and below among players either side projects 4+ points. The plays calls' record is shown two ways, never pooled: the M1 backtest's hit
rate per label (Weeks 2 and 4-8, walk-forward; `research/plays_backtest.outcome_rows` defines a hit) and the live record from
`calls_history.csv` (from the Week 9 close on).

## Team news (`news_context.py`; the Week page)

Facts, not a model. Every share is over the player's last five games with his team (`usage_weeks.csv`, else the
the game log, `player_log.csv`); status is DraftKings' on the slate (OUT / IR / D / Q), else this week's injury report
(Out / Doubtful / Questionable).

- **The QB.** The starter is the QB who played 50%+ of the snaps in the team's most recent game. When he is OUT / IR /
  Doubtful, the healthy QB with the highest CalPts is the likely starter, and every pass catcher (a WR / TE with 5%+ of
  the targets, a RB with 12%+) reads "QB downgrade: Lock (backup) for Darnold (OUT)"; Questionable reads "QB may miss".
- **A pass catcher out.** A WR / TE / RB with 12%+ of the targets who is OUT / IR / Doubtful (Questionable: "may miss")
  is named on every healthy pass catcher, with his role (his rank by target share at his position: WR2) and his share;
  the healthy pass catcher with the biggest share reads "Lead target: 36% of DAL's targets; next healthy Flournoy 13%"
  (a Questionable one is "next is Samuel 19% (Questionable)").
- **A lead back out.** A RB with 50%+ of the snaps who is out is named on the team's other backs.
- An absence is news only while the player played in one of his team's last three games; an older one has already moved
  the shares this reads.
- **The brief** names, among players owned 15%+ in either format or priced $7,000+, up to three who catch from a backup
  and three who lead the targets with a teammate out, most owned first.

## Small slates (`small_slate.py`, `[small_slate]`)

A slate is **small** when its DraftKings draft group has `max_games` games or fewer (default 4): Thanksgiving, Saturday
slates, Christmas and every playoff slate, the Sunday "main" of Wild Card, Divisional and Championship included. The count is
the distinct `AWAY@HOME` pairs in the synced `draftkings.csv`'s `Game Info`. A frame (or the page's EdgeRaw rows) is judged
small only when that draft group is small **and** the frame covers no more than `max_games` games, so a test fixture of a
few teams, or a past main slate's frame read during a playoff week, keeps every main-slate number. A main slate is unchanged
everywhere below.

- **Ownership.** On a secondary slate, sync reads TFFB's own slate (`tffb_projections.pick_slate_name`: the one Classic
  slate whose name says the day, never a range like "Thu-Mon"; none yet is pending, two is an error), so `Own%` is that
  slate's, already concentrated and already summing to about 1 / 2.4 / 3.3 / 1.2 / 1 by position. On a small slate `GppOwn`
  and `OurOwn` use `k = 1` for GPPs (`field_own.follow_tffb`: TFFB's shares, scaled to the position totals) instead of the
  main-slate sharpening (`k` about 1.24), which is kept beside it as `ModelGppOwn` in `own_shadow.csv` (in the slate's
  synced files, not on the sheet). `CashOwn` is the same double-up model as on a main slate (TFFB has no double-up number).
  Untested on small slates: no small-slate standings exist yet.
- **Chalk.** The fixed cuts become the slate's own: `slate_chalk_cut` = the 90th percentile of the slate's `CashOwn` among
  players at 1%+ (at least 10 of them, else the fixed cut), never under the fixed cut. The page's 30% line (`week_plays.CHALK`:
  chalk core, chalk you're not on, the cash chalk check, the brief, the board's hot cells, the Explorer's Chalk column) and the
  plays model's chalk rule (`plays.CHALK`, saved on each call as `chalk_cut`) use it as is; a lower fixed cut scales by the
  same ratio (`small_slate.cut`: `max(base, slate cut x base / 30%)`). EdgeRaw's `CHALK` flag (20% of `Own%`) and
  `chalk_watch`'s warnings (20% / 25% of `Own%`) use the 90th percentile of `Own%` the same way (`column_cut`).
- **Rules.** Off by default on a small slate: the cash Default's cheap-pair rule (`[small_slate] cheap_pair`; the pair is
  still flagged, "kept, the cheap-pair rule is off on a small slate"), and the builders' one RB a game and no DST against
  his own QB (`[small_slate] hard_rules`; `late_swap_search.relaxed_rules`, read by every solver and late swap). The sheet's
  `Issues` column (a formula) still shows RB/GAME and DST-vs-QB. No rule forces the cap to be used.
- **The cash line.** The same mechanics (the field average from the slate's own ownership, +`double_up_offset`), so the
  builds still have a line to score against, but it is said to be **not calibrated**: the offset was fitted on main slates.
  The Default's band has no word on a small slate ("small slate: line not calibrated; cash builds have cashed N of M").
  Before the slate's ownership publishes, the fixed fallback line (the main slate's typed cash line) still ranks the
  builds, but it is said to be "small slate: line not calibrated", never shown as this slate's line
  (`sim_inputs.SMALL_FALLBACK_NOTE`).
- **A lineup's total `Own%`** is shown and never called over or under a target, on any slate (the 125%-145% band was
  never proven; removed, expert review item 10).
- **Copies.** The same ownership-product estimate (`sim/dups.py`, fitted on main-slate standings), so it rises with the
  slate's ownership; each GPP build's copies and salary left are listed on the run ("a dupe lever": information, never a
  rule). Untested on small slates.
- **The draft group** (`sources/dk_salaries.py`). Regular-season main slate: the largest Classic group whose games are
  all Sunday 12-5 pm ET (`pick_sunday_afternoon`, unchanged). Every other slate, and in the playoffs every day including
  Sunday's main: the largest Classic group whose games all kick off on that day in Eastern time
  (`pick_day_draft_group`). Two or more tied for the most games stop the sync with every candidate listed; the answer is
  `[draft_groups] <slate> = <id>` in config.toml, used only while that group is upcoming. A day with only Showdown
  groups (the Super Bowl, a one-game Monday) says there is no Classic slate. A sync on week 18 whose date is in a
  playoff week (`nfl_calendar.playoff_week`: weeks after week 18's Tuesday, 19 Wild Card, 20 Divisional, 21 Conference,
  23 the Super Bowl) works on that week's days (`slate.sync_week`).
- **The scorecard** (`small_slate_card.py`; measure only). For each small slate closed with its own `SlateKey`, one row
  in its `small_slates.csv`: TFFB's slate `Own%` and ours (the main-slate model, `field_own.slate_scores`) against the
  actual `%Drafted` (MAE over players at 1%+ either way; chalk bias = predicted minus actual for the players who were
  chalk), per format; his entries' mean copies (other entries with the same nine players) and the share with any; each
  double-up's cash line minus the field's mean points (`edge_at_lock.csv`), averaged; his cash entries' cash rate. The
  close report has one line per slate size (`summary_lines`): "too few to fit anything" under 3 slates (registry S1).

