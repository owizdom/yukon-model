"""C1: census/records.py, definitions D1 to D6 of docs/specs/census-contract.md.

Every record here carries every key the API documents (section 2), with None
for an absent value, the way the API returns them.
"""

from __future__ import annotations

import pytest

from census import records
from tests.census.helpers import make_benchmark, make_sub


# --------------------------------------------------------------------------
# D1. outcome
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "status, promotion, expected",
    [
        ("accepted", "promoted", "promoted"),
        ("rejected", None, "rejected"),
        ("rejected", "failed", "rejected"),
        ("rejected", "promoted", "rejected"),
        ("failed", None, "failed"),
        ("failed", "failed", "failed"),
        ("failed", "promoted", "failed"),
        # everything else is "other"
        ("accepted", None, "other"),
        ("accepted", "failed", "other"),
        ("cancelled", None, "other"),
        ("cancelled", "promoted", "other"),
        ("pending", None, "other"),
        ("", None, "other"),
    ],
)
def test_outcome_table(status, promotion, expected):
    sub = make_sub("s", status=status, promotion=promotion)
    assert records.outcome(sub) == expected


def test_outcome_returns_a_plain_string():
    assert type(records.outcome(make_sub("s", kind="promoted"))) is str


# --------------------------------------------------------------------------
# D2. candidate commit
# --------------------------------------------------------------------------

SHA_A = "a" * 40
SHA_B = "b" * 40


def test_candidate_commit_prefers_the_submission_commit():
    sub = make_sub("s", commit=SHA_A, promoted_ref=SHA_B)
    assert records.candidate_commit(sub) == (SHA_A, "submission")


def test_candidate_commit_falls_back_to_the_promoted_ref():
    sub = make_sub("s", commit=None, promoted_ref=SHA_B)
    assert records.candidate_commit(sub) == (SHA_B, "promoted")


def test_candidate_commit_empty_submission_commit_counts_as_absent():
    sub = make_sub("s", commit="", promoted_ref=SHA_B)
    assert records.candidate_commit(sub) == (SHA_B, "promoted")


@pytest.mark.parametrize(
    "commit, promoted_ref",
    [(None, None), ("", ""), ("", None), (None, "")],
)
def test_candidate_commit_none_when_both_absent_or_empty(commit, promoted_ref):
    sub = make_sub("s", commit=commit, promoted_ref=promoted_ref)
    assert records.candidate_commit(sub) == (None, "none")


def test_candidate_commit_returns_a_tuple():
    result = records.candidate_commit(make_sub("s", commit=SHA_A))
    assert isinstance(result, tuple) and len(result) == 2


# --------------------------------------------------------------------------
# D3. note lines
# --------------------------------------------------------------------------

NOTE_CASES = [
    # (note, model, harness)
    (None, None, None),
    ("", None, None),
    ("Model: claude-opus\nHarness: claude-code", "claude-opus", "claude-code"),
    ("Harness: h\nModel: m", "m", "h"),
    ("intro words\nModel: m\nmiddle words\nHarness: h\ntail words", "m", "h"),
    ("Model: m1\ncontinued text on the next line", "m1", None),
    ("Harness: h1\nno model line at all", None, "h1"),
    # first matching line wins
    ("Model: first\nModel: second", "first", None),
    ("Harness: first\nHarness: second", None, "first"),
    # spaces and tabs around the value are removed, nothing else is
    ("Model:\t  spaced value \t\nHarness:\t h \t", "spaced value", "h"),
    ("Model:tight\nHarness:tight2", "tight", "tight2"),
    # the value is everything after the label's colon
    ("Model: org/name:latest\nHarness: a: b", "org/name:latest", "a: b"),
    # empty values are None
    ("Model:\nHarness: h", None, "h"),
    ("Model:   \t \nHarness:\t", None, None),
    # matching is case-sensitive and anchored at the start of the line
    ("model: lower\nharness: lower", None, None),
    ("MODEL: upper\nHARNESS: upper", None, None),
    ("The Model: inside\nmy Harness: inside", None, None),
    (" Model: indented\n\tHarness: tabbed", None, None),
    ("Models: plural\nHarnesses: plural", None, None),
    ("No labels here\nat all", None, None),
]


