"""`dfs week close --research`: Monday on autopilot -- the offline studies after a close.

The close runs as it always did; then (each stage fail-soft, in its own process with its own log, bounded by
one overall deadline so an unattended run always ends) the **weekly** set, and the **monthly** set as well on
the first close of a month (`first_close_of_month`) or with `--monthly` (blueprint Phase D: the weekly
battery is the four scorecards; everything else is monthly):

| stage | set | what | module |
|---|---|---|---|
| `scorecards` | weekly | the four scorecards, and a line per change in use | `week_review`, `model_use` |
| `refresh` | monthly | `dfs research refresh --through <week>`: the weekly studies | `research.refresh` |
| `stacks` | monthly | `dfs stacks --retro`: the field refit and the retro | `sim.stacks_retro` |
| `calls` | monthly | the plays model's calls scored and its weights refitted | `research.plays_backtest` |
| `calls_flashback` | monthly | Flashback: the plays model's AVOID / FADE bans against today | `backtest` |

The settings the backtest compares live in the repo (`research/settings/*.toml`), not in a scratchpad.

The stages run as `python -m dfs.close_research stage <name>` children (a hung or crashed one cannot take the
others down; the parent kills its own process group at the deadline), write `<stage>.json` and `<stage>.log`
under `data/research/close/<season>-wk<NN>/`, and the parent folds them into ONE report,
`docs/research/weekly/<season>-wk<NN>-close.md` (gitignored): the close summary, each study's headline and
ship-bar verdict, and "changed since last week" against the previous close report. It prints a short summary
to paste to planning. Nothing here writes a sheet (the close itself did that before).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
import traceback
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

from dfs.paths import DATA_DIR, REPO_ROOT

REPORT_DIR = REPO_ROOT / "docs" / "research" / "weekly"
RUN_DIR = DATA_DIR / "research" / "close"
SETTINGS_DIR = REPO_ROOT / "research" / "settings"
METRICS_TAG = "dfs-close-research-metrics"
DEADLINE_MINUTES = 45.0
SUMMARY_LINES = 15
# One thread per numpy call in every stage: they share the cores and the backtest runs six workers itself.
THREAD_CAPS = {
    k: "1" for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")
}
STAGE_NAMES = ("refresh", "stacks", "calls", "calls_flashback")
WEEKLY = ("scorecards",)  # blueprint Phase D: every close
MONTHLY = STAGE_NAMES  # the first close of a month, or `--monthly`
ALL_STAGES = WEEKLY + MONTHLY
# The plays model's ban-only variants (Plan M, M1.5), each against today's builds of the same kind.
CALLS_PAIRS = (("calls_avoid_cash", "today_cash"), ("calls_fade_gpp", "today_gpp"))
# Longest first: the order they start in. All of them run at once (`run`): the machine has the cores, and
# the 45-minute budget is shorter than the stages run one after another.
STAGE_TITLES = {
    "scorecards": "The four scorecards",
    "refresh": "Weekly research reruns",
    "stacks": "Stacks: field refit and retro",
    "calls": "The plays model's calls: how they did, what they learned",
    "calls_flashback": "Flashback: the plays model's AVOID / FADE bans against today",
}


@dataclass
class StageResult:
    """One study's outcome as it goes into the report. `status` is ok, failed, skipped or timeout;
    `changed` is the study's own "changed since last week" lines (None: the parent compares `metrics` with
    the previous close report)."""

    key: str
    title: str
    status: str = "ok"
    verdict: str = ""
    ship_bar: str = ""
    headline: list[str] = field(default_factory=list)
    metrics: dict[str, float | bool] = field(default_factory=dict)
    changed: list[str] | None = None
    seconds: float = 0.0


# ---------------------------------------------------------------------------------------------------------
# The stages (each runs in its own process: `python -m dfs.close_research stage <name>`)
# ---------------------------------------------------------------------------------------------------------


_BEGAN = time.monotonic()


def _stamped(message: str) -> None:
    """A log line with the minutes since this stage began (the logs show where the time went)."""
    print(f"[{(time.monotonic() - _BEGAN) / 60:5.1f}m] {message}", flush=True)


def stage_refresh(season: int, week: int) -> list[StageResult]:
    """`dfs research refresh --through <week>`: every study of the weekly refresh as its own result, with
    the refresh's own comparison to its previous report."""
    from dfs.research import refresh

    path, studies, _load = refresh.refresh(season, week, log=_stamped)
    previous = refresh.previous_report(season, week)
    out = []
    for s in studies:
        result = StageResult(
            key=f"refresh.{s.key}",
            title=s.title,
            status=s.status,
            verdict=s.verdict,
            ship_bar=s.ship_bar,
            headline=list(s.headline),
            metrics=dict(s.metrics),
            seconds=s.seconds,
        )
        if s.status == "ok" and s.metrics:
            prior = previous[1].get(s.key) if previous else None
            result.changed = (
                (refresh.changes(prior, s.metrics) or ["nothing moved by more than 5%."])
                if prior
                else ["no earlier refresh report to compare."]
            )
        out.append(result)
    print(f"refresh report: {path}", flush=True)
    return out


