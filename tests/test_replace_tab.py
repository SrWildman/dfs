"""`SheetsClient.replace_tab`: one write that leaves nothing of the old contents."""

import types

from dfs.sheets import SheetsClient


def test_the_whole_grid_is_overwritten_in_one_write():
    grid = [["old"] * 4 for _ in range(5)]
    calls = []

    def update(*, range_name, values, value_input_option):
        calls.append(range_name)
        for r, row in enumerate(values):
            for c, value in enumerate(row):
                grid[r][c] = value

    ws = types.SimpleNamespace(row_count=5, col_count=4, update=update)
    client = SheetsClient(None)
    client._sheet = object()
    client._ws_cache["T"] = ws
    rows = [["a", "b"], ["1"]]
    assert client.replace_tab("T", rows) == 2
    assert calls == ["A1"]
    assert grid == [["a", "b", "", ""], ["1", "", "", ""], *[[""] * 4] * 3]
    assert rows == [["a", "b"], ["1"]]  # the caller's rows are left alone
