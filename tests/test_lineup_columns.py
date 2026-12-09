"""The Lineups and Player Pool column folds: the pure plan (`lineup_columns`), applying it
(`sheet_lineup_columns`) and the `dfs setup lineup-columns` / `pool-columns` commands."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from dfs import cli, sheet_lineup_columns
from dfs.derived import ZONE_LABELS
from dfs.lineup_columns import (
    AUDIT_VISIBLE,
    POOL,
    POOL_VISIBLE,
    VISIBLE,
    LineupColumnsError,
    fold_runs,
    group_plan,
    span_text,
    visible_names,
)
from dfs.sheet_lineup_sim import SIM_SLOT_HEADERS
from dfs.sheet_links import zone_column_ranges
from dfs.sheets import column_letter

runner = CliRunner()

# The template's Lineups header, read by API on 2026-11-23 (77 columns, A..BY).
TEMPLATE_HEADER = [
    "Name", "Pos.", "Team", "Opp.", "DK Sal", "Pts", "AggPts", "CalPts", "EspnPts", "PropPts", "Val",
    "ValAdj", "Hit3x%", "Boom%", "Bust%", "Ceil", "CeilVal", "Own%", "Avail", "Flags", "Edge",
    "% of Cap", "Issues", "Games", "Min Unique", "Edge ↗", "GAME", "O/U", "Spread", "Team Implied",
    "GameEnv", "Pace", "PROE", "Expl%", "OppPosRank", "OppEPA", "GameID", "TmRank", "CEIL", "CeilPct",
    "Leverage", "OwnStatus", "Floor", "CeilM", "MOVE", "ImpliedMove", "TotMove", "SpdMove", "GameStart",
    "WX", "Venue", "Stadium", "Roof", "Wind", "USAGE", "Snap%", "Tgt%", "WOPR", "Rush%", "RZ/G",
    "HVT/G", "xFP/G", "Id", "Flag", "ProjPts%ile", "AggPts%ile", "Ceiling%ile", "Val%ile",
    "CeilVal%ile", "Tgt%ile", "WOPR%ile", "Rush%ile", "RZ/G%ile", "HVT/G%ile", "CalPts%ile",
    "xFP/G%ile", "Player Key",
]  # fmt: skip


# The Week 9 throwaway copy's (and Week 12's) Player Pool header, read by API on 2026-11-29 (76 columns,
# A..BX, header row 2).
POOL_HEADER = [
    "Pool", "Name", "Pos.", "Team", "Opp.", "Edge ↗", "DK Sal", "Pts", "AggPts", "CalPts", "EspnPts",
    "PropPts", "Val", "ValAdj", "Hit3x%", "Boom%", "Bust%", "Ceil", "CeilVal", "Own%", "Avail", "Flags",
    "Edge", "GAME", "O/U", "Spread", "Team Implied", "GameEnv", "Pace", "PROE", "Expl%", "OppPosRank",
    "OppEPA", "GameID", "TmRank", "CEIL", "CeilPct", "Leverage", "OwnStatus", "Floor", "CeilM", "MOVE",
    "ImpliedMove", "TotMove", "SpdMove", "GameStart", "WX", "Venue", "Stadium", "Roof", "Wind", "USAGE",
    "Snap%", "Tgt%", "WOPR", "Rush%", "RZ/G", "HVT/G", "xFP/G", "Id", "Flag", "ProjPts%ile", "AggPts%ile",
    "Ceiling%ile", "Val%ile", "CeilVal%ile", "Tgt%ile", "WOPR%ile", "Rush%ile", "RZ/G%ile", "HVT/G%ile",
    "CalPts%ile", "xFP/G%ile", "Overflow", "Used", "In",
]  # fmt: skip

LINEUPS_FOLDS = ["G", "I-J", "O", "Q", "S", "V", "X-Z", "AB-AL", "AN", "AP-AR", "AT-AW", "AY-BB", "BD-BY"]
POOL_FOLDS = ["F", "H-I", "K-M", "O-Q", "S", "U", "Y-AI", "AK-AO", "AQ-AT", "AV-AY", "BA-BV"]


def letters(runs):
    return [
        column_letter(first) if first == last else f"{column_letter(first)}-{column_letter(last)}"
        for first, last, *_ in runs
    ]


# --- the plan --------------------------------------------------------------------------------------------


def test_visible_is_the_audits_13_plus_the_scoreboard_and_issues():
    assert len(AUDIT_VISIBLE) == 13
    assert set(VISIBLE) == {*AUDIT_VISIBLE, *SIM_SLOT_HEADERS, "Issues"}
    assert len(VISIBLE) == 17  # ValAdj is in both the audit's 13 and the scoreboard


def test_on_todays_template_it_folds_these_runs_and_shows_the_17_and_the_zone_labels():
    runs = fold_runs(TEMPLATE_HEADER)
    assert letters(runs) == LINEUPS_FOLDS
    folded = {i for first, last in runs for i in range(first, last + 1)}
    shown = [name for i, name in enumerate(TEMPLATE_HEADER) if i not in folded]
    assert shown == visible_names(TEMPLATE_HEADER)
    assert [n for n in shown if n in VISIBLE] == [n for n in TEMPLATE_HEADER if n in VISIBLE]
    assert [n for n in shown if n not in VISIBLE] == list(ZONE_LABELS)  # GAME, CEIL, MOVE, WX, USAGE
    assert len(shown) == 22


def test_every_group_is_one_level_and_each_zone_is_its_own_group():
    plan = group_plan(TEMPLATE_HEADER)
    assert {depth for _, _, depth, _ in plan} == {1}
    assert all(collapsed for *_, collapsed in plan)
    # each zone (CEIL split around Leverage) is exactly one group, or two for CEIL
    zones = letters(zone_column_ranges(TEMPLATE_HEADER))
    assert zones == ["AB-AL", "AN-AR", "AT-AW", "AY-BB", "BD-BJ"]
    groups = letters(plan)
    for zone in ("AB-AL", "AT-AW", "AY-BB"):
        assert zone in groups
    assert "AN" in groups and "AP-AR" in groups  # CEIL: CeilPct | Leverage | OwnStatus..CeilM
    # the helpers have no label of their own: they share USAGE's group
    assert "BD-BY" in groups


def test_each_zones_label_sits_right_before_its_group_so_its_plus_is_on_the_label():
    plan = group_plan(TEMPLATE_HEADER)
    starts = {first for first, *_ in plan}
    for label in ZONE_LABELS:
        assert TEMPLATE_HEADER.index(label) + 1 in starts


def test_no_two_groups_touch_so_sheets_keeps_them_apart():
    for header, spec in ((TEMPLATE_HEADER, None), (POOL_HEADER, POOL)):
        plan = group_plan(header) if spec is None else group_plan(header, spec)
        spans = sorted((first, last) for first, last, _, _ in plan)
        for (_, prev_last), (next_first, _) in zip(spans, spans[1:], strict=False):
            assert next_first > prev_last + 1


def test_a_column_inserted_later_folds_with_its_neighbours_not_onto_the_wrong_ones():
    header = list(TEMPLATE_HEADER)
    header.insert(header.index("AggPts"), "NewSignal")  # a future insert between Pts and AggPts
    runs = fold_runs(header)
    assert [span_text(header, first, last) for first, last in runs][0] == "G-H NewSignal..AggPts (2)"
    folded = {i for first, last in runs for i in range(first, last + 1)}
    assert [name for i, name in enumerate(header) if i not in folded] == visible_names(header)


def test_a_missing_visible_column_raises_before_anything_is_planned():
    header = [name for name in TEMPLATE_HEADER if name != "Leverage"]
    with pytest.raises(LineupColumnsError, match="Leverage"):
        fold_runs(header)


# --- Player Pool -----------------------------------------------------------------------------------------


def test_pool_visible_is_sams_sixteen_plus_vs_price():
    assert POOL_VISIBLE == (
        "Pool", "Name", "Pos.", "Team", "Opp.", "DK Sal", "CalPts", "vs Price", "ValAdj", "Ceil", "Own%",
        "GppOwn", "CashOwn", "Flags", "Edge", "Used", "In",
    )  # fmt: skip


def test_on_todays_pool_it_folds_these_runs_and_leaves_gppown_cashown_for_later():
    plan = group_plan(POOL_HEADER, POOL)
    assert letters(plan) == POOL_FOLDS
    assert {depth for _, _, depth, _ in plan} == {1}
    shown = visible_names(POOL_HEADER, POOL)
    assert shown == [
        "Pool", "Name", "Pos.", "Team", "Opp.", "DK Sal", "CalPts", "ValAdj", "Ceil", "Own%", "Flags", "Edge",
        "GAME", "CEIL", "MOVE", "WX", "USAGE", "Used", "In",
    ]  # fmt: skip
    # Pts, AggPts, Val, the Hit / Boom / Bust trio, CeilVal, Avail, Edge ↗ and Overflow fold
    folded = {POOL_HEADER[i] for first, last, *_ in plan for i in range(first, last + 1)}
    assert {"Edge ↗", "Pts", "AggPts", "Val", "Hit3x%", "Avail", "Overflow", "Leverage"} <= folded


def test_pool_shows_gppown_and_cashown_once_they_are_linked():
    header = list(POOL_HEADER)
    at = header.index("Own%") + 1
    header[at:at] = ["GppOwn", "CashOwn"]
    shown = visible_names(header, POOL)
    assert shown[shown.index("Own%") : shown.index("Own%") + 3] == ["Own%", "GppOwn", "CashOwn"]


def test_pool_shows_vs_price_between_calpts_and_valadj_once_it_is_linked():
    from dfs.sheet_columns import PLAYER_POOL_COLUMN_ORDER

    header = list(POOL_HEADER)
    header.insert(header.index("Val"), "vs Price")  # where the designed order puts it
    assert PLAYER_POOL_COLUMN_ORDER.index("vs Price") + 1 == PLAYER_POOL_COLUMN_ORDER.index("Val")
    shown = visible_names(header, POOL)
    assert shown[shown.index("CalPts") : shown.index("CalPts") + 3] == ["CalPts", "vs Price", "ValAdj"]


def test_pool_needs_its_required_columns():
    with pytest.raises(LineupColumnsError, match="Player Pool header has no Used"):
        fold_runs([n for n in POOL_HEADER if n != "Used"], POOL)


# --- applying it -----------------------------------------------------------------------------------------


class FakeClient:
    """Lineups' header, column groups and hidden flags. A column is hidden when it was hidden by hand or sits
    in a collapsed group, as the API reports it."""

    def __init__(self, header, groups=(), hidden=(), header_row=1):
        self.header = list(header)
        self.header_row = header_row
        self.groups = list(groups)
        self.hand_hidden = set(hidden)
        self.writes: list[str] = []
        self.drop_apply = False

    def read_range(self, tab, a1):
        assert a1 == f"A{self.header_row}:{self.header_row}"
        return [self.header]

    def read_column_groups(self, tab):
        return sorted(self.groups, key=lambda g: (g[2], g[0]))

    def get_column_widths(self, tab, last_letter):
        assert last_letter == column_letter(len(self.header) - 1)
        collapsed = {i for first, last, _, c in self.groups if c for i in range(first, last + 1)}
        return [{"hiddenByUser": i in self.hand_hidden or i in collapsed} for i in range(len(self.header))]

    def clear_column_groups(self, tab):
        self.writes.append("clear")
        self.groups = []

    def hide_columns(self, tab, first, last, *, hidden=True):
        self.writes.append(f"{'hide' if hidden else 'unhide'} {first}:{last}")
        idx = {column_letter(i): i for i in range(len(self.header))}
        span = set(range(idx[first], idx[last] + 1))
        self.hand_hidden = self.hand_hidden | span if hidden else self.hand_hidden - span

    def set_column_group_control_before(self, tab):
        self.writes.append("control-before")

    def apply_column_groups(self, tab, groups):
        self.writes.append(f"apply {len(groups)}")
        if not self.drop_apply:
            self.groups = list(groups)


def today_on_the_template():
    """Before #102: the five zones as groups (CEIL covering Leverage) and the helpers hidden by hand."""
    zones = [(first, last, 1, True) for first, last in zone_column_ranges(TEMPLATE_HEADER)]
    helpers = range(TEMPLATE_HEADER.index("Id"), len(TEMPLATE_HEADER))
    return FakeClient(TEMPLATE_HEADER, groups=zones, hidden=helpers)


