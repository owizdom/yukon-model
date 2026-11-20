"""C2 (D7, D11) and C3 (D10): census/rows.py.

`build_rows(benchmark, subs, mirror, count_tokens, cap_bytes=1_000_000)` turns
one benchmark's submissions into rows. The git cases run on repositories built
in tmp_path; `mirror` is a bare repository holding the branch heads of an
"origin" built by tests/census/helpers.py.

The fake token counter splits on whitespace, so the diff of one changed line
in a four-line file (124 bytes of unified diff) has 20 tokens.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from census import gitio, rows
from tests.census.helpers import (
    ROW_KEYS,
    Origin,
    has_commit,
    heads_mirror,
    make_benchmark,
    make_sub,
)


class Recorder:
    """A token counter that splits on whitespace and remembers what it saw."""

    def __init__(self):
        self.texts: list[str] = []

    def __call__(self, text):
        self.texts.append(text)
        return len(text.split())


def count_words(text):
    return len(text.split())


def T(hour, minute=0, second=0):
    return f"2026-01-01T{hour:02d}:{minute:02d}:{second:02d}.000Z"


def by_id(row_list):
    return {row["id"]: row for row in row_list}


GIT_FIELDS = (
    "parent",
    "base_tree",
    "cand_tree",
    "diff_files",
    "diff_bytes",
    "diff_tokens",
    "prev_id",
    "prev_changed_lines",
)


# --------------------------------------------------------------------------
# D10 without git: sorting, keys, field derivation, mirror=None
# --------------------------------------------------------------------------


def _plain_subs():
    return [
        make_sub(
            "r1",
            kind="rejected",
            created_at="2026-01-03T00:00:00.000Z",
            commit="2" * 40,
            reason="timeout after 1,234 ms at https://x.io/y",
            score=3.0,
            note=None,
            solver="bob",
        ),
        make_sub(
            "p1",
            kind="promoted",
            created_at="2026-01-01T00:00:00.000Z",
            promoted_at="2026-01-02T00:00:00.000Z",
            commit="1" * 40,
            promoted_ref="9" * 40,
            score=12.5,
            note="Model: m-one\nHarness: h-one\nsome words",
            solver="zoë",
        ),
        make_sub(
            "o1",
            kind="cancelled",
            created_at="2026-01-04T00:00:00.000Z",
            commit=None,
        ),
        make_sub(
            "f1",
            kind="failed",
            created_at="2026-01-01T12:00:00.000Z",
            commit=None,
            promoted_ref="3" * 40,
            reason=None,
        ),
    ]


def test_rows_are_sorted_by_created_at_then_id():
    subs = [
        make_sub("c", created_at="2026-01-01T00:00:00.000Z"),
        make_sub("z", created_at="2025-12-31T23:59:59.000Z"),
        make_sub("a", created_at="2026-01-01T00:00:00.000Z"),
        make_sub("b", created_at="2026-01-01T00:00:00.000Z"),
        make_sub("m", created_at="2026-01-01T00:00:01.000Z"),
    ]
    built = rows.build_rows(make_benchmark(), subs, None, count_words)
    assert [r["id"] for r in built] == ["z", "a", "b", "c", "m"]


def test_one_row_per_submission_with_exactly_the_documented_keys():
    built = rows.build_rows(make_benchmark(), _plain_subs(), None, count_words)
    assert len(built) == 4
    for row in built:
        assert set(row) == ROW_KEYS


def test_no_submissions_no_rows():
    assert rows.build_rows(make_benchmark(), [], None, count_words) == []


def test_fields_are_copied_and_derived_from_the_record():
    built = by_id(rows.build_rows(make_benchmark(), _plain_subs(), None, count_words))

    p1 = built["p1"]
    assert p1["id"] == "p1"
    assert p1["created_at"] == "2026-01-01T00:00:00.000Z"
    assert p1["solver"] == "zoë"
    assert p1["outcome"] == "promoted"
    assert p1["reason"] is None
    assert p1["model"] == "m-one"
    assert p1["harness"] == "h-one"
    assert p1["commit"] == "1" * 40
    assert p1["commit_source"] == "submission"
    assert p1["score"] == 12.5
    assert p1["frontier_score"] is None  # no promotion finished before p1

    r1 = built["r1"]
    assert r1["outcome"] == "rejected"
    assert r1["solver"] == "bob"
    assert r1["reason"] == "timeout after N ms at <url>"
    assert r1["model"] is None and r1["harness"] is None
    assert r1["score"] == 3.0
    assert r1["frontier_score"] == 12.5  # p1 finished 01-02, before r1 on 01-03

    f1 = built["f1"]
    assert f1["outcome"] == "failed"
    assert f1["commit"] == "3" * 40
    assert f1["commit_source"] == "promoted"
    assert f1["reason"] is None
    assert f1["score"] is None
    assert f1["frontier_score"] is None  # p1 finishes after f1 is created

    o1 = built["o1"]
    assert o1["outcome"] == "other"
    assert o1["commit"] is None and o1["commit_source"] == "none"
    assert o1["frontier_score"] == 12.5


def test_empty_string_commit_fields_mean_no_commit():
    subs = [
        make_sub("e0", created_at=T(1), commit="", promoted_ref=""),
        make_sub("e1", created_at=T(2), commit="", promoted_ref="7" * 40),
        make_sub("e2", created_at=T(3), commit=None, promoted_ref=None),
    ]
    built = by_id(rows.build_rows(make_benchmark(), subs, None, count_words))
    assert (built["e0"]["commit"], built["e0"]["commit_source"]) == (None, "none")
    assert (built["e1"]["commit"], built["e1"]["commit_source"]) == ("7" * 40, "promoted")
    assert (built["e2"]["commit"], built["e2"]["commit_source"]) == (None, "none")


def test_an_empty_rejection_reason_stays_an_empty_string():
    subs = [
        make_sub("x1", created_at=T(1), reason=""),
        make_sub("x2", created_at=T(2), reason=None),
    ]
    built = by_id(rows.build_rows(make_benchmark(), subs, None, count_words))
    assert built["x1"]["reason"] == ""
    assert built["x2"]["reason"] is None


def test_mirror_none_makes_every_git_field_none():
    recorder = Recorder()
    built = rows.build_rows(make_benchmark(), _plain_subs(), None, recorder)
    for row in built:
        assert row["in_mirror"] is False
        assert row["recoverable"] is False
        for field in GIT_FIELDS:
            assert row[field] is None, field
    assert recorder.texts == []
    # the commit recorded in the API is still reported
    assert by_id(built)["r1"]["commit"] == "2" * 40


def test_rows_are_plain_json_values():
    built = rows.build_rows(make_benchmark(), _plain_subs(), None, count_words)
    assert json.loads(json.dumps(built)) == built


# --------------------------------------------------------------------------
# a repository with every kind of candidate commit
# --------------------------------------------------------------------------


def _tree(solve, readme="readme\n"):
    return {"README.md": readme, "solve.py": solve}


@pytest.fixture(scope="module")
def world(tmp_path_factory, module_environment):
    root = tmp_path_factory.mktemp("rows-world")
    origin = Origin(root / "origin.git")
    elsewhere = Origin(root / "elsewhere.git")

    b0 = origin.commit(_tree("a\nb\nc\nd\n"), branch="main")
    b1 = origin.commit(_tree("a\nb\nc\nd\nz\n"), parents=[b0], branch="tip")
    x1 = origin.commit(_tree("a\nB\nc\nd\n"), parents=[b0], branch="submissions/x1")
    x2 = origin.commit(_tree("a\nB\nC\nd\nE\n"), parents=[b0], branch="submissions/x2")
    x2dup = origin.commit(
        _tree("a\nB\nC\nd\nE\n"),
        parents=[b0],
        branch="submissions/x2dup",
        message="same content as x2, different commit",
    )
    unchanged = origin.commit(
        _tree("a\nb\nc\nd\n", readme="readme changed\n"),
        parents=[b0],
        branch="submissions/unchanged",
    )
    side = origin.commit(
        {"README.md": "side\n", "solve.py": "a\nb\nc\nd\n"}, branch="side"
    )
    merge = origin.commit(
        _tree("a\nb\nc\nd\nM\n"), parents=[b0, side], branch="submissions/merge"
    )
    y1 = origin.commit(_tree("a\nb\nc\nd\nQ\n"), parents=[b1], branch="submissions/y1")
    y2 = origin.commit(_tree("a\nb\nc\nd\nQ\nR\n"), parents=[b1], branch="submissions/y2")
    promoted = origin.commit(
        _tree("a\nb\nc\nd\nP\n"), parents=[b0], branch="promoted-p"
    )
    binary = origin.commit(
        _tree(b"\x00\x01binary\n"), parents=[b0], branch="submissions/binary"
    )
    missing = elsewhere.commit(_tree("only in another repository\n"))

    mirror = heads_mirror(origin.path, root / "mirror.git")
    assert not has_commit(mirror, missing)

    commits = dict(
        b0=b0, b1=b1, x1=x1, x2=x2, x2dup=x2dup, unchanged=unchanged, side=side,
        merge=merge, y1=y1, y2=y2, promoted=promoted, binary=binary, missing=missing,
    )
    S = make_sub
    subs = [
        # carol
        S("c1", kind="promoted", solver="carol", created_at=T(9), promoted_ref=promoted),
        S("c2", kind="rejected", solver="carol", created_at=T(9, 30), commit=merge),
        S("c3", kind="failed", solver="carol", created_at=T(9, 45), commit=missing),
        S("c4", kind="cancelled", solver="carol", created_at=T(9, 50)),
        S("c5", kind="rejected", solver="carol", created_at=T(9, 55), commit=binary),
        # alice
        S("a1", kind="rejected", solver="alice", created_at=T(10), commit=x1, score=5.5),
        S("a2", kind="rejected", solver="alice", created_at=T(11), commit=x2),
        S("a3", kind="failed", solver="alice", created_at=T(12), commit=x2dup),
        S("a4", kind="rejected", solver="alice", created_at=T(13), commit=y1),
        S("a5", kind="promoted", solver="alice", created_at=T(14), commit=y2),
        # bob
        S("b1", kind="rejected", solver="bob", created_at=T(10, 30), commit=x1),
        S("b2", kind="rejected", solver="bob", created_at=T(11, 30), commit=unchanged),
        S("b3", kind="accepted-unpromoted", solver="bob", created_at=T(12, 30), commit=y1),
        S("b4", kind="rejected", solver="bob", created_at=T(13, 30), commit=x2),
    ]
    benchmark = make_benchmark(editable=["solve.py"])
    recorder = Recorder()
    built = rows.build_rows(benchmark, subs, mirror, recorder)
    return SimpleNamespace(
        origin=origin,
        mirror=mirror,
        commits=commits,
        subs=subs,
        benchmark=benchmark,
        rows=built,
        by_id=by_id(built),
        recorder=recorder,
    )


def test_world_rows_are_sorted_and_complete(world):
    assert [r["id"] for r in world.rows] == [
        "c1", "c2", "c3", "c4", "c5", "a1", "b1", "a2", "b2", "a3", "b3", "a4", "b4", "a5",
    ]
    for row in world.rows:
        assert set(row) == ROW_KEYS


# ---- D7: recoverable ------------------------------------------------------


def test_changed_commit_is_recoverable_with_every_git_field(world):
    c = world.commits
    row = world.by_id["a1"]
    assert row["commit"] == c["x1"] and row["commit_source"] == "submission"
    assert row["in_mirror"] is True
    assert row["parent"] == c["b0"]
    assert row["recoverable"] is True
    assert row["base_tree"] == gitio.tree_id(world.mirror, c["b0"], ["solve.py"])
    assert row["cand_tree"] == gitio.tree_id(world.mirror, c["x1"], ["solve.py"])
    assert row["base_tree"] != row["cand_tree"]
    assert row["diff_files"] == 1
    assert row["diff_bytes"] == 124
    assert row["diff_tokens"] == 20
    assert row["score"] == 5.5


def test_diff_tokens_come_from_the_decoded_diff_text(world):
    texts = [t for t in world.recorder.texts if t.startswith("diff --git a/solve.py")]
    exact = [t for t in texts if t.endswith("@@ -1,4 +1,4 @@\n a\n-b\n+B\n c\n d\n")]
    assert exact, "the counter never received the diff of a1 as decoded text"
    assert all(isinstance(t, str) for t in world.recorder.texts)
    assert len(exact[0].encode()) == 124


def test_unchanged_editable_path_is_not_recoverable(world):
    row = world.by_id["b2"]
    assert row["in_mirror"] is True
    assert row["parent"] == world.commits["b0"]
    assert row["recoverable"] is False
    assert row["base_tree"] == row["cand_tree"]


def test_two_parent_commit_is_not_recoverable(world):
    row = world.by_id["c2"]
    assert row["in_mirror"] is True
    assert row["parent"] is None
    assert row["base_tree"] is None
    assert row["recoverable"] is False
    assert row["prev_id"] is None and row["prev_changed_lines"] is None


def test_commit_missing_from_the_mirror_is_not_recoverable(world):
    row = world.by_id["c3"]
    assert row["commit"] == world.commits["missing"]
    assert row["in_mirror"] is False
    assert row["recoverable"] is False
    for field in GIT_FIELDS:
        assert row[field] is None, field


def test_submission_without_any_commit(world):
    row = world.by_id["c4"]
    assert row["outcome"] == "other"
    assert row["commit"] is None and row["commit_source"] == "none"
    assert row["in_mirror"] is False and row["recoverable"] is False
    for field in GIT_FIELDS:
        assert row[field] is None, field


def test_promoted_source_ref_is_the_candidate_when_there_is_no_submission_commit(world):
    row = world.by_id["c1"]
    assert row["commit"] == world.commits["promoted"]
    assert row["commit_source"] == "promoted"
    assert row["in_mirror"] is True
    assert row["parent"] == world.commits["b0"]
    assert row["recoverable"] is True
    assert row["diff_files"] == 1


def test_a_binary_change_is_recoverable_and_counts_as_one_file(world):
    row = world.by_id["c5"]
    assert row["recoverable"] is True
    assert row["diff_files"] == 1


def test_recoverable_does_not_depend_on_the_outcome(world):
    row = world.by_id["b3"]
    assert row["outcome"] == "other"
    assert row["recoverable"] is True
    assert row["parent"] == world.commits["b1"]


def test_every_recoverable_row_changed_exactly_one_file(world):
    recoverable = [r for r in world.rows if r["recoverable"]]
    assert {r["id"] for r in recoverable} == {
        "c1", "c5", "a1", "a2", "a3", "a4", "a5", "b1", "b3", "b4",
    }
    assert all(r["diff_files"] == 1 for r in recoverable)


def test_identical_content_gives_identical_tree_ids_across_commits(world):
    r = world.by_id
    # a2 and a3 hold x2 and x2dup: different commits, same content
    assert r["a2"]["commit"] != r["a3"]["commit"]
    assert r["a2"]["cand_tree"] == r["a3"]["cand_tree"] == r["b4"]["cand_tree"]
    # a1 and b1 are the very same commit
    assert r["a1"]["cand_tree"] == r["b1"]["cand_tree"]
    # a4 was built on a later benchmark tip
    assert r["a4"]["base_tree"] != r["a1"]["base_tree"]
    assert r["a1"]["base_tree"] == r["a2"]["base_tree"] == r["b4"]["base_tree"]


# ---- D11: previous attempt on the same base -------------------------------


def test_previous_attempt_is_the_solvers_previous_recoverable_row_on_the_same_base(world):
    a2 = world.by_id["a2"]
    assert a2["prev_id"] == "a1"
    # X1 -> X2: line c becomes C (+1 -1) and line E is added (+1): 3 lines
    assert a2["prev_changed_lines"] == 3


def test_previous_attempt_needs_a_different_candidate_tree(world):
    # a3 holds the same content as a2
    assert world.by_id["a3"]["prev_id"] is None
    assert world.by_id["a3"]["prev_changed_lines"] is None


def test_previous_attempt_needs_the_same_base_tree(world):
    # a4 sits on the later tip; the row before it (a3) sits on the first
    assert world.by_id["a4"]["prev_id"] is None
    assert world.by_id["a4"]["prev_changed_lines"] is None


def test_previous_attempt_chain_continues_on_the_new_base(world):
    a5 = world.by_id["a5"]
    assert a5["prev_id"] == "a4"
    assert a5["prev_changed_lines"] == 1  # Q -> Q, R: one added line


def test_previous_attempt_is_per_solver(world):
    # b1 (bob) sits between a1 and a2 in time but must not be a2's predecessor
    assert world.by_id["b1"]["prev_id"] is None
    assert world.by_id["a2"]["prev_id"] == "a1"


def test_previous_attempt_skips_other_outcomes_and_unrecoverable_rows(world):
    # bob: b1 (x1), b2 (unrecoverable), b3 (outcome other, y1), b4 (x2)
    b4 = world.by_id["b4"]
    assert b4["prev_id"] == "b1"
    assert b4["prev_changed_lines"] == 3
    assert world.by_id["b2"]["prev_id"] is None
    assert world.by_id["b3"]["prev_id"] is None
    assert world.by_id["b3"]["prev_changed_lines"] is None


def test_previous_attempt_counts_a_binary_file_as_one_million_lines(world):
    c5 = world.by_id["c5"]
    assert c5["prev_id"] == "c1"  # carol: c1 (P) then c5 (binary), both on b0
    assert c5["prev_changed_lines"] == 1_000_000


def test_previous_attempt_is_none_for_first_rows_and_for_rows_without_a_diff(world):
    for row_id in ("c1", "c2", "c3", "c4", "a1", "b1"):
        row = world.by_id[row_id]
        assert row["prev_id"] is None, row_id
        assert row["prev_changed_lines"] is None, row_id


def test_exactly_these_rows_have_a_previous_attempt(world):
    with_prev = {r["id"] for r in world.rows if r["prev_id"] is not None}
    assert with_prev == {"a2", "a5", "b4", "c5"}


# ---- D9: the cap ----------------------------------------------------------


def test_over_cap_diff_is_not_tokenized(world):
    recorder = Recorder()
    built = rows.build_rows(
        world.benchmark, world.subs, world.mirror, recorder, cap_bytes=100
    )
    recoverable = [r for r in built if r["recoverable"]]
    assert recoverable  # still recoverable: over cap is a size fact, not a failure
    for row in recoverable:
        assert row["diff_tokens"] is None, row["id"]
        assert row["diff_bytes"] > 100
        assert row["diff_files"] == 1
    assert all(len(text.encode()) <= 100 for text in recorder.texts)


def test_cap_is_inclusive_a_diff_of_exactly_cap_bytes_is_tokenized(world):
    exact = rows.build_rows(
        world.benchmark, world.subs, world.mirror, count_words, cap_bytes=124
    )
    assert by_id(exact)["a1"]["diff_bytes"] == 124
    assert by_id(exact)["a1"]["diff_tokens"] == 20
    below = rows.build_rows(
        world.benchmark, world.subs, world.mirror, count_words, cap_bytes=123
    )
    assert by_id(below)["a1"]["diff_bytes"] == 124
    assert by_id(below)["a1"]["diff_tokens"] is None


def test_default_cap_is_one_million_bytes(world):
    built = rows.build_rows(world.benchmark, world.subs, world.mirror, count_words)
    assert by_id(built)["a1"]["diff_tokens"] == 20


def test_diff_is_decoded_as_utf8_with_replacement(tmp_path):
    origin = Origin(tmp_path / "o.git")
    b0 = origin.commit({"solve.py": b"caf\xe9\n"}, branch="main")
    c1 = origin.commit({"solve.py": b"caf\xe8\n"}, parents=[b0], branch="s")
    mirror = heads_mirror(origin.path, tmp_path / "m.git")
    recorder = Recorder()
    built = rows.build_rows(
        make_benchmark(editable=["solve.py"]),
        [make_sub("n1", commit=c1, created_at=T(1))],
        mirror,
        recorder,
    )
    assert built[0]["recoverable"] is True
    assert isinstance(built[0]["diff_tokens"], int)
    assert any("�" in text for text in recorder.texts)


# ---- D6 inside D7: rootDir and several editable paths ----------------------


@pytest.fixture(scope="module")
def pareto(tmp_path_factory, module_environment):
    root = tmp_path_factory.mktemp("pareto")
    origin = Origin(root / "pareto.git")
    files = {
        "pareto/cand/claim.json": "{}\n",
        "cand/claim.json": "{}\n",
        "pareto/readme.md": "r\n",
    }
    b0 = origin.commit(files, branch="main")
    k1 = origin.commit({**files, "pareto/cand/claim.json": '{"k":1}\n'}, parents=[b0], branch="s/k1")
    k2 = origin.commit({**files, "cand/claim.json": '{"k":2}\n'}, parents=[b0], branch="s/k2")
    k3 = origin.commit({**files, "pareto/readme.md": "changed\n"}, parents=[b0], branch="s/k3")
    k4 = origin.commit(
        {**files, "pareto/cand/claim.json": '{"k":4}\n', "pareto/readme.md": "both\n"},
        parents=[b0],
        branch="s/k4",
    )
    mirror = heads_mirror(origin.path, root / "mirror.git")
    subs = [
        make_sub("k1", commit=k1, created_at=T(1)),
        make_sub("k2", commit=k2, created_at=T(2)),
        make_sub("k3", commit=k3, created_at=T(3)),
        make_sub("k4", commit=k4, created_at=T(4)),
    ]
    return SimpleNamespace(mirror=mirror, subs=subs, b0=b0)


def _recoverable_ids(pareto, benchmark):
    built = rows.build_rows(benchmark, pareto.subs, pareto.mirror, count_words)
    return {r["id"] for r in built if r["recoverable"]}, by_id(built)


def test_root_dir_prefixes_the_editable_paths(pareto):
    bench = make_benchmark(editable=["cand"], root_dir="pareto")
    ids, built = _recoverable_ids(pareto, bench)
    # pareto/cand changed in k1 and k4; cand/ at the repo root (k2) and
    # pareto/readme.md (k3) are not editable
    assert ids == {"k1", "k4"}
    assert built["k1"]["base_tree"] == gitio.tree_id(pareto.mirror, pareto.b0, ["pareto/cand"])
    assert built["k4"]["diff_files"] == 1  # the readme change is outside the paths


def test_without_root_dir_the_editable_path_is_taken_as_written(pareto):
    bench = make_benchmark(editable=["cand"], root_dir=None)
    ids, _ = _recoverable_ids(pareto, bench)
    assert ids == {"k2"}


def test_empty_root_dir_adds_no_prefix(pareto):
    bench = make_benchmark(editable=["cand"], root_dir="")
    ids, _ = _recoverable_ids(pareto, bench)
    assert ids == {"k2"}


def test_several_editable_paths_are_all_diffed_and_identified_in_sorted_order(pareto):
    bench = make_benchmark(editable=["readme.md", "cand"], root_dir="pareto")
    ids, built = _recoverable_ids(pareto, bench)
    assert ids == {"k1", "k3", "k4"}
    assert built["k4"]["diff_files"] == 2
    sorted_paths = ["pareto/cand", "pareto/readme.md"]
    assert built["k1"]["base_tree"] == gitio.tree_id(pareto.mirror, pareto.b0, sorted_paths)
    assert built["k1"]["base_tree"] != gitio.tree_id(
        pareto.mirror, pareto.b0, list(reversed(sorted_paths))
    )


# --------------------------------------------------------------------------
# C3: byte identity and serialization
# --------------------------------------------------------------------------


def test_two_builds_from_the_same_inputs_write_byte_identical_files(world, tmp_path):
    first = rows.build_rows(world.benchmark, world.subs, world.mirror, count_words)
    second = rows.build_rows(world.benchmark, world.subs, world.mirror, count_words)
    one, two = tmp_path / "one.jsonl", tmp_path / "two.jsonl"
    rows.write_rows(one, first)
    rows.write_rows(two, second)
    assert one.read_bytes()
    assert one.read_bytes() == two.read_bytes()


def test_input_order_does_not_change_the_file(world, tmp_path):
    shuffled = list(reversed(world.subs))
    straight = rows.build_rows(world.benchmark, world.subs, world.mirror, count_words)
    turned = rows.build_rows(world.benchmark, shuffled, world.mirror, count_words)
    one, two = tmp_path / "one.jsonl", tmp_path / "two.jsonl"
    rows.write_rows(one, straight)
    rows.write_rows(two, turned)
    assert one.read_bytes() == two.read_bytes()


def test_written_rows_read_back_as_the_same_rows(world, tmp_path):
    path = tmp_path / "rows.jsonl"
    rows.write_rows(path, world.rows)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == world.rows


def test_write_rows_serialization_rules(tmp_path):
    path = tmp_path / "rows.jsonl"
    rows.write_rows(
        path,
        [
            {"b": 1, "a": "é", "c": None, "z": [1, 2], "d": {"y": True, "x": 1.5}},
            {"id": "second", "t": "line one\nline two", "k": "日本語"},
        ],
    )
    assert path.read_bytes() == (
        b'{"a":"\xc3\xa9","b":1,"c":null,"d":{"x":1.5,"y":true},"z":[1,2]}\n'
        b'{"id":"second","k":"\xe6\x97\xa5\xe6\x9c\xac\xe8\xaa\x9e","t":"line one\\nline two"}\n'
    )


def test_write_rows_of_no_rows_is_an_empty_file(tmp_path):
    path = tmp_path / "rows.jsonl"
    rows.write_rows(path, [])
    assert path.read_bytes() == b""


def test_a_built_row_serializes_to_the_documented_line(tmp_path):
    sub = make_sub(
        "s1",
        kind="rejected",
        created_at="2026-01-01T00:00:00.000Z",
        solver="zoë",
        commit="c" * 40,
        reason="bad 12",
        score=1.5,
        note="Model: m1\nHarness: h1",
    )
    built = rows.build_rows(make_benchmark(), [sub], None, count_words)
    path = tmp_path / "rows.jsonl"
    rows.write_rows(path, built)
    assert path.read_bytes() == (
        '{"base_tree":null,"cand_tree":null,'
        + '"commit":"' + "c" * 40 + '",'
        '"commit_source":"submission",'
        '"created_at":"2026-01-01T00:00:00.000Z",'
        '"diff_bytes":null,"diff_files":null,"diff_tokens":null,'
        '"frontier_score":null,"harness":"h1","id":"s1","in_mirror":false,'
        '"model":"m1","outcome":"rejected","parent":null,'
        '"prev_changed_lines":null,"prev_id":null,"reason":"bad N",'
        '"recoverable":false,"score":1.5,"solver":"zoë"}\n'
    ).encode("utf-8")


def test_previous_attempt_pairs_only_consecutive_rows_so_a_return_to_an_old_base_has_none(
    tmp_path, module_environment
):
    # D11: "For each consecutive pair (a, b) with the same base_tree ..."
    # One solver submits against base X, then base Y, then base X again. The
    # third row's consecutive predecessor sits on Y, so it has no previous
    # attempt even though the first row shares its base.
    origin = Origin(tmp_path / "origin.git")
    x = origin.commit(_tree("a\nb\nc\nd\n"), branch="main")
    y = origin.commit(_tree("a\nb\nc\nd\nz\n"), parents=[x], branch="tip")
    s1 = origin.commit(_tree("a\nB\nc\nd\n"), parents=[x], branch="submissions/s1")
    s2 = origin.commit(_tree("a\nb\nc\nd\nQ\n"), parents=[y], branch="submissions/s2")
    s3 = origin.commit(_tree("a\nb\nC\nd\n"), parents=[x], branch="submissions/s3")
    mirror = heads_mirror(origin.path, tmp_path / "mirror.git")
    subs = [
        make_sub("s1", kind="rejected", solver="sam", created_at=T(10), commit=s1),
        make_sub("s2", kind="rejected", solver="sam", created_at=T(11), commit=s2),
        make_sub("s3", kind="rejected", solver="sam", created_at=T(12), commit=s3),
    ]
    built = by_id(
        rows.build_rows(make_benchmark(editable=["solve.py"]), subs, mirror, count_words)
    )
    assert built["s1"]["base_tree"] == built["s3"]["base_tree"]  # same base X
    assert built["s2"]["base_tree"] != built["s1"]["base_tree"]  # Y differs
    assert all(r["recoverable"] for r in built.values())
    assert built["s2"]["prev_id"] is None  # X to Y: different bases
    assert built["s3"]["prev_id"] is None
    assert built["s3"]["prev_changed_lines"] is None
