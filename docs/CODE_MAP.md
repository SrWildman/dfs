# Code map

Which modules, files, config keys and tests are behind each area of the tool outside the Week page (that one is
`docs/WEEK_PAGE.md`). What a command does for Sam is in `docs/COMMANDS.md` (generated from the CLI) and
`docs/WORKFLOW.md`; the math is in `docs/CALCULATIONS.md`; what a tab or column means is in `docs/SHEET_REFERENCE.md`.
`CLAUDE.md` points here. Each block names the round that built it where that helps find its planning notes.

Pattern everywhere: pure logic in one module, sheet or file I/O in a `sheet_*.py` / `*_store.py` / `*_inputs.py` beside
it; anything a sync or a close runs as a side effect fails soft (it warns and the command carries on); a tab that a sync
refreshes is refreshed **only on a sheet that already has it**, never created by the sync.

## The CLI itself

The user's **standard week** is `dfs week new`, `dfs sync`, `dfs lineups suggest`, `dfs export` (then, at lock,
`dfs entries record`), `dfs sync --live` + `dfs lineups late-swap`, `dfs week close`; everything else is reference. `docs/COMMANDS.md` lists every command
and option and is GENERATED from the CLI (`python -m dfs.commands_doc`): after adding or changing a command or
option, regenerate it -- `tests/test_commands_doc.py` fails if it is stale or a command has no section.

Plain `dfs` is a guided menu of that standard week (`launcher.py`) that prompts for any required argument; a new
command needs a `launcher.MORE_LABELS` entry and its `commands_doc.SECTIONS` section a `launcher.MORE_TOPICS`
topic, which is how the "More, by topic" screen reaches it (tests enforce both).
Typed commands also ask for a missing required argument at a terminal (`prompt_missing.py`; every Typer app needs
`cls=PromptingGroup`) and fail as before when piped/scripted.

- **The run lock** (`run_lock.py`): `data/.run.lock` makes one command that writes (sync, week new/close, setup *, lineups suggest,
  entries record/fill, bankroll *, season sync, contests plan, ...; `run_lock.WRITERS`) run at a time across the terminal, the chat and
  the buttons. A second writer is refused with what is running, since when and from where (terminal / chat / button); no `--force`.
  Read-only commands (status, doctor, week page, ...; `run_lock.READ_ONLY`) never take it; a dead owner's lock is replaced; a run removes the file as it ends (normally, failing or Ctrl-C); a `dfs`
  started by the holder (`week close --research`'s children) passes. A new command must be added to one of the two sets (a test fails).

- **A closed week is never written** (`closed_week.py`; tests `tests/test_closed_week.py`): `dfs week close` saves
  `data/week/closed/<season>-wk<NN>.json` (`cli._record_week_closed`, once the bankroll step went through and the games are over;
  the older `<season>-wk<NN>-close.json` counts up to `LEGACY_THROUGH`). A sheet is known by the id in the record or by its title.
  Refused twice: at the entry point before a command in `SHEET_WRITERS` starts (`prompt_missing._named_command`), and in the Sheets
  client before any request that is not a read (`SheetsClient._refuse_closed_week`, `perf.InstrumentedHTTPClient.write_guard`).
  `AFTER_CLOSE` names who may still write the newest closed week. A new sheet-writing command goes in `SHEET_WRITERS` (a test fails).
- **Kept output** (`run_output.py`): `week new` and `week close` print to `data/logs/` too, keys blanked (`redact`).

- **A second slate in one week** (`slate.py`, `slate_close.py`; Thanksgiving first, `docs/WORKFLOW.md`): a slate key
  (`main`, or a day: `thu`, `fri`, `sat`, ...) chosen by `--slate` or `DFS_SLATE`, read by the CLI entry point
  (`prompt_missing.PromptingGroup.main`, before the run lock) and held for the whole command (`slate.active`). Every
  command takes it (`prompt_missing.add_slate_option` gives each leaf a `--slate`); `slate.MAIN_ONLY` (`dfs season`,
  `dfs auth`) refuses a secondary slate before it runs. A secondary slate's sheet is `[slates.<key>] sheet_id` (`config.load_config` hands it out as
  `google_sheets.sheet_id`; `config.load_base_config` is the file as written), and its files are under
  `data/slates/<key>/`, laid out like `data/` (`slate.root` / `slate.path`): `store.current_dir` / `raw_dir` /
  `manifest_file`, `pool_store.pool_dir`, `suggest_state.state_dir`, `entered.record_path`,
  `late_swap_store._store_dir`, `signals_data.signals_dir`, `news_store.changes_path` / `edge_dir`,
  `runlog.runlog_path`, `week_inputs.data_root` (so the page, its pidfile, chats, jobs and edits follow). Main's
  paths are exactly what they were. Its salaries: `sources.dk_salaries.pick_slate_draft_group` (the largest Classic
  group all on the slate's day, Eastern time). The close is a full one on every slate (`cli.week_close`): its
  records are its own (`slate.data_path`: `data/X` -> `data/slates/<key>/X`, main's unchanged) and tagged
  (`slate.SLATE_COLUMN` = `SlateKey`, `slate.tag` / `stamp` / `columns`; `slate.of` / `own_rows` read it back);
  its standings are kept apart (`slate_close.standings_dir`, `contests.capture.capture_standings(divert=...)`);
  the contest log is tagged by ledger (`slate_close.tag_log`, read by `slate_chain.log_for_slate` and
  `slate_close.own_log`); its scoring is its own day's (`results_loop.slate_rows` / `slate_complete`,
  `results_update.slate_week` / `slate_view`); its DraftKings week and lock are its day's
  (`contests.week_frames.slate_lock_utc` / `slate_day`); its research report is `<season>-wkNN-<key>-close.md`
  (`close_research.report_path`, the weekly set only). The fits: `slate.fit_keys` / `read_keys` /
  `may_save_fit` under `[learning] fit_secondary_slates` (`config.LearningConfig`); `results_update.load_all_scored`
  reads every key in `read_keys`; `cli._fit_skipped` gates the close's refits; `week_inputs.gather` reads the
  fitted models from main's `data/model_cache/`. Results rows by label: `results_rows` (`label_rows`, `span`,
  `ensure_row`, `copy_row`, `copy_rows`), used by `results_autofill`, `contests_cash_line`, `week new` and
  `cli._refresh_results_row`. The season-log carry by label (`week_carry.py` pure, `sheet_week_carry.py` I/O):
  `plan_tab` matches the target's Results/Season rows to the source's (a blank Results column A gets weeks
  1-18, a slate row is inserted in date order), then copies typed cells by header (blank takes the source's,
  a different value is kept and listed); `dfs week carry --from <id>` runs it (dry run unless `--write`),
  `dfs setup results-layout` repairs Results' labels and row formulas on its own, `week new` runs
  `sheet_week_carry.preflight` before any write, and `dfs doctor`'s `week-labels` check
  (`week_carry.layout_problems`) fails a tab with no labels, a week missing or twice, or labels out of order.
  A new week from a copy of last week's sheet or of the Template (`weekly_reset.py` pure, `sheet_week_reset.py`
  I/O): `WEEK_SPECIFIC` is the one inventory of week-specific ranges (how each is found and why; `NOT_WEEK_SPECIFIC`
  says why the rest stay), `detect_source` tells the two copies apart (ledger rows, last week's Results/Season
  row, a "Week N-1" title), `reset_views` resets what `clear_previous_week` and `clear_synced_tabs` do not, and
  `verify` reads every range back; `cli.week_new` stops on a leftover before config.toml changes. A copy of last
  week's sheet has Results and Season carried by label (`cli._carry_logs_by_label`). `--reset-only --from <id>`
  runs it on a spare sheet only (`tests/test_week_new_copy.py`).
  Its money (`slate_chain.py` pure, `sheet_bankroll_carry.py` I/O): every slate's sheet is a ledger of its own, in
  date order (`slate_chain.links` from config.toml's sheets and their titles, `previous`, `since_last_main`); an
  entry's ledger is `slate_chain.entry_slate` (`for_slate`, `log_for_slate`; any game type on the slate's day, so
  Thanksgiving night's Showdown is Thanksgiving's money, Dec batch; its standings stay Classic only,
  `slate.contest_slate(..., any_game=False)`); `cli._sync_bankroll_from_csv` books
  only the slate's own; its Season row is `"12 Thu"` (`season.row_labels` / `ensure_slate_row`,
  `sheet_season_view.label_rows` / `insert_slate_row`, `season.carry_season` for `week new`); `dfs bankroll carry`
  and the close's `cli._carry_before_close` set Starting Bankroll from the previous slate's Ending.
  A slate's close review is its own (Dec batch): `numbers.projection_by_week_on` scores its players with the main
  slate's CalPts fit, `field_own.slate_scores` its ownership against its own standings with the main model,
  `scorecard.scorecards(double_ups=False)` says "no double-ups on this slate" on Calibration and Edge at lock, and
  `contests_close.slate_tables` gives its Contests tab its own entries and only its own week's decisions.
  Tests: `tests/test_slate.py`, `tests/test_slate_close.py`, `tests/test_slate_money.py`, `tests/test_slate_scorecards.py`,
  `tests/test_slate_learning.py`, `tests/test_results_rows.py`,
  `tests/sources/test_dk_salaries_slates.py`.

