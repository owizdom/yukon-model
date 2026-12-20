"""The `draw` and `verify` subcommands of edits/cli.py (contract T2).

Synthetic sites, ledger and verdict files in tmp_path; each command runs as a
subprocess through `python -m edits`, offline. A refusal returns 2, prints the
message on stderr and writes nothing.
"""

from __future__ import annotations

import hashlib
import json
import random

import pytest

from tests.edits.helpers import assert_ok, read_jsonl, run_edits

SINCE = "2026-12-06T12:00:00Z"
N = 4
SEED = 5


def make_site(i):
    return {
        "site": f"x{i:02d}:0",
        "submission": f"sub{i:02d}",
        "commit": f"c{i:02d}",
        "path": "a.py",
        "before": f"before {i}",
        "real_after": f"after {i}",
        "user": f"@ a.py\nbefore {i}",
    }


SITES = [make_site(i) for i in range(1, 13)]
LEDGER = {f"sub{i:02d}": f"2026-12-{i:02d}T12:00:00Z" for i in range(1, 13)}
LATER = [s for s in SITES if LEDGER[s["submission"]] > SINCE]  # sites 7 to 12


def expected_draw(n=N, seed=SEED):
    return random.Random(seed).sample(sorted(LATER, key=lambda s: s["site"]), n)


def write_jsonl(path, rows):
    path.write_text(
        "".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n" for r in rows)
    )
    return path


@pytest.fixture
def files(tmp_path):
    shuffled = [SITES[i] for i in (4, 9, 0, 11, 2, 6, 1, 10, 3, 8, 5, 7)]
    return {
        "sites": write_jsonl(tmp_path / "sites.jsonl", shuffled),
        "ledger": _write_json(tmp_path / "ledger.json", LEDGER),
        "tmp": tmp_path,
    }


def _write_json(path, obj):
    path.write_text(json.dumps(obj))
    return path


def run_draw(files, out_name="drawn.jsonl", **overrides):
    args = {
        "--sites": files["sites"],
        "--ledger": files["ledger"],
        "--since": SINCE,
        "--n": N,
        "--seed": SEED,
        "--out": files["tmp"] / out_name,
    }
    args.update(overrides)
    flat = [x for pair in args.items() for x in pair]
    return run_edits("draw", *flat), args["--out"]


def assert_refused(proc):
    """Exit 2 from our own refusal, not from argparse not knowing the command."""
    assert proc.returncode == 2
    assert "usage:" not in proc.stderr
    assert "invalid choice" not in proc.stderr
    assert proc.stderr.strip() != ""


def verdict(site, kind="valid", score=None, matches=False):
    return {
        "site": site,
        "verdict": kind,
        "build_seconds": None,
        "check_seconds": None,
        "score": score,
        "matches_real": matches,
    }


def good_verdicts():
    kinds = [("valid", 0.9, True), ("build_failed", None, False), ("valid", 1.0, False), ("unchanged", None, False)]
    return [
        verdict(s["site"], k, sc, m)
        for s, (k, sc, m) in zip(expected_draw(), kinds)
    ]


def run_verify(files, verdicts, out_name="report.json", extra=(), **overrides):
    verdicts_file = write_jsonl(files["tmp"] / "verdicts.jsonl", verdicts)
    args = {
        "--verdicts": verdicts_file,
        "--sites": files["sites"],
        "--ledger": files["ledger"],
        "--since": SINCE,
        "--n": N,
        "--seed": SEED,
        "--model": "qwen-test",
        "--out": files["tmp"] / out_name,
    }
    args.update(overrides)
    flat = [x for pair in args.items() for x in pair]
    return run_edits("verify", *flat, *extra), args["--out"]


# --------------------------------------------------------------------------
# draw
# --------------------------------------------------------------------------


def test_draw_writes_the_drawn_sites_as_jsonl_in_drawn_order(files):
    proc, out = run_draw(files)

    assert_ok(proc)
    assert read_jsonl(out) == expected_draw()


