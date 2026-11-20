"""One row per submission, from API records and a bare mirror."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from census import gitio, records

DEFAULT_CAP_BYTES = 1_000_000
_GIT_FIELDS = (
    "parent",
    "base_tree",
    "cand_tree",
    "diff_files",
    "diff_bytes",
    "diff_tokens",
    "prev_id",
    "prev_changed_lines",
)


def _sort_key(sub: dict) -> tuple[str, str]:
    return (sub.get("createdAt") or "", sub["id"])


def _base_row(sub: dict, frontier: dict) -> dict:
    commit, source = records.candidate_commit(sub)
    note = sub.get("note")
    row = {
        "id": sub["id"],
        "created_at": sub.get("createdAt"),
        "solver": sub.get("solverUsername"),
        "outcome": records.outcome(sub),
        "reason": records.normalize_reason(sub.get("rejectionReason")),
        "model": records.model_line(note),
        "harness": records.harness_line(note),
        "commit": commit,
        "commit_source": source,
        "in_mirror": False,
        "recoverable": False,
        "score": sub.get("officialScore"),
        "frontier_score": frontier[sub["id"]],
    }
    for field in _GIT_FIELDS:
        row[field] = None
    return row


def build_rows(
    benchmark: dict,
    subs: list[dict],
    mirror,
    count_tokens: Callable[[str], int],
    cap_bytes: int = DEFAULT_CAP_BYTES,
) -> list[dict]:
    frontier = records.frontier_scores(subs)
    built = [_base_row(sub, frontier) for sub in sorted(subs, key=_sort_key)]
    if mirror is None or not built:
        return built

    paths = records.repo_paths(benchmark)
    commits = {row["commit"] for row in built if row["commit"]}
    in_mirror = gitio.present(mirror, commits)
    parent_of = gitio.parents(mirror, in_mirror)
    single = {
        sha: ids[0] for sha, ids in parent_of.items() if len(ids) == 1
    }
    parent_present = gitio.present(mirror, set(single.values()))
    trees = gitio.tree_ids(mirror, in_mirror | parent_present, paths)

    for row in built:
        sha = row["commit"]
        if sha not in in_mirror:
            continue
        row["in_mirror"] = True
        row["cand_tree"] = trees[sha]
        parent = single.get(sha)
        row["parent"] = parent
        if parent in parent_present:
            row["base_tree"] = trees[parent]
            row["recoverable"] = row["base_tree"] != row["cand_tree"]

    _fill_diffs(built, mirror, paths, count_tokens, cap_bytes)
    _fill_previous(built, mirror, paths)
    return built


def _fill_diffs(built, mirror, paths, count_tokens, cap_bytes) -> None:
    seen: dict[tuple[str, str], tuple[int, int, int | None]] = {}
    for row in built:
        if not row["recoverable"]:
            continue
        key = (row["parent"], row["commit"])
        if key not in seen:
            size, files, text = gitio.diff_summary(
                mirror, row["parent"], row["commit"], paths, cap_bytes
            )
            tokens = None
            if text is not None:
                tokens = count_tokens(text.decode("utf-8", errors="replace"))
            seen[key] = (size, files, tokens)
        row["diff_bytes"], row["diff_files"], row["diff_tokens"] = seen[key]


def _fill_previous(built, mirror, paths) -> None:
    last_by_solver: dict[str, dict] = {}
    cache: dict[tuple[str, str], int] = {}
    for row in built:
        if (
            not row["recoverable"]
            or row["outcome"] not in records.CLASSES
            or row["solver"] is None
        ):
            continue
        previous = last_by_solver.get(row["solver"])
        last_by_solver[row["solver"]] = row
        if (
            previous is None
            or previous["base_tree"] != row["base_tree"]
            or previous["cand_tree"] == row["cand_tree"]
        ):
            continue
        key = (previous["commit"], row["commit"])
        if key not in cache:
            cache[key] = gitio.changed_lines(mirror, key[0], key[1], paths)
        row["prev_id"] = previous["id"]
        row["prev_changed_lines"] = cache[key]


def dump_row(row: dict) -> str:
    return json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def write_rows(path: str | Path, rows_to_write: list[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = "".join(dump_row(row) + "\n" for row in rows_to_write)
    path.write_bytes(data.encode("utf-8"))
