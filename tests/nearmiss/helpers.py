"""Builders shared by the nearmiss tests. Nothing here imports `nearmiss`."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tests.census.helpers import make_row

FRONTIER = 100.0
SHORT = "Score improved but fell short of the required margin"
SAME = "Score did not improve on the frontier"


def near_row(**overrides) -> dict:
    """A rejected row at 0.5 percent from a frontier of 100: kept by default."""
    row = make_row(
        outcome="rejected",
        score=100.5,
        frontier_score=FRONTIER,
        reason=SAME,
    )
    row.update(overrides)
    return row


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def diff_of(row_id: str) -> bytes:
    return f"diff --git a/{row_id} b/{row_id}\n+change {row_id}\n".encode()


def fake_diff_for(table=None):
    """A diff_for(parent, commit): bytes from `table` keyed by commit, else derived."""

    def diff_for(parent, commit):
        if table is not None and commit in table:
            value = table[commit]
            if isinstance(value, Exception):
                raise value
            return value
        return f"diff {parent}..{commit}\n".encode()

    return diff_for


def read_lines(path: Path) -> list[str]:
    text = Path(path).read_bytes().decode("utf-8")
    assert text == "" or text.endswith("\n"), "file must end with a newline"
    return text.splitlines()


def read_records(path: Path) -> list[dict]:
    return [json.loads(line) for line in read_lines(path)]


def write_rows(path: Path, rows) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def tree_bytes(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(Path(root).rglob("*"))
        if p.is_file()
    }