def test_draw_output_is_jsonl_with_a_trailing_newline(files):
    proc, out = run_draw(files)
    assert_ok(proc)

    text = out.read_text()

    assert text.endswith("\n") and not text.endswith("\n\n")
    assert len(text.splitlines()) == N


def test_every_drawn_site_postdates_since(files):
    proc, out = run_draw(files, **{"--n": 6})
    assert_ok(proc)

    drawn = read_jsonl(out)

    assert len(drawn) == 6
    assert all(LEDGER[s["submission"]] > SINCE for s in drawn)
    assert {s["site"] for s in drawn} == {s["site"] for s in LATER}


def test_draw_never_picks_the_site_exactly_at_since(files):
    # Six sites are later than SINCE; site 6 sits exactly at SINCE and does not
    # count, so n = 7 is too many.
    proc, out = run_draw(files, "7.jsonl", **{"--n": 7})

    assert_refused(proc)
    assert not out.exists()


def test_draw_is_repeatable_and_ignores_the_order_of_the_sites_file(files, tmp_path):
    first, out_one = run_draw(files, "one.jsonl")
    reordered = write_jsonl(tmp_path / "sites2.jsonl", list(reversed(SITES)))
    second, out_two = run_draw(files, "two.jsonl", **{"--sites": reordered})

    assert_ok(first)
    assert_ok(second)
    assert out_one.read_bytes() == out_two.read_bytes()


def test_draw_with_too_few_later_sites_returns_2_and_writes_nothing(files):
    proc, out = run_draw(files, **{"--n": 50})

    assert_refused(proc)
    assert proc.stderr.strip() != ""
    assert not out.exists()


def test_draw_with_a_site_missing_from_the_ledger_returns_2_and_writes_nothing(files):
    ledger = dict(LEDGER)
    del ledger["sub03"]
    files["ledger"] = _write_json(files["tmp"] / "ledger2.json", ledger)

    proc, out = run_draw(files)

    assert_refused(proc)
    assert "x03:0" in proc.stderr
    assert not out.exists()


# --------------------------------------------------------------------------
# verify
# --------------------------------------------------------------------------


def test_verify_writes_the_report_as_indented_sorted_json(files):
    proc, out = run_verify(files, good_verdicts(), extra=["--parent-score", "1.0", "--direction", "-"])

    assert_ok(proc)
    text = out.read_text()
    data = json.loads(text)
    assert text.rstrip("\n") == json.dumps(data, indent=2, sort_keys=True)
    # ruling 6: margin and direction are recorded next to model.
    assert set(data) == {
        "model", "since", "n", "seed", "sites_sha256", "summary", "margin", "direction",
    }


def test_verify_report_has_the_stated_values(files):
    proc, out = run_verify(files, good_verdicts(), extra=["--parent-score", "1.0", "--direction", "-"])
    assert_ok(proc)

    data = json.loads(out.read_text())

    ids = sorted(s["site"] for s in expected_draw())
    assert data["model"] == "qwen-test"
    assert data["since"] == SINCE
    assert data["n"] == N
    assert data["seed"] == SEED
    assert data["sites_sha256"] == hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()
    summary = data["summary"]
    assert summary["n"] == 4
    assert summary["valid"] == 2
    assert summary["matches"] == 1
    assert summary["improving"] == 1  # 0.9 beats 1.0 (lower is better); 1.0 is equal
    assert summary["valid_rate"] == 0.5
    assert summary["improving_rate"] == 0.25
    assert summary["match_rate"] == 0.25


def test_verify_without_a_parent_score_writes_null_for_the_improving_keys(files):
    proc, out = run_verify(files, good_verdicts())
    assert_ok(proc)

    summary = json.loads(out.read_text())["summary"]

    assert summary["improving"] is None
    assert summary["improving_rate"] is None
    assert summary["improving_low"] is None
    assert summary["valid"] == 2


