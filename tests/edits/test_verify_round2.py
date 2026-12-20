"""Regression tests for the T2 rulings made after the verifier and review round 1.

Covers: duplicate and malformed site records (verifier rulings 1 and 2), the
n check (3), malformed verdicts, unwritable --out, per-verdict baselines,
margin and direction (rulings 4 to 6), lower_bound at scale (7), and the bool
and float refusals (8). Every expected value that is not a literal is computed
here from closed forms or the defining equation, not by the code under test.
"""

from __future__ import annotations

import json
import math
import random
import re

import pytest

from edits import split, verify
from tests.edits.helpers import assert_ok, run_edits

SINCE = "2026-12-06T12:00:00Z"
TOL = 1e-9
LETTERS = "abcdefghijkl"


def site(ident, sub):
    return {
        "site": ident,
        "submission": sub,
        "commit": "c",
        "path": "a.py",
        "before": "b",
        "real_after": "a",
        "user": "@ a.py\nb",
    }


# Twelve sites with letter ids, all promoted after SINCE.
SITES = [site(f"s{c}", f"u{c}") for c in LETTERS]
LEDGER = {f"u{c}": f"2026-12-{10 + i:02d}T00:00:00Z" for i, c in enumerate(LETTERS)}
POS = 9  # position of a planted bad record; message may say 9 (0-based) or 10
POS_RE = re.compile(r"\b(9|10)\b")


def verdict(site_id, kind="valid", score=None, matches=False, **extra):
    out = {
        "site": site_id,
        "verdict": kind,
        "build_seconds": None,
        "check_seconds": None,
        "score": score,
        "matches_real": matches,
    }
    out.update(extra)
    return out


def all_verdicts():
    return [verdict(s["site"], "valid", 0.9) for s in split.draw(SITES, 12, 1)]


def run_report(verdicts, **overrides):
    args = dict(
        verdicts=verdicts, sites=SITES, ledger=LEDGER, since=SINCE, n=12, seed=1, model="m"
    )
    args.update(overrides)
    return verify.report(**args)


# --------------------------------------------------------------------------
# ruling 1: duplicate site ids
# --------------------------------------------------------------------------


def dup_sites(leaked_first):
    leaked = dict(SITES[3], submission="old")  # same id as sd, promoted before SINCE
    ledger = dict(LEDGER, old="2026-01-01T00:00:00Z")
    if leaked_first:
        return [leaked] + SITES, ledger
    return SITES + [leaked], ledger


@pytest.mark.parametrize("leaked_first", [True, False])
@pytest.mark.parametrize("fn", ["after", "draw", "assert_clean", "report"])
def test_duplicate_site_ids_are_refused_naming_the_id(fn, leaked_first):
    sites, ledger = dup_sites(leaked_first)
    calls = {
        "after": lambda: split.after(sites, ledger, SINCE),
        "draw": lambda: split.draw(sites, 3, 1),
        "assert_clean": lambda: split.assert_clean(sites, ledger, SINCE),
        "report": lambda: verify.report(
            all_verdicts(), sites, ledger, SINCE, 12, 1, "m"
        ),
    }

    with pytest.raises(ValueError, match="sd") as err:
        calls[fn]()

    # a duplicate is not a leak: nothing is decided about either record
    assert not isinstance(err.value, split.LeakError)


@pytest.mark.parametrize("fn", ["after", "draw", "assert_clean", "report"])
def test_duplicate_check_runs_before_every_other_check(fn):
    # Absent ledger entry, an unparsable since, and too large an n would each
    # raise something else first; the duplicate must win.
    sites = SITES + [dict(SITES[3], submission="nowhere")]
    calls = {
        "after": lambda: split.after(sites, LEDGER, "bad"),
        "draw": lambda: split.draw(sites, 99, 1),
        "assert_clean": lambda: split.assert_clean(sites, LEDGER, "bad"),
        "report": lambda: verify.report(all_verdicts(), sites, LEDGER, "bad", 99, 1, "m"),
    }

    with pytest.raises(ValueError) as err:
        calls[fn]()

    assert "sd" in str(err.value)
    assert not isinstance(err.value, split.LeakError)


