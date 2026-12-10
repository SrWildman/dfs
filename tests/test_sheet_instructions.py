import re

from dfs.models import ROSTER_SLOTS
from dfs.sheet_instructions import (
    _LAYOUT,
    _TAB_ROWS,
    INSTRUCTIONS_LAST_ROW,
    INSTRUCTIONS_TAB,
    build_instructions_tab,
    render_instructions_grid,
)
from dfs.sheet_pool_cells import POOL_OPTIONS
from dfs.weekly_reset import LINEUPS_NAME_BLOCKS, PLAYER_POOL_NAME_BLOCKS


class FakeClient:
    def __init__(self, *, present: bool = True):
        self._present = present
        self.update_calls: list[tuple[str, str, list[list]]] = []
        self.cleared: list[tuple[str, list[str]]] = []
        self.formats: list[tuple[str, dict]] = []
        self.widths: dict[str, int] = {}
        self.heights: dict[int, int] = {}

    def tab_exists(self, tab_name: str) -> bool:
        return self._present

    def update_range(self, tab_name: str, a1_range: str, rows: list[list]) -> None:
        self.update_calls.append((tab_name, a1_range, rows))

    def clear_ranges(self, tab_name: str, a1_ranges: list[str]) -> None:
        self.cleared.append((tab_name, a1_ranges))

    def format_range(self, tab_name: str, a1_range: str, fmt: dict) -> None:
        self.formats.append((a1_range, fmt))

    def set_column_widths(self, tab_name: str, widths: dict[str, int]) -> None:
        self.widths = widths

    def set_row_heights(self, tab_name: str, *, start_row: int, end_row: int, pixel_size: int) -> None:
        self.heights[start_row] = pixel_size


def _text() -> str:
    return " ".join(f"{a} {b}" for a, b in render_instructions_grid().values())


def test_skips_cleanly_when_tab_is_absent():
    client = FakeClient(present=False)
    assert "not present" in build_instructions_tab(client)
    assert client.update_calls == [] and client.cleared == []


def test_the_grid_is_one_row_per_layout_entry_and_ends_at_the_last_row():
    grid = render_instructions_grid()
    assert sorted(grid) == list(range(1, INSTRUCTIONS_LAST_ROW + 1))
    assert grid[1][0] == "How to use this sheet"


def test_the_parts_the_playbook_promises_are_all_there_in_order():
    sections = [a for kind, a, _b in _LAYOUT if kind == "section"]
    assert sections[:5] == [
        "HOW TO USE THE MODEL",
        "READ THIS FIRST",
        "THE WEEK, STEP BY STEP",
        "READING THE NUMBERS",
        "THE TABS",
    ]


def test_how_to_use_the_model_is_six_short_lines_at_the_top():
    rows = [(a, b) for kind, a, b in _LAYOUT if kind == "row"][:6]
    assert [a for a, _ in rows] == ["CalPts", "Cash", "GPP", "Proj ▼ / Proj ▲", "Suggested", "Gameday"]
    text = " ".join(b for _, b in rows)
    assert "never a percentage" in text and "Week page" in text
    assert "+25" not in text and "Top plays" not in text  # no unproven rule stated as one (usability audit)
    assert "Fix FLEX order" in text and "4 pm" in text
    assert "50% or more" not in text  # the cash chance is a band now (blueprint Phase A)
    assert all(len(b) < 200 for _, b in rows)  # short, plain lines


def test_every_step_of_the_week_names_a_day_and_the_commands_sam_runs():
    text = _text()
    for command in (
        "dfs week new",
        "dfs sync",
        "dfs sync --live",
        "dfs lineups late-swap",
        "dfs export",
        "dfs week close",
    ):
        assert command in text, command
    for day in ("Tuesday: close", "Wed to Fri", "Saturday: build once", "Sunday: news", "Monday"):
        assert day in text, day


def test_the_close_the_week_line_tells_him_to_run_the_studies_with_research():
    (text,) = [b for kind, a, b in _LAYOUT if kind == "row" and a == "Tuesday: close the old week"]
    assert "dfs week close --research" in text
    assert "every study" in text and "summary to paste to planning" in text
    assert "plain dfs week close skips" in text


