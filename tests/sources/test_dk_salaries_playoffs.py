"""The draft-group picker on the days the Sunday-afternoon rule does not cover (Small slates Tier 2, item 1):
Week 15-17 Saturdays, Christmas and every playoff day, each by its own date, and never a guess.

Every draftgroups payload is hand-made in the shape DraftKings' public list has (the fields the pickers read,
game times in UTC with seven fractional digits): no DraftKings data is fetched or kept. The 2026 season's
calendar: Week 15 Saturday Dec 19, Christmas Friday Dec 25 (Week 16), Wild Card Jan 16-18 2027 (week 19),
Divisional Jan 23-24 (20), Conference Championship Sunday Jan 31 (21), the Super Bowl Sunday Feb 14 (23).
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from dfs import nfl_calendar, slate
from dfs.sources import dk_salaries
from dfs.sources.base import SyncContext
from dfs.sources.dk_salaries import (
    DRAFTGROUPS_URL,
    SALARY_CSV_URL,
    DkSalariesFetchError,
    DkSalariesSource,
    find_main_slate_draft_group,
    pick_main_draft_group,
    pick_slate_draft_group,
    pick_sunday_afternoon,
)

CLASSIC, SHOWDOWN = 21, 96


def _group(group_id, starts, contest_type_id=CLASSIC, state="Upcoming"):
    return {
        "draftGroupId": group_id,
        "draftGroupState": state,
        "contestType": {"sport": "NFL", "contestTypeId": contest_type_id},
        "games": [{"startDate": t} for t in starts],
    }


def _payload(*groups):
    return {"draftGroups": list(groups)}


# -- the regular season --------------------------------------------------------------------------------------

# Week 14 (Sunday Dec 13): eight 1:00 pm and three 4:25 pm games, SNF, then MNF.
W14_EARLY, W14_LATE = "2026-12-13T18:00:00.0000000Z", "2026-12-13T21:25:00.0000000Z"
W14_SNF, W14_MNF = "2026-12-14T01:20:00.0000000Z", "2026-12-15T01:15:00.0000000Z"
REGULAR = _payload(
    _group(7100, [W14_EARLY] * 8 + [W14_LATE] * 3),  # the main slate
    _group(7101, [W14_EARLY] * 8),  # early only
    _group(7102, [W14_EARLY] * 8 + [W14_LATE] * 3 + [W14_SNF, W14_MNF]),  # Sun-Mon
    _group(7103, [W14_SNF], contest_type_id=SHOWDOWN),
)


def test_a_regular_sunday_is_unchanged():
    assert pick_sunday_afternoon(REGULAR) == (7100, 11)
    for week in (1, 14, 17):
        assert pick_main_draft_group(REGULAR, 2026, week) == (7100, 11)


def test_the_regular_sunday_through_the_fetch_matches_the_old_no_argument_pick(httpx_mock):
    httpx_mock.add_response(url=DRAFTGROUPS_URL, json=REGULAR)
    httpx_mock.add_response(url=DRAFTGROUPS_URL, json=REGULAR)
    assert find_main_slate_draft_group(2026, 14) == find_main_slate_draft_group() == 7100


# Week 15's Saturday (Dec 19): 4:30 and 8:00 pm ET; Sunday's main slate beside it.
W15_SAT = ["2026-12-19T21:30:00.0000000Z", "2026-12-20T01:00:00.0000000Z"]
W15_SUN = "2026-12-20T18:00:00.0000000Z"


def test_a_week_15_saturday_takes_its_own_two_games():
    data = _payload(
        _group(7200, W15_SAT),
        _group(7201, W15_SAT + [W15_SUN] * 9),  # Sat-Sun, not the Saturday's
        _group(7202, W15_SAT[:1], contest_type_id=SHOWDOWN),
        _group(7203, [W15_SUN] * 9),
    )
    assert pick_slate_draft_group(data, "sat", 2026, 15) == (7200, 2)
    assert pick_main_draft_group(data, 2026, 15) == (7203, 9)


def test_a_three_game_saturday_beats_its_own_late_pair():
    # Week 17's Saturday (Jan 2 2027): 1:00, 4:30 and 8:15 pm ET
    three = ["2027-01-02T18:00:00.0000000Z", "2027-01-02T21:30:00.0000000Z", "2027-01-03T01:15:00.0000000Z"]
    data = _payload(_group(7300, three), _group(7301, three[1:]))
    assert pick_slate_draft_group(data, "sat", 2026, 17) == (7300, 3)


# Christmas, Friday Dec 25 (Week 16): 1:00, 4:30 and 8:15 pm ET.
CHRISTMAS = ["2026-12-25T18:00:00.0000000Z", "2026-12-25T21:30:00.0000000Z", "2026-12-26T01:15:00.0000000Z"]


def test_christmas_is_the_friday_slate_of_week_16():
    data = _payload(
        _group(7400, CHRISTMAS),
        _group(7401, CHRISTMAS[1:]),
        _group(7402, CHRISTMAS[2:], contest_type_id=SHOWDOWN),
        _group(7403, ["2026-12-27T18:00:00.0000000Z"] * 10),  # Week 16's Sunday
    )
    assert pick_slate_draft_group(data, "fri", 2026, 16) == (7400, 3)
    assert pick_main_draft_group(data, 2026, 16) == (7403, 10)


# -- the playoffs --------------------------------------------------------------------------------------------

WC_SAT = ["2027-01-16T21:30:00.0000000Z", "2027-01-17T01:15:00.0000000Z"]  # 4:30, 8:15 pm ET
WC_SUN = ["2027-01-17T18:00:00.0000000Z", "2027-01-17T21:30:00.0000000Z", "2027-01-18T01:15:00.0000000Z"]
WC_MON = ["2027-01-19T01:15:00.0000000Z"]  # Monday 8:15 pm ET
WILD_CARD = _payload(
    _group(8000, WC_SAT),
    _group(8001, WC_SUN),
    _group(8002, WC_SUN[:2]),  # Sunday early pair
    _group(8003, WC_SAT + WC_SUN + WC_MON),  # Sat-Mon, the whole weekend
    _group(8004, WC_SUN + WC_MON),  # Sun-Mon
    _group(8005, WC_MON, contest_type_id=SHOWDOWN),
    _group(8006, WC_SUN[2:], contest_type_id=SHOWDOWN),
)


def test_wild_card_saturday_and_sunday_take_their_own_day():
    assert pick_slate_draft_group(WILD_CARD, "sat", 2026, 19) == (8000, 2)
    assert pick_main_draft_group(WILD_CARD, 2026, 19) == (8001, 3)


def test_the_sunday_afternoon_rule_would_have_picked_the_early_pair():
    # why the playoffs need their own rule: Wild Card Sunday's 8:15 pm game is not "afternoon"
    assert pick_sunday_afternoon(WILD_CARD) == (8002, 2)


def test_a_one_game_monday_says_there_is_no_classic_slate():
    with pytest.raises(DkSalariesFetchError, match=r"No Classic slate on Monday Jan 18.*Showdown.*1 game"):
        pick_slate_draft_group(WILD_CARD, "mon", 2026, 19)


DIV_SAT = ["2027-01-23T21:30:00.0000000Z", "2027-01-24T01:15:00.0000000Z"]
DIV_SUN = ["2027-01-24T20:00:00.0000000Z", "2027-01-24T23:30:00.0000000Z"]  # 3:00, 6:30 pm ET


def test_divisional_saturday_and_sunday():
    data = _payload(
        _group(8100, DIV_SAT),
        _group(8101, DIV_SUN),
        _group(8102, DIV_SAT + DIV_SUN),  # Sat-Sun
        *(_group(8110 + i, [t], contest_type_id=SHOWDOWN) for i, t in enumerate(DIV_SAT + DIV_SUN)),
    )
    assert pick_slate_draft_group(data, "sat", 2026, 20) == (8100, 2)
    assert pick_main_draft_group(data, 2026, 20) == (8101, 2)


CONF_SUN = ["2027-01-31T20:00:00.0000000Z", "2027-01-31T23:30:00.0000000Z"]


def test_the_conference_championships_are_the_sunday_main_and_no_saturday():
    data = _payload(
        _group(8200, CONF_SUN),
        _group(8201, CONF_SUN[:1], contest_type_id=SHOWDOWN),
        _group(8202, CONF_SUN[1:], contest_type_id=SHOWDOWN),
    )
    assert pick_main_draft_group(data, 2026, 21) == (8200, 2)
    with pytest.raises(DkSalariesFetchError, match="Saturday Jan 30"):
        pick_slate_draft_group(data, "sat", 2026, 21)


def test_the_super_bowl_is_showdown_only_and_says_so():
    data = _payload(_group(8300, ["2027-02-14T23:30:00.0000000Z"], contest_type_id=SHOWDOWN))
    with pytest.raises(DkSalariesFetchError) as err:
        pick_main_draft_group(data, 2026, 23)
    message = str(err.value)
    assert "No Classic slate on Sunday Feb 14" in message and "the main slate of the Super Bowl" in message
    assert "Nothing was picked" in message and "8300 (1 games" in message


# -- never a guess -------------------------------------------------------------------------------------------


def test_two_groups_tied_on_the_day_ask_with_every_candidate():
    data = _payload(_group(8001, WC_SUN), _group(8009, WC_SUN), _group(8000, WC_SAT))
    with pytest.raises(DkSalariesFetchError) as err:
        pick_main_draft_group(data, 2026, 19)
    message = str(err.value)
    assert "More than one Classic draft group fits the main slate of Wild Card" in message
    assert "8001 (3 games" in message and "8009 (3 games" in message and "8000" not in message
    assert "`[draft_groups] main = <id>`" in message


def test_the_answer_wins_and_a_stale_answer_is_ignored():
    data = _payload(_group(8001, WC_SUN), _group(8009, WC_SUN))
    assert pick_main_draft_group(data, 2026, 19, override=8009) == (8009, 3)
    with pytest.raises(DkSalariesFetchError, match="More than one"):
        pick_main_draft_group(data, 2026, 19, override=7100)  # last week's group: not upcoming now
    with pytest.raises(DkSalariesFetchError, match=r"\[draft_groups\] sat = <id>"):
        pick_slate_draft_group(_payload(_group(1, WC_SAT), _group(2, WC_SAT)), "sat", 2026, 19)


def test_a_secondary_slate_tie_asks_too_instead_of_the_higher_id():
    data = _payload(_group(7400, CHRISTMAS), _group(7499, CHRISTMAS))
    with pytest.raises(DkSalariesFetchError, match="7400.*7499"):
        pick_slate_draft_group(data, "fri", 2026, 16)
    assert pick_slate_draft_group(data, "fri", 2026, 16, override=7400) == (7400, 3)


# -- which week a sync is in ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("week", "today", "expected"),
    [
        (18, date(2027, 1, 9), 18),  # week 18's own Saturday
        (18, date(2027, 1, 12), 19),  # Wild Card week's Tuesday
        (18, date(2027, 1, 16), 19),
        (18, date(2027, 1, 24), 20),
        (18, date(2027, 1, 31), 21),
        (18, date(2027, 2, 7), 22),  # the bye
        (18, date(2027, 2, 14), 23),
        (18, date(2027, 3, 1), 18),  # after the season: left as it was
        (12, date(2027, 1, 16), 12),  # a week before 18 never moves
        (1, date(2027, 1, 16), 1),
    ],
)
def test_the_sync_week_follows_the_playoffs_only_from_week_18(week, today, expected):
    assert slate.sync_week(2026, week, today) == expected


def test_the_playoff_weeks_are_named():
    assert nfl_calendar.playoff_week(date(2027, 1, 17), 2026) == 19
    assert nfl_calendar.PLAYOFF_WEEKS[19] == "Wild Card"
    assert nfl_calendar.playoff_week(date(2026, 12, 20), 2026) is None


CSV_BODY = (
    "Position,Name + ID,Name,ID,Roster Position,Salary,Game Info,TeamAbbrev,AvgPointsPerGame,Status\n"
    "QB,Josh Allen (1),Josh Allen,1,QB,7500,MIA@BUF 01/17/2027 01:00PM ET,BUF,24.1,\n"
)


def test_a_wild_card_sunday_sync_fetches_sundays_group(httpx_mock, monkeypatch):
    monkeypatch.setattr(slate, "sync_week", lambda season, week, today=None: 19 if week == 18 else week)
    httpx_mock.add_response(url=DRAFTGROUPS_URL, json=WILD_CARD)
    httpx_mock.add_response(url=re.compile(re.escape(SALARY_CSV_URL) + r".*draftGroupId=8001"), text=CSV_BODY)
    df = DkSalariesSource().fetch(SyncContext(week=18, season=2026))
    assert df.iloc[0]["Name"] == "Josh Allen"


def test_a_wild_card_saturday_sync_fetches_saturdays_group(httpx_mock, monkeypatch):
    monkeypatch.setattr(slate, "sync_week", lambda season, week, today=None: 19 if week == 18 else week)
    httpx_mock.add_response(url=DRAFTGROUPS_URL, json=WILD_CARD)
    httpx_mock.add_response(url=re.compile(re.escape(SALARY_CSV_URL) + r".*draftGroupId=8000"), text=CSV_BODY)
    with slate.active("sat"):
        df = DkSalariesSource().fetch(SyncContext(week=18, season=2026))
    assert len(df) == 1


def test_the_configured_answer_is_read_by_slate_key(monkeypatch):
    from types import SimpleNamespace

    import dfs.config

    cfg = SimpleNamespace(draft_groups={"main": 8001, "sat": 8000})
    monkeypatch.setattr(dfs.config, "load_base_config", lambda: cfg)
    assert dk_salaries.configured_draft_group("sat") == 8000
    assert dk_salaries.configured_draft_group("fri") is None


def test_an_unknown_draft_groups_key_is_refused():
    from pydantic import ValidationError

    from dfs.config import Config

    base = {"google_sheets": {"sheet_id": "x", "credentials_file": "c.json", "tab_mappings": {"edge": "E"}}}
    assert Config.model_validate({**base, "draft_groups": {"main": 1, "sat": 2}}).draft_groups["sat"] == 2
    with pytest.raises(ValidationError, match="draft_groups"):
        Config.model_validate({**base, "draft_groups": {"sun": 1}})
