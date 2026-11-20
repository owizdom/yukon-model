"""Training rows and test sites, split by time."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

SYSTEM = (
    "Rewrite this code from the flock prover so it runs faster. "
    "Reply with the new code only."
)

DROP_KEYS = ("unchanged", "empty_after", "too_long", "duplicate", "seen_in_training")


def _split(promoted: list[dict], test_percent: int) -> tuple[list[dict], list[dict]]:
    ordered = sorted(promoted, key=lambda p: (p["created_at"], p["id"]))
    n_test = len(ordered) * test_percent // 100
    cut = len(ordered) - n_test
    while 0 < cut < len(ordered) and ordered[cut]["created_at"] == ordered[cut - 1]["created_at"]:
        cut += 1
    return ordered[:cut], ordered[cut:]


def build(
    promoted: list[dict],
    hunks_for: Callable[[str, str], list[dict]],
    count: Callable[[str, str, str], int],
    window: int = 250,
    test_percent: int = 20,
) -> dict:
    train_commits, test_commits = _split(promoted, test_percent)
    dropped = {key: 0 for key in DROP_KEYS}
    train_pairs: set[tuple[str, str]] = set()

    def rows_of(commits: list[dict], is_test: bool) -> list[dict]:
        kept: list[dict] = []
        seen: set[tuple[str, str]] = set()
        for item in commits:
            for index, hunk in enumerate(hunks_for(item["parent"], item["commit"])):
                user = "@ " + hunk["path"] + "\n" + hunk["before"]
                assistant = hunk["after"]
                if hunk["before"] == assistant:
                    dropped["unchanged"] += 1
                    continue
                if assistant.strip() == "":
                    dropped["empty_after"] += 1
                    continue
                tokens = count(SYSTEM, user, assistant)
                if tokens > window:
                    dropped["too_long"] += 1
                    continue
                pair = (user, assistant)
                if pair in seen:
                    dropped["duplicate"] += 1
                    continue
                if is_test and pair in train_pairs:
                    dropped["seen_in_training"] += 1
                    continue
                seen.add(pair)
                kept.append(
                    {
                        "submission": item["id"],
                        "commit": item["commit"],
                        "path": hunk["path"],
                        "user": user,
                        "assistant": assistant,
                        "tokens": tokens,
                        "index": index,
                    }
                )
        return kept

    train = rows_of(train_commits, False)
    train_pairs.update((row["user"], row["assistant"]) for row in train)
    test = rows_of(test_commits, True)
    return {
        "train": train,
        "test": test,
        "base_commit": train_commits[-1]["commit"] if train_commits else None,
        "dropped": dropped,
    }


def select(train_rows: list[dict], budget_tokens: int, epochs: int) -> list[dict]:
    """The latest run of rows whose tokens times epochs fits the budget."""
    total = 0
    start = len(train_rows)
    for position in range(len(train_rows) - 1, -1, -1):
        total += train_rows[position]["tokens"] * epochs
        if total > budget_tokens:
            break
        start = position
    return train_rows[start:]


def _dumps(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _write_lines(path: str | Path, objects: list[dict]) -> None:
    text = "".join(_dumps(obj) + "\n" for obj in objects)
    Path(path).write_bytes(text.encode("utf-8"))


def write_dataset(path: str | Path, rows: list[dict]) -> None:
    _write_lines(
        path,
        [
            {
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": row["user"]},
                    {"role": "assistant", "content": row["assistant"]},
                ]
            }
            for row in rows
        ],
    )


def write_sites(path: str | Path, rows: list[dict]) -> None:
    _write_lines(
        path,
        [
            {
                "site": f"{row['submission']}:{row['index']}",
                "submission": row["submission"],
                "commit": row["commit"],
                "path": row["path"],
                "user": row["user"],
                "before": row["user"][len("@ " + row["path"] + "\n"):],
                "real_after": row["assistant"],
            }
            for row in rows
        ],
    )
