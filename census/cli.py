"""`python -m census <command>`: fetch, mirror, rows, table."""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from census import api, gitio, measure, render, rows, tokens


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, sort_keys=True, indent=1, ensure_ascii=False)
    path.write_bytes((text + "\n").encode("utf-8"))


def _load_snapshot(snapshot: Path) -> list[tuple[dict, list[dict]]]:
    """Every benchmark in the snapshot with its submissions, in listing order."""
    benchmarks = _read_json(snapshot / "benchmarks.json")["benchmarks"]
    loaded = []
    for benchmark in benchmarks:
        name = api.safe_name(benchmark["id"])
        subs = _read_json(snapshot / "submissions" / f"{name}.json")["submissions"]
        loaded.append((benchmark, subs))
    return loaded


def _rows_without_mirror(benchmark: dict, subs: list[dict]) -> list[dict]:
    return rows.build_rows(benchmark, subs, None, lambda text: 0)


# --------------------------------------------------------------------------
# fetch
# --------------------------------------------------------------------------


def _cmd_fetch(args) -> int:
    out = api.fetch_snapshot(Path(args.out))
    _log(f"snapshot written to {out}")
    return 0


# --------------------------------------------------------------------------
# mirror
# --------------------------------------------------------------------------


COMPLETE_FILE = "census-complete.json"


