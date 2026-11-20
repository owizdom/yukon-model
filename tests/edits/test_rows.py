"""edits/rows.py (contract section 4, E-rows).

`build` is driven with a fake `hunks_for` and a fake `count` that records its
calls. The fake count is len(user) + len(assistant), so every token total below
is a character count worked by hand. The user text of a hunk is
"@ " + path + "\\n" + before; "@ f.py\\n" is 7 characters.
"""

from __future__ import annotations

import json

import pytest

from edits import rows
from tests.census.helpers import ts
from tests.edits.helpers import SYSTEM, check_uli_dataset

# --------------------------------------------------------------------------
# builders
# --------------------------------------------------------------------------


def hunk(path, before, after):
    return {"path": path, "before": before, "after": after}


def promoted_item(n, created_at=None, id=None):
    """A promoted record. Commit shas and parents are readable strings."""
    return {
        "id": id if id is not None else f"c{n:02d}",
        "created_at": created_at if created_at is not None else ts(n),
        "parent": f"parent{n:02d}",
        "commit": f"commit{n:02d}",
    }


class Calls:
    def __init__(self, hunk_table):
        self.hunk_table = hunk_table
        self.hunks_for_calls = []
        self.count_calls = []

    def hunks_for(self, parent, commit):
        self.hunks_for_calls.append((parent, commit))
        return list(self.hunk_table.get(commit, []))

    def count(self, system, user, assistant):
        self.count_calls.append((system, user, assistant))
        return len(user) + len(assistant)


def run_build(promoted, hunk_table, **kwargs):
    calls = Calls(hunk_table)
    out = rows.build(promoted, calls.hunks_for, calls.count, **kwargs)
    return out, calls


def ids(row_list):
    return [(r["submission"], r["index"]) for r in row_list]


ROW_KEYS = {"submission", "commit", "path", "user", "assistant", "tokens", "index"}
DROP_KEYS = {"unchanged", "empty_after", "too_long", "duplicate", "seen_in_training"}

# --------------------------------------------------------------------------
# the fixed system message
# --------------------------------------------------------------------------


def test_system_message_is_the_fixed_text():
    assert rows.SYSTEM == SYSTEM


# --------------------------------------------------------------------------
# the time split
# --------------------------------------------------------------------------


def one_hunk_table(n):
    return {
        f"commit{i:02d}": [hunk("f.py", f"b{i}", f"a{i}")] for i in range(n)
    }


def test_split_takes_the_last_twenty_percent_by_time_whatever_the_input_order():
    promoted = [promoted_item(i) for i in range(10)]
    shuffled = [promoted[i] for i in (7, 2, 9, 0, 5, 3, 8, 1, 6, 4)]

    out, _ = run_build(shuffled, one_hunk_table(10))

    # n = 10, n_test = 10 * 20 // 100 = 2: c08 and c09 are the test commits.
    assert [r["submission"] for r in out["train"]] == [f"c{i:02d}" for i in range(8)]
    assert [r["submission"] for r in out["test"]] == ["c08", "c09"]
    assert out["base_commit"] == "commit07"


def test_split_uses_floor_division_and_the_test_percent_argument():
    # n = 9, n_test = 9 * 20 // 100 = 1 (floor of 1.8).
    out, _ = run_build([promoted_item(i) for i in range(9)], one_hunk_table(9))
    assert [r["submission"] for r in out["test"]] == ["c08"]
    # n = 10, test_percent = 50: n_test = 5.
    out, _ = run_build(
        [promoted_item(i) for i in range(10)], one_hunk_table(10), test_percent=50
    )
    assert [r["submission"] for r in out["test"]] == [f"c{i:02d}" for i in range(5, 10)]
    assert out["base_commit"] == "commit04"


def test_split_with_fewer_than_five_commits_has_no_test_commit():
    # n = 4, n_test = 4 * 20 // 100 = 0.
    out, _ = run_build([promoted_item(i) for i in range(4)], one_hunk_table(4))
    assert out["test"] == []
    assert len(out["train"]) == 4
    assert out["base_commit"] == "commit03"


