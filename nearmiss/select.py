"""Which rejected rows are near the frontier, and which of those can be extracted."""

from __future__ import annotations

TOLERANCE = 0.01


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def gap(score, frontier_score):
    """Relative distance from the frontier, or None when it is undefined."""
    if not _number(score) or not _number(frontier_score) or frontier_score == 0:
        return None
    return abs(score - frontier_score) / abs(frontier_score)


def is_near(score, frontier_score, tolerance=TOLERANCE) -> bool:
    distance = gap(score, frontier_score)
    return distance is not None and distance <= tolerance


def classify(reason) -> str:
    text = reason.lower() if isinstance(reason, str) else ""
    if "fell short of the required" in text:
        return "improved_but_short"
    if "did not improve" in text:
        return "did_not_improve"
    return "other"


def _why(row: dict) -> str | None:
    if not row.get("commit") or not row.get("parent"):
        return "no_commit"
    if row.get("in_mirror") is not True:
        return "not_in_mirror"
    if row.get("recoverable") is not True:
        return "not_recoverable"
    return None


def select(rows, tolerance=TOLERANCE) -> dict:
    near = [
        row
        for row in rows
        if row.get("outcome") == "rejected"
        and is_near(row.get("score"), row.get("frontier_score"), tolerance)
    ]
    kept = []
    dropped = []
    for row in near:
        why = _why(row)
        if why is None:
            kept.append(row)
        else:
            dropped.append({"id": row.get("id"), "why": why})
    return {"near": near, "kept": kept, "dropped": dropped}
