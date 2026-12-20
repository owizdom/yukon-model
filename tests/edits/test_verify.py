"""edits/verify.py (contract T2: lower_bound, summarise, report).

lower_bound is pinned three ways so no mutant slips through: the closed-form
anchors, hand-checked numbers from a bisection on the binomial tail written
here in exact integer binomials (a 90 percent or a two-sided 95 percent
interval gives different numbers), and the defining equation
P(X >= k | p = bound) = 0.05 evaluated by this file, not by the code under test.
"""

from __future__ import annotations

import hashlib
from math import comb

import pytest

from edits import split, verify

SINCE = "2026-12-06T12:00:00Z"
TOL = 1e-9


def tail(k, n, p):
    return sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1))


# --------------------------------------------------------------------------
# lower_bound
# --------------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 2, 5, 10, 20, 60, 100])
def test_lower_bound_all_successes_anchor(n):
    assert verify.lower_bound(n, n) == pytest.approx(0.05 ** (1 / n), abs=TOL)


@pytest.mark.parametrize("n", [1, 2, 5, 10, 20, 60, 100])
def test_lower_bound_one_success_anchor(n):
    assert verify.lower_bound(1, n) == pytest.approx(1 - 0.95 ** (1 / n), abs=TOL)


def test_lower_bound_one_of_sixty_is_the_named_anchor():
    assert verify.lower_bound(1, 60) == pytest.approx(1 - 0.95 ** (1 / 60), abs=TOL)
    assert verify.lower_bound(1, 60) == pytest.approx(0.0008545229269, abs=TOL)


@pytest.mark.parametrize(
    "k, n, expected",
    [
        (1, 60, 0.0008545229269492081),
        (2, 10, 0.03677143788746507),
        (3, 10, 0.0872644339141503),
        (5, 20, 0.10408083591013606),
        (10, 60, 0.09330693270523631),
        (30, 60, 0.38741096301586814),
        (59, 60, 0.9233600050654955),
    ],
)
def test_lower_bound_pinned_values_fix_the_level_and_the_one_sidedness(k, n, expected):
    # One-sided 95 percent. A 90 percent one-sided level is larger than these,
    # a two-sided 95 percent interval (97.5 percent one-sided) is smaller.
    assert verify.lower_bound(k, n) == pytest.approx(expected, abs=TOL)


@pytest.mark.parametrize("k, n", [(1, 10), (3, 10), (5, 20), (30, 60), (59, 60), (7, 7)])
def test_lower_bound_solves_the_defining_tail_equation(k, n):
    bound = verify.lower_bound(k, n)

    assert tail(k, n, bound) == pytest.approx(0.05, abs=1e-7)


@pytest.mark.parametrize("n", [0, 1, 7, 60])
def test_lower_bound_of_zero_successes_is_zero(n):
    assert verify.lower_bound(0, n) == 0.0


def test_lower_bound_of_no_trials_is_zero():
    assert verify.lower_bound(0, 0) == 0.0


def test_lower_bound_returns_a_float():
    assert isinstance(verify.lower_bound(3, 10), float)
    assert isinstance(verify.lower_bound(0, 10), float)


@pytest.mark.parametrize("n", [1, 2, 10, 60])
def test_lower_bound_is_strictly_increasing_in_k(n):
    values = [verify.lower_bound(k, n) for k in range(0, n + 1)]

    assert values[0] == 0.0
    for lower, higher in zip(values, values[1:]):
        assert lower < higher


@pytest.mark.parametrize("n", [1, 2, 10, 60])
def test_lower_bound_is_always_below_k_over_n_when_k_is_positive(n):
    for k in range(1, n + 1):
        assert verify.lower_bound(k, n) < k / n


def test_lower_bound_stays_in_the_unit_interval():
    for n in (1, 5, 60):
        for k in range(0, n + 1):
            assert 0.0 <= verify.lower_bound(k, n) < 1.0


@pytest.mark.parametrize(
    "k, n",
    [(2, 1), (61, 60), (-1, 10), (3, -5), (-1, -1)],
)
def test_lower_bound_rejects_k_above_n_and_negatives(k, n):
    with pytest.raises(ValueError):
        verify.lower_bound(k, n)


