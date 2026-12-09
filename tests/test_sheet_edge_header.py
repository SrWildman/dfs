"""`dfs setup polish` adds a trailing EdgeRaw header a sync has not added yet, instead of failing on it."""

from dfs import derived
from dfs.sheet_edge_header import ensure_trailing_headers, missing_trailing

EXPECTED = ["Pool", "Name", "Pts", "NameKey", "vs Price"]


def test_only_a_trailing_gap_is_missing():
    assert missing_trailing(EXPECTED[:4], EXPECTED) == ["vs Price"]
    assert missing_trailing(EXPECTED[:4] + ["", ""], EXPECTED) == ["vs Price"]  # trailing blanks
    assert missing_trailing(EXPECTED[:2], EXPECTED) == ["Pts", "NameKey", "vs Price"]
    assert missing_trailing(EXPECTED, EXPECTED) == []  # complete
    assert missing_trailing([], EXPECTED) == []  # an empty tab is a sync's job
    assert missing_trailing(["Pool", "Pts", "Name"], EXPECTED) == []  # a different header: doctor's, not ours
    assert missing_trailing(["Pool", "Name", "Pts", "NameKey", "Extra"], EXPECTED) == []


class FakeClient:
    def __init__(self, header, cols):
        self.header, self.cols, self.writes = header, cols, []

    def read_range(self, tab, a1):
        return [self.header]

    def ensure_column_capacity(self, tab, n):
        self.cols = max(self.cols, n)

    def update_range(self, tab, a1, values):
        self.writes.append((a1, values))


def test_it_grows_the_grid_and_writes_row_one_only():
    client = FakeClient(EXPECTED[:4], 4)
    said = ensure_trailing_headers(client, "EdgeRaw", EXPECTED)
    assert client.cols == 5 and client.writes == [("E1", [["vs Price"]])]
    assert "vs Price" in said and "EdgeRaw" in said


def test_a_complete_header_is_left_alone():
    client = FakeClient(EXPECTED, 5)
    assert ensure_trailing_headers(client, "EdgeRaw", EXPECTED) == "" and client.writes == []


def test_the_real_expected_header_ends_with_the_last_appended_column():
    assert derived.EDGE_SHEET_ORDER[-1] == derived.VS_PRICE
