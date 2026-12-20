"""Ruling 9: `nearmiss check --out DIR` verifies every diff file against its record."""

from __future__ import annotations

import json

import pytest

from tests.nearmiss.helpers import SAME, SHORT, near_row, tree_bytes, write_rows

BENCHES = [
    {"id": "id-flock", "name": "owner/flock", "source_url": "https://github.com/owner/flock", "status": "open"},
    {"id": "id-multi", "name": "owner/multi", "source_url": "https://github.com/owner/multi", "status": "open"},
]


@pytest.fixture
def cli():
    from nearmiss import cli as module

    return module


@pytest.fixture
def out(tmp_path, monkeypatch, cli):
    """A real output directory produced by `extract` with git patched out."""
    census = tmp_path / "census.json"
    census.write_text(json.dumps({"benchmarks": BENCHES}), encoding="utf-8")
    rows = tmp_path / "rows"
    write_rows(
        rows / "id-flock.jsonl",
        [
            near_row(id="rowa", commit="ca", created_at="2026-01-01T00:00:02.000Z", reason=SHORT),
            near_row(id="rowb", commit="cb", created_at="2026-01-01T00:00:01.000Z", reason=SAME),
        ],
    )
    write_rows(rows / "id-multi.jsonl", [near_row(id="rowc", commit="cc", reason=SAME)])
    mirrors = tmp_path / "mirrors"
    mirrors.mkdir()

    def fake_seam(mirrors_dir, benchmark):
        return lambda parent, commit: f"diff for {commit}\nline two of {commit}\n".encode()

    monkeypatch.setattr(cli, "diff_for_benchmark", fake_seam)
    out_dir = tmp_path / "out"
    argv = [
        "extract", "--rows", str(rows), "--census", str(census), "--mirrors", str(mirrors),
        "--bench", "owner/flock", "owner/multi", "--out", str(out_dir),
    ]
    assert cli.main(argv) == 0
    return out_dir


def check(cli, out_dir):
    return cli.main(["check", "--out", str(out_dir)])


def err_lines(capsys):
    return [ln for ln in capsys.readouterr().err.splitlines() if ln.strip()]


def diff_path(out_dir, bench, rid):
    return out_dir / "diffs" / bench / f"{rid}.diff"


def test_check_clean_directory_returns_0_and_prints_nothing(cli, out, capsys):
    capsys.readouterr()
    assert check(cli, out) == 0
    assert capsys.readouterr().err == ""


def test_check_one_changed_byte_returns_1_with_one_line_naming_the_id(cli, out, capsys):
    path = diff_path(out, "owner-flock", "rowa")
    data = bytearray(path.read_bytes())
    data[0] ^= 0x01
    path.write_bytes(bytes(data))
    capsys.readouterr()
    assert check(cli, out) == 1
    lines = err_lines(capsys)
    assert len(lines) == 1
    assert "rowa" in lines[0]


def test_check_deleted_diff_returns_1_with_one_line_naming_the_id(cli, out, capsys):
    diff_path(out, "owner-flock", "rowb").unlink()
    capsys.readouterr()
    assert check(cli, out) == 1
    lines = err_lines(capsys)
    assert len(lines) == 1
    assert "rowb" in lines[0]


def test_check_truncated_diff_returns_1_with_one_line_naming_the_id(cli, out, capsys):
    path = diff_path(out, "owner-multi", "rowc")
    path.write_bytes(path.read_bytes()[:-5])
    capsys.readouterr()
    assert check(cli, out) == 1
    lines = err_lines(capsys)
    assert len(lines) == 1
    assert "rowc" in lines[0]


def test_check_edited_sha_in_a_record_returns_1_with_one_line_naming_the_id(cli, out, capsys):
    jsonl = out / "owner-flock.jsonl"
    recs = [json.loads(ln) for ln in jsonl.read_text(encoding="utf-8").splitlines()]
    for rec in recs:
        if rec["id"] == "rowa":
            rec["diff_sha256"] = "0" * 64
    jsonl.write_text(
        "".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n" for r in recs),
        encoding="utf-8",
    )
    capsys.readouterr()
    assert check(cli, out) == 1
    lines = err_lines(capsys)
    assert len(lines) == 1
    assert "rowa" in lines[0]


def test_check_two_faults_give_two_lines_one_per_record(cli, out, capsys):
    diff_path(out, "owner-flock", "rowb").unlink()
    path = diff_path(out, "owner-multi", "rowc")
    path.write_bytes(path.read_bytes() + b"extra")
    capsys.readouterr()
    assert check(cli, out) == 1
    lines = err_lines(capsys)
    assert len(lines) == 2
    assert sum("rowb" in ln for ln in lines) == 1
    assert sum("rowc" in ln for ln in lines) == 1
    assert not any("rowa" in ln for ln in lines)


def test_check_missing_manifest_returns_2(cli, out):
    (out / "MANIFEST.json").unlink()
    assert check(cli, out) == 2


def test_check_writes_and_changes_nothing_when_clean(cli, out):
    before = tree_bytes(out)
    assert check(cli, out) == 0
    assert tree_bytes(out) == before


def test_check_writes_and_changes_nothing_when_faulty(cli, out):
    diff_path(out, "owner-flock", "rowa").write_bytes(b"tampered")
    diff_path(out, "owner-flock", "rowb").unlink()
    before = tree_bytes(out)
    assert check(cli, out) == 1
    assert tree_bytes(out) == before
    assert not diff_path(out, "owner-flock", "rowb").exists()
