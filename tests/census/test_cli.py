"""census/cli.py and census/__main__.py: `python -m census <command>` (section 6).

Offline end to end. The snapshot is made by the census's own `fetch_snapshot`
fed with fakes (so the saved layout is whatever the census writes), the
"GitHub" repositories are bare repositories in tmp_path whose paths are the
benchmarks' `sourceUrl`, and git is limited to the local file transport. The
`fetch` command is not run here: it is covered through `api.fetch_snapshot`.

The contract does not say how a mirror directory is named inside `--mirrors`,
so the tests never build one by hand: `mirror` creates them, `rows` reads them,
and `find_mirrors` locates them by shape.
"""

from __future__ import annotations

import json
import shutil
from types import SimpleNamespace

import pytest

from tests.census.helpers import (
    FIXED_NOW_PREFIX,
    ROW_KEYS,
    Origin,
    all_refs,
    assert_ok,
    build_snapshot,
    build_tokenizer,
    files_under,
    find_mirrors,
    has_commit,
    heads,
    make_benchmark,
    make_sub,
    read_jsonl,
    run_census,
    sha256_bytes,
    strings_in,
    ts,
)

GHOST = "e" * 40  # a commit the API records but no repository holds


def _tree(solve, readme="readme\n"):
    return {"README.md": readme, "solve.py": solve}


# --------------------------------------------------------------------------
# the workspace: three benchmarks on three local "GitHub" repositories
# --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def ws(tmp_path_factory, module_environment):
    root = tmp_path_factory.mktemp("cli")

    # alice/alpha: plain paths; one candidate only reachable from a pull ref
    alpha = Origin(root / "origins" / "alpha.git")
    a_b0 = alpha.commit(_tree("a\nb\nc\nd\n"), branch="main")
    a_x1 = alpha.commit(_tree("a\nB\nc\nd\n"), parents=[a_b0], branch="submissions/s-a1")
    a_x2 = alpha.commit(_tree("a\nB\nC\nd\nE\n"), parents=[a_b0], branch="submissions/s-a2")
    a_hidden = alpha.commit(
        _tree("a\nb\nc\nd\nH\n"), parents=[a_b0], ref="refs/pull/1/head"
    )

    # bob/beta: rootDir "pareto", editable path "cand"
    beta = Origin(root / "origins" / "beta.git")
    files = {"pareto/cand/claim.json": "{}\n", "cand/claim.json": "{}\n"}
    b_b0 = beta.commit(files, branch="main")
    b_k1 = beta.commit(
        {**files, "pareto/cand/claim.json": '{"k":1}\n'}, parents=[b_b0], branch="s/k1"
    )
    b_k2 = beta.commit(
        {**files, "cand/claim.json": '{"k":2}\n'}, parents=[b_b0], branch="s/k2"
    )

    # carol/gamma: never mirrored
    # (its own README, so none of its commits is byte-identical to alpha's:
    # commits built by the helpers are deterministic)
    gamma = Origin(root / "origins" / "gamma.git")
    c_b0 = gamma.commit(_tree("a\nb\nc\nd\n", "gamma\n"), branch="main")
    c_x1 = gamma.commit(
        _tree("a\nB\nc\nd\n", "gamma\n"), parents=[c_b0], branch="submissions/s-c1"
    )
    c_x2 = gamma.commit(
        _tree("a\nb\nC\nd\n", "gamma\n"), parents=[c_b0], branch="submissions/s-c2"
    )

    benchmarks = [
        make_benchmark("bench-c", "carol/gamma", source_url=gamma.url, editable=["solve.py"]),
        make_benchmark("bench-a", "alice/alpha", source_url=alpha.url, editable=["solve.py"]),
        make_benchmark(
            "bench-b", "bob/beta", status="closed", source_url=beta.url,
            editable=["cand"], root_dir="pareto",
        ),
    ]
    S = make_sub
    submissions = {
        "bench-a": [
            S("s-a1", kind="rejected", solver="alice", created_at=ts(1), commit=a_x1,
              note="Model: m-one\nHarness: h-one"),
            S("s-a2", kind="promoted", solver="alice", created_at=ts(2), commit=a_x2,
              promoted_at=ts(3), score=9.0),
            S("s-a3", kind="failed", solver="alice", created_at=ts(3)),
            S("s-a4", kind="rejected", solver="alice", created_at=ts(4), commit=a_hidden),
            S("s-a5", kind="failed", solver="alice", created_at=ts(5), commit=GHOST),
        ],
        "bench-b": [
            S("s-b1", kind="rejected", solver="bob", created_at=ts(1), commit=b_k1),
            S("s-b2", kind="rejected", solver="bob", created_at=ts(2), commit=b_k2),
        ],
        "bench-c": [
            S("s-c1", kind="rejected", solver="carol", created_at=ts(1), commit=c_x1),
            S("s-c2", kind="promoted", solver="carol", created_at=ts(2), commit=c_x2),
        ],
    }
    snapshot = build_snapshot(root / "snapshot", benchmarks, submissions)
    tokenizer = build_tokenizer(root / "tokenizer.json")
    origins = {"alpha": alpha, "beta": beta, "gamma": gamma}
    refs_before = {name: all_refs(o.path) for name, o in origins.items()}

    mirrors = root / "mirrors"
    mirror_runs = [
        run_census("mirror", "--snapshot", snapshot, "--mirrors", mirrors, "--only", name)
        for name in ("alice/alpha", "bob/beta")
    ]
    out = root / "rows-out"
    rows_run = run_census(
        "rows", "--snapshot", snapshot, "--mirrors", mirrors,
        "--tokenizer", tokenizer, "--out", out,
    )
    return SimpleNamespace(
        root=root,
        snapshot=snapshot,
        tokenizer=tokenizer,
        mirrors=mirrors,
        out=out,
        mirror_runs=mirror_runs,
        rows_run=rows_run,
        origins=origins,
        refs_before=refs_before,
        commits=dict(
            a_b0=a_b0, a_x1=a_x1, a_x2=a_x2, a_hidden=a_hidden,
            b_b0=b_b0, b_k1=b_k1, b_k2=b_k2, c_b0=c_b0, c_x1=c_x1, c_x2=c_x2,
        ),
    )


