# ST1: when TFFB cuts a player and the other sources stay high

## Verdict: failed, so the rule does not ship

Leaving the lagging sources out of the blend made CalPts **worse** on the players it touched: average miss 5.90 points
against 5.59 without it (45 players, 4 weeks). The problem Sam saw is real, but nearly all of it is players who were
already OUT or on IR by the lock, and a plain bug fix settles those: CalPts is now 0 for them
(`docs/CALCULATIONS.md`, "CalPts", step 5). On players still listed as playing, CalPts has been closer than TFFB.

The bar was fixed in `research/registry.toml` (ST1) and committed before any result was read. It has not been moved.

| Part of the bar | Needed | Got | |
|---|---|---|---|
| 1. Mean gain by week on affected rows | above 0 by 2.5 SE | -0.36 (SE 0.23) | fail |
| 2. Rows and weeks | 20 rows over 6 weeks | 45 rows over 4 weeks | fail |
| 3. Weeks the planning session had not seen (2-5, 14, 15) | gain above 0 | the rule was off in all of them: 0 rows | fail |
| 4. Projection scorecard against TFFB, points a week | not lower by more than 0.01, still 3 SE | +0.484 (SE 0.039) with it, +0.489 (SE 0.040) without | pass |

## Affected rows, by week

MAE is the average miss; bias is projection minus points, so + is too high. A player who did not play counts as 0
points. The threshold is chosen each week from earlier weeks only. "Off" means fewer than 10 earlier rows (weeks 2 to 5)
or no threshold that beat leaving CalPts alone (weeks 6 and 12 to 15).

| Week | Threshold | n | Did not play | TFFB | AggPts | CalPts | Rule |
|---|---|---|---|---|---|---|---|
| 2-6 | off | 0 | | | | | |
| 7 | 80% | 11 | 0 | 5.48 / -0.74 | 5.27 / +1.86 | 5.34 / +1.74 | 5.58 / -0.33 |
| 8 | 80% | 15 | 2 | 7.31 / -3.28 | 6.71 / -1.07 | 6.79 / -0.77 | 6.82 / -2.82 |
| 9 | 80% | 10 | 1 | 3.85 / -1.12 | 4.01 / +0.97 | 4.13 / +1.48 | 4.24 / -0.47 |
| 11 | 80% | 9 | 0 | 7.02 / -5.11 | 5.32 / -2.57 | 5.53 / -2.58 | 6.58 / -4.49 |
| 12-15 | off | 0 | | | | | |
| **All** | | **45** | **3** | **6.04 / -2.55** | **5.48 / -0.20** | **5.59 / -0.02** | **5.90 / -2.02** |

(MAE / bias in each cell.) These are mostly healthy players TFFB is simply lower on (Bowers, McBride, Nacua, Taylor), and
they scored close to what the other sources said.

## Why the planning numbers looked so good

The planning look (weeks 6-13, 60%) reproduces: 30 rows, 21 did not play, TFFB 1.73, AggPts 3.71, CalPts 5.05. Split by
DraftKings' status at the lock:

| Weeks 6-13, 60% | n | Did not play | TFFB | CalPts before the bug fix |
|---|---|---|---|---|
| All | 30 | 21 | 1.73 | 5.05 |
| Not OUT or IR | 11 | 2 | 4.06 | **3.03** |

Over weeks 3-15 the stale projections of players OUT or on IR (29 rows) had CalPts 6.9 points too high. The bug fix makes
every one of them 0.

## Every fixed threshold (in sample, a look, not the bar)

Players not OUT or IR, all weeks. No threshold beats CalPts except 80%, by 0.05.

| Threshold | n | TFFB | CalPts | Rule |
|---|---|---|---|---|
| 40% | 3 | 3.02 | 1.52 | 2.59 |
| 50% | 8 | 5.01 | 3.07 | 4.81 |
| 60% | 15 | 4.90 | 3.68 | 4.60 |
| 70% | 24 | 4.32 | 3.86 | 4.30 |
| 80% | 91 | 5.44 | 5.35 | 5.30 |

**Does Avail sharpen it?** It cannot be told: one of the 45 rows was Q at the lock, none D.

## Which source moves first

TFFB, when a player is really going to miss. Of the 31 players OUT or on IR at the lock whom the others still had at 6 or
more, Sleeper cut him after TFFB for 16 of 25, FantasyPros never did for 18 of 31, ESPN never did for 25 of 30 and the
props never did for 11 of 12. On the 45 rows the rule touched it is not a story about news: TFFB itself cut only 6 of them
during the week, and had the rest low all week.

## What this does not settle

**The hours before a player is ruled out.** This study reads each player's last snapshot before kickoff. Gibbs on Dec 13
was Q that morning and OUT by the lock, so the bug fix makes him 0 at the lock and changes nothing earlier. A look at the
last day's saved syncs (60%, first sync it would have fired, not part of the bar) found 21 such players: 7 did not play, 14
did. TFFB missed by 6.28 on them and CalPts by 6.99. Among the 8 listed Q, 3 sat and 5 played. Too few to act on, and it
was looked at after the result, so it would need its own registration.

**The reverse case** (TFFB far above the others, like Vaki) is not rare when it is defined as TFFB above 160% of the
others at 6+ points: 239 rows. There TFFB runs 3.9 points too high and CalPts 0.7, so TFFB being up on a player is, on
average, not a sign the others are behind. No flag was added.

## Rerun

`python -m dfs.research.stale_sources` (about 15 seconds, saved files only) prints every table and every row.
