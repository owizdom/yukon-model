"""T1 nearmiss/extract.py: record and run."""

from __future__ import annotations

import json

import pytest

from tests.nearmiss.helpers import (
    SAME,
    SHORT,
    diff_of,
    fake_diff_for,
    near_row,
    read_lines,
    read_records,
    sha,
    tree_bytes,
)

RECORD_KEYS = {
    "id",
    "created_at",
    "commit",
    "parent",
    "score",
    "frontier_score",
    "gap",
    "reason",
    "reason_class",
    "diff_tokens",
    "diff_bytes",
    "diff_sha256",
}


@pytest.fixture
def ex():
    from nearmiss import extract

    return extract


# ---- record ----------------------------------------------------------------


def test_record_has_exactly_the_contract_keys(ex):
    rec = ex.record(near_row(id="a"), b"diff bytes")
    assert set(rec) == RECORD_KEYS


def test_record_names_nobody(ex):
    rec = ex.record(near_row(id="a", solver="alice", model="m", harness="h"), b"x")
    for banned in ("solver", "model", "harness"):
        assert banned not in rec
    assert "alice" not in json.dumps(rec)


def test_record_copies_row_fields(ex):
    row = near_row(
        id="a",
        created_at="2026-02-03T04:05:06.000Z",
        commit="c" * 40,
        parent="p" * 40,
        score=100.5,
        frontier_score=100.0,
        reason=SHORT,
        diff_tokens=77,
    )
    rec = ex.record(row, b"zz")
    assert rec["id"] == "a"
    assert rec["created_at"] == "2026-02-03T04:05:06.000Z"
    assert rec["commit"] == "c" * 40
    assert rec["parent"] == "p" * 40
    assert rec["score"] == 100.5
    assert rec["frontier_score"] == 100.0
    assert rec["reason"] == SHORT
    assert rec["diff_tokens"] == 77


def test_record_gap_is_the_relative_distance(ex):
    assert ex.record(near_row(score=100.5, frontier_score=100.0), b"x")["gap"] == pytest.approx(0.005)
    assert ex.record(near_row(score=99.0, frontier_score=100.0), b"x")["gap"] == pytest.approx(0.01)
    assert ex.record(near_row(score=-101.0, frontier_score=-100.0), b"x")["gap"] == pytest.approx(0.01)


def test_record_diff_bytes_and_sha(ex):
    diff = "h\u00e9llo\n".encode()
    rec = ex.record(near_row(), diff)
    assert rec["diff_bytes"] == len(diff) == 7
    assert rec["diff_sha256"] == sha(diff)


def test_record_reason_class(ex):
    assert ex.record(near_row(reason=SHORT), b"x")["reason_class"] == "improved_but_short"
    assert ex.record(near_row(reason=SAME), b"x")["reason_class"] == "did_not_improve"
    assert ex.record(near_row(reason="weird"), b"x")["reason_class"] == "other"
    assert ex.record(near_row(reason=None), b"x")["reason_class"] == "other"


# ---- run -------------------------------------------------------------------


def rows_set():
    return [
        near_row(id="b", created_at="2026-01-01T00:00:02.000Z", commit="cb", reason=SAME),
        near_row(id="a", created_at="2026-01-01T00:00:02.000Z", commit="ca", reason=SHORT),
        near_row(id="c", created_at="2026-01-01T00:00:01.000Z", commit="cc", reason=SAME),
        near_row(id="far", commit="cf", score=200.0),
        near_row(id="promo", commit="cp", outcome="promoted"),
    ]


def run(ex, tmp_path, rows=None, diff_for=None, name="bench", **kw):
    return ex.run(
        rows_set() if rows is None else rows,
        diff_for or fake_diff_for(),
        tmp_path / "out",
        name,
        **kw,
    )


def test_run_writes_one_record_per_kept_row_sorted_by_created_at_then_id(ex, tmp_path):
    run(ex, tmp_path)
    recs = read_records(tmp_path / "out" / "bench.jsonl")
    assert [r["id"] for r in recs] == ["c", "a", "b"]


def test_run_jsonl_is_compact_sorted_keys_one_per_line(ex, tmp_path):
    run(ex, tmp_path)
    raw = (tmp_path / "out" / "bench.jsonl").read_bytes()
    assert raw.endswith(b"\n")
    for line in raw.decode("utf-8").splitlines():
        rec = json.loads(line)
        assert line == json.dumps(rec, sort_keys=True, separators=(",", ":"))