@pytest.mark.parametrize("note, model, harness", NOTE_CASES)
def test_model_line(note, model, harness):
    assert records.model_line(note) == model


@pytest.mark.parametrize("note, model, harness", NOTE_CASES)
def test_harness_line(note, model, harness):
    assert records.harness_line(note) == harness


# --------------------------------------------------------------------------
# D4. reason
# --------------------------------------------------------------------------

UUID_1 = "1e072437-0a1b-4c2d-8e3f-0123456789ab"
UUID_2 = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

REASON_CASES = [
    (None, None),
    ("", ""),
    ("plain words stay", "plain words stay"),
    # URLs
    ("see https://example.com/a/b for details", "see <url> for details"),
    ("see http://example.com/x for details", "see <url> for details"),
    ("two https://a.io/1 and https://b.io/2 here", "two <url> and <url> here"),
    # URLs are replaced before digits, so the 12 inside is not turned into N
    ("https://github.com/org/repo/pull/12", "<url>"),
    # UUIDs
    (f"run {UUID_1} failed", "run <id> failed"),
    (f"two {UUID_1} and {UUID_2}", "two <id> and <id>"),
    (f"id={UUID_1}, retry", "id=<id>, retry"),
    # URLs are replaced before UUIDs, so a UUID inside a URL leaves one <url>
    (f"https://yukon.example/s/{UUID_1}", "<url>"),
    # UUIDs are replaced before digits, so the digits inside are not N
    (UUID_1, "<id>"),
    # digit runs, with , or . between digits
    ("score 12345 below 100", "score N below N"),
    ("took 1,234 ms", "took N ms"),
    ("ratio 3.14 and 1,234,567.89", "ratio N and N"),
    ("1.2.3", "N"),
    ("gpt5 v2 step12b", "gptN vN stepNb"),
    # a comma or period that is not between digits is not part of the run
    ("took 3, then 4.", "took N, then N."),
    ("version 1.", "version N."),
]


@pytest.mark.parametrize("raw, expected", REASON_CASES)
def test_normalize_reason(raw, expected):
    assert records.normalize_reason(raw) == expected


def test_normalize_reason_none_stays_none_and_empty_stays_empty():
    assert records.normalize_reason(None) is None
    assert records.normalize_reason("") == ""


def test_normalize_reason_cuts_to_80_characters():
    assert records.normalize_reason("x" * 100) == "x" * 80
    assert records.normalize_reason("x" * 81) == "x" * 80
    assert records.normalize_reason("x" * 80) == "x" * 80
    assert records.normalize_reason("x" * 79) == "x" * 79


def test_normalize_reason_cut_comes_after_url_replacement():
    # After replacement this is 76 + len(" <url>") = 82 characters, cut to 80.
    # Cutting first would leave 80 characters of the raw text and then expand.
    raw = "a" * 76 + " https://example.com/some/long/path"
    assert records.normalize_reason(raw) == "a" * 76 + " <ur"


def test_normalize_reason_cut_comes_after_uuid_replacement():
    # After replacement this is 70 + 1 + len("<id>") = 75 characters: no cut.
    # Cutting first would split the UUID and leave it unreplaced.
    raw = "d" * 70 + " " + UUID_1
    assert records.normalize_reason(raw) == "d" * 70 + " <id>"


# --------------------------------------------------------------------------
# D5. frontier score
# --------------------------------------------------------------------------


