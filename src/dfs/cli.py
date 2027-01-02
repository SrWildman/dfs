"""dfs -- personal DFS data companion CLI.

Replaces run_all.py / run_update.py / upload.py. Those discarded their own
success/failure result (main()'s return value was never used to set the
process exit code, so `python3 run_all.py` always exited 0 even when every
scraper failed) -- every subcommand here returns a real exit code via
typer.Exit.
"""

from __future__ import annotations

import dataclasses
import json as _json
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import NoReturn

import pandas as pd
import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from dfs import (
    build_exact,
    cash_postmortem,
    closed_week,
    edge_finder_tab,
    late_swap_store,
    lineup_iterate,
    nfl_calendar,
    odds_credits,
    paths,
    perf,
    pool_store,
    sheet_edge_finder,
    slate,
    small_slate,
    store,
    suggest_state,
)
from dfs.apps_script import script_warnings
from dfs.bankroll import (
    entries_for_week,
    ledger_bucket,
    parse_contest_history,
    sync_bucket,
)
from dfs.config import Config, ConfigError, ResultsConfig, load_config
from dfs.doctor import failures as doctor_failures
from dfs.doctor import run_doctor
from dfs.gpp_fill import MAX_PER_QB
from dfs.kickoff import KICKOFF_TIMEZONE, games_state
from dfs.late_swap import lineup_slot_status
from dfs.late_swap_position import lineup_position, paid_standing, paid_text, position_text
from dfs.late_swap_report import format_suggestions
from dfs.late_swap_search import (
    METRICS,
    lineup_state,
    projection_note,
    relaxed_rules,
    suggest,
    swap_pool,
)
from dfs.late_swap_sim import OVERSAMPLE, attach_probabilities
from dfs.launcher import (
    MENU_SECTIONS,
    MORE_LABELS,
    MORE_TOPICS,
    LauncherState,
    answer_to_args,
    command_path,
    header_lines,
    menu_sections,
    missing_required,
    suggest_actions,
    suggested_commands,
)
from dfs.line_movement import LineMovementError, diff_odds
from dfs.lineup_iterate import ITERATE_TIME_LIMIT
from dfs.lineup_suggest import (
    DEFAULT_CASH_BUILDS,
    DEFAULT_RANK,
    RANKS,
    TIME_LIMIT_SECONDS,
    phase_lines,
    suggest_builds,
    with_shown_cash,
)
from dfs.lineups import (
    build_salary_lookup,
    export_csv,
    kickoffs_by_id,
    parse_entries,
    reorder_flex,
    split_blank_entries,
    validate_entry,
)
from dfs.live_diff import diff_edge_flags, diff_queue_changes
from dfs.log import get_logger, setup_logging
from dfs.models import ROSTER_SLOTS
from dfs.ownership import append_ownership, parse_ownership_export
from dfs.pool import clear_all, find_matches, read_players, set_pool
from dfs.prompt_missing import PromptingGroup, ask
from dfs.results_autofill import compute_week_results, write_results_updates
from dfs.season import LAST_VALUE_COLUMN as LAST_SEASON_VALUE_COLUMN
from dfs.season import (
    OTHER_NET_COLUMN,
    carry_season,
    ensure_slate_row,
    extract_season_value_columns,
    has_other_columns,
    has_slate_rows,
    read_season_row,
    read_week_close,
    season_row_changes,
    write_week_close,
)
from dfs.sheet_audit import SKIPPED_TABS, fit_workbook_widths, run_audit
from dfs.sheet_bankroll_other import has_other_ledger
from dfs.sheet_bankroll_view import (
    BETTING_LEDGER_HEADER,
    BLOCK_ROWS,
    HEADER_ROW,
    build_betting_ledger,
)
from dfs.sheet_bankroll_view import (
    FIRST_ROW as BETTING_FIRST_ROW,
)
from dfs.sheet_bankroll_view import (
    LAST_ROW as BETTING_LAST_ROW,
)
from dfs.sheet_columns import LINEUPS_COLUMN_ORDER, PLAYER_POOL_COLUMN_ORDER, PLAYER_POOL_RAW_COLUMN_ORDER
from dfs.sheet_empty_guards import repair_unguarded
from dfs.sheet_filters import add_all_filter_views, add_basic_filters
from dfs.sheet_formula_ranges import repair_formula_ranges
from dfs.sheet_instructions import build_instructions_tab
from dfs.sheet_lineup_keys import write_lineup_keys
from dfs.sheet_lineup_metrics import write_lineup_metrics
from dfs.sheet_lineup_sim import (
    LineupSimReport,
    apply_label_notes,
    format_sim_columns,
    lineup_types,
    resolve_goal,
    write_labels,
    write_lineup_sim,
)
from dfs.sheet_lineup_tints import apply_lineup_tints
from dfs.sheet_links import (
    BUILD_LINKED_EDGE_COLUMNS,
    PLAYER_POOL_RAW_BLOCK,
    PLAYER_POOL_RAW_TAB,
    link_edge_columns,
    write_edge_row_links,
)
from dfs.sheet_names import build_name_alias_tab
from dfs.sheet_pool_control import add_typed_player_to_pool, ensure_pool_control_row, retire_added_list
from dfs.sheet_pool_formulas import write_pool_formulas
from dfs.sheet_pool_usage import write_pool_usage_columns
from dfs.sheet_proof import write_proof_row
from dfs.sheet_protection import protect_workbook
from dfs.sheet_reorder import migrate_tab_to_designed_order, rename_header_column
from dfs.sheet_season_view import SeasonSlateRowError, add_season_chart, build_season_tab
from dfs.sheet_style import (
    EDGE_ROWS,
    POOL_RAW_ROWS,
    apply_tab_chrome,
    apply_tab_notes,
    hidden_source_tabs,
    polish_bankroll,
    polish_builder_tab,
    polish_edge,
    polish_guardrails,
    polish_lineups_identity_cells,
    polish_lineups_totals_rows,
    style_results,
    style_tier23_tabs,
    style_view_tabs,
)
from dfs.sheet_suggested import (
    build_lines,
    build_summary,
    ensure_suggested_tab,
    read_my_frame,
    setup_controls,
    write_suggested,
)
from dfs.sheet_suggested import read_state as read_suggested_state
from dfs.sheet_typo_guard import add_lineups_typo_guard
from dfs.sheet_views import (
    build_board,
    build_exposure,
    build_movement,
    build_slate_grid,
    size_slate_shape,
    write_board_portfolio,
    write_queue_section,
)
from dfs.sheets import SHEETS_FAILURES, ClosedWeekError, SheetsClient, SheetsError, column_letter
from dfs.sim.dups import DEFAULT_DOUBLE_UP_ENTRIES, DEFAULT_GPP_ENTRIES
from dfs.sources import SOURCES
from dfs.sources.base import SyncContext
from dfs.step_timer import StepTimer
from dfs.sync import run_sync
from dfs.week import (
    BANKROLL_CARRYOVER_CELLS,
    RESULTS_TEAM_COLOUR_RANGE,
    extract_results_value_columns,
    parse_sheet_id_from_url,
    parse_week_from_title,
    resolve_week_title,
    rewrite_sheet_id,
    team_colour_headers_to_write,
)
from dfs.weekly_reset import (
    LINEUPS_NAME_BLOCKS,
    LINEUPS_TOTALS_ROWS,
    PLAYER_POOL_HEADER_ROW,
    PLAYER_POOL_NAME_BLOCKS,
    clear_previous_week,
    clear_synced_tabs,
)

# Rough NFL game length -- past this many hours since the LAST game of the
# week kicked off, `dfs`'s launcher assumes the slate is done and suggests
# closing the week rather than a mid-game action. A heuristic, not a real
# schedule lookup (no source here carries game-end times).
GAMES_FINISHED_AFTER_HOURS = 3.5

# `dfs sync --live` re-syncs only what actually moves within a game day:
# odds (line movement), DK's own Status (late inactives), TFFB's projections
# (they are revised through the week, and ownership only appears late; ~7 s,
# needs `dfs auth tffb`), and weather (forecast firming up as kickoff nears)
# -- then recomputes `edge` off them. Order matters: `edge` reads the
# projections just saved, so it stays last. If the TFFB login has expired
# that one source reports "failed" (it never overwrites what is saved) and
# the rest of the run carries on with the previous projections.
# Injuries and depth charts (nflverse, updated daily) are re-pulled too: they feed the injury
# beneficiaries and Edge tokens. `nflverse_games` (stadium/roof/schedule -- static for the week) and
# the slower once-a-week sources are deliberately left out.
# Safe after kickoff: `run_sync`'s guard (`sync_guard`) freezes every started player at his last values,
# keeps rows a feed dropped, refuses to blank a column wholesale, and keeps DraftKings' main slate once DK
# moves on to a later slate (Week 7's 3:18 pm sync lost every Status that way).
LIVE_SYNC_SOURCES = [
    "nfl_odds",
    "draftkings",
    "projections",
    # Dec batch, item 7: the other projections the CalPts blend reads (seconds each; FantasyPros about 40 s
    # for its crawl delay), so a Sunday CalPts moves with them. Guarded like the rest (`sync_guard.POLICIES`).
    "sleeper",
    "espn",
    "weather",
    "nflverse_injuries",
    "nflverse_depth",
    "fantasypros",  # fetched from the start on its own lane; last, so nothing waits behind it
    "edge",
]

FIXED_LINES_HELP = (
    "Score against the old FIXED lines (your season-median typed Cash Line, and [sim] gpp_target) instead of "
    "lines that move with the slate (the field's average score plus a margin, [sim.lines]). Kept for one "
    "season so the old and new numbers can be compared."
)


app = typer.Typer(
    name="dfs",
    help="Sync DFS data into Google Sheets, export DK lineups, track results and bankroll.",
    cls=PromptingGroup,
)
# One-time sheet construction -- the stuff you run once per template/sheet
# copy, not during a normal week. See `setup_sheet` below for the composite
# that runs all of it in the right order.
setup_app = typer.Typer(
    help="One-time sheet construction: build, style and link a sheet from scratch.", cls=PromptingGroup
)
auth_app = typer.Typer(help="Log in to sites that require an authenticated session.", cls=PromptingGroup)
bankroll_app = typer.Typer(help="Reconcile contest history into your bankroll tab.", cls=PromptingGroup)
lineups_app = typer.Typer(
    help="Manage lineups: check late swaps, clear last week's picks.", cls=PromptingGroup
)
odds_app = typer.Typer(help="Check how betting lines have moved since your last sync.", cls=PromptingGroup)
week_app = typer.Typer(help="Start a new week's sheet, or close out the one you're on.", cls=PromptingGroup)
pool_app = typer.Typer(
    help="Add or remove players from your pool without opening the sheet.", cls=PromptingGroup
)
entries_app = typer.Typer(
    help="Fill DraftKings' entries file from your lineups (you choose each entry's lineup).",
    cls=PromptingGroup,
)
ownership_app = typer.Typer(help="Log actual DK contest ownership (Phase 6, Part 7.8).", cls=PromptingGroup)
results_app = typer.Typer(
    help="Score every projection against what actually happened (Model Check).", cls=PromptingGroup
)
app.add_typer(setup_app, name="setup")
app.add_typer(auth_app, name="auth")
app.add_typer(bankroll_app, name="bankroll")
app.add_typer(lineups_app, name="lineups")
app.add_typer(odds_app, name="odds")
app.add_typer(week_app, name="week")
app.add_typer(results_app, name="results")
app.add_typer(pool_app, name="pool")
app.add_typer(ownership_app, name="ownership")
app.add_typer(entries_app, name="entries")
# `hidden=False` overrides the groups' own `hidden=True` (set in model/ and research/, which this layer
# does not edit): both are visible now, listed in the launcher and docs/COMMANDS.md.
app.add_typer(__import__("dfs.model.cli", fromlist=["model_app"]).model_app, name="model", hidden=False)
app.add_typer(__import__("dfs.sim.cli", fromlist=["sim_app"]).sim_app, name="sim")
# Hidden while unfinished (docs/CONTESTS.md): not in COMMANDS.md or the launcher until `week close` runs it.
app.add_typer(__import__("dfs.contests.cli", fromlist=["contests_app"]).contests_app, name="contests")
app.add_typer(__import__("dfs.season_long.cli", fromlist=["season_app"]).season_app, name="season")
app.add_typer(__import__("dfs.news_cli", fromlist=["news_app"]).news_app, name="news")
app.add_typer(
    __import__("dfs.research.cli", fromlist=["research_app"]).research_app, name="research", hidden=False
)

console = Console()


def _fail_line(tag: str, detail: str) -> str:
    """A `FAIL [tag] detail` line. Rich reads `[...]` as markup, so an unescaped `[tag]` is
    swallowed (the tag vanished from every doctor/audit-style failure until this existed);
    `detail` is escaped too, since it can quote a formula or a range."""
    return f"[red]FAIL[/red] {escape(f'[{tag}]')} {escape(str(detail))}"


log = get_logger("cli")


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show debug logging."),
    json_output: bool = typer.Option(
        False, "--json", help="Emit line-delimited JSON logs instead of console output."
    ),
    profile: bool = typer.Option(
        False,
        "--profile",
        help="Print wall-clock, API request count and the slowest phases when the command exits "
        "(same as DFS_PROFILE=1).",
    ),
) -> None:
    setup_logging(verbose=verbose, json_output=json_output)
    if profile or perf.profile_requested():
        perf.enable_report_at_exit(" ".join(sys.argv[1:]))
    if ctx.invoked_subcommand is None:
        run_launcher()


def gather_state() -> LauncherState:
    """The impure half of the launcher (see launcher.py's docstring):
    collects observed facts and nothing else -- no judgment about what
    they mean lives here, that's `suggest_actions`'s job. Degrades field
    by field rather than raising, so a half-working sheet (reachable but
    slow, or missing the `edge` tab mapping) still renders a header instead
    of a traceback (Task 2.6).

    Performance (Task 2.5): everything before the first Sheets call is
    local and instant (config, manifest, EdgeRaw's already-synced GameStart
    column). Reaching the sheet costs exactly two round trips regardless of
    state -- `describe()` (opens/caches the spreadsheet) and one
    `batch_read_ranges` call covering both the pool tick column and every
    lineup block's name cell -- never one read per fact.
    """
    state = LauncherState()
    try:
        cfg = load_config()
    except ConfigError as e:
        state.config_exists = False
        state.config_error = str(e)
        return state

    state.week = SyncContext.current().week

    manifest = store.read_manifest()
    state.synced_sources = sum(1 for v in manifest.values() if not v.get("error") and not v.get("pending"))
    timestamps = [v["synced_at"] for v in manifest.values() if v.get("synced_at")]
    if timestamps:
        latest = max(datetime.fromisoformat(t) for t in timestamps)
        state.freshest_sync_age_hours = (datetime.now(UTC) - latest).total_seconds() / 3600

    try:
        edge_df = store.load_current("edge")
    except FileNotFoundError:
        edge_df = None
    if edge_df is not None and "GameStart" in edge_df.columns:
        # GameStart is Eastern wall-clock time labelled "Z": `games_state` localises it (kickoff.py).
        state.game_started, state.games_finished = games_state(
            edge_df["GameStart"], datetime.now(UTC), GAMES_FINISHED_AFTER_HOURS
        )

    try:
        client = SheetsClient(cfg.google_sheets)
        state.sheet_title, _url = client.describe()
    except SheetsError as e:
        state.sheet_error = str(e)
        state.pool_error = state.lineups_error = str(e)
        return state

    state.lineups_total = len(LINEUPS_NAME_BLOCKS)
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab:
        state.pool_error = "no 'edge' tab mapped in config.toml"
        return state

    try:
        lineups_last_row = LINEUPS_NAME_BLOCKS[-1][1]
        pool_values, lineups_values = client.batch_read_ranges(
            [(edge_tab, f"A2:A{EDGE_ROWS}"), (cfg.lineups.builder_tab, f"A2:A{lineups_last_row}")]
        )
    except SheetsError as e:
        state.pool_error = str(e)
        state.lineups_error = str(e)
        return state

    # Pool is a blank/Cash/GPP dropdown now, not a TRUE/FALSE
    # checkbox (Fix 2.11) -- any non-blank value counts as pooled.
    state.pool_count = sum(1 for row in pool_values if row and row[0].strip())

    filled = 0
    for start, _end in LINEUPS_NAME_BLOCKS:
        idx = start - 2  # lineups_values starts at row 2
        cell = lineups_values[idx][0] if 0 <= idx < len(lineups_values) and lineups_values[idx] else ""
        if cell.strip():
            filled += 1
    state.lineups_filled = filled

    return state


def _run_dfs_command(args: list[str]) -> None:
    """Reinvoke `dfs <args>` as a fresh process for a choice made in the launcher's menu, rather than calling
    the target's typer-decorated function directly in-process -- that function's own parameter defaults
    are `typer.Option(...)` sentinel objects, only ever resolved to real
    values by Click's own parsing, so calling it in-process without going
    through that would pass those sentinels straight through instead of
    e.g. `False`/`None`. Reinvoking `dfs` on PATH (the same console script
    this launcher is itself running from) is simple and correctly inherits
    the terminal for confirmation prompts and rich tables; falls back to
    `python -m dfs.cli` if `dfs` isn't on PATH for some reason (e.g. run via
    `python -m` directly)."""
    dfs_path = shutil.which("dfs")
    argv = [dfs_path, *args] if dfs_path else [sys.executable, "-m", "dfs.cli", *args]
    subprocess.run(argv)


def _prompt_for_missing(command: str) -> list[str] | None:
    """Ask for every required argument/option of `command` that the menu did not supply, and return them as
    argv (`--csv /path`, a URL, player names). None = Sam backed out (blank answer) so nothing runs. The
    questions come from the command's own required parameters (`launcher.missing_required`), so a
    command that gains a required option is asked about it with no change here."""
    from dfs.commands_doc import all_commands

    click_command = all_commands().get(command_path(command))
    extra: list[str] = []
    for param in missing_required(command, click_command.params if click_command else []):
        answer = ask(param)
        if answer is None:
            return None
        extra += answer_to_args(param, answer)
    return extra


def _more_commands() -> list[tuple[str, str, str]]:
    """(section title, label, command) for every visible command NOT already on the main menu, in the order
    of docs/COMMANDS.md's sections (so a new command shows up here once it has a section and a label)."""
    from dfs.commands_doc import SECTIONS, all_commands

    on_menu = {command_path(i.command) for _t, items in MENU_SECTIONS for i in items if i.command}
    commands = all_commands()
    return [
        (title, MORE_LABELS.get(name, name), name)
        for title, _blurb, names in SECTIONS
        for name in names
        if name not in on_menu and name in commands
    ]


def _topic_commands(sections: tuple[str, ...]) -> list[tuple[str, str]]:
    """(label, command) for the More-screen commands in the given `SECTIONS` titles."""
    return [(label, command) for title, label, command in _more_commands() if title in sections]


def _print_command_line(number: int, label: str, command: str) -> None:
    """One numbered line; the command drops to its own line when the pair would not fit the terminal."""
    if 6 + max(52, len(label)) + 1 + len(command) <= console.width:
        console.print(f"  {number:>2}  {label:<52} [dim]{command}[/dim]")
    else:
        console.print(f"  {number:>2}  {label}")
        console.print(f"        [dim]{command}[/dim]")


def _run_menu_choice(label: str, command: str | None) -> None:
    """Prompt for whatever `command` needs, then run it."""
    if command is None:
        console.print(f"[dim]{label} -- there's nothing to run; open the sheet.[/dim]")
        return
    try:
        extra = _prompt_for_missing(command)
    except (typer.Abort, KeyboardInterrupt):
        console.print("\n[dim]Cancelled.[/dim]")
        return
    if extra is None:
        console.print("[dim]Cancelled -- nothing ran.[/dim]")
        return
    args = [*shlex.split(command)[1:], *extra]
    console.print(f"[dim]$ dfs {shlex.join(args)}[/dim]")
    _run_dfs_command(args)


def run_launcher() -> None:
    """`dfs` with no subcommand: a compact "where am I" header, then the whole standard week as a numbered
    menu (always the same list, so nothing has to be remembered), with the step that fits right now marked.
    Pick a number and it asks for anything the command needs -- a link, a file, a player -- instead of
    erroring. Shows the real `dfs ...` command next to each choice, and the typed commands all still work:
    the point is to make itself unnecessary over time, not to become a menu Sam has to remember."""
    state = gather_state()

    for line in header_lines(state):
        console.print(line)
    next_step = next(iter(suggest_actions(state)), None)
    if next_step is not None:
        command = f"  [dim]{next_step.command}[/dim]" if next_step.command else "  [dim](in the sheet)[/dim]"
        console.print(f"[bold]Next:[/bold] {next_step.label}{command}")
    console.print()

    suggested = suggested_commands(state)
    menu: list[tuple[str, str | None]] = []
    for title, items in menu_sections(state):
        console.print(f"[bold]{title}[/bold]")
        for item in items:
            menu.append((item.label, item.command))
            hint = f"[dim]{item.command}[/dim]" if item.command else "[dim](in the sheet)[/dim]"
            mark = "[green]>[/green]" if item.command in suggested else " "
            console.print(f" {mark}{len(menu):>2}  {item.label:<44} {hint}")
        console.print()
    console.print("[bold]More, by topic[/bold]  [dim](type the letter)[/dim]")
    for key, title, blurb, _sections in MORE_TOPICS:
        console.print(f"    {key}  {title:<30} [dim]{blurb}[/dim]")
    console.print("    q  Quit")
    console.print()
    console.print(
        "[dim]> = suggested right now. Typing a full command (`dfs sync --live`) still works.[/dim]"
    )
    console.print()

    choice = typer.prompt("Choice", default="q", show_default=False).strip().lower()
    if choice in ("", "q"):
        return
    topics = {key: (title, sections) for key, title, _blurb, sections in MORE_TOPICS}
    if choice in topics:
        title, sections = topics[choice]
        entries = _topic_commands(sections)
        console.print(f"\n[bold]{title}[/bold]")
        for i, (label, command) in enumerate(entries, start=1):
            _print_command_line(i, label, command)
        console.print()
        choice = typer.prompt("Choice (Enter to go back)", default="", show_default=False).strip().lower()
        if not choice:
            return
        menu = entries
    try:
        label, command = menu[int(choice) - 1]
    except (ValueError, IndexError):
        console.print(f"[yellow]Not a valid choice: {choice!r}[/yellow]")
        return
    _run_menu_choice(label, command)


@app.command()
def status(
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Show whether config is set up and how fresh each data source is."""
    cfg = _load_config_or_exit()

    console.print(f"[green]OK[/green] config.toml loaded ({paths.CONFIG_FILE})")
    if not slate.is_main():
        console.print(
            f"[bold]Slate: {slate.label()}[/bold] (its own sheet and data/slates/{slate.current()}/)"
        )

    creds = paths.credentials_path(cfg.google_sheets.credentials_file)
    if creds.exists():
        console.print(f"[green]OK[/green] credentials file found ({creds.name})")
    else:
        console.print(f"[yellow]missing[/yellow] credentials file not found: {creds}")

    try:
        title, url = SheetsClient(cfg.google_sheets).describe()
        console.print(f"[green]OK[/green] connected sheet: [bold]{title}[/bold]\n         {url}")
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    manifest_file = store.manifest_file()
    if not manifest_file.exists():
        console.print("[yellow]no data yet[/yellow] -- run `dfs sync` to pull sources")
        return

    manifest = _json.loads(manifest_file.read_text())
    table = Table(title="Data sources")
    table.add_column("source")
    table.add_column("tab")
    table.add_column("last synced")
    table.add_column("rows")
    table.add_column("status")
    shown = dict(cfg.google_sheets.tab_mappings)
    shown.update({name: "(no tab)" for name, src in SOURCES.items() if not src.uploads_to_sheet})
    for source, tab in shown.items():
        entry = manifest.get(source)
        if entry is None:
            table.add_row(source, tab, "-", "-", "[yellow]never synced[/yellow]")
        elif entry.get("error"):
            table.add_row(
                source, tab, entry.get("synced_at", "-"), "-", f"[red]failed: {entry['error']}[/red]"
            )
        elif entry.get("pending"):
            table.add_row(
                source,
                tab,
                entry.get("synced_at", "-"),
                "-",
                f"[yellow]pending: {escape(entry['pending'])}[/yellow]",
            )
        else:
            table.add_row(
                source, tab, entry.get("synced_at", "-"), str(entry.get("rows", "-")), "[green]ok[/green]"
            )
    console.print(table)


def _load_config_or_exit() -> Config:
    try:
        return load_config()
    except ConfigError as e:
        console.print(f"[red]Config error:[/red] {e}")
        raise typer.Exit(code=1) from e


@setup_app.command("inspect")
def sheets_inspect() -> None:
    """List every tab in the connected sheet, with dimensions and header row."""
    cfg = _load_config_or_exit()
    client = SheetsClient(cfg.google_sheets)
    try:
        title, url = client.describe()
        console.print(f"Connected sheet: [bold]{title}[/bold]\n{url}\n")
        tabs = client.list_tabs()
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    known_tabs = set(cfg.google_sheets.tab_mappings.values())
    table = Table(title=f"Tabs in {title!r}")
    table.add_column("tab")
    table.add_column("size")
    table.add_column("mapped?")
    table.add_column("header row")
    for tab in tabs:
        mapped = "[green]yes[/green]" if tab.title in known_tabs else "[dim]no[/dim]"
        header = ", ".join(tab.header) if tab.header else "[dim](empty)[/dim]"
        table.add_row(tab.title, f"{tab.rows}x{tab.cols}", mapped, header)
    console.print(table)


@setup_app.command(
    "repair-formula-ranges",
    short_help="Rewrite gaps in the hand-built per-row formula ranges that `dfs doctor` checks.",
)
def sheets_repair_formula_ranges(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Repair a different sheet instead of config.toml's -- e.g. the canonical weekly template.",
    ),
) -> None:
    """Round 5 follow-up item 2 (2026-09-29): `dfs doctor` now requires a formula on every
    row of Results' `Cash Results`/`H2H %`, Season's total/cumulative columns, and every
    DkSalClean/PlayerPoolRaw column (rows 2 to `PLAYER_POOL_RAW_BLOCK`'s last), and -- on
    Results/Season/DkSalClean -- that row N reads row N. This rewrites each gap from the
    nearest healthy row and clears formulas left below the documented last row on
    DkSalClean/PlayerPoolRaw. Only flagged cells are written; healthy ones are never
    touched. Template first, then the live sheet; run `dfs doctor` afterwards."""
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Repairing formula ranges in: [bold]{title}[/bold]\n{url}\n")
        headers = {t.title: t.header for t in client.list_tabs()}
        report = repair_formula_ranges(client, cfg, headers)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    if not report:
        console.print("[green]OK[/green] nothing to repair")
    for line in report:
        console.print(f"[green]OK[/green] {line}")


def _refuse_closed_week(cfg: Config, sheet_id: str | None) -> None:
    """Stop before a write to last week's sheet (`previous_sheet_id`): a closed week is read only."""
    if sheet_id and sheet_id == cfg.google_sheets.previous_sheet_id:
        console.print("[red]That is last week's sheet (previous_sheet_id): a closed week is read only.[/red]")
        raise typer.Exit(code=1)


@setup_app.command(
    "results-layout",
    short_help="Put Results' week labels and per-row formulas back (dry run unless --write).",
)
def sheets_results_layout(
    sheet_id: str = typer.Option(
        None, "--sheet-id", help="Repair a different sheet instead of config.toml's -- the template first."
    ),
    write: bool = typer.Option(False, "--write", help="Write it. Without this, only say what would change."),
) -> None:
    """Results finds every row by its week label in column A (`dfs week new`/`week carry`, `dfs results
    update`, the close). When column A is blank where weeks 1-18 go (the template, Dec 2), this writes the
    labels; any row missing its `Cash Results` / `H2H %` formula gets it from a healthy row
    (`repair-formula-ranges`, Results only), and a `Cash Results` that says TRUE on a week with no Cash Line
    is rewritten to stay blank. A `Cash Results` cell cleared by hand on a week with no Cash Line stays
    empty. Any other label problem (a week twice, out of order) is
    reported and left for Sam. Reads back after a write; a second run writes nothing. Template first, then a
    new copy; `dfs doctor` after (`week-labels`)."""
    from dfs.sheet_week_carry import cash_results_read_back, repair_results_layout, results_layout_plan

    cfg = _load_config_or_exit()
    _refuse_closed_week(cfg, sheet_id)
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Results layout on: [bold]{escape(title)}[/bold]\n{url}\n")

        def read_back() -> None:
            lines = cash_results_read_back(client, cfg)
            if lines:
                console.print("Cash Results as the sheet shows it now:")
            for line in lines:
                console.print(escape(line), highlight=False)

        labels, gaps, problems = results_layout_plan(client, cfg)
        for line in problems:
            console.print(f"[yellow]--[/yellow] {escape(line)} (not changed)")
        if not labels and not gaps:
            console.print("[green]OK[/green] nothing to write")
            read_back()
            return
        if labels:
            console.print(
                f"Week labels 1-{len(labels)} into {cfg.results.tab}!A{labels[0][0]}:A{labels[-1][0]}"
            )
        for gap in gaps:
            console.print(f"Formula gap: {escape(gap)}")
        if not write:
            console.print("\n[yellow]Dry run: nothing written.[/yellow] Add --write to write it.")
            return
        for line in repair_results_layout(client, cfg):
            colour = "red" if "NOT clean" in line else "green"
            console.print(f"[{colour}]{'!!' if colour == 'red' else 'OK'}[/{colour}] {escape(line)}")
        read_back()
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e


@setup_app.command(
    "pool-blocks",
    short_help="Player Pool: no pooled player cut, warnings where they belong (dry run unless --write).",
)
def sheets_pool_blocks(
    sheet_id: str = typer.Option(
        None, "--sheet-id", help="Repair a different sheet instead of config.toml's -- the template first."
    ),
    write: bool = typer.Option(False, "--write", help="Write it. Without this, only say what would change."),
) -> None:
    """Puts Player Pool's position blocks right on an existing sheet (`sheet_pool_blocks`): rows a block grew
    into (DST, 90-109 from Dec 6) get the block's per-row formulas and label from its last filled row; every
    block's Name, Overflow and Pool formulas are rewritten (a full block drops its Cash/GPP separator
    rather than cut a player; the Overflow warning uses the same cap); Overflow cells left at old rows are
    cleared. A row that is not blank is never overwritten. Prints each block's rows against the players
    EdgeRaw has pooled at that position, and reads back after a write. Template first, then the live sheet,
    then `dfs setup polish` and `dfs setup build-views` on each (formats and Board's ranges over the new rows)
    and `dfs doctor` (`pool-blocks`)."""
    from dfs.sheet_pool_blocks import apply_pool_blocks, describe, plan_pool_blocks

    cfg = _load_config_or_exit()
    _refuse_closed_week(cfg, sheet_id)
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab:
        console.print("[red]No tab mapped for 'edge' in config.toml.[/red]")
        raise typer.Exit(code=1)
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    tab = cfg.lineups.player_pool_tab
    try:
        title, url = client.describe()
        console.print(f"Player Pool blocks on: [bold]{escape(title)}[/bold]\n{url}\n")
        plan = plan_pool_blocks(client, tab=tab, edge_tab=edge_tab)
        for line in describe(plan):
            console.print(escape(line), highlight=False)
        if plan.empty:
            return
        if not write:
            console.print("\n[yellow]Dry run: nothing written.[/yellow] Add --write to write it.")
            return
        console.print()
        for line in apply_pool_blocks(
            client, tab=tab, edge_tab=edge_tab, lineups_tab=cfg.lineups.builder_tab
        ):
            bad = "NOT clean" in line or line.startswith("Stopped")
            mark = "[red]!![/red]" if bad else "[green]OK[/green]"
            console.print(f"{mark} {escape(line)}", highlight=False)
        flag = f" --sheet-id {sheet_id}" if sheet_id else ""
        console.print(
            f"\nNext, on this sheet: `dfs setup polish{flag}`, `dfs setup build-views{flag}`, `dfs doctor`."
        )
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e


def _issues_small_slate_games(cfg: Config) -> int | None:
    """The game count under which Lineups' Issues leaves out DST/QB and RB/GAME (`[small_slate] max_games`),
    or None when `[small_slate] hard_rules` keeps both rules on every slate."""
    return None if cfg.small_slate.hard_rules else cfg.small_slate.max_games


@setup_app.command(
    "lineup-chalk",
    short_help="Add the missing-chalk warning to Lineups' Issues column (re-runnable).",
)
def sheets_lineup_chalk(
    sheet_id: str = typer.Option(
        None, "--sheet-id", help="Apply to a different sheet instead of config.toml's -- the template first."
    ),
) -> None:
    """Rewrites Lineups' Issues formulas and chips (the same step `dfs setup polish` runs) so a complete
    lineup that holds none of the heavily owned players (projected 16%+ owned, about 20% expected in a
    double-up; 25%+ for a lineup marked GPP) shows "Chalk: Name N% +k" on its Total row. Nothing else on
    the tab changes. On a small slate (`[small_slate] max_games` games or fewer, counted from EdgeRaw) the
    Total row leaves out DST/QB and RB/GAME, since both rules are off there. Template first, then the live
    sheet; run `dfs doctor` after."""
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Adding the chalk warning to: [bold]{title}[/bold]\n{url}\n")
        first = LINEUPS_NAME_BLOCKS[0][0] - 1
        line = polish_guardrails(
            client,
            cfg.lineups.builder_tab,
            header_row=first,
            name_blocks=LINEUPS_NAME_BLOCKS,
            header_repeats_at=[start - 1 for start, _ in LINEUPS_NAME_BLOCKS[1:]],
            edge_tab=cfg.google_sheets.tab_mappings["edge"],
            small_slate_max_games=_issues_small_slate_games(cfg),
        )
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    console.print(f"[green]OK[/green] {escape(line)}")


@setup_app.command(
    "other-sports",
    short_help="Bankroll's Other Sports ledger + Season's Other columns: Cash/GPP NFL only, same bankroll.",
)
def sheets_other_sports(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Apply to a different sheet instead of config.toml's -- e.g. the canonical weekly template.",
    ),
    history: bool = typer.Option(
        False,
        "--history",
        help="Also split the Season rows already written (non-NFL money out of GPP into Other, from the kept "
        "DK history export) and re-read last week's row from its own Bankroll. The live week only, never the "
        "template.",
    ),
    csv: Path = typer.Option(
        None, "--csv", help="The DK contest-history export for --history (default: the newest kept one)."
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print what would change; write nothing."),
) -> None:
    """Plan D item 2 (Sam, 2026-11-03: "own category, but it's the same total bankroll"). Bankroll: an "Other
    Sports Entry" ledger under GPP and a Weekly Other line on row 11, folded into Weekly Cost / Weekly Net
    so Ending Bankroll still counts every dollar; GPP's summary sums narrowed to GPP's own rows. Season:
    Other Net / Other Risked in R/S (a real column insert at S moves the hidden chart block to T:X), Total
    Net and Cum. Total count them, and an "Other sports" YTD row under Total. From then on `week close`
    files MLB, NHL, UFC, CFB ... entries in the Other ledger. Nothing moves; it stops, writing nothing, if
    a target cell is not blank. Template first, then the live sheet (with --history); run `dfs doctor`
    after."""
    from dfs import paths as dfs_paths
    from dfs.bankroll import other_sports_by_week
    from dfs.season import apply_other_split, plan_other_split, read_season_rows
    from dfs.sheet_bankroll_other import OtherBlockError, build_other_sports_block, has_other_ledger
    from dfs.sheet_season_view import SeasonOtherError, add_other_columns, other_columns_state

    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    other, gpp = cfg.bankroll.other_table(), cfg.bankroll.gpp
    if other is None or gpp is None:
        console.print(
            "[red]config.toml has no [bankroll.gpp] -- nothing to put the Other ledger under.[/red]"
        )
        raise typer.Exit(code=1)
    try:
        title, url = client.describe()
        console.print(f"Other sports on: [bold]{title}[/bold]\n{url}\n")
        if history and "template" in title.lower():
            console.print("[red]--history is for the live week, never the template.[/red]")
            raise typer.Exit(code=1)
        header = client.read_range(cfg.season.tab, f"A{cfg.season.header_row}:Z{cfg.season.header_row}")
        season_state = other_columns_state(header[0] if header else [])
        ledger_there = has_other_ledger(client, cfg.bankroll.tab, other)
        console.print(
            f"{cfg.bankroll.tab}: Other Sports ledger rows {other.header_row}-{other.last_row} "
            f"({'already there' if ledger_there else 'to build'}); Weekly Other line on row 11; B7/B9 count "
            f"it; GPP's sums read rows {gpp.first_row}-{gpp.last_row}"
        )
        console.print(f"{cfg.season.tab}: Other Net / Other Risked at R/S ({season_state})")
        if not dry_run:
            for line in build_other_sports_block(client, cfg.bankroll.tab, other=other, gpp=gpp):
                console.print(f"[green]OK[/green] {escape(line)}")
            for line in add_other_columns(client, cfg.season.tab):
                console.print(f"[green]OK[/green] {escape(line)}")
        if not history:
            return
        source = csv or _newest_kept_history(dfs_paths.DK_HISTORY_DIR)
        if source is None or not source.exists():
            console.print("[red]No DK contest-history export to split the history from (pass --csv).[/red]")
            raise typer.Exit(code=1)
        by_week = other_sports_by_week(
            parse_contest_history(pd.read_csv(source)), nfl_calendar.current_season()
        )
        # R is blank on a tab from before the upgrade too, so the plan reads the same either way.
        plan = plan_other_split(read_season_rows(client, cfg.season), by_week)
        console.print(f"\nSeason history from {source.name}:")
        for item in plan:
            console.print(
                f"  Week {item.week}: GPP net {item.gpp_net[0]:+.2f} -> {item.gpp_net[1]:+.2f}, risked "
                f"{item.gpp_risked[0]:.2f} -> {item.gpp_risked[1]:.2f}; Other {item.other_net:+.2f} on "
                f"{item.other_risked:.2f}"
            )
        if not by_week:
            console.print("  no non-NFL entries this season")
        if dry_run:
            return
        apply_other_split(client, cfg.season, plan)
        console.print(f"[green]OK[/green] {cfg.season.tab}: split {len(plan)} week(s)")
        if cfg.google_sheets.previous_sheet_id and not sheet_id:
            previous = SheetsClient(
                cfg.google_sheets.model_copy(update={"sheet_id": cfg.google_sheets.previous_sheet_id})
            )
            previous_title, _ = previous.describe()
            _refresh_closed_week_row(cfg, previous, client, old_title=previous_title, other_columns=True)
    except (OtherBlockError, SeasonOtherError) as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e


def _other_ledger_rows(cfg: Config, client: SheetsClient) -> tuple[int, int, int] | None:
    """(header, first, last) of the Other Sports ledger when this sheet has it, for `polish_bankroll`."""
    from dfs.sheet_bankroll_other import has_other_ledger

    other = cfg.bankroll.other_table()
    if other is None or not has_other_ledger(client, cfg.bankroll.tab, other):
        return None
    return (other.header_row, other.first_row, other.last_row)


def _newest_kept_history(directory: Path) -> Path | None:
    files = sorted(directory.glob("*.csv"), key=lambda f: f.stat().st_mtime) if directory.exists() else []
    return files[-1] if files else None


@setup_app.command(
    "guard-empty-states",
    short_help="Blank instead of #DIV/0!/#N/A on Results, Bankroll and Season when nothing is entered yet.",
)
def sheets_guard_empty_states(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Apply to a different sheet instead of config.toml's -- e.g. the canonical weekly template.",
    ),
) -> None:
    """Round 5 cleanup item 2 (2026-09-29). Wraps the divisions and averages on Results,
    Bankroll and Season in a guard that returns a blank when its inputs are empty (`=F2/E2`
    becomes `=IF(E2="","",IFERROR(F2/E2,""))`), and rebuilds the Season chart with its
    `#N/A` helper block (S:W) hidden and "plot hidden data" on. Safe to re-run: guarded
    formulas are left alone. Template first, then the live sheet; run `dfs doctor` after."""
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Guarding empty states in: [bold]{title}[/bold]\n{url}\n")
        headers = {t.title: t.header for t in client.list_tabs()}
        report = repair_formula_ranges(client, cfg, headers) + repair_unguarded(client, cfg)
        if client.tab_exists(cfg.season.tab):
            report.append(add_season_chart(client, cfg.season.tab))
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    for line in report:
        console.print(f"[green]OK[/green] {escape(line)}")


@setup_app.command("dk-upload", short_help="Build DK Upload's entries layout (Lineup dropdown, Suggested).")
def sheets_dk_upload(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Build it on a different sheet instead of config.toml's, e.g. the canonical weekly template "
        "(always the template first).",
    ),
) -> None:
    """Put the entries layout on the DK Upload tab: DK's columns, then Format, a typed Lineup dropdown
    (L1..L20, pale-yellow, the one cell exempt from the tab's protection), and the grey Suggested and Why
    columns `dfs entries fill` writes. Safe to re-run: it never touches an entry row's values."""
    from dfs import sheet_dk_upload as dku
    from dfs.sheet_protection import protect_dk_upload

    cfg = _load_config_or_exit()
    client = SheetsClient(_gs_config(cfg, sheet_id))
    batch = client.batched()
    batch.__enter__()
    try:
        title, url = client.describe()
        console.print(f"Building DK Upload on: [bold]{title}[/bold]\n{url}\n")
        results = dku.build_dk_upload(client, cfg.lineups.upload_tab)
        results.append(protect_dk_upload(client, cfg.lineups.upload_tab))
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    finally:
        batch.__exit__(None, None, None)
    for line in results:
        console.print(f"[green]OK[/green] {line}")


@setup_app.command("stacks", short_help="Create the read-only Stacks tab (the QB stack ranker).")
def setup_stacks(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Build it on a different sheet instead of config.toml's, e.g. the canonical weekly template "
        "(always the template first).",
    ),
) -> None:
    """Create the `Stacks` tab right after Suggested, or rebuild it: the top 20 QB stacks and top 8 games
    ranked by simulated upside against how much of the field plays them, with the retro's track record on
    top. Nothing on it is typed. `dfs stacks` and `dfs sync` keep it fresh from then on (only on a sheet that
    has the tab). Needs the fitted field model (`dfs stacks --refit` once). Template first, then the live
    week; `dfs doctor` after."""
    from dfs import sheet_stacks

    cfg = _load_config_or_exit()
    client = SheetsClient(_gs_config(cfg, sheet_id))
    try:
        title, url = client.describe()
        console.print(f"Building the Stacks tab on: [bold]{title}[/bold]\n{url}\n")
        edge = store.load_current("edge")
        depth_rows, gsis_by_id = _depth_and_gsis()
        summary = sheet_stacks.refresh(client, cfg, edge=edge, depth_rows=depth_rows, gsis_by_id=gsis_by_id)
        placed = sheet_stacks.place_after_suggested(client)
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/red] Run `dfs sync` first.")
        raise typer.Exit(code=1) from e
    except sheet_stacks.StacksUnavailable as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    console.print(f"[green]OK[/green] {summary}")
    console.print(f"[green]OK[/green] {placed}")


@setup_app.command("add-pool-control", short_help="Create/refresh Player Pool's add-a-player control row.")
def sheets_add_pool_control(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Add/refresh the control row on a different sheet instead of config.toml's -- "
        "e.g. the canonical weekly template.",
    ),
) -> None:
    """A3: create (or refresh) Player Pool's own "add a player" row --
    a type dropdown (Cash / GPP, default Cash) and a live search box
    (ONE_OF_RANGE validation) against EdgeRaw's Name column, pinned at the
    top of Player Pool itself, for when typing a
    name is faster than scrolling EdgeRaw to tick a checkbox (the "Pool
    picking" filter view, `dfs setup add-filters`, is the third way).
    Replaces the old separate `Pool Picks` tab (see `sheet_pool_control.py`
    and CONTRIBUTING.md's A3 changelog entry) -- Sam never wanted a
    second tab for this. The structural row-insert runs at most once per
    sheet (idempotent, see `ensure_pool_control_row`); safe to re-run any
    time, including as part of a future `dfs setup polish`.

    Also re-runs `write_pool_formulas` against Player Pool -- its Name/
    Overflow/Pool formulas are keyed on EdgeRaw's Pool ticks alone, and
    nothing else re-applies them automatically (see `sheet_pool_formulas.py`;
    it has no standing caller of its own in this CLI).
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab:
        console.print("[red]No tab mapped for 'edge' in config.toml.[/red]")
        raise typer.Exit(code=1)

    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Adding the pool control row to: [bold]{title}[/bold]\n{url}\n")
        results = [ensure_pool_control_row(client, cfg.lineups.player_pool_tab, edge_tab)]
        # the control row's reset restyles all of row 1, so the proof words above the columns go back on
        results.append(write_proof_row(client, cfg.lineups.player_pool_tab))
        results.extend(
            write_pool_formulas(client, player_pool_tab=cfg.lineups.player_pool_tab, edge_tab=edge_tab)
        )
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    for line in results:
        console.print(f"[green]OK[/green] {line}")


@setup_app.command("polish", short_help="Style the sheet: widths, freeze panes, formats, chips, tab order.")
def sheets_polish(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Style a different sheet instead of config.toml's -- e.g. the canonical "
        "weekly template, so new copies are already styled.",
    ),
    skip_chrome: bool = typer.Option(
        False, "--skip-chrome", help="Leave the tab strip alone (no reorder, recolour or hiding)."
    ),
) -> None:
    """Mostly presentation: widths, freeze panes, number formats, header
    treatment, Flag/Avail chips, and the tab strip ordered by phase of the
    week -- none of which inserts, deletes, moves or renames a column, row
    or tab, so no VLOOKUP index, name block or config row range is
    affected. The hidden `Scales` tab is made if it is missing and its
    formulas rewritten (each colour scale's ends and middle, worked out
    once: `sheet_scales`). Two exceptions write real formula values, not styling, but
    both are safe to re-run the same way: Lineups' Guardrails column (O,
    additive-only -- it sits strictly left of the EdgeRaw-linked block and
    was never written to before, see `sheet_style.polish_guardrails`) and
    each lineup block's totals row (clears the dead per-slot VLOOKUPs a
    totals row was never a real 10th player for, sums Ceil, and labels
    the row -- see `sheet_style.polish_lineups_totals_rows`). A third,
    Instructions -- fully rewritten from `sheet_instructions.py` every
    run (Week 3 follow-ups, Item 2), so it can't drift the way the old
    hand-typed version did; `dfs doctor` also checks it for drift on its
    own, independent of this command.

    Safe to re-run: each tab's conditional formats are cleared before its
    own are applied (Guardrails clears only column O's rules, never the
    rest of Lineups' -- see `SheetsClient.clear_conditional_formats`).
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab:
        console.print("[red]No tab mapped for 'edge' in config.toml.[/red]")
        raise typer.Exit(code=1)

    client = SheetsClient(gs_cfg)
    results: list[str] = []
    batch = client.batched()  # item 2: queue formatting requests, send them together
    batch.__enter__()
    try:
        title, url = client.describe()
        console.print(f"Styling: [bold]{title}[/bold]\n{url}\n")

        # The Lineups FLEX warning compares NOW() with TFFB's Eastern kickoffs: the zone must match.
        client.set_time_zone(KICKOFF_TIMEZONE)
        results.append(f"workbook time zone set to {KICKOFF_TIMEZONE}")
        results.append(polish_edge(client, edge_tab))
        results.append(polish_builder_tab(client, PLAYER_POOL_RAW_TAB, last_row=POOL_RAW_ROWS))
        pool_last = max(end for _, end in PLAYER_POOL_NAME_BLOCKS)
        results.append(
            polish_builder_tab(
                client,
                cfg.lineups.player_pool_tab,
                last_row=pool_last,
                header_row=PLAYER_POOL_HEADER_ROW,
                freeze_cols=2,  # Pool and Name stay in view
                band_blocks=PLAYER_POOL_NAME_BLOCKS,
                color_scale_groups=PLAYER_POOL_NAME_BLOCKS,
            )
        )
        # +1 past the last block's own last real row (Fix 2.4): the
        # final totals row must still get FIELD_FORMATS/colour scales.
        lineups_last = max(LINEUPS_TOTALS_ROWS)
        lineups_header_row = LINEUPS_NAME_BLOCKS[0][0] - 1
        header_repeats_at = [start - 1 for start, _ in LINEUPS_NAME_BLOCKS[1:]]
        results.append(
            polish_builder_tab(
                client,
                cfg.lineups.builder_tab,
                last_row=lineups_last,
                header_row=lineups_header_row,
                header_repeats_at=header_repeats_at,
                band_blocks=LINEUPS_NAME_BLOCKS,
                color_scale_groups=LINEUPS_NAME_BLOCKS,
                position_tint=False,  # identity cells are plain white; see polish_lineups_identity_cells
            )
        )
        # Correlation tints go in BEFORE the guardrails: rules added later
        # sit higher in priority, so a red warning still beats a tint.
        results.append(
            apply_lineup_tints(
                client,
                cfg.lineups.builder_tab,
                header_row=lineups_header_row,
                name_blocks=LINEUPS_NAME_BLOCKS,
            )
        )
        results.append(
            write_lineup_keys(
                client,
                cfg.lineups.builder_tab,
                header_row=lineups_header_row,
                name_blocks=LINEUPS_NAME_BLOCKS,
                edge_tab=edge_tab,
            )
        )
        results.append(
            polish_guardrails(
                client,
                cfg.lineups.builder_tab,
                header_row=lineups_header_row,
                name_blocks=LINEUPS_NAME_BLOCKS,
                header_repeats_at=header_repeats_at,
                edge_tab=cfg.google_sheets.tab_mappings["edge"],
                small_slate_max_games=_issues_small_slate_games(cfg),
            )
        )
        results.append(
            write_lineup_metrics(
                client,
                cfg.lineups.builder_tab,
                header_row=lineups_header_row,
                name_blocks=LINEUPS_NAME_BLOCKS,
            )
        )
        results.append(
            polish_lineups_identity_cells(
                client,
                cfg.lineups.builder_tab,
                header_row=lineups_header_row,
                name_blocks=LINEUPS_NAME_BLOCKS,
            )
        )
        results.append(add_lineups_typo_guard(client, cfg.lineups.builder_tab, LINEUPS_NAME_BLOCKS))
        results.append(
            polish_lineups_totals_rows(
                client,
                cfg.lineups.builder_tab,
                header_row=lineups_header_row,
                name_blocks=LINEUPS_NAME_BLOCKS,
                salary_cap=cfg.lineups.salary_cap,
            )
        )
        # After the totals rows (not before): that step clears column A of each Total row (the typo-guard
        # dropdown it inherited), which is where the Cash / GPP marker lives.
        results.append(
            write_labels(
                client,
                cfg.lineups.builder_tab,
                header_row=lineups_header_row,
                name_blocks=LINEUPS_NAME_BLOCKS,
            )
        )
        results.append(
            format_sim_columns(
                client,
                cfg.lineups.builder_tab,
                header_row=lineups_header_row,
                name_blocks=LINEUPS_NAME_BLOCKS,
            )
        )
        sim_notes = apply_label_notes(
            client,
            cfg.lineups.builder_tab,
            header_row=lineups_header_row,
            name_blocks=LINEUPS_NAME_BLOCKS,
            target=cfg.sim.gpp_target,
        )
        results.append(f"{cfg.lineups.builder_tab}: {sim_notes} simulator label note(s)")
        if cfg.bankroll and cfg.bankroll.cash and cfg.bankroll.gpp:
            results.append(
                polish_bankroll(
                    client,
                    cfg.bankroll.tab,
                    cash=(
                        cfg.bankroll.cash.header_row,
                        cfg.bankroll.cash.first_row,
                        cfg.bankroll.cash.last_row,
                    ),
                    gpp=(
                        cfg.bankroll.gpp.header_row,
                        cfg.bankroll.gpp.first_row,
                        cfg.bankroll.gpp.last_row,
                    ),
                    betting=(HEADER_ROW, BETTING_FIRST_ROW, BETTING_LAST_ROW),
                    other=_other_ledger_rows(cfg, client),
                    entry_key_columns=(
                        cfg.bankroll.cash.entry_key_column,
                        cfg.bankroll.gpp.entry_key_column,
                    ),
                )
            )
        else:
            results.append("Bankroll: no [bankroll.cash]/[bankroll.gpp] in config -- skipped")

        # The four derived tabs, if `dfs setup build-views` has made them.
        # Skipped cleanly when it hasn't.
        results.extend(style_view_tabs(client))

        # Tier 2/3: DK Upload, Results, and the hand-pasted SoS tabs. Row
        # bounds are generous, provisioned depth (same reasoning as
        # EDGE_ROWS/POOL_RAW_ROWS) -- formatting past the real data costs
        # nothing and each function reads its own header rather than
        # assuming a row count matters structurally.
        results.extend(
            style_tier23_tabs(
                client,
                dk_upload_last_row=200,
                results_last_row=30,
                sos_comb_last_row=40,
            )
        )

        if not skip_chrome:
            results.extend(
                apply_tab_chrome(client, extra_hidden=hidden_source_tabs(cfg.google_sheets.tab_mappings))
            )

        # Fix 3/1.5: a short cell note on every visible tab's A1 explaining
        # what it's for (and, for the tabs that got a basic filter in `dfs
        # setup add-filters`, how to sort/search it) -- pure metadata, so
        # this is safe regardless of what else ran above.
        results.extend(apply_tab_notes(client))

        # Week 3 follow-ups, Item 2: polish is the command already run
        # after every structural change, so it's the natural place to
        # bring Instructions back in sync with sheet_instructions.py
        # rather than relying on someone remembering the standalone
        # `dfs setup instructions` command.
        results.append(build_instructions_tab(client))

        # Player Pool's row 1: how good each column has been (`sheet_proof`), above the column.
        results.append(write_proof_row(client, cfg.lineups.player_pool_tab))

        # Last: widen whatever is still cut off to fit its real content (never narrows), so the clipping
        # audit and the sheet agree. See `sheet_clipping`.
        results.append(fit_workbook_widths(client))
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    finally:
        batch.__exit__(None, None, None)  # flush anything still queued

    for line in results:
        console.print(f"[green]OK[/green] {line}")


@setup_app.command("build-views", short_help="Build Board/Slate Grid/Exposure/Movement.")
def sheets_build_views(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Build the view tabs in a different sheet instead of config.toml's.",
    ),
) -> None:
    """Create (or rebuild) the four derived, read-only tabs: Board, Slate
    Grid, Exposure and Movement.

    All four are formula-driven off tabs that already exist and are written
    to by nothing else, so creating them cannot affect any existing
    position. Safe to re-run -- Exposure's typed Target column is read back
    and restored rather than overwritten.
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    mappings = cfg.google_sheets.tab_mappings
    edge_tab = mappings.get("edge")
    games_tab = mappings.get("nflverse_games")
    weather_tab = mappings.get("weather")
    gps_tab = mappings.get("tffb_gps")
    team_metrics_tab = mappings.get("pbp")
    if not (edge_tab and games_tab and weather_tab and gps_tab and team_metrics_tab):
        console.print(
            "[red]config.toml needs 'edge', 'nflverse_games', 'weather', 'tffb_gps' and 'pbp' "
            "tab mappings.[/red]"
        )
        raise typer.Exit(code=1)

    client = SheetsClient(gs_cfg)
    batch = client.batched()  # item 2: queue writes, send them together
    batch.__enter__()
    try:
        title, url = client.describe()
        console.print(f"Building view tabs in: [bold]{title}[/bold]\n{url}\n")
        results = [
            build_board(
                client,
                edge_tab=edge_tab,
                games_tab=games_tab,
                weather_tab=weather_tab,
                gps_tab=gps_tab,
                player_pool_tab=cfg.lineups.player_pool_tab,
            ),
            build_slate_grid(
                client,
                games_tab=games_tab,
                weather_tab=weather_tab,
                edge_tab=edge_tab,
                gps_tab=gps_tab,
                team_metrics_tab=team_metrics_tab,
            ),
            build_exposure(
                client,
                edge_tab=edge_tab,
                lineups_tab=cfg.lineups.builder_tab,
                lineups_header_row=LINEUPS_NAME_BLOCKS[0][0] - 1,
            ),
            build_movement(client, edge_tab=edge_tab),
            build_name_alias_tab(client),
            sheet_edge_finder.ensure_tab(client, edge_tab=edge_tab),
            ensure_suggested_tab(client),
        ]
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    finally:
        batch.__exit__(None, None, None)  # flush anything still queued

    for line in results:
        console.print(f"[green]OK[/green] {line}")

    console.print(
        "\n[dim]Run `dfs setup polish` afterwards -- it styles these four tabs "
        "and slots them into the tab strip.[/dim]"
    )


@setup_app.command("instructions", short_help="Regenerate the Instructions tab from code.")
def sheets_instructions(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Regenerate Instructions on a different sheet instead of config.toml's -- "
        "e.g. the canonical weekly template.",
    ),
) -> None:
    """Rewrites every row of the Instructions tab from
    `sheet_instructions.py` -- see that module's own docstring for why
    this exists (an independent review found the hand-typed version
    badly stale, Week 3 fixes, Fix 4) and what it does and doesn't fix
    (numbers/letters/names with a real Python constant behind them are
    derived; the surrounding English prose is still hand-written and can
    still describe behavior incorrectly if a feature changes and nobody
    updates this file).

    Clears and rewrites only the Instructions tab (its length is no longer
    fixed), so this is safe to re-run any time; idempotent, like every
    other `dfs setup` step.
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    batch = client.batched()  # item 2: queue writes, send them together
    batch.__enter__()
    try:
        title, url = client.describe()
        console.print(f"Regenerating Instructions in: [bold]{title}[/bold]\n{url}\n")
        result = build_instructions_tab(client)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    finally:
        batch.__exit__(None, None, None)  # flush anything still queued
    console.print(f"[green]OK[/green] {result}")


@setup_app.command("build-season", short_help="One-time build of the Season tab.")
def sheets_build_season(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Build on a different sheet instead of config.toml's -- template first, then live, "
        "per the two-sheet rule.",
    ),
) -> None:
    """Round 5, item 7d: creates (or completely rewrites) the Season tab --
    one pre-built row per NFL week, a year-to-date rollup, and a
    cumulative-net-by-week chart. See `sheet_season_view.py`'s module
    docstring for the full column layout.

    NOT safe to re-run against a sheet that already has real weekly data
    in it -- this always rewrites the whole tab from scratch. It's a
    one-time setup step, not a per-week command; `season.py`'s
    `write_season_cash_gpp`/`write_season_betting_and_ending` (wired into
    `dfs bankroll sync`/`dfs week close`) are what update it after this.
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Building {cfg.season.tab!r} on: [bold]{title}[/bold]\n{url}\n")
        if client.tab_exists(cfg.season.tab):
            existing = client.read_range(cfg.season.tab, f"A{cfg.season.first_row}:B{cfg.season.first_row}")
            if existing and existing[0] and any(v.strip() for v in existing[0][1:2]):
                console.print(
                    f"[red]{cfg.season.tab!r} row {cfg.season.first_row} already has data in it -- "
                    "refusing to rewrite a tab that looks already in use.[/red]"
                )
                raise typer.Exit(code=1)
        result = build_season_tab(client, cfg.season.tab)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    console.print(f"[green]OK[/green] {result}")


@setup_app.command("link-edge", short_help="Fill EdgeRaw derived columns into Player Pool/Lineups.")
def sheets_link_edge(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Link a different sheet instead of config.toml's -- e.g. the canonical "
        "weekly template, so new copies already have EdgeRaw's columns linked in.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Refresh every linked column's formula even where the tab is already fully linked -- "
        "needed after `edge_lookup_formula`'s own generation logic changes (not a position change), "
        "since the normal 'something's missing' trigger never fires on an already-linked tab.",
    ),
) -> None:
    """Fill in EdgeRaw's derived columns (Leverage, Flags, etc.) on Player
    Pool, Lineups, AND PlayerPoolRaw (the hub tab those two already
    VLOOKUP against for Pos./Team/Pts/etc.), via the same VLOOKUP-by-Name
    join. Writes into whatever column already carries a given name in the
    header (Part 2's designed order interleaves these with native
    columns; see `sheet_links.py`'s module docstring) and only creates
    (appends) a column for a name genuinely absent -- a fresh sheet build
    that hasn't been through `dfs setup reorder-columns` yet. The four
    collapsed zones (Game, Ceiling detail, Movement, Weather -- Part 2)
    are grouped so they can be collapsed from the sheet UI (the little
    +/- control above the column letters) when you want a narrower view;
    `Id`/`Flag` (Part 7.9) are hidden outright instead, not grouped. Safe
    to re-run -- a tab where every linked column already exists is left
    alone, not duplicated, unless `--force` is given.

    Also refreshes Player Pool's "Used"/"In" columns (Phase 5B: how many
    of this week's lineups roster a given pool player, and which ones) --
    native formulas referencing Lineups, not EdgeRaw, but the same
    "per-row formula that needs rewriting whenever the row layout moves"
    family of work.
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab:
        console.print("[red]No tab mapped for 'edge' in config.toml.[/red]")
        raise typer.Exit(code=1)

    client = SheetsClient(gs_cfg)
    batch = client.batched()  # item 2: queue writes, send them together
    batch.__enter__()
    try:
        title, url = client.describe()
        console.print(
            f"Linking EdgeRaw into Player Pool/Lineups/PlayerPoolRaw in: [bold]{title}[/bold]\n{url}\n"
        )

        header_repeats_at = [start - 1 for start, _ in LINEUPS_NAME_BLOCKS[1:]]
        lineups_header_row = LINEUPS_NAME_BLOCKS[0][0] - 1
        results = [
            link_edge_columns(client, PLAYER_POOL_RAW_TAB, PLAYER_POOL_RAW_BLOCK, edge_tab, force=force),
            link_edge_columns(
                client,
                cfg.lineups.player_pool_tab,
                PLAYER_POOL_NAME_BLOCKS,
                edge_tab,
                header_row=PLAYER_POOL_HEADER_ROW,
                force=force,
                columns=BUILD_LINKED_EDGE_COLUMNS,
            ),
            link_edge_columns(
                client,
                cfg.lineups.builder_tab,
                LINEUPS_NAME_BLOCKS,
                edge_tab,
                header_row=lineups_header_row,
                header_repeats_at=header_repeats_at,
                force=force,
                columns=BUILD_LINKED_EDGE_COLUMNS,
            ),
            # A3: "Edge ↗" isn't an EdgeRaw-linked VLOOKUP column (not in
            # LINKED_EDGE_COLUMNS), but it's the same "point back at
            # EdgeRaw" family of work, so it's refreshed here rather than
            # adding yet another standing CLI command.
            write_edge_row_links(
                client,
                cfg.lineups.player_pool_tab,
                PLAYER_POOL_NAME_BLOCKS,
                edge_tab,
                header_row=PLAYER_POOL_HEADER_ROW,
            ),
            write_edge_row_links(
                client,
                cfg.lineups.builder_tab,
                LINEUPS_NAME_BLOCKS,
                edge_tab,
                header_row=lineups_header_row,
            ),
            # Phase 5B: "Used"/"In" reference Lineups, not EdgeRaw, but
            # they're the same "native per-row formula that needs
            # refreshing whenever the row layout changes" family of work
            # as the two calls above, so they're refreshed here too rather
            # than adding yet another standing CLI command.
            write_pool_usage_columns(
                client,
                cfg.lineups.player_pool_tab,
                cfg.lineups.builder_tab,
                header_row=PLAYER_POOL_HEADER_ROW,
            ),
        ]
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    finally:
        batch.__exit__(None, None, None)  # flush anything still queued

    for line in results:
        console.print(f"[green]OK[/green] {line}")
    # link_edge_columns cleared every column group on Lineups and Player Pool and rebuilt the zones alone:
    # fold both again.
    _refold_lineup_columns(client, cfg)


def _refold_lineup_columns(client: SheetsClient, cfg: Config) -> None:
    """Fold Lineups and Player Pool down to their visible columns again (`sheet_lineup_columns.fold`) after a
    command that rebuilt their column groups. Fails soft: a problem prints a yellow line and `dfs setup
    lineup-columns` / `pool-columns` redoes it."""
    from dfs import sheet_lineup_columns
    from dfs.lineup_columns import LINEUPS, POOL, LineupColumnsError

    for tab, header_row, spec, command in (
        (cfg.lineups.builder_tab, LINEUPS_NAME_BLOCKS[0][0] - 1, LINEUPS, "lineup-columns"),
        (cfg.lineups.player_pool_tab, PLAYER_POOL_HEADER_ROW, POOL, "pool-columns"),
    ):
        try:
            result = sheet_lineup_columns.fold(client, tab, header_row=header_row, spec=spec)
        except (SheetsError, LineupColumnsError) as e:
            console.print(
                f"[yellow]{escape(tab)} columns not folded again ({escape(str(e))}); "
                f"run `dfs setup {command}`.[/yellow]"
            )
            continue
        console.print(f"[green]OK[/green] {escape(result.lines()[0])}")


def _fold_columns_command(sheet_id: str | None, *, pool: bool) -> None:
    """`dfs setup lineup-columns` / `pool-columns`: fold one tab, name the sheet, print what was folded."""
    from dfs import sheet_lineup_columns
    from dfs.lineup_columns import LINEUPS, POOL, LineupColumnsError

    cfg = _load_config_or_exit()
    client = SheetsClient(_gs_config(cfg, sheet_id))
    if pool:
        tab, header_row, spec = cfg.lineups.player_pool_tab, PLAYER_POOL_HEADER_ROW, POOL
    else:
        tab, header_row, spec = cfg.lineups.builder_tab, LINEUPS_NAME_BLOCKS[0][0] - 1, LINEUPS
    try:
        title, url = client.describe()
        console.print(f"Folding the {escape(tab)} columns on: [bold]{title}[/bold]\n{url}\n")
        result = sheet_lineup_columns.fold(client, tab, header_row=header_row, spec=spec)
    except LineupColumnsError as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    lines = result.lines()
    console.print(f"[green]OK[/green] {escape(lines[0])}")
    for line in lines[1:]:
        console.print(escape(line))


@setup_app.command(
    "lineup-columns", short_help="Fold Lineups down to its key columns (collapsed column groups, one level)."
)
def setup_lineup_columns(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Fold a different sheet instead of config.toml's, e.g. the canonical weekly template "
        "(always the template first).",
    ),
) -> None:
    """Show only the Lineups columns you build from (Name, Pos., Team, Opp., DK Sal, CalPts, vs Price,
    CashOwn, GppOwn, Avail, Issues) and fold every other column into collapsed column groups, found by
    header, one level deep: each zone (GAME, CEIL, MOVE, WX, USAGE) opens with the single + on its label,
    which stays visible. A sheet without vs Price, CashOwn and GppOwn yet (`dfs setup build-columns`) keeps
    its older fold. Display only: nothing moves, is renamed or is deleted. Safe to re-run (a tab already
    folded is left alone); it reads the result back and says what it folded. Template first, then each live
    sheet (`--slate thu` for a secondary slate's)."""
    _fold_columns_command(sheet_id, pool=False)


@setup_app.command(
    "pool-columns",
    short_help="Fold Player Pool down to its key columns (collapsed column groups, one level).",
)
def setup_pool_columns(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Fold a different sheet instead of config.toml's, e.g. the canonical weekly template "
        "(always the template first).",
    ),
) -> None:
    """Show only the Player Pool columns you build from (Pool, Name, Pos., Team, Opp., DK Sal, CalPts, vs
    Price, CashOwn, GppOwn, Ceil, Used) and fold every other column into collapsed column groups, found by
    header, one level deep: Own%, Avail, Flags and Edge open with the + beside Ceil, In with the + beside
    Used, and each zone (GAME, CEIL, MOVE, WX, USAGE) with the single + on its label, which stays visible. A
    sheet without vs Price, CashOwn and GppOwn yet (`dfs setup build-columns`) keeps its older fold. Display
    only: nothing moves, is renamed or is deleted. Safe to re-run; it reads the result back and says what it
    folded. Template first, then each live sheet (`--slate thu` for a secondary slate's)."""
    _fold_columns_command(sheet_id, pool=True)


@setup_app.command(
    "build-columns",
    short_help="Put vs Price, CashOwn and GppOwn right after CalPts on Player Pool and Lineups.",
)
def setup_build_columns(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="A different sheet instead of config.toml's, e.g. the canonical weekly template "
        "(always the template first).",
    ),
    write: bool = typer.Option(False, "--write", help="Write it. Without this it only prints the plan."),
    undo: bool = typer.Option(
        False, "--undo", help="Take the three columns off again (print the plan; add --write to do it)."
    ),
    show_requests: bool = typer.Option(
        False, "--requests", help="Also print every request it would send to Google, as JSON."
    ),
) -> None:
    """Put vs Price, CashOwn and GppOwn right after CalPts on Player Pool and Lineups, each cell finding the
    player and the column on EdgeRaw by name, then fold both tabs to the columns you build from. Prints the
    plan and stops; `--write` writes it, one all-or-nothing request per tab, and reads it back (every value
    already there must be unchanged, and the new ones must match EdgeRaw). EdgeRaw and PlayerPoolRaw are not
    touched. `--undo` takes the three columns off again. A tab that already has them is left alone. Template
    first, then each live sheet; `dfs setup polish` afterwards."""
    import json

    from dfs import sheet_build_columns as sbc

    cfg = _load_config_or_exit()
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab:
        console.print("[red]No tab mapped for 'edge' in config.toml.[/red]")
        raise typer.Exit(code=1)
    client = SheetsClient(_gs_config(cfg, sheet_id))
    try:
        title, url = client.describe()
        verb = "Build columns on" if write else "Dry run (nothing written) on"
        console.print(f"{verb}: [bold]{escape(title)}[/bold]\n{url}\n")
        plans = [sbc.make_plan(client, spec, edge_tab=edge_tab, undo=undo) for spec in sbc.specs(cfg)]
        for plan in plans:
            for line in plan.lines():
                console.print(escape(line))
            if show_requests:
                print(json.dumps(plan.requests, ensure_ascii=False, indent=1))
        if not write:
            console.print("\nNothing written. Add --write to do it.")
            return
        for plan in plans:
            if not plan.requests:
                continue
            problems = sbc.apply(client, plan, edge_tab=edge_tab)
            if problems:
                console.print(f"[red]{escape(plan.spec.tab)}: written, but the read-back found:[/red]")
                for problem in problems[:20]:
                    console.print(f"  {escape(problem)}")
                console.print(
                    "Stopped here. Read the lines above; `dfs setup build-columns --undo --write` takes the "
                    "columns off again."
                )
                raise typer.Exit(code=1)
            console.print(f"[green]OK[/green] {escape(plan.spec.tab)}: written and read back")
        _refold_lineup_columns(client, cfg)
        if not undo:
            console.print("Next: `dfs setup polish` on this sheet.")
    except sbc.BuildColumnsError as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e


@setup_app.command(
    "pool-rows",
    short_help="Fold Player Pool's empty rows (a sync keeps the folds fitting the pool).",
)
def setup_pool_rows(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="A different sheet instead of config.toml's, e.g. the canonical weekly template "
        "(always the template first).",
    ),
    write: bool = typer.Option(False, "--write", help="Write it. Without this it only prints the plan."),
    undo: bool = typer.Option(
        False, "--undo", help="Take the folds off again (print the plan; add --write to do it)."
    ),
) -> None:
    """Fold the empty rows of Player Pool's five position blocks into one closed group each (the + is on the
    row under the block), three blank rows below the last player. Nothing is deleted and no player is hidden:
    every sync works the folds out again from the pool, and leaves open one you opened. A block you fill past
    its open rows between syncs says how many players are hidden, under it. Prints the plan and stops;
    `--write` writes it and reads it back; `--undo` takes it off. Template first, then each live sheet."""
    from dfs import sheet_pool_rows as spr

    cfg = _load_config_or_exit()
    client = SheetsClient(_gs_config(cfg, sheet_id))
    tab = cfg.lineups.player_pool_tab
    try:
        title, url = client.describe()
        verb = "Pool rows on" if write else "Dry run (nothing written) on"
        console.print(f"{verb}: [bold]{escape(title)}[/bold]\n{url}\n")
        plan = spr.make_plan(client, tab, undo=undo)
        for line in plan.notes or [plan.line()]:
            console.print(escape(line))
        if not plan.changed:
            console.print("The folds already fit: nothing to change there.")
        if not write:
            console.print("\nNothing written. Add --write to do it.")
            return
        spr.apply(client, plan)
        console.print(f"[green]OK[/green] {escape(plan.line())}: written and read back")
        console.print(f"[green]OK[/green] {escape(spr.write_hidden_cells(client, tab, undo=undo))}")
    except spr.PoolRowsError as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e


@setup_app.command(
    "reorder-columns",
    short_help="One-time: move PlayerPoolRaw/Player Pool/Lineups into the Phase 3 designed order.",
)
def sheets_reorder_columns(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Reorder a different sheet instead of config.toml's -- ALWAYS run against the "
        "canonical template first, verify with `dfs doctor`, then run again against the "
        "live sheet.",
    ),
) -> None:
    """Phase 3/6, one-time: moves PlayerPoolRaw, Player Pool and Lineups
    into `sheet_columns.py`'s designed column order (a shared spine plus
    the Game/Ceiling detail/Movement/Weather collapsed groups, Phase 6
    Part 2) -- the reorder CONTRIBUTING.md's central hazard section says
    must happen exactly once, to a designed order with headroom already
    built in, never again piecemeal.

    First renames `Rstr%` -> `Own%` and `% of Rstr` -> `% of Own` in
    place on every tab that still has the old text (Part 2: a shared
    spine can't have a column that changes name per tab) -- must run
    BEFORE the reorder below, same reasoning as Section F's `ImpMove` ->
    `ImpliedMove` rename: every column-finding function locates by name,
    so reordering first would make `migrate_tab_to_designed_order` see
    `Own%` as genuinely missing and append a duplicate. No-ops per tab if
    already renamed (`rename_header_column`'s own idempotency).

    Then runs each tab through `sheet_reorder.migrate_tab_to_designed_order`,
    in the one order that's correct: PlayerPoolRaw first and entirely
    (provision -> link EdgeRaw in -> reorder), since Player Pool/Lineups'
    native PlayerPoolRaw-lookup formulas depend on PlayerPoolRaw's
    FINISHED layout; then Player Pool and Lineups, each provisioned,
    EdgeRaw-linked, native-formula-regenerated, and reordered in turn.

    Re-run `dfs setup polish` and `dfs doctor` afterward -- this command
    only renames/moves/creates columns and fills formulas; it doesn't
    touch widths, freeze panes, or conditional formatting.
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab:
        console.print("[red]No tab mapped for 'edge' in config.toml.[/red]")
        raise typer.Exit(code=1)

    client = SheetsClient(gs_cfg)
    batch = client.batched()  # item 2: queue writes, send them together
    batch.__enter__()
    try:
        title, url = client.describe()
        console.print(
            f"Reordering PlayerPoolRaw/Player Pool/Lineups into the designed order in: "
            f"[bold]{title}[/bold]\n{url}\n"
        )

        header_repeats_at = [start - 1 for start, _ in LINEUPS_NAME_BLOCKS[1:]]
        lineups_header_row = LINEUPS_NAME_BLOCKS[0][0] - 1

        rename_targets = [
            (PLAYER_POOL_RAW_TAB, 1, None),
            (cfg.lineups.player_pool_tab, PLAYER_POOL_HEADER_ROW, None),
            (cfg.lineups.builder_tab, lineups_header_row, header_repeats_at),
        ]
        renamed = 0
        for tab, row, repeats in rename_targets:
            if rename_header_column(client, tab, "Rstr%", "Own%", header_row=row, header_repeats_at=repeats):
                renamed += 1
        if rename_header_column(
            client,
            cfg.lineups.builder_tab,
            "% of Rstr",
            "% of Own",
            header_row=lineups_header_row,
            header_repeats_at=header_repeats_at,
        ):
            renamed += 1
        console.print(
            f"[green]OK[/green] renamed {renamed} header cell(s) (Rstr% -> Own%, % of Rstr -> % of Own)"
        )

        # The hidden `Added` list is retired: its column goes before Player Pool is reordered, since the
        # designed order no longer has it (and the Name formulas stop reading it first).
        console.print(f"[green]OK[/green] {retire_added_list(client, cfg.lineups.player_pool_tab, edge_tab)}")

        results = migrate_tab_to_designed_order(
            client,
            PLAYER_POOL_RAW_TAB,
            PLAYER_POOL_RAW_COLUMN_ORDER,
            name_blocks=PLAYER_POOL_RAW_BLOCK,
            edge_tab=edge_tab,
            rewrite_native=False,
        )
        results += migrate_tab_to_designed_order(
            client,
            cfg.lineups.player_pool_tab,
            PLAYER_POOL_COLUMN_ORDER,
            name_blocks=PLAYER_POOL_NAME_BLOCKS,
            edge_tab=edge_tab,
            header_row=PLAYER_POOL_HEADER_ROW,
            rewrite_native=True,
        )
        results += migrate_tab_to_designed_order(
            client,
            cfg.lineups.builder_tab,
            LINEUPS_COLUMN_ORDER,
            name_blocks=LINEUPS_NAME_BLOCKS,
            edge_tab=edge_tab,
            header_row=lineups_header_row,
            header_repeats_at=header_repeats_at,
            rewrite_native=True,
        )
    except (SheetsError, ValueError) as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(code=1) from e
    finally:
        batch.__exit__(None, None, None)  # flush anything still queued

    for line in results:
        console.print(f"[green]OK[/green] {line}")
    # link_edge_columns (inside the Pool and Lineups migrations) rebuilt their zones alone: fold both again.
    _refold_lineup_columns(client, cfg)


@setup_app.command(
    "add-filters", short_help="Make sorting/searching visible: basic filters plus saved filter views."
)
def sheets_add_filters(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Add filters to a different sheet instead of config.toml's -- e.g. the "
        "canonical weekly template.",
    ),
) -> None:
    """Fix 1: sorting and searching are real features that were invisible
    -- filter views live behind Data > Filter views, easy to never notice.

    Two mechanisms, in order of what you'll actually see:
    1. A VISIBLE basic filter (Data > Create a filter -- a dropdown arrow
       in every header cell) on EdgeRaw, Results, and the SoS
       tabs. Safe only on plain-value tabs; `set_basic_filter` always
       replaces whatever's there, so this is naturally re-runnable.
    2. Saved filter views (Sheets' Data > Filter views), the secondary,
       preset mechanism: EdgeRaw gets four named views ("Pool picking",
       "Leverage plays", "Available only", "In my pool"); Slate Grid/
       Movement/Exposure/Results/SoS* each get one plain sortable view.

    Deliberately NOT applied to Player Pool, Lineups, PlayerPoolRaw or
    Board -- see `sheet_filters.py`'s own docstring for why those stay on
    the pool deck's own sort/filter instead. Filter views are safe to
    re-run: each is deleted by title before being re-added, never
    duplicated.
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab:
        console.print("[red]No tab mapped for 'edge' in config.toml.[/red]")
        raise typer.Exit(code=1)

    client = SheetsClient(gs_cfg)
    batch = client.batched()  # item 2: queue writes, send them together
    batch.__enter__()
    try:
        title, url = client.describe()
        console.print(f"Adding filters to: [bold]{title}[/bold]\n{url}\n")
        results = add_basic_filters(client, edge_tab=edge_tab)
        results.extend(add_all_filter_views(client, edge_tab))
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    finally:
        batch.__exit__(None, None, None)  # flush anything still queued

    for line in results:
        console.print(f"[green]OK[/green] {line}")


@setup_app.command("protect", short_help="Warning-only protection on every formula-driven tab.")
def sheets_protect(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Protect a different sheet instead of config.toml's -- e.g. the canonical weekly template.",
    ),
) -> None:
    """Warning-only protection (never a hard lock) on every fully
    formula-driven tab -- PlayerPoolRaw, Board, Slate Grid, Movement --
    plus Player Pool, Exposure and Lineups protected everywhere EXCEPT
    their own typed cells (Player Pool's add-a-player control; Exposure's
    Target column; each lineup block's Name column and
    its Cash/GPP marker).
    EdgeRaw is left alone entirely -- see `sheet_protection.py`'s own
    docstring for why. Safe to re-run: each tab's protected ranges are
    cleared before being re-added, never stacked.
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    batch = client.batched()  # item 2: queue writes, send them together
    batch.__enter__()
    try:
        title, url = client.describe()
        console.print(f"Protecting: [bold]{title}[/bold]\n{url}\n")
        results = protect_workbook(
            client,
            player_pool_tab=cfg.lineups.player_pool_tab,
            lineups_tab=cfg.lineups.builder_tab,
            dk_upload_tab=cfg.lineups.upload_tab,
        )
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    finally:
        batch.__exit__(None, None, None)  # flush anything still queued

    for line in results:
        console.print(f"[green]OK[/green] {line}")


@setup_app.command(
    "suggested-controls",
    short_help="The Suggested tab's rules box, typed cells and protection (for --iterate).",
)
def setup_suggested_controls(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Set up a different sheet instead of config.toml's -- e.g. the canonical weekly template.",
    ),
) -> None:
    """Make the Suggested tab ready to iterate on (`dfs lineups suggest
    --iterate`). Safe to re-run.

    A Suggested tab with no builds (a fresh template or a new week's copy) is
    rewritten empty with the rules box (Always use, Never use, Max exposure,
    Stack rules, Builds wanted, Adjust, Ownership, Build rules) in pale-yellow typed cells, keeping any rules
    already typed there; one that holds builds is left as the last run wrote it
    (the lock ticks, decision cells and "your pick" tint are written beside the
    builds by `dfs lineups suggest`, since the rows move with every run). Its
    warning-only protection is replaced by one that leaves the lock column and
    the Name column (decision cells, rules box, names typed over a player)
    typeable. Run it on the template first, then the live week; `dfs doctor`
    checks the protection.
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Setting up the Suggested tab on: [bold]{title}[/bold]\n{url}\n")
        results = setup_controls(client)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    for line in results:
        console.print(f"[green]OK[/green] {line}")


@app.command("doctor", short_help="Check the sheet structure is intact.")
def sheets_doctor(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Check a different sheet instead of config.toml's -- e.g. a freshly made "
        "weekly copy or the canonical template, before pointing anything at it.",
    ),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Read-only structural check: every tab named in config.toml exists,
    EdgeRaw's header matches derived.EDGE_COLUMNS, LINKED_EDGE_COLUMNS is
    linked exactly once (not zero, not twice) on Player Pool/Lineups/
    PlayerPoolRaw, Lineups' header repeats fall exactly where
    LINEUPS_NAME_BLOCKS expects, and Bankroll's configured header rows
    aren't blank. Never writes anything. Exits non-zero on any failure --
    this is the check that would have caught a stale template's missing
    tabs and drifted column positions before they broke `dfs export`/`dfs
    lineups clear`/`dfs setup link-edge` on a fresh weekly copy, instead
    of surfacing three commands later as a crash or a silently wrong
    formula. It also WARNS (without failing) when the bound Apps Script behind the `Set`
    dropdowns is not pasted or is older than apps_script/Code.gs, when fewer than 100 Odds API credits
    are left, and when a closed week's Season row is not what its Bankroll tab says (`dfs week close
    --money-only` copies it again).
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Checking: [bold]{title}[/bold]\n{url}\n")
        issues = run_doctor(client, cfg, title=title)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    try:
        warnings = script_warnings(client)
    except SheetsError:
        warnings = []
    credit_warning = odds_credits.low_warning()  # local file, no call: under 100 Odds API credits left
    if credit_warning:
        warnings.append(credit_warning)
    if sheet_id is None:  # the live sheet: does Season still say what the Bankroll tabs say?
        warnings += [escape(line) for line in _money_warnings(cfg)]
    failed = doctor_failures(issues)
    if not failed:
        console.print("[green]OK[/green] all structural checks passed")
    for issue in issues:
        if issue in failed:
            console.print(_fail_line(issue.check, issue.detail))
        else:
            console.print(f"[yellow]WARN[/yellow] {escape(f'[{issue.check}]')} {escape(issue.detail)}")
    for warning in warnings:
        console.print(f"[yellow]WARN[/yellow] {warning}")
    if failed:
        raise typer.Exit(code=1)


@setup_app.command("native-lookups", short_help="Rewrite Player Pool / Lineups lookups where stale.")
def setup_native_lookups(
    sheet_id: str = typer.Option(
        None, "--sheet-id", help="Fix a different sheet -- template first, then live."
    ),
    force: bool = typer.Option(False, "--all", help="Rewrite every native lookup, stale or not."),
) -> None:
    """Rewrite Player Pool's and Lineups' native PlayerPoolRaw lookups (Team, DK Sal, Pts, Own%, ...)
    wherever a cell is not the formula the code writes today (`sheet_native_links.refresh_native_lookups`).
    Those formulas bake EdgeRaw's Name / NameKey letters, so an EdgeRaw column that moved leaves them stale
    and a player whose name needs NameKey reads #N/A (Joe Milton, Week 9). A plain `dfs sync` runs the same
    check. Reads back."""
    from dfs.sheet_native_links import native_lookup_tabs, refresh_native_lookups, stale_native_cells

    cfg = _load_config_or_exit()
    if sheet_id and sheet_id == cfg.google_sheets.previous_sheet_id:
        console.print("[red]That is last week's sheet (previous_sheet_id): a closed week is read only.[/red]")
        raise typer.Exit(code=1)
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Native lookups on: [bold]{title}[/bold]\n{url}\n")
        lines = refresh_native_lookups(client, cfg, only_if_stale=not force)
        for line in lines or ["every native lookup is current: nothing to rewrite"]:
            console.print(f"[green]OK[/green] {escape(line)}")
        for tab, blocks, header_row in native_lookup_tabs(cfg):
            if client.tab_exists(tab):
                left = stale_native_cells(client, tab, blocks, header_row=header_row)
                note = (
                    f"[red]{len(left)} still stale[/red]" if left else "[green]read back: all current[/green]"
                )
                console.print(f"  {tab}: {note}")
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e


@setup_app.command("header-lookups", short_help="Rewrite the hand-typed VLOOKUP column numbers by header.")
def setup_header_lookups(
    sheet_id: str = typer.Option(
        None, "--sheet-id", help="Rewrite a different sheet -- template first, then live."
    ),
) -> None:
    """Rewrite the sheet's hand-built VLOOKUPs that carry a typed column number (PlayerPoolRaw's Pts, Ceil,
    Own%, Venue from TFFBOptoRaw and O/U, Spread, Team Implied from oddsFinal; OppPosRank from SoSComb;
    oddsFinal's three from oddsraw; SoSComb's five from the SoS tabs) as INDEX/MATCH lookups that find each
    column by its header (`sheet_literal_lookups`), so a column a writer moves is still found by name. A cell
    is rewritten only while it still holds the old VLOOKUP, or the OppPosRank that read the wrong team's row;
    a tab with any other formula there is left alone. It re-reads before writing, writes each tab in one
    request, and reads back: every value must be what it was (a corrected OppPosRank must be SoSComb's number
    for his team), or that tab is written back to what it held. Safe to re-run. Template first, then the live
    week; `dfs doctor` after (check `literal-lookups`)."""
    from dfs.sheet_header_lookups import HeaderLookupError, rewrite

    cfg = _load_config_or_exit()
    if sheet_id and sheet_id == cfg.google_sheets.previous_sheet_id:
        console.print("[red]That is last week's sheet (previous_sheet_id): a closed week is read only.[/red]")
        raise typer.Exit(code=1)
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Header lookups on: [bold]{title}[/bold]\n{url}\n")
        results = rewrite(client)
    except HeaderLookupError as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    for result in results or []:
        colour = "yellow" if result.skipped else "green"
        console.print(f"[{colour}]{'--' if result.skipped else 'OK'}[/{colour}] {escape(result.line())}")
    if not results:
        console.print("[yellow]None of PlayerPoolRaw, oddsFinal or SoSComb is on this sheet.[/yellow]")


@setup_app.command("audit-style", short_help="Check that polish actually landed everywhere it should.")
def sheets_audit_style(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Audit a different sheet instead of config.toml's -- e.g. right after `dfs "
        "sheets polish`, to confirm what actually landed.",
    ),
) -> None:
    """Read-only style check: per tab, the header row carries the shared
    dark fill, a freeze pane covers it, every column has an explicit
    pixel width, every FIELD_FORMATS column isn't left on Sheets'
    "Automatic" number format, and a Flag/Avail column has a matching
    chip rule. Exists so `sheet_style.py`'s formatting can't quietly rot
    the way its number-format dicts once did (see Task 2.1's
    consolidation into `FIELD_FORMATS`) -- run this after `dfs setup
    polish` rather than trusting its own "OK" output. Never writes
    anything. Exits non-zero if any audited tab has a finding.
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Auditing: [bold]{title}[/bold]\n{url}\n")
        results = run_audit(client)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    for skipped in SKIPPED_TABS:
        console.print(f"[dim]skipped[/dim] {skipped}")

    any_issue = False
    for audit in results:
        if not audit.present:
            console.print(f"[dim]--[/dim] {audit.tab}: not present -- skipped")
            continue
        if audit.clean:
            console.print(f"[green]OK[/green] {audit.tab}")
            continue
        any_issue = True
        for issue in audit.issues:
            console.print(_fail_line(audit.tab, issue))

    if any_issue:
        raise typer.Exit(code=1)


@setup_app.command("sheet", short_help="Run the full one-time sheet build, in order.")
def setup_sheet(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Build a different sheet instead of config.toml's -- e.g. the canonical "
        "weekly template, so new weekly copies inherit everything below.",
    ),
) -> None:
    """Run the full one-time sheet build, in the order that actually works,
    instead of the hand-ordered sequence that used to live only in
    CONTRIBUTING.md's tribal knowledge. Stops at the first step that fails
    -- nothing after it runs, so the sheet is left in a known, reported
    state rather than partially built by whatever happened to come next.

    THE ORDER, and why it's this order and not another:

    1. `add-pool-control` -- a real row INSERT into Player Pool (its own
       add-a-player control row), repointing its Name/Overflow formulas at
       the union of it and EdgeRaw. The pool deck that used to occupy this
       same "step 1, a structural row insert everything else derives its
       header row from" slot on Lineups was retired (Phase 5, 2026-09-16
       -- see `sheet_pool_deck.py`'s module docstring); Lineups' header
       sits at row 1 unconditionally now, nothing left to derive.
    2. `build-views` -- creates Board/Slate Grid/Exposure/Movement. Must
       come before `add-filters`, which adds filter views ONTO three of
       those four tabs and would have nothing to attach to otherwise.
    3. `link-edge` -- appends EdgeRaw's derived columns onto Player Pool/
       Lineups/PlayerPoolRaw. Append-only, so it doesn't need 1-2 to have
       happened first, but running it before the tab set is final would
       mean re-deriving nothing extra -- no reason to run it earlier.
    4. `add-filters` -- filter views on EdgeRaw plus the four view tabs
       from step 2. Depends on 2 (see above).
    4b. `dk-upload` -- DK Upload's entries layout (Format / Lineup dropdown /
       Suggested / Why after DK's own columns). Before `protect`, which
       carves the Lineup dropdown out of the tab's protection.
    5. `protect` -- warning-only protection on every fully formula-driven
       tab, including the four view tabs. Runs after every structural
       tab/column exists so it's protecting the real final layout, not a
       moving target. (It also carves the Suggested tab's typed columns out of that tab's protection.)
    5b. `suggested-controls` -- the Suggested tab's rules box and typed-cell styling on a tab that holds no
       builds yet, and its protection (so the lock ticks, decision cells and rules box are typeable).
    6. `polish` -- presentation only (widths, freeze, number formats,
       chips, tab order). Never inserts/deletes/moves anything, so it's
       safe last -- and running it last means it's styling the finished
       structure, not something a later structural step would shift.
    7. `audit-style` -- read-only check that `polish` actually landed
       everywhere it should have, rather than trusting its own "OK" output.
    8. `dfs doctor` -- the final structural sanity check. Deliberately
       LAST, not first: several of its own checks (LINKED_EDGE_COLUMNS
       present) only pass once steps 1-6 have actually run, so using it as
       a pre-flight check here would just fail before doing anything useful.

    `inspect` (also moved under `setup`) isn't part of this sequence at
    all -- it's a read-only tab lister you'd reach for anytime, not a
    construction step, the same reason `doctor`/`audit-style` aren't
    either except as this composite's own final checks.
    """
    steps: list[tuple[str, Callable[[], None]]] = [
        ("add-pool-control", lambda: sheets_add_pool_control(sheet_id=sheet_id)),
        ("build-views", lambda: sheets_build_views(sheet_id=sheet_id)),
        ("link-edge", lambda: sheets_link_edge(sheet_id=sheet_id)),
        ("add-filters", lambda: sheets_add_filters(sheet_id=sheet_id)),
        ("dk-upload", lambda: sheets_dk_upload(sheet_id=sheet_id)),
        ("protect", lambda: sheets_protect(sheet_id=sheet_id)),
        ("suggested-controls", lambda: setup_suggested_controls(sheet_id=sheet_id)),
        ("polish", lambda: sheets_polish(sheet_id=sheet_id, skip_chrome=False)),
        ("audit-style", lambda: sheets_audit_style(sheet_id=sheet_id)),
        ("doctor", lambda: sheets_doctor(sheet_id=sheet_id)),
    ]
    for name, step in steps:
        console.print(f"\n[bold]-- {name} --[/bold]")
        try:
            step()
        except typer.Exit as e:
            if e.exit_code:
                console.print(f"\n[red]Stopped at {name!r} -- fix the above and re-run.[/red]")
                raise
    console.print("\n[green]OK[/green] sheet build complete.")


@app.command()
def sync(
    only: str = typer.Option(None, "--only", help="Comma-separated source names to sync (default: all)."),
    no_upload: bool = typer.Option(False, "--no-upload", help="Fetch and store locally, skip Sheets."),
    week: int = typer.Option(None, "--week", help="Override auto-detected NFL week."),
    season: int = typer.Option(None, "--season", help="Override auto-detected NFL season."),
    live: bool = typer.Option(
        False,
        "--live",
        help="Re-sync only fast-moving sources (odds, DK statuses, the TFFB, Sleeper, FantasyPros and ESPN "
        "projections, weather, injuries, depth) plus edge, "
        "and print what changed in EdgeRaw's Flag column since the last sync. The "
        "Sunday-afternoon command -- not a substitute for a full `dfs sync`.",
    ),
    sheet_id: str = typer.Option(
        None, "--sheet-id", help="Write to this sheet instead of config.toml's (e.g. the template)."
    ),
    props: bool = typer.Option(
        False,
        "--props",
        help="Player props from The Odds API (about 6 credits a game, see docs/WORKFLOW.md). A plain full "
        "sync pulls them ONCE per NFL week, on the first full sync of a Saturday or Sunday. With --live this "
        "refreshes only the games whose players' DraftKings status changed since the last pull (nothing "
        "spent if none did); on a full sync it forces a pull. A plain --live never spends credits, and every "
        "pull must fit the budget (credits left / NFL weekends before the monthly reset).",
    ),
    fixed_lines: bool = typer.Option(False, "--fixed-lines", help=FIXED_LINES_HELP),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Fetch data sources and upload them to the connected Google Sheet. With `--slate thu` (a secondary
    slate): that slate's DraftKings draft group and its own sheet and files; player props are not pulled."""
    cfg = _load_config_or_exit()
    if sheet_id:
        cfg = cfg.model_copy(
            update={"google_sheets": cfg.google_sheets.model_copy(update={"sheet_id": sheet_id})}
        )

    if live and only:
        console.print(
            "[red]--live and --only are mutually exclusive[/red] -- --live already picks its own sources."
        )
        raise typer.Exit(code=1)

    if live:
        source_names = list(LIVE_SYNC_SOURCES)
    elif only:
        requested = [s.strip() for s in only.split(",") if s.strip()]
        unknown = [s for s in requested if s not in SOURCES]
        if unknown:
            console.print(f"[red]Unknown source(s):[/red] {', '.join(unknown)}")
            console.print(f"Known sources: {', '.join(sorted(SOURCES))}")
            raise typer.Exit(code=1)
        source_names = requested
    else:
        source_names = list(SOURCES)
    ctx = SyncContext.current(week=week, season=season)
    ctx.live = live
    source_names, props_note = _props_plan(source_names, ctx, live=live, forced=props, only=bool(only))
    if not slate.is_main() and "odds_props" in source_names:
        # The Odds API budget and its once-a-week pull are the main slate's: a secondary slate never spends.
        source_names = [n for n in source_names if n != "odds_props"]
        props_note = (
            f"props: not pulled on the {slate.label()} slate (The Odds API budget is the main slate's)"
        )
    if props_note:
        console.print(props_note)

    live_client: SheetsClient | None = None
    if no_upload:
        console.print("[dim]--no-upload: fetching and caching locally only, no Sheets contact.[/dim]")
    else:
        live_client = SheetsClient(cfg.google_sheets)
        try:
            title, url = live_client.describe()
        except SheetsError as e:
            console.print(f"[red]Sheets error:[/red] {e}")
            raise typer.Exit(code=1) from e
        console.print(f"Writing to sheet: [bold]{title}[/bold]\n{url}\n")

    old_edge: pd.DataFrame | None = None
    if live and "edge" in source_names:
        try:
            old_edge = store.load_current("edge")
        except FileNotFoundError:
            old_edge = None

    on = "" if slate.is_main() else f"the {slate.label()} slate of "
    console.print(f"Syncing {on}week {ctx.week}, season {ctx.season} ({len(source_names)} source(s))...")

    results = run_sync(cfg, source_names, ctx, upload=not no_upload)

    table = Table(title="Sync results")
    table.add_column("source")
    table.add_column("rows")
    table.add_column("status")
    any_failed = False
    for r in results:
        if r.pending:  # this week's data is not out yet: pending, not failed (exit code stays 0)
            table.add_row(r.source, "-", f"[yellow]pending: {escape(r.error or '')}[/yellow]")
        elif r.ok and r.error:  # a source that chose not to run (a budget guard): not a failure
            table.add_row(r.source, "-", f"[yellow]{escape(r.error)}[/yellow]")
        elif r.ok:
            table.add_row(r.source, str(r.rows), "[green]ok[/green]")
        else:
            any_failed = True
            table.add_row(r.source, "-", f"[red]failed: {r.error}[/red]")
    console.print(table)
    _print_guard_notes(results)
    # Sheets is now recalculating everything that reads EdgeRaw, and the next Player Pool read waits for it:
    # the two steps that need no sheet run first, the Stacks arithmetic on its own thread.
    edge_synced = any(r.source == "edge" and r.ok and not r.pending for r in results)
    stacks_ahead = _start_stacks(live_client) if edge_synced and live_client and not live else None
    if edge_synced:
        _refresh_calls(ctx)

    # A name left in Player Pool's add-a-player box (the bound Apps Script normally handles it the moment
    # it is typed; an API write never fires the script) is set on EdgeRaw's Pool now -- see
    # `sheet_pool_control.add_typed_player_to_pool`. A live-sheet step, so skipped under --no-upload; a
    # failure here shouldn't fail an otherwise-successful sync.
    if not no_upload:
        try:
            added = add_typed_player_to_pool(
                SheetsClient(cfg.google_sheets),
                cfg.lineups.player_pool_tab,
                edge_tab=cfg.google_sheets.tab_mappings.get("edge", "EdgeRaw"),
            )
            console.print(f"[green]OK[/green] {added}")
        except SheetsError as e:
            console.print(f"[yellow]Could not check the add-a-player box:[/yellow] {e}")
        _refold_pool_rows(cfg, live_client or SheetsClient(cfg.google_sheets))
        # The proof row's CalPts record moves with each close; a failure never fails the sync.
        try:
            row = write_proof_row(SheetsClient(cfg.google_sheets), cfg.lineups.player_pool_tab)
            console.print(f"[green]OK[/green] {row}")
        except (SheetsError, OSError, ValueError) as e:
            console.print(f"[yellow]Could not write the proof row:[/yellow] {e}")
        _save_pool_snapshot(
            cfg,
            live_client or SheetsClient(cfg.google_sheets),
            ctx.season,
            ctx.week,
            source="sync",
            sheet=title,
        )

    if "edge" in source_names and not no_upload:
        _write_edge_finder_tabs(cfg, ctx)
        _write_lineup_sim(cfg, ctx, live_client, fixed_lines=fixed_lines)
        if not live:  # Sunday's sync stays quick: the Stacks tab is a midweek page
            _refresh_stacks(cfg, live_client or SheetsClient(cfg.google_sheets), computed=stacks_ahead)

    if live:
        _print_live_flag_diff(
            old_edge, client=live_client, edge_tab=cfg.google_sheets.tab_mappings.get("edge", "EdgeRaw")
        )
        if live_client is not None and "edge" in source_names:
            _save_sheet_lineups(cfg, live_client)
    elif "edge" in source_names and not no_upload:
        # The Week page's Sunday check reads the Lineups tab as the last sync saw it (`_save_sheet_lineups`).
        _save_sheet_lineups(cfg, live_client or SheetsClient(cfg.google_sheets))

    if "edge" in source_names and not no_upload:
        _refresh_native_lookups(cfg)
    if not no_upload:  # every slate's sheet has its own bankroll (`slate_chain`), and its page shows it
        _save_bankroll_health(cfg, live_client or SheetsClient(cfg.google_sheets), ctx.season, ctx.week)

    if any_failed:
        raise typer.Exit(code=1)


def _print_guard_notes(results: list) -> None:
    """What the game-day guard kept instead of taking a feed (`sync_guard`): a started player's values, a row
    the feed dropped, a column it wiped (and, when it blanked only a few players, who lost a value),
    DraftKings' post-lock slate. One yellow line each."""
    notes = [note for r in results for note in getattr(r, "notes", [])]
    if not notes:
        return
    console.print("[yellow]Kept from the last sync, and who lost a value (a sync never wipes data):[/yellow]")
    for note in notes:
        console.print(f"[yellow]  {escape(note)}[/yellow]", highlight=False)


def _save_pool_snapshot(
    cfg: Config,
    client: SheetsClient,
    season: int,
    week: int,
    *,
    source: str,
    sheet: str = "",
    tags: dict[str, str] | None = None,
    rules: dict[str, str] | None = None,
) -> None:
    """Keep Sam's real pool (`data/pools/<season>-wk<NN>.json`, `pool_store`) so `dfs backtest` can build from
    what he picked. Never fails the command that calls it: a sheet or disk problem just means no snapshot
    this time."""
    try:
        if tags is None:
            edge_tab = cfg.google_sheets.tab_mappings.get("edge", "EdgeRaw")
            tags = {p.name: p.pool_value for p in read_players(client, edge_tab) if p.pooled}
        pool_store.save(season, week, tags, source=source, sheet=sheet, rules=rules)
    except Exception:  # noqa: BLE001 - a bookkeeping copy must never stop a sync or a build
        log.debug("pool snapshot not saved", exc_info=True)


def _refold_pool_rows(cfg: Config, client: SheetsClient) -> None:
    """Player Pool's empty rows folded to the pool as it is now, so a player a sync brought in always shows
    (`sheet_pool_rows`). Nothing on a sheet where `dfs setup pool-rows` never ran; never fails the sync."""
    try:
        from dfs import sheet_pool_rows

        line = sheet_pool_rows.refresh(client, cfg.lineups.player_pool_tab)
        if line:
            console.print(f"[green]OK[/green] {escape(line)}")
    except Exception as e:  # noqa: BLE001 - never fails the sync
        console.print(f"[yellow]Player Pool's empty rows not folded again: {escape(str(e))}[/yellow]")


def _refresh_native_lookups(cfg: Config) -> None:
    """Plan N: Player Pool's and Lineups' native lookups bake EdgeRaw's Name / NameKey letters; after an edge
    sync, rewrite any a moved EdgeRaw column left stale (`sheet_native_links.refresh_native_lookups`). Silent
    when every cell is current; never fails the sync."""
    try:
        from dfs.sheet_native_links import refresh_native_lookups

        for line in refresh_native_lookups(SheetsClient(cfg.google_sheets), cfg):
            console.print(f"[green]OK[/green] {escape(line)}")
    except Exception as e:  # noqa: BLE001 - never fails the sync
        console.print(f"[yellow]Native lookups not checked: {escape(str(e))}[/yellow]")


def _props_plan(
    source_names: list[str],
    ctx: SyncContext,
    *,
    live: bool,
    forced: bool,
    only: bool,
    now: datetime | None = None,
) -> tuple[list[str], str]:
    """Which of `source_names` to run once The Odds API's credit rules are applied, and the line to print.
    Sets `ctx.props_kind` / `ctx.props_teams` for the pull.

    `odds_props` is the only source that spends money. A plain `--live` never includes it. A full sync runs
    it ONCE per NFL week (`odds_props.full_sync_decision`: the first full sync on a Saturday or Sunday; later
    ones reuse it). `--live --props` refreshes only the games whose players' DraftKings status changed
    since the last pull, and spends nothing when none did. `--props` on a full sync (or `--only odds_props`)
    forces a pull. Every pull still passes the budget guard inside `odds_props.pull`. When it runs it sits
    right before `edge`, which reads it."""
    from dfs.sources import odds_props

    names = [n for n in source_names if n != "odds_props"]
    now = now or datetime.now(UTC)
    if only:
        ctx.props_kind = "forced"
        return source_names, ""
    if live and not forced:
        return names, ""
    if live:
        ctx.props_kind = "refresh"
        try:
            ctx.props_teams, note = odds_props.refresh_plan(ctx, now)
        except FileNotFoundError:
            ctx.props_teams, note = None, "props: no DraftKings file yet; pulling every unstarted game"
        if ctx.props_teams is not None and not ctx.props_teams:
            return names, note
    elif forced:
        ctx.props_kind = "forced"
        note = "props: pulling now (--props); only games not yet started are fetched"
    else:
        ctx.props_kind = "auto"
        pull, note = odds_props.full_sync_decision(now, ctx.season, ctx.week)
        if not pull:
            return names, note
    at = names.index("edge") if "edge" in names else len(names)
    return [*names[:at], "odds_props", *names[at:]], note


def _write_edge_finder_tabs(cfg: Config, ctx: SyncContext) -> None:
    """After an edge sync: write the `Edge Finder` tab and the Board's "This week's edges" panel from the
    tables the sync just saved (`edge_finder.enrich`). A failure only says so: the rest of the sync stands."""
    try:
        from dfs import results_update

        scored = results_update.load_all_scored(ctx.season)
        inputs = edge_finder_tab.load_inputs(scored=scored, season=ctx.season)
        if inputs is None:
            console.print(
                "[yellow]Edge Finder: no saved signals from this sync -- tab left as it was.[/yellow]"
            )
            return
        client = SheetsClient(cfg.google_sheets)
        edge_tab = cfg.google_sheets.tab_mappings.get("edge", "EdgeRaw")
        console.print(f"[green]OK[/green] {sheet_edge_finder.write_tab(client, inputs, edge_tab=edge_tab)}")
        try:  # the Board shows one Slate shape row per game; this sync may have changed the slate
            console.print(f"[green]OK[/green] {size_slate_shape(client)}")
        except SheetsError as e:
            console.print(f"[yellow]Board slate rows not resized:[/yellow] {e}")
    except (SheetsError, OSError, ValueError, KeyError) as e:
        console.print(f"[yellow]Edge Finder tab not written:[/yellow] {e}")


def _write_lineup_sim(
    cfg: Config, ctx: SyncContext, client: SheetsClient | None = None, *, fixed_lines: bool = False
) -> None:
    """After an edge sync: simulate every built lineup on Lineups and write Median / p90 / P(cash) / P(GPP)
    and the portfolio line (`sheet_lineup_sim`). It reads the Lineups names and Results' typed `Cash Line`
    (read only), writes only its own columns on Lineups, and a failure only says so: the rest of the sync
    stands."""
    import time

    started = time.perf_counter()
    try:
        from dfs import injury_beneficiaries as ib
        from dfs.edge_finder import PLAYERS_FILE
        from dfs.edge_finder import output_dir as edge_finder_dir

        edge = store.load_current("edge")
        try:
            players = pd.read_csv(edge_finder_dir() / PLAYERS_FILE, usecols=["Id", "GsisId"])
            gsis_by_id = dict(zip(players["Id"], players["GsisId"], strict=True))
        except (OSError, ValueError):
            gsis_by_id = {}
        try:
            depth_rows = ib.latest_depth(store.load_current("nflverse_depth"), None)
        except FileNotFoundError:
            depth_rows = None
        outcome = write_lineup_sim(
            client or SheetsClient(cfg.google_sheets),
            cfg.lineups.builder_tab,
            header_row=LINEUPS_NAME_BLOCKS[0][0] - 1,
            name_blocks=LINEUPS_NAME_BLOCKS,
            header_repeats_at=[start - 1 for start, _ in LINEUPS_NAME_BLOCKS[1:]],
            edge=edge,
            depth_rows=depth_rows,
            gsis_by_id={k: v for k, v in gsis_by_id.items() if isinstance(v, str)},
            results_tab=cfg.results.tab,
            week=ctx.week,
            gpp_target=cfg.sim.gpp_target,
            lines_config=cfg.sim.lines,
            fixed_lines=fixed_lines,
            cash_record=_cash_record(),
        )
    except (SheetsError, OSError, ValueError, KeyError, FileNotFoundError) as e:
        console.print(f"[yellow]Lineup simulator not written:[/yellow] {e}")
        return
    seconds = time.perf_counter() - started
    if isinstance(outcome, LineupSimReport):
        console.print(f"[green]OK[/green] {outcome.line()} ({seconds:.1f}s)")
        try:  # the Board's Pool summary shows the same portfolio line
            write_board_portfolio(
                client or SheetsClient(cfg.google_sheets),
                outcome.portfolio,
                outcome.simulated,
                outcome.gpp_target,
                outcome.lines.cash_basis if outcome.lines else outcome.cash_line.basis,
                top_label=outcome.lines.top_label if outcome.lines else None,
            )
        except SheetsError as e:
            console.print(f"[yellow]Board portfolio line not written:[/yellow] {e}")
    else:
        console.print(f"[yellow]{outcome}[/yellow]")


def _print_live_flag_diff(
    old_edge: pd.DataFrame | None, client: SheetsClient | None = None, edge_tab: str = "EdgeRaw"
) -> None:
    """Called only from `sync --live`, after `run_sync` --
    compares EdgeRaw's Flag column from right before this sync
    (`old_edge`, read before `run_sync` ran) to right after, and prints
    the difference. `store.load_previous`/`diff_odds`'s per-snapshot
    pattern isn't reused here because "current" already means "the state
    this sync just replaced" for `old_edge`, captured before the write
    happens -- no need to reach back into raw snapshot history for it.

    Phase 6, Part 3: when `client` is given (omitted under `--no-upload`,
    where nothing should touch the live sheet), also populates the
    Board's Queue section via `write_queue_section` -- this diff used to
    only ever reach the terminal.
    """
    if old_edge is None:
        console.print(
            "\n[dim]No previous EdgeRaw snapshot to diff against -- this is the first live sync.[/dim]"
        )
        return

    try:
        new_edge = store.load_current("edge")
    except FileNotFoundError:
        return

    changes = diff_edge_flags(old_edge, new_edge)
    console.print()
    if changes.empty:
        console.print("[dim]No Flag changes since the last sync.[/dim]")
    else:
        table = Table(title="What changed since the last sync")
        table.add_column("Name")
        table.add_column("Pos")
        table.add_column("Team")
        table.add_column("Old Flag")
        table.add_column("New Flag")
        for _, row in changes.iterrows():
            table.add_row(
                row["Name"], row["Position"], row["Team"], row["OldFlag"] or "-", row["NewFlag"] or "-"
            )
        console.print(table)

    if client is not None:
        queue_changes = diff_queue_changes(old_edge, new_edge)
        try:
            result = write_queue_section(client, queue_changes, edge_tab)
            console.print(f"[green]OK[/green] {result}")
        except SheetsError as e:
            console.print(f"[yellow]Could not update the Board's Queue section:[/yellow] {e}")


def _save_sheet_lineups(cfg: Config, client: SheetsClient, *, now: datetime | None = None) -> None:
    """Save the Lineups tab's built lineups for the Week page (`week_inputs.save_sheet_lineups`: its Sunday
    check's fallback when nothing is recorded in `data/entered/` yet). Only from the live sheet in config.toml
    whose title names its week, so a template or test copy never overwrites it. Never fails the command that
    called it. Removal F10: the Cockpit refresh used to be the only thing that saved this, and only on a sheet
    that had the Cockpit tab."""
    from dfs import week_inputs
    from dfs.nfl_calendar import current_season
    from dfs.sheet_dk_upload import read_lineups
    from dfs.week import parse_week_from_title

    live_id = getattr(getattr(cfg, "google_sheets", None), "sheet_id", None)
    if live_id is None or getattr(getattr(client, "_cfg", None), "sheet_id", None) != live_id:
        return
    try:
        title, _url = client.describe()
        try:
            week = parse_week_from_title(title)
        except ValueError:
            return  # a title without its week (a copy before `week new` names it): nothing to file it under
        lineups = read_lineups(client, cfg.lineups.builder_tab)
        season = current_season((now or datetime.now(UTC)).date())
        week_inputs.save_sheet_lineups(lineups, season=season, week=week)
    except Exception as e:  # noqa: BLE001 - a sync or late-swap run never fails over the page's input
        console.print(f"[yellow]Lineups not saved for the Week page: {escape(str(e))}[/yellow]")


def _depth_and_gsis() -> tuple:
    """The depth chart and GSIS ids the simulator's roles are built from (None / {} when not synced)."""
    from dfs import injury_beneficiaries as ib
    from dfs.edge_finder import PLAYERS_FILE
    from dfs.edge_finder import output_dir as edge_finder_dir

    try:
        players = pd.read_csv(edge_finder_dir() / PLAYERS_FILE, usecols=["Id", "GsisId"])
        gsis_by_id = {
            i: g for i, g in zip(players["Id"], players["GsisId"], strict=True) if isinstance(g, str)
        }
    except (OSError, ValueError):
        gsis_by_id = {}
    try:
        depth_rows = ib.latest_depth(store.load_current("nflverse_depth"), None)
    except FileNotFoundError:
        depth_rows = None
    return depth_rows, gsis_by_id


def _save_bankroll_health(cfg: Config, client: SheetsClient, season: int, week: int) -> None:
    """Read the Season and Bankroll tabs for the Week page's bankroll health block (`bankroll_health.save`).
    Never fails the command; says why when the read did not work."""
    from dfs import bankroll_health

    if not bankroll_health.save(client, cfg, season=season, week=week):
        console.print(
            "[yellow]Bankroll health not read (the Season or Bankroll tab); the Week page keeps the last "
            "one.[/yellow]"
        )


def _start_stacks(client: SheetsClient) -> Callable[[], tuple] | None:
    """The Stacks arithmetic under way on a thread (`sheet_stacks.compute_ahead`), for `_refresh_stacks` to
    write when its turn comes. None (no tab, nothing synced, any trouble) leaves it to compute it there."""
    from dfs import sheet_stacks

    try:
        depth_rows, gsis_by_id = _depth_and_gsis()
        return sheet_stacks.compute_ahead(
            client, edge=store.load_current("edge"), depth_rows=depth_rows, gsis_by_id=gsis_by_id
        )
    except Exception:  # noqa: BLE001 - only a head start: `_refresh_stacks` does the whole step, and reports
        log.debug("stacks not started early", exc_info=True)
        return None


def _refresh_stacks(
    cfg: Config, client: SheetsClient, *, computed: Callable[[], tuple] | None = None
) -> None:
    """Rewrite the Stacks tab when the sheet has one (`sheet_stacks.refresh_if_present`). Never fails the
    command that called it: `dfs setup stacks` is the one that creates the tab."""
    import time

    from dfs import sheet_stacks

    try:
        edge = store.load_current("edge")
    except FileNotFoundError:
        return
    started = time.perf_counter()
    try:
        depth_rows, gsis_by_id = _depth_and_gsis()
        ok, line = sheet_stacks.refresh_if_present(
            client, cfg, edge=edge, depth_rows=depth_rows, gsis_by_id=gsis_by_id, computed=computed
        )
    except Exception as e:  # noqa: BLE001 - a sync or a new week must never fail over the Stacks tab
        ok, line = False, f"Stacks not refreshed ({e}); `dfs stacks` rebuilds it."
    if line:
        seconds = time.perf_counter() - started
        console.print(
            f"[green]OK[/green] {line} ({seconds:.0f}s)" if ok else f"[yellow]{escape(line)}[/yellow]"
        )


@app.command("stacks", short_help="Rank the slate's QB stacks by simulated upside against the field.")
def stacks_command(
    sheet_id: str = typer.Option(
        None, "--sheet-id", help="Write to a different sheet instead of config.toml's (the template, say)."
    ),
    no_sheet: bool = typer.Option(False, "--no-sheet", help="Print the ranking; write nothing."),
    refit: bool = typer.Option(
        False,
        "--refit",
        help="Refit the field model on the real standings first, and save it (about two minutes).",
    ),
    retro: bool = typer.Option(
        False,
        "--retro",
        help="Refit, then rerun the retro on the weeks with standings and save the track record the tab "
        "shows (several minutes).",
    ),
) -> None:
    """Rank every QB's stacks of one and two teammates (with and without a bring-back) by what the simulator
    thinks of them against how much of the generated field plays them, and write the `Stacks` tab where the
    sheet has one (`dfs setup stacks` creates it). Prints the same page. Before TFFB publishes ownership the
    field rate and leverage are left out. An information view: the tab shows its retro track record beside
    it."""
    from dfs import sheet_stacks, stacks_tab
    from dfs.sim import stacks_retro

    cfg = _load_config_or_exit()
    if refit or retro:
        console.print("Refitting the field model" + (" and rerunning the retro" if retro else "") + "...")
        try:
            if retro:
                stacks_retro.refit_and_save(log=lambda m: console.print(f"[dim]{escape(m)}[/dim]"))
            else:
                model = stacks_retro.refit_field_model()
                console.print(f"[green]OK[/green] field model fitted on weeks {list(model.weeks)}")
        except (OSError, ValueError, KeyError, FileNotFoundError) as e:
            console.print(f"[red]Could not refit: {escape(str(e))}[/red]")
            raise typer.Exit(code=1) from e
    try:
        edge = store.load_current("edge")
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/red] Run `dfs sync` first.")
        raise typer.Exit(code=1) from e
    client = None if no_sheet else SheetsClient(_gs_config(cfg, sheet_id))
    title, week = "(no sheet)", None
    if client is not None:
        try:
            title, url = client.describe()
            console.print(f"Sheet: [bold]{title}[/bold]\n{url}\n")
            from dfs.week import parse_week_from_title

            week = parse_week_from_title(title)
        except ValueError:
            week = None
        except SheetsError as e:
            console.print(f"[red]Sheets error:[/red] {e}")
            raise typer.Exit(code=1) from e
    depth_rows, gsis_by_id = _depth_and_gsis()
    try:
        result, live, model = sheet_stacks.compute(
            edge, depth_rows=depth_rows, gsis_by_id=gsis_by_id, week=week
        )
    except sheet_stacks.StacksUnavailable as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e
    layout = stacks_tab.build_layout(sheet_stacks.tab_inputs(result, live, model, sheet_title=title))
    from dfs import week_inputs

    week_inputs.save_stacks(layout)  # the Week page's top stacks (fail-soft)
    console.print(escape(stacks_tab.render_text(layout)))
    console.print(f"\n[dim]{result.meta['stacks']} stacks, {result.meta['seconds']:.0f}s[/dim]")
    if client is None:
        return
    try:
        if client.tab_exists(stacks_tab.STACKS_TAB):
            console.print(f"[green]OK[/green] {sheet_stacks.write_stacks(client, layout)}")
        else:
            console.print("[yellow]This sheet has no Stacks tab:[/yellow] `dfs setup stacks` creates it.")
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e


@app.command("plays", short_help="Who to play and who to avoid this week, cash and GPP (shadow).")
def plays_command(
    position: str = typer.Option(
        None, "--position", help="Only these positions, comma-separated (QB,RB,WR,TE,DST)."
    ),
    per: int = typer.Option(3, "--per", min=1, max=20, help="Calls shown per label and position."),
    week: int = typer.Option(None, "--week", help="Override the auto-detected NFL week."),
    season: int = typer.Option(None, "--season", help="Override the auto-detected NFL season."),
    no_save: bool = typer.Option(
        False, "--no-save", help="Print the calls; do not add a version to this week's record."
    ),
    inactives: bool = typer.Option(
        False,
        "--inactives",
        help="The Sunday inactives check: run `dfs sync --live` first (it recomputes the calls), then print "
        "the calls and what moved up.",
    ),
) -> None:
    """The plays model's calls (SHADOW, Plan M): for every rosterable player a cash call (CORE / PLAY /
    NEUTRAL / AVOID) and a GPP call (TARGET / LEVERAGE / NEUTRAL / FADE), each with one reason, from the
    synced slate (`data/current/edge.csv`), the simulator, our ownership, FADE, the tails study and the
    teammate bump when a starter is ruled out. Prints the top calls by position and the "new must-plays"
    (every call that moved up since the last version); every `dfs sync` recomputes them too. Saves a
    timestamped version to `data/week/inputs/<season>-wk<NN>-calls.json` (the Week page reads it in round M2).
    Nothing is written to a sheet (apart from what `--inactives`' sync writes)."""
    from dfs import plays as plays_mod
    from dfs import week_inputs
    from dfs.sources.base import SyncContext

    if inactives:
        sync(only=None, no_upload=False, week=week, season=season, live=True, sheet_id=None, props=False)
    ctx = SyncContext.current(week=week, season=season)
    try:
        if inactives:
            rec = week_inputs.load_input(plays_mod.INPUT_NAME, ctx.season, ctx.week) or {}
        else:
            _calls, rec = plays_mod.compute_live(ctx.season, ctx.week, save_record=not no_save)
    except FileNotFoundError as e:
        console.print(f"[red]{escape(str(e))}[/red] Run `dfs sync` first.")
        raise typer.Exit(code=1) from e
    if not rec.get("calls"):
        console.print("[yellow]No calls for this week yet: run `dfs sync` (or `dfs plays`).[/yellow]")
        raise typer.Exit(code=1)
    positions = (
        [p.strip().upper() for p in position.split(",") if p.strip()]
        if position
        else list(plays_mod.POSITIONS)
    )
    console.print(
        f"[bold]Week {ctx.week} calls[/bold] ({rec.get('trust', 'Shadow')}: not proven yet; "
        f"version of {rec.get('at', '?')})"
    )
    for note in rec.get("notes") or []:
        console.print(f"[dim]{escape(note)}[/dim]")
    for line in plays_mod.moved_lines(rec):
        console.print(f"[yellow]{escape(line)}[/yellow]", highlight=False)
    for line in plays_mod.top_lines(rec, per=per, positions=positions):
        console.print(escape(line), highlight=False, soft_wrap=True)


def _refresh_calls(ctx) -> None:  # noqa: ANN001 - SyncContext
    """After an edge sync: recompute the plays model's calls and add a version to this week's record
    (`plays.compute_live`). Prints one line and the new must-plays; never fails the sync."""
    from dfs import plays as plays_mod

    try:
        _calls, rec = plays_mod.compute_live(ctx.season, ctx.week)
    except Exception as e:  # noqa: BLE001 - shadow output must never stop a sync
        console.print(f"[yellow]Calls not refreshed: {escape(str(e))}[/yellow]")
        return
    moved = rec.get("moved_up") or []
    console.print(
        f"[green]OK[/green] calls (shadow): {len(rec.get('calls') or [])} players"
        + (f", {len(moved)} moved up since the last version" if moved else "")
        + " (`dfs plays` shows them)"
    )
    for line in plays_mod.moved_lines(rec)[1:9]:
        console.print(f"[yellow]{escape(line)}[/yellow]", highlight=False)


@app.command(
    "backtest",
    short_help="Flashback: rebuild past weeks with today's code, score them in your real contests.",
)
def backtest_command(
    weeks: str = typer.Option(
        "2,4,5,6",
        "--weeks",
        help="Comma-separated weeks to rebuild (each needs standings and a pre-lock snapshot on disk).",
    ),
    settings: Path = typer.Option(
        None,
        "--settings",
        exists=True,
        dir_okay=False,
        help="A settings TOML (builds, rules lines, named flags; see dfs.backtest_settings). Left off: "
        "today's defaults, what a plain `dfs lineups suggest` builds (with a search that runs to the end).",
    ),
    compare: Path = typer.Option(
        None,
        "--compare",
        exists=True,
        dir_okay=False,
        help="A second settings TOML to backtest on the same contests; prints the paired difference "
        "(--settings minus --compare, so name the baseline here) with standard errors and weeks won.",
    ),
    fresh: bool = typer.Option(
        False, "--fresh", help="Rebuild even where a saved run of the same code exists."
    ),
    workers: int = typer.Option(6, "--workers", min=1, max=12, help="Weeks built in parallel."),
    no_report: bool = typer.Option(False, "--no-report", help="Print the summary; write no report file."),
) -> None:
    """Would these build settings have made money? Rebuilds each week with today's code from the last pre-lock
    snapshot (no lookahead), on your pool where one was saved (`data/pools/`, written at every sync and
    `suggest`; earlier weeks use the constructed pool of the contest retro), puts the builds into the contests
    you actually entered and scores them against those contests' real fields and payouts: dollars, ROI, cash
    rate and top-1% hits beside your own lineups in the same contests. Local and read-only: no sheet, no
    DraftKings. Writes docs/research/backtest/ (gitignored) and prints a short summary. About 6 minutes for
    four weeks: the search runs to the end, so a rerun of the same settings gives the same builds."""
    from dfs import backtest as backtest_mod
    from dfs import backtest_report, backtest_settings

    try:
        week_list = sorted({int(w) for w in weeks.split(",") if w.strip()})
        chosen = [backtest_settings.load(settings)]
        if compare is not None:
            chosen.append(backtest_settings.load(compare))
            if chosen[1].name == chosen[0].name:
                chosen[1] = dataclasses.replace(chosen[1], name=f"{chosen[1].name} (baseline)")
        if not week_list:
            raise ValueError("--weeks needs at least one week")
    except (backtest_settings.SettingsError, ValueError) as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e
    for s in chosen:
        for name in s.unsupported_rules():
            console.print(
                f"[yellow]'{s.name}': the {name} rules line is not applied by the backtest.[/yellow]"
            )
    try:
        results = backtest_mod.backtest(
            week_list,
            chosen,
            fresh=fresh,
            workers=workers,
            log=lambda m: console.print(f"[dim]{escape(m)}[/dim]"),
        )
    except (OSError, ValueError, KeyError, FileNotFoundError) as e:
        console.print(f"[red]Backtest failed: {escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e
    ordered = [results[s.name] for s in chosen]
    paired = backtest_report.compare_lines(ordered[0], ordered[1]) if len(ordered) == 2 else None
    console.print()
    for r in ordered:
        for line in backtest_report.summary_lines(r):
            console.print(line, markup=False, highlight=False, soft_wrap=True)
        console.print()
    for line in paired or []:
        console.print(line, markup=False, highlight=False, soft_wrap=True)
    if not no_report:
        path = backtest_report.write_report(ordered, paired)
        console.print(f"[green]OK[/green] report written to {path}")


@odds_app.command("snapshot")
def odds_snapshot() -> None:
    """Save the current betting lines (and nothing else): no sheet, no other source. Line movement for the
    week is measured against the week's opening lines, and the odds source only shows the current slate, so
    the opening is on record only if the lines were saved before the sheet was copied: run this early in the
    week (Monday or Tuesday morning), before `dfs week new`."""
    cfg = _load_config_or_exit()
    ctx = SyncContext.current()
    result = run_sync(cfg, ["nfl_odds"], ctx, upload=False)[0]
    if not result.ok:
        console.print(f"[red]Could not save the lines:[/red] {result.error}")
        raise typer.Exit(code=1)
    console.print(f"[green]OK[/green] saved {result.rows} line(s) for week {ctx.week}.")


@odds_app.command("movement")
def odds_movement(
    top: int = typer.Option(10, "--top", "-n", help="Number of biggest moves to show."),
) -> None:
    """Diff the two most recent nfl_odds syncs and show which teams'
    lines moved the most -- what to check before re-running a full sync
    on Sunday. Needs at least two `dfs sync`/`dfs sync --only nfl_odds`
    runs this week; the first one has nothing to diff against yet."""
    try:
        previous = store.load_previous("nfl_odds")
        current = store.load_current("nfl_odds")
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(code=1) from e

    try:
        df = diff_odds(previous, current)
    except LineMovementError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(code=1) from e

    table = Table(title="Line movement since the last sync")
    for col in ("Team", "Spread", "ΔSpread", "Total", "ΔTotal", "Team Implied", "ΔImplied", "Flag"):
        table.add_column(col)
    for _, r in df.head(top).iterrows():
        table.add_row(
            r["Team"],
            f"{r['SpreadCur']:+.1f}" if pd.notna(r["SpreadCur"]) else "-",
            f"{r['SpreadDelta']:+.1f}" if pd.notna(r["SpreadDelta"]) else "-",
            f"{r['TotalCur']:.1f}" if pd.notna(r["TotalCur"]) else "-",
            f"{r['TotalDelta']:+.1f}" if pd.notna(r["TotalDelta"]) else "-",
            f"{r['TeamPointsCur']:.1f}" if pd.notna(r["TeamPointsCur"]) else "-",
            f"{r['TeamPointsDelta']:+.1f}" if pd.notna(r["TeamPointsDelta"]) else "-",
            r["Flag"] or "",
        )
    console.print(table)


@app.command()
def export(
    output: Path = typer.Option(..., "--output", "-o", help="Path to write the DK bulk-upload CSV."),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Validate paired lineups in the lineups tab and export DK's upload CSV.

    Puts the FLEX slot on the player who kicks off last (never moving a player whose game has started) and
    says what it moved."""
    cfg = _load_config_or_exit()

    try:
        salary_df = store.load_current("draftkings")
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(code=1) from e

    client = SheetsClient(cfg.google_sheets)
    try:
        rows = client.read_tab(cfg.lineups.upload_tab)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    entries = parse_entries(rows)
    if not entries:
        console.print(f"[yellow]No entries found in {cfg.lineups.upload_tab!r} (all rows blank).[/yellow]")
        raise typer.Exit(code=1)

    entries, blank = split_blank_entries(entries)
    if blank:
        noun = "entry" if len(blank) == 1 else "entries"
        console.print(f"[dim]{len(blank)} {noun} with no lineup left out (they just do not go).[/dim]")
    if not entries:
        console.print(
            f"[yellow]Every entry in {cfg.lineups.upload_tab!r} is blank: nothing to export.[/yellow]"
        )
        raise typer.Exit(code=1)

    lookup = build_salary_lookup(salary_df)
    results = [validate_entry(e, lookup, salary_cap=cfg.lineups.salary_cap) for e in entries]

    table = Table(title=f"Lineups from {cfg.lineups.upload_tab!r}")
    table.add_column("row")
    table.add_column("entry id")
    table.add_column("contest")
    table.add_column("salary")
    table.add_column("status")
    for r in results:
        if r.ok:
            table.add_row(
                str(r.entry.row_number),
                r.entry.entry_id,
                r.entry.contest_name,
                str(r.salary_total),
                "[green]ok[/green]",
            )
        else:
            table.add_row(
                str(r.entry.row_number),
                r.entry.entry_id,
                r.entry.contest_name,
                "-",
                "[red]" + "; ".join(r.errors) + "[/red]",
            )
    console.print(table)

    valid = [r.entry for r in results if r.ok]
    if valid:
        # The FLEX holds whichever of its position's players kicks off last: reorder before writing.
        try:
            valid, moved = reorder_flex(
                results, kickoffs_by_id(store.load_current("edge")), datetime.now(tz=UTC)
            )
        except FileNotFoundError:
            moved = []
            console.print(
                "[yellow]No edge data saved: the FLEX order was not checked (run `dfs sync`).[/yellow]"
            )
        for line in moved:
            console.print(f"[cyan]{line}[/cyan]")
        n = export_csv(valid, output)
        console.print(f"[green]Wrote {n} lineup(s) to {output}[/green]")

    invalid_count = len(results) - len(valid)
    if invalid_count:
        entry_word = "entry" if invalid_count == 1 else "entries"
        console.print(f"[red]{invalid_count} {entry_word} skipped due to validation errors above.[/red]")
        raise typer.Exit(code=1)


def _gs_config(cfg: Config, sheet_id: str | None):
    return cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets


def _entries_now() -> datetime:
    """The moment `entries` judges "has this game started?" at (a function so a test can replay the slate)."""
    return datetime.now(tz=UTC)


def _entries_file(cfg: Config, csv: Path | None):
    """The entries file to read (the one given, else the newest in Downloads by its header row), parsed. Says
    which it used; stops with a plain message when there is none or it is not DK's."""
    from dfs import entries as ent

    path, how = ent.resolve_entries_file(csv, Path(cfg.contests.downloads_dir).expanduser())
    if path is None:
        console.print(f"[red]{how}.[/red] Download it from DraftKings (Edit entries) or pass --csv.")
        raise typer.Exit(code=1)
    console.print(f"Entries file: [bold]{path}[/bold] ({how}).")
    try:
        return ent.read_entries_file(path)
    except (ent.EntriesFileError, OSError) as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e


@entries_app.command("fill")
def entries_fill(
    csv: Path = typer.Option(
        None,
        "--csv",
        help="Path to a DraftKings entries file (Edit entries). Left out, the newest one in your Downloads "
        "folder is used (found by its header row) and the command says which.",
    ),
    write: bool = typer.Option(
        False,
        "--write",
        help="Also write upload_<timestamp>.csv: only the entries you set that DK does not already hold.",
    ),
    output: Path = typer.Option(None, "--output", "-o", help="Where --write puts the file (default: here)."),
    again: bool = typer.Option(
        False,
        "--again",
        help="After a late swap changed a lineup: rewrite only the entries whose lineup now differs from the "
        "slots on DK Upload. Nothing else on the tab changes.",
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Read and report only: write neither the DK Upload tab nor a file."
    ),
    sheet_id: str = typer.Option(
        None, "--sheet-id", help="Use a different sheet instead of config.toml's (e.g. the template)."
    ),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Fill DraftKings' entries file from the lineups you chose on the DK Upload tab.

    You choose every entry's lineup in the tab's Lineup dropdown (L1..L20); nothing is ever assigned for you.
    The command lists each Classic main-slate entry from DK's entries file on DK Upload (Showdown and
    other-slate entries are skipped and reported), keeps every Lineup you already set (matched by Entry ID),
    writes a grey `Suggested` pick beside it by contest format (Cash-marked lineups for H2H, 50/50 and Double
    Up, GPP-marked by Top 1% for GPPs, never the same lineup twice in one contest), fills the nine slots of
    every entry you set from its lineup (FLEX = latest kickoff; a started player is never touched), and
    prints checks (a lineup twice in a contest, a GPP lineup in a cash contest, an incomplete lineup, entries
    left blank). `--write` makes the upload file."""
    from dfs import entries as ent
    from dfs import sheet_dk_upload as dku
    from dfs.lineups import DK_UPLOAD_SHEET_HEADER

    cfg = _load_config_or_exit()
    parsed = _entries_file(cfg, csv)
    client = SheetsClient(_gs_config(cfg, sheet_id))
    tab = cfg.lineups.upload_tab
    try:
        title, url = client.describe()
        console.print(f"Sheet: [bold]{title}[/bold]\n{url}\n")
        top = client.read_range(tab, "A1:1")
        header = [str(c).strip() for c in (top[0] if top else [])]
        if header[: len(DK_UPLOAD_SHEET_HEADER)] != list(DK_UPLOAD_SHEET_HEADER):
            console.print(
                f"[red]{tab!r} does not have the entries layout yet.[/red] Run `dfs setup dk-upload` "
                "(on the template first, then this sheet)."
            )
            raise typer.Exit(code=1)
        tab_rows = dku.read_tab_rows(client, tab)
        lineups = dku.read_lineups(client, cfg.lineups.builder_tab)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    plan = ent.plan_fill(parsed, tab_rows, lineups, now=_entries_now(), again=again)
    for reason, n in plan.skipped.items():
        console.print(f"[yellow]Skipped {n} entr{'y' if n == 1 else 'ies'}: {reason}.[/yellow]")
    if not plan.rows:
        console.print("[yellow]No Classic main-slate entries in this file: nothing to fill.[/yellow]")
        raise typer.Exit(code=0)
    listed = {r.entry.entry_id for r in plan.rows}
    kept = [t for t in tab_rows.values() if t.entry_id not in listed]
    if len(plan.rows) + len(kept) > dku.LAST_ROW - dku.FIRST_ROW + 1:
        console.print(f"[red]{len(plan.rows) + len(kept)} entries do not fit DK Upload's rows.[/red]")
        raise typer.Exit(code=1)
    if kept:
        console.print(
            f"[yellow]{len(kept)} row(s) on {tab!r} are not in this entries file; they stay as they are "
            "and are not uploaded.[/yellow]"
        )

    console.print(f"\n[bold]{escape(plan.summary)}[/bold]")
    for line in plan.flex_notes:
        console.print(f"[cyan]{escape(line)}[/cyan]")
    for line in plan.checks:
        console.print(f"[yellow]- {escape(line)}[/yellow]")
    changed = [r for r in plan.rows if r.changed]
    to_upload = ent.upload_entries(plan)
    held = plan.unchanged_at_dk
    console.print(
        f"{len(to_upload)} to upload ({held} set entr{'y' if held == 1 else 'ies'} already hold their "
        "lineup at DK)."
    )

    if dry_run:
        console.print("[dim]Dry run: nothing was written.[/dim]")
        return
    try:
        if again:
            console.print(dku.write_changed_slots(client, tab, changed, tab_rows))
        else:
            console.print(dku.write_tab_rows(client, tab, dku.tab_grid(plan.rows, kept), len(tab_rows)))
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    if write:
        if not to_upload:
            console.print("[yellow]Nothing to upload: no entry you set differs from what DK holds.[/yellow]")
            return
        path = output or Path(f"upload_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
        n = export_csv(to_upload, path)
        console.print(
            f"[green]Wrote {n} entr{'y' if n == 1 else 'ies'} to {path}[/green]; upload it at DraftKings."
        )


@entries_app.command("record")
def entries_record(
    csv: Path = typer.Option(
        None,
        "--csv",
        help="Path to DraftKings' entries file (Edit entries), downloaded after you entered. Left out, the "
        "newest one in your Downloads folder is used (found by its header row); with none, the Lineups tab "
        "is read.",
    ),
    from_sheet: bool = typer.Option(
        False, "--from-sheet", help="Read the Lineups tab even when an entries file is in Downloads."
    ),
    sheet_id: str = typer.Option(None, "--sheet-id", help="Read a different sheet instead of config.toml's."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print the record; write no file."),
    h2h: H2hKind = typer.Option(
        None,
        "--h2h",
        help="This week's H2Hs: ones you posted, joined, or both (the ledger's H2H line). Left out at a "
        "terminal with H2H entries, it asks once; never when piped.",
    ),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Record what you entered this week, at lock: every lineup, its contest(s), and which Suggested build it
    came from (8 or more of its 9 players in one saved build of the week, any round) or "own".

    Reads DK's entries file (download it from DraftKings' Edit entries after you have entered; Classic
    main-slate entries only) or, with none, the Lineups tab (lineups only: the tab does not know the
    contests). Writes `data/entered/<season>-wk<NN>.json`. Recording again after late swap is the normal
    path: it replaces the record with the final lineups, says what changed lineup by lineup, and keeps every
    version in `<season>-wk<NN>.history.jsonl` beside it (append-only), so the lineups from before lock are
    kept. A file downloaded after lock reads too (DK marks a locked player `(LOCKED)` and shows no kickoff
    for a game under way). `dfs week close` warns when the week has none, and its cash post-mortem compares
    the entered cash lineup to the nearest build. Never writes a sheet."""
    from dfs import entered
    from dfs import entries as ent
    from dfs import sheet_dk_upload as dku
    from dfs.nfl_calendar import current_season

    cfg = _load_config_or_exit()
    client = SheetsClient(_gs_config(cfg, sheet_id))
    try:
        title, url = client.describe()
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    week, season = _suggest_week(title), current_season()
    console.print(f"Sheet: [bold]{title}[/bold] (Week {week})\n{url}\n")
    previous = entered.load(season, week)  # the record this one replaces, if the week has one

    path = None
    if not from_sheet:
        path, how = ent.resolve_entries_file(csv, Path(cfg.contests.downloads_dir).expanduser())
        if path is None and csv is None:
            console.print(f"[yellow]{how}: reading the Lineups tab instead (no contests).[/yellow]")
        elif path is None:
            console.print(f"[red]{how}.[/red]")
            raise typer.Exit(code=1)
    if path is not None:
        console.print(f"Entries file: [bold]{path}[/bold]")
        try:
            parsed = ent.read_entries_file(path)
        except (ent.EntriesFileError, OSError) as e:
            console.print(f"[red]{escape(str(e))}[/red]")
            raise typer.Exit(code=1) from e
        found = entered.file_week(parsed.players)
        synced = entered.synced_rows()
        if found is None and entered.on_synced_slate(parsed.players, synced):
            # after lock DK shows "Final" / "In Progress" for every kickoff: its player ids are this week's
            found = (season, week)
            console.print(
                "[dim]The file shows no kickoff times (games under way): its players are this week's synced "
                "slate, so it is this week's.[/dim]"
            )
        if found != (season, week):
            seen = f"Week {found[1]} of {found[0]}" if found and found[1] else "no week"
            console.print(
                f"[red]{path.name} is for {seen}, not Week {week} of {season}.[/red] Download this week's "
                "entries file from DraftKings (Edit entries), or pass --csv / --from-sheet."
            )
            raise typer.Exit(code=1)
        kept, skipped = ent.classify_entries(parsed)
        lineups = entered.from_entries(kept, parsed.players)
        record = entered.make_record(
            season,
            week,
            f"entries file {path.name}",
            lineups,
            skipped=skipped,
            blank=entered.blank_entries(kept),
            skipped_fees=ent.skipped_fees(parsed),
            h2h=_h2h_answer(h2h, ent.has_h2h(kept), season, week),
            first_kickoff=entered.first_kickoff(parsed.players, synced, previous),
        )
    else:
        try:
            sheet = dku.read_lineups(client, cfg.lineups.builder_tab)
        except SheetsError as e:
            console.print(f"[red]Sheets error:[/red] {e}")
            raise typer.Exit(code=1) from e
        record = entered.make_record(
            season,
            week,
            f"Lineups tab of {title}",
            entered.from_sheet(sheet),
            first_kickoff=entered.first_kickoff([], entered.synced_rows(), previous),
        )
    if not record.lineups:
        console.print("[yellow]No entered lineup found: nothing to record.[/yellow]")
        raise typer.Exit(code=1)
    for line in entered.summary_lines(record):
        console.print(escape(line), highlight=False, soft_wrap=True)
    if previous is not None:
        # recording again (after late swap, the normal path): the final lineups replace the record, the
        # earlier one stays in the history beside it
        when = "after lock" if record.after_lock else "before lock"
        console.print(
            f"\nReplaces the record of {escape(previous.recorded_at)} ({len(previous.lineups)} lineup(s), "
            f"{'after' if previous.after_lock else 'before'} lock) with these, recorded {when}. What changed:"
        )
        diff = entered.changes(previous, record)
        for line in diff or ["  nothing: the same lineups"]:
            console.print(escape(line), highlight=False, soft_wrap=True)
    if dry_run:
        console.print("[dim]Dry run: nothing was written.[/dim]")
        return
    out = entered.save(record)
    console.print(f"[green]Recorded to {out}[/green]")
    if previous is not None:
        console.print(f"[dim]Every version is kept in {entered.history_path(out).name} (append-only).[/dim]")
    _save_ledger(cfg, season, week, through=week - 1, record=record)


class H2hKind(StrEnum):
    posted = "posted"
    joined = "joined"
    both = "both"


def _h2h_answer(given: H2hKind | None, has_h2h: bool, season: int, week: int) -> str:
    """`--h2h`, else the answer saved for the week, else (a terminal and H2H entries only) one question.
    Never asks when piped: an unanswered week is ""."""
    from dfs import entered
    from dfs.prompt_missing import interactive

    if given is not None:
        return given.value
    saved = entered.load(season, week)
    if saved is not None and saved.h2h:
        return saved.h2h
    if not has_h2h or not interactive():
        return ""
    try:
        answer = typer.prompt(
            "This week's H2Hs: did you post them, join them, or both? "
            "(posted / joined / both, Enter to skip)",
            default="",
            show_default=False,
        )
    except (typer.Abort, KeyboardInterrupt):
        return ""
    answer = answer.strip().lower()
    return answer if answer in entered.H2H_CHOICES else ""


def _save_ledger(
    cfg: Config,
    season: int,
    week: int,
    *,
    through: int,
    record=None,  # noqa: ANN001 - entered.EnteredRecord
    budget: float | None | bool = False,
) -> None:
    """The week input `ledger` (`ledger.payload`, the log through Week `through`) saved under `week` for the
    Week page. `budget=False` reads the Bankroll tab's Weekly Budget. Fail-soft: a failure prints one line."""
    try:
        from dataclasses import asdict

        from dfs import contest_plan, entered, ledger, week_inputs
        from dfs.contests import history
        from dfs.paths import CONTESTS_DIR

        log = history.read_log(CONTESTS_DIR / "contest_log.csv")
        if budget is False:
            budget = _weekly_budget_or_none(cfg)
        plan = contest_plan.tier_plan(cfg.contest_plan, budget)
        rec = record if record is not None else entered.load(season, week)
        body = ledger.payload(
            log,
            season=season,
            week=max(through, 0),
            plan=plan,
            fun_per_week=cfg.ledger.fun_per_week,
            entered=asdict(rec) if rec is not None else None,
        )
        week_inputs.save_input("ledger", body, season=season, week=week)
    except Exception as e:  # noqa: BLE001 - the ledger never fails the command
        console.print(f"[yellow]The ledger was not saved for the Week page ({escape(str(e))}).[/yellow]")


def _weekly_budget_or_none(cfg: Config) -> float | None:
    """The Bankroll tab's Weekly Budget on config's sheet; None when it cannot be read."""
    try:
        from dfs.sheet_stakes import _cell
        from dfs.week import BANKROLL_WEEKLY_BUDGET_CELL

        return _cell(SheetsClient(cfg.google_sheets), cfg.bankroll.tab, BANKROLL_WEEKLY_BUDGET_CELL)
    except Exception:  # noqa: BLE001
        return None


@entries_app.command("print")
def entries_print(
    csv: Path = typer.Option(
        None,
        "--csv",
        help="Path to a DraftKings entries file. Left out, the newest one in your Downloads folder is used "
        "(found by its header row) and the command says which.",
    ),
    output: Path = typer.Option(
        None, "--output", "-o", help="Where to write the file (default: dk_lineups_<timestamp>.csv here)."
    ),
    sheet_id: str = typer.Option(None, "--sheet-id", help="Read a different sheet instead of config.toml's."),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Print every lineup on the Lineups tab in DraftKings' `Name (ID)` slot format, and write it to a file.

    For when you pair lineups to contests yourself. One row per built lineup: CalPts, ProjPts and the summed
    Own% first, then QB RB RB WR WR WR TE FLEX DST as `Name (ID)` using the ids in the entries file's own
    player table (FLEX = latest kickoff). It needs no entry pairing and never writes to a sheet. A player
    whose game has started is flagged and left where he is."""
    from dfs import entries as ent
    from dfs import sheet_dk_upload as dku

    cfg = _load_config_or_exit()
    parsed = _entries_file(cfg, csv)
    if parsed.kind != "classic":
        console.print("[red]That is a Showdown entries file: only Classic lineups are printed.[/red]")
        raise typer.Exit(code=1)
    client = SheetsClient(_gs_config(cfg, sheet_id))
    try:
        title, url = client.describe()
        console.print(f"Lineups from: [bold]{title}[/bold]\n{url}\n")
        lineups = dku.read_lineups(client, cfg.lineups.builder_tab)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    rows = ent.print_rows(lineups, parsed.players, _entries_now())
    if not rows:
        console.print("[yellow]No lineup has any name typed in it yet.[/yellow]")
        raise typer.Exit(code=1)
    console.print(" | ".join(ent.PRINT_HEADER))
    for r in rows:
        console.print(" | ".join(r.as_record()), markup=False, highlight=False, soft_wrap=True)
    path = output or Path(f"dk_lineups_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
    n = ent.write_print_csv(rows, path)
    console.print(f"\n[green]Wrote {n} lineup(s) to {path}[/green] (ids from {parsed.path.name}).")


@lineups_app.command("clear")
def lineups_clear(
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip the confirmation prompt."),
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Clear a different sheet instead of config.toml's -- e.g. a fresh weekly "
        "copy or the canonical template, before pointing config.toml at it.",
    ),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Clear last week's typed-in lineup data (Lineups/Player Pool name
    columns, DK Upload) so the sheet's ready for a new week.

    Formulas and formatting (including conditional formatting) are left
    untouched -- only the typed values a human enters while building
    lineups get cleared. Run this once per new weekly sheet copy, before
    rebuilding lineups for that week.
    """
    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    console.print(f"About to clear last week's lineup data from: [bold]{title}[/bold]\n{url}\n")
    console.print(
        f"  - {cfg.lineups.builder_tab}: Name column\n"
        f"  - {cfg.lineups.player_pool_tab}: Name column\n"
        f"  - {cfg.lineups.upload_tab}: all data\n"
    )
    if not yes and not typer.confirm("Proceed?"):
        console.print("Cancelled.")
        raise typer.Exit(code=0)

    try:
        summary = clear_previous_week(
            client,
            lineups_tab=cfg.lineups.builder_tab,
            player_pool_tab=cfg.lineups.player_pool_tab,
            dk_upload_tab=cfg.lineups.upload_tab,
        )
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    for line in summary:
        console.print(f"[green]OK[/green] {line}")


def _sheet_cell(rows: list[list[str]], index: int) -> str:
    """`rows` is a `read_range` result (0-indexed from the range's first
    row); a blank cell can come back as a missing trailing row OR an empty
    inner list depending on where it falls in the range, so both need
    guarding, not just an IndexError on `rows[index]`."""
    if index < 0 or index >= len(rows):
        return ""
    row = rows[index]
    return row[0] if row else ""


class SwapGoal(StrEnum):
    """Which probability `dfs lineups late-swap` ranks swaps by (the simulator's change in it)."""

    cash = "cash"
    gpp = "gpp"


class SuggestRank(StrEnum):
    """What `dfs lineups suggest` ranks GPP candidates by (`lineup_suggest.RANKS`)."""

    top1 = "top1"
    share = "share"


class SuggestOnly(StrEnum):
    """`dfs lineups suggest --iterate --only`: the kind of build a rerun searches (the other stays as is)."""

    cash = "cash"
    gpp = "gpp"


assert tuple(r.value for r in SuggestRank) == RANKS  # one list of ranks, spelled once in the suggest module


class SwapMetric(StrEnum):
    """What `dfs lineups late-swap` ranks by (`late_swap_search.METRICS`); never Leverage."""

    CalPts = "CalPts"
    ProjPts = "ProjPts"
    AggPts = "AggPts"


assert tuple(m.value for m in SwapMetric) == METRICS  # one list of metrics, spelled once in the search module

# Per lineup, how long the full re-fill may search before it reports the best it has (it takes well under a
# second at nine open slots, so this only ever guards against a freak input).
LATE_SWAP_TIME_LIMIT_SECONDS = 10.0


def _read_player_pool_names(client: SheetsClient, player_pool_tab: str) -> set[str]:
    """Every name currently in Player Pool's position blocks (the sheet's own computed pool: EdgeRaw's Pool
    ticks), found under the header called `Name`, never at a fixed letter."""
    header = client.read_range(player_pool_tab, f"A{PLAYER_POOL_HEADER_ROW}:{PLAYER_POOL_HEADER_ROW}")
    header = header[0] if header else []
    if "Name" not in header:
        return set()
    letter = column_letter(header.index("Name"))
    first = PLAYER_POOL_NAME_BLOCKS[0][0]
    last = PLAYER_POOL_NAME_BLOCKS[-1][1]
    rows = client.read_range(player_pool_tab, f"{letter}{first}:{letter}{last}")
    names = set()
    for start, end in PLAYER_POOL_NAME_BLOCKS:
        for row in rows[start - first : end - first + 1]:
            if row and row[0].strip():
                names.add(row[0].strip())
    return names


def _late_swap_sim_setup(
    cfg: Config,
    client: SheetsClient,
    edge: pd.DataFrame,
    goal: str | None,
    now: datetime,
    *,
    fixed_lines: bool = False,
):
    """What the simulator needs to score late-swap candidates and Suggested builds: every player's
    `PlayerSpec` and the lines to score against (`sim_inputs.resolve_lines`): the field's, which move with the
    slate, or (`fixed_lines`, or before ownership publishes) the fixed cash line (the median of every typed
    Cash Line in Results this season, read only) and GPP target. None, with a note, when anything is missing:
    the swaps are then shown and ranked by projection alone."""
    from dfs import injury_beneficiaries as ib
    from dfs.edge_finder import PLAYERS_FILE
    from dfs.edge_finder import output_dir as edge_finder_dir
    from dfs.late_swap_sim import SimSettings
    from dfs.sim_inputs import build_specs, cash_line_from_results, resolve_lines

    try:
        try:
            players = pd.read_csv(edge_finder_dir() / PLAYERS_FILE, usecols=["Id", "GsisId"])
            gsis_by_id = {
                i: g for i, g in zip(players["Id"], players["GsisId"], strict=True) if isinstance(g, str)
            }
        except (OSError, ValueError):
            gsis_by_id = {}
        try:
            depth = ib.latest_depth(store.load_current("nflverse_depth"), None)
        except FileNotFoundError:
            depth = None
        rows = client.read_range(cfg.results.tab, "A1:J40")
        week = SyncContext.current(week=None, season=None).week
        cash = cash_line_from_results(rows[0] if rows else [], rows[1:], before_week=week)
        specs = build_specs(edge, depth, gsis_by_id)
        lines = resolve_lines(edge, specs, cash, cfg.sim.gpp_target, cfg.sim.lines, fixed_lines=fixed_lines)
    except (SheetsError, OSError, ValueError, KeyError) as e:
        console.print(f"[yellow]Simulator unavailable ({e}): swaps are ranked by projection only.[/yellow]")
        return None
    console.print(
        f"Simulator: {lines.note} "
        + (
            f"swaps ranked by change in P({goal})."
            if goal
            else "swaps ranked by P(cash) or P(GPP) as each lineup's Cash/GPP marker says (a lineup with no "
            "marker is cash only while none is marked Cash)."
        )
        + "\n"
    )
    return specs, SimSettings(
        cash_line=lines.cash_line,
        gpp_target=lines.gpp_target,
        goal=goal,
        field=lines.field,
        lines=lines,
    )


LATE_SWAP_STALE_MINUTES = 30


def _late_swap_news(edge: pd.DataFrame, *, now: datetime, refresh: bool) -> tuple[pd.DataFrame, list]:
    """Say how old the sync's injury status is, and with `--refresh-injuries` lay ESPN's game-day feed over it
    (`late_swap_news`): escalations only, each printed with its time. A failed fetch is a warning."""
    from dfs import late_swap_news as news

    path = store.current_dir() / "edge.csv"
    if path.exists():
        age = news.age_minutes(datetime.fromtimestamp(path.stat().st_mtime, UTC), now)
        stale = age > LATE_SWAP_STALE_MINUTES
        console.print(
            f"Injury status (Avail) is from the last sync, {age:.0f} min ago."
            + (
                " [yellow]That is stale for the late window: run `dfs sync --live` or add "
                "`--refresh-injuries`.[/yellow]"
                if stale and not refresh
                else ""
            )
        )
    if not refresh:
        return edge, []
    try:
        feed = news.fetch_news()
    except news.NewsError as e:
        console.print(f"[yellow]Could not read ESPN's injuries ({e}); using the sync's Avail.[/yellow]")
        return edge, []
    edge, changes = news.apply_news(edge, feed)
    console.print(f"ESPN injuries read now: {len(changes)} change(s) to Avail.")
    try:  # the news change log (`data/news/changes.csv`, no sheet): a failure is a warning
        from dfs import news_store

        news_store.log_espn(edge, changes, at=now)
    except Exception as e:  # noqa: BLE001 - the log must never fail a late-swap run
        console.print(f"[yellow]News change log not updated: {escape(str(e))}[/yellow]")
    for c in changes[:25]:
        when = f" ({news.age_minutes(c.updated, now):.0f} min old)" if c.updated else ""
        console.print(
            escape(f"  {c.name}: {c.before or '-'} -> {c.after}{when}  {c.note[:90]}"), highlight=False
        )
    return edge, changes


def _chalk_warnings(edge: pd.DataFrame, built: list[tuple[list[str], str]], now: datetime) -> None:
    """Heavy chalk (projected Own%) in none of the built cash lineups, or none of the GPP ones, and whose game
    has not kicked off: a warning only (`chalk_watch`). A blank marker counts as cash only while no lineup
    is marked Cash (`resolve_goal`)."""
    from dfs import chalk_watch as cw
    from dfs.kickoff import parse_kickoff

    kicked = {
        str(n)
        for n, g in zip(edge["Name"], edge.get("GameStart", pd.Series("", index=edge.index)), strict=True)
        if (k := parse_kickoff(g)) is not None and k <= now
    }
    cash_col, cash_bar = cw.cash_column(edge)  # CashOwn where published, else projected Own%
    gpp_bar = small_slate.column_cut(edge, "Own%", cw.GPP_PROJECTED_OWN)  # a small slate: its own
    for goal, column, threshold in (("cash", cash_col, cash_bar), ("gpp", "Own%", gpp_bar)):
        sets = [names for names, g in built if g == goal]
        line = cw.warning_line(
            cw.missing_chalk(edge, sets, threshold=threshold, started=kicked, column=column),
            kind=goal,
        )
        if line:
            console.print(escape(line.replace("your gpp", "your GPP")), style="yellow", highlight=False)
    _lineup_set_warnings(built)


def _lineup_set_warnings(built: list[tuple[list[str], str]]) -> None:
    """Players in more than half of the built lineups (`lineup_watch`): a warning only."""
    from dfs import lineup_watch as lw

    line = lw.overuse_line(lw.overused([names for names, _ in built]))
    if line:
        console.print(escape(line), style="yellow", highlight=False)


def _save_late_swap(
    results: list[late_swap_store.LineupResult],
    news_changes: list,
    *,
    now: datetime,
    refreshed: bool,
    field_source: str = late_swap_store.FIELD_PROJECTED,
) -> None:
    """Keep this run for the Week page (`late_swap_store`). A failed save is a warning, never an error."""
    saved = late_swap_store.Saved(
        saved_at=now,
        refreshed_injuries=refreshed,
        field_source=field_source,
        lineups=tuple(results),
        news=tuple(
            late_swap_store.NewsItem(
                name=c.name,
                before=c.before or "",
                after=c.after,
                note=(c.note or "")[:120],
                updated=c.updated.isoformat() if c.updated else "",
            )
            for c in news_changes
        ),
    )
    try:
        late_swap_store.save(saved)
    except OSError as e:
        console.print(f"[yellow]Could not save this run for the Week page: {escape(str(e))}[/yellow]")


FIELD_HELP = (
    "Score swaps against the REAL field of a live contest: the standings export you downloaded by hand after "
    "the 1 pm lock (DraftKings > the contest > export full standings). Pass a file (repeat for a Double Up "
    "and a GPP), or `auto` for the newest live exports in your Downloads folder (this week's, found by their "
    "content; the entries file there says each contest's format). Without it, swaps are scored against the "
    "projected-ownership line."
)


STATE_HELP = (
    "Where the games' state comes from. `live` (the default once a game has started): every started "
    "player's points so far from ESPN's public box scores (no download from DraftKings), swaps scored "
    "against the projected-ownership line on that state: the games already played are known, the rest "
    "simulated. If ESPN cannot be read it says so loudly and scores on projections alone. `projected`: "
    "ignore the games played (the old default). --field replaces it with the real contest export."
)


class SwapState(StrEnum):
    """Where late swap gets the games' state from."""

    live = "live"
    projected = "projected"


def _field_files(cfg: Config, edge: pd.DataFrame, field: list[str] | None) -> list:
    """The live contest exports named by `--field` (`auto`, or one or more files), parsed. Says which files it
    used and why it passed over any it did not. An unreadable file is a warning: the run falls back to the
    projected field."""
    from dfs import entries as ent
    from dfs import late_swap_field as lsf
    from dfs.contests import standings as standings_mod
    from dfs.kickoff import format_et

    downloads = Path(cfg.contests.downloads_dir).expanduser()
    entries_path, _ = ent.resolve_entries_file(None, downloads)
    formats = lsf.entry_formats(entries_path) if entries_path is not None else {}
    files: list = []
    if [f.strip().lower() for f in field] == ["auto"]:
        kickoffs = [k for k in lsf.kickoffs_from_edge(edge).values() if k is not None]
        files, notes = lsf.find_auto(
            downloads, first_kickoff=min(kickoffs) if kickoffs else None, formats=formats
        )
        for note in notes:
            console.print(f"[dim]field: {escape(note)}[/dim]")
        if not files:
            console.print(
                f"[yellow]--field auto: no live standings export for this week in {escape(str(downloads))}; "
                "using the projected field.[/yellow]"
            )
    else:
        for raw in field:
            try:
                files.append(lsf.read_field(Path(raw).expanduser(), formats=formats))
            except (standings_mod.StandingsError, OSError, ValueError) as e:
                console.print(f"[yellow]--field {escape(raw)}: {escape(str(e))}[/yellow]")
    for f in files:
        kind = {"cash": "Double Up", "gpp": "GPP", "unknown": "format unknown"}[f.kind]
        when = f", downloaded {format_et(f.exported_at)}" if f.exported_at else ""
        console.print(
            f"Field file: {escape(f.label)} ({kind}, {f.entrants:,} lineups{when}) from {escape(f.origin)}"
        )
    return files


def _scores_lines(cfg: Config, specs: dict, edge: pd.DataFrame, now: datetime):
    """`(lines, None)`: the lines from the projected field plus ESPN's live box scores
    (`late_swap_field.build_scores_lines`); or `(None, why)` when ESPN cannot be read or no projected
    ownership is out yet. The caller says so loudly and scores on projections alone."""
    from dfs import late_swap_field as lsf
    from dfs import live_scores

    dates = live_scores.kickoff_dates(lsf.kickoffs_from_edge(edge).values())
    try:
        scores = live_scores.fetch_scores(dates)
    except live_scores.ScoresError as e:
        return None, f"ESPN's scores could not be read ({e})"
    try:
        live = lsf.build_scores_lines(scores, specs, edge, now, cfg.sim.lines)
    except (ValueError, KeyError) as e:
        return None, str(e)
    console.print(f"{live.source}: {scores.describe()}")
    for note in live.notes:
        console.print(f"[yellow]scores: {escape(note)}[/yellow]")
    console.print()
    return live, None


def _live_scores_failed(why: str) -> str:
    """Say loudly that the run lost its game state, and return what the saved run records as the field."""
    console.print(
        f"[bold red]LIVE SCORES UNAVAILABLE: {escape(why)}.[/bold red]\n"
        "[bold red]The swaps below are scored on PROJECTIONS ONLY: the games already played are not "
        "counted, so being behind or ahead does not change them.[/bold red]\n"
    )
    return f"{late_swap_store.FIELD_PROJECTED} (live scores unavailable: {why})"


def _any_game_started(edge: pd.DataFrame, now: datetime) -> bool:
    if "GameStart" not in edge.columns:
        return False
    started, _ = games_state(edge["GameStart"], now, GAMES_FINISHED_AFTER_HOURS)
    return started


def _live_lines(files: list, specs: dict, edge: pd.DataFrame, now: datetime):
    """The live-field lines (`late_swap_field.build_live_lines`) for the parsed `files` or None."""
    from dfs import late_swap_field as lsf
    from dfs.contests import history
    from dfs.paths import CONTESTS_DIR

    log = None
    try:
        log = history.typed(history.read_log(CONTESTS_DIR / "contest_log.csv"))
    except (OSError, ValueError, KeyError, history.HistoryError):
        pass
    try:
        live = lsf.build_live_lines(files, specs, edge, now, cash_fraction=lsf.default_cash_fraction(log))
    except (ValueError, KeyError) as e:
        console.print(
            f"[yellow]Live field unavailable ({escape(str(e))}): using the projected field.[/yellow]"
        )
        return None
    console.print(f"{live.source}")
    for note in live.notes:
        console.print(f"[yellow]field: {escape(note)}[/yellow]")
    console.print()
    return live


class _PaidShares:
    """The share of the field paid in the GPPs a lineup is in (`late_swap_position.paid_share`): its contests
    from the week's entered record, their payouts from the contest log; both read once, when first asked."""

    def __init__(self, now: datetime):
        self.now, self.log, self.entered, self.read = now, None, [], False

    def of(self, names: list[str]) -> float:
        from dfs import late_swap_position as lsp
        from dfs.nfl_calendar import current_season
        from dfs.player_join import normalize_name

        if not self.read:
            self.read = True
            self._load()
        mine = {normalize_name(n) for n in names if n}
        best = max(
            self.entered,
            key=lambda lu: len(mine & {normalize_name(n) for n in lu.names}),
            default=None,
        )
        # the lineup as entered, up to two late swaps ago
        if best is None or len(mine & {normalize_name(n) for n in best.names}) < 7:
            contests = []
        else:
            contests = [c.name for c in best.contests if c.format in lsp.GPP_FORMATS]
        return lsp.paid_share(contests, self.log, current_season(self.now.date()))

    def _load(self) -> None:
        from dfs import entered
        from dfs.contests import history
        from dfs.nfl_calendar import current_season, current_week
        from dfs.paths import CONTESTS_DIR

        try:
            self.log = history.typed(history.read_log(CONTESTS_DIR / "contest_log.csv"))
        except (OSError, ValueError, KeyError, history.HistoryError):
            pass
        record = entered.load(current_season(self.now.date()), current_week(self.now.date()))
        self.entered = list(record.lineups) if record is not None else []


def _run_late_swap(
    cfg: Config,
    *,
    top: int,
    metric: str,
    all_players: bool,
    now: datetime,
    client: SheetsClient | None = None,
    goal: str | None = None,
    fixed_lines: bool = False,
    refresh_injuries: bool = False,
    field: list[str] | None = None,
    state: str | None = None,
) -> None:
    """Everything `dfs lineups late-swap` does. `now` is a parameter so a run can be replayed at a chosen
    point in the slate; the command passes the real clock. `goal` None reads each lineup's Cash/GPP marker
    (column A of its Total row; blank means cash only while no lineup is marked Cash); an explicit goal
    overrides every marker."""
    try:
        edge = store.load_current("edge")
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(code=1) from e

    edge, news_changes = _late_swap_news(edge, now=now, refresh=refresh_injuries)
    news_by_name = {c.name: c for c in news_changes}

    client = client or SheetsClient(cfg.google_sheets)
    try:
        title, url = client.describe()
        last_row = LINEUPS_NAME_BLOCKS[-1][1]
        raw = client.read_range(cfg.lineups.builder_tab, f"A2:A{last_row}")
        pool_names = _read_player_pool_names(client, cfg.lineups.player_pool_tab)
        markers = lineup_types(client, cfg.lineups.builder_tab, LINEUPS_NAME_BLOCKS)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    console.print(f"Checking lineups in: [bold]{title}[/bold]\n{url}\n")
    console.print(f"Projection: {projection_note(metric)}.")
    from dfs.suggest_state import frame_note

    field_files = _field_files(cfg, edge, field) if field else []
    if field_files:  # real ownership (the GPP export's, else the only one) replaces the projected Own%
        from dfs import late_swap_field as lsf

        ownership_file = next((f for f in field_files if f.kind == "gpp"), field_files[0])
        edge = lsf.overlay_ownership(edge, lsf.real_ownership(ownership_file.standings, list(edge["Name"])))
    raw_edge = edge  # before the rules box's frame: `_live_lines` reads the slate as synced
    frame, frame_notes = read_my_frame(client, edge, metric)  # the rules box's Adjust / Ownership lines
    edge = frame.edge
    if frame:
        console.print(frame_note(frame))
    for note in frame_notes:
        console.print(f"[yellow]{escape(note)}[/yellow]")
    console.print()
    pool = swap_pool(edge, now=now, metric=metric, pool_names=pool_names, all_players=all_players)
    scope = "your Player Pool plus the rosterable pool" if all_players else "your Player Pool"
    console.print(f"Swap candidates: {len(pool)} player(s) from {scope} whose game has not started.")
    if not pool_names and not all_players:
        console.print(
            "[yellow]Your Player Pool is empty, so there is nobody to swap in. Add players to it, or run "
            "with --all-players to search the whole rosterable pool.[/yellow]"
        )
    console.print()

    sim_setup = _late_swap_sim_setup(cfg, client, edge, goal, now, fixed_lines=fixed_lines)
    if sim_setup is not None:  # each GPP swap is labelled LEVERAGE / HOLD from Own% (real, with a --field)
        from dfs.sim_inputs import ownership_by_name

        sim_setup = (
            sim_setup[0],
            dataclasses.replace(sim_setup[1], ownership=ownership_by_name(edge) or None),
        )
    field_source = late_swap_store.FIELD_PROJECTED
    if field_files and sim_setup is not None:
        live = _live_lines(field_files, sim_setup[0], raw_edge, now)
        if live is not None:
            sim_setup = (sim_setup[0], dataclasses.replace(sim_setup[1], live=live))
            field_source = live.source
    elif field_files:
        console.print("[yellow]No simulator, so the field file is only used for Own%.[/yellow]")
    elif state == "live" and not _any_game_started(edge, now):
        console.print("[dim]Live scores: no game has started yet, so there is nothing live to read.[/dim]\n")
    elif state == "live" and sim_setup is not None:
        live, why = _scores_lines(cfg, sim_setup[0], edge, now)
        if live is not None:
            sim_setup = (sim_setup[0], dataclasses.replace(sim_setup[1], live=live))
            field_source = live.source
        else:
            field_source = _live_scores_failed(why or "unknown")
    elif state == "live":
        field_source = _live_scores_failed("no simulator, so there is nothing to score the scores with")

    any_shown = False
    from dfs.lineup_state import any_cash_mark

    cash_marked = any_cash_mark(  # among the lineups he has started: what a blank one means
        marker
        for marker, (start, _end) in zip(markers, LINEUPS_NAME_BLOCKS, strict=True)
        if any(_sheet_cell(raw, start - 2 + i).strip() for i in range(len(ROSTER_SLOTS)))
    )
    built_lineups: list[tuple[list[str], str]] = []  # (names, goal by marker)
    swap_results: list[late_swap_store.LineupResult] = []  # what the Week page shows afterwards
    paid_shares = _PaidShares(now)
    for lineup_number, (start, _end) in enumerate(LINEUPS_NAME_BLOCKS, start=1):
        # Each block IS the 9 roster rows now (ROSTER_SLOTS order) --
        # the salary-total row directly below it is no longer part of the
        # block at all (Fix 2.4) -- see weekly_reset.py's
        # LINEUPS_NAME_BLOCKS docstring.
        offset = start - 2  # `raw` starts at row 2
        names = [_sheet_cell(raw, offset + i) for i in range(len(ROSTER_SLOTS))]
        if not any(n.strip() for n in names):
            continue  # lineup not built yet
        marker = markers[lineup_number - 1]
        built_lineups.append((names, resolve_goal(None, marker, cash_marked=cash_marked)))

        statuses = lineup_slot_status(names, edge, now=now)
        if all(s.locked is True for s in statuses):
            continue  # every slot found and locked -- nothing left to decide

        any_shown = True
        table = Table(title=f"Lineup {lineup_number}")
        for col in ("Slot", "Name", "Status", "Salary", "ProjPts", "AggPts", "Avail", "Flags"):
            table.add_column(col)
        for s in statuses:
            if not s.found:
                status = "[yellow]?[/yellow]"
            elif s.locked:
                status = "[dim]LOCKED[/dim]"
            else:
                status = "[green]OPEN[/green]"
            table.add_row(
                s.slot,
                s.name or "[dim](empty)[/dim]",
                status,
                f"${s.salary:,.0f}" if pd.notna(s.salary) else "-",
                f"{s.proj_pts:.1f}" if pd.notna(s.proj_pts) else "-",
                f"{s.agg_pts:.1f}" if pd.notna(s.agg_pts) else "-",
                s.avail or "",
                s.flag or "",
            )
        console.print(table)
        for s in statuses:  # news that changed one of THIS lineup's players since the sync
            c = news_by_name.get(s.name)
            if c is not None:
                console.print(
                    escape(f"[NEWS] {c.name}: {c.before or '-'} -> {c.after}. {c.note[:100]}"),
                    style="yellow",
                    highlight=False,
                )

        state = lineup_state(statuses, edge, cap=cfg.lineups.salary_cap, metric=metric)
        lineup_goal = resolve_goal(goal, marker, cash_marked=cash_marked)
        if not goal and not marker:
            kind = "cash" if lineup_goal == "cash" else "a GPP lineup"
            why = "another lineup is marked Cash" if cash_marked else "no lineup is marked Cash"
            console.print(f"Not marked Cash or GPP: treated as {kind} ({why}).", highlight=False)
        scored = False
        lineup_specs = None
        if sim_setup is not None:
            from dfs.sim_inputs import lineup_from_names

            lineup_specs = lineup_from_names(names, sim_setup[0])
            live = sim_setup[1].live
            if live is not None and lineup_specs is not None:
                for missing in live.missing_points(lineup_specs):
                    console.print(
                        escape(
                            f"[field] {missing} has started but is not in the field export: his points so "
                            "far count as 0."
                        ),
                        style="yellow",
                        highlight=False,
                    )
            risky = [s.name for s in statuses if s.found and not s.locked and s.avail in ("Q", "D")]
            if lineup_specs is not None and risky:
                from dfs.late_swap_sim import sit_effects

                sit_settings = dataclasses.replace(sim_setup[1], goal=lineup_goal)
                for e in sit_effects(lineup_specs, risky, sit_settings):
                    console.print(
                        f"If {e.name} sits: Cash % {e.p_cash:.0%} -> {e.sit_p_cash:.0%}, "
                        f"Top 1% {e.p_gpp:.1%} -> {e.sit_p_gpp:.1%}.",
                        highlight=False,
                    )
        suggestions = suggest(
            state,
            pool,
            top=top * OVERSAMPLE if lineup_specs is not None else top,
            time_limit=LATE_SWAP_TIME_LIMIT_SECONDS,
        )
        if lineup_specs is not None:
            settings = dataclasses.replace(sim_setup[1], goal=lineup_goal)
            suggestions = attach_probabilities(suggestions, lineup_specs, sim_setup[0], settings, top=top)
            scored = True
        elif sim_setup is not None:
            console.print(
                "[dim]Probabilities skipped: this lineup is incomplete or has an unknown name.[/dim]"
            )
        position = None
        live_now = sim_setup[1].live if sim_setup is not None else None
        if scored and lineup_goal == "gpp" and live_now is not None and lineup_specs is not None:
            try:
                position = lineup_position(live_now, lineup_specs)
            except KeyError:  # a player the draws do not hold: no position, the swaps still stand
                position = None
        paid = ""
        if scored and live_now is not None and lineup_specs is not None:
            try:
                share = paid_shares.of(names) if lineup_goal == "gpp" else 0.0
                paid = paid_text(paid_standing(live_now, lineup_specs, lineup_goal, share))
            except KeyError:
                paid = ""
        if paid:
            console.print(f"Lineup {lineup_number}: {paid}.", highlight=False)
        for line in format_suggestions(
            suggestions, metric=metric, goal=lineup_goal if scored else None, position=position
        ):
            console.print(line, markup=False, highlight=False, soft_wrap=True)
        console.print()
        swap_results.append(
            late_swap_store.summarize(
                lineup_number,
                lineup_goal,
                names,
                suggestions,
                position_text(position) if position is not None else "",
                paid,
            )
        )

    _chalk_warnings(edge, built_lineups, now)
    if not any_shown:
        console.print("[dim]No lineup currently has an open (not-yet-locked) slot to check.[/dim]")
    _save_late_swap(
        swap_results, news_changes, now=now, refreshed=refresh_injuries, field_source=field_source
    )
    _save_sheet_lineups(cfg, client, now=now)


@lineups_app.command("late-swap")
def lineups_late_swap(
    top: int = typer.Option(
        3, "--top", "-n", help="How many swaps to show per kind (and per open slot for 1-for-1 swaps)."
    ),
    metric: SwapMetric = typer.Option(
        None,
        "--metric",
        help="What to rank swaps by: CalPts, ProjPts or AggPts. Default: config.toml's [projection] default "
        "(CalPts, with ProjPts where CalPts is blank).",
    ),
    all_players: bool = typer.Option(
        False,
        "--all-players",
        help="Also consider the whole rosterable pool, not only your Player Pool.",
    ),
    goal: SwapGoal = typer.Option(
        None,
        "--goal",
        help="Rank swaps by the simulator's change in P(cash) or P(GPP); both are shown. Default: each "
        "lineup's Cash/GPP marker (column A of its Total row; one with no marker is cash only while no "
        "lineup is marked Cash).",
    ),
    fixed_lines: bool = typer.Option(False, "--fixed-lines", help=FIXED_LINES_HELP),
    field: list[str] = typer.Option(None, "--field", help=FIELD_HELP),
    state: SwapState = typer.Option(None, "--state", help=STATE_HELP),
    refresh_injuries: bool = typer.Option(
        False,
        "--refresh-injuries",
        help="Lay ESPN's game-day injury feed over the last sync's Avail first (Out, IR, Doubtful and "
        "Questionable only escalate a status, never clear one), and list what changed. Use it in the late "
        "window, after news breaks.",
    ),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Check every built lineup in the Lineups tab against real kickoff
    times, then suggest what to swap: the best full re-fill of the open
    slots, the best 2-for-2 swaps and the best 1-for-1 swaps -- all within
    the $50,000 cap (locked players' salaries included), the roster slots
    (FLEX takes an RB, WR or TE), no DST against your own QB and at most one
    RB per game. Locked players never move.

    Ranked by CalPts (ProjPts where CalPts is blank; `--metric` or config.toml's
    [projection] default changes it), never Leverage. Candidates are
    players in your Player Pool whose game has not started; `--all-players`
    widens that to the rosterable pool. Only swaps that beat your current
    lineup are listed. Reads EdgeRaw locally (`store.load_current`) and the
    Lineups tab's typed Name column plus the Player Pool's names, and the
    games' live state from ESPN's box scores by default (`--state projected`
    to ignore it). It never syncs: EdgeRaw and the raw tabs are untouched
    (it saves the Lineups tab's lineups for the Week page). `dfs sync
    --live` first is optional; it is safe after kickoff (`sync_guard`).
    """
    cfg = _load_config_or_exit()
    if field and state == SwapState.live:
        raise typer.BadParameter(
            "--field and --state live both bring the games' points: use one", param_hint="--state"
        )
    # Live by default (Plan C): the late-swap retro's gain is the game state. --field brings its own state.
    resolved_state = None if field else (state or SwapState.live).value
    small = _small_slate(cfg)
    if small.line():
        console.print(small.line())
    with relaxed_rules(small.relax_rules):  # a small slate's builds hold the same rules as its swaps
        _run_late_swap(
            cfg,
            top=top,
            metric=metric.value if metric else cfg.projection.default,
            all_players=all_players,
            now=datetime.now(UTC),
            goal=goal.value if goal else None,
            fixed_lines=fixed_lines,
            refresh_injuries=refresh_injuries,
            field=field,
            state=resolved_state if resolved_state == SwapState.live.value else None,
        )


@lineups_app.command("suggest")
def lineups_suggest(
    cash: int = typer.Option(
        DEFAULT_CASH_BUILDS, "--cash", min=0, max=20, help="How many cash builds (0 for none)."
    ),
    gpp: int | None = typer.Option(
        None,
        "--gpp",
        min=0,
        max=60,
        help="How many GPP builds (0 for none): exactly this many when that many legal, different lineups "
        "exist. Left off, the rules box's Builds wanted line says how many, and with neither, two for every "
        "QB with a stack.",
    ),
    max_per_qb: int | None = typer.Option(
        None,
        "--max-per-qb",
        min=1,
        help=f"At most this many GPP builds for one QB (default {MAX_PER_QB}, or the rules box's `any QB: 3` "
        "on Max exposure; this option wins over that line, and a QB's own line, `Geno: 5`, over both). "
        "Raised just enough, with a note, when that is too few for the builds you want. Also for --iterate.",
    ),
    no_write: bool = typer.Option(
        False, "--no-write", help="Print the builds here and leave the Suggested tab alone."
    ),
    seconds: float | None = typer.Option(
        None,
        "--seconds",
        min=1.0,
        help=f"The search budget, in seconds of search work (default {TIME_LIMIT_SECONDS:g}, or "
        f"{ITERATE_TIME_LIMIT:g} for --iterate; a fresh run gives cash 40%, GPP the rest). A second is a "
        "fixed amount of search, about a real second on a Mac, so the same pool always gives the same "
        "builds. Raise it for a big pool when the run says the time limit cut it short.",
    ),
    fixed_lines: bool = typer.Option(False, "--fixed-lines", help=FIXED_LINES_HELP),
    gpp_entries: int = typer.Option(
        DEFAULT_GPP_ENTRIES,
        "--gpp-entries",
        min=2,
        help="Size of the GPP the builds are for. The duplicates each build is expected to share are read "
        "against it (shown on every GPP build; they rank only with --rank share).",
    ),
    double_up_entries: int = typer.Option(
        DEFAULT_DOUBLE_UP_ENTRIES,
        "--double-up-entries",
        min=2,
        help="Size of a double-up, for the warning on a cash build many entries are expected to share.",
    ),
    rank: SuggestRank = typer.Option(
        SuggestRank(DEFAULT_RANK),
        "--rank",
        help="What orders the GPP candidates: top1 (their Top 1% chance) or share (that chance divided by "
        "1 + the identical entries expected).",
    ),
    iterate: bool = typer.Option(
        False,
        "--iterate",
        help="Rerun around what you decided on the Suggested tab: Keep / Rebuild / Drop / Vary N on each "
        "build, the lock ticks, names you typed over a player (they count as locks) and the rules box. Kept "
        "builds are only rescored; rebuilt and new ones are searched (about 15 s). --cash / --gpp are "
        "ignored: the rules box's Builds wanted line says how many.",
    ),
    round_: int | None = typer.Option(
        None,
        "--round",
        min=1,
        help="Bring an earlier round back: its builds, locks, decisions and rules, rescored and written as a "
        "new round (the state is kept in data/suggest_state/<week>.json).",
    ),
    only: SuggestOnly | None = typer.Option(
        None,
        "--only",
        help="With --iterate: rerun only this kind of build. `cash` searches the Default cash lineup again "
        "around the rules box (what the Week page's open-spot pick runs) and leaves every GPP build as is; "
        "`gpp` leaves the cash builds as they are.",
    ),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Build complete lineups from your Player Pool and write them to the
    Suggested tab.

    The cash build (default 1) is the Default cash lineup: the top lineup by
    projection, with its core (players in 70%+ of the lineups within 1.5
    points of it) and its open spots (each with up to two single swaps, shown
    as differences). It carries a band, never a percentage ("lean: cash
    builds have cashed 14 of 25"): the band's line is the double-up line
    measured on your own contests (refitted at every `dfs week close`). GPP
    builds each hold a stack (a QB and one to three teammates of any
    position, with or without a bring-back, in several shapes: also a stack
    with a RB, a game stack, a stack with a RB and his DST and a contrarian
    stack). `--gpp N` gives N of them: every QB with a stack gets one, then
    two, before anyone gets a third, and nobody more than `--max-per-qb`; no
    player is in more than 60% of them. When the lineups found run out under
    those caps, the search runs again without the players at their cap. Only
    then does it loosen, and says so: the difference between builds from 3
    players to 2, then the 60% to 70% and 80%, never a rule you typed. The
    last line says how the builds spread over your pool. They are ranked by
    `--rank`: `top1` (the default) by the chance of reaching the Top 1% line
    (the field's average plus 63 points; with `--fixed-lines`, the fixed GPP
    target), `share` by that chance divided by 1 + the identical entries
    expected in a GPP of `--gpp-entries`. Each build shows its ownership sum
    and product and its expected duplicates either way; a cash
    build many entries of a `--double-up-entries` double-up are expected to
    share gets a warning, never a different pick. Cash builds use the Cash
    players of your pool; GPP builds may use anyone in it. Nobody OUT or IR or already kicked
    off, and every build follows the salary cap, the roster slots, no DST
    against your own QB and one RB per game. Each build differs from the
    others of its kind by at least 3 players, and FLEX (any RB, WR or TE) holds the
    latest kickoff.

    Iterate on them: set a build's decision cell (Keep, Rebuild, Drop or
    Vary N), tick the lock beside players who stay, type another name over a
    player (it counts as a lock) and fill the rules box (Always use, Never
    use, Max exposure, Stack rules, Builds wanted, Adjust, Ownership, Build
    rules), then run with `--iterate`. Every run is a round, kept in data/suggest_state/<week>.json
    with the tab's state; `--round N` brings round N back. A run without
    `--iterate` builds from scratch: its GPP builds follow the whole rules
    box (caps, `>= N` floors, Never use, Always use, stack and build rules);
    its cash build reads only the Adjust and Ownership lines (`--iterate`
    applies the others to it). A line it cannot read is printed first, in red.

    Your own lineups are never touched: copy builds in with Lineup Tools >
    Copy builds to Lineups (type 1,4,6 or all). Reads the last sync's data; run `dfs sync` (or
    `dfs sync --live`) first for the freshest picture."""
    cfg = _load_config_or_exit()
    if only is not None and not iterate:
        console.print("[red]--only goes with --iterate (a fresh run builds both kinds).[/red]")
        raise typer.Exit(code=2)
    small = _small_slate(cfg)
    # `[builds] solver`: every search of this run; a small slate's relaxed hard rules (`small_slate.py`)
    with build_exact.use(_builds_solver(cfg)), relaxed_rules(small.relax_rules):
        _run_suggest(
            cfg,
            cash=cash,
            gpp=gpp,
            write=not no_write,
            now=datetime.now(UTC),
            seconds=seconds,
            fixed_lines=fixed_lines,
            gpp_entries=gpp_entries,
            double_up_entries=double_up_entries,
            rank=rank.value,
            iterate=iterate,
            restore_round=round_,
            max_per_qb=max_per_qb,
            only=only.value if only is not None else None,
        )


@dataclasses.dataclass(frozen=True)
class _SmallSlate:
    """What a small slate changes for this run (`small_slate.py`, `[small_slate]`); off on a main slate."""

    size: small_slate.SlateSize | None = None
    relax_rules: bool = False  # one RB a game / no DST against his QB off
    enforce_pair: bool = True  # the cheap-pair rule steers the cash Default

    @property
    def small(self) -> bool:
        return self.size is not None and self.size.small

    def line(self) -> str | None:
        if not self.small:
            return None
        off = [
            *(() if self.enforce_pair else ("the cheap-pair rule (still flagged)",)),
            *(("one RB a game", "no DST against his QB") if self.relax_rules else ()),
        ]
        return (
            f"Small slate ({self.size.label}): chalk is this slate's own top 10% of double-up ownership"
            + (f"; switched off on this slate: {', '.join(off)}" if off else "")
            + "."
        )


def _small_slate_notes(report, cap: int) -> list[str]:  # noqa: ANN001 - lineup_suggest.SuggestReport
    """A small slate's lines on the run: the copies assumption, and each GPP build's copies and salary left
    (a dupe lever on a small slate: information, never a rule)."""
    rows = []
    for b in report.builds:
        if b.kind != "gpp":
            continue
        left = cap - b.salary
        copies = "copies unknown (no ownership)" if b.e_dups is None else f"~{b.e_dups:.1f} copies"
        rows.append(f"GPP build {b.number}: {copies}, ${left:,} left")
    notes = [small_slate.COPIES_NOTE]
    if rows:
        notes.append(small_slate.SALARY_LEFT_NOTE + " " + "; ".join(rows) + ".")
    return notes


def _small_slate(cfg: Config) -> _SmallSlate:
    """The running slate's size and what it switches (`[small_slate]`); a main slate's is all off."""
    from dfs.config import SmallSlateConfig

    sc = getattr(cfg, "small_slate", None) or SmallSlateConfig()
    try:
        size = small_slate.current(sc.max_games)
    except Exception:  # noqa: BLE001 - an unreadable file: treated as a main slate
        size = None
    if size is None or not size.small:
        return _SmallSlate(size)
    return _SmallSlate(size, relax_rules=not sc.hard_rules, enforce_pair=sc.cheap_pair)


def _builds_solver(cfg: Config) -> str:
    """`[builds] solver` from config.toml ("search" when the section is missing)."""
    return getattr(getattr(cfg, "builds", None), "solver", build_exact.DEFAULT_SOLVER)


def _suggest_week(title: str) -> int:
    """The week a sheet is for: its title (`Week 7`), else (the template) the calendar's."""
    try:
        return parse_week_from_title(title)
    except ValueError:
        return nfl_calendar.current_week()


def _run_suggest(
    cfg: Config,
    *,
    cash: int,
    gpp: int | None,
    write: bool,
    now: datetime,
    client: SheetsClient | None = None,
    seconds: float | None = None,
    fixed_lines: bool = False,
    gpp_entries: int = DEFAULT_GPP_ENTRIES,
    double_up_entries: int = DEFAULT_DOUBLE_UP_ENTRIES,
    rank: str = DEFAULT_RANK,
    iterate: bool = False,
    restore_round: int | None = None,
    only: str | None = None,
    max_per_qb: int | None = None,
) -> None:
    """Everything `dfs lineups suggest` does. `now` is a parameter so a run can be replayed at a chosen point
    in the slate; the command passes the real clock. A fresh run, `iterate` (rerun around the tab's
    decisions) and `restore_round` (an earlier round, back) each record a round in the week's state file."""
    try:
        edge = store.load_current("edge")
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(code=1) from e
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab:
        console.print("[red]No tab mapped for 'edge' in config.toml.[/red]")
        raise typer.Exit(code=1)
    client = client or SheetsClient(cfg.google_sheets)
    phases: dict[str, tuple[float, int]] = {}  # name -> (seconds, API requests): printed at the end
    try:
        with perf.measure(phases, "read sheet"):
            title, url = client.describe()
            tags = {p.name: p.pool_value for p in read_players(client, edge_tab) if p.pooled}
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    console.print(f"Suggesting lineups for: [bold]{title}[/bold]\n{url}\n")
    metric = cfg.projection.default
    console.print(f"Projection: {projection_note(metric)}.")
    small = _small_slate(cfg)
    if small.line():
        console.print(small.line())
    if not tags:
        console.print(
            "[yellow]Your pool is empty, so there is nothing to build from. Tick players into it "
            "(Cash or GPP) and run this again.[/yellow]"
        )
        raise typer.Exit(code=1)
    week = _suggest_week(title)
    try:
        state = suggest_state.load_state(week)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(code=1) from e
    try:
        with perf.measure(phases, "read tab"):
            tab = read_suggested_state(client)
    except SheetsError as e:
        console.print(f"[red]Sheets error reading the Suggested tab:[/red] {e}")
        raise typer.Exit(code=1) from e
    if iterate and restore_round is None and tab.builds and tab.layout_problem:
        console.print(f"[red]{escape(tab.layout_problem[0].upper() + tab.layout_problem[1:])}.[/red]")
        raise typer.Exit(code=1)
    prior = state.latest
    restored: int | None = None
    if restore_round is not None:
        restored = restore_round
        prior = state.get(restore_round)
        if prior is None:
            have = ", ".join(str(r.round) for r in state.rounds) or "none yet"
            console.print(
                f"[red]There is no round {restore_round} for week {week} (rounds on file: {have}).[/red]"
            )
            raise typer.Exit(code=1)
        tab = lineup_iterate.tab_from_record(prior)
    command = "restore" if restored is not None else "iterate" if iterate else "suggest"
    if restored is None:  # the pool and rules box this build is made from, for `dfs backtest`
        _save_pool_snapshot(
            cfg,
            client,
            nfl_calendar.current_season(),
            week,
            source="suggest",
            sheet=title,
            tags=tags,
            rules=tab.rules.by_label(),
        )
    # Your frame (the Adjust / Ownership lines): every number below, the simulator's field too, reads it.
    raw_edge = edge
    frame, frame_notes = suggest_state.frame_from_rules(tab.rules, raw_edge, metric)
    edge = frame.edge
    box = suggest_state.parse_rules(
        tab.rules,
        list(dict.fromkeys(str(n) for n in raw_edge["Name"])),
        set(raw_edge["Team"].dropna().astype(str)) if "Team" in raw_edge.columns else set(),
    )
    for problem in box.problems:  # before the search: a typo is cheaper to fix now than after a run
        console.print(f"[red]Rules box: {escape(problem)}.[/red]")
    with perf.measure(phases, "set up simulator"):
        sim_setup = _late_swap_sim_setup(cfg, client, edge, None, now, fixed_lines=fixed_lines)
    if sim_setup is None:
        console.print("[red]The simulator is needed to score builds and could not be set up.[/red]")
        raise typer.Exit(code=1)
    specs, settings = sim_setup
    if command == "suggest":
        report = suggest_builds(
            edge,
            tags,
            specs,
            now=now,
            cap=cfg.lineups.salary_cap,
            cash_line=settings.cash_line,
            gpp_target=settings.gpp_target,
            metric=metric,
            cash_builds=cash,
            gpp_builds=gpp if gpp is not None else box.wanted.get("gpp"),
            time_limit=seconds if seconds is not None else TIME_LIMIT_SECONDS,
            field=settings.field,
            gpp_entries=gpp_entries,
            double_up_entries=double_up_entries,
            rank=rank,
            cheap_salary=_cash_cfg(cfg).cheap_salary,
            cheap_pair_margin=_cash_cfg(cfg).cheap_pair_margin,
            enforce_pair=small.enforce_pair,
            rules=box,
            max_per_qb=max_per_qb,
        )
        report.builds = [
            dataclasses.replace(b, note="; ".join(t for p in b.players if (t := frame.tag(p.name))))
            for b in report.builds
        ]
        records = lineup_iterate.records_from_report(report)
        report.rules = tab.rules.by_label()  # a fresh run carries the rules box over
        report.notes[:0] = box.problems
        report.notes.extend(n for n in frame_notes if n not in report.notes)
        cash_lines = [
            label
            for label, set_ in (
                ("Always use", box.always_for("cash")),
                ("Never use", box.never_for("cash")),
                ("Stack rules", box.stacks),
                ("Build rules", box.min_unique or box.max_per_game),
                (f"Builds wanted (cash {box.wanted.get('cash')})", box.wanted.get("cash", cash) != cash),
            )
            if set_
        ]
        if cash and cash_lines:
            report.notes.append(
                f"The cash build of a fresh run does not read {', '.join(cash_lines)}: `--iterate --only "
                "cash` builds it again around them, and `--cash N` sets how many (`--cash 0`: none)."
            )
        if tab.builds and state.latest is not None:
            report.notes.append(
                f"This run replaced the {len(tab.builds)} build(s) of round {state.latest.round} (their "
                f"decisions, locks and typed names are in {suggest_state.state_path(week).name}: "
                f"`dfs lineups suggest --round {state.latest.round}` brings them back; `--iterate` keeps "
                "them)."
            )
    else:
        gain = getattr(getattr(cfg, "suggest", None), "bring_back_gain", lineup_iterate.BRING_BACK_GAIN)
        iterated = lineup_iterate.iterate_builds(
            edge,
            tags,
            specs,
            tab,
            prior,
            now=now,
            cap=cfg.lineups.salary_cap,
            cash_line=settings.cash_line,
            gpp_target=settings.gpp_target,
            metric=metric,
            time_limit=seconds if seconds is not None else ITERATE_TIME_LIMIT,
            field=settings.field,
            gpp_entries=gpp_entries,
            double_up_entries=double_up_entries,
            rank=rank,
            bring_back_gain=gain,
            cheap_salary=_cash_cfg(cfg).cheap_salary,
            cheap_pair_margin=_cash_cfg(cfg).cheap_pair_margin,
            enforce_pair=small.enforce_pair,
            freeze=restored is not None,
            only=only,
            max_per_qb=max_per_qb,
        )
        report, records = iterated.report, iterated.records
        report.notes.extend(
            n for n in frame_notes if n not in report.notes
        )  # parse problems come from iterate
    if frame:
        report.notes.insert(0, suggest_state.frame_note(frame))
    if small.small:
        report.notes.extend(_small_slate_notes(report, cfg.lineups.salary_cap))
    if report.spread:
        report.notes.append(report.spread)  # the last line of every run
    record = suggest_state.RoundRecord(
        round=state.next_round(),
        at=now.astimezone(UTC).isoformat(timespec="seconds"),
        command=command,
        rules=dict(report.rules),
        builds=records,
        notes=list(report.notes),
        seconds=round(report.seconds, 2),
        restored_from=restored,
    )
    state.rounds.append(record)
    report.round = record.round
    report.history = suggest_state.history_lines(state)
    if settings.lines is not None and settings.lines.display_field is not None:
        # `[sim.lines] calibrated_cash_offset`: the cash builds measured against the double-up line measured
        # on his own contests. Never shown as a number: the Default's band word reads it, and the saved round
        # keeps it as `p_cash_shown` for the calibration scorecard (`numbers.py`, `cash_shown.csv`).
        cash_only = [b for b in report.builds if b.kind == "cash"]
        shown = {
            b.number: b.p_cash
            for b in with_shown_cash(cash_only, specs, settings.lines.display_field, draws=report.draws)
        }
        for rec in record.builds:
            if shown.get(rec.number) is not None:
                rec.metrics["p_cash_shown"] = round(float(shown[rec.number]), 4)
    else:
        shown = {}
    core_payload = _cash_core_payload(
        report, record, edge, shown, tab, now=now, cheap_salary=_cash_cfg(cfg).cheap_salary
    )
    how = {"suggest": "fresh run", "iterate": "rerun", "restore": f"round {restored} restored"}[command]
    console.print(
        f"Round {record.round} ({how}). Pool: {report.candidates.get('cash', 0)} player(s) for Cash builds, "
        f"{report.candidates.get('gpp', 0)} for GPP builds. {len(report.builds)} build(s) in "
        f"{report.seconds:.1f} s."
        + (
            ""
            if build_exact.solver() == build_exact.SEARCH
            else f" Search: {build_exact.solver()} (no time box)."
        )
        + "\n"
    )
    for build in report.builds:
        console.print(build_summary(build), markup=False, highlight=False, soft_wrap=True)
        for line in build_lines(build, edge):
            console.print("  " + line, markup=False, highlight=False, soft_wrap=True)
        if build.note:
            console.print(f"  -> {build.note}", markup=False, highlight=False, soft_wrap=True)
        console.print()
    if report.cash_core is not None:
        from dfs import cash_core as cc
        from dfs.sim_inputs import cash_field_source

        band = cc.band(
            (core_payload or {}).get("default", {}).get("band", {}).get("shown"),
            _cash_record(),
            *_du_line_offset(cash_field_source(edge)),
            small=small_slate.frame_is_small(edge),
        )
        for line in cc.summary_lines(report.cash_core, band):
            console.print(line, markup=False, highlight=False, soft_wrap=True)
        console.print()
    for note in report.notes:
        if note not in box.problems:  # those are printed already, in red, before the search
            console.print(f"[yellow]{escape(note)}[/yellow]")
    # Plan D item 8b: double-up chalk and how many cash builds use him (display only)
    cash_names = [[p.name for p in b.players] for b in report.builds if b.kind == "cash"]
    for line in cash_postmortem.chalk_check(edge, cash_names):
        console.print(line, markup=False, highlight=False, soft_wrap=True)
    for name, took in report.phases.items():  # the search phases, between the two sheet-side groups
        phases[name] = (took, 0)
    if not write:
        console.print("[dim]--no-write: the Suggested tab and the state file were not changed.[/dim]")
        _print_phases(phases)
        return
    try:
        console.print(
            "[green]OK[/green] "
            + write_suggested(
                client,
                report,
                edge,
                metric=metric,
                cash_line=settings.cash_line,
                gpp_target=settings.gpp_target,
                lines_text=settings.lines.status if settings.lines is not None else None,
                timings=phases,
            )
        )
    except SheetsError as e:
        console.print(f"[red]Sheets error writing the Suggested tab:[/red] {e}")
        raise typer.Exit(code=1) from e
    path = suggest_state.save_state(state)  # after the tab: the file mirrors what the tab shows
    console.print(f"[green]OK[/green] round {record.round} saved to {path}")
    if core_payload is not None:
        from dfs import week_inputs

        week_inputs.save_input("cash_core", core_payload, season=nfl_calendar.current_season(), week=week)
    _print_phases(phases)


def _cash_record() -> tuple[int, int] | None:
    """(cashed, scored) of every cash build so far (`data/contests/cash_shown.csv`); None without one."""
    import csv

    from dfs import cash_core as cc
    from dfs.paths import CONTESTS_DIR

    path = CONTESTS_DIR / "cash_shown.csv"
    try:
        with path.open(newline="", encoding="utf-8") as f:
            return cc.record_of(list(csv.DictReader(f)))
    except OSError:
        return None


def _du_line_offset(source: str | None = None) -> tuple[float | None, tuple[int, ...]]:
    """The measured double-up offset and the weeks it was fitted on (`du_line.json`), or (None, ()). `source`
    is whose ownership this slate's double-up field is built from (`sim_inputs.cash_field_source`): an offset
    fitted on the other field's mean is not this slate's line, so it is not returned."""
    from dfs.sim import du_line

    try:
        cal = du_line.load_calibration()
    except Exception:  # noqa: BLE001 - the band says nothing about the line rather than fail the run
        return None, ()
    if cal is None or (source is not None and cal.field != source):
        return None, ()
    return cal.offset, tuple(cal.weeks)


def _cash_cfg(cfg):  # noqa: ANN001, ANN202
    """`[cash]` (the cheap-pair rule), its defaults when the config has none."""
    from dfs.config import CashConfig

    return getattr(cfg, "cash", None) or CashConfig()


def _cash_core_payload(  # noqa: ANN001
    report, record, edge, shown: dict, tab, *, now: datetime, cheap_salary: int = 5000
) -> dict | None:
    """The Default cash lineup's week input (`cash_core.payload`), kept on the round too, and its band on the
    report (the Suggested tab's status line). None when the run built no cash lineup."""
    from dfs import cash_core as cc
    from dfs import flex_order
    from dfs.kickoff import parse_kickoff

    core = report.cash_core
    if core is None:
        return None
    default = {p.name for p in core.default}
    number = next(
        (b.number for b in report.builds if b.kind == "cash" and {p.name for p in b.players} == default), None
    )
    from dfs.sim_inputs import cash_field_source

    offset, weeks = _du_line_offset(cash_field_source(edge))
    band = cc.band(
        shown.get(number) if number is not None else None,
        _cash_record(),
        offset,
        weeks,
        small=small_slate.frame_is_small(edge),
    )
    report.cash_band = band.text
    rows = edge.to_dict("records")
    details = cc.details_from_rows(rows)
    names = list(dict.fromkeys(str(n) for n in edge["Name"]))
    teams = set(edge["Team"].dropna().astype(str)) if "Team" in edge.columns else set()
    rules = suggest_state.parse_rules(tab.rules, names, teams)
    starts = {str(r.get("Name")): parse_kickoff(r.get("GameStart")) for r in rows}
    plan = flex_order.plan_flex(
        [
            flex_order.Seat(slot, p.name, p.position, starts.get(p.name))
            for slot, p in zip(ROSTER_SLOTS, core.default, strict=True)
        ],
        now,
    )
    payload = cc.payload(
        core,
        details,
        band,
        round=record.round,
        at=record.at,
        faded=sorted(n for n in rules.never_for("cash") if n not in default),
        flex_order="OK" if plan.status in ("ok", "keep", "none") else plan.status,
    )
    from dfs import cash_pairs

    payload["cheap_pair"] = cash_pairs.payload(report.cheap_pair, core.default, cheap_salary)
    record.cash_core = payload
    return payload


def _print_phases(phases: dict[str, tuple[float, int]]) -> None:
    """`dfs lineups suggest`: how long each phase took (so a slow one can be seen, not guessed at)."""
    console.print()
    for line in phase_lines(phases):
        console.print(line, markup=False, highlight=False)


def _carry_results_team_colour_headers(
    old_client: SheetsClient, new_client: SheetsClient, results_cfg: ResultsConfig
) -> list[str] | None:
    """`dfs week new`: carry Sam's renamed Results team-colour headers (`week.RESULTS_TEAM_COLOUR_RANGE`)
    from the outgoing sheet to the new one, so a fresh copy of the template doesn't bring `Red`/`Blue`/`Black`
    back every week. Header cells of those columns only; every other Results header is left alone. Returns
    the headers it wrote, or None when there was nothing to write. A failure is a warning, never a stop: the
    rest of `week new` does not depend on these names."""
    first, _, last = RESULTS_TEAM_COLOUR_RANGE.partition(":")
    header_range = f"{first}{results_cfg.header_row}:{last}{results_cfg.header_row}"
    try:
        old_cells = old_client.read_range(results_cfg.tab, header_range)
        new_cells = new_client.read_range(results_cfg.tab, header_range)
        carried = team_colour_headers_to_write(
            old_cells[0] if old_cells else [], new_cells[0] if new_cells else []
        )
        if carried is None:
            return None
        new_client.update_range(results_cfg.tab, header_range, [carried])
        console.print(
            f"[green]OK[/green] carried {results_cfg.tab!r} team-colour headers: {', '.join(carried)}"
        )
        # Column widths are set from the header text; re-apply them so a longer name is not cut off.
        style_results(new_client, results_cfg.tab, last_row=results_cfg.last_row)
        return carried
    except SHEETS_FAILURES as e:
        console.print(f"[yellow]Could not carry the {results_cfg.tab!r} team-colour headers: {e}[/yellow]")
        return None


@week_app.command("page", short_help="Open the Week page: today's steps, every decision, every tool.")
def week_page_command(
    week: int = typer.Option(
        None, "--week", help="Build the page for this week (default: the current week)."
    ),
    open_browser: bool = typer.Option(
        True, "--open/--no-open", help="Open the page in your browser (default: open it)."
    ),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Write one self-contained HTML page for the week and open it: today's steps (with the phrase to say and
    the command), then the week's plays by position (best value, cash core, GPP upside, fades), the slate
    (every game's total, spread, implied totals, line movement, weather, key injuries), what changed since
    the last sync, and each decision answered from outputs the tool already saved (the contest plan by tier,
    cash, GPP, unknowns, Sunday, the season-long leagues, last week), each with its trust (Proven / Shadow /
    Untested), ordered by the day of the week, and every command and phrase with when you last ran it.
    Read-only: no sheet, no network. A section whose input does not exist says "not run yet". `sync`,
    `lineups suggest`, `lineups late-swap`, `contests plan`, `season sync`, `season check` and `week close`
    rebuild it when they finish."""
    from dfs import week_page

    path = week_page.generate(week=week, open_browser=open_browser)
    console.print(f"[green]OK[/green] {escape(str(path))}")


@week_app.command("review", short_help="Review a closed week for the Week page: what won, your scorecard.")
def week_review_command(
    week: int = typer.Option(
        None, "--week", help="The closed week to review (default: the contest log's newest week)."
    ),
    only: str = typer.Option(
        None,
        "--only",
        help="Run only these parts, comma-separated: field_review, scorecard, exposure, numbers, "
        "edge_at_lock, small_slate, close (e.g. --only edge_at_lock,close to backfill the Close view of a "
        "past week).",
    ),
) -> None:
    """Review a closed week from its saved standings and builds, for the Week page (Plan K, K2): what won and
    how the field built by contest type, with your lineups beside it; the process scorecard (spend by tier
    against the plan, the chalk decisions against what you played, your overrides from the nearest build and
    their points); your GPP exposure against the actual and the predicted ownership; and how good our numbers
    are (CalPts against TFFB by week, Cash % shown against the cash rate, each signal's record); edge at lock
    (blueprint Phase D: your cash lineups against the field on the four-source consensus,
    `data/contests/edge_at_lock.csv`); on a small slate (4 games or fewer) its small-slate scorecard row
    (TFFB's ownership against ours, duplication, the double-up line, the cash rate: measure only,
    `small_slates.csv`); and the Close view (the week line, what decided it, you against the build, the four
    scorecards, the tiles, the one thing). Files only: `data/week/inputs/`, `data/contests/scorecard.csv`,
    `cash_shown.csv`, `edge_at_lock.csv` and `small_slates.csv`; no sheet. `dfs week close` runs it at its
    end."""
    from dfs import contest_plan, week_review
    from dfs.contests import history
    from dfs.nfl_calendar import current_season
    from dfs.paths import CONTESTS_DIR

    season = current_season()
    target = week
    if target is None:
        target = contest_plan.last_week(
            history.typed(history.read_log(CONTESTS_DIR / "contest_log.csv")), season
        )
    if target is None:
        console.print("[red]The contest log has no week this season: pass --week.[/red]")
        raise typer.Exit(1)
    parts = tuple(p.strip() for p in only.split(",") if p.strip()) if only else None
    bad = [p for p in parts or () if p not in week_review.PARTS]
    if bad:
        console.print(
            f"[red]Unknown part(s) {', '.join(bad)}; choose from {', '.join(week_review.PARTS)}.[/red]"
        )
        raise typer.Exit(2)
    ok = week_review.run(season, target, say=lambda t: console.print(escape(t), highlight=False), only=parts)
    if not ok:
        raise typer.Exit(1)


@week_app.command("serve", short_help="The Week page as a local app: Claude chat, run buttons, file drops.")
def week_serve_command(
    week: int = typer.Option(
        None, "--week", help="Serve this week (default: the current week; an earlier week is read only)."
    ),
    port: int = typer.Option(0, "--port", help="Port to listen on (default: any free one)."),
    open_browser: bool = typer.Option(
        True, "--open/--no-open", help="Open the page in your browser (default: open it)."
    ),
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Read and write this sheet instead of config.toml's (a test copy). The page's writes go here.",
    ),
    stop: bool = typer.Option(
        False, "--stop", help="Stop the running Week server (SIGTERM to the pid in data/week/serve.pid)."
    ),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Serve the Week page on this Mac only (127.0.0.1, a random token in the link it opens), with Claude Code
    beside it (folded until you press Ask Claude): ask in the chat without leaving the page, press a button to
    run any `dfs` command with live output, and drop DraftKings' entries file at lock and the history /
    standings at close. Claude Code runs here in the main checkout under your own login and asks you
    (Approve / Deny on the page) before anything that needs approval; commands that write take the run lock,
    so the chat, the buttons and a terminal cannot write at once. The page itself writes three things to the
    week's sheet: a player's Pool cell (Cash / GPP / none, the sheet dropdown's cell), a
    decision's line in Suggested's rules box, and the suggested starting pool; each re-reads the cell first
    and refuses on a change,
    takes the run lock, is read back and is logged to data/week/edits.log. A closed week is read only. Ctrl-C
    stops it. One server at a time: with one already running this opens its page instead of starting a
    second, and `--stop` stops it (by its pid, from data/week/serve.pid). `dfs week page` still writes the
    static file."""
    from dfs import week_server

    if stop:
        console.print(escape(week_server.stop()))
        return
    week_server.serve(
        week=week,
        port=port,
        open_browser=open_browser,
        echo=lambda line: console.print(escape(line)),
        sheet_id=sheet_id,
    )


@week_app.command("new", short_help="Point config.toml at a new weeks sheet copy and sync.")
def week_new(
    sheet_url: str = typer.Argument(
        ..., help="URL (or bare ID) of this week's sheet, already copied from the template."
    ),
    week: int = typer.Option(
        None, "--week", help="Override the auto-detected NFL week used to title the new sheet."
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip the confirmation prompt."),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
    reset_only: bool = typer.Option(
        False,
        "--reset-only",
        help="Test mode: carry from --from, reset and read back THIS sheet only. config.toml, the sheet's "
        "title and local data are left alone, and nothing syncs.",
    ),
    from_sheet: str = typer.Option(
        None, "--from", help="With --reset-only: the closed sheet to carry from (it is only read)."
    ),
    no_sync: bool = typer.Option(
        False,
        "--no-sync",
        help="Set the sheet up without the first sync. A week that is already over is never synced (the "
        "sources only have the current week's players).",
    ),
) -> None:
    """Move config.toml to a new week's sheet copy: check the new sheet's
    structure (`dfs doctor`), carry the bankroll and Results log
    forward, clear last week's lineups, and run a full sync -- in that
    order, with one confirmation before anything is written.

    **It can be run again after it stops** (declined, an error, Google unreachable): every step writes the
    same thing twice, EdgeRaw keeps its header row while it is emptied, and one a stopped run left without a
    header is accepted. Until config.toml changes, near the end, it still points at the old week, and every
    way of stopping says so with exit code 1. What it printed is kept in `data/logs/` (`run_output`).

    **The sync is for the week the sheet is for.** A week that is already over is set up without one: on Dec
    29 the Week 16 sheet was filled with Week 17's players. `--no-sync` leaves it out for any week. A source
    that fails (an expired login) does not make the setup a failure: the last lines say the week is set up,
    what failed and how to fix it.

    Week 3 follow-ups, Item 1: also TITLES the new sheet itself (a real
    spreadsheet rename, `SheetsClient.set_title`) as "Week <n>", derived
    from `nfl_calendar.current_week()` (or `--week`) -- Sam no longer
    needs to type the week number into Drive's rename box by hand,
    closing the gap where a title like `Week4`/`Copy of Template` used to
    go unnoticed until it broke Tuesday's `week close` (Fix 1). If the
    copy is ALREADY titled `Week <n>` and `<n>` disagrees with the
    derived week, this stops and asks rather than silently overwriting a
    title that might have been deliberate.

    Carrying the bankroll forward means reading the CURRENT sheet's Ending
    balance for each of the three tracked bankrolls (main/DK, PP, UD) and
    writing it as the NEW sheet's Starting balance -- see
    dfs.week.BANKROLL_CARRYOVER_CELLS and docs/planning/ROADMAP.md's Phase 4 section
    for how those cell addresses were found. Everything else on the
    Bankroll tab is either formula-driven and naturally resets, or one of the
    typed inputs that persist (Budget, Deposited, Withdrawn, Weekly Budget),
    which `BANKROLL_CARRYOVER_CELLS` copies forward so a new week doesn't come
    up with the template's placeholder values.

    Bankroll's own CONTEST rows (Cash/GPP entry ledgers) are cleared too --
    see `weekly_reset.clear_previous_week`'s `bankroll_*` params -- but only
    AFTER the carryover read above, and only the ledgers' typed columns
    (never the "% Paid"/"Place %" formula columns, and never the Starting/
    Ending balance cells `BANKROLL_CARRYOVER_CELLS` already carried
    forward). Reversed order would read a zeroed Ending balance off a
    sheet whose contest rows were already wiped and carry that forward
    instead -- this function's own call sequence (carryover, THEN
    `clear_previous_week`) is what keeps that from happening; there is no
    separate guard enforcing it.

    `EntriesRaw`/`GPPin`/`DKLineupsRaw`/`DKLineupsFinal` (the hand-paste
    chain this superseded) and `Scratch` are removed entirely as of Part
    4b (2026-09-22, see CONTRIBUTING.md's changelog) -- nothing left here
    to clear for any of the five.

    The new sheet's Suggested tab is reset to the current empty layout (rules box, no builds): a copy
    never carries last week's builds or typed rules, and an old-layout tab is replaced (never fails the
    command; `dfs setup suggested-controls` does it by hand).

    After the sync, the new sheet's Lineups tab is saved for the Week page (`_save_sheet_lineups`; never
    fails the week).

    Carrying Results forward means copying every already-typed week's row
    (config.toml's `[results]` table -- Week, Cash Pts/Line, H2H Entered/
    Win, the three team-colour columns) from the current sheet to the new one, since
    Results is a season-level log, not a per-week one -- a fresh weekly
    copy's own Results tab starts with the template's empty pre-built
    rows, and would otherwise lose the whole season's history on every
    `dfs week new`. The two formula columns already built into each row
    (Cash Results, H2H %) are never touched -- see
    dfs.week.extract_results_value_columns. The three team-colour columns'
    HEADER cells (Sam renames them: `Red/Orange`, ...) are carried as well, by
    `_carry_results_team_colour_headers`, so a fresh copy of the template does
    not bring `Red`/`Blue`/`Black` back. If the current sheet has no
    Results tab at all (e.g. moving off a sheet that predates this), this
    step is skipped with a note instead of failing.

    The copy can be of the Template or of last week's sheet (`weekly_reset.WEEK_SPECIFIC`). Which one it is
    (`weekly_reset.detect_source`: ledger rows, last week's Results/Season row, a "Week N-1" title) is
    printed; a copy of last week's sheet has Results and Season carried by label (`sheet_week_carry`: a blank
    cell is filled, Sam's hand edits are kept, each row is read back next to the closed week's). Either way
    every range on the inventory is reset, then read back (`sheet_week_reset.verify`): anything still holding
    last week's data stops the command with the cell and the reason, before config.toml changes and before
    the sync. `--reset-only --from <closed sheet>` is the test mode: it does all of that to the given sheet
    and stops there (no config.toml, no rename, no local files, no sync; the closed sheet is only read).

    With `--slate thu` (a secondary slate, `slate.py`) it never touches the main slate's sheet: it checks the
    copy (`dfs doctor`), titles it "Week <n> Thursday" unless it already has a "Week <n> <name>" title of its
    own, writes `[slates.thu] sheet_id` and `week` to config.toml (the main `sheet_id` is never changed),
    carries the bankroll and Season from the sheet right before it by date and Results from the last main
    sheet (`slate_chain`; its Season row "12 Thu" is inserted), clears the copy's ledgers and lineups, resets
    its Suggested and synced tabs, and clears that slate's local copies. No sync: run `dfs sync --slate thu`
    next. A main week whose previous slate by date is a secondary slate's (Week 12 after Thanksgiving) carries
    its bankroll and Season from that sheet.
    """
    if not slate.is_main():
        if reset_only or from_sheet:
            console.print("[red]--reset-only and --from are for the main slate's sheet.[/red]")
            raise typer.Exit(code=1)
        _week_new_slate(sheet_url, week, yes)
        return
    if from_sheet and not reset_only:
        console.print(
            "[red]--from goes with --reset-only (a real `week new` carries from config.toml's sheet).[/red]"
        )
        raise typer.Exit(code=1)
    cfg = _load_config_or_exit()

    try:
        new_sheet_id = parse_sheet_id_from_url(sheet_url)
        from_id = parse_sheet_id_from_url(from_sheet) if from_sheet else None
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(code=1) from e

    old_sheet_id = cfg.google_sheets.sheet_id
    if reset_only:
        if from_id is None:
            console.print("[red]--reset-only needs --from <the closed sheet to carry from>.[/red]")
            raise typer.Exit(code=1)
        _refuse_reset_only_target(cfg, new_sheet_id, from_id)
        old_sheet_id = from_id
        console.print(
            "[bold]Test mode (--reset-only):[/bold] the carry, the reset and the read-back on the sheet "
            "below only. config.toml, its title and local data are left alone, nothing syncs, and the --from "
            "sheet is only read.\n"
        )
    elif new_sheet_id == old_sheet_id:
        console.print("[yellow]That's already the sheet config.toml points at -- nothing to do.[/yellow]")
        raise typer.Exit(code=1)

    old_client = _client_for(cfg, old_sheet_id) if reset_only else SheetsClient(cfg.google_sheets)
    new_gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": new_sheet_id})
    new_client = SheetsClient(new_gs_cfg)

    try:
        old_title, old_url = old_client.describe()
    except SHEETS_FAILURES as e:
        console.print(f"[red]Could not open the current sheet ({old_sheet_id}):[/red] {e}")
        raise typer.Exit(code=1) from e

    try:
        new_title, new_url = new_client.describe()
    except SHEETS_FAILURES as e:
        console.print(f"[red]Could not open the new sheet ({new_sheet_id}):[/red] {e}")
        console.print("Make sure it's shared with the service account and try again.")
        _exit_unchanged(old_title, e)

    console.print(f"Current sheet: [bold]{old_title}[/bold]\n{old_url}\n")
    console.print(f"New sheet:     [bold]{new_title}[/bold]\n{new_url}\n")
    _refuse_closed_target(new_sheet_id, new_title, old_title)
    if reset_only and "template" in new_title.casefold():
        console.print("[red]That sheet is titled like the template: --reset-only never writes it.[/red]")
        raise typer.Exit(code=1)

    # Week 3 follow-ups, Item 1: resolve the new sheet's title before
    # running doctor at all -- `nfl_calendar.current_week()` is correct
    # here specifically because `week new` runs on Tuesday, after that
    # week's own rollover (see nfl_calendar.WEEK_ROLLOVER_LEAD_DAYS).
    resolved_week = week if week is not None else nfl_calendar.current_week()
    try:
        title_resolution = resolve_week_title(new_title, resolved_week)
    except ValueError as e:
        console.print(
            f"[red]{e}[/red]\nNot overwriting -- pass --week to confirm which one is right, or "
            "rename the sheet yourself first if neither is."
        )
        _exit_unchanged(old_title, e)
    if not reset_only and closed_week.is_closed(nfl_calendar.current_season(), resolved_week, slate.MAIN):
        console.print(
            f"[red]Week {resolved_week} is already closed.[/red] Pass --week for the week this sheet is for. "
            f"Nothing changed: config.toml still points at {escape(old_title)}."
        )
        raise typer.Exit(code=1)
    target_title = title_resolution.target_title
    needs_rename = title_resolution.needs_rename

    console.print("Checking the new sheet's structure before touching anything...")
    try:
        # check_title=False: the copy isn't renamed yet at this point (see
        # above) -- doctor.py's own title check is for a sheet already in
        # use, not a fresh copy `week new` itself is about to title.
        issues = run_doctor(new_client, cfg, title=new_title, check_title=False)
    except SHEETS_FAILURES as e:
        console.print(f"[red]Sheets error checking the new sheet:[/red] {e}")
        _exit_unchanged(old_title, e)
    # An old-layout Suggested tab is what the reset below replaces: not a reason to stop before it.
    for issue in issues:
        if issue.severity == "warn":
            console.print(f"[yellow]WARN[/yellow] {escape(f'[{issue.check}]')} {escape(issue.detail)}")
    issues = [i for i in doctor_failures(issues) if i.check != "suggested-layout"]
    issues = _accept_emptied_edge(cfg, new_client, issues)
    if issues:
        for issue in issues:
            console.print(_fail_line(issue.check, issue.detail))
        console.print(
            "\n[red]The new sheet failed structural checks -- stopping before any write.[/red]\n"
            "Fix the sheet (or its config.toml mapping) and re-run, or run "
            f"`dfs doctor --sheet-id {new_sheet_id}` for the same report on its own."
        )
        _exit_unchanged(old_title)
    console.print("[green]OK[/green] new sheet passed structural checks\n")

    # The bankroll and Season come from the slate right before this week by date (`slate_chain`): Week 12
    # Thanksgiving's sheet when it is set up, else last week's main sheet, as always.
    from dfs import slate_chain

    _, chain = _slate_chain(cfg) if not reset_only else (cfg, [])
    carry_client, carry_title = old_client, old_title
    carry_from = slate_chain.previous(chain, slate_chain.position(resolved_week)) if chain else None
    if carry_from is not None and not carry_from.is_main and carry_from.sheet_id != old_sheet_id:
        carry_client, carry_title = _client_for(cfg, carry_from.sheet_id), carry_from.title
        console.print(
            f"Bankroll and Season carried from [bold]{escape(carry_title)}[/bold], the slate right before "
            f"Week {resolved_week} by date (Results from {escape(old_title)}).\n"
        )

    bankroll_tab = cfg.bankroll.tab
    carryover: list[tuple[str, str]] = []
    try:
        for old_cell, new_cell in BANKROLL_CARRYOVER_CELLS:
            value = carry_client.read_range(bankroll_tab, old_cell)
            resolved = value[0][0] if value and value[0] else ""
            carryover.append((new_cell, resolved))
    except SHEETS_FAILURES as e:
        console.print(f"[red]Could not read {bankroll_tab!r} on the current sheet:[/red] {e}")
        _exit_unchanged(old_title, e)

    console.print("Bankroll to carry forward:")
    for (old_cell, _), (new_cell, value) in zip(BANKROLL_CARRYOVER_CELLS, carryover, strict=True):
        console.print(f"  {bankroll_tab}!{old_cell} -> {bankroll_tab}!{new_cell} = {value!r}")

    results_cfg = cfg.results
    results_rows: list[list[str]] = []
    results_slate_rows = False
    # Only a tab that really is not there means "nothing to carry": a read that failed (no connection, a
    # quota, a timeout) stops here, or the season's history would be left behind without a word.
    try:
        if old_client.tab_exists(results_cfg.tab):
            results_rows = old_client.read_range(
                results_cfg.tab, f"A{results_cfg.first_row}:J{results_cfg.last_row}"
            )
            results_slate_rows = _results_have_slate_rows(old_client, results_cfg)
        else:
            console.print(
                f"\n[yellow]No {results_cfg.tab!r} tab on the current sheet -- nothing to carry "
                "forward.[/yellow]"
            )
    except SHEETS_FAILURES as e:
        console.print(f"[red]Could not read {results_cfg.tab!r} on the current sheet:[/red] {escape(str(e))}")
        _exit_unchanged(old_title, e)
    weeks_found = [r[0] for r in results_rows if r and r[0].strip()]
    if weeks_found:
        console.print(f"\n{results_cfg.tab!r} weeks to carry forward: {', '.join(weeks_found)}")

    season_cfg = cfg.season
    season_rows: list[list[str]] = []
    old_season_other = new_season_other = False
    try:
        if carry_client.tab_exists(season_cfg.tab):
            # R:S (Other Net/Risked, Plan D item 2) only where both sheets have them: on an older Season tab S
            # is the hidden chart block, which must neither be read as money nor overwritten. A new sheet with
            # no Season tab at all is the preflight's to report, below.
            old_season_other = has_other_columns(carry_client, season_cfg)
            new_season_other = new_client.tab_exists(season_cfg.tab) and has_other_columns(
                new_client, season_cfg
            )
            last_col = LAST_SEASON_VALUE_COLUMN if old_season_other else "M"
            season_rows = carry_client.read_range(
                season_cfg.tab, f"A{season_cfg.first_row}:{last_col}{season_cfg.last_row}"
            )
        else:
            console.print(
                f"\n[yellow]No {season_cfg.tab!r} tab on {escape(carry_title)} -- nothing to carry "
                "forward.[/yellow]"
            )
    except SHEETS_FAILURES as e:
        where = f"{season_cfg.tab!r} on {escape(carry_title)}"
        console.print(f"[red]Could not read {where}:[/red] {escape(str(e))}")
        _exit_unchanged(old_title, e)

    _carry_preflight_or_exit(
        cfg, old_client, new_client, new_sheet_id, season_client=carry_client, old_title=old_title
    )
    source = _detect_source_or_exit(cfg, new_client, new_title, resolved_week, old_title)

    if reset_only:
        confirm_prompt = (
            f"\nCarry from {old_title!r} into {new_title!r}, clear every week-specific range on it and "
            "read it back? (Nothing else changes.)"
        )
    elif needs_rename:
        confirm_prompt = (
            f'\nThis sheet will be titled "{target_title}" (currently "{new_title}"). Rewrite '
            "config.toml, carry the bankroll forward, clear last week's lineups, and run a full "
            "sync against the NEW sheet?"
        )
    else:
        confirm_prompt = (
            "\nRewrite config.toml, carry the bankroll forward, clear last week's lineups, "
            "and run a full sync against the NEW sheet?"
        )
    _confirm_or_exit(confirm_prompt, yes, f"config.toml still points at {old_title}")

    if needs_rename and reset_only:
        console.print(f'Test mode: not retitled (a real run titles it "{target_title}").')
    elif needs_rename:
        try:
            new_client.set_title(target_title)
        except SHEETS_FAILURES as e:
            console.print(f"[red]Could not rename the new sheet:[/red] {e}")
            _exit_run_again(old_title, e)
        console.print(f'[green]OK[/green] titled the new sheet "{target_title}" (was "{new_title}")')

    try:
        for new_cell, value in carryover:
            new_client.update_range(bankroll_tab, new_cell, [[value]])
    except SHEETS_FAILURES as e:
        console.print(f"[red]Could not write {bankroll_tab!r} on the new sheet:[/red] {e}")
        _exit_run_again(old_title, e)
    console.print(f"[green]OK[/green] carried bankroll forward into {bankroll_tab!r}")

    _carry_results_team_colour_headers(old_client, new_client, results_cfg)

    if source.is_last_week:
        # Last week's sheet: its Results and Season already hold the season; carry by label, so a blank cell
        # is filled, a matching one left alone and a hand edit on this copy kept, then read every row back.
        _carry_logs_by_label(cfg, old_client, carry_client, new_client, old_title)
        if season_rows and not reset_only:
            if chain:
                _refresh_chain_rows(
                    cfg,
                    chain,
                    new_client,
                    (resolved_week, slate.MAIN),
                    other_columns=new_season_other,
                    target_id=new_sheet_id,
                )
            else:
                _refresh_closed_week_row(
                    cfg, old_client, new_client, old_title=old_title, other_columns=new_season_other
                )
    elif results_rows and results_slate_rows:
        # A secondary slate's row ("12 Thu") is on the old tab: the new one gets it too, then values by row.
        from dfs import results_rows as rr

        try:
            n_rows, done = rr.copy_rows(old_client, new_client, results_cfg)
        except (*SHEETS_FAILURES, rr.ResultsRowError) as e:
            console.print(f"[red]Could not write {results_cfg.tab!r} on the new sheet:[/red] {e}")
            _exit_run_again(old_title, e)
        for line in done:
            console.print(f"[green]OK[/green] {escape(line)}")
        console.print(f"[green]OK[/green] carried {results_cfg.tab!r} forward ({n_rows} rows)")
    elif results_rows:
        try:
            for col_range, values in extract_results_value_columns(results_rows).items():
                start, _, end = col_range.partition(":")
                end = end or start
                new_client.update_range(
                    results_cfg.tab, f"{start}{results_cfg.first_row}:{end}{results_cfg.last_row}", values
                )
        except SHEETS_FAILURES as e:
            console.print(f"[red]Could not write {results_cfg.tab!r} on the new sheet:[/red] {e}")
            _exit_run_again(old_title, e)
        console.print(f"[green]OK[/green] carried {len(weeks_found)} week(s) of {results_cfg.tab!r} forward")

    if source.is_last_week:
        pass  # carried by label above
    elif season_rows and has_slate_rows(season_rows):
        # A secondary slate's row ("12 Thu") is on the old tab: the new one gets it too, then values by row.
        try:
            n_rows, done = carry_season(
                carry_client, new_client, season_cfg, other_columns=old_season_other and new_season_other
            )
        except (*SHEETS_FAILURES, SeasonSlateRowError) as e:
            console.print(f"[red]Could not write {season_cfg.tab!r} on the new sheet:[/red] {e}")
            _exit_run_again(old_title, e)
        for line in done:
            console.print(f"[green]OK[/green] {escape(line)}")
        console.print(f"[green]OK[/green] carried {season_cfg.tab!r} forward ({n_rows} rows)")
        if not reset_only:  # it records the tool's Season writes in data/ (`season_edits`)
            _refresh_chain_rows(
                cfg,
                chain,
                new_client,
                (resolved_week, slate.MAIN),
                other_columns=new_season_other,
                target_id=new_sheet_id,
            )
    elif season_rows:
        try:
            for col_range, values in extract_season_value_columns(season_rows).items():
                if col_range == f"{OTHER_NET_COLUMN}:{LAST_SEASON_VALUE_COLUMN}" and not new_season_other:
                    continue
                start, _, end = col_range.partition(":")
                end = end or start
                new_client.update_range(
                    season_cfg.tab, f"{start}{season_cfg.first_row}:{end}{season_cfg.last_row}", values
                )
        except SHEETS_FAILURES as e:
            console.print(f"[red]Could not write {season_cfg.tab!r} on the new sheet:[/red] {e}")
            _exit_run_again(old_title, e)
        console.print(f"[green]OK[/green] carried {season_cfg.tab!r} forward")
        if reset_only:
            pass  # the closed week's row refresh records the tool's Season writes in data/ (`season_edits`)
        elif chain:
            _refresh_chain_rows(
                cfg,
                chain,
                new_client,
                (resolved_week, slate.MAIN),
                other_columns=new_season_other,
                target_id=new_sheet_id,
            )
        else:
            _refresh_closed_week_row(
                cfg, old_client, new_client, old_title=old_title, other_columns=new_season_other
            )

    _reset_new_sheet(cfg, new_client, old_title)
    _verify_new_sheet_or_exit(cfg, new_client, reset_only=reset_only, old_title=old_title)
    if reset_only:
        console.print(
            "\n[green]Test mode done.[/green] config.toml was not changed, the sheet was not retitled, no "
            f"local file was touched and nothing synced; {old_title!r} was only read."
        )
        return

    try:
        updated_text = rewrite_sheet_id(
            paths.CONFIG_FILE.read_text(), new_sheet_id=new_sheet_id, previous_sheet_id=old_sheet_id
        )
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        _exit_run_again(old_title, e)
    paths.CONFIG_FILE.write_text(updated_text)
    console.print(f"[green]OK[/green] config.toml now points at {new_sheet_id} (previous: {old_sheet_id})")
    closed_week.remember(new_sheet_id, target_title)

    # Same reasoning as the sheet-side clear above, applied to the LOCAL
    # cache `run_sync` actually reads from (`store.load_current`): found
    # live, a stale `data/current/<source>.csv` left over from a previous
    # week silently broke `edge`'s projections<->salaries ID join (each
    # cache was internally valid, just for different weeks) with no
    # error -- `build_edge_frame` doesn't know "this data is old", only
    # "this data is what's there." Clearing it here means a source that
    # fails to sync under the new week reads as no-data-yet, never a
    # previous week's now-mismatched numbers.
    removed = store.clear_current()
    if removed:
        console.print(f"[green]OK[/green] cleared {len(removed)} local synced-data cache(s): {removed}")

    load_config.cache_clear()
    new_cfg = _load_config_or_exit()
    ctx = SyncContext.current(week=resolved_week)
    skip = _why_no_sync(resolved_week, no_sync)
    results: list = []
    if skip:
        console.print(f"\nNot synced: {skip}.")
    else:
        console.print(f"\nSyncing week {ctx.week}, season {ctx.season} ({len(SOURCES)} source(s))...")
        results = run_sync(new_cfg, [n for n in SOURCES if n != "odds_props"], ctx, upload=True)
        console.print(_opening_lines_line(ctx))

        table = Table(title="Sync results")
        table.add_column("source")
        table.add_column("rows")
        table.add_column("status")
        for r in results:
            if r.ok:
                table.add_row(r.source, str(r.rows), "[green]ok[/green]")
            else:
                table.add_row(r.source, "-", f"[red]failed: {escape(str(r.error))}[/red]")
        console.print(table)
        _print_guard_notes(results)
        if any(r.source == "edge" and r.ok and not r.pending for r in results):
            _refresh_calls(ctx)

    _save_sheet_lineups(new_cfg, new_client)
    if not skip:
        _refresh_stacks(new_cfg, new_client)
    _refresh_season_tabs(new_cfg, new_client, new_sheet_id, closed_sheet_id=old_sheet_id, season=ctx.season)

    # The week is set up whatever a source did: exit 0, so neither the run log nor Sam reads it as a failure.
    console.print("")
    for line in _setup_summary(target_title, [r for r in results if not r.ok], skip):
        console.print(line, highlight=False)


def _refuse_closed_target(sheet_id: str, title: str, old_title: str) -> None:
    """`week new` pointed at a closed week's own sheet (the wrong link): stop before reading further."""
    closed = closed_week.closed_sheet(sheet_id, title)
    if closed is None:
        return
    console.print(
        f'[red]That is {escape(closed.name)}\'s own sheet ("{escape(title)}"), and {escape(closed.name)} is '
        f"closed.[/red] Make a copy and pass the copy's link (if this is the copy, rename it first). Nothing "
        f"changed: config.toml still points at {escape(old_title)}."
    )
    raise typer.Exit(code=1)


def _confirm_or_exit(prompt: str, yes: bool, unchanged: str) -> None:
    """The one question `week new` asks. Anything but yes (no, Ctrl-C, no terminal to answer from) stops with
    exit code 1 and what is still the case: on Dec 16 a declined prompt exited 0, read as done, and the next
    sync wrote into the closed week's sheet."""
    if yes:
        return
    try:
        agreed = typer.confirm(prompt)
    except typer.Abort:
        agreed = False
    if not agreed:
        console.print(f"\n[red]Cancelled: nothing changed: {escape(unchanged)}.[/red]", highlight=False)
        raise typer.Exit(code=1)


def _accept_emptied_edge(cfg: Config, client: SheetsClient, issues: list) -> list:
    """Doctor's issues without `edgeraw-header` when EdgeRaw's row 1 is blank: an earlier `week new` stopped
    after emptying it, and this run's reset writes the header back. A header that is there and wrong still
    stops the command."""
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab or not any(i.check == "edgeraw-header" for i in issues):
        return issues
    try:
        row = client.read_range(edge_tab, "A1:1")
    except SHEETS_FAILURES as e:
        console.print(f"[yellow]Could not re-read {edge_tab}'s header ({escape(str(e))}).[/yellow]")
        return issues
    if any(str(c).strip() for c in (row[0] if row else [])):
        return issues
    console.print(
        f"{edge_tab} is empty, header too (an earlier run stopped after clearing it): the reset below writes "
        "the header back."
    )
    return [i for i in issues if i.check != "edgeraw-header"]


def _why_no_sync(week: int, no_sync: bool) -> str:
    """Why `week new` leaves the sync out, or "" when it runs."""
    now = nfl_calendar.current_week()
    if week < now:
        return f"Week {week} is over (this is Week {now}), and the sources only have Week {now}'s players"
    return "--no-sync" if no_sync else ""


def _setup_summary(title: str, failed: list, not_synced: str) -> list[str]:
    """The last lines of `week new`: the week is set up, then what did not sync and how to fix it."""
    head = f"[green]{escape(title)} is set up.[/green]"
    if not_synced:
        return [f"{head} Not synced: {escape(not_synced)}."]
    if not failed:
        return [head]
    many = f"{len(failed)} source{'s' if len(failed) != 1 else ''} failed"
    names = [r.source for r in failed]
    # an expired login's own error names the command that renews it
    auth = list(dict.fromkeys(c for r in failed for c in re.findall(r"dfs auth \w+", str(r.error))))
    only = ",".join(dict.fromkeys([*names, "edge"]))
    fix = ", then ".join(f"`{c}`" for c in [*auth, f"dfs sync --only {only}"])
    what = "; ".join(
        f"{r.source} ({str(r.error).splitlines()[0][:160] if r.error else 'no reason'})" for r in failed
    )
    return [f"{head} [yellow]{many}: {escape(what)}.[/yellow] Fix: {escape(fix)}."]


def _refresh_season_tabs(
    cfg: Config, client: SheetsClient, sheet_id: str, *, closed_sheet_id: str, season: int
) -> None:
    """`dfs week new`: rebuild Model Check and Contests on the new sheet, so a copy does not open on an older
    week's. Writes the new sheet only (`sheet_id`, never config.toml's by default), and never fails the
    command: each tab on its own is a warning and the command that rebuilds it."""
    from dfs import sheet_contests
    from dfs.results_update import update_results

    if sheet_id == closed_sheet_id:
        console.print("[yellow]Model Check and Contests not refreshed: that is the closed sheet.[/yellow]")
        return
    console.print("\n[bold]Model Check and Contests[/bold] on the new sheet...")
    try:
        for line in update_results(cfg, season=season, sheet_id=sheet_id).lines:
            console.print(line)
    except Exception as e:  # noqa: BLE001 - the new week is set up; never fail it over a season view
        console.print(
            f"[yellow]Model Check not refreshed ({escape(str(e))}); run `dfs results update`.[/yellow]"
        )
    try:
        line = sheet_contests.refresh_new_week(client, season, cfg.contests.tab)
        console.print(f"[green]OK[/green] {escape(line)}")
    except Exception as e:  # noqa: BLE001 - as above
        console.print(
            f"[yellow]Contests not refreshed ({escape(str(e))}); run `dfs contests update`.[/yellow]"
        )


def _refuse_reset_only_target(cfg: Config, target_id: str, from_id: str) -> None:
    """`week new --reset-only` writes only a spare sheet: never config.toml's sheet, last week's, a slate's,
    or the sheet it carries from."""
    gs = cfg.google_sheets
    named = {gs.sheet_id: "config.toml's sheet (the live week)", gs.previous_sheet_id: "last week's sheet"}
    named.update({v.sheet_id: f"the {k} slate's sheet" for k, v in cfg.slates.items()})
    named[from_id] = "the --from sheet"
    if target_id in named:
        console.print(
            f"[red]That is {named[target_id]}: --reset-only only writes a spare copy.[/red] Nothing changed."
        )
        raise typer.Exit(code=1)


def _detect_source_or_exit(  # noqa: ANN202
    cfg: Config, client: SheetsClient, title: str, week: int, old_title: str = "the old week"
):
    """What the new sheet was copied from (`weekly_reset.detect_source`), printed with what was found."""
    from dfs.sheet_week_reset import read_source
    from dfs.week_carry import CarryError

    try:
        source = read_source(client, cfg, title, week)
    except (*SHEETS_FAILURES, CarryError) as e:
        console.print(f"[red]Could not tell what the new sheet was copied from:[/red] {escape(str(e))}")
        _exit_unchanged(old_title, e)
    if source.is_last_week:
        console.print(f"The new sheet is [bold]{source.kind}[/bold]:", highlight=False)
        for signal in source.signals:
            console.print(f"  {escape(signal)}", highlight=False)
        console.print(
            "Results and Season are carried by label (your edits on it kept); every week-specific range is "
            "cleared.\n"
        )
    else:
        console.print(
            f"The new sheet is [bold]{source.kind}[/bold] (no ledger rows, no Week {week - 1} row, no "
            f"Week {week - 1} title).\n"
        )
    return source


def _carry_logs_by_label(
    cfg: Config,
    results_source: SheetsClient,
    season_source: SheetsClient,
    target: SheetsClient,
    old_title: str = "the old week",
) -> None:
    """A copy of last week's sheet: Results and Season carried by label (`sheet_week_carry`, what `dfs week
    carry --write` does), then every row read back next to the source's. Idempotent: a cell that matches is
    left alone, so a copy of the closed sheet itself writes nothing; a cell that differs is a hand edit on the
    new sheet and is kept (Sam's edits win)."""
    from dfs.sheet_week_carry import (
        apply_results,
        apply_season,
        read_results,
        read_season,
        results_value_names,
        season_value_names,
        side_by_side,
    )
    from dfs.week_carry import CarryError

    try:
        for name, tab in (
            ("Results", read_results(results_source, cfg)),
            ("Results", read_results(target, cfg)),
            ("Season", read_season(season_source, cfg)),
            ("Season", read_season(target, cfg)),
        ):
            if tab is None:
                raise CarryError(f"no {name} tab on one of the sheets -- nothing written")
        done = apply_results(results_source, target, cfg) + apply_season(season_source, target, cfg)
        rs, rt = read_results(results_source, cfg), read_results(target, cfg)
        ss, st = read_season(season_source, cfg), read_season(target, cfg)
        pairs = (
            (cfg.results.tab, rs, rt, results_value_names(rs, rt)),
            (cfg.season.tab, ss, st, season_value_names(ss, st)),
        )
    except (CarryError, *SHEETS_FAILURES) as e:
        console.print(f"[red]Could not carry the season logs by label:[/red] {escape(str(e))}")
        _exit_run_again(old_title, e)
    for line in done:
        console.print(f"[green]OK[/green] {escape(line)}", highlight=False)
    console.print(
        "Read back (each row next to the closed week's row of the same label; a cell that differs is kept):"
    )
    for title, src, dst, names in pairs:
        console.print(f"{title}:")
        for line in side_by_side(src, dst, names):
            console.print(escape(line), highlight=False)


_REREAD_SECONDS = 5


def _exit_unchanged(old_title: str, cause: BaseException | None = None) -> NoReturn:
    """`week new` stops before it has written anything."""
    console.print(f"Nothing changed: config.toml still points at {escape(old_title)}.")
    raise typer.Exit(code=1) from cause


def _exit_run_again(old_title: str, cause: BaseException | None = None) -> NoReturn:
    """`week new` stops with part of the new sheet written, before config.toml has changed."""
    console.print(
        f"Stopped partway: config.toml still points at {escape(old_title)}. Run the same `dfs week new` "
        "again: it starts over on the same sheet."
    )
    raise typer.Exit(code=1) from cause


def _reset_new_sheet(cfg: Config, client: SheetsClient, old_title: str = "the old week") -> None:
    """Every range on `weekly_reset.WEEK_SPECIFIC` back to what a new week starts with: the typed ranges and
    the ledgers (`clear_previous_week`), Suggested, the STAKES block (rebuilt from the carried cells), the
    views that hold last week's output (`sheet_week_reset.reset_views`) and the synced tabs. Runs after the
    bankroll carry has read the closed week's Ending. What fails here is caught by the read-back."""
    from dfs.sheet_week_reset import reset_views

    try:
        summary = clear_previous_week(
            client,
            lineups_tab=cfg.lineups.builder_tab,
            player_pool_tab=cfg.lineups.player_pool_tab,
            dk_upload_tab=cfg.lineups.upload_tab,
            bankroll_tab=cfg.bankroll.tab,
            bankroll_cash=cfg.bankroll.cash,
            bankroll_gpp=cfg.bankroll.gpp,
            bankroll_bets=cfg.bankroll.bets,
            bankroll_other=cfg.bankroll.other_table(),
        )
    except SHEETS_FAILURES as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        _exit_run_again(old_title, e)
    for line in summary:
        console.print(f"[green]OK[/green] {line}")

    _reset_suggested_on_new_sheet(client)
    _refresh_stakes_block(cfg, client)
    try:
        for line in reset_views(client, cfg):
            console.print(f"[green]OK[/green] {escape(line)}", highlight=False)
    except Exception as e:  # noqa: BLE001 - the read-back below names what is left
        console.print(
            f"[yellow]Views not all reset ({escape(str(e))}); the read-back says what is left.[/yellow]"
        )

    # Fix 2.14: blank every synced source's tab BEFORE the first sync
    # runs, not after -- a source that fails partway through must leave
    # an empty tab, never the template's own stale (real-looking, but
    # wrong) leftover data. See weekly_reset.clear_synced_tabs.
    try:
        cleared = clear_synced_tabs(client, cfg.google_sheets.tab_mappings, list(SOURCES))
    except SHEETS_FAILURES as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        _exit_run_again(old_title, e)
    for line in cleared:
        console.print(f"[green]OK[/green] {line}")


def _verify_new_sheet_or_exit(
    cfg: Config, client: SheetsClient, *, reset_only: bool = False, old_title: str = "the old week"
) -> None:
    """Read back every range on `weekly_reset.WEEK_SPECIFIC` (`sheet_week_reset.verify`). Anything still
    holding last week's data stops `week new` here, with the cell and the reason: before config.toml changes
    and before the sync."""
    from dfs.sheet_week_reset import verify
    from dfs.weekly_reset import WEEK_SPECIFIC

    unchanged = "config.toml was not changed" + (" (test mode)" if reset_only else "")
    unchanged += f" and still points at {escape(old_title)}" if not reset_only else ""
    try:
        leftovers = verify(client, cfg, list(SOURCES))
        if leftovers:  # Google can answer a read made right after a large clear with the cells from before it
            console.print(
                f"{len(leftovers)} range(s) not clear yet; reading them again in {_REREAD_SECONDS} s..."
            )
            perf._sleep(_REREAD_SECONDS)
            leftovers = verify(client, cfg, list(SOURCES))
    except SHEETS_FAILURES as e:
        console.print(f"[red]Could not read the new sheet back:[/red] {e}")
        _exit_run_again(old_title, e)
    if leftovers:
        console.print(f"[red]The new sheet still holds last week's data ({len(leftovers)} range(s)):[/red]")
        for left in leftovers:
            console.print(f"  {escape(left.line())}", highlight=False)
        console.print(
            f"Stopped: {unchanged}, nothing synced. Clear those cells (or fix what stopped the reset above) "
            "and re-run `dfs week new`."
        )
        raise typer.Exit(code=1)
    console.print(
        f"[green]OK[/green] read back: every week-specific range ({len(WEEK_SPECIFIC)}) holds what a new "
        "week starts with"
    )


def _carry_preflight_or_exit(
    cfg: Config,
    source: SheetsClient,
    target: SheetsClient,
    target_id: str,
    *,
    season_client: SheetsClient,
    old_title: str = "the old week",
) -> None:
    """`dfs week new`, before config.toml changes or any cell is written: every carry target on the new copy
    and the sheets it carries from must be there (`sheet_week_carry.preflight`). Stops with the reason and
    the fix on the first failure; the Week 13 carry stopped halfway (Dec 2) because the template's Results
    had no week labels."""
    from dfs.sheet_week_carry import preflight

    try:
        problems = preflight(source, target, cfg, season_client=season_client)
    except SHEETS_FAILURES as e:
        console.print(f"[red]Sheets error checking the carry:[/red] {e}")
        _exit_unchanged(old_title, e)
    if not problems:
        console.print("[green]OK[/green] Results and Season can be carried (labels and formulas in place)\n")
        return
    console.print(f"[red]Can't carry the season logs: {escape(problems[0])}[/red]", highlight=False)
    for extra in problems[1:]:
        console.print(f"  also: {escape(extra)}", highlight=False)
    console.print(
        f"Fix: `dfs setup results-layout --sheet-id {target_id} --write` (and on the template), then re-run "
        "`dfs week new`."
    )
    _exit_unchanged(old_title)


@week_app.command(
    "carry", short_help="Carry Results and Season from last week's sheet (dry run unless --write)."
)
def week_carry_cmd(
    from_sheet: str = typer.Option(
        ..., "--from", help="URL or id of the sheet to carry from (last week's; it is only read)."
    ),
    write: bool = typer.Option(False, "--write", help="Write it. Without this, only say what would change."),
    bankroll: bool = typer.Option(
        False, "--bankroll", help="Also carry the Starting Bankroll cells (`dfs bankroll carry`'s step)."
    ),
) -> None:
    """Carry the season logs from `--from` into this week's sheet (config.toml's): what `dfs week new` does
    for Results and Season, re-run on its own, by label (`week_carry`). Results first gets its week labels
    when its column A is blank (a template copy that lost them); a secondary slate's row ("12 Thu") is
    inserted in date order on both tabs; then the typed cells are copied by label. A blank cell takes the
    source's value, a cell that already matches is left alone (so a second run writes nothing), and a cell
    that holds anything else is kept and listed (Sam's edits win). The Bankroll tab is not touched unless
    `--bankroll`. Reads everything back and prints each row next to the source's. The source is never
    written; last week's sheet (`previous_sheet_id`) is refused as the target."""
    from dfs.sheet_bankroll_carry import CarryError as BankrollCarryError
    from dfs.sheet_bankroll_carry import carry_starting
    from dfs.sheet_bankroll_carry import describe as describe_bankroll
    from dfs.sheet_week_carry import (
        apply_results,
        apply_season,
        plan_results,
        plan_season,
        read_results,
        read_season,
        results_value_names,
        season_value_names,
        side_by_side,
    )
    from dfs.week_carry import CarryError, describe

    if not slate.is_main():
        console.print("[red]`dfs week carry` carries into the main slate's sheet only.[/red]")
        raise typer.Exit(code=1)
    cfg = _load_config_or_exit()
    try:
        source_id = parse_sheet_id_from_url(from_sheet)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(code=1) from e
    target_id = cfg.google_sheets.sheet_id
    if source_id == target_id:
        console.print("[red]--from is this week's own sheet: nothing to carry.[/red]")
        raise typer.Exit(code=1)
    _refuse_closed_week(cfg, target_id)
    source, target = _client_for(cfg, source_id), SheetsClient(cfg.google_sheets)

    def plans() -> tuple:
        rs, rt = read_results(source, cfg), read_results(target, cfg)
        ss, st = read_season(source, cfg), read_season(target, cfg)
        missing = [
            name
            for name, tab in (("Results", rs), ("Results", rt), ("Season", ss), ("Season", st))
            if not tab
        ]
        if missing:
            raise CarryError(f"no {missing[0]} tab on one of the sheets -- nothing written")
        return rs, rt, ss, st, plan_results(rs, rt, cfg), plan_season(ss, st, cfg)

    try:
        source_title, source_url = source.describe()
        target_title, target_url = target.describe()
        console.print(f"From: [bold]{escape(source_title)}[/bold] (read only)\n{source_url}")
        console.print(f"Into: [bold]{escape(target_title)}[/bold] (config.toml's sheet)\n{target_url}\n")
        *_, results_plan, season_plan = plans()
        for line in describe(results_plan) + describe(season_plan):
            console.print(escape(line), highlight=False)
        if bankroll:
            console.print(f"{cfg.bankroll.tab}:")
            for line in describe_bankroll(carry_starting(source, target, cfg.bankroll.tab, write=False)):
                console.print(f"  {escape(line)}", highlight=False)
        if not write:
            console.print("\n[yellow]Dry run: nothing written.[/yellow] Add --write to write it.")
            return
        console.print()
        for line in apply_results(source, target, cfg) + apply_season(source, target, cfg):
            console.print(f"[green]OK[/green] {escape(line)}", highlight=False)
        if bankroll:
            for line in describe_bankroll(carry_starting(source, target, cfg.bankroll.tab, write=True)):
                console.print(f"[green]OK[/green] {cfg.bankroll.tab}!{escape(line)}", highlight=False)
        rs, rt, ss, st, results_after, season_after = plans()
    except (CarryError, BankrollCarryError) as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    console.print("\n[bold]Read back[/bold] (each row here next to the source's row of the same label)")
    for title, src, dst, names in (
        (cfg.results.tab, rs, rt, results_value_names(rs, rt)),
        (cfg.season.tab, ss, st, season_value_names(ss, st)),
    ):
        console.print(f"{title}:")
        for line in side_by_side(src, dst, names):
            console.print(escape(line), highlight=False)
    left = results_after.writes + season_after.writes + results_after.inserts + season_after.inserts
    if left:
        console.print(f"[red]Read back: {len(left)} change(s) still pending -- the write did not take.[/red]")
        raise typer.Exit(code=1)
    console.print("[green]OK[/green] read back: nothing left to carry (a second run writes nothing)")


def _week_new_slate(sheet_url: str, week: int | None, yes: bool) -> None:
    """`dfs week new --slate <key>` (see `week_new`). Refuses the main slate's sheet, last week's, another
    slate's, and anything titled like the template, before any write."""
    from dfs.config import ConfigError, load_base_config

    key = slate.current()
    try:
        base = load_base_config()
    except ConfigError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(code=1) from e
    try:
        new_sheet_id = parse_sheet_id_from_url(sheet_url)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(code=1) from e
    gs = base.google_sheets
    others = {k: v.sheet_id for k, v in base.slates.items() if k != key}
    if new_sheet_id in {gs.sheet_id, gs.previous_sheet_id}:
        console.print(
            "[red]That is the main slate's sheet (config.toml's sheet_id or previous_sheet_id).[/red] A "
            "secondary slate needs its own copy of the template. Nothing changed."
        )
        raise typer.Exit(code=1)
    if new_sheet_id in others.values():
        console.print(f"[red]That sheet is already another slate's ({others}).[/red] Nothing changed.")
        raise typer.Exit(code=1)
    current = base.slates.get(key)
    if current is not None and current.sheet_id == new_sheet_id:
        console.print(
            f"[yellow]The {slate.label(key)} slate already points at that sheet: nothing to do.[/yellow]"
        )
        raise typer.Exit(code=1)

    new_gs = gs.model_copy(update={"sheet_id": new_sheet_id, "previous_sheet_id": None})
    new_client = SheetsClient(new_gs)
    try:
        title, url = new_client.describe()
    except SheetsError as e:
        console.print(f"[red]Could not open the new sheet ({new_sheet_id}):[/red] {e}")
        console.print("Make sure it's shared with the service account and try again.")
        raise typer.Exit(code=1) from e
    console.print(f"The {slate.label(key)} slate's new sheet: [bold]{title}[/bold]\n{url}\n")
    _refuse_closed_target(new_sheet_id, title, "the same sheets")
    if "template" in title.casefold():
        console.print("[red]That sheet is titled like the template: copy it first, and pass the copy.[/red]")
        raise typer.Exit(code=1)

    resolved_week = week if week is not None else nfl_calendar.current_week()
    found = slate.title_week(title)
    if found is not None and found != resolved_week:
        console.print(
            f"[red]{title!r} says Week {found}, but this is Week {resolved_week}.[/red] Pass --week, or "
            "rename "
            "the sheet. Nothing changed."
        )
        raise typer.Exit(code=1)
    if title.strip() == f"Week {resolved_week}" or title.strip().startswith("Week ") and found is None:
        console.print(
            f'[red]{title!r} reads as a main-slate sheet ("Week <n>").[/red] Rename the copy "Week '
            f'{resolved_week} <name>" (e.g. "Week {resolved_week} Thanksgiving"). Nothing changed.'
        )
        raise typer.Exit(code=1)
    target_title = title if found is not None else slate.default_title(key, resolved_week)

    console.print("Checking the new sheet's structure before touching anything...")
    try:
        issues = run_doctor(new_client, base, title=title, check_title=False)
    except SheetsError as e:
        console.print(f"[red]Sheets error checking the new sheet:[/red] {e}")
        raise typer.Exit(code=1) from e
    for issue in issues:
        if issue.severity == "warn":
            console.print(f"[yellow]WARN[/yellow] {escape(f'[{issue.check}]')} {escape(issue.detail)}")
    issues = [i for i in doctor_failures(issues) if i.check != "suggested-layout"]
    issues = _accept_emptied_edge(base, new_client, issues)
    if issues:
        for issue in issues:
            console.print(_fail_line(issue.check, issue.detail))
        console.print("\n[red]The new sheet failed structural checks -- stopping before any write.[/red]")
        raise typer.Exit(code=1)
    console.print("[green]OK[/green] new sheet passed structural checks\n")

    # Its money starts where the slate before it ended, by date (`slate_chain`): Week 11 for Thanksgiving.
    from dfs import slate_chain

    _, chain = _slate_chain(base, always=True)
    chain = [link for link in chain if link.sheet_id != new_sheet_id]
    at = slate_chain.position(resolved_week, key)
    prev = slate_chain.previous(chain, at)
    mains = [link for link in chain if link.is_main and link.position < at]
    if prev is None or not mains:
        console.print(
            f"[red]No main sheet before Week {resolved_week} {slate.label(key)} in config.toml[/red] to "
            'carry the bankroll and Results from (sheet_id / previous_sheet_id titled "Week <n>"). Nothing '
            "changed."
        )
        raise typer.Exit(code=1)
    results_from = mains[-1]
    console.print(
        f"Bankroll and Season carried from [bold]{escape(prev.title)}[/bold] (the slate before it by date); "
        f"Results from [bold]{escape(results_from.title)}[/bold].\n"
    )

    slate_now = (
        f"[slates.{key}] sheet_id is still {current.sheet_id}" if current else f"no [slates.{key}] sheet"
    )
    _confirm_or_exit(
        f'Point the {slate.label(key)} slate at "{target_title}"? This writes [slates.{key}] in config.toml '
        "(the main slate's sheet_id is not touched), carries the bankroll, Results and Season forward, "
        "clears the copy's ledgers and lineups, resets its Suggested and synced tabs, and clears "
        f"the slate's local copies in data/slates/{key}/current/.",
        yes,
        f"config.toml has {slate_now}" if current is None else f"config.toml's {slate_now}",
    )

    if target_title != title:
        try:
            new_client.set_title(target_title)
        except SheetsError as e:
            console.print(f"[red]Could not rename the new sheet:[/red] {e}")
            raise typer.Exit(code=1) from e
        console.print(f'[green]OK[/green] titled the new sheet "{target_title}" (was "{title}")')

    from dfs.week import rewrite_slate_sheet_id

    try:
        updated = rewrite_slate_sheet_id(
            paths.CONFIG_FILE.read_text(), key=key, new_sheet_id=new_sheet_id, week=resolved_week
        )
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(code=1) from e
    paths.CONFIG_FILE.write_text(updated)
    load_config.cache_clear()
    console.print(
        f"[green]OK[/green] config.toml: [slates.{key}] sheet_id = {new_sheet_id}, week = {resolved_week} "
        f"(the main slate's sheet_id is still {gs.sheet_id})"
    )

    slate_cfg = base.model_copy(update={"google_sheets": new_gs})
    _carry_into_slate_sheet(slate_cfg, new_client, prev, results_from, chain, at)
    try:
        summary = clear_previous_week(
            new_client,
            lineups_tab=base.lineups.builder_tab,
            player_pool_tab=base.lineups.player_pool_tab,
            dk_upload_tab=base.lineups.upload_tab,
            bankroll_tab=base.bankroll.tab,
            bankroll_cash=base.bankroll.cash,
            bankroll_gpp=base.bankroll.gpp,
            bankroll_bets=base.bankroll.bets,
            bankroll_other=base.bankroll.other_table(),
        )
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    for line in summary:
        console.print(f"[green]OK[/green] {line}")
    _reset_suggested_on_new_sheet(new_client)
    _refresh_stakes_block(slate_cfg, new_client)
    try:
        cleared = clear_synced_tabs(new_client, base.google_sheets.tab_mappings, list(SOURCES))
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    for line in cleared:
        console.print(f"[green]OK[/green] {line}")
    removed = store.clear_current()
    if removed:
        console.print(
            f"[green]OK[/green] cleared {len(removed)} of the slate's local synced copies: {removed}"
        )
    console.print(f"\nNext: [bold]dfs sync --slate {key}[/bold] (its draft group, its sheet).")


def _carry_into_slate_sheet(
    cfg: Config,
    new_client: SheetsClient,
    prev,  # noqa: ANN001 - slate_chain.Link
    results_from,  # noqa: ANN001 - slate_chain.Link
    chain: list,
    at: tuple[int, int],
) -> None:
    """`dfs week new --slate`'s carry-forward, as a main week's: the bankroll cells
    (`BANKROLL_CARRYOVER_CELLS`) and the Season rows from `prev` (the sheet right before it by date), the
    Results log and its team-colour headers from `results_from` (the last main sheet before it), then this
    slate's own Season row ("12 Thu") and the rows before it re-read. Stops the command on a failed write."""
    from dfs.season import carry_season

    prev_client = _client_for(cfg, prev.sheet_id)
    results_client = _client_for(cfg, results_from.sheet_id)
    tab = cfg.bankroll.tab
    try:
        carry = [
            (new, (prev_client.read_range(tab, old) or [[""]])[0]) for old, new in BANKROLL_CARRYOVER_CELLS
        ]
        for new_cell, row in carry:
            new_client.update_range(tab, new_cell, [[row[0] if row else ""]])
    except SheetsError as e:
        console.print(f"[red]Could not carry {tab!r}:[/red] {e}")
        raise typer.Exit(code=1) from e
    for (old, new), (_, row) in zip(BANKROLL_CARRYOVER_CELLS, carry, strict=True):
        console.print(f"  {tab}!{old} -> {tab}!{new} = {(row[0] if row else '')!r}")
    console.print(f"[green]OK[/green] carried the bankroll forward from {prev.title!r}")

    results_cfg = cfg.results
    _carry_results_team_colour_headers(results_client, new_client, results_cfg)
    from dfs import results_rows as rr

    try:
        if _results_have_slate_rows(results_client, results_cfg):
            for line in rr.copy_rows(results_client, new_client, results_cfg)[1]:
                console.print(f"[green]OK[/green] {escape(line)}")
        else:
            rows = results_client.read_range(
                results_cfg.tab, f"A{results_cfg.first_row}:J{results_cfg.last_row}"
            )
            for col_range, values in extract_results_value_columns(rows).items():
                start, _, end = col_range.partition(":")
                new_client.update_range(
                    results_cfg.tab,
                    f"{start}{results_cfg.first_row}:{end or start}{results_cfg.last_row}",
                    values,
                )
        _, own = rr.ensure_row(new_client, results_cfg, at[0], slate.current())
        for line in own:
            console.print(f"[green]OK[/green] {escape(line)}")
    except (SheetsError, rr.ResultsRowError) as e:
        console.print(f"[red]Could not carry {results_cfg.tab!r}:[/red] {e}")
        raise typer.Exit(code=1) from e
    console.print(f"[green]OK[/green] carried {results_cfg.tab!r} forward from {results_from.title!r}")

    season_cfg = cfg.season
    try:
        other = has_other_columns(prev_client, season_cfg) and has_other_columns(new_client, season_cfg)
        n_rows, done = carry_season(prev_client, new_client, season_cfg, other_columns=other)
        week, key = at[0], slate.current()
        _, own = ensure_slate_row(new_client, season_cfg, week, key)
    except (SheetsError, SeasonSlateRowError) as e:
        console.print(f"[red]Could not carry {season_cfg.tab!r}:[/red] {e}")
        raise typer.Exit(code=1) from e
    for line in done + own:
        console.print(f"[green]OK[/green] {escape(line)}")
    console.print(f"[green]OK[/green] carried {season_cfg.tab!r} forward from {prev.title!r} ({n_rows} rows)")
    _refresh_chain_rows(cfg, chain, new_client, (week, key), other_columns=other)


def _reset_suggested_on_new_sheet(client: SheetsClient) -> None:
    """Put the new week's Suggested tab back to the current empty layout (rules box, no builds): a copied
    sheet's builds and typed rules are last week's, and an old-layout tab cannot be iterated on. NEVER fails
    `week new`: anything in the way is reported and skipped (`dfs setup suggested-controls` does it by
    hand)."""
    try:
        for line in setup_controls(client, reset=True):
            console.print(f"[green]OK[/green] {line}")
    except Exception as e:  # noqa: BLE001 - the week itself is already set up; never fail it over this
        console.print(
            f"[yellow]Suggested tab not reset ({escape(str(e))}); "
            "run `dfs setup suggested-controls`.[/yellow]"
        )


def _refresh_stakes_block(cfg: Config, client: SheetsClient) -> None:
    """Rebuild the Bankroll tab's STAKES block on the new week's sheet (it reads the carried Weekly Budget and
    Starting Bankroll). NEVER fails `week new`: a template without the block, or anything in the way, is
    reported and skipped; `dfs bankroll stakes` does it by hand."""
    from dfs.nfl_calendar import current_season
    from dfs.sheet_stakes import refresh_block

    try:
        summary, plan = refresh_block(client, cfg, current_season())
    except Exception as e:  # noqa: BLE001 - the week itself is already set up; never fail it over this
        console.print(
            f"[yellow]STAKES block not rebuilt ({escape(str(e))}); run `dfs bankroll stakes`.[/yellow]"
        )
        return
    console.print(f"[green]OK[/green] {summary}")
    for note in plan.warnings:  # information only: nothing is capped or blocked (Dec batch, item 3)
        console.print(f"  {escape(note)}")


def _opening_lines_line(ctx: SyncContext) -> str:
    """The line `dfs week new` prints about the week's opening lines: which saved snapshot movement is
    measured against, or that none is older than the lines just fetched."""
    from dfs.kickoff import format_et

    try:
        opening = store.opening_snapshot("nfl_odds", nfl_calendar.week_start_date(ctx.week, ctx.season))
        newest = store.snapshot_paths("nfl_odds")[-1][0]
    except (FileNotFoundError, IndexError):
        return "Opening lines: none saved yet -- using the current lines as the baseline."
    if opening.stamp is None or opening.stamp >= newest:
        return (
            "Opening lines: no snapshot older than the lines just fetched -- using the current lines as the "
            "baseline (run `dfs odds snapshot` on Monday or Tuesday morning to save them)."
        )
    return f"Opening lines: {format_et(opening.stamp)} snapshot ({opening.how})."


@week_app.command("close", short_help="Reconcile bankroll from DK contest history.")
def week_close(
    csv: Path = typer.Option(
        None,
        "--csv",
        help="Path to a DK contest-history CSV export (My Contests > export). Left out, the newest "
        "history export in your Downloads folder is used (found by its header row; [contests] "
        "downloads_dir in config.toml changes the folder).",
    ),
    week: int = typer.Option(
        None,
        "--week",
        help="Reconcile this week's ledger instead of the week the connected sheet's own "
        "title says it is. Only needed to hand-reconcile a specific week.",
    ),
    research: bool = typer.Option(
        False,
        "--research",
        help="After the close, run the offline studies unattended and write one report, "
        "docs/research/weekly/<season>-wk<NN>-close.md: every week the four scorecards (a minute or two); "
        "on the first close of a month (or with --monthly) also research refresh, the stacks retro, the "
        "plays model's calls and their Flashback bans (under 45 minutes). Fail-soft: the close itself is "
        "already done.",
    ),
    monthly: bool = typer.Option(
        False,
        "--monthly",
        help="With --research: also run the monthly studies, whatever the date.",
    ),
    money_only: bool = typer.Option(
        False,
        "--money-only",
        help="Only copy the Bankroll tab into Season again, in seconds: run it after fixing a bet or a promo "
        "on a week that is already closed. Reads no DraftKings file, books nothing, runs none of the close's "
        "other steps. Season cells you changed by hand are kept.",
    ),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """End-of-week bankroll reconciliation -- currently a thin wrapper over
    `dfs bankroll sync --csv`; see below for why it isn't more than that yet.

    **It records the week as closed** once the bankroll step has gone through and the week's games are over
    (`closed_week`): after that every other command, and the Week page, refuses to write that week's sheet.
    Rerunning the close itself (or `--money-only`), `dfs results update` and `dfs contests update` still
    work on the week just closed. What it printed is kept in `data/logs/`. With `--slate` it refuses a slate
    whose own week is not the one being closed, or is closed already.

    It starts by listing any bet with a blank Won cell (those are left out of the week's totals) and carries
    on, prints each step with how long it took, and ends by saying whether Season and Bankroll agree. Fixed a
    bet after the close? `--money-only` copies the Bankroll into Season again without the rest: the week of
    this sheet when it is closed, and the week before it from its own sheet. It never marks a week closed.

    Investigated for this command: whether the authenticated browser
    profile `dfs auth dk` already saves could pull contest history
    directly, skipping the manual CSV export. It can, technically -- a
    real per-account export URL was found live (2026-09-23, Sam
    present, inspecting the real button) -- but Sam decided against
    automating requests against his own real-money DK account
    (`dfs auth dk`'s session already triggered DK's own bot/geo
    detection once during that same investigation), so this stays a
    manual export deliberately, not because the technical path doesn't
    exist. Revisit only if Sam explicitly asks to reconsider that
    tradeoff -- this is his account, his call.

    Every slate is a normal slate (Sam, Nov 23), closed on its own sheet (`slate_chain`): `--slate thu`
    books the entries whose contest falls on that slate's day into its own Bankroll, Season and Results rows
    ("12 Thu"), and runs every learning step for it, each writing that slate's own records under
    `data/slates/thu/` with its key (`slate_close`); the main close leaves them out. The refits (the
    double-up line, the copies estimate) are main's and run on a slate's close only when `[learning]
    fit_secondary_slates` includes it. When the sheet before this one by date is a secondary slate (or this
    is one), the close first re-reads that sheet's Ending into this sheet's Starting Bankroll (`dfs bankroll
    carry`).
    """
    cfg = _load_config_or_exit()
    if money_only:
        if csv is not None or research or monthly:
            console.print(
                "[red]--money-only goes without --csv, --research and --monthly:[/red] it only copies the "
                "Bankroll tab into Season. Nothing changed."
            )
            raise typer.Exit(code=1)
        _refresh_money(cfg, week)
        return
    if research:
        console.record = True  # the report quotes what the close printed
        console.export_text(clear=True)
    console.print("[bold]Closing the week[/bold] -- reconciling bankroll from DK contest history.\n")
    if not slate.is_main():
        _refuse_slate_close(week)
        console.print(f"The {slate.label()} slate, on its own sheet: {cfg.google_sheets.sheet_id}\n")
    else:
        _warn_open_slates(cfg, week)
    csv = _resolve_history_csv(cfg, csv)
    _warn_open_bets(cfg)
    steps = StepTimer(CLOSE_STEPS + (1 if research else 0), lambda line: console.print(escape(line)))
    with steps("Bankroll, Results and Season"):
        _carry_before_close(cfg, week)
        _sync_bankroll_from_csv(cfg, csv, week=week, close=True)
        _record_week_closed(cfg, week)
    with steps("Keeping the DraftKings files"):
        _keep_dk_files_before_scoring(cfg, csv)
    with steps("Scoring the projections (Model Check)"):
        _score_results_after_close(cfg)  # before the contests: the post-mortem reads the week's scored table
    with steps("Contests (standings, Cash Line, Contests tab)"):
        _contests_after_close(cfg, csv)
    # The STAKES block reads the contest log and the Season tab, both of which now hold the closed week:
    # rebuilt here so a closed sheet's block covers the same weeks as its Season tab (Week 11's said cash
    # -24.6%, built at week new from the log through Week 10, beside a Season tab at -10.6%).
    with steps("STAKES block and the contest plan"):
        _stakes_after_close(cfg)
        closed = _closed_week(cfg, week)
        _contest_plan_after_close(cfg, closed)
        _entered_record_warning(closed)
    with steps("Cash post-mortem"):
        _cash_postmortem_after_close(closed)
        if slate.is_main():
            _secondary_slates_after_close(cfg, csv, closed)
    with steps("Double-up line refit"):
        _du_line_after_close(closed)  # before the review: the band's line, measured on the new double-up too
    with steps("Bankroll curve, copies estimate and the week's review"):
        _plan_k_after_close(cfg, closed)
    with steps("Season against Bankroll"):  # last: he may have fixed a bet while the close ran
        _season_check_after_close(cfg, closed)
    if research:
        with steps("Research"):
            _research_after_close(cfg, week, monthly=monthly)
    console.print("")
    for line in steps.summary():
        console.print(escape(line), highlight=False)


CLOSE_STEPS = 9  # `week close`'s numbered steps, --research aside


def _warn_open_bets(cfg: Config, client: SheetsClient | None = None) -> None:
    """The bets with a blank Won cell, listed before anything is booked: they are left out of every total
    (Week 15: a $4.48 bet). A warning only; never stops or fails the close."""
    from dfs import season_check

    try:
        client = client if client is not None else SheetsClient(cfg.google_sheets)
        lines = season_check.open_bets_lines(season_check.open_bets(client, cfg.bankroll))
    except Exception as e:  # noqa: BLE001 - a warning only
        console.print(f"[yellow]Could not check the bets for a blank Won cell ({escape(str(e))}).[/yellow]\n")
        return
    for line in lines:
        console.print(f"[yellow]{escape(line)}[/yellow]", highlight=False)
    if lines:
        console.print("")


def _season_check_after_close(cfg: Config, closed: int | None) -> None:
    """Whether the closed week's Season row still says what its Bankroll tab says. Never fails the close."""
    from dfs import season_check

    if closed is None:
        console.print("[yellow]Season not compared with Bankroll (the closed week is not known).[/yellow]")
        return
    try:
        client = SheetsClient(cfg.google_sheets)
        found = season_check.check(
            client,
            client,
            cfg.season,
            cfg.bankroll,
            closed,
            season=nfl_calendar.current_season(),
            key=slate.current(),
        )
    except Exception as e:  # noqa: BLE001 - the close already succeeded
        console.print(f"[yellow]Season not compared with Bankroll ({escape(str(e))}).[/yellow]")
        return
    _print_season_check(found)


def _print_season_check(found) -> None:  # noqa: ANN001 - season_check.Check or None
    if found is None:
        return
    colour = "yellow" if found.differences or found.no_ending else "green"
    for line in found.lines():
        console.print(f"[{colour}]{escape(line)}[/{colour}]", highlight=False, soft_wrap=True)


def _money_links(cfg: Config) -> tuple[SheetsClient, int, str, list, object]:
    """`(client, week, title, links before it back to the last main week, the link right before it)` for the
    connected sheet. Raises ValueError when its title has no week."""
    from dfs import slate_chain

    client = SheetsClient(cfg.google_sheets)
    title, _ = client.describe()
    week = parse_week_from_title(title) if slate.is_main() else slate.title_week(title)
    if week is None:
        raise ValueError(f"{title!r} has no week in its title")
    _, chain = _slate_chain(cfg, always=True)
    at = slate_chain.position(week, slate.current())
    before = [x for x in slate_chain.since_last_main(chain, at) if x.sheet_id != cfg.google_sheets.sheet_id]
    return client, week, title, before, slate_chain.previous(chain, at)


def _starting_bankroll_line(cfg: Config, client: SheetsClient, week: int, prev) -> str:  # noqa: ANN001
    """The line for a week whose Starting Bankroll is not the Ending of the week before it ("" when it is, or
    when either is blank). Said, never written: `dfs bankroll carry` is the command that copies it."""
    from dfs.season_edits import number_of, same
    from dfs.week import BANKROLL_CARRYOVER_CELLS

    if prev is None:
        return ""
    ending_cell, start_cell = BANKROLL_CARRYOVER_CELLS[0]

    def read(sheet: SheetsClient, cell: str) -> float | None:
        rows = sheet.read_range_unformatted(cfg.bankroll.tab, cell)
        return number_of(rows[0][0]) if rows and rows[0] else None

    start, ending = read(client, start_cell), read(_client_for(cfg, prev.sheet_id), ending_cell)
    if start is None or ending is None or same(start, ending):
        return ""
    return (
        f"Week {week} starts from {start:.2f}, but Week {prev.label} ended at {ending:.2f}: `dfs bankroll "
        "carry` copies it."
    )


def _refresh_money(cfg: Config, week: int | None) -> None:
    """`_copy_money`, with any sheet or connection error that outlasts the client's retries said in one line
    and exit 1, never a traceback."""
    try:
        _copy_money(cfg, week)
    except ClosedWeekError as e:
        console.print(f"[red]{escape(str(e))}[/red]\nNothing changed.")
        raise typer.Exit(code=1) from e
    except (*SHEETS_FAILURES, SeasonSlateRowError, OSError, ValueError) as e:
        console.print(
            f"[red]Could not read the sheet:[/red] {escape(str(e) or type(e).__name__)}\n"
            "Season may not have every change yet. It is safe to run it again."
        )
        raise typer.Exit(code=1) from e


def _copy_money(cfg: Config, week: int | None) -> None:
    """`week close --money-only`: Season's row(s) read again from the Bankroll tabs as they stand now, and
    nothing else of the close. This sheet's own week when it is already closed (an open week's row would hold
    a half-played Ending), and the week before it (and a secondary slate between them) from its own sheet,
    which is only read; one that is not closed yet is left for its own close. The STAKES block and the
    Week page's bankroll curve follow when a row moved. Never writes
    the close record, so it cannot mark a week closed."""
    from dfs import season_check
    from dfs.slate_chain import season_label

    season = nfl_calendar.current_season()
    console.print("[bold]Money only[/bold]: the Bankroll tab copied into Season again, and nothing else.\n")
    client, sheet_week, title, before, prev = _money_links(cfg)
    if week is not None and week != sheet_week:
        console.print(
            f"[red]This is the Week {sheet_week} sheet, not Week {week}'s:[/red] --money-only copies a "
            "sheet's own Bankroll into its own Season row. Nothing changed."
        )
        raise typer.Exit(code=1)
    console.print(f"Sheet: [bold]{escape(title)}[/bold]\n{client.describe()[1]}\n")
    closed_week.refuse_write(cfg.google_sheets.sheet_id, title)  # an older closed week's sheet: stop here
    _warn_open_bets(cfg, client)
    key = slate.current()
    other_columns = has_other_columns(client, cfg.season)
    rows = {(sheet_week, key): client, **{(x.week, x.key): _client_for(cfg, x.sheet_id) for x in before}}
    was = {at: read_season_row(client, cfg.season, *at) for at in rows}
    closed = season_check.was_closed(was[(sheet_week, key)], season, sheet_week, key)
    if closed:
        _refresh_closed_week_row(
            cfg, client, client, old_title=title, other_columns=other_columns, week=sheet_week, key=key
        )
    else:
        del rows[(sheet_week, key)]
        console.print(f"Week {sheet_week} is not closed yet: its Season row is written by `dfs week close`.")
    for link in before:
        at = (link.week, link.key)
        # a close writes its Ending on its own sheet first; a main week's may be on this one alone
        done = season_check.was_closed(read_season_row(rows[at], cfg.season, *at), season, *at)
        if not done and not (link.key == slate.MAIN and season_check.was_closed(was[at], season, *at)):
            del rows[at]
            console.print(f"Week {link.label} is not closed yet: its Season row is written by its own close.")
            continue
        _refresh_closed_week_row(
            cfg,
            rows[at],
            client,
            old_title=link.title,
            other_columns=other_columns,
            week=link.week,
            key=link.key,
        )
    checks = [
        season_check.check(client, source, cfg.season, cfg.bankroll, at[0], season=season, key=at[1])
        for at, source in rows.items()
    ]
    moved = any(read_season_row(client, cfg.season, *at) != was[at] for at in rows)
    start = _starting_bankroll_line(cfg, client, sheet_week, prev)
    if moved:
        _refresh_stakes_block(cfg, client)
        if slate.is_main():
            _save_bankroll_health(cfg, client, season, nfl_calendar.current_week())
    console.print("")
    for found in checks:
        _print_season_check(found)
    if start:
        console.print(f"[yellow]{escape(start)}[/yellow]", highlight=False)
    missing = [at for at, found in zip(rows, checks, strict=True) if found is None]
    for at in missing:
        console.print(f"[yellow]Week {season_label(*at)}'s Season row was not filled (see above).[/yellow]")
    if missing or any(found.stale or found.no_ending for found in checks):
        raise typer.Exit(code=1)  # the refresh did not take: say so in the exit code too


def _money_warnings(cfg: Config) -> list[str]:
    """`dfs doctor`'s money lines for the live sheet: a closed week whose Season row is not its Bankroll
    tab's (this sheet's own week, and the week before it from its own sheet), and a Starting Bankroll that is
    not the Ending before it. Warnings only; [] when they agree. Reads only, and never fails the doctor."""
    from dfs import season_check

    try:
        client, week, _, before, prev = _money_links(cfg)
        season = nfl_calendar.current_season()
        rows = [(week, slate.current(), client)]
        rows += [(x.week, x.key, _client_for(cfg, x.sheet_id)) for x in before]
        out = []
        for wk, key, source in rows:
            found = season_check.check(client, source, cfg.season, cfg.bankroll, wk, season=season, key=key)
            if found is not None and (found.differences or found.no_ending):
                out += found.lines()
        start = _starting_bankroll_line(cfg, client, week, prev)
        return out + ([start] if start else [])
    except Exception as e:  # noqa: BLE001 - a warning only
        return [f"Season not compared with Bankroll ({e})."]


def _record_week_closed(cfg: Config, week: int | None) -> None:
    """Save that this week is closed (`closed_week.record`), once its bankroll step has gone through: from
    here on only the close itself may write its sheet. Not before the slate's games are over. Never fails the
    close, but a record that could not be saved is said: the sheet then stays open."""
    closed = _closed_week(cfg, week)
    if closed is None:
        console.print("[yellow]Not recorded as closed: the week being closed is not known.[/yellow]")
        return
    sheet_id = title = ""
    try:
        sheet_id = cfg.google_sheets.sheet_id
        title = SheetsClient(cfg.google_sheets).describe()[0]
        saved = closed_week.record(nfl_calendar.current_season(), closed, sheet_id=sheet_id, title=title)
    except Exception as e:  # noqa: BLE001 - the bankroll side already succeeded
        console.print(
            f"[yellow]Week {closed} was not recorded as closed ({escape(str(e))}): rerun `dfs week close`, "
            "or a sync could still write to its sheet.[/yellow]"
        )
        return
    if saved is None:
        console.print(
            f"[yellow]Week {closed}'s games are not over, so it is not recorded as closed and its sheet "
            "stays open. Close it again after them.[/yellow]"
        )
        return
    closed_week.remember(sheet_id, title)
    console.print(
        f"[green]OK[/green] Week {closed} is recorded as closed: from now on only `dfs week close` (and "
        "`dfs results update` / `dfs contests update`) writes to its sheet."
    )


def _warn_open_slates(cfg: Config, week: int | None) -> None:
    """The main close, before it books anything: one line per secondary slate of this week that was never
    closed. Its own close is refused once this one is done (`_refuse_slate_close`). A warning only: the
    close carries on, and never fails over it."""
    from dfs import slate_close

    try:
        if not slate_close.configured(cfg):
            return
        closing, season = _closed_week(cfg, week), nfl_calendar.current_season()
        for key, own in slate_close.configured_weeks(cfg).items():
            if own == closing and not closed_week.is_closed(season, own, key):
                console.print(
                    f"[yellow]The {slate.label(key)} slate of Week {own} was never closed, and must be "
                    f"closed first.[/yellow] {escape(slate_close.how_to_close(key, season, own))} (This "
                    "close carries on.)\n",
                    soft_wrap=True,
                )
    except Exception as e:  # noqa: BLE001 - a warning never stops the close
        console.print(f"[yellow]Secondary slates not checked ({escape(str(e))}).[/yellow]")


def _refuse_slate_close(week: int | None) -> None:
    """`week close --slate X`: refuse unless the slate's sheet is for the week being closed (`--week`;
    else the main sheet's week, or this NFL week, since Thanksgiving is closed on the Friday, maybe
    before Week 12's main sheet exists) and that week is still open. `[slates.thu]` stays in config.toml
    after Thanksgiving, so in Week 14 `--slate thu` would have closed the Week 12 sheet again."""
    from dfs import slate_close
    from dfs.config import load_base_config
    from dfs.results_update import slate_week

    key, season = slate.current(), nfl_calendar.current_season()
    base = load_base_config()
    configured = slate_week(load_config())
    if configured is None:
        console.print(
            f"[red]Which week the {slate.label()} slate's sheet is for is not known[/red] (no `week` under "
            f"[slates.{key}] in config.toml, and none in its title). Nothing was closed."
        )
        raise typer.Exit(code=1)
    if closed_week.is_closed(season, configured, slate.MAIN):
        console.print(
            f"[red]The {slate.label()} slate's sheet is for Week {configured}, and Week {configured} is "
            f"closed.[/red] Nothing was closed. {escape(slate_close.how_to_close(key, season, configured))} "
            f"For a new slate, set its sheet up first: `dfs week new --slate {key}`."
        )
        raise typer.Exit(code=1)
    closing = week if week is not None else nfl_calendar.current_week()
    if week is None and closing != configured:
        try:
            title = SheetsClient(base.google_sheets).describe()[0]
            closing = closed_week.sheet_week(title)  # `parse_week_from_title` wants this slate's title
            if closing is None:
                raise ValueError(f"its title is {title!r}")
        except (*SHEETS_FAILURES, ValueError) as e:
            console.print(
                f"[red]Could not tell from the main sheet which week is being closed:[/red] "
                f"{escape(str(e))}\nPass --week {configured} to close the {slate.label()} slate's own week. "
                "Nothing was closed."
            )
            raise typer.Exit(code=1) from e
    if closing != configured:
        console.print(
            f"[red]The {slate.label()} slate's sheet is for Week {configured}, not Week {closing}.[/red] "
            "Nothing was closed."
        )
        raise typer.Exit(code=1)


class _Skipped(Exception):
    """A step the close leaves out on purpose (said already)."""


def _fit_skipped(what: str, command: str) -> bool:
    """True (and one line saying so) when a refit must not run now: on a secondary slate whose records the
    fits leave out (`slate.may_save_fit`), the saved model is main's and this slate's close leaves it as it
    is."""
    if slate.may_save_fit():
        return False
    console.print(
        f"\n{what}: not refitted on the {slate.label()} slate's close -- the fit is the main slate's "
        f"([learning] fit_secondary_slates is off). `{command}` refits it on main slates."
    )
    return True


def _carry_before_close(cfg: Config, week: int | None) -> None:
    """Before a close books anything: when the sheet before this one by date is a secondary slate's (Week 12
    main after Thanksgiving), or this sheet is one, its Starting Bankroll is re-read from that sheet's Ending
    (`dfs bankroll carry`), so Week 12 main set up before Thanksgiving was played starts where Thanksgiving
    ended. Main after main (no [slates.*]) is exactly as before: nothing is read. Stops the close on a failed
    read-back."""
    from dfs import slate_chain

    _, chain = _slate_chain(cfg)
    if not chain:
        return
    me = slate_chain.find(chain, cfg.google_sheets.sheet_id)
    resolved = week if week is not None else (me.week if me is not None else None)
    if resolved is None:
        return
    at = slate_chain.position(resolved, slate.current())
    prev = slate_chain.previous(chain, at)
    if prev is None or (slate.is_main() and prev.is_main):
        return
    console.print("[bold]Starting bankroll[/bold] (the slate before this one by date)")
    if not _carry_from_previous(cfg, SheetsClient(cfg.google_sheets), prev):
        raise typer.Exit(code=1)
    console.print("")


def _carry_from_previous(cfg: Config, client: SheetsClient, prev, *, write: bool = True) -> bool:  # noqa: ANN001
    """This sheet's Starting Bankroll cells from `prev`'s (a `slate_chain.Link`) Ending cells, read back
    (`sheet_bankroll_carry`), then the STAKES block (it reads Starting Bankroll) when anything changed. False
    (and says why) when it could not."""
    from dfs.sheet_bankroll_carry import CarryError, carry_starting
    from dfs.sheet_bankroll_carry import describe as describe_carry

    console.print(f"From {prev.title!r} (Season row {prev.label!r}):")
    try:
        carries = carry_starting(_client_for(cfg, prev.sheet_id), client, cfg.bankroll.tab, write=write)
    except (SheetsError, CarryError) as e:
        console.print(f"[red]Could not carry the bankroll:[/red] {escape(str(e))}")
        return False
    for line in describe_carry(carries):
        console.print(f"  {cfg.bankroll.tab}!{escape(line)}")
    changed = any(c.changed for c in carries)
    if write and changed:
        _refresh_stakes_block(cfg, client)
    elif not write and changed:
        console.print("[yellow]--dry-run: nothing written.[/yellow]")
    return True


def _secondary_slates_after_close(cfg: Config, csv: Path, closed: int | None) -> None:
    """One line per secondary slate the closed week had (Thanksgiving): its money left out of this ledger
    (booked on its own sheet), its standings kept apart, its learning skipped (`slate_close`). Silent for a
    week with none; never fails."""
    from dfs import slate_close
    from dfs.nfl_calendar import current_season

    try:
        lines = slate_close.close_lines(cfg, csv, current_season(), closed)
    except Exception as e:  # noqa: BLE001 - the close already succeeded
        console.print(f"[yellow]Secondary slates not summarised ({escape(str(e))}).[/yellow]")
        return
    for line in lines:
        console.print("\n" + escape(line), highlight=False, soft_wrap=True)


def _du_line_after_close(closed: int | None) -> None:
    """Refit the double-up line the cash band is shown against (`data/model_cache/du_line.json`) on every
    week with standings, the one just closed included (blueprint Phase A; `du_line_retro.refresh_summary`:
    only weeks not simulated before are simulated, so a close adds about a minute). NEVER fails the close."""
    if closed is None or _fit_skipped("The double-up line", "dfs research refresh --only du_line"):
        return
    try:
        from dfs.nfl_calendar import current_season
        from dfs.sim import du_line_retro

        summary = du_line_retro.refresh_summary(current_season(), closed)
        head = (summary.get("headline") or [""])[0]
        console.print(f"\n[green]OK[/green] double-up line refitted: {escape(head)}", highlight=False)
    except Exception as e:  # noqa: BLE001 - the close never fails over the band's line
        console.print(
            f"[yellow]The double-up line was not refitted ({escape(str(e))}); `dfs research refresh --only "
            "du_line` refits it.[/yellow]"
        )


def _plan_k_after_close(cfg: Config, closed: int | None) -> None:
    """The Week page's bankroll curve (the Season row the close just wrote), the copies estimate refitted on
    the new standings, and the closed week's review (`week_review`: what won, the process scorecard, exposure,
    our numbers). Never fails the close."""
    from dfs.nfl_calendar import current_season, current_week
    from dfs.sim import dup_calibration

    try:
        _save_bankroll_health(cfg, SheetsClient(cfg.google_sheets), current_season(), current_week())
    except Exception as e:  # noqa: BLE001 - the close never fails over the Week page
        console.print(f"[yellow]Bankroll health not read ({escape(str(e))}).[/yellow]")
    try:
        if _fit_skipped("The copies estimate", "dfs contests dupes"):
            raise _Skipped
        result = dup_calibration.run([], current_season())
        dup_calibration.save(result)
        console.print(
            f"[green]OK[/green] copies estimate recalibrated on Weeks {', '.join(map(str, result['weeks']))}"
        )
    except _Skipped:
        pass
    except Exception as e:  # noqa: BLE001 - the close never fails over a study
        console.print(
            f"[yellow]Copies estimate not recalibrated ({escape(str(e))}); `dfs contests dupes` reruns "
            "it.[/yellow]"
        )
    if closed is None:
        return
    try:
        from dfs import week_review

        console.print(
            "\n[bold]The week reviewed[/bold] (what won, the process scorecard, exposure, our numbers)"
        )
        week_review.run(current_season(), closed, say=lambda t: console.print(escape(t), highlight=False))
    except Exception as e:  # noqa: BLE001 - the close never fails over the Week page
        console.print(
            f"[yellow]Week review skipped ({escape(str(e))}); `dfs week review` reruns it.[/yellow]"
        )


def _research_after_close(cfg: Config, week: int | None, *, monthly: bool = False) -> None:
    """`week close --research`: Monday's offline studies and their one report. NEVER fails the close (it is
    done); the studies run as child processes under `caffeinate` where there is one and stop at the
    deadline."""
    from dfs import close_research
    from dfs.nfl_calendar import current_season
    from dfs.research import refresh

    close_text = console.export_text(clear=False)
    console.record = False
    console.print("\n[bold]Research[/bold] (the scorecards; the monthly studies on a month's first close)...")
    try:
        season = current_season()
        scored = refresh.latest_scored_week(season)
        client = SheetsClient(cfg.google_sheets)
        closed = _closed_week(cfg, week)
        closed = scored if closed is None else closed
        if closed is None or scored is None or scored < closed:
            console.print(
                f"[yellow]Week {closed} is not scored yet (nflverse posts stats a day or two late); run "
                "`dfs results update`, then `dfs research close-report`.[/yellow]"
            )
            return
        close_research.save_close_text(season, closed, close_text)
        decisions = close_research.decisions_from_tab(client, closed)
        keep_awake = _keep_awake()
        try:
            path, results, wall = close_research.run(
                season,
                closed,
                close_text=close_text,
                decisions=decisions,
                monthly=monthly,
                log=lambda line: console.print(escape(line)),
            )
        finally:
            if keep_awake is not None:
                keep_awake.terminate()
        for line in close_research.summary_lines(results, season, closed, path, wall, decisions):
            console.print(escape(line), highlight=False, soft_wrap=True)
    except Exception as e:  # noqa: BLE001 - the close already succeeded; never fail it over the studies
        console.print(
            f"[yellow]Research not run ({escape(str(e))}); `dfs research close-report` runs it.[/yellow]"
        )


def _keep_awake():  # noqa: ANN202 - a Popen or None
    """Hold off idle sleep for as long as this process runs (a sleeping Mac froze long jobs for an hour).
    macOS `caffeinate -i -w <pid>`; None where it is not available."""
    import os
    import subprocess

    try:
        return subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])  # noqa: S603, S607
    except OSError:
        return None


def _keep_dk_files_before_scoring(cfg: Config, csv: Path) -> None:
    """Keep the week's DK files and merge the history into the contest log BEFORE Model Check is scored: its
    ownership and WHEN WE DISAGREE tables are built from the kept standings and the log, so scored first they
    stopped at the week before (found on Week 7: no Week 7 row, "refitted on weeks 2, 4, 5, 6"). The contests
    step that follows finds the files already kept. Soft: a failure here leaves the later step to do it."""
    from dfs.contests import capture
    from dfs.paths import DK_STANDINGS_DIR

    console.print("\n[bold]Keeping the week's DK files[/bold] (Model Check scores against them)...")
    try:
        _keep_history_export(csv)
        from dfs import slate_close

        divert = slate_close.standings_divert(cfg, csv)
        got = capture.capture_standings(
            Path(cfg.contests.downloads_dir).expanduser(), DK_STANDINGS_DIR, divert
        )
        from dfs.nfl_calendar import current_season
        from dfs.paths import CONTESTS_DIR

        tagged = slate_close.tag_log(cfg, CONTESTS_DIR / "contest_log.csv", current_season())
        if tagged:
            console.print(f"Contest log: {tagged} entr{'y' if tagged == 1 else 'ies'} tagged with its slate.")
        for line in capture.describe(got):
            console.print(escape(line))
    except Exception as e:  # noqa: BLE001 - the bankroll side already succeeded; the contests step retries
        console.print(f"[yellow]Could not keep the DK files first ({e}); the contests step will.[/yellow]")


def _keep_history_export(csv: Path) -> None:
    """`bankroll sync` keeps what it read: a copy of the export in data/raw/dk_history/ and its entries merged
    into the durable contest log. Soft: the sync itself has already succeeded."""
    from dfs.contests import capture, history
    from dfs.paths import CONTESTS_DIR, DK_HISTORY_DIR

    try:
        kept, new = capture.keep_history_copy(csv, DK_HISTORY_DIR)
        merged = history.merge_into(CONTESTS_DIR / "contest_log.csv", csv)
        console.print(
            f"Kept the export ({'copied to' if new else 'already in'} {kept}); contest log: "
            f"{merged.added} new entries, {merged.total} in all."
        )
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]Could not keep the export ({e}).[/yellow]")


def _resolve_history_csv(cfg: Config, csv: Path | None) -> Path:
    """The history export to read: the one given, else the newest in Downloads (by header). Says which."""
    from dfs import contests_close as weekly

    found, how = weekly.resolve_history(csv, Path(cfg.contests.downloads_dir).expanduser())
    if found is None:
        console.print(f"[red]{how}.[/red] Export it from DraftKings (My Contests > History) or pass --csv.")
        raise typer.Exit(code=1)
    console.print(f"Contest history: [bold]{found}[/bold] ({how}).\n")
    return found


def _contests_after_close(cfg: Config, csv: Path) -> None:
    """The contest side of the close: keep the files, learn from the standings, fill Cash Line, rebuild the
    Contests tab. NEVER fails the close (see `contests.weekly`)."""
    from dfs import contests_close as weekly

    console.print("\n[bold]Contests[/bold] (history kept, standings read, Cash Line, Contests tab)...")
    try:
        weekly.run_contests(
            cfg,
            csv,
            client=SheetsClient(cfg.google_sheets),
            log_pool=True,
            progress=lambda line: console.print(escape(line)),
        )
    except Exception as e:  # noqa: BLE001 - the bankroll side already succeeded; never fail the close over this
        console.print(f"[yellow]Contests not updated ({e}); run `dfs contests update` later.[/yellow]")


def _stakes_after_close(cfg: Config) -> None:
    """Rebuild the Bankroll tab's STAKES block once the contest log and the Season tab hold the closed week.
    NEVER fails the close."""
    try:
        _refresh_stakes_block(cfg, SheetsClient(cfg.google_sheets))
    except Exception as e:  # noqa: BLE001 - the close already succeeded; never fail it over this
        console.print(
            f"[yellow]STAKES block not rebuilt ({escape(str(e))}); run `dfs bankroll stakes`.[/yellow]"
        )


def _closed_week(cfg: Config, week: int | None) -> int | None:
    """The week being closed: `--week`, else the connected sheet's title (None when neither can be read)."""
    if week is not None:
        return week
    from dfs.week import parse_week_from_title

    if not slate.is_main():
        from dfs.results_update import slate_week

        return slate_week(cfg)  # `[slates.<key>] week`, else the slate sheet's title
    try:
        title = SheetsClient(cfg.google_sheets).describe()[0]
        return parse_week_from_title(title)
    except Exception:  # noqa: BLE001 - the steps that need it say they were skipped
        return None


def _cash_postmortem_after_close(week: int | None) -> None:
    """The cash post-mortem for the week just closed (Plan D item 8): terminal, and the close report through
    the recorded console. Appends to data/contests/cash_postmortem.csv. NEVER fails the close."""
    from dfs import cash_postmortem
    from dfs.nfl_calendar import current_season

    console.print("")
    if week is None:
        console.print("[yellow]Cash post-mortem skipped (the closed week is not known).[/yellow]")
        return
    try:
        lines = cash_postmortem.run(current_season(), week)
    except FileNotFoundError as e:
        if not slate.is_main() and not _slate_played_double_ups(current_season(), week):
            console.print("Cash post-mortem: no double-ups on this slate.")
        else:
            console.print(f"[yellow]Cash post-mortem skipped ({escape(str(e))}).[/yellow]")
        return
    except Exception as e:  # noqa: BLE001 - the close already succeeded; never fail it over this
        console.print(f"[yellow]Cash post-mortem skipped ({escape(str(e))}).[/yellow]")
        return
    for line in lines:
        console.print(escape(line), highlight=False, soft_wrap=True)


def _slate_played_double_ups(season: int, week: int) -> bool:
    """Whether the active secondary slate's own contest log rows (`slate_close.own_log`) hold a double-up in
    `week`. True when the log cannot be read, so the close keeps its usual "download them" line."""
    from dfs import slate_close
    from dfs.contests import history

    try:
        typed = history.typed(slate_close.own_log(season))
    except Exception:  # noqa: BLE001 - unreadable: say what the close always said
        return True
    if typed.empty:
        return False
    rows = typed[(typed["season"] == season) & (typed["week"] == week)]
    return bool(rows["format"].astype(str).str.contains("Double Up", case=False).any())


def _entered_record_warning(week: int | None) -> None:
    """Warn when the closed week has no `dfs entries record` file (Plan D item 5). Never fails the close."""
    from dfs import entered
    from dfs.nfl_calendar import current_season

    if week is None:
        return
    try:
        text = entered.missing_warning(current_season(), week)
    except Exception:  # noqa: BLE001 - a warning only
        return
    if text:
        console.print(f"\n[yellow]{escape(text)}[/yellow]")


def _contest_plan_after_close(cfg: Config, week: int | None) -> None:
    """`spent $X vs plan $Y (by format)` for the week just closed, from the contest log the contests step
    just updated (Plan D item 3; `dfs contests plan` has the whole report). NEVER fails the close."""
    from dfs import contest_plan
    from dfs.contests import history
    from dfs.nfl_calendar import current_season
    from dfs.paths import CONTESTS_DIR
    from dfs.sheet_stakes import _cell
    from dfs.week import BANKROLL_WEEKLY_BUDGET_CELL

    try:
        season = current_season()
        typed = history.typed(history.read_log(CONTESTS_DIR / "contest_log.csv"))
        typed = _slate_log(cfg, typed, season)  # each slate's spend against its own sheet's plan
        closed = week if week is not None else contest_plan.last_week(typed, season)  # the log's last week
        if closed is None:
            return
        budget = _cell(SheetsClient(cfg.google_sheets), cfg.bankroll.tab, BANKROLL_WEEKLY_BUDGET_CELL)
        check = contest_plan.check_week(typed, season, closed, cfg.contest_plan, budget)
        console.print("\n" + escape(check.line()), highlight=False)
        _tier_line_after_close(typed, season, closed, cfg, budget)
        _h2h_log_after_close(cfg, season, closed)
        from dfs.nfl_calendar import current_week

        _save_ledger(cfg, season, max(current_week(), closed), through=closed, budget=budget)
    except Exception as e:  # noqa: BLE001 - the close already succeeded; never fail it over this
        console.print(f"[yellow]Contest plan check skipped ({e}); `dfs contests plan` shows it.[/yellow]")


def _slate_log(cfg: Config, frame, season: int):  # noqa: ANN001, ANN202 - DataFrames
    """The contest log narrowed to this slate's rows (`slate_chain.log_for_slate`): the main slate's spend
    never counts Thanksgiving's entries once Thanksgiving has a sheet, and Thanksgiving's counts only its own.
    The frame as it is with no [slates.*]."""
    from dfs import slate_chain

    _, chain = _slate_chain(cfg)
    if not chain and slate.SLATE_COLUMN not in frame.columns and "slate_key" not in frame.columns:
        return frame
    return slate_chain.log_for_slate(frame, slate.current(), season, slate_chain.slate_weeks(chain))


def _h2h_log_after_close(cfg: Config, season: int, closed: int) -> None:
    """Append the closed week's H2H games to `data/contests/h2h_log.csv` (blueprint 13.2 item 5; it holds
    opponent names, stays in data/ and nothing prints it): this slate's own games, in its own file
    (`slate.data_path`). Fail-soft."""
    try:
        from dfs import entered, h2h_log
        from dfs.contests import history
        from dfs.paths import CONTESTS_DIR

        rec = entered.load(season, closed)
        n = h2h_log.append(
            slate.data_path(CONTESTS_DIR) / "h2h_log.csv",
            _slate_log(cfg, history.read_log(CONTESTS_DIR / "contest_log.csv"), season),
            season=season,
            week=closed,
            posted_or_joined=rec.h2h if rec is not None else "",
        )
        if n:
            console.print(f"H2H log: {n} game(s) of Week {closed} added.")
    except Exception as e:  # noqa: BLE001 - the close already succeeded
        console.print(f"[yellow]H2H log not updated ({escape(str(e))}).[/yellow]")


def _tier_line_after_close(typed, season: int, closed: int, cfg: Config, budget: float | None) -> None:  # noqa: ANN001
    """The week against the plan by tier (`contest_tiers`), one line in the close report, saved for the Week
    page's "Last week". Skipped quietly without a budget; the caller never fails over it."""
    import pandas as pd

    from dfs import contest_plan, week_inputs
    from dfs.nfl_calendar import current_week
    from dfs.paths import CONTESTS_DIR

    path = slate.data_path(CONTESTS_DIR) / "h2h_opponents.csv"
    opponents = pd.read_csv(path) if path.exists() else None
    spend = contest_plan.check_week_tiers(typed, season, closed, cfg.contest_plan, budget, opponents)
    if spend is None:
        return
    console.print(escape(f"Tier plan, Week {closed}: {spend.line()}"), highlight=False)
    week_inputs.save_input(
        "tier_week",
        {
            "week": closed,
            "line": spend.line(),
            "over": list(spend.over),
            "plan": {t: spend.plan.dollars(t) for t in ("A", "B", "C")},
            "spent": dict(spend.spent),
        },
        season=season,
        week=current_week(),
    )


def _score_results_after_close(cfg: Config) -> None:
    """Score the week that just finished and refresh Model Check. NEVER fails the close: nflverse
    publishes a day or two late, and any problem here is reported and skipped."""
    from dfs.nfl_calendar import current_season
    from dfs.results_update import update_results

    console.print("\n[bold]Scoring the week's projections[/bold] (Model Check)...")
    try:
        report = update_results(cfg, season=current_season())
    except Exception as e:  # noqa: BLE001 - the close itself already succeeded; never fail it over this
        console.print(f"[yellow]Model Check not updated ({e}); run `dfs results update` later.[/yellow]")
        return
    for line in report.lines:
        console.print(line)


@results_app.command("update")
def results_update_command(
    week: int = typer.Option(None, "--week", help="Score this completed week even if it is already scored."),
    all_weeks: bool = typer.Option(
        False, "--all", help="Rescore every completed week (flags are recomputed with today's code)."
    ),
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Write Model Check to this sheet instead of config.toml's (e.g. the template).",
    ),
    no_sheet: bool = typer.Option(
        False, "--no-sheet", help="Score to data/results/ only; do not touch the sheet."
    ),
) -> None:
    """Score every completed week that is not scored yet against nflverse's actual stats, then rebuild
    the `Model Check` tab from everything scored so far.

    Each player's projection is the last TFFB snapshot before HIS OWN kickoff; ValAdj, flags and the
    rosterable pool are recomputed from the archived raw snapshots with today's code. Actual DK points
    come from nflverse's `stats_player`/`stats_team` (real yardage bonuses; defenses from team stats plus
    the opponent's final score). nflverse lags a day or two after a week's games: if the stats are not
    out yet this says so and exits cleanly. Not part of `dfs sync`.
    """
    from dfs.nfl_calendar import current_season
    from dfs.results_update import update_results

    cfg = _load_config_or_exit()
    report = update_results(
        cfg,
        season=current_season(),
        week=week,
        rescore_all=all_weeks,
        sheet_id=sheet_id,
        write_sheet=not no_sheet,
    )
    for line in report.lines:
        console.print(line)


@bankroll_app.command("sync")
def bankroll_sync(
    csv: Path = typer.Option(
        None,
        "--csv",
        help="Path to a DK contest-history CSV export (My Contests > export). Left out, the newest "
        "history export in your Downloads folder is used (found by its header row).",
    ),
    week: int = typer.Option(
        None,
        "--week",
        help="Reconcile this week's ledger instead of the week the connected sheet's own "
        "title says it is. Only needed to hand-reconcile a specific week.",
    ),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Classify contest entries into Cash/GPP and append new ones to the
    bankroll tab, then auto-fill Results (Week, Cash Pts, H2H Entered/Win --
    Fix 2.16/2.17) from the same export, sorted into NFL weeks by each
    entry's own contest date rather than assuming the file is one week's
    worth. Cash Line and the team-colour columns in Results stay yours.

    Exporting contest history by hand (My Contests > export) and passing
    it here stays the supported path -- see `week_close`'s own docstring
    for why an automated fetch was investigated and deliberately not
    built.
    """
    cfg = _load_config_or_exit()
    csv = _resolve_history_csv(cfg, csv)
    _sync_bankroll_from_csv(cfg, csv, week=week)
    _keep_history_export(csv)


@bankroll_app.command("carry")
def bankroll_carry(
    dry_run: bool = typer.Option(False, "--dry-run", help="Say what would change; write nothing."),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Start this sheet's bankroll where the slate before it ended, by date: re-read that sheet's Ending
    Bankroll (and the PrizePicks and Underdog Endings) into this sheet's Starting cells, with a read-back.

    The chain runs in date order, a secondary slate in its place (Week 11, Week 12 Thanksgiving, Week 12).
    Run it when Week 12 main was set up before Thanksgiving was closed; the Week 12 main close runs it first
    on its own. Reads the previous sheet and never writes it; the typed inputs (Budget, Deposited, Withdrawn,
    Weekly Budget) are this sheet's own and are never touched. The STAKES block is rebuilt when the start
    changed, and that sheet's row on this sheet's Season tab ("12 Thu") is re-read from its Bankroll (a
    Season cell you changed by hand is kept and said).
    """
    from dfs import slate_chain

    cfg = _load_config_or_exit()
    client = SheetsClient(cfg.google_sheets)
    try:
        title, url = client.describe()
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    console.print(f"Sheet: [bold]{title}[/bold]\n{url}\n")
    key = slate.current()
    try:
        week = parse_week_from_title(title) if key == slate.MAIN else slate.title_week(title)
    except ValueError:
        week = None
    if week is None:
        console.print(f"[red]{title!r} has no week in its title: nothing to carry into.[/red]")
        raise typer.Exit(code=1)
    _, chain = _slate_chain(cfg, always=True)
    prev = slate_chain.previous(chain, slate_chain.position(week, key))
    if prev is None:
        console.print(
            "[red]No sheet before this one in config.toml[/red] (sheet_id, previous_sheet_id, [slates.*]): "
            "nothing to carry from."
        )
        raise typer.Exit(code=1)
    if not _carry_from_previous(cfg, client, prev, write=not dry_run):
        raise typer.Exit(code=1)
    if not dry_run:
        # The sheet it carried from has its own row on this sheet's Season tab ("12 Thu"): re-read from that
        # sheet's Bankroll, so the row stops reading $0 once Thanksgiving is closed (Sam's hand edits win).
        try:
            other_columns = has_other_columns(client, cfg.season)
        except SheetsError as e:
            console.print(f"[yellow]Season: could not read its header ({escape(str(e))}).[/yellow]")
        else:
            _refresh_closed_week_row(
                cfg,
                _client_for(cfg, prev.sheet_id),
                client,
                old_title=prev.title,
                other_columns=other_columns,
                week=prev.week,
                key=prev.key,
            )


@bankroll_app.command("build-betting-ledger")
def bankroll_build_betting_ledger(
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Build on a different sheet instead of config.toml's -- template first, then live, "
        "per the two-sheet rule. This is a one-time structural build, not a per-week command.",
    ),
) -> None:
    """Round 5, item 7a: insert the hand-entered Betting ledger above the
    Cash ledger (see `sheet_bankroll_view.py`'s module docstring for why
    above Cash rather than below GPP), wire its Net into the existing
    Weekly Net rollup, and add the weekly summary row + pending-bet note.

    One-time and NOT safe to re-run against a sheet that already has the
    block -- it always inserts, never checks first. Run `dfs doctor`
    afterward; it will report a blank `bankroll.bets.header_row` if this
    was never run.
    """
    cfg = _load_config_or_exit()
    if cfg.bankroll.bets is None:
        console.print(
            "[red]config.toml is missing [bankroll.bets][/red] -- add it (see "
            "config.example.toml) with the post-insert row numbers before running this."
        )
        raise typer.Exit(code=1)

    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Building Betting ledger on: [bold]{title}[/bold]\n{url}\n")
        existing_header = client.read_range(cfg.bankroll.tab, f"A{HEADER_ROW}:A{HEADER_ROW}")
        existing_value = existing_header[0][0] if existing_header and existing_header[0] else ""
        if existing_value.strip() == BETTING_LEDGER_HEADER[0]:
            console.print(
                f"[red]{cfg.bankroll.tab}!A{HEADER_ROW} is already {existing_value!r} -- "
                "the Betting ledger looks already built here. Refusing to insert a second time."
            )
            raise typer.Exit(code=1)
        build_betting_ledger(client, cfg.bankroll.tab)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    console.print(
        f"Inserted {BLOCK_ROWS} rows at row {HEADER_ROW}. Cash/GPP shifted down by "
        f"{BLOCK_ROWS} rows -- update config.toml's [bankroll.cash]/[bankroll.gpp] row numbers "
        f"to match (old value + {BLOCK_ROWS}), then run `dfs doctor`."
    )


@bankroll_app.command("stakes")
def bankroll_stakes(
    propose: bool = typer.Option(
        False,
        "--propose",
        help="Print values for max_pct_bankroll_per_week and max_entry_fee_pct worked out from your own "
        "bankroll and weekly volatility, with the arithmetic. Read-only: nothing is written anywhere.",
    ),
    no_sheet: bool = typer.Option(
        False, "--no-sheet", help="Print the plan; do not write the STAKES block to the sheet."
    ),
    sheet_id: str = typer.Option(
        None,
        "--sheet-id",
        help="Read and write this sheet instead of config.toml's (e.g. the template: template first, "
        "then the live sheet).",
    ),
) -> None:
    """Rebuild the STAKES block on the Bankroll tab: your own ROI, cash rate and weekly volatility by format
    (this season and every season in the contest log), and this week's plan from the Weekly Budget on the tab
    and the rules you set under `[stakes]` in config.toml. Arithmetic on your history and your rules, not
    advice. `--propose` only prints; the block is rebuilt from scratch each run and nothing else on the tab
    is touched (it refuses if its area holds anything that is not a STAKES block)."""
    from dfs.nfl_calendar import current_season
    from dfs.sheet_stakes import StakesError, compute, load_typed, read_inputs, write_stakes
    from dfs.stakes import NOT_ADVICE, season_differences, spend_lines
    from dfs.stakes import plan_line as stakes_plan_line
    from dfs.stakes import propose as propose_rules

    cfg = _load_config_or_exit()
    gs_cfg = cfg.google_sheets.model_copy(update={"sheet_id": sheet_id}) if sheet_id else cfg.google_sheets
    client = SheetsClient(gs_cfg)
    try:
        title, url = client.describe()
        console.print(f"Stakes on: [bold]{title}[/bold]\n{url}\n")
        inputs = read_inputs(client, cfg.bankroll, cfg.season)
        typed = load_typed()
        season = current_season()
        _, plan, layout = compute(cfg.stakes, typed, inputs, season)
        if propose:
            for line in propose_rules(typed, inputs.bankroll).lines:
                console.print(escape(line))
            console.print("\nNothing was written. Put the values you choose under [stakes] in config.toml.")
            return
        console.print(escape(stakes_plan_line(plan)))
        proposal = propose_rules(typed, inputs.bankroll) if not typed.empty else None
        for line in spend_lines(plan, proposal, spent=inputs.spent, largest=inputs.largest_entry):
            console.print(escape(line.text()))
        for note in plan.warnings:  # information only: nothing is capped or blocked
            console.print(escape(note))
        if inputs.season_weeks:
            diffs = season_differences(inputs.season_weeks, typed, season)
            console.print(
                "Season tab against the contest log: "
                + ("every played week matches." if not diffs else f"{len(diffs)} difference(s), Season kept:")
            )
            for d in diffs:
                console.print(f"  {escape(d.line())}")
        console.print(NOT_ADVICE)
        if no_sheet:
            return
        console.print(write_stakes(client, layout, cfg.bankroll.tab))
        if not sheet_id:
            from dfs.nfl_calendar import current_week

            _save_bankroll_health(cfg, client, season, current_week())
    except (SheetsError, StakesError) as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise typer.Exit(code=1) from e


@ownership_app.command("log")
def ownership_log(
    csv: Path = typer.Option(
        ...,
        "--csv",
        help="Path to a DK 'export full standings' CSV, downloaded from a real "
        "contest's results page (a per-contest export, not the account-level contest-history one).",
    ),
    contest_id: str = typer.Option(
        None,
        "--contest-id",
        help="Defaults to the CSV filename's own contest ID (DK names these "
        "contest-standings-<id>.csv) -- pass this only if the file's been renamed.",
    ),
    week: int = typer.Option(None, "--week", help="Defaults to the current NFL week."),
    season: int = typer.Option(None, "--season", help="Defaults to the current season."),
) -> None:
    """Logs one contest's actual per-player ownership into the durable
    local ownership log (`data/ownership_log.csv`) -- a standalone record,
    not a calibration pipeline (the ProjOwn-vs-actual calibration this was
    originally meant to feed is dropped, Week 3 follow-ups Item 3; see
    `ownership.py`'s module docstring). File-based on purpose, not
    automated -- see that same docstring for why an automated per-contest
    fetch was investigated and deliberately not shipped. Safe to re-run
    against the same file: replaces that contest's rows rather than
    duplicating them.

    This export has no date of its own (unlike the account-level contest-
    history export `dfs bankroll sync` reads), so week/season can't be
    inferred from the file -- pass `--week` explicitly for anything other
    than the current week.
    """
    if not csv.exists():
        console.print(f"[red]No such file:[/red] {csv}")
        raise typer.Exit(code=1)

    resolved_contest_id = contest_id
    if resolved_contest_id is None:
        match = re.search(r"(\d+)", csv.stem)
        if not match:
            console.print(
                f"[red]Could not find a contest ID in the filename {csv.name!r}[/red] -- pass "
                "--contest-id explicitly."
            )
            raise typer.Exit(code=1)
        resolved_contest_id = match.group(1)

    df = pd.read_csv(csv)
    try:
        rows = parse_ownership_export(df)
    except KeyError as e:
        console.print(f"[red]CSV is missing an expected column:[/red] {e}")
        raise typer.Exit(code=1) from e

    resolved_week = week if week is not None else nfl_calendar.current_week()
    resolved_season = season if season is not None else nfl_calendar.current_season()

    written = append_ownership(
        rows, season=resolved_season, week=resolved_week, contest_id=resolved_contest_id
    )
    console.print(
        f"[green]OK[/green] contest {resolved_contest_id}, week {resolved_week}: logged {written} "
        f"player(s) ({int(rows['contest_entries'].iloc[0])} entries in the field)."
    )


def _results_have_slate_rows(client: SheetsClient, rc) -> bool:  # noqa: ANN001 - ResultsConfig
    """Whether Results has a secondary slate's row ("12 Thu"). A read that fails raises: taken for "none", the
    rows would be carried by position, one row off below that one."""
    from dfs import results_rows

    return results_rows.has_slate_rows(client, rc)


def _refresh_results_row(cfg: Config, source: SheetsClient, target: SheetsClient, link) -> None:  # noqa: ANN001
    """A secondary slate's Results row ("12 Thu") copied from its own sheet onto `target`, inserted there in
    date order when missing (`results_rows.copy_row`). Reads the slate's sheet, never writes it. Never fails
    the caller."""
    from dfs import results_rows

    try:
        _, done = results_rows.copy_row(source, target, cfg.results, link.week, link.key)
    except (*SHEETS_FAILURES, results_rows.ResultsRowError) as e:
        console.print(
            f"[yellow]{cfg.results.tab}: {link.label!r} not re-read from {link.title!r} ({e}).[/yellow]"
        )
        return
    for line in done:
        console.print(f"[green]OK[/green] {escape(line)}")
    console.print(f"[green]OK[/green] {cfg.results.tab!r} {link.label!r} re-read from {link.title!r}")


def _write_slate_results_row(cfg: Config, client: SheetsClient, entries: list, key: str, week: int) -> None:
    """A secondary slate's Results row ("12 Thu"): inserted in date order when the tab has none, then Cash Pts
    and H2H Entered / Win from the slate's own entries (`results_autofill.compute_week_results`). Stops the
    command on a failed write, as main's Results write does."""
    from dfs import results_rows
    from dfs.slate_chain import season_label

    by_week = compute_week_results(entries, nfl_calendar.current_season())
    stats = next(iter(by_week.values()), None) if by_week else None
    label = season_label(week, key)
    try:
        row, done = results_rows.ensure_row(client, cfg.results, week, key)
        for line in done:
            console.print(f"[green]OK[/green] {escape(line)}")
        if stats is not None:
            results_rows.write_row(client, cfg.results, row, stats)
    except (SheetsError, results_rows.ResultsRowError) as e:
        console.print(f"[red]Could not write {cfg.results.tab!r} {label!r}:[/red] {e}")
        raise typer.Exit(code=1) from e
    if stats is None:
        console.print(f"{cfg.results.tab!r} {label!r}: no scored entry of this slate yet.")
    else:
        console.print(
            f"\n[green]OK[/green] updated {cfg.results.tab!r} {label!r}: Cash Pts "
            f"{'-' if stats.cash_pts is None else stats.cash_pts}, H2H {stats.h2h_win} of {stats.h2h_entered}"
        )


def _refresh_closed_week_row(
    cfg: Config,
    closed: SheetsClient,
    target: SheetsClient,
    *,
    old_title: str,
    other_columns: bool,
    week: int | None = None,
    key: str = slate.MAIN,
) -> None:
    """Rewrites the closed week's Season row on `target` from the closed sheet's own Bankroll tab as it
    stands now (`season.read_week_close`): edits Sam made to that ledger after its close then reach
    Season, and Season's Ending matches the next week's Starting Bankroll (the Week 8 gap, Plan D item 2).
    A secondary slate's sheet (`key`, with its `week`) fills its own row ("12 Thu"), inserted in date order
    when `target` has none yet. Reads the closed sheet, never writes it. Never fails the caller."""
    from dfs.slate_chain import season_label

    name = f"week {week if week is not None else old_title}"
    try:
        week = week if week is not None else parse_week_from_title(old_title)
        name = f"week {week}" if key == slate.MAIN else repr(season_label(week, key))
        if key != slate.MAIN:
            for line in ensure_slate_row(target, cfg.season, week, key)[1]:
                console.print(f"[green]OK[/green] {escape(line)}")
        before = read_season_row(target, cfg.season, week, key)
        close = read_week_close(closed, cfg.bankroll, week, key)
        kept: list = []
        if not write_week_close(
            target,
            cfg.season,
            close,
            other_columns=other_columns,
            season=nfl_calendar.current_season(),
            kept=kept,
        ):
            return
        after = read_season_row(target, cfg.season, week, key)
    except (*SHEETS_FAILURES, ValueError, SeasonSlateRowError) as e:
        console.print(f"[yellow]Season: could not refresh {name}'s row ({e}).[/yellow]")
        return
    _print_kept_season_edits(kept)
    changed = season_row_changes(before, after)
    if changed:
        console.print(
            f"[green]OK[/green] {cfg.season.tab!r} {name} re-read from {old_title!r}'s Bankroll (edited "
            f"after its close): " + "; ".join(changed)
        )
    else:
        console.print(f"[green]OK[/green] {cfg.season.tab!r} {name} matches {old_title!r}'s Bankroll")


def _print_kept_season_edits(kept: list) -> None:
    """One line per Season cell Sam changed by hand and the write left alone (`season_edits`): his edits win,
    and the difference from his Bankroll tab is said, never fixed. The whole keep-list, so a stale tool value
    (a cell the tool has no record of writing) can be cleared by hand: the next re-read fills a blank cell."""
    if not kept:
        return
    stale = sum(1 for edit in kept if edit.unrecorded)
    head = f"Season: {len(kept)} cell(s) kept as they are (your edits win)"
    if stale:
        head += f"; {stale} with no record the tool wrote them: clear any that is a stale tool value"
    console.print(f"[yellow]{escape(head)}:[/yellow]")
    for edit in kept:
        console.print(f"[yellow]{escape(edit.line())}[/yellow]")


def _client_for(cfg: Config, sheet_id: str) -> SheetsClient:
    """A client on another sheet config.toml names (a slate of the chain), with the same credentials."""
    return SheetsClient(
        cfg.google_sheets.model_copy(update={"sheet_id": sheet_id, "previous_sheet_id": None})
    )


def _slate_chain(cfg: Config, *, always: bool = False) -> tuple[Config, list]:
    """config.toml as written, and every sheet it names in date order (`slate_chain.links`: Week 11, Week 12
    Thanksgiving, Week 12; each title is read). The chain is empty when config.toml has no [slates.*]: then
    nothing about it applies, and every command is exactly as before."""
    from dfs import slate_chain

    if slate.is_main():
        base = cfg
    else:
        from dfs.config import load_base_config

        base = load_base_config()
    if not getattr(base, "slates", None) and not always:
        return base, []
    skipped: list[str] = []

    def describe(sheet_id: str) -> str | None:
        try:
            return _client_for(base, sheet_id).describe()[0]
        except Exception:  # noqa: BLE001 - a sheet that cannot be read is left out, and said
            return None

    chain = slate_chain.links(base, describe, skipped=skipped)
    for item in skipped:
        console.print(f"[yellow]Not in the slate chain (no week in its title): {escape(item)}[/yellow]")
    return base, chain


def _slate_weeks(base: Config, chain: list, key: str, week: int) -> dict[str, int]:
    """Each secondary slate's week (`slate_chain.slate_weeks`), this sheet's own slate set to `week`. Stops
    the command when a configured slate's week cannot be told: its entries could otherwise be booked twice."""
    from dfs import slate_chain

    weeks = slate_chain.slate_weeks(chain)
    if key != slate.MAIN:
        weeks[key] = week
    unknown = sorted(set(getattr(base, "slates", {}) or {}) - set(weeks))
    if unknown:
        for k in unknown:
            console.print(
                f"[red]Which week is the {slate.label(k)} slate's sheet for?[/red] Its title has no week and "
                f"config.toml has none: add `week = <n>` under [slates.{k}] (or remove the table). Nothing "
                "was booked, so no entry goes in two ledgers."
            )
        raise typer.Exit(code=1)
    return weeks


def _refresh_chain_rows(
    cfg: Config,
    chain: list,
    target: SheetsClient,
    at: tuple[int, str],
    *,
    other_columns: bool,
    target_id: str | None = None,
) -> None:
    """The close's Season refresh along the chain: every sheet before this one back to the last main week
    (Week 12 main: Week 11 and Week 12 Thanksgiving) has its row re-read from its own Bankroll onto this
    sheet's Season tab. Reads those sheets, never writes them. Never fails the caller."""
    from dfs import slate_chain

    me = target_id or cfg.google_sheets.sheet_id  # the sheet being written (week new: the new copy)
    for link in slate_chain.since_last_main(chain, slate_chain.position(*at)):
        if link.sheet_id == me:
            continue
        source = _client_for(cfg, link.sheet_id)
        _refresh_closed_week_row(
            cfg,
            source,
            target,
            old_title=link.title,
            other_columns=other_columns,
            week=link.week,
            key=link.key,
        )
        if not link.is_main:  # a slate's Results row is its own sheet's; a main week's is carried by week new
            _refresh_results_row(cfg, source, target, link)


def _sync_bankroll_from_csv(cfg: Config, csv: Path, *, week: int | None = None, close: bool = False) -> None:
    """Shared by `bankroll sync` and `week close` -- see week_close's
    docstring for why `week close` doesn't yet pull contest history itself
    and still needs this same `--csv` export as an input.

    `week`, when given, overrides the week the ledger is scoped to (see
    below) -- for the rare case of reconciling a specific week by hand.

    `close`, set only by `week close`, gates the Season tab's Betting net/
    risked/record and Ending Bankroll write (Round 5, item 7d) -- those
    only mean "the week is done," so a mid-week `bankroll sync` re-run
    must not write a still-incomplete Ending balance into the Season row.
    Season's Cash/GPP net backfill runs either way, same as Results.
    """
    if cfg.bankroll.cash is None or cfg.bankroll.gpp is None:
        console.print(
            "[red]config.toml is missing [bankroll.cash]/[bankroll.gpp][/red] "
            "-- see config.example.toml for the shape."
        )
        raise typer.Exit(code=1)

    if not csv.exists():
        console.print(f"[red]No such file:[/red] {csv}")
        raise typer.Exit(code=1)

    df = pd.read_csv(csv)
    try:
        entries = parse_contest_history(df)
    except KeyError as e:
        console.print(f"[red]CSV is missing an expected column:[/red] {e}")
        raise typer.Exit(code=1) from e

    console.print(f"Parsed {len(entries)} entries from {csv}.")

    client = SheetsClient(cfg.google_sheets)
    try:
        title, url = client.describe()
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    console.print(f"Sheet: [bold]{title}[/bold]\n{url}\n")

    # Fix 1 (found live 2026-09-23): this used to scope the ledger filter to
    # `nfl_calendar.current_week()` -- TODAY's calendar week -- instead of
    # the week the TARGET SHEET represents. `current_week()` rolls over on
    # Tuesday (WEEK_ROLLOVER_LEAD_DAYS); Sam runs `week close` on Tuesday,
    # right after Monday Night Football, so by the time he runs it
    # `current_week()` has already moved on to next week and the filter
    # kept ZERO of the week just played. The sheet's own title ("Week N")
    # is unambiguous about which week its ledger is, so that's the scope
    # now -- with no fallback to current_week() if it doesn't parse (see
    # `week.parse_week_from_title`), since that fallback is exactly how
    # this broke. `--week` (passed through as `week` here) overrides it
    # for the rare hand-reconciliation case.
    season = nfl_calendar.current_season()
    key = slate.current()
    if week is not None:
        resolved_week = week
        source = "--week override"
    elif key != slate.MAIN:
        found = slate.title_week(title)
        if found is None:
            console.print(
                f'[red]{title!r} is not a slate sheet\'s title ("Week <n> <name>", e.g. "Week 12 '
                'Thanksgiving").[/red] Rename it, or pass --week.'
            )
            raise typer.Exit(code=1)
        resolved_week = found
        source = f'from sheet title "{title}"'
    else:
        try:
            resolved_week = parse_week_from_title(title)
        except ValueError as e:
            console.print(f"[red]{e}[/red]")
            raise typer.Exit(code=1) from e
        source = f'from sheet title "{title}"'
    # Every slate's sheet is a ledger of its own (`slate_chain`): with a [slates.*] sheet in config.toml, this
    # sheet books only its own slate's entries, so each entry is booked once, in one ledger.
    base, chain = _slate_chain(cfg)
    weeks = _slate_weeks(base, chain, key, resolved_week)

    # Fix 2.18 (found live 2026-09-22): the Bankroll cash/GPP ledger ranges
    # are cleared fresh every week by `dfs week new` (weekly_reset.
    # clear_previous_week), and each week lives on its own spreadsheet --
    # so an earlier week's entries are never in the new sheet's dedupe-key
    # column and `sync_bucket`'s dedupe alone can't tell them apart from
    # this week's. Narrow to this week's entries before appending to the
    # ledger; `compute_week_results` below still uses the full, unfiltered
    # `entries` for its season-long Results backfill -- see
    # bankroll.entries_for_week's docstring for why those two need
    # different scopes.
    ledger_entries = entries_for_week(entries, resolved_week, season)
    console.print(
        f"Closing Week {resolved_week} ({source}) -- {len(ledger_entries)} of {len(entries)} "
        "entries belong to this week."
    )
    if len(ledger_entries) != len(entries):
        console.print(
            "  (the rest are earlier weeks, already recorded on their own sheets, and are "
            "skipped here -- but still included in the Results backfill below)."
        )
    if weeks:
        from dfs import slate_chain

        week_entries = ledger_entries
        ledger_entries = slate_chain.for_slate(week_entries, key, season, weeks)
        console.print(
            f"The {slate.label(key)} slate's ledger: {len(ledger_entries)} of the week's {len(week_entries)} "
            "entries (each slate's sheet books its own; "
            + ", ".join(f"{k} = Week {w}" for k, w in sorted(weeks.items()))
            + ")."
        )

    # Plan D item 2: Cash and GPP are NFL only; other sports go to the Other Sports ledger (same bankroll).
    other_table = cfg.bankroll.other_table()
    try:
        other_ledger_present = other_table is not None and has_other_ledger(
            client, cfg.bankroll.tab, other_table
        )
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    buckets = {e.entry_key: ledger_bucket(e) for e in ledger_entries}
    cash_entries = [e for e in ledger_entries if buckets[e.entry_key] == "cash"]
    gpp_entries = [e for e in ledger_entries if buckets[e.entry_key] == "gpp"]
    other_entries = [e for e in ledger_entries if buckets[e.entry_key] == "other"]
    if other_entries and not other_ledger_present:
        console.print(
            f"[yellow]{len(other_entries)} non-NFL entr{'y' if len(other_entries) == 1 else 'ies'} go in the "
            "GPP "
            f"ledger: this sheet has no Other Sports ledger yet (`dfs setup other-sports`).[/yellow]"
        )
        gpp_entries, other_entries = gpp_entries + other_entries, []
    console.print(
        f"This week: {len(cash_entries)} cash, {len(gpp_entries)} GPP, {len(other_entries)} other sports."
    )

    try:
        results = [
            sync_bucket(client, cfg.bankroll.tab, cfg.bankroll.cash, cash_entries, "cash"),
            sync_bucket(client, cfg.bankroll.tab, cfg.bankroll.gpp, gpp_entries, "gpp"),
        ]
        if other_ledger_present:
            results.append(sync_bucket(client, cfg.bankroll.tab, other_table, other_entries, "other sports"))
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    any_skipped = False
    for result in results:
        console.print(
            f"\n[bold]{result.bucket}[/bold]: wrote {len(result.written_entries)}, "
            f"already synced {result.already_synced}, skipped (table full) {result.skipped_full}"
        )
        for e in result.written_entries:
            console.print(f"  + {e.entry} -- place {e.place}, {e.points} pts, net {e.net}")
        any_skipped = any_skipped or result.skipped_full > 0

    # Fix 2.16/2.17: auto-fill Results (Week, Cash Pts, H2H Entered/Win)
    # from the same parsed entries, grouped by the NFL week each entry's
    # own contest date falls into -- not by assuming this CSV is one
    # week's worth. A season-long export backfills every past week it
    # has real data for in one pass; Cash Line and the team-colour
    # columns are never touched (see results_autofill.write_results_updates).
    # Results is each slate's own record: the main slate's weeks by number, a secondary slate's in its own row
    # ("12 Thu", inserted in date order on its sheet; `results_rows`), each from its own entries only.
    from dfs import slate_close

    if key == slate.MAIN:
        results_entries = slate_close.main_slate_entries(
            entries, cfg, nfl_calendar.current_season(), resolved_week, weeks or None
        )
        week_results = compute_week_results(results_entries, nfl_calendar.current_season())
        try:
            written_weeks = write_results_updates(client, cfg.results, week_results)
        except SheetsError as e:
            console.print(f"[red]Could not write {cfg.results.tab!r}:[/red] {e}")
            raise typer.Exit(code=1) from e
        if written_weeks:
            weeks_str = ", ".join(str(w) for w in written_weeks)
            console.print(f"\n[green]OK[/green] updated {cfg.results.tab!r} for week(s): {weeks_str}")
    else:
        _write_slate_results_row(cfg, client, ledger_entries, key, resolved_week)

    # Round 5, item 7d (revised 2026-09-29): Season follows the LEDGER. This
    # week's Cash/GPP/Other net and cost come from the Bankroll tab's own weekly
    # summary (so a promo entry Sam zeroed stays zero), and past weeks are
    # never re-derived from the export. Betting net/risked/record and Ending
    # are gated to `week close` (`close=True`): mid-week they'd be incomplete.
    from dfs.slate_chain import season_label

    row_name = f"week {resolved_week}" if key == slate.MAIN else repr(season_label(resolved_week, key))
    try:
        other_columns = has_other_columns(client, cfg.season)
        if key != slate.MAIN:
            for line in ensure_slate_row(client, cfg.season, resolved_week, key)[1]:
                console.print(f"[green]OK[/green] {escape(line)}")
        week_close = read_week_close(client, cfg.bankroll, resolved_week, key)
        if not close:
            week_close.betting = None
            week_close.ending_bankroll = None
        kept: list = []
        season_written = write_week_close(
            client,
            cfg.season,
            week_close,
            other_columns=other_columns,
            season=nfl_calendar.current_season(),
            kept=kept,
        )
    except (SheetsError, SeasonSlateRowError) as e:
        console.print(f"[red]Could not write {cfg.season.tab!r}:[/red] {e}")
        raise typer.Exit(code=1) from e
    _print_kept_season_edits(kept)
    if season_written:
        t = week_close.totals
        line = f"cash {t.cash_net:+.2f}, GPP {t.gpp_net:+.2f}"
        if other_columns:
            line += f", other sports {t.other_net:+.2f}"
        console.print(
            f"[green]OK[/green] updated {cfg.season.tab!r} {row_name} from this sheet's ledger: {line}"
        )
        if close and week_close.betting is not None:
            console.print(
                f"[green]OK[/green] {cfg.season.tab!r} {row_name}: betting net "
                f"{week_close.betting.net:.2f}, ending bankroll {week_close.ending_bankroll}"
            )
    else:
        console.print(f"[yellow]{cfg.season.tab!r} has no row for {row_name} -- not written.[/yellow]")

    if close and chain:
        _refresh_chain_rows(cfg, chain, client, (resolved_week, key), other_columns=other_columns)
    elif close and cfg.google_sheets.previous_sheet_id:
        try:
            previous = SheetsClient(
                cfg.google_sheets.model_copy(update={"sheet_id": cfg.google_sheets.previous_sheet_id})
            )
            previous_title, _ = previous.describe()
            _refresh_closed_week_row(
                cfg, previous, client, old_title=previous_title, other_columns=other_columns
            )
        except (SheetsError, ValueError) as e:
            console.print(f"[yellow]Could not re-read last week's Bankroll for its Season row:[/yellow] {e}")

    if any_skipped:
        console.print(
            "[yellow]Some entries were skipped -- their table ran out of configured rows. "
            "Extend last_row in config.toml (and add matching formula rows in the sheet) "
            "to fit more.[/yellow]"
        )
        raise typer.Exit(code=1)


@auth_app.command("tffb")
def auth_tffb() -> None:
    """One-time interactive login to The Fantasy Footballers (DFS Pass)."""
    from dfs.browser import interactive_login

    interactive_login(
        "tffb",
        "https://www.thefantasyfootballers.com/2025-ultimate-dfs-pass/dfs-pass-lineup-optimizer/",
        success_check="the DFS Lineup Optimizer, not a 'Get the DFS Pass to unlock' paywall",
    )


@auth_app.command("fantasypros")
def auth_fantasypros() -> None:
    """One-time interactive login to FantasyPros (Part C -- anonymous
    projection pages cap at 10 players/position behind a registration
    wall; a logged-in session is required for full weekly projections)."""
    from dfs.browser import interactive_login

    interactive_login(
        "fantasypros",
        "https://www.fantasypros.com/nfl/projections/qb.php",
        success_check="more than 10 rows in the QB projections table, not a 'Create a free account' gate",
    )


def _pool_client_and_edge_tab() -> tuple[SheetsClient, str]:
    cfg = _load_config_or_exit()
    edge_tab = cfg.google_sheets.tab_mappings.get("edge")
    if not edge_tab:
        console.print("[red]No tab mapped for 'edge' in config.toml.[/red]")
        raise typer.Exit(code=1)
    return SheetsClient(cfg.google_sheets), edge_tab


def _print_candidates(query: str, candidates: list) -> None:
    console.print(f"[yellow]Multiple matches for {query!r} -- not guessing:[/yellow]")
    table = Table()
    table.add_column("Name")
    table.add_column("Pos")
    table.add_column("Salary")
    for c in candidates:
        table.add_row(c.name, c.position, c.salary)
    console.print(table)


@pool_app.command("add")
def pool_add(
    names: list[str] = typer.Argument(..., help="Player name(s) or substrings to add."),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Set EdgeRaw's Pool column to "Cash" for each name given, by exact
    match if one exists, else by substring -- multiple matches are
    printed (name, position, salary) and skipped rather than guessed at.
    A GPP build uses your Cash players too; mark one GPP on the Week page
    or in the sheet to keep him out of cash builds."""
    client, edge_tab = _pool_client_and_edge_tab()
    try:
        players = read_players(client, edge_tab)
        for query in names:
            matches = find_matches(players, query)
            if not matches:
                console.print(f"[red]No match for {query!r}[/red]")
            elif len(matches) > 1:
                _print_candidates(query, matches)
            else:
                player = matches[0]
                set_pool(client, edge_tab, player, "Cash")
                console.print(f"[green]OK[/green] added {player.name} ({player.position}, {player.salary})")
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e


@pool_app.command("remove")
def pool_remove(
    names: list[str] = typer.Argument(..., help="Player name(s) or substrings to remove."),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Clear EdgeRaw's Pool column for each name given -- same matching
    rules as `dfs pool add`."""
    client, edge_tab = _pool_client_and_edge_tab()
    try:
        players = read_players(client, edge_tab)
        for query in names:
            matches = find_matches(players, query)
            if not matches:
                console.print(f"[red]No match for {query!r}[/red]")
            elif len(matches) > 1:
                _print_candidates(query, matches)
            else:
                player = matches[0]
                set_pool(client, edge_tab, player, "")
                console.print(f"[green]OK[/green] removed {player.name}")
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e


@pool_app.command("list")
def pool_list(
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Every currently-pooled EdgeRaw player, grouped by position."""
    client, edge_tab = _pool_client_and_edge_tab()
    try:
        players = read_players(client, edge_tab)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e

    ticked = [p for p in players if p.pooled]
    if not ticked:
        console.print("[yellow]Pool is empty.[/yellow]")
        return

    by_position: dict[str, list] = {}
    for p in ticked:
        by_position.setdefault(p.position, []).append(p)

    for position in sorted(by_position):
        picks = by_position[position]
        console.print(f"\n[bold]{position}[/bold] ({len(picks)})")
        for p in picks:
            console.print(f"  {p.name} ({p.salary})")


@pool_app.command("clear")
def pool_clear(
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip the confirmation prompt."),
    slate_key: str = typer.Option(slate.MAIN, "--slate", help=slate.SLATE_HELP),
) -> None:
    """Clear every currently-pooled EdgeRaw player. Confirms first
    unless `--yes` is given -- this touches every pooled row at once."""
    client, edge_tab = _pool_client_and_edge_tab()
    try:
        players = read_players(client, edge_tab)
        ticked = [p for p in players if p.pooled]
        if not ticked:
            console.print("[yellow]Pool is already empty.[/yellow]")
            return
        if not yes:
            confirmed = typer.confirm(f"Untick all {len(ticked)} pooled player(s)?")
            if not confirmed:
                console.print("Cancelled.")
                raise typer.Exit(code=0)
        count = clear_all(client, edge_tab, players)
    except SheetsError as e:
        console.print(f"[red]Sheets error:[/red] {e}")
        raise typer.Exit(code=1) from e
    console.print(f"[green]OK[/green] cleared {count} player(s)")


if __name__ == "__main__":
    app()
