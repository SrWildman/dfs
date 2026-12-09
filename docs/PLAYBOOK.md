# The weekly playbook: how Sam goes about his week

A draft, for Sam's expert review (`docs/planning/PROMPT_EXPERT_REVIEW.md`). It is the story of the week in one
page: each day says **where on the Week page** to look, **what** to look at, **what to decide** and **which button
or phrase** does it. The page's three day views open with these steps as a checklist (`week_playbook.py`), ticked
from what the tool already knows (the run log, the pool, the builds, the entries). The tool informs and never
enforces: any order is fine, any step can be skipped, and Sam's picks always win.

Every number says how good it is. **Proven** = it beat the alternative over the weeks measured; **untested** or
**shadow** = no record yet; **data** = a fact, not a prediction. Full detail is in `docs/WORKFLOW.md` (the week
phase by phase) and `docs/SHORTCUTS.md` (the phrases).

## Tuesday: close, then new week

| Step | Where on the page | Look at / decide | Button or phrase |
|---|---|---|---|
| Download DK's contest history and each paid Classic contest's "full standings" | (by hand: the tool never touches DraftKings) | DK keeps standings about two weeks | |
| Close the week | **Close** view | the scorecards: what the model got right and wrong in the week's own numbers; the money | "close the week" (`dfs week close --research`, run detached; it takes about 45 minutes) |
| Read last week | Close view, **Last week** | what to keep or drop. A new signal ships only with a record and Sam's yes | |
| Start the new week | | copy the Template in Drive, share it with the service account | "start week N" (asks for the new sheet's URL first, then `dfs week new`, `dfs doctor`) |

## Wednesday to Friday: the pool

The numbers move as lines and injuries move, so sync more than once. Ownership publishes Thursday to Friday (the
page says "-" until then, never a guess).

| Step | Where on the page | Look at / decide | Button or phrase |
|---|---|---|---|
| Sync | **Build** view; the Run panel | what changed since the last sync (news, inactives, projection moves: data) | "sync" (`dfs sync`, then `dfs doctor`) |
| The data likes, not in your pool | Build, **The data likes, not in your pool** (open) | who the numbers like that you have not added: the board's roles plus the best **vs Price** at QB, RB, TE and DST. **Not proven better than your own pool** (his pooled players beat CalPts 42% of the time, the left-out favourites 41%). Add or pass | the row's **+ Cash / + GPP / + Both**, or "add X, Y to my pool" |
| Your pool | Build, **Your pool** | counts by position, gaps, salaries, your stacks, who is Questionable, OUT or gone bad | the pool square on any name (Cash / GPP / Both / none) |
| Projections | the board, Explorer (**Value** and **Punt** lenses) | **CalPts is proven** (+0.50 points a week better than TFFB, 11 of 11 weeks). Value: **vs Price is proven** but weak at TE; **Per $1K and ValAdj are greyed at WR and TE** (value does not predict there) | |
| Contest plan | Build, **Contest plan** | which contests, how many entries, the dollars by tier | "contest plan" |

Not proven, shown anyway and labelled: the GPP fold (stacks, ceiling, GPP ownership are **untested**), the plays
model's calls (**shadow**).

## Saturday: build

| Step | Where on the page | Look at / decide | Button or phrase |
|---|---|---|---|
| Final look at the pool | **The data likes** again, **Your pool** | anything new since Friday | |
| Build the lineups | **Build**, the cash board and the cash lineup card | the **Default cash lineup**, its core, each open spot with its 2-3 candidates; its **cash band in words** with the record (never a percentage: it has run high, shown 72% and cashed 58%, n = 33) | "build me lineups" (`dfs lineups suggest`) |
| Chalk you're not on | Build, **Chalk you're not on** (30%+ cash ownership, **CashOwn is proven** against TFFB's: 7.6 against 14.3 line error; against the double-up curve not proven) | play or fade each | Play / Fade on the row |
| Edit and rerun | the sheet's Suggested (locks, Keep, Vary) or the chat | change what you disagree with; the tool applies your lock, edit or typed value over its own | "keep build 2", "never Kyren", then `--iterate` |
| Enter | (DraftKings, by hand) | | "record my entries" after he enters and downloads the entries file |

## Sunday: news, late swap, record

| Step | Where on the page | Look at / decide | Button or phrase |
|---|---|---|---|
| Final sync | **Lock** view | the last injuries and news before kickoff | "final sync" (`dfs sync --live`, safe any time Sunday) |
| What changed since your build | Lock, the change list | **Swap / Keep / Later** for each name | |
| Late swap | Lock | the swaps for the not-yet-started games | "late swap" (`dfs lineups late-swap --refresh-injuries`) |
| Record the entries | Lock | the lineups as entered, so the close can grade them | "record my entries" |

## Monday: Showdown and nothing else

The Monday night Showdown is played by hand: the tool parses and profiles Showdown contests at the close but does
not build or analyse them. There is nothing else to do until Tuesday.

## What the page and the sheet each do

- **The page leads.** It is where each day starts, what changed and the lock screen.
- **The sheet is the source of truth.** Lineups are built there, by hand, on Player Pool and Lineups; the page's pool
  squares write the same Pool cell the sheet's dropdown does.
- The sheet's **Board** tab's "Model likes, not in your pool" is the same list as the page's. Edge Finder's **Top
  plays** is the GPP view (Hit3x% and Boom%, not proven).
