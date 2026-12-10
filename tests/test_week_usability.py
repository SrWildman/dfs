"""The usability audit's page fixes: value at WR, the counted avoid line, the stack in the GPP fold and one
News count."""

from dataclasses import replace

from test_week_plays import inputs, slate_rows
from test_week_sunday import _row, _view

from dfs import proof, week_board, week_explorer, week_inputs, week_page, week_shell, week_top


def test_the_value_lens_leads_with_vs_price_and_opportunity_per_dollar_sits_with_usage():
    lenses = {lens.key: lens for lens in week_explorer.LENSES}
    assert lenses["value"].columns[:2] == ("CalPts", "vs Price") and lenses["value"].sort == "vs Price"
    assert "Per $1K" in lenses["value"].columns and "xFP/$" not in lenses["value"].columns
    assert "PriceGap" not in lenses["value"].columns
    assert {"xFP/$", "PriceGap"} <= set(lenses["usage"].columns)
    assert "doesn't predict at WR or TE" in lenses["value"].note


def test_the_value_labels_and_the_greying_read_one_table_of_the_studys_numbers():
    assert proof.weak_at("vs Price") == ("TE",)  # +0.072: weak at TE, not at WR (+0.185)
    assert proof.weak_at("ValAdj") == ("WR", "TE") and proof.weak_at("Per $1K") == ("WR", "TE")
    assert proof.greyed("Per $1K", "WR") and proof.greyed("ValAdj", "WR")
    assert proof.greyed("Per $1K", "TE") and proof.greyed("ValAdj", "TE")  # Sam, 2026-12-09: TE too
    assert not proof.greyed("vs Price", "WR") and not proof.greyed("vs Price", "TE")
    assert not proof.greyed("Per $1K", "RB") and not proof.greyed("Per $1K", "DST")
    for measure, positions in proof.GREYED_AT.items():  # a grey never contradicts the study
        assert set(positions) <= set(proof.weak_at(measure))
    words = proof.row_words(None)
    assert words["vs Price"].cell == "proven\nweak at TE"
    assert words["ValAdj"].cell == "proven\nweak at WR, TE"
    assert "+0.185" in words["vs Price"].line  # the numbers are in the note, not hand-typed


def test_the_boards_value_cell_is_greyed_at_wr_and_te_only():
    for pos in ("WR", "TE"):
        assert 'class="n nov"' in week_top.value_td(3.1, pos)
        assert "doesn't predict at WR or TE" in week_top.value_td(3.1, pos).replace("&#x27;", "'")
    assert week_top.value_td(3.1, "RB") == '<td class="n">3.10</td>'


def test_the_stack_choice_sits_in_the_gpp_fold_not_in_the_decisions(tmp_path):
    week_inputs.save_input(
        "stacks",
        {
            "rows": [
                {"qb": "Qb Alpha", "mates": "Wr Value", "game": "DAL v IND"},
                {"qb": "Qb Beta", "mates": "Te Fade", "game": "IND v DAL"},
            ]
        },
        season=2026,
        week=9,
        data_dir=tmp_path,
    )
    inp = inputs(tmp_path, slate_rows())
    stack = next(d for d in week_board.decisions(inp, {}, {}) if d.kind == "stack")
    block = week_top.stack_html(stack, True, inp.now, True)
    assert block.startswith('<div class="dec"') and 'data-key="stack"' in block and "?" not in block
    # each button names its stack; a game's two saved stacks are one row, whose one button takes both
    assert ">Alpha + Value</button>" in block and ">Beta + Fade</button>" in block and ">Both games<" in block
    one = week_board.Decision(
        "stack",
        "stack",
        None,
        stack.options,
        stacks=[
            {"qb": "Qb Alpha", "mates": "Wr Value", "game": "DAL v IND"},
            {"qb": "Qb Alpha", "mates": "Te Fade", "game": "DAL v IND"},
        ],
    )
    html = week_top.stack_html(one, True, inp.now, True)
    assert html.count('class="opt"') == 1 and 'data-opt="both">Alpha + Value + Fade</button>' in html
    one.answer, one.undo = "both", True
    html = week_top.stack_html(one, True, inp.now, True)
    assert "Alpha + Value + Fade: steered on Max exposure" in html and "Undo" in html
    assert block in week_page.gpp_section(inp, block).body
    page = week_page.render(inp)
    gpp = page.index('id="stack-pick"')
    assert page.count('id="stack-pick"') == 1 and page.rfind("<section", 0, gpp) == page.rfind(
        '<section class="card fold', 0, gpp
    )
    decisions = page.find('id="decisions"')
    if decisions >= 0:
        assert 'data-key="stack"' not in page[decisions : page.index("</section>", decisions)]


def test_news_counts_changes_since_the_build_with_earlier_problems_apart():
    rows = [_row("Moved", "OUT"), replace(_row("Still Out", "OUT"), sticky=True)]
    lv = _view(rows)
    fact = week_shell.change_fact(lv)
    assert fact.value == "1 change" and fact.note.startswith("+ 1 earlier")
    assert week_shell.change_fact(_view([_row("Moved", "OUT")])).note.startswith("since Sat")
