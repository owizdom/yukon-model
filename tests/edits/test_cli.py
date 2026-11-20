"""edits/cli.py and edits/__main__.py (contract section 9, E-cli).

`python -m edits rows` runs end to end on a tiny bare repository in tmp_path, a
tiny census-style rows file and a tiny template and tokenizer. Offline.

The mirror: a root commit and five promoted commits in a chain, one edit each
to a.py (twelve lines l01..l12). Commit k replaces line 2k with "n<k>":

    k=1  line 2   before l01 l02 l03 l04          after l01 n1 l03 l04
    k=2  line 4   before n1 l03 l04 l05 l06       after n1 l03 n2 l05 l06
    k=3  line 6   before n2 l05 l06 l07 l08       after n2 l05 n3 l07 l08
    k=4  line 8   before n3 l07 l08 l09 l10       after n3 l07 n4 l09 l10
    k=5  line 10  before n4 l09 l10 l11 l12       after n4 l09 n5 l11 l12

(-U2 prints two lines of context each side, fewer at the start of the file.)
Five promoted commits: n_test = 5 * 20 // 100 = 1. Commits 1 to 4 train,
commit 5 is the one test site, and the base commit is commit 4's.

Two more commits are in the mirror and in the rows file but must not be used:
a promoted row that is not recoverable, and a rejected row.

Token counts under helpers.CHAT_TEMPLATE and helpers.build_chat_tokenizer
(system message 22 tokens, generation prompt 3, "@ a.py\\n" header 4):
    k=1  22 + (3 + 4 + 4) + 3 + (4 + 1) = 41
    k=2, 3, 4  22 + (3 + 4 + 5) + 3 + (5 + 1) = 43
"""

from __future__ import annotations

import json

import pytest

from tests.census.helpers import Origin, make_row, sha256_bytes, strings_in, ts
from tests.edits import helpers
from tests.edits.helpers import (
    SYSTEM,
    assert_ok,
    build_chat_tokenizer,
    check_uli_dataset,
    read_jsonl,
    run_edits,
    write_template,
)


def lines_of(numbers, edits):
    out = [f"l{i:02d}" for i in range(1, 13)]
    for line, text in edits.items():
        out[line - 1] = text
    return "\n".join(out) + "\n"


@pytest.fixture
def world(tmp_path):
    origin = Origin(tmp_path / "mirror.git")
    state = {}
    root = origin.commit({"a.py": lines_of(12, {})})
    parents = [root]
    commits = []
    for k in range(1, 6):
        state[2 * k] = f"n{k}"
        commit = origin.commit({"a.py": lines_of(12, state)}, parents=[parents[-1]])
        commits.append(commit)
        parents.append(commit)

    # A promoted row that is not recoverable, and a rejected row: both change
    # a.py on top of commit 5, in a way no promoted recoverable row does.
    not_recoverable = origin.commit(
        {"a.py": lines_of(12, {**state, 12: "NOTRECOVERABLE"})}, parents=[commits[-1]]
    )
    rejected = origin.commit(
        {"a.py": lines_of(12, {**state, 1: "REJECTED"})}, parents=[commits[-1]]
    )

    census_rows = []
    for k in range(1, 6):
        census_rows.append(
            make_row(
                id=f"p{k}",
                created_at=ts(k),
                outcome="promoted",
                recoverable=True,
                parent=parents[k - 1],
                commit=commits[k - 1],
            )
        )
    census_rows.append(
        make_row(
            id="p6",
            created_at=ts(6),
            outcome="promoted",
            recoverable=False,
            parent=commits[-1],
            commit=not_recoverable,
        )
    )
    census_rows.append(
        make_row(
            id="r7",
            created_at=ts(7),
            outcome="rejected",
            recoverable=True,
            parent=commits[-1],
            commit=rejected,
        )
    )
    # Written out of order on purpose.
    shuffled = [census_rows[i] for i in (4, 6, 1, 5, 0, 3, 2)]
    rows_file = tmp_path / "rows.jsonl"
    rows_file.write_text(
        "".join(
            json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n" for r in shuffled
        )
    )
    template_file = write_template(tmp_path / "chat.jinja")
    tokenizer_file = build_chat_tokenizer(tmp_path / "tokenizer.json")
    return {
        "origin": origin,
        "mirror": origin.path,
        "rows_file": rows_file,
        "template": template_file,
        "tokenizer": tokenizer_file,
        "commits": commits,
        "parents": parents,
        "tmp": tmp_path,
    }


def run_rows(world, out_name, *extra):
    out = world["tmp"] / out_name
    proc = run_edits(
        "rows",
        "--rows-file", world["rows_file"],
        "--mirror", world["mirror"],
        "--paths", "a.py",
        "--template", world["template"],
        "--tokenizer", world["tokenizer"],
        "--out", out,
        *extra,
    )
    return proc, out


