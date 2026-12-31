"""The kept copy of a finished season's play-by-play (`sources.nflverse_pbp._prior_pbp`)."""

from __future__ import annotations

import io

import httpx
import pandas as pd
import pytest

from dfs.sources import nflverse_pbp as pbp


def season_frame(weeks: int = 18, games: int = 272, playoffs: int = 13) -> pd.DataFrame:
    """One play per game: `games` spread over `weeks`, 32 home teams, then the playoffs."""
    reg = [
        {"season_type": "REG", "week": i % weeks + 1, "game_id": f"r{i}", "home_team": f"T{i % 32}"}
        for i in range(games)
    ]
    post = [
        {"season_type": "POST", "week": 19, "game_id": f"p{i}", "home_team": f"T{i}"} for i in range(playoffs)
    ]
    return pd.DataFrame(reg + post)


def as_bytes(frame: pd.DataFrame) -> bytes:
    buffer = io.BytesIO()
    frame.to_parquet(buffer)
    return buffer.getvalue()


@pytest.fixture
def net(monkeypatch):
    """What the fake nflverse serves; `calls` counts the downloads."""

    class Net:
        content: bytes | Exception = as_bytes(season_frame())
        calls = 0

    def download(season):
        Net.calls += 1
        if isinstance(Net.content, Exception):
            raise Net.content
        return Net.content

    monkeypatch.setattr(pbp, "_download_pbp", download)
    return Net


def test_a_whole_season_is_downloaded_once(net):
    first = pbp._prior_pbp(2025)
    net.content = pbp.NflversePbpFetchError("cut off")  # the next sync's download would fail
    pd.testing.assert_frame_equal(pbp._prior_pbp(2025), first)
    assert net.calls == 1
    assert [p.name for p in pbp.CACHE_DIR.iterdir()] == ["play_by_play_2025.parquet"]  # no .part left


@pytest.mark.parametrize(
    "short",
    [
        season_frame(games=250),  # games missing
        season_frame(weeks=14),  # still being played
        season_frame(playoffs=0),  # the regular season is over, the playoffs are not
        season_frame().drop(columns="game_id"),  # not the file it should be
    ],
)
def test_a_short_season_is_used_but_never_kept(net, short):
    net.content = as_bytes(short)
    assert len(pbp._prior_pbp(2025)) == len(short)
    assert not pbp.prior_path(2025).exists()
    pbp._prior_pbp(2025)
    assert net.calls == 2


def test_a_cut_off_download_is_an_error_and_is_never_kept(net):
    net.content = as_bytes(season_frame())[:-200]
    with pytest.raises(pbp.NflversePbpFetchError):
        pbp._prior_pbp(2025)
    assert not pbp.prior_path(2025).exists()


@pytest.mark.parametrize("bad", [b"", b"PAR1 half a file", as_bytes(season_frame(weeks=9, games=140))])
def test_a_bad_kept_copy_is_replaced(net, bad):
    pbp.prior_path(2025).parent.mkdir(parents=True, exist_ok=True)
    pbp.prior_path(2025).write_bytes(bad)
    assert pbp.complete_season(pbp._prior_pbp(2025))
    assert pbp.prior_path(2025).read_bytes() == net.content


def test_a_copy_that_cannot_be_saved_does_not_fail_the_sync(net, monkeypatch):
    monkeypatch.setattr(pbp.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    assert pbp.complete_season(pbp._prior_pbp(2025))
    assert list(pbp.CACHE_DIR.iterdir()) == []


def test_this_season_is_always_downloaded_and_last_season_is_kept(net, monkeypatch):
    seen = {}
    monkeypatch.setattr(pbp, "build_team_metrics", lambda cur, prior: seen.update(prior=prior) or cur)
    ctx = type("Ctx", (), {"season": 2026})()
    pbp.NflversePbpSource().fetch(ctx)
    pbp.NflversePbpSource().fetch(ctx)
    assert net.calls == 3  # 2026 twice, 2025 once
    assert seen["prior"] is not None and not pbp.prior_path(2026).exists()


def test_a_download_failure_is_the_sources_own_error(monkeypatch):
    def get(*a, **k):
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(pbp.http_cache, "get", get)
    with pytest.raises(pbp.NflversePbpFetchError):
        pbp._download_pbp(2025)