def stage_stacks(season: int, week: int) -> list[StageResult]:
    """`dfs stacks --retro` without the sheet: refit the field model, rerun the retro, save its record."""
    from dfs.sim import stacks_retro

    payload = stacks_retro.refit_and_save(log=_stamped)
    z = payload.get("combined_z")
    verdict = str(payload.get("verdict", "?"))
    result = StageResult(
        key="stacks",
        title=STAGE_TITLES["stacks"],
        verdict=f"{verdict}" + (f" (combined z {z:.2f})" if isinstance(z, float) and z == z else ""),
        ship_bar=(
            "tested = the flagged stacks beat the same count of random candidate stacks (one-sided p < 0.05 "
            "combined over weeks) and in most weeks; weak = above the baseline in most weeks without that; "
            "an information view either way (`sim/stacks_retro.py`)"
        ),
        headline=[str(payload.get("line", ""))],
        metrics={"combined_z": round(float(z), 3) if isinstance(z, float) and z == z else 0.0}
        | {"tested": bool(payload.get("tested"))},
    )
    return [result]


def _baseline_pair(results, name_a: str, name_b: str):  # noqa: ANN001, ANN202 - backtest.Result
    from dfs import backtest as bt
    from dfs import backtest_report as br

    a, b = results[name_a], results[name_b]
    rows = pd.concat(
        [
            bt.rename_side(a.rows[a.rows["side"] == "backtest"], "A"),
            bt.rename_side(b.rows[b.rows["side"] == "backtest"], "B"),
        ]
    )
    table = bt.contest_table(rows)
    scope = "entry" if br.enters_differently(a) or br.enters_differently(b) else "any"
    paired = bt.paired_vs(table, "A", "B", scope, None)
    return paired, br.compare_lines(a, b), scope


def _flashback(week: int, pairs: tuple[tuple[str, str], ...], key: str) -> list[StageResult]:
    """Flashback: each `(candidate, baseline)` pair of settings files, on every week with standings up to
    `week`, all in one run; one result per candidate against its baseline."""
    from dfs import backtest as bt
    from dfs import backtest_report as br
    from dfs import backtest_settings as bs

    stems = list(dict.fromkeys(n for pair in pairs for n in pair))
    settings = {n: bs.load(SETTINGS_DIR / f"{n}.toml") for n in stems}
    weeks = list(range(1, week + 1))
    results = bt.backtest(weeks, list(settings.values()), log=_stamped)
    out = []
    for name, base in pairs:
        paired, lines, scope = _baseline_pair(results, settings[name].name, settings[base].name)
        out.append(
            StageResult(
                key=f"{key}.{name}",
                title=f"Flashback: {settings[name].name} against {settings[base].name}",
                verdict=lines[-1].split("Verdict on the ship bar", 1)[-1].lstrip(" :").strip()
                if lines and "Verdict on the ship bar" in lines[-1]
                else f"{paired['diff_week']:+.1%} ROI points by week",
                ship_bar=br.SHIP_BAR,
                headline=[f"Weeks {', '.join(map(str, results[settings[name].name].weeks))}.", "", *lines],
                metrics={
                    "weeks": paired["weeks"],
                    "contests": paired["contests"],
                    f"{scope} ROI diff by week": round(paired["diff_week"], 4),
                    f"{scope} ROI diff SE": round(paired["se_week"], 4),
                    "weeks won": paired["weeks_won"],
                },
            )
        )
    return out


