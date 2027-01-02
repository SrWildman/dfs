"""Generates the Instructions tab from code (Week 3 fixes, Fix 4), rewritten as Sam's playbook in the
usability round (slice 7).

The tab is for the person using the sheet, not for a developer: the week step by step (which tab, what to look
at, what to do, which command), one plain line per number or chip, one line per tab. No backticks, no source
names, no function names; the developer reference stays in `docs/`.

**What this fixes, and what it does not.** Every fact below that already has a named constant elsewhere is
derived from it, not retyped: Player Pool's per-position caps (`weekly_reset.PLAYER_POOL_NAME_BLOCKS`),
Lineups' roster slots and block count (`models.ROSTER_SLOTS`, `weekly_reset.LINEUPS_NAME_BLOCKS`), the pool
tag-group order (`sources.edge.POOL_TYPE_SORT_ORDER`), the Pool dropdown's options
(`sheet_pool_cells.POOL_OPTIONS`) and the simulator's Top 1% label and green lines
(`sheet_lineup_sim`). The surrounding English is still hand-written
and can go stale the way any comment can; a generated row does not generate the facts inside it.

The tab's layout is `_LAYOUT`, a flat list of title / section-band / text rows. `render_instructions_grid`
turns it into row -> (column A, column B), the one source of truth `build_instructions_tab` (the writer) and
`dfs doctor`'s drift check both use. The writer clears the tab's old content first (the row count is no
longer fixed), then writes every row and styles the section bands, the wrapped text and the column widths.
Idempotent.
"""

from __future__ import annotations

from dfs import cash_pairs, contest_tiers, small_slate
from dfs.derived import CHALK_CASH_OWN
from dfs.lineup_columns import POOL_VISIBLE, VISIBLE
from dfs.models import ROSTER_SLOTS
from dfs.sheet_lineup_sim import NOT_FOR_CASH, P_CASH_HEADER, P_GPP_GREEN, TOP1_HEADER
from dfs.sheet_pool_cells import POOL_OPTIONS
from dfs.sheets import SheetsClient
from dfs.sources.edge import POOL_TYPE_SORT_ORDER
from dfs.weekly_reset import LINEUPS_NAME_BLOCKS, PLAYER_POOL_NAME_BLOCKS

INSTRUCTIONS_TAB = "Instructions"

# Per-position pool caps (Player Pool's own block sizes), in PLAYER_POOL_NAME_BLOCKS' own QB/RB/WR/TE/DST
# order.
_POOL_POSITIONS = ("QB", "RB", "WR", "TE", "DST")
# Rows to clear below the content, so a longer previous version leaves nothing behind.
_CLEAR_TO_ROW = 120
COLUMN_WIDTHS = {"A": 230, "B": 980}
# Row heights are set from the text length because a wrapped row does not reliably auto-fit when written
# through the API: about this many characters fit on one line of column B at 10 pt, and one line is this
# many pixels.
_CHARS_PER_LINE = 150
_LINE_PX = 16
_ROW_PAD_PX = 8


def _pool_caps_text() -> str:
    caps = [
        f"{pos} {end - start + 1}"
        for pos, (start, end) in zip(_POOL_POSITIONS, PLAYER_POOL_NAME_BLOCKS, strict=True)
    ]
    return ", ".join(caps)


def _roster_slots_text() -> str:
    return ", ".join(ROSTER_SLOTS)


def _tag_order_text() -> str:
    return ", then ".join(POOL_TYPE_SORT_ORDER[:-1]) + f", then {POOL_TYPE_SORT_ORDER[-1]}"


def _unmarked_text() -> str:
    """What a lineup with no mark counts as (`lineup_state.py`)."""
    return "A lineup with no mark counts as cash only while none is marked Cash."


def _pool_options_text() -> str:
    return ", ".join(POOL_OPTIONS[:-1]) + f" or {POOL_OPTIONS[-1]}"


def _tier_split_text() -> str:
    """The Weekly Budget split across the tiers, from the tier module's own constants: C is its share, A and B
    split the rest two to one."""
    c = contest_tiers.SHARE_C
    a = (1 - c) * 2 / 3
    b = (1 - c) / 3
    return (
        f"about {a:.0%} to A, {b:.0%} to B and at most {c:.0%} (and ${contest_tiers.C_MAX_DOLLARS:.0f}) to C"
    )


def _cash_pair_text() -> str:
    """The `[cash]` cheap-pair rule (`cash_pairs.py`), in one sentence."""
    return (
        f"Two cheap players from one team (RB, WR or TE, both under ${cash_pairs.CHEAP_SALARY:,}) stay out "
        f"of the Default unless that lineup beats the best one without them by more than "
        f"{cash_pairs.PAIR_MARGIN:g} points; either way the pair is flagged (the [cash] settings)."
    )