def messages_of(user, assistant):
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user},
        {"role": "assistant", "content": assistant},
    ]


TRAIN_EXPECTED = [
    ("@ a.py\nl01\nl02\nl03\nl04", "l01\nn1\nl03\nl04"),
    ("@ a.py\nn1\nl03\nl04\nl05\nl06", "n1\nl03\nn2\nl05\nl06"),
    ("@ a.py\nn2\nl05\nl06\nl07\nl08", "n2\nl05\nn3\nl07\nl08"),
    ("@ a.py\nn3\nl07\nl08\nl09\nl10", "n3\nl07\nn4\nl09\nl10"),
]

# --------------------------------------------------------------------------
# rows
# --------------------------------------------------------------------------


def test_rows_writes_the_three_output_files(world):
    proc, out = run_rows(world, "out")

    assert_ok(proc)
    for name in ("train.jsonl", "sites.jsonl", "ROWS.json"):
        assert (out / name).is_file(), name


def test_rows_train_file_passes_uli_rules_and_holds_the_four_training_rows(world):
    proc, out = run_rows(world, "out")
    assert_ok(proc)

    assert check_uli_dataset(out / "train.jsonl") == []
    got = [row["messages"] for row in read_jsonl(out / "train.jsonl")]
    assert got == [messages_of(user, assistant) for user, assistant in TRAIN_EXPECTED]


def test_rows_sites_file_holds_the_one_test_site_on_the_last_commit(world):
    proc, out = run_rows(world, "out")
    assert_ok(proc)

    sites = read_jsonl(out / "sites.jsonl")

    assert sites == [
        {
            "site": "p5:0",
            "submission": "p5",
            "commit": world["commits"][4],
            "path": "a.py",
            "user": "@ a.py\nn4\nl09\nl10\nl11\nl12",
            "before": "n4\nl09\nl10\nl11\nl12",
            "real_after": "n4\nl09\nn5\nl11\nl12",
        }
    ]


def test_rows_ignores_rows_that_are_not_promoted_and_recoverable(world):
    proc, out = run_rows(world, "out")
    assert_ok(proc)

    everything = (out / "train.jsonl").read_text() + (out / "sites.jsonl").read_text()
    assert "NOTRECOVERABLE" not in everything
    assert "REJECTED" not in everything


def test_rows_manifest_records_the_base_commit_and_both_input_hashes(world):
    proc, out = run_rows(world, "out")
    assert_ok(proc)

    manifest = json.loads((out / "ROWS.json").read_text())
    strings = set(strings_in(manifest))

    # Base commit: the last training commit, commit 4.
    assert world["commits"][3] in strings
    # The template and tokenizer files' SHA-256.
    assert sha256_bytes(world["template"].read_bytes()) in strings
    assert sha256_bytes(world["tokenizer"].read_bytes()) in strings


def test_rows_manifest_is_a_json_object_with_the_row_counts(world):
    proc, out = run_rows(world, "out")
    assert_ok(proc)

    manifest = json.loads((out / "ROWS.json").read_text())

    assert isinstance(manifest, dict)
    numbers = []

    def walk(node):
        if isinstance(node, bool):
            return
        if isinstance(node, (int, float)):
            numbers.append(node)
        elif isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(manifest)
    # 4 training rows and 1 test site appear as counts somewhere.
    assert 4 in numbers and 1 in numbers


def test_a_second_run_gives_byte_identical_files(world):
    first, out_one = run_rows(world, "out-one")
    second, out_two = run_rows(world, "out-two")
    assert_ok(first)
    assert_ok(second)

    for name in ("train.jsonl", "sites.jsonl", "ROWS.json"):
        assert (out_one / name).read_bytes() == (out_two / name).read_bytes(), name
        assert (out_one / name).read_bytes() != b""


def test_a_second_run_into_the_same_directory_leaves_the_same_files(world):
    first, out = run_rows(world, "out")
    assert_ok(first)
    before = {n: (out / n).read_bytes() for n in ("train.jsonl", "sites.jsonl", "ROWS.json")}

    second, _ = run_rows(world, "out")
    assert_ok(second)

    assert {n: (out / n).read_bytes() for n in before} == before


def test_the_budget_keeps_the_latest_rows_that_fit(world):
    # Token counts (module docstring): 41, 43, 43, 43 for commits 1 to 4.
    # epochs 1, budget 129: 43 + 43 + 43 = 129 is at the budget, adding 41 is not.
    proc, out = run_rows(world, "out", "--budget", "129", "--epochs", "1")
    assert_ok(proc)

    got = [row["messages"][1]["content"] for row in read_jsonl(out / "train.jsonl")]
    assert got == [user for user, _ in TRAIN_EXPECTED[1:]]