def stage_calls_flashback(season: int, week: int) -> list[StageResult]:
    """Flashback: the plays model's ban-only variants (Plan M, M1.5) against today's builds of the same kind:
    cash builds without the AVOID calls, GPP builds without the FADE calls (`CALLS_PAIRS`). SHADOW."""
    return _flashback(week, CALLS_PAIRS, "calls_flashback")


def stage_calls(season: int, week: int) -> list[StageResult]:
    """The plays model (`research.plays_backtest.close_week`): the week's calls scored and appended to
    `data/research/calls_history.csv`, the weights refitted through the week. SHADOW."""
    from dfs.research import plays_backtest as pb

    out = pb.close_week(season, week, log=_stamped)
    held = out["held_out"]
    metrics: dict[str, float | bool] = {
        k: round(float(v), 4) for k, v in held.items() if v is not None and v == v
    }
    for key in ("cash_gap", "gpp_diff"):
        v = out.get(key)
        if v is not None and v == v:
            metrics[key] = round(float(v), 4)
    learned = "; ".join(out["shifts"]) or "no weight moved more than 0.005"
    labels = " | ".join(out["labels"]) or "no outcomes"
    headline = [
        f"Scored the {out['source']} calls of {out['at']} ({out['rows']} players); rows appended to "
        f"`{out['history']}`, weights saved to `{out['weights']}`.",
        "",
        f"- How last week's calls did: {labels}.",
        f"- What the calls learned this week (biggest weight shifts): {learned}.",
    ]
    if held:
        headline.append(
            "- Held out (Spearman with the week's result, relevant players): "
            + ", ".join(f"{k} {v:+.3f}" for k, v in held.items() if v == v)
        )
    return [
        StageResult(
            key="calls",
            title=STAGE_TITLES["calls"],
            verdict=f"what the calls learned this week: {learned}; {labels}"[:190],
            ship_bar=(
                "Shadow until the cash calls beat CalPts value and TFFB by more than 2 SE of the paired "
                "weekly gap in most weeks, and TARGET+LEVERAGE beat same-price players in the real top 1% "
                "at p < 0.05 "
                "(python -m dfs.research.plays_backtest run)"
            ),
            headline=headline,
            metrics=metrics,
        )
    ]


def stage_scorecards(season: int, week: int) -> list[StageResult]:
    """The four scorecards (`week_review.scorecard_inputs`), one result each: runs no builder."""
    from dfs import scorecard, week_review

    cards, *_ = week_review.scorecard_inputs(season, week, say=_stamped)
    keys = ("projection", "ownership", "calibration", "edge_at_lock")
    out = []
    for key, card in zip(keys, cards, strict=True):
        metrics: dict[str, float | bool] = {
            "weeks": float(card["weeks"]),
            "proven": card["status"] == "Proven",
        }
        if card.get("gap") is not None:
            metrics["gap"] = float(card["gap"])
        out.append(
            StageResult(
                key=f"scorecards.{key}",
                title=f"Scorecard: {card['model']}",
                verdict=f"{card['status']}: {card['season']}",
                ship_bar=(
                    f"Proven = ahead of its simple baseline by {scorecard.BAR_SE:g} SE, weeks as the "
                    f"unit; New under {scorecard.MIN_WEEKS} weeks; Overstated (calibration) = the cash "
                    "chance shown above the cash rate by as many"
                ),
                headline=[
                    f"This week: {card['week']}.",
                    f"Season: {card['season']}.",
                    f"Baseline: {card['baseline']}.",
                ],
                metrics=metrics,
            )
        )
    out.extend(_model_use_results(season, week))
    out.extend(_small_slate_results(season))
    return out


