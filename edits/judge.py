"""Apply one proposed edit, build, check, and classify the outcome."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

_ENCODING = {"encoding": "utf-8", "errors": "surrogateescape"}


def locate(file_text: str, before: str) -> int | None:
    """Offset of `before` when it occurs exactly once as a run of whole lines."""
    if before == "":
        return None
    found: list[int] = []
    start = file_text.find(before)
    while start != -1:
        end = start + len(before)
        starts_line = start == 0 or file_text[start - 1] == "\n"
        ends_line = end == len(file_text) or file_text[end] == "\n"
        if starts_line and ends_line:
            found.append(start)
            if len(found) > 1:
                return None
        start = file_text.find(before, start + 1)
    return found[0] if found else None


def clean(answer: str) -> str:
    """Drop one leading fence line and one trailing fence line; strip trailing whitespace."""
    text = answer
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
    lines = text.rstrip().split("\n")
    if lines[-1] == "```":
        lines.pop()
    return "\n".join(lines).rstrip()


def _normal(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.split("\n")).rstrip()


def judge(
    site: dict,
    answer: str | None,
    workdir: str | Path,
    build: Callable[[Path], tuple[bool, float]],
    check: Callable[[Path], tuple[bool, float | None, float]],
) -> dict:
    workdir = Path(workdir)
    result = {
        "site": site["site"],
        "verdict": None,
        "build_seconds": None,
        "check_seconds": None,
        "score": None,
        "matches_real": False,
    }
    if answer is None:
        result["verdict"] = "request_failed"
        return result
    cleaned = clean(answer)
    result["matches_real"] = _normal(cleaned) == _normal(site["real_after"])
    if _normal(cleaned) == _normal(site["before"]):
        result["verdict"] = "unchanged"
        return result
    target = workdir / site["path"]
    try:
        original = target.read_bytes()
    except OSError:
        result["verdict"] = "no_site"
        return result
    text = original.decode(**_ENCODING)
    offset = locate(text, site["before"])
    if offset is None:
        result["verdict"] = "no_site"
        return result
    edited = text[:offset] + cleaned + text[offset + len(site["before"]):]
    try:
        target.write_bytes(edited.encode(**_ENCODING))
        ok, seconds = build(workdir)
        result["build_seconds"] = seconds
        if not ok:
            result["verdict"] = "build_failed"
            return result
        ok, score, seconds = check(workdir)
        result["check_seconds"] = seconds
        if not ok:
            result["verdict"] = "check_failed"
            return result
        result["verdict"] = "valid"
        result["score"] = score
        return result
    finally:
        target.write_bytes(original)
