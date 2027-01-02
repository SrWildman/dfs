# Troubleshooting

Symptom, then cause, then fix. For the weekly grind, see
[WORKFLOW.md](WORKFLOW.md); for what a column/tab means, see
[SHEET_REFERENCE.md](SHEET_REFERENCE.md).

---

**I don't know what to run next.**
Cause: the weekly workflow has ~15 commands across setup/sync/pool/
lineups/bankroll, and it's easy to lose track of where you are mid-week.
Fix: just run `dfs` with no arguments -- it shows a compact status (sheet,
sync freshness, pool/lineup counts) and a menu of the standard week with the
step that fits right now marked `>`. It asks for anything a command needs
(a link, a CSV, a name), and `m` lists every other command.

---

**"Week N is closed: run `dfs week new` first."**
Cause: `dfs week close` recorded that week as closed (`data/week/closed/<season>-wk<NN>.json`), and the sheet you are
writing to (config.toml's, or `--sheet-id`) is that week's. Usually `dfs week new` was declined or stopped, so
config.toml still points at the old week.
Fix: run `dfs week new "<url>"`. To fix a bet or a score on the week just closed, rerun `dfs week close` (also allowed:
`dfs results update`, `dfs contests update`). To reopen a week for everything, delete its file.

---

**`dfs week new` or `dfs week close` stopped and the terminal is gone.**
Fix: read the newest file in `data/logs/` (a slate's are in `data/slates/<key>/logs/`): everything it printed, the
error, and its exit code; keys and tokens are blanked. Then run the same command again: both can be repeated.

---

**`dfs week close --slate thu` is refused.**
Cause: `[slates.thu]` in config.toml is still Thanksgiving's sheet (`week = 12`), and the week being closed is another
one, or Week 12 is closed already.
Fix: none needed for a normal week: `dfs week close` books that week's Thursday entries in the main ledger. If the
slate itself was never closed (the main close warns about it first), delete that week's main record
(`data/week/closed/<season>-wk<NN>.json`), close the slate, then run `dfs week close` again. For a new slate, set its sheet up first (`dfs week new --slate <key> "<url>"`).

---

**`dfs week new` stops: "The new sheet still holds last week's data" (a cell, its value and why).**
Cause: the read-back after the reset (`sheet_week_reset.verify`) found a week-specific range that is not empty
(`weekly_reset.WEEK_SPECIFIC`): usually a reset step that failed just above it (a quota error, a tab in an older
layout), or a new hand-typed area the inventory does not know. config.toml was not changed and nothing synced.
Fix: read the line above the stop for the step that failed, clear the named cell (or rerun `dfs week new` once the
error is gone; the carry is idempotent and the reset runs again). A copy of last week's sheet and a copy of the
Template both work; to try it on a spare copy first: `dfs week new "<spare>" --reset-only --from "<closed sheet>"`.

---

**"`dfs season ...` has nothing to do with a DraftKings slate, so it does not take one".**
Cause: a season-long or login command (`dfs season`, `dfs auth`; `slate.MAIN_ONLY`) was given `--slate thu`, or
ran where `DFS_SLATE=thu` is set (a terminal you set it in, or the Thanksgiving page's chat and buttons from `dfs
week serve --slate thu`). Every other command takes a slate.
Fix: run it from a plain terminal without `--slate` (`unset DFS_SLATE` if you set it).

---

**"No sheet for the thu slate yet" / "[slates.thu] sheet_id is the main slate's sheet".**
Cause: `--slate thu` before `dfs week new --slate thu "<url>"`, or config.toml's `[slates.thu]` points at the
main week's sheet. A secondary slate always has its own copy of the template.
Fix: copy the template as "Week N Thanksgiving", share it with the service account, run `dfs week new --slate thu
"<url>"`.

---

**`dfs sync --slate thu` fails on draftkings: "No Classic draft group whose games are all on Thursday ...".**
Cause: DraftKings has not posted that slate's Classic draft group yet, or it has started (only upcoming groups
are read, as on the main slate).
Fix: try again later; the other sources still synced. If it never appears, play the slate by hand.

---

**`dfs sync` fails on draftkings: "More than one Classic draft group fits ...".**
Cause: two or more upcoming Classic draft groups have every game on the slate's day and the same number of games (a
playoff Sunday, a Saturday), and the picker never guesses.
Fix: check which one your contests use, put it in config.toml as `[draft_groups] main = <id>` (or the slate's key:
`sat = <id>`), and sync again. It is used only while that group is upcoming.

**`dfs sync` fails on draftkings: "No Classic slate on Sunday Feb 14 ...".**
Cause: DraftKings lists only Showdown groups that day (the Super Bowl, a one-game Monday): there is no Classic slate.
Fix: nothing to sync for Classic; play the Showdown by hand.

---

**`dfs sync --slate thu`: projections "pending: TFFB has no Classic slate for the thu slate yet", or "More than one
TFFB slate could be the thu slate", or "TFFB's slate for the thu slate has games off Thursday".**
Cause: a secondary slate's projections and ownership come from TFFB's own slate for that day, picked by name in the
optimizer's slate list ("Week 12 Classic (Thu)"; a range like "Classic (Thu-Mon)" never counts). Pending: TFFB has not
posted it yet (usually two days before). Two names: the tool will not guess. Games off the day: TFFB's slate is not
the DraftKings one.
Fix: pending, sync again later. Otherwise look at the optimizer's slate dropdown and tell a session which name it
is; the sync never builds the slate from another slate's players.

---

**A command you used to run says "No such command".**
Cause: this project's CLI got reorganized (one-time sheet construction
moved under `dfs setup ...`, `dfs sheets doctor` promoted to top-level
`dfs doctor`) -- see README's Commands table or `dfs --help` for the
current shape.
Fix: use the new name (`dfs setup ...`, `dfs doctor`); the old `dfs sheets
...` spelling has been removed. The one-time sheet repairs (`setup remove-*`,
`setup fix-*`, `setup resize-player-pool`, `bankroll backfill-keys`,
`bankroll fix-odds`), `dfs go`, `dfs edge` and `dfs auth dk` were removed too
(Nov 2026); every new week is a copy of the template, which already has
every repair.

---

**`dfs doctor` says a column has "no formula" on some rows, or "a formula pointing at another row".**
Cause: a hand-built per-row formula range (Results' `Cash Results`/`H2H %`, Season's
totals, DkSalClean, PlayerPoolRaw) lost formulas -- usually a template copy or a
row delete/sort -- so the cells read blank or read the wrong row. Player Pool,
Lineups and PlayerPoolRaw then look empty or wrong with no error anywhere.
Fix: run `dfs setup repair-formula-ranges --sheet-id <template>` first, then the
same command on the live sheet, then `dfs doctor` on both. It rewrites only the
cells doctor flagged, from the nearest healthy row.

---

**`dfs week new` stops with "Can't carry the season logs", or `dfs doctor` reports `week-labels`.**
Cause: the Results (or Season) tab has no week labels in column A, a week twice, or labels out of date
order. Every carry and writer finds a row by its label ("12", "12 Thu"), so nothing can be matched. Week 13
(Dec 2) came up this way: the template's Results had lost its labels, so the "12 Thu" carry stopped halfway.
Fix: `dfs setup results-layout --sheet-id <template> --write` (labels 1-18 and any missing row formula),
the same on the new copy, `dfs doctor` on both, then re-run `dfs week new`. When a week's sheet is already in
use, `dfs week carry --from <last week's id>` (dry run first, then `--write`) carries Results and Season into
it by label, keeping any cell that already holds something else.

---

**Results, Bankroll or Season shows `#DIV/0!` on an empty week, or `dfs doctor` reports `empty-guards`.**
Cause: a division or average lost its empty-state guard (a hand edit, or a template copy from
before the guards existed), so it errors until something is entered.
Fix: `dfs setup guard-empty-states --sheet-id <template>`, then the same on the live sheet, then
`dfs doctor` on both. Formulas already guarded are left alone. Season's hidden `T:W` `#N/A` cells
are deliberate (they make the chart stop at the last played week).

---

**Player Pool is empty (or a position block is empty).**
Cause: nothing's been added to the pool for that position yet.
Fix: three ways in -- set a player's Pool dropdown on EdgeRaw, type a
name into Player Pool's own row 1 search box, or `dfs pool add "name"`.
Check `dfs pool list` to see what's currently ticked.

---

**#N/A across an entire lineup row.**
Cause: a typo in the name typed into Lineups column A -- everything else
in that row VLOOKUPs off the name, so one bad cell breaks fourteen
columns with no obvious cause.
Fix: use the dropdown in that cell (it validates against PlayerPoolRaw's
real Name column) instead of typing free text, or retype the name to
match exactly.

---

**Added a player but they're not showing in Player Pool.**
Cause: that position has more players pooled than its block has rows (QB 17, RB 22, WR 27, TE 17, DST 20;
`weekly_reset.PLAYER_POOL_NAME_BLOCKS`). A full block first drops the divider row between Cash and GPP, so a player
is hidden only when the players alone outnumber the rows; EdgeRaw always has them all. Before Dec 6 the
dividers pushed the last two players out of a full block (and DST had 12 rows), and old Overflow warnings sat at
rows no block starts on.
Fix: the block's first row in the Overflow column (near the far right; find it by header) says how many are
hidden. Remove someone at that position, or build from EdgeRaw. A sheet from before Dec 6:
`dfs setup pool-blocks --sheet-id <template>` (dry run), then `--write`, the same on the live sheet, then
`dfs setup polish` and `dfs setup build-views` on each, then `dfs doctor` (`pool-blocks`).

---

**The "Add a player" box does nothing.**
Cause (found live on Weeks 5 and 6): the old layout had a white label cell reading "Add a player" in the Name column with the real box one cell to its right, so people typed over the label, and the script (which found the box FROM the label) then had nowhere to look. Since the Week 6 fixes the box IS the Name-column cell of row 1 (it reads "Add a player: type a name" while empty) and the script finds it from the header. A sheet still on script version 4 has no working box in the new layout: paste `Code.gs` (version 5).
Fix: `dfs doctor` reports a blank box as `pool-control-row` and an old script as a version warning; `dfs setup add-pool-control` converts the old layout (a name left in the box is added to the pool first) and `dfs sync` adds a name left in the box even without the script.

---

**Picking Cash or GPP in a Pool cell on the sheet does nothing.**
Cause: the sheet's dropdowns say Cash / GPP (since 2027-01-01) and the script pasted in it is version 7 or older,
which only knows a list that ends in Both. Fix: paste `apps_script/Code.gs` (`docs/APPS_SCRIPT.md`, five steps).
`dfs doctor` warns when the pasted script is old. The Week page's C and G do not use the script.

---

**"Pool change failed: The data you entered in cell A741 violates the data validation rules", and the Pool cell is now empty.**
Cause: the Pool cell is a strict Cash / GPP dropdown holding a formula, and the Apps Script (version 2) could not write the formula back when its
result was blank (a player removed from the pool): the pool change itself had already landed on EdgeRaw, the cell was left empty. Fix: paste the current
`apps_script/Code.gs` (version 3, `docs/APPS_SCRIPT.md`), run `dfs setup polish` (the Pool dropdowns become warnings), then `dfs sync --only edge` to write the
formula back into the empty cell. `dfs doctor` flags a player row whose Pool cell is empty.

---

**A tick in EdgeRaw's Pool column vanished after `dfs sync`.**
Cause: usually nothing's actually wrong -- ticks are preserved across a
sync by matching on the DraftKings player Id, not row position, so a
player whose Id changed (rare) or who dropped off this week's DK salary
file entirely won't have anything to restore onto.
Fix: check whether that player is still in this week's DKSalRaw/EdgeRaw
at all. If they are and the tick still didn't survive, that's a real bug
-- see `sources/edge.py`'s `pre_upload`/`post_upload` preserve-by-Id
logic.

---

**`dfs setup link-edge` reports a column appended twice, or Player Pool/
Lineups' EdgeRaw-linked columns look duplicated.**
Cause: `link_edge_columns`'s own idempotency guard (skip if
`LINKED_EDGE_COLUMNS` already appears as a contiguous run in the header)
failed to recognize an existing link, usually because something inserted
a column into the middle of that block.
Fix: run `dfs doctor` -- it checks for exactly this. If it fails,
do not re-run `link-edge` blindly; see `sheet_links.py`'s own docstring
for the "clear the old linked columns by hand first" recovery path.

---

**A number shows as `33.2900000001` instead of a clean decimal.**
Cause: the cell has no number format applied (or the wrong one), so
Sheets is showing a raw float.
Fix: run `dfs setup polish` -- every column whose header is a
`FIELD_FORMATS` key gets its format re-applied, safe to re-run any time.

---

**`dfs doctor` says `WARN [linked-edge-columns] ... 'vs Price' is not linked onto this tab yet`.**
Cause: `vs Price` is on EdgeRaw (last column) but not yet linked onto Player Pool, Lineups and PlayerPoolRaw; that is the
usability build's PR C (Sam, 2026-12-09, after the Week 14 close). It is a warning, not a failure, until then, so
`dfs week new` is not blocked (`doctor.PENDING_LINKS`; PR C empties the set and it fails again if it is ever missing).

---

**`dfs setup polish` failed on a sheet with "Cannot update a column that doesn't exist" (EdgeRaw).**
Cause: the code appended a new last EdgeRaw column (`vs Price`, 2026-12-08) and this sheet has not synced since, so its grid
is one column short (the Template above all). Polish now adds the missing trailing header itself (row 1 only, nothing moved);
if you see this on an older checkout, `dfs sync` adds it too. `dfs doctor`'s `edgeraw-header` says so.

---

**A tab looks unstyled (no dark header, no colours, default-width
columns).**
Cause: that tab was never styled, or a styling command didn't reach it
(e.g. a SoS tab pasted after the last `dfs setup polish` run).
Fix: run `dfs setup audit-style` -- it reports exactly which tabs and
which checks (header fill, freeze, widths, number formats, chips) are
missing, per tab, without trusting any command's own "OK" output. Then
run `dfs setup polish` and check again.

---

**A pooled player reads #N/A on Player Pool / Lineups (Team, DK Sal, Pts, Own%), and the ownership colours
vanish from the whole column.**
Cause: the native lookups bake EdgeRaw's `Name` / `NameKey` column letters; an EdgeRaw column added ahead of
them leaves the baked letter stale, and a player whose typed name needs the NameKey match (DK's "Joe Milton
III" for "Joe Milton") stops resolving. One #N/A in an ownership column used to blank its colour scale too
(Week 9, 2026-11-06).
Fix: `dfs doctor` names it (`native-lookup-stale`); `dfs setup native-lookups` rewrites the cells (template
first, then live), and every plain `dfs sync` does too. The colour scales now ignore error cells.

---

**Player Pool / Lineups show the wrong numbers in Val, Ceil, Own%, O/U, Spread, Team Implied, OppPosRank or Venue
(Val 67.2, Own% "Q", O/U -16.5), though Team, DK Sal and Pts are right.**
Cause: the native lookups' column number was counted in the code's PlayerPoolRaw order, and the code's order knew
a column (`vs Price`) the sheet's PlayerPoolRaw did not have yet, so every lookup after it read one column too far
right. A plain `dfs sync` rewrote them that way on Week 14 (2026-12-08 to 12-09). Fixed: the index now comes from
the sheet's own PlayerPoolRaw header row, so it is right before and after a column is linked.
Fix: `dfs doctor` names it (`lookup-target-wrong`: which column each lookup reads); `dfs setup native-lookups --all`
rewrites the cells from the sheet's header (template first, then live).

---

**A bet's Odds look wrong (a long shot shows as a favourite).**
Cause: the Odds % cell was typed under the old literal-"%" format, so `0.7` read as 70%.
Fix: type Odds % as a percent (`46%`); a bare number shows "type it as 46%". (The one-time repair of old
literal-"%" columns, `dfs bankroll fix-odds`, has been removed: the template and every copy of it are repaired,
and a closed week keeps its old reading.)

---

**You're not sure which sheet a command is about to write to.**
Cause: `config.toml`'s `sheet_id` is an opaque string, and a new sheet
gets copied every week -- easy to lose track of which week you're
pointed at.
Fix: run `dfs status` (or note the title/URL any writing command prints)
before running `dfs sync` or anything else that writes.

---

**I can't sort or search EdgeRaw, and I can't find a search bar.**
Cause: both exist, but the wrong one is easy to miss and the right one
is easy to never look for. `dfs setup add-filters` puts a saved preset
under Data > Filter views, which is genuinely hidden if you've never
opened that menu.
Fix: click the dropdown arrow in any EdgeRaw header cell -- that's a
basic filter (Data > Create a filter), on by default, and sorts/searches
that column directly. The saved presets under Data > Filter views
("Pool picking", "Leverage plays", ...) are the secondary, quick-preset
mechanism, not the primary one.

---

**Player Pool's Venue column (or another column that's just a category,
like Pool) looks colour-scaled instead of chipped.**
Cause: a colour scale hand-applied directly in the sheet at some point,
before `sheet_style.FIELD_COLOR_SCALES` existed as the one canonical
policy every tab follows.
Fix: run `dfs setup polish` -- it clears a builder tab's conditional
formats before reapplying them, so a stray manual rule doesn't survive a
re-run.

---

**A cell you're sure you didn't touch shows a "you're editing a
protected range" warning.**
Cause: working as intended -- most formula-driven tabs are protected
(warning-only, see `dfs setup protect`) so a stray keystroke doesn't
silently overwrite a working formula.
Fix: the warning is dismissible, not a hard lock -- if you really meant
to edit there, click through. If you didn't mean to, that's the warning
doing its job; undo (Ctrl+Z) instead of confirming.

---

**A guardrail formula involving `GameID` (or any other linked column
that blanks itself out via a formula) fires on an incomplete lineup when
it shouldn't, or two "blank" cells seem to match each other in a
`COUNTIFS`/`FILTER` self-reference.**
Cause: a linked column like `GameID` is never a genuinely empty cell,
even on an unfilled roster slot -- it's a FORMULA
(`=IF($A="","",VLOOKUP(...))`) that RESOLVES to `""`. `COUNTIFS`/`FILTER`
treat a formula-produced `""` differently from a truly blank (never-
typed) cell: two formula-blank cells DO match each other in a
self-referential `COUNTIFS` criteria, but two genuinely-blank cells
don't. Found live (2026-09-19) in the RB/GAME guardrail (`sheet_style.
_stack_check_formula`'s `rb_per_game`), which fired on almost every
incomplete lineup with 2+ unfilled RB slots until fixed.
Fix: add a direct inequality term against the linked column itself
(`GameID_range<>""`) as an extra `SUMPRODUCT`/`FILTER` criterion --
`COUNTIFS`' own `"<>"` criteria pattern does NOT work here, since it
treats a formula-holding cell as non-blank regardless of what it
resolves to. A direct cell/range comparison (`<>""`) correctly evaluates
`FALSE` for a formula-blank cell; a genuinely-typed (non-formula) column
like `Lineups!Name` doesn't have this problem at all, since an untyped
cell there really is blank.

---

**A `COUNTA(UNIQUE(FILTER(...)))`-style formula reads 1 instead of 0
when its range is genuinely empty of real values.**
Cause: `FILTER` errors (`#N/A`) when NOTHING in its range satisfies its
own criteria -- an empty result isn't returned as "nothing," it's a
hard error. `COUNTA` then silently absorbs that error into a valid
count of 1 (an error value still "counts" as present to `COUNTA`)
*before* `IFERROR` ever gets a chance to catch it, so a naive
`IFERROR(COUNTA(UNIQUE(FILTER(...))),0)` never actually degrades to 0.
Found live (2026-09-19) in both the per-lineup `Games` column
(`sheet_lineup_metrics.distinct_games_formula`) and Exposure's portfolio
`Distinct games` headline (`sheet_views.build_exposure`) -- both showed
a phantom "1" for every still-empty lineup/build.
Fix: use `ROWS` instead of `COUNTA` as the outermost function --
`IFERROR(ROWS(UNIQUE(FILTER(...))),0)`. `ROWS` does not absorb the
error the way `COUNTA` does; it propagates it, so `IFERROR` finally has
something real to catch and correctly degrades to 0.

---

**The usage columns (`Tgt%`, `WOPR`, `Rush%`, `RZ/G`, `HVT/G`) are blank.**
Cause: they come from nflverse's weekly stats file, and they are blank in Week 1 (no games played yet), when the
file could not be fetched (a warning is logged; it never falls back to last season), or for a player nflverse has
no stat line for. A metric is also blank for positions it does not apply to (`WOPR` is WR/TE only, `HVT/G` RB only).
Fix: `dfs sync --only usage,edge` once nflverse has the week's games. Players with no stat line yet (a backup QB who
has not played) are listed in `data/current/unmatched_usage.csv`.

---

**Slate Grid's TEAMS section is blank, or `dfs sync` / `build-views` complains about a `pbp` tab.**
Cause: TEAMS reads a hidden `TeamMetricsRaw` tab that the `pbp` source writes, and `config.toml` needs
`pbp = "TeamMetricsRaw"` under `[google_sheets.tab_mappings]` (it is in `config.example.toml`; an older local
`config.toml` will not have it).
Fix: add that line, then `dfs sync --only pbp` and `dfs setup build-views`.

---

**`dfs week close` (or `dfs results update`) says "stats not published yet".**
Cause: nflverse posts a week's player and team stats a day or two after the games.
Fix: nothing is wrong. Run `dfs results update` later; the Model Check tab fills in. The close itself already
succeeded.

---

**`dfs sync` prints a yellow `pending: GPS not published for Week N yet` for `tffb_gps`, and the Week page header says "1 pending".**
Cause: TFFB's Pace of Play article goes up on Wednesday; a source whose data for this week is not out yet is
pending, not failed. Nothing is saved for it, the sync exits 0, and the slate-grid pace columns stay blank.
Fix: nothing is wrong. Run `dfs sync` (or `dfs sync --only tffb_gps`) again after the article is up; the line
goes away. A red `failed:` on the same source (an expired login, a changed page) is a real error: `dfs auth tffb`.
On a secondary slate (`--slate thu`) the article is found by the slate's name (Thanksgiving, Black Friday,
Saturday, Christmas). If it is up under a title the search doesn't recognise, paste its URL into config.toml as
`[slates.<key>] gps_url = "<article URL>"` and sync again (it is used only for the table's `week`).

---

**Model Check says "Not enough data yet", or most rows are muted italic.**
Cause: no completed week has been scored yet, or the sample is small (a row with n under 30 is "thin" on
purpose). Early in the season almost everything is thin.
Fix: nothing to fix; it fills in as weeks are scored. `dfs results update --all` rescores every completed week
(useful after a scoring or flag change).

---

**`dfs lineups late-swap` says my Player Pool is empty / suggests nothing.**
Cause: swap candidates come from your Player Pool (the names on that tab), and nothing has been ticked there yet --
or everyone in it has already kicked off, or is OUT/IR.
Fix: tick players into your pool on EdgeRaw, or run `dfs lineups late-swap --all-players` to search the whole
rosterable pool. "Nothing beats this lineup" is a real answer: every swap that fits the cap and the rules scores
less than what you have.

---

**`dfs lineups late-swap` calls a player locked before his game has started.**
Cause: fixed 2026-10-02. TFFB's `GameStart` is Eastern wall-clock time labelled "Z"; it used to be read as UTC, which
made every kickoff look four hours (five after the November clock change) early.
Fix: update to the current code (`kickoff.py` converts it). If you still see it, check `dfs status`/EdgeRaw's
`GameStart` column is populated and your computer's clock is right.


---

**`dfs sync` takes much longer than about four minutes.**
Look at where it sits. `slow or broken connection dropped ... reconnecting` lines are GitHub serving a file slowly; the sync
handles it. A long wait right after the calls line is Google recalculating the sheet after EdgeRaw's write (one to two
minutes is normal). For the full breakdown run `DFS_PROFILE=1 dfs sync`: time and requests per step, printed at the end.