def _small_slate_results(season: int) -> list[StageResult]:
    """The small-slate scorecard (`small_slate_card`), one line per slate size, from every slate's rows (the
    close's week review recorded this slate's, when it was small). Nothing when no small slate has closed."""
    from dfs import small_slate_card, small_slate_store

    rows = small_slate_store.load_all(season)
    lines = small_slate_card.summary_lines(rows)
    if not lines:
        return []
    return [
        StageResult(
            key="scorecards.small_slates",
            title="Small slates: TFFB's ownership, ours, duplication and the double-up line",
            verdict=f"Measure only: {len(rows)} small slate{'s' if len(rows) != 1 else ''}",
            ship_bar=(
                f"Nothing is fitted or switched on; a slate-size ownership term is pre-registered for "
                f"{small_slate_card.FIT_AFTER}+ small slates (research/registry.toml, S1)."
            ),
            headline=lines,
            metrics={"small slates": float(len(rows))},
        )
    ]


def _model_use_results(season: int, week: int) -> list[StageResult]:
    """One more result after the four scorecards: one line per change that is switched on (the CashOwn
    double-up field, the CalPts residual step, ValAdj on CalPts, and CalPts itself against the plain average
    of its sources), each against the old way (`model_use`). Main slate only: each is fitted on its weeks.
    Nothing here switches anything off."""
    from dfs import model_use, slate

    if not slate.is_main():
        return []
    standings = model_use.close_lines(season, week, say=_stamped)
    if not standings:
        return []
    metrics: dict[str, float | bool] = {}
    for s in standings:
        metrics.update(
            {
                f"{s.key} weeks": float(s.weeks),
                f"{s.key} mean gain": round(s.mean, 3),
                f"{s.key} recent gain": round(s.recent, 3),
                f"{s.key} stopped": s.stopped,
            }
        )
    stopped = [s.label for s in standings if s.stopped]
    return [
        StageResult(
            key="scorecards.model_use",
            title="Models in use: still earning their place?",
            verdict=(
                f"Not ahead of the old way over the last {model_use.RECENT_WEEKS} weeks: {', '.join(stopped)}"
                if stopped
                else "Every change in use is ahead of the old way over its last "
                f"{model_use.RECENT_WEEKS} weeks"
            ),
            ship_bar=(
                f"A line says so when the change has not beaten the old way over its last "
                f"{model_use.RECENT_WEEKS} weeks. It never switches anything off: that is Sam's call."
            ),
            headline=[s.line() for s in standings],
            metrics=metrics,
        )
    ]


def first_close_of_month(season: int, week: int) -> bool:
    """True when `week`'s close (the Monday after its Sunday) is the first close in its calendar month."""
    from datetime import timedelta

    from dfs.contests.week_frames import sunday_of

    if week <= 1:
        return True
    this = sunday_of(season, week) + timedelta(days=1)
    before = sunday_of(season, week - 1) + timedelta(days=1)
    return (this.year, this.month) != (before.year, before.month)


def stages_for(season: int, week: int, *, monthly: bool = False) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(weekly, monthly) stages for this close: the monthly set is empty unless `monthly` or the first close
    of the month. A secondary slate's close runs the weekly set (its own four scorecards) alone: the monthly
    studies refit main's models (`slate.fit_keys`)."""
    from dfs import slate

    if not slate.is_main():
        return WEEKLY, ()
    return WEEKLY, (MONTHLY if monthly or first_close_of_month(season, week) else ())


STAGE_FUNCTIONS: dict[str, Callable[[int, int], list[StageResult]]] = {
    "scorecards": stage_scorecards,
    "refresh": stage_refresh,
    "stacks": stage_stacks,
    "calls": stage_calls,
    "calls_flashback": stage_calls_flashback,
}


def run_stage(name: str, season: int, week: int, out: Path) -> int:
    """The child process: run one stage, write its results as JSON. Exit 0 when it wrote them (a result may
    still say `failed`), 1 when the stage itself raised."""
    start = time.perf_counter()
    try:
        results = STAGE_FUNCTIONS[name](season, week)
    except Exception as e:  # noqa: BLE001 - one stage must not take the others down
        traceback.print_exc()
        results = [
            StageResult(
                key=name,
                title=STAGE_TITLES[name],
                status="failed",
                verdict=f"{type(e).__name__}: {e}",
                headline=[f"FAILED: {type(e).__name__}: {e}"],
            )
        ]
    elapsed = time.perf_counter() - start
    for r in results:
        if not r.seconds:
            r.seconds = elapsed
    out.write_text(json.dumps([asdict(r) for r in results]))
    return 0 if all(r.status != "failed" for r in results) else 1