def test_run_records_have_the_contract_keys_and_match_diffs(ex, tmp_path):
    run(ex, tmp_path)
    for rec in read_records(tmp_path / "out" / "bench.jsonl"):
        assert set(rec) == RECORD_KEYS
        expected = fake_diff_for()(rec["parent"], rec["commit"])
        assert rec["diff_sha256"] == sha(expected)
        assert rec["diff_bytes"] == len(expected)


def test_run_passes_parent_then_commit_to_diff_for(ex, tmp_path):
    seen = []

    def diff_for(parent, commit):
        seen.append((parent, commit))
        return b"d"

    run(ex, tmp_path, rows=[near_row(id="a", parent="PAR", commit="COM")], diff_for=diff_for)
    assert seen == [("PAR", "COM")]


def test_run_writes_diff_files_unchanged(ex, tmp_path):
    table = {"ca": b"\x00\xffbinary\r\n", "cb": diff_of("b"), "cc": b"no trailing newline"}
    run(ex, tmp_path, diff_for=fake_diff_for(table))
    base = tmp_path / "out" / "diffs" / "bench"
    assert (base / "a.diff").read_bytes() == table["ca"]
    assert (base / "b.diff").read_bytes() == table["cb"]
    assert (base / "c.diff").read_bytes() == table["cc"]


def test_run_writes_no_diff_for_unkept_rows(ex, tmp_path):
    run(ex, tmp_path)
    files = sorted(p.name for p in (tmp_path / "out" / "diffs" / "bench").iterdir())
    assert files == ["a.diff", "b.diff", "c.diff"]


def test_run_result_shape_and_counts(ex, tmp_path):
    result = run(ex, tmp_path)
    assert set(result) == {
        "name",
        "near",
        "kept",
        "dropped",
        "did_not_improve",
        "improved_but_short",
        "other",
    }
    assert result["name"] == "bench"
    assert result["near"] == 3
    assert result["kept"] == 3
    assert result["dropped"] == {}
    assert result["did_not_improve"] == 2
    assert result["improved_but_short"] == 1
    assert result["other"] == 0


def test_run_class_counts_sum_to_kept(ex, tmp_path):
    rows = rows_set() + [near_row(id="o", commit="co", reason="weird")]
    result = run(ex, tmp_path, rows=rows)
    assert result["other"] == 1
    assert result["did_not_improve"] + result["improved_but_short"] + result["other"] == result["kept"]


def test_run_class_counts_are_over_kept_rows_only(ex, tmp_path):
    rows = [
        near_row(id="a", commit="ca", reason=SHORT),
        near_row(id="b", commit="cb", reason=SHORT, in_mirror=False),
        near_row(id="c", commit="cc", reason=SAME),
    ]
    result = run(ex, tmp_path, rows=rows)
    assert result["near"] == 3
    assert result["kept"] == 2
    assert result["improved_but_short"] == 1
    assert result["did_not_improve"] == 1
    assert result["dropped"] == {"not_in_mirror": 1}


def test_run_selection_drops_are_written_to_the_dropped_file(ex, tmp_path):
    rows = [
        near_row(id="ok", commit="c1"),
        near_row(id="n", commit=None),
        near_row(id="m", in_mirror=False),
        near_row(id="r", recoverable=False),
    ]
    result = run(ex, tmp_path, rows=rows)
    dropped = read_records(tmp_path / "out" / "bench.dropped.jsonl")
    assert sorted(dropped, key=lambda d: d["id"]) == [
        {"id": "m", "why": "not_in_mirror"},
        {"id": "n", "why": "no_commit"},
        {"id": "r", "why": "not_recoverable"},
    ]
    assert result["dropped"] == {"no_commit": 1, "not_in_mirror": 1, "not_recoverable": 1}


def test_run_dropped_file_is_compact_sorted_utf8_with_trailing_newline(ex, tmp_path):
    run(ex, tmp_path, rows=[near_row(id="n", commit=None), near_row(id="ok", commit="c1")])
    raw = (tmp_path / "out" / "bench.dropped.jsonl").read_bytes()
    assert raw.endswith(b"\n")
    for line in raw.decode("utf-8").splitlines():
        assert line == json.dumps(json.loads(line), sort_keys=True, separators=(",", ":"))


