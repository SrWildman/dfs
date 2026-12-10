"""kickoff.py: TFFB's GameStart is Eastern wall-clock time labelled "Z"."""

from datetime import UTC, datetime

import pandas as pd

from dfs.kickoff import format_et, games_state, kickoff_label, kickoff_utc, parse_kickoff


def test_edt_and_est_kickoffs_convert_to_the_right_utc_instant():
    got = kickoff_utc(pd.Series(["2026-09-20T16:05:00Z", "2026-12-06T13:00:00Z", None, "garbage"]))
    assert got.iloc[0] == pd.Timestamp("2026-09-20 20:05", tz="UTC")  # 4:05 pm EDT
    assert got.iloc[1] == pd.Timestamp("2026-12-06 18:00", tz="UTC")  # 1:00 pm EST
    assert pd.isna(got.iloc[2]) and pd.isna(got.iloc[3])


def test_the_labelled_z_is_not_trusted_as_utc():
    # nflverse publishes this kickoff as 16:05 Eastern; TFFB's string matches it digit for digit.
    assert parse_kickoff("2026-09-20T16:05:00Z") != datetime(2026, 9, 20, 16, 5, tzinfo=UTC)
    assert parse_kickoff("2026-09-20T16:05:00Z") == datetime(2026, 9, 20, 20, 5, tzinfo=UTC)


def test_parse_kickoff_returns_none_for_blank_missing_or_unparseable():
    assert parse_kickoff(None) is None
    assert parse_kickoff(float("nan")) is None
    assert parse_kickoff("  ") is None
    assert parse_kickoff("soon") is None


def test_games_state_started_and_finished_use_real_kickoff_times():
    starts = pd.Series(["2026-09-14T13:00:00Z", "2026-09-14T20:20:00Z"])  # 1 pm ET and 8:20 pm ET
    hours = 3.5
    assert games_state(starts, datetime(2026, 9, 14, 16, 30, tzinfo=UTC), hours) == (
        False,
        False,
    )  # 12:30 pm ET
    assert games_state(starts, datetime(2026, 9, 14, 17, 30, tzinfo=UTC), hours) == (
        True,
        False,
    )  # 1:30 pm ET
    # The last kickoff is 8:20 pm ET = 00:20 UTC; +3.5 h = 03:50 UTC.
    assert games_state(starts, datetime(2026, 9, 15, 3, 0, tzinfo=UTC), hours) == (True, False)
    assert games_state(starts, datetime(2026, 9, 15, 4, 0, tzinfo=UTC), hours) == (True, True)


def test_games_state_with_nothing_parseable_is_not_started_and_not_finished():
    assert games_state(pd.Series([None, "x"]), datetime(2026, 9, 14, 20, 0, tzinfo=UTC), 3.5) == (
        False,
        False,
    )


def test_format_et_writes_an_instant_in_eastern_wall_clock_time():
    assert format_et(datetime(2026, 10, 8, 2, 46, tzinfo=UTC)) == "Wed 10:46 pm ET"  # EDT, UTC-4
    assert format_et(datetime(2026, 12, 6, 18, 0, tzinfo=UTC), suffix=False) == "Sun 1:00 pm"  # EST, UTC-5
    assert (
        format_et(datetime(2026, 10, 11, 4, 5, tzinfo=UTC)) == "Sun 12:05 am ET"
    )  # midnight hour is 12, not 0


def test_kickoff_label_formats_tffbs_eastern_string_as_written_never_converting_it():
    assert kickoff_label("2026-10-11T13:00:00Z") == "Sun 1:00 pm"  # the "Z" is a lie: this is 1 pm Eastern
    assert kickoff_label("2026-10-11T20:20:00Z") == "Sun 8:20 pm"
    assert kickoff_label("") == "" and kickoff_label(None) == "" and kickoff_label("garbage") == ""


def test_a_kickoff_string_is_converted_once_however_often_it_is_asked_for(monkeypatch):
    from dfs import kickoff

    kickoff._parse_text.cache_clear()
    calls = []
    real = kickoff.kickoff_utc
    monkeypatch.setattr(kickoff, "kickoff_utc", lambda v: calls.append(1) or real(v))
    asked = ["2026-12-13T13:00:00Z", "2026-12-13T16:25:00Z", "garbage", ""] * 500
    got = [kickoff.parse_kickoff(v) for v in asked]
    assert len(calls) == 3  # one per string that is not blank
    assert (
        got[:4]
        == got[4:8]
        == [
            datetime(2026, 12, 13, 18, 0, tzinfo=UTC),
            datetime(2026, 12, 13, 21, 25, tzinfo=UTC),
            None,
            None,
        ]
    )
    kickoff._parse_text.cache_clear()


def test_a_remembered_kickoff_matches_the_column_conversion_across_the_clock_change():
    strings = ["2026-10-31T13:00:00Z", "2026-11-01T13:00:00Z", "2026-11-01T01:30:00Z", "2026-03-08T02:30:00Z"]
    for text, real in zip(strings, kickoff_utc(pd.Series(strings)), strict=True):
        assert parse_kickoff(text) == (None if pd.isna(real) else real.to_pydatetime())