# ---------------------------------------------------------------------------------------------------------
# The parent: start the stages, enforce the deadline, fold the results into one report
# ---------------------------------------------------------------------------------------------------------


def run_dir(season: int, week: int) -> Path:
    """`data/research/close/<season>-wkNN/`, or a secondary slate's own (`slate.data_path`)."""
    from dfs import slate

    return slate.data_path(RUN_DIR) / f"{season}-wk{week:02d}"


def close_text_path(season: int, week: int) -> Path:
    return run_dir(season, week) / "close.txt"


def save_close_text(season: int, week: int, text: str) -> Path:
    """What `dfs week close` printed, kept so the report (and a later standalone run) can quote it."""
    path = close_text_path(season, week)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _tail(path: Path, lines: int = 6) -> str:
    try:
        return " | ".join(path.read_text().strip().splitlines()[-lines:])[:400]
    except OSError:
        return ""


def _kill_group(proc: subprocess.Popen) -> None:
    """Stop a stage and the workers it started: its own process group only (a new session each)."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _stage_command(name: str, season: int, week: int, out: Path) -> list[str]:
    return [sys.executable, "-m", "dfs.close_research", "stage", name, "--season", str(season)] + [
        "--week",
        str(week),
        "--out",
        str(out),
    ]


def run_stages(
    season: int,
    week: int,
    stages: tuple[str, ...] = STAGE_NAMES,
    *,
    deadline_minutes: float = DEADLINE_MINUTES,
    log: Callable[[str], None] = print,
) -> list[StageResult]:
    """Start every stage at once, wait until they finish or the deadline passes (a stage still running is
    stopped and reported as a timeout), and return their results in `STAGE_NAMES` order."""
    directory = run_dir(season, week)
    directory.mkdir(parents=True, exist_ok=True)
    started: dict[str, tuple[subprocess.Popen, float, Path, Path]] = {}
    for name in stages:
        out, logfile = directory / f"{name}.json", directory / f"{name}.log"
        out.unlink(missing_ok=True)
        with logfile.open("w") as fh:
            proc = subprocess.Popen(  # noqa: S603 - our own interpreter and module
                _stage_command(name, season, week, out),
                stdout=fh,
                stderr=subprocess.STDOUT,
                cwd=REPO_ROOT,
                env={**os.environ, **THREAD_CAPS},
                start_new_session=True,
            )
        started[name] = (proc, time.monotonic(), out, logfile)
        log(f"  started {name} (pid {proc.pid}, log {logfile})")
    deadline = time.monotonic() + deadline_minutes * 60
    finished: dict[str, float] = {}
    timed_out: set[str] = set()
    while len(finished) < len(started):
        for name, (proc, began, _out, _log) in started.items():
            if name not in finished and proc.poll() is not None:
                finished[name] = time.monotonic() - began
                log(f"  {name} finished in {finished[name] / 60:.1f} min (exit {proc.returncode})")
        if time.monotonic() > deadline:
            for name, (proc, began, _out, _log) in started.items():
                if name not in finished:
                    _kill_group(proc)
                    finished[name] = time.monotonic() - began
                    timed_out.add(name)
                    log(f"  {name} stopped at the {deadline_minutes:g}-minute deadline")
            break
        time.sleep(2)
    results: list[StageResult] = []
    for name in stages:
        _proc, _began, out, logfile = started[name]
        seconds = finished.get(name, 0.0)
        if name in timed_out:
            results.append(
                StageResult(
                    key=name,
                    title=STAGE_TITLES[name],
                    status="timeout",
                    verdict=f"stopped at the {deadline_minutes:g}-minute deadline",
                    headline=[f"Stopped at the deadline. Last log lines: {_tail(logfile)}"],
                    seconds=seconds,
                )
            )
            continue
        try:
            loaded = [StageResult(**r) for r in json.loads(out.read_text())]
        except (OSError, ValueError, TypeError):
            loaded = [
                StageResult(
                    key=name,
                    title=STAGE_TITLES[name],
                    status="failed",
                    verdict="no result written",
                    headline=[f"The stage ended without a result. Last log lines: {_tail(logfile)}"],
                    seconds=seconds,
                )
            ]
        results += loaded
    return results


# ---------------------------------------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------------------------------------


def report_path(season: int, week: int, directory: Path | None = None) -> Path:
    """`<season>-wkNN-close.md`; a secondary slate's report is its own, `<season>-wkNN-thu-close.md`."""
    from dfs import slate

    tag = "" if slate.is_main() else f"-{slate.current()}"
    return (directory or REPORT_DIR) / f"{season}-wk{week:02d}{tag}-close.md"


