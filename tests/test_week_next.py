"""The redesigned page's shell (`dfs.week_next`): its payload, its two routes and their locks. The browser
half is `tests/test_week_next_browser.py`."""

from __future__ import annotations

import http.client
import json
import re
import threading
from datetime import UTC, datetime, timedelta

import pytest
from test_week_plays import row

from dfs import week_inputs, week_jobs, week_server, week_writes
from dfs.news_context import Fact
from dfs.week_next import data, page, teams

NOW = datetime(2026, 11, 7, 15, 0, tzinfo=UTC)
TOKEN = "tok-" + "x" * 20


def rows():
    back = row("Lead Back", "RB", "SF", "PHI", 8000, 10.9, CashOwn="0.12", GppOwn="0.041", Avail="OUT")
    next_up = row("Next Up", "RB", "SF", "PHI", 5000, 15.3, CashOwn="", GppOwn="0")
    next_up["vs Price"], back["vs Price"] = "8.04", "-7.9"
    return [back, next_up, row("Big Arm", "QB", "DET", "CHI", 6300, 19.6)]


def inputs(tmp_path, **kw):
    base = {"season": 2026, "week": 9, "now": NOW, "data_dir": tmp_path, "edge": rows()}
    return week_inputs.WeekInputs(**{**base, **kw})


def find(payload, name):
    return next(p for p in payload["players"] if p["name"] == name)


def test_a_player_carries_his_numbers_as_the_page_shows_them(tmp_path):
    out = data.payload(inputs(tmp_path))
    p = find(out, "Next Up")
    assert (p["salary"], p["points"], p["value"]) == (5000, 15.3, 8.0)
    assert p["own"]["cash"] is None and p["own"]["gpp"] == 0  # not published is not the same as nobody
    own = find(out, "Lead Back")["own"]
    assert (own["cash"], own["gpp"]) == (12.0, 4.1)
    assert [x["name"] for x in out["players"]] == ["Big Arm", "Next Up", "Lead Back"]  # best projection first
    json.dumps(out, allow_nan=False)  # plain JSON: no NaN reaches the page


def test_the_pool_comes_from_the_sheet_when_it_was_read_and_says_so(tmp_path):
    inp = inputs(tmp_path, pool={"Next Up": "Cash"})
    pid = find(data.payload(inp), "Next Up")["id"]
    saved = data.payload(inp)
    assert find(saved, "Next Up")["pool"] == "Cash" and saved["sheet"]["read"] is False
    live = data.payload(inp, week_writes.LiveSheet(pool={pid: "Both"}, title="Week 9"))
    assert find(live, "Next Up")["pool"] == "Both" and live["sheet"]["read"] is True
    broken = data.payload(inp, week_writes.LiveSheet(title="Week 9", error="timed out"))
    assert find(broken, "Next Up")["pool"] == "Cash" and broken["sheet"]["error"] == "timed out"


def test_ranges_and_statuses_come_from_their_own_columns(tmp_path):
    edge = rows()
    edge[2].update({"Floor": "11.4", "CeilM": "29.6"})
    p = find(data.payload(inputs(tmp_path, edge=edge)), "Big Arm")
    assert (p["floor"], p["ceiling"]) == (11.4, 29.6)
    assert find(data.payload(inputs(tmp_path)), "Lead Back")["status"] == "OUT"


def test_a_closed_sheet_says_what_to_do_and_changes_once_the_new_week_exists(tmp_path):
    inp = inputs(tmp_path, closed_weeks=[9], sheet_title="Week 9")
    sheet = week_writes.LiveSheet(title="Week 9")
    said = data.payload(inp, sheet)["sheet"]
    assert said["closed"] is True and "Start the new week" in said["says"]
    moved = data.payload(inputs(tmp_path, closed_weeks=[9], sheet_title="Week 10"), sheet)["sheet"]
    assert "run dfs week serve again to work on Week 10" in moved["says"]
    fine = data.payload(inputs(tmp_path, closed_weeks=[8], sheet_title="Week 9"), sheet)["sheet"]
    assert fine["closed"] is False and fine["says"] == "" and fine["read_at"]