def _rows(ws, bench_id, out=None):
    return {r["id"]: r for r in read_jsonl((out or ws.out) / "rows" / f"{bench_id}.jsonl")}


# --------------------------------------------------------------------------
# --help
# --------------------------------------------------------------------------


def test_help_lists_the_four_commands():
    proc = run_census("--help")
    assert_ok(proc)
    for command in ("fetch", "mirror", "rows", "table"):
        assert command in proc.stdout


# --------------------------------------------------------------------------
# mirror
# --------------------------------------------------------------------------


def test_mirror_runs_for_the_named_benchmarks(ws):
    for proc in ws.mirror_runs:
        assert_ok(proc)


def test_mirror_makes_one_bare_mirror_per_named_benchmark_and_none_for_the_rest(ws):
    mirrors = find_mirrors(ws.mirrors)
    assert len(mirrors) == 2
    # carol/gamma fails the pre-gate and is not named: its commits are nowhere
    for sha in (ws.commits["c_b0"], ws.commits["c_x1"], ws.commits["c_x2"]):
        assert not any(has_commit(m, sha) for m in mirrors)


def test_mirror_fetches_every_branch_head(ws):
    (mirror,) = [m for m in find_mirrors(ws.mirrors) if has_commit(m, ws.commits["a_b0"])]
    assert heads(mirror) == heads(ws.origins["alpha"].path)


def test_mirror_fetches_a_recorded_commit_by_sha_when_no_branch_reaches_it(ws):
    (mirror,) = [m for m in find_mirrors(ws.mirrors) if has_commit(m, ws.commits["a_b0"])]
    assert has_commit(mirror, ws.commits["a_hidden"])