def _small_slate_text() -> str:
    """What changes on a small slate (`small_slate.py`), in the Instructions tab's words."""
    return (
        f"A slate of {small_slate.MAX_GAMES} games or fewer "
        "(Thanksgiving, Saturdays, Christmas, every playoff slate; by its game count, not its day) is "
        "small, and the tools say so. Chalk is the slate's own top 10% of double-up ownership, never under "
        "30%. Three rules are off: the cheap-pair rule (the pair is still flagged), one RB a game and no "
        "DST against your QB, so Lineups' Issues no longer says RB/GAME or DST/QB there. The double-up line"
        " and the copies estimate are fitted on main slates and say they are not calibrated. A secondary "
        "slate has its own sheet (dfs week new --slate thu) and its own ledger; add --slate thu to its "
        "commands. In the playoffs Sunday is the main slate and Saturday is --slate sat; if two DraftKings "
        "draft groups fit a day equally the sync stops and asks which one to use. Each small "
        "slate's close adds a scorecard line (TFFB's ownership against ours, duplication, the double-up "
        "line); nothing is fitted on it until there are three. The [small_slate] settings turn a rule "
        "back on."
    )


def _contest_plan_text() -> str:
    return (
        "dfs contests plan sorts the Weekly Budget into tiers: A is head-to-heads and single-entry "
        f"double-ups and 50/50s in fields under {contest_tiers.CASH_MAX_FIELD:,}; B is single-entry or "
        f"{contest_tiers.GPP_MAX_ENTRIES_B}-max Classic GPPs under {contest_tiers.GPP_MAX_FIELD:,} entrants; "
        f"C is the lottery, Showdown and big-field multi-entry GPPs ({contest_tiers.BIG_FIELD:,}+ entrants); "
        f"Avoid is what your own history says loses. The money goes {_tier_split_text()}. It also shows last "
        "week against the plan and the head-to-head opponents to avoid. "
    )


_TITLE = "How to use this sheet"

_ONE_THING_ROWS: list[tuple[str, str]] = [
    (
        "What you type",
        "Only a few cells are ever typed, and the pale yellow ones are the cue: the Pool dropdown at the "
        f"left of every player on the Edge Finder, the Board and Player Pool ({_pool_options_text()}; clear "
        "it to take him out), the Pool dropdown on EdgeRaw, the add-a-player box in Player Pool's top row, "
        "the names in Lineups column A (plain white, so the stack colours show), the Cash or GPP marker on "
        "each lineup's Total row, and a percentage in Exposure's Target column. Mark every lineup "
        "Cash or GPP: "
        f"the page and late swap read it. {_unmarked_text()} Everything else is a formula "
        "or written by the sync: if a cell is not one of those, do not type in it. Most tabs warn you "
        "before you can; the warning is a reminder, not a lock.",
    ),
    (
        "Start on the Week page",
        "Every day starts there, not on a tab: dfs week serve opens it. Build your pool on it, read what "
        "changed on it, and on Sunday use its Lock view. This sheet is where lineups are built (Lineups and "
        "Player Pool, side by side). Nothing fills in until dfs sync has run once this week: the sheet is "
        "fed by a small program on your computer called dfs, and nothing updates on its own. Typing just "
        "dfs with nothing after it shows where you are in the week and asks for anything it needs.",
    ),
    (
        "The Week page",
        "Four views. Build: the slate eight ways (Value, Map, Ownership, Workload, Games, Stacks, Models, "
        "Table), all sharing one pool and one set of filters. Models has the tool's own lists: the cash "
        "core, GPP targets and the signals. Every player on it has a C and a G button: C for your cash "
        "pool, G for GPP, one or the other (a GPP build can use anyone in your pool). Press a name and "
        "everything about him opens on the right: why his number is what it is, practice, his numbers, "
        "his weeks and the model. Press a game for both teams. Lock: your lineups side by side, what "
        "needs you before kickoff and who fits a spot. A swap there is a plan kept in your browser: make "
        "it here or on DraftKings and the page checks it off. Close: what the week made or cost, why, and "
        "Color Wars. More: builds and your rules, contests, bankroll, leagues, team usage, sources, the "
        "glossary and every command. A source that has not "
        "published yet shows as not published, not failed.",
    ),
    (
        "Smaller things on the page",
        "Who is out, at the top, lists your hurt players, then every team. Press / and type to find a player "
        "or a page, or ask for a list (cheap receivers, WRs under 5k); spelling does not matter. More, "
        "Glossary lists where everything is. "
        "The suggested link beside your pool counts opens a first batch to add or edit. Who gets the ball on "
        "a team opens from a game, from a player's Weeks or from More, Usage. Old page, at the top right, "
        "still has comparing players, adding several at once and the entry plan. dfs week page writes "
        "the old page as a file that changes nothing.",
    ),
    (
        "The Week server",
        "dfs week serve runs the page as an app on this computer only: the link it prints carries a "
        "private token and nothing else can open it. Ask Claude opens the chat on the right: every action "
        "that needs approval shows what will run, with Approve and Deny, and nothing runs by itself. Run has "
        "every command, with live output (one at a time, with Stop). Choose file, or dropping a file on the "
        "page, takes DraftKings' entries file at lock and the history export and standings at close, then "
        "offers the matching command. The page writes two things to this sheet: a player's Pool cell "
        "(the same cell as the dropdown) and your lines in Suggested's rules box. Each checks the cell first "
        "and refuses if it changed here, then shows what the sheet holds. A closed week writes nothing. One "
        "server at a time: starting it again opens the one already running, and dfs week serve --stop stops "
        "it. Ctrl-C stops it too.",
    ),
    (
        "One command at a time",
        "Any command that writes (sync, week new, week close, the setup commands, lineups suggest, entries "
        "record and fill, bankroll, contests plan) takes a lock, so the terminal, the chat and the buttons "
        "never write at once. A second one is refused and says what is running, since when and from where. "
        "Commands that only read (status, doctor, week page) never wait.",
    ),
    (
        "The Pool dropdown",
        "The Pool cell at the left of every player on the Edge Finder, the Board and Player Pool shows "
        "whether he is in your pool and is the control: pick Cash or GPP to add him, or press Delete "
        "to take him out. It needs the one-time Lineup Tools script pasted into the sheet (Extensions, then "
        "Apps Script; the dfs doctor check says when it is missing). Until then, use the Pool dropdown on "
        "EdgeRaw, which does the same thing. To add by name from the terminal or the chat: dfs pool add "
        '"Name" "Name".',
    ),
]