- **Small slates** (`small_slate.py`, `[small_slate]`; `docs/CALCULATIONS.md` "Small slates"): small by game count
  (`max_games`, default 4), read from the running slate's synced draft group (`small_slate.current`); a frame or
  the page's rows count as small only when that draft group is small and they cover that few games too
  (`frame_is_small`, `rows_cut`), so a fixture or a past main slate stays main. What it switches: the chalk cuts
  (`week_plays.slate_cut` on the page, `plays.make_calls(chalk=)` for the live calls, `small_slate.column_cut` for
  EdgeRaw's `CHALK` flag and `chalk_watch`'s warnings), `field_own.attach(small=True)` and its shadow
  (`own_shadow.csv` beside the slate's synced files), the cheap-pair rule (`cash_pairs.choose(enforce=False)`),
  the builders' two hard rules (`late_swap_search.relaxed_rules`, read by `conflicts` and `build_milp`), the cash
  line's wording (`sim_inputs.SimLines.small`, `cash_core.Band.small`) and the page header
  (`week_shell.small_slate_html`). A secondary slate's TFFB projections: `sources.tffb_projections.fetch_slate`
  (`pick_slate_name`). Tests: `tests/test_small_slate.py`.
  **Its draft group** (`sources/dk_salaries.py`): the main slate is `pick_sunday_afternoon` in the regular season
  (unchanged); a secondary slate (Saturdays, Christmas) and, in the playoffs, every day including the main Sunday is
  `pick_day_draft_group` on that day (the largest Classic group whose games are all on it; a tie is a question,
  answered in `[draft_groups]`; a Showdown-only day says there is no Classic slate). The tool's week stops at 18, so a
  sync on week 18 in a playoff week works on that week (`slate.sync_week`, `nfl_calendar.playoff_week` /
  `PLAYOFF_WEEKS`; TFFB's slate day and the GPS article too). Tests: `tests/sources/test_dk_salaries_playoffs.py`.
  **The scorecard** (`small_slate_card.py` pure, `small_slate_store.py` I/O; measure only): `week_review`'s
  `small_slate` part writes a small slate's row (TFFB's ownership MAE and chalk bias against ours, his lineups'
  copies, the double-up line against the field mean, the cash rate) to its own `small_slates.csv`;
  `close_research._small_slate_results` puts one line per slate size in the close report. Registry S1 fits a
  slate-size ownership term at 3+ small slates. Tests: `tests/test_small_slate_card.py`.

## Sync, sources and the news log

- **The news change log** (`news_log.py` pure, `news_store.py` I/O; blueprint Phase C item 1): every `dfs sync`, `dfs sync --live` and
  `dfs week new` diffs the EdgeRaw snapshot it just saved (`data/raw/edge/`) against the one before it and appends one row per changed
  field to `data/news/changes.csv` (`at, season, week, player_id, name, position, team, field, before, after, source, snapshot`; fields
  `status`, `proj_tffb` / `proj_sleeper` / `proj_fantasypros` / `proj_espn` / `proj_props` / `proj_agg`, `calpts`, `own_tffb`,
  `cash_own`, `gpp_own`, and per team `spread` / `total`); `dfs lineups late-swap --refresh-injuries` adds ESPN's escalations (source
  `espn_injuries`, once each). **Append-only**: the file is only ever opened for append (a test checks the earlier bytes after every
  write). A new slate's first snapshot is a baseline (no rows); `at` is when the sync SAW the change, not when the news broke. A failure
  warns and the command carries on. `dfs news backfill` loads every snapshot the log does not hold yet (idempotent; fills a hole a failed
  hook left); `dfs news changes [--week N] [--field status|...|all] [--player text]` prints a week's rows (read-only). No sheet.

