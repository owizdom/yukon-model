"""C4 (M1 to M3), C5 (M4), C6 (M5 to M7), C7 (M8, M9): census/measure.py.

Every measure is a pure function over rows. Rows come from
tests/census/helpers.make_row: a usable row (graded, recoverable) unless a
test says otherwise. "Graded" rows are promoted, rejected or failed; "usable"
rows are graded and recoverable.
"""

from __future__ import annotations

import json
import random

import pytest

from census import measure
from tests.census.helpers import (
    make_benchmark,
    make_row,
    rows_in_order,
    ts,
    usable_counts,
)

ZERO_CLASSES = {"promoted": 0, "rejected": 0, "failed": 0}


def shuffled(items, seed=7):
    items = list(items)
    random.Random(seed).shuffle(items)
    return items


def no_commit(**kw):
    return make_row(
        commit=None, commit_source="none", in_mirror=False, recoverable=False, **kw
    )


# ==========================================================================
# M1. class counts
# ==========================================================================


def _count_rows():
    return [
        # promoted: 4 rows, 3 with a commit, 2 in the mirror, 1 recoverable
        make_row(id="p1", outcome="promoted"),
        make_row(id="p2", outcome="promoted", recoverable=False),
        make_row(id="p3", outcome="promoted", in_mirror=False, recoverable=False),
        no_commit(id="p4", outcome="promoted"),
        # rejected: 2 rows, all four counts equal
        make_row(id="r1", outcome="rejected"),
        make_row(id="r2", outcome="rejected"),
        # failed: 1 row without a commit
        no_commit(id="f1", outcome="failed"),
        # other: counted once under "other" and in no class
        make_row(id="o1", outcome="other"),
        no_commit(id="o2", outcome="other"),
        make_row(id="o3", outcome="other", in_mirror=False, recoverable=False),
    ]


def test_class_counts_hand_checked():
    assert measure.class_counts(shuffled(_count_rows())) == {
        "promoted": {"total": 4, "with_commit": 3, "in_mirror": 2, "recoverable": 1},
        "rejected": {"total": 2, "with_commit": 2, "in_mirror": 2, "recoverable": 2},
        "failed": {"total": 1, "with_commit": 0, "in_mirror": 0, "recoverable": 0},
        "other": 3,
        "all": 10,
    }


def test_class_counts_empty():
    zero = {"total": 0, "with_commit": 0, "in_mirror": 0, "recoverable": 0}
    assert measure.class_counts([]) == {
        "promoted": dict(zero),
        "rejected": dict(zero),
        "failed": dict(zero),
        "other": 0,
        "all": 0,
    }


def test_class_counts_only_other_rows():
    rows = [make_row(outcome="other"), no_commit(outcome="other")]
    counts = measure.class_counts(rows)
    assert counts["other"] == 2 and counts["all"] == 2
    for cls in ("promoted", "rejected", "failed"):
        assert counts[cls]["total"] == 0 and counts[cls]["recoverable"] == 0


# ==========================================================================
# M2. gate and pre-gate
# ==========================================================================


def test_gate_hand_checked_with_both_thresholds_exactly_met():
    rows = usable_counts(promoted=3, rejected=5, failed=2)
    rows += [make_row(outcome="other"), make_row(outcome="rejected", recoverable=False)]
    assert measure.gate(shuffled(rows), min_rows=10, min_class=2) == {
        "usable": 10,
        "by_class": {"promoted": 3, "rejected": 5, "failed": 2},
        "smallest_class": "failed",
        "smallest": 2,
        "passes": True,
    }


@pytest.mark.parametrize(
    "promoted, rejected, failed, passes",
    [
        (3, 5, 2, True),  # usable 10 == min_rows, smallest 2 == min_class
        (4, 4, 2, True),
        (3, 4, 2, False),  # usable 9 < 10
        (4, 5, 1, False),  # smallest 1 < 2
        (10, 0, 0, False),  # usable is enough but two classes are empty
        (0, 0, 0, False),
    ],
)
def test_gate_passes_only_when_both_thresholds_are_met(promoted, rejected, failed, passes):
    rows = usable_counts(promoted, rejected, failed)
    result = measure.gate(rows, min_rows=10, min_class=2)
    assert result["passes"] is passes
    assert result["usable"] == promoted + rejected + failed