def nested_like_102():
    """Week 12 and the Week 9 copy today (#102, read by API 2026-11-29): 8 folds at depth 1, the six zone
    parts one level deeper inside them."""
    outer = ["G", "I-J", "O", "Q", "S", "V", "X-AN", "AP-BY"]
    inner = ["AB-AL", "AN", "AP-AR", "AT-AW", "AY-BB", "BD-BJ"]
    idx = {column_letter(i): i for i in range(len(TEMPLATE_HEADER))}

    def span(text, depth):
        a, _, b = text.partition("-")
        return (idx[a], idx[b or a], depth, True)

    return FakeClient(TEMPLATE_HEADER, groups=[span(x, 1) for x in outer] + [span(x, 2) for x in inner])


def pool_today():
    """Player Pool on the Week 9 copy and Week 12 (2026-11-29): the five zones, the helpers hidden by hand."""
    zones = [(first, last, 1, True) for first, last in zone_column_ranges(POOL_HEADER)]
    helpers = range(POOL_HEADER.index("Id"), POOL_HEADER.index("Overflow"))
    return FakeClient(POOL_HEADER, groups=zones, hidden=helpers, header_row=2)


def test_fold_writes_the_plan_reads_it_back_and_shows_the_17_and_the_labels():
    client = today_on_the_template()
    result = sheet_lineup_columns.fold(client, "Lineups")
    assert result.changed
    assert client.groups == group_plan(TEMPLATE_HEADER)
    assert result.visible == visible_names(TEMPLATE_HEADER)
    assert "Leverage" in result.visible  # was inside the collapsed CEIL zone
    assert client.writes[0] == "clear" and client.writes[-1] == "apply 13"
    lines = result.lines()
    assert lines[0] == "Lineups: folded 13 column group(s), one level"
    assert any("X-Z Games..Edge ↗ (3)" in line for line in lines)
    assert any("BD-BY Snap%..Player Key (22)" in line for line in lines)


