"""Hunks of a unified diff as before and after pieces."""

from __future__ import annotations

import re

from census import gitio

_HUNK_HEADER = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def parse(diff_text: str) -> list[dict]:
    """One dict per hunk: path, before (context and removed), after (context and added)."""
    lines = diff_text.split("\n")
    result: list[dict] = []
    path: str | None = None
    skip_file = False
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("diff --git "):
            path = None
            skip_file = False
            i += 1
        elif line.startswith("+++ "):
            target = line[4:]
            if target == "/dev/null":
                skip_file = True
                path = None
            else:
                path = target[2:] if target.startswith("b/") else target
            i += 1
        else:
            match = _HUNK_HEADER.match(line)
            if match is None:
                i += 1
                continue
            old_left = int(match.group(1)) if match.group(1) is not None else 1
            new_left = int(match.group(2)) if match.group(2) is not None else 1
            before: list[str] = []
            after: list[str] = []
            i += 1
            while i < len(lines) and (old_left > 0 or new_left > 0 or lines[i].startswith("\\")):
                body = lines[i]
                i += 1
                if body.startswith("\\"):
                    continue
                marker, text = body[:1], body[1:]
                if marker == "-":
                    before.append(text)
                    old_left -= 1
                elif marker == "+":
                    after.append(text)
                    new_left -= 1
                else:
                    before.append(text)
                    after.append(text)
                    old_left -= 1
                    new_left -= 1
            if path is not None and not skip_file:
                result.append(
                    {"path": path, "before": "\n".join(before), "after": "\n".join(after)}
                )
    return result


def for_commit(mirror, parent: str, commit: str, paths: list[str]) -> list[dict]:
    """The hunks of `git diff -U2 parent commit` under the paths, on a bare mirror."""
    if not paths:
        return []
    out = gitio._run(
        mirror,
        [
            "--literal-pathspecs", "diff", "--no-color", "--no-ext-diff", "--no-textconv",
            "--no-renames", "--abbrev=7", "-U2", parent, commit, "--", *paths,
        ],
    )
    return parse(out.decode("utf-8", "replace"))