# --------------------------------------------------------------------------
# ruling 2: malformed site records
# --------------------------------------------------------------------------

BAD_SITES = [
    None,
    5,
    "text",
    ["site", "submission"],
    {"submission": "us"},
    {"site": "sx"},
    {"site": "", "submission": "us"},
    {"site": "sx", "submission": ""},
    {"site": 5, "submission": "us"},
    {"site": "sx", "submission": 5},
    {"site": None, "submission": "us"},
    {"site": "sx", "submission": None},
]


def with_bad(record):
    sites = list(SITES)
    sites.insert(POS, record)
    return sites


@pytest.mark.parametrize("record", BAD_SITES, ids=repr)
@pytest.mark.parametrize("fn", ["after", "draw", "assert_clean", "report"])
def test_malformed_site_records_are_refused_naming_the_position(fn, record):
    sites = with_bad(record)
    calls = {
        "after": lambda: split.after(sites, LEDGER, SINCE),
        "draw": lambda: split.draw(sites, 3, 1),
        "assert_clean": lambda: split.assert_clean(sites, LEDGER, SINCE),
        "report": lambda: verify.report(all_verdicts(), sites, LEDGER, SINCE, 12, 1, "m"),
    }

    with pytest.raises(ValueError) as err:
        calls[fn]()

    assert POS_RE.search(str(err.value)), str(err.value)


# --------------------------------------------------------------------------
# ruling 3: n must equal the number of verdicts
# --------------------------------------------------------------------------


@pytest.mark.parametrize("n", [11, 13, 0])
def test_report_refuses_when_n_differs_from_the_number_of_verdicts(n):
    with pytest.raises(ValueError):
        run_report(all_verdicts(), n=n)


def test_report_accepts_n_equal_to_the_number_of_verdicts():
    out = run_report(all_verdicts())

    assert out["n"] == 12
    assert out["summary"]["n"] == 12


# --------------------------------------------------------------------------
# ruling 4: verdict records
# --------------------------------------------------------------------------

BAD_VERDICTS = [
    None,
    5,
    "text",
    ["site"],
    {"verdict": "valid", "score": 1.0, "matches_real": False},
    {"site": "", "verdict": "valid", "score": 1.0, "matches_real": False},
    {"site": 5, "verdict": "valid", "score": 1.0, "matches_real": False},
    {"site": "sa", "score": 1.0, "matches_real": False},
    {"site": "sa", "verdict": 5, "score": 1.0, "matches_real": False},
    {"site": "sa", "verdict": None, "score": 1.0, "matches_real": False},
    {"site": "sa", "verdict": "valid", "score": 1.0},
    {"site": "sa", "verdict": "valid", "score": 1.0, "matches_real": 1},
    {"site": "sa", "verdict": "valid", "score": 1.0, "matches_real": "true"},
    {"site": "sa", "verdict": "valid", "score": 1.0, "matches_real": None},
    {"site": "sa", "verdict": "valid", "score": True, "matches_real": False},
    {"site": "sa", "verdict": "valid", "score": float("nan"), "matches_real": False},
    {"site": "sa", "verdict": "valid", "score": "0.5", "matches_real": False},
    {"site": "sa", "verdict": "valid", "score": [1], "matches_real": False},
]


@pytest.mark.parametrize("record", BAD_VERDICTS, ids=repr)
def test_malformed_verdict_records_are_refused_naming_the_position(record):
    verdicts = all_verdicts()
    verdicts[POS] = record

    with pytest.raises(ValueError) as err:
        run_report(verdicts)

    assert POS_RE.search(str(err.value)), str(err.value)


def test_well_formed_verdicts_with_int_float_and_null_scores_pass():
    verdicts = all_verdicts()
    verdicts[0]["score"] = 1
    verdicts[1]["score"] = None
    verdicts[2]["score"] = 0.25

    assert run_report(verdicts)["summary"]["n"] == 12


# --------------------------------------------------------------------------
# CLI: duplicates, malformed records, bad verdicts, unwritable --out
# --------------------------------------------------------------------------


def write_lines(path, records):
    lines = []
    for r in records:
        lines.append(r if isinstance(r, str) else json.dumps(r, sort_keys=True))
    path.write_text("\n".join(lines) + "\n")
    return path


