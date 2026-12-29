"""Numbered steps with their times, for a command that runs for minutes (`dfs week close`): what is running
now, how long each step took, and the slowest first at the end."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager


def clock(seconds: float) -> str:
    """ "8 s", "2 min 05 s"."""
    whole = int(round(seconds))
    return f"{whole} s" if whole < 60 else f"{whole // 60} min {whole % 60:02d} s"


class StepTimer:
    """`with steps("Contests"):` prints `[4/9] Contests...`, then `[4/9] Contests: 2 min 05 s`."""

    def __init__(self, total: int, say: Callable[[str], None], now: Callable[[], float] = time.monotonic):
        self.total, self._say, self._now = total, say, now
        self.done: list[tuple[str, float]] = []
        self._count = 0

    @contextmanager
    def __call__(self, name: str) -> Iterator[None]:
        self._count += 1
        head = f"[{self._count}/{self.total}] {name}"
        self._say(f"\n{head}...")
        started = self._now()
        yield  # a step that stops the command says why itself: no time line for it
        seconds = self._now() - started
        self.done.append((name, seconds))
        self._say(f"{head}: {clock(seconds)}")

    def summary(self) -> list[str]:
        """The whole run's time and every step's, slowest first."""
        total = sum(s for _, s in self.done)
        width = max((len(clock(s)) for _, s in self.done), default=0)
        slowest = sorted(self.done, key=lambda d: d[1], reverse=True)
        return [f"Done in {clock(total)}. Slowest first:"] + [
            f"  {clock(s):>{width}}  {name}" for name, s in slowest
        ]