def test_a_past_week_nobody_closed_is_a_note_with_its_phrase(tmp_path):
    notes = data.payload(inputs(tmp_path, never_closed=[8]))["stale"]
    assert notes[0]["fix"] == "close the week" and "Week 8 is not closed yet" in notes[0]["text"]
    assert (
        "Weeks 5, 8 were never closed"
        in data.payload(inputs(tmp_path, never_closed=[5, 8]))["stale"][0]["text"]
    )


def test_a_secondary_slates_page_says_which_slate_it_is(tmp_path, monkeypatch):
    html = page.render(week=9, token="t", nonce="n", read_only=True)
    assert "<title>Week 9</title>" in html
    monkeypatch.setattr(data.slate, "is_main", lambda: False)
    monkeypatch.setattr(data.slate, "current", lambda: "thu")
    html = page.render(week=9, token="t", nonce="n", read_only=True)
    assert "<title>Week 9, Thursday slate</title>" in html and "<h1>Week 9, Thursday slate</h1>" in html
    assert data.payload(inputs(tmp_path))["slate"] == "Thursday slate"


def test_who_is_out_leads_with_his_own_players_and_colours_each_line(tmp_path):
    lines = ["Lead Back out (78% of snaps)", "Arm may miss", "Next Up: Lead target: 24% of SF's targets"]
    inp = inputs(
        tmp_path, pool={"Lead Back": "Cash", "Next Up": "GPP"}, team_news={"SF": lines, "KC": ["x out"]}
    )
    out = data.payload(inp)
    assert out["out"]["mine"] == [find(out, "Lead Back")["id"]]
    assert [t["team"] for t in out["out"]["teams"]] == ["SF"]  # KC is not on this slate
    assert [x["tone"] for x in out["out"]["teams"][0]["lines"]] == ["down", "warn", "up"]


def test_the_reasons_are_the_teammate_news_the_current_page_shows(tmp_path):
    pid = find(data.payload(inputs(tmp_path)), "Next Up")["id"]
    inp = inputs(tmp_path, news={pid: [Fact("rb_out", "Lead back Lead Back out (78% of snaps)", "up")]})
    assert find(data.payload(inp), "Next Up")["why"] == [
        {"text": "Lead back Lead Back out (78% of snaps)", "tone": "up"}
    ]


def test_a_failed_source_is_first_with_its_error_and_an_empty_week_still_answers(tmp_path):
    at = (NOW - timedelta(hours=1)).isoformat()
    manifest = {"edge": {"synced_at": at}, "weather": {"synced_at": at, "error": "timed out"}}
    out = data.payload(inputs(tmp_path, manifest=manifest))
    assert [(s["name"], s["state"]) for s in out["sources"]] == [("weather", "failed"), ("edge", "ok")]
    empty = data.payload(inputs(tmp_path, edge=None))
    assert empty["players"] == [] and empty["locks"] == "" and empty["out"]["known"] is False


def test_every_nfl_team_has_a_colour():
    from dfs.sheet_names import __dict__ as names

    abbreviations = next(
        set(v) for v in names.values() if isinstance(v, dict) and "ARI" in v and len(v) >= 32
    )
    assert abbreviations <= set(teams.COLORS) | {"LA", "JAC", "WSH"}
    assert all(re.fullmatch(r"#[0-9a-f]{6}", c) for c in teams.COLORS.values())