def test_mirror_leaves_a_commit_that_does_not_exist_missing_and_still_succeeds(ws):
    assert_ok(ws.mirror_runs[0])  # alice/alpha records GHOST
    assert not any(has_commit(m, GHOST) for m in find_mirrors(ws.mirrors))


def test_mirror_changes_nothing_in_the_source_repositories(ws):
    for name, origin in ws.origins.items():
        assert all_refs(origin.path) == ws.refs_before[name], name


def test_mirror_only_takes_several_names(ws, tmp_path):
    mirrors = tmp_path / "mirrors"
    proc = run_census(
        "mirror", "--snapshot", ws.snapshot, "--mirrors", mirrors,
        "--only", "alice/alpha", "bob/beta",
    )
    assert_ok(proc)
    found = find_mirrors(mirrors)
    assert len(found) == 2
    assert any(has_commit(m, ws.commits["a_b0"]) for m in found)
    assert any(has_commit(m, ws.commits["b_b0"]) for m in found)


def test_mirror_without_only_mirrors_a_benchmark_that_passes_the_pre_gate(tmp_path):
    delta = Origin(tmp_path / "origins" / "delta.git")
    d0 = delta.commit(_tree("a\nb\n"), branch="main")
    d1 = delta.commit(_tree("a\nB\n"), parents=[d0], branch="submissions/d1")
    eps = Origin(tmp_path / "origins" / "eps.git")
    e0 = eps.commit(_tree("a\nb\n", "eps\n"), branch="main")
    e1 = eps.commit(_tree("a\nB\n", "eps\n"), parents=[e0], branch="submissions/e1")

    kinds = ["promoted"] * 60 + ["rejected"] * 120 + ["failed"] * 120
    submissions = {
        "bench-d": [
            make_sub(f"d-{i:03d}", kind=kind, created_at=ts(i), commit=d1)
            for i, kind in enumerate(kinds)
        ],
        "bench-e": [make_sub(f"e-{i}", kind="rejected", created_at=ts(i), commit=e1) for i in range(3)],
    }
    benchmarks = [
        make_benchmark("bench-d", "dave/delta", source_url=delta.url),
        make_benchmark("bench-e", "erin/eps", source_url=eps.url),
    ]
    snapshot = build_snapshot(tmp_path / "snapshot", benchmarks, submissions)
    mirrors = tmp_path / "mirrors"
    assert_ok(run_census("mirror", "--snapshot", snapshot, "--mirrors", mirrors))
    found = find_mirrors(mirrors)
    assert len(found) == 1
    assert has_commit(found[0], d1)  # 300 graded rows with a commit: passes
    assert not has_commit(found[0], e1)  # 3 rows: fails, not named


def test_mirror_makes_one_mirror_per_source_url(tmp_path):
    shared = Origin(tmp_path / "origins" / "shared.git")
    s0 = shared.commit(_tree("a\nb\n"), branch="main")
    s1 = shared.commit(_tree("a\nB\n"), parents=[s0], branch="submissions/s1")
    benchmarks = [
        make_benchmark("bench-1", "one/first", source_url=shared.url),
        make_benchmark("bench-2", "two/second", source_url=shared.url),
    ]
    submissions = {
        "bench-1": [make_sub("x-1", commit=s1, created_at=ts(1))],
        "bench-2": [make_sub("x-2", commit=s1, created_at=ts(2))],
    }
    snapshot = build_snapshot(tmp_path / "snapshot", benchmarks, submissions)
    mirrors = tmp_path / "mirrors"
    for name in ("one/first", "two/second"):
        assert_ok(run_census("mirror", "--snapshot", snapshot, "--mirrors", mirrors, "--only", name))
    assert len(find_mirrors(mirrors)) == 1


# --------------------------------------------------------------------------
# rows
# --------------------------------------------------------------------------


def test_rows_command_succeeds(ws):
    assert_ok(ws.rows_run)