_MODEL_ROWS: list[tuple[str, str]] = [
    (
        "CalPts",
        "Our projection, proven better than TFFB's: five sources, each corrected for its bias. Its running "
        "record sits above its column on Player Pool.",
    ),
    (
        "Cash",
        "Pool on the Week page, build, take the Default (top projection), then decide its open spots. Its "
        "cash chance is a band and a record, never a percentage.",
    ),
    (
        "GPP",
        "Nothing here is proven: stacks, ceilings and leverage are ways to look, not rules. Build with a "
        f"stack and read the {TOP1_HEADER}.",
    ),
    (
        "Proj ▼ / Proj ▲",
        "The projection is probably a bit high (▼) or a bit low (▲). Use it as a tiebreaker only.",
    ),
    ("Suggested", "Complete builds from your pool. Copy one in with Lineup Tools and tweak it."),
    (
        "Gameday",
        "Final sync after the inactives, then Lineup Tools, Fix FLEX order, then late swap before the 4 pm "
        "games.",
    ),
]

_WEEK_ROWS: list[tuple[str, str]] = [
    (
        "Tuesday: close the old week",
        "Export your contest history from DraftKings, and download each contest's standings (DraftKings only "
        "keeps them about two weeks). Then run: dfs week close --research. It finds the newest history "
        "export in Downloads (or pass --csv <file>), reconciles Cash and GPP results into Bankroll and "
        "Season (NFL only; other sports have their own ledger), keeps your downloads, fills a blank Cash "
        "Line in Results, rebuilds Contests, scores the week's projections into Model Check, prints spent vs "
        "the contest plan and the cash post-mortem (which players separated the double-up cashers, which of "
        "our cash builds would have cashed, your cash lineup against its nearest build). With --research it "
        "then runs every study (the weekly research "
        "reruns, up to about 45 minutes, unattended) and prints a short summary to paste to planning; plain "
        "dfs week close skips them. If the stats are not posted yet it says so; run dfs results update a "
        "day later. Then read the Close view: your cash lineup against the Default, your GPP "
        "lineups and the money. One week proves nothing. The close marks the week closed: after that nothing "
        "but the close writes to its sheet. Fixed a bet, a boost or a win on Bankroll after the close? Run: "
        "dfs week close --money-only (seconds).",
    ),
    (
        "Tuesday: start the new week",
        "If this week has no opening lines saved yet, run dfs odds snapshot first (dfs odds movement shows "
        "what is saved). Then File, Make a copy of last week's sheet (or of the Template), and run: "
        'dfs week new "<link to the copy>". It checks the '
        "copy (and stops before writing anything if Results or Season could not be carried), says which "
        "kind of copy it is, titles it Week <n>, carries your bankroll and Results log forward (your edits "
        "on a copied Results or Season are kept), clears everything that was last week's (lineups, ledgers, "
        "Suggested, the Edge Finder, the Board's Queue, Stacks, synced tabs) and reads it all back, "
        "rebuilds the STAKES block on Bankroll and runs the first full sync. If anything still holds last "
        "week's data it stops, naming the cell, before it switches to the new sheet. It asks you to confirm "
        "before it writes anything. If it stops or you say no, you are still on the old week's sheet: run it "
        "again. A week that is already over is set up without a sync.",
    ),
    (
        "Wed to Fri: fill the pool",
        "Run dfs sync once Wednesday or Thursday, and once Friday after the injury reports (or press Sync on "
        "the page). On the Week page (dfs week serve): add the players you liked in the articles, then look "
        "at who else the numbers like and press C or G (cash, GPP); the suggested link beside your pool "
        "counts adds a first batch to edit. It writes the same Pool cell the sheet's dropdowns do, "
        "so Player Pool "
        "follows. Ownership shows as pending until TFFB publishes it, usually Thursday or Friday, and "
        "midweek chalk is a rough guess. A game on the page shows how its line has moved; the sheet's Board "
        "keeps the same checks (Queue, Pool check, Pool summary). Done when today's sync ran and nobody in "
        "your pool is out.",
    ),
    (
        "Saturday: build once",
        "Run dfs sync, then dfs lineups suggest (or say build me lineups). Look at the Default and its open "
        "spots (a point or less is a tie) and the chalk you are not on: play it or pass. Then Lineups and "
        "Player Pool side by side: type names in column A, or copy a build in. One cash lineup, and you "
        "should be able to say why it differs from the Default. Two or three GPP lineups rather than five, "
        "each a quarterback and two of his pass catchers (opinion, not proven). Mark every lineup Cash or "
        "GPP on its Total row, then read that row: projected points, Typical, Big night, "
        f"{P_CASH_HEADER} and {TOP1_HEADER}, with what is wrong at its left (see Reading the numbers). Done "
        "when every lineup has nine players and a mark. Don't rebuild unless there is news.",
    ),
    (
        "Saturday: the contest plan",
        _contest_plan_text()
        + "To judge one contest before you enter it, read it against the tiers above: format, fee, entrants "
        "so far and the most it can hold, entries per user, prize pool or min-cash. Saturday: set the "
        "plan before you build, and enter against it. Sunday morning: look at the lobby once more for "
        "small fields released late and for an overlay (a guaranteed contest under "
        f"{contest_tiers.OVERLAY_FILL:.0%} full within two hours of lock). Dropping DraftKings' entries file "
        "on the Week page shows what you have spent by tier against the plan while you can still withdraw.",
    ),
    (
        "Sunday: news, enter, record",
        "About 90 minutes before the first kickoff, once inactives are out (11:30 am ET), run: dfs sync "
        "--live. Work down the list on the page's Lock view: is one of yours out, did a cheap starter open "
        "up, is there big chalk you lack? Often nothing changes. Before entering, check the contest "
        "plan (Saturday, "
        "above). When the "
        "lineups are final, download DraftKings' entries file (Edit entries), run: dfs entries fill, pick "
        "each entry's Lineup in DK Upload (you choose; the grey Suggested column is only a hint), run it "
        "again, then run: dfs export (or add --write to the fill) and upload the file to DraftKings. "
        "dfs entries print lists every lineup as Name (ID) if you would rather pair them yourself. "
        "At lock, once you have entered, download the entries file again and run: dfs entries record (what "
        "went in which contest, and which Suggested build each lineup came from), or choose the file on "
        "the page's Lock view and run what it offers. Say record my entries and Claude does the same. "
        "Without it the close warns that it has no record of what you entered. Done when your entries are "
        "on file.",
    ),
    (
        "Sunday: late swap",
        "Between kickoffs run: dfs sync --live, then: dfs lineups late-swap. It checks every lineup against "
        "real kickoff times, shows who is still swappable and suggests the best swaps with the change in "
        "P(cash) and P(GPP) for each. It aims at what the Total row's Cash or GPP marker says. "
        f"{_unmarked_text()} Only worth it if you have players left: a swap is a fraction of a "
        f"point. Once games "
        "are on it scores swaps knowing the games already played (ESPN's box scores, nothing to download; a "
        "red LIVE SCORES UNAVAILABLE line means it could not). Optional: download a live contest's standings "
        "from DraftKings and add --field auto to score them against the real field. The live sync is safe at "
        "any time: a started player keeps his pre-kickoff numbers. After a swap, download the entries file "
        "again and record your entries again (dfs entries record, or drop it on the Week page): the final "
        "lineups replace the earlier record, so the close scores what you actually played.",
    ),
    (
        "Monday: the Showdown",
        "If you feel like it.",
    ),
    ("Small slates", _small_slate_text()),
    ("Cheap pairs (cash)", _cash_pair_text()),
]