@pytest.fixture
def files(tmp_path):
    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps(dict(LEDGER, old="2026-01-01T00:00:00Z")))
    return {
        "sites": write_lines(tmp_path / "sites.jsonl", SITES),
        "ledger": ledger,
        "tmp": tmp_path,
    }


def assert_refused(proc):
    """Exit 2 from our own refusal, not from argparse, and no traceback."""
    assert proc.returncode == 2
    assert "usage:" not in proc.stderr
    assert "invalid choice" not in proc.stderr
    assert "Traceback" not in proc.stderr
    assert proc.stderr.strip() != ""


def run_draw(files, out="drawn.jsonl", n=3, **overrides):
    args = {
        "--sites": files["sites"],
        "--ledger": files["ledger"],
        "--since": SINCE,
        "--n": n,
        "--seed": 1,
        "--out": files["tmp"] / out,
    }
    args.update(overrides)
    flat = [x for pair in args.items() for x in pair]
    return run_edits("draw", *flat), args["--out"]


def run_verify(files, verdicts, out="report.json", extra=(), **overrides):
    vfile = write_lines(files["tmp"] / "verdicts.jsonl", verdicts)
    args = {
        "--verdicts": vfile,
        "--sites": files["sites"],
        "--ledger": files["ledger"],
        "--since": SINCE,
        "--n": 12,
        "--seed": 1,
        "--model": "m",
        "--out": files["tmp"] / out,
    }
    args.update(overrides)
    flat = [x for pair in args.items() for x in pair]
    return run_edits("verify", *flat, *extra), args["--out"]


@pytest.mark.parametrize("leaked_first", [True, False])
def test_draw_refuses_duplicate_site_ids_in_both_line_orders(files, leaked_first):
    sites, _ = dup_sites(leaked_first)
    files["sites"] = write_lines(files["tmp"] / "dup.jsonl", sites)
    out = files["tmp"] / "drawn.jsonl"
    out.write_text("previous")

    proc, _ = run_draw(files)

    assert_refused(proc)
    assert "sd" in proc.stderr
    assert out.read_text() == "previous"


@pytest.mark.parametrize("leaked_first", [True, False])
def test_verify_refuses_duplicate_site_ids_in_both_line_orders(files, leaked_first):
    sites, _ = dup_sites(leaked_first)
    files["sites"] = write_lines(files["tmp"] / "dup.jsonl", sites)

    proc, out = run_verify(files, all_verdicts())

    assert_refused(proc)
    assert "sd" in proc.stderr
    assert not out.exists()


CLI_BAD_SITE_LINES = [
    "null",
    "5",
    '"text"',
    "[1]",
    json.dumps({"submission": "us"}),
    json.dumps({"site": ""  , "submission": "us"}),
    json.dumps({"site": "sx", "submission": ""}),
    json.dumps({"site": 5, "submission": "us"}),
    json.dumps({"site": "sx", "submission": 5}),
]


@pytest.mark.parametrize("line", CLI_BAD_SITE_LINES)
def test_draw_refuses_malformed_site_records(files, line):
    lines = [json.dumps(s) for s in SITES]
    lines.insert(POS, line)
    files["sites"] = write_lines(files["tmp"] / "bad.jsonl", lines)

    proc, out = run_draw(files)

    assert_refused(proc)
    assert POS_RE.search(proc.stderr), proc.stderr
    assert not out.exists()


@pytest.mark.parametrize("line", CLI_BAD_SITE_LINES)
def test_verify_refuses_malformed_site_records(files, line):
    lines = [json.dumps(s) for s in SITES]
    lines.insert(POS, line)
    files["sites"] = write_lines(files["tmp"] / "bad.jsonl", lines)

    proc, out = run_verify(files, all_verdicts())

    assert_refused(proc)
    assert POS_RE.search(proc.stderr), proc.stderr
    assert not out.exists()


