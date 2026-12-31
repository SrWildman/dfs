"""The history bench: its lineup search against an integer program, no lookahead in the candidates, and the
two archives read into one frame. No network, no saved history."""

import json

import numpy as np
import pandas as pd
import pytest

from dfs.research import history_bench as bench


def _pool(seed: int, sizes=(6, 14, 18, 8, 6)) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for position, n in zip(bench.POSITIONS, sizes, strict=True):
        for i in range(n):
            salary = int(rng.integers(25, 90)) * 100
            rows.append((f"{position}{i}", position, salary, round(salary / 420 + rng.normal(0, 3), 2)))
    pool = pd.DataFrame(rows, columns=["Name", "Position", "Salary", "x"])
    return pool[pool["x"] > 0].reset_index(drop=True)


def _by_integer_program(pool: pd.DataFrame, k: int) -> list[float]:
    """The same `k` lineups' points, from HiGHS on the whole pool: the independent referee."""
    from scipy.optimize import Bounds, LinearConstraint, milp

    limits = {"QB": (1, 1), "RB": (2, 3), "WR": (3, 4), "TE": (1, 2), "DST": (1, 1)}
    rows = [pool["Salary"].to_numpy(float), np.ones(len(pool))]
    low, high = [0, 9], [bench.SALARY_CAP, 9]
    for position, (least, most) in limits.items():
        rows.append((pool["Position"] == position).to_numpy(float))
        low.append(least)
        high.append(most)
    out = []
    for _ in range(k):
        found = milp(
            -pool["x"].to_numpy(),
            constraints=LinearConstraint(np.array(rows), low, high),
            integrality=np.ones(len(pool)),
            bounds=Bounds(0, 1),
            options={"mip_rel_gap": 0.0},
        )
        out.append(-found.fun)
        rows.append((found.x > 0.5).astype(float))
        low.append(0)
        high.append(bench.MAX_SHARED)
    return out


@pytest.mark.parametrize("seed", range(4))
def test_the_best_lineups_are_the_integer_programs(seed):
    pool = _pool(seed)
    found = bench.best_lineups(pool, "x", 3)
    assert [pool.loc[r, "x"].sum() for r in found] == pytest.approx(_by_integer_program(pool, 3), abs=1e-6)


def test_every_lineup_is_legal_and_they_differ_by_two_players():
    pool = _pool(11)
    found = bench.best_lineups(pool, "x", 10)
    assert len(found) == 10
    for i, rows in enumerate(found):
        counts = pool.loc[rows, "Position"].value_counts().to_dict()
        assert len(set(rows)) == 9 and pool.loc[rows, "Salary"].sum() <= bench.SALARY_CAP
        assert (counts["QB"], counts["DST"]) == (1, 1)
        assert {p: counts[p] for p in ("RB", "WR", "TE")} in list(bench.SHAPES)
        assert all(len(set(rows) & set(other)) <= bench.MAX_SHARED for other in found[:i])
    points = [pool.loc[r, "x"].sum() for r in found]
    assert points == sorted(points, reverse=True)


def test_a_pool_that_cannot_fill_a_lineup_gives_none_and_a_tiny_one_gives_what_it_has():
    pool = _pool(3)
    assert bench.best_lineups(pool[pool["Position"] != "DST"], "x", 2) == []
    tiny = pd.DataFrame(
        {
            "Position": ["QB", "RB", "RB", "WR", "WR", "WR", "WR", "TE", "DST"],
            "Salary": [5000] * 9,
            "x": [10.0] * 9,
        }
    )
    assert bench.best_lineups(tiny, "x", 5) == [list(range(9))]


def _frame(seasons=(2018, 2019), weeks=(1, 2, 3)) -> pd.DataFrame:
    parts = []
    for s in seasons:
        for w in weeks:
            part = _pool(s + w).rename(columns={"x": bench.BASE})
            part["pts"] = part[bench.BASE] + np.random.default_rng(w).normal(0, 5, len(part))
            parts.append(part.assign(season=s, week=w, implied=22.0, total=44.0, spread=0.0, home=1.0))
    return pd.concat(parts, ignore_index=True)