@pytest.mark.parametrize(
    "promoted, rejected, failed, passes",
    [
        (60, 120, 120, True),  # 300 usable, smallest class 60
        (60, 120, 119, False),  # 299 usable
        (59, 121, 120, False),  # 300 usable, smallest class 59
        (100, 100, 100, True),
    ],
)
def test_gate_defaults_are_300_rows_and_60_in_the_smallest_class(
    promoted, rejected, failed, passes
):
    rows = usable_counts(promoted, rejected, failed)
    assert measure.gate(rows)["passes"] is passes


@pytest.mark.parametrize(
    "promoted, rejected, failed, expected_class",
    [
        (5, 5, 5, "failed"),  # three-way tie: failed first
        (5, 5, 9, "promoted"),  # promoted before rejected
        (9, 5, 5, "failed"),  # failed before rejected
        (5, 9, 5, "failed"),  # failed before promoted
        (5, 9, 9, "promoted"),
        (9, 5, 9, "rejected"),
        (9, 9, 5, "failed"),
    ],
)
def test_gate_ties_for_the_smallest_class_resolve_failed_promoted_rejected(
    promoted, rejected, failed, expected_class
):
    result = measure.gate(usable_counts(promoted, rejected, failed), min_rows=1, min_class=1)
    assert result["smallest_class"] == expected_class
    assert result["smallest"] == 5


def test_gate_empty():
    assert measure.gate([]) == {
        "usable": 0,
        "by_class": dict(ZERO_CLASSES),
        "smallest_class": "failed",
        "smallest": 0,
        "passes": False,
    }


def test_gate_by_class_always_has_all_three_classes():
    result = measure.gate(usable_counts(promoted=2), min_rows=1, min_class=1)
    assert result["by_class"] == {"promoted": 2, "rejected": 0, "failed": 0}
    assert result["passes"] is False


def test_gate_ignores_other_outcomes_and_unrecoverable_rows():
    rows = usable_counts(promoted=1, rejected=1, failed=1)
    rows += [make_row(outcome="other") for _ in range(5)]
    rows += [make_row(outcome="promoted", recoverable=False) for _ in range(5)]
    rows += [no_commit(outcome="failed") for _ in range(5)]
    result = measure.gate(rows, min_rows=1, min_class=1)
    assert result["usable"] == 3
    assert result["by_class"] == {"promoted": 1, "rejected": 1, "failed": 1}


def _with_commit_only(outcome, n):
    return [
        make_row(outcome=outcome, in_mirror=False, recoverable=False) for _ in range(n)
    ]


def test_pre_gate_counts_graded_rows_with_a_commit_and_needs_no_mirror():
    rows = (
        _with_commit_only("promoted", 2)
        + _with_commit_only("rejected", 2)
        + _with_commit_only("failed", 2)
    )
    assert measure.pre_gate(rows, min_rows=6, min_class=2) is True
    assert measure.pre_gate(rows, min_rows=7, min_class=2) is False
    assert measure.pre_gate(rows, min_rows=6, min_class=3) is False


def test_pre_gate_ignores_rows_without_a_commit_and_other_outcomes():
    rows = _with_commit_only("promoted", 1) + _with_commit_only("rejected", 3)
    rows += _with_commit_only("failed", 3)
    rows += [no_commit(outcome="promoted") for _ in range(5)]
    rows += [make_row(outcome="other") for _ in range(5)]
    # promoted has 1 row with a commit: the five without one do not help
    assert measure.pre_gate(rows, min_rows=7, min_class=2) is False
    assert measure.pre_gate(rows, min_rows=7, min_class=1) is True


def test_pre_gate_uses_the_same_default_thresholds():
    def with_commit(p, r, f):
        return (
            _with_commit_only("promoted", p)
            + _with_commit_only("rejected", r)
            + _with_commit_only("failed", f)
        )

    assert measure.pre_gate(with_commit(60, 120, 120)) is True
    assert measure.pre_gate(with_commit(60, 120, 119)) is False
    assert measure.pre_gate(with_commit(59, 121, 120)) is False


def test_pre_gate_empty():
    assert measure.pre_gate([]) is False


# ==========================================================================
# M3. split preview
# ==========================================================================

CLASS_SEQUENCE = [
    "promoted", "rejected", "failed", "rejected", "promoted",
    "rejected", "failed", "rejected", "rejected", "failed",
]


def test_split_preview_takes_the_last_fifth_as_test():
    rows = rows_in_order(CLASS_SEQUENCE)
    assert measure.split_preview(shuffled(rows)) == {
        "n_train": 8,
        "n_test": 2,
        "train_by_class": {"promoted": 2, "rejected": 4, "failed": 2},
        "test_by_class": {"promoted": 0, "rejected": 1, "failed": 1},
        "test_starts_at": ts(8),
    }


