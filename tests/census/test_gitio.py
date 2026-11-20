"""C2 (gitio part): census/gitio.py on repositories built in tmp_path.

D7 (recoverable) is a property of a row, so it is tested through
`rows.build_rows` in test_rows.py. Here: D8 tree identity, D9 diff text, D11's
`changed_lines`, and the two functions that reach a remote, `ensure_mirror`
and `fetch_missing`, with a local repository path standing in for GitHub.

The digests hard-coded below were computed once, outside the tests, from the
definition in D8 and the blob and tree ids git assigns to the fixed contents
used here. Preimages are given next to each.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from census import gitio
from tests.census.helpers import (
    Origin,
    all_refs,
    git,
    has_commit,
    heads,
    heads_mirror,
    is_bare,
)

BASE = {
    "README.md": "readme\n",
    "pkg/a.txt": "one\ntwo\nthree\n",
    "pkg/b.txt": "bee\n",
    "other/o.txt": "o1\n",
}

# git blob ids of the fixed contents above
BLOB_A = "4cb29ea38f70d7c61b2a3a25b02e3bdf44905402"  # pkg/a.txt at BASE
BLOB_B = "af9c6fd168ea28cf99aa2c2dd9057a8b720e2262"  # pkg/b.txt at BASE
TREE_PKG = "b0566355c370852e21fbea0903da98cd55c0636b"  # tree of pkg at BASE


@pytest.fixture
def origin(tmp_path):
    return Origin(tmp_path / "origin.git")


@pytest.fixture
def base(origin):
    return origin.commit(BASE, branch="main")


# --------------------------------------------------------------------------
# D8. tree identity
# --------------------------------------------------------------------------


def test_tree_id_known_digest_with_an_absent_path(origin, base):
    # preimage: "pkg/a.txt\t4cb29ea3..\npkg/missing.txt\tabsent\n"
    got = gitio.tree_id(origin.path, base, ["pkg/a.txt", "pkg/missing.txt"])
    assert got == "e4535557bf4e1cf3772706cb7aa935fdd7abce8e1831c30189201c54aefd2303"


def test_tree_id_known_digest_is_in_the_given_path_order(origin, base):
    # preimage: "pkg/a.txt\t<BLOB_A>\npkg/b.txt\t<BLOB_B>\n"
    forward = gitio.tree_id(origin.path, base, ["pkg/a.txt", "pkg/b.txt"])
    assert forward == "34d5ee503cebf5c02232c66522e0ec9323369524594c66ffd545f4fc11ed5812"
    # preimage: "pkg/b.txt\t<BLOB_B>\npkg/a.txt\t<BLOB_A>\n"
    backward = gitio.tree_id(origin.path, base, ["pkg/b.txt", "pkg/a.txt"])
    assert backward == "5f149311c3d616854825ca80f66cf631151d7f652d57c4e53901f5fff49eb2c7"


def test_tree_id_known_digest_for_a_directory_path(origin, base):
    # preimage: "pkg\t<TREE_PKG>\n", the object id of the directory itself
    assert gitio.tree_id(origin.path, base, ["pkg"]) == (
        "30aebd05dea969470ce585822115ac387bb3b4d8adf3e4c12eaf371952fdd3c8"
    )


def test_tree_id_of_no_paths_is_the_digest_of_nothing(origin, base):
    assert gitio.tree_id(origin.path, base, []) == (
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    )


def test_tree_id_is_64_lowercase_hex(origin, base):
    got = gitio.tree_id(origin.path, base, ["pkg"])
    assert isinstance(got, str)
    assert len(got) == 64 and set(got) <= set("0123456789abcdef")


def test_tree_id_equal_content_in_different_commits_is_equal(origin, base):
    twin = origin.commit(BASE, parents=[base], message="same content, new commit")
    assert twin != base
    for paths in (["pkg/a.txt"], ["pkg"], ["pkg/a.txt", "pkg/b.txt", "README.md"]):
        assert gitio.tree_id(origin.path, twin, paths) == gitio.tree_id(
            origin.path, base, paths
        )


def test_tree_id_differs_when_content_under_the_paths_differs(origin, base):
    changed = origin.commit(
        {**BASE, "pkg/a.txt": "one\nTWO\nthree\n"}, parents=[base]
    )
    assert gitio.tree_id(origin.path, changed, ["pkg/a.txt"]) != gitio.tree_id(
        origin.path, base, ["pkg/a.txt"]
    )
    assert gitio.tree_id(origin.path, changed, ["pkg"]) != gitio.tree_id(
        origin.path, base, ["pkg"]
    )


def test_tree_id_ignores_changes_outside_the_paths(origin, base):
    changed = origin.commit(
        {**BASE, "other/o.txt": "o1\no2\n", "README.md": "new readme\n"},
        parents=[base],
    )
    assert gitio.tree_id(origin.path, changed, ["pkg"]) == gitio.tree_id(
        origin.path, base, ["pkg"]
    )
    # and a path that did change tells them apart
    assert gitio.tree_id(origin.path, changed, ["other"]) != gitio.tree_id(
        origin.path, base, ["other"]
    )


def test_tree_id_unchanged_sibling_path_is_equal_changed_path_is_not(origin, base):
    changed = origin.commit({**BASE, "pkg/a.txt": "x\n"}, parents=[base])
    assert gitio.tree_id(origin.path, changed, ["pkg/b.txt"]) == gitio.tree_id(
        origin.path, base, ["pkg/b.txt"]
    )
    assert gitio.tree_id(origin.path, changed, ["pkg/a.txt"]) != gitio.tree_id(
        origin.path, base, ["pkg/a.txt"]
    )


def test_tree_id_absent_differs_from_present_and_absent_equals_absent(origin, base):
    without_a = {k: v for k, v in BASE.items() if k != "pkg/a.txt"}
    gone = origin.commit(without_a, parents=[base])
    also_gone = origin.commit(without_a, parents=[gone], message="again")
    assert gitio.tree_id(origin.path, gone, ["pkg/a.txt"]) != gitio.tree_id(
        origin.path, base, ["pkg/a.txt"]
    )
    assert gitio.tree_id(origin.path, gone, ["pkg/a.txt"]) == gitio.tree_id(
        origin.path, also_gone, ["pkg/a.txt"]
    )


# --------------------------------------------------------------------------
# D9. diff text
# --------------------------------------------------------------------------

# the expected diff for BASE -> BASE with pkg/a.txt line 2 upper-cased;
# core.abbrev is 7 in every repository built by the test helpers
A_TXT_DIFF = (
    b"diff --git a/pkg/a.txt b/pkg/a.txt\n"
    b"index 4cb29ea..ddc897f 100644\n"
    b"--- a/pkg/a.txt\n"
    b"+++ b/pkg/a.txt\n"
    b"@@ -1,3 +1,3 @@\n"
    b" one\n"
    b"-two\n"
    b"+TWO\n"
    b" three\n"
)
CHANGED_A = {**BASE, "pkg/a.txt": "one\nTWO\nthree\n"}


def test_diff_text_is_the_exact_unified_diff_as_bytes(origin, base):
    cand = origin.commit(CHANGED_A, parents=[base])
    out = gitio.diff_text(origin.path, base, cand, ["pkg"])
    assert isinstance(out, bytes)
    assert out == A_TXT_DIFF


def test_diff_text_is_restricted_to_the_paths(origin, base):
    cand = origin.commit(
        {**CHANGED_A, "other/o.txt": "o1\no2\n", "README.md": "new\n"}, parents=[base]
    )
    assert gitio.diff_text(origin.path, base, cand, ["pkg"]) == A_TXT_DIFF
    only_other = gitio.diff_text(origin.path, base, cand, ["other"])
    assert b"other/o.txt" in only_other
    assert b"pkg/a.txt" not in only_other and b"README.md" not in only_other


def test_diff_text_covers_several_paths(origin, base):
    cand = origin.commit(
        {**CHANGED_A, "pkg/b.txt": "bee\nbuzz\n", "other/o.txt": "zzz\n"},
        parents=[base],
    )
    out = gitio.diff_text(origin.path, base, cand, ["pkg/a.txt", "pkg/b.txt"])
    assert b"pkg/a.txt" in out and b"pkg/b.txt" in out
    assert b"other/o.txt" not in out


def test_diff_text_is_empty_when_the_paths_are_unchanged(origin, base):
    cand = origin.commit({**BASE, "README.md": "changed\n"}, parents=[base])
    assert gitio.diff_text(origin.path, base, cand, ["pkg"]) == b""


def test_diff_text_uses_three_lines_of_context(origin):
    twenty = "".join(f"l{i:02d}\n" for i in range(1, 21))
    one = origin.commit({"pkg/t.txt": twenty})
    two = origin.commit({"pkg/t.txt": twenty.replace("l10\n", "L10\n")}, parents=[one])
    lines = gitio.diff_text(origin.path, one, two, ["pkg"]).decode().splitlines()
    hunk = next(i for i, line in enumerate(lines) if line.startswith("@@"))
    assert lines[hunk].startswith("@@ -7,7 +7,7 @@")
    assert lines[hunk + 1 :] == [
        " l07", " l08", " l09", "-l10", "+L10", " l11", " l12", " l13",
    ]


def test_diff_text_does_not_detect_renames(origin):
    ten = "".join(f"line {i}\n" for i in range(10))
    one = origin.commit({"pkg/old.txt": ten})
    two = origin.commit({"pkg/new.txt": ten}, parents=[one])
    out = gitio.diff_text(origin.path, one, two, ["pkg"])
    assert b"deleted file mode" in out and b"new file mode" in out
    assert b"rename from" not in out and b"similarity index" not in out


def test_diff_text_ignores_color_settings(origin, base):
    cand = origin.commit(CHANGED_A, parents=[base])
    git(origin.path, "config", "color.ui", "always")
    out = gitio.diff_text(origin.path, base, cand, ["pkg"])
    assert b"\x1b" not in out
    assert out == A_TXT_DIFF


def test_diff_text_ignores_an_external_diff_program(origin, base, tmp_path):
    script = tmp_path / "external.sh"
    script.write_text("#!/bin/sh\necho EXTERNAL\n")
    script.chmod(0o755)
    git(origin.path, "config", "diff.external", str(script))
    cand = origin.commit(CHANGED_A, parents=[base])
    out = gitio.diff_text(origin.path, base, cand, ["pkg"])
    assert b"EXTERNAL" not in out
    assert out == A_TXT_DIFF


def test_diff_text_ignores_textconv_filters(origin, base, tmp_path):
    script = tmp_path / "upper.sh"
    script.write_text('#!/bin/sh\ntr a-z A-Z < "$1"\n')
    script.chmod(0o755)
    git(origin.path, "config", "diff.up.textconv", str(script))
    (origin.path / "info").mkdir(exist_ok=True)
    (origin.path / "info" / "attributes").write_text("*.txt diff=up\n")
    cand = origin.commit(CHANGED_A, parents=[base])
    out = gitio.diff_text(origin.path, base, cand, ["pkg"])
    # with the filter applied both sides would read TWO and the diff would vanish
    assert out == A_TXT_DIFF


# --------------------------------------------------------------------------
# D11. changed_lines
# --------------------------------------------------------------------------


def test_changed_lines_counts_added_plus_deleted(origin, base):
    cand = origin.commit(CHANGED_A, parents=[base])
    assert gitio.changed_lines(origin.path, base, cand, ["pkg"]) == 2
    assert gitio.changed_lines(origin.path, cand, base, ["pkg"]) == 2


def test_changed_lines_returns_an_int(origin, base):
    assert type(gitio.changed_lines(origin.path, base, base, ["pkg"])) is int


def test_changed_lines_counts_additions(origin, base):
    cand = origin.commit(
        {**BASE, "pkg/a.txt": "one\ntwo\nthree\nfour\nfive\nsix\nseven\n"},
        parents=[base],
    )
    assert gitio.changed_lines(origin.path, base, cand, ["pkg"]) == 4


def test_changed_lines_counts_deletions(origin, base):
    cand = origin.commit({**BASE, "pkg/a.txt": "one\n"}, parents=[base])
    assert gitio.changed_lines(origin.path, base, cand, ["pkg"]) == 2


def test_changed_lines_sums_over_files(origin, base):
    cand = origin.commit(
        {
            **BASE,
            "pkg/a.txt": "one\ntwo\nthree\nfour\nfive\nsix\nseven\n",  # +4
            "pkg/b.txt": "",  # -1
        },
        parents=[base],
    )
    assert gitio.changed_lines(origin.path, base, cand, ["pkg"]) == 5


def test_changed_lines_is_restricted_to_the_paths(origin, base):
    cand = origin.commit(
        {**BASE, "pkg/a.txt": "one\ntwo\nthree\nfour\n", "other/o.txt": "1\n2\n3\n4\n"},
        parents=[base],
    )
    assert gitio.changed_lines(origin.path, base, cand, ["pkg"]) == 1
    assert gitio.changed_lines(origin.path, base, cand, ["other"]) == 5


def test_changed_lines_is_zero_when_the_paths_are_unchanged(origin, base):
    cand = origin.commit({**BASE, "other/o.txt": "changed\n"}, parents=[base])
    assert gitio.changed_lines(origin.path, base, cand, ["pkg"]) == 0


def test_changed_lines_binary_file_counts_one_million(origin):
    one = origin.commit({"pkg/x.bin": b"\x00\x01\x02\n"})
    two = origin.commit({"pkg/x.bin": b"\x00\x01\x03\n"}, parents=[one])
    assert gitio.changed_lines(origin.path, one, two, ["pkg"]) == 1_000_000


def test_changed_lines_added_binary_file_counts_one_million(origin, base):
    cand = origin.commit({**BASE, "pkg/new.bin": b"\x00\xff\x00"}, parents=[base])
    assert gitio.changed_lines(origin.path, base, cand, ["pkg"]) == 1_000_000


def test_changed_lines_each_binary_file_adds_one_million(origin):
    one = origin.commit({"pkg/x.bin": b"\x00\x01", "pkg/y.bin": b"\x00\x02"})
    two = origin.commit(
        {"pkg/x.bin": b"\x00\x03", "pkg/y.bin": b"\x00\x04"}, parents=[one]
    )
    assert gitio.changed_lines(origin.path, one, two, ["pkg"]) == 2_000_000


def test_changed_lines_binary_plus_text_edits(origin):
    one = origin.commit({"pkg/x.bin": b"\x00\x01", "pkg/t.txt": "a\nb\n"})
    two = origin.commit({"pkg/x.bin": b"\x00\x02", "pkg/t.txt": "a\nB\n"}, parents=[one])
    assert gitio.changed_lines(origin.path, one, two, ["pkg"]) == 1_000_002


def test_changed_lines_counts_a_rename_as_delete_plus_add(origin):
    ten = "".join(f"line {i}\n" for i in range(10))
    one = origin.commit({"pkg/old.txt": ten})
    two = origin.commit({"pkg/new.txt": ten}, parents=[one])
    assert gitio.changed_lines(origin.path, one, two, ["pkg"]) == 20


# --------------------------------------------------------------------------
# ensure_mirror (a local path stands in for the GitHub url)
# --------------------------------------------------------------------------


@pytest.fixture
def branchy(tmp_path):
    origin = Origin(tmp_path / "remote.git")
    c0 = origin.commit(BASE, branch="main")
    c1 = origin.commit({**BASE, "pkg/a.txt": "feature\n"}, parents=[c0], branch="feature/x")
    c2 = origin.commit(
        {**BASE, "pkg/a.txt": "sub\n"}, parents=[c0], branch="submissions/abc-123"
    )
    return origin, {"main": c0, "feature/x": c1, "submissions/abc-123": c2}


def test_ensure_mirror_creates_a_bare_repository_and_returns_its_path(tmp_path, branchy):
    origin, commits = branchy
    mirror_dir = tmp_path / "mirrors" / "m1"
    mirror_dir.parent.mkdir()
    result = gitio.ensure_mirror(origin.url, mirror_dir)
    assert isinstance(result, Path)
    assert result.resolve() == mirror_dir.resolve()
    assert is_bare(result)


def test_ensure_mirror_fetches_every_branch_head(tmp_path, branchy):
    origin, commits = branchy
    mirror_dir = tmp_path / "mirrors" / "m1"
    mirror_dir.parent.mkdir()
    mirror = gitio.ensure_mirror(origin.url, mirror_dir)
    assert heads(mirror) == heads(origin.path)
    for sha in commits.values():
        assert has_commit(mirror, sha)


def test_ensure_mirror_can_run_again_and_picks_up_new_commits(tmp_path, branchy):
    origin, commits = branchy
    mirror_dir = tmp_path / "mirrors" / "m1"
    mirror_dir.parent.mkdir()
    first = gitio.ensure_mirror(origin.url, mirror_dir)

    advanced = origin.commit(
        {**BASE, "pkg/a.txt": "later\n"}, parents=[commits["main"]], branch="main"
    )
    fresh = origin.commit(
        {**BASE, "pkg/a.txt": "new branch\n"}, parents=[advanced], branch="submissions/new-456"
    )
    second = gitio.ensure_mirror(origin.url, mirror_dir)

    assert second.resolve() == first.resolve()
    assert heads(second) == heads(origin.path)
    assert has_commit(second, advanced) and has_commit(second, fresh)


def test_ensure_mirror_changes_nothing_in_the_source(tmp_path, branchy):
    origin, _ = branchy
    before = all_refs(origin.path)
    mirror_dir = tmp_path / "mirrors" / "m1"
    mirror_dir.parent.mkdir()
    gitio.ensure_mirror(origin.url, mirror_dir)
    gitio.ensure_mirror(origin.url, mirror_dir)
    assert all_refs(origin.path) == before


# --------------------------------------------------------------------------
# fetch_missing
# --------------------------------------------------------------------------

UNKNOWN_SHA = "deadbeef" * 5


@pytest.fixture
def remote_with_hidden_commits(tmp_path):
    """An origin whose branch heads do not reach two commits that exist on it.

    The mirror holds the heads only, so the hidden commits are absent from it
    until they are fetched by SHA.
    """
    origin = Origin(tmp_path / "remote.git")
    main = origin.commit(BASE, branch="main")
    hidden_1 = origin.commit(
        {**BASE, "pkg/a.txt": "hidden one\n"}, parents=[main], ref="refs/pull/1/head"
    )
    hidden_2 = origin.commit(
        {**BASE, "pkg/a.txt": "hidden two\n"}, parents=[main], ref="refs/pull/2/head"
    )
    mirror = heads_mirror(origin.path, tmp_path / "mirror.git")
    assert has_commit(mirror, main)
    assert not has_commit(mirror, hidden_1) and not has_commit(mirror, hidden_2)
    return origin, mirror, main, hidden_1, hidden_2


def test_fetch_missing_fetches_a_commit_by_sha(remote_with_hidden_commits):
    origin, mirror, main, hidden_1, hidden_2 = remote_with_hidden_commits
    still_missing = gitio.fetch_missing(mirror, origin.url, {hidden_1})
    assert still_missing == set()
    assert has_commit(mirror, hidden_1)
    assert not has_commit(mirror, hidden_2)


def test_fetch_missing_leaves_present_commits_alone(remote_with_hidden_commits):
    origin, mirror, main, *_ = remote_with_hidden_commits
    assert gitio.fetch_missing(mirror, origin.url, {main}) == set()
    assert has_commit(mirror, main)


def test_fetch_missing_returns_the_shas_it_could_not_find(remote_with_hidden_commits):
    origin, mirror, *_ = remote_with_hidden_commits
    result = gitio.fetch_missing(mirror, origin.url, {UNKNOWN_SHA})
    assert result == {UNKNOWN_SHA}
    assert type(result) is set


def test_fetch_missing_one_unknown_sha_does_not_block_the_others(remote_with_hidden_commits):
    origin, mirror, main, hidden_1, hidden_2 = remote_with_hidden_commits
    result = gitio.fetch_missing(
        mirror, origin.url, {main, hidden_1, UNKNOWN_SHA, hidden_2}
    )
    assert result == {UNKNOWN_SHA}
    assert has_commit(mirror, hidden_1) and has_commit(mirror, hidden_2)


def test_fetch_missing_with_nothing_to_fetch(remote_with_hidden_commits):
    origin, mirror, *_ = remote_with_hidden_commits
    assert gitio.fetch_missing(mirror, origin.url, set()) == set()


def test_fetch_missing_changes_nothing_in_the_source(remote_with_hidden_commits):
    origin, mirror, main, hidden_1, hidden_2 = remote_with_hidden_commits
    before = all_refs(origin.path)
    gitio.fetch_missing(mirror, origin.url, {hidden_1, UNKNOWN_SHA})
    assert all_refs(origin.path) == before


# --------------------------------------------------------------------------
# review round 1 (contract section 10 and D9 as amended)
# --------------------------------------------------------------------------


def test_fetch_missing_keeps_an_unreachable_sha_in_the_result_and_raises_nothing(
    remote_with_hidden_commits,
):
    # "A commit GitHub does not have stays in the returned set."
    origin, mirror, main, hidden_1, hidden_2 = remote_with_hidden_commits
    result = gitio.fetch_missing(mirror, origin.url, {UNKNOWN_SHA, hidden_1})
    assert result == {UNKNOWN_SHA}


def test_fetch_missing_raises_git_error_when_the_source_cannot_be_reached(
    remote_with_hidden_commits, tmp_path
):
    # "Any other git failure raises `gitio.GitError`." The url path does not exist.
    origin, mirror, main, hidden_1, hidden_2 = remote_with_hidden_commits
    gone = tmp_path / "does-not-exist.git"
    assert not gone.exists()
    with pytest.raises(gitio.GitError):
        gitio.fetch_missing(mirror, str(gone), {hidden_1})
    assert not has_commit(mirror, hidden_1)


def test_diff_text_equals_the_output_of_the_exact_command_in_the_contract(origin, base):
    # D9: git --literal-pathspecs diff --no-color --no-ext-diff --no-textconv
    #     --no-renames --abbrev=7 -U3 <base> <cand> -- <paths>
    # No existing test runs that command itself: the others compare with
    # hand-written bytes or check one flag at a time.
    cand = origin.commit(
        {**CHANGED_A, "pkg/b.txt": "bee\nbuzz\n", "pkg/a[1].txt": "star\n"},
        parents=[base],
    )
    # a longer configured abbreviation must not leak into the diff headers
    git(origin.path, "config", "core.abbrev", "12")
    paths = ["pkg/a.txt", "pkg/b.txt", "pkg/a[1].txt"]
    expected = git(
        origin.path,
        "--literal-pathspecs", "diff", "--no-color", "--no-ext-diff", "--no-textconv",
        "--no-renames", "--abbrev=7", "-U3", base, cand, "--", *paths,
    )
    assert expected  # not vacuously equal
    assert b"index " in expected
    assert gitio.diff_text(origin.path, base, cand, paths) == expected