def test_commits_with_equal_time_are_ordered_by_id():
    # All three share a time; the ids sort c-a < c-b < c-c whatever the input order.
    promoted = [
        {"id": "c-c", "created_at": ts(5), "parent": "pc", "commit": "commit-c"},
        {"id": "c-a", "created_at": ts(5), "parent": "pa", "commit": "commit-a"},
        {"id": "c-b", "created_at": ts(5), "parent": "pb", "commit": "commit-b"},
        {"id": "c-0", "created_at": ts(1), "parent": "p0", "commit": "commit-0"},
        {"id": "c-9", "created_at": ts(9), "parent": "p9", "commit": "commit-9"},
    ]
    table = {
        p["commit"]: [hunk("f.py", f"b-{p['id']}", f"a-{p['id']}")] for p in promoted
    }

    out, _ = run_build(promoted, table)

    # Sorted: c-0, c-a, c-b, c-c, c-9.  n_test = 1: c-9 is the test commit.
    assert [r["submission"] for r in out["train"]] == ["c-0", "c-a", "c-b", "c-c"]
    assert [r["submission"] for r in out["test"]] == ["c-9"]
    assert out["base_commit"] == "commit-c"


def test_tie_rule_moves_the_first_test_commit_into_training():
    # Ten commits. c07 and c08 share a time. n_test = 2: the test commits are
    # c08, c09. c08 has the time of the last training commit (c07), so it moves
    # to training; c09 has a later time than c08, so it stays.
    promoted = [promoted_item(i) for i in range(10)]
    promoted[8] = promoted_item(8, created_at=promoted[7]["created_at"])

    out, _ = run_build(promoted, one_hunk_table(10))

    assert [r["submission"] for r in out["train"]] == [f"c{i:02d}" for i in range(9)]
    assert [r["submission"] for r in out["test"]] == ["c09"]
    assert out["base_commit"] == "commit08"


def test_tie_rule_repeats_while_the_first_test_commit_ties():
    # test_percent = 30 on ten commits: the test commits are c07, c08, c09.
    # c06, c07, c08 share a time. c07 ties c06 and moves; then c08 ties c07 (now
    # the last training commit) and moves; c09 has a later time and stays.
    promoted = [promoted_item(i) for i in range(10)]
    for i in (7, 8):
        promoted[i] = promoted_item(i, created_at=promoted[6]["created_at"])

    out, _ = run_build(promoted, one_hunk_table(10), test_percent=30)

    assert [r["submission"] for r in out["train"]] == [f"c{i:02d}" for i in range(9)]
    assert [r["submission"] for r in out["test"]] == ["c09"]
    assert out["base_commit"] == "commit08"