---

**The Edge Finder columns (`CalPts`, `Hit3x%`, `Boom%`, `Edge`, ...) are blank, or `Edge Finder` says "Not synced yet".**
Cause: the Edge Finder step is fail-soft, so a problem blanks only what depends on it and never fails the sync. Look
for `Edge Finder columns skipped` in the sync output, and `notes` in `data/current/edge_finder/status.json`. Usual
causes: a `ffopportunity` / `nflverse_injuries` / `nflverse_depth` download that failed (each leaves an empty frame, and
only its own columns go blank), or no scored weeks yet (Week 1: `CalPts` is `AggPts`). UM is no longer an input to
`CalPts` (2026-10-08), so a missing model cache cannot blank these columns.
Fix: `dfs sync` (a full sync refreshes the cached season inputs; `--live` reuses them).
A QB projected under 10 points is blank on purpose ("not rated below 10 pts"), and a DST projected under 4 is shown
muted because the engine understates its upside.

---

**Model Check has no Signals or Reliability numbers, or says `UM unavailable`.**
Cause: `dfs results update` builds each scored week's signals (and attaches UM) from the free nflverse files; if a
download or the model cache is missing it says so and leaves that part blank.
Fix: `dfs model fetch`, then `dfs results update --all`. Weeks are rebuilt without lookahead, so rerunning is safe.

