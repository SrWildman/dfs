# The builder's two tight ends (item 19)

## Pre-registered, before any result was read (2026-12-10)

**Words.** "2-TE" is a lineup with two or more tight ends by DraftKings position (the second one sits in FLEX). "Cheap" is
$3,500 or less (the claim's own line). Weeks are the unit: a number is worked out inside each week, then averaged over weeks,
and its SE is the weekly spread / sqrt(weeks). The weeks are 2026 W2-W13 without W10 (never scored); the saved builds start
at W7. "Saved builds" counts each distinct lineup once a week; "last round" is the last saved round.

**The bar is 3 SE.** Nine tests carry a verdict; everything else in this report is description.

| | Test | Reads |
|---|---|---|
| T1 | Cheap TE: points minus CalPts (pre-lock snapshot; rosterable pool, scored) | not 0 |
| T2 | T1 minus the same number for RB and WR at the same salaries ($3,500 or less) | below 0: TE is the problem, not cheapness |
| T3 | Saved GPP builds, 2-TE minus 1-TE, real points, inside a week | not 0 |
| T4 | Same, finish percentile in that week's GPPs | not 0 |
| T5 | The field's GPP lineups, 2-TE minus 1-TE, finish percentile, inside a contest, then by week | not 0 |
| T6 (the main one) | `dfs backtest`: builder held to one TE minus today's builder, all GPP builds, finish percentile | above 0 |
| T7 | Same, CalPts of cheap TEs moved by their miss in EARLIER weeks only (shrunk by n/(n+30), as CalPts does) | above 0 |
| T8 | Same, moved by their miss over ALL weeks: hindsight, an upper limit, never a reason to ship | above 0 |
| T9 | T6 for the cash build, real points | above 0 |

T6 to T8 run with the exact search (what `config.toml` uses), Sam's saved pool where a week has one. Nothing ships from this
report whatever it says: a change to a build needs Sam's yes.
