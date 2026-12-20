"""Command line: `rows` and `report`."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from census import tokens as census_tokens
from edits import hunks, report, rows, split, template, verify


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


def _write_atomic(path: str | Path, data: bytes) -> None:
    """Write beside the target and rename, so a failure leaves the old file whole."""
    target = Path(path)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".edits-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_ledger(path: str | Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("the ledger file must be a JSON object")
    return data


def _run_draw(args: argparse.Namespace) -> int:
    try:
        sites = _read_jsonl(args.sites)
        ledger = _read_ledger(args.ledger)
        chosen = split.draw(split.after(sites, ledger, args.since), args.n, args.seed)
    except (ValueError, OSError, RecursionError) as err:
        print(f"edits draw: {err}", file=sys.stderr)
        return 2
    text = "".join(json.dumps(s, sort_keys=True, separators=(",", ":")) + "\n" for s in chosen)
    try:
        _write_atomic(args.out, text.encode("utf-8"))
    except OSError as err:
        print(f"edits draw: {err}", file=sys.stderr)
        return 2
    return 0


def _run_verify(args: argparse.Namespace) -> int:
    try:
        verdicts = _read_jsonl(args.verdicts)
        sites = _read_jsonl(args.sites)
        ledger = _read_ledger(args.ledger)
        data = verify.report(
            verdicts, sites, ledger, args.since, args.n, args.seed, args.model,
            parent_score=args.parent_score, direction=args.direction,
            margin=args.margin,
        )
    except (ValueError, OSError, RecursionError) as err:
        print(f"edits verify: {err}", file=sys.stderr)
        return 2
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    try:
        _write_atomic(args.out, text.encode("utf-8"))
    except OSError as err:
        print(f"edits verify: {err}", file=sys.stderr)
        return 2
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

    p = sub.add_parser("draw", help="draw test sites promoted after a cutoff")
    p.add_argument("--sites", required=True)
    p.add_argument("--ledger", required=True)
    p.add_argument("--since", required=True)
    p.add_argument("--n", required=True, type=int)
    p.add_argument("--seed", required=True, type=int)
    p.add_argument("--out", required=True)
    p.set_defaults(run=_run_draw)

    p = sub.add_parser("verify", help="turn verdicts into a report, refusing leaks")
    p.add_argument("--verdicts", required=True)
    p.add_argument("--sites", required=True)
    p.add_argument("--ledger", required=True)
    p.add_argument("--since", required=True)
    p.add_argument("--n", required=True, type=int)
    p.add_argument("--seed", required=True, type=int)
    p.add_argument("--model", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--parent-score", type=float, default=None)
    p.add_argument("--direction", default=None)
    p.add_argument("--margin", type=float, default=0.0)
    p.set_defaults(run=_run_verify)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return args.run(args)
