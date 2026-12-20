"""A deeply nested JSON line is refused like any other malformed input.

Found by the second verifier pass: 200,000 nested brackets raised RecursionError inside
json.loads, which is not a ValueError, so both commands ended in a traceback with exit 1.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEEP = "[" * 200000 + "]" * 200000
GOOD_SITE = {"site": "a:0", "submission": "suba", "commit": "c", "path": "p", "before": "x", "real_after": "y", "user": "u"}
SINCE = "2026-12-06T00:00:00Z"


def run(args):
    return subprocess.run([sys.executable, "-m", "edits", *args], cwd=ROOT, capture_output=True, text=True)


def refused(result, out):
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
    assert result.stderr.strip() != ""
    assert "usage:" not in result.stderr
    assert out.read_text() == "SENTINEL"


@pytest.fixture
def files(tmp_path):
    good = tmp_path / "sites.jsonl"
    good.write_text(json.dumps(GOOD_SITE) + "\n")
    deep = tmp_path / "deep.jsonl"
    deep.write_text(json.dumps(GOOD_SITE) + "\n" + DEEP + "\n")
    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps({"suba": "2026-12-07T00:00:00Z"}))
    deep_ledger = tmp_path / "deep-ledger.json"
    deep_ledger.write_text('{"a":' * 200000 + "1" + "}" * 200000)
    verdicts = tmp_path / "verdicts.jsonl"
    verdicts.write_text(json.dumps({"site": "a:0", "verdict": "valid", "score": 1.0, "matches_real": False}) + "\n")
    out = tmp_path / "out"
    out.write_text("SENTINEL")
    return {"good": good, "deep": deep, "ledger": ledger, "deep_ledger": deep_ledger, "verdicts": verdicts, "out": out}


def test_draw_refuses_a_deeply_nested_sites_line(files):
    r = run(["draw", "--sites", str(files["deep"]), "--ledger", str(files["ledger"]), "--since", SINCE, "--n", "1", "--seed", "1", "--out", str(files["out"])])
    refused(r, files["out"])


def test_draw_refuses_a_deeply_nested_ledger(files):
    r = run(["draw", "--sites", str(files["good"]), "--ledger", str(files["deep_ledger"]), "--since", SINCE, "--n", "1", "--seed", "1", "--out", str(files["out"])])
    refused(r, files["out"])


def test_verify_refuses_a_deeply_nested_sites_line(files):
    r = run(["verify", "--verdicts", str(files["verdicts"]), "--sites", str(files["deep"]), "--ledger", str(files["ledger"]), "--since", SINCE, "--n", "1", "--seed", "1", "--model", "m", "--out", str(files["out"])])
    refused(r, files["out"])


def test_verify_refuses_a_deeply_nested_verdicts_line(files):
    r = run(["verify", "--verdicts", str(files["deep"]), "--sites", str(files["good"]), "--ledger", str(files["ledger"]), "--since", SINCE, "--n", "1", "--seed", "1", "--model", "m", "--out", str(files["out"])])
    refused(r, files["out"])
