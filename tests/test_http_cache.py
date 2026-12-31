"""`http_cache.get`: the kept copy is used only when the server confirms it, and a crawling or cut-off
connection is dropped and resumed."""

import contextlib
import types

import httpx
import pytest

from dfs import http_cache

URL = "https://files.example/pbp_2026.parquet"
BODY = bytes(range(256)) * 4096  # 1 MB


class Server:
    """A file host. `plans` is what each connection does: a number of bytes, then `then` (an exception to
    raise, or "crawl": the clock jumps while the bytes trickle in); None serves normally."""

    def __init__(self, monkeypatch):
        self.body, self.etag, self.plans, self.seen, self.now = BODY, '"v1"', [], [], 0.0
        self.limits = []
        monkeypatch.setattr(httpx, "stream", self.stream)
        monkeypatch.setattr(http_cache, "_clock", lambda: self.now)

    @contextlib.contextmanager
    def stream(self, method, url, *, headers, timeout, follow_redirects):
        self.seen.append(headers)
        self.limits.append(timeout)
        plan = self.plans.pop(0) if self.plans else None
        if isinstance(plan, Exception):  # it never opened
            raise plan
        if isinstance(plan, httpx.Response):
            yield self._bind(plan, plan.content, None)
            return
        if headers.get("If-None-Match") == self.etag:
            yield self._bind(httpx.Response(304), b"", None)
            return
        start, status, extra = 0, 200, {}
        if "Range" in headers and headers["If-Range"] == self.etag:
            start = int(headers["Range"].removeprefix("bytes=").removesuffix("-"))
            status = 206
            extra = {"content-range": f"bytes {start}-{len(self.body) - 1}/{len(self.body)}"}
        head = {"etag": self.etag} | extra if self.etag else extra
        yield self._bind(httpx.Response(status, headers=head), self.body[start:], plan)

    def _bind(self, resp, body, plan):
        resp.request = httpx.Request("GET", URL)

        def chunks():
            if plan is None:
                yield from (body[i : i + 65536] for i in range(0, len(body), 65536))
                return
            sent, then = plan
            yield body[:sent]
            if then != "crawl":
                raise then
            for i in range(sent, len(body), 1000):
                self.now += 1.0
                yield body[i : i + 1000]

        return types.SimpleNamespace(
            status_code=resp.status_code,
            headers=resp.headers,
            iter_bytes=chunks,
            raise_for_status=resp.raise_for_status,
        )


@pytest.fixture
def server(monkeypatch, tmp_path):
    monkeypatch.setattr(http_cache.paths, "DATA_DIR", tmp_path)
    return Server(monkeypatch)


def test_an_unchanged_file_is_asked_about_but_not_downloaded_again(server):
    assert http_cache.get(URL) == BODY
    server.body = b"never read"
    assert http_cache.get(URL) == BODY
    assert [h.get("If-None-Match") for h in server.seen] == [None, '"v1"']


def test_a_changed_file_is_downloaded(server):
    http_cache.get(URL)
    server.body, server.etag = b"new", '"v2"'
    assert http_cache.get(URL) == b"new"
    assert http_cache.get(URL) == b"new"
    assert server.seen[-1]["If-None-Match"] == '"v2"'


def test_a_crawling_connection_is_dropped_and_resumed(server):
    server.plans = [(300_000, "crawl"), None]
    assert http_cache.get(URL) == BODY
    assert len(server.seen) == 2 and server.now < 10
    assert int(server.seen[1]["Range"].strip("bytes=-")) >= 300_000


@pytest.mark.parametrize("error", [httpx.ReadTimeout("t"), httpx.RemoteProtocolError("cut off")])
def test_a_broken_connection_is_resumed(server, error):
    server.plans = [(1000, error), (2000, error), None]
    assert http_cache.get(URL) == BODY
    assert [h.get("Range") for h in server.seen] == [None, "bytes=1000-", "bytes=3000-"]


def test_a_file_that_changes_mid_download_starts_again(server):
    server.plans = [(1000, httpx.ReadTimeout("t"))]
    original = server.stream

    def change_then_stream(*a, **k):
        if server.seen:
            server.body, server.etag = b"replaced", '"v2"'
        return original(*a, **k)

    httpx.stream = change_then_stream  # the fixture's monkeypatch restores it
    assert http_cache.get(URL) == b"replaced"


def test_the_last_connection_may_crawl_to_the_end(server):
    server.plans = [(0, "crawl")] * (http_cache.RECONNECTS + 1)
    assert http_cache.get(URL) == BODY
    assert len(server.seen) == http_cache.RECONNECTS + 1


def test_without_an_etag_nothing_is_kept_and_a_drop_starts_over(server):
    server.etag = ""
    server.plans = [(1000, httpx.ReadTimeout("t")), None]
    assert http_cache.get(URL) == BODY
    assert "Range" not in server.seen[1]
    assert not http_cache.cache_dir().exists()


def test_a_damaged_kept_copy_is_not_used(server):
    http_cache.get(URL)
    http_cache._files(URL)[0].write_bytes(BODY[:-1])
    assert http_cache.get(URL) == BODY
    assert "If-None-Match" not in server.seen[-1]


@pytest.mark.parametrize("status", [404, 500])
def test_an_error_is_raised_even_with_a_kept_copy(server, status):
    http_cache.get(URL)
    server.plans = [httpx.Response(status)]
    with pytest.raises(httpx.HTTPStatusError):
        http_cache.get(URL)


def test_a_connection_that_will_not_open_is_tried_again_soon(server):
    server.plans = [httpx.ConnectTimeout("t"), None]
    assert http_cache.get(URL) == BODY
    assert server.limits[0].connect == http_cache.CONNECT_SECONDS


def test_no_network_is_an_error_at_once(server):
    server.plans = [httpx.ConnectError("offline")]
    with pytest.raises(httpx.ConnectError):
        http_cache.get(URL)
    assert len(server.seen) == 1


def test_a_dead_host_is_an_error(server):
    server.plans = [(0, httpx.ReadTimeout("t"))] * (http_cache.RECONNECTS + 1)
    with pytest.raises(httpx.ReadTimeout):
        http_cache.get(URL)