def test_split_preview_test_percent_is_a_parameter():
    rows = rows_in_order(CLASS_SEQUENCE)
    assert measure.split_preview(rows, test_percent=50) == {
        "n_train": 5,
        "n_test": 5,
        "train_by_class": {"promoted": 2, "rejected": 2, "failed": 1},
        "test_by_class": {"promoted": 0, "rejected": 3, "failed": 2},
        "test_starts_at": ts(5),
    }


def test_split_preview_rounds_the_test_size_down():
    rows = rows_in_order(["rejected"] * 7)  # 7 * 20 // 100 = 1
    result = measure.split_preview(rows)
    assert (result["n_train"], result["n_test"]) == (6, 1)
    assert result["test_starts_at"] == ts(6)


def test_split_preview_too_few_rows_for_a_test_set():
    rows = rows_in_order(["promoted", "rejected", "failed", "rejected"])  # 4 * 20 // 100 = 0
    assert measure.split_preview(rows) == {
        "n_train": 4,
        "n_test": 0,
        "train_by_class": {"promoted": 1, "rejected": 2, "failed": 1},
        "test_by_class": dict(ZERO_CLASSES),
        "test_starts_at": None,
    }


def test_split_preview_empty():
    assert measure.split_preview([]) == {
        "n_train": 0,
        "n_test": 0,
        "train_by_class": dict(ZERO_CLASSES),
        "test_by_class": dict(ZERO_CLASSES),
        "test_starts_at": None,
    }


def test_split_preview_tied_timestamp_at_the_boundary_moves_to_training():
    rows = rows_in_order(CLASS_SEQUENCE)
    rows[8]["created_at"] = rows[7]["created_at"]  # r0007 and r0008 tie
    result = measure.split_preview(shuffled(rows))
    # the two test rows would be r0008 and r0009; r0008 ties r0007, so it trains
    assert (result["n_train"], result["n_test"]) == (9, 1)
    assert result["test_by_class"] == {"promoted": 0, "rejected": 0, "failed": 1}
    assert result["test_starts_at"] == ts(9)


def test_split_preview_a_chain_of_ties_can_empty_the_test_set():
    rows = rows_in_order(CLASS_SEQUENCE)
    rows[8]["created_at"] = rows[7]["created_at"]
    rows[9]["created_at"] = rows[7]["created_at"]  # r0007, r0008, r0009 all tie
    result = measure.split_preview(shuffled(rows))
    assert (result["n_train"], result["n_test"]) == (10, 0)
    assert result["test_by_class"] == dict(ZERO_CLASSES)
    assert result["test_starts_at"] is None


def test_split_preview_ties_inside_the_test_set_are_kept():
    rows = rows_in_order(CLASS_SEQUENCE)
    rows[9]["created_at"] = rows[8]["created_at"]  # the two test rows tie
    result = measure.split_preview(rows)
    assert (result["n_train"], result["n_test"]) == (8, 2)
    assert result["test_starts_at"] == ts(8)


def test_split_preview_only_usable_rows_take_part():
    rows = rows_in_order(CLASS_SEQUENCE)
    junk = [
        make_row(id="late-other", outcome="other", created_at=ts(50)),
        make_row(id="late-unrecoverable", outcome="rejected", created_at=ts(60), recoverable=False),
        no_commit(id="late-no-commit", outcome="failed", created_at=ts(70)),
    ]
    assert measure.split_preview(shuffled(rows + junk)) == measure.split_preview(rows)


def test_split_preview_has_exactly_the_documented_keys():
    result = measure.split_preview(rows_in_order(CLASS_SEQUENCE))
    assert set(result) == {
        "n_train", "n_test", "train_by_class", "test_by_class", "test_starts_at",
    }


# ==========================================================================
# M4. sizes
# ==========================================================================

DEFAULT_BUDGETS = (1024, 2048, 4096, 8192)


def token_rows(values):
    return shuffled([make_row(diff_tokens=v) for v in values])


def test_size_stats_hand_checked_ten_rows():
    result = measure.size_stats(token_rows(range(10, 101, 10)))
    assert result == {
        "n": 10,
        "over_cap": 0,
        "p10": 10,  # ceil(0.1 * 10) - 1 = index 0
        "p50": 50,  # ceil(0.5 * 10) - 1 = index 4
        "p90": 90,  # ceil(0.9 * 10) - 1 = index 8
        "within": {1024: 10, 2048: 10, 4096: 10, 8192: 10},
    }