def _completed_ids(mirror: Path) -> list[str]:
    """The benchmark ids listed in the mirror's completion file, if it is readable."""
    try:
        listed = _read_json(mirror / COMPLETE_FILE)["benchmarks"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [item for item in listed if isinstance(item, str)] if isinstance(listed, list) else []


def _mark_complete(mirror: Path, ids: list[str]) -> None:
    merged = sorted(set(_completed_ids(mirror)) | set(ids))
    _write_json(mirror / COMPLETE_FILE, {"benchmarks": merged})


def _cmd_mirror(args) -> int:
    snapshot = Path(args.snapshot)
    mirrors = Path(args.mirrors)
    loaded = _load_snapshot(snapshot)
    named = set(args.only or [])
    known = {benchmark["name"] for benchmark, _ in loaded}
    for name in sorted(named - known):
        _log(f"no benchmark named {name!r} in the snapshot")

    targets: dict[str, dict] = {}
    for benchmark, subs in loaded:
        url = benchmark.get("sourceUrl")
        if not url:
            continue
        built = _rows_without_mirror(benchmark, subs)
        if benchmark["name"] not in named and not measure.pre_gate(built):
            continue
        key = gitio.mirror_dir_name(url)
        target = targets.setdefault(
            key, {"url": url, "names": [], "ids": [], "shas": set()}
        )
        target["names"].append(benchmark["name"])
        target["ids"].append(benchmark["id"])
        target["shas"].update(row["commit"] for row in built if row["commit"])

    failures = 0
    for key in sorted(targets):
        target = targets[key]
        label = ", ".join(sorted(target["names"]))
        started = time.monotonic()
        try:
            mirror = gitio.ensure_mirror(target["url"], mirrors / key)
            still_missing = gitio.fetch_missing(mirror, target["url"], target["shas"])
            _mark_complete(mirror, target["ids"])
        except (gitio.GitError, OSError) as err:
            failures += 1
            _log(f"mirror failed: {target['url']} ({label}): {err}")
            continue
        _log(
            f"mirrored {target['url']} ({label}): {len(target['shas'])} commits "
            f"recorded, {len(still_missing)} missing, {time.monotonic() - started:.1f}s"
        )
    if failures:
        _log(f"{failures} of {len(targets)} mirrors failed")
        return 1
    return 0


# --------------------------------------------------------------------------
# rows
# --------------------------------------------------------------------------

_counters: dict[str, object] = {}


def _counter(path: str):
    if path not in _counters:
        _counters[path] = tokens.load(path)
    return _counters[path]


def _rows_for_benchmark(job: dict) -> dict:
    """Build and write the rows file of one benchmark. Runs in a worker process."""
    started = time.monotonic()
    benchmark = job["benchmark"]
    mirror = job["mirror"]
    built = rows.build_rows(
        benchmark,
        job["subs"],
        mirror,
        _counter(job["tokenizer"]),
        job["cap_bytes"],
    )
    rows.write_rows(Path(job["out"]) / "rows" / f"{api.safe_name(benchmark['id'])}.jsonl", built)
    return {
        "id": benchmark["id"],
        "name": benchmark["name"],
        "mirrored": mirror is not None,
        "rows": len(built),
        "seconds": time.monotonic() - started,
    }


def _mirror_for(mirrors: Path, benchmark: dict) -> str | None:
    url = benchmark.get("sourceUrl")
    if not url:
        return None
    path = mirrors / gitio.mirror_dir_name(url)
    if gitio.is_mirror(path) and benchmark["id"] in _completed_ids(path):
        return str(path)
    return None


def _cmd_rows(args) -> int:
    snapshot = Path(args.snapshot)
    mirrors = Path(args.mirrors)
    out = Path(args.out)
    manifest = _read_json(snapshot / "MANIFEST.json")
    loaded = _load_snapshot(snapshot)
    tokenizer = str(Path(args.tokenizer).resolve())
    tokenizer_hash = tokens.file_sha256(tokenizer)

    jobs = [
        {
            "benchmark": benchmark,
            "subs": subs,
            "mirror": _mirror_for(mirrors, benchmark),
            "tokenizer": tokenizer,
            "cap_bytes": rows.DEFAULT_CAP_BYTES,
            "out": str(out),
        }
        for benchmark, subs in loaded
    ]
    jobs.sort(key=lambda job: -len(job["subs"]))
    (out / "rows").mkdir(parents=True, exist_ok=True)

    results: list[dict] = []
    failed = 0
    total = len(jobs)

    def report(result: dict) -> None:
        results.append(result)
        _log(
            f"[{len(results)}/{total}] {result['name']}: {result['rows']} rows"
            f"{'' if result['mirrored'] else ' (no mirror)'}, {result['seconds']:.1f}s"
        )

    workers = max(1, args.jobs)
    if workers == 1 or total <= 1:
        for job in jobs:
            try:
                report(_rows_for_benchmark(job))
            except Exception as err:
                failed += 1
                _log(f"rows failed for {job['benchmark']['name']}: {err}")
    else:
        with ProcessPoolExecutor(max_workers=min(workers, total)) as pool:
            futures = {pool.submit(_rows_for_benchmark, job): job for job in jobs}
            for future in as_completed(futures):
                try:
                    report(future.result())
                except Exception as err:
                    failed += 1
                    _log(f"rows failed for {futures[future]['benchmark']['name']}: {err}")
    if failed:
        return 1

    summary = {
        "snapshot_fetched_at": manifest.get("fetched_at"),
        "tokenizer_sha256": tokenizer_hash,
        "cap_bytes": rows.DEFAULT_CAP_BYTES,
        "benchmarks": [
            {"id": r["id"], "name": r["name"], "mirrored": r["mirrored"], "rows": r["rows"]}
            for r in sorted(results, key=lambda r: r["id"])
        ],
    }
    _write_json(out / "ROWS.json", summary)
    return 0


# --------------------------------------------------------------------------
# table
# --------------------------------------------------------------------------


def _read_rows(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line]


def _cmd_table(args) -> int:
    snapshot = Path(args.snapshot)
    rows_dir = Path(args.rows)
    summary = _read_json(rows_dir / "ROWS.json")
    mirrored = {item["id"]: item["mirrored"] for item in summary["benchmarks"]}
    entries = []
    for benchmark, _subs in _load_snapshot(snapshot):
        name = api.safe_name(benchmark["id"])
        entries.append(
            {
                "benchmark": benchmark,
                "rows": _read_rows(rows_dir / "rows" / f"{name}.jsonl"),
                "mirrored": mirrored.get(benchmark["id"], False),
            }
        )
    result = measure.census(entries)
    _write_json(Path(args.json), result)
    markdown = render.table(result, min_all=args.min_all, always=tuple(args.always or ()))
    md_path = Path(args.md)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_bytes(markdown.encode("utf-8"))
    return 0


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="census", description="Census of Yukon benchmarks and their recoverable diffs."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    fetch = commands.add_parser("fetch", help="save the API listing and submissions to a snapshot")
    fetch.add_argument("--out", required=True)
    fetch.set_defaults(run=_cmd_fetch)

    mirror = commands.add_parser("mirror", help="mirror the benchmarks' repositories")
    mirror.add_argument("--snapshot", required=True)
    mirror.add_argument("--mirrors", required=True)
    mirror.add_argument("--only", nargs="+", metavar="NAME")
    mirror.set_defaults(run=_cmd_mirror)

    rows_cmd = commands.add_parser("rows", help="write one rows file per benchmark")
    rows_cmd.add_argument("--snapshot", required=True)
    rows_cmd.add_argument("--mirrors", required=True)
    rows_cmd.add_argument("--tokenizer", required=True)
    rows_cmd.add_argument("--out", required=True)
    rows_cmd.add_argument("--jobs", type=int, default=3)
    rows_cmd.set_defaults(run=_cmd_rows)

    table = commands.add_parser("table", help="write the census JSON and Markdown table")
    table.add_argument("--snapshot", required=True)
    table.add_argument("--rows", required=True)
    table.add_argument("--json", required=True)
    table.add_argument("--md", required=True)
    table.add_argument("--always", nargs="+", metavar="NAME")
    table.add_argument("--min-all", type=int, default=300)
    table.set_defaults(run=_cmd_table)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return args.run(args)
