"""edits/hunks.py (contract section 2, E-hunks).

`parse` is tested on hand-written diffs, `for_commit` on a repository built in
tmp_path with the census's bare-repository builder.
"""

from __future__ import annotations

from edits import hunks
from tests.census.helpers import Origin

# --------------------------------------------------------------------------
# parse
# --------------------------------------------------------------------------

TWO_HUNKS = """\
diff --git a/src/a.py b/src/a.py
index 1111111..2222222 100644
--- a/src/a.py
+++ b/src/a.py
@@ -1,4 +1,4 @@ def f():
 l1
-l2
+L2
 l3
 l4
@@ -7,4 +7,5 @@ def g():
 l7
 l8
-l9
+L9
+extra
 l10
"""


def test_parse_two_hunks_in_one_file_in_order():
    # Hunk 1: context l1, removed l2, added L2, context l3, l4.
    #   before = l1,l2,l3,l4   after = l1,L2,l3,l4
    # Hunk 2: context l7, l8, removed l9, added L9 and extra, context l10.
    #   before = l7,l8,l9,l10  after = l7,l8,L9,extra,l10
    assert hunks.parse(TWO_HUNKS) == [
        {"path": "src/a.py", "before": "l1\nl2\nl3\nl4", "after": "l1\nL2\nl3\nl4"},
        {
            "path": "src/a.py",
            "before": "l7\nl8\nl9\nl10",
            "after": "l7\nl8\nL9\nextra\nl10",
        },
    ]


def test_parse_two_files_path_is_the_text_after_plus_plus_plus_b():
    diff = """\
diff --git a/one.py b/one.py
index 1111111..2222222 100644
--- a/one.py
+++ b/one.py
@@ -1,2 +1,2 @@
-a
+A
 b
diff --git a/dir/two.py b/dir/two.py
index 3333333..4444444 100644
--- a/dir/two.py
+++ b/dir/two.py
@@ -1,2 +1,2 @@
 c
-d
+D
"""
    assert hunks.parse(diff) == [
        {"path": "one.py", "before": "a\nb", "after": "A\nb"},
        {"path": "dir/two.py", "before": "c\nd", "after": "c\nD"},
    ]


def test_parse_skips_a_deleted_file_and_keeps_the_hunks_around_it():
    diff = """\
diff --git a/gone.py b/gone.py
deleted file mode 100644
index 1111111..0000000
--- a/gone.py
+++ /dev/null
@@ -1,2 +0,0 @@
-x
-y
diff --git a/kept.py b/kept.py
index 3333333..4444444 100644
--- a/kept.py
+++ b/kept.py
@@ -1,2 +1,2 @@
 c
-d
+D
"""
    assert hunks.parse(diff) == [{"path": "kept.py", "before": "c\nd", "after": "c\nD"}]


def test_parse_ignores_no_newline_marker_lines():
    diff = """\
diff --git a/n.py b/n.py
index 1111111..2222222 100644
--- a/n.py
+++ b/n.py
@@ -1,3 +1,3 @@
 a
 b
-c
\\ No newline at end of file
+d
\\ No newline at end of file
"""
    assert hunks.parse(diff) == [{"path": "n.py", "before": "a\nb\nc", "after": "a\nb\nd"}]


def test_parse_a_binary_file_produces_no_hunk():
    diff = """\
diff --git a/img.bin b/img.bin
index 1111111..2222222 100644
Binary files a/img.bin and b/img.bin differ
diff --git a/t.py b/t.py
index 3333333..4444444 100644
--- a/t.py
+++ b/t.py
@@ -1,2 +1,2 @@
 c
-d
+D
"""
    assert hunks.parse(diff) == [{"path": "t.py", "before": "c\nd", "after": "c\nD"}]


def test_parse_empty_diff_is_no_hunks():
    assert hunks.parse("") == []


def test_parse_pure_addition_has_context_only_before():
    diff = """\
diff --git a/p.py b/p.py
index 1111111..2222222 100644
--- a/p.py
+++ b/p.py
@@ -1,2 +1,3 @@
 a
+new
 b
"""
    assert hunks.parse(diff) == [{"path": "p.py", "before": "a\nb", "after": "a\nnew\nb"}]


def test_parse_new_file_has_an_empty_before():
    diff = """\
diff --git a/new.py b/new.py
new file mode 100644
index 0000000..2222222
--- /dev/null
+++ b/new.py
@@ -0,0 +1,2 @@
+x
+y
"""
    assert hunks.parse(diff) == [{"path": "new.py", "before": "", "after": "x\ny"}]


def test_parse_body_lines_that_look_like_file_headers_are_body_lines():
    # A removed line "-- c" prints as "--- c" and an added line "++ d" prints
    # as "+++ d". Inside a hunk they are content, not headers.
    diff = """\
diff --git a/q.sql b/q.sql
index 1111111..2222222 100644
--- a/q.sql
+++ b/q.sql
@@ -1,3 +1,3 @@
 a
--- c
+++ d
 e
"""
    assert hunks.parse(diff) == [{"path": "q.sql", "before": "a\n-- c\ne", "after": "a\n++ d\ne"}]