_NUMBER_ROWS: list[tuple[str, str]] = [
    (
        "CalPts",
        "Our corrected projection: TFFB, Sleeper, FantasyPros, ESPN and the Vegas props, blended after "
        "removing the bias each is known to have for that position and salary tier. It is the projection "
        "late swap, the lineup odds and Suggested use; TFFB stays visible (Pts) for comparison.",
    ),
    (
        "Hit3x%",
        "The chance he scores at least 3 points per $1,000 of salary (a $6,000 player: 18 points). That is "
        "the usual cash-game line. Roughly right on average (27% shown, 31% hit); not proven to help you "
        "pick. Folded on Player Pool and Lineups.",
    ),
    (
        "Boom%",
        "The chance he scores at least 4 points per $1,000 (a $6,000 player: 24 points). The tournament "
        "number. Higher is better for GPP.",
    ),
    (
        "Bust%",
        "The chance he scores under 2 points per $1,000 (a $6,000 player: 12 points). Lower is safer. It is "
        "the one number where a low value is the good one.",
    ),
    (
        "CeilM",
        "The model's ceiling for him: the score he reaches or beats about one time in seven. It sits beside "
        "the projection source's own Ceil.",
    ),
    (
        "ValAdj",
        "A 0 to 100 value score: how high his CalPts ranks among his position, blended with how many points "
        "he projects beyond what his salary normally buys (vs Price). Compared only with players at the "
        "same position, so a quarterback is only ever measured against quarterbacks. Its top wide "
        "receivers have not beaten their price.",
    ),
    (
        "vs Price",
        "Who is good at his salary, in points: his CalPts minus what a player at his salary and position "
        "usually projects on this slate. +3.1 means 3.1 points more than his price says; green above 0, "
        "red below. The best value number so far, weaker at tight end.",
    ),
    (
        P_CASH_HEADER,
        "On a lineup's Total row: the same words as the Week page. under, coin flip or lean (the chance of "
        "beating the double-up line, which moves with the slate), and under it how many of your scored cash "
        "builds cashed. No percentage, because the simulated one has run high. Green at lean. It says no "
        "band until ownership publishes. Typical is the lineup's usual score and Big night is what it "
        "scores on a great slate (1 slate in 10 does better).",
    ),
    (
        TOP1_HEADER,
        "On a lineup's Total row: the chance the lineup finishes in the top 1% of a large-field GPP, a line "
        "that moves with the slate. An average entry has about 1%, so "
        f"{P_GPP_GREEN:.0%} or more (twice that) is green. The Cash or GPP marker highlights the number "
        f"that matters, and a lineup marked Cash shows {NOT_FOR_CASH} here. Until ownership publishes it is "
        "the chance of reaching a fixed score instead.",
    ),
    (
        "Ownership",
        "CashOwn is the share of your double-ups' lineups we expect to have him, GppOwn your GPPs'; both sit "
        "beside CalPts on Player Pool and Lineups. CashOwn has beaten TFFB in double-ups; GppOwn has not "
        f"beaten it. CHALK in Flags and on the Board is CashOwn of {CHALK_CASH_OWN:.0%} or more. "
        "Own% (folded) "
        "is TFFB's guess; it runs light on the chalk, far light in double-ups.",
    ),
    (
        "The proof row",
        "The top row of Player Pool says how good each column has been: proven, weak, not proven, data or "
        "context. Hover it for the reason. Every column header's note opens the same way.",
    ),
    (
        "The chips",
        "A coloured tag marks a state, never a number. OUT and IR are red, Q is amber. INJ+ means a "
        "teammate is out and more work should come his way. USAGE up or down means his carry share has "
        "moved. "
        "FADE is a tight end the numbers lean against. Proj down means that, in past seasons, players in "
        "this exact usage spot scored under their projection; Proj up means over. A grey Proj with a "
        "question "
        "mark rests on weaker evidence. The Why on the Edge Finder names each signal and how big the "
        "measured "
        "effect was. All of them are context, not proof: Model Check scores every one.",
    ),
    (
        "The arrows (trends)",
        "On the Edge Finder's usage trends: the last three games against the six before them. An up or down "
        "arrow shows only when the move is bigger than what has been measured as meaningful for his "
        "position, "
        "and only for a player with at least nine earlier games. No arrow means a normal wobble or too "
        "little "
        "history, not that nothing happened.",
    ),
    (
        "The colours",
        "A dark band is a table header. Pale yellow is where you type. Green or red on a number means better "
        "or worse compared with others at the same position, never a fixed cut-off. Player Pool and Lineups "
        "colour only what decides something: vs Price (green above its price, red below), ownership of 20% "
        "or more in orange, injuries, what is wrong with a lineup, and the Pool cell (Cash blue, GPP purple, "
        "as on the page). Grey text means no data yet (ownership shows "
        "blank until "
        "it is published). A bold player name means at least one flag; bold name = at least one flag.",
    ),
]