def test_verify_direction_plus_means_higher_is_better(files):
    proc, out = run_verify(
        files, good_verdicts(), extra=["--parent-score", "0.95", "--direction", "+"]
    )
    assert_ok(proc)

    summary = json.loads(out.read_text())["summary"]

    assert summary["improving"] == 1  # only the 1.0 beats 0.95 when higher is better


def test_verify_direction_minus_is_accepted_and_means_lower_is_better(files):
    proc, out = run_verify(
        files, good_verdicts(), extra=["--parent-score", "0.95", "--direction", "-"]
    )
    assert_ok(proc)

    summary = json.loads(out.read_text())["summary"]

    assert summary["improving"] == 1  # only the 0.9 beats 0.95 when lower is better


def test_verify_the_summary_bounds_are_the_one_sided_95_percent_ones(files):
    proc, out = run_verify(files, good_verdicts(), extra=["--parent-score", "1.0", "--direction", "-"])
    assert_ok(proc)

    summary = json.loads(out.read_text())["summary"]

    # 2 of 4: one-sided 95 percent Clopper-Pearson lower bound.
    assert summary["valid_low"] == pytest.approx(0.0976, abs=1e-3)


def test_verify_is_repeatable(files):
    one, out_one = run_verify(files, good_verdicts(), "one.json")
    two, out_two = run_verify(files, good_verdicts(), "two.json")

    assert_ok(one)
    assert_ok(two)
    assert out_one.read_bytes() == out_two.read_bytes()


def test_verify_refuses_a_leaked_site_returns_2_and_writes_nothing(files):
    verdicts = good_verdicts()[:-1] + [verdict("x02:0", "valid", 0.5)]

    proc, out = run_verify(files, verdicts)

    assert_refused(proc)
    assert "x02:0" in proc.stderr
    assert not out.exists()


def test_verify_refuses_a_site_at_since_returns_2_and_writes_nothing(files):
    verdicts = good_verdicts()[:-1] + [verdict("x06:0", "valid", 0.5)]

    proc, out = run_verify(files, verdicts)

    assert_refused(proc)
    assert not out.exists()


def test_verify_refuses_a_site_missing_from_the_ledger(files):
    ledger = dict(LEDGER)
    ledger.pop(next(s["submission"] for s in expected_draw()))
    files["ledger"] = _write_json(files["tmp"] / "ledger2.json", ledger)

    proc, out = run_verify(files, good_verdicts())

    assert_refused(proc)
    assert not out.exists()


def test_verify_refuses_verdicts_that_are_not_the_drawn_set(files):
    proc, out = run_verify(files, good_verdicts()[:-1])

    assert_refused(proc)
    assert proc.stderr.strip() != ""
    assert not out.exists()


def test_verify_refuses_a_repeated_site(files):
    drawn = good_verdicts()
    proc, out = run_verify(files, drawn + [drawn[0]])

    assert_refused(proc)
    assert not out.exists()


def test_verify_refuses_a_site_unknown_to_the_sites_file(files):
    verdicts = good_verdicts()[:-1] + [verdict("nowhere:9", "valid", 0.5)]

    proc, out = run_verify(files, verdicts)

    assert_refused(proc)
    assert not out.exists()


def test_verify_refuses_an_unknown_direction(files):
    proc, out = run_verify(
        files, good_verdicts(), extra=["--parent-score", "1.0", "--direction", "up"]
    )

    assert proc.returncode != 0
    assert "invalid choice: 'verify'" not in proc.stderr
    assert not out.exists()


def test_a_refused_verify_leaves_an_existing_output_file_untouched(files):
    out = files["tmp"] / "report.json"
    out.write_text("previous")
    verdicts = good_verdicts()[:-1] + [verdict("x02:0", "valid", 0.5)]

    proc, _ = run_verify(files, verdicts)

    assert_refused(proc)
    assert out.read_text() == "previous"


def test_existing_subcommands_still_parse_help():
    proc = run_edits("rows", "--help")

    assert proc.returncode == 0
    assert "--rows-file" in proc.stdout