def test_one_token_under_that_budget_drops_one_more_row(world):
    proc, out = run_rows(world, "out", "--budget", "128", "--epochs", "1")
    assert_ok(proc)

    got = [row["messages"][1]["content"] for row in read_jsonl(out / "train.jsonl")]
    assert got == [user for user, _ in TRAIN_EXPECTED[2:]]


def test_epochs_multiply_the_tokens_against_the_budget(world):
    # epochs 2, budget 258: (43 + 43 + 43) * 2 = 258 fits exactly three rows.
    proc, out = run_rows(world, "out", "--budget", "258", "--epochs", "2")
    assert_ok(proc)
    got = [row["messages"][1]["content"] for row in read_jsonl(out / "train.jsonl")]
    assert got == [user for user, _ in TRAIN_EXPECTED[1:]]

    # epochs 2, budget 257: only two.
    proc, out = run_rows(world, "out-b", "--budget", "257", "--epochs", "2")
    assert_ok(proc)
    got = [row["messages"][1]["content"] for row in read_jsonl(out / "train.jsonl")]
    assert got == [user for user, _ in TRAIN_EXPECTED[2:]]


def test_the_budget_does_not_change_the_test_sites(world):
    full, out_full = run_rows(world, "out-full")
    small, out_small = run_rows(world, "out-small", "--budget", "129", "--epochs", "1")
    assert_ok(full)
    assert_ok(small)

    assert (out_full / "sites.jsonl").read_bytes() == (out_small / "sites.jsonl").read_bytes()


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------


def judge_result(site, verdict):
    return {
        "site": site,
        "verdict": verdict,
        "build_seconds": None,
        "check_seconds": None,
        "score": None,
        "matches_real": False,
    }


def write_results(path, results):
    path.write_text(
        "".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n" for r in results)
    )
    return path


def test_report_writes_a_pass_when_every_site_flips_to_valid(tmp_path):
    base = write_results(
        tmp_path / "base.jsonl",
        [judge_result(f"s{i}:0", "build_failed") for i in range(5)],
    )
    tuned = write_results(
        tmp_path / "tuned.jsonl", [judge_result(f"s{i}:0", "valid") for i in range(5)]
    )
    out = tmp_path / "REPORT.md"

    proc = run_edits("report", "--base", base, "--tuned", tuned, "--out", out)

    assert_ok(proc)
    text = out.read_text()
    assert [l for l in text.splitlines() if l.startswith("Result:")] == ["Result: PASS"]


def test_report_writes_a_fail_for_two_equal_arms(tmp_path):
    verdicts = ["valid", "build_failed", "valid", "unchanged", "build_failed", "valid"]
    results = [judge_result(f"s{i}:0", v) for i, v in enumerate(verdicts)]
    base = write_results(tmp_path / "base.jsonl", results)
    tuned = write_results(tmp_path / "tuned.jsonl", results)
    out = tmp_path / "REPORT.md"

    proc = run_edits("report", "--base", base, "--tuned", tuned, "--out", out)

    assert_ok(proc)
    text = out.read_text()
    assert [l for l in text.splitlines() if l.startswith("Result:")] == ["Result: FAIL"]


def test_report_is_the_same_text_the_library_builds_and_is_repeatable(tmp_path):
    from edits import report

    verdicts_base = ["build_failed", "valid", "unchanged", "build_failed", "valid", "no_site"]
    verdicts_tuned = ["valid", "valid", "valid", "build_failed", "valid", "check_failed"]
    base_results = [judge_result(f"s{i}:0", v) for i, v in enumerate(verdicts_base)]
    tuned_results = [judge_result(f"s{i}:0", v) for i, v in enumerate(verdicts_tuned)]
    base = write_results(tmp_path / "base.jsonl", base_results)
    tuned = write_results(tmp_path / "tuned.jsonl", tuned_results)

    one = run_edits("report", "--base", base, "--tuned", tuned, "--out", tmp_path / "one.md")
    two = run_edits("report", "--base", base, "--tuned", tuned, "--out", tmp_path / "two.md")

    assert_ok(one)
    assert_ok(two)
    assert (tmp_path / "one.md").read_bytes() == (tmp_path / "two.md").read_bytes()
    assert (tmp_path / "one.md").read_text().strip() == report.build(
        base_results, tuned_results
    ).strip()


def test_report_with_mismatched_sites_exits_non_zero(tmp_path):
    base = write_results(tmp_path / "base.jsonl", [judge_result("a:0", "valid")])
    tuned = write_results(tmp_path / "tuned.jsonl", [judge_result("b:0", "valid")])
    out = tmp_path / "REPORT.md"

    proc = run_edits("report", "--base", base, "--tuned", tuned, "--out", out)

    assert proc.returncode != 0
    assert not out.exists()
