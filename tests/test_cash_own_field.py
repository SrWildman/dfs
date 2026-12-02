"""The double-up field is built from `CashOwn` where it is published (Part 1 of the model-use round): the
fallback to TFFB's `Own%` and how it is said, no second conversion through the double-up curve, a small
slate keeping TFFB, Sam's typed ownership winning, the switch, and a saved calibration only ever used on
the field it was fitted on."""

import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, "tests")
import builder_helpers as syn  # noqa: E402

from dfs import chalk_watch as cw  # noqa: E402
from dfs import config as C  # noqa: E402
from dfs import lineup_suggest as ls  # noqa: E402
from dfs import my_frame  # noqa: E402
from dfs import sim_inputs as si  # noqa: E402
from dfs.sim import du_line  # noqa: E402
from dfs.sim import field as field_mod  # noqa: E402

CASH = si.CashLine(147.56, (2, 4, 5), "season median of your typed Cash Line, Weeks 2, 4, 5")
CURVE = [(0.1, 0.3), (0.4, 0.8)]  # a loud double-up curve: any second conversion would show


@pytest.fixture(autouse=True)
def _switch_on(monkeypatch):
    """`cash_own_field` is read from the config file: pin it on, so a local config.toml decides nothing."""
    monkeypatch.setattr(si, "cash_own_enabled", lambda: True)


def _edge(*, cash=True, teams=4):
    edge = syn.slate(teams=teams, seed=2)
    rng = np.random.default_rng(0)
    own = rng.uniform(0.01, 1.0, len(edge))
    edge["Own%"] = own / own.sum() * 9
    if cash:  # a different shape from Own%: the chalk heavier
        heavy = own**2.5
        edge["CashOwn"] = heavy / heavy.sum() * 9
    return edge


def _lines(edge, **cfg):
    return si.resolve_lines(edge, si.build_specs(edge), CASH, 190.0, C.SimLinesConfig(**cfg))


# --- which ownership the cash weights read ---------------------------------------------------------------


def test_the_cash_weights_come_from_cashown_and_the_gpp_weights_stay_tffbs():
    edge = _edge()
    lines = _lines(edge)
    field = lines.field
    assert field.cash_source == field_mod.CASH_FROM_CASHOWN and lines.field_basis == si.CASH_BASIS_CASHOWN
    by = {p.id: i for i, p in enumerate(field.players)}
    cash = pd.Series(field.cash_weights, index=list(by))
    top = pd.Series(field.top_weights, index=list(by))
    want_cash = edge.set_index("Name")["CashOwn"]
    want_top = edge.set_index("Name")["Own%"]
    assert np.allclose(cash / cash.sum(), (want_cash / want_cash.sum()).reindex(cash.index))
    assert np.allclose(top / top.sum(), (want_top / want_top.sum()).reindex(top.index))
    assert field.cash_weights.sum() == pytest.approx(9.0) and field.top_weights.sum() == pytest.approx(9.0)


def test_a_blank_cashown_falls_back_to_tffb_and_the_basis_says_so_wherever_it_is_printed():
    edge = _edge(cash=False)
    lines = _lines(edge)
    assert lines.field.cash_source == field_mod.CASH_FROM_TFFB
    assert lines.field_basis == si.CASH_BASIS_TFFB == "double-up field: TFFB own (CashOwn not built)"
    for printed in (lines.note, lines.cash_basis, lines.status):
        assert "TFFB own (CashOwn not built)" in printed
    # a column of blanks and an all-zero column are the same as no column
    for blank in (edge.assign(CashOwn=np.nan), edge.assign(CashOwn=0.0)):
        assert _lines(blank).field.cash_source == field_mod.CASH_FROM_TFFB
    published = _lines(_edge())
    for printed in (published.note, published.cash_basis, published.status):
        assert "double-up field: CashOwn" in printed


def test_without_cashown_the_field_is_exactly_what_it_was_before_this_change():
    edge = _edge(cash=False)
    specs = si.build_specs(edge)
    before = field_mod.build_field(
        specs.values(), si.ownership_by_name(edge), cash_offset=0.6, top_offset=63.2, cash_curve=CURVE
    )
    now = si.slate_field(specs.values(), edge, cash_offset=0.6, top_offset=63.2, cash_curve=CURVE)
    assert np.array_equal(before.cash_weights, now.cash_weights)
    assert np.array_equal(before.top_weights, now.top_weights) and before.cover == now.cover


def test_a_small_slate_keeps_tffbs_slate_ownership_even_with_cashown(monkeypatch):
    monkeypatch.setattr(si.small_slate, "frame_is_small", lambda frame, max_games=None: True)
    edge = _edge()
    lines = _lines(edge)
    assert lines.small and lines.field.cash_source == field_mod.CASH_FROM_TFFB
    assert lines.field_basis == si.CASH_BASIS_SMALL and "small slate" in lines.field_basis
    assert si.cash_ownership_by_name(edge) == {}


