"""C7 (render part): census/render.py `table`, the Markdown table of the census.

The contract fixes the columns, the row filter, the sort and the `n/a` rule,
and leaves the exact cell formats open. So the tests read the table as cells:
a benchmark's identity and counts are checked as exact text, and cells with an
open format (a count with a class name, a pair of counts) are checked for the
numbers they must carry, in the order the contract lists them.

Censuses are built with `measure.census` from hand-built rows.
"""

from __future__ import annotations

import re

import pytest

from census import measure, render
from tests.census.helpers import make_benchmark, make_row, rows_in_order, ts

COLUMNS = 14


def entry(name, rows, *, status="open", mirrored=True):
    return {
        "benchmark": make_benchmark(
            id=f"id-{name}", name=name, status=status, source_url=f"https://github.com/{name}"
        ),
        "rows": rows,
        "mirrored": mirrored,
    }


def parse(table):
    """The table as a list of lists of stripped cells, blank lines dropped."""
    lines = [line for line in table.splitlines() if line.strip()]
    for line in lines:
        assert line.strip().startswith("|") and line.strip().endswith("|"), line
    return [[c.strip() for c in line.strip().strip("|").split("|")] for line in lines]


def data_rows(table):
    return parse(table)[2:]


def ints(cell):
    return [int(x) for x in re.findall(r"\d+", cell)]


def sequence(classes, **common):
    return rows_in_order(classes, **common)


# ---- the fixture benchmarks -------------------------------------------------


def _beta_rows():
    # promoted x4, failed x3, rejected x5, in this time order
    rows = sequence(["promoted"] * 4 + ["failed"] * 3 + ["rejected"] * 5)
    for i, row in enumerate(rows):
        row["diff_tokens"] = (i + 1) * 10  # 10 .. 120: the median is 60
    # (base, cand) groups: rows 0 (promoted) and 7 (rejected) are the same
    # diff with different outcomes; rows 8 and 9 (both rejected) repeat it
    rows[7]["cand_tree"] = rows[0]["cand_tree"]
    rows[9]["cand_tree"] = rows[8]["cand_tree"]
    # previous attempts: 4 pairs, 3 of them near, 1 of those mixed
    rows[5].update(prev_id=rows[4]["id"], prev_changed_lines=5)  # failed, failed
    rows[7].update(prev_id=rows[3]["id"], prev_changed_lines=15)  # rejected, promoted
    rows[9].update(prev_id=rows[8]["id"], prev_changed_lines=20)  # rejected, rejected
    rows[11].update(prev_id=rows[10]["id"], prev_changed_lines=50)  # too far
    return rows


def _entries():
    return [
        entry("gamma/three", sequence(["promoted", "rejected"])),  # 2 rows: filtered out
        entry("delta/four", [make_row(outcome="other") for _ in range(10)]),  # usable 0
        entry("alpha/one", sequence(["rejected"] * 3 + ["failed"] * 3 + ["promoted"] * 4)),
        entry("beta/two", _beta_rows(), status="closed"),
        entry("aaa/tie", sequence(["promoted"] * 3 + ["rejected"] * 3 + ["failed"] * 4)),
    ]


@pytest.fixture
def main_census():
    return measure.census(_entries())


# ---- shape -----------------------------------------------------------------


def test_table_is_markdown_with_a_header_a_separator_and_fourteen_columns(main_census):
    table = render.table(main_census, min_all=10)
    assert isinstance(table, str)
    cells = parse(table)
    header, separator = cells[0], cells[1]
    assert len(header) == COLUMNS
    assert len(separator) == COLUMNS
    assert all(re.fullmatch(r":?-+:?", c) for c in separator), separator
    for row in cells[2:]:
        assert len(row) == COLUMNS


def test_header_names_the_columns_in_the_documented_order(main_census):
    header = [c.lower() for c in parse(render.table(main_census, min_all=10))[0]]
    assert header[:7] == ["benchmark", "status", "all", "promoted", "rejected", "failed", "usable"]
    assert "smallest" in header[7]
    assert "gate" in header[8]
    assert "test" in header[9]
    assert "median" in header[10]
    assert "2048" in header[11].replace(",", "")
    assert "mixed" in header[12]
    assert "near" in header[13]


def test_table_is_deterministic(main_census):
    assert render.table(main_census, min_all=10) == render.table(main_census, min_all=10)


# ---- filter and sort ---------------------------------------------------------


def test_rows_are_filtered_by_min_all_and_sorted_by_usable_then_name(main_census):
    names = [row[0] for row in data_rows(render.table(main_census, min_all=10))]
    # usable: beta 12, aaa 10, alpha 10 (name breaks the tie), delta 0.
    # gamma has only 2 rows.
    assert names == ["beta/two", "aaa/tie", "alpha/one", "delta/four"]


def test_always_includes_a_small_benchmark_in_sorted_position(main_census):
    table = render.table(main_census, min_all=10, always=("gamma/three",))
    names = [row[0] for row in data_rows(table)]
    # gamma has 2 usable rows: after the 10s, before the 0
    assert names == ["beta/two", "aaa/tie", "alpha/one", "gamma/three", "delta/four"]


