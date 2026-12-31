# HB1: does correcting the projection build better lineups? (2026-12-30)

**Not proven, and nothing changes.** No correction tried builds better lineups than the projection it corrects.
CalPts' own correction may cost a little; the evidence does not settle it, so it is measured at every close (CAL1).

## 69 Sunday slates, 2018-2021

`python -m dfs.research.history_bench`. Base: Sleeper's projection. The mean actual DK points of the 10 best legal
lineups per slate, candidate minus base; standard errors are across slates.

| Candidate | Lineup points | SE | Median | Slates ahead | Squared-error gain (SE) | 2018 | 2019 | 2020 | 2021 |
|---|---|---|---|---|---|---|---|---|---|
| CalPts' cell bias, from the season's earlier weeks | -2.28 | 1.54 | -0.60 | 39% | 0.19 (0.15) | -9.18 | 0.11 | -0.71 | 0.49 |
| The same, damped harder (K = 100, not 30) | -0.69 | 0.93 | 0.00 | 49% | 0.24 (0.10) | -3.27 | 0.42 | -1.58 | 1.53 |
| The cell bias of the other seasons | -0.57 | 0.88 | -1.33 | 42% | 0.27 (0.16) | -2.80 | 2.31 | -1.69 | -0.14 |
| Base and salary (ridge, other seasons) | -0.24 | 0.87 | -0.79 | 48% | 0.50 (0.18) | -1.29 | 1.55 | 0.11 | -1.26 |
| The same with implied total, total, spread, home | 0.00 | 1.28 | -0.43 | 43% | 0.51 (0.19) | -1.78 | -2.80 | 3.77 | 0.77 |

- A lower average error did not become better lineups in any row.
- The cell bias' loss is all 2018. Without that season it is zero.
- The result moves with the number of lineups: at 4 a slate the cell bias read -4.2 (SE 1.8), at 10, -2.3.
  Ten was the number written down first.

## 2026: CalPts against the plain average of its sources (`AggPts`)

Weeks 2-9 and 11-15, walk-forward (`model_use.plain_average_gains`):

- **Players:** CalPts' root-mean-square miss is 0.02 points better. A tie. The scorecard's "+0.49, Proven" is
  against TFFB alone, which the plain average beats too.
- **Lineups:** CalPts' ten best score 3.2 points less (SE 1.9). Week 12 alone is -18.

## What else was read on the way (scratch scripts, not kept)

- **Correcting Sleeper with Vegas lines, usage and matchup**, 123 weeks of 2020-2026, each season on the ones before
  it: a squared-error gain of 0.28 (z 3.5), about half a percent, nearly all at QB, and nothing on top of CalPts in 2026.
- **The Boom / Bust / Floor tables learned from Sleeper** instead of UM: pinball loss 0.45% better on 2026 (z 2.2),
  level on 2023-2025 and worse at QB there.
- **Projected ownership** as a signal beyond the projection, 2026: `CashOwn` nothing (z 0.0), `Own%` z 1.5.

## Limits

One source, not a blend. No ownership or cash lines exist for these seasons, so nothing here speaks to cash rate or
to GPP finishes. Players who did not play are left out on both sides. About a dozen variants were read in all, the first
four with the bar (2.5 SE) written down before any result.