def test_a_tab_folded_the_nested_way_is_flattened():
    client = nested_like_102()
    result = sheet_lineup_columns.fold(client, "Lineups")
    assert result.changed
    assert client.groups == group_plan(TEMPLATE_HEADER)
    assert {depth for _, _, depth, _ in client.groups} == {1}
    for label in ZONE_LABELS:
        assert label in result.visible


def test_fold_is_idempotent_a_second_run_writes_nothing():
    client = today_on_the_template()
    sheet_lineup_columns.fold(client, "Lineups")
    client.writes.clear()
    again = sheet_lineup_columns.fold(client, "Lineups")
    assert not again.changed and client.writes == []
    assert again.lines()[0] == "Lineups: already folded, nothing written"


def test_a_group_expanded_by_hand_is_folded_shut_again():
    client = today_on_the_template()
    sheet_lineup_columns.fold(client, "Lineups")
    client.groups = [(f, l, d, False) if f == 6 else (f, l, d, c) for f, l, d, c in client.groups]  # noqa: E741
    assert sheet_lineup_columns.fold(client, "Lineups").changed
    assert client.groups == group_plan(TEMPLATE_HEADER)


def test_a_read_back_that_does_not_match_raises():
    client = today_on_the_template()
    client.drop_apply = True
    with pytest.raises(LineupColumnsError, match="read back"):
        sheet_lineup_columns.fold(client, "Lineups")