def test_rows_writes_one_file_per_benchmark_and_rows_json(ws):
    assert_ok(ws.rows_run)
    names = set(files_under(ws.out))
    assert {
        "rows/bench-a.jsonl",
        "rows/bench-b.jsonl",
        "rows/bench-c.jsonl",
        "ROWS.json",
    } <= names
    assert {n for n in names if n.startswith("rows/")} == {
        "rows/bench-a.jsonl", "rows/bench-b.jsonl", "rows/bench-c.jsonl",
    }


def test_rows_files_are_canonical_json_lines_sorted_with_every_key(ws):
    for bench_id in ("bench-a", "bench-b", "bench-c"):
        text = (ws.out / "rows" / f"{bench_id}.jsonl").read_text(encoding="utf-8")
        assert text.endswith("\n")
        parsed = [json.loads(line) for line in text.splitlines()]
        assert parsed
        for line, row in zip(text.splitlines(), parsed):
            assert set(row) == ROW_KEYS
            assert line == json.dumps(
                row, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            )
        keys = [(r["created_at"], r["id"]) for r in parsed]
        assert keys == sorted(keys)


def test_rows_for_a_mirrored_benchmark(ws):
    rows = _rows(ws, "bench-a")
    assert list(rows) == ["s-a1", "s-a2", "s-a3", "s-a4", "s-a5"]
    c = ws.commits

    a1 = rows["s-a1"]
    assert a1["outcome"] == "rejected"
    assert a1["commit"] == c["a_x1"] and a1["commit_source"] == "submission"
    assert a1["in_mirror"] is True and a1["recoverable"] is True
    assert a1["parent"] == c["a_b0"]
    assert a1["diff_files"] == 1
    assert a1["model"] == "m-one" and a1["harness"] == "h-one"
    assert a1["prev_id"] is None

    assert rows["s-a2"]["outcome"] == "promoted"
    assert rows["s-a2"]["prev_id"] == "s-a1"
    assert rows["s-a2"]["prev_changed_lines"] == 3

    # the pull-ref commit was fetched by SHA, so it is usable
    a4 = rows["s-a4"]
    assert a4["in_mirror"] is True and a4["recoverable"] is True
    assert a4["prev_id"] == "s-a2" and a4["prev_changed_lines"] == 6

    a3 = rows["s-a3"]
    assert a3["commit"] is None and a3["commit_source"] == "none"
    assert a3["in_mirror"] is False and a3["recoverable"] is False

    a5 = rows["s-a5"]
    assert a5["commit"] == GHOST
    assert a5["in_mirror"] is False and a5["recoverable"] is False
    assert a5["parent"] is None and a5["diff_tokens"] is None


def test_rows_counts_diff_tokens_with_the_tokenizer_file_and_no_special_tokens(ws):
    # the diff of a1 has 47 pieces; the tokenizer would add 2 more specials
    assert _rows(ws, "bench-a")["s-a1"]["diff_tokens"] == 47


def test_rows_apply_the_benchmarks_root_dir(ws):
    rows = _rows(ws, "bench-b")
    # pareto/cand changed in k1; cand/ at the repository root changed in k2
    assert rows["s-b1"]["recoverable"] is True
    assert rows["s-b2"]["in_mirror"] is True
    assert rows["s-b2"]["recoverable"] is False


def test_rows_for_a_benchmark_with_no_mirror_have_null_git_fields(ws):
    rows = _rows(ws, "bench-c")
    assert set(rows) == {"s-c1", "s-c2"}
    for row in rows.values():
        assert row["in_mirror"] is False
        assert row["recoverable"] is False
        for field in (
            "parent", "base_tree", "cand_tree", "diff_files", "diff_bytes",
            "diff_tokens", "prev_id", "prev_changed_lines",
        ):
            assert row[field] is None, field
    assert rows["s-c1"]["commit"] == ws.commits["c_x1"]  # the API's record is kept


def test_rows_json_holds_the_tokenizer_hash_and_the_snapshot_fetch_time(ws):
    data = json.loads((ws.out / "ROWS.json").read_text(encoding="utf-8"))
    strings = list(strings_in(data))
    assert sha256_bytes(ws.tokenizer.read_bytes()) in strings
    assert any(s.startswith(FIXED_NOW_PREFIX) for s in strings)


