# The Week page

The Week page (`dfs week page`, static) and its local app (`dfs week serve`), for a session changing them: what each
part shows, the module behind it, the files it reads and the tests that cover it. What the page is FOR, day by day, is
in `docs/WORKFLOW.md`; the exact math behind a number is in `docs/CALCULATIONS.md`. `CLAUDE.md` points here; the
rules that are never broken (the served page's guards among them) stay in `CLAUDE.md`.

Every part below was built in a named round (Plans I, J, K, K2, N, O, O2; blueprint Phases A-D; the design pass); the
names are kept in parentheses so a session can find the round's planning notes, but the page is described as it is now.
The design pass (PRs #92-#94, 2026-11-17 and 18; `docs/planning/audit/DESIGN_PASS_2026-11.md`) put one shell and one
design system around the page and rebuilt the three day views: the shell and the Saturday view come first below; every older block is still on the page, on a
More view and on Everything.

## The shell: day views, status lines, the day line, More (`week_shell.py`, `week_style.py`)

- **The header** (sticky): the week, three **day views**, Build `#build`, Lock `#lock` and Close `#close`, each
  labelled with the slate's own day, then **Best plays** (`#best`) (`week_shell.day_tabs` over `week_today.slate_days`: Lock is the day of the
  slate's first kickoff, Build the day before, Close Tuesday on the main slate and the day after the last game
  on a secondary one; `Sat · Build`, `Sun · Lock`, `Tue · Close` on a Sunday slate, `Wed · Build`, `Thu · Lock`,
  `Fri · Close` on Thanksgiving; December batch). No line on the page names a hard-coded Saturday, Sunday or
  Tuesday: the day line, the run panel's "when" (`{build}` / `{lock}` / `{close}` in `week_jobs.WEEKLY`),
  the Sunday and inactives folds, the plan reminder and the Your tools groups take the same days. Player search (`#psearch`, `/` focuses it) and **Ask Claude**. Every day view is reachable on any
  day; the clock (`lock_state.state`) only picks the one that opens first, and carries the "now" dot. The last view is
  kept per week and clock state (`dfs-view-<season>-<week>-<state>`), so Saturday's choice never hides Sunday's page.
- **The sheet's week** (`week_shell.sheet_week_html`; `section#sheet-week` in the header, `section#sheet-note` under it):
  "Sheet: Week 17", the title of the sheet config.toml points at (the server's own read, else the last title a command saw,
  `data/week/sheet.json`). Red with "(closed)" once that week is closed (`closed_week`), with what to run; and a past week
  that was never closed is named ("Week 15 was never closed"). A page edit on a closed week's sheet is refused
  (`week_writes.SheetEdits._guard`).
- **The stale notice** (under the header, every view; `week_shell.stale_html` over `week_today.stale_notes`; Sam,
  2026-11-18): one line, the most urgent thing that is out of date (`Stale.short`), what to say to fix it
  (`Stale.fix`: "sync", "late swap", "season sync"; never a command) and "+N more"; a click opens every sentence
  (`Stale.text`, the same words `stale_items` returns). Most urgent first: nothing synced, a failed source, data past
  `launcher.STALE_HOURS`; on Sunday a late swap older than the sync; the season-long view; a pending source last,
  since nothing fixes it. Builds older than the last sync are on the Builds tile instead (`week_shell.build_fact`, with
  **Build again**). Amber; grey when a pending source is all there is. Always `section#stale-note` (empty when fresh),
  so the served page's refresh replaces it and keeps it open. Tests: `tests/test_week_tuesday.py`.
- **The chat starts folded on every load**, at every width: there is no rail, **Ask Claude** opens it, and nothing
  remembers it open (`week_live`, the `chat-open` / `chat-closed` body classes).
- **A status line per day** (`week_shell.status_lines`; Sam, 2026-11-17), grey, amber or green only for an outlier:
  - Saturday (`saturday_facts`): Lock · Pool (by position) · Builds · News (the last day of the change log before a
    build, `NEWS_WINDOW`; after a build, **the same count as Sunday's**, `week_shell.change_fact`: changes since the
    baseline, with live problems that were already there counted apart as "earlier") · Entered;
  - Sunday (`sunday_facts`): Lock · News since the baseline (`lock_state.Baseline.since`: "since your build",
    or "since Wed night" with no build) · Lineups: players at risk (each OUT / D / Q player
    really in a lineup, the Default when none is on file, counted once and with the lineups that hold him; news that
    reaches a lineup only through a teammate is not counted, `week_sunday.at_risk` / `lineups_holding`) · Swaps open ·
    Entered (also what `dfs entries record` last recorded: "10 lineups recorded Sun 12:41 pm", plan or no
    plan). News carries **Sync** (`dfs sync --live`) and Swaps open **Late swap** (`dfs lineups late-swap
    --refresh-injuries`), "… again" with when each last ran once it has run this week (`SUNDAY_SYNC` /
    `SUNDAY_SWAP`, `Fact.run`; the run log; Sam's Week 11 note);
  - Tuesday (`tuesday_facts`): Week net · Cash x of y · Scorecards · Next.

  An item that waits on a step says what it waits for: "not run yet" never takes a row.
- **The day line** (`week_playbook.py` pure, `#day-line`; expert review item 2; `docs/PLAYBOOK.md` is the story): one row under the
  status line on the day views, "Saturday: 2 of 3 ✓ Synced ✓ Built after the sync ○ Lineups: type and mark them", then "That's
  everything for today. Next: ..." and the row turns green. It replaced both step lists. The items by phase
  (`week_playbook.phase`, from the slate's own days): CLOSE, POOL, BUILD, LOCK, REST, OVER. The LOCK day's sync ticks only when its
  first source was read at the inactives or later (first kickoff less 90 minutes); lineups come from `lineup_state`, read fresh.
  The chalk he is not on and the data likes are counts on the right (`html`'s `counts`), and never hold up the finish.
- **Buttons sit on the status line** (`Fact.run` / `Fact.form`): **Sync** on News, **Build again** on Builds, **Record** on Entered
  (Lock), **Close the week** on Next (Close). The **file drop zone** is in the side column, under the cash card.
- **Every action says it is working** (`week_live`'s `dfsAct`; Sam's Week 11 note): Run / Run again, Play / Fade / Pick
  / Undo and Swap / Keep / Later show a spinner and "running…" and are disabled (every button of the same action) while
  in flight, the elapsed time after a second; then one line beside them (`.actst`): done or failed, the time, how
  long, one line of result (a job's last line of output, a write's message) and, for a command, the `output` link to
  the run panel. Keyed by what the button acts on (`run:<command>`, `dec:<key>`, `lock:<row>`), so the refresh that
  replaces the section draws it again; Play / Fade and picks show one Rebuild cash button (`#cashbar`).
- **A row highlight on hover** in every table and player row (`tbody tr`, `.prow`, `.orow`): the `row-hover`
  token in both themes, only where the pointer can hover; the contrast test hovers a row in every view.
- **More** (`week_shell.MORE`, `more_html`): one row of pills, each a view of its own (`#name`), so every section is
  one click away while the day view leads: Board, Explorer, Games, Usage, Injuries, Model vs sources, Overview (the old
  Saturday scan) | Builds, Game day, Ledger and plan, Last week, Season-long | Run a command, Everything. Where each
  block shows: `week_views.PLACES` (the page's own blocks) and `week_views.FOLD_PLACES` (each older fold: its More view
  and the day view that also shows it, e.g. the Cash fold on Build and Builds; the old Sunday and inactives folds are on Game day only).
- **The design system** (`week_style.py`): colour tokens for both themes (`week_style.LIGHT` / `DARK`, written to `:root`,
  the `prefers-color-scheme: dark` query and `data-theme=dark`), a type scale (11 chip, 12 meta, 13 dense,
  14 body, 16 section title, 22 headline number; weights 400 and 600), spacing 4 / 8 / 12 / 16 / 24 / 32, and the
  components new blocks are drawn with (header, status line, card and fold, table, player row, tag, trust chip,
  lineup card, checklist, More bar). Grey by default; the accent only for actions; good / warn / bad
  only for outliers. The older blocks keep their class names: their variables (`--card`, `--dim`, ...) alias the tokens.
  **No colour is hard-coded anywhere on the page** (Sam, 2026-11-19, after the open-spot cards were white on dark):
  a colour literal outside a token fails `tests/test_week_style.py`; text on a filled colour is `--on-fill`; popovers
  use `--pop`. `tests/test_week_contrast_browser.py` renders every state (`test_week_style.states`: nothing synced,
  Saturday before and after a build, served and static, Sunday, Tuesday) on every day view and Everything, folds
  and a drawer open, dark and light, 1440 and 390 px, in Chromium and Firefox, and fails on any text under 4.5:1.
- **The pool square** on every name: 22 px, left of the name, C / G / B, `+` on hover, smaller inside running text;
  the same `dfsPool` store and popover as the pool chip below.

## Build: before the build day, and on it (`week_saturday.py`, pure; placed by `week_page.render`)

Build changes with the day (expert review item 4). `early` is the POOL or CLOSE phase with the slate not started yet.

- **Best plays** (`week_best.py`, pure; `#plays`; Sam, 2026-12-30): a grid, a row per position and a column per price (`BANDS`: Pay up,
  Middle, Value, fixed dollars by position), the top healthy players in each cell by `vs Price`: three, or five at RB and WR in
  Middle and Value (`DEEP`); **Show more** goes to eight and is
  kept with the page's state. Each has CalPts, vs Price, CashOwn and one short line (`brief`; the whole of it on hover). Under each
  column is its record (`RECORD`, from `scripts/price_bands.py`: the same rule on the scored weeks, against the other players at that
  position and price), and a cell where the order has shown no edge says so (`WEAK`). It is a record, not a registered proof: the Proven
  label is on vs Price, the measure, not on the list. With a pool filter on it shows every pooled player at his price, not only the ones listed. It replaced the
  digest's "Best plays", which drew only from $6,000 and under. The header's **Best plays** (`#best`) is a view of
  its own: the grid with `#pool` beside it.
- **Before the build day:** `#plays`, the other decisions, then one line each: `#likes`, `#chalk-off` as "Early chalk guess"
  (`early_chalk_html`), `#open-spots` as "Open spots and cash core" ("from your build, Tue 9:09 pm, before ownership"); then the
  slate digest. `#pool` is open in the side column, beside the plays.
- **On the build day (and after), with a build:** `#chalk-off`, `#open-spots`, `#cash-board` ("Cash core"), `#plays`, `#likes`, the
  other decisions, `#digest`, `#fades`; `#pool` folded in the side column. With no build yet `#plays` leads, then the digest.
- **The cash card** (`week_cash.py`, `#cash-lineup`; the side column on Build and Lock): the Default's nine and its whole-point total until a
  lineup is marked Cash; then the players who differ side by side, both totals in today's CalPts, "In both: ...", and "Your edits so
  far" (`own_edits`: his entered cash lineups' points over the Default's, per scored week; "Too few to call" under `CALL_AFTER` weeks).
  "Same nine in all 3 builds" reads every saved round (`same_nine`). His double-up record is the ledger's. Older than the last sync, it says
  whose day it is, with **Build again**. No verdict, no colour.
- **Your lineups against the field** (`week_field.py`, `#vs-field`; Sam, 2026-12-30): on Build and Lock (last there) once a
  lineup is typed, and always on **My lineups** (More, with the GPP fold under it). One row per finished lineup on the Lineups tab, GPP and cash apart,
  best CalPts first, with three strips on one scale: points, ownership added up, players under 5%. The grey band is the field's middle
  half, the line its middle, the dot his lineup, the dashed line the Default. The field is `field_shape.forecast` (from GppOwn /
  CashOwn; from the Default alone, "a rough guess", until two days before the first kickoff); the math and its record are in `docs/CALCULATIONS.md`.
  No verdict and no good / bad colour. An unfinished lineup is listed with what it lacks. Tests: `tests/test_week_field.py`,
  `tests/test_field_shape.py`.
- **Your pool** (`week_top.pool_panel_html`, `#pool`): counts by Cash / GPP, OUT, Questionable, the widest gaps between CalPts and TFFB (a point or
  more, `week_pool.widest`), gaps, his stacks, the starting-pool button; salaries and "worth a look" under a fold.
- **"The data likes"** (always folded to its count; `week_likes.py` pure, `week_top.likes_html`, `#likes`): the one list of who the numbers like that Sam has not
  added: the board's players (a Value, Cash core, Chalk core or Upside role) plus the top 3 by `vs Price` at QB / RB / TE / DST (never
  WR), healthy, not a FADE↓, not in the pool, at most 3 a position; then only `MIN_CALPTS` (8) or more plus every defense, most owned
  first, defenses last. The pool square adds. The sheet Board's "Model likes" is this same list (each sync writes its ids into Edge
  Finder's hidden favourites columns, `sheet_ids`).
- **"Chalk you're not on"** (`chalk_not_on` / `chalk_html`, `#chalk-off`): every player at 30%+ CashOwn (a small slate: its own cut,
  `week_plays.slate_cut`) who is not in his cash lineup and not OUT / IR, in two groups with their records (`CHALK_RECORD`: "Chalk, 45%
  and up · 24 of 24 were right", "Likely, 30 to 44% · 15 of 24"; `lineup_state.chalk_word`), then the 20-29% names in one line; Play /
  Fade on each row. A small slate shows no record. His cash lineup (`your_cash_lineup`): the lineups marked Cash, else the Default, else
  the newest round's first cash build, else the one he entered. Information only.
- **Open spots** (`week_top.spots_body`; Sam, 2026-11-19): per spot the slot and its state, then one line per candidate (name, team and late
  kickoff, salary, CalPts, the gap to the Default's player, CashOwn, "in N of M" with a bar, **Pick**), the Default's player first in
  bold. A gap of a point or less says **tie** (`TIE`). A spot with no alternative is one line ("TE: Kelce, nothing close at the price, in
  8 of 13"). Then "Someone else…". Answered: the pick's row is tinted and says Picked, Undo sits by the slot.
- **Cash core** (`week_top.core_body`): one row per core player: his game, salary, the build's CalPts, the last sync's CashOwn, "in N of M", Play /
  Fade; the board's why on hover. News chips take a line of their own under a name in any `td.who`.
- **"Someone else…" on each open spot**: a search over Sam's pool, limited to players who fit the slot (his position;
  RB / WR / TE for FLEX) and the salary (the Default's player's salary plus what the Default leaves), not already in
  the Default, each shown as a difference against the Default's player (points, salary freed, cash own) before he picks
  (`spot_options`, drawn by the client, `week_ui` `otherDraw`). A pick goes through `/api/decide` like a card: the
  server checks the fit again (`fits_spot`; a player who does not fit is refused), writes the same `cash: Name` on
  Always use, adds him to the pool as Cash, and only after the write succeeds remembers him as the spot's answer
  (the `decisions` input, key `other:spot:<SLOT>`, `week_board.OTHER`); Undo takes it back.
- **Fades** (`fades_html`, `#fades`): FADE↓ with its Model Check record, folded to the names; nothing when there is none. The plays model's
  AVOID and FADE calls are on Model vs sources only.

## The page and its sections

- `dfs week page [--week N] [--open/--no-open]` -- **the Week page** (v2): one self-contained HTML file,
  `data/week/<season>-wk<NN>.html` (inline CSS, an inline JSON block and script for the Explorer, no external loads), opened
  in the browser. Its blocks, each on a view of the shell above since the design pass (`week_views.PLACES` /
  `FOLD_PLACES`): **the brief** (on Overview; 5-7 deterministic, day-aware sentences; `week_board.brief`) with the next step
  and the six **progress steps** under it (Pool, Contest plan, Builds, Entries recorded, Late swap, Close, each done / next /
  to do from the real state, `week_board.progress`, kept for its tests; the page shows the day line instead), the **pool panel** (folded
  under Saturday's cards) (Cash / GPP counts by position, gaps, Questionable
  in the pool; since the usability audit PR B also what the Board tab's Pool summary, Your stacks and Pool check say: the salary spread
  and cheapest by position, each pooled QB's pooled pass catchers and bring-back, and pooled players whose numbers went bad, `week_pool.py`), the **decisions** (30%+ CashOwn Play / Fade, a Questionable
  star's pivot or wait; `week_board.decisions`. The two top GPP stacks, untested, are **not** one of them: they sit in
  the GPP fold as information with the same optional buttons, `week_top.stack_html`), **one board** (Plan I's plays,
  `week_plays.plays`, deduped: each player once with his role chips, top 3 per role and position plus Show more; FADE↓
  wins and sits last with its record; columns Salary, CalPts, Per $1K, CashOwn, GppOwn, Why, Pool; the Value role is
  the players at `week_plays.VALUE_BAND` ($6,000) or less by `vs Price`, its Why opening "+3.1 pts against his price",
  value plays 2026-12-08; **at WR and TE, Per $1K (Board and Explorer) and ValAdj (Explorer) are greyed** ("value doesn't predict at WR or TE"), vs Price is not; the
  per-position labels and the greying read one table of the value study's numbers, `proof.VALUE_STUDY` / `GREYED_AT`;
  xFP/$ and PriceGap sit in the Explorer's Usage lens, not its Value lens) beside the value map,
  the leverage map (`week_charts`, inline SVG) and the slate's game cards, then the **Explorer** (`week_explorer`: every
  priced player and every EdgeRaw column, lenses Value (sorted by `vs Price`, with ValAdj beside it) / Punt (the Edge Finder's Punt columns, best vs Price first: set the salary filter to the cheap end) / Cash / GPP-Leverage / Usage / Matchup / Projections / Ownership /
  Signals / All columns, show 3/10/25/all per position or across, filters, sort, a column picker, trust chips on headers, a
  player drawer from any name; a lens naming a column EdgeRaw no longer has fails `tests/test_week_explorer.py`). Below,
  collapsed with a one-line summary each and **ordered by the day** (`week_page.DAY_ORDER`): What changed, Contest plan,
  Season-long, Last week, Cash, GPP, Sunday (with the unknowns), Your tools. Season-long trades are done for
  the year (Sam, 2026-11-28; `week_today.SEASON_TRADES = False`): the Season-long fold shows no trade finder
  ideas and Wednesday to Friday's steps list the season sync in its place; waivers are unchanged. Layout `week_top.py`, answers `week_board.py`
  (pure). Read-only: it reads outputs that already exist (`week_inputs.py`) and a section whose input is missing says
  "not run yet". `sync`, `lineups suggest`, `lineups late-swap`, `contests plan`, `season sync`, `season check`, `week close`
  and `week new` rebuild it at the end (`week_page.after_command`, called from the CLI entry point; a failure warns and
  the command carries on). The run log behind "last run" is `data/runlog.csv` (time, command, ok; option NAMES only, never
  values), written by `prompt_missing.PromptingGroup.main` for every command; tests redirect it (`tests/conftest.py`) and
  `tests/test_runlog.py` guards the real file. Inputs left by commands for the page live in `data/week/inputs/`
  (`week_inputs.save_input`): the Stacks tab's top rows, the season-long view, `contest_plan`, `postmortem`, and the page's
  own `decisions` (the pivots lined up).

## The local app: `dfs week serve`

- `--slate thu` (a secondary slate, `slate.py`): that slate's page, beside the main one, from `data/slates/thu/`
  (`week_inputs.data_root`), with its own pidfile, log, chats, jobs and edits log there. The header says "Week N ·
  Thursday slate" and the day tabs are Build, Lock and Close (`week_shell.day_tabs`), timed off its own
  first kickoff (`lock_state` reads the slate's EdgeRaw), labelled with its own days (Thanksgiving `Wed · Build`,
  `Thu · Lock`, `Fri · Close`); the Lock baseline with no build is 9 pm ET the night before
  (`lock_state.saturday_night`). The server sets `DFS_SLATE`, so the chat's and the buttons' `dfs` commands
  work on the same slate, and the chat's prompt opens with a paragraph saying so (`week_chat.slate_note`). With no
  `--slate` nothing on the page changes.
- A small slate (`small_slate.py`, 4 games or fewer by its draft group, on either key): the header adds "· 3-game
  slate" beside the week and one line under it (`week_shell.small_slate_html`: chalk at the slate's own cut, each rule a
  small slate can switch with On or Off as `[small_slate]` sets it, copies untested). Every 30% chalk line on the page reads `week_plays.slate_cut(inp.edge)` instead
  (chalk core, chalk you're not on, the cash chalk check and its header, the brief, the board's hot cells, the
  Explorer's Chalk column), and the Default's band reads "small slate: line not calibrated". A main slate's page is
  unchanged.

- `dfs week serve [--week N] [--port P] [--no-open] [--sheet-id <id>] [--stop]` -- **the Week page as a local app** (`week_server.py`;
  the static `dfs week page` is unchanged): serves the page on this Mac only (`127.0.0.1`; the link it opens carries a
  random token, and every request needs the token and a localhost `Host`), with **Claude Code beside it** (folded on every load until **Ask Claude** opens it)
  (`week_chat.py`: `claude -p` in stream-JSON mode in the main checkout under Sam's own login; model / effort / New chat /
  Stop / this week's chats; a call that needs approval shows on the page as Approve / Deny with exactly what will run,
  nothing is auto-approved, `bypassPermissions` is never used, "auto" is a switch he turns on; no background commands
  (`CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1`), a turn is read until its process exits (it can print several `result`s;
  the answer is the first after Claude Code replays Sam's message), a turn with no answer ends in a red line; after any
  chat change run `python scripts/chat_smoke.py`, four turns against real Claude, not in pytest), an **Ask** button
  beside every phrase, **run buttons** for every command with live output (`week_jobs.py`: one job at a time, Stop, history;
  `week new` / `week close` / `lineups clear` / `pool clear` / `setup ...` need the command typed out; a closed week is
  read only), and the **file drop zone** (in the side column; the check-this-contest form left in Removal F7) (`week_drops.py`: DK's entries file at lock, the
  history export and standings at close; only .csv / .zip, size and zip-bomb limits, existing parsers only, filed into
  Downloads where `entries record` and `week close` look, never deleted; after a drop it shows what was recognised and
  offers the matching command; the entries file's **Record these entries** runs at once from the drop card,
shows running, then one line, `week_drops.record_line` added as the job's last line by `JobRunner`'s `result`
hook: "10 lineups recorded · 2 changed since the last record", or the error; the refresh after it updates the
Entered fact. A form opened from another view (a drop's Close the week, the status line's Close) switches to the Run
view). **The page's own writes** (`week_actions.py`
  over `week_writes.SheetEdits`; routes `/api/pool`, `/api/pool/start`, `/api/decide`): a player's EdgeRaw **Pool** cell
  (Cash / GPP / none, the dropdown's cell; never both: a `Both` on the sheet reads as Cash, `sources.edge.pool_mark`), a decision (Play / Fade = `cash: Name` on Always use / Never use; the
  stack = `more QB`, `more Mate` on Max exposure; a pivot = his Pool cell to Cash plus the `decisions` input; Wait writes
  nothing; Undo removes only what the answer wrote) and the suggested starting pool. Every write finds cells by header,
  re-reads and refuses on a change (409 with what the sheet holds), is one batch under the run lock, is read back and is
  logged to `data/week/edits.log`; a closed week is refused. Every render reads the live Pool column and rules box
  (a read failure falls back to the last sync, read only). `--sheet-id` points it at a test copy. No DK access; the log
  (`data/week/serve.log`) never holds prompts. Ctrl-C stops it.

## The page `dfs week serve` opens (`src/dfs/week_next/`)

The redesign Sam approved on 2026-12-31, and the default since 2027-01-01: Build, Lock, Close and More, dark and desktop only
(Sam's calls). The page before it is at `/old` on the same server, unchanged: **Old page** in the header and the links on
More's Run tab open it, **New page** under its header comes back. The rest of this file is about that page and the static
file `dfs week page` writes, except where it names `week_next`.

- **Data.** `data.payload` (pure) is everything the page draws: one JSON answer from the files and the sheet read the
  old page uses. Facts, stale notes and teammate news come from the modules that own them (`week_shell`, `week_today`,
  `news_context`). `board.payload` is the Build views' part of it: each player (short keys, listed in `board.player`), his
  numbers (`NUMBERS`: a test fails when an EdgeRaw column has no home), the games, the stacks, the flex line and the week
  sync by sync. `reasons.py` writes the sentences about why a number is what it is. A missing number is None, never 0.
- **Page.** `page.render` writes the stylesheet, the two fonts (Archivo, Instrument Sans; SIL Open Font License, licences
  beside them), the templates (`static/view/*.html`) and the scripts (`SCRIPTS`, joined in order into one function) into
  one HTML file. Its policy is the old page's plus `font-src data:`. `GET /` and `GET /api/week` only read.
- **Drawing.** `render.js` fills a template: `{{name}}` in text and attributes, `<sc-if>`, `<sc-for>`, `data-click`.
  Values go in as text or attributes, never as HTML. `Board.values` in `build.js` works out every value and `draw()` fills
  the templates; item i of a loop keeps its element, so a player's row glides between Value, Map, Ownership, Workload and
  Games. Everything else uses `h()` (`page.js`), which also sets text only.
  The Map runs left to right by ownership, or by salary until ownership is out.
  `<sc-said of="{{text}}" team="…" self="{{id}}" week="{{wk}}">` writes a sentence with every player's name in it as a button
  that opens him (`linked`, `slate.js`): a full name anywhere, a surname only beside its team. Use it for any text that names
  players.
- **Colour.** One ramp for every scale (`ramp`, `slate.js`): green, yellow, red, the sheet's own idea in shades that read on
  a dark page. Green is the good end. Ownership: green nobody, yellow 12%, red half the field. Boom and matchup are turned
  round (the `1` in `HEAT`), so more boom and a softer defense are green. Team colours are only for a thing that is a team. A
  white name is in his pool, a grey one is not; the larger names are the top three of a position.
- **Show all.** A list starts with the players worth a look (5 points or more, or in his pool) and says "Showing 9 of 30"; Show
  all adds everyone projected a point or more.
- **Models** (`models.py`): every list the tool makes itself. Nothing is worked out there: the last build's core
  (`cash_core` input), the board's roles, the week's calls (`calls` input) in plain words (`board.PLAIN`), the tags on EdgeRaw
  and last week's salaries are only sorted into lists.
- **Where everything is** (`places.js`): one list of places, read by Find and by the top of Glossary. A new view or card gets a
  line there, with the other words he might use for it.
- **Find** (`/`; `find.js` is the matching, pure and tested in node; `found()` in `page.js` puts the answers together). He never
  types a title exactly, so it takes typos, other words for the same thing, whole questions and a player's initials (JSN).
  A player he names outright comes first. Words that describe a list ("cheap receivers", "WRs under 5.5k", "expensive
  backs in my cash pool") make one from the page's own filters (`asked`), only when every word was understood, and its title
  says exactly what it will show. What it cannot place is offered to Ask Claude, which fills the chat box and sends nothing.
  `tests/test_week_next_find.py` holds the phrasings that have to work: add his when one fails.
- **Side by side** (`compare.js`, panel `compare`). "rattler vs winston" in Find, or any way of putting two or three names
  together ("x or y", "x, y", "is x better than y", "compare x y", "bijan gibbs"; `versus`), opens the players together: each
  line of numbers with the better one bright, then why. Salary, ownership and recent snaps are never the better or the worse,
  and nobody who is out is. Two positions are compared by Flex value. Two teams that play each other are a game; two that do
  not are their defenses. A last name several share takes the best projection and offers the others as their own comparison.
  A name that is not on the slate, or a player with no projection, is said under the list, never swapped for someone else.
- **Motion** (`move.js`). The templates hold where things end up; `travel` runs after a Build draw and plays each piece from where
  it was, by `transform` and `opacity` only and only for what is on screen. Moving `left` or `width`, a blur behind
  something that scrolls, or a filter on hover makes the browser draw the whole page again every frame, which is what
  heated his Mac: don't bring one back. A piece that moves has to be a block (`.mvp`): an inline box ignores a transform.
  A card that changes column fades in there rather than cross the one coming the other way, and whatever
  leaves its place fades out as a copy of what was on screen (`fade`) while the new layout fades in, so the list is never
  empty; pressed again within 0.3 s, the next layout is simply there.
  Nothing moves while nobody touches the page, and a hidden tab asks for news once a minute.
- **The one panel.** Every detail opens in `#panel` (`PANELS`): a player, a game, who is out, the data's health, the chat,
  a command and its output. Focus moves into it and back to where it was; something opened from inside it gets a Back
  button. Arrow keys walk the players in the order shown, Escape closes, `/` opens Find.
- **His pool.** Cash or GPP, never both (`edge.pool_mark` reads an old `Both` as Cash): pressing G on a cash player switches
  him. C and G show at once and go to the sheet through `/api/pool` with `each` (`setPool`, `sendPool`): one
  request at a time, whatever he pressed meanwhile goes in the next. The sheet's answer wins: a cell changed there is not
  written, and the page says what it holds. A read that raced a write is thrown away and read again.
  Presses the sheet has not answered are kept in the tab for half a minute, so a reload sends them again, and only over
  what the page or the press on its way had put there.
- **Fresh data.** It asks `/api/status` every five seconds, and at once when he comes back to the tab, and reads the week
  again when `page_stamp` changes, keeping the panel open. The chat (`chat.js`) and the commands (`run.js`) use the same
  routes as the old page, with its approvals and typed confirmations.
- **Lock** (`lineups.py`, `lock.js`; `plan.js`, what becomes of a planned swap when a lineup is read again). His lineups as
  the last sync read them, the clock, the to-do list (every line has a button) and who fits a spot. **A swap is a plan**: it
  lives in the browser (`localStorage`), never on the sheet. It shows under "Not on your Lineups tab yet" until the sheet has
  it, then is checked off. A change to a spot he planned on, or a new lineup under the same name, drops the plan and says so;
  a change elsewhere in the lineup keeps it.
- **Close and More** (`season.js`). They read `GET /api/season` when one first opens, and again when the stamp changes:
  `season.payload` (the contest log, and what each close saved; cached until a file changes) and `color_wars.payload` (the
  scores he types on Results, the nine behind each, and this week's best nine per color). Contests of $1 or less count in
  a week's money and in no result; no DraftKings opponent is ever named (Leagues names his own
  leagues' trade partners). `builds.payload` (the rules, the last build, the tool's cash
  lineup, the most-owned nines) comes with `/api/week`. `POST /api/rules` writes one rules line through
  `SheetEdits.edit_rule`: refused when the line changed, when the week is closed, over 500 characters, or when it starts
  with a sign the sheet would read as a formula.
- **What the browser keeps**, for this week only: where he is, in the address (`#close/14`, `#more/Bankroll`, `#build/Map`;
  `placeNow`, `goPlace`), so a reload stays there and Back undoes a move; his planned swaps; and a rule he typed and has not
  saved, which says so under its box. Once games start and his entries are recorded, Lock shows the nines he
  entered, never the tab's: each goes by the tab's name for it (`lineups.pair_up`: six or more of the nine in common with a
  finished lineup), so a plan keeps its lineup, and is checked off by the next entries file. Where the tab and DraftKings
  differ over players who have not started, it names both and leaves the choice to him. Once either player of a planned
  swap has started it is too late to make: the card goes back to what he entered, a hurt player is on the list again, and
  the plan asks him to choose his new entries file (if he made it) or pick someone else.
- **There, but not in front** (Sam, 2027-01-01; `extras.js`). *Practice*: `reasons.practice_text` puts the week's trend
  (`practice.py`, our own syncs) in the same sentence as his status, each step with the day a sync first read it and, when
  that is not today's report, when the page last looked; also in Who is out (where a pooled player who missed practice is
  listed with no game status) and Everyone with a status. *Team usage* (`usage.py`, pure; panel `team`): each player's share of the team's
  targets and carries over its last three or five games or the season, from a game, a player's Weeks tab or More's Usage
  tab, which has targets over carries for every team, striped for anyone out. *The suggested starting pool* (panel `start`): `week_board.starting_pool`, the old
  page's list, behind a grey link beside the pool counts; Add all goes through `setPool` like any other press, and Take
  those back out removes only what the sheet confirmed it added. Still only at `/old`: adding several at once and the
  entry plan.
- **What it says about the numbers.** *Lines* (`odds.py`): every total, spread and expected score on the new page is the
  odds feed's newest line, and "was" is that feed's own first line this week, never TFFB's (EdgeRaw's `OverUnder` and
  `Spread`, which stop when TFFB does not load). It is a copy for the page: EdgeRaw, the sheet and every build are as they
  were. *"Synced"* is when the slate was last put together (`lineups.last_read`); a source that failed is named with the time
  of its last good read and what to do (`data.plain_error`). *"Soft" or "Tough matchup"* needs the defense's part of the
  matchup score and `OppPosRank` (12 or under, 21 or over) to agree, else it is a "Good" or "Poor scoring spot". On Close,
  a cash line in "What won" is from his contests over $1.
- **What Lock says first**: a sync older than the newest inactives of his players still to play (90 minutes before their kickoff) or,
  within six hours of their next kickoff, one more than six hours old; then anyone doubtful or out,
  then anyone questionable or who missed practice with no status. Who fits is worked out per kind of spot, and per
  lineup where one shared answer would cost a point or more (`bySpot`).
- `teams.COLORS` is used only where a thing is a team. Tests: `tests/test_week_next.py`, `test_week_next_board.py`, and in
  both browsers `test_week_next_browser.py`, `_run_browser`, `_lock_browser`, `_season_browser` and
  `_extras_browser`; usage and practice in `test_week_next_usage.py`; lines, sync times and reasons in
  `test_week_next_odds.py`; the season's data in
  `test_week_next_season.py`; the tool's own lists in `test_week_next_models.py`; a planned swap read again in `test_week_next_plan.py` (node).

## The client: one script on both pages

- **Plan N on the Week page** (client side in `week_ui.py`: CSS and one script on the static and the served page; no
  library, no network of its own): the chat starts folded on every load (the shell, above); one wide column
  (board, `.charts-row`, games, Explorer); sticky headers in each `.scroll` box (the board repeats `board_head` per
  position) and a sticky name column (`table.stickyname`); Opp / Spread / Total / Implied on every player grid; the
  page state (open folds, Show more, scroll) kept per week in localStorage and restored after `refreshSections`; ONE
  client pool store (`dfsPool`, painted on every `.seg` / `.poolval` and the Explorer) fed by each write's read-back;
  multi-select with a bulk bar, sent as `{"each": true, "changes": [...]}` to `/api/pool`
  (`week_writes.SheetEdits.set_pool_each`: one batch, per-cell conflict / missing, `week_actions.MAX_BULK`), writes
  queued (`dfsQueue`). Every pool click goes through one batch queue (Sam's Week 11 note: quick clicks froze the page
  and dropped some): it shows at once (dimmed, with a spinner that takes no layout space), waits in `NEXT` (a player clicked again before it is sent keeps
  only his last value), and one batch carries everything waiting, so one pool write is in flight at a time; a click
  during a write goes in the next batch, checked against its read-back, and a refused cell drops the clicks queued
  behind it (the sheet wins) onto the issues list. A refresh paints each section it puts back in one pass
  (`pool.paintIn`; it used to repaint the whole page per section, seconds in Firefox on a 400-player slate); the
  browser test `tests/test_week_pool_clicks_browser.py` holds it to no frame over 200 ms; decisions also move the pool (`week_actions.decide_pool`, `merge_pool`, `add_kind`,
  `drop_cash_only`; the pool half is kept under `pool:` keys in the `decisions` input so Undo reverses it); the chart
  viewer (`week_charts.viewer_data`, JSON `chart-data`); the game view (`week_top.game_data`, JSON `game-data`;
  its "Write as a Max exposure stack" button, `/api/stack`, left in Removal F7); the cash core's caps
  (`week_plays.CASH_CORE_CAP`, `cash_core`; 30%+ CashOwn = `Chalk core`, always shown); the chalk check's header and
  3 "close" rows (`week_page.CHALK_CHECK_HEADER`, `CLOSE_COUNT`); the consensus in DK's roster order
  (`consensus.dk_order`) with `week_money.CONSENSUS_CAPTION`; and `week_page.table(..., how=...)`: every table and
  chart carries a "how this is built" note. Tests: `tests/test_week_ui.py` (HTML / script, no browser) and
  `tests/test_week_ui_browser.py` (Playwright on a fake sheet, in Chromium and Firefox: the `browser` fixture in
  `tests/conftest.py`, `BROWSER_ENGINES`; Sam's browser is Zen, Firefox-based; an engine not installed is skipped,
  as on CI). The page sets `history.scrollRestoration = 'manual'`: Firefox's own restore fought the page's on reload.

## Run panel, pool chips, colour, captions

- **Plan O on the Week page** (O1): the **run panel** (`week_jobs.panel`: `WEEKLY`, the eight weekly buttons in the day's order, each
  form showing the options his shortcuts use (`Weekly.common`, short labels `SHORT_LABELS`, the help as a tooltip, `Weekly.defaults`
  filled in, the rest under "More options", a preview line of the exact command); every other command behind a search; `setup ...` /
  `fix-...` behind a collapsed Advanced toggle (`is_advanced`); recent runs say ok / failed / stopped, how long and when (the per-run
  output viewer, `/api/jobs/output`, left in Removal F7)). **A pool chip on every name** (drawn as the shell's pool square since the design pass; `week_ui` `decorate`:
  any `a.pl` the page draws, resolved to an id from the Explorer's data by name and team when a section holds only the name,
  `week_page.pn` / `pns`; a name not on this slate stays plain text; a row that already has the control gets none) and **one click to add**
  a player listed as missing from the pool (`week_page.add_button`, kind from `week_board.kind_of`). **Colour**
  (`week_shade.py`; expert review item 17): vs Price green above 0 and red below; CashOwn and GppOwn orange from 20% up; status Q amber, D /
  OUT / IR red (`week_style.status_tag`). No other number is coloured and there is no legend. **Captions** (`week_page.caption` / `fill_asof`:
  every `table()` and chart shows how it is built, the source columns and the date of its data; `week_charts.FORMULA` / `SOURCES`).
  **The Explorer's chart follows the lens and the filters** (`week_explorer.LENS_CHARTS`, one per lens; the full-screen viewer opens the
  chart that is showing). The game view maps nflverse's team codes to DK's (`player_join.TEAM_ALIASES`: LA = LAR), has Previous / Next and a
  game list, and a pool control on every row; pan is every chart's default (wheel / pinch / box to zoom); a Pool click keeps the scroll
  of the page and of the box it is in, and the focus.

## The pool filter

- **One control in the header** (`week_shell.pool_filter_html`, next to "Find a player"; Sam, 2026-12-12: "filter all my
  visualizations and compare only the people in my pool"): **All players | My pool | Cash pool | GPP pool**. Cash pool =
  Cash; GPP pool = GPP; My pool = either. Each button shows how many players it holds. It defaults to
  All players, is kept per browser (localStorage `dfs-pool-filter`, in try/catch) and in the URL (`?pool=gpp`; the URL
  wins, so a link opens the same view), and a click re-filters with no reload. The client is `window.dfsPoolFilter`
  (`week_ui.py`, "the pool filter"): `allows(id)`, `matches(value)`, `on()`, `word()`, `empty()`. A player's value is the
  one the page shows (an unsent click counts), so a click on a pool control moves him in or out at once.
- **What follows it:** the Explorer (table, count and lens chart; its old Pool menu is gone, so no second control can
  disagree), the board, the value and leverage maps (redrawn by the client from
  `chart-data`: the axes and the leverage shade stay the whole slate's, the dots and the named ones are the filtered set's
  best) and the full-screen viewer, the Games view (cards with a player in the pool, each with "N in pool", and the game
  view's rows), Usage (the table's top 15 / 30 and the two scatters; axes stay the slate's) and Model vs sources (the
  every-player table, the five furthest-from-sources lists and the AVOID / FADE calls).
- **"Top N" is recomputed inside the set.** A list that shows the top N of a longer one carries the rest hidden
  (`tr.more[hidden]` on the board and the every-player table; `tr.pfx` and `data-top` on the disagreement and calls tables,
  `week_views.PF_EXTRA`) and the filter shows his pooled players among them, so the board shows every pooled player
  (it is not cut to the top 3 per role) and a disagreement list shows the first five of his own. A chart, list or table
  with nobody left says "Nobody in your GPP pool here." (`dfsPoolFilter.empty()`).
- **Left alone, on purpose:** "The data likes, not in your pool" and "Chalk you're not on" (they exist to show who is
  not pooled), the Lock view's lineups, Overview, Injuries, the team table and shares on Usage, the FADE↓ names line at the
  foot of Model vs sources, and anything about the field.
- **How rows are found:** `tr[data-id]`, or the row's first `a.pl[data-id]` (the names `decorate` resolved), inside
  `#board`, `#model-card` and `#gameview` (`PFTABLES`); a group (`tbody`) with none left is hidden. `.pf-off` hides.
  Tests: `tests/test_week_pool_filter_browser.py` (each mode in Chromium and Firefox against the exact pooled ids, one pool
  or the other, a toggle with no reload, the URL and the remembered choice).

## Views, search and compare

- **Plan O2 on the Week page** (`week_views.py`): the views (`VIEWS`: the three day
  views and More's pills, see the shell above; the page opens on the clock's state, `body[data-state]`), each view its own `#name` (a link or the back
  button opens it; no element id may equal one, a test checks), the last one kept per week and state; every block is
  wrapped in `week_views.wrap(html, place)` naming its views (`PLACES`); the header shows on all of them, and the
  one pool store serves every view. **Overview** (a More view since the design pass, the old Saturday scan): one row per position (top value, cash plays and chalk, the board's Upside,
  the top injury fallout = the calls' teammate bump), the top
  3 games, the pool by position (the run panel is its own More view, Run a command). **Usage**: `data/current/usage_weeks.csv`
  and `team_weeks.csv` (new sheetless sources `usage_weeks` / `team_weeks`, `sources/usage_weeks.py`, math `usage_weeks.py`; a full
  `dfs sync` only, never `--live`): per game snap share, targets, target / air-yards share, WOPR, RZ / HVT, carries, DK points; per
  team-game plays, dropback rate, PROE, pace, red-zone trips; drawn by the client (window, trend metric with a last-5 sparkline against
  the season mean, two scatters per position with the outliers labelled, a stacked bar of each team's targets and carries).
  **Injuries**: per slate team, DK's OUT / D / Q / IR plus the injury report's designations, the practice trend, who benefits (the calls'
  `bump` / `bump_from`). **Model vs sources**: CalPts against TFFB / Sleeper / FantasyPros / ESPN / props (the median of 2+ sources),
  the biggest disagreements by position, every player behind a fold, and the plays calls' AVOID and FADE (the CORE / PLAY / TARGET / LEVERAGE block, "Who to play", left in
  Removal F8), each label's record
  kept apart: the M1 backtest (newest `docs/research/plays/*-plays-summary.json`, gitignored) and the live `calls_history.csv`
  (`week_inputs.calls_record`, `week_views.record_of`). **Search** (`#psearch`, `/` focuses it) and a **compare tray** of 2-4 players
  (`+ Compare` in the search, the drawer and every pool chip's popover; kept per week) with the compare rows and directions
  (`week_views.compare_spec` over `week_compare.SECTIONS`), usage trends and ownership. The served page fires `dfs-sections` after a
  refresh (`week_live`) so the client-drawn views redraw. The pool store numbers each read-back and a render adopts a cell only when no
  newer read-back exists (`week_ui` `stale` / `mark`; a refresh asked for during one runs once more after it), and a `+ Cash` is
  resolved against the last read-back when its write runs (`requestPool` change `{id, add}`), never at the click.
  **Team news** (`news_context.py`, pure; Sam, 2026-11-09: "JSN had a backup QB, CeeDee did not have his WR2"): facts, not a
  model, from the last five games and this week's statuses (`WeekInputs.news` / `team_news`): a pass catcher whose QB is a
  backup (the starter = who started the team's latest game), a pass catcher or lead back out (12%+ of the targets, or 50%+ of the
  snaps; only while he played in one of the team's last three games) and who leads the targets then. A chip after the name on the
  board, decisions, overview, plays calls and injury report (`week_views.NEWS_AT`, client side), the full line in the drawer, the
  compare tray and each injury card's header, and one brief sentence for the chalk and $7,000+ players (`week_board.news_sentence`).

## One player in full: the drawer

- **One player in full** (the sheet's Player and Compare tabs were removed in batch F9, 2026-11-17; `dfs doctor` flags
  either tab, or `PlayerCardRaw` / `PlayerCardRows`, as `retired-tab` until it is deleted by hand): the Week page's player drawer
  (every source's projection, ownership, the last five games game by game from `data/current/player_log.csv`, written by the
  sheetless `player_log` source (`sources/player_log.py`), this week's prop lines by market (`week_page.prop_lines`), the signals
  with their record), the compare tray (`week_compare.SECTIONS`), the Explorer's All columns lens, and EdgeRaw itself.

## Money on the page

- **The ledger** (blueprint Phase B; `ledger.py` pure, `week_money.ledger_section` / `ledger_line`, `h2h_log.py`): the Week
  page's first fold on Saturday and Monday. Sam's record by format, the thirteen ground-truth buckets (`ledger.BUCKETS`,
  ported line for line from the ground-truth pack's `gt_common.bucket`), grouped Cash (H2H, Double-up, 50/50) / Small GPP
  (SE GPP) / Fun (Showdown, 3-max/5-max, 20-max and up, N-max with no max in the name, paid Discord) / Free / Other (one
  grey line): rake, ROI 2022-26 with a +/-2 SE bar (`ledger.cluster_se`: whole season-weeks resampled, 2,000 draws, seed 0),
  ROI and n this season, Plan $ per group (Cash = tier A, Small GPP = tier B of `contest_plan.tier_plan`; Fun =
  `[ledger] fun_per_week`, "no number set" when unset) and Entered $ (`ledger.entered_by_group` over `data/entered`,
  `skipped_fees` included). One H2H line: counts against regulars (5+ meetings in the seasons shown) and everyone else,
  **never a name**. Saved as the input `ledger` by `dfs contests plan`, `dfs entries record` and `dfs week close` (fail-soft);
  the close also appends `data/contests/h2h_log.csv` (one row per H2H game, opponent names stay in data/, nothing prints
  them). **Nothing caps, warns or says "over"**: the contest plan's caps and "over in:" wording left the page and the close.
- **Plan K on the Week page** (`week_money.py`, sections placed by day in `week_page.DAY_ORDER`, each with a trust chip):
  **bankroll health** (`bankroll_health.py`: the Season tab's curve by week, NFL DFS / betting / other / total, found by
  header; spend as a share of the bankroll; a stake guide by tier: `[stakes]` rules when set (with one "over the
  guide" sentence), else the Bankroll tab's Weekly Budget itself (Sam, 2026-11-06; `stakes.propose` is not used); input `bankroll`, saved fail-soft by `dfs sync`,
  `contests plan`, `bankroll stakes` and `week close`), the **Sunday inactives check** (`inactives.py`: every OUT / D / Q
  player, game not started, in `data/entered`, else the Lineups tab as the last sync saved it (`sheet_lineups`,
  only from config's live sheet); three pivots: fits the slot, salary <= freed + left, not started, CalPts for cash /
  Leverage for GPP; first and open on Sunday), the **field's lineup and copies** (`consensus.py`: max total CashOwn / GppOwn
  under DK rules via `field_gen.chalk_lineups(objective="sum")`; copies from `sim/dup_calibration.py`'s held-out fit,
  `data/model_cache/dup_calibration.json`, error shown; 5+ copies flags a GPP lineup, never cash), the **entry plan**
  (`entry_plan.py`: kind, entry limits, spend by tier, every entry has a lineup (`entered.EnteredRecord.blank`); the hint
  is `entries.suggest_pick`, Untested, never "Best in"), and the **practice trend** beside every
  Q / D tag (board, Explorer, drawer; `practice.py` from `data/raw/nflverse_injuries/`).

## Sunday: the Lock state

The Sunday view (`#lock`) is drawn by **`week_sunday.py`** (pure; design pass PR 2, Sam, 2026-11-17 and 11-18) from
blueprint C2's `lock_state.LockView`, in the order he reads it on Sunday morning. Its five cards, with the cash card in the side column:

1. **Your lineups** (`#your-lineups`, `lineups_html`): every lineup on the Lineups tab, read by `lineup_state`.
2. **Chalk your cash lineups lack** (`#chalk-sun`, `chalk_html`): every 30%+ CashOwn player in the latest sync missing from at least one of his
   cash lineups (`cash_lineups`: those marked Cash, else the unmarked ones; the recorded entries once the games start; the Default when there
   are none), a column per cash lineup, with the chalk word. Information: no button, no sheet write. `tests/test_week_sunday.py` replays
   Week 9's real Sunday snapshots and finds CeeDee Lamb.
3. **What changed since your build** ("since Wed night" with no build; `#lock-card`; `changed_html`, `lead_rows`): one line when nothing that
   changed touches a lineup; else the high-priority inactives first (an OUT / D / Q player in a lineup, the Default or the pool, `is_inactive`),
   then the week's movement that has a better swap; each group in a lineup before pool-only, then by points at stake. The rest of what moved is
   one fold, "No action needed". A row whose news touches lineups only through teammates says so and shows its "who gains / loses" line.
   **Swap** shows only when there is a swap to make; **Keep** and **Later** always.
4. **Before lock** (`#prelock`, `checks_html`): the six checks below, one line each; the detail truncated on a fine
   line, in full on an amber or unknown one.
5. **Late window** (`#late`, `late_html`): folded to one line ("11 players in later games across 8 lineups; 0 could
   still swap for more"), the table inside.

`lock_state.LockView.sources` names the lineups it checked. The rules underneath are C2's, below.

**What the Cockpit tab showed, on the page** (December batch F10; the tab is retired): the header's **Lock** fact
(`lock_state.time_tile`) says how many of his lineup slots lock at the next kickoff ("first lock Sun 1:00 pm ET (14 of
your slots) · late 4:05 / 4:25 pm ET"; `lock_slots` counts a player once per lineup) and the later lock times, in the late
window too ("next lock 4:25 pm ET (6 of your slots) (late window open) · then 8:20 pm ET"). Every clock time on the page says ET (`kickoff.format_et`, `kickoff.with_et`). Before entries are recorded,
**Every contest has an entry** reads the **DK Upload** tab the served page reads on every render (`week_writes.LiveSheet.upload`,
Entry Fee / Format / Lineup found by `sheet_dk_upload`'s header; read only): how many entries have no lineup picked, by
format and fee, what they cost, and any pick naming a lineup that is not built (`lock_state.upload_detail`, the old FILL
count; the static page has no DK Upload read and keeps "known once DraftKings' entries file is recorded"). **No open slot
in a 15+ mph wind** (`lock_state.wind_check`, the Cockpit's weather block per lineup): his players whose game has not started
and has wind of `derived.WIND_FLAG_THRESHOLD_MPH` or more outdoors (a dome never), by game, with the lineups each is in. The
players' own WIND flag (EdgeRaw `Flags`, in the Explorer and the drawer) says it per player but never tied it to his
lineups, so the check does. It is weather, not health: it never turns the **Lineups** fact amber (`health_tile` skips it).

- **The Lock state** (blueprint Phase C2; `lock_state.py` pure, drawn by `week_sunday.py` since the design pass): the Week page knows
  the clock (`lock_state.state`: `lock` from 13 hours before the main slate's first kickoff until 3.5 hours after its last, `close`
  after or on a closed week, `build` otherwise) and opens on it (`close` opens the Close view, Phase D below); `LockView.tiles` (time to lock, entered vs planned,
  open decisions, news pending, lineup health) feed the Sunday status line (`week_shell.sunday_facts`); the five-tile
  strip they were drawn as until the design pass is gone. The **Sunday view** (`#lock`): **what changed
  since the build his lineups came from** (`lock_state.baseline`: the newest suggest round the Lineups-tab lineups match, 8+ of 9,
  else the latest round, else Saturday 9 pm ET; Sam, 2026-11-17), from `data/news/changes.csv` netted per player and field
  (`net_changes`), one row per player (status > projection > ownership), only rows touching a lineup or the pool, a status row
  carrying the teammates who moved and touching their lineups; the rows **with a better swap** first (after the inactives, card 1 above) (`best_swap` = the inactives
  check's pivots, the first gaining 0.5+ CalPts, on the lineups the move went against), sorted by points at stake, then a collapsed
  "No action needed". **Sticky**: any player in a lineup, the Default or the pool whose current status is OUT / IR / D / Q is listed
  whatever the time of the change ("a rebuild must never hide a live problem"). A backup's status change (projected under 5) and IR
  moves are counted, never rows. Before lock the lineups are **the Lineups tab read fresh** (the served page reads it on every render,
  `week_writes.LiveSheet.lineups`; the static page uses the last read the sync saved); recorded entries only after lock. **Never asks
  him to record entries.** A six-line **pre-lock checklist** (card 3) (no inactive player; late-game players in FLEX, `flex_order.plan_flex`;
  every contest has an entry; salary sanity; no open slot in a 15+ mph wind; no cheap same-team cash pair), grey when fine, amber
  only when wrong, and the **late window** (card 4; each
  lineup's players in later games and what could still swap in). **Swap / Keep / Later** on the served page (`/api/lock`,
  `week_server.lock_answer`) records the choice in `data/week/decisions.jsonl` (`decisions_log.py`, append-only, ids `<season>-<week>-NNNN`,
  undos are lines of their own) and says the swap to make on DraftKings: **nothing writes a sheet, nothing blocks or warns.** Late
  swap's runs are append-only too: `late_swap_store.save` also appends each run to `data/cockpit/late_swaps.jsonl` with its top three
  options per lineup.

## Tuesday: the Close view

- **The Tuesday view** (the design pass, PR #94; `week_tuesday.py`, pure; Sam, 2026-11-17): the closed week in seven
  blocks, each a `section[id]`:
  1. **The week, closed** (`#close-card`): the sentence (`close_view.week_line`) with **the one thing worth changing**
     (`close_view.one_thing`) directly under it; before the close, "not run yet" and "close the week";
  2. **What decided it** (`#close-decided`), cash own predicted → actual;
  3. **You against the nearest build** (`#close-vs`);
  4. **Your GPP lineups against their fields** (`#close-field`, below), once a week has the comparison saved;
  5. **Scorecards** (`#close-scores`): the four tiles (`week_learn.close_tiles`), then the model table;
  6. **The ledger** (`#close-ledger`; the Ledger and plan view keeps `#ledger`), folded to `ledger_line`;
  7. **The decision log** (`#decision-log`, `week_learn.decision_log_body`), folded to "N decisions this week".

  The side adds **Next: Week N+1** (`#next-week`, `next_html`: say "start week N+1" with the new sheet's URL; a
  sentence, not a button). What won last week sits below, one line (open on Monday only, `week_page.OPEN_ON_DAY`).
  A week (or slate) with no double-up entry (`close_view.no_double_ups`: the `close` input's `du_entered` is 0)
  says "No double-ups on this slate" in the week line, What decided it and the edge tile, and so does the
  close's review output (`week_review`), never "no double-up standings ... download them"; that line stays for
  a week that had double-ups and no standings.
  Tests: `tests/test_week_tuesday.py`, `tests/test_close_view.py`, `tests/test_week_slate_words.py`.
- **Your GPP lineups against their fields** (`week_field.close_html`, `#close-field`, after You against the build; Sam, 2026-12-30): how
  many started below their field's middle on CalPts, this week and the season, and how often each side cashed; then one row per lineup
  (on paper at lock, and the share of the field beaten, with where the money started), then the season as one dot a lineup. From
  `edge_at_lock.csv`'s CalPts columns; nothing is drawn until a week has them (`dfs week review --week N --only edge_at_lock` fills a
  past week, files only).
- **The Close view's content** (blueprint Phase D; `close_view.py` pure, `scorecard.scorecards`, `edge_at_lock.py`,
  `decisions_log.py`): the Week page's **Tuesday** view (`#close`; the clock's `close` state opens it), the closed week on one
  screen from the `close` input that `dfs week review` (run by `week close`) saves: the week line (`close_view.week_line`: his
  double-up points against the double-up cash lines, how many cashed, the share of the field beaten = median of `1 - pct` from
  `decisions.csv`, the net from the contest log), **the one thing** (`close_view.one_thing`: the first of blueprint 13.3's
  monthly triggers that fires, else "Nothing"; its edge trigger reads the projected edge and says "on paper"), **what decided
  it** (the cash post-mortem's top five, tagged `you had him` / `a choice` / `variance`), **you against the build**
  (`scorecard.csv`'s overrides, week and season; "too few to call" under 12 weeks; "the Default" once Phase A saved a
  `cash_core`, "the nearest build" before), four tiles (edge at lock "on paper", the projected edge as an early warning,
  avoidable errors = blank entries, calibration gap, cash percentile by week), the **four scorecards** (Projection: CalPts vs
  TFFB MAE; Ownership: ours vs TFFB's Own% (GPP) and the double-up curve (cash), the weaker format's status; Calibration: Cash %
  shown vs cashed, `cash_shown.csv`; Edge at lock: the status from the REALIZED margin by week, his cash lineups' actual points
  minus the field's mean actual points, the projected edge and percentile its "on paper" text; Sam, 2026-11-17), each Proven /
  Not proven / Overstated / New (the rules in `docs/CALCULATIONS.md`), the ledger (Phase B's section) and the **decision log**
  (`decisions_log.read`, reason pills; on the served page one tap posts `/api/reason`, a new line in
  `data/week/decisions.jsonl`, never a sheet write). **Edge at lock**
  (`data/contests/edge_at_lock.csv`, one row per distinct lineup of his per contest with standings): his nine summed on the
  **four-source consensus** (TFFB `ProjPts`, `SleeperPts`, `FantasyProsPts`, `EspnPts`; props are not in it) against every lineup
  of the field, from the last EdgeRaw snapshot before the lock (`sim.retro.edge_snapshot_before`; a week whose newest snapshot is
  older than the previous lock is skipped, `NoSnapshot`). The served page's decisions (`/api/decide`: open spot, core Play / Fade,
  stack, pivot, wait; `week_actions.decision_record`) and the Sunday view's answers append to the log (fail-soft; an undo is a
  line of its own). `dfs week review --week N --only edge_at_lock,close` backfills a past week (files only). The research
  registry is `research/registry.toml` (`tests/test_registry.py`: every key, at most two `open`, no verdict on an open one).

## The learning loop

- **Plan K2, the learning loop** (`week_learn.py` on the page; `dfs week review [--week N]`, `week_review.py`, which
  `week close` runs at its end, fail-soft; files only, saved as inputs under the closed week): **what won**
  (`field_review.py`: each contest type's winner and last paid place with own sum / salary left / stack shape, the
  field's QB stack / bring-back / salary left / RB-in-FLEX / top stacks, Sam's lineups beside it; open on Monday,
  one line every other day: on Tuesday the Close view leads), the **process scorecard** under Last week and in the close output (`scorecard.py`: tier spend
  from `tier_week`, `cash:` chalk answers on the last round's rules against his cash lineups, each lineup against
  its nearest build of its kind, edited (8+ shared) or his own; `data/contests/scorecard.csv` gives the season line),
  **exposure against the field** (`exposure.py`: GPP entries per contest entry against GppOwn this week, against
  actual %Drafted after the close; 15+ points over / under), **how good are our numbers** (`numbers.py`: CalPts vs
  TFFB MAE by week from `calibration.backtest_by_week`, Cash % shown vs cashed from `data/contests/cash_shown.csv`,
  the signal table with chips; **every trust chip on the page links to it**, `week_page.chip_html`) and the
  **salary watch** (`salary_watch.py`: $300+ drop against last week's DK main-slate file with a steady role, snaps or
  targets within 10% over three games). The drawer has **Ask Claude** on the served page, and `dfs week serve` keeps
  `data/week/serve.pid`: a second start opens the running one, `--stop` sends SIGTERM to that pid only.