def test_a_missing_visible_column_writes_nothing():
    client = FakeClient([n for n in TEMPLATE_HEADER if n != "Issues"])
    with pytest.raises(LineupColumnsError, match="Issues"):
        sheet_lineup_columns.fold(client, "Lineups")
    assert client.writes == []


def test_fold_player_pool_by_its_header_row_two():
    client = pool_today()
    result = sheet_lineup_columns.fold(client, "Player Pool", header_row=2, spec=POOL)
    assert result.changed
    assert letters(client.groups) == POOL_FOLDS
    assert result.visible == visible_names(POOL_HEADER, POOL)
    assert result.absent == ["GppOwn", "CashOwn", "vs Price"]
    lines = result.lines()
    assert lines[0] == "Player Pool: folded 11 column group(s), one level"
    assert lines[-1] == "  not on this tab yet (shown once linked): GppOwn, CashOwn, vs Price"
    client.writes.clear()
    assert not sheet_lineup_columns.fold(client, "Player Pool", header_row=2, spec=POOL).changed
    assert client.writes == []


# --- the command -----------------------------------------------------------------------------------------


def _cli(monkeypatch, client):
    cfg = SimpleNamespace(
        google_sheets=SimpleNamespace(model_copy=lambda update: update),
        lineups=SimpleNamespace(builder_tab="Lineups", player_pool_tab="Player Pool"),
    )
    client.describe = lambda: ("Copy of Week 9 - Temp Working", "https://example.invalid/sheet")
    monkeypatch.setattr(cli, "_load_config_or_exit", lambda: cfg)
    monkeypatch.setattr(cli, "SheetsClient", lambda gs: client)