def test_parse_a_blank_context_line_is_an_empty_line_in_both_pieces():
    diff = "\n".join(
        [
            "diff --git a/b.py b/b.py",
            "index 1111111..2222222 100644",
            "--- a/b.py",
            "+++ b/b.py",
            "@@ -1,3 +1,3 @@",
            " a",
            " ",
            "-x",
            "+y",
            "",
        ]
    )
    # before: a, "", x     after: a, "", y
    assert hunks.parse(diff) == [{"path": "b.py", "before": "a\n\nx", "after": "a\n\ny"}]


# --------------------------------------------------------------------------
# for_commit
# --------------------------------------------------------------------------

TEN = [f"l{i}" for i in range(1, 11)]


def _ten(**changes: str) -> str:
    lines = list(TEN)
    for number, text in changes.items():
        lines[int(number[1:]) - 1] = text
    return "\n".join(lines) + "\n"


def test_for_commit_two_hunks_two_files_deleted_file_and_path_filter(tmp_path):
    origin = Origin(tmp_path / "origin.git")
    parent = origin.commit(
        {
            "a.py": _ten(),
            "b.py": "b1\nb2\nb3\n",
            "gone.py": "g1\ng2\n",
            "skip.py": "s1\ns2\n",
        }
    )
    commit = origin.commit(
        {
            # l2 and l9 change; six unchanged lines lie between them, more than
            # the four lines of -U2 context can bridge, so git prints two hunks.
            "a.py": _ten(l2="L2", l9="L9"),
            "b.py": "b1\nB2\nb3\n",
            # gone.py is deleted: absent from this tree.
            "skip.py": "s1\nS2\n",  # changed, but not among the paths asked for
        },
        parents=[parent],
    )

    got = hunks.for_commit(origin.path, parent, commit, ["a.py", "b.py", "gone.py"])

    # Hunk 1 of a.py: l1 (context), l2 -> L2, l3, l4 (context).
    # Hunk 2 of a.py: l7, l8 (context), l9 -> L9, l10 (context).
    # b.py: all three lines are inside the context.
    # gone.py: skipped. skip.py: outside the pathspec.
    assert got == [
        {"path": "a.py", "before": "l1\nl2\nl3\nl4", "after": "l1\nL2\nl3\nl4"},
        {"path": "a.py", "before": "l7\nl8\nl9\nl10", "after": "l7\nl8\nL9\nl10"},
        {"path": "b.py", "before": "b1\nb2\nb3", "after": "b1\nB2\nb3"},
    ]


def test_for_commit_ignores_a_no_newline_marker(tmp_path):
    origin = Origin(tmp_path / "origin.git")
    parent = origin.commit({"n.py": "a\nb\nc"})  # no trailing newline
    commit = origin.commit({"n.py": "a\nb\nd"}, parents=[parent])

    got = hunks.for_commit(origin.path, parent, commit, ["n.py"])

    assert got == [{"path": "n.py", "before": "a\nb\nc", "after": "a\nb\nd"}]


def test_for_commit_treats_paths_literally(tmp_path):
    origin = Origin(tmp_path / "origin.git")
    parent = origin.commit({"a.py": "x\n", "a*.py": "y\n"})
    commit = origin.commit({"a.py": "X\n", "a*.py": "Y\n"}, parents=[parent])

    # As a glob, a*.py would also match a.py. Literal pathspecs do not.
    got = hunks.for_commit(origin.path, parent, commit, ["a*.py"])

    assert got == [{"path": "a*.py", "before": "y", "after": "Y"}]


def test_for_commit_decodes_invalid_utf8_with_replacement(tmp_path):
    origin = Origin(tmp_path / "origin.git")
    parent = origin.commit({"e.txt": b"caf\xe9\nok\n"})
    commit = origin.commit({"e.txt": b"caf\xe9\nOK\n"}, parents=[parent])

    got = hunks.for_commit(origin.path, parent, commit, ["e.txt"])

    # 0xE9 alone is not valid UTF-8: it decodes to U+FFFD.
    assert got == [{"path": "e.txt", "before": "caf�\nok", "after": "caf�\nOK"}]


def test_for_commit_with_no_change_in_the_paths_is_empty(tmp_path):
    origin = Origin(tmp_path / "origin.git")
    parent = origin.commit({"a.py": "x\n", "b.py": "y\n"})
    commit = origin.commit({"a.py": "X\n", "b.py": "y\n"}, parents=[parent])

    assert hunks.for_commit(origin.path, parent, commit, ["b.py"]) == []


def test_for_commit_does_not_pair_a_rename_it_reports_a_delete_and_an_add(tmp_path):
    origin = Origin(tmp_path / "origin.git")
    body = "one\ntwo\nthree\nfour\n"
    parent = origin.commit({"old.py": body})
    commit = origin.commit({"new.py": body}, parents=[parent])

    got = hunks.for_commit(origin.path, parent, commit, ["old.py", "new.py"])

    # --no-renames: old.py is a deletion (skipped) and new.py a whole new file.
    assert got == [{"path": "new.py", "before": "", "after": "one\ntwo\nthree\nfour"}]