def test_the_switch_puts_tffb_back(monkeypatch):
    monkeypatch.setattr(si, "cash_own_enabled", lambda: False)
    lines = _lines(_edge())
    assert lines.field.cash_source == field_mod.CASH_FROM_TFFB
    assert "cash_own_field is off" in lines.field_basis


def test_cash_own_field_is_a_documented_default_on_config_switch(monkeypatch):
    assert C.SimLinesConfig().cash_own_field is True
    assert C.SimLinesConfig(cash_own_field=False).cash_own_field is False
    cfg = C.Config.model_validate(
        {
            "google_sheets": {"sheet_id": "x", "credentials_file": "c.json", "tab_mappings": {}},
            "sim": {"lines": {"cash_own_field": False}},
        }
    )
    monkeypatch.undo()  # the real reader, not the autouse pin
    monkeypatch.setattr(C, "load_config", lambda: cfg)
    assert si.cash_own_enabled() is False

    def none():
        raise C.ConfigError("no config")

    monkeypatch.setattr(C, "load_config", none)
    assert si.cash_own_enabled() is True  # no usable config: on, as the default is


# --- no double conversion ---------------------------------------------------------------------------------


def test_the_double_up_curve_is_not_applied_to_cashown():
    edge = _edge()
    specs = si.build_specs(edge)
    plain = si.slate_field(specs.values(), edge, cash_offset=0.6, top_offset=63.2)
    curved = si.slate_field(specs.values(), edge, cash_offset=0.6, top_offset=63.2, cash_curve=CURVE)
    assert np.array_equal(plain.cash_weights, curved.cash_weights)  # CashOwn: the curve is ignored
    tffb = si.slate_field(
        specs.values(), edge.drop(columns="CashOwn"), cash_offset=0.6, top_offset=63.2, cash_curve=CURVE
    )
    assert not np.allclose(tffb.cash_weights, curved.cash_weights)  # TFFB's still goes through the curve


def test_the_cash_duplicate_estimate_curves_tffb_shares_and_leaves_cashown_alone():
    edge = _edge()
    specs = si.build_specs(edge)
    cash_field = si.slate_field(specs.values(), edge, cash_offset=0.6, top_offset=63.2)
    tffb_field = si.slate_field(
        specs.values(), edge.drop(columns="CashOwn"), cash_offset=0.6, top_offset=63.2
    )
    shares = cash_field.shares("cash")
    assert ls.cash_dup_shares(shares, cash_field, edge) is shares  # already double-up ownership
    tffb_shares = tffb_field.shares("cash")
    converted = ls.cash_dup_shares(tffb_shares, tffb_field, edge.drop(columns="CashOwn"))
    from dfs.sim import dups

    assert converted == dups.double_up_shares(tffb_shares)
    # no field built yet: the edge itself says which it is
    assert ls.cash_dup_shares(shares, None, edge) is shares
    assert ls.cash_dup_shares(tffb_shares, None, edge.drop(columns="CashOwn")) == converted
    assert ls.cash_dup_shares(None, None, edge) is None


def test_ownership_shares_for_the_cash_dup_estimate_follow_the_field(monkeypatch):
    edge = _edge()
    specs = si.build_specs(edge)
    shares = ls.ownership_shares(specs, edge, None, "cash")
    assert shares is not None and sum(shares.values()) == pytest.approx(9.0)
    want = edge.set_index("Name")["CashOwn"]
    some = next(iter(shares))
    assert shares[some] / 9 == pytest.approx(want[some] / want.sum())


# --- Sam's typed ownership wins ---------------------------------------------------------------------------


def test_a_typed_ownership_line_wins_in_the_double_up_field_too():
    edge = _edge()
    name = edge["Name"].iloc[0]
    mine = my_frame.apply(edge, {}, {name: 0.40}).edge
    assert mine.loc[mine["Name"] == name, "Own%"].iloc[0] == pytest.approx(0.40)
    assert mine.loc[mine["Name"] == name, "CashOwn"].iloc[0] == pytest.approx(0.40)
    assert si.cash_ownership_by_name(mine)[name] == pytest.approx(0.40)
    others = mine["Name"] != name
    assert np.array_equal(mine.loc[others, "CashOwn"], edge.loc[others, "CashOwn"])


def test_a_typed_ownership_line_does_not_start_a_cashown_field_that_was_not_built():
    edge = _edge(cash=False).assign(CashOwn=np.nan)
    name = edge["Name"].iloc[0]
    mine = my_frame.apply(edge, {}, {name: 0.40}).edge
    assert not si.has_ownership(si.cash_ownership_by_name(mine))  # one typed cell is not a field
    assert _lines(mine).field.cash_source == field_mod.CASH_FROM_TFFB


# --- the chalk warning ------------------------------------------------------------------------------------


def _chalk_edge():
    return pd.DataFrame(
        {
            "Name": ["A", "B", "C"],
            "Position": ["WR", "RB", "QB"],
            "Team": ["X", "Y", "Z"],
            "Avail": ["", "", ""],
            "Own%": [0.30, 0.10, 0.05],
            "CashOwn": [0.12, 0.45, 0.02],
        }
    )


