"""The week's playbook as a short checklist at the top of each day view (usability audit, PR B item 3; pure).

`docs/PLAYBOOK.md` is the story: what Sam does each day, where on the page he looks, what he decides, and
which button or command. This is its spine on the page: the day's steps, in order, each ticked from what the
tool already knows (the run log, the pool, the builds, the entries) and each a link to where he looks. A step
the tool cannot know (a download by hand, a decision) is never ticked: it stays a "look". It informs: nothing
here runs, blocks or orders anything, and Sam can do the steps in any order or skip them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from html import escape as e

from dfs.week_board import DONE, NEXT, TODO, Step

LOOK = "look"  # a step the tool cannot tick: he looks and decides
TITLES = {"build": "The build steps", "lock": "The game-day steps", "close": "The close steps"}


@dataclass
class Item:
    label: str
    where: str  # the section's id on the page, "" when it is a command or a button
    do: str  # what he looks at and decides, in a few words
    state: str  # DONE | TODO | LOOK
    note: str = ""  # what the tool knows ("14 players", "3 left to look at")


def _ran_today(runs: list, now: datetime, prefix: str) -> bool:
    today = now.astimezone().date()
    return any(r.ok and r.path.startswith(prefix) and r.time.astimezone().date() == today for r in runs)


def _step(steps: list[Step], name: str) -> Step | None:
    return next((s for s in steps if s.name == name), None)


def _from_step(label: str, where: str, do: str, steps: list[Step], name: str) -> Item:
    step = _step(steps, name)
    done = step is not None and step.state == DONE
    return Item(label, where, do, DONE if done else TODO, step.status if step is not None and done else "")


def checklist(
    view: str, *, runs: list, now: datetime, steps: list[Step], pool_total: int, likes_left: int, built: bool
) -> list[Item]:
    """The view's steps (`build`, `lock` or `close`), in the order the week goes."""
    if view == "build":
        items = [
            Item(
                "Sync",
                "",
                "refresh the numbers (the Run panel, or say sync)",
                DONE if _ran_today(runs, now, "dfs sync") else TODO,
            ),
            Item(
                "The data likes, not in your pool",
                "likes",
                "look at who the numbers like that you have not added; add or pass",
                DONE if not likes_left else LOOK,
                f"{likes_left} to look at" if likes_left else "all in your pool",
            ),
            Item(
                "Your pool",
                "pool",
                "the counts, gaps and who is Questionable or OUT in it",
                DONE if pool_total else TODO,
                f"{pool_total} players" if pool_total else "empty",
            ),
            _from_step(
                "Contest plan",
                "",
                "which contests, how many entries (say contest plan)",
                steps,
                "Contest plan",
            ),
            _from_step(
                "Builds", "", "build the cash and GPP lineups (say build me lineups)", steps, "Builds"
            ),
        ]
        if built:
            items.append(
                Item(
                    "Chalk you're not on",
                    "chalk",
                    "the popular players your cash lineup lacks: play or fade",
                    LOOK,
                )
            )
        return items
    if view == "lock":
        return [
            Item(
                "Final sync",
                "",
                "the last numbers before kickoff (say final sync)",
                DONE if _ran_today(runs, now, "dfs sync") else TODO,
            ),
            Item("What changed since your build", "lock", "who to swap, keep or look at later", LOOK),
            _from_step(
                "Late swap", "", "swap out inactives and the news (say late swap)", steps, "Late swap"
            ),
            _from_step(
                "Entries recorded", "", "after you enter (say record my entries)", steps, "Entries recorded"
            ),
        ]
    return [
        _from_step(
            "Close the week", "", "grade the week and learn from it (say close the week)", steps, "Close"
        ),
        Item(
            "Last week", "last-week", "what worked and what did not, in the closed week's own numbers", LOOK
        ),
        Item("Start the new week", "", "copy the Template, then say start week (asks you first)", LOOK),
    ]


def html(view: str, items: list[Item], title: str) -> str:
    """The strip: a numbered list in the page's own step style (`.steps`); the first step not done is next."""
    nxt = next((i for i in items if i.state == TODO), None)
    rows = []
    for n, item in enumerate(items, 1):
        state = DONE if item.state == DONE else NEXT if item is nxt else TODO
        label = f'<a href="#{e(item.where)}">{e(item.label)}</a>' if item.where else e(item.label)
        note = f" · {e(item.note)}" if item.note else ""
        rows.append(
            f'<li class="{state}"><span class="i"></span><span class="w">{n}. {label}'
            f"<small>{e(item.do)}{note}</small></span></li>"
        )
    return (
        f'<section class="card sec" id="playbook-{e(view)}"><div class="sec-h"><h2>{e(title)}</h2>'
        '<p class="sub">the steps, ticked from what the tool knows; any order is fine</p></div>'
        f'<ul class="steps">{"".join(rows)}</ul></section>'
    )