## Builds: Suggested, the Default cash lineup, the search

- **The GPP count** (`gpp_fill.py`, pure): which GPP lineups are taken for `--gpp N`, for a fresh run and for `--iterate`'s new
  builds: a build for every QB, then two, then three; the player caps and floors; what is searched again when the first
  candidates are used up; the loosening order and its notes; the spread line. The search and the simulator come in as one
  callable, `lineup_suggest.gpp_search`; `sim/simulate.py`'s `draws` lets the simulations of one run share the slate's draws.
  Tests: `tests/test_gpp_fill.py`, `tests/test_gpp_fifteen.py`.
- **The Default cash lineup** (blueprint Phase A; `cash_core.py`, pure): `dfs lineups suggest` builds ONE cash build by default,
  the **Default** (the top projection; ties: cheaper, then names), and from the same top-300 search its **core** (every player in
  70%+ of the lineups within 1.5 points of it) and its **open spots** (the other slots, each with up to two single swaps from the cash
  pool that keep the lineup legal and within the 1.5 points, shown as differences: points, salary freed, cash ownership, status).
  **No per-build Cash % is shown** on Suggested, in the terminal or on the Week page: the cash chance is a band (`under` / `coin
  flip` / `lean`, the simulated chance against the measured double-up line `du_line.json`) and the record of every cash build
  scored (`data/contests/cash_shown.csv`). The week input `cash_core` (`cash_core.payload`) feeds the Week page's **cash board**
  (Play / Fade per core player = `cash: Name` on Always / Never use, decision key `core:<Id>`), **open spots** (one button per
  candidate = `cash: Name` on Always use, key `spot:<SLOT>`; the served page then runs `dfs lineups suggest --iterate --only
  cash`) and **cash lineup** card; the board's Cash core role is the real core once a run saved one (`week_plays.cash_core_guess`
  before). `--only cash|gpp` (with `--iterate`) reruns one kind and freezes the other; `--only cash` rebuilds the cash builds even
  when their decision is Keep (blank), so the Default follows the rules box. **The cheap same-team pair** (`cash_pairs.py`, pure;
  `lineup_suggest.cash_candidates` runs it for `suggest` and `--iterate`; `[cash]` in config.toml): the Default avoids two cheap
  RB / WR / TE from one team (under $6,000) unless its lineup beats the best one keeping the pair's most-owned player by more
  than `cheap_pair_margin`; the week input's
  `cheap_pair` feeds the cash board's flag (`week_top.pair_flag_html`) and the Sunday check (`lock_state.pair_check`); the rule is
  `LeafRules.cheap_salary` to the exact solvers (`tests/test_cash_pairs.py` holds all three to an exhaustive answer). The entries hint (`entries.suggest_pick`) for a cash
  contest is the Default. `dfs week close` refits the line (`du_line_retro.refresh_summary`, before the review). The Lineups tab's cash
  chance is the same band and record, never a percentage; late swap's Cash % stays this season.
- **How good each number is, on the sheet** (usability audit): `proof.py` (pure: the one place the words live; CalPts'
  from the latest close's scorecard) and `sheet_proof.py` (Player Pool's row 1, found by header; its cells carry a
  `PROOF · ` note, and a typed cell is left alone). `dfs setup polish`, `dfs setup add-pool-control` and every `dfs sync`
  write it; `sheet_column_notes.player_tab_notes` opens each header note with the same line. Tests: `test_proof.py`.
- **Best plays** (`week_best.py`, pure; `docs/WEEK_PAGE.md`): the top players at every price; its record is `scripts/price_bands.py`.
  Tests: `test_week_best.py`, `test_week_pool_filter_browser.py`.
