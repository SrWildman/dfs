"""Build's Models view: each of the tool's own lists, in one place, with why a player is on it."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from dfs import salary_watch, week_inputs
from dfs.week_next import board, models


def row(name, pos="RB", team="SF", **more):
    base = {"Id": name, "Name": name, "Position": pos, "Team": team, "Opp": "PHI", "Salary": "5000"}
    return {**base, "CalPts": "12", "ProjPts": "12", **{k: str(v) for k, v in more.items()}}


@pytest.fixture
def inputs(tmp_path):
    def make(edge, **saved):
        inp = week_inputs.gather(2026, 9, datetime(2026, 11, 6, 15, tzinfo=UTC), tmp_path)
        inp.edge = edge
        for name, value in saved.items():
            setattr(inp, name, value)
        return inp

    return make


def lists(inp, kind):
    return {part["k"]: part for part in models.payload(inp, inp.edge, board._words)[kind]}


def test_the_last_builds_core_and_its_open_spots_lead_the_cash_side(inputs):
    edge = [row("Ann Back"), row("Bo Back"), row("Cy End", "TE"), row("Di End", "TE")]
    core = {
        "near": 139,
        "core_share": 0.7,
        "core": [{"id": "Bo Back", "in": 99, "of": 139}, {"id": "Ann Back", "in": 138, "of": 139}],
        "open": [
            {"slot": "TE", "default": {"id": "Cy End"}, "alternatives": [{"id": "Di End"}]},
            {"slot": "FLEX", "default": {"id": "Di End"}, "alternatives": []},
        ],
    }
    got = lists(inputs(edge, cash_core=core), "cash")
    assert [r[:2] for r in got["core"]["rows"]] == [
        ["Ann Back", "in 138 of 139"],
        ["Bo Back", "in 99 of 139"],
    ]
    # his position already says the spot, so only another one is named
    assert [r[1] for r in got["open"]["rows"]] == ["the build\u2019s pick", "", "FLEX, the build\u2019s pick"]


def test_a_call_is_listed_with_its_reason_in_plain_words(inputs):
    edge = [row("Ann Back"), row("Bo Back")]
    calls = {
        "trust": "Not proven",
        "calls": [
            {
                "name": "Ann Back",
                "team": "SF",
                "cash": "AVOID",
                "cash_score": -1,
                "gpp": "LEVERAGE",
                "gpp_score": 1,
            }
            | {"cash_reason": "Costs 3.7 points of Cash % against Bo Back ($6,100) at the same price."}
            | {"gpp_reason": "Under-owned for his ceiling: 2% owned, in 9% of simulated top-1% lineups."},
            {"name": "Gone Guy", "team": "SF", "cash": "CORE", "gpp": "FADE"},  # not on the slate any more
        ],
    }
    inp = inputs(edge, calls=calls)
    cash, gpp = lists(inp, "cash"), lists(inp, "gpp")
    assert cash["avoid"]["rows"] == [
        ["Ann Back", "", "For the price, Bo Back ($6,100) has a cash chance 3.7 points better."]
    ]
    assert cash["avoid"]["np"] is True
    assert "the best lineups we simulated" in gpp["leverage"]["rows"][0][2]
    assert "fade" not in gpp and "plays" not in cash


def test_every_signal_says_what_it_means_and_salary_drops_are_listed(inputs):
    edge = [row("Ann Back", Edge="USAGE\u2191 | INJ+"), row("Bo Back", Edge="USAGE\u2191", CalPts="2")]

    before = {salary_watch.key("Ann Back", "SF"): 5900.0, salary_watch.key("Bo Back", "SF"): 5000.0}
    got = lists(inputs(edge, salary_prev=before), "signals")
    assert set(got) == {"USAGE\u2191", "INJ+", "salary"}
    assert all(part["s"] for part in got.values())
    assert [r[0] for r in got["USAGE\u2191"]["rows"]] == ["Ann Back"]  # too few points to matter
    assert got["salary"]["rows"] == [["Ann Back", "was $5,900", ""]]


def test_with_nothing_synced_there_are_no_lists(inputs):
    assert models.payload(inputs([]), [], board._words) == {
        "cash": [],
        "gpp": [],
        "signals": [],
        "was": False,
    }


def test_a_sign_that_rests_on_weaker_evidence_says_so_and_comes_after_the_firm_ones(inputs):
    edge = [row("Ann Back", Edge="Proj \u25b2?", CalPts="20"), row("Bo Back", Edge="Proj \u25b2", CalPts="9")]
    got = lists(inputs(edge), "signals")["Proj \u25b2"]["rows"]
    assert got == [["Bo Back", "", ""], ["Ann Back", "weaker sign", ""]]


@pytest.mark.parametrize(
    ("was", "now"),
    [
        (
            "FADE\u2193 (67% hit, -2.5 pts) applied; now costs 3.1 points of Cash % against Cy End ($4,000).",
            "Less 2.5 points for scoring above his usage. For the price, Cy End ($4,000) has a cash chance"
            " 3.1 points better.",
        ),
        (
            "FADE\u2193 (67% hit, -2.0 pts) applied; now 1.0 points of Cash % behind Cy End ($4,000):"
            " NEUTRAL on what is left.",
            "Less 2.0 points for scoring above his usage. For the price, Cy End ($4,000) has a cash chance"
            " 1.0 points better: neither a core play nor a fade.",
        ),
        (
            "FADE\u2193 (67% hit, -2.5 pts) applied; still beats his price alternatives by 2.1 points of"
            " Cash %: PLAY on what is left.",
            "Less 2.5 points for scoring above his usage; still 2.1 points of cash chance better than anyone"
            " at his price: still a play.",
        ),
        (
            "Double-up chalk: 53% owned and no clearly better RB at his price (he beats the best non-chalk"
            " alternative, Bo Back ($7,400), by 3.1 points).",
            "Double-up chalk: 53% owned and no clearly better RB at his price (he beats the best non-chalk"
            " alternative, Bo Back ($7,400), by 3.1 points of cash chance).",
        ),
    ],
)
def test_a_reason_keeps_its_meaning_in_plain_words(was, now):
    assert board._words(was) == now
