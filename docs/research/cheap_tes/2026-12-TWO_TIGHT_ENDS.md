# The builder's two tight ends (item 19)

## Verdict

Yes, it happens: 53% of the tool's saved GPP builds have two tight ends, against 24% of the field's lineups in the same weeks.
The reason is CalPts, which marks TFFB's cheap backs and receivers well down and its cheap tight ends slightly up, and over 11 weeks
its number for cheap tight ends has been right on average (off by 0.0 points, SE 0.4), so it is not simply a mistake to fix.
It is not proven to cost you anything (held to one tight end the builder finished 4 percentile points better, SE 4, 10 weeks, against a
bar of 3 SE), so **my proposal, which needs your yes, is to change nothing and rerun this after the season.**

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

Read afterwards. The commit before this report (568c7a0) holds the table above with no results. Besides the nine tests, three
more backtest arms and about thirty smaller cuts were looked at; they are marked **look** and none can ship anything. The tests
were not added to `research/registry.toml`.

## The nine tests: none reaches 3 SE

| | Result | SE | In SEs | Weeks | n |
|---|---|---|---|---|---|
| T1 cheap TE, points minus CalPts | +0.02 pts | 0.44 | 0.1 | 11 | 178 player-weeks |
| T2 that, minus RB/WR at the price (all 394 are WRs: no RB costs $3,500 or less) | -0.13 pts | 0.62 | -0.2 | 11 | 178 and 394 |
| T3 saved GPP builds, 2-TE minus 1-TE, points | -6.5 pts | 10.7 | -0.6 | 6 | 123 and 111 builds |
| T4 same, finish percentile | -6.1 points | 11.6 | -0.5 | 6 | same |
| T5 the field's GPP lineups, finish percentile | +1.3 points | 3.0 | +0.4 | 10 | 50,025 and 115,389 lineups |
| **T6 one TE minus today's builder, GPP percentile** | **+4.2 points** | **4.0** | **+1.0** | 10 | 103 and 101 builds |
| T7 cheap TEs corrected from earlier weeks, percentile | +0.9 points | 1.1 | +0.7 | 10 | 97 and 101 builds |
| T8 corrected with hindsight, percentile | +1.5 points | 1.0 | +1.5 | 10 | 102 and 101 builds |
| T9 one TE, cash build, points | +2.3 pts | 4.7 | +0.5 | 9 | 1 build a week each |

A percentile point is one point of finish: 50 is the middle of the field, higher is better. With ten weeks, T6 could only have
passed at about 12 points, so a smaller cost cannot be ruled out.

## 1. How often

Weeks are averaged; "pooled" counts every lineup once.

| | Two TEs, by week | Pooled |
|---|---|---|
| Tool's GPP builds, distinct (W7-13) | 53% (SE 12, 6 weeks) | 123 of 234 |
| Tool's GPP builds, every round | 53% (SE 13, 6 weeks) | 243 of 478 |
| Tool's GPP builds, last round only | 54% (SE 13, 6 weeks) | 43 of 75 |
| The field's GPP lineups, same weeks | 24% (SE 5, 6 weeks) | |
| The field's GPP lineups, all standings | 26% (SE 3, 10 weeks) | |
| Your GPP entries in those standings | 42% (SE 8, 10 weeks) | 63 of 127 |
| Your GPP lineups recorded with "record my entries" (W9, 11, 12, 13) | | 13 of 35 |
| Tool's cash builds, distinct | 58% (SE 10, 6 weeks) | 17 of 33 |
| Tool's cash builds, every round | 51% (SE 13, 6 weeks) | 45 of 76 |
| Tool's cash builds, last round only | 36% (SE 19, 6 weeks) | 7 of 17 |
| The double-up field | 20% (SE 5, 9 weeks) | |
| Your cash entries in those standings | 33% (SE 17, 9 weeks) | 11 of 39, all in W5-7 |

GPP by week, tool then field: W7 90% / 41%, W8 71% / 21%, W9 64% / 34%, W11 40% / 12%, W12 3% / 17%, W13 48% / 19%. The tool
is 29 points above the field (SE 9, 3.1 SE, 6 weeks). Week 14 so far: 5 of 7 GPP builds. Week 10 has no saved builds.

They are cheap: the cheaper TE of a 2-TE GPP build costs $3,100 (median), and 89% of those are $3,500 or less. The field's: $3,400, 53%.

## 2. Why

Rebuilding the ten weeks with standings with today's code, 58% of GPP builds come out with two TEs (SE 10, n 101). Each suspect
was changed alone:

| Suspect | What was done | Two-TE share | Verdict |
|---|---|---|---|
| **CalPts against TFFB** (look) | Built on TFFB's points instead | 16% (-43 points, SE 13, 3.2 SE) | **This is it** |
| Cheap TEs' CalPts too high | Cut 0.9, the review's number (look) | 44% (-14 points, SE 6, 2.5 SE) | Would explain a quarter, if the 0.9 were right |
| | Corrected from earlier weeks (T7) | 63% (+4 points, SE 5) | No |
| The search | The 300 best lineups of your pool by CalPts, no stack asked for (look) | 66% (SE 10) | It only adds up CalPts, so it passes the cause on |
| Stack shapes | TE the QB's mate in 14 of 60 2-TE builds, bring-back in 6, neither in 40 (look) | | No |
| The simulator's ranking | The GPP search's candidates, then the builds chosen (look) | 68%, then 58% | No: it trims them |
| Your pool | The top CalPts per position instead of your pool (look) | 63% (+5 points, SE 6) | No |
| ValAdj | Blanked, Week 13 rebuilt | the same 7 builds | No: the builder never reads it |