_TAB_ROWS: list[tuple[str, str]] = [
    ("Instructions", "This tab."),
    (
        "Slate Grid",
        "One row per game with kickoff, total, spread, wind and roof, then every team by implied total with "
        "pace and offensive and defensive strength. Read-only; use it to find the games worth stacking.",
    ),
    (
        "Board",
        "Reference: the Week page is where to look. Nothing is typed except the Pool dropdowns. "
        "Slate shape ranks the games; the "
        "Queue is what changed for your pool since the last sync; Pool check flags pool players with a "
        "problem; Pool summary counts your pool by position; Chalk map lists the highest-owned players at "
        "each position once ownership is out, with a Pool dropdown beside each; Stack candidates lists "
        "the best QB with his pass catchers in the best games.",
    ),
    (
        "Edge Finder",
        "Reference: written by the sync. Per position, the best cash plays and best GPP plays, where "
        "CalPts disagrees "
        "with TFFB, who benefits from an injury, matchups and the usage trends and signals, each with a Why "
        "and a Do. Pool, at the left, shows your pick and changes it. The Why is the one most useful fact; "
        "hover it for the full reason. Overflow lists are folded under a plus sign.",
    ),
    (
        "EdgeRaw",
        "Every player of the week sorted by ValAdj, with the Pool dropdown to add him. Sort or search from "
        "the column headers; saved filter views under Data, then Filter views, give Cash and GPP orders.",
    ),
    (
        "Player Pool",
        "Everyone you added, grouped by position, tagged Cash or GPP and sorted by salary within a "
        f"tag ({_tag_order_text()}). Rows per position: {_pool_caps_text()}; a full position drops its tag "
        "dividers before it hides anyone, and a warning at the top of the block says how many are hidden if"
        " you add more players than it has rows. Pick a name in the top row (with Cash or GPP beside "
        "it) to add one directly; clear a player's Pool cell to take him out. The rest is computed. Only "
        f"the columns you build from show ({', '.join(POOL_VISIBLE)}); every other column is folded into a "
        "group: click the + above the column letters to open one, each zone from the + on its label. Spare "
        "empty rows are folded under each position too: a sync refits them, the + at the left opens them, "
        "and if a player ever lands in one the row below his position says so. The top row also says how "
        "good each column has been (the proof row).",
    ),
    (
        "Suggested",
        "Complete lineups built from your pool by dfs lineups suggest: the Default cash build (the top "
        "projection; the OPEN SPOTS block above the builds lists its core and where the near-optimal lineups "
        "differ), "
        "and GPP builds, a stack for every QB: two each, or exactly the number you ask for (--gpp 15, or "
        "gpp 15 on Builds wanted), no QB in more than 3 and no player in more than 60% unless you say so, "
        "ranked by Top 1% "
        "(GPP builds may use anyone in your pool, never all Cash-marked). Every "
        "build shows salary, CalPts, kickoff and total ownership, with the FLEX on the latest kickoff. "
        "A GPP bar names the shape, the copies expected, the ownership sum and product and the Top 1% share; "
        "a stack no longer needs a bring-back. "
        "Copy some or all "
        "into the empty lineups with Lineup Tools, Copy builds to Lineups (type 1,4,6 or all); nothing "
        "here changes Lineups on its own.",
    ),
    (
        "Stacks",
        "Every QB's stacks of one and two teammates, with and without a bring-back, ranked by what the "
        "simulator thinks of them against how much of the field plays them: Top 1% (the chance a lineup "
        "built on the stack finishes in the field's top 1%), Field % (the share of the field playing exactly "
        "it), Boom % (its share of the simulated top 1%) and Lev (Boom % minus Field %). Below it, the best "
        "games. The track record from past weeks sits on top; before TFFB publishes ownership the field "
        "columns are left out. Read-only. BUILD in column A (a pale green row) marks the five "
        "highest-leverage stacks that beat the field (Lift over 1x, Lev above 0): type its last cell into "
        "Suggested's rules box; Top 1%, Lift and Lev are shaded red to green, and the COLOURS row under the "
        "title explains both. "
        "Rewritten by dfs stacks and dfs sync.",
    ),
    (
        "Lineups",
        f"Type names in column A, starting at row {LINEUPS_NAME_BLOCKS[0][0]}. Each lineup is one "
        f"{len(ROSTER_SLOTS)}-player roster block ({_roster_slots_text()}); there are "
        f"{len(LINEUPS_NAME_BLOCKS)} blocks total. The Issues column says what is broken: a duplicate, an "
        "unavailable player, a salary problem, an incomplete lineup, your RB and DST rules, or a FLEX that "
        "should hold a later kickoff. The grey notes under a Total row are things to weigh, not faults. The "
        f"Total row holds Typical, Big night, {P_CASH_HEADER} and "
        f"{TOP1_HEADER} under labels of their own, the Cash or GPP marker you set, and beside Total a short "
        "copy of what is wrong, and CashOwn and GppOwn on it add up the nine players' ownership; "
        "the portfolio line is on the Board. Only the columns you build from show "
        f"({', '.join(v for v in VISIBLE)}); every other column is folded into a group, one level "
        "deep: click the + above the column letters to open one. Each zone (GAME, CEIL, MOVE, WX, USAGE) "
        "opens with the + on its label.",
    ),
    (
        "DK Upload",
        "One row per DraftKings entry, laid out by dfs entries fill from the entries file you download. "
        "Choose each entry's Lineup (the yellow dropdown, L1 to L20); the grey Suggested column is the "
        "tool's hint and never fills it. Run dfs entries fill again to put the chosen lineup's players in "
        "the slots, add --write for the upload file (only entries you set that DraftKings does not already "
        "hold), and --again after a late swap. Started players are never touched.",
    ),
    (
        "Exposure",
        "How many of your lineups use each player. Type a target percentage in Target and the next column "
        "shows how far over or under you are.",
    ),
    (
        "Movement",
        "One row per team, largest move first: the implied total now, how it moved, total and spread moves, "
        "kickoff in Eastern time, your team's top players and a sentence on what the move means. Read-only.",
    ),
    (
        "Bankroll",
        "Cash, GPP and betting ledgers with starting and ending bankroll. Betting is typed by hand; Cash "
        "and GPP rows are added by dfs week close. STAKES, to the right of the ledgers, is rebuilt by "
        "dfs bankroll stakes: your ROI by format and this week's plan from your own rules.",
    ),
    (
        "Season",
        "The year at a glance: one row per week, year-to-date by bucket and a chart. Carried forward "
        "each week.",
    ),
    (
        "Results",
        "One row per week: cash points and cash line, head-to-head entered and won. You type it; it is "
        "never reset. The cash line you type here is the line lineups are judged on before ownership "
        "publishes.",
    ),
    (
        "Model Check",
        "Every projection scored against what happened, rebuilt by dfs results update. Each block opens with "
        "one bold sentence saying what the numbers show. Muted italic rows have too few players to say "
        "anything yet.",
    ),
    (
        "Contests",
        "Your contests by format with ROI and cash rate, the real cash line of each one from your standings "
        "files, how the fields build their lineups and your head-to-head record. Rebuilt by dfs week "
        "close; nothing is typed.",
    ),
    (
        "SoSComb",
        "Strength of schedule by team and position in one lookup. It feeds each player's opponent rank. "
        "The five tabs behind it are hidden; unhide one from the tab bar if you want the raw numbers.",
    ),
    (
        "PlayerPoolRaw",
        "The hub the other tabs read from, one row per player. Left visible so a broken lookup is easy to "
        "find. Nothing to do here.",
    ),
    (
        "Hidden tabs",
        "The raw feeds the sync fills (projections, DraftKings salaries, odds, games, weather, pace) and the "
        "team-level tables behind them, and Scales, which the colors read. They are hidden on purpose; you "
        "never need to open them.",
    ),
]

