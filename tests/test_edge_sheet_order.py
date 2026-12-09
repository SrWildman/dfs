"""EdgeRaw's sheet order (`derived.EDGE_SHEET_ORDER`) and the rule that goes with it: every EdgeRaw column
letter and VLOOKUP index comes from the name-to-letter functions, never from `EDGE_COLUMNS.index`."""

import re
from pathlib import Path

import dfs
from dfs import derived
from dfs.derived import (
    EDGE_COLUMNS,
    EDGE_DATA_OFFSET,
    EDGE_SHEET_ORDER,
    ZONE_LABELS,
    edge_last_letter,
    edge_sheet_index,
    edge_sheet_letter,
    edge_vlookup_index,
)
from dfs.sheet_links import LINKED_EDGE_COLUMNS
from dfs.sheet_style import EDGE_COLUMN_GROUPS

SRC = Path(dfs.__file__).parent


def test_the_sheet_order_is_a_permutation_of_the_append_only_frame_order():
    assert sorted(EDGE_SHEET_ORDER) == sorted(EDGE_COLUMNS) and len(set(EDGE_SHEET_ORDER)) == len(
        EDGE_SHEET_ORDER
    )
    assert EDGE_SHEET_ORDER != EDGE_COLUMNS  # the tab has its own designed order
    appended = [
        *derived.EDGE_FINDER_COLUMNS,
        *derived.EDGE_SOURCE_COLUMNS,
        *derived.FIELD_OWN_COLUMNS,
        *derived.ONE_PLACE_COLUMNS,
        *derived.EDGE_ONLY_LABELS,
        derived.VS_PRICE,
    ]
    assert EDGE_COLUMNS[-len(appended) :] == appended  # still append-only


def test_no_code_outside_derived_computes_an_edgeraw_letter_from_edge_columns():
    pattern = re.compile(r"EDGE_COLUMNS\s*\.\s*index\(|len\(\s*EDGE_COLUMNS\s*\)|EDGE_COLUMNS\)\s*-\s*1")
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        if path.name == "derived.py":
            continue
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            if pattern.search(line) and not line.lstrip().startswith("#"):
                offenders.append(f"{path.relative_to(SRC)}:{number}: {line.strip()}")
    assert not offenders, (
        "use derived.edge_sheet_letter / edge_sheet_index / edge_vlookup_index:\n" + "\n".join(offenders)
    )


def test_the_designed_order_pool_name_spine_then_zones_then_hidden_helpers():
    spine = EDGE_SHEET_ORDER[: EDGE_SHEET_ORDER.index("Edge") + 1]
    assert spine[:6] == ["Name", "Position", "Team", "Opp", "Salary", "ProjPts"]
    assert (
        spine.index("CalPts") == spine.index("AggPts") + 1
        and spine.index("Hit3x%") == spine.index("ValAdj") + 1
    )
    assert spine[-4:] == ["Own%", "Avail", "Flags", "Edge"][-4:] or spine[-1] == "Edge"
    assert edge_sheet_letter("Name") == "B" and EDGE_DATA_OFFSET == 1  # Pool is column A
    labels = [*derived.EDGE_ONLY_LABELS[:2], *ZONE_LABELS, derived.OPPORTUNITY_LABEL]
    zones = [EDGE_SHEET_ORDER.index(label) for label in labels]
    assert zones == sorted(zones) and zones[0] > EDGE_SHEET_ORDER.index("Edge")
    # the regroup (2026-10-22): sources, ownership, game, ceiling, movement, weather, usage, opportunity
    assert EDGE_SHEET_ORDER[-len(derived.ALL_PCT_COLUMNS) - 4 :] == [
        "Id",
        "Flag",
        *derived.ALL_PCT_COLUMNS.values(),
        "NameKey",
        derived.VS_PRICE,
    ]  # the hidden helpers, then vs Price, appended last (2026-12-08)
    assert EDGE_SHEET_ORDER.index("Kickoff") == EDGE_SHEET_ORDER.index("GameStart") + 1  # next to its twin
    assert EDGE_SHEET_ORDER.index("DK L5") == EDGE_SHEET_ORDER.index("xFP/G") + 4  # last five beside usage
    assert set(derived.ONE_PLACE_COLUMNS) <= set(EDGE_SHEET_ORDER)
    assert len(derived.ONE_PLACE_COLUMNS) == 16 and "xFP L3" not in EDGE_COLUMNS
    for name in ("Floor", "CeilM", "Bust%"):  # the CEIL group
        assert (
            EDGE_SHEET_ORDER.index("CeilPct")
            < EDGE_SHEET_ORDER.index(name)
            < EDGE_SHEET_ORDER.index("ImpliedMove")
        )
    assert EDGE_SHEET_ORDER.index("xFP/G") > EDGE_SHEET_ORDER.index("Snap%")  # xFP/G in USAGE


def test_the_letter_functions_agree_with_each_other_and_the_vlookup_range():
    assert edge_sheet_index("Name") == 1 and edge_sheet_index("Id") == EDGE_SHEET_ORDER.index("Id") + 1
    assert edge_last_letter() == edge_sheet_letter(EDGE_SHEET_ORDER[-1])
    assert edge_vlookup_index("Name") == 1 and edge_vlookup_index("Position") == 2
    # every linked column sits to the right of Name, so one `EdgeRaw!$B:$<last>` VLOOKUP range reaches it
    assert all(edge_vlookup_index(name) >= 1 for name in LINKED_EDGE_COLUMNS)


