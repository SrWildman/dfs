"""The redesigned page's Run panel, its strip and its chat, in a real browser: a fake `dfs`, a fake Claude."""

from __future__ import annotations

import pytest
from test_week_server import FakeRunner, delta, init, replay, result
from test_week_ui_browser import Served, until

pytestmark = [pytest.mark.browser, pytest.mark.slow]


def _open(browser, served):
    pg = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(served.url.replace("/old?t=", "/?t="))
    until(pg, "!!(window.dfsNext && window.dfsNext.week && document.querySelector('#main button'))")
    return pg, errors


@pytest.fixture
def opened(browser, tmp_path, request):
    served = Served(tmp_path, job_script=getattr(request, "param", "echo ran $@; echo second line"))
    pg, errors = _open(browser, served)
    yield pg, served
    pg.context.close()
    served.close()
    assert errors == []


def test_a_weekly_command_shows_what_will_run_runs_it_and_says_how_it_ended(opened):
    pg, _ = opened
    pg.click("#run-open")
    pg.click('#panel .row:has-text("Sync") >> nth=0')
    pg.check("#opt-live")
    assert pg.locator(".will code").inner_text() == "dfs sync --live"
    pg.click("#panel .go")
    until(pg, "document.getElementById('job').className === 'done'")
    assert pg.locator("#job-what").inner_text() == "Sync finished"
    assert "ran -m dfs.cli sync --live" in pg.locator("#panel .output").inner_text()
    pg.click("#job-shut")
    assert pg.locator("#job").is_hidden()


def test_a_command_that_rewrites_tabs_needs_its_name_typed(opened):
    pg, _ = opened
    pg.click("#run-open")
    pg.click('#panel .row:has-text("Close the week")')
    pg.click("#panel .go")
    until(pg, "document.querySelector('#panel .t-down').textContent.includes('Type')")
    assert pg.locator("#job").is_hidden()  # nothing started
    pg.fill("#opt-confirm", "week close")
    pg.click("#panel .go")
    until(pg, "document.getElementById('job').className === 'done'")


@pytest.mark.parametrize("opened", ["echo one; exec sleep 30"], indirect=True)
def test_a_reload_picks_the_run_up_again_and_stop_stops_it(opened):
    pg, _ = opened
    pg.click("#run-open")
    pg.click('#panel .row:has-text("Sync") >> nth=0')
    pg.click("#panel .go")
    until(pg, "document.getElementById('job').className === 'running'")
    pg.reload()
    until(pg, "document.getElementById('job').className === 'running'")
    pg.click("#job-see")
    until(pg, "(document.querySelector('.output') || {textContent: ''}).textContent.includes('one')")
    pg.click("#job-stop")
    until(pg, "document.getElementById('job').className === 'stopped'")


@pytest.mark.parametrize("opened", ["echo done"], indirect=True)
def test_a_button_pressed_before_the_week_is_read_opens_once_it_is(opened):
    pg, _ = opened
    held = []
    pg.route("**/api/week*", lambda r: held.append(r))
    pg.reload()
    until(pg, "!!window.dfsNext && window.dfsNext.claude !== undefined")
    pg.click("#run-open")
    assert pg.evaluate("!window.dfsNext.panel")
    held[0].continue_()
    until(pg, "!!window.dfsNext.panel")
    assert pg.locator("#panel h2").inner_text() == "Run something"


def test_without_claude_the_page_says_so_and_offers_the_commands(opened):
    pg, _ = opened
    until(pg, "window.dfsNext.claude === false")
    pg.click("#ask-open")
    assert "not installed" in pg.locator("#panel").inner_text()
    pg.click("#panel .go")
    assert pg.locator("#panel h2").inner_text() == "Run something"


def asks_first(proc):
    """A turn that says something, asks to run a command, and reports the answer it was given."""
    proc.emit(replay(proc))
    proc.emit(init())
    for event in delta("I can sync <b>now</b>."):
        proc.emit(event)
    ask = {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "dfs sync"}}
    proc.emit({"type": "control_request", "request_id": "req-1", "request": ask})
    answer = proc.wait_for(lambda m: m.get("type") == "control_response")["response"]["response"]
    for event in delta(" Answer: " + answer["behavior"], mid="m2"):
        proc.emit(event)
    proc.emit(result())