@pytest.mark.parametrize(
    "line",
    [
        "null",
        "5",
        json.dumps({"site": "sa", "verdict": "valid", "score": True, "matches_real": False}),
        '{"site": "sa", "verdict": "valid", "score": NaN, "matches_real": false}',
        json.dumps({"site": "sa", "verdict": "valid", "score": 1.0, "matches_real": 1}),
        json.dumps({"site": "", "verdict": "valid", "score": 1.0, "matches_real": False}),
    ],
)
def test_verify_refuses_malformed_verdict_records(files, line):
    lines = [json.dumps(v) for v in all_verdicts()]
    lines[POS] = line

    proc, out = run_verify(files, lines)

    assert_refused(proc)
    assert POS_RE.search(proc.stderr), proc.stderr
    assert not out.exists()


def test_draw_with_out_in_a_missing_directory_returns_2(files):
    out = files["tmp"] / "nodir" / "drawn.jsonl"

    proc, _ = run_draw(files, **{"--out": out})

    assert_refused(proc)
    assert not out.exists()


def test_verify_with_out_in_a_missing_directory_returns_2(files):
    out = files["tmp"] / "nodir" / "report.json"

    proc, _ = run_verify(files, all_verdicts(), **{"--out": out})

    assert_refused(proc)
    assert not out.exists()


# --------------------------------------------------------------------------
# ruling 5: per-verdict baselines, margin
# --------------------------------------------------------------------------


def test_two_valid_edits_at_150_with_baselines_100_and_200_improve_once():
    verdicts = [
        verdict("a", "valid", 150, baseline=100),
        verdict("b", "valid", 150, baseline=200),
    ]

    out = verify.summarise(verdicts, direction="+")

    assert out["improving"] == 1
    assert out["improving_rate"] == 0.5
    assert out["improving_low"] == verify.lower_bound(1, 2)


def test_per_verdict_baselines_also_apply_when_lower_is_better():
    verdicts = [
        verdict("a", "valid", 150, baseline=100),
        verdict("b", "valid", 150, baseline=200),
    ]

    assert verify.summarise(verdicts, direction="-")["improving"] == 1


def test_a_verdict_without_a_baseline_falls_back_to_parent_score():
    verdicts = [verdict("a", "valid", 150), verdict("b", "valid", 150, baseline=None)]

    assert verify.summarise(verdicts, parent_score=100, direction="+")["improving"] == 2
    assert verify.summarise(verdicts, parent_score=200, direction="+")["improving"] == 0


def test_an_own_baseline_wins_over_parent_score():
    verdicts = [verdict("a", "valid", 150, baseline=100), verdict("b", "valid", 150)]

    out = verify.summarise(verdicts, parent_score=200, direction="+")

    assert out["improving"] == 1  # a against 100; b against the fallback 200


def test_a_baseline_of_zero_is_a_real_baseline():
    out = verify.summarise([verdict("a", "valid", 1, baseline=0)], direction="+")

    assert out["improving"] == 1


def test_a_valid_verdict_with_no_baseline_at_all_makes_the_improving_keys_none():
    verdicts = [verdict("a", "valid", 150, baseline=100), verdict("b", "valid", 150)]

    out = verify.summarise(verdicts, direction="+")

    assert out["improving"] is None
    assert out["improving_rate"] is None
    assert out["improving_low"] is None
    assert out["valid"] == 2


def test_no_verdict_with_a_baseline_makes_the_improving_keys_none():
    out = verify.summarise([verdict("a", "valid", 150)], direction="+")

    assert (out["improving"], out["improving_rate"], out["improving_low"]) == (None, None, None)


def test_an_invalid_verdict_without_a_baseline_does_not_make_the_keys_none():
    verdicts = [verdict("a", "valid", 150, baseline=100), verdict("b", "build_failed")]

    out = verify.summarise(verdicts, direction="+")

    assert out["improving"] == 1
    assert out["improving_rate"] == 0.5


@pytest.mark.parametrize("bad", [True, False, float("nan"), "100", [100]])
def test_a_malformed_baseline_is_refused(bad):
    with pytest.raises(ValueError):
        verify.summarise([verdict("a", "valid", 1.0, baseline=bad)], direction="-")


