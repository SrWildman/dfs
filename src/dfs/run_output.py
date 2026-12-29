"""What `dfs week new` and `dfs week close` printed, kept in a local file (fix batch, Dec 2026).

On Dec 29 `dfs week new` stopped halfway and nothing said why afterwards: the terminal's text was gone and
the run log keeps only ok or not. So these two commands (`KEPT`) also write everything they print to
`data/logs/<UTC time>-week-new.log` (a secondary slate's under its own folder), and an error that would end
the command with a traceback is written there whole.

Local only (`data/` is gitignored). Colour codes are dropped, and keys and tokens are blanked before anything
is written: the ones config.toml, the environment and the Google key file hold, even where a line break or a
table border falls inside one (`known_secrets`), and anything else that looks like one (`redact`). Never fails
the command: without the file it just runs as before.
"""

from __future__ import annotations

import json
import os
import re
import sys
import traceback
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO
from urllib.parse import quote

KEPT = ("dfs week new", "dfs week close")

_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))")
_SECRETS = (
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
        "[hidden]",
    ),
    (re.compile(r"\b(?:AIza|ya29\.|sk-|ghp_|github_pat_)[\w.\-]{8,}"), "[hidden]"),
    (re.compile(r"(?i)\b(bearer\s+)[\w.\-~+/]{8,}=*"), r"\1[hidden]"),
    (
        re.compile(
            r"(?i)([\"']?(?:api[_-]?key|private_key(?:_id)?|access_token|refresh_token|id_token|token|secret|password)"
            r"[\"']?\s*[=:]\s*[\"']?)[^\s\"'&,}]+"
        ),
        r"\1[hidden]",
    ),
)


# What a terminal puts inside a long word it had to break: spaces, line ends and table borders.
_BREAK = r"[\s│┃║|]*"
_BREAKS = re.compile(r"[\s│┃║|]")


def known_secrets() -> list[str]:
    """The key values this Mac holds, longest first, without the white space inside them. Never raises."""
    from dfs.config import load_base_config
    from dfs.paths import credentials_path

    found = [os.environ.get("ODDS_API_KEY")]
    try:
        cfg = load_base_config()
        found.append(cfg.odds_api.key)
        creds = json.loads(credentials_path(cfg.google_sheets.credentials_file).read_text())
        found += [creds.get("private_key"), creds.get("private_key_id")]
    except Exception:  # noqa: BLE001 - no config, no key file: nothing more to hide
        pass
    out = {_BREAKS.sub("", form) for v in found if v for form in (str(v), quote(str(v), safe=""))}
    return sorted((v for v in out if len(v) >= 6), key=len, reverse=True)


def _pattern(secret: str) -> re.Pattern[str]:
    return re.compile(_BREAK.join(re.escape(c) for c in secret))


def _held_from(text: str, secrets: Sequence[str]) -> int:
    """Where to stop writing `text`: the start of the line on which one of `secrets` may have begun without
    being finished yet, else its end."""
    at = [i for i, c in enumerate(text) if not _BREAKS.match(c)]
    packed = "".join(text[i] for i in at)
    held = len(text)
    for secret in secrets:
        for size in range(min(len(secret) - 1, len(packed)), 0, -1):
            if packed.endswith(secret[:size]):
                held = min(held, text.rfind("\n", 0, at[-size]) + 1)
                break
    return held


def redact(text: str, secrets: Sequence[str] = ()) -> str:
    for secret in secrets:  # first: the patterns below would blank the first half of a broken one
        text = _pattern(secret).sub("[hidden]", text)
    for pattern, blank in _SECRETS:
        text = pattern.sub(blank, text)
    return text


def folder() -> Path:
    from dfs import slate

    return slate.root() / "logs"


class _Tee:
    """A terminal stream whose text also goes to the log, a whole line at a time; a line on which a key may
    have begun waits for the next one, so a key is never written in halves."""

    def __init__(self, stream: TextIO, log: TextIO, secrets: Sequence[str] = ()):
        self._stream, self._log, self._secrets, self._line = stream, log, secrets, ""

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)

    def write(self, text: str) -> int:
        n = self._stream.write(text)
        self._line += text
        if "\n" in text:
            done, newline, rest = self._line.rpartition("\n")
            lines = _ANSI.sub("", done + newline)
            held = _held_from(lines, self._secrets)
            self._keep(lines[:held])
            self._line = lines[held:] + rest
        return n

    def writelines(self, lines) -> None:  # noqa: ANN001
        for line in lines:
            self.write(line)

    def _keep(self, text: str) -> None:
        if text:
            try:
                self._log.write(redact(_ANSI.sub("", text), self._secrets))
                self._log.flush()
            except (OSError, ValueError):
                pass

    def finish(self) -> None:
        self._keep(self._line)
        self._line = ""


@contextmanager
def kept(command: str | None, now: datetime | None = None) -> Iterator[Path | None]:
    """Keep what the block prints when `command` is one of `KEPT`; yields the file, or None."""
    from dfs import run_lock

    path = run_lock.normalize(command or "")
    if path not in KEPT:
        yield None
        return
    at = (now or datetime.now(UTC)).astimezone(UTC)
    try:
        folder().mkdir(parents=True, exist_ok=True)
        target = folder() / f"{at:%Y%m%dT%H%M%SZ}-{'-'.join(path.split()[1:])}.log"
        log = target.open("a", encoding="utf-8")
    except OSError:
        yield None
        return
    out, err = sys.stdout, sys.stderr
    secrets = known_secrets()
    tees = (_Tee(out, log, secrets), _Tee(err, log, secrets))
    with log:
        log.write(f"{command}  (started {at:%Y-%m-%d %H:%M:%S} UTC)\n\n")
        sys.stdout, sys.stderr = tees  # type: ignore[assignment]
        try:
            yield target
        except SystemExit as e:
            _finish(tees, log, f"exit code {e.code or 0}")
            raise
        except BaseException as e:
            code = getattr(e, "exit_code", None)
            if code is None:  # not a clean stop: the traceback, which the terminal shows only once
                _finish(tees, log, redact(traceback.format_exc(), secrets))
            else:
                _finish(tees, log, f"exit code {code}")
            raise
        else:
            _finish(tees, log, "exit code 0")
        finally:
            sys.stdout, sys.stderr = out, err


def _finish(tees: tuple[_Tee, _Tee], log: TextIO, last: str) -> None:
    for tee in tees:
        tee.finish()
    try:
        log.write(f"\n{last}\n(ended {datetime.now(UTC):%H:%M:%S} UTC)\n")
    except OSError:
        pass