def test_always_naming_an_unknown_benchmark_changes_nothing(main_census):
    plain = render.table(main_census, min_all=10)
    assert render.table(main_census, min_all=10, always=("no/such",)) == plain


def test_min_all_is_inclusive_and_defaults_to_300():
    census = measure.census(
        [
            entry("big/300", [make_row(outcome="other") for _ in range(300)]),
            entry("big/299", [make_row(outcome="other") for _ in range(299)]),
        ]
    )
    names = [row[0] for row in data_rows(render.table(census))]
    assert names == ["big/300"]
    # equal usable counts (0): the name breaks the tie
    both = [row[0] for row in data_rows(render.table(census, always=("big/299",)))]
    assert both == ["big/299", "big/300"]


def test_no_benchmark_passes_the_filter_leaves_header_and_separator_only(main_census):
    assert len(parse(render.table(main_census, min_all=1000))) == 2
    assert len(parse(render.table(measure.census([])))) == 2


# ---- cells --------------------------------------------------------------------


def _row(census, name, **kw):
    table = render.table(census, min_all=10, **kw)
    (row,) = [r for r in data_rows(table) if r[0] == name]
    return row


def test_beta_row_identity_and_counts(main_census):
    row = _row(main_census, "beta/two")
    assert row[0] == "beta/two"
    assert row[1] == "closed"
    assert row[2] == "12"  # all
    assert row[3] == "4"  # promoted
    assert row[4] == "5"  # rejected
    assert row[5] == "3"  # failed
    assert row[6] == "12"  # usable


def test_beta_row_smallest_class_gate_and_test_rows(main_census):
    row = _row(main_census, "beta/two")
    assert "failed" in row[7] and ints(row[7]) == [3]
    assert row[8].lower() == "fail"  # 12 usable rows: far below 300
    # the last two of 12 rows are rejected: promoted, rejected, failed = 0, 2, 0
    assert ints(row[9]) == [0, 2, 0]


def test_beta_row_median_tokens_and_share(main_census):
    row = _row(main_census, "beta/two")
    assert row[10] == "60"
    assert row[11] != "n/a" and row[11] != ""


def test_beta_row_luck_cells(main_census):
    row = _row(main_census, "beta/two")
    assert ints(row[12]) == [1, 2]  # mixed identical groups over dup groups
    assert ints(row[13]) == [1, 3]  # near mixed over near pairs


def test_other_rows_cells(main_census):
    aaa = _row(main_census, "aaa/tie")
    assert aaa[1:7] == ["open", "10", "3", "3", "4", "10"]
    assert "promoted" in aaa[7] and ints(aaa[7]) == [3]  # tie of 3 and 3: promoted first
    assert ints(aaa[9]) == [0, 0, 2]
    assert aaa[10] == "50"
    assert ints(aaa[12]) == [0, 0]
    assert ints(aaa[13]) == [0, 0]

    alpha = _row(main_census, "alpha/one")
    assert alpha[1:7] == ["open", "10", "4", "3", "3", "10"]
    assert "failed" in alpha[7] and ints(alpha[7]) == [3]  # rejected 3, failed 3: failed first
    assert ints(alpha[9]) == [2, 0, 0]


def test_a_benchmark_with_no_usable_rows_shows_n_a_for_its_median(main_census):
    row = _row(main_census, "delta/four")
    assert row[2] == "10"
    assert row[3:7] == ["0", "0", "0", "0"]
    assert "failed" in row[7] and ints(row[7]) == [0]
    assert row[8].lower() == "fail"
    assert ints(row[9]) == [0, 0, 0]
    assert row[10] == "n/a"


def test_a_median_on_an_over_cap_row_is_n_a_but_the_share_is_not():
    rows = sequence(["rejected", "rejected", "rejected"])
    rows[0]["diff_tokens"] = 100
    rows[1]["diff_tokens"] = None
    rows[2]["diff_tokens"] = None
    census = measure.census([entry("cap/ped", rows)])
    (row,) = data_rows(render.table(census, min_all=3))
    assert row[6] == "3"
    assert row[10] == "n/a"  # p50 lands on an over-cap row
    assert row[11] != "n/a"  # one of three rows is within 2,048 tokens


def test_a_gate_pass_renders_as_pass():
    rows = sequence(["promoted"] * 60 + ["rejected"] * 120 + ["failed"] * 120)
    census = measure.census([entry("pass/ing", rows)])
    (row,) = data_rows(render.table(census))
    assert row[2] == "300"
    assert row[6] == "300"
    assert row[8].lower() == "pass"
    assert "promoted" in row[7] and ints(row[7]) == [60]


def test_none_never_prints_as_python_none(main_census):
    rows = sequence(["rejected", "rejected", "rejected"])
    for row in rows:
        row["diff_tokens"] = None
    census = measure.census(
        [entry("cap/all", rows), entry("empty/e", [make_row(outcome="other") for _ in range(3)])]
    )
    table = render.table(census, min_all=3)
    assert "None" not in table
    assert "None" not in render.table(main_census, min_all=10, always=("gamma/three",))
    cells = data_rows(table)
    assert [r[10] for r in cells] == ["n/a", "n/a"]