@pytest.mark.parametrize(
    "score, improving", [(110, 0), (110.01, 1), (111, 1), (100, 0), (90, 0)]
)
def test_margin_plus_is_a_strict_relative_step(score, improving):
    # score > baseline * (1 + margin); 100 * 1.1 = 110.00000000000001 in floats,
    # so the boundary case uses margin 0.25 below.
    out = verify.summarise(
        [verdict("a", "valid", score, baseline=100)], direction="+", margin=0.1
    )

    assert out["improving"] == improving


@pytest.mark.parametrize("score, improving", [(125, 0), (125.5, 1), (130, 1), (100, 0)])
def test_margin_plus_boundary_is_not_improving(score, improving):
    out = verify.summarise(
        [verdict("a", "valid", score, baseline=100)], direction="+", margin=0.25
    )

    assert out["improving"] == improving


@pytest.mark.parametrize("score, improving", [(75, 0), (74.5, 1), (50, 1), (100, 0), (120, 0)])
def test_margin_minus_is_a_strict_relative_step(score, improving):
    # score < baseline * (1 - margin) = 75
    out = verify.summarise(
        [verdict("a", "valid", score, baseline=100)], direction="-", margin=0.25
    )

    assert out["improving"] == improving


def test_margin_applies_to_the_parent_score_fallback_too():
    out = verify.summarise(
        [verdict("a", "valid", 120), verdict("b", "valid", 130)],
        parent_score=100, direction="+", margin=0.25,
    )

    assert out["improving"] == 1


def test_margin_defaults_to_zero():
    out = verify.summarise(
        [verdict("a", "valid", 100.0001, baseline=100)], direction="+"
    )

    assert out["improving"] == 1


@pytest.mark.parametrize("margin", [-0.1, -1, float("nan"), float("inf"), float("-inf")])
def test_invalid_margin_raises_value_error(margin):
    with pytest.raises(ValueError):
        verify.summarise([verdict("a", "valid", 1.0, baseline=1.0)], direction="+", margin=margin)


def test_invalid_margin_raises_even_without_a_baseline():
    with pytest.raises(ValueError):
        verify.summarise([verdict("a", "valid", 1.0)], margin=-0.5)


# --------------------------------------------------------------------------
# ruling 6: direction has no default
# --------------------------------------------------------------------------


def test_direction_none_with_a_parent_score_raises():
    with pytest.raises(ValueError):
        verify.summarise([verdict("a", "valid", 1.0)], parent_score=2.0, direction=None)


def test_direction_none_with_a_verdict_baseline_raises():
    with pytest.raises(ValueError):
        verify.summarise([verdict("a", "valid", 1.0, baseline=2.0)])


def test_direction_is_ignored_without_any_baseline():
    out = verify.summarise([verdict("a", "valid", 1.0)])

    assert out["valid"] == 1
    assert out["improving"] is None


def test_report_with_a_baseline_and_no_direction_raises():
    with pytest.raises(ValueError):
        run_report(all_verdicts(), parent_score=1.0)
    with pytest.raises(ValueError):
        verdicts = all_verdicts()
        verdicts[0]["baseline"] = 1.0
        run_report(verdicts)


def test_report_without_a_baseline_needs_no_direction():
    out = run_report(all_verdicts())

    assert out["summary"]["improving"] is None
    assert out["direction"] is None
    assert out["margin"] == 0


def test_report_records_margin_and_direction_and_passes_them_through():
    verdicts = all_verdicts()
    verdicts[0]["baseline"] = 1.0

    out = run_report(verdicts, parent_score=1.0, direction="-", margin=0.25)

    assert out["margin"] == 0.25
    assert out["direction"] == "-"
    assert out["summary"] == verify.summarise(
        verdicts, parent_score=1.0, direction="-", margin=0.25
    )


def test_report_refuses_an_invalid_margin():
    with pytest.raises(ValueError):
        run_report(all_verdicts(), parent_score=1.0, direction="-", margin=-1.0)


def test_cli_requires_direction_when_parent_score_is_given(files):
    proc, out = run_verify(files, all_verdicts(), extra=["--parent-score", "1.0"])

    assert proc.returncode == 2
    assert "Traceback" not in proc.stderr
    assert "direction" in proc.stderr
    assert not out.exists()