_MORE_ROWS: list[tuple[str, str]] = [
    (
        "On your computer",
        "In the dfs folder, the docs folder has the detail: WORKFLOW (the weekly grind with exact commands), "
        "TROUBLESHOOTING (symptom, cause, fix), SHEET_REFERENCE (every column), CALCULATIONS (every formula) "
        "and COMMANDS (every command).",
    ),
]

# The "Iterate on Suggested" box: four lines (`dfs lineups suggest --iterate`, `lineup_iterate.py`).
_ITERATE_ROWS: list[tuple[str, str]] = [
    (
        "Decide",
        "On each build's bar, set Keep (the blank default: stays as it is), Rebuild (searched again around "
        "its locks), Drop (replaced) or Vary N (N alternatives that keep its locks, 2+ players apart).",
    ),
    (
        "Lock and edit",
        "Tick the lock beside a player to keep him in that build. Type another name over a player and it "
        "counts as a lock (green); an illegal name is refused and the build is left as it was, with the "
        "reason under it.",
    ),
    (
        "Rules box",
        "Above the builds: Always use, Never use (cash: Name or gpp: Name for one kind of build only), Max "
        "exposure (Stafford: 4 is at most 4; = 4, >= 2, < 4, more Stafford, any QB: 3; put a ; between "
        "items), Stack rules "
        "(LAR: no bring-back, DET: QB+RB ok, no stacks from GB) Builds wanted (cash 3, gpp 8), Adjust "
        "(your projection: Nacua +2, Kyren -15%, Stafford 24), Ownership (Kyren 40%) and Build rules (min "
        "unique 2, max from one game 5). Adjust and Ownership count in every build, odds and late swap; "
        "Model Check keeps the raw CalPts. A plain run's GPP builds follow the whole box; its cash build "
        "reads only Adjust and Ownership (rerun with --iterate for the rest). A line it cannot read is "
        "reported.",
    ),
    (
        "Rerun",
        "Run dfs lineups suggest --iterate (about 15 seconds, up to two minutes for many new GPP "
        "builds). Kept builds are only rescored. Each run is a "
        "round, listed in History under the builds; dfs lineups suggest --round N brings one back. Copy "
        "builds to Lineups works on any round.",
    ),
]

