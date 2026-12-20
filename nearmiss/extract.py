"""Turn near-miss rows into records and diff files."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from nearmiss.select import classify, gap, select


def record(row: dict, diff: bytes) -> dict:
    return {
        "id": row.get("id"),
        "created_at": row.get("created_at"),
        "commit": row.get("commit"),
        "parent": row.get("parent"),
        "score": row.get("score"),
        "frontier_score": row.get("frontier_score"),
        "gap": gap(row.get("score"), row.get("frontier_score")),
        "reason": row.get("reason"),
        "reason_class": classify(row.get("reason")),
        "diff_tokens": row.get("diff_tokens"),
        "diff_bytes": len(diff),
        "diff_sha256": hashlib.sha256(diff).hexdigest(),
    }


def _line(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"


def _write_lines(path: Path, values) -> None:
    path.write_bytes("".join(_line(v) for v in values).encode("utf-8"))


def run(rows, diff_for, out_dir, name, tolerance=0.01) -> dict:
    chosen = select(rows, tolerance)
    dropped = list(chosen["dropped"])
    records = []
    diffs = {}
    for row in chosen["kept"]:
        try:
            diff = diff_for(row["parent"], row["commit"])
        except Exception:
            dropped.append({"id": row.get("id"), "why": "diff_failed"})
            continue
        if not diff:
            dropped.append({"id": row.get("id"), "why": "empty_diff"})
            continue
        records.append(record(row, diff))
        diffs[row["id"]] = diff
    records.sort(key=lambda r: (r["created_at"] or "", r["id"]))
    dropped.sort(key=lambda d: (str(d["id"]), d["why"]))

    out = Path(out_dir)
    diff_dir = out / "diffs" / name
    diff_dir.mkdir(parents=True, exist_ok=True)
    for rec in records:
        (diff_dir / f"{rec['id']}.diff").write_bytes(diffs[rec["id"]])
    _write_lines(out / f"{name}.jsonl", records)
    _write_lines(out / f"{name}.dropped.jsonl", dropped)

    counts: dict[str, int] = {}
    for item in dropped:
        counts[item["why"]] = counts.get(item["why"], 0) + 1
    classes = {"did_not_improve": 0, "improved_but_short": 0, "other": 0}
    for rec in records:
        classes[rec["reason_class"]] += 1
    return {
        "name": name,
        "near": len(chosen["near"]),
        "kept": len(records),
        "dropped": counts,
        **classes,
    }