- **His lineups against the field** (`docs/WEEK_PAGE.md`): `field_shape.py` (pure: the field's middle from ownership, a lineup's own
  numbers), `week_field.py` (pure: the card before lock and the Close view's), and `edge_at_lock.gpp_lineups` (the record).
  Tests: `test_field_shape.py`, `test_week_field.py`, `test_edge_at_lock.py`.
- **The page is the one place** (usability audit, PR B): `week_likes.py` (pure: the one "data likes, not in your pool" list, drawn by
  `week_top.likes_html` and written by each sync into Edge Finder's hidden favourites columns, `edge_finder_tab._likes_ids`, so the
  Board's Model likes reads the same ids), `week_pool.py` (pure: the Board's Pool summary, Your stacks and Pool check on the pool
  panel), `week_playbook.py` (pure: the day's steps at the top of each day view; the story is `docs/PLAYBOOK.md`) and
  `sheet_edge_header.py` (`dfs setup polish` adds a trailing EdgeRaw header a sync has not added yet, such as `vs Price` on the
  Template). Tests: `test_week_likes.py`, `test_week_pool.py`, `test_week_playbook.py`, `test_sheet_edge_header.py`.
- **Rules box scope** (`suggest_state.scoped_item`): an Always use / Never use item may start `cash:` or `gpp:` and then
  applies to that kind of build only (`Rules.always_for(kind)` / `never_for(kind)`; unscoped items read as before, and a
  scoped conflict says Never wins for that kind).
- **`[builds] solver`** (config.toml, and the same key in a `dfs backtest` settings file; `build_exact.py`; blueprint Phase E;
  **default `"search"`, off**): `"search"` is the budgeted branch-and-bound that `--seconds` can cut short; `"exact"` runs the same
  searches to the end with no budget, in seconds (each QB's stack search split into cases where the shape holds by construction: his
  first teammate, the first bring-back(s); the old `_Search` does each case, told the score to beat), with the same pool, rules,
  objective, `rb_dst` / `contrarian` anchors, simulator and selection, so no "search cut short" note and the same builds on every run;
  `"milp"` is its independent checker (`build_milp.py`: HiGHS through `scipy.optimize.milp`, every search rule a linear constraint,
  top-K by no-good cuts; exact but 15-20 minutes a week, never for building). `lineup_suggest` / `lineup_shapes` call
  `build_exact.top_lineups` (the switch; `build_exact.use(name)` sets it for a block); a whole-lineup test says what it checks with
  `build_exact.described(test, LeafRules(...))` so the exact solvers can use it early (the test itself still decides). Late swap never
  goes through it. Proof: `python scripts/exact_equivalence.py --weeks 2,4,5,6,7,8,9` (the old search with no budget, `exact` and
  `milp`, shape by shape; `--report` prints the tables; results in `docs/SIM.md`, "Exact search") and `tests/test_build_exact.py`
  (the MILP against the exact search on a fixture). Settings for Flashback: `research/settings/today_exact.toml`,
  `today_gpp_exact.toml`, `calls_fade_gpp_exact.toml`. Flashback's tables also show the mean **finish percentile** (share of the
  real field matched or beaten), mean **points** and the **top-10% rate** beside the dollar ROI, and `--compare` their paired
  difference by week (`backtest.paired_metric`); the verdict line is still the ROI ship bar.

## Stacks

- `dfs stacks [--sheet-id <id>] [--no-sheet] [--refit] [--retro]` -- ranks every QB's stacks of one and two teammates (WR/TE, or a RB
  whose `Tgt%` is in the top third of the slate's RB1/RB2; with and without a bring-back) by simulated Top 1% rate against how much of the
  generated GPP field plays them, and writes the read-only **Stacks** tab (right after Suggested; top 20 stacks, top 8 games, the retro's
  track record on top; information only: no row is cued or tinted, and columns A and M stay blank where the `BUILD` cue and its
  `Always use: ...` line were until Removal F8, so nothing moves; `Top 1%` / `Lift` / `Lev` are colour-scaled and row 3 is the colour legend). Prints the same page; writes the sheet
  only where the tab exists. Before TFFB publishes ownership the field %/leverage columns read `-` (a CalPts stand-in drives the field). `--refit` refits
  the field model on the real standings (about two minutes, saved in `data/model_cache/stack_field.json`); `--retro` refits and reruns the retro
  that is the tab's track record (`data/model_cache/stacks_retro.json`, several minutes; run it after `dfs week close`). Math in `stacks.py`
  (pure), layout `stacks_tab.py`, I/O `sheet_stacks.py`, retro `sim/stacks_retro.py`, live inputs `stacks_inputs.py`. A plain `dfs sync` refreshes the tab
  (about a minute; never on `--live`, never fails the sync); `dfs week new` refreshes it on the new sheet after its sync. An information view: the verdict on its leverage signal (`tested` / `weak` / `untested`) is on the tab.
- `dfs setup pool-blocks [--sheet-id <id>] [--write]` -- Player Pool's position blocks on an existing sheet
  (`sheet_pool_blocks`, dry run unless `--write`): rows a block grew into (`weekly_reset.PLAYER_POOL_NAME_BLOCKS`;
  DST 90-109 from Dec 6) get every per-row formula and label of the block's last row (`sheet_formula_ranges.shift_rows`;
  a non-blank row is refused), Used/In are rewritten by `sheet_pool_usage`, the Name/Overflow/Pool formulas by
  `sheet_pool_formulas.write_pool_formulas` (a full block drops its tag separators rather than cut a player; both
  caps from `block_cap`), and Overflow cells at rows no block starts on are cleared. Doctor's `pool-blocks` check is
  `pool_block_problems`.
- `dfs setup lineup-columns` / `dfs setup pool-columns [--sheet-id <id>]` -- fold Lineups down to its 11 build columns
  (`lineup_columns.LINEUPS`) and Player Pool to its 12 (`lineup_columns.POOL`; a sheet without the build columns keeps the older fold)
  with collapsed column groups found by header, one level deep: the zone label columns stay visible and carry each
  zone's + (`lineup_columns`, pure; `sheet_lineup_columns.fold`, I/O: idempotent, flattens an older nested fold, reads
  back). `setup link-edge` and `setup reorder-columns` re-apply both (`cli._refold_lineup_columns`, fails soft). Template
  first, then each live sheet (`--slate thu` for a secondary slate's).
- `dfs setup build-columns [--sheet-id <id>] [--write] [--undo]` -- `vs Price`, `CashOwn`, `GppOwn` inserted right after `CalPts`
  on Player Pool and Lineups (`sheet_columns.BUILD_COLUMNS`; `sheet_build_columns`: `make_plan` from the sheet's real headers,
  `apply` re-reads, sends one all-or-nothing batch and reads back against EdgeRaw by name; `plan_undo` deletes exactly those
  three). Dry run by default. Formulas: `sheet_links.build_lookup_formula` (by player and header). Doctor: `build-columns`.
- `dfs setup pool-rows [--sheet-id <id>] [--write] [--undo]` -- folds Player Pool's spare empty rows (`sheet_pool_rows`: row
  groups only, nothing deleted); a sync calls `refresh` (nothing on a sheet never set up; keeps a fold Sam opened).
- `sources/nflverse_pbp._prior_pbp` -- last season's play-by-play, kept under `data/model_cache/` once `complete_season` says it
  is whole; this season's is asked for every sync. Tests: `tests/test_nflverse_pbp.py`.
- **What keeps a sync quick** (Dec 30 2026):
  - `http_cache.get` -- every nflverse / ffverse download: the kept copy (`data/http_cache/`) only when the server confirms
    it (ETag), and a crawling or cut-off connection dropped and resumed. Tests: `tests/test_http_cache.py`.
  - `sheet_scales.py` -- the hidden `Scales` tab: EdgeRaw's and PlayerPoolRaw's colour-scale ends and middles worked out
    once, read by the rules through `INDIRECT` (without it the first read after an EdgeRaw write waits about a minute).
    `doctor._check_scales` warns when it is missing or stale, and when a rule works its own anchors out again
    or the rules are gone. Tests: `tests/test_sheet_scales.py`.
  - `Source.lane` (`sources/base.py`, `sync._Fetches`) -- a slow source that reads no other source's output is fetched from
    the start on its site's own thread (TFFB, FantasyPros); guard, save and upload stay in order. Tests: `tests/test_sync.py`.
  - `EdgeSource.upload` + `SheetsClient.replace_tab` -- EdgeRaw in one value write with the Pool values in it, the filter and
    dropdown before it: each value write makes Sheets recalculate about 71,000 cells. Tests: `tests/sources/test_edge.py`.
  - `sheet_stacks.compute_ahead` (`cli._start_stacks`) -- the Stacks arithmetic on a thread while Sheets recalculates.
  - To see where the time goes: `DFS_PROFILE=1 dfs sync`.