def test_every_number_and_chip_sam_asked_about_has_a_plain_line():
    labels = {a for kind, a, _b in _LAYOUT if kind == "row"}
    for name in (
        "CalPts",
        "Hit3x%",
        "Boom%",
        "Bust%",
        "CeilM",
        "ValAdj",
        "Cash chance",
        "Top 1%",
        "The chips",
    ):
        assert name in labels, name
    assert "The arrows (trends)" in labels


def test_no_backticks_no_source_names_no_function_names():
    text = _text()
    assert "`" not in text
    for jargon in ("TFFBOptoRaw", "nflverse", "sheet_", "def ", "config.toml", "gid", "VLOOKUP", "()"):
        assert jargon not in text, jargon


def test_the_text_describes_the_current_sheet_not_a_retired_one():
    text = _text()
    for stale in ("Pool Picks", "PoolSort", "LevBasis", "Per-position leaders", "Punt finder"):
        assert stale not in text, stale
    assert "bold name = at least one flag" in text.lower()
    assert "Pool summary" in text and "Pool check" in text and "Queue" in text
    for option in POOL_OPTIONS:
        assert option in text
    assert "Set dropdown" not in text and "Remove takes" not in text  # the Set dropdown is retired
    assert "Pool dropdown at the left" in text


def test_player_pool_row_derives_caps_not_hardcoded():
    body = next(b for name, b in _TAB_ROWS if name == "Player Pool")
    for position, (start, end) in zip(("QB", "RB", "WR", "TE", "DST"), PLAYER_POOL_NAME_BLOCKS, strict=True):
        assert f"{position} {end - start + 1}" in body


def test_lineups_row_derives_roster_slots_and_block_layout_not_hardcoded():
    body = next(b for name, b in _TAB_ROWS if name == "Lineups")
    assert f"starting at row {LINEUPS_NAME_BLOCKS[0][0]}" in body
    assert f"{len(ROSTER_SLOTS)}-player roster block" in body
    assert f"({', '.join(ROSTER_SLOTS)})" in body
    assert f"{len(LINEUPS_NAME_BLOCKS)} blocks total" in body


def test_every_visible_tab_gets_a_line():
    from dfs.sheet_style import WEEK_ORDER

    labels = {name for name, _ in _TAB_ROWS}
    assert {name for name, _family in WEEK_ORDER} <= labels | {"Season"}


def test_build_clears_first_writes_the_whole_grid_and_styles_the_bands():
    client = FakeClient()
    result = build_instructions_tab(client)
    assert INSTRUCTIONS_TAB in result and "row(s) written" in result
    assert client.cleared and client.cleared[0][1][0].startswith("A1:C")  # column C too: old per-row links go
    (_tab, a1, rows) = client.update_calls[0]
    assert a1 == f"A1:B{INSTRUCTIONS_LAST_ROW}" and len(rows) == INSTRUCTIONS_LAST_ROW
    assert client.widths["B"] > client.widths["A"]
    bands = [r for r, _ in client.formats if re.fullmatch(r"A\d+:B\d+", r) and r != "A1:B120"]
    assert len(bands) == sum(1 for kind, *_ in _LAYOUT if kind == "section")


def test_build_is_idempotent_full_rewrite():
    client = FakeClient()
    build_instructions_tab(client)
    first = len(client.update_calls)
    build_instructions_tab(client)
    assert len(client.update_calls) == first * 2


def test_a_long_row_is_taller_than_a_short_one():
    client = FakeClient()
    build_instructions_tab(client)
    longest = max(range(1, INSTRUCTIONS_LAST_ROW + 1), key=lambda n: len(render_instructions_grid()[n][1]))
    assert client.heights[longest] > client.heights[1]
    assert set(client.heights) == set(range(1, INSTRUCTIONS_LAST_ROW + 1))


