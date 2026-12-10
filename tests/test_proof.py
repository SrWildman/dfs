"""How good each number has been: the words above Player Pool's columns and in front of the header notes."""

import json

from dfs import proof, sheet_proof

CARDS = [
    {
        "model": "Projection (CalPts vs TFFB)",
        "status": "Proven",
        "baseline": "TFFB: CalPts better 11 of 11 weeks",
    }
]
HEADER = ["Pool", "Name", "Pos.", "CalPts", "vs Price", "ValAdj", "Ceil", "Own%", "Flags", "Edge", "Id"]


class FakeClient:
    def __init__(self, header=HEADER, row1=(), notes=()):
        self.header, self.row1, self.notes = list(header), list(row1), list(notes)
        self.writes, self.set_notes, self.heights = {}, {}, []

    def tab_exists(self, tab):
        return True

    def read_range(self, tab, a1):
        if a1 == "A2:2":
            return [self.header]
        return [self.row1] if self.row1 else []

    def get_cell_notes(self, tab, a1):
        return [self.notes] if self.notes else []

    def update_range(self, tab, a1, rows):
        self.writes[a1] = rows

    def update_ranges(self, tab, updates):
        self.writes.update(updates)

    def set_cell_notes(self, tab, notes):
        self.set_notes.update(notes)

    def format_range(self, tab, a1, fmt):
        pass

    def set_row_heights(self, tab, *, start_row, end_row, pixel_size):
        self.heights.append((start_row, end_row, pixel_size))


def test_calpts_record_comes_from_the_close_scorecard():
    got = proof.calpts(CARDS)
    assert got.proven and got.cell == "proven\n11 of 11 wks"
    assert not proof.calpts([]).proven  # no card: no claim


def test_every_proof_row_column_has_a_word_and_a_line():
    words = proof.row_words(CARDS)
    assert set(words) == set(proof.ROW_HEADERS)
    for word in words.values():
        assert word.line and word.label in ("Proven", "Not proven", "")
    assert [h for h, w in words.items() if not w.cell] == ["Flags"]  # a fact carries no label
    assert [h for h, w in words.items() if w.proven] == ["CalPts", "vs Price", "ValAdj"]
    assert "weak at WR" in words["ValAdj"].cell and "weak at TE" in words["vs Price"].cell
    assert not words["Ceil"].proven


def test_the_cards_are_the_latest_close_and_none_without_one(tmp_path):
    assert sheet_proof.latest_cards(2026, tmp_path) == []
    inputs = tmp_path / "week" / "inputs"
    inputs.mkdir(parents=True)
    for week, cards in ((12, []), (13, CARDS)):
        (inputs / f"2026-wk{week}-close.json").write_text(json.dumps({"scorecards": cards}))
    assert sheet_proof.latest_cards(2026, tmp_path) == CARDS


def test_the_row_is_written_above_each_column_by_header_name():
    client = FakeClient()
    message = sheet_proof.write_proof_row(client, "Player Pool", CARDS)
    assert "7 column(s)" in message
    assert client.writes["D1"] == [["proven\n11 of 11 wks"]]  # CalPts is column D
    assert set(client.writes) == {"D1", "E1", "F1", "G1", "H1", "I1", "J1"}
    assert all(note.startswith(sheet_proof.NOTE_TAG) for note in client.set_notes.values())
    assert client.heights == [(1, 1, sheet_proof.ROW_HEIGHT)]


def test_a_typed_cell_is_kept_and_a_stale_one_of_ours_is_cleared():
    # span is C1:J1: C holds our word from when a column sat there, E something typed by hand
    row1 = ["proven", "", "my note", "", "", "", "", ""]
    notes = [sheet_proof.NOTE_TAG + "old", "", "", "", "", "", "", ""]
    client = FakeClient(row1=row1, notes=notes)
    message = sheet_proof.write_proof_row(client, "Player Pool", CARDS)
    assert client.writes["C1"] == [[""]] and client.set_notes["C1"] == ""
    assert "E1" not in client.writes and "vs Price" in message


def test_a_tab_without_the_headers_is_skipped():
    client = FakeClient(header=["Something"])
    assert "skipped" in sheet_proof.write_proof_row(client, "Player Pool", CARDS)
    assert not client.writes
