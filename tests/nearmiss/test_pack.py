"""T1 nearmiss/pack.py: sums."""

from __future__ import annotations

import re

import pytest

from tests.nearmiss.helpers import sha


@pytest.fixture
def pack():
    from nearmiss import pack

    return pack


def make(root, files):
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def test_sums_line_format(pack, tmp_path):
    make(tmp_path, {"a.txt": b"hello"})
    assert pack.sums(tmp_path) == f"{sha(b'hello')}  a.txt\n"


def test_sums_uses_two_spaces_and_lowercase_hex(pack, tmp_path):
    make(tmp_path, {"a.txt": b"x"})
    (line,) = pack.sums(tmp_path).splitlines()
    assert re.fullmatch(r"[0-9a-f]{64}  a\.txt", line)


def test_sums_sorted_by_path_and_posix_relative(pack, tmp_path):
    make(tmp_path, {"z.txt": b"z", "a.txt": b"a", "diffs/b/2.diff": b"2", "diffs/b/1.diff": b"1"})
    paths = [ln.split("  ", 1)[1] for ln in pack.sums(tmp_path).splitlines()]
    assert paths == sorted(paths)
    assert paths == ["a.txt", "diffs/b/1.diff", "diffs/b/2.diff", "z.txt"]


def test_sums_hashes_match_contents(pack, tmp_path):
    files = {"a": b"", "d/b": b"\x00\xff", "d/e/c": b"c" * 5000}
    make(tmp_path, files)
    got = dict(reversed(ln.split("  ", 1)) for ln in pack.sums(tmp_path).splitlines())
    assert got == {k: sha(v) for k, v in files.items()}


def test_sums_is_newline_terminated(pack, tmp_path):
    make(tmp_path, {"a": b"1", "b": b"2"})
    out = pack.sums(tmp_path)
    assert out.endswith("\n") and not out.endswith("\n\n")
    assert len(out.splitlines()) == 2


def test_sums_leaves_out_root_sha256sums(pack, tmp_path):
    make(tmp_path, {"a": b"1", "SHA256SUMS": b"old sums"})
    paths = [ln.split("  ", 1)[1] for ln in pack.sums(tmp_path).splitlines()]
    assert paths == ["a"]


def test_sums_keeps_a_nested_file_named_sha256sums(pack, tmp_path):
    make(tmp_path, {"sub/SHA256SUMS": b"nested", "a": b"1"})
    paths = [ln.split("  ", 1)[1] for ln in pack.sums(tmp_path).splitlines()]
    assert paths == ["a", "sub/SHA256SUMS"]


def test_sums_is_stable_when_sha256sums_is_written_back(pack, tmp_path):
    make(tmp_path, {"a": b"1", "d/b": b"2"})
    first = pack.sums(tmp_path)
    (tmp_path / "SHA256SUMS").write_text(first)
    assert pack.sums(tmp_path) == first


def test_sums_skips_directories(pack, tmp_path):
    make(tmp_path, {"a": b"1"})
    (tmp_path / "emptydir").mkdir()
    (tmp_path / "d" / "e").mkdir(parents=True)
    paths = [ln.split("  ", 1)[1] for ln in pack.sums(tmp_path).splitlines()]
    assert paths == ["a"]


def test_sums_skips_symlinks(pack, tmp_path):
    root = tmp_path / "root"
    make(root, {"a": b"1"})
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")
    (root / "link").symlink_to(outside)
    paths = [ln.split("  ", 1)[1] for ln in pack.sums(root).splitlines()]
    assert paths == ["a"]


def test_sums_of_a_changed_file_changes(pack, tmp_path):
    make(tmp_path, {"a": b"1"})
    before = pack.sums(tmp_path)
    (tmp_path / "a").write_bytes(b"2")
    assert pack.sums(tmp_path) != before
