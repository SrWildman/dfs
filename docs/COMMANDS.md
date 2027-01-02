# Command reference

Every `dfs` command and option, generated from the CLI itself (`python -m dfs.commands_doc`), so it
cannot drift from the code. `dfs <command> --help` shows the same text. For *when* to run what, see
[WORKFLOW.md](WORKFLOW.md); for what a sheet column means, see
[SHEET_REFERENCE.md](SHEET_REFERENCE.md).

**You do not have to remember any of this:** run `dfs` with no arguments for a menu of the standard
week (the step that fits right now is marked), and it asks for anything a command needs -- a sheet
link, a CSV file, a player name -- instead of erroring. Typing the full command still works, and
leaving a required argument off a typed command asks for it too (in a terminal; scripts and pipes
get the usual error).

## Your standard week

This is what most weeks look like. Everything below it is reference.

| # | When | Run | What it does |
|---|---|---|---|
| 1 | Tuesday/Wednesday: a new week starts | `dfs week new "<url-of-the-sheet-copy>"` | Points the CLI at a fresh copy of the template, carries your bankroll and Results forward, runs a full sync. Then check `dfs status`. |
| 2 | Through the week, as lines and injuries move | `dfs sync` | Re-pulls every source into the sheet. Safe to run as often as you like. |
| 3 | In the sheet (no command) | Board, Slate Grid, EdgeRaw, Player Pool, Lineups | Research, tick your pool, build lineups. `dfs pool add/remove/list` does the pool without opening the sheet. `dfs lineups suggest` writes complete builds from your pool to the Suggested tab (Lineup Tools > Copy builds to Lineups drops one in); keep, lock, edit or drop builds there and run `dfs lineups suggest --iterate` to rebuild around your decisions. |
| 4 | Lineups are built | `dfs export -o lineups.csv` | Validates the slots on DK Upload and writes DraftKings' bulk-upload CSV. Before it: download DraftKings' entries file and run `dfs entries fill` (it lists the entries on DK Upload; you choose each entry's Lineup there), then run it again to fill the slots (`dfs entries fill --write` writes the upload file itself). `dfs entries print` lists every lineup as `Name (ID)`. At lock, after entering, download the entries file again and run `dfs entries record` (what went where, and which Suggested build each lineup came from). |
| 5 | Sunday, before and between kickoffs | `dfs sync --live` | Fast refresh of odds, DK statuses, TFFB projections (with projected ownership) and weather only; prints what changed. Then `dfs lineups late-swap` shows who is still swappable and the best swaps for them. |
| 6 | After the games (nflverse posts stats a day or two late) | `dfs week close` | Reconciles Cash/GPP into Bankroll and Results from the newest contest-history export in Downloads (or `--csv <file>`), keeps your DraftKings downloads (history copy, standings files) and rebuilds the Contests tab, then scores the week's projections into the Model Check tab. `dfs results update` does just the scoring, any time. |

Not sure what to run next? Run `dfs` on its own: it shows where you are in the week and the two or three commands that make sense right now.

## Global options

| Option | What it does |
|---|---|
| `--verbose / -v` | Show debug logging. |
| `--json` | Emit line-delimited JSON logs instead of console output. |
| `--profile` | Print wall-clock, API request count and the slowest phases when the command exits (same as DFS_PROFILE=1). |
| `--install-completion` | Install completion for the current shell. |
| `--show-completion` | Show completion for the current shell, to copy it or customize the installation. |

## Also used most weeks

Not part of the six steps above, but handy: checking where you are, a quick look at the best plays, and the commands the standard week calls for you.

### `dfs status`

Show whether config is set up and how fresh each data source is.

| Option | What it does |
|---|---|
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs week page`

Write one self-contained HTML page for the week and open it: today's steps (with the phrase to say and the command), then the week's plays by position (best value, cash core, GPP upside, fades), the slate (every game's total, spread, implied totals, line movement, weather, key injuries), what changed since the last sync, and each decision answered from outputs the tool already saved (the contest plan by tier, cash, GPP, unknowns, Sunday, the season-long leagues, last week), each with its trust (Proven / Shadow / Untested), ordered by the day of the week, and every command and phrase with when you last ran it. Read-only: no sheet, no network. A section whose input does not exist says "not run yet". `sync`, `lineups suggest`, `lineups late-swap`, `contests plan`, `season sync`, `season check` and `week close` rebuild it when they finish.

| Option | What it does |
|---|---|
| `--week INT` | Build the page for this week (default: the current week). |
| `--open` | Open the page in your browser (default: open it). Default: `True`. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs week serve`

Serve the Week page on this Mac only (127.0.0.1, a random token in the link it opens), with Claude Code beside it (folded until you press Ask Claude): ask in the chat without leaving the page, press a button to run any `dfs` command with live output, and drop DraftKings' entries file at lock and the history / standings at close. Claude Code runs here in the main checkout under your own login and asks you (Approve / Deny on the page) before anything that needs approval; commands that write take the run lock, so the chat, the buttons and a terminal cannot write at once. The page itself writes three things to the week's sheet: a player's Pool cell (Cash / GPP / none, the sheet dropdown's cell), a decision's line in Suggested's rules box, and the suggested starting pool; each re-reads the cell first and refuses on a change, takes the run lock, is read back and is logged to data/week/edits.log. A closed week is read only. Ctrl-C stops it. One server at a time: with one already running this opens its page instead of starting a second, and `--stop` stops it (by its pid, from data/week/serve.pid). `dfs week page` still writes the static file.

| Option | What it does |
|---|---|
| `--week INT` | Serve this week (default: the current week; an earlier week is read only). |
| `--port INT` | Port to listen on (default: any free one). |
| `--open` | Open the page in your browser (default: open it). Default: `True`. |
| `--sheet-id STR` | Read and write this sheet instead of config.toml's (a test copy). The page's writes go here. |
| `--stop` | Stop the running Week server (SIGTERM to the pid in data/week/serve.pid). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs doctor`

Read-only structural check: every tab named in config.toml exists, EdgeRaw's header matches derived.EDGE_COLUMNS, LINKED_EDGE_COLUMNS is linked exactly once (not zero, not twice) on Player Pool/Lineups/ PlayerPoolRaw, Lineups' header repeats fall exactly where LINEUPS_NAME_BLOCKS expects, and Bankroll's configured header rows aren't blank. Never writes anything. Exits non-zero on any failure -- this is the check that would have caught a stale template's missing tabs and drifted column positions before they broke `dfs export`/`dfs lineups clear`/`dfs setup link-edge` on a fresh weekly copy, instead of surfacing three commands later as a crash or a silently wrong formula. It also WARNS (without failing) when the bound Apps Script behind the `Set` dropdowns is not pasted or is older than apps_script/Code.gs, when fewer than 100 Odds API credits are left, and when a closed week's Season row is not what its Bankroll tab says (`dfs week close --money-only` copies it again).

| Option | What it does |
|---|---|
| `--sheet-id STR` | Check a different sheet instead of config.toml's -- e.g. a freshly made weekly copy or the canonical template, before pointing anything at it. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs week new`

Move config.toml to a new week's sheet copy: check the new sheet's structure (`dfs doctor`), carry the bankroll and Results log forward, clear last week's lineups, and run a full sync -- in that order, with one confirmation before anything is written.

