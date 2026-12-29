"""Ask for a required argument instead of erroring -- for the launcher menu AND for typed commands.

`dfs week close` with no `--csv` used to stop with "Missing option '--csv'". In a real terminal it now asks
("DraftKings contest-history CSV ...") and carries on; with no terminal (a script, cron, CI, a pipe) it fails
exactly as before, so nothing automated changes. A blank answer cancels, and the usual error is shown.

Wiring: every `typer.Typer` in cli.py is created with `cls=PromptingGroup`. When a group resolves a leaf
command, `install` wraps that command's `parse_args`: it runs the normal parse, and on click's
MissingParameter asks for that one parameter (wording and defaults from `launcher.prompt_spec`, so the menu
and typed commands ask identically), appends the answer to the arguments, and parses again. Only a MISSING
parameter is intercepted; a wrong value (a bad choice, a bad number) still errors normally, and `--help`
never prompts. Tests drive it through `CliRunner`, which has no terminal, so they see the old behaviour.
"""

from __future__ import annotations

import sys
from typing import Any

import typer
from typer.core import TyperGroup

from dfs import runlog
from dfs.launcher import MissingParam, answer_to_args, prompt_spec


def interactive() -> bool:
    """True only when both stdin and stdout are a real terminal (so a pipe or cron job never blocks)."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def ask(param: MissingParam) -> str | None:
    """Prompt for one parameter; None when the answer is blank (cancel) or Ctrl-C."""
    hint = " (Enter to cancel)" if param.default is None else ""
    try:
        answer = typer.prompt(
            f"{param.question}{hint}", default=param.default or "", show_default=param.default is not None
        )
    except (typer.Abort, KeyboardInterrupt):
        return None
    return answer.strip() or None


def install(command: Any) -> None:
    """Wrap a leaf click command's `parse_args` so a missing required parameter is asked for (idempotent)."""
    if getattr(command, "_dfs_prompts_for_missing", False):
        return
    original = command.parse_args

    def parse_args(ctx: Any, args: list[str]) -> list[str]:
        extra: list[str] = []
        asked: set[str] = set()
        while True:
            try:
                return original(ctx, [*args, *extra])
            except Exception as e:  # click's own MissingParameter (Typer bundles its own click)
                param = getattr(e, "param", None)
                if type(e).__name__ != "MissingParameter" or param is None or not interactive():
                    raise
                if param.name in asked:
                    raise  # asked once already and still not satisfied: show the real error
                asked.add(param.name)
                spec = prompt_spec(f"dfs {' '.join(ctx.command_path.split()[1:])}", param)
                answer = ask(spec)
                if answer is None:
                    raise
                extra += answer_to_args(spec, answer)

    command.parse_args = parse_args
    command._dfs_prompts_for_missing = True


def _after_run(root: Any, argv: list[str], ok: bool) -> None:
    """The run log line (`runlog.py`) and, after a command that changes what the Week page shows, a fresh
    page (`week_page.after_command`). Never raises: neither may fail the command that just ran."""
    try:
        from dfs import runlog

        command = runlog.command_from_args(root, argv)
        if command is None or runlog.is_test_mode(command):
            return
        runlog.record(command, ok)
        if ok:
            from dfs import week_page

            week_page.after_command(command)
    except Exception:  # noqa: BLE001
        return


class _LockRefused(Exception):
    """Another writer holds `data/.run.lock`; the reason has been printed."""


def _run_lock_for(root: Any, argv: list[str]):
    """The run lock (`run_lock.py`) for the command `argv` names when it writes; a no-op for a command that
    only reads, `--help`, or the menu. A refusal prints what is running, since when and from where."""
    from contextlib import contextmanager

    from dfs import run_lock

    try:
        command = runlog.command_from_args(root, argv)
    except Exception:  # noqa: BLE001 - never fail a command over classifying it
        command = None

    @contextmanager
    def held():
        if not command or not run_lock.takes_lock(command):
            yield
            return
        try:
            with run_lock.hold(command):
                yield
        except run_lock.LockHeld as e:
            print(str(e), file=sys.stderr)
            raise _LockRefused from None

    return held()


class _ClosedWeek(Exception):
    """The command would write a closed week's sheet; the reason has been printed."""