**What CalPts does.** Fit on every scored week, it takes 2.7 points off TFFB's backs under $4,500 and 1.8 off its receivers
under $4,500, and adds 0.6 to its tight ends under $3,500. That leaves the tight end as the best cheap player, and it wins the FLEX by
a hair: the best 2-TE lineup beats the same quarterback's best 1-TE lineup by 0.6 CalPts (SE 0.6).

**Is CalPts right to?** On average, yes. Points minus CalPts, rosterable players (look):

| Salary | RB | WR | TE |
|---|---|---|---|
| $3,000 or less | none | -0.0 (SE 0.4, n 214) | -0.4 (SE 0.7, n 105) |
| $3,001-3,500 | none | +0.2 (SE 0.5, n 180) | -0.5 (SE 0.9, n 73) |
| $3,501-4,000 | -0.2 (SE 0.2, n 135) | +0.2 (SE 0.5, n 117) | -0.3 (SE 0.8, n 47) |
| $4,001-5,000 | -0.4 (SE 0.4, n 232) | -0.2 (SE 0.4, n 183) | -0.6 (SE 0.6, n 66) |

TFFB's own miss in those cells: RB -3.1 and -2.5, WR -1.6 to -2.3, TE -0.4 to +0.5. A cheap back really is the worst buy: the five
best by CalPts at $4,500 or less scored 6.2 a week, receivers 9.3, tight ends 9.7. One mild lean the other way: at $3,500 or less the
five best tight ends projected 8.5 to the receivers' 6.7 and both scored 7.4 (gap 0.0, SE 1.3). So the second cheap TE is
probably worth about what a cheap receiver is, not more; not proven.

**Where the review's 0.9 comes from.** It reproduces (-0.93, SE 0.35, 8 weeks, n 107): every listed TE at $3,500 or less with a
CalPts of 5 or more, Weeks 5-13. That is 2.6 SE, one of several cuts, and leaves out Weeks 2-4, when cheap TEs beat CalPts (+0.0, +3.1,
+1.3; CalPts for those weeks is refit, not saved). On rosterable players in the same 8 weeks it is -0.5 (SE 0.4). It has run
negative in five of the last six weeks, which is why a rerun is worth having.

**A side finding (look).** Tight ends under $3,500 OUTSIDE the top 32 at the position score 1.7 under CalPts (SE 0.2, 7.9 SE,
n 279): CalPts' cheap-TE markup is learned on the top 32 and added to everyone. It does not touch this question (all 38 tight
ends in the saved 2-TE builds were top 32), but do not trust CalPts on a backup tight end.

## 3. Does it cost anything

- **Saved builds (T3, T4).** Nothing provable, and weak evidence: two of the six weeks hang on one build (W7 has one 1-TE build, W12 one
  2-TE build). 2-TE then 1-TE finish: W7 44 / 98, W8 50 / 35, W9 53 / 60, W11 63 / 60, W12 84 / 58, W13 43 / 62.
  Last round only: -7.7 points (SE 12.9, 5 weeks). Cash builds: -6.1 points (SE 4.9, 5 weeks).
- **The field (T5).** Even. Without Week 2 (one 100-entry contest) it is -1.3 points (SE 1.6), and 2-TE lineups make the top 10%
  1.0 points less often (SE 0.9, 9 weeks), which is the review's "-0.9, SE 0.9". Double-ups: -4.3 points (SE 3.0, 9 weeks).
- **Your own GPP entries.** -2.6 points (SE 5.2, 9 weeks).
- **The builder held to one TE (T6, T9).** Finish 60 instead of 56. By week: W2 +4, W4 -4, W5 -6, W6 -1, W7 -9, W8 +14, W9 +7,
  W11 +2, W12 0, W13 +36: ahead in 5 of 10, and Week 13 is most of it. Top 10%: 21% against 19% (SE 4). Cashed: 35% against 37%
  (SE 5). On the entries you would have made: +2.8 points (SE 8.8). Cash build: the same cash rate, 54%.
- **Correcting CalPts, without hindsight (T7) and with it (T8).** Neither matters. Without it, the fix points the wrong way: cheap TEs
  beat CalPts early, so it ADDED 0.0 to 0.9 points. With all weeks known, the fix is -0.04 points, next to nothing; that it still
  moved a few builds and 1.5 points of finish shows how near the ties are. Cutting 0.9 everywhere (look): +1.7 points (SE 2.9).
- **Building on TFFB instead (look)** gets rid of the second TE and gains nothing: GPP finish +0.3 points (SE 7.9), cash build -14.0 DK
  points (SE 6.9).

## How it was done, and its limits

- `scripts/cheap_tes.py` (stages `count`, `calpts`, `why`, `valadj`, `cost`, `run`, `backtest`); builds saved in
  `data/research/cheap_tes/`.
- "At most one TE" is not a builder setting. The script wraps the searches in its own process; the cheap-TE corrections change
  CalPts in a copy of the slate. No builder code was touched. Everything else is `dfs backtest`'s own code: last pre-lock snapshot, exact
  search, your saved pool where there is one (W7 on), the real fields.
- "Hindsight guards" was read as: T7 sees only earlier weeks, T8 sees all of them.
- "All GPP builds" scores every GPP build in every GPP you entered that week (W2, 4-9, 11-13). Contests of one week share their luck,
  so the week is the unit: ten weeks is little.
- "Every round" repeats a kept build once a round, so the distinct count is the fair one.