---

**"Priced in?" is blank on the Edge Finder tab, or the injury report line says "Practice reports only so far".**
Not a fault. "Priced in?" compares TFFB's projection before and after the DraftKings status change, so it needs a
projection snapshot from before the out designation; a back already OUT in the first snapshot we hold cannot be priced
(blank, never a guess). The injury report line on the Edge Finder tab shows the nflverse report's row count, how many
carry a final status and when it was fetched: before Friday's final report the Week's rows are practice reports with
no status, so outs come from DraftKings' `Avail`.

---

**The Lineups `Cash chance` says `no band`.** The page says the same: no word before ownership publishes, with no
saved double-up calibration (`dfs research refresh` writes it) or on a small slate. A dash under `Top 1%` just means the
lineup is marked Cash.

**The Lineups simulator numbers (`Typical`, `Big night`, `Cash chance`, `Top 1%`) are blank.**
A lineup with an empty slot, or a name EdgeRaw does not have (typo, bye week), is left blank on purpose; fill it in and
`dfs sync` again. If every lineup is blank, check the sync output for `Lineup simulator not written` (a Sheets error) or
`column(s) [...] not found` (run `dfs setup reorder-columns`). The cash chance and the last number move with the slate
(the field's average score plus a margin, from projected ownership); until ownership publishes, or with `--fixed-lines`,
the cash line is the median of every typed `Cash Line` in Results this season (with none typed the sync says it used the
145 placeholder) and the last number is the fixed `[sim] gpp_target`. The sync line says which (`Ownership has not
published ... using FIXED lines`).

---

**`dfs week close` says a standings download is EMPTY, or the Contests tab has no cash lines for last week.**
DraftKings only serves a contest's standings for about two weeks and then sends a 0-byte file, and a download that failed looks the
same. An empty file is reported and left in Downloads; nothing can be rebuilt from it. Grab each contest's "export full standings" on
Monday or Tuesday, then run `dfs contests update` (or the next `dfs week close`). A contest with no standings file still counts in
the table's ROI, cash rate and finish; it just has no real cash line.

**The Contests tab's `Cash line vs same-format peers` is blank for a series.**
Not a fault. It needs a week where standings files exist for two or more series of that format (Double Ups, SE GPPs ...). `Weeks behind
it` says how many weeks the number rests on.

**`dfs week close` did not fill Results' `Cash Line`.**
It only fills a **blank** cell, and only from the standings of `[contests] cash_line_series` (default `NFL GIANT $25 Double Up [Single
Entry]`). A value you typed is kept; if the standings disagree by more than half a point both numbers are printed. A week with no
standings file for that series stays blank.

**`dfs doctor` or the close says Season and Bankroll differ.**
Something was typed on Bankroll after the week closed (a boost, a promo credit, a bet that settled late). The close reads
Bankroll once. Fix: `dfs week close --money-only` (seconds). A number you typed on Season yourself is kept and printed, never
overwritten: if it is the wrong one, clear that cell and run it again.

**A close or `--money-only` stops with "Bankroll!H12 holds '#VALUE!', not a number".**
One of the Bankroll tab's totals (or a bet's cell) is an error, so nothing was written to Season: it would have gone in as 0.
Fix the cell it names and run the same command again.

