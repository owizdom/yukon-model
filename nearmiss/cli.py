"""`python -m nearmiss <command>`: extract, table."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from census import gitio, records
from nearmiss import extract, table


def _err(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def diff_for_benchmark(mirrors_dir, benchmark):
    """The one seam to git: a diff_for(parent, commit) for this benchmark's mirror."""
    mirror = Path(mirrors_dir) / gitio.mirror_dir_name(benchmark["source_url"])
    paths = records.repo_paths(benchmark) or ["."]

    def diff_for(parent, commit):
        return gitio.diff_text(mirror, parent, commit, paths)

    return diff_for


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "-", name)


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _read_rows(rows_dir, benchmark_id) -> list[dict]:
    path = Path(rows_dir) / f"{benchmark_id}.jsonl"
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _resolve(census_path, names):
    """The census benchmark for each name, or the names that are unknown."""
    by_name = {b["name"]: b for b in _read_json(census_path)["benchmarks"]}
    unknown = [n for n in names if n not in by_name]
    return [by_name[n] for n in names if n in by_name], unknown


def _cmd_extract(args) -> int:
    benchmarks, unknown = _resolve(args.census, args.bench)
    if unknown:
        _err("unknown benchmark: " + ", ".join(unknown))
        return 2
    if args.snapshot:
        listed = {b["id"]: b for b in _read_json(Path(args.snapshot) / "benchmarks.json")["benchmarks"]}
        benchmarks = [{**b, **listed.get(b["id"], {})} for b in benchmarks]
    out = Path(args.out)
    results = []
    for benchmark in benchmarks:
        rows = _read_rows(args.rows, benchmark["id"])
        diff_for = diff_for_benchmark(args.mirrors, benchmark)
        results.append(
            extract.run(rows, diff_for, out, safe_name(benchmark["name"]), args.tolerance)
        )
    out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(results, indent=2, sort_keys=True) + "\n"
    (out / "MANIFEST.json").write_bytes(text.encode("utf-8"))
    return 0


def _cmd_table(args) -> int:
    benchmarks, unknown = _resolve(args.census, args.bench)
    if unknown:
        _err("unknown benchmark: " + ", ".join(unknown))
        return 2
    entries = [
        table.entry(b["name"], _read_rows(args.rows, b["id"])) for b in benchmarks
    ]
    entries.sort(key=lambda e: (-e["near"], e["name"]))
    block = table.block(entries)
    readme = Path(args.readme)
    text = readme.read_text(encoding="utf-8")
    try:
        updated = table.splice(text, block)
    except ValueError as err:
        _err(str(err))
        return 2
    if args.check:
        return 0 if updated == text else 1
    if args.entries:
        text_out = json.dumps(entries, indent=2, sort_keys=True) + "\n"
        Path(args.entries).write_bytes(text_out.encode("utf-8"))
    if updated != text:
        readme.write_bytes(updated.encode("utf-8"))
    return 0


def _cmd_check(args) -> int:
    out = Path(args.out)
    manifest = out / "MANIFEST.json"
    if not manifest.is_file():
        _err(f"missing manifest: {manifest}")
        return 2
    bad = 0
    for result in json.loads(manifest.read_text(encoding="utf-8")):
        name = result["name"]
        jsonl = out / f"{name}.jsonl"
        text = jsonl.read_text(encoding="utf-8") if jsonl.is_file() else ""
        for line in text.splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            path = out / "diffs" / name / f"{rec['id']}.diff"
            if not path.is_file():
                _err(f"{name} {rec['id']}: diff file missing")
                bad += 1
                continue
            data = path.read_bytes()
            if len(data) != rec["diff_bytes"]:
                _err(f"{name} {rec['id']}: diff length {len(data)} != {rec['diff_bytes']}")
                bad += 1
            elif hashlib.sha256(data).hexdigest() != rec["diff_sha256"]:
                _err(f"{name} {rec['id']}: diff sha256 mismatch")
                bad += 1
    return 1 if bad else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nearmiss")
    sub = parser.add_subparsers(dest="command", required=True)

    ex = sub.add_parser("extract", help="write near-miss records and diffs")
    ex.add_argument("--rows", required=True)
    ex.add_argument("--census", required=True)
    ex.add_argument("--mirrors", required=True)
    ex.add_argument("--bench", required=True, nargs="+")
    ex.add_argument("--out", required=True)
    ex.add_argument("--tolerance", type=float, default=0.01)
    ex.add_argument("--snapshot")
    ex.set_defaults(func=_cmd_extract)

    tb = sub.add_parser("table", help="rewrite the README table")
    tb.add_argument("--rows", required=True)
    tb.add_argument("--census", required=True)
    tb.add_argument("--bench", required=True, nargs="+")
    tb.add_argument("--readme", required=True)
    tb.add_argument("--check", action="store_true")
    tb.add_argument("--entries")
    tb.set_defaults(func=_cmd_table)

    ck = sub.add_parser("check", help="verify diff files against their records")
    ck.add_argument("--out", required=True)
    ck.set_defaults(func=_cmd_check)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