def previous_report(season: int, week: int, directory: Path | None = None) -> tuple[Path, dict] | None:
    """The newest close report of the season for a week before `week`, with the metrics it embeds."""
    from dfs import slate

    directory = directory or REPORT_DIR
    tag = "" if slate.is_main() else f"-{slate.current()}"  # each slate against its own earlier report
    found = []
    for path in directory.glob(f"{season}-wk*{tag}-close.md") if directory.exists() else []:
        match = re.search(rf"-wk(\d+){tag}-close\.md$", path.name)
        if match and int(match.group(1)) < week:
            found.append((int(match.group(1)), path))
    for _w, path in sorted(found, reverse=True):
        metrics = read_metrics(path)
        if metrics is not None:
            return path, metrics
    return None


def read_metrics(path: Path) -> dict | None:
    match = re.search(rf"<!-- {METRICS_TAG} (.*?) -->", path.read_text(), flags=re.S)
    return json.loads(match.group(1)) if match else None


def fill_changes(results: list[StageResult], previous: tuple[Path, dict] | None) -> None:
    """Give every ok result without its own comparison the lines that moved since the previous report."""
    from dfs.research import refresh

    for r in results:
        if r.changed is not None or r.status != "ok" or not r.metrics:
            continue
        if previous is None:
            r.changed = ["no earlier close report."]
            continue
        prior = previous[1].get(r.key)
        if not prior:
            r.changed = ["new in this report."]
            continue
        r.changed = refresh.changes(prior, r.metrics) or ["nothing moved by more than 5%."]


def decisions_from_tab(client, week: int | None = None) -> list[str] | None:  # noqa: ANN001 - a SheetsClient
    """The Contests tab's THIS WEEK, YOUR DECISIONS lines (the five after the heading), or None when the
    tab or the block is not there. With `week`, also None when the heading names another week ("... - Week
    13" on Week 14's close: a Contests rebuild that failed left last week's block, or the sheet is a copy of
    last week's). Read only."""
    from dfs import sheet_contests

    try:
        rows = client.read_tab(sheet_contests.CONTESTS_TAB)
    except Exception:  # noqa: BLE001 - a missing tab or a failed read just leaves the block out
        return None
    for i, row in enumerate(rows):
        heading = next((str(c) for c in row if str(c).startswith("THIS WEEK, YOUR DECISIONS")), None)
        if heading is not None:
            named = re.search(r"Week\s+(\d+)\s*$", heading.strip())
            if week is not None and (named is None or int(named.group(1)) != week):
                return None
            found = []
            for later in rows[i + 1 :]:
                text = " ".join(str(c).strip() for c in later if str(c).strip())
                if not text:
                    if found:
                        break
                    continue
                found.append(text)
                if len(found) == 5:
                    break
            return found or None
    return None


def _decisions_block(lines: list[str] | None) -> list[str]:
    if not lines:
        return ["", "*The Contests tab's decisions block was not read (no sheet in this run).*"]
    return ["", "**This week, your decisions** (the Contests tab):", "", *[f"- {line}" for line in lines]]


