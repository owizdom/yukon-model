"""The census as a Markdown table."""

from __future__ import annotations

_HEADER = (
    "benchmark",
    "status",
    "all",
    "promoted",
    "rejected",
    "failed",
    "usable",
    "smallest class",
    "gate",
    "test rows (promoted/rejected/failed)",
    "median tokens",
    "share within 2,048 tokens",
    "mixed identical groups / dup groups",
    "near mixed / near pairs",
)
NA = "n/a"
NOT_MIRRORED = "not mirrored"


def _cell(value) -> str:
    return NA if value is None else str(value).replace("|", "\\|")


def _pair(left, right) -> str:
    if left is None or right is None:
        return NA
    return f"{left}/{right}"


def _within(sizes: dict, budget: int):
    within = sizes["within"]
    if budget in within:
        return within[budget]
    return within.get(str(budget))


def _share(sizes: dict) -> str:
    n = sizes["n"]
    count = _within(sizes, 2048)
    if not n or count is None:
        return NA
    return f"{100 * count / n:.0f}%"


def _line(item: dict) -> list[str]:
    counts = item["counts"]
    gate = item["gate"]
    split = item["split"]["test_by_class"]
    luck = item["luck_identical"]
    near = item["luck_near"]
    if not item.get("mirrored", True):
        return [
            _cell(item["name"]),
            _cell(item["status"]),
            _cell(counts["all"]),
            _cell(counts["promoted"]["total"]),
            _cell(counts["rejected"]["total"]),
            _cell(counts["failed"]["total"]),
            NA,
            NA,
            NOT_MIRRORED,
            NA,
            NA,
            NA,
            NA,
            NA,
        ]
    return [
        _cell(item["name"]),
        _cell(item["status"]),
        _cell(counts["all"]),
        _cell(counts["promoted"]["total"]),
        _cell(counts["rejected"]["total"]),
        _cell(counts["failed"]["total"]),
        _cell(gate["usable"]),
        f"{gate['smallest_class']} {gate['smallest']}",
        "pass" if gate["passes"] else "fail",
        f"{split['promoted']}/{split['rejected']}/{split['failed']}",
        _cell(item["sizes"]["p50"]),
        _share(item["sizes"]),
        _pair(luck["mixed_groups"], luck["dup_groups"]),
        _pair(near["near_mixed"], near["near_pairs"]),
    ]


def table(census: dict, min_all: int = 300, always=()) -> str:
    named = set(always)
    shown = [
        item
        for item in census["benchmarks"]
        if item["counts"]["all"] >= min_all or item["name"] in named
    ]
    shown.sort(key=lambda item: (-item["gate"]["usable"], item["name"]))
    lines = [
        "| " + " | ".join(_HEADER) + " |",
        "| " + " | ".join("---" for _ in _HEADER) + " |",
    ]
    for item in shown:
        lines.append("| " + " | ".join(_line(item)) + " |")
    return "\n".join(lines) + "\n"
