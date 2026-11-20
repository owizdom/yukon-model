"""Command line: `rows` and `report`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from census import tokens as census_tokens
from edits import hunks, report, rows, template


def _read_jsonl(path: str | Path) -> list[dict]:
    out = []
    for line in Path(path).read_text(encoding="utf-8").split("\n"):
        if line.strip():
            out.append(json.loads(line))
    return out


def _run_rows(args: argparse.Namespace) -> int:
    census_rows = _read_jsonl(args.rows_file)
    promoted = [
        {
            "id": r["id"],
            "created_at": r["created_at"],
            "parent": r["parent"],
            "commit": r["commit"],
        }
        for r in census_rows
        if r.get("outcome") == "promoted" and r.get("recoverable") is True
    ]
    count = template.load(args.template, args.tokenizer)
    paths = list(args.paths)
    built = rows.build(
        promoted, lambda parent, commit: hunks.for_commit(args.mirror, parent, commit, paths), count
    )
    chosen = rows.select(built["train"], args.budget, args.epochs)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows.write_dataset(out / "train.jsonl", chosen)
    rows.write_sites(out / "sites.jsonl", built["test"])
    manifest = {
        "base_commit": built["base_commit"],
        "train_rows": len(chosen),
        "train_tokens": sum(r["tokens"] for r in chosen),
        "epochs": args.epochs,
        "budget_tokens": args.budget,
        "test_sites": len(built["test"]),
        "dropped": built["dropped"],
        "rows_file_sha256": census_tokens.file_sha256(args.rows_file),
        "template_sha256": census_tokens.file_sha256(args.template),
        "tokenizer_sha256": census_tokens.file_sha256(args.tokenizer),
    }
    text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    (out / "ROWS.json").write_bytes(text.encode("utf-8"))
    return 0


def _run_report(args: argparse.Namespace) -> int:
    base = _read_jsonl(args.base)
    tuned = _read_jsonl(args.tuned)
    try:
        text = report.build(base, tuned)
    except ValueError as err:
        print(f"edits report: {err}", file=sys.stderr)
        return 2
    Path(args.out).write_bytes(text.encode("utf-8"))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m edits")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("rows", help="write the training rows and test sites")
    p.add_argument("--rows-file", required=True)
    p.add_argument("--mirror", required=True)
    p.add_argument("--paths", required=True, nargs="+")
    p.add_argument("--template", required=True)
    p.add_argument("--tokenizer", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--budget", type=int, default=400000)
    p.add_argument("--epochs", type=int, default=2)
    p.set_defaults(run=_run_rows)

    p = sub.add_parser("report", help="compare two judge-result files")
    p.add_argument("--base", required=True)
    p.add_argument("--tuned", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(run=_run_report)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return args.run(args)