def render(
    results: list[StageResult],
    season: int,
    week: int,
    *,
    close_text: str | None,
    decisions: list[str] | None,
    previous: tuple[Path, dict] | None,
    wall_seconds: float,
) -> str:
    lines = [
        f"# Week {week} close: {season}",
        "",
        f"Generated {date.today().isoformat()}; {len(results)} studies in {wall_seconds / 60:.0f} min "
        "(the stages ran side by side). Nothing was written to a sheet by the studies. Compared against "
        + (f"`{previous[0].name}`." if previous else "no earlier close report (this is the first)."),
        "",
        "## The close",
        "",
    ]
    if close_text:
        lines += ["```", *close_text.strip().splitlines()[-120:], "```"]
    else:
        lines += ["*`dfs week close` was not run in this session; the studies were run on their own.*"]
    lines += _decisions_block(decisions)
    lines += ["", "## The studies", "", "| Study | Status | Time | Verdict |", "|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r.title} | {r.status} | {r.seconds / 60:.1f} min | {r.verdict} |")
    for i, r in enumerate(results, start=1):
        lines += ["", f"### {i}. {r.title}", ""]
        if r.ship_bar:
            lines += [f"**Ship bar:** {r.ship_bar}.", ""]
        lines += [*r.headline, ""]
        if r.changed:
            lines += (
                ["**Changed since last week:** " + r.changed[0]]
                if len(r.changed) == 1
                else ["**Changed since last week:**", *[f"- {c}" for c in r.changed]]
            )
        elif r.status != "ok":
            lines.append(f"**Changed since last week:** not compared ({r.status}).")
    metrics = {r.key: r.metrics for r in results if r.status == "ok"}
    lines += ["", f"<!-- {METRICS_TAG} {json.dumps(metrics, default=float)} -->", ""]
    return "\n".join(lines)


def summary_lines(
    results: list[StageResult],
    season: int,
    week: int,
    path: Path,
    wall_seconds: float,
    decisions: list[str] | None = None,
) -> list[str]:
    """The (at most) 15 lines Sam pastes to planning: one per study, then the decisions block, the report."""
    notes = [f"decision: {d}"[:200] for d in (decisions or [])[:5]]
    out = [f"Week {week} close research ({season}): {len(results)} studies, {wall_seconds / 60:.0f} min"]
    room = SUMMARY_LINES - 2 - len(notes)  # the header and the report line are always there
    if len(results) > room:
        room -= 1  # one line says how many more are in the report
    shown = results[: max(room, 0)]
    for r in shown:
        out.append(f"{r.key:<34} {r.status:<7} {r.verdict}"[:200])
    if len(results) > len(shown):
        out.append(f"... and {len(results) - len(shown)} more in the report")
    out += notes
    out.append(f"report: {path}")
    return out[:SUMMARY_LINES]


def run(
    season: int,
    week: int,
    *,
    close_text: str | None = None,
    decisions: list[str] | None = None,
    stages: tuple[str, ...] | None = None,
    monthly: bool = False,
    deadline_minutes: float = DEADLINE_MINUTES,
    directory: Path | None = None,
    log: Callable[[str], None] = print,
) -> tuple[Path, list[StageResult], float]:
    """Run the stages, write the close report. Returns (the report's path, the results, wall seconds).
    `stages` names them outright; else the weekly set, then the monthly set (`stages_for`) under what is
    left of the same deadline."""
    start = time.monotonic()
    if close_text is None and close_text_path(season, week).exists():
        close_text = close_text_path(season, week).read_text()
    if stages is not None:
        groups = [tuple(stages)]
    else:
        weekly, month = stages_for(season, week, monthly=monthly)
        groups = [weekly] + ([month] if month else [])
        log(
            "  the weekly set"
            + (" and the monthly set" if month else " (the monthly set runs on the first close of a month)")
        )
    results: list[StageResult] = []
    for group in groups:
        left = deadline_minutes - (time.monotonic() - start) / 60
        results += run_stages(season, week, group, deadline_minutes=max(left, 0.1), log=log)
    wall = time.monotonic() - start
    previous = previous_report(season, week, directory)
    fill_changes(results, previous)
    path = report_path(season, week, directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        render(
            results,
            season,
            week,
            close_text=close_text,
            decisions=decisions,
            previous=previous,
            wall_seconds=wall,
        )
    )
    return path, results, wall


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - the child entry point
    parser = argparse.ArgumentParser(prog="dfs.close_research")
    sub = parser.add_subparsers(dest="command", required=True)
    stage = sub.add_parser("stage")
    stage.add_argument("name", choices=ALL_STAGES)
    stage.add_argument("--season", type=int, required=True)
    stage.add_argument("--week", type=int, required=True)
    stage.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    from dfs import slate

    with slate.active(os.environ.get(slate.ENV_VAR)):  # the parent's slate (`slate.active` sets the variable)
        return run_stage(args.name, args.season, args.week, args.out)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