def test_rows_rerun_is_byte_identical(ws, tmp_path):
    again = tmp_path / "rows-again"
    assert_ok(
        run_census(
            "rows", "--snapshot", ws.snapshot, "--mirrors", ws.mirrors,
            "--tokenizer", ws.tokenizer, "--out", again,
        )
    )
    assert files_under(again)  # not vacuously equal: the command wrote something
    assert files_under(again) == files_under(ws.out)


# --------------------------------------------------------------------------
# table
# --------------------------------------------------------------------------


def _table(ws, tmp_path, name, *always):
    json_path = tmp_path / f"{name}.json"
    md_path = tmp_path / f"{name}.md"
    args = [
        "table", "--snapshot", ws.snapshot, "--rows", ws.out,
        "--json", json_path, "--md", md_path,
    ]
    if always:
        args += ["--always", *always]
    proc = run_census(*args)
    assert_ok(proc)
    return json_path, md_path


def test_table_writes_the_census_json_in_name_order(ws, tmp_path):
    json_path, md_path = _table(ws, tmp_path, "census")
    assert json_path.is_file() and md_path.is_file()
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert [b["name"] for b in data["benchmarks"]] == [
        "alice/alpha", "bob/beta", "carol/gamma",
    ]


def test_table_json_carries_each_benchmarks_figures(ws, tmp_path):
    json_path, _ = _table(ws, tmp_path, "census")
    items = {b["name"]: b for b in json.loads(json_path.read_text(encoding="utf-8"))["benchmarks"]}

    alpha = items["alice/alpha"]
    assert alpha["id"] == "bench-a"
    assert alpha["status"] == "open"
    assert alpha["source_url"] == ws.origins["alpha"].url
    assert alpha["mirrored"] is True
    assert alpha["first_at"] == ts(1) and alpha["last_at"] == ts(5)
    assert alpha["counts"] == {
        "promoted": {"total": 1, "with_commit": 1, "in_mirror": 1, "recoverable": 1},
        "rejected": {"total": 2, "with_commit": 2, "in_mirror": 2, "recoverable": 2},
        "failed": {"total": 2, "with_commit": 1, "in_mirror": 0, "recoverable": 0},
        "other": 0,
        "all": 5,
    }
    assert alpha["gate"]["usable"] == 3
    assert alpha["gate"]["passes"] is False

    beta = items["bob/beta"]
    assert beta["status"] == "closed"
    assert beta["counts"]["rejected"] == {
        "total": 2, "with_commit": 2, "in_mirror": 2, "recoverable": 1,
    }

    gamma = items["carol/gamma"]
    assert gamma["mirrored"] is False
    assert gamma["counts"]["rejected"]["in_mirror"] == 0
    assert gamma["counts"]["promoted"]["with_commit"] == 1
    assert gamma["gate"]["usable"] == 0


def test_table_markdown_shows_small_benchmarks_only_when_named(ws, tmp_path):
    _, plain = _table(ws, tmp_path, "plain")
    text = plain.read_text(encoding="utf-8")
    for name in ("alice/alpha", "bob/beta", "carol/gamma"):
        assert name not in text  # each has fewer than 300 submissions

    _, named = _table(ws, tmp_path, "named", "alice/alpha")
    text = named.read_text(encoding="utf-8")
    assert "alice/alpha" in text
    assert "bob/beta" not in text and "carol/gamma" not in text


def test_table_always_takes_several_names(ws, tmp_path):
    _, md_path = _table(ws, tmp_path, "several", "alice/alpha", "bob/beta")
    text = md_path.read_text(encoding="utf-8")
    assert "alice/alpha" in text and "bob/beta" in text
    assert "carol/gamma" not in text