def test_iterate_on_suggested_is_a_four_line_box_that_names_the_decisions_the_rules_and_the_command():
    start = next(
        i for i, (kind, a, _b) in enumerate(_LAYOUT) if kind == "section" and a == "ITERATE ON SUGGESTED"
    )
    rows = []
    for kind, a, b in _LAYOUT[start + 1 :]:
        if kind != "row":
            break
        rows.append((a, b))
    assert [a for a, _ in rows] == ["Decide", "Lock and edit", "Rules box", "Rerun"]
    text = " ".join(b for _, b in rows)
    for word in (
        "Keep",
        "Rebuild",
        "Drop",
        "Vary N",
        "Always use",
        "Never use",
        "Max exposure",
        "Stack rules",
    ):
        assert word in text
    assert "Builds wanted" in text and "--iterate" in text and "--round N" in text


def _shortcut_commands() -> set[str]:
    """Every registered command docs/SHORTCUTS.md's weekly table has Sam run (the "Run, in order" column
    of the DFS table; the season-long table belongs to the Season sheet, which has its own docs)."""
    from pathlib import Path

    from dfs import commands_doc

    registered = set(commands_doc.all_commands()) | {"dfs week serve"}
    text = (Path(__file__).resolve().parents[1] / "docs" / "SHORTCUTS.md").read_text()
    start = text.index("## Sam's weekly shortcuts")
    end = text.index("Season-long shortcuts", start)
    found: set[str] = set()
    for line in text[start:end].splitlines():
        cells = line.split("|")
        if not line.startswith("|") or len(cells) < 4:
            continue
        for snippet in re.findall(r"`(dfs [^`]*)`", cells[2]):
            words = snippet.split()
            # The longest registered command that opens this snippet (the rest is options and arguments).
            for size in range(len(words), 1, -1):
                if " ".join(words[:size]) in registered:
                    found.add(" ".join(words[:size]))
                    break
    return found


def test_every_command_with_a_shortcut_is_in_the_instructions_text():
    """So the tab cannot drift from the shortcuts again: a command Sam is told to run (or told that Claude
    runs for him) has to be findable on the Instructions tab, written out as `dfs <command>`."""
    commands = _shortcut_commands()
    assert {"dfs sync", "dfs week serve", "dfs entries record", "dfs pool add"} <= commands  # the parse works
    text = _text()
    missing = sorted(c for c in commands if c not in text)
    assert not missing, (
        f"docs/SHORTCUTS.md has shortcuts for these but the Instructions tab never names them: {missing}"
    )


def test_december_batch_small_slates_late_swap_record_and_the_cash_pair_rule():
    """December batch item 4: a small-slate row, record again after late swap, and the [cash] rule."""
    from dfs import cash_pairs, small_slate

    grid = {a: b for a, b in render_instructions_grid().values()}
    small = grid["Small slates"]
    assert f"{small_slate.MAX_GAMES} games or fewer" in small and "RB/GAME or DST/QB" in small
    assert "record your entries again" in grid["Sunday: late swap"]
    pair = grid["Cheap pairs (cash)"]
    assert f"${cash_pairs.CHEAP_SALARY:,}" in pair and f"{cash_pairs.PAIR_MARGIN:g} points" in pair
    assert "Cockpit" not in _text()  # removal F10


def test_the_text_says_the_new_columns_the_mark_and_one_chalk_line():
    from dfs.lineup_columns import POOL_VISIBLE, VISIBLE

    text, grid = _text(), {a: b for a, b in render_instructions_grid().values()}
    assert ", ".join(POOL_VISIBLE) in grid["Player Pool"] and ", ".join(VISIBLE) in grid["Lineups"]
    assert text.count("A lineup with no mark counts as cash only while none is marked Cash.") == 2
    assert "Mark every lineup Cash or GPP" in grid["What you type"]
    assert "CashOwn of 30% or more" in grid["Ownership"]
    assert "not proven to help you pick" in grid["Hit3x%"]
    weeks = [a for kind, a, _b in _LAYOUT if kind == "row"]
    order = ["Tuesday: close the old week", "Wed to Fri: fill the pool", "Saturday: build once"]
    order += ["Sunday: news, enter, record", "Monday: the Showdown"]
    assert [a for a in weeks if a in order] == order