**`dfs doctor` says `Cash Results` says TRUE on a week with no Cash Line.**
An older formula compared the score with an empty cell. Fix: `dfs setup results-layout --write` (with `--sheet-id` for the
template); it changes only the formula cells, and a cell you cleared by hand stays empty.

---

**`PropPts` is blank for a player, or most of the slate.**
Not a fault. `PropPts` needs every market his position uses (QB: pass yards and pass TDs; RB: rush yards and anytime TD; WR/TE:
receptions, receiving yards and anytime TD), otherwise it is blank rather than a partial score. Books post props through the week, so
before Saturday only some players are priced; the Saturday pull is the main one. The Texans/Jaguars-style games that are not on the
DraftKings slate are never pulled. `data/current/unmatched_odds_props.csv` lists prop players that did not match a DraftKings name.

**`dfs sync` says "props: the main pull is Saturday", or "Week N's one automatic pull was made ...".**
That is the credit guard: a plain full sync pulls props once per NFL week, on the first full sync of a Saturday or Sunday, and later full syncs
that week reuse it. `dfs sync --props` forces a full pull; `dfs sync --live --props` refreshes only the games where a DraftKings status changed
since the last pull and says "nothing spent" when none did. A pull is also skipped (with the numbers) when credits left / NFL weekends before the
reset (`[odds_api] reset_day`) would not cover it. `dfs doctor` warns under 100 credits. Plain `--live` never spends credits.