@pytest.mark.parametrize("k, n", [(1.5, 10), (3, 10.5), ("3", 10), (3, "10"), (None, 10)])
def test_lower_bound_rejects_non_integers(k, n):
    with pytest.raises(ValueError):
        verify.lower_bound(k, n)


# --------------------------------------------------------------------------
# summarise
# --------------------------------------------------------------------------


def verdict(site, kind="valid", score=None, matches=False):
    return {
        "site": site,
        "verdict": kind,
        "build_seconds": None,
        "check_seconds": None,
        "score": score,
        "matches_real": matches,
    }


# 10 verdicts: 5 valid (scores 0.9, 1.0, 1.1, 1.0, None), 2 matches.
MIXED = [
    verdict("a", "valid", 0.9, True),      # better than 1.0 when lower is better
    verdict("b", "valid", 1.0, False),     # equal to the parent: not improving
    verdict("c", "valid", 1.1, False),     # worse when lower is better
    verdict("d", "build_failed", 0.5, False),  # not valid: never improving
    verdict("e", "check_failed", None, True),
    verdict("f", "unchanged"),
    verdict("g", "no_site"),
    verdict("h", "request_failed"),
    verdict("i", "valid", None, False),    # valid with no score: not improving
    verdict("j", "valid", 0.99, False),    # better than 1.0
]


def test_summarise_counts_are_python_ints():
    out = verify.summarise(MIXED, parent_score=1.0, direction="-")

    for key in ("n", "valid", "improving", "matches"):
        assert type(out[key]) is int, key


def test_summarise_counts_valid_and_matches():
    out = verify.summarise(MIXED, parent_score=1.0, direction="-")

    assert out["n"] == 10
    assert out["valid"] == 5
    assert out["matches"] == 2


def test_summarise_rates_are_count_over_n():
    out = verify.summarise(MIXED, parent_score=1.0, direction="-")

    assert out["valid_rate"] == 5 / 10
    assert out["improving_rate"] == 2 / 10
    assert out["match_rate"] == 2 / 10


def test_summarise_lower_bounds_come_from_lower_bound_on_the_integer_counts():
    out = verify.summarise(MIXED, parent_score=1.0, direction="-")

    assert out["valid_low"] == verify.lower_bound(5, 10)
    assert out["improving_low"] == verify.lower_bound(2, 10)
    assert out["match_low"] == verify.lower_bound(2, 10)
    assert out["valid_low"] == pytest.approx(0.2224, abs=1e-3)


def test_summarise_improving_lower_is_better_is_strict_and_counts_valid_only():
    out = verify.summarise(MIXED, parent_score=1.0, direction="-")

    assert out["improving"] == 2  # a (0.9) and j (0.99); b equal, d not valid


def test_summarise_has_no_default_direction_when_a_baseline_is_in_play():
    # ruling 6: direction has no default; None with a baseline raises.
    with pytest.raises(ValueError):
        verify.summarise(MIXED, parent_score=1.0)


def test_summarise_improving_higher_is_better():
    out = verify.summarise(MIXED, parent_score=1.0, direction="+")

    assert out["improving"] == 1  # only c (1.1); b equal, d not valid


def test_summarise_equal_score_is_never_improving_in_either_direction():
    only_equal = [verdict("a", "valid", 1.0)]

    assert verify.summarise(only_equal, parent_score=1.0, direction="-")["improving"] == 0
    assert verify.summarise(only_equal, parent_score=1.0, direction="+")["improving"] == 0


def test_summarise_an_invalid_verdict_with_a_better_score_is_not_improving():
    out = verify.summarise([verdict("a", "build_failed", 0.1)], parent_score=1.0, direction="-")

    assert out["improving"] == 0


def test_summarise_parent_score_zero_is_a_real_parent_score():
    out = verify.summarise([verdict("a", "valid", -1.0)], parent_score=0, direction="-")

    assert out["improving"] == 1
    assert out["improving_rate"] == 1.0


def test_summarise_without_a_parent_score_the_improving_keys_are_none():
    out = verify.summarise(MIXED)

    assert out["improving"] is None
    assert out["improving_rate"] is None
    assert out["improving_low"] is None
    assert out["valid"] == 5
    assert out["valid_rate"] == 0.5
    assert out["match_rate"] == 0.2


