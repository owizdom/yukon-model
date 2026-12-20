"""Ruling 11: the committed README and data/nearmiss/TABLE.json agree (spec A3, A10)."""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
README = REPO_ROOT / "README.md"
TABLE = REPO_ROOT / "data" / "nearmiss" / "TABLE.json"


def test_readme_table_is_current_for_table_json():
    from nearmiss import table

    assert TABLE.is_file(), f"{TABLE} is missing: run `nearmiss table --entries` and commit it"
    entries = json.loads(TABLE.read_text(encoding="utf-8"))
    readme = README.read_text(encoding="utf-8")
    assert table.BEGIN in readme and table.END in readme, "README.md has no nearmiss markers"
    assert table.current(readme, table.block(entries)), (
        "README.md between the nearmiss markers differs from block(TABLE.json)"
    )


def kill_criteria_section() -> str | None:
    lines = README.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.strip() == "## Kill criteria":
            body = []
            for nxt in lines[i + 1:]:
                if re.match(r"^#{1,6}\s", nxt):
                    break
                body.append(nxt)
            return "\n".join(body)
    return None


def test_readme_has_a_kill_criteria_heading():
    assert kill_criteria_section() is not None, "README.md has no '## Kill criteria' heading"


def test_kill_criteria_section_names_the_two_dates():
    section = kill_criteria_section()
    assert section is not None, "README.md has no '## Kill criteria' heading"
    assert "2027-01-31" in section, "Kill criteria section lacks 2027-01-31"
    assert "2027-03-31" in section, "Kill criteria section lacks 2027-03-31"