def test_cli_requires_direction_when_a_verdict_carries_a_baseline(files):
    verdicts = all_verdicts()
    verdicts[0]["baseline"] = 1.0

    proc, out = run_verify(files, verdicts)

    assert proc.returncode == 2
    assert "Traceback" not in proc.stderr
    assert "direction" in proc.stderr
    assert not out.exists()


def test_cli_needs_no_direction_without_a_baseline(files):
    proc, out = run_verify(files, all_verdicts())

    assert_ok(proc)
    data = json.loads(out.read_text())
    assert data["direction"] is None
    assert data["summary"]["improving"] is None


def test_cli_uses_per_verdict_baselines_and_records_margin_and_direction(files):
    verdicts = all_verdicts()
    for i, v in enumerate(verdicts):
        v["score"] = 150
        v["baseline"] = 100 if i < 5 else 200
    extra = ["--direction", "+", "--margin", "0.25"]

    proc, out = run_verify(files, verdicts, extra=extra)

    assert_ok(proc)
    data = json.loads(out.read_text())
    assert data["direction"] == "+"
    assert data["margin"] == 0.25
    assert data["summary"]["improving"] == 5  # 150 > 125 for the five at 100 only


def test_cli_margin_defaults_to_zero(files):
    proc, out = run_verify(files, all_verdicts(), extra=["--parent-score", "1", "--direction", "-"])

    assert_ok(proc)
    assert json.loads(out.read_text())["margin"] == 0


@pytest.mark.parametrize("margin", ["-0.1", "nan", "inf"])
def test_cli_refuses_an_invalid_margin(files, margin):
    extra = ["--parent-score", "1", "--direction", "-", f"--margin={margin}"]

    proc, out = run_verify(files, all_verdicts(), extra=extra)

    assert_refused(proc)
    assert not out.exists()


# --------------------------------------------------------------------------
# ruling 7: lower_bound at scale, against independent values
# --------------------------------------------------------------------------


def log_tail(k, n, p):
    """log P(X >= k) for X ~ Binomial(n, p), in log space."""
    base = math.log(p), math.log1p(-p)
    terms = [
        math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
        + i * base[0] + (n - i) * base[1]
        for i in range(k, n + 1)
    ]
    top = max(terms)
    return top + math.log(sum(math.exp(t - top) for t in terms))


def solve_bound(k, n):
    """The p with P(X >= k) = 0.05, found by bisection on the log tail."""
    target = math.log(0.05)
    low, high = 0.0, 1.0
    for _ in range(80):
        mid = (low + high) / 2
        if log_tail(k, n, mid) < target:
            low = mid
        else:
            high = mid
    return (low + high) / 2


@pytest.mark.parametrize("n", [2000, 100000])
def test_lower_bound_one_success_closed_form_at_scale(n):
    assert verify.lower_bound(1, n) == pytest.approx(1 - 0.95 ** (1 / n), abs=TOL)


def test_lower_bound_all_successes_closed_form_at_100000():
    assert verify.lower_bound(100000, 100000) == pytest.approx(0.05 ** (1 / 100000), abs=TOL)


@pytest.mark.parametrize("k, n", [(600, 1100), (1000, 2000)])
def test_lower_bound_matches_the_defining_equation_at_scale(k, n):
    got = verify.lower_bound(k, n)

    assert got == pytest.approx(solve_bound(k, n), abs=TOL)
    assert 0 < got < k / n


def test_the_independent_solver_agrees_with_the_closed_forms():
    # Guards the test helper itself: k = 1 and k = n have closed forms.
    assert solve_bound(1, 50) == pytest.approx(1 - 0.95 ** (1 / 50), abs=TOL)
    assert solve_bound(50, 50) == pytest.approx(0.05 ** (1 / 50), abs=TOL)


# --------------------------------------------------------------------------
# ruling 8: only int is an integer
# --------------------------------------------------------------------------


@pytest.mark.parametrize("k, n", [(True, 5), (1.0, 5), (1, 5.0), (1, True), (False, 5)])
def test_lower_bound_refuses_bool_and_float_counts(k, n):
    with pytest.raises(ValueError):
        verify.lower_bound(k, n)