def test_table_output_can_be_rebuilt_byte_identically(ws, tmp_path):
    first_json, first_md = _table(ws, tmp_path, "first", "alice/alpha", "bob/beta")
    second_json, second_md = _table(ws, tmp_path, "second", "alice/alpha", "bob/beta")
    assert first_json.read_bytes() == second_json.read_bytes()
    assert first_md.read_bytes() == second_md.read_bytes()
    assert first_md.read_bytes()


# --------------------------------------------------------------------------
# review round 1: the completion marker (contract section 10)
# --------------------------------------------------------------------------

COMPLETE = "census-complete.json"


def _complete_files(mirrors):
    return sorted(mirrors.rglob(COMPLETE)) if mirrors.exists() else []


def _completed_ids(mirrors):
    ids = set()
    for path in _complete_files(mirrors):
        ids.update(json.loads(path.read_text(encoding="utf-8"))["benchmarks"])
    return ids


def _md_cells(md_path, name):
    lines = [
        line for line in md_path.read_text(encoding="utf-8").splitlines()
        if line.startswith("| ") and line[2:].split(" |")[0].strip() == name
    ]
    assert len(lines) == 1, f"{name!r} not in the table once"
    return [c.strip() for c in lines[0].strip().strip("|").split("|")]


def _rows_and_table(tmp_path, snapshot, mirrors, tokenizer, *always):
    out = tmp_path / "rows-out"
    assert_ok(
        run_census(
            "rows", "--snapshot", snapshot, "--mirrors", mirrors,
            "--tokenizer", tokenizer, "--out", out,
        )
    )
    json_path, md_path = tmp_path / "census.json", tmp_path / "census.md"
    assert_ok(
        run_census(
            "table", "--snapshot", snapshot, "--rows", out,
            "--json", json_path, "--md", md_path, "--always", *always,
        )
    )
    return out, json.loads(json_path.read_text(encoding="utf-8")), md_path


GIT_FIELDS = (
    "parent", "base_tree", "cand_tree", "diff_files", "diff_bytes",
    "diff_tokens", "prev_id", "prev_changed_lines",
)


def _assert_unmirrored_rows(rows):
    assert rows
    for row in rows:
        assert row["in_mirror"] is False
        assert row["recoverable"] is False
        for field in GIT_FIELDS:
            assert row[field] is None, field


def test_mirror_writes_a_completion_file_naming_the_benchmark(tmp_path):
    origin = Origin(tmp_path / "origins" / "solo.git")
    s0 = origin.commit(_tree("a\nb\n"), branch="main")
    s1 = origin.commit(_tree("a\nB\n"), parents=[s0], branch="submissions/s1")
    snapshot = build_snapshot(
        tmp_path / "snapshot",
        [make_benchmark("bench-z", "zed/solo", source_url=origin.url)],
        {"bench-z": [make_sub("z-1", commit=s1, created_at=ts(1))]},
    )
    mirrors = tmp_path / "mirrors"
    assert_ok(run_census("mirror", "--snapshot", snapshot, "--mirrors", mirrors, "--only", "zed/solo"))
    (mirror,) = find_mirrors(mirrors)
    marker = mirror / COMPLETE
    assert marker.is_file()
    assert json.loads(marker.read_text(encoding="utf-8")) == {"benchmarks": ["bench-z"]}


def test_completion_file_lists_every_benchmark_of_a_shared_url_sorted(tmp_path):
    origin = Origin(tmp_path / "origins" / "shared.git")
    s0 = origin.commit(_tree("a\nb\n"), branch="main")
    s1 = origin.commit(_tree("a\nB\n"), parents=[s0], branch="submissions/s1")
    snapshot = build_snapshot(
        tmp_path / "snapshot",
        [
            make_benchmark("bench-2", "two/second", source_url=origin.url),
            make_benchmark("bench-1", "one/first", source_url=origin.url),
        ],
        {
            "bench-1": [make_sub("x-1", commit=s1, created_at=ts(1))],
            "bench-2": [make_sub("x-2", commit=s1, created_at=ts(2))],
        },
    )
    mirrors = tmp_path / "mirrors"
    assert_ok(
        run_census(
            "mirror", "--snapshot", snapshot, "--mirrors", mirrors,
            "--only", "two/second", "one/first",
        )
    )
    (mirror,) = find_mirrors(mirrors)
    data = json.loads((mirror / COMPLETE).read_text(encoding="utf-8"))
    assert data == {"benchmarks": ["bench-1", "bench-2"]}