def test_each_column_group_is_a_contiguous_run_of_the_sheet_order_with_its_label_just_before():
    for first, last in EDGE_COLUMN_GROUPS:
        i, j = EDGE_SHEET_ORDER.index(first), EDGE_SHEET_ORDER.index(last)
        assert i < j
        everything = {*ZONE_LABELS, *derived.EDGE_ONLY_LABELS}
        assert EDGE_SHEET_ORDER[i - 1] in everything, (first, last)  # a visible label sits outside the fold
        assert not everything & set(EDGE_SHEET_ORDER[i : j + 1])


def test_the_edgeraw_rows_are_written_in_sheet_order_with_pool_first():
    import pandas as pd

    from dfs.sources.edge import EdgeSource

    frame = pd.DataFrame({c: [str(i)] for i, c in enumerate(EDGE_COLUMNS)})
    rows = EdgeSource().to_sheet_rows(frame)
    assert rows[0] == ["Pool", *EDGE_SHEET_ORDER]
    assert rows[1][0] == "" and rows[1][1] == frame["Name"].iloc[0]
    assert rows[1][1 + EDGE_SHEET_ORDER.index("Id")] == frame["Id"].iloc[0]  # values follow their headers


def test_no_hide_unhide_or_group_call_types_a_column_letter():
    """Every `hide_columns` / `group_columns` call gets its letters from a name, a header or a constant.
    A typed letter ("AL", "Q") is the bug slice 5 hit: the columns it
    named moved and the old hide stayed behind.
    ("A" alone is allowed: it means the first column of a tab that has no data columns before it.)"""
    import re
    from pathlib import Path

    call = re.compile(r"(?:hide_columns|group_columns)\((?P<args>[^)]*(?:\([^)]*\)[^)]*)*)\)")
    typed = re.compile(r'"(?!A")[A-Z]{1,2}"')
    offenders = []
    for path in sorted(Path(__file__).resolve().parents[1].glob("src/dfs/*.py")):
        for match in call.finditer(path.read_text()):
            if typed.search(match.group("args")):
                offenders.append(f"{path.name}: {match.group(0)[:80]}")
    assert not offenders, offenders


# EdgeRaw's columns as main had them before value plays (2026-12-08, ddf3f3b): 92 after Pool, last letter CO.
# Frozen: a column added later goes AFTER these, so no letter, linked VLOOKUP index or baked letter moves.
EDGE_SHEET_ORDER_BEFORE_VS_PRICE = (
    "Name",
    "Position",
    "Team",
    "Opp",
    "Salary",
    "ProjPts",
    "AggPts",
    "CalPts",
    "Val",
    "ValAdj",
    "Hit3x%",
    "Boom%",
    "Ceiling",
    "CeilVal",
    "Own%",
    "Avail",
    "Flags",
    "Edge",
    "SRC",
    "SleeperPts",
    "FantasyProsPts",
    "EspnPts",
    "PropPts",
    "OWN",
    "GppOwn",
    "CashOwn",
    "OurOwn",
    "GAME",
    "OverUnder",
    "Spread",
    "GameEnv",
    "Pace",
    "PROE",
    "Expl%",
    "OppPosRank",
    "OppEPA",
    "GameID",
    "TmRank",
    "CEIL",
    "CeilPct",
    "Leverage",
    "OwnStatus",
    "Floor",
    "CeilM",
    "Bust%",
    "MOVE",
    "ImpliedMove",
    "TotMove",
    "SpdMove",
    "GameStart",
    "Kickoff",
    "WX",
    "Stadium",
    "Roof",
    "Wind",
    "USAGE",
    "Snap%",
    "Tgt%",
    "WOPR",
    "Rush%",
    "RZ/G",
    "HVT/G",
    "xFP/G",
    "Snap% L5",
    "Tgt L5",
    "Car L5",
    "DK L5",
    "OPP$",
    "PriceGap",
    "xFP/$",
    "Tgt/$",
    "HVT/$",
    "xFP Szn",
    "xFP trend",
    "xFP Rec%",
    "TPRR~",
    "TPRR~ L3",
    "Id",
    "Flag",
    "ProjPts%ile",
    "AggPts%ile",
    "Ceiling%ile",
    "Val%ile",
    "CeilVal%ile",
    "Tgt%ile",
    "WOPR%ile",
    "Rush%ile",
    "RZ/G%ile",
    "HVT/G%ile",
    "CalPts%ile",
    "xFP/G%ile",
    "NameKey",
)


def test_every_pre_existing_edgeraw_column_keeps_its_letter():
    from dfs.sheets import column_letter

    assert len(EDGE_SHEET_ORDER_BEFORE_VS_PRICE) == 92
    for i, name in enumerate(EDGE_SHEET_ORDER_BEFORE_VS_PRICE):
        assert edge_sheet_letter(name) == column_letter(i + EDGE_DATA_OFFSET), name
    assert edge_sheet_letter("NameKey") == "CO" and edge_sheet_letter("Name") == "B"
    assert EDGE_SHEET_ORDER[: len(EDGE_SHEET_ORDER_BEFORE_VS_PRICE)] == list(EDGE_SHEET_ORDER_BEFORE_VS_PRICE)
    assert EDGE_SHEET_ORDER[-1] == derived.VS_PRICE and edge_sheet_letter(derived.VS_PRICE) == "CP"