def _frontier_subs():
    S = make_sub
    day = lambda d, h=0: f"2026-01-{d:02d}T{h:02d}:00:00.000Z"
    return [
        # promoted, finishes 01-02, score 10
        S("A", kind="promoted", created_at=day(1), promoted_at=day(2), score=10.0),
        S("B", kind="rejected", created_at=day(3), score=3.0),
        # promoted, finishes 01-05, score 12
        S("C", kind="promoted", created_at=day(4), promoted_at=day(5), score=12.0),
        S("D", kind="failed", created_at=day(6)),
        # created exactly when C's promotion finished: not strictly earlier
        S("E", kind="rejected", created_at=day(5)),
        # promoted but no score: ignored
        S("F", kind="promoted", created_at=day(6, 12), promoted_at=day(7), score=None),
        # rejected with a finish time and a score: not promoted, ignored
        S("G", kind="rejected", created_at=day(7, 6), promoted_at=day(7, 1), score=99.0),
        # promoted but no finish time: ignored
        S("H", kind="promoted", created_at=day(7, 7), promoted_at=None, score=99.0),
        # promoted 01-09, score 11: later than C but lower than C
        S("I", kind="promoted", created_at=day(8), promoted_at=day(9), score=11.0),
        S("J", kind="cancelled", created_at=day(10)),
        # accepted whose promotion failed: not promoted, ignored
        S(
            "K",
            status="accepted",
            promotion="failed",
            created_at=day(2, 12),
            promoted_at=day(9, 12),
            score=50.0,
        ),
    ]


def test_frontier_scores_hand_checked():
    subs = _frontier_subs()
    assert records.frontier_scores(subs) == {
        "A": None,  # no promotion finished before 01-01
        "B": 10.0,  # A finished 01-02 < 01-03
        "C": 10.0,  # A finished 01-02 < 01-04
        "D": 12.0,  # C is the latest promotion before 01-06
        "E": 10.0,  # C finished at E's createdAt exactly: not strictly earlier
        "F": 12.0,  # F's own promotion finishes later than F is created
        "G": 12.0,  # F (no score) and G (not promoted) are ignored
        "H": 12.0,  # H (no finish time) is ignored
        "I": 12.0,  # F and H still ignored
        "J": 11.0,  # I is the latest promotion before 01-10, though C scored higher
        "K": 10.0,  # only A finished before 01-02T12
    }


def test_frontier_scores_do_not_depend_on_input_order():
    subs = _frontier_subs()
    expected = records.frontier_scores(subs)
    assert records.frontier_scores(list(reversed(subs))) == expected
    shuffled = subs[5:] + subs[:5]
    assert records.frontier_scores(shuffled) == expected


def test_frontier_scores_has_a_key_for_every_submission():
    subs = _frontier_subs()
    assert set(records.frontier_scores(subs)) == {s["id"] for s in subs}


def test_frontier_scores_empty():
    assert records.frontier_scores([]) == {}


def test_frontier_scores_all_none_without_any_promotion():
    subs = [
        make_sub("x", kind="rejected", created_at="2026-02-01T00:00:00.000Z"),
        make_sub("y", kind="failed", created_at="2026-02-02T00:00:00.000Z"),
    ]
    assert records.frontier_scores(subs) == {"x": None, "y": None}


# --------------------------------------------------------------------------
# D6. repo paths
# --------------------------------------------------------------------------


def test_repo_paths_sorted_without_root_dir():
    bench = make_benchmark(editable=["src/b.py", "README.md", "src/a.py"], root_dir=None)
    assert records.repo_paths(bench) == ["README.md", "src/a.py", "src/b.py"]


def test_repo_paths_prefixed_with_root_dir():
    bench = make_benchmark(editable=["candidates/poseidon"], root_dir="pareto")
    assert records.repo_paths(bench) == ["pareto/candidates/poseidon"]


def test_repo_paths_prefix_every_path_and_keep_sorted_order():
    bench = make_benchmark(editable=["z.txt", "a/b.txt", "m.txt"], root_dir="pareto")
    assert records.repo_paths(bench) == [
        "pareto/a/b.txt",
        "pareto/m.txt",
        "pareto/z.txt",
    ]


def test_repo_paths_empty_root_dir_adds_no_prefix():
    bench = make_benchmark(editable=["solve.py"], root_dir="")
    assert records.repo_paths(bench) == ["solve.py"]


def test_repo_paths_no_editable_paths():
    assert records.repo_paths(make_benchmark(editable=[], root_dir="pareto")) == []
    assert records.repo_paths(make_benchmark(editable=[], root_dir=None)) == []


def test_repo_paths_returns_a_list():
    assert type(records.repo_paths(make_benchmark(editable=["a"]))) is list