# (kind, column A, column B): "title", "section" (a dark band) or "row".
_LAYOUT: list[tuple[str, str, str]] = [
    ("title", _TITLE, ""),
    ("section", "HOW TO USE THE MODEL", "Six lines"),
    *(("row", a, b) for a, b in _MODEL_ROWS),
    ("section", "READ THIS FIRST", ""),
    *(("row", a, b) for a, b in _ONE_THING_ROWS),
    ("section", "THE WEEK, STEP BY STEP", "Tab, what to look at, what to do, and the command"),
    *(("row", a, b) for a, b in _WEEK_ROWS),
    ("section", "READING THE NUMBERS", "One plain line each"),
    *(("row", a, b) for a, b in _NUMBER_ROWS),
    ("section", "THE TABS", "What each one is for"),
    *(("row", a, b) for a, b in _TAB_ROWS),
    ("section", "ITERATE ON SUGGESTED", "Four lines"),
    *(("row", a, b) for a, b in _ITERATE_ROWS),
    ("section", "MORE DETAIL", ""),
    *(("row", a, b) for a, b in _MORE_ROWS),
]

INSTRUCTIONS_LAST_ROW = len(_LAYOUT)


def render_instructions_grid() -> dict[int, tuple[str, str]]:
    """Row number -> (column A, column B) for every row this tab generates -- the one shared source of truth
    `build_instructions_tab` (the writer) and `dfs doctor`'s drift check both build on, so the two can never
    disagree about what "correct" looks like."""
    return {number: (a, b) for number, (_kind, a, b) in enumerate(_LAYOUT, start=1)}


