"""T1 nearmiss/select.py: is_near, classify, select."""

from __future__ import annotations

import pytest

from tests.nearmiss.helpers import near_row


@pytest.fixture
def sel():
    from nearmiss import select

    return select


# ---- is_near ---------------------------------------------------------------


def test_is_near_true_inside_tolerance(sel):
    assert sel.is_near(100.5, 100.0) is True


def test_is_near_false_outside_tolerance(sel):
    assert sel.is_near(102.0, 100.0) is False


def test_is_near_boundary_is_inclusive(sel):
    # 0.5 / 50 == 0.01 exactly in floating point
    assert sel.is_near(50.5, 50.0, tolerance=0.01) is True
    assert sel.is_near(1.0, 2.0, tolerance=0.5) is True
    assert sel.is_near(101.0, 100.0, tolerance=1.0 / 100.0) is True


def test_is_near_just_past_the_boundary_is_false(sel):
    assert sel.is_near(1.0, 2.0, tolerance=0.4999) is False


def test_is_near_is_symmetric_below_the_frontier(sel):
    assert sel.is_near(99.5, 100.0) is True
    assert sel.is_near(98.0, 100.0) is False


def test_is_near_distance_is_relative_to_the_absolute_frontier(sel):
    assert sel.is_near(-100.5, -100.0) is True
    assert sel.is_near(-102.0, -100.0) is False


def test_is_near_zero_frontier_is_false(sel):
    assert sel.is_near(0.0, 0.0) is False
    assert sel.is_near(0.001, 0.0) is False
    assert sel.is_near(0.001, 0.0, tolerance=1e9) is False


def test_is_near_none_on_either_side_is_false(sel):
    assert sel.is_near(None, 100.0) is False
    assert sel.is_near(100.0, None) is False
    assert sel.is_near(None, None) is False


def test_is_near_default_tolerance_is_one_percent(sel):
    assert sel.is_near(101.0, 100.0) is True
    assert sel.is_near(101.5, 100.0) is False


def test_is_near_returns_a_bool(sel):
    assert isinstance(sel.is_near(100.0, 100.0), bool)
    assert isinstance(sel.is_near(None, 1.0), bool)


# ---- classify --------------------------------------------------------------


def test_classify_improved_but_short(sel):
    assert sel.classify("Score fell short of the required margin") == "improved_but_short"


def test_classify_did_not_improve(sel):
    assert sel.classify("Score did not improve") == "did_not_improve"


def test_classify_other_and_none(sel):
    assert sel.classify("build failed") == "other"
    assert sel.classify("") == "other"
    assert sel.classify(None) == "other"


def test_classify_ignores_case(sel):
    assert sel.classify("FELL SHORT OF THE REQUIRED minimum") == "improved_but_short"
    assert sel.classify("It Did Not Improve") == "did_not_improve"


def test_classify_improved_but_short_wins_when_both_phrases_appear(sel):
    both = "did not improve, and also fell short of the required bar"
    assert sel.classify(both) == "improved_but_short"


def test_classify_needs_the_full_phrase(sel):
    assert sel.classify("fell short of the") == "other"
    assert sel.classify("did not") == "other"


# ---- select ----------------------------------------------------------------


def ids(rows):
    return [r["id"] for r in rows]


def test_select_keys(sel):
    assert set(sel.select([])) == {"near", "kept", "dropped"}
    assert sel.select([]) == {"near": [], "kept": [], "dropped": []}


def test_select_near_only_rejected_rows(sel):
    rows = [
        near_row(id="a", outcome="rejected"),
        near_row(id="b", outcome="promoted"),
        near_row(id="c", outcome="failed"),
        near_row(id="d", outcome="other"),
    ]
    assert ids(sel.select(rows)["near"]) == ["a"]


