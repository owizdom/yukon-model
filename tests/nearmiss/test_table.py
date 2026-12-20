"""T1 nearmiss/table.py: entry, render, splice, current."""

from __future__ import annotations

import re

import pytest

from tests.nearmiss.helpers import SAME, SHORT, near_row

HEADER = "| benchmark | rejected with a score | within 1% | share | improved but fell short |"


@pytest.fixture
def tb():
    from nearmiss import table

    return table


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def data_lines(text):
    return [ln for ln in text.splitlines() if ln.strip()][2:]


# ---- entry -----------------------------------------------------------------


def test_entry_keys(tb):
    got = tb.entry("b", [])
    assert set(got) == {"name", "rejected_scored", "near", "share", "improved_but_short"}
    assert got["name"] == "b"


def test_entry_counts(tb):
    rows = [
        near_row(reason=SHORT),
        near_row(reason=SAME),
        near_row(reason=SAME),
        near_row(score=150.0),  # rejected, scored, not near
        near_row(outcome="promoted"),
        near_row(outcome="failed"),
    ]
    got = tb.entry("b", rows)
    assert got["rejected_scored"] == 4
    assert got["near"] == 3
    assert got["improved_but_short"] == 1
    assert got["share"] == 75


def test_entry_rejected_scored_needs_numeric_score_and_nonzero_numeric_frontier(tb):
    rows = [
        near_row(),
        near_row(score=None),
        near_row(frontier_score=None),
        near_row(frontier_score=0.0, score=0.0),
        near_row(frontier_score=0, score=5),
    ]
    got = tb.entry("b", rows)
    assert got["rejected_scored"] == 1
    assert got["near"] == 1


def test_entry_counts_rows_without_a_commit(tb):
    # near is over rejected, scored rows; it does not depend on a fetchable diff
    rows = [near_row(commit=None), near_row(in_mirror=False, recoverable=False)]
    got = tb.entry("b", rows)
    assert got["near"] == 2


def test_entry_empty_is_zero_share(tb):
    got = tb.entry("b", [])
    assert (got["rejected_scored"], got["near"], got["share"], got["improved_but_short"]) == (0, 0, 0, 0)


def test_entry_share_with_zero_near_is_zero(tb):
    got = tb.entry("b", [near_row(score=150.0)])
    assert got["rejected_scored"] == 1
    assert got["share"] == 0


def test_entry_share_rounds_half_up(tb):
    # 1 of 8 = 12.5 -> 13 ; 1 of 200 = 0.5 -> 1 ; 3 of 8 = 37.5 -> 38
    def share(near, total):
        rows = [near_row() for _ in range(near)] + [near_row(score=150.0) for _ in range(total - near)]
        return tb.entry("b", rows)["share"]

    assert share(1, 8) == 13
    assert share(1, 200) == 1
    assert share(3, 8) == 38


def test_entry_share_rounds_down_below_half(tb):
    rows = [near_row()] + [near_row(score=150.0) for _ in range(2)]  # 33.33
    assert tb.entry("b", rows)["share"] == 33
    rows = [near_row()] + [near_row(score=150.0) for _ in range(299)]  # 0.33
    assert tb.entry("b", rows)["share"] == 0


def test_entry_share_is_an_int_and_exact_for_large_counts(tb):
    # 66.5% exactly would be float-fragile: 133 of 200
    rows = [near_row() for _ in range(133)] + [near_row(score=150.0) for _ in range(67)]
    got = tb.entry("b", rows)
    assert isinstance(got["share"], int) and not isinstance(got["share"], bool)
    assert got["share"] == 67


def test_entry_improved_but_short_counts_only_near_rows(tb):
    rows = [near_row(reason=SHORT), near_row(reason=SHORT, score=150.0), near_row(reason=SAME)]
    assert tb.entry("b", rows)["improved_but_short"] == 1


def test_entry_tolerance_argument(tb):
    rows = [near_row(score=103.0)]
    assert tb.entry("b", rows)["near"] == 0
    assert tb.entry("b", rows, tolerance=0.05)["near"] == 1


# ---- render ----------------------------------------------------------------


