"""One downloader for the nflverse / ffverse release files, built for GitHub's bad days.

A sync used to download the season's play-by-play four times, snap counts three times and the weekly stats
four times, each with a plain `httpx.get`. Now and then GitHub's file host serves ONE connection at about
20 KB/s while the next connection gets the same file in under a second; httpx's timeout is per read, so a
crawling download never times out. From Dec 9 to 30 2026 that cost most full syncs 40 to 1,150 seconds.

`get(url)` fixes both:

- **Never the same bytes twice.** The body and its ETag are kept in `data/http_cache/`. Every call still asks
  the server (`If-None-Match`): a 304 means the kept copy IS the current file, so nothing here can be stale.
  A server that cannot be reached is an error, exactly as before: a kept copy is never used unconfirmed.
- **A crawling or cut-off connection is dropped, not waited for.** Under `MIN_BYTES_PER_SECOND` over a
  `STALL_SECONDS` window, the download reconnects and resumes where it stopped (`Range` + `If-Range`, so a
  file that changed in between starts again from zero). After `RECONNECTS` tries the last connection is left
  to finish at whatever speed it has: slow is still better than failed.

Raises `httpx.HTTPError` like `httpx.get(...).raise_for_status()`, so each caller keeps its own error type and
its own fail-soft rule.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

import httpx

from dfs import paths
from dfs.log import get_logger

log = get_logger("http_cache")

CACHE_SUBDIR = "http_cache"
STALL_SECONDS = 3.0
MIN_BYTES_PER_SECOND = 200_000
RECONNECTS = 5
CONNECT_SECONDS = 5.0

_clock = time.monotonic  # replaced in tests


class _TooSlow(Exception):
    """This connection is crawling: drop it and resume on a new one."""


def cache_dir() -> Path:
    return paths.DATA_DIR / CACHE_SUBDIR


def _files(url: str) -> tuple[Path, Path]:
    key = hashlib.sha256(url.encode()).hexdigest()[:16]
    name = f"{key}-{url.rsplit('/', 1)[-1]}"
    return cache_dir() / name, cache_dir() / f"{name}.json"


def _kept(url: str) -> tuple[str, bytes] | None:
    """(etag, body) of the kept copy; None when there is none or it is not whole."""
    body_path, meta_path = _files(url)
    try:
        meta = json.loads(meta_path.read_text())
        body = body_path.read_bytes()
        if hashlib.sha256(body).hexdigest() == meta["sha256"]:
            return str(meta["etag"]), body
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _replace(path: Path, content: bytes) -> None:
    part = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.part")
    try:
        part.write_bytes(content)
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


def _keep(url: str, etag: str, body: bytes) -> None:
    """Keep the file (body first; the sidecar's hash makes a half-finished pair a miss). Never fails a
    download."""
    body_path, meta_path = _files(url)
    try:
        body_path.parent.mkdir(parents=True, exist_ok=True)
        _replace(body_path, body)
        meta = {"url": url, "etag": etag, "sha256": hashlib.sha256(body).hexdigest()}
        _replace(meta_path, json.dumps(meta).encode())
    except OSError as e:
        log.warning("could not keep %s: %s", url.rsplit("/", 1)[-1], e)


def _read(resp: httpx.Response, into: bytearray, *, may_drop: bool) -> None:
    """Append the response's body to `into`; `_TooSlow` when a whole window came in under the floor."""
    window_start, window_bytes = _clock(), 0
    for chunk in resp.iter_bytes():  # as it arrives: a chunk size would hide a trickle until it filled one
        into += chunk
        window_bytes += len(chunk)
        elapsed = _clock() - window_start
        if elapsed >= STALL_SECONDS:
            if may_drop and window_bytes / elapsed < MIN_BYTES_PER_SECOND:
                raise _TooSlow
            window_start, window_bytes = _clock(), 0


def get(url: str, *, timeout: float = 90) -> bytes:
    """The file at `url`, as the server has it now."""
    kept = _kept(url)
    body = bytearray()
    etag = ""
    for attempt in range(RECONNECTS + 1):
        last = attempt == RECONNECTS
        # `identity`: a byte offset only means something in the file's own bytes, not a compressed stream's.
        headers = {"Accept-Encoding": "identity"}
        if body and etag:
            headers |= {"Range": f"bytes={len(body)}-", "If-Range": etag}
        else:
            body.clear()
            if kept:
                headers["If-None-Match"] = kept[0]
        # Until the last try, a connection that will not open, or sends nothing at all, is dropped too.
        limit = (
            httpx.Timeout(timeout)
            if last
            else httpx.Timeout(timeout, connect=CONNECT_SECONDS, read=min(timeout, STALL_SECONDS * 3))
        )
        try:
            with httpx.stream("GET", url, headers=headers, timeout=limit, follow_redirects=True) as resp:
                if resp.status_code == httpx.codes.NOT_MODIFIED and kept:
                    return kept[1]
                resp.raise_for_status()
                if resp.status_code != httpx.codes.PARTIAL_CONTENT:
                    body.clear()  # the whole file: a first try, or it changed since the dropped connection
                    etag = resp.headers.get("etag", "")
                _read(resp, body, may_drop=not last)
        except (_TooSlow, httpx.TimeoutException, httpx.ReadError, httpx.RemoteProtocolError):
            if last:
                raise
            log.info(
                "%s: slow or broken connection dropped at %.1f MB, reconnecting",
                url.rsplit("/", 1)[-1],
                len(body) / 1e6,
            )
            continue
        total = resp.headers.get("content-range", "").rpartition("/")[2]
        if total.isdigit() and int(total) != len(body):
            raise httpx.RemoteProtocolError(f"resumed download is {len(body)} bytes, expected {total}")
        content = bytes(body)
        # A weak ETag cannot promise byte-equal content, so it is no key for a kept copy.
        if etag and not etag.startswith("W/"):
            _keep(url, etag, content)
        return content
    raise AssertionError("unreachable: the last try returns or raises")