def test_run_diff_failure_moves_row_to_dropped(ex, tmp_path):
    table = {"cb": RuntimeError("git exploded")}
    result = run(ex, tmp_path, diff_for=fake_diff_for(table))
    assert result["kept"] == 2
    assert result["near"] == 3
    assert result["dropped"] == {"diff_failed": 1}
    assert not (tmp_path / "out" / "diffs" / "bench" / "b.diff").exists()
    assert "b" not in [r["id"] for r in read_records(tmp_path / "out" / "bench.jsonl")]
    dropped = read_records(tmp_path / "out" / "bench.dropped.jsonl")
    assert {"id": "b", "why": "diff_failed"} in dropped


def test_run_empty_diff_moves_row_to_dropped(ex, tmp_path):
    table = {"ca": b""}
    result = run(ex, tmp_path, diff_for=fake_diff_for(table))
    assert result["kept"] == 2
    assert result["dropped"] == {"empty_diff": 1}
    assert not (tmp_path / "out" / "diffs" / "bench" / "a.diff").exists()
    assert "a" not in [r["id"] for r in read_records(tmp_path / "out" / "bench.jsonl")]
    assert {"id": "a", "why": "empty_diff"} in read_records(tmp_path / "out" / "bench.dropped.jsonl")


def test_run_class_counts_exclude_diff_dropped_rows(ex, tmp_path):
    table = {"ca": b""}  # row a is the only improved_but_short
    result = run(ex, tmp_path, diff_for=fake_diff_for(table))
    assert result["improved_but_short"] == 0
    assert result["did_not_improve"] == 2
    assert result["did_not_improve"] + result["improved_but_short"] + result["other"] == result["kept"]


def test_run_all_dropped_writes_no_records(ex, tmp_path):
    result = run(ex, tmp_path, diff_for=fake_diff_for({"ca": b"", "cb": b"", "cc": b""}))
    assert result["kept"] == 0
    assert result["near"] == 3
    assert read_lines(tmp_path / "out" / "bench.jsonl") == []
    assert len(read_records(tmp_path / "out" / "bench.dropped.jsonl")) == 3


def test_run_tolerance_argument(ex, tmp_path):
    rows = [near_row(id="a", commit="ca", score=103.0)]
    assert run(ex, tmp_path, rows=rows)["near"] == 0
    assert run(ex, tmp_path, rows=rows, tolerance=0.05)["near"] == 1


def test_run_is_byte_identical_on_rerun(ex, tmp_path):
    table = {"cb": b"", "cc": diff_of("c")}
    run(ex, tmp_path, diff_for=fake_diff_for(table))
    first = tree_bytes(tmp_path / "out")
    again = run(ex, tmp_path, diff_for=fake_diff_for(table))
    assert tree_bytes(tmp_path / "out") == first
    assert again["kept"] == 2


def test_run_output_does_not_depend_on_input_order(ex, tmp_path):
    run(ex, tmp_path)
    first = tree_bytes(tmp_path / "out")
    other = tmp_path / "other"
    ex.run(list(reversed(rows_set())), fake_diff_for(), other, "bench")
    second = tree_bytes(other)
    assert set(first) == set(second)
    for key in first:
        if key.endswith(".dropped.jsonl"):
            continue
        assert first[key] == second[key]


def test_run_no_solver_model_or_harness_anywhere_in_output(ex, tmp_path):
    rows = [near_row(id="a", commit="ca", solver="secret-solver", model="secret-model", harness="secret-harness")]
    run(ex, tmp_path, rows=rows)
    for path in (tmp_path / "out").rglob("*.jsonl"):
        text = path.read_text(encoding="utf-8")
        for word in ("secret-solver", "secret-model", "secret-harness", '"solver"', '"model"', '"harness"'):
            assert word not in text


def test_run_creates_the_output_directory(ex, tmp_path):
    out = tmp_path / "deep" / "er" / "out"
    ex.run([near_row(id="a", commit="ca")], fake_diff_for(), out, "n")
    assert (out / "n.jsonl").is_file()
    assert (out / "diffs" / "n" / "a.diff").is_file()