- `dfs setup stacks [--sheet-id <id>]` -- creates (or rebuilds) the Stacks tab right after Suggested. Template first, then live, `dfs doctor` after
  (check `stacks-tab`). Needs `dfs stacks --refit` once.

## Entries and DK Upload

- `dfs entries record [--csv <file>] [--h2h posted|joined|both] [--from-sheet] [--sheet-id <id>] [--dry-run]` -- at lock, after entering
  (`entered.py`): DK's entries file downloaded again (newest in Downloads, refused when it is another week's), else
  the Lineups tab; writes `data/entered/<season>-wk<NN>.json` (each lineup, its contests, its source build: 8+ of
  9 players in one saved build of the week, else "own"). `week close` warns when the week has none. Recording again (after
  late swap, the normal path) replaces the record, prints what changed lineup by lineup (`entered.changes`) and appends every
  version to `<season>-wk<NN>.history.jsonl` (`entered.versions`, `entered.before_lock`); a file downloaded after lock reads
  (`(LOCKED)` cells, `entries._ID_AT_END`; no kickoffs, so the week is proved by its DK ids against the synced slate,
  `entered.on_synced_slate`).
- `dfs entries fill [--csv <file>] [--write] [--again] [--dry-run] [--sheet-id <id>]` -- DK's entries file (newest in
  Downloads, by header) onto `DK Upload`: one row per Classic main-slate entry; **Sam picks each entry's `Lineup`**
  (dropdown) and nothing is ever auto-assigned (`Suggested` is a grey hint, `entries.suggest_pick`, the hook
  Contests Phase 2's "Best in" replaces); re-runs match rows by Entry ID and never overwrite a dropdown; `--write` writes
  `upload_<timestamp>.csv` (only set entries DK does not hold); `--again` after a late swap; a started player is never
  touched. `dfs entries print` lists every lineup as `Name (ID)` (CalPts, ProjPts, Own% first). Needs
  `dfs setup dk-upload` (DK Upload's layout: `lineups.DK_UPLOAD_SHEET_HEADER`; template first) once per sheet.

## Sunday: the Week page (the Cockpit tab is retired)

- The Cockpit tab was removed in December 2026 (removal F10; `cockpit.py` and `sheet_cockpit.py` are gone, `dfs setup
  cockpit` with them, and `dfs doctor` lists a leftover tab as `retired-tab`). Sunday's last 90 minutes are the Week
  page's Lock view (`lock_state.py`, `week_sunday.py`; `docs/WEEK_PAGE.md`). `late-swap` still saves its run to
  `data/cockpit/late_swap.json` (`late_swap_store`) for the page, and every sync, `late-swap` and `week new` save the
  Lineups tab's built lineups for it (`cli._save_sheet_lineups` -> `week_inputs.save_sheet_lineups`; the live sheet in
  config.toml with a week in its title only, fail-soft). `stacks_tab.clock` is the Eastern clock the Cockpit used to own.

## Contests, tiers and money

- `dfs contests plan [--week N] [--budget X] [--no-sheet]` -- terminal only (`contest_plan.py`): this week's plan
  by format (`[contest_plan]`, code defaults: Showdown at most $5, N-max GPPs with 2,000+ entrants at most $10,
  the rest of the Bankroll tab's Weekly Budget to double-ups, 50/50s, H2Hs and SE GPPs under 1,000 entrants),
  last week against it, ROI and effective rake (`1 - prize_pool/(entries x fee)`) by format and field size, and
  the H2H regulars to avoid (0-3 or worse, or under 30% over 5+). `week close` prints its one line ("spent $X vs
  plan $Y (by format)": facts, no "over"). Leaves `contest_plan` and `ledger` for the Week page (`week_inputs.save_input`).
- **Contest tiers** (`contest_tiers.py`, evidence in `docs/CONTESTS.md`): rules, not a lobby list. A / B / C / Avoid from a contest's
  format, fee, field, entries per user, prize pool and min-cash, with the rake, a reason and flags; the Weekly Budget splits about
  60 / 30 / at most 10% (and $15) across A / B / C. On the Week page: the plan in dollars, what to look for, the day's reminder
  and the entries drop's spend by tier against the plan before lock. `dfs contests plan` adds the tier view; `week close`
  prints one line (planned against spent by tier). `[contest_plan] casual_eligible = false`: Sam is not eligible for Casual contests.
- `dfs contests dupes [--weeks 4,5,6] [--dry-run]` -- refits the copies estimate on the saved standings (each week held
  out, ownership too), prints the error, saves `data/model_cache/dup_calibration.json`; files only. `week close` reruns it.
- `dfs bankroll stakes [--propose] [--no-sheet] [--sheet-id <id>]` -- rebuilds the **STAKES** block on Bankroll
  (to the right of the ledgers, `sheet_stakes.STAKES_FIRST_COLUMN`): his ROI / cash rate / weekly SD / entries by
  format, this season and all seasons in the contest log, and this week's plan from the tab's own Weekly Budget
  (`week.BANKROLL_WEEKLY_BUDGET_CELL`, never a second copy in config) and the optional `[stakes]` rules
  (`max_pct_bankroll_per_week`, `max_entry_fee_pct`, `split`). Math in `stakes.py`; phrased as arithmetic on his
  own settings, never advice. `--propose` prints suggested rule values with the arithmetic and writes nothing.
  `dfs week new` and `dfs week close` rebuild the block (never failing); `doctor` flags a sheet without it.
  **One source of truth** (Dec batch): this season's Cash / GPP / All formats totals are the Season tab's
  (`sheet_stakes.read_season_weeks`, by header; `stakes.with_season_totals`), the contest log gives the format split,
  and every week where the two differ is listed (`stakes.season_differences`). The week's spend and largest entry
  are shown against the `[stakes]` rules, else against the proposal (`stakes.spend_lines`): information, nothing
  is capped or shown as a warning.
- **Sam's Season edits win** (`season_edits.py`): every Season cell the tool writes is recorded in
  `data/contests/season_written.json` (by season and row label); `season.write_week_close(..., season=, kept=)`
  leaves a cell holding anything else as he typed it and the close prints the difference. `dfs bankroll carry`
  also re-reads the slate it carried from onto this sheet's Season tab (the `"12 Thu"` row).
- **Season against Bankroll** (`season_check.py`): the close reads Bankroll once, so a boost, promo or settled bet
  typed later left Season behind until the next `week new`. `dfs week close --money-only` (`cli._refresh_money`)
  re-reads the money alone; it never writes the close record, and a week not closed yet (no `closed_week` record and no Ending on Season) keeps its row for its close.
  A Bankroll total that is an error or words stops it, naming the cell (`season.bankroll_number`), never a 0. The run log
  holds the run, but it never counts as a close (`runlog.is_run_of`, `PARTIAL_FLAGS`).
  The close ends with the comparison and `dfs doctor` repeats it (`cli._season_check_after_close`,
  `cli._money_warnings`: yellow, never a failure). The close starts with the bets that have no Won
  (`season_check.open_bets`) and times its steps (`step_timer.StepTimer`). Test: `test_money_only.py`.

- `dfs setup other-sports [--history] [--csv <file>] [--dry-run] [--sheet-id <id>]` -- once per sheet, template
  first: non-NFL DK contests get their own Bankroll ledger (`[bankroll.other]`, default rows 151-171, its line on
  row 11) and Season columns (`Other Net` / `Other Risked`, R/S), so Cash and GPP are NFL only and Ending
  Bankroll still counts every dollar; `--history` (never on the template) moves the season's non-NFL money out of
  GPP. `week new` / `week close` re-read the closed week's Season row from its own Bankroll. Doctor:
  `bankroll-other`, `season-other`.

## The close, Model Check and research

- **Model use (2026-12-02):** the double-up field is `CashOwn` where published (`sim_inputs.slate_field` / `cash_ownership_by_name` /
  `cash_field_basis`; `sim/field.build_field(cash_own=...)`, `FieldModel.cash_source`; `lineup_suggest.cash_dup_shares`,
  `chalk_watch.cash_column`; `[sim.lines] cash_own_field`; `du_line.OffsetCalibration.field`; `docs/SIM.md` "The double-up field is
  built from `CashOwn`"). The CalPts residual step: `calibration.fit_residual` / `apply_residual` / `term_flags` / `Residual`,
  `calpts_for_week(residual_signals=...)`, the flags `results_signals.attach_signal_flags` (training weeks) and `live_flags` (a live slate),
  `edge_finder._moved_players`, `[calibration] residual_signals` (default none), the backtest flag `calpts_flag.py` (`calpts_residual =
  "fade,matchup"`); `docs/CALCULATIONS.md` "The residual step". ValAdj and `vs Price` on CalPts (V1, 2026-12-08):
  `derived.val_adj` / `vs_price` / `rebase_val_adj` / `VS_PRICE`, called from `edge_finder._enrich` while `[projection]
  val_adj_on_calpts` (`edge_finder.val_adj_on_calpts`); the study `research/value_plays.py` (`python -m dfs.research.value_plays
  [--write]`, report in `docs/research/value/`, gitignored); the page's Value role `week_plays.VALUE_BAND` / `value_key`.
  `CalPts` is 0 for a player who is not playing: `calibration.not_playing` (`tests/test_calibration.py`). The stale-source
  rule (ST1, 2026-12-29) failed its bar and is not in any build: `research/stale_sources.py`,
  `docs/research/stale_sources/ST1_STALE_SOURCES.md`, `tests/research/test_stale_sources.py`.
  CalPts against the plain average of its sources (CAL1, open; `model_use.plain_average_frame` / `plain_average_gains`,
  measured at every close, switches nothing) and the history bench behind it: `research/history_bench.py` (`python -m
  dfs.research.history_bench [--only NAMES] [--lineups K] [--rebuild] [--fetch]`), lineup ideas on the 69 Sunday slates of 2018-2021
  (files in `data/research/history/`, gitignored), `docs/research/history/HB1_CALIBRATION_ON_PAST_SLATES.md`,
  `tests/research/test_history_bench.py`.
  Close-report lines: `model_use.py` (`valadj_gains`, `valadj_per_week`). Tests: `tests/test_cash_own_field.py`,
  `tests/test_calpts_residual.py`, `tests/test_model_use.py`, `tests/test_value_plays.py`.
- `dfs week close --research [--monthly]` / `dfs research close-report [--week N] [--only scorecards,refresh,stacks,calls,calls_flashback] [--monthly] [--deadline MIN]` -- Monday
  on autopilot (`close_research.py`; blueprint Phase D): **every week the weekly set**, `close_research.WEEKLY` = the `scorecards` stage
  (the four scorecards, `week_review.scorecard_inputs`: no builder, a minute or two, and `model_use.close_lines`: one line per
  change in use, each against the old way, "CashOwn field: line error 3.1 vs 4.4 (TFFB), 11 wks" / "ValAdj (CalPts) vs old: rank corr
  +0.037, 11 wks" / "CalPts residual (...): +0.3 pts/wk vs
  plain, 11 wks" / "CalPts lineups: -3.2 pts a lineup vs plain (SE 1.9), 13 wks", and a line says so when a change has not beaten the old way over its last four weeks: it never switches anything off); **the monthly set** (`MONTHLY` = the four stages
  below) runs after it, under what is left of the same deadline, on the first close of a calendar month (`first_close_of_month`: the
  Monday after the week's Sunday; Weeks 4, 8, 13 and 17 in 2026) or with `--monthly`. The stages run as child processes (each with a log under
  `data/research/close/<season>-wk<NN>/`; the parent stops any still running at the deadline, 45 min): `dfs research refresh --through
  <week>`, `dfs stacks --retro`, the plays model's `calls` (the week's calls scored into
  `data/research/calls_history.csv`, weights refitted; `research/plays_backtest.close_week`), and `calls_flashback` (`dfs backtest` of
  `calls_avoid_cash` against `today_cash` and `calls_fade_gpp` against `today_gpp`, Plan M M1.5's ban-only variants; settings in `research/settings/*.toml`, in the repo). Each fails soft.
  ONE report, `docs/research/weekly/<season>-wk<NN>-close.md` (gitignored): the close summary (what `week close` printed, plus the Contests
  tab's decisions block), each study's headline and ship-bar verdict, "changed since last week" against the previous close report. Nothing
  writes a sheet (`close-report` reads none at all). `week close --research` skips the studies, saying why, when the week is not scored yet.
- `dfs week close` also prints the **cash post-mortem** (`cash_postmortem.py`): the 10 biggest double-up casher /
  non-casher gaps (8%+ of the field) tagged in N cash builds / pool only / missed, every distinct cash build
  scored against the cash line, the entered cash lineup against its nearest build; rows appended to
  `data/contests/cash_postmortem.csv`, the summary left as `postmortem` for the Week page. `dfs lineups suggest`
  prints the **cash chalk check** (every CashOwn 30%+ player and how many cash builds hold him; display only).
- `dfs results update [--week N] [--all] [--sheet-id <id>] [--no-sheet]` -- scores every completed week against
  nflverse's actual stats and rebuilds the `Model Check` tab (also run at the end of `dfs week close`, which it
  never fails). Projection = last TFFB snapshot before each player's own kickoff (ESPN and the props likewise: the last snapshot before his team's / his own kickoff); flags/ValAdj recomputed from the
  raw archives with current code.

- `dfs research refresh [--through N] [--season S] [--only a,b]` -- the weekly offline reruns in one
  command, no sheet: the teammate-bump race, the field_own scores, the ESPN / props blend gate, `sim/contest_retro`, the optimizer's-curse study (`research/curse.py`), and the calibrated
  double-up Cash % offset (`sim/du_line_retro.py`; it saves the offset `[sim.lines] calibrated_cash_offset` shows Cash % against,
  default off, and says when it clears the bar; all three plug in through `refresh_summary(season, through)`, see `research/refresh.py`). Each fails soft; it writes
  `docs/research/weekly/<season>-wk<NN>.md` (gitignored; an `--only` run writes `-partial.md` instead) with one block per study (headline numbers, ship bar,
  "changed since last week" against the previous report), prints a line per study with its time. About two
  minutes, plus about 15 the first run after a week closes (the curse study's builder runs for the new week). Run after `dfs week close`.
- `dfs backtest [--weeks 2,4,5,6] [--settings <file.toml>] [--compare <file.toml>] [--fresh] [--workers N] [--no-report]` -- Flashback, the
  settings backtest: rebuilds each past week with today's `suggest_builds` from the last pre-lock snapshot (`curse.week_inputs`), on Sam's saved
  pool where the week has one (`pool_store`, `data/pools/<season>-wk<NN>.json`, written by every `dfs sync` and `dfs lineups suggest`; fail-soft,
  gitignored) else the constructed pool, enters the best `k` builds of each kind in the contests he entered (the standings' `srwildman` rows and the
  history log), and pays them against the real field (place among the real scores, shared with real copies, on the fitted payout table) beside his
  real lineups (as DK paid, and on the same table). ROI / cash rate / top-1% / ROI without the best ticket, "as entered" and "any build"; the
  standard errors are across weeks. `--compare` pairs two settings files (`--settings` minus `--compare`) with the ship bar's verdict. Settings TOML
  and the flag registry other sessions plug into: `backtest_settings.py` (`register(Flag(...))`, hooks `prepare` / `build` / `assign` / `choose` (the week's entries as one set), plugin modules in
  `PLUGIN_MODULES`). The search runs to the end (`seconds = 600` default; the live clock is 120 and its runs differ), so reruns give the same builds. Saved builds (`data/research/backtest/jobs/<fingerprint>/`) are keyed by settings + code, `--fresh` ignores them. Report in
  `docs/research/backtest/` (gitignored). Read-only: no sheet. Also `dfs research refresh --only backtest` (optional study). Math/orchestration
  `backtest.py`, text `backtest_report.py`.

## The plays model (shadow)

- `dfs plays [--position QB,RB] [--per N] [--no-save] [--inactives]` -- **the plays model, SHADOW** (Plan M M1; `plays.py`,
  `sim/plays_sim.py`): two calls per rosterable player, cash CORE / PLAY / NEUTRAL / AVOID and GPP TARGET / LEVERAGE /
  NEUTRAL / FADE, each with a score and one reason. The cash score is the sim's priced Cash % over near-optimal cash lineups
  (M1.6: chalk 30%+ is CORE unless a NON-chalk player at the price is 2+ points of Cash % better; AVOID is the bottom 30% by
  score within the position and never a player whose Cash % ties or beats every alternative at his price; FADE↓ is its
  measured effect, Model Check's record taken off his projection before the sim, not an override). The GPP score is the
  simulated top-1% share against GppOwn, with the tails stretches, the teammate bump for fresh OUT / Doubtful news minus what
  the projections already moved, the QB downgrade (`news_context`'s backup-QB fact, R8's measured -0.64 for WR / TE,
  `models/research/qb_downgrade.csv`), and a QB's best stack. `plays.contradictions` checks every label against the numbers in
  its reason (the backtest exits 1 on any); until the new labels clear the bar the Week page holds back a cash AVOID on 30%+
  chalk and any contradicted label ("no call: label under review", `plays.held_back`). Weights are a ridge fit toward a prior, walk-forward, saved in
  `data/research/calls_weights/`. Every `dfs sync` (and `week new`'s) adds a timestamped version to
  `data/week/inputs/<season>-wk<NN>-calls.json` and prints the "new must-plays" (calls that moved up). `--inactives` runs
  `dfs sync --live` first. Never writes a sheet. The Week page shows only the
  AVOID and FADE calls, shadow, with their records (Model vs sources, Saturday's Fades, the Overview; `docs/WEEK_PAGE.md`),
  with the hold-back above; CORE / PLAY / TARGET / LEVERAGE are still computed and scored but left the page in Removal F8.
  Backtest: `python -m dfs.research.plays_backtest run` (report in `docs/research/plays/`, gitignored). Flashback:
  `dfs backtest --settings research/settings/calls_cash.toml --compare research/settings/today_cash.toml`
  (flag `calls`: `true` = CORE locked + AVOID banned; M1.5's ban-only variants `"avoid"` with `calls_avoid_cash.toml` against
  `today_cash.toml`, `"fade"` with `calls_fade_gpp.toml` against `today_gpp.toml`).

## Sheet set-up and `dfs doctor`

- `dfs doctor [--sheet-id <id>]` -- read-only structural check (tabs
  exist, the Stacks tab is there, a retired tab (Player, Compare, Cockpit) is not, the Suggested tab is in the current layout (lock column, rules box; an old one
  says to run a plain `dfs lineups suggest`), `Exposure!H1` is the formula that counts built lineups (not a typed number), EdgeRaw's header matches `EDGE_COLUMNS`, `LINKED_EDGE_COLUMNS` is
  linked exactly once, Lineups' header repeats are where
  `LINEUPS_NAME_BLOCKS` expects, DK Upload's entries layout with its
  Lineup dropdown, typed-cell cue and protection exemption, and the hand-built per-row formula ranges on
  Results, Season, DkSalClean and PlayerPoolRaw have a formula on every row).
  Player Pool's and Lineups' native lookups are the current formula (`native-lookup-stale`: a baked EdgeRaw
  Name / NameKey letter an EdgeRaw column moved under; `dfs setup native-lookups` rewrites them, and a plain
  `dfs sync` does too), and every lookup's column number lands on the header it names in the SHEET's own
  PlayerPoolRaw / EdgeRaw row (`lookup-target-wrong`; the native indexes come from `sheet_native_links.raw_header`,
  never the code's column order). The hand-built lookups on PlayerPoolRaw, oddsFinal and SoSComb are found by header
  (`literal-lookups`; `sheet_literal_lookups`: INDEX/MATCH, no typed column number); an old typed-column
  VLOOKUP is named with its fix, `dfs setup header-lookups [--sheet-id <id>]` (`sheet_header_lookups`: rewrites
  only a cell that still holds the old VLOOKUP, re-reads first, one request per tab, reads back and writes a
  tab back if any value changed).
  Run this after any structural change, against both sheets. Never writes
  anything. `dfs setup repair-formula-ranges [--sheet-id <id>]` rewrites the
  gaps it reports; it also expects Results/Bankroll/Season divisions to carry their
  empty-state guard (`dfs setup guard-empty-states [--sheet-id <id>]` restores them).
- `dfs setup sheet --sheet-id <id>` -- the full one-time sheet build (pool
  deck, Player Pool's add-a-player control row, view tabs, EdgeRaw linking,
  filters, protection, styling), in the one order that works; its own docstring
  (`setup_sheet` in `cli.py`) explains why that order. Everything under
  `dfs setup ...` is also runnable as an individual step.

## Season-long

- `dfs season sync|waivers|lineups|check|trades|trade|ros|outlook|setup|doctor [--league <name> | --all]` -- Sam's season-long Sleeper leagues
  (`src/dfs/season_long/`; leagues in the gitignored `season.toml` beside config.toml, NOT config.toml) on their own
  **Season** sheet (season.toml's `sheet_id`; never the weekly DFS sheet, no template, nothing copied week to week).
  Rest-of-season points in each league's scoring (Sleeper's projections rescored, held-out accuracy in
  `docs/SEASON.md`), team value (redraft: playoff weeks weighted by the team's own playoff odds; chopped: the survival
  simulation with chopped rosters going to waivers by FAAB), a trade analyzer (`dfs season trade "Give A + $10 FAAB"
  "Get B"`, writes the Analyzer tab) and finder (`dfs season trades --get/--give/--keep/--partner/--shapes/
  --max-consensus-loss`; with no filter it reads the Trade Finder tab's targeting box). Every trade is measured
  from each side's best free waiver move, never crediting a pickup anyone could make. Market value = FantasyPros'
  public ROS consensus (archived daily and scored held out beside ours on Overview; lopsided ideas, over 125% for the
  partner, are hidden unless `--lopsided`). Phase 2: `waivers` (pickups by value to his team, a FAAB bid guide from the
  league's own claims, handcuffs, a chopped bid plan; the Waivers tab), `lineups` (this week's best lineup with
  floor-ceiling and close calls decided by the matchup: win, median game or survival; K/DEF streams; My Teams),
  `check` (the Sunday check, read-only), playoff-week schedules (Players) and manager activity (League).
  Phase 4 (`outlook`): playoff odds by simulating every remaining game (byes, divisions, the median game; the team
  spread scaled by `calibration.py`'s measurement on the leagues' real scores), a chopped league's survival curve for
  every team, strength of schedule (team and player), power rankings with the week-over-week move (`history.py`,
  `data/season/history/`), on the Outlook tab; Overview also carries "this week across leagues" (`across.py`) and an
  odds history line per league. `outlook --check` scores the simulation from earlier weeks against what happened
  (Brier, vs record-only and scoring-only models; `outlook_check.py`) and back-fills the history.
  Nothing is ever written to Sleeper. `dfs season doctor` is the Season sheet's structural check. Method: `docs/SEASON.md`.

## The tests

- **The tests** (`tests/conftest.py`; the study behind it is `docs/planning/audit/TEST_SPEED.md`). A bare `pytest -n 6 --dist loadfile`
  is the **editing run**: it leaves out every test marked `slow` (about a second or more: the lineup search's files,
  `tests/sim`'s long studies, individual tests elsewhere) and `browser` (Playwright, Chromium and Firefox; skipped anyway where an engine is not
  installed), says "N slow/browser/exhaustive tests not run", and **fails an unmarked test over 3 s** ("mark it slow or make it
  faster"; `--speed-guard SECONDS`, 0 turns it off). **Naming a file or a test (`pytest tests/test_plays.py`) runs everything
  in it.** **`pytest --full -n 6 --dist loadfile` is required before every PR**, locally, and CI runs the same with
  `-n auto`: a green default run proves nothing about the builder. `--exhaustive` adds the long versions of properties
  a shorter test already covers (the simulation-seed test's other three seeds). Mark a new slow test
  `@pytest.mark.slow` (a whole file: `pytestmark = pytest.mark.slow`). `--dist loadfile` keeps a module's fixtures on one
  worker (the default spread rebuilt a 41 s fixture on each). The data guard runs in every worker; only the controller
  snapshots `data/`. Then `ruff check .` and `ruff format --check .`. CI installs from the tracked `uv.lock`
  (`uv sync --locked --extra dev`): after changing a dependency in `pyproject.toml`, run `uv lock` and commit both. None of
  the tests need real credentials, a real sheet, or a browser.

