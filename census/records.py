"""Pure functions over one API record or one list of API records."""

from __future__ import annotations

import bisect
import re

CLASSES = ("promoted", "rejected", "failed")

_URL = re.compile(r"https?://\S+")
_UUID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_NUMBER = re.compile(r"\d+(?:[,.]\d+)*")
_LINE_BREAK = re.compile(r"\r?\n")


def outcome(sub: dict) -> str:
    status = sub.get("status")
    if status == "accepted" and sub.get("promotionStatus") == "promoted":
        return "promoted"
    if status == "rejected":
        return "rejected"
    if status == "failed":
        return "failed"
    return "other"


def candidate_commit(sub: dict) -> tuple[str | None, str]:
    commit = sub.get("submissionCommitSha")
    if isinstance(commit, str) and commit:
        return commit, "submission"
    ref = sub.get("promotedSourceRef")
    if isinstance(ref, str) and ref:
        return ref, "promoted"
    return None, "none"


def _labelled_line(note: str | None, label: str) -> str | None:
    if note is None:
        return None
    prefix = label + ":"
    for line in _LINE_BREAK.split(note):
        if line.startswith(prefix):
            value = line[len(prefix):].strip(" \t")
            return value or None
    return None


def model_line(note: str | None) -> str | None:
    return _labelled_line(note, "Model")


def harness_line(note: str | None) -> str | None:
    return _labelled_line(note, "Harness")


def normalize_reason(reason: str | None) -> str | None:
    if reason is None:
        return None
    text = _URL.sub("<url>", reason)
    text = _UUID.sub("<id>", text)
    text = _NUMBER.sub("N", text)
    return text[:80]


def frontier_scores(subs: list[dict]) -> dict[str, float | None]:
    """For each submission, the score of the latest promotion finished strictly before it."""
    promotions = sorted(
        (sub["promotionFinishedAt"], sub["id"], sub["officialScore"])
        for sub in subs
        if outcome(sub) == "promoted"
        and sub.get("promotionFinishedAt") is not None
        and sub.get("officialScore") is not None
    )
    finished = [finish for finish, _, _ in promotions]
    result: dict[str, float | None] = {}
    for sub in subs:
        created = sub.get("createdAt")
        if created is None:
            result[sub["id"]] = None
            continue
        index = bisect.bisect_left(finished, created)
        result[sub["id"]] = promotions[index - 1][2] if index else None
    return result


def repo_paths(benchmark: dict) -> list[str]:
    root = benchmark.get("rootDir")
    paths = sorted(benchmark.get("editablePaths") or [])
    if isinstance(root, str) and root:
        return [f"{root}/{path}" for path in paths]
    return paths