@pytest.mark.parametrize(
    "values, p10, p50, p90",
    [
        ([42], 42, 42, 42),
        ([10, 20], 10, 10, 20),  # p50 of two rows is the first: ceil(1.0) - 1 = 0
        ([5, 15, 25, 35, 45, 55, 65], 5, 35, 65),  # indices 0, 3, 6
        (list(range(1, 31)), 3, 15, 27),  # indices 2, 14, 26: exact multiples
    ],
)
def test_size_stats_nearest_rank_percentiles(values, p10, p50, p90):
    result = measure.size_stats(token_rows(values))
    assert (result["p10"], result["p50"], result["p90"]) == (p10, p50, p90)
    assert result["n"] == len(values)


def test_size_stats_over_cap_rows_sort_last_and_percentile_on_one_is_none():
    result = measure.size_stats(token_rows([300, None, 100, None, 200]))
    # sorted: 100 200 300 over over -> indices 0, 2, 4
    assert result["n"] == 5
    assert result["over_cap"] == 2
    assert result["p10"] == 100
    assert result["p50"] == 300
    assert result["p90"] is None
    assert result["within"] == {1024: 3, 2048: 3, 4096: 3, 8192: 3}


def test_size_stats_median_can_land_on_an_over_cap_row():
    result = measure.size_stats(token_rows([100, None, None, None]))
    # sorted: 100 over over over -> indices 0, 1, 3
    assert result["p10"] == 100
    assert result["p50"] is None
    assert result["p90"] is None
    assert result["over_cap"] == 3


def test_size_stats_all_rows_over_cap():
    result = measure.size_stats(token_rows([None, None]))
    assert result == {
        "n": 2,
        "over_cap": 2,
        "p10": None,
        "p50": None,
        "p90": None,
        "within": {1024: 0, 2048: 0, 4096: 0, 8192: 0},
    }


def test_size_stats_within_budget_is_inclusive():
    values = [1024, 1025, 2048, 2049, 4096, 4097, 8192, 8193, None]
    result = measure.size_stats(token_rows(values))
    assert result["within"] == {1024: 1, 2048: 3, 4096: 5, 8192: 7}
    assert result["n"] == 9 and result["over_cap"] == 1
    # sorted: ... 8193 over -> indices 0, 4, 8
    assert (result["p10"], result["p50"], result["p90"]) == (1024, 4096, None)


def test_size_stats_budgets_are_a_parameter():
    result = measure.size_stats(token_rows([5, 10, 15, 20, 25]), budgets=(10, 20))
    assert result["within"] == {10: 2, 20: 4}
    assert (result["p10"], result["p50"], result["p90"]) == (5, 15, 25)


def test_size_stats_empty_input_gives_none_percentiles_and_zero_counts():
    assert measure.size_stats([]) == {
        "n": 0,
        "over_cap": 0,
        "p10": None,
        "p50": None,
        "p90": None,
        "within": {1024: 0, 2048: 0, 4096: 0, 8192: 0},
    }


def test_size_stats_only_usable_rows_count():
    rows = token_rows(range(10, 101, 10))
    junk = [
        make_row(outcome="other", diff_tokens=1),
        make_row(outcome="rejected", recoverable=False, diff_tokens=10**6),
        no_commit(outcome="failed", diff_tokens=None),
    ]
    assert measure.size_stats(shuffled(rows + junk)) == measure.size_stats(rows)


# ==========================================================================
# M5. luck, identical input
# ==========================================================================


def _grouped(base, cand, *outcomes, **kw):
    return [make_row(base_tree=base, cand_tree=cand, outcome=o, **kw) for o in outcomes]


def test_luck_identical_hand_checked():
    rows = (
        _grouped("b1", "c1", "promoted", "rejected")  # mixed
        + _grouped("b1", "c2", "rejected", "rejected", "rejected")  # dup, not mixed
        + _grouped("b2", "c1", "failed", "rejected", "promoted")  # mixed, same cand, other base
        + _grouped("b1", "c3", "promoted")  # a single row is not a group
        + _grouped("b1", "c4", "promoted", "rejected")  # mixed
        + _grouped("b3", "c1", "failed", "rejected")  # mixed
        # none of these may join the (b1, c1) group
        + _grouped("b1", "c1", "other")
        + _grouped("b1", "c1", "rejected", recoverable=False)
    )
    assert measure.luck_identical(shuffled(rows)) == {
        "rows": 13,
        "dup_groups": 5,
        "dup_rows": 12,
        "mixed_groups": 4,
        "mixed_rows": 9,
        "mixed_by_outcomes": {
            "promoted+rejected": 2,
            "failed+promoted+rejected": 1,
            "failed+rejected": 1,
        },
    }