def test_summarise_has_exactly_the_stated_keys():
    out = verify.summarise(MIXED, parent_score=1.0, direction="-")

    assert set(out) == {
        "n", "valid", "improving", "matches",
        "valid_rate", "improving_rate", "match_rate",
        "valid_low", "improving_low", "match_low",
    }


def test_summarise_unknown_direction_raises_value_error():
    with pytest.raises(ValueError):
        verify.summarise(MIXED, parent_score=1.0, direction="up")


def test_summarise_direction_is_ignored_when_no_baseline_is_in_play():
    # ruling 6: with no baseline in play direction is ignored.
    assert verify.summarise(MIXED, direction="x") == verify.summarise(MIXED)


def test_summarise_of_nothing_is_zero_counts_and_zero_rates():
    out = verify.summarise([], parent_score=1.0, direction="-")

    assert out["n"] == 0
    assert out["valid"] == 0
    assert out["improving"] == 0
    assert out["matches"] == 0
    assert out["valid_rate"] == 0.0
    assert out["improving_rate"] == 0.0
    assert out["match_rate"] == 0.0
    assert out["valid_low"] == 0.0
    assert out["match_low"] == 0.0


def test_summarise_of_nothing_without_a_parent_score_keeps_improving_none():
    out = verify.summarise([])

    assert out["improving"] is None
    assert out["n"] == 0
    assert out["valid_rate"] == 0.0


def test_summarise_the_sixty_site_floor_pins_the_interval():
    # 1 valid of 60 is the 0002 floor: the bound is the one-sided 95 percent one.
    verdicts = [verdict("s0", "valid", 1.0)] + [
        verdict(f"s{i}", "build_failed") for i in range(1, 60)
    ]

    out = verify.summarise(verdicts)

    assert out["valid"] == 1
    assert out["valid_rate"] == 1 / 60
    assert out["valid_low"] == pytest.approx(0.0008545229269, abs=TOL)


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------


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
N = 4
SEED = 5


def drawn_ids():
    return [s["site"] for s in split.draw(split.after(SITES, LEDGER, SINCE), N, SEED)]


def verdicts_for(site_ids):
    kinds = ["valid", "build_failed", "valid", "unchanged", "valid", "no_site"]
    return [
        verdict(site, kinds[i % len(kinds)], 0.9 if kinds[i % len(kinds)] == "valid" else None)
        for i, site in enumerate(site_ids)
    ]


def run_report(verdicts, **overrides):
    args = dict(
        verdicts=verdicts, sites=SITES, ledger=LEDGER, since=SINCE, n=N, seed=SEED, model="qwen-test"
    )
    args.update(overrides)
    return verify.report(**args)


def test_report_returns_the_stated_keys_and_values():
    verdicts = verdicts_for(drawn_ids())

    out = run_report(verdicts, parent_score=1.0, direction="-")

    # ruling 6: report records margin and direction next to model.
    assert set(out) == {
        "model", "since", "n", "seed", "sites_sha256", "summary", "margin", "direction",
    }
    assert out["model"] == "qwen-test"
    assert out["since"] == SINCE
    assert out["n"] == N
    assert out["seed"] == SEED
    assert out["summary"] == verify.summarise(verdicts, parent_score=1.0, direction="-")


def test_report_sites_sha256_is_the_sorted_ids_joined_by_newlines():
    ids = drawn_ids()
    expected = hashlib.sha256("\n".join(sorted(ids)).encode("utf-8")).hexdigest()

    out = run_report(verdicts_for(ids))

    assert out["sites_sha256"] == expected


def test_report_sites_sha256_does_not_depend_on_verdict_order():
    ids = drawn_ids()

    one = run_report(verdicts_for(ids))
    two = run_report(list(reversed(verdicts_for(ids))))

    assert one["sites_sha256"] == two["sites_sha256"]


def test_report_without_a_parent_score_leaves_improving_none():
    out = run_report(verdicts_for(drawn_ids()))

    assert out["summary"]["improving"] is None