**`EspnPts` is blank for a starter.**
ESPN has no weekly projection for him (its API returns an empty entry for a player it expects out or on a bye), so there is nothing to score.
It is a shadow column: Model Check scores it where it exists.

---

**`dfs doctor` says `retired-tab`.**
The sheet still has the Player, Compare, `PlayerCardRaw` or `PlayerCardRows` tab, removed from the code in November
(batch F9), or the Cockpit tab, removed in December (F10). Nothing reads or writes them. Delete each by hand
(right-click the tab, Delete), template first, then the live week, and run `dfs doctor` on both. One player in full is
the Week page's player drawer and its compare tray; Sunday's last 90 minutes are the Week page's Lock view.

**The Stacks tab shows `-` in Field %, Boom % and Lev.**
Not a fault. TFFB has not published ownership yet (usually midweek), so the generated field is built from a CalPts stand-in and the numbers that depend on the field's make-up are left out; the list sorts by the simulated Top 1% until the next `dfs sync` after ownership is out.

**`dfs sync` did not touch the Stacks tab, or says "Stacks not refreshed".**
A sync only refreshes a sheet that already has the tab (`dfs doctor` says `stacks-tab` when it is missing; `dfs setup stacks` creates it, template first), never on `--live`. "no fitted field model yet" means run `dfs stacks --refit` once (about two minutes; it parses the saved standings). Any other message is the refresh failing (a Sheets error, usually); the sync above it still stands, and `dfs stacks` rebuilds the tab.