def test_select_near_needs_numeric_scores_and_nonzero_frontier(sel):
    rows = [
        near_row(id="ok"),
        near_row(id="noscore", score=None),
        near_row(id="nofront", frontier_score=None),
        near_row(id="zero", frontier_score=0.0, score=0.0),
        near_row(id="far", score=150.0),
    ]
    assert ids(sel.select(rows)["near"]) == ["ok"]


def test_select_keeps_input_order(sel):
    rows = [near_row(id="z"), near_row(id="a"), near_row(id="m")]
    out = sel.select(rows)
    assert ids(out["near"]) == ["z", "a", "m"]
    assert ids(out["kept"]) == ["z", "a", "m"]


def test_select_tolerance_argument(sel):
    rows = [near_row(id="a", score=103.0)]
    assert sel.select(rows)["near"] == []
    assert ids(sel.select(rows, tolerance=0.05)["near"]) == ["a"]


def test_select_kept_needs_commit_parent_mirror_recoverable(sel):
    rows = [
        near_row(id="ok"),
        near_row(id="nocommit", commit=None),
        near_row(id="noparent", parent=None),
        near_row(id="nomirror", in_mirror=False),
        near_row(id="norecover", recoverable=False),
    ]
    out = sel.select(rows)
    assert ids(out["kept"]) == ["ok"]
    assert len(out["near"]) == 5


def test_select_in_mirror_and_recoverable_must_be_exactly_true(sel):
    rows = [
        near_row(id="none_mirror", in_mirror=None),
        near_row(id="none_recover", recoverable=None),
        near_row(id="one", in_mirror=1),
    ]
    out = sel.select(rows)
    assert out["kept"] == []
    assert len(out["dropped"]) == 3


def test_select_missing_parent_with_empty_string_is_not_kept(sel):
    rows = [near_row(id="a", parent=""), near_row(id="b", commit="")]
    assert sel.select(rows)["kept"] == []


def test_select_dropped_shape_and_reasons(sel):
    rows = [
        near_row(id="a", commit=None),
        near_row(id="b", in_mirror=False),
        near_row(id="c", recoverable=False),
    ]
    dropped = sel.select(rows)["dropped"]
    assert dropped == [
        {"id": "a", "why": "no_commit"},
        {"id": "b", "why": "not_in_mirror"},
        {"id": "c", "why": "not_recoverable"},
    ]


def test_select_dropped_why_is_the_first_that_applies(sel):
    rows = [
        near_row(id="a", commit=None, in_mirror=False, recoverable=False),
        near_row(id="b", in_mirror=False, recoverable=False),
        near_row(id="c", recoverable=False),
    ]
    why = {d["id"]: d["why"] for d in sel.select(rows)["dropped"]}
    assert why["a"] == "no_commit"
    assert why["b"] == "not_in_mirror"
    assert why["c"] == "not_recoverable"


def test_select_missing_parent_with_everything_else_fine_is_dropped(sel):
    out = sel.select([near_row(id="a", parent=None)])
    assert out["kept"] == []
    assert [d["id"] for d in out["dropped"]] == ["a"]
    assert out["dropped"][0]["why"] in {"no_commit", "not_in_mirror", "not_recoverable"}


def test_select_partition_invariant(sel):
    rows = [
        near_row(id="1"),
        near_row(id="2", commit=None),
        near_row(id="3", in_mirror=False),
        near_row(id="4", recoverable=False),
        near_row(id="5", score=None),
        near_row(id="6", outcome="promoted"),
        near_row(id="7"),
    ]
    out = sel.select(rows)
    assert len(out["near"]) == len(out["kept"]) + len(out["dropped"])
    kept = set(ids(out["kept"]))
    dropped = {d["id"] for d in out["dropped"]}
    assert kept | dropped == set(ids(out["near"]))
    assert not kept & dropped


def test_select_does_not_mutate_rows(sel):
    rows = [near_row(id="a"), near_row(id="b", commit=None)]
    before = [dict(r) for r in rows]
    sel.select(rows)
    assert rows == before
