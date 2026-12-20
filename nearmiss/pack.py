"""Checksums for a published pack."""

from __future__ import annotations

import hashlib
from pathlib import Path


def sums(root) -> str:
    base = Path(root)
    lines = []
    for path in base.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        rel = path.relative_to(base).as_posix()
        if rel == "SHA256SUMS":
            continue
        lines.append((rel, hashlib.sha256(path.read_bytes()).hexdigest()))
    lines.sort()
    return "".join(f"{digest}  {rel}\n" for rel, digest in lines)
