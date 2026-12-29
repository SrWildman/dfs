"""`dfs week new` when it does not go to plan: declined, run again after it stopped, a week that is already
over, a source that failed; and the kept output (`run_output`)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import typer
from google.auth.exceptions import TransportError

from dfs import cli, nfl_calendar, paths, perf, run_output, sheet_lineup_sim
from dfs.doctor import DoctorIssue


def out(capsys) -> str:
    return " ".join(capsys.readouterr().out.split())


# -- declining -------------------------------------------------------------------------------------


@pytest.mark.parametrize("answer", ["no", "abort"])
def test_declining_exits_1_and_says_what_config_still_points_at(monkeypatch, capsys, answer):
    def confirm(prompt):
        if answer == "abort":  # Ctrl-C, or no terminal to answer from
            raise typer.Abort
        return False

    monkeypatch.setattr(typer, "confirm", confirm)
    with pytest.raises(typer.Exit) as stopped:
        cli._confirm_or_exit("Go?", False, "config.toml still points at Week 14")
    assert stopped.value.exit_code == 1
    assert "nothing changed: config.toml still points at Week 14" in out(capsys)


def test_yes_asks_nothing(monkeypatch):
    monkeypatch.setattr(typer, "confirm", lambda prompt: pytest.fail("asked"))
    cli._confirm_or_exit("Go?", True, "")


# -- running it again ------------------------------------------------------------------------------

EDGE = SimpleNamespace(google_sheets=SimpleNamespace(tab_mappings={"edge": "EdgeRaw"}))
HEADER_ISSUE = DoctorIssue("edgeraw-header", "expected Pool, ... actual: []")
OTHER = DoctorIssue("tab-exists", "'Lineups' is missing")


@pytest.mark.parametrize("row", [[], [[]], [["", " "]]])
def test_an_edgeraw_the_last_run_left_blank_does_not_stop_the_next(capsys, row):
    client = SimpleNamespace(read_range=lambda tab, rng: row)
    assert cli._accept_emptied_edge(EDGE, client, [HEADER_ISSUE, OTHER]) == [OTHER]
    assert "writes the header back" in out(capsys)


def test_a_header_that_is_there_and_wrong_still_stops_it():
    client = SimpleNamespace(read_range=lambda tab, rng: [["Pool", "Nmae"]])
    assert cli._accept_emptied_edge(EDGE, client, [HEADER_ISSUE]) == [HEADER_ISSUE]


@pytest.mark.parametrize("step", ["clear_previous_week", "clear_synced_tabs"])
def test_a_network_error_midway_is_said_not_a_traceback(monkeypatch, capsys, step):
    def down(*a, **k):
        raise TransportError("no route")

    monkeypatch.setattr(cli, "clear_previous_week", lambda *a, **k: [])
    monkeypatch.setattr(cli, "_reset_suggested_on_new_sheet", lambda *a: None)
    monkeypatch.setattr(cli, "_refresh_stakes_block", lambda *a: None)
    monkeypatch.setattr("dfs.sheet_week_reset.reset_views", lambda *a: [])
    monkeypatch.setattr(cli, step, down)
    from test_week_new_copy import CFG

    with pytest.raises(typer.Exit):
        cli._reset_new_sheet(CFG, object(), "Week 15")
    text = out(capsys)
    assert "no route" in text and "config.toml still points at Week 15" in text and "again" in text


def test_a_login_that_could_not_be_renewed_is_retried(monkeypatch):
    import gspread

    tries = []

    def flaky(self, method, *a, **k):
        tries.append(method)
        if len(tries) < 3:
            raise TransportError("network is unreachable")
        return "ok"

    monkeypatch.setattr(gspread.http_client.HTTPClient, "request", flaky)
    monkeypatch.setattr(perf, "_sleep", lambda s: None)
    http = perf.InstrumentedHTTPClient.__new__(perf.InstrumentedHTTPClient)
    assert http.request("post", "u") == "ok" and len(tries) == 3


def test_a_reply_cut_off_halfway_repeats_a_read_but_never_a_write(monkeypatch):
    """The write went through: sending a row insert again would shift the sheet twice."""
    import gspread
    import requests

    tries = []

    def cut(self, method, *a, **k):
        tries.append(method)
        if len(tries) == 1:
            raise requests.exceptions.ChunkedEncodingError("cut off")
        return "ok"

    monkeypatch.setattr(gspread.http_client.HTTPClient, "request", cut)
    monkeypatch.setattr(perf, "_sleep", lambda s: None)
    http = perf.InstrumentedHTTPClient.__new__(perf.InstrumentedHTTPClient)
    assert http.request("get", "u") == "ok" and len(tries) == 2
    tries.clear()
    with pytest.raises(requests.exceptions.ChunkedEncodingError):
        http.request("post", "u")
    assert len(tries) == 1


# -- the sync, and the last lines ------------------------------------------------------------------


def test_a_week_that_is_over_is_not_synced(monkeypatch):
    monkeypatch.setattr(nfl_calendar, "current_week", lambda today=None: 17)
    assert cli._why_no_sync(16, False).startswith("Week 16 is over (this is Week 17)")
    assert cli._why_no_sync(17, False) == "" and cli._why_no_sync(17, True) == "--no-sync"
    assert cli._why_no_sync(18, False) == ""  # set up early: synced for its own week


def failed(source, error):
    return SimpleNamespace(source=source, ok=False, error=error)


def test_a_failed_source_does_not_read_as_a_failed_setup():
    error = "the saved session may have expired. Run `dfs auth fantasypros` again."
    (line,) = cli._setup_summary("Week 17", [failed("fantasypros", error)], "")
    assert "Week 17 is set up." in line and "1 source failed: fantasypros" in line
    assert "Fix: `dfs auth fantasypros`, then `dfs sync --only fantasypros,edge`." in line
    (two,) = cli._setup_summary("Week 17", [failed("weather", "timed out"), failed("edge", None)], "")
    assert "2 sources failed" in two and "Fix: `dfs sync --only weather,edge`." in two


def test_the_last_line_when_nothing_failed_or_nothing_synced():
    assert cli._setup_summary("Week 17", [], "") == ["[green]Week 17 is set up.[/green]"]
    assert (
        "Week 16 is set up.[/green] Not synced: Week 16 is over."
        in cli._setup_summary("Week 16", [], "Week 16 is over")[0]
    )


# -- the kept output -------------------------------------------------------------------------------


def test_week_new_and_week_close_keep_what_they_print(capsys):
    with run_output.kept("dfs week new --yes") as path:
        cli.console.print("[green]OK[/green] titled the new sheet")
        print("half a line", end="")
    assert path.parent == paths.DATA_DIR / "logs" and path.name.endswith("-week-new.log")
    text = path.read_text()
    assert "OK titled the new sheet" in text and "half a line" in text and "exit code 0" in text
    assert "titled the new sheet" in capsys.readouterr().out  # and the terminal still shows it
    with run_output.kept("dfs sync") as path:
        assert path is None


def test_an_error_leaves_its_traceback_and_a_clean_stop_its_code():
    with pytest.raises(RuntimeError), run_output.kept("dfs week new") as path:
        raise RuntimeError("quota exceeded")
    text = path.read_text()
    assert "Traceback" in text and "quota exceeded" in text
    with pytest.raises(SystemExit), run_output.kept("dfs week close") as path:
        raise SystemExit(1)
    assert "exit code 1" in path.read_text() and "Traceback" not in path.read_text()


@pytest.mark.parametrize(
    "secret",
    [
        "https://api.the-odds-api.com/v4/x?apiKey=0123456789abcdef&regions=us",
        "Authorization: Bearer ya29.a0AfH6SMBxxxxxxxx",
        '"private_key": "0123456789abcdef"',
        "AIzaSy0123456789abcdef",
        "\x1b[31mapi_key = 0123456789abcdef\x1b[0m",
    ],
)
def test_a_key_is_never_kept(secret):
    with run_output.kept("dfs week new") as path:
        for piece in (secret[:20], secret[20:], "\n"):  # printed in pieces: still one line in the file
            print(piece, end="")
    text = path.read_text()
    assert "0123456789abcdef" not in text and "a0AfH6SMB" not in text and "\x1b" not in text


MADE_UP = "k3yMadeUpForThisTest0123456789abcdefXYZ"


@pytest.fixture
def holds_a_key(monkeypatch):
    monkeypatch.setenv("ODDS_API_KEY", MADE_UP)


def pieces(key=MADE_UP, size=6):
    return [key[i : i + size] for i in range(len(key) - size + 1)]


@pytest.mark.parametrize("lead", range(0, 60, 7))
def test_a_known_key_the_terminal_wrapped_is_hidden_whole(holds_a_key, lead):
    """Rich breaks a long URL at the terminal's width: the key's tail then stands on a line of its own."""
    from rich.console import Console

    with run_output.kept("dfs week new") as path:
        console = Console(width=80)
        console.print(f"failed: 401 https://api.example.com/{'x' * lead}?a=1&apiKey={MADE_UP}&regions=us")
        console.print("the next line")
    text = path.read_text()
    assert not [p for p in pieces() if p in text]
    assert "[hidden]" in text and "the next line" in text and "exit code 0" in text


def test_a_known_key_wrapped_in_a_table_cell_is_hidden_whole(holds_a_key):
    from rich.console import Console
    from rich.table import Table

    with run_output.kept("dfs week new") as path:
        table = Table("source", "status")
        table.add_row("odds_props", f"failed: https://api.example.com/v4/sports/odds?apiKey={MADE_UP}&r=us")
        Console(width=50).print(table)
    assert not [p for p in pieces() if p in path.read_text()]


def test_a_known_key_in_a_traceback_is_hidden(holds_a_key):
    with pytest.raises(RuntimeError), run_output.kept("dfs week new") as path:
        raise RuntimeError(f"bad key {MADE_UP}")
    assert MADE_UP not in path.read_text()


def test_the_known_keys_come_from_config_and_the_google_key_file(monkeypatch, tmp_path):
    import json

    creds = tmp_path / "key.json"
    creds.write_text(
        json.dumps({"private_key": "-----BEGIN X-----\nabc/def\n", "private_key_id": "id0123456"})
    )
    cfg = SimpleNamespace(
        odds_api=SimpleNamespace(key="odds0123"), google_sheets=SimpleNamespace(credentials_file="key.json")
    )
    monkeypatch.setattr("dfs.config.load_base_config", lambda: cfg)
    monkeypatch.setattr(paths, "credentials_path", lambda name: creds)
    got = run_output.known_secrets()
    assert {"odds0123", "id0123456", "-----BEGINX-----abc/def"} <= set(got)


def test_a_line_waits_only_while_a_key_may_have_begun(holds_a_key):
    with run_output.kept("dfs week new") as path:
        print("plain")
        assert "plain" in path.read_text()  # written at once: a killed run still leaves its log
        print("ends in " + MADE_UP[:4])
        assert "ends in" not in path.read_text()
        print("something else")
        assert f"ends in {MADE_UP[:4]}" in path.read_text()


def test_the_scoreboard_the_reset_clears_is_the_one_the_sync_writes():
    from dfs.sheet_week_reset import _scoreboard_cells
    from dfs.sheets import column_letter
    from dfs.weekly_reset import LINEUPS_NAME_BLOCKS

    header = ["Name", "vs Price", "CashOwn", "GppOwn", "Avail", "Flags", "Edge"]
    client = SimpleNamespace(read_range=lambda tab, rng: [header])
    written = set()
    for _start, end in LINEUPS_NAME_BLOCKS:
        slots = sheet_lineup_sim.sim_slots(header)
        written |= {f"{column_letter(i)}{end + 1}" for i in slots}
    assert set(_scoreboard_cells(client, "Lineups")) == written
