"""Find (`week_next/static/find.js`, `places.js`): he never types the exact title, so many ways of saying one
thing have to reach it. Run in node, on the real scripts."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from dfs.week_next import page

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")
STATIC = Path(page.__file__).parent / "static"

WAYS = {
    "Cash core": [
        "cash core",
        "cashcore",
        "the cash core",
        "cash cor",
        "core",
        "show me the models cash core",
    ],
    "GPP targets, under-owned, over-owned": [
        "gpp targets",
        "gpp",
        "tournament picks",
        "gpp plays",
        "leverage plays",
        "under owned",
    ],
    "Signals": ["signals", "signal", "model signals", "salary drops", "flags"],
    "Who is out": [
        "who is out",
        "whos out",
        "injuries",
        "injury report",
        "hurt",
        "injurys",
        "out",
        "news",
        "inactives",
    ],
    "Bankroll": [
        "bankroll",
        "bank roll",
        "bankrol",
        "money",
        "my balance",
        "wheres my bankroll",
        "how much money do i have",
    ],
    "Color Wars": ["color wars", "colour wars", "colorwars", "color war"],
    "Games": ["games", "vegas lines", "odds", "weather", "wind", "over under", "totals", "gmaes"],
    "Stacks": ["stacks", "stack", "stacking", "bring back"],
    "Value against ownership": ["map", "scatter", "value vs ownership", "chart"],
    "Ownership": ["ownership", "owned", "chalk", "most popular", "ownrship"],
    "Chalk you don\u2019t have": ["missing chalk", "chalk not in my pool", "chalk i dont have"],
    "Which contests pay you": [
        "contests",
        "head to head",
        "h2h",
        "winning lineups",
        "which contests should i enter",
    ],
    "How last week went": ["last week", "results", "how did i do last week", "close", "recap"],
    "What each number means": ["glossary", "what does boom mean", "help", "definitions", "wopr"],
    "Where the data came from": ["sources", "data sources", "when did it sync", "stale"],
    "Commands": ["commands", "run", "run a command", "actions"],
    "Season-long leagues": ["leagues", "season long", "trades", "fantasy leagues", "sleeper"],
    "Lock and your lineups": ["lock", "late swap", "my lineups", "swaps"],
    "Team usage": ["team usage", "snap share", "usage"],
    "Likely lineups and your rules": ["rules", "my rules", "builder", "optimizer", "exposure"],
    "Every number, in a table": ["table", "spreadsheet", "stats", "all the stats"],
    "Our projection against the sources": [
        "projections",
        "compare projections",
        "our model vs the sources",
        "espn",
    ],
    "Who moved in the last sync": ["who moved", "movers", "what changed"],
    "Suggested starting pool": ["suggested", "suggested pool", "starting pool", "who should i play"],
    "FLEX": ["flex"],
    "Workload": ["workload", "touches", "targets", "carries"],
}


def run(body: str, given: object) -> object:
    code = "".join((STATIC / name).read_text() for name in ("find.js", "places.js"))
    script = f"{code}\nconst given = {json.dumps(given)};\nconsole.log(JSON.stringify({body}));"
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def test_many_ways_of_saying_it_reach_the_right_page():
    asks = [(title, said) for title, ways in WAYS.items() for said in ways]
    got = run("given.map(([, q]) => places(gist(heard(q))).slice(0, 2).map((z) => z.title))", asks)
    lost = [f"{said!r} -> {hits}" for (title, said), hits in zip(asks, got, strict=True) if title not in hits]
    assert lost == []


def test_every_place_is_found_by_its_own_title():
    got = run("SPOTS.map((z) => [z.title, places(gist(heard(z.title)))[0].title])", None)
    assert [pair for pair in got if pair[0] != pair[1]] == []


@pytest.mark.parametrize(
    ("said", "title", "set_"),
    [
        ("cheap receivers", "Receivers, under $4,000", {"pos": "WR", "price": ["under $4,000", 0, 3999]}),
        ("show me cheap recievers", "Receivers, under $4,000", {"pos": "WR"}),
        (
            "expensive RBs in my cash pool",
            "Running backs, $7,000 and up, in your cash pool",
            {"pos": "RB", "f": "my cash pool", "field": "cash"},
        ),
        ("WRs under $5k", "Receivers, under $5,000", {"price": ["under $5,000", 0, 4999]}),
        ("tight ends over 6,500", "Tight ends, $6,500 and up", {"price": ["$6,500 and up", 6500, 99999]}),
        ("running backs not in my pool", "Running backs, not in your pool", {"f": "players not in my pool"}),
        ("qbs under 5.5k", "Quarterbacks, under $5,500", {"price": ["under $5,500", 0, 5499]}),
        ("wrs less than 5k", "Receivers, under $5,000", {"price": ["under $5,000", 0, 4999]}),
        ("wrs 5k", "Receivers, $5,000 to $5,900", {"price": ["$5,000 to $5,900", 5000, 5900]}),
        ("cheap qbs", "Quarterbacks, under $5,000", {"price": ["under $5,000", 0, 4999]}),
        ("rbs up to $6k", "Running backs, $6,000 and under", {"price": ["$6,000 and under", 0, 6000]}),
        ("tes at least 4.5k", "Tight ends, $4,500 and up", {"price": ["$4,500 and up", 4500, 99999]}),
        ("wr 4000 or less", "Receivers, $4,000 and under", {"price": ["$4,000 and under", 0, 4000]}),
        ("wr no more than 5k", "Receivers, $5,000 and under", {"price": ["$5,000 and under", 0, 5000]}),
        ("players i dont have", "Everyone, not in your pool", {"f": "players not in my pool"}),
        ("which defense should i play", "Defenses", {"pos": "DST"}),
        ("easiest matchups for wr", "Receivers", {"pos": "WR", "by": "matchup"}),
        ("quarterback upside", "Quarterbacks", {"pos": "QB", "by": "boom"}),
        ("injured rbs", "Running backs, questionable or missed practice", {"f": "injury questions"}),
        ("most owned rbs", "Running backs, most owned first", {"view": "Ownership", "pos": "RB"}),
        (
            "who is chalk in cash",
            "Everyone, most owned in cash first",
            {"view": "Ownership", "field": "cash"},
        ),
        ("gpp ownership", "Everyone, most owned in GPPs first", {"view": "Ownership", "field": "GPP"}),
        ("low owned receivers", "Receivers, value against ownership", {"view": "Map", "pos": "WR"}),
        ("sleepers", "Everyone, value against ownership", {"view": "Map"}),
        ("who should i start at te", "Tight ends", {"pos": "TE"}),
        ("wr 4000-5000", "Receivers, $4,000 to $5,000", {"price": ["$4,000 to $5,000", 4000, 5000]}),
        ("wrs between 4k and 5k", "Receivers, $4,000 to $5,000", {"price": ["$4,000 to $5,000", 4000, 5000]}),
    ],
)
def test_a_list_asked_for_in_words_sets_the_filters_and_says_what_it_shows(said, title, set_):
    got = run("asked(gist(heard(given)))", said)
    assert got["title"] == title
    assert got["set"] | set_ == got["set"]


def test_a_list_is_made_only_when_every_word_was_understood():
    for said in (
        "jeanty",
        "cheap jeanty",
        "stacks",
        "bankroll",
        "receivers from ohio",
        "wrs under 55k",
        "waller",
        "right",
    ):
        assert run("asked(gist(heard(given)))", said) is None, said


def test_a_name_half_remembered_and_initials_are_recognised():
    pairs = [["jeanti", "jeanty"], ["mccafery", "mccaffrey"], ["njigba", "nijgba"]]
    assert all(v >= 0.5 for v in run("given.map(([a, b]) => fits(a, b))", pairs))
    assert run("fits('cook', 'love')", None) == 0
    names = ["Christian McCaffrey", "Jaxon Smith-Njigba", "Amon-Ra St. Brown"]
    assert run("given.map(initials)", names) == ["cmc", "jsn", "arsb"]