def _leaf(root: Any, command: str) -> Any:
    """The click command a run-log name (`dfs setup pool-rows --write`) stands for, or None."""
    node = root
    for word in command.split()[1:]:
        if word.startswith("-"):
            break
        node = getattr(node, "commands", {}).get(word)
    return node


def _named_command(root: Any, argv: list[str]):
    """What holds for the whole command besides its slate and the run lock: its name, for the closed-week rule
    (`closed_week.running`); the refusal of one that would write a closed week's sheet, before it starts; and
    the kept output of `week new` / `week close` (`run_output`)."""
    from contextlib import contextmanager

    from dfs import closed_week, run_output
    from dfs.sheets import ClosedWeekError

    try:
        command = runlog.command_from_args(root, argv)
    except Exception:  # noqa: BLE001 - never fail a command over classifying it
        command = None

    @contextmanager
    def held():
        if command:
            opts = {o for p in getattr(_leaf(root, command), "params", ()) for o in getattr(p, "opts", ())}
            try:
                closed_week.refuse_command(
                    command, argv, dry_by_default="--write" in opts and "--dry-run" not in opts
                )
            except ClosedWeekError as e:
                print(str(e), file=sys.stderr)
                raise _ClosedWeek from None
        with closed_week.running(command), run_output.kept(command):
            yield

    return held()


def _slate_for(root: Any, argv: list[str]):
    """The slate the command works on (`slate.py`: `--slate`, else `DFS_SLATE`, else main), held for the whole
    command. Every command takes one except the season-long and login commands (`slate.MAIN_ONLY`), which
    refuse a secondary slate here, before they run: a printed reason and exit code 1."""
    from contextlib import contextmanager

    from dfs import slate

    @contextmanager
    def held():
        try:
            key = slate.from_args(argv)
        except slate.SlateError as e:
            print(str(e), file=sys.stderr)
            raise SystemExit(1) from None
        if key != slate.MAIN:
            try:
                command = runlog.command_from_args(root, argv)
            except Exception:  # noqa: BLE001 - unclassifiable: refuse rather than guess
                command = "dfs ?"
            why = slate.refusal(command, key)
            if why is not None:
                print(why, file=sys.stderr)
                raise SystemExit(1)
        with slate.active(key):
            yield key

    return held()


MAIN_ONLY_GROUPS = ("season", "auth")  # `slate.MAIN_ONLY`'s groups: their commands get no --slate


def add_slate_option(command: Any) -> None:
    """Give a leaf command the `--slate` option when it has none of its own (`slate.py`: every command takes
    one). The entry point reads the value before the command runs (`_slate_for`), so the option only has to
    be accepted and listed in --help; it is not passed to the function."""
    from typer.core import TyperOption

    from dfs import slate

    if any("--slate" in getattr(p, "opts", ()) for p in command.params):
        return
    command.params.append(
        TyperOption(
            param_decls=["--slate"],
            type=str,
            default=slate.MAIN,
            expose_value=False,
            show_default=True,
            help=slate.SLATE_HELP,
        )
    )


class PromptingGroup(TyperGroup):
    """A Typer group whose leaf commands ask for missing required parameters (see module docstring). The
    top-level one is also the entry point that writes the run log (`runlog.py`). Every leaf command under it
    takes `--slate` (`add_slate_option`), except under the season-long and login groups."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.name in MAIN_ONLY_GROUPS:
            return
        for command in self.commands.values():
            if not hasattr(command, "commands"):
                add_slate_option(command)

    def main(self, *args: Any, **kwargs: Any):
        argv = kwargs["args"] if "args" in kwargs else (args[0] if args else None)
        argv = list(sys.argv[1:] if argv is None else argv)
        try:
            with _slate_for(self, argv), _run_lock_for(self, argv), _named_command(self, argv):
                return self._main_logged(argv, *args, **kwargs)
        except (_LockRefused, _ClosedWeek):
            raise SystemExit(1) from None

    def _main_logged(self, argv: list[str], *args: Any, **kwargs: Any):
        code = 0
        try:
            return super().main(*args, **kwargs)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
            raise
        except BaseException as e:
            code = getattr(e, "exit_code", 1)
            raise
        finally:
            _after_run(self, argv, code == 0)

    def resolve_command(self, ctx: Any, args: list[str]):
        name, command, rest = super().resolve_command(ctx, args)
        if command is not None and not hasattr(command, "commands"):
            install(command)
        return name, command, rest