def test_the_in_season_candidate_never_sees_its_own_week_or_a_later_one():
    frame = _frame()
    before = bench.CANDIDATES["cells"][1](frame)
    changed = frame.copy()
    late = (changed["season"] == 2019) & (changed["week"] >= 2)
    changed.loc[late, "pts"] += 500
    after = bench.CANDIDATES["cells"][1](changed)
    through = ~((frame["season"] == 2019) & (frame["week"] == 3))
    pd.testing.assert_series_equal(before[through], after[through])
    assert not np.allclose(before[~through], after[~through])
    first = frame["week"] == 1  # nothing earlier in the season: the base itself
    assert np.allclose(before[first], frame.loc[first, bench.BASE])


@pytest.mark.parametrize("name", ["cells pooled", "salary", "salary + vegas"])
def test_the_pooled_candidates_never_see_their_own_season(name):
    frame = _frame()
    before = bench.CANDIDATES[name][1](frame)
    changed = frame.copy()
    changed.loc[changed["season"] == 2019, "pts"] += 500
    after = bench.CANDIDATES[name][1](changed)
    own = frame["season"] == 2019
    pd.testing.assert_series_equal(before[own], after[own])
    assert not np.allclose(before[~own], after[~own])


def test_compare_reads_the_gain_in_lineup_points_with_the_slate_as_the_unit():
    frame = _frame()
    frame["same"] = frame[bench.BASE]
    frame["known"] = frame["pts"].clip(lower=0.01)  # the answer itself: it must win every slate
    out = bench.compare(frame, ["same", "known"], k=2, workers=1).set_index("candidate")
    assert out.loc["same", "gain"] == 0 and out.loc["same", "sq err gain"] == 0
    assert out.loc["known", "ahead"] == 1 and out.loc["known", "gain"] > 5
    assert out.loc["known", "slates"] == 6


def test_a_salary_file_reads_names_teams_and_defenses(tmp_path):
    path = tmp_path / "2018_3.txt"
    path.write_text(
        "3;2018;1;Mahomes II, Patrick;QB;kan;h;sfo;30.1;6900\n"
        "3;2018;2;Kansas City;Def;kan;h;sfo;4;2500\n"
        "3;2018;3;Nobody, Free;WR;sfo;a;kan;2;\n"
    )
    out = bench.read_salaries(path)
    assert list(out["Position"]) == ["QB", "DST"] and list(out["team"]) == ["KC", "KC"]
    assert out["key"].iloc[1] == "KC" and "mahomes" in out["key"].iloc[0]
    assert list(out["pts"]) == [30.1, 4.0]


def test_a_sleeper_record_without_a_real_projection_is_left_out_not_zero(tmp_path):
    def record(last, stats, position="WR"):
        player = {"first_name": "A", "last_name": last, "position": position}
        return {"player": player, "team": "KC", "stats": stats}

    path = tmp_path / "2019_4.json"
    path.write_text(
        json.dumps(
            [
                record("Real", {"rec": 5.0, "rec_yd": 60.0, "rec_td": 0.5}),
                record("Ranked", {"adp_dd_ppr": 40.0}),
                record("Kicker", {"fgm": 2.0}, "K"),
            ]
        )
    )
    out = bench.read_sleeper(path)
    assert len(out) == 1 and out["season"].iloc[0] == 2019 and out["week"].iloc[0] == 4
    assert out[bench.BASE].iloc[0] == pytest.approx(14.0, abs=0.5)  # 5 + 6 + 3, and a trace of yardage bonus


def test_fetch_downloads_only_what_is_missing_and_replaces_nothing(tmp_path, monkeypatch):
    import httpx

    monkeypatch.setattr(bench, "weeks_of", lambda season: range(1, 3))
    monkeypatch.setattr(bench.time, "sleep", lambda s: None)
    (tmp_path / "sleeper").mkdir()
    (tmp_path / "sleeper" / "2018_1.json").write_text("mine")
    asked = []

    class Answer:
        text = "<html>\n1;2018;a\n2;2018;b\n</html>"

        def raise_for_status(self):
            return None

    monkeypatch.setattr(httpx, "get", lambda url, **kw: asked.append(url) or Answer())
    assert bench.fetch(tmp_path, [2018], say=lambda m: None) == 3 == len(asked)
    assert (tmp_path / "sleeper" / "2018_1.json").read_text() == "mine"
    assert (tmp_path / "dk_salaries" / "2018_2.txt").read_text() == "2;2018;b"


def test_a_missing_history_says_how_to_get_it(tmp_path):
    with pytest.raises(FileNotFoundError, match="--fetch"):
        bench.load(tmp_path)
