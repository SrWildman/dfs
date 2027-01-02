import pandas as pd
import pytest

from dfs.derived import EDGE_COLUMNS
from dfs.player_join import JoinResult
from dfs.sources.edge import (
    _FILTER_RANGE,
    POOL_COLUMN,
    POOL_HEADER,
    POOL_TYPE_OPTIONS,
    EdgeSource,
    _canonical_id,
    _report_source_joins,
)


class SpySheetsClient:
    """Records calls instead of touching a real sheet -- same convention as
    test_sheet_links.py's SpySheetsClient, scoped to exactly what
    EdgeSource.pre_upload/upload use."""

    def __init__(
        self,
        *,
        exists: bool = True,
        id_column: list[str] | None = None,
        pool_column: list[str] | None = None,
        header: list[str] | None = None,
    ):
        self._exists = exists
        self._id_column = id_column or []
        self._pool_column = pool_column or []
        # Minimal default: Pool at A, Id at B -- matches every existing
        # test's implicit assumption. Override to prove `pre_upload` finds
        # Id by reading THIS header, not by trusting EDGE_COLUMNS' target
        # position (see test_pre_upload_finds_id_at_its_current_sheet_
        # position_not_the_target_one below).
        self._header = header or ["Pool", "Id"]
        self.writes: list[list[list]] = []
        self.dropdown_calls: list[tuple[str, str, list[str]]] = []
        self.basic_filter_calls: list[tuple[str, str]] = []
        self.call_order: list[str] = []

    def tab_exists(self, tab_name: str) -> bool:
        return self._exists

    def _column_values(self, a1_range: str) -> list[list]:
        # Column letters can be more than one character (e.g. "AA") once
        # EDGE_COLUMNS grows past 26 entries -- take the leading letters of
        # the range's first cell only, not just its first character (that
        # misreads "AA" as "A") and not every letter in the whole range
        # string (that picks up the "AA" a second time from the far end).
        first_cell = a1_range.split(":")[0]
        col = "".join(ch for ch in first_cell if ch.isalpha())
        # Pool lives at column A; any other column letter is treated as
        # wherever the test says Id currently sits.
        values = self._pool_column if col == POOL_COLUMN else self._id_column
        return [[v] if v else [] for v in values]

    def read_range(self, tab_name: str, a1_range: str):
        if a1_range == "A1:1":
            return [self._header]
        return self._column_values(a1_range)

    def read_range_unformatted(self, tab_name: str, a1_range: str):
        # Production code only ever calls this for the Id column -- real
        # Sheets would return raw JSON numbers/strings here, not
        # formatted display text; tests that need to exercise a mangled
        # formatted-vs-unformatted mismatch pass id_column values that
        # already look like what UNFORMATTED_VALUE would actually return
        # (an int/float), same as `read_range` would for any other column.
        return self._column_values(a1_range)

    def write_tab(self, tab_name: str, rows: list[list]) -> int:
        assert rows == [] and not self._exists  # only ever to create a missing tab
        self._exists, self._header = True, [""]
        self.call_order.append("create")
        return 0

    def replace_tab(self, tab_name: str, rows: list[list]) -> int:
        self.writes.append(rows)
        self.call_order.append("write")
        return len(rows)

    def set_dropdown_validation(self, tab_name: str, a1_range: str, options: list[str]) -> None:
        self.dropdown_calls.append((tab_name, a1_range, options))
        self.call_order.append("dropdown")

    def set_basic_filter(self, tab_name: str, a1_range: str) -> None:
        self.basic_filter_calls.append((tab_name, a1_range))
        self.call_order.append("basic_filter")


def _df(n: int) -> pd.DataFrame:
    return pd.DataFrame({c: [""] * n for c in EDGE_COLUMNS})


def test_pool_column_is_the_very_first_column():
    # Pool sits ahead of EDGE_COLUMNS (column A), not appended after it --
    # so it's visually beside Name once Id, immediately after it, is
    # hidden. See derived.EDGE_DATA_OFFSET for what every other module
    # adds to account for this.
    assert POOL_COLUMN == "A"


def test_to_sheet_rows_labels_the_header_and_blanks_every_data_row():
    source = EdgeSource()
    df = _df(2)
    rows = source.to_sheet_rows(df)
    assert rows[0][0] == POOL_HEADER
    assert len(rows[0]) == len(EDGE_COLUMNS) + 1
    # Every data row gets an explicit blank Pool placeholder too -- unlike
    # an *appended* column, a column at the front can't rely on an
    # implicit shorter row, or every subsequent value would silently land
    # one column too far left. Real values are put in by `upload`,
    # never here.
    assert rows[1][0] == ""
    assert rows[2][0] == ""
    assert len(rows[1]) == len(EDGE_COLUMNS) + 1
    assert len(rows[2]) == len(EDGE_COLUMNS) + 1


