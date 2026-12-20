"""T1 nearmiss/cli.py and __main__: extract and table.

Git is replaced through the one seam the contract allows, nearmiss.cli.diff_for_benchmark.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from tests.census.helpers import REPO_ROOT, subprocess_env
from tests.nearmiss.helpers import (
    SAME,
    SHORT,
    near_row,
    read_records,
    sha,
    tree_bytes,
    write_rows,
)

BENCHES = [
    {"id": "id-flock", "name": "owner/flock", "source_url": "https://github.com/owner/flock", "status": "open"},
    {"id": "id-multi", "name": "owner/flock multi!", "source_url": "https://github.com/owner/multi", "status": "open"},
]


@pytest.fixture
def cli():
    from nearmiss import cli as module

    return module


def diff_bytes(commit):
    return f"diff for {commit}\n".encode()


@pytest.fixture
def world(tmp_path, monkeypatch, cli):
    """A census file, a rows dir, an empty mirrors dir, and a patched git seam."""
    census = tmp_path / "census.json"
    census.write_text(json.dumps({"benchmarks": BENCHES}), encoding="utf-8")
    rows_dir = tmp_path / "rows"
    write_rows(
        rows_dir / "id-flock.jsonl",
        [
            near_row(id="f1", commit="cf1", created_at="2026-01-01T00:00:02.000Z", reason=SHORT),
            near_row(id="f2", commit="cf2", created_at="2026-01-01T00:00:01.000Z", reason=SAME),
            near_row(id="f3", commit="cf3", score=300.0),
            near_row(id="f4", commit=None),
        ],
    )
    write_rows(
        rows_dir / "id-multi.jsonl",
        [near_row(id="m1", commit="cm1", reason=SAME)],
    )
    mirrors = tmp_path / "mirrors"
    mirrors.mkdir()
    calls = []

    def fake_seam(mirrors_dir, benchmark):
        calls.append((str(mirrors_dir), benchmark))

        def diff_for(parent, commit):
            return diff_bytes(commit)

        return diff_for

    monkeypatch.setattr(cli, "diff_for_benchmark", fake_seam)
    return {
        "census": census,
        "rows": rows_dir,
        "mirrors": mirrors,
        "out": tmp_path / "out",
        "calls": calls,
        "tmp": tmp_path,
    }


def extract_argv(w, *names, extra=()):
    return [
        "extract",
        "--rows", str(w["rows"]),
        "--census", str(w["census"]),
        "--mirrors", str(w["mirrors"]),
        "--bench", *names,
        "--out", str(w["out"]),
        *extra,
    ]


# ---- extract ---------------------------------------------------------------


def test_extract_writes_records_and_diffs(cli, world):
    assert cli.main(extract_argv(world, "owner/flock")) == 0
    recs = read_records(world["out"] / "owner-flock.jsonl")
    assert [r["id"] for r in recs] == ["f2", "f1"]
    assert recs[0]["diff_sha256"] == sha(diff_bytes("cf2"))
    assert (world["out"] / "diffs" / "owner-flock" / "f1.diff").read_bytes() == diff_bytes("cf1")


def test_extract_drops_unfetchable_rows_into_the_dropped_file(cli, world):
    cli.main(extract_argv(world, "owner/flock"))
    assert read_records(world["out"] / "owner-flock.dropped.jsonl") == [{"id": "f4", "why": "no_commit"}]


def test_extract_name_replaces_characters_outside_the_safe_set_with_dash(cli, world):
    assert cli.main(extract_argv(world, "owner/flock multi!")) == 0
    # '/', ' ' and '!' each become one '-': nothing collapsed
    assert (world["out"] / "owner-flock-multi-.jsonl").is_file()
    assert (world["out"] / "diffs" / "owner-flock-multi-" / "m1.diff").is_file()


def test_extract_keeps_dots_underscores_dashes_in_names(cli, world):
    census = json.loads(world["census"].read_text())
    census["benchmarks"].append(
        {"id": "id-odd", "name": "A.b_c-d", "source_url": "https://github.com/o/odd", "status": "open"}
    )
    world["census"].write_text(json.dumps(census))
    write_rows(world["rows"] / "id-odd.jsonl", [near_row(id="o1", commit="co1")])
    assert cli.main(extract_argv(world, "A.b_c-d")) == 0
    assert (world["out"] / "A.b_c-d.jsonl").is_file()


def test_extract_several_benchmarks_writes_one_jsonl_each(cli, world):
    assert cli.main(extract_argv(world, "owner/flock", "owner/flock multi!")) == 0
    assert (world["out"] / "owner-flock.jsonl").is_file()
    assert (world["out"] / "owner-flock-multi-.jsonl").is_file()


def test_extract_manifest_is_the_list_of_run_results_indented_sorted(cli, world):
    cli.main(extract_argv(world, "owner/flock", "owner/flock multi!"))
    raw = (world["out"] / "MANIFEST.json").read_text(encoding="utf-8")
    manifest = json.loads(raw)
    assert isinstance(manifest, list) and len(manifest) == 2
    assert raw == json.dumps(manifest, indent=2, sort_keys=True) or raw == json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    by_name = {m["name"]: m for m in manifest}
    flock = by_name["owner-flock"]
    assert flock["near"] == 3
    assert flock["kept"] == 2
    assert flock["dropped"] == {"no_commit": 1}
    assert flock["improved_but_short"] == 1
    assert flock["did_not_improve"] == 1
    assert flock["other"] == 0
    assert by_name["owner-flock-multi-"]["kept"] == 1


def test_extract_manifest_follows_the_order_of_bench_arguments(cli, world):
    cli.main(extract_argv(world, "owner/flock multi!", "owner/flock"))
    names = [m["name"] for m in json.loads((world["out"] / "MANIFEST.json").read_text())]
    assert names == ["owner-flock-multi-", "owner-flock"]


def test_extract_unknown_benchmark_returns_2_and_writes_nothing(cli, world, capsys):
    assert cli.main(extract_argv(world, "owner/flock", "no/such")) == 2
    assert "no/such" in capsys.readouterr().err
    assert not world["out"].exists()


def test_extract_unknown_benchmark_alone_returns_2_and_writes_nothing(cli, world, capsys):
    assert cli.main(extract_argv(world, "no/such")) == 2
    assert capsys.readouterr().err != ""
    assert not world["out"].exists()


def test_extract_unknown_benchmark_never_touches_git(cli, world):
    cli.main(extract_argv(world, "owner/flock", "no/such"))
    assert world["calls"] == []


def test_extract_uses_the_seam_with_mirrors_dir_and_the_benchmark(cli, world):
    cli.main(extract_argv(world, "owner/flock"))
    assert len(world["calls"]) == 1
    mirrors_dir, benchmark = world["calls"][0]
    assert mirrors_dir == str(world["mirrors"])
    assert benchmark["id"] == "id-flock"
    assert benchmark["name"] == "owner/flock"


def test_extract_tolerance_option(cli, world):
    write_rows(world["rows"] / "id-multi.jsonl", [near_row(id="m1", commit="cm1", score=103.0)])
    cli.main(extract_argv(world, "owner/flock multi!"))
    assert read_records(world["out"] / "owner-flock-multi-.jsonl") == []
    cli.main(extract_argv(world, "owner/flock multi!", extra=["--tolerance", "0.05"]))
    assert [r["id"] for r in read_records(world["out"] / "owner-flock-multi-.jsonl")] == ["m1"]


def test_extract_rerun_is_byte_identical(cli, world):
    cli.main(extract_argv(world, "owner/flock", "owner/flock multi!"))
    first = tree_bytes(world["out"])
    cli.main(extract_argv(world, "owner/flock", "owner/flock multi!"))
    assert tree_bytes(world["out"]) == first


def test_extract_output_names_nobody(cli, world):
    rows = [near_row(id="s1", commit="cs1", solver="named-solver", model="named-model", harness="named-harness")]
    write_rows(world["rows"] / "id-multi.jsonl", rows)
    cli.main(extract_argv(world, "owner/flock multi!"))
    blob = b"".join(tree_bytes(world["out"]).values())
    for word in (b"named-solver", b"named-model", b"named-harness"):
        assert word not in blob


# ---- table -----------------------------------------------------------------


def readme_text(begin="<!-- nearmiss:begin -->", end="<!-- nearmiss:end -->"):
    return f"# Project\n\nintro\n\n{begin}\nstale\n{end}\n\noutro\n"


def table_argv(w, readme, *names, extra=()):
    return [
        "table",
        "--rows", str(w["rows"]),
        "--census", str(w["census"]),
        "--bench", *names,
        "--readme", str(readme),
        *extra,
    ]


def expected_readme(world, names_rows):
    from nearmiss import table

    entries = [table.entry(name, rows) for name, rows in names_rows]
    return table.splice(readme_text(), table.render(entries))


def load(world, bench_id):
    return [json.loads(ln) for ln in (world["rows"] / f"{bench_id}.jsonl").read_text().splitlines()]


def test_table_rewrites_the_readme_in_place(cli, world):
    readme = world["tmp"] / "README.md"
    readme.write_text(readme_text(), encoding="utf-8")
    assert cli.main(table_argv(world, readme, "owner/flock")) == 0
    want = expected_readme(world, [("owner/flock", load(world, "id-flock"))])
    assert readme.read_text(encoding="utf-8") == want
    assert "owner/flock" in want and "stale" not in want


def test_table_with_two_benchmarks(cli, world):
    readme = world["tmp"] / "README.md"
    readme.write_text(readme_text(), encoding="utf-8")
    assert cli.main(table_argv(world, readme, "owner/flock", "owner/flock multi!")) == 0
    want = expected_readme(
        world,
        [("owner/flock", load(world, "id-flock")), ("owner/flock multi!", load(world, "id-multi"))],
    )
    assert readme.read_text(encoding="utf-8") == want


def test_table_second_run_changes_nothing(cli, world):
    readme = world["tmp"] / "README.md"
    readme.write_text(readme_text(), encoding="utf-8")
    cli.main(table_argv(world, readme, "owner/flock"))
    first = readme.read_bytes()
    assert cli.main(table_argv(world, readme, "owner/flock")) == 0
    assert readme.read_bytes() == first


def test_table_check_returns_1_and_writes_nothing_when_stale(cli, world):
    readme = world["tmp"] / "README.md"
    readme.write_text(readme_text(), encoding="utf-8")
    before = readme.read_bytes()
    assert cli.main(table_argv(world, readme, "owner/flock", extra=["--check"])) == 1
    assert readme.read_bytes() == before


def test_table_check_returns_0_when_current(cli, world):
    readme = world["tmp"] / "README.md"
    readme.write_text(readme_text(), encoding="utf-8")
    cli.main(table_argv(world, readme, "owner/flock"))
    before = readme.read_bytes()
    assert cli.main(table_argv(world, readme, "owner/flock", extra=["--check"])) == 0
    assert readme.read_bytes() == before


def test_table_check_detects_a_hand_edited_table(cli, world):
    readme = world["tmp"] / "README.md"
    readme.write_text(readme_text(), encoding="utf-8")
    cli.main(table_argv(world, readme, "owner/flock"))
    readme.write_text(readme.read_text(encoding="utf-8").replace("owner/flock", "owner/flock!", 1), encoding="utf-8")
    assert cli.main(table_argv(world, readme, "owner/flock", extra=["--check"])) == 1


def test_table_missing_markers_returns_2_and_writes_nothing(cli, world):
    readme = world["tmp"] / "README.md"
    readme.write_text("# no markers here\n", encoding="utf-8")
    assert cli.main(table_argv(world, readme, "owner/flock")) == 2
    assert readme.read_text(encoding="utf-8") == "# no markers here\n"


def test_table_missing_markers_with_check_returns_2(cli, world):
    readme = world["tmp"] / "README.md"
    readme.write_text("# no markers here\n", encoding="utf-8")
    assert cli.main(table_argv(world, readme, "owner/flock", extra=["--check"])) == 2


def test_table_unknown_benchmark_returns_2_and_writes_nothing(cli, world, capsys):
    readme = world["tmp"] / "README.md"
    readme.write_text(readme_text(), encoding="utf-8")
    before = readme.read_bytes()
    assert cli.main(table_argv(world, readme, "no/such")) == 2
    assert "no/such" in capsys.readouterr().err
    assert readme.read_bytes() == before


def test_table_never_calls_git(cli, world):
    readme = world["tmp"] / "README.md"
    readme.write_text(readme_text(), encoding="utf-8")
    cli.main(table_argv(world, readme, "owner/flock"))
    assert world["calls"] == []


# ---- python -m nearmiss ----------------------------------------------------


def test_python_dash_m_nearmiss_runs_the_cli(world):
    readme = world["tmp"] / "README.md"
    readme.write_text("# no markers\n", encoding="utf-8")
    proc = subprocess.run(
        [
            sys.executable, "-m", "nearmiss", "table",
            "--rows", str(world["rows"]),
            "--census", str(world["census"]),
            "--bench", "owner/flock",
            "--readme", str(readme),
        ],
        cwd=REPO_ROOT,
        env=subprocess_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 2, proc.stderr
    assert "Traceback" not in proc.stderr


def test_python_dash_m_nearmiss_extract_unknown_benchmark_exits_2(world):
    proc = subprocess.run(
        [
            sys.executable, "-m", "nearmiss", "extract",
            "--rows", str(world["rows"]),
            "--census", str(world["census"]),
            "--mirrors", str(world["mirrors"]),
            "--bench", "no/such",
            "--out", str(world["out"]),
        ],
        cwd=REPO_ROOT,
        env=subprocess_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 2
    assert "no/such" in proc.stderr
    assert not world["out"].exists()