def test_setup_lineup_columns_names_the_sheet_and_says_what_it_folded(monkeypatch):
    client = today_on_the_template()
    _cli(monkeypatch, client)
    result = runner.invoke(cli.app, ["setup", "lineup-columns", "--sheet-id", "abc"])
    assert result.exit_code == 0, result.output
    assert "Folding the Lineups columns on: Copy of Week 9 - Temp Working" in result.output
    assert "Lineups: folded 13 column group(s), one level" in result.output
    out = " ".join(result.output.split())  # Rich wraps long lines
    assert "visible (22)" in out and "BD-BY Snap%..Player Key (22)" in out


def test_setup_pool_columns_folds_player_pool(monkeypatch):
    client = pool_today()
    _cli(monkeypatch, client)
    result = runner.invoke(cli.app, ["setup", "pool-columns", "--sheet-id", "abc"])
    assert result.exit_code == 0, result.output
    out = " ".join(result.output.split())
    assert "Folding the Player Pool columns on: Copy of Week 9 - Temp Working" in out
    assert "Player Pool: folded 11 column group(s), one level" in out
    assert "visible (19)" in out and "GppOwn, CashOwn" in out
    assert letters(client.groups) == POOL_FOLDS


def test_setup_lineup_columns_stops_on_a_missing_column(monkeypatch):
    client = FakeClient([n for n in TEMPLATE_HEADER if n != "Edge"])
    _cli(monkeypatch, client)
    result = runner.invoke(cli.app, ["setup", "lineup-columns"])
    assert result.exit_code == 1 and "no Edge column" in " ".join(result.output.split())
    assert client.writes == []


class TwoTabs:
    """Lineups and Player Pool behind one client, for the refold after link-edge."""

    def __init__(self, lineups, pool):
        self.tabs = {"Lineups": lineups, "Player Pool": pool}

    def __getattr__(self, name):
        def call(tab, *args, **kwargs):
            return getattr(self.tabs[tab], name)(tab, *args, **kwargs)

        return call


def test_the_refold_after_link_edge_folds_both_tabs_and_fails_soft():
    cfg = SimpleNamespace(lineups=SimpleNamespace(builder_tab="Lineups", player_pool_tab="Player Pool"))
    broken = FakeClient([n for n in TEMPLATE_HEADER if n != "Edge"])
    pool = pool_today()
    cli._refold_lineup_columns(TwoTabs(broken, pool), cfg)  # Lineups prints a yellow line; Pool still folds
    assert broken.writes == [] and letters(pool.groups) == POOL_FOLDS
    lineups, pool = today_on_the_template(), pool_today()
    cli._refold_lineup_columns(TwoTabs(lineups, pool), cfg)
    assert lineups.groups == group_plan(TEMPLATE_HEADER)
    assert letters(pool.groups) == POOL_FOLDS