def ent(name, near, scored=None, short=0, share=None):
    scored = near if scored is None else scored
    return {
        "name": name,
        "rejected_scored": scored,
        "near": near,
        "share": (100 * near // scored) if share is None and scored else (share or 0),
        "improved_but_short": short,
    }


def test_render_header_line_and_separator(tb):
    lines = tb.render([ent("a", 1)]).splitlines()
    assert lines[0] == HEADER
    sep = cells(lines[1])
    assert len(sep) == 5
    assert all(re.fullmatch(r":?-+:?", c) for c in sep)


def test_render_ends_with_a_newline(tb):
    assert tb.render([ent("a", 1)]).endswith("\n")
    assert tb.render([]).endswith("\n")


def test_render_empty_is_header_and_separator_only(tb):
    out = tb.render([])
    assert out.splitlines()[0] == HEADER
    assert data_lines(out) == []


def test_render_cell_values_with_thousands_commas_and_percent(tb):
    entry = {
        "name": "flock",
        "rejected_scored": 3663,
        "near": 1234,
        "share": 66,
        "improved_but_short": 1000,
    }
    (line,) = data_lines(tb.render([entry]))
    assert cells(line) == ["flock", "3,663", "1,234", "66%", "1,000"]


def test_render_small_numbers_have_no_commas(tb):
    entry = {"name": "x", "rejected_scored": 999, "near": 5, "share": 0, "improved_but_short": 0}
    (line,) = data_lines(tb.render([entry]))
    assert cells(line) == ["x", "999", "5", "0%", "0"]


def test_render_sorts_by_near_descending_then_name(tb):
    entries = [ent("zeta", 5), ent("beta", 10), ent("alpha", 10), ent("mid", 7)]
    names = [cells(ln)[0] for ln in data_lines(tb.render(entries))]
    assert names == ["alpha", "beta", "mid", "zeta"]


def test_render_sort_is_independent_of_input_order(tb):
    entries = [ent("a", 1), ent("b", 2), ent("c", 2)]
    assert tb.render(entries) == tb.render(list(reversed(entries)))


def test_render_one_line_per_entry(tb):
    out = tb.render([ent("a", 1), ent("b", 2)])
    assert len(out.splitlines()) == 4


def test_render_is_deterministic(tb):
    entries = [ent("a", 1), ent("b", 2)]
    assert tb.render(entries) == tb.render(entries)


# ---- markers and splice ----------------------------------------------------


def test_markers(tb):
    assert tb.BEGIN == "<!-- nearmiss:begin -->"
    assert tb.END == "<!-- nearmiss:end -->"


def readme(tb, inner="\nold\n"):
    return f"# Title\n\nintro\n{tb.BEGIN}{inner}{tb.END}\n\noutro\n"


def test_splice_replaces_between_markers_with_newline_block(tb):
    out = tb.splice(readme(tb), "TABLE\n")
    assert out == f"# Title\n\nintro\n{tb.BEGIN}\nTABLE\n{tb.END}\n\noutro\n"


def test_splice_puts_nothing_else_between_markers(tb):
    out = tb.splice(readme(tb, inner=" junk \n\n more junk "), "B")
    start = out.index(tb.BEGIN) + len(tb.BEGIN)
    assert out[start : out.index(tb.END)] == "\nB"


def test_splice_leaves_outside_text_untouched(tb):
    pre = "before \u00e9\r\n  text   \n"
    post = "\n\n  after   no newline"
    src = f"{pre}{tb.BEGIN}old{tb.END}{post}"
    out = tb.splice(src, "x\n")
    assert out.startswith(pre + tb.BEGIN)
    assert out.endswith(tb.END + post)


def test_splice_is_idempotent(tb):
    once = tb.splice(readme(tb), "TABLE\n")
    assert tb.splice(once, "TABLE\n") == once


def test_splice_with_a_different_block_replaces_the_previous_one(tb):
    once = tb.splice(readme(tb), "ONE\n")
    twice = tb.splice(once, "TWO\n")
    assert "ONE" not in twice
    assert twice == tb.splice(readme(tb), "TWO\n")


def test_splice_works_on_adjacent_markers(tb):
    out = tb.splice(f"a{tb.BEGIN}{tb.END}b", "B\n")
    assert out == f"a{tb.BEGIN}\nB\n{tb.END}b"


def test_splice_missing_begin_raises(tb):
    with pytest.raises(ValueError):
        tb.splice(f"text {tb.END}", "b")


def test_splice_missing_end_raises(tb):
    with pytest.raises(ValueError):
        tb.splice(f"text {tb.BEGIN}", "b")


def test_splice_no_markers_raises(tb):
    with pytest.raises(ValueError):
        tb.splice("plain readme\n", "b")


def test_splice_end_before_begin_raises(tb):
    with pytest.raises(ValueError):
        tb.splice(f"{tb.END} x {tb.BEGIN}", "b")


def test_splice_duplicate_begin_raises(tb):
    with pytest.raises(ValueError):
        tb.splice(f"{tb.BEGIN} a {tb.BEGIN} b {tb.END}", "b")


def test_splice_duplicate_end_raises(tb):
    with pytest.raises(ValueError):
        tb.splice(f"{tb.BEGIN} a {tb.END} b {tb.END}", "b")


def test_splice_duplicate_pair_raises(tb):
    pair = f"{tb.BEGIN}x{tb.END}"
    with pytest.raises(ValueError):
        tb.splice(f"{pair}\n{pair}", "b")


# ---- current ---------------------------------------------------------------


def test_current_true_after_splice(tb):
    spliced = tb.splice(readme(tb), "TABLE\n")
    assert tb.current(spliced, "TABLE\n") is True


def test_current_false_when_block_differs(tb):
    spliced = tb.splice(readme(tb), "TABLE\n")
    assert tb.current(spliced, "OTHER\n") is False


def test_current_false_when_readme_is_stale(tb):
    assert tb.current(readme(tb), "TABLE\n") is False


def test_current_ignores_text_outside_markers(tb):
    # The contract: current(readme, block) is splice(readme, block) == readme, and
    # splice leaves text outside the markers untouched. The first version of this
    # test asserted False here, which contradicts both sentences.
    spliced = tb.splice(readme(tb), "TABLE\n")
    assert tb.current(spliced + " ", "TABLE\n") is True


def test_current_raises_on_missing_markers(tb):
    with pytest.raises(ValueError):
        tb.current("no markers\n", "b")


def test_current_matches_splice_equality(tb):
    src = readme(tb, inner="\nTABLE\n")
    assert tb.current(src, "TABLE\n") == (tb.splice(src, "TABLE\n") == src)