def test_the_cash_chalk_warning_reads_cashown_where_it_is_published(monkeypatch):
    monkeypatch.setattr(si, "cash_own_enabled", lambda: True)
    edge = _chalk_edge()
    column, bar = cw.cash_column(edge)
    assert (column, bar) == ("CashOwn", cw.CASH_EXPECTED_OWN)
    chalk = cw.missing_chalk(edge, [["C"]], threshold=bar, column=column)
    assert [c.name for c in chalk] == ["B"] and chalk[0].expected
    line = cw.warning_line(chalk, kind="cash")
    assert "B (RB Y, ~45% in a double-up)" in line and "projected" not in line  # no curve on CashOwn
    # without CashOwn it is the old check: projected Own% at the projected bar, through the curve
    blank = edge.drop(columns="CashOwn")
    column, bar = cw.cash_column(blank)
    assert (column, bar) == ("Own%", cw.CASH_PROJECTED_OWN)
    old = cw.missing_chalk(blank, [["C"]], threshold=bar, column=column)
    assert [c.name for c in old] == ["A"] and "projected" in cw.warning_line(old, kind="cash")


# --- a saved calibration belongs to the field it was fitted on --------------------------------------------


def test_the_calibration_file_remembers_its_field_and_an_old_file_reads_as_tffbs(tmp_path):
    cal = du_line.OffsetCalibration(
        offset=1.0, weeks=(4, 5), passes=False, z=0.2, fitted="2026-12-02", field="cashown"
    )
    path = du_line.save_calibration(cal, tmp_path / "du_line.json")
    assert du_line.load_calibration(path) == cal
    old = tmp_path / "old.json"
    old.write_text('{"offset": 9.5, "weeks": [4, 5], "passes": false, "z": -1.5, "fitted": "2026-11-10"}')
    assert du_line.load_calibration(old).field == "tffb"


def test_a_calibration_fitted_on_the_other_field_is_not_applied(monkeypatch):
    on = C.SimLinesConfig(calibrated_cash_offset=True)
    tffb_cal = du_line.OffsetCalibration(
        offset=9.5, weeks=(4, 5, 6), passes=False, z=-1.5, fitted="2026-11-10"
    )
    cash_cal = du_line.OffsetCalibration(
        offset=1.0, weeks=(4, 5, 6), passes=False, z=0.2, fitted="2026-12-02", field="cashown"
    )
    edge = _edge()  # CashOwn published: the field is CashOwn's
    monkeypatch.setattr(du_line, "load_calibration", lambda path=None: tffb_cal)
    stale = _lines(edge, calibrated_cash_offset=True)
    assert stale.display_field is None and stale.shown_field is stale.field  # today's line, said so
    assert "fitted on the TFFB double-up field" in stale.note and "dfs research refresh" in stale.note
    monkeypatch.setattr(du_line, "load_calibration", lambda path=None: cash_cal)
    fresh = si.resolve_lines(edge, si.build_specs(edge), CASH, 190.0, on)
    assert fresh.display_field.cash_offset == 1.0
    # and the other way: a TFFB slate (CashOwn blank) with a CashOwn calibration
    plain = si.resolve_lines(edge.drop(columns="CashOwn"), si.build_specs(edge), CASH, 190.0, on)
    assert plain.display_field is None and "fitted on the CashOwn double-up field" in plain.note


def test_the_cash_band_uses_a_measured_offset_only_from_the_same_field(monkeypatch):
    from dfs import cli

    cal = du_line.OffsetCalibration(offset=9.5, weeks=(4, 5, 6), passes=False, z=-1.5, fitted="2026-11-10")
    monkeypatch.setattr(du_line, "load_calibration", lambda path=None: cal)
    assert cli._du_line_offset("tffb") == (9.5, (4, 5, 6))
    assert cli._du_line_offset("cashown") == (None, ())
    assert cli._du_line_offset() == (9.5, (4, 5, 6))


def test_the_double_up_retro_remembers_which_field_each_week_was_simulated_against(tmp_path):
    from dfs.sim import du_line_retro as r

    frame = pd.DataFrame({"set": ["random"], "names": [("a",)], "week": [4]})
    draws = r.WeekDraws([("a",)], np.zeros((3, 1), dtype=np.float32), np.zeros(3), None, 0.6, "cashown")
    path = tmp_path / "w04.pkl"
    r.save_week(path, frame, draws)
    assert r.load_week(path)[1].cash_source == "cashown"
    import pickle

    old = pickle.loads(path.read_bytes())
    del old["cash_source"]  # a week saved before this change
    path.write_bytes(pickle.dumps(old))
    assert r.load_week(path)[1].cash_source == "tffb"
    assert r.WEEK_CACHE_VERSION >= 5  # a week simulated on the old field is never reused as a CashOwn one