@pytest.fixture
def half_broken(tmp_path, module_environment):
    """Two repositories; the source of the first vanishes before `mirror` runs.

    The failing repository's mirror key sorts first, so a run that stops at the
    first failure would never reach the good one.
    """
    gone = Origin(tmp_path / "origins" / "a-gone.git")
    g0 = gone.commit(_tree("a\nb\n", "gone\n"), branch="main")
    g1 = gone.commit(_tree("a\nB\n", "gone\n"), parents=[g0], branch="submissions/g1")
    good = Origin(tmp_path / "origins" / "z-good.git")
    k0 = good.commit(_tree("a\nb\n", "good\n"), branch="main")
    k1 = good.commit(_tree("a\nB\n", "good\n"), parents=[k0], branch="submissions/k1")
    k2 = good.commit(_tree("a\nb\nC\n", "good\n"), parents=[k0], branch="submissions/k2")
    benchmarks = [
        make_benchmark("bench-gone", "gina/gone", source_url=gone.url),
        make_benchmark("bench-good", "gus/good", source_url=good.url),
    ]
    submissions = {
        "bench-gone": [
            make_sub("g-1", kind="rejected", solver="gina", created_at=ts(1), commit=g1),
            make_sub("g-2", kind="promoted", solver="gina", created_at=ts(2), commit=g1),
        ],
        "bench-good": [
            make_sub("k-1", kind="rejected", solver="gus", created_at=ts(1), commit=k1),
            make_sub("k-2", kind="promoted", solver="gus", created_at=ts(2), commit=k2),
        ],
    }
    snapshot = build_snapshot(tmp_path / "snapshot", benchmarks, submissions)
    tokenizer = build_tokenizer(tmp_path / "tokenizer.json")
    shutil.rmtree(gone.path)
    mirrors = tmp_path / "mirrors"
    proc = run_census(
        "mirror", "--snapshot", snapshot, "--mirrors", mirrors,
        "--only", "gina/gone", "gus/good",
    )
    return SimpleNamespace(
        tmp_path=tmp_path, snapshot=snapshot, tokenizer=tokenizer, mirrors=mirrors,
        proc=proc, good_commits=(k1, k2),
    )


def test_mirror_exits_non_zero_when_one_repo_failed_after_trying_all_of_them(half_broken):
    # "`mirror` exits non-zero when any repo failed, after trying all of them."
    assert half_broken.proc.returncode != 0, half_broken.proc.stderr
    # the good repository, tried after the failing one, is mirrored and complete
    good = [m for m in find_mirrors(half_broken.mirrors) if has_commit(m, half_broken.good_commits[0])]
    assert len(good) == 1
    assert has_commit(good[0], half_broken.good_commits[1])
    marker = json.loads((good[0] / COMPLETE).read_text(encoding="utf-8"))
    assert marker == {"benchmarks": ["bench-good"]}


def test_a_failed_fetch_leaves_the_benchmark_out_of_every_completion_file(half_broken):
    assert _completed_ids(half_broken.mirrors) == {"bench-good"}


def test_a_benchmark_whose_repo_failed_is_not_mirrored_in_rows_or_table(half_broken):
    h = half_broken
    out, census, md_path = _rows_and_table(
        h.tmp_path, h.snapshot, h.mirrors, h.tokenizer, "gina/gone", "gus/good"
    )
    items = {b["name"]: b for b in census["benchmarks"]}
    assert items["gina/gone"]["mirrored"] is False
    assert items["gus/good"]["mirrored"] is True
    _assert_unmirrored_rows(read_jsonl(out / "rows" / "bench-gone.jsonl"))
    good_rows = read_jsonl(out / "rows" / "bench-good.jsonl")
    assert all(r["in_mirror"] and r["recoverable"] for r in good_rows)

    cells = _md_cells(md_path, "gina/gone")
    assert len(cells) == 14
    assert cells[8] == "not mirrored"  # gate
    for index in (6, 7, 9, 10, 11, 12, 13):  # usable, smallest class, test rows,
        assert cells[index] == "n/a", (index, cells)  # median, share, both luck cells
    assert "not mirrored" not in " ".join(_md_cells(md_path, "gus/good"))