def test_the_chat_waits_for_his_ok_and_keeps_what_he_is_typing(opened):
    pg, served = opened
    served.server.ctx.claude_available = lambda: True
    served.server.ctx.chat.runner = FakeRunner(asks_first)
    pg.evaluate("window.dispatchEvent(new Event('focus'))")
    until(pg, "window.dfsNext.claude === true")
    pg.click("#ask-open")
    pg.fill("#ask", "sync")
    pg.keyboard.press("Enter")
    until(pg, "!!document.querySelector('.approve .answer button')")
    assert "I can sync <b>now</b>." in pg.locator("#log").inner_text()  # text, never HTML
    assert pg.locator("#ask-open").inner_text() == "Claude needs your OK"
    pg.fill("#ask", "half a thought")
    pg.click("#out")  # away and back: the conversation and the draft are still there
    pg.click("#ask-open")
    assert pg.input_value("#ask") == "half a thought"
    pg.click('.approve button:has-text("Deny")')
    until(pg, "document.getElementById('log').innerText.includes('Answer: deny')")
    until(pg, "document.getElementById('ask-open').textContent === 'Ask Claude'")
    assert "You said no" in pg.locator("#log").inner_text()


def test_a_reload_while_claude_waits_for_his_ok_still_asks_him(opened):
    pg, served = opened
    served.server.ctx.claude_available = lambda: True
    served.server.ctx.chat.runner = FakeRunner(asks_first)
    pg.evaluate("window.dispatchEvent(new Event('focus'))")
    until(pg, "window.dfsNext.claude === true")
    pg.click("#ask-open")
    pg.fill("#ask", "sync")
    pg.keyboard.press("Enter")
    until(pg, "!!document.querySelector('.approve .answer button')")
    pg.reload()
    until(pg, "document.getElementById('ask-open').textContent === 'Claude needs your OK'")
    pg.click("#ask-open")
    log = pg.locator("#log").inner_text()
    assert log.startswith("sync") and log.index("sync") < log.index("I can sync")  # his question comes first
    pg.click('.approve button:has-text("Deny")')
    until(pg, "document.getElementById('log').innerText.includes('Answer: deny')")
    until(pg, "document.getElementById('ask-open').textContent === 'Ask Claude'")
    assert pg.locator("#log").inner_text().count("I can sync") == 1  # picked up once, not twice
    # the chat's second turn, picked up after a reload: what was said before it is there too, once
    until(pg, "!document.getElementById('ask').disabled")
    pg.fill("#ask", "and again")
    pg.keyboard.press("Enter")
    until(pg, "!!document.querySelector('.approve .answer button')")
    pg.reload()
    until(pg, "document.getElementById('ask-open').textContent === 'Claude needs your OK'")
    pg.click("#ask-open")
    log = pg.locator("#log").inner_text()
    assert log.count("and again") == 1 and log.index("I can sync") < log.index("and again")


@pytest.mark.parametrize("opened", ["echo done"], indirect=True)
def test_a_turn_that_ends_while_its_chat_is_read_is_drawn_once(opened):
    pg, served = opened
    served.server.ctx.claude_available = lambda: True
    now = {"chat_turn": "t2", "chat_id": "c1", "chat_ask": "second"}
    past = [{"k": "user", "text": "first", "turn": "t1"}, {"k": "text", "delta": "one"}]
    past += [{"k": "user", "text": "second", "turn": "t2"}, {"k": "text", "delta": "two"}]
    pg.route("**/api/status*", lambda r: r.fulfill(json={**r.fetch().json(), **now}))
    pg.route("**/api/chat/transcript*", lambda r: r.fulfill(json={"events": past}))
    stream = 'data: {"k": "text", "delta": "two", "seq": 1}\n\ndata: {"k": "done", "seq": 2}\n\n'
    pg.route("**/api/chat/stream*", lambda r: r.fulfill(body=stream, content_type="text/event-stream"))
    pg.reload()
    until(pg, "window.dfsNext && window.dfsNext.claude === true")
    pg.click("#ask-open")
    until(pg, "(document.getElementById('log') || {textContent: ''}).textContent.includes('two')")
    log = pg.evaluate("document.getElementById('log').textContent")
    assert [log.count(w) for w in ("first", "one", "second", "two")] == [1, 1, 1, 1]


def test_a_file_dropped_anywhere_is_filed_and_an_unknown_one_says_so(opened):
    pg, _ = opened
    drop = """(name) => {
      const d = new DataTransfer();
      d.items.add(new File(['a,b\\n1,2\\n'], name));
      const how = { dataTransfer: d, bubbles: true, cancelable: true };
      for (const t of ['dragover', 'drop']) document.body.dispatchEvent(new DragEvent(t, how));
    }"""
    pg.evaluate(drop, "notes.csv")
    until(pg, "document.getElementById('toast').textContent.trim() !== ''")
    assert not pg.evaluate("document.body.classList.contains('dropping')")
    assert "undefined" not in pg.locator("#toast").inner_text()