def test_luck_identical_groups_are_the_pair_of_trees_not_the_candidate_alone():
    rows = _grouped("b1", "c1", "promoted") + _grouped("b2", "c1", "rejected")
    result = measure.luck_identical(rows)
    assert result["rows"] == 2
    assert result["dup_groups"] == 0 and result["mixed_groups"] == 0


def test_luck_identical_outcome_key_lists_outcomes_in_sorted_order():
    rows = _grouped("b", "c", "rejected", "promoted", "failed")
    assert measure.luck_identical(rows)["mixed_by_outcomes"] == {
        "failed+promoted+rejected": 1
    }


def test_luck_identical_empty():
    assert measure.luck_identical([]) == {
        "rows": 0,
        "dup_groups": 0,
        "dup_rows": 0,
        "mixed_groups": 0,
        "mixed_rows": 0,
        "mixed_by_outcomes": {},
    }


# ==========================================================================
# M6. luck, judge noise
# ==========================================================================


def _scored(cand, score, outcome="rejected", **kw):
    return make_row(cand_tree=cand, score=score, outcome=outcome, **kw)


def _noise_rows():
    rows = [
        # T1: scores 10, 10 -> spread 0
        _scored("T1", 10.0),
        _scored("T1", 10.0, outcome="failed"),
        # T2: 8, 12 -> median 10, spread 4 / 10; the other-outcome row and
        # the row without a score are not part of the group
        _scored("T2", 8.0),
        _scored("T2", 12.0, outcome="promoted"),
        _scored("T2", 1000.0, outcome="other"),
        _scored("T2", None),
        # T3: -10 and -6 -> median -8, spread 4 / 8; graded rows count even
        # when they are not recoverable
        _scored("T3", -10.0),
        _scored("T3", -6.0, recoverable=False),
        # T4: 100, 100, 150 -> median 100, spread 50 / 100
        _scored("T4", 100.0),
        _scored("T4", 100.0),
        _scored("T4", 150.0),
        # T5: -1 and 1 -> median 0, no spread
        _scored("T5", -1.0),
        _scored("T5", 1.0),
        # T6: a single row is not a group
        _scored("T6", 7.0),
        # T7: 10, 30 -> median 20, spread 20 / 20
        _scored("T7", 10.0),
        _scored("T7", 30.0),
        # rows without a cand_tree are never grouped
        make_row(cand_tree=None, score=1.0),
        make_row(cand_tree=None, score=100.0),
    ]
    # spreads sorted: 0, 0.4, 0.5, 0.5, 1.0
    # rejected rows with a score and a non-zero frontier score:
    rows += [
        _scored("R1", 10.0, frontier_score=10.0),  # 0.0 -> within
        _scored("R2", 4.0, frontier_score=10.0),  # 0.6 -> within
        _scored("R3", 30.0, frontier_score=10.0),  # 2.0 -> outside
        _scored("R4", 5.0, frontier_score=0.0),  # zero frontier: not counted
        _scored("R5", 5.0, frontier_score=None),  # no frontier: not counted
        _scored("R6", None, frontier_score=10.0),  # no score: not counted
        _scored("R7", 5.0, outcome="failed", frontier_score=10.0),  # not rejected
        _scored("R8", 5.0, outcome="promoted", frontier_score=10.0),  # not rejected
        _scored("R9", -9.0, frontier_score=-10.0),  # |1| / 10 = 0.1 -> within
        _scored("R10", 20.0, frontier_score=10.0),  # 10 / 10 = 1.0, equal to p90 -> within
        make_row(cand_tree=None, score=10.0, frontier_score=10.0),  # no cand_tree still counts
    ]
    return rows


def test_luck_noise_hand_checked():
    assert measure.luck_noise(shuffled(_noise_rows())) == {
        "groups": 5,
        "groups_nonzero": 4,
        "spread_p50": 0.5,
        "spread_p90": 1.0,
        "rejected_scored": 6,
        "rejected_within_p90": 5,
    }


def test_luck_noise_median_of_an_even_group_is_the_mean_of_the_middle_two():
    rows = [_scored("E", s) for s in (20.0, 40.0, 80.0, 100.0)]
    result = measure.luck_noise(rows)
    # median 60, spread (100 - 20) / 60
    assert result["groups"] == 1 and result["groups_nonzero"] == 1
    assert result["spread_p50"] == pytest.approx(80 / 60)
    assert result["spread_p90"] == pytest.approx(80 / 60)