**The Stacks tab says "weak signal" or "untested".**
The track-record row is the retro of past weeks: it compares the 20 highest-leverage stacks with the same number of stacks picked at random. Until the combined result is clear, the leverage order is shown as is with that label (weak) or the list is sorted by boom share (untested). `dfs stacks --retro` reruns it after a close.

**Exposure shows a player above 100%.**
`Exposure!H1` is the divisor and it must be the formula that counts built lineups, not a typed number (a typed 6 stayed put through a 15-lineup week and read 150%). `dfs doctor` says `lineup-count-cell`
when H1 holds a typed value; `dfs setup build-views` rewrites it (template first, then the live week; your Targets are kept).


**A command says "Not started: `dfs ...` is running (started 14:02:11, from the Week page's chat, pid 4121)".**
Not a fault: `data/.run.lock` allows one command that writes at a time across the terminal, the Week page's chat and its run buttons. Wait for the one it names, or stop it (the chat's Stop, the Run card's Stop, or Ctrl-C in the terminal). There is no `--force`. A run that crashed leaves nothing stuck (the OS drops the lock with the process). `dfs status`, `dfs doctor` and `dfs week page` never take it.

**`dfs week serve` opens a page that says "forbidden", or the chat and buttons do nothing.**
Every request needs the random token in the link `dfs week serve` printed and a `localhost` / `127.0.0.1` address. Reopen the exact link it printed (a new run makes a new token), and use the same host name it used; a copy of the link on another machine, or through a proxy or tunnel, is refused on purpose. "Claude Code is not installed on this Mac" means no `claude` on the PATH: the chat needs Claude Code logged in as you.

**A file dropped on the Week page is refused.**
Only DraftKings' entries file, your contest-history export and the standings (`contest-standings-<id>.csv`, or a zip of them) are taken, as `.csv` / `.zip` under 25 MB / 150 MB. The message names the reason (not one of the three, too large, a zip that unpacks too large). A recognised file is saved into your Downloads folder (a number is added rather than overwrite a file), where `dfs entries record` and `dfs week close` look.

---

**`dfs doctor` says `suggested-layout`, or `--iterate` says the Suggested tab is in an old layout.**
Cause: the tab was last written before the lock column and the rules box existed (Name sits in column B, there is no 🔒 column and no RULES block), so `--iterate` would read the Team column as player names and the Adjust / Ownership lines have nowhere to be typed. Typical for builds left on a sheet from an earlier week.
Fix: run a plain `dfs lineups suggest` (it builds from scratch, replaces the tab with the current layout and starts a round); `--iterate` works from then on. An empty old tab without the rules box is rewritten by `dfs setup suggested-controls`. `dfs week new` resets the new sheet's Suggested tab itself, so a fresh week never starts here.