def test_a_benchmark_sharing_a_mirror_but_not_mirrored_itself_has_no_mirror(tmp_path):
    # "...including a benchmark that shares a `sourceUrl` with a mirrored one
    # but was not itself mirrored."
    origin = Origin(tmp_path / "origins" / "shared.git")
    d0 = origin.commit(_tree("a\nb\n"), branch="main")
    d1 = origin.commit(_tree("a\nB\n"), parents=[d0], branch="submissions/d1")
    kinds = ["promoted"] * 60 + ["rejected"] * 120 + ["failed"] * 120
    snapshot = build_snapshot(
        tmp_path / "snapshot",
        [
            make_benchmark("bench-d", "dave/delta", source_url=origin.url),
            make_benchmark("bench-e", "erin/eps", source_url=origin.url),
        ],
        {
            "bench-d": [
                make_sub(f"d-{i:03d}", kind=kind, created_at=ts(i), commit=d1)
                for i, kind in enumerate(kinds)
            ],
            "bench-e": [
                make_sub(f"e-{i}", kind="rejected", created_at=ts(i), commit=d1)
                for i in range(3)
            ],
        },
    )
    tokenizer = build_tokenizer(tmp_path / "tokenizer.json")
    mirrors = tmp_path / "mirrors"
    assert_ok(run_census("mirror", "--snapshot", snapshot, "--mirrors", mirrors))
    (mirror,) = find_mirrors(mirrors)  # one directory, shared by both benchmarks
    assert has_commit(mirror, d1)
    assert _completed_ids(mirrors) == {"bench-d"}

    out, census, md_path = _rows_and_table(
        tmp_path, snapshot, mirrors, tokenizer, "dave/delta", "erin/eps"
    )
    items = {b["name"]: b for b in census["benchmarks"]}
    assert items["dave/delta"]["mirrored"] is True
    assert items["erin/eps"]["mirrored"] is False
    _assert_unmirrored_rows(read_jsonl(out / "rows" / "bench-e.jsonl"))
    assert all(r["in_mirror"] for r in read_jsonl(out / "rows" / "bench-d.jsonl"))
    assert _md_cells(md_path, "erin/eps")[8] == "not mirrored"


def test_a_directory_that_only_looks_like_a_bare_repo_is_not_a_mirror(tmp_path):
    # no completion file: HEAD and objects/ alone do not make a mirror
    from census import gitio

    origin = Origin(tmp_path / "origins" / "solo.git")
    s0 = origin.commit(_tree("a\nb\n"), branch="main")
    s1 = origin.commit(_tree("a\nB\n"), parents=[s0], branch="submissions/s1")
    snapshot = build_snapshot(
        tmp_path / "snapshot",
        [make_benchmark("bench-z", "zed/solo", source_url=origin.url)],
        {"bench-z": [make_sub("z-1", commit=s1, created_at=ts(1))]},
    )
    tokenizer = build_tokenizer(tmp_path / "tokenizer.json")
    mirrors = tmp_path / "mirrors"
    lookalike = mirrors / gitio.mirror_dir_name(origin.url)
    (lookalike / "objects").mkdir(parents=True)
    (lookalike / "HEAD").write_text("ref: refs/heads/main\n")
    assert not (lookalike / COMPLETE).exists()

    out, census, _ = _rows_and_table(tmp_path, snapshot, mirrors, tokenizer, "zed/solo")
    assert census["benchmarks"][0]["mirrored"] is False
    _assert_unmirrored_rows(read_jsonl(out / "rows" / "bench-z.jsonl"))