def test_luck_noise_groups_with_median_zero_are_dropped():
    rows = [_scored("Z", -1.0), _scored("Z", 1.0), _scored("Y", 0.0), _scored("Y", 0.0)]
    result = measure.luck_noise(rows)
    assert result["groups"] == 0
    assert result["spread_p50"] is None and result["spread_p90"] is None


def test_luck_noise_without_a_spread_the_within_count_is_none():
    rows = [_scored("only", 5.0, frontier_score=10.0)]
    assert measure.luck_noise(rows) == {
        "groups": 0,
        "groups_nonzero": 0,
        "spread_p50": None,
        "spread_p90": None,
        "rejected_scored": 1,
        "rejected_within_p90": None,
    }


def test_luck_noise_empty():
    assert measure.luck_noise([]) == {
        "groups": 0,
        "groups_nonzero": 0,
        "spread_p50": None,
        "spread_p90": None,
        "rejected_scored": 0,
        "rejected_within_p90": None,
    }


# ==========================================================================
# M7. luck, near-identical attempts
# ==========================================================================


def _near_rows():
    earlier = lambda id, outcome: make_row(id=id, outcome=outcome)
    later = lambda id, outcome, prev_id, lines: make_row(
        id=id, outcome=outcome, prev_id=prev_id, prev_changed_lines=lines
    )
    return [
        earlier("a1", "rejected"), later("b1", "promoted", "a1", 5),  # near, mixed
        earlier("a2", "rejected"), later("b2", "rejected", "a2", 20),  # near (== max), same
        earlier("a3", "failed"), later("b3", "rejected", "a3", 21),  # not near
        earlier("a4", "failed"), later("b4", "rejected", "a4", 0),  # near, mixed
        earlier("a5", "promoted"), later("b5", "failed", "a5", 3),  # near, mixed
        make_row(id="b6", outcome="rejected"),  # no prev_id: not a pair
        # not usable: never part of a pair
        make_row(id="x7", outcome="rejected", recoverable=False, prev_id="a1", prev_changed_lines=1),
        make_row(id="x8", outcome="other", prev_id="a1", prev_changed_lines=1),
    ]


def test_luck_near_hand_checked_with_the_default_limit():
    assert measure.luck_near(shuffled(_near_rows())) == {
        "pairs": 5,
        "near_pairs": 4,
        "near_mixed": 3,
        "near_mixed_by_outcomes": {
            "promoted+rejected": 1,
            "failed+rejected": 1,
            "failed+promoted": 1,
        },
    }


def test_luck_near_max_lines_is_a_parameter():
    assert measure.luck_near(_near_rows(), max_lines=4) == {
        "pairs": 5,
        "near_pairs": 2,
        "near_mixed": 2,
        "near_mixed_by_outcomes": {"failed+rejected": 1, "failed+promoted": 1},
    }
    assert measure.luck_near(_near_rows(), max_lines=0) == {
        "pairs": 5,
        "near_pairs": 1,
        "near_mixed": 1,
        "near_mixed_by_outcomes": {"failed+rejected": 1},
    }


def test_luck_near_empty():
    assert measure.luck_near([]) == {
        "pairs": 0,
        "near_pairs": 0,
        "near_mixed": 0,
        "near_mixed_by_outcomes": {},
    }


def test_luck_near_rows_without_any_previous_attempt_make_no_pairs():
    rows = usable_counts(promoted=2, rejected=2, failed=2)
    assert measure.luck_near(rows)["pairs"] == 0


# ==========================================================================
# M8. tallies
# ==========================================================================


def _as_lists(pairs):
    return [list(pair) for pair in pairs]


def _model_rows():
    values = (
        ["A"] * 3 + ["B"] * 3 + ["C"] + [None] * 2
    )
    rows = [make_row(model=v) for v in values]
    # tallies run over all rows: other outcomes and unrecoverable ones included
    rows[0]["outcome"] = "other"
    rows[3]["recoverable"] = False
    return shuffled(rows)


def test_line_tally_hand_checked_with_a_tie():
    result = measure.line_tally(_model_rows(), "model")
    assert set(result) == {"present", "distinct", "top"}
    assert result["present"] == 7
    assert result["distinct"] == 3
    # A and B tie on 3: the smaller value first
    assert _as_lists(result["top"]) == [["A", 3], ["B", 3], ["C", 1]]


