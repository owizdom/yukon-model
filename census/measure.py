"""Pure functions over rows: counts, gate, split, sizes and luck."""

from __future__ import annotations

import statistics
from collections import Counter

CLASSES = ("promoted", "rejected", "failed")
_TIE_ORDER = ("failed", "promoted", "rejected")


def _graded(rows):
    return [row for row in rows if row["outcome"] in CLASSES]


def _usable(rows):
    return [row for row in rows if row["outcome"] in CLASSES and row["recoverable"]]


def _by_class(rows) -> dict[str, int]:
    counts = {name: 0 for name in CLASSES}
    for row in rows:
        counts[row["outcome"]] += 1
    return counts


def _order(rows):
    return sorted(rows, key=lambda row: (row["created_at"], row["id"]))


def _nearest_rank(sorted_values: list, percent: int):
    """The value at index ceil(percent / 100 * n) - 1, or None when empty."""
    n = len(sorted_values)
    if n == 0:
        return None
    return sorted_values[-(-percent * n // 100) - 1]


def _outcomes_key(outcomes) -> str:
    return "+".join(sorted(set(outcomes)))


def class_counts(rows) -> dict:
    result: dict = {
        name: {"total": 0, "with_commit": 0, "in_mirror": 0, "recoverable": 0}
        for name in CLASSES
    }
    other = 0
    for row in rows:
        if row["outcome"] not in CLASSES:
            other += 1
            continue
        cell = result[row["outcome"]]
        cell["total"] += 1
        cell["with_commit"] += row["commit"] is not None
        cell["in_mirror"] += bool(row["in_mirror"])
        cell["recoverable"] += bool(row["recoverable"])
    result["other"] = other
    result["all"] = len(rows)
    return result


def _smallest(by_class: dict[str, int]) -> tuple[str, int]:
    name = min(_TIE_ORDER, key=lambda cls: (by_class[cls], _TIE_ORDER.index(cls)))
    return name, by_class[name]


def gate(rows, min_rows: int = 300, min_class: int = 60) -> dict:
    usable = _usable(rows)
    by_class = _by_class(usable)
    name, smallest = _smallest(by_class)
    return {
        "usable": len(usable),
        "by_class": by_class,
        "smallest_class": name,
        "smallest": smallest,
        "passes": len(usable) >= min_rows and smallest >= min_class,
    }


def pre_gate(rows, min_rows: int = 300, min_class: int = 60) -> bool:
    with_commit = [row for row in _graded(rows) if row["commit"] is not None]
    _, smallest = _smallest(_by_class(with_commit))
    return len(with_commit) >= min_rows and smallest >= min_class


def split_preview(rows, test_percent: int = 20) -> dict:
    ordered = _order(_usable(rows))
    n_test = len(ordered) * test_percent // 100
    train = ordered[: len(ordered) - n_test]
    test = ordered[len(ordered) - n_test :]
    while train and test and test[0]["created_at"] == train[-1]["created_at"]:
        train.append(test.pop(0))
    return {
        "n_train": len(train),
        "n_test": len(test),
        "train_by_class": _by_class(train),
        "test_by_class": _by_class(test),
        "test_starts_at": test[0]["created_at"] if test else None,
    }


def size_stats(rows, budgets=(1024, 2048, 4096, 8192)) -> dict:
    usable = _usable(rows)
    tokens = sorted(
        (row["diff_tokens"] for row in usable if row["diff_tokens"] is not None)
    )
    over_cap = sum(row["diff_tokens"] is None for row in usable)
    ordered: list = tokens + [None] * over_cap
    return {
        "n": len(usable),
        "over_cap": over_cap,
        "p10": _nearest_rank(ordered, 10),
        "p50": _nearest_rank(ordered, 50),
        "p90": _nearest_rank(ordered, 90),
        "within": {
            budget: sum(1 for value in tokens if value <= budget) for budget in budgets
        },
    }


def luck_identical(rows) -> dict:
    usable = _usable(rows)
    groups: dict[tuple, list[str]] = {}
    for row in usable:
        groups.setdefault((row["base_tree"], row["cand_tree"]), []).append(row["outcome"])
    dup = [outcomes for outcomes in groups.values() if len(outcomes) >= 2]
    mixed = [outcomes for outcomes in dup if len(set(outcomes)) >= 2]
    by_outcomes = Counter(_outcomes_key(outcomes) for outcomes in mixed)
    return {
        "rows": len(usable),
        "dup_groups": len(dup),
        "dup_rows": sum(len(outcomes) for outcomes in dup),
        "mixed_groups": len(mixed),
        "mixed_rows": sum(len(outcomes) for outcomes in mixed),
        "mixed_by_outcomes": dict(sorted(by_outcomes.items())),
    }


def luck_noise(rows) -> dict:
    groups: dict[str, list[float]] = {}
    for row in _graded(rows):
        if row["score"] is not None and row["cand_tree"] is not None:
            groups.setdefault(row["cand_tree"], []).append(row["score"])
    spreads = []
    for scores in groups.values():
        if len(scores) < 2:
            continue
        median = statistics.median(scores)
        if median == 0:
            continue
        spreads.append((max(scores) - min(scores)) / abs(median))
    spreads.sort()
    p90 = _nearest_rank(spreads, 90)

    scored = [
        row
        for row in rows
        if row["outcome"] == "rejected"
        and row["score"] is not None
        and row["frontier_score"] is not None
        and row["frontier_score"] != 0
    ]
    within = None
    if p90 is not None:
        within = sum(
            1
            for row in scored
            if abs(row["score"] - row["frontier_score"]) / abs(row["frontier_score"]) <= p90
        )
    return {
        "groups": len(spreads),
        "groups_nonzero": sum(1 for spread in spreads if spread > 0),
        "spread_p50": _nearest_rank(spreads, 50),
        "spread_p90": p90,
        "rejected_scored": len(scored),
        "rejected_within_p90": within,
    }


def luck_near(rows, max_lines: int = 20) -> dict:
    by_id = {row["id"]: row for row in rows}
    pairs = []
    for row in _usable(rows):
        if row["prev_id"] is None or row["prev_id"] not in by_id:
            continue
        pairs.append((by_id[row["prev_id"]], row))
    near = [
        (earlier, later)
        for earlier, later in pairs
        if later["prev_changed_lines"] is not None
        and later["prev_changed_lines"] <= max_lines
    ]
    mixed = [pair for pair in near if pair[0]["outcome"] != pair[1]["outcome"]]
    by_outcomes = Counter(_outcomes_key(p["outcome"] for p in pair) for pair in mixed)
    return {
        "pairs": len(pairs),
        "near_pairs": len(near),
        "near_mixed": len(mixed),
        "near_mixed_by_outcomes": dict(sorted(by_outcomes.items())),
    }


def _ranked(counter: Counter, top: int) -> list[list]:
    ordered = sorted(counter.items(), key=lambda item: (-item[1], item[0]))
    return [[value, count] for value, count in ordered[:top]]


def line_tally(rows, key: str, top: int = 5) -> dict:
    counter = Counter(row[key] for row in rows if row[key] is not None)
    return {
        "present": sum(counter.values()),
        "distinct": len(counter),
        "top": _ranked(counter, top),
    }


def reason_tally(rows, outcome: str, top: int = 5) -> list[list]:
    counter = Counter(
        "none" if row["reason"] is None else row["reason"]
        for row in rows
        if row["outcome"] == outcome
    )
    return _ranked(counter, top)


def census(entries) -> dict:
    items = []
    for entry in entries:
        benchmark = entry["benchmark"]
        rows = entry["rows"]
        created = [row["created_at"] for row in rows]
        items.append(
            {
                "name": benchmark["name"],
                "id": benchmark["id"],
                "status": benchmark.get("status"),
                "source_url": benchmark.get("sourceUrl"),
                "mirrored": bool(entry["mirrored"]),
                "first_at": min(created) if created else None,
                "last_at": max(created) if created else None,
                "solvers": len({row["solver"] for row in rows if row["solver"] is not None}),
                "counts": class_counts(rows),
                "gate": gate(rows),
                "split": split_preview(rows),
                "sizes": size_stats(rows),
                "luck_identical": luck_identical(rows),
                "luck_noise": luck_noise(rows),
                "luck_near": luck_near(rows),
                "model": line_tally(rows, "model"),
                "harness": line_tally(rows, "harness"),
                "reasons": {
                    "rejected": reason_tally(rows, "rejected"),
                    "failed": reason_tally(rows, "failed"),
                },
            }
        )
    items.sort(key=lambda item: item["name"])
    return {"benchmarks": items}