def test_pre_upload_returns_empty_when_tab_does_not_exist_yet():
    source = EdgeSource()
    client = SpySheetsClient(exists=False)
    assert source.pre_upload(client, "EdgeRaw") == {}


def test_pre_upload_keys_pooled_rows_by_id_and_ignores_blank():
    source = EdgeSource()
    client = SpySheetsClient(
        id_column=["111", "222", "333"],
        pool_column=["Cash", "", "Both"],
    )
    assert source.pre_upload(client, "EdgeRaw") == {"111": "Cash", "333": "Cash"}  # Both is Cash now


def test_pre_upload_ignores_blank_id_rows():
    source = EdgeSource()
    client = SpySheetsClient(id_column=["", "222"], pool_column=["Both", "GPP"])
    assert source.pre_upload(client, "EdgeRaw") == {"222": "GPP"}


def test_pre_upload_finds_id_at_its_current_sheet_position_not_the_target_one():
    # The exact live incident this guards against: right before a reorder
    # of EDGE_COLUMNS takes effect, the sheet still has Id at its OLD
    # position while the Python-side EDGE_COLUMNS constant already
    # reflects the NEW one. `pre_upload` runs BEFORE `write_tab` rewrites
    # the tab, so it must read Id from wherever the header ACTUALLY says
    # it is right now -- here, column D, nowhere near Id's usual spot --
    # not from a position derived off EDGE_COLUMNS. Getting this wrong
    # silently wiped every real Pool tick on the live sheet once.
    source = EdgeSource()
    client = SpySheetsClient(
        header=["Pool", "Name", "Team", "Id"],
        id_column=["111", "222"],
        pool_column=["Cash", "GPP"],
    )
    assert source.pre_upload(client, "EdgeRaw") == {"111": "Cash", "222": "GPP"}


def test_pre_upload_returns_empty_when_id_is_not_in_the_header_at_all():
    source = EdgeSource()
    client = SpySheetsClient(header=["Pool", "Name", "Team"], id_column=["111"], pool_column=["Cash"])
    assert source.pre_upload(client, "EdgeRaw") == {}


def test_pre_upload_migrates_a_leftover_true_checkbox_value_to_cash():
    # A sheet copied from a template last rebuilt before Fix 2.11 can
    # still carry the old TRUE/FALSE checkbox values on EdgeRaw's Pool
    # column -- confirmed live on the actual template. TRUE (checked)
    # migrates to "Cash", which a GPP build uses too.
    source = EdgeSource()
    client = SpySheetsClient(id_column=["111"], pool_column=["TRUE"])
    assert source.pre_upload(client, "EdgeRaw") == {"111": "Cash"}


def test_pre_upload_drops_a_leftover_false_checkbox_value_instead_of_preserving_it():
    # FALSE (unchecked) meant "not pooled" under the old checkbox -- it is
    # NOT one of POOL_TYPE_OPTIONS, so preserving the literal string
    # "FALSE" would silently perpetuate an invalid dropdown value forever.
    # Found live: the template's own EdgeRaw had "FALSE" in every row.
    source = EdgeSource()
    client = SpySheetsClient(id_column=["111", "222"], pool_column=["FALSE", "false"])
    assert source.pre_upload(client, "EdgeRaw") == {}


def _pool_by_id(client: SpySheetsClient) -> dict:
    [rows] = client.writes
    header, *data = rows
    return {str(r[header.index("Id")]): r[header.index("Pool")] for r in data}


def test_upload_writes_each_pool_value_with_its_player_in_one_write_after_the_filter_and_dropdown():
    # The whole point of keying by Id: EdgeRaw is sorted, so a player's row can (and does) change between
    # syncs. A value kept for an Id must land on whichever row that Id is on now, not the row it used to be.
    df = _df(3)
    ids = ["111", "222", "333"]
    df["Id"] = [int(i) for i in ids]
    client = SpySheetsClient(id_column=[ids[2], "999", ids[0]], pool_column=["Both", "Cash", "GPP"])
    EdgeSource().upload(client, "EdgeRaw", df)

    assert _pool_by_id(client) == {ids[0]: "GPP", ids[1]: "", ids[2]: "Cash"}  # 999 left; Both is Cash
    assert client.basic_filter_calls == [("EdgeRaw", _FILTER_RANGE)]
    assert client.dropdown_calls == [("EdgeRaw", f"{POOL_COLUMN}2:{POOL_COLUMN}4", POOL_TYPE_OPTIONS)]
    # The filter reset must land BEFORE the dropdown validation: found live, a setDataValidation call
    # silently no-ops on most of its range when the tab's basic filter still has an active sort. Both go
    # before the write: after it, they wait minutes for Sheets to recalculate.
    assert client.call_order == ["basic_filter", "dropdown", "write"]