def test_no_test_commit_is_older_than_any_training_commit():
    promoted = [promoted_item(i, created_at=ts(i // 2)) for i in range(20)]  # pairs tie
    out, _ = run_build(promoted, one_hunk_table(20))

    created = {p["commit"]: p["created_at"] for p in promoted}
    newest_train = max(created[r["commit"]] for r in out["train"])
    oldest_test = min(created[r["commit"]] for r in out["test"])
    assert out["train"] and out["test"]
    assert oldest_test > newest_train


def test_hunks_for_is_asked_with_each_commits_parent_and_commit():
    promoted = [promoted_item(i) for i in range(5)]

    _, calls = run_build(promoted, one_hunk_table(5))

    assert sorted(set(calls.hunks_for_calls)) == sorted(
        (p["parent"], p["commit"]) for p in promoted
    )


# --------------------------------------------------------------------------
# candidate rows and the five drop reasons
# --------------------------------------------------------------------------

# Five commits, n_test = 1: c0 to c3 train, c4 tests, base commit is c3's.
DROP_TABLE = {
    "commit00": [
        hunk("f.py", "a", "a"),  # 0: before == after                -> unchanged
        hunk("f.py", "b", ""),  # 1: empty after                    -> empty_after
        hunk("f.py", "c", " \n"),  # 2: whitespace-only after       -> empty_after
        hunk("f.py", "d" * 30, "D"),  # 3: 7 + 30 + 1 = 38 > 20     -> too_long
        hunk("f.py", "e", "E"),  # 4: kept, "@ f.py\ne" (8) + "E" (1) = 9
    ],
    "commit01": [
        hunk("f.py", "e", "E"),  # 0: same (user, assistant) as c0 h4 -> duplicate
        hunk("f.py", "e", "F"),  # 1: same user, other assistant      -> kept (9)
    ],
    "commit02": [
        hunk("g.py", "g", "G"),  # 0: kept, "@ g.py\ng" (8) + 1 = 9
        hunk("g.py", "g", "G"),  # 1: duplicate of the row above      -> duplicate
    ],
    "commit03": [
        hunk("h.py", "h", "H"),  # 0: kept (9)
    ],
    "commit04": [  # the test commit
        hunk("f.py", "e", "E"),  # 0: pair already in training        -> seen_in_training
        hunk("f.py", "t", "T"),  # 1: kept, "@ f.py\nt" (8) + 1 = 9
        hunk("f.py", "t", "T"),  # 2: duplicate within the test set   -> duplicate
        hunk("f.py", "u", "u"),  # 3: unchanged                       -> unchanged
    ],
}


def drop_build():
    return run_build([promoted_item(i) for i in range(5)], DROP_TABLE, window=20)


def test_each_drop_reason_is_counted():
    out, _ = drop_build()

    # unchanged: c0 h0, c4 h3.            empty_after: c0 h1, c0 h2.
    # too_long: c0 h3.                    duplicate: c1 h0, c2 h1, c4 h2.
    # seen_in_training: c4 h0.
    assert out["dropped"] == {
        "unchanged": 2,
        "empty_after": 2,
        "too_long": 1,
        "duplicate": 3,
        "seen_in_training": 1,
    }


def test_kept_rows_are_the_survivors_in_commit_then_hunk_order():
    out, _ = drop_build()

    assert ids(out["train"]) == [("c00", 4), ("c01", 1), ("c02", 0), ("c03", 0)]
    assert ids(out["test"]) == [("c04", 1)]


def test_a_row_carries_exactly_the_documented_keys_and_values():
    out, _ = drop_build()

    first = out["train"][0]
    assert set(first) == ROW_KEYS
    assert first == {
        "submission": "c00",
        "commit": "commit00",
        "path": "f.py",
        "user": "@ f.py\ne",
        "assistant": "E",
        "tokens": 9,  # len("@ f.py\ne") = 8, len("E") = 1
        "index": 4,  # the hunk's position in its commit, dropped hunks counted
    }
    last_test = out["test"][0]
    assert last_test["user"] == "@ f.py\nt"
    assert last_test["assistant"] == "T"
    assert last_test["index"] == 1
    assert last_test["submission"] == "c04"
    assert last_test["commit"] == "commit04"


def test_duplicate_keeps_the_pair_with_a_different_assistant():
    out, _ = drop_build()

    pairs = [(r["user"], r["assistant"]) for r in out["train"]]
    assert ("@ f.py\ne", "E") in pairs and ("@ f.py\ne", "F") in pairs


def test_the_first_copy_of_a_duplicate_is_the_one_kept():
    out, _ = drop_build()

    # "@ g.py\ng" -> "G" appears in c02 h0 and h1: h0 stays.
    g_rows = [r for r in out["train"] if r["path"] == "g.py"]
    assert [(r["submission"], r["index"]) for r in g_rows] == [("c02", 0)]


def test_count_is_called_with_the_system_message_the_user_text_and_the_after_text():
    _, calls = drop_build()

    assert ("" + SYSTEM, "@ f.py\ne", "E") in calls.count_calls
    assert all(system == SYSTEM for system, _, _ in calls.count_calls)


def test_tokens_is_the_count_result_and_every_row_fits_the_window():
    out, _ = drop_build()

    for row in out["train"] + out["test"]:
        assert row["tokens"] == len(row["user"]) + len(row["assistant"])
        assert row["tokens"] <= 20


def test_window_boundary_exactly_at_the_window_is_kept_and_one_over_is_dropped():
    table = {"commit00": [hunk("f.py", "e", "E")]}  # tokens: 8 + 1 = 9
    promoted = [promoted_item(i) for i in range(5)]

    at, _ = run_build(promoted, table, window=9)
    over, _ = run_build(promoted, table, window=8)

    assert ids(at["train"]) == [("c00", 0)]
    assert at["dropped"]["too_long"] == 0
    assert over["train"] == []
    assert over["dropped"]["too_long"] == 1


def test_default_window_is_250():
    table = {
        "commit00": [
            hunk("f.py", "x" * 242, "y"),  # 7 + 242 + 1 = 250: kept
            hunk("f.py", "z" * 243, "y"),  # 7 + 243 + 1 = 251: dropped
        ]
    }

    out, _ = run_build([promoted_item(i) for i in range(5)], table)

    assert ids(out["train"]) == [("c00", 0)]
    assert out["dropped"]["too_long"] == 1


def test_dropped_always_has_the_five_keys_even_when_nothing_is_dropped():
    out, _ = run_build([promoted_item(i) for i in range(5)], one_hunk_table(5))

    assert out["dropped"] == {key: 0 for key in DROP_KEYS}


def test_a_test_row_whose_pair_is_in_training_is_dropped_whichever_training_commit_has_it():
    table = {
        "commit00": [hunk("f.py", "s", "S")],
        "commit04": [hunk("f.py", "s", "S"), hunk("f.py", "s", "other")],
    }

    out, _ = run_build([promoted_item(i) for i in range(5)], table)

    assert ids(out["train"]) == [("c00", 0)]
    assert ids(out["test"]) == [("c04", 1)]
    assert out["dropped"]["seen_in_training"] == 1


def test_the_same_pair_in_two_training_commits_keeps_the_earlier_one():
    table = {
        "commit01": [hunk("f.py", "s", "S")],
        "commit02": [hunk("f.py", "s", "S")],
    }

    out, _ = run_build([promoted_item(i) for i in range(5)], table)

    assert ids(out["train"]) == [("c01", 0)]
    assert out["dropped"]["duplicate"] == 1


def test_the_same_user_text_on_two_paths_is_two_different_rows():
    # The path is part of the user text, so the pairs differ.
    table = {"commit00": [hunk("a.py", "s", "S"), hunk("b.py", "s", "S")]}

    out, _ = run_build([promoted_item(i) for i in range(5)], table)

    assert [r["path"] for r in out["train"]] == ["a.py", "b.py"]
    assert out["dropped"]["duplicate"] == 0


def test_build_is_deterministic_across_input_order():
    promoted = [promoted_item(i) for i in range(10)]
    reversed_input = list(reversed(promoted))
    table = {
        f"commit{i:02d}": [hunk("f.py", f"b{i}", f"a{i}"), hunk("g.py", f"x{i}", f"y{i}")]
        for i in range(10)
    }

    one, _ = run_build(promoted, table)
    two, _ = run_build(reversed_input, table)

    assert one == two


# --------------------------------------------------------------------------
# select
# --------------------------------------------------------------------------


def train_rows(*tokens):
    return [
        {"submission": f"s{i}", "commit": f"k{i}", "path": "f.py", "user": f"u{i}",
         "assistant": f"a{i}", "tokens": t, "index": 0}
        for i, t in enumerate(tokens)
    ]


def test_select_keeps_the_latest_rows_that_fit_in_their_original_order():
    data = train_rows(40, 30, 20, 10)
    # epochs 2, budget 120. Backward: 10 -> 20, 20 -> 60, 30 -> 120 (exactly at
    # the budget: kept), 40 -> 200 (over).
    assert [r["tokens"] for r in rows.select(data, 120, 2)] == [30, 20, 10]


def test_select_one_token_over_the_budget_drops_the_row():
    data = train_rows(40, 30, 20, 10)
    # budget 119: 10 -> 20, 20 -> 60, 30 -> 120 > 119, so the 30 row is out.
    assert [r["tokens"] for r in rows.select(data, 119, 2)] == [20, 10]


def test_select_returns_the_same_row_dicts_not_copies_with_other_content():
    data = train_rows(40, 30, 20, 10)
    got = rows.select(data, 120, 2)
    assert got == data[1:]


def test_select_with_one_epoch():
    data = train_rows(40, 30, 20, 10)
    # budget 60: 10, 30, 60 (kept at the budget); 40 would reach 100.
    assert [r["tokens"] for r in rows.select(data, 60, 1)] == [30, 20, 10]
    # budget 59: 10, 30, then 60 > 59.
    assert [r["tokens"] for r in rows.select(data, 59, 1)] == [20, 10]


def test_select_takes_everything_when_the_budget_allows():
    data = train_rows(40, 30, 20, 10)
    assert rows.select(data, 1000, 2) == data


def test_select_with_no_room_for_the_last_row_returns_nothing():
    data = train_rows(40, 30, 20, 10)
    # 10 * 2 = 20 > 19.
    assert rows.select(data, 19, 2) == []
    assert rows.select(data, 0, 1) == []


def test_select_on_no_rows_is_empty():
    assert rows.select([], 400000, 2) == []


# --------------------------------------------------------------------------
# write_dataset
# --------------------------------------------------------------------------

SYSTEM_JSON = (
    '{"content":"Rewrite this code from the flock prover so it runs faster. '
    'Reply with the new code only.","role":"system"}'
)


def write(tmp_path, name, writer, data):
    path = tmp_path / name
    writer(path, data)
    return path


def test_write_dataset_exact_bytes_of_one_row(tmp_path):
    data = [{"submission": "c00", "commit": "k", "path": "f.py",
             "user": "@ f.py\ne", "assistant": "E", "tokens": 9, "index": 0}]

    path = write(tmp_path, "train.jsonl", rows.write_dataset, data)

    # Compact separators; keys sorted inside each message (content before
    # role); the newline inside the user text is the two characters \n.
    expected = (
        '{"messages":[' + SYSTEM_JSON + ','
        '{"content":"@ f.py\\ne","role":"user"},'
        '{"content":"E","role":"assistant"}]}\n'
    )
    assert path.read_bytes() == expected.encode("utf-8")


def test_write_dataset_two_rows_are_two_lines_in_order(tmp_path):
    data = [
        {"submission": "c00", "commit": "k0", "path": "f.py",
         "user": "@ f.py\ne", "assistant": "E", "tokens": 9, "index": 0},
        {"submission": "c01", "commit": "k1", "path": "g.py",
         "user": "@ g.py\ng", "assistant": "G", "tokens": 9, "index": 0},
    ]

    path = write(tmp_path, "train.jsonl", rows.write_dataset, data)

    expected = (
        '{"messages":[' + SYSTEM_JSON + ','
        '{"content":"@ f.py\\ne","role":"user"},'
        '{"content":"E","role":"assistant"}]}\n'
        '{"messages":[' + SYSTEM_JSON + ','
        '{"content":"@ g.py\\ng","role":"user"},'
        '{"content":"G","role":"assistant"}]}\n'
    )
    assert path.read_bytes() == expected.encode("utf-8")


def test_write_dataset_keeps_non_ascii_and_escapes_quotes_and_backslashes(tmp_path):
    data = [{"submission": "c", "commit": "k", "path": "f.py",
             "user": '@ f.py\ncafé "q" \\', "assistant": "λ\t1", "tokens": 9,
             "index": 0}]

    path = write(tmp_path, "train.jsonl", rows.write_dataset, data)

    # ensure_ascii=False: the characters stay as UTF-8 bytes, not \u escapes.
    raw = path.read_bytes()
    assert "café".encode("utf-8") in raw
    assert "λ".encode("utf-8") in raw
    assert b"\\u" not in raw
    # Quote, backslash and tab are escaped as JSON requires.
    assert b'\\"q\\"' in raw and b"\\\\" in raw and b"\\t" in raw
    assert json.loads(raw.decode("utf-8"))["messages"][1]["content"] == '@ f.py\ncafé "q" \\'


def test_write_dataset_with_no_rows_writes_an_empty_file(tmp_path):
    path = write(tmp_path, "train.jsonl", rows.write_dataset, [])
    assert path.read_bytes() == b""


def test_dataset_from_build_passes_uli_rules(tmp_path):
    out, _ = drop_build()

    path = write(tmp_path, "train.jsonl", rows.write_dataset, out["train"])

    assert check_uli_dataset(path) == []
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4
    first = json.loads(lines[0])
    assert first["messages"][0] == {"role": "system", "content": SYSTEM}
    assert first["messages"][1] == {"role": "user", "content": "@ f.py\ne"}
    assert first["messages"][2] == {"role": "assistant", "content": "E"}


# --------------------------------------------------------------------------
# write_sites
# --------------------------------------------------------------------------


def test_write_sites_one_sorted_key_line_per_test_row(tmp_path):
    test_rows = [
        {"submission": "c04", "commit": "commit04", "path": "f.py",
         "user": "@ f.py\nt1\nt2", "assistant": "T1\nT2", "tokens": 20, "index": 1},
        {"submission": "c05", "commit": "commit05", "path": "g.py",
         "user": "@ g.py\nx", "assistant": "X", "tokens": 9, "index": 0},
    ]

    path = write(tmp_path, "sites.jsonl", rows.write_sites, test_rows)

    raw = path.read_text(encoding="utf-8")
    assert raw.endswith("\n") and not raw.endswith("\n\n")
    lines = raw.split("\n")[:-1]
    assert len(lines) == 2
    first = json.loads(lines[0])
    # before is the user text without its "@ path\n" header; real_after is the
    # assistant text.
    assert first == {
        "site": "c04:1",
        "submission": "c04",
        "commit": "commit04",
        "path": "f.py",
        "user": "@ f.py\nt1\nt2",
        "before": "t1\nt2",
        "real_after": "T1\nT2",
    }
    assert list(first) == sorted(first)
    second = json.loads(lines[1])
    assert second["site"] == "c05:0"
    assert second["before"] == "x"
    assert second["real_after"] == "X"
    assert list(second) == sorted(second)


def test_write_sites_with_no_rows_writes_an_empty_file(tmp_path):
    path = write(tmp_path, "sites.jsonl", rows.write_sites, [])
    assert path.read_bytes() == b""


# --------------------------------------------------------------------------
# byte identity
# --------------------------------------------------------------------------


def test_two_builds_of_the_same_inputs_write_byte_identical_files(tmp_path):
    promoted = [promoted_item(i) for i in range(5)]

    first, _ = run_build(promoted, DROP_TABLE, window=20)
    second, _ = run_build(list(reversed(promoted)), DROP_TABLE, window=20)

    for name, writer, key in (
        ("train", rows.write_dataset, "train"),
        ("sites", rows.write_sites, "test"),
    ):
        a = write(tmp_path, f"a-{name}.jsonl", writer, first[key])
        b = write(tmp_path, f"b-{name}.jsonl", writer, second[key])
        assert a.read_bytes() == b.read_bytes()
        assert a.read_bytes() != b""


def test_writing_the_same_rows_twice_gives_the_same_bytes(tmp_path):
    out, _ = drop_build()
    for writer in (rows.write_dataset, rows.write_sites):
        a = write(tmp_path, "a.jsonl", writer, out["train"])
        b = write(tmp_path, "b.jsonl", writer, out["train"])
        assert a.read_bytes() == b.read_bytes()


# --------------------------------------------------------------------------
# a returned structure that is exactly the documented one
# --------------------------------------------------------------------------


def test_build_returns_exactly_the_four_documented_keys():
    out, _ = drop_build()

    assert set(out) == {"train", "test", "base_commit", "dropped"}
    assert set(out["dropped"]) == DROP_KEYS
    assert out["base_commit"] == "commit03"
    for row in out["train"] + out["test"]:
        assert set(row) == ROW_KEYS


@pytest.mark.parametrize("pair", [("", "x"), ("x", "")])
def test_a_dataset_row_with_an_empty_user_or_assistant_is_never_produced(pair):
    # An empty after text is dropped as empty_after, so no row has an empty
    # assistant. A user text always begins with "@ ", so it is never empty.
    before, after = pair
    table = {"commit00": [hunk("f.py", before, after)]}

    out, _ = run_build([promoted_item(i) for i in range(5)], table)

    for row in out["train"]:
        assert row["user"] != "" and row["assistant"].strip() != ""
    if after == "":
        assert out["dropped"]["empty_after"] == 1
        assert out["train"] == []