@pytest.fixture
def server(tmp_path):
    s = week_server.make_server(
        season=2026, week=9, token=TOKEN, data_dir=tmp_path / "data", log_path=tmp_path / "serve.log"
    )
    threading.Thread(target=lambda: s.serve_forever(poll_interval=0.02), daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def ask(server, path, host=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.ctx.port, timeout=5)
    conn.request("GET", path, headers={"Host": host or f"127.0.0.1:{server.ctx.port}"})
    r = conn.getresponse()
    return r.status, dict(r.getheaders()), r.read().decode()


@pytest.mark.parametrize("path", ["/", "/next", "/api/week"])
def test_both_routes_need_the_token_and_a_local_host(server, path):
    assert ask(server, path)[0] == 403
    assert ask(server, f"{path}?t=wrong")[0] == 403
    assert ask(server, f"{path}?t={TOKEN}", host="evil.example")[0] == 403
    assert ask(server, f"{path}?t={TOKEN}")[0] == 200


def test_the_page_loads_nothing_from_outside_and_runs_one_script_by_nonce(server):
    _, headers, body = ask(server, f"/?t={TOKEN}")
    policy = headers["Content-Security-Policy"]
    nonce = re.search(r"script-src 'nonce-([^']+)'", policy).group(1)
    assert body.count("<script") == 1 and f'<script nonce="{nonce}">' in body
    assert policy.startswith("default-src 'none'") and "font-src data:" in policy and "http" not in policy
    assert not re.search(r"(?:src|href)=\"https?:|url\(\s*['\"]?https?:|@import", body)
    assert body.count("url(data:font/woff2;base64,") == len(page.FONTS)
    assert headers["Cache-Control"] == "no-store"


def test_a_token_is_escaped_into_the_page():
    html = page.render(week=9, token='a"><script>', nonce="n", read_only=True)
    assert 'content="a&quot;&gt;&lt;script&gt;"' in html and 'name="dfs-readonly" content="1"' in html


def test_the_old_page_is_one_link_away_and_links_back(server):
    assert '<a id="old"' in ask(server, f"/?t={TOKEN}")[2]
    body = ask(server, f"/old?t={TOKEN}")[2]
    assert body.count(f'<a href="/?t={TOKEN}">New page</a>') == 1
    assert "New page" not in body[body.index('<header class="wk-top"') : body.index("</header>")]


def test_the_first_runs_ever_logged_have_no_time_and_break_nothing(tmp_path):
    log = tmp_path / "jobs.jsonl"
    run = {"command": "dfs sync", "rc": 0}
    log.write_text(
        "".join(json.dumps(r) + "\n" for r in (run, run | {"seconds": 200}, run | {"seconds": 260}))
    )
    runner = week_jobs.JobRunner(history_path=log, cwd=tmp_path)
    assert runner.usual_seconds("dfs sync") == 230
    log.write_text(json.dumps(run) + "\n")
    assert runner.usual_seconds("dfs sync") is None


def loop_names_out_of_place(html):
    """Values read from a loop's item outside that loop: the page shows nothing there, and says nothing."""
    names = set(re.findall(r'<sc-for[^>]* as="(\w+)"', html))
    inside, wrong = [], []
    for m in re.finditer(r'<sc-for[^>]*? as="(\w+)"[^>]*>|</sc-for>|\{\{\s*(\w+)[^}]*\}\}', html):
        said = m.group(0)
        if said == "</sc-for>":
            inside.pop()
            continue
        read = re.search(r'list="\{\{(\w+)', said).group(1) if m.group(1) else m.group(2)
        if read in names and read not in inside:
            wrong.append(said)
        if m.group(1):
            inside.append(m.group(1))
    return wrong


@pytest.mark.parametrize("path", sorted((page.STATIC / "view").glob("*.html")), ids=lambda p: p.stem)
def test_a_template_reads_a_loops_item_only_inside_that_loop(path):
    html = path.read_text()
    assert loop_names_out_of_place(html) == []
    if path.stem == "lock":
        assert loop_names_out_of_place(html.replace("{{k.noneT}}", "{{z.noneT}}")) == ["{{z.noneT}}"]