def _section_rows() -> list[int]:
    return [number for number, (kind, _a, _b) in enumerate(_LAYOUT, start=1) if kind == "section"]


def build_instructions_tab(client: SheetsClient, tab: str = INSTRUCTIONS_TAB) -> str:
    """Clears the tab's old content, writes every row of `render_instructions_grid` and styles it (section
    bands, wrapped top-aligned text, column widths). Never touches another tab."""
    if not client.tab_exists(tab):
        return f"{tab}: not present -- skipped"

    from dfs.sheet_style import _HEADER_FMT, _TITLE_FMT, WHITE

    grid = render_instructions_grid()
    # Column C too: an older layout kept a link per row there, and a link left beside a row it no longer
    # belongs to (CalPts, Suggested) reads as part of that row. The tab is two columns now.
    client.clear_ranges(tab, [f"A1:C{_CLEAR_TO_ROW}"])
    client.update_range(tab, f"A1:B{len(grid)}", [list(grid[number]) for number in range(1, len(grid) + 1)])
    client.set_column_widths(tab, COLUMN_WIDTHS)
    client.format_range(
        tab,
        f"A1:B{_CLEAR_TO_ROW}",
        {
            "backgroundColor": WHITE,
            "textFormat": {"bold": False, "fontSize": 10},
            "wrapStrategy": "WRAP",
            "verticalAlignment": "TOP",
        },
    )
    client.format_range(tab, "A1", {**_TITLE_FMT, "wrapStrategy": "OVERFLOW_CELL"})
    for number in _section_rows():
        client.format_range(tab, f"A{number}:B{number}", _HEADER_FMT)
    for number, (kind, label, text) in enumerate(_LAYOUT, start=1):
        if kind == "row":
            client.format_range(tab, f"A{number}", {"textFormat": {"bold": True, "fontSize": 10}})
        lines = max(-(-len(text) // _CHARS_PER_LINE), -(-len(label) // 30), 1)
        client.set_row_heights(
            tab, start_row=number, end_row=number, pixel_size=lines * _LINE_PX + _ROW_PAD_PX
        )
    return f"{tab}: {len(grid)} row(s) written"
