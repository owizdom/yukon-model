"""Ruling 10: `table --entries FILE` and `table.block`."""

from __future__ import annotations

import json

import pytest

from tests.nearmiss.helpers import SAME, SHORT, near_row, write_rows

BENCHES = [
    {"id": "id-a", "name": "owner/alpha", "source_url": "https://github.com/owner/alpha", "status": "open"},
    {"id": "id-b", "name": "owner/beta", "source_url": "https://github.com/owner/beta", "status": "open"},
    {"id": "id-c", "name": "owner/gamma", "source_url": "https://github.com/owner/gamma", "status": "open"},
]


@pytest.fixture
def cli():
    from nearmiss import cli as module

    return module


@pytest.fixture
def world(tmp_path):
    census = tmp_path / "census.json"
    census.write_text(json.dumps({"benchmarks": BENCHES}), encoding="utf-8")
    rows = tmp_path / "rows"
    # alpha: 1 near. beta: 3 near. gamma: 3 near (ties with beta, so name decides).
    write_rows(rows / "id-a.jsonl", [near_row(id="a1"), near_row(id="a2", score=300.0)])
    write_rows(
        rows / "id-b.jsonl",
        [near_row(id=f"b{i}", reason=SHORT) for i in range(3)] + [near_row(id="b9", score=300.0)],
    )
    write_rows(rows / "id-c.jsonl", [near_row(id=f"c{i}", reason=SAME) for i in range(3)])
    readme = tmp_path / "README.md"
    readme.write_text("# P\n\n<!-- nearmiss:begin -->\nstale\n<!-- nearmiss:end -->\n\nend\n", encoding="utf-8")
    return {"census": census, "rows": rows, "readme": readme, "entries": tmp_path / "TABLE.json", "tmp": tmp_path}


def argv(w, *extra):
    return [
        "table", "--rows", str(w["rows"]), "--census", str(w["census"]),
        "--bench", "owner/alpha", "owner/beta", "owner/gamma",
        "--readme", str(w["readme"]), "--entries", str(w["entries"]), *extra,
    ]


def expected_entries(world):
    from nearmiss import table

    out = []
    for b in BENCHES:
        rows = [json.loads(ln) for ln in (world["rows"] / f"{b['id']}.jsonl").read_text().splitlines()]
        out.append(table.entry(b["name"], rows))
    return sorted(out, key=lambda e: (-e["near"], e["name"]))


def test_entries_file_is_indented_sorted_json_with_trailing_newline(cli, world):
    assert cli.main(argv(world)) == 0
    text = world["entries"].read_text(encoding="utf-8")
    entries = expected_entries(world)
    assert text == json.dumps(entries, indent=2, sort_keys=True) + "\n"
    assert text.endswith("}\n]\n")


def test_entries_are_in_render_order_near_descending_then_name(cli, world):
    assert cli.main(argv(world)) == 0
    names = [e["name"] for e in json.loads(world["entries"].read_text(encoding="utf-8"))]
    assert names == ["owner/beta", "owner/gamma", "owner/alpha"]


def test_entries_with_check_does_not_write_the_entries_file(cli, world):
    assert cli.main(argv(world, "--check")) == 1
    assert not world["entries"].exists()


def test_entries_with_check_leaves_an_existing_entries_file_alone(cli, world):
    world["entries"].write_text("old\n", encoding="utf-8")
    cli.main(argv(world, "--check"))
    assert world["entries"].read_text(encoding="utf-8") == "old\n"


def test_block_equals_render(cli, world):
    from nearmiss import table

    entries = expected_entries(world)
    assert table.block(entries) == table.render(entries)
    assert table.block([]) == table.render([])


def test_readme_from_the_same_run_is_current_for_the_entries_read_back(cli, world):
    from nearmiss import table

    assert cli.main(argv(world)) == 0
    entries = json.loads(world["entries"].read_text(encoding="utf-8"))
    readme = world["readme"].read_text(encoding="utf-8")
    assert table.current(readme, table.block(entries)) is True
    assert "owner/beta" in readme