def test_upload_with_nothing_pooled_writes_every_pool_cell_blank():
    df = _df(2)
    client = SpySheetsClient(id_column=["1", "2"])
    EdgeSource().upload(client, "EdgeRaw", df)
    assert set(_pool_by_id(client).values()) == {""}
    assert client.dropdown_calls == [("EdgeRaw", f"{POOL_COLUMN}2:{POOL_COLUMN}3", POOL_TYPE_OPTIONS)]


def test_upload_with_no_rows_writes_the_header_and_skips_the_filter_and_dropdown():
    client = SpySheetsClient()
    EdgeSource().upload(client, "EdgeRaw", _df(0))
    assert client.call_order == ["write"]
    assert len(client.writes[0]) == 1


def test_upload_creates_a_missing_tab():
    client = SpySheetsClient(exists=False)
    EdgeSource().upload(client, "EdgeRaw", _df(1))
    assert client.call_order == ["create", "basic_filter", "dropdown", "write"]


def test_a_failed_read_of_the_pool_stops_the_upload_before_anything_is_written():
    # A swallowed read error once wiped every Pool tick (see `pre_upload`).
    client = SpySheetsClient(id_column=["111"], pool_column=["Cash"])

    def broken(*args):
        raise RuntimeError("rate limited")

    client.read_range_unformatted = broken
    with pytest.raises(RuntimeError):
        EdgeSource().upload(client, "EdgeRaw", _df(1))
    assert client.call_order == []


def test_canonical_id_strips_a_whole_number_floats_stray_decimal():
    # Google returns a purely-numeric-looking cell as an actual JSON
    # number once written -- a whole-number float round-trips through
    # Python with a stray ".0" that a raw string comparison would choke on.
    assert _canonical_id(44132966.0) == "44132966"


def test_canonical_id_leaves_a_genuinely_fractional_number_alone():
    assert _canonical_id(44132966.5) == "44132966.5"


def test_canonical_id_passes_through_a_plain_string_unchanged():
    assert _canonical_id("111") == "111"


def test_canonical_id_blank_for_none_or_empty():
    assert _canonical_id(None) == ""
    assert _canonical_id("") == ""


def test_pool_value_survives_when_id_is_read_back_as_a_real_number():
    # The actual bug (2026-09-16): read_range's FORMATTED rendering can
    # bake a stale per-column number format into a clean numeric Id (e.g.
    # "+44132966.0" instead of "44132966") after an EdgeRaw column
    # reorder, silently breaking this exact join. pre_upload
    # now reads Id via read_range_unformatted, which (like the real Sheets
    # API) hands back a raw Python float for a numeric-looking cell, not
    # a pre-formatted string -- this proves the join still matches.
    df = _df(2)
    df["Id"] = [44133446, 44132966]  # order flipped
    client = SpySheetsClient(id_column=[44132966.0, 44133446.0], pool_column=["GPP", "Cash"])
    EdgeSource().upload(client, "EdgeRaw", df)
    assert _pool_by_id(client) == {"44133446": "Cash", "44132966": "GPP"}


def test_report_source_joins_is_a_noop_with_no_sources(tmp_path, monkeypatch):
    monkeypatch.setattr("dfs.sources.edge.CURRENT_DIR", tmp_path)
    _report_source_joins({})
    assert list(tmp_path.iterdir()) == []


def test_report_source_joins_writes_one_unmatched_file_per_source(tmp_path, monkeypatch):
    monkeypatch.setattr("dfs.sources.edge.CURRENT_DIR", tmp_path)
    joins = {
        "sleeper": JoinResult(
            matched=pd.DataFrame(),
            pool_total=2,
            pool_matched=1,
            unmatched_pool_names=["Missed Guy"],
            by_position={"RB": (1, 2)},
        ),
        "fantasypros": JoinResult(
            matched=pd.DataFrame(),
            pool_total=2,
            pool_matched=2,
            unmatched_pool_names=[],
            by_position={"RB": (2, 2)},
        ),
    }

    _report_source_joins(joins)

    sleeper_csv = pd.read_csv(tmp_path / "unmatched_sleeper.csv")
    assert sleeper_csv["Name"].tolist() == ["Missed Guy"]
    fantasypros_csv = pd.read_csv(tmp_path / "unmatched_fantasypros.csv")
    assert fantasypros_csv.empty