def test_report_passes_direction_through_to_the_summary():
    verdicts = verdicts_for(drawn_ids())

    out = run_report(verdicts, parent_score=1.0, direction="+")

    assert out["summary"] == verify.summarise(verdicts, parent_score=1.0, direction="+")


def test_report_refuses_a_leaked_site_before_since_with_leak_error():
    ids = drawn_ids()
    leaked = ids[:-1] + ["x02:0"]  # promoted before SINCE

    with pytest.raises(split.LeakError) as caught:
        run_report(verdicts_for(leaked))

    assert "x02:0" in str(caught.value)


def test_report_refuses_a_site_exactly_at_since_with_leak_error():
    ids = drawn_ids()
    leaked = ids[:-1] + ["x06:0"]  # promoted exactly at SINCE

    with pytest.raises(split.LeakError):
        run_report(verdicts_for(leaked))


def test_report_refuses_a_site_absent_from_the_ledger_with_leak_error():
    ledger = dict(LEDGER)
    del ledger["sub12"]
    ids = drawn_ids()
    verdicts = verdicts_for(ids[:-1] + ["x12:0"])

    with pytest.raises(split.LeakError):
        run_report(verdicts, ledger=ledger)


def test_report_leak_check_precedes_the_mismatch_check():
    # Fewer verdicts than n AND a leaked site: the refusal is a LeakError.
    with pytest.raises(split.LeakError):
        run_report([verdict("x01:0", "valid", 0.5)])


def test_report_refuses_verdicts_that_are_not_the_drawn_set_with_value_error():
    eligible = [s["site"] for s in split.after(SITES, LEDGER, SINCE)]
    drawn = drawn_ids()
    other = next(s for s in eligible if s not in drawn)  # clean, later, but not drawn
    swapped = drawn[:-1] + [other]

    with pytest.raises(ValueError) as caught:
        run_report(verdicts_for(swapped))

    assert not isinstance(caught.value, split.LeakError)


def test_report_refuses_missing_verdicts_with_value_error():
    with pytest.raises(ValueError) as caught:
        run_report(verdicts_for(drawn_ids()[:-1]))

    assert not isinstance(caught.value, split.LeakError)


def test_report_refuses_extra_verdicts_with_value_error():
    eligible = [s["site"] for s in split.after(SITES, LEDGER, SINCE)]
    drawn = drawn_ids()
    extra = next(s for s in eligible if s not in drawn)

    with pytest.raises(ValueError) as caught:
        run_report(verdicts_for(drawn + [extra]))

    assert not isinstance(caught.value, split.LeakError)


def test_report_refuses_a_repeated_site_id_with_value_error():
    drawn = drawn_ids()
    repeated = drawn + [drawn[0]]  # same set as the draw, one id twice

    with pytest.raises(ValueError) as caught:
        run_report(verdicts_for(repeated))

    assert not isinstance(caught.value, split.LeakError)


def test_report_refuses_a_repeated_id_that_keeps_the_count_at_n():
    drawn = drawn_ids()
    repeated = [drawn[0]] + drawn[:-1]  # n verdicts, one id twice, one drawn id missing

    with pytest.raises(ValueError):
        run_report(verdicts_for(repeated))


def test_report_refuses_a_verdict_for_a_site_not_in_sites_with_value_error():
    drawn = drawn_ids()
    unknown = drawn[:-1] + ["nowhere:9"]

    with pytest.raises(ValueError) as caught:
        run_report(verdicts_for(unknown))

    assert not isinstance(caught.value, split.LeakError)


def test_report_accepts_the_verdicts_in_any_order():
    drawn = drawn_ids()

    out = run_report(verdicts_for(list(reversed(drawn))))

    assert out["n"] == N
    assert out["summary"]["n"] == N


def test_report_uses_the_given_n_and_seed_to_decide_the_drawn_set():
    # The draw for another seed is a different set, so these verdicts mismatch.
    other_seed = SEED + 1
    a = set(drawn_ids())
    b = {s["site"] for s in split.draw(split.after(SITES, LEDGER, SINCE), N, other_seed)}
    assert a != b

    with pytest.raises(ValueError):
        run_report(verdicts_for(sorted(a)), seed=other_seed)
