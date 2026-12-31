import threading
import time

import pandas as pd
import pytest

from dfs.config import Config
from dfs.sources.base import Source, SyncContext
from dfs.sync import run_sync


class FakeGoodSource(Source):
    name = "good"

    def fetch(self, ctx: SyncContext) -> pd.DataFrame:
        return pd.DataFrame({"a": [1, 2, 3]})


class FakeFailingSource(Source):
    name = "bad"

    def fetch(self, ctx: SyncContext) -> pd.DataFrame:
        raise RuntimeError("upstream is down")


@pytest.fixture
def cfg():
    return Config.model_validate(
        {
            "google_sheets": {
                "sheet_id": "fake",
                "credentials_file": "creds.json",
                "tab_mappings": {"good": "Good", "bad": "Bad"},
            }
        }
    )


def test_run_sync_no_upload_records_success_and_failure(monkeypatch, cfg, tmp_path):
    import dfs.store as store

    monkeypatch.setattr(store, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(store, "CURRENT_DIR", tmp_path / "current")
    monkeypatch.setattr(store, "MANIFEST_FILE", tmp_path / "manifest.json")
    (tmp_path / "current").mkdir()

    monkeypatch.setattr(
        "dfs.sync.get_source",
        lambda name: {"good": FakeGoodSource(), "bad": FakeFailingSource()}[name],
    )

    results = run_sync(cfg, ["good", "bad"], SyncContext(week=1, season=2026), upload=False)

    by_name = {r.source: r for r in results}
    assert by_name["good"].ok is True
    assert by_name["good"].rows == 3
    assert by_name["bad"].ok is False
    assert "upstream is down" in by_name["bad"].error


def test_run_sync_missing_tab_mapping_fails_that_source(monkeypatch, tmp_path):
    import dfs.store as store

    monkeypatch.setattr(store, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(store, "CURRENT_DIR", tmp_path / "current")
    monkeypatch.setattr(store, "MANIFEST_FILE", tmp_path / "manifest.json")
    (tmp_path / "current").mkdir()

    cfg = Config.model_validate(
        {
            "google_sheets": {
                "sheet_id": "fake",
                "credentials_file": "creds.json",
                "tab_mappings": {},  # no mapping for "good"
            }
        }
    )
    monkeypatch.setattr("dfs.sync.get_source", lambda name: FakeGoodSource())
    monkeypatch.setattr("dfs.sync.SheetsClient", lambda cfg: None)

    results = run_sync(cfg, ["good"], SyncContext(week=1, season=2026), upload=True)
    assert results[0].ok is False
    assert "No tab mapped" in results[0].error


def test_run_sync_unknown_source_name(cfg):
    results = run_sync(cfg, ["totally_unknown"], SyncContext(week=1, season=2026), upload=False)
    assert results[0].ok is False
    assert "Unknown source" in results[0].error


class FakeTabClient:
    """Tracks each tab's current content -- just enough of SheetsClient's
    surface for run_sync's upload path (write_tab only; every source here
    uses the base class's no-op pre_upload/post_upload)."""

    def __init__(self, initial: dict[str, list]):
        self.tabs = dict(initial)

    def write_tab(
        self, tab_name: str, rows: list, *, create_if_missing: bool = True, clear_first: bool = True
    ):
        self.tabs[tab_name] = rows
        return len(rows)


def test_partial_sync_after_clear_synced_tabs_leaves_failed_source_tab_empty(monkeypatch, cfg, tmp_path):
    # Fix 2.14: `dfs week new` clears every synced tab up front,
    # unconditionally, before the first sync -- so a source that fails
    # during that sync leaves an empty tab, never the template's own
    # stale (real-looking, but wrong) leftover data.
    import dfs.store as store
    from dfs.weekly_reset import clear_synced_tabs

    monkeypatch.setattr(store, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(store, "CURRENT_DIR", tmp_path / "current")
    monkeypatch.setattr(store, "MANIFEST_FILE", tmp_path / "manifest.json")
    (tmp_path / "current").mkdir()

    # Pre-seeded with "stale template" content -- what a template rebuilt
    # from a past live sheet could actually carry (CONTRIBUTING.md).
    client = FakeTabClient({"Good": [["stale", "good", "data"]], "Bad": [["stale", "bad", "data"]]})

    clear_synced_tabs(client, cfg.google_sheets.tab_mappings, ["good", "bad"])
    assert client.tabs["Good"] == []
    assert client.tabs["Bad"] == []

    monkeypatch.setattr(
        "dfs.sync.get_source",
        lambda name: {"good": FakeGoodSource(), "bad": FakeFailingSource()}[name],
    )
    monkeypatch.setattr("dfs.sync.SheetsClient", lambda _cfg: client)

    results = run_sync(cfg, ["good", "bad"], SyncContext(week=1, season=2026), upload=True)

    by_name = {r.source: r for r in results}
    assert by_name["good"].ok is True
    assert by_name["bad"].ok is False

    # The successful source got fresh real data; the failed one's tab is
    # still exactly as clear_synced_tabs left it -- never repopulated
    # with anything, stale or otherwise.
    assert client.tabs["Good"] != []
    assert client.tabs["Bad"] == []


class FakeNoTabSource(FakeGoodSource):
    name = "notab"
    uploads_to_sheet = False


class _RecordingClient:
    def __init__(self):
        self.written: list[str] = []

    def write_tab(self, tab, rows):
        self.written.append(tab)


def _patch_store(monkeypatch, tmp_path):
    import dfs.store as store

    monkeypatch.setattr(store, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(store, "CURRENT_DIR", tmp_path / "current")
    monkeypatch.setattr(store, "MANIFEST_FILE", tmp_path / "manifest.json")
    (tmp_path / "current").mkdir()


def test_run_sync_source_without_a_tab_skips_upload_and_succeeds(monkeypatch, tmp_path):
    """A source that declares `uploads_to_sheet = False` (`usage`): no tab mapping is needed
    and nothing is written, but the sync still records success."""
    _patch_store(monkeypatch, tmp_path)
    cfg = Config.model_validate(
        {"google_sheets": {"sheet_id": "fake", "credentials_file": "creds.json", "tab_mappings": {}}}
    )
    client = _RecordingClient()
    monkeypatch.setattr("dfs.sync.get_source", lambda name: FakeNoTabSource())
    monkeypatch.setattr("dfs.sync.SheetsClient", lambda cfg: client)

    results = run_sync(cfg, ["notab"], SyncContext(week=1, season=2026), upload=True)
    assert results[0].ok is True
    assert results[0].rows == 3
    assert client.written == []


def test_run_sync_normal_source_still_uploads_to_its_tab(monkeypatch, cfg, tmp_path):
    _patch_store(monkeypatch, tmp_path)
    client = _RecordingClient()
    monkeypatch.setattr("dfs.sync.get_source", lambda name: FakeGoodSource())
    monkeypatch.setattr("dfs.sync.SheetsClient", lambda cfg: client)

    results = run_sync(cfg, ["good"], SyncContext(week=1, season=2026), upload=True)
    assert results[0].ok is True
    assert client.written == ["Good"]


def test_only_the_per_player_context_sources_declare_no_sheet_tab():
    # `pbp` now uploads its per-team table (hidden TeamMetricsRaw) for Slate Grid's TEAMS section;
    # `usage` is per-player and reaches the sheet through EdgeRaw alone.
    from dfs.sources import SOURCES

    assert SOURCES["pbp"].uploads_to_sheet is True
    assert SOURCES["usage"].uploads_to_sheet is False
    # Edge Finder's three context sources are per-player too: they feed `signals.py`, never a tab.
    no_tab = {"usage", "ffopportunity", "nflverse_injuries", "nflverse_depth"}
    # The shadow sources (ESPN, props) reach the sheet through EdgeRaw's `EspnPts` / `PropPts` columns alone.
    no_tab |= {"espn", "odds_props"}
    # The Player card's last five games per player reach the sheet through its hidden raw tab alone.
    no_tab |= {"player_log"}
    # The Week page's usage view (Plan O item 6) reads its two files; no tab.
    no_tab |= {"usage_weeks", "team_weeks"}
    assert all(not SOURCES[name].uploads_to_sheet for name in no_tab)
    assert all(s.uploads_to_sheet for name, s in SOURCES.items() if name not in no_tab)


class FakePendingSource(Source):
    name = "pending"

    def fetch(self, ctx: SyncContext) -> pd.DataFrame:
        from dfs.sources.base import SourcePending

        raise SourcePending("not published for Week 9 yet")


def _isolated_store(monkeypatch, tmp_path):
    import dfs.store as store

    monkeypatch.setattr(store, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(store, "CURRENT_DIR", tmp_path / "current")
    monkeypatch.setattr(store, "MANIFEST_FILE", tmp_path / "manifest.json")
    (tmp_path / "current").mkdir()
    return store


def test_a_source_that_is_not_published_yet_is_pending_not_failed(monkeypatch, cfg, tmp_path):
    store = _isolated_store(monkeypatch, tmp_path)
    monkeypatch.setattr(
        "dfs.sync.get_source",
        lambda name: {"good": FakeGoodSource(), "pending": FakePendingSource(), "bad": FakeFailingSource()}[
            name
        ],
    )

    results = run_sync(cfg, ["pending", "good", "bad"], SyncContext(week=9, season=2026), upload=False)

    by_name = {r.source: r for r in results}
    assert by_name["pending"].pending is True and by_name["pending"].ok is True
    assert "not published" in by_name["pending"].error
    assert by_name["good"].pending is False and by_name["bad"].pending is False
    assert by_name["bad"].ok is False  # a real error still fails
    manifest = store.read_manifest()
    assert manifest["pending"]["error"] is None and "not published" in manifest["pending"]["pending"]
    assert manifest["bad"]["error"] == "upstream is down" and "pending" not in manifest["bad"]
    assert "pending" not in manifest["good"]
    assert not (tmp_path / "current" / "pending.csv").exists()  # nothing saved


def _sync_cli(monkeypatch, tmp_path, results):
    """`dfs sync --only good --no-upload` with run_sync faked to return `results`."""
    from typer.testing import CliRunner

    from dfs import cli
    from dfs.sync import SourceResult

    cfg = Config.model_validate(
        {"google_sheets": {"sheet_id": "fake", "credentials_file": "creds.json", "tab_mappings": {}}}
    )
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: cfg)
    monkeypatch.setattr(
        cli, "run_sync", lambda *a, **k: [SourceResult(*r[:4], pending=r[4]) for r in results]
    )
    return CliRunner().invoke(
        cli.app, ["sync", "--only", "tffb_gps", "--no-upload", "--week", "9", "--season", "2026"]
    )


def test_sync_exits_zero_with_a_yellow_pending_line_when_a_source_is_pending(monkeypatch, tmp_path):
    result = _sync_cli(
        monkeypatch, tmp_path, [("tffb_gps", True, 0, "GPS not published for Week 9 yet", True)]
    )
    assert result.exit_code == 0, result.output
    assert "pending: GPS not published for Week 9 yet" in result.output
    assert "failed" not in result.output


def test_sync_still_exits_one_on_a_real_error_even_beside_a_pending_source(monkeypatch, tmp_path):
    result = _sync_cli(
        monkeypatch,
        tmp_path,
        [
            ("tffb_gps", True, 0, "GPS not published for Week 9 yet", True),
            ("tffb_gps", False, None, "login expired", False),
        ],
    )
    assert result.exit_code == 1
    assert "pending: GPS not published" in result.output and "failed: login expired" in result.output


class _Recorder(Source):
    uploads_to_sheet = False

    def __init__(self, name, lane, act):
        self.name, self.lane, self._act = name, lane, act

    def fetch(self, ctx):
        return self._act(self.name)


def _lane_sync(monkeypatch, cfg, sources):
    monkeypatch.setattr("dfs.sync.save", lambda name, df: None)
    monkeypatch.setattr("dfs.sync.record_success", lambda *a: None)
    monkeypatch.setattr("dfs.sync.record_failure", lambda *a: None)
    monkeypatch.setattr("dfs.sync.get_source", lambda name: sources[name])
    return run_sync(cfg, list(sources), SyncContext(week=1, season=2026), upload=False)


def test_a_source_with_a_lane_is_fetched_while_the_ones_before_it_run(monkeypatch, cfg):
    started = threading.Event()

    def act(name):
        if name == "slow":
            started.set()
        else:  # would time out if `slow` waited for its turn
            assert started.wait(5)
        return pd.DataFrame({"a": [1]})

    sources = {"first": _Recorder("first", None, act), "slow": _Recorder("slow", "site", act)}
    assert [(r.source, r.ok) for r in _lane_sync(monkeypatch, cfg, sources)] == [
        ("first", True),
        ("slow", True),
    ]


def test_one_lane_fetches_one_at_a_time_and_a_failure_is_its_sources_own(monkeypatch, cfg):
    busy, order = threading.Lock(), []

    def act(name):
        assert busy.acquire(blocking=False), "two fetches of one lane at once"
        order.append(name)
        time.sleep(0.02)
        busy.release()
        if name == "b":
            raise RuntimeError("page changed")
        return pd.DataFrame({"a": [1]})

    sources = {n: _Recorder(n, "site", act) for n in "abc"}
    results = _lane_sync(monkeypatch, cfg, sources)
    assert order == ["a", "b", "c"]
    assert [(r.source, r.ok, r.error) for r in results] == [
        ("a", True, None),
        ("b", False, "page changed"),
        ("c", True, None),
    ]


def test_only_sources_that_read_no_other_source_have_a_lane():
    from dfs.sources import SOURCES

    # `tffb_gps` checks its teams against this sync's DraftKings file, so it must wait its turn.
    assert {name: s.lane for name, s in SOURCES.items() if s.lane} == {
        "projections": "tffb",
        "fantasypros": "fantasypros",
        "sos_qb": "tffb",
        "sos_rb": "tffb",
        "sos_wr": "tffb",
        "sos_te": "tffb",
        "sos_dst": "tffb",
    }