| Option | What it does |
|---|---|
| `sheet_url STR` | URL (or bare ID) of this week's sheet, already copied from the template. **Required.** |
| `--week INT` | Override the auto-detected NFL week used to title the new sheet. |
| `--yes / -y` | Skip the confirmation prompt. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |
| `--reset-only` | Test mode: carry from --from, reset and read back THIS sheet only. config.toml, the sheet's title and local data are left alone, and nothing syncs. |
| `--from STR` | With --reset-only: the closed sheet to carry from (it is only read). |
| `--no-sync` | Set the sheet up without the first sync. A week that is already over is never synced (the sources only have the current week's players). |

### `dfs sync`

Fetch data sources and upload them to the connected Google Sheet. With `--slate thu` (a secondary slate): that slate's DraftKings draft group and its own sheet and files; player props are not pulled.

| Option | What it does |
|---|---|
| `--only STR` | Comma-separated source names to sync (default: all). |
| `--no-upload` | Fetch and store locally, skip Sheets. |
| `--week INT` | Override auto-detected NFL week. |
| `--season INT` | Override auto-detected NFL season. |
| `--live` | Re-sync only fast-moving sources (odds, DK statuses, the TFFB, Sleeper, FantasyPros and ESPN projections, weather, injuries, depth) plus edge, and print what changed in EdgeRaw's Flag column since the last sync. The Sunday-afternoon command -- not a substitute for a full `dfs sync`. |
| `--sheet-id STR` | Write to this sheet instead of config.toml's (e.g. the template). |
| `--props` | Player props from The Odds API (about 6 credits a game, see docs/WORKFLOW.md). A plain full sync pulls them ONCE per NFL week, on the first full sync of a Saturday or Sunday. With --live this refreshes only the games whose players' DraftKings status changed since the last pull (nothing spent if none did); on a full sync it forces a pull. A plain --live never spends credits, and every pull must fit the budget (credits left / NFL weekends before the monthly reset). |
| `--fixed-lines` | Score against the old FIXED lines (your season-median typed Cash Line, and [sim] gpp_target) instead of lines that move with the slate (the field's average score plus a margin, [sim.lines]). Kept for one season so the old and new numbers can be compared. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs lineups suggest`

Build complete lineups from your Player Pool and write them to the Suggested tab.

| Option | What it does |
|---|---|
| `--cash INT RANGE` | How many cash builds (0 for none). Default: `1`. |
| `--gpp INT RANGE` | How many GPP builds (0 for none): exactly this many when that many legal, different lineups exist. Left off, the rules box's Builds wanted line says how many, and with neither, two for every QB with a stack. |
| `--max-per-qb INT RANGE` | At most this many GPP builds for one QB (default 3, or the rules box's `any QB: 3` on Max exposure; this option wins over that line, and a QB's own line, `Geno: 5`, over both). Raised just enough, with a note, when that is too few for the builds you want. Also for --iterate. |
| `--no-write` | Print the builds here and leave the Suggested tab alone. |
| `--seconds FLOAT RANGE` | The search budget, in seconds of search work (default 120, or 12 for --iterate; a fresh run gives cash 40%, GPP the rest). A second is a fixed amount of search, about a real second on a Mac, so the same pool always gives the same builds. Raise it for a big pool when the run says the time limit cut it short. |
| `--fixed-lines` | Score against the old FIXED lines (your season-median typed Cash Line, and [sim] gpp_target) instead of lines that move with the slate (the field's average score plus a margin, [sim.lines]). Kept for one season so the old and new numbers can be compared. |
| `--gpp-entries INT RANGE` | Size of the GPP the builds are for. The duplicates each build is expected to share are read against it (shown on every GPP build; they rank only with --rank share). Default: `1000`. |
| `--double-up-entries INT RANGE` | Size of a double-up, for the warning on a cash build many entries are expected to share. Default: `3000`. |
| `--rank CHOICE` | What orders the GPP candidates: top1 (their Top 1% chance) or share (that chance divided by 1 + the identical entries expected). Default: `top1`. |
| `--iterate` | Rerun around what you decided on the Suggested tab: Keep / Rebuild / Drop / Vary N on each build, the lock ticks, names you typed over a player (they count as locks) and the rules box. Kept builds are only rescored; rebuilt and new ones are searched (about 15 s). --cash / --gpp are ignored: the rules box's Builds wanted line says how many. |
| `--round INT RANGE` | Bring an earlier round back: its builds, locks, decisions and rules, rescored and written as a new round (the state is kept in data/suggest_state/<week>.json). |
| `--only CHOICE` | With --iterate: rerun only this kind of build. `cash` searches the Default cash lineup again around the rules box (what the Week page's open-spot pick runs) and leaves every GPP build as is; `gpp` leaves the cash builds as they are. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs stacks`

Rank every QB's stacks of one and two teammates (with and without a bring-back) by what the simulator thinks of them against how much of the generated field plays them, and write the `Stacks` tab where the sheet has one (`dfs setup stacks` creates it). Prints the same page. Before TFFB publishes ownership the field rate and leverage are left out. An information view: the tab shows its retro track record beside it.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Write to a different sheet instead of config.toml's (the template, say). |
| `--no-sheet` | Print the ranking; write nothing. |
| `--refit` | Refit the field model on the real standings first, and save it (about two minutes). |
| `--retro` | Refit, then rerun the retro on the weeks with standings and save the track record the tab shows (several minutes). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs plays`

The plays model's calls (SHADOW, Plan M): for every rosterable player a cash call (CORE / PLAY / NEUTRAL / AVOID) and a GPP call (TARGET / LEVERAGE / NEUTRAL / FADE), each with one reason, from the synced slate (`data/current/edge.csv`), the simulator, our ownership, FADE, the tails study and the teammate bump when a starter is ruled out. Prints the top calls by position and the "new must-plays" (every call that moved up since the last version); every `dfs sync` recomputes them too. Saves a timestamped version to `data/week/inputs/<season>-wk<NN>-calls.json` (the Week page reads it in round M2). Nothing is written to a sheet (apart from what `--inactives`' sync writes).

| Option | What it does |
|---|---|
| `--position STR` | Only these positions, comma-separated (QB,RB,WR,TE,DST). |
| `--per INT RANGE` | Calls shown per label and position. Default: `3`. |
| `--week INT` | Override the auto-detected NFL week. |
| `--season INT` | Override the auto-detected NFL season. |
| `--no-save` | Print the calls; do not add a version to this week's record. |
| `--inactives` | The Sunday inactives check: run `dfs sync --live` first (it recomputes the calls), then print the calls and what moved up. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs entries fill`

Fill DraftKings' entries file from the lineups you chose on the DK Upload tab.

| Option | What it does |
|---|---|
| `--csv PATH` | Path to a DraftKings entries file (Edit entries). Left out, the newest one in your Downloads folder is used (found by its header row) and the command says which. |
| `--write` | Also write upload_<timestamp>.csv: only the entries you set that DK does not already hold. |
| `--output / -o PATH` | Where --write puts the file (default: here). |
| `--again` | After a late swap changed a lineup: rewrite only the entries whose lineup now differs from the slots on DK Upload. Nothing else on the tab changes. |
| `--dry-run` | Read and report only: write neither the DK Upload tab nor a file. |
| `--sheet-id STR` | Use a different sheet instead of config.toml's (e.g. the template). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs entries print`

Print every lineup on the Lineups tab in DraftKings' `Name (ID)` slot format, and write it to a file.

| Option | What it does |
|---|---|
| `--csv PATH` | Path to a DraftKings entries file. Left out, the newest one in your Downloads folder is used (found by its header row) and the command says which. |
| `--output / -o PATH` | Where to write the file (default: dk_lineups_<timestamp>.csv here). |
| `--sheet-id STR` | Read a different sheet instead of config.toml's. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs entries record`

Record what you entered this week, at lock: every lineup, its contest(s), and which Suggested build it came from (8 or more of its 9 players in one saved build of the week, any round) or "own".

| Option | What it does |
|---|---|
| `--csv PATH` | Path to DraftKings' entries file (Edit entries), downloaded after you entered. Left out, the newest one in your Downloads folder is used (found by its header row); with none, the Lineups tab is read. |
| `--from-sheet` | Read the Lineups tab even when an entries file is in Downloads. |
| `--sheet-id STR` | Read a different sheet instead of config.toml's. |
| `--dry-run` | Print the record; write no file. |
| `--h2h CHOICE` | This week's H2Hs: ones you posted, joined, or both (the ledger's H2H line). Left out at a terminal with H2H entries, it asks once; never when piped. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs export`

Validate paired lineups in the lineups tab and export DK's upload CSV.

| Option | What it does |
|---|---|
| `--output / -o PATH` | Path to write the DK bulk-upload CSV. **Required.** |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs lineups late-swap`

Check every built lineup in the Lineups tab against real kickoff times, then suggest what to swap: the best full re-fill of the open slots, the best 2-for-2 swaps and the best 1-for-1 swaps -- all within the $50,000 cap (locked players' salaries included), the roster slots (FLEX takes an RB, WR or TE), no DST against your own QB and at most one RB per game. Locked players never move.

| Option | What it does |
|---|---|
| `--top / -n INT` | How many swaps to show per kind (and per open slot for 1-for-1 swaps). Default: `3`. |
| `--metric CHOICE` | What to rank swaps by: CalPts, ProjPts or AggPts. Default: config.toml's [projection] default (CalPts, with ProjPts where CalPts is blank). |
| `--all-players` | Also consider the whole rosterable pool, not only your Player Pool. |
| `--goal CHOICE` | Rank swaps by the simulator's change in P(cash) or P(GPP); both are shown. Default: each lineup's Cash/GPP marker (column A of its Total row; one with no marker is cash only while no lineup is marked Cash). |
| `--fixed-lines` | Score against the old FIXED lines (your season-median typed Cash Line, and [sim] gpp_target) instead of lines that move with the slate (the field's average score plus a margin, [sim.lines]). Kept for one season so the old and new numbers can be compared. |
| `--field STR` | Score swaps against the REAL field of a live contest: the standings export you downloaded by hand after the 1 pm lock (DraftKings > the contest > export full standings). Pass a file (repeat for a Double Up and a GPP), or `auto` for the newest live exports in your Downloads folder (this week's, found by their content; the entries file there says each contest's format). Without it, swaps are scored against the projected-ownership line. |
| `--state CHOICE` | Where the games' state comes from. `live` (the default once a game has started): every started player's points so far from ESPN's public box scores (no download from DraftKings), swaps scored against the projected-ownership line on that state: the games already played are known, the rest simulated. If ESPN cannot be read it says so loudly and scores on projections alone. `projected`: ignore the games played (the old default). --field replaces it with the real contest export. |
| `--refresh-injuries` | Lay ESPN's game-day injury feed over the last sync's Avail first (Out, IR, Doubtful and Questionable only escalate a status, never clear one), and list what changed. Use it in the late window, after news breaks. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs week close`

End-of-week bankroll reconciliation -- currently a thin wrapper over `dfs bankroll sync --csv`; see below for why it isn't more than that yet.

| Option | What it does |
|---|---|
| `--csv PATH` | Path to a DK contest-history CSV export (My Contests > export). Left out, the newest history export in your Downloads folder is used (found by its header row; [contests] downloads_dir in config.toml changes the folder). |
| `--week INT` | Reconcile this week's ledger instead of the week the connected sheet's own title says it is. Only needed to hand-reconcile a specific week. |
| `--research` | After the close, run the offline studies unattended and write one report, docs/research/weekly/<season>-wk<NN>-close.md: every week the four scorecards (a minute or two); on the first close of a month (or with --monthly) also research refresh, the stacks retro, the plays model's calls and their Flashback bans (under 45 minutes). Fail-soft: the close itself is already done. |
| `--monthly` | With --research: also run the monthly studies, whatever the date. |
| `--money-only` | Only copy the Bankroll tab into Season again, in seconds: run it after fixing a bet or a promo on a week that is already closed. Reads no DraftKings file, books nothing, runs none of the close's other steps. Season cells you changed by hand are kept. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs results update`

Score every completed week that is not scored yet against nflverse's actual stats, then rebuild the `Model Check` tab from everything scored so far.

| Option | What it does |
|---|---|
| `--week INT` | Score this completed week even if it is already scored. |
| `--all` | Rescore every completed week (flags are recomputed with today's code). |
| `--sheet-id STR` | Write Model Check to this sheet instead of config.toml's (e.g. the template). |
| `--no-sheet` | Score to data/results/ only; do not touch the sheet. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs pool add`

Set EdgeRaw's Pool column to "Cash" for each name given, by exact match if one exists, else by substring -- multiple matches are printed (name, position, salary) and skipped rather than guessed at. A GPP build uses your Cash players too; mark one GPP on the Week page or in the sheet to keep him out of cash builds.

| Option | What it does |
|---|---|
| `names STR` | Player name(s) or substrings to add. **Required.** |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs pool remove`

Clear EdgeRaw's Pool column for each name given -- same matching rules as `dfs pool add`.

| Option | What it does |
|---|---|
| `names STR` | Player name(s) or substrings to remove. **Required.** |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs pool list`

Every currently-pooled EdgeRaw player, grouped by position.

| Option | What it does |
|---|---|
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs pool clear`

Clear every currently-pooled EdgeRaw player. Confirms first unless `--yes` is given -- this touches every pooled row at once.

| Option | What it does |
|---|---|
| `--yes / -y` | Skip the confirmation prompt. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs odds movement`

Diff the two most recent nfl_odds syncs and show which teams' lines moved the most -- what to check before re-running a full sync on Sunday. Needs at least two `dfs sync`/`dfs sync --only nfl_odds` runs this week; the first one has nothing to diff against yet.

| Option | What it does |
|---|---|
| `--top / -n INT` | Number of biggest moves to show. Default: `10`. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs odds snapshot`

Save the current betting lines (and nothing else): no sheet, no other source. Line movement for the week is measured against the week's opening lines, and the odds source only shows the current slate, so the opening is on record only if the lines were saved before the sheet was copied: run this early in the week (Monday or Tuesday morning), before `dfs week new`.

| Option | What it does |
|---|---|
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

## Reference: bankroll, logs and accounts (only when needed)

Reconciling results and keeping records, and one-time logins. `dfs week close` already calls `bankroll sync` for you, and `dfs week new` rebuilds the STAKES block (`bankroll stakes`).

### `dfs bankroll sync`

Classify contest entries into Cash/GPP and append new ones to the bankroll tab, then auto-fill Results (Week, Cash Pts, H2H Entered/Win -- Fix 2.16/2.17) from the same export, sorted into NFL weeks by each entry's own contest date rather than assuming the file is one week's worth. Cash Line and the team-colour columns in Results stay yours.

| Option | What it does |
|---|---|
| `--csv PATH` | Path to a DK contest-history CSV export (My Contests > export). Left out, the newest history export in your Downloads folder is used (found by its header row). |
| `--week INT` | Reconcile this week's ledger instead of the week the connected sheet's own title says it is. Only needed to hand-reconcile a specific week. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs bankroll carry`

Start this sheet's bankroll where the slate before it ended, by date: re-read that sheet's Ending Bankroll (and the PrizePicks and Underdog Endings) into this sheet's Starting cells, with a read-back.

| Option | What it does |
|---|---|
| `--dry-run` | Say what would change; write nothing. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs bankroll stakes`

Rebuild the STAKES block on the Bankroll tab: your own ROI, cash rate and weekly volatility by format (this season and every season in the contest log), and this week's plan from the Weekly Budget on the tab and the rules you set under `[stakes]` in config.toml. Arithmetic on your history and your rules, not advice. `--propose` only prints; the block is rebuilt from scratch each run and nothing else on the tab is touched (it refuses if its area holds anything that is not a STAKES block).

| Option | What it does |
|---|---|
| `--propose` | Print values for max_pct_bankroll_per_week and max_entry_fee_pct worked out from your own bankroll and weekly volatility, with the arithmetic. Read-only: nothing is written anywhere. |
| `--no-sheet` | Print the plan; do not write the STAKES block to the sheet. |
| `--sheet-id STR` | Read and write this sheet instead of config.toml's (e.g. the template: template first, then the live sheet). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs contests update`

The contest side of `dfs week close`, on its own: keeps the history export and moves new standings files out of Downloads (DraftKings only serves standings for about two weeks), reads them, logs their ownership, fills Results' blank Cash Line from the configured double-up, and rebuilds the Contests tab. Never contacts DraftKings.

| Option | What it does |
|---|---|
| `--csv PATH` | A DraftKings contest-history export. Left out, the newest one in your Downloads folder ([contests] downloads_dir) is used, found by its header row. |
| `--sheet-id STR` | Write the Contests tab to this sheet instead of config.toml's (the template first). Results' Cash Line is only ever filled on config.toml's own sheet. |
| `--no-sheet` | Keep the files and run the engine; touch no sheet. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs contests plan`

The weekly contest plan and what last week spent, from your own contest log (Plan D item 3): the Weekly Budget split by format (`[contest_plan]` in config.toml) and by tier, last week's spend by format, ROI by format (this season and all seasons), the effective rake by format and field size, and the H2H regulars. Writes no sheet; saves the plan and the ledger (blueprint Phase B) for the Week page.

| Option | What it does |
|---|---|
| `--week INT` | Check this week against the plan (default: the last one played). |
| `--budget FLOAT` | The weekly budget to plan with (default: the Bankroll tab's Weekly Budget). |
| `--no-sheet` | Read no sheet (the plan then has no total cap). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs contests analyze`

Merges your DraftKings history into a durable log, tags every contest with its series and format, scores how tough each series is (and your head-to-head record), and, given a folder of standings files, measures how the fields build their lineups. Writes CSVs under --out and prints a short summary; it never touches a sheet and never contacts DraftKings.

| Option | What it does |
|---|---|
| `--history PATH` | A DraftKings My Contests -> History export (CSV). Repeat for several; they are merged into the durable log, deduplicated by Entry_Key. **Required.** |
| `--standings PATH` | A folder of contest-standings-<id>.csv files and/or zips of them (searched recursively). |
| `--out PATH` | Where the log and the CSVs are written. Default: `data/contests`. |
| `--me STR` | Your DraftKings username. Default: `srwildman`. |
| `--players PATH` | CSV of players: Name, Team, Position, Opponent and optionally Salary (EdgeRaw has them), with Season and Week columns to cover several weeks. Without it each week's players come from the last DraftKings salary snapshot before that week's lock (data/raw/draftkings). |
| `--slate-index STR` | Which slate-scoring index is shown beside each week's fitted effect, and is the 'index' comparator: top_n_lineup, p95_optimal, points_per_game, or 'none' to leave it out. Default: `top_n_lineup`. |
| `--slate-index-file PATH` | A season,week,index CSV to use instead of computing the index. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs contests dupes`

Calibrate the expected-copies estimate on your own saved standings (Plan K item 3): fits `copies = scale x entries x ownership product ^ exponent` per format (double-ups on CashOwn, GPPs on GppOwn), scoring each week on a fit without it (ownership too is fitted without that week), and prints the held-out error. Saves `data/model_cache/dup_calibration.json` for the Week page's consensus block. About a minute; reads files only, no sheet. `dfs week close` reruns it.

| Option | What it does |
|---|---|
| `--weeks STR` | Comma-separated weeks to calibrate on (default: every week with saved standings). |
| `--dry-run` | Print the fit and its error; save nothing. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs week review`

Review a closed week from its saved standings and builds, for the Week page (Plan K, K2): what won and how the field built by contest type, with your lineups beside it; the process scorecard (spend by tier against the plan, the chalk decisions against what you played, your overrides from the nearest build and their points); your GPP exposure against the actual and the predicted ownership; and how good our numbers are (CalPts against TFFB by week, Cash % shown against the cash rate, each signal's record); edge at lock (blueprint Phase D: your cash lineups against the field on the four-source consensus, `data/contests/edge_at_lock.csv`); on a small slate (4 games or fewer) its small-slate scorecard row (TFFB's ownership against ours, duplication, the double-up line, the cash rate: measure only, `small_slates.csv`); and the Close view (the week line, what decided it, you against the build, the four scorecards, the tiles, the one thing). Files only: `data/week/inputs/`, `data/contests/scorecard.csv`, `cash_shown.csv`, `edge_at_lock.csv` and `small_slates.csv`; no sheet. `dfs week close` runs it at its end.

| Option | What it does |
|---|---|
| `--week INT` | The closed week to review (default: the contest log's newest week). |
| `--only STR` | Run only these parts, comma-separated: field_review, scorecard, exposure, numbers, edge_at_lock, small_slate, close (e.g. --only edge_at_lock,close to backfill the Close view of a past week). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs ownership log`

Logs one contest's actual per-player ownership into the durable local ownership log (`data/ownership_log.csv`) -- a standalone record, not a calibration pipeline (the ProjOwn-vs-actual calibration this was originally meant to feed is dropped, Week 3 follow-ups Item 3; see `ownership.py`'s module docstring). File-based on purpose, not automated -- see that same docstring for why an automated per-contest fetch was investigated and deliberately not shipped. Safe to re-run against the same file: replaces that contest's rows rather than duplicating them.

| Option | What it does |
|---|---|
| `--csv PATH` | Path to a DK 'export full standings' CSV, downloaded from a real contest's results page (a per-contest export, not the account-level contest-history one). **Required.** |
| `--contest-id STR` | Defaults to the CSV filename's own contest ID (DK names these contest-standings-<id>.csv) -- pass this only if the file's been renamed. |
| `--week INT` | Defaults to the current NFL week. |
| `--season INT` | Defaults to the current season. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs news changes`

Print a week's rows from the news change log, oldest first: when each change was seen (Eastern; the time of the sync that saw it, not of the news itself), who, the field, and the value before and after. Status changes by default. Read-only: it reads `data/news/changes.csv` and nothing else.

| Option | What it does |
|---|---|
| `--week INT` | The NFL week (default: the current one). |
| `--season INT` | The season (default: the current one). |
| `--field STR` | Which fields, comma-separated: status, proj_tffb, proj_sleeper, proj_fantasypros, proj_espn, proj_props, proj_agg, calpts, own_tffb, cash_own, gpp_own, spread, total, or all. Default: `status`. |
| `--player STR` | Only names containing this text. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs news backfill`

Rebuild the news change log (`data/news/changes.csv`) from every saved EdgeRaw snapshot (`data/raw/edge/`): each snapshot against the one before it, one row per changed field. Append-only and safe to run twice: a snapshot already in the log is skipped, so a second run adds nothing. `dfs sync`, `dfs sync --live` and `dfs lineups late-swap --refresh-injuries` keep the log current by themselves; run this once to load the season so far, or after a sync warned that the log was not updated. Reads and writes files only: no sheet.

| Option | What it does |
|---|---|
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs lineups clear`

Clear last week's typed-in lineup data (Lineups/Player Pool name columns, DK Upload) so the sheet's ready for a new week.

| Option | What it does |
|---|---|
| `--yes / -y` | Skip the confirmation prompt. |
| `--sheet-id STR` | Clear a different sheet instead of config.toml's -- e.g. a fresh weekly copy or the canonical template, before pointing config.toml at it. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs auth tffb`

One-time interactive login to The Fantasy Footballers (DFS Pass).

### `dfs auth fantasypros`

One-time interactive login to FantasyPros (Part C -- anonymous projection pages cap at 10 players/position behind a registration wall; a logged-in session is required for full weekly projections).

### `dfs bankroll build-betting-ledger`

Round 5, item 7a: insert the hand-entered Betting ledger above the Cash ledger (see `sheet_bankroll_view.py`'s module docstring for why above Cash rather than below GPP), wire its Net into the existing Weekly Net rollup, and add the weekly summary row + pending-bet note.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Build on a different sheet instead of config.toml's -- template first, then live, per the two-sheet rule. This is a one-time structural build, not a per-week command. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

## Reference: season-long leagues and the Season sheet (only when needed)

Your Sleeper leagues (in `season.toml`), on their own Season sheet: rest-of-season values in each league's scoring, playoff odds (survival odds in a chopped league), a trade analyzer and a trade finder. Nothing here touches DraftKings or the weekly sheet. `dfs season setup` once, then `dfs season sync`; docs/SEASON.md has the method.

### `dfs season sync`

Sync every league from Sleeper, rebuild values, and write the Season sheet (a few minutes for four leagues). The sync runs no trade finder this season (`dfs season trades` does, on request), so --top and --open change nothing until it is back on.

| Option | What it does |
|---|---|
| `--league STR` | A league's short name from season.toml (e.g. Bourbon). |
| `--all` | Every league in season.toml. (the default). |
| `--top INT` | Trade ideas kept per league. Default: `20`. |
| `--open` | Leave out the extra ideas for season.toml's buy list and your weakest spot. |
| `--no-sheet` | Print only; write nothing. |
| `--sheet-id STR` | A Season sheet other than season.toml's. |

### `dfs season lineups`

This week's recommended lineup per league: each starter's floor-ceiling, close calls decided by the matchup (win probability, the median game, or survival in a chopped league), K/DEF streams. Sam sets them in Sleeper by hand; nothing is written to Sleeper. Writes My Teams.

| Option | What it does |
|---|---|
| `--league STR` | A league's short name from season.toml (e.g. Bourbon). |
| `--all` | Every league in season.toml. (the default). |
| `--no-sheet` | Print only; write nothing. |
| `--sheet-id STR` | A Season sheet other than season.toml's. |

### `dfs season check`

The Sunday check across every league: your lineups as set in Sleeper against byes, empty slots and OUT / Doubtful / Questionable (Sleeper's status plus ESPN's game-day feed), each with the swap to make. Read-only: writes nothing anywhere.

| Option | What it does |
|---|---|
| `--league STR` | A league's short name from season.toml (e.g. Bourbon). |
| `--all` | Every league in season.toml. (the default). |

### `dfs season waivers`

Free agents ranked by what each adds to your team (the drop that pays for him, this week apart), with a FAAB bid guide from the league's own claims, handcuffs to stash, and a chopped league's bid plan. Writes the Waivers tab (sync also does).

| Option | What it does |
|---|---|
| `--league STR` | A league's short name from season.toml (e.g. Bourbon). |
| `--all` | Every league in season.toml. (the default). |
| `--player STR` | One free agent: what he adds and what to bid ("Bo Nix"). |
| `--top INT` | Pickups per league. Default: `5`. |
| `--no-sheet` | Print only; write nothing. |
| `--sheet-id STR` | A Season sheet other than season.toml's. |

### `dfs season trades`

Find realistic trades: you gain, the partner gains by our model, and the market calls it fair for them. Writes this league's ideas onto the Trade Finder tab.

| Option | What it does |
|---|---|
| `--league STR` | A league's short name from season.toml (e.g. Bourbon). |
| `--all` | Every league in season.toml. |
| `--get STR` | Land a player or a position ("Bijan", "RB"). |
| `--give STR` | Sell a player or move a position ("Garrett Wilson", "WR"). |
| `--keep STR` | Untouchables, never offered ("Nacua, Love"). |
| `--players STR` | Trades moving any of these either way ("Hubbard, Coleman"): yours are sells, the rest buys. |
| `--partner STR` | One team only ("Team 4", a team or manager name). |
| `--shapes STR` | You give - you get: 1-1, 2-1, 1-2, 2-2 (default all). |
| `--max-consensus-loss STR` | How far below fair (by the market) the partner may come out (5%). |
| `--top INT` | Ideas to keep. Default: `20`. |
| `--lopsided` | Also show ideas the market has over 125% for the partner (with the FAAB to ask back). |
| `--open` | With no filter, leave out the extra buy-list / weakest-spot ideas. |
| `--from-sheet` | Use the Trade Finder tab's targeting box (also used when no filter is given). |
| `--no-sheet` | Print only; write nothing. |
| `--sheet-id STR` | A Season sheet other than season.toml's. |

### `dfs season trade`

Analyze one trade: each side's change in team value (regular season and playoffs, or survival in a chopped league), the market's view, and a one-line verdict. Writes the Analyzer tab.

| Option | What it does |
|---|---|
| `give STR` | What you give: "Garrett Wilson, Tuten + $10 FAAB". **Required.** |
| `get STR` | What you get: "Bijan Robinson". **Required.** |
| `--league STR` | A league's short name from season.toml (e.g. Bourbon). |
| `--partner STR` | The partner, when what you get is only FAAB. |
| `--no-sheet` | Print only; write nothing. |
| `--sheet-id STR` | A Season sheet other than season.toml's. |

### `dfs season ros`

Rest-of-season points in a league's scoring (top players), or with --check the accuracy of the blend against the season and last-3 averages on this season's finished weeks.

| Option | What it does |
|---|---|
| `--league STR` | A league's short name from season.toml (e.g. Bourbon). |
| `--all` | Every league in season.toml. |
| `--check` | The held-out accuracy check of the blend. |
| `--top INT` | Players to list. Default: `25`. |

### `dfs season outlook`

Playoff odds (byes, divisions), chopped survival curves, power rankings with their week-over-week move, and strength of schedule for every team and player, by simulating the rest of each league's season. Writes the Outlook tab (sync also does). With --check, scores the simulation from earlier weeks.

| Option | What it does |
|---|---|
| `--league STR` | A league's short name from season.toml (e.g. Bourbon). |
| `--all` | Every league in season.toml. (the default). |
| `--check` | The held-out check: the odds from earlier weeks scored against what happened (Brier), and the odds history back-filled from the leagues' own matchups. |
| `--no-sheet` | Print only; write nothing. |
| `--sheet-id STR` | A Season sheet other than season.toml's. |

### `dfs season setup`

Build (or rebuild) the Season sheet's tabs, pickers, targeting box and protection. Keeps what is typed in the pickers and the box. Then run `dfs season sync`.

| Option | What it does |
|---|---|
| `--sheet-id STR` | A Season sheet other than season.toml's. |

### `dfs season doctor`

Read-only structure check of the Season sheet.

| Option | What it does |
|---|---|
| `--sheet-id STR` | A Season sheet other than season.toml's. |

## Reference: the lineup simulator (only when needed)

The Typical, Big night, cash chance and Top 1% on each Lineups Total row are written by every `dfs sync` (the cash chance and Top 1% are measured against lines that move with the slate; `--fixed-lines` on `dfs sync`, `dfs lineups suggest` and `dfs lineups late-swap` gives the old fixed ones); these commands rebuild or check the correlations behind them. They read the model cache `dfs model fetch` fills and never touch a sheet.

### `dfs sim fit`

Rebuild models/sim/correlations.csv (and the QB1-TE1 team-shape table beside it) from the cached history (about a minute).

| Option | What it does |
|---|---|
| `--n-boot INT` | Bootstrap resamples for each interval. Default: `1000`. |
| `--seed INT` | Seed for every random draw. |
| `--out-dir PATH` | Where to write (default: models/sim/). |
| `--through INT` | Last season to fit on. Default: the shipped model's last complete season; the current season (`dfs model fetch` first) adds the weeks played so far. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs sim backtest`

Back-test on 2023-2025: random legal lineups, correlations fitted on 2014-2022 only (about 30 minutes at the defaults; lower --lineups-per-week for a quick look).

| Option | What it does |
|---|---|
| `--lineups-per-week INT` | Random legal lineups per week. Default: `200`. |
| `--n-sims INT` | Simulations per lineup. Default: `10000`. |
| `--seed INT` | Seed for every random draw. |
| `--jobs INT` | Worker processes (the result does not depend on it). Default: `1`. |
| `--save` | Also write the report to models/sim/backtest.md. |
| `--results PATH` | Also write the per-lineup results (parquet). |
| `--from-results PATH` | Print the report for saved per-lineup results instead of re-simulating. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs sim script`

Game script: does a pair's correlation depend on the spread or the team's implied total, do the projections already price it, and does any conditional table beat the pooled one on 2023-2025? Fetches the play-by-play for the mechanism tables (cached under data/model_cache). About 15 minutes on four cores with the defaults; `--lineups 0` skips the slowest part. Never touches a sheet.

| Option | What it does |
|---|---|
| `--lineups INT` | Lineups per family and week for the lineup-level test (0 skips that part). Default: `50`. |
| `--jobs INT` | Worker processes for the lineup-level test. Default: `1`. |
| `--shuffles INT` | Shuffled-context scans behind the chance flags. Default: `200`. |
| `--null-draws INT` | Shuffled-context tables behind the out-of-sample control. Default: `300`. |
| `--seed INT` | Seed for every random draw. |
| `--save` | Also write the report to models/sim/script.md. |
| `--results PATH` | Also write the per-lineup results (parquet). |
| `--from-results PATH` | Use saved per-lineup results instead of re-simulating them. |
| `--keep PATH` | Also pickle the whole analysis, to re-render the report without refitting. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs sim demo`

Two lineups from 2025 week 12 -- one stacked around Patrick Mahomes, one not -- and the portfolio.

| Option | What it does |
|---|---|
| `--cash-line FLOAT` | Cash line in points (default 145). |
| `--gpp-target FLOAT` | GPP target in points (default 190). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

## Reference: the UM model and the research pack (only when needed)

The player-outcome model behind CalPts, Floor and the simulator's distributions, and the study pack that measured the Edge Finder's constants. Nothing here touches a sheet or needs a login; `dfs model fetch` fills the cache `dfs sim fit` reads.

### `dfs model fetch`

Download or refresh the public nflverse / ffopportunity history into data/model_cache/.

| Option | What it does |
|---|---|
| `--refresh-all` | Re-download completed seasons too (they never change). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs model train`

Rebuild the artifacts: holdout comparison, shipping decision, shipped models, distribution tables and backtest.md. Run it once a season, or on demand; it needs `dfs model fetch` first.

| Option | What it does |
|---|---|
| `--through INT` | Last season to train on (default: the last complete season in the cache). |
| `--out-dir PATH` | Where to write artifacts (default: models/um/). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs model backtest`

Print the holdout and calibration tables. By default this recomputes them from the cache (about half a minute) without writing anything; `--saved` prints the report that shipped with the artifacts.

| Option | What it does |
|---|---|
| `--saved` | Print the shipped backtest.md instead of recomputing. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs model info`

Show the shipped artifacts: version, training seasons, chosen method per position, holdout metrics and the scikit-learn version they were built with (flagging a mismatch).

| Option | What it does |
|---|---|
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs research fetch`

Download the 2014-2025 public history the studies read (player and team stats, ffopportunity, the schedule, injury reports and a reduced play-by-play) into data/model_cache/ and data/research_cache/.

| Option | What it does |
|---|---|
| `--refresh` | Re-download seasons already cached. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs research run`

Rebuild the study outputs under models/research/ from the cache (no network).

| Option | What it does |
|---|---|
| `--study STR` | r1, r2, r3, r4, r5, r6 or all. Default: `all`. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs research refresh`

Rerun the weekly offline studies with the closed weeks so far and write one report.

| Option | What it does |
|---|---|
| `--through INT` | Last closed week to include (default: the newest scored week). |
| `--season INT` | Override the auto-detected NFL season. |
| `--only STR` | Comma-separated studies to run: bump, ownership, shadows, contest_retro, curse, du_line; backtest (the Flashback backtest, about 6 minutes) runs only when named here. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs research close-report`

Monday's offline studies and their one report, on their own (`dfs week close --research` runs the same after the close): every week the four scorecards; on the first close of a month (or with --monthly) also research refresh, the stacks retro, the plays model's calls and their Flashback bans against today. Reads no sheet and writes none; the stages run side by side, each with a log under data/research/close/. Writes docs/research/weekly/<season>-wk<NN>-close.md and prints a 15-line summary.

| Option | What it does |
|---|---|
| `--week INT` | The closed week to study (default: the newest scored week). |
| `--season INT` | Override the auto-detected NFL season. |
| `--only STR` | Comma-separated stages: scorecards, refresh, stacks, calls, calls_flashback (default: the scorecards, plus the other four on the first close of a month or with --monthly). |
| `--monthly` | Also run the monthly studies (refresh, stacks, calls, calls_flashback). |
| `--deadline FLOAT` | Minutes after which a stage still running is stopped. Default: `45.0`. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs backtest`

Would these build settings have made money? Rebuilds each week with today's code from the last pre-lock snapshot (no lookahead), on your pool where one was saved (`data/pools/`, written at every sync and `suggest`; earlier weeks use the constructed pool of the contest retro), puts the builds into the contests you actually entered and scores them against those contests' real fields and payouts: dollars, ROI, cash rate and top-1% hits beside your own lineups in the same contests. Local and read-only: no sheet, no DraftKings. Writes docs/research/backtest/ (gitignored) and prints a short summary. About 6 minutes for four weeks: the search runs to the end, so a rerun of the same settings gives the same builds.

| Option | What it does |
|---|---|
| `--weeks STR` | Comma-separated weeks to rebuild (each needs standings and a pre-lock snapshot on disk). Default: `2,4,5,6`. |
| `--settings FILE` | A settings TOML (builds, rules lines, named flags; see dfs.backtest_settings). Left off: today's defaults, what a plain `dfs lineups suggest` builds (with a search that runs to the end). |
| `--compare FILE` | A second settings TOML to backtest on the same contests; prints the paired difference (--settings minus --compare, so name the baseline here) with standard errors and weeks won. |
| `--fresh` | Rebuild even where a saved run of the same code exists. |
| `--workers INT RANGE` | Weeks built in parallel. Default: `6`. |
| `--no-report` | Print the summary; write no report file. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

## Reference: building and styling a sheet (only when needed)

You do not run these in a normal week. Run against the TEMPLATE first, then the live sheet (`--sheet-id`), then `dfs doctor` and `dfs setup audit-style` on both. `dfs setup sheet` runs the whole build in the one order that works.

### `dfs setup sheet`

Run the full one-time sheet build, in the order that actually works, instead of the hand-ordered sequence that used to live only in CONTRIBUTING.md's tribal knowledge. Stops at the first step that fails -- nothing after it runs, so the sheet is left in a known, reported state rather than partially built by whatever happened to come next.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Build a different sheet instead of config.toml's -- e.g. the canonical weekly template, so new weekly copies inherit everything below. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup polish`

Mostly presentation: widths, freeze panes, number formats, header treatment, Flag/Avail chips, and the tab strip ordered by phase of the week -- none of which inserts, deletes, moves or renames a column, row or tab, so no VLOOKUP index, name block or config row range is affected. The hidden `Scales` tab is made if it is missing and its formulas rewritten (each colour scale's ends and middle, worked out once: `sheet_scales`). Two exceptions write real formula values, not styling, but both are safe to re-run the same way: Lineups' Guardrails column (O, additive-only -- it sits strictly left of the EdgeRaw-linked block and was never written to before, see `sheet_style.polish_guardrails`) and each lineup block's totals row (clears the dead per-slot VLOOKUPs a totals row was never a real 10th player for, sums Ceil, and labels the row -- see `sheet_style.polish_lineups_totals_rows`). A third, Instructions -- fully rewritten from `sheet_instructions.py` every run (Week 3 follow-ups, Item 2), so it can't drift the way the old hand-typed version did; `dfs doctor` also checks it for drift on its own, independent of this command.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Style a different sheet instead of config.toml's -- e.g. the canonical weekly template, so new copies are already styled. |
| `--skip-chrome` | Leave the tab strip alone (no reorder, recolour or hiding). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup build-views`

Create (or rebuild) the four derived, read-only tabs: Board, Slate Grid, Exposure and Movement.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Build the view tabs in a different sheet instead of config.toml's. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup instructions`

Rewrites every row of the Instructions tab from `sheet_instructions.py` -- see that module's own docstring for why this exists (an independent review found the hand-typed version badly stale, Week 3 fixes, Fix 4) and what it does and doesn't fix (numbers/letters/names with a real Python constant behind them are derived; the surrounding English prose is still hand-written and can still describe behavior incorrectly if a feature changes and nobody updates this file).

| Option | What it does |
|---|---|
| `--sheet-id STR` | Regenerate Instructions on a different sheet instead of config.toml's -- e.g. the canonical weekly template. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup link-edge`

Fill in EdgeRaw's derived columns (Leverage, Flags, etc.) on Player Pool, Lineups, AND PlayerPoolRaw (the hub tab those two already VLOOKUP against for Pos./Team/Pts/etc.), via the same VLOOKUP-by-Name join. Writes into whatever column already carries a given name in the header (Part 2's designed order interleaves these with native columns; see `sheet_links.py`'s module docstring) and only creates (appends) a column for a name genuinely absent -- a fresh sheet build that hasn't been through `dfs setup reorder-columns` yet. The four collapsed zones (Game, Ceiling detail, Movement, Weather -- Part 2) are grouped so they can be collapsed from the sheet UI (the little +/- control above the column letters) when you want a narrower view; `Id`/`Flag` (Part 7.9) are hidden outright instead, not grouped. Safe to re-run -- a tab where every linked column already exists is left alone, not duplicated, unless `--force` is given.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Link a different sheet instead of config.toml's -- e.g. the canonical weekly template, so new copies already have EdgeRaw's columns linked in. |
| `--force` | Refresh every linked column's formula even where the tab is already fully linked -- needed after `edge_lookup_formula`'s own generation logic changes (not a position change), since the normal 'something's missing' trigger never fires on an already-linked tab. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup reorder-columns`

Phase 3/6, one-time: moves PlayerPoolRaw, Player Pool and Lineups into `sheet_columns.py`'s designed column order (a shared spine plus the Game/Ceiling detail/Movement/Weather collapsed groups, Phase 6 Part 2) -- the reorder CONTRIBUTING.md's central hazard section says must happen exactly once, to a designed order with headroom already built in, never again piecemeal.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Reorder a different sheet instead of config.toml's -- ALWAYS run against the canonical template first, verify with `dfs doctor`, then run again against the live sheet. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup lineup-columns`

Show only the Lineups columns you build from (Name, Pos., Team, Opp., DK Sal, CalPts, vs Price, CashOwn, GppOwn, Avail, Issues) and fold every other column into collapsed column groups, found by header, one level deep: each zone (GAME, CEIL, MOVE, WX, USAGE) opens with the single + on its label, which stays visible. A sheet without vs Price, CashOwn and GppOwn yet (`dfs setup build-columns`) keeps its older fold. Display only: nothing moves, is renamed or is deleted. Safe to re-run (a tab already folded is left alone); it reads the result back and says what it folded. Template first, then each live sheet (`--slate thu` for a secondary slate's).

| Option | What it does |
|---|---|
| `--sheet-id STR` | Fold a different sheet instead of config.toml's, e.g. the canonical weekly template (always the template first). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup pool-columns`

Show only the Player Pool columns you build from (Pool, Name, Pos., Team, Opp., DK Sal, CalPts, vs Price, CashOwn, GppOwn, Ceil, Used) and fold every other column into collapsed column groups, found by header, one level deep: Own%, Avail, Flags and Edge open with the + beside Ceil, In with the + beside Used, and each zone (GAME, CEIL, MOVE, WX, USAGE) with the single + on its label, which stays visible. A sheet without vs Price, CashOwn and GppOwn yet (`dfs setup build-columns`) keeps its older fold. Display only: nothing moves, is renamed or is deleted. Safe to re-run; it reads the result back and says what it folded. Template first, then each live sheet (`--slate thu` for a secondary slate's).

| Option | What it does |
|---|---|
| `--sheet-id STR` | Fold a different sheet instead of config.toml's, e.g. the canonical weekly template (always the template first). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup build-columns`

Put vs Price, CashOwn and GppOwn right after CalPts on Player Pool and Lineups, each cell finding the player and the column on EdgeRaw by name, then fold both tabs to the columns you build from. Prints the plan and stops; `--write` writes it, one all-or-nothing request per tab, and reads it back (every value already there must be unchanged, and the new ones must match EdgeRaw). EdgeRaw and PlayerPoolRaw are not touched. `--undo` takes the three columns off again. A tab that already has them is left alone. Template first, then each live sheet; `dfs setup polish` afterwards.

| Option | What it does |
|---|---|
| `--sheet-id STR` | A different sheet instead of config.toml's, e.g. the canonical weekly template (always the template first). |
| `--write` | Write it. Without this it only prints the plan. |
| `--undo` | Take the three columns off again (print the plan; add --write to do it). |
| `--requests` | Also print every request it would send to Google, as JSON. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup pool-rows`

Fold the empty rows of Player Pool's five position blocks into one closed group each (the + is on the row under the block), three blank rows below the last player. Nothing is deleted and no player is hidden: every sync works the folds out again from the pool, and leaves open one you opened. A block you fill past its open rows between syncs says how many players are hidden, under it. Prints the plan and stops; `--write` writes it and reads it back; `--undo` takes it off. Template first, then each live sheet.

| Option | What it does |
|---|---|
| `--sheet-id STR` | A different sheet instead of config.toml's, e.g. the canonical weekly template (always the template first). |
| `--write` | Write it. Without this it only prints the plan. |
| `--undo` | Take the folds off again (print the plan; add --write to do it). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup add-pool-control`

A3: create (or refresh) Player Pool's own "add a player" row -- a type dropdown (Cash / GPP, default Cash) and a live search box (ONE_OF_RANGE validation) against EdgeRaw's Name column, pinned at the top of Player Pool itself, for when typing a name is faster than scrolling EdgeRaw to tick a checkbox (the "Pool picking" filter view, `dfs setup add-filters`, is the third way). Replaces the old separate `Pool Picks` tab (see `sheet_pool_control.py` and CONTRIBUTING.md's A3 changelog entry) -- Sam never wanted a second tab for this. The structural row-insert runs at most once per sheet (idempotent, see `ensure_pool_control_row`); safe to re-run any time, including as part of a future `dfs setup polish`.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Add/refresh the control row on a different sheet instead of config.toml's -- e.g. the canonical weekly template. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup dk-upload`

Put the entries layout on the DK Upload tab: DK's columns, then Format, a typed Lineup dropdown (L1..L20, pale-yellow, the one cell exempt from the tab's protection), and the grey Suggested and Why columns `dfs entries fill` writes. Safe to re-run: it never touches an entry row's values.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Build it on a different sheet instead of config.toml's, e.g. the canonical weekly template (always the template first). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup stacks`

Create the `Stacks` tab right after Suggested, or rebuild it: the top 20 QB stacks and top 8 games ranked by simulated upside against how much of the field plays them, with the retro's track record on top. Nothing on it is typed. `dfs stacks` and `dfs sync` keep it fresh from then on (only on a sheet that has the tab). Needs the fitted field model (`dfs stacks --refit` once). Template first, then the live week; `dfs doctor` after.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Build it on a different sheet instead of config.toml's, e.g. the canonical weekly template (always the template first). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup add-filters`

Fix 1: sorting and searching are real features that were invisible -- filter views live behind Data > Filter views, easy to never notice.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Add filters to a different sheet instead of config.toml's -- e.g. the canonical weekly template. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup protect`

Warning-only protection (never a hard lock) on every fully formula-driven tab -- PlayerPoolRaw, Board, Slate Grid, Movement -- plus Player Pool, Exposure and Lineups protected everywhere EXCEPT their own typed cells (Player Pool's add-a-player control; Exposure's Target column; each lineup block's Name column and its Cash/GPP marker). EdgeRaw is left alone entirely -- see `sheet_protection.py`'s own docstring for why. Safe to re-run: each tab's protected ranges are cleared before being re-added, never stacked.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Protect a different sheet instead of config.toml's -- e.g. the canonical weekly template. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup suggested-controls`

Make the Suggested tab ready to iterate on (`dfs lineups suggest --iterate`). Safe to re-run.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Set up a different sheet instead of config.toml's -- e.g. the canonical weekly template. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup audit-style`

Read-only style check: per tab, the header row carries the shared dark fill, a freeze pane covers it, every column has an explicit pixel width, every FIELD_FORMATS column isn't left on Sheets' "Automatic" number format, and a Flag/Avail column has a matching chip rule. Exists so `sheet_style.py`'s formatting can't quietly rot the way its number-format dicts once did (see Task 2.1's consolidation into `FIELD_FORMATS`) -- run this after `dfs setup polish` rather than trusting its own "OK" output. Never writes anything. Exits non-zero if any audited tab has a finding.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Audit a different sheet instead of config.toml's -- e.g. right after `dfs sheets polish`, to confirm what actually landed. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup build-season`

Round 5, item 7d: creates (or completely rewrites) the Season tab -- one pre-built row per NFL week, a year-to-date rollup, and a cumulative-net-by-week chart. See `sheet_season_view.py`'s module docstring for the full column layout.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Build on a different sheet instead of config.toml's -- template first, then live, per the two-sheet rule. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup inspect`

List every tab in the connected sheet, with dimensions and header row.

| Option | What it does |
|---|---|
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

## Reference: one-time repairs and migrations (only when needed)

Each of these fixed a specific past change to the sheet's structure; they are safe to re-run but you should not need them. `CONTRIBUTING.md`'s structural changelog says when each ran.

### `dfs setup repair-formula-ranges`

Round 5 follow-up item 2 (2026-09-29): `dfs doctor` now requires a formula on every row of Results' `Cash Results`/`H2H %`, Season's total/cumulative columns, and every DkSalClean/PlayerPoolRaw column (rows 2 to `PLAYER_POOL_RAW_BLOCK`'s last), and -- on Results/Season/DkSalClean -- that row N reads row N. This rewrites each gap from the nearest healthy row and clears formulas left below the documented last row on DkSalClean/PlayerPoolRaw. Only flagged cells are written; healthy ones are never touched. Template first, then the live sheet; run `dfs doctor` afterwards.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Repair a different sheet instead of config.toml's -- e.g. the canonical weekly template. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup results-layout`

Results finds every row by its week label in column A (`dfs week new`/`week carry`, `dfs results update`, the close). When column A is blank where weeks 1-18 go (the template, Dec 2), this writes the labels; any row missing its `Cash Results` / `H2H %` formula gets it from a healthy row (`repair-formula-ranges`, Results only), and a `Cash Results` that says TRUE on a week with no Cash Line is rewritten to stay blank. A `Cash Results` cell cleared by hand on a week with no Cash Line stays empty. Any other label problem (a week twice, out of order) is reported and left for Sam. Reads back after a write; a second run writes nothing. Template first, then a new copy; `dfs doctor` after (`week-labels`).

| Option | What it does |
|---|---|
| `--sheet-id STR` | Repair a different sheet instead of config.toml's -- the template first. |
| `--write` | Write it. Without this, only say what would change. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup pool-blocks`

Puts Player Pool's position blocks right on an existing sheet (`sheet_pool_blocks`): rows a block grew into (DST, 90-109 from Dec 6) get the block's per-row formulas and label from its last filled row; every block's Name, Overflow and Pool formulas are rewritten (a full block drops its Cash/GPP separator rather than cut a player; the Overflow warning uses the same cap); Overflow cells left at old rows are cleared. A row that is not blank is never overwritten. Prints each block's rows against the players EdgeRaw has pooled at that position, and reads back after a write. Template first, then the live sheet, then `dfs setup polish` and `dfs setup build-views` on each (formats and Board's ranges over the new rows) and `dfs doctor` (`pool-blocks`).

| Option | What it does |
|---|---|
| `--sheet-id STR` | Repair a different sheet instead of config.toml's -- the template first. |
| `--write` | Write it. Without this, only say what would change. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs week carry`

Carry the season logs from `--from` into this week's sheet (config.toml's): what `dfs week new` does for Results and Season, re-run on its own, by label (`week_carry`). Results first gets its week labels when its column A is blank (a template copy that lost them); a secondary slate's row ("12 Thu") is inserted in date order on both tabs; then the typed cells are copied by label. A blank cell takes the source's value, a cell that already matches is left alone (so a second run writes nothing), and a cell that holds anything else is kept and listed (Sam's edits win). The Bankroll tab is not touched unless `--bankroll`. Reads everything back and prints each row next to the source's. The source is never written; last week's sheet (`previous_sheet_id`) is refused as the target.

| Option | What it does |
|---|---|
| `--from STR` | URL or id of the sheet to carry from (last week's; it is only read). **Required.** |
| `--write` | Write it. Without this, only say what would change. |
| `--bankroll` | Also carry the Starting Bankroll cells (`dfs bankroll carry`'s step). |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup native-lookups`

Rewrite Player Pool's and Lineups' native PlayerPoolRaw lookups (Team, DK Sal, Pts, Own%, ...) wherever a cell is not the formula the code writes today (`sheet_native_links.refresh_native_lookups`). Those formulas bake EdgeRaw's Name / NameKey letters, so an EdgeRaw column that moved leaves them stale and a player whose name needs NameKey reads #N/A (Joe Milton, Week 9). A plain `dfs sync` runs the same check. Reads back.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Fix a different sheet -- template first, then live. |
| `--all` | Rewrite every native lookup, stale or not. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup header-lookups`

Rewrite the sheet's hand-built VLOOKUPs that carry a typed column number (PlayerPoolRaw's Pts, Ceil, Own%, Venue from TFFBOptoRaw and O/U, Spread, Team Implied from oddsFinal; OppPosRank from SoSComb; oddsFinal's three from oddsraw; SoSComb's five from the SoS tabs) as INDEX/MATCH lookups that find each column by its header (`sheet_literal_lookups`), so a column a writer moves is still found by name. A cell is rewritten only while it still holds the old VLOOKUP, or the OppPosRank that read the wrong team's row; a tab with any other formula there is left alone. It re-reads before writing, writes each tab in one request, and reads back: every value must be what it was (a corrected OppPosRank must be SoSComb's number for his team), or that tab is written back to what it held. Safe to re-run. Template first, then the live week; `dfs doctor` after (check `literal-lookups`).

| Option | What it does |
|---|---|
| `--sheet-id STR` | Rewrite a different sheet -- template first, then live. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup lineup-chalk`

Rewrites Lineups' Issues formulas and chips (the same step `dfs setup polish` runs) so a complete lineup that holds none of the heavily owned players (projected 16%+ owned, about 20% expected in a double-up; 25%+ for a lineup marked GPP) shows "Chalk: Name N% +k" on its Total row. Nothing else on the tab changes. On a small slate (`[small_slate] max_games` games or fewer, counted from EdgeRaw) the Total row leaves out DST/QB and RB/GAME, since both rules are off there. Template first, then the live sheet; run `dfs doctor` after.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Apply to a different sheet instead of config.toml's -- the template first. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup guard-empty-states`

Round 5 cleanup item 2 (2026-09-29). Wraps the divisions and averages on Results, Bankroll and Season in a guard that returns a blank when its inputs are empty (`=F2/E2` becomes `=IF(E2="","",IFERROR(F2/E2,""))`), and rebuilds the Season chart with its `#N/A` helper block (S:W) hidden and "plot hidden data" on. Safe to re-run: guarded formulas are left alone. Template first, then the live sheet; run `dfs doctor` after.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Apply to a different sheet instead of config.toml's -- e.g. the canonical weekly template. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

### `dfs setup other-sports`

Plan D item 2 (Sam, 2026-11-03: "own category, but it's the same total bankroll"). Bankroll: an "Other Sports Entry" ledger under GPP and a Weekly Other line on row 11, folded into Weekly Cost / Weekly Net so Ending Bankroll still counts every dollar; GPP's summary sums narrowed to GPP's own rows. Season: Other Net / Other Risked in R/S (a real column insert at S moves the hidden chart block to T:X), Total Net and Cum. Total count them, and an "Other sports" YTD row under Total. From then on `week close` files MLB, NHL, UFC, CFB ... entries in the Other ledger. Nothing moves; it stops, writing nothing, if a target cell is not blank. Template first, then the live sheet (with --history); run `dfs doctor` after.

| Option | What it does |
|---|---|
| `--sheet-id STR` | Apply to a different sheet instead of config.toml's -- e.g. the canonical weekly template. |
| `--history` | Also split the Season rows already written (non-NFL money out of GPP into Other, from the kept DK history export) and re-read last week's row from its own Bankroll. The live week only, never the template. |
| `--csv PATH` | The DK contest-history export for --history (default: the newest kept one). |
| `--dry-run` | Print what would change; write nothing. |
| `--slate STR` | Which slate: main (the Sunday main slate, the default) or a secondary slate of the same week named by its day (thu, fri, sat, ...): its own sheet ([slates.<key>] in config.toml) and its own files under data/slates/<key>/. Default: `main`. |

## Data sources

What `dfs sync --only NAME[,NAME]` takes. A plain `dfs sync` runs all of them in this order; `dfs sync --live` re-runs only the ones marked. The tab is the default name from `config.example.toml`; a source with no tab feeds EdgeRaw directly. A source that fails is reported and skipped, never fatal to the others.

| Source | Sheet tab | In `--live` | What it is |
|---|---|---|---|
| `nfl_odds` | `Odds` | yes | NFL odds from Rotowire's DraftKings market feed. |
| `draftkings` | `Salaries` | yes | DraftKings NFL salaries: draftgroups + player-pool CSV, both unauthenticated. |
| `projections` | `Projections` | yes | DraftKings projections from The Fantasy Footballers' DFS Pass optimizer. |
| `sleeper` | `SleeperRaw` | yes | Sleeper's free, unauthenticated, undocumented weekly projections API -- Part C, C3. |
| `espn` | `(none)` | yes | ESPN's public fantasy API: weekly player projections, scored to DraftKings rules -- `EspnPts`. |
| `odds_props` | `(none)` | - | `odds_props`: The Odds API player props, turned into `PropPts` (`props.py` does the maths). |
| `snaps` | `SnapsRaw` | - | nflverse's free, unauthenticated snap-count release -- Part C, C6. |
| `pbp` | `TeamMetricsRaw` | - | nflverse's free, unauthenticated play-by-play release -- Part C, C7. |
| `usage` | `(none)` | - | Per-player usage (`Tgt%`, `WOPR`, `Rush%`, `RZ/G`, `HVT/G`); no sheet tab, it feeds EdgeRaw. |
| `player_log` | `(none)` | - | Each QB / RB / WR / TE's last five games played (`usage_log`), saved as `data/current/player_log.csv`. |
| `usage_weeks` | `(none)` | - | The Week page's usage view (Plan O item 6): every game of the season per player (`usage_weeks`) and per team (`team_weeks`). |
| `team_weeks` | `(none)` | - | The Week page's usage view (Plan O item 6): every game of the season per player (`usage_weeks`) and per team (`team_weeks`). |
| `ffopportunity` | `(none)` | - | Per-player-week expected points (`xFP`), current and prior season; no sheet tab. |
| `nflverse_injuries` | `(none)` | yes | This season's injury reports; no sheet tab. |
| `nflverse_depth` | `(none)` | yes | Recent depth-chart snapshots; no sheet tab. |
| `tffb_gps` | `GPSRaw` | - | Kyle Borgognoni's (@kyle_borg) weekly "Pace of Play: Matchups & Stacks for Week N" article on TFFB -- Sam's existing subscription, so this is not a new paid source (`docs/planning/PROMPT_GPS.md`). |
| `sos_qb` | `SoSQB` | - | One instance per position -- `position` set at construction rather than five near-identical hardcoded subclasses, same reasoning as `EntryTableConfig` covering both Bankroll buckets from one shape. |
| `sos_rb` | `SoSRB` | - | One instance per position -- `position` set at construction rather than five near-identical hardcoded subclasses, same reasoning as `EntryTableConfig` covering both Bankroll buckets from one shape. |
| `sos_wr` | `SoSWr` | - | One instance per position -- `position` set at construction rather than five near-identical hardcoded subclasses, same reasoning as `EntryTableConfig` covering both Bankroll buckets from one shape. |
| `sos_te` | `SoSTE` | - | One instance per position -- `position` set at construction rather than five near-identical hardcoded subclasses, same reasoning as `EntryTableConfig` covering both Bankroll buckets from one shape. |
| `sos_dst` | `SoSDef` | - | One instance per position -- `position` set at construction rather than five near-identical hardcoded subclasses, same reasoning as `EntryTableConfig` covering both Bankroll buckets from one shape. |
| `nflverse_games` | `GamesRaw` | - | Per-game context (stadium, roof, surface, rest days, closing lines) from nflverse's free, unauthenticated `games.csv`. |
| `weather` | `WeatherRaw` | yes | Wind/precipitation/temperature for this week's outdoor games, from Open-Meteo -- free, no API key at all (unlike WeatherAPI.com, which docs/planning/archive/HANDOFF.md originally suggested). |
| `fantasypros` | `FantasyProsRaw` | yes | FantasyPros weekly projection pages -- Part C, C4. |
| `edge` | `EdgeRaw` | yes | Derived edge-layer signals (Leverage, CeilVal, GameEnv, ImpliedMove/TotMove/ SpdMove, Avail, Flag) computed locally from already-synced sources -- no network call of its own. |