def test_line_tally_ordering_and_top_limit():
    counts = {"v1": 5, "v2": 4, "v3": 4, "v4": 3, "v5": 2, "v6": 2, "v7": 1}
    rows = shuffled(
        [make_row(harness=value) for value, n in counts.items() for _ in range(n)]
        + [make_row(harness=None)]
    )
    default = measure.line_tally(rows, "harness")
    assert default["present"] == 21 and default["distinct"] == 7
    assert _as_lists(default["top"]) == [
        ["v1", 5], ["v2", 4], ["v3", 4], ["v4", 3], ["v5", 2],
    ]
    assert _as_lists(measure.line_tally(rows, "harness", top=3)["top"]) == [
        ["v1", 5], ["v2", 4], ["v3", 4],
    ]
    assert _as_lists(measure.line_tally(rows, "harness", top=10)["top"]) == [
        ["v1", 5], ["v2", 4], ["v3", 4], ["v4", 3], ["v5", 2], ["v6", 2], ["v7", 1],
    ]


def test_line_tally_keys_are_independent():
    rows = [make_row(model="m", harness=None), make_row(model=None, harness="h")]
    assert measure.line_tally(rows, "model")["present"] == 1
    assert measure.line_tally(rows, "harness")["present"] == 1
    assert _as_lists(measure.line_tally(rows, "harness")["top"]) == [["h", 1]]


def test_line_tally_empty_and_all_none():
    empty = {"present": 0, "distinct": 0, "top": []}
    assert measure.line_tally([], "model") == empty
    assert measure.line_tally([make_row(model=None)] * 3, "model") == empty


def _reason_rows():
    def r(outcome, reason):
        return make_row(outcome=outcome, reason=reason)

    return shuffled(
        [r("rejected", "timeout")] * 3
        + [r("rejected", "build error")] * 2
        + [r("rejected", "bad score")] * 2
        + [r("rejected", None)] * 2
        + [r("failed", "crash"), r("failed", None)]
        + [r("promoted", "ignored"), r("other", "ignored too")]
    )


def test_reason_tally_hand_checked_with_ties_and_none():
    result = measure.reason_tally(_reason_rows(), "rejected")
    assert isinstance(result, list)
    # three reasons tie on 2: ascending by value, with None tallied as "none"
    assert _as_lists(result) == [
        ["timeout", 3], ["bad score", 2], ["build error", 2], ["none", 2],
    ]


def test_reason_tally_only_counts_rows_of_that_outcome():
    assert _as_lists(measure.reason_tally(_reason_rows(), "failed")) == [
        ["crash", 1], ["none", 1],
    ]
    assert _as_lists(measure.reason_tally(_reason_rows(), "promoted")) == [["ignored", 1]]


def test_reason_tally_top_limit():
    rows = [make_row(outcome="rejected", reason=f"reason {i}") for i in range(8)]
    assert len(measure.reason_tally(rows, "rejected")) == 5
    assert _as_lists(measure.reason_tally(rows, "rejected", top=2)) == [
        ["reason 0", 1], ["reason 1", 1],
    ]


def test_reason_tally_empty():
    assert measure.reason_tally([], "rejected") == []
    assert measure.reason_tally(_reason_rows(), "cancelled") == []


# ==========================================================================
# M9. census
# ==========================================================================

ITEM_KEYS = {
    "name", "id", "status", "source_url", "mirrored", "first_at", "last_at",
    "solvers", "counts", "gate", "split", "sizes", "luck_identical",
    "luck_noise", "luck_near", "model", "harness", "reasons",
}


def entry(name, rows, *, status="open", mirrored=True, url=None):
    return {
        "benchmark": make_benchmark(
            id=f"id-{name}",
            name=name,
            status=status,
            source_url=url or f"https://github.com/{name}",
        ),
        "rows": rows,
        "mirrored": mirrored,
    }


def _entry_rows():
    return [
        make_row(
            id="e3", created_at=ts(30), solver="bob", outcome="failed",
            reason="crash 1", model="m1", harness="h1",
        ),
        make_row(id="e1", created_at=ts(10), solver="alice", outcome="rejected", reason="slow"),
        make_row(id="e4", created_at=ts(40), solver=None, outcome="promoted", model="m1"),
        make_row(id="e2", created_at=ts(20), solver="alice", outcome="other"),
    ]


def test_census_returns_benchmarks_sorted_by_name():
    entries = [entry("zeta/z", []), entry("alpha/a", []), entry("mid/m", [])]
    result = measure.census(entries)
    assert set(result) == {"benchmarks"}
    assert [b["name"] for b in result["benchmarks"]] == ["alpha/a", "mid/m", "zeta/z"]


