# The weekly workflow

The weekly grind, by phase rather than by tab -- each phase names which
tabs matter, the exact commands, what "done" looks like before moving on,
and what commonly goes wrong. For what a specific column or tab means,
see [SHEET_REFERENCE.md](SHEET_REFERENCE.md); for symptom-first
debugging, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

Not sure what to run next? Just run `dfs` with no arguments -- it shows
where you are in the week (sheet, sync freshness, pool/lineup counts) and
a numbered menu of the standard week, the step that fits right now marked
`>`. Pick a number and it asks for anything the command needs (the new
sheet's link, a contest CSV, a player name) rather than erroring. Below it, "More, by topic" groups every
other command (extras, bankroll and logins, simulator and model, sheet building,
repairs): type a topic's letter, then a number. Each line is printed next to its real command name so
you learn it as you use it. Typing the full command still works, and a
typed command with a required argument left off asks for it.

## How the week is worked today

**The Week page leads; the sheet is where you build.** (The week as a day-by-day script is [PLAYBOOK.md](PLAYBOOK.md); each day view opens with one line: what is done today, what is left, or that's everything.) The Week page (`dfs week serve`, or `dfs week page` for the
static file) is where each day starts: what is left to do today, what changed since you last looked, the money, and on Sunday the
lock screen (section 6). It points you at the sheet when it is time to act. You build on two tabs: **Player Pool** (who
is in the pool, with the numbers that decide it) and **Lineups** (the lineups you type, with `Issues` and the scoreboard).
Both are folded to the columns you build from; every other column is still there, one **+** away (section 3). The
Suggested tab is a starting point you copy from when you want one, never a choice made for you. The other tabs (Board,
Edge Finder, Slate Grid, EdgeRaw, Movement, Exposure) are reference you open when the page or a column sends you there.

## The standard week at a glance

This is what most weeks are -- **sections 1 to 7 below are the standard week**; everything else in this repo
(one-time sheet setup, repairs, the other commands) is reference you open only when you need it.

| # | When | Run |
|---|---|---|
| 1 | a new week starts | `dfs week new "<url-of-the-copy>"` |
| 2 | any time as lines/injuries move | `dfs sync` |
| 3 | research, pool, lineups | the Week page, then Player Pool and Lineups in the sheet (no command) |
| 4 | lineups are built | `dfs entries fill` (pick each entry's Lineup), then `dfs export -o lineups.csv` or `dfs entries fill --write` |
| 5 | gameday | `dfs sync --live`, then `dfs lineups late-swap` |
| 6 | after the games | `dfs week close --research` (reconciles Bankroll, keeps your DraftKings downloads and rebuilds Contests, **and** scores the week into Model Check; `--research` then runs the four scorecards, plus the monthly studies on a month's first close, into one report; the Week page's Tuesday view shows the close) |

Sections 8 (log ownership) and 9 (read Model Check) are optional extras. The full command list is in
[COMMANDS.md](COMMANDS.md).

## 1. Start the week

**Tabs:** none yet -- this points the CLI at a new sheet.

```
File > Make a copy of last week's sheet (or of the Template)
dfs week new "<url-of-the-copy>"
```

**Either copy works.** `dfs week new` says which one it was handed (a copy of last week's sheet shows Bankroll
ledger rows, last week's Results/Season row, or a "Week N-1" title; the Template has none of them). Every range
that holds last week's data (`weekly_reset.WEEK_SPECIFIC`: Lineups names, Cash/GPP markers and scoreboard, the Player Pool
add-a-player box, DK Upload, EdgeRaw's Pool, Exposure's Target, the Bankroll ledgers, Suggested, the Edge Finder,
the Board's Queue and Portfolio line, Stacks, the Contests decisions block and every synced tab) is reset, then
read back: if any cell still holds something, it stops there with the cell and the reason, **before
config.toml changes and before the sync**. On a copy of last week's sheet, Results and Season are carried by
label, the way `dfs week carry` does it: a blank cell is filled from the closed week, a cell that matches is left
alone, and a cell you edited on the new sheet is kept; each row is printed next to the closed week's. Your own
formatting on a copied sheet stays. `dfs week new "<url>" --reset-only --from "<closed sheet>"` is the test mode:
the carry, the reset and the read-back on that sheet only (no config.toml, no rename, no local files, no sync;
the closed sheet is only read, and the live, closed, slate and template sheets are refused).

**If it stops, run it again.** Until config.toml changes (near the end) it still points at the old week, and the
command says so and exits 1, also when you answer no. Every step can be repeated on the same sheet. What it printed
is in `data/logs/<time>-week-new.log` (`week close` keeps one too).

**A week that is already over is not synced**: the sources only have the current week's players. `--no-sync` leaves
the sync out for any week. A source that fails (an expired login) does not undo the setup: the last line reads "Week
17 is set up. 1 source failed: ... Fix: ...".

**A closed week's sheet is never written.** `dfs week close` records the week as closed; from then on every command
that writes, and the Week page, says "Week N is closed: run `dfs week new` first." Only the close itself, `dfs results
update` and `dfs contests update` still write to the week just closed, so a fixed bet can be closed again.

After the sync it rebuilds **Model Check** and **Contests** on the new sheet, so a copy does not open on an older
week's. Only the new sheet is written; if either fails it says so, names the command that rebuilds it, and carries on.

No need to rename the copy yourself -- `dfs week new` titles it "Week
<n>" for you (from the current NFL week; pass `--week N` to override).
It confirms before writing anything, including the title it's about to
set. It also runs `dfs doctor` against the new copy first (catches a
stale/malformed template before anything depends on it, and now checks
the title itself parses -- see below) and checks that Results and Season
can be carried (week labels and row formulas on the copy, labels on the
outgoing sheet; it stops before any write and names the fix, `dfs setup
results-layout`, if not), rewrites `config.toml`'s
`sheet_id`, carries Bankroll and Results forward from the outgoing sheet,
clears last week's lineups, rebuilds the Bankroll tab's STAKES block (your ROI by format and this week's
plan from the carried Weekly Budget and your `[stakes]` rules; `dfs bankroll stakes` does it by hand), blanks every synced tab AND every local
synced-data cache (so a source that fails on the first sync reads as
no-data-yet rather than a previous week's now-mismatched numbers), and
runs a full `dfs sync`. It then prints which saved odds snapshot the week's line movement is measured against, e.g. "Opening lines: Tue 9:30 am ET snapshot (after the previous week's last game)"
(or says it is using the current lines when none is older). After the sync it saves the new sheet's Lineups tab for the
Week page and rebuilds a Stacks tab from the data just synced, so last week's render is gone at once; neither ever fails the week.

**The opening lines.** Movement (`ImpliedMove`, `TotMove`, `SpdMove`, the Movement tab) is measured against the week's *opening* lines: the earliest saved `nfl_odds` snapshot that shows the new
week's slate, not whenever `dfs week new` happened to run (`store.opening_snapshot`). The odds source only ever shows the current slate, so the opening is on record only if the lines were saved
before the sheet was copied. `dfs odds snapshot` saves them (no sheet, no other source): run it on Monday or Tuesday morning, before `dfs week new`. There is no scheduled job; the Mac is not always on.

If the copy is somehow already titled `Week <n>` and `<n>` disagrees with
what `dfs week new` derives, it stops and asks rather than overwriting a
title that might have been deliberate -- pass `--week` to say which one
is right.

**Quote the URL.** A Google Sheets URL contains `?` and `#`, which zsh
(and some other shells) treat as glob/history characters rather than
plain text -- pasting one unquoted fails with something like `zsh: no
matches found: ...`. Quoting it (as above) always works. A bare sheet ID
(just the id segment, no URL at all) works too, quoted or not.

**Done looks like:** `dfs status` shows the new week's sheet title and
URL, and every source in the table reads "ok", not "never synced" or
"failed: ...".

**Commonly goes wrong:** pointing this at the wrong sheet. Always check
the title/URL a command prints (or run `dfs status`) before trusting
`config.toml` -- `sheet_id` is an opaque string, and a new one gets
copied every week.

## 2. Research

**Where:** the Week page first; then Board, Edge Finder, Slate Grid, EdgeRaw, Movement (once the slate is live).

```
dfs sync              # re-run any time through the week as lines/injuries/weather move
dfs sync --live       # gameday: odds/DK status/TFFB projections+ownership/weather only, prints what changed
```

Every sync also rewrites the **Edge Finder** tab (cash core and GPP upside per position with a reason and a verb on every row, punt plays, where
`CalPts` disagrees with TFFB, who inherits an out back's carries, every absent regular as context, usage trends, matchups (context only), and
the unproven context signals; your open/closed sections survive the rewrite). The final `dfs sync --live` after inactives (about 90 minutes before kickoff) is the one that
matters for the injury list. `CalPts` is **not** the default projection: it is tracked in Model Check.

One player in full is on the Week page: click any name for his drawer (projections side by side, ownership, his last five games game by game, matchup, this week's prop lines, the signals firing on him with
Model Check's record), and **+ Compare** puts up to four side by side, the best value in each row green. (The sheet's Player and Compare tabs were removed in November.)

Check Board first each week -- it's a landing view, five collapsible
sections: Slate shape (games ranked by total, with Fav/Spread/Pace/wind/shootout
flag), Queue (what changed since the last sync, pooled players only; one line when
nothing did), Pool check (pooled players whose numbers went bad, with a Set cell to
remove them), Pool summary (your pool right now: counts, what is missing to fill a
lineup, the portfolio odds, each pooled QB's stack, salary spread) and Stack
candidates (QB + WR1/WR2/WR3/TE1/RB1 for the highest-total games).
Slate Grid is the same slate one row per game instead of one row per
player, with each game's combined environment (GameEnv, Pace, PROE, Expl%) and, below the games, a TEAMS table: every team on
the schedule by implied total, with its pace, pass rate over expected, explosive rate, offensive EPA per
play/pass/rush, and the EPA the OPPONENT's defense allows (a high number is a soft defense, so green).
EdgeRaw, Player Pool and Lineups also carry five usage columns in the collapsed USAGE group beside Snap% --
Tgt%, WOPR, Rush%, RZ/G and HVT/G -- each over a player's last 3 games played and coloured against his own
position; hover any header for its definition. These are for you to read next to the projection, not inputs to it. EdgeRaw is where the real work happens: sorted by ValAdj
descending, colour scales on every decision number, a muted position
tint, banding to make one player's row readable across 23 columns, and a
visible sort/search arrow in every header cell (click one to sort by any
column, or search it -- Data > Filter views holds the saved presets).

### Props and ESPN: two shadow projections, and the credit plan

`dfs sync` also pulls two independent projections that are **tracked, not trusted yet**: ESPN's own (`EspnPts`, free, every sync) and
Vegas player props from The Odds API (`PropPts`, **500 credits a month**). Both appear on EdgeRaw beside `CalPts` and are scored in Model
Check's SHADOW SOURCES block from their first week; neither enters `CalPts` until it has 3 scored weeks.

A call costs one credit per market that returns data per game, in one US region (every book in it; naming fewer books does not
save credits). We pull six markets for the unstarted games on the DraftKings slate, so a full pull is about **6 credits a game, ~78**. The plan:

| When | Command | Credits |
|---|---|---|
| Saturday or Sunday | the **first** full `dfs sync` of the NFL week pulls props on its own: **one automatic pull per week**, later full syncs that week reuse it | ~78 |
| Sunday, game day | `dfs sync --live --props` refreshes **only games where a player's DraftKings status changed** since the last pull (a quoted player or a $5,000+ starter went Q/OUT/IR or came back); if none changed it says so and spends nothing | ~6 per changed game |
| Any other day | a full `dfs sync` leaves props alone and says so; `dfs sync --props` forces a pull | 0 / ~78 |
| Gameday final sync | plain `dfs sync --live` **never** spends credits | 0 |

**Budget guard.** Before any pull, the credits left divided by the NFL weekends before the monthly reset must cover that pull's worst case
(6 credits x games), otherwise the pull is skipped with a sentence saying so (it is a skip, not a failure, and nothing is spent). The reset day is
`[odds_api] reset_day` in `config.toml` (your account page on the-odds-api.com; yours is the 1st). Expected use: one ~78-credit pull a week
(~335 a month) plus a few refreshes, **about 400-450 a month**, and the guard keeps it under 500.

Props are not all posted on a Tuesday (a Tuesday pull costs credits and prices only a few players), which is
why the main pull is the weekend. Every pull logs `x-requests-remaining` (`data/raw/odds_props/credits.csv`), and
`dfs doctor` warns under 100. The raw responses are kept in `data/raw/odds_props/` and the key lives only in
`config.toml` (`[odds_api] key`, never committed). `dfs week new` never pulls props.

**Done looks like:** EdgeRaw has real data (not blank/zero rows), and
Board's slate summary matches what you'd expect for the week (right
number of games, no games missing from Slate Grid).

**Commonly goes wrong:** `dfs sync` failing partway -- it raises rather
than silently skipping a source, so a red `failed: ...` line in `dfs
status` means real, incomplete data, not a warning to ignore.

## 3. Build the pool

**Where:** the Week page first (Tuesday to Friday). **Tabs:** Player Pool shows the result.

**Build the pool on the Week page** (`dfs week serve`): **Best plays** on the Build view (the top players at
every price, by position), then **More › Board** and **Explorer**. Every player has a pool square (Cash / GPP / none), and "Your pool" has a starting-pool
button that adds a first batch to edit. A click writes the same `Pool` cell the sheet's dropdowns write, so
Player Pool follows. Lineups are built on Saturday (section 4).

**How good each number is** is on the tab: Player Pool's top row says it above each column (CalPts proven, with
its running record from the last close; vs Price proven, weak at TE; ValAdj proven, weak at WR and TE; Ceil not proven; Own%
is TFFB's and light on chalk), and every header's note on Player Pool, Lineups and EdgeRaw opens the same way.

In the sheet or the terminal there are three other ways to add a player, use any mix:

```
Set the Pool dropdown in EdgeRaw to Cash or GPP (use its header arrow
  to sort/search, or the "Pool picking" filter view, rather than
  scrolling 743 rows)
Type a name into Player Pool's own row 1 search box (live search against
  EdgeRaw's own Name column -- row 2 is the real header, blocks start below it)
dfs pool add "name" "name2" ...   # exact match wins; ambiguous names are
                                    # printed as candidates, never guessed
```

`dfs pool list` shows everything currently ticked, by position. `dfs
pool remove "name"` and `dfs pool clear` (asks to confirm) take players
back out.

**What Player Pool shows.** The tab is folded to the columns you build from (`dfs setup pool-columns`): Pool, Name,
Pos., Team, Opp., DK Sal, CalPts, vs Price, ValAdj, Ceil, Own% (TFFB's), Flags, Edge, Used and In. `GppOwn` and `CashOwn` are **not
on this tab**: they are on EdgeRaw behind the OWN group, and on the Week page. Everything else sits in collapsed column groups, one level deep: each zone (GAME, CEIL, MOVE, WX, USAGE) opens with the
single **+** on its label, and the columns between zones open with the + above them. Nothing is deleted; the folds are display only.

**Done looks like:** Player Pool's blocks show the players you meant to
add, at the position you expected, and the Overflow column (folded with
USAGE, far right) is blank for every block -- a non-blank Overflow means
you're over that position's cap and some picks are hidden, not dropped.

**Commonly goes wrong:** typing into Player Pool directly, anywhere other
than row 1's search box. Every other cell is fully computed (and
protected, warning-only) -- its "Edge ↗" column jumps straight to that
player's row on EdgeRaw, the fastest way to find and remove one (set
their Pool dropdown back to blank).

## 4. Build lineups

**When:** Saturday. **Tabs:** Lineups, beside Player Pool.

No commands needed -- this is done in the sheet (`dfs lineups suggest` gives builds to copy). Type names into column A
starting at row 2, one 9-player block per lineup (QB, RB, RB, WR, WR,
WR, TE, FLEX, DST) -- the dropdown there is a typo guard, not just a
search box.
The `Issues` column says what is broken (duplicate player,
OUT/IR/Q, FLEX order, over cap, incomplete; on a Total row also DST/QB and
RB/GAME, except on a small slate, where those two rules are off). The grey
`notes:` on the row under each Total are things to weigh, not faults (weak
for cash, missing chalk, overused).
The tab is folded to the 17 columns you build from (`dfs setup lineup-columns`); every zone opens with one **+** on its
label, like Player Pool.

**Done looks like:** every lineup block's `Issues` column reads OK, and
the salary-remaining row isn't negative.

**Commonly goes wrong:** a lineup that looked fine yesterday now shows
OUT/IR/Q in `Issues` -- re-run `dfs sync` (or `dfs sync --live` on
gameday) to refresh Avail flags before finalizing.

## 5. Enter

**Tabs:** DK Upload.

```
dfs entries fill            # lay out DK's entries on DK Upload; then choose each entry's Lineup there
dfs entries fill --write    # fill the slots and write upload_<timestamp>.csv (or `dfs export -o lineups.csv`)
```

Before that, if you want a starting point: `dfs lineups suggest` writes complete builds from your pool to the **Suggested** tab (the **Default cash lineup**: the top projection your pool and rules allow, with an OPEN SPOTS block naming its core, the players in 70%+ of the lineups within 1.5 points of it, and each slot where those lineups differ with 2-3 candidates as differences; its cash chance is a band, "lean: cash builds have cashed 14 of 25", never a percentage; on the served Week page a pick in an open spot or a core Play / Fade writes the rules box and reruns the cash build, `dfs lineups suggest --iterate --only cash`; and GPP builds in several shapes (a QB with one to three teammates of any position, with or without a bring-back; a stack holding a RB; a game stack; a stack with a RB and his DST; a contrarian stack; the title names the shape, the make-up and the identical entries expected, "DET stack QB+WR+TE + ARI bring-back · ~0.3 dupes") for every QB: two each, or exactly the number you ask for (`--gpp 15`, or `gpp 15` on Builds wanted), under your rules box, with every QB in at least one, none in more than 3 (`--max-per-qb`, `any QB: 3`) and no player in more than 60% of them unless you typed a cap; it says so when it had to loosen anything, and ends with how the builds spread; ranked by the Top 1% chance (`--rank share` discounts it by the identical entries expected), each at least 3 players
apart, FLEX on the latest kickoff), and **Lineup Tools > Copy builds to Lineups** asks which builds (`1,4,6` or `all`) and drops them into the empty lineups in order, telling you which went where and what did not fit. It never touches a lineup that has names.

**You decide which lineup goes in which contest; nothing is assigned for you.** Download DraftKings' entries file
(My Contests > Edit entries; the tool never fetches from DK) and run `dfs entries fill`. It finds the newest entries file
in Downloads by its header row (not its name) and says which, then lists every Classic main-slate entry on **DK Upload**
(Showdown and other-slate entries are skipped and reported): Entry ID, Contest Name, Contest ID, Entry Fee, the nine slots,
the contest's **Format**, a **Lineup** dropdown (L1..L20, the one yellow cell), and a grey **Suggested** pick with its **Why**.
Suggested is only a hint: the Cash-marked lineup with the top projection (the Default) for H2H, 50/50 and Double Up, GPP-marked lineups (best Top 1%)
for GPPs and multipliers, never the same lineup twice in one contest. It is never copied into Lineup.

Choose each entry's Lineup, then run `dfs entries fill` again (**re-running never overwrites a dropdown you set**, entries
are matched by Entry ID). It fills the nine slots of every entry you set from that lineup (the FLEX rule below; a player
whose game has started is never touched) and prints its checks: the same lineup twice in one multi-entry contest, a GPP
lineup in a cash contest or a Cash one in a GPP, an empty or incomplete lineup, and the entries with no Lineup (they just
do not go). The summary line reads like `27 entries: 24 set (20 H2H + 3 DU <- L1; 1 GPP <- L4), 3 blank`. Add `--write`
to write `upload_<timestamp>.csv` (DK's format) with **only** the entries you set that DK does not already hold, and upload
it on DraftKings. `dfs entries fill --dry-run` reports without writing the tab or a file; `--again` after a late swap
rewrites only the entries whose lineup changed.

**Before you enter: `dfs contests plan`.** It prints this week's plan by format (Showdown at most $5, N-max GPPs with
2,000+ entrants at most $10, the rest to double-ups, 50/50s, H2Hs and single-entry GPPs under 1,000 entrants, the total
within the Bankroll tab's Weekly Budget; `[contest_plan]` in config.toml changes the caps), last week against it, ROI and
effective rake by format and field size, and the H2H regulars to avoid. It writes no sheet; it saves the plan and the
**ledger** for the Week page (the first fold on Saturday and Monday: your ROI by format with a +/-2 SE bar, the rake,
plan and entered dollars by group, your H2H record against regulars). Information only: nothing caps or warns.
`dfs entries record` adds what you entered (`--h2h posted|joined|both` says whether your H2Hs were ones you posted or
joined; at a terminal it asks once), and `dfs week close` brings the record up to the closed week.

**By tier, not by list.** The same command (and the Week page) also splits the Weekly Budget by tier: A about 60% (H2H
at $1-$5, single-entry double-ups and 50/50s at $2-$25), B about 30% (single-entry or 3-max GPPs under ~2,500 entrants,
$3-15, min-cash 2x or better), C at most 10% and $15 (Showdown, big-field multi-entry), and what to avoid. These are rules
on a contest's format, fee, field, entries per user, rake and min-cash, so they hold when the lobby changes; Sunday
morning, look for late-released small fields and overlay. `dfs week serve` adds a drop zone: drop DK's entries file
at lock and it shows the spend so far by tier, and the week's plan, while you can still withdraw. (The five-field check
form was removed in the design pass, Removal F7: the tier rules above are the check.)

**The entry plan** (Week page, Plan K): this week's money by tier, which builds go where, and once `dfs entries record` has run, four checks on what you entered: GPP builds only in GPPs (a cash build in a GPP is a plain note), no contest over its entry limit (single entry, `[3 Entry Max]`, an H2H counts as one), spend by tier within the plan, and every entry has a lineup (the record now keeps the entries the file held empty). Each contest carries the same grey hint `dfs entries fill` uses (best Cash % / best Top 1%), labelled Untested. The **field's lineup and copies** block next to it says how many copies of each lineup to expect in each contest: close to the field is fine in cash, 5+ copies in a GPP is flagged (`dfs contests dupes` refits the estimate; `dfs week close` reruns it).

**At lock, after entering: `dfs entries record`.** Download DK's entries file again (Edit entries) once you have entered,
then run it: it records every lineup you entered, the contests it went into and the Suggested build it came from (8 or
more of its 9 players in one saved build of the week, any round) or "own", to `data/entered/<season>-wk<NN>.json`. With
no entries file it reads the Lineups tab (lineups only). `dfs week close` warns when the week has no record.
**After late swap, record again** (the normal path): download the entries file again and rerun it. It replaces the week's
record with the final lineups, says what changed lineup by lineup (`#4 (Double Up $5): WR Tre' Harris -> Malik Nabers`), and
keeps every version in `<season>-wk<NN>.history.jsonl` beside it, so the lineups from before lock are kept. A file downloaded
after lock reads as it is: DK marks a locked player `(LOCKED)` and shows no kickoff for a game under way, so the file is
matched to the week by its players' DK ids.

`dfs entries print` is for pairing by hand (or in a hurry at a lock): every built lineup as `Name (ID)` in DK's slot order
(QB RB RB WR WR WR TE FLEX DST) with its CalPts, ProjPts and summed Own% in front, printed and written to
`dk_lineups_<timestamp>.csv`, using the ids in the entries file's own player table. It needs no pairing, says which file it
used, never writes a sheet and flags (never moves) a started player. `dfs export` still writes DK's bulk-upload CSV from
the slots on DK Upload (rows with no lineup are left out).

**The Stacks tab** (right after Suggested, read-only) ranks every QB's stacks of one and two teammates, with and without a bring-back, by the simulated chance a lineup built on the stack lands in the field's top 1% against how much of the generated field plays exactly that stack; it is information, not a pick (Removal F8 took out the `BUILD` cue, its green row and the `Always use:` line; columns A and M stay, blank); `Top 1%`, `Lift` and `Lev` are shaded, and the COLOURS row under the title says what each colour means. It also lists the top 8 games (total, pace, how much of the field stacks them). `dfs stacks` rewrites it (about a minute) and a plain `dfs sync` does too; before TFFB publishes ownership (usually midweek) the field %, boom % and leverage columns read `-`. The track record in its second row is the retro of the weeks with big-GPP standings: it says whether the leverage ordering has beaten stacks picked at random, and until it clearly has, the header says "weak signal" or "untested". Rerun the retro after each close with `dfs stacks --retro`.

**See your lineups against the field.** With lineups typed on the Lineups tab and each marked Cash or GPP, open the Week page's **More ›
My lineups** (also at the bottom of Build and Lock): one row per lineup, a dot against the field's middle on points, ownership and players
under 5%. The Close view shows the same GPP lineups after the games.

**Iterating on Suggested.** The tab is a working copy: set each build's decision (`Keep` -- the blank default --, `Rebuild`, `Drop`, `Vary N`), tick the lock (🔒) beside players who stay, or type another name over a player (it counts as a lock and turns green; an illegal name is refused and the build is left as it was, with the reason under it), fill the rules box, then run `dfs lineups suggest --iterate` (about 15 s when most builds are kept, up to two minutes for many new GPP builds: kept builds are only rescored, rebuilt and new ones are searched). The tab lists kept builds, then rebuilt, then new ones, and each build carries a one-line note of what changed. Every run is a round (the History block under the builds, and `data/suggest_state/<week>.json`); `dfs lineups suggest --round N` brings round N back as a new round. A plain `dfs lineups suggest` builds from scratch and replaces the tab. **Rules box** (eight typed lines above the builds; items separated by commas, semicolons or line breaks; a name is a full name or any part that matches one player): `Always use` (`Bijan, Nacua`: every new or rebuilt build holds them, unless the locks leave no room), `Never use` (`Kyren`; on either line `cash: Name` or `gpp: Name` limits an item to that kind of build, which is what the Week page's Play / Fade write), `Max exposure` (`Stafford: 4`: in at most 4 GPP builds and new ones are steered to reach 4; `>= 3`: at least 3; `more Stafford`: no cap, preferred; `any QB: 3`: no quarterback in more than 3), `Stack rules` (`LAR: no bring-back`, `DET: QB+RB ok` = DET stacks must be exactly that make-up, several allowed on separate items, `no stacks from GB`) and `Builds wanted` (`cash 3, gpp 8`; blank = as many of each as the tab holds, an empty tab 3 cash and 8 GPP). An item it cannot read is printed and written under the builds, never guessed. Three more lines are your own view of the slate: `Adjust` (`Nacua +2`, `Kyren -15%`, `Stafford 24`: your projection, MyPts), `Ownership` (`Kyren 40%`) and `Build rules` (`min unique 2`, `max from one game 5`). Adjust and Ownership count everywhere you look (every run of `suggest`, `late-swap`, the simulator's field) and never reach Model Check; the notes under a build say which players in it are yours.


`dfs export` also applies the **FLEX rule** before it writes the file: the FLEX slot holds whichever of its position's players kicks
off last (RB beyond 2, WR beyond 3 or TE beyond 1), so it stays open to a swap the longest. It swaps two names in the exported rows
only (the sheet is not touched) and prints what it moved ("Moved Puka Nacua to FLEX (plays SNF), Cooper Kupp to WR"). A player whose
game has started is never moved, and a tie or a missing kickoff leaves the lineup as it is. In the sheet, the Lineups `Issues`
column shows the same advice on the FLEX row, and **Lineup Tools > Fix FLEX order** applies it to every lineup (it asks first).

**Done looks like:** the exported CSV's row count matches the number of
lineups you actually paired, and DraftKings accepts the upload without a
validation error.

## 6. Monitor

**Where:** the Week page's Lock view; Lineups and Movement on the sheet.

```
dfs sync --live              # re-pull odds/DK status/TFFB projections/weather, gameday only
dfs lineups late-swap         # who's still swappable, and the best swaps for them
```

**The Week page's Lock view** is the one page for these last 90 minutes (below, "Before lock"): what changed
among your players, the inactives with their pivots, which lineups still have open slots and the best change from the
last `late-swap` run, and the checks before lock. The sheet's Cockpit tab did this until December 2026 (removal F10);
nothing writes it any more, `dfs doctor` lists it as retired and you delete it by hand, template first. The page's "best
change" lines are from the last `late-swap` run and say when that was, so run `late-swap` (add `--refresh-injuries` once
news breaks) before trusting them.

Kickoff times are read as Eastern time (TFFB's `GameStart` is Eastern wall-clock time, not UTC); a player locks at
his own game's kickoff, and one whose game starts later still shows as swappable.

For each lineup with an open slot, `late-swap` then suggests, in this order: **(a)** the best full re-fill of all
the open slots together, **(b)** the best 2-for-2 swaps (an expensive RB and a cheap TE out, a mid RB and a better
TE in), **(c)** the best 1-for-1 swaps per open slot. Every suggestion stays under the $50,000 cap (the locked
players' salaries count), respects the roster slots (FLEX takes an RB, WR or TE), never puts a DST against your
own QB or a second RB in one game, and never moves a locked player; it shows who goes out and in, the points
gained, the salary left and a note when it adds or breaks a stack, bring-back or DST/RB same-team pair. Ranked by
`ProjPts` (`--metric AggPts` for the other), never Leverage. Candidates are the players in your Player Pool whose
game has not started; `--all-players` also searches the rosterable pool. If nothing beats the lineup it says so.

Each swap also shows what it does to the lineup's chances, from the lineup simulator (`docs/SIM.md`): `P(cash)` and `P(GPP)`
are the change in percentage points, beside the projection gain. `--goal cash` (the default) ranks the swaps by the change
in P(cash), `--goal gpp` by P(GPP), projection gain breaking ties; the search keeps four times as many candidates as it
shows, so a swap that wins on probability but not on projection can surface. The lines move with the slate: P(cash) is
measured against the double-up cash line (the field's average score plus a small margin, from projected ownership) and
P(GPP) against the top-1% line (the field's average plus about 63 points; `docs/SIM.md`, "Relative lines"). Before
ownership publishes, or with `--fixed-lines`, they are the old fixed lines (the median of every typed `Cash Line` in
Results this season and `[sim] gpp_target`, default 190); the top of the output says which.

**Optional, Sunday about 1:30 pm ET: score against the real field.** After the 1 pm lock, download a contest's standings
by hand (DraftKings > the contest > export full standings; your biggest GPP, and a Double Up for the cash line) and run
`dfs lineups late-swap --field auto` (or `--field <file>`, repeated for two). The export holds every entrant's lineup,
its points so far and each player's real %Drafted, so the swaps are scored against the line that field is heading for:
the cash line is the score at the last paid place (a Double Up pays about 45%: the median of your logged Double Ups),
the top line the score at the top 1%, per simulated draw, with the games already played known and the rest drawn. The
output and the saved run (on the Week page) say `field: real (<contest>, exported <time>)` or `field: projected`; the
players' `Own%` is the contest's real one for that run. `auto` takes the newest live exports in your Downloads folder
from this week and says which; the entries file there tells it each contest's format (without it one file sets both
lines, and the output says so). Without `--field` nothing changes. It is information, not advice: the back-test
(`docs/RESEARCH.md`; the script was removed after it ran) says how much it was worth in Weeks 4-6. On a live state (`--field`, or the live default once games are on) each GPP lineup also prints where it stands on the top-1% line (`top 12%, 18 pts behind the top-1% line`) and each of its swaps is headed LEVERAGE (the players in are less owned: it gets more different), HOLD (more owned: it gets on chalk) or EVEN; the ranking is still the change in Top 1% (`docs/SIM.md`, "Late swap by position").

**Live by default (no download).** Once a game has started, every `dfs lineups late-swap` takes every started player's points so far from
ESPN's public box scores (the same public site as `--refresh-injuries`; nothing from DraftKings) and the share of each game
left from its period and clock, and scores the swaps against the projected-ownership line on that state: the games already
played are known, the rest simulated. That is where the back-test found the swap gain (the real field mostly sharpened the
line itself). The points are DraftKings scoring applied to the box scores and matched the real Weeks 4-6 points for 99% of the
players who scored (a two-point conversion and a defense's blocked kick can be a couple of points off). The output, the saved
run say `field: projected + live scores (ESPN, read <time>)`. If ESPN cannot be read, or ownership is not out
yet, it prints `LIVE SCORES UNAVAILABLE` in red, scores on projections alone, and the saved run says `field: projected (live
scores unavailable: ...)`. `--state projected` ignores the games played on purpose (the old default); `--field` replaces the
live state with the real contest export. Before the first kickoff there is nothing live to read and it says so.

**`dfs sync --live` is safe at any time on Sunday.** Every sync merges each feed with the last saved copy first
(`sync_guard.py`): a player whose game has started keeps his last pre-kickoff values in every column, a row a feed drops is
kept, a column never loses more than 3 values at once, and when DraftKings moves on to a later slate after the 1 pm lock the
main slate stays (only the unstarted players' Status is refreshed, by name). Each kept value is printed under the sync table.
Late swap itself never syncs: it reads the last sync's EdgeRaw (`data/current/edge.csv`) and ESPN directly.

**What changed, and when: the news change log.** Every sync (plain and `--live`) appends what changed since the sync before it
to `data/news/changes.csv`: a player's status, each source's projection, CalPts, ownership, and each team's spread and total, one
row per changed value with the time the sync saw it. `dfs lineups late-swap --refresh-injuries` adds ESPN's escalations. Nothing
in the file is ever rewritten. `dfs news changes` prints the week's status changes (`--field all` for everything, `--player` for
one name); `dfs news backfill` loads the file from the saved snapshots. Nothing on the sheet reads it; the Week page's Lock view does.

**Before lock: the Week page's Lock view.** The page's tabs are **Build**, **Lock** and **Close**, each named with the slate's
own day (on a Sunday slate Sat · Build, Sun · Lock, Tue · Close; on Thanksgiving Wed, Thu and Fri; Close is Tuesday on the main
slate and the day after the last game on a secondary slate). On the slate's game day the Week page (`dfs week serve`) opens on
**Lock** (Build and Close stay one click away). The status line reads Lock · News (changes since your build) · Lineups
(the OUT / D / Q players in a lineup, and which lineups) · Swaps open · Entered, with **Record** beside it. Under it the day's one
line: what is done (✓) and what is left (○), then "That's everything" when nothing is. The cash card sits on the right. Then, in
order:

1. **Your lineups**: every lineup on the Lineups tab, one row each: its Cash or GPP mark (or "not marked"), the quarterback and his
   stack, how many of nine players are in, the salary left, and anyone in it OUT, Doubtful or Questionable. Amber when a lineup
   is unfinished or unmarked.
2. **Chalk your cash lineups lack**: every 30%+ CashOwn player in the latest sync missing from at least one lineup marked Cash, a
   column per cash lineup. Information; no button.
3. **What changed since your build** (since the build your lineups came from, else the evening before): the high-priority inactives
   first (any OUT / D / Q player in a lineup, the Default or your pool, listed while he is there whatever the time of the change),
   then the moves that have a better swap, sorted by the points at stake; the rest of what moved is one "No action needed" fold.
   A player whose news reaches a lineup only through his teammates says so. It reads the Lineups tab fresh on each refresh, so
   rebuild as often as you like; you never need to record entries for it. **Swap** (only when there is one) records your choice
   and shows the swap to make on DraftKings, **Keep** and **Later** record that you saw it; none of them writes the sheet.
4. **Before lock**: the checks, one line in all when nothing is wrong.
5. **Late window**, folded to one line (your players in later games and what could still swap).

Every late-swap run is also kept in `data/cockpit/late_swaps.jsonl` (the folder keeps the retired tab's name).

After `dfs sync`, the **Lineups** tab also shows `Typical`, `Big night`, `Cash chance` (the Week page's band and record,
never a percentage) and `Top 1%` (a dash on a lineup marked Cash; the chance of the top-1% line;
green at 2% or more) on every built lineup's Total row (set its Cash/GPP marker in column A) and a
portfolio line (first lineup's `Remaining` row): the chance at least one lineup cashes, the expected number that cash and
the chance at least one reaches the target.

Movement (once populated by a sync) lists each team by how far its
implied total has moved since the week started, with kickoff in Eastern time,
its top players and a sentence on what the move means -- a big shift is
worth a second look at anything you built around that number.

**Done looks like:** `dfs lineups late-swap` shows no unexpected locked
starters you meant to swap, the Week page's Lock view has no swap left open, and every DK Upload entry has a Lineup picked.

## 7. Reconcile

**Tabs:** Bankroll, Results.

Before you run it, in DraftKings: **My Contests > History > export** (the contest-entry history), and on each contest's results page
**export full standings** for the contests you want to learn from. **DraftKings only serves a contest's standings for about two
weeks, then sends an empty file**, so grab them on Monday or Tuesday; they cannot be backfilled.

```
dfs week close --research
```

It first lists any bet with a blank `Won` (it carries on; that bet counts as open), then prints each step as it starts and how
long it took, and ends with the steps slowest first. Changed something on Bankroll afterwards (a boost, a promo, a late bet)? `dfs week close
--money-only` brings Season up to date in seconds.

`--research` is the Monday option: once the close is done it runs the four scorecards (a minute or two; they carry one more line per
change in use: the CashOwn double-up field and, once any is on, the CalPts residual step, each against the old way, saying so when it has
not beaten it over its last four weeks) and writes ONE report,
`docs/research/weekly/<season>-wk<NN>-close.md`, plus a 15-line summary to paste to planning. On the first close of a month (or with
`--monthly`) it also runs the monthly studies after them (research refresh, the stacks retro, the plays model's calls and their
Flashback bans; under 45 minutes). Leave it off for a close on its own.

**After the games: the Week page's Close view.** After the close the Week page opens on **Close** (`#close`; Tuesday on the
main slate, the day after the last game on a secondary slate; Build and Lock stay one click away). The status line reads Week net · Cash (x of y double-ups) · Scorecards · Next. Then, in order:

1. **The week, closed**: one sentence (your double-up points against the cash lines, how many cashed, the share of the field you
   beat, the week's net) with **the one thing worth changing** (usually nothing) directly under it.
2. **What decided it**: the five players who most separated cashers from the rest, their cash ownership predicted → actual, each
   tagged you had him / a choice / variance.
3. **You against the nearest build**: this week and the season ("too few to call" under 12 weeks).
4. **Scorecards**: the four tiles (edge at lock on paper, avoidable errors, calibration gap, cash percentile), then the four models
   (projection, ownership, calibration, edge at lock: Proven / Not proven / Overstated / New).
5. **The ledger** and 6. **the decision log**, each folded to one line; on the served page one tap gives a decision its reason.

The side adds **Next**: say "start week N" with the new sheet's URL. Information only: nothing on it blocks, warns or writes a
sheet.

**The stale notice** (every day, under the header) is one line: the most urgent thing that is out of date and what to
say to fix it ("sync", "late swap", "season sync"), "+N more" when there is
more; a build older than the last sync is on the Builds tile instead, with **Build again**; click it for every sentence. Amber; grey when the only thing is a source that has not published yet.

With no `--csv` it uses the newest history export in your Downloads folder (found by its header row, `[contests] downloads_dir` changes
the folder) and says which file. `--csv <file>` still works.

Exports your DK contest history, classifies Cash vs GPP results, and
appends them to Bankroll -- never touching the summary figures or
anything outside its configured rows. Results (a season-long log, not
reset week to week) auto-fills `Week`/`Cash Pts`/`H2H Entered`/`H2H Win`
from the same export, sorted into NFL weeks by each entry's own contest
date -- a full-season export backfills every past week it has real data
for in one pass, not just the current one. `Cash Line` and the team-
colour columns stay yours to fill in by hand.

**Then it learns from your contests** (`docs/CONTESTS.md`). It keeps a copy of the history export in `data/raw/dk_history/`, merges it
into the durable log `data/contests/contest_log.csv`, moves new standings files out of Downloads into `data/raw/dk_standings/` (an
empty file is reported and left), reads them (score profiles, how the fields build, the actual ownership into `data/ownership_log.csv`),
fills a **blank** Results `Cash Line` from the GIANT $25 Double Up's standings (a value you typed is never changed) and rebuilds the
**Contests** tab. It never fails the close. `dfs contests update` does just this part.

**Then it scores the week's projections.** The close finishes by running `dfs results update`, which compares
every projection with what actually happened and rebuilds the **Model Check** tab (section 9). nflverse posts
a week's stats a day or two after the games, so if you close early it prints "stats not published yet" and carries on --
run `dfs results update` later and the tab fills in. It never fails the close.

**Then, if you want the research reruns:** `dfs research refresh` (offline, about two minutes, no sheet; about 15 more
the first time after a close, for the curse study's builder runs) reruns the teammate-bump race, the ownership
shadow's scores, the ESPN / props shadows, the contest retro, the optimizer's-curse study and the calibrated
double-up Cash % offset (its block
says when `[sim.lines] calibrated_cash_offset` has earned turning on) with the weeks closed so far, and writes
`docs/research/weekly/<season>-wk<NN>.md` (gitignored): one block per study with its headline numbers, the bar it
must clear and what changed since last week's report. A study that breaks says so and the rest still run.

**Or, to test a way of building against your own contests:** `dfs backtest` (offline, no sheet, about six minutes for
four weeks) rebuilds the weeks with standings from what was known at the lock, puts the builds into the contests you
actually entered, pays them against the real fields and prints the result beside your own lineups in the same
contests. `--settings <file.toml>` tries a different way of building (a rules-box line, a rank, a named switch) and
`--compare <baseline.toml>` prints the paired difference with its standard errors and weeks won. Your real pool is
saved at every `dfs sync` and `dfs lineups suggest` (`data/pools/`), so from Week 7 on it builds from what you picked.
Four or five weeks of real fields is thin: the report says "not proven yet" until a change wins by more than two
standard errors and in most weeks.

**Done looks like:** Bankroll's running total moved by the amount you'd
expect from the week's actual results, and Results' row for the week you
just closed shows real `Cash Pts`/`H2H Entered`/`H2H Win` numbers.

**The learning loop** (Week page, Plan K2; `dfs week close` runs `dfs week review` for you). On Monday the page opens **What won last week** (on Tuesday it is one line below the Close view, open on a click): each contest type's winning lineup and its last paid place (points, ownership sum, salary left, stack shape), how the whole field built (QB stacks, bring-backs, salary left, a RB in the FLEX, the top stacks) and your lineups beside it. **Last week** carries the **process scorecard**: spend by tier against the plan, the chalk Play / Fade answers against what you played, and every lineup that differs from its nearest build with the points it cost or gained, plus the season line ("your overrides against the model: +X / -Y points over N weeks"); the same lines are in the close output. **Exposure against the field** compares your GPP entries with GppOwn this week and with the actual ownership after the close. **How good are our numbers** (every trust chip links to it) holds CalPts against TFFB by week, the Cash % the builds showed against how often they cashed, and each signal's record. Tuesday to Friday the **salary watch** lists players $300+ cheaper than last week whose snaps or targets held steady.

## 8. Log actual ownership (optional -- a standalone record, not a calibration pipeline)

**Files:** `data/ownership_log.csv` (local, gitignored -- never leaves
your machine).

For each contest you want in the log, download that contest's own
"export full standings" CSV from its results page on DraftKings (a
per-contest file, `contest-standings-<id>.csv` -- not the account-level
contest-history export Reconcile uses above), then:

```
dfs ownership log --csv <contest-standings-file.csv>
```

Logs every player's real ownership % in that contest (summed across any
roster-slot split DK's export tracks separately, e.g. a player used at
both `RB` and `FLEX`), keyed by contest so re-running the same file is
safe. Pass `--week N` for anything other than the current week -- this
export has no date of its own, unlike the contest-history one. This is
file-based on purpose (an automated per-contest fetch was investigated
and deliberately not built -- see `ownership.py`'s module docstring);
there's no requirement to log every contest. **The ProjOwn-vs-actual
calibration this was originally meant to build toward is dropped** (Week
3 follow-ups, Item 3, 2026-09-23 -- see `docs/planning/PROMPT_DATA.md`'s
7.8 entry and `docs/planning/ROADMAP.md`'s "Deliberately not doing"
section): it needed a hand-logging volume Sam isn't going to do without
automation, and the automated path stays off over real account risk. Log
a contest here if you're curious about it on its own terms; nothing
downstream is waiting on it.

**Done looks like:** the command reports how many players it logged and
how big the contest's field was; nothing on the sheet changes.

## 9. Read the Model Check tab (optional -- it builds itself)

**Tab:** Model Check (after Results). **Command:** none needed -- `dfs week close` rebuilds it; `dfs results update
[--week N] [--all]` rebuilds it on its own.

It scores every projection against what actually happened, for every completed week so far, and is rebuilt from
`data/results/` each time (nothing on it is typed). Read it top to bottom: **Ceiling** (how often a player beat
his published ceiling -- near 15% means it is roughly an 85th percentile), **Projection accuracy** (bias:
negative means the projections ran high; MAE; calibration slope; Spearman, which matters most for DFS because
it is about ordering players), the **Projection Race** at the top (TFFB, AggPts, the calibrated `CalPts` and UM as its own row, judged on weeks they never trained on -- this is the table to read before deciding whether `CalPts` should be your default projection), **Reliability** (do `Hit3x%`, `Boom%` and `Bust%` come true, by decile), **ValAdj** quintiles (do the players it points at beat their salary), **Sources
compared** (TFFB vs Sleeper vs FantasyPros vs the average), **Salary multiple** (does a projected value of 3+
actually reach 3x salary), **Flags**, and **Signals** (`FADE↓`, `USAGE↑/↓`, `INJ+`, the matchup groups and an unflagged baseline per position, each with n, the mean miss and a hit rate). Every row shows n; **a muted italic row is "thin" (n under 30): read it
as "not enough data yet".** Hover any header for its definition.

Each projection is the last TFFB snapshot before that player's own kickoff, and `ValAdj` and flags are recomputed
from the archived raw data with today's code, so old weeks are judged by today's rules. It reports; it never
changes a threshold or a flag -- that is your decision after several weeks. The definitions behind every
number are in [CALCULATIONS.md](CALCULATIONS.md).

**Done looks like:** the status line shows the weeks scored and a high "joined" percentage; players it could not
find are listed in `data/results/unmatched_<season>_wNN.csv` (mostly backups who never recorded a stat).

## A second slate in one week: Thanksgiving, Saturdays, Christmas

Some weeks have a second Classic slate you may play beside the Sunday main slate: Thanksgiving (a Thursday),
Saturdays late in the season, Christmas (a Friday). Each is a **slate key** named by its day (`thu`, `sat`,
`fri`); the main slate is `main`, the default, and nothing about it changes.

**Set it up once a week it happens.** Copy the template in Drive and name the copy "Week <n> <name>" (e.g.
"Week 12 Thanksgiving"; a plain "Week <n>" is the main slate's and is refused), share it with the service
account as an Editor, then `dfs week new --slate thu "<url>"`. That checks the copy (`dfs doctor`), writes
`[slates.thu] sheet_id` and `week` to config.toml (the main slate's `sheet_id` is never touched), carries the
bankroll, Results and Season forward from the sheet right before it by date (Week 11's for Thanksgiving),
gives its Season tab its own row ("12 Thu"), clears the copy's ledgers and lineups, resets its Suggested and
synced tabs and clears the slate's local copies.

**Run it like a main week, with `--slate thu`:** `dfs sync --slate thu` (the largest Classic draft group whose
games all kick off on that week's Thursday; props are never pulled for it), `dfs lineups suggest --slate thu`,
`dfs entries record --slate thu`, `dfs lineups late-swap --slate thu`, `dfs export --slate thu`, `dfs week serve
--slate thu` (its own page, beside the main one: "Week 12 · Thursday slate", its day views timed off its own
first kickoff; the page's chat and buttons stay on that slate). `dfs status --slate thu` and `dfs doctor --slate
thu` check it. Everything it writes goes to its own sheet and `data/slates/thu/`; the main slate's files never
move and are never read by it.

**Its own money.** Every slate is a ledger of its own, in date order: Week 11, then Week 12 Thanksgiving, then
Week 12 main (`slate_chain.py`). Each has its own Bankroll tab, its own Season row and its own close, and each
sheet's Starting Bankroll is the previous slate's Ending Bankroll. The weekly budget is each sheet's own (its
Bankroll tab's Weekly Budget), and each slate's page shows its own entries against its own plan.

**The close, one per slate.** `dfs week close --slate thu` (add `--research` as on Monday) is a full close, the
same steps as the main one, all on the Thanksgiving sheet and `data/slates/thu/`. It books the entries whose
contest is a Classic one starting on that slate's day into the Thanksgiving sheet's Bankroll, Season row and
Results row (both "12 Thu", inserted between 11 and 12), keeps its DK files (its standings apart, in
`data/slates/thu/raw/dk_standings/`), scores its players once that day's games are final (`dfs results update
--slate thu`: only players kicking off that day, so Sunday's never count), and runs its cash post-mortem, edge
at lock, its four scorecards and you against the build, its spend against its own plan, Model Check on its
sheet and its Close view on its page. The main `dfs week close` leaves those entries out (each entry
is booked once, in one ledger; a Showdown played on a secondary slate's day, Thanksgiving night's included, goes to that
slate's ledger) and first re-reads
Thanksgiving's Ending into Week 12's Starting Bankroll and its Season and Results rows into Week 12's tabs.
`--slate thu` is refused when the week being closed is not that slate's week, or that week's main slate is closed:
close the slate first. The main close warns at its start when it was not, and carries on.
`--research` writes its own report, `docs/research/weekly/<season>-wk12-thu-close.md` (`dfs research close-report
--slate thu` reruns it): the weekly scorecards only, since the monthly studies refit main's models.

**Every record is tagged.** Each file a slate's close writes is its own, under `data/slates/thu/` (the
post-mortem, edge at lock, the scorecard, the ownership log, the scored table, the decision log, ...), and every
row in it carries `SlateKey` = `thu`. The account's one contest log (`data/contests/contest_log.csv`) gets a
`SlateKey` column too, each entry tagged with the slate whose ledger it is (`main` or `thu`) and never retagged.
Main's files keep their paths and columns.

**The fitted models are main's.** The calibration, Model Check's own fits, the double-up line, the copies
estimate, the ownership fit and the calls weights fit on main slates. A slate's close reads them and says it did
not refit them. `[learning] fit_secondary_slates = true` in config.toml adds every secondary slate's scored
players to the scored-table fits (calibration, Model Check, the ownership refit) and lets a slate's close
refit the double-up line and the copies estimate; those two, the ownership fit's contest table and the calls
weights still read main's standings only, one week at a time.

**Set Week 12 main up first if you like.** Its start is then Thanksgiving's start; once Thanksgiving is closed,
`dfs bankroll carry` re-reads Thanksgiving's Ending into Week 12's start (with a read-back; `--dry-run` shows it
first), and the Week 12 main close runs it on its own anyway.

**Every command takes `--slate`.** Only the season-long commands (`dfs season`) and the logins (`dfs auth`)
have nothing to do with a DraftKings slate, and refuse it (and `DFS_SLATE`) before they run.

**If anything fails, play it by hand:** build on the slate's sheet (or in DraftKings) yourself; the main slate
is untouched either way.

**A small slate** (4 games or fewer, by its draft group: Thanksgiving, Saturdays, Christmas and every playoff slate,
a playoff Sunday's main slate included; `[small_slate]`). Its sync takes TFFB's own slate for its day (pending until
TFFB posts it, usually two days before), and the page's header says "3-game slate" with one line on what changes:
chalk is the slate's own top 10% of double-up ownership instead of a flat 30%, the cheap-pair rule and the builders'
one RB a game / no DST against his QB are off (the pair is still flagged), the cash line is "not calibrated" (it was
fitted on main slates), and each GPP build's copies and salary left are listed. The math is in `docs/CALCULATIONS.md`
"Small slates".

**Saturdays, Christmas and the playoffs.** A Week 15-17 Saturday is `--slate sat`, Christmas `--slate fri` (2026: Friday
Dec 25). In the playoffs every day is its own small slate: the Sunday is the main slate (no `--slate`), Saturday is
`--slate sat`, a Monday `--slate mon`; the tool's week stays "Week 18", and the sync works out the playoff round from the
date. The sync picks the day's largest Classic draft group and never guesses: if two fit equally it stops and lists them
(put the one you are entering in config.toml as `[draft_groups] main = <id>`, or `sat = ...`); a Showdown-only day (the
Super Bowl) says there is no Classic slate. Every small slate's close adds a row to the small-slate scorecard (TFFB's
ownership against ours, how often your lineups were duplicated, the double-up line against the field mean, the cash
rate); the close report shows one line per slate size, and nothing is fitted on it until there are three.

## The Week page as an app: `dfs week serve`

`dfs week serve` opens the Week page on this Mac only. Four words across the top are the week:

- **Build**: the slate eight ways (Value, Map, Ownership, Workload, Games, Stacks, Models, Table), sharing one pool and one set of
  filters. **C** and **G** beside a name put him in your cash or GPP pool on the sheet, in one press. Press any player or game and
  his details open on the right; **Who is out** is the news team by team.
- **Lock**: your lineups from the Lineups tab, what needs you first, and who fits a spot. A swap here is a plan: make it on your
  sheet, press **Check the sheet**, and the page checks it off.
- **Close**: the season by week; press one for what happened and why. Color Wars has its own section, out of your real results.
- **Models**, one of Build's views, has every list the tool makes itself: **Cash** (the last build's core and open
  spots, the chalk, the plays model's calls), **GPPs** (upside, targets, under-owned, over-owned) and **Signals**.
- **Find** (press `/`) takes a player, a team or a page, however you put it: "cash core", "bankrol", "jsn", "whos hurt". It
  makes lists too: "cheap receivers", "WRs under 5k", "expensive backs in my cash pool". Enter takes the top one. More, Glossary starts with
  the whole list of where everything is.
- **More**: Builds (your rules, and the nine most of the field will play), Contests, Bankroll, Leagues, Sources, Glossary and Run.

**Old page**, at the top right, is the page before this one, with every view it had; the rest of this section describes it.

**Ask Claude** opens Claude Code beside either page. Ask in the chat instead of
switching to a terminal (the **Ask** buttons put a step's phrase in the box); a call that needs approval appears in the
chat as Approve / Deny with exactly what will run. The **Run** card has a button for every command, with live output, a
Stop button and a history; `week new`, `week close`, `lineups clear`, `pool clear` and every `setup ...` need the command
typed out first, and a closed week is read only. Commands that write take `data/.run.lock`, so the chat, the buttons and
a terminal session cannot write at once (the second is refused and told what is running). Drop DK's entries file at lock
and the history export and standings at close on the drop zone; they are filed into Downloads, where `entries record` and
`week close` look, and the page offers the matching command to run. `dfs week page` still writes the static file.

**Build changes with the day.** Before the slate's build day (Wednesday to Friday) it opens on **Your pool** (the counts, who is
Questionable or OUT, the widest gaps from TFFB, your stacks) and **The data likes** (names at 8 CalPts or more, and every defense
that qualifies, most owned first: a check for someone you forgot, no better than your own picks so far); the chalk is one folded
line, "Early chalk guess", and so are the open spots and cash core. On the build day it opens on **Chalk you're not on** (45% and up
"Chalk", 30 to 44% "Likely", 20 to 29% one "Maybe" line, each with how often it was right over six scored weeks), **Open spots** (a gap of a
point or less says "tie"; how many of the near-tied lineups each player is in) and the **Cash core**, with the data likes folded.
The **cash card** on the right shows the Default until you mark a lineup Cash, then yours beside it: only the players who differ,
both totals, and what your own edits have been worth this season (no verdict under ten weeks).

**Colour means one thing.** vs Price is green above 0 and red below; CashOwn and GppOwn are orange from 20% up; Questionable is
amber, Doubtful and OUT are red. No other number is coloured.

**What the page writes itself.** Three things, all on the week's sheet (`--sheet-id` points it at a test copy): a
player's **Pool** cell (the square beside every name, and the Cash / GPP / none control on the board, Explorer and drawer: the same EdgeRaw
cell as the sheet's dropdown), a **decision** (Play / Fade on 30%+ double-up chalk writes `cash: Name` on Suggested's
Always use / Never use; the GPP stack writes `more QB`, `more Mate` on Max exposure; "Line up a pivot" on a
Questionable star offers three healthy players at his position within $800 and puts the one you pick in the pool as
Cash; Wait for news writes nothing; each answer has Undo), and **Add the suggested starting pool** (Value and Cash core
as Cash, Upside as GPP, nobody already pooled is changed; it asks first). Every write finds its cell by
header, re-reads it and refuses if the sheet changed since the page showed it (the page then shows what the sheet
holds), writes one batch under the run lock, reads it back and logs a line to `data/week/edits.log`. A closed week is
read only. The next build reads the rules box as always (**Rebuild cash**, on the page, for the cash ones).

**The views (Plan O2).** Under the brief a bar picks what the page shows: **Overview** (the default: one row per
position with the top value, the cash plays and chalk, the best GPP leverage and the top injury fallout, the
slate's top 3 games, your pool by position, and the day's sections below), **Board & Explorer**, **Usage** (snap share,
targets, target and air-yards share, WOPR, red-zone looks, carries, a five-game trend line against the season, two
scatters per position, and each team's plays, pass rate, PROE, pace, red-zone trips and how its targets and carries
split; filled by a full `dfs sync`), **Injuries** (every listed player per team, the practice trend, who benefits),
**Model vs sources** (CalPts against every source, the biggest disagreements, and the plays calls, Shadow, led by AVOID
and FADE with the backtest and live records kept apart) and **Everything** (every block). Each view has its own
`#name` (bookmark it, the back button works) and the page reopens on the last one you used that week. The search box
(press `/`) finds any priced player on any view; **+ Compare** (in the search, the drawer, or any name's pool chip) puts
up to four players side by side (projections, ownership, usage, opportunity per dollar, matchup), usage trends and ownership. **Team news** chips follow
the names on the board, the decisions, the overview, the plays calls and the injury report: "Backup QB: Lock" (his QB is
out), "Pickens out (WR2)" (a teammate's targets are free), "Lead target 36%" (he is the main guy now); hover for the
full line, and the brief says it for the chalk.

**Working the page (Plan N).** The chat folds to a thin tab on the right (remembered per browser). The board, the
charts, the games and the Explorer each take the full width; with the chat open every section is one column. Headers
stay put as a table scrolls (the board repeats its header at each position) and the name column stays put sideways.
Every player grid shows Opp, the team's spread, the game total and the team's implied total; a team or Opp cell, or a
slate card, opens the **game view** (both teams by position with salary, CalPts, ceiling, GppOwn and leverage, the
game's line and its Stacks results; tick a QB, mates and a bring-back to add them as GPP, or write them as a Max
exposure `more` stack). **Tick boxes** on the board and the Explorer (shift-click for a range) and a bar at the bottom
set many Pool cells at once: one batched write, each cell checked on its own; a cell that changed in the sheet is
listed with Try again / Keep the sheet's and never dropped, and changes made while a write runs wait their turn
(each shows a spinner and its dimmed pending value, and no button moves). Every chart opens **full screen** on click: wheel or pinch to zoom, a zoom box, pan, position
filters, hover for the player, and a select box or lasso that lists the players with the same Cash / GPP /
none buttons. The decisions move the pool too: Play adds him as Cash, the GPP stack adds the QB and mates as GPP, a
pivot adds as Cash, Fade takes him out only if he was Cash (else it says so), and Undo reverses both writes.
Running a command keeps what was open and where you were. Every table and chart has an "how this is built" note
(hover or tap).