def test_census_no_entries():
    assert measure.census([]) == {"benchmarks": []}


def test_census_item_has_exactly_the_documented_keys_and_identity_fields():
    entries = [
        entry("zeta/z", _entry_rows(), status="closed", mirrored=False,
              url="https://github.com/zeta/z-repo"),
    ]
    (item,) = measure.census(entries)["benchmarks"]
    assert set(item) == ITEM_KEYS
    assert item["name"] == "zeta/z"
    assert item["id"] == "id-zeta/z"
    assert item["status"] == "closed"
    assert item["source_url"] == "https://github.com/zeta/z-repo"
    assert item["mirrored"] is False


def test_census_first_and_last_created_at():
    (item,) = measure.census([entry("a/a", shuffled(_entry_rows()))])["benchmarks"]
    assert item["first_at"] == ts(10)
    assert item["last_at"] == ts(40)


def test_census_counts_distinct_non_none_solvers():
    (item,) = measure.census([entry("a/a", _entry_rows())])["benchmarks"]
    # alice and bob. The contract does not say whether `solvers` holds the
    # count or the list of them; either reading is accepted here.
    assert item["solvers"] == 2 or item["solvers"] == ["alice", "bob"]


def test_census_carries_the_results_of_m1_to_m8():
    rows = _entry_rows()
    (item,) = measure.census([entry("a/a", rows)])["benchmarks"]
    assert item["counts"] == measure.class_counts(rows)
    assert item["gate"] == measure.gate(rows)
    assert item["split"] == measure.split_preview(rows)
    assert item["sizes"] == measure.size_stats(rows)
    assert item["luck_identical"] == measure.luck_identical(rows)
    assert item["luck_noise"] == measure.luck_noise(rows)
    assert item["luck_near"] == measure.luck_near(rows)
    assert item["model"] == measure.line_tally(rows, "model")
    assert item["harness"] == measure.line_tally(rows, "harness")
    assert item["reasons"] == {
        "rejected": measure.reason_tally(rows, "rejected"),
        "failed": measure.reason_tally(rows, "failed"),
    }
    assert set(item["reasons"]) == {"rejected", "failed"}


def test_census_known_values_for_one_benchmark():
    (item,) = measure.census([entry("a/a", _entry_rows())])["benchmarks"]
    assert item["counts"]["all"] == 4
    assert item["counts"]["other"] == 1
    assert item["counts"]["promoted"]["total"] == 1
    assert item["gate"]["usable"] == 3
    assert item["model"]["present"] == 2
    assert [list(p) for p in item["reasons"]["failed"]] == [["crash 1", 1]]


def test_census_benchmark_with_no_rows():
    (item,) = measure.census([entry("empty/e", [], mirrored=False)])["benchmarks"]
    assert item["first_at"] is None and item["last_at"] is None
    assert item["solvers"] == 0 or item["solvers"] == []
    assert item["counts"] == measure.class_counts([])
    assert item["gate"]["passes"] is False
    assert item["sizes"]["p50"] is None


def test_census_is_json_serializable():
    result = measure.census(
        [entry("a/a", _entry_rows()), entry("b/b", [], mirrored=False)]
    )
    assert json.loads(json.dumps(result))["benchmarks"][0]["name"] == "a/a"


def test_luck_noise_divides_the_distance_by_the_frontier_score_not_the_score():
    # "abs(score - frontier_score) / abs(frontier_score) <= spread_p90"
    # One group, 7 and 13: median 10, spread 6 / 10 = 0.6, so spread_p90 = 0.6.
    # Rejected rows, frontier score 10 each, distance over |frontier_score|:
    #   score 20: 10 / 10 = 1.0   outside (over 0.6)
    #   score 24: 14 / 10 = 1.4   outside
    #   score  5:  5 / 10 = 0.5   within
    # Dividing by abs(score) instead would give 10/20 = 0.5 and 14/24 = 0.58
    # (both within) and 5/5 = 1.0 (outside): 2 within, not the right 1.
    rows = [
        _scored("G", 7.0),
        _scored("G", 13.0),
        _scored("A", 20.0, frontier_score=10.0),
        _scored("B", 24.0, frontier_score=10.0),
        _scored("C", 5.0, frontier_score=10.0),
    ]
    result = measure.luck_noise(rows)
    assert result["spread_p90"] == pytest.approx(0.6)
    assert result["rejected_scored"] == 3
    assert result["rejected_within_p90"] == 1
