"""edits/report.py (contract section 8, E-report).

Verdict lists are built by hand so the rates and the paired difference can be
worked out in the comments. Bootstrap cases are chosen so the interval does not
depend on the random draws (all paired differences equal), or so a bound is
overwhelmingly likely under any seed.
"""

from __future__ import annotations

import pytest

from edits import report

VERDICTS = [
    "request_failed",
    "unchanged",
    "no_site",
    "build_failed",
    "check_failed",
    "valid",
]


def result(site, verdict, matches_real=False):
    return {
        "site": site,
        "verdict": verdict,
        "build_seconds": None,
        "check_seconds": None,
        "score": None,
        "matches_real": matches_real,
    }


def arm(valid_flags, prefix="s"):
    """One arm: a valid verdict where the flag is 1, build_failed where it is 0."""
    return [
        result(f"{prefix}{i}", "valid" if flag else "build_failed")
        for i, flag in enumerate(valid_flags)
    ]


def sites_of(results):
    return [r["site"] for r in results]


# --------------------------------------------------------------------------
# rates
# --------------------------------------------------------------------------


def test_rates_counts_and_three_rates_on_a_hand_built_list():
    verdicts = [
        result("a", "valid", matches_real=True),
        result("b", "valid"),
        result("c", "valid"),
        result("d", "unchanged", matches_real=True),
        result("e", "unchanged"),
        result("f", "no_site"),
        result("g", "build_failed"),
        result("h", "check_failed"),
    ]

    got = report.rates(verdicts)

    # n = 8. valid 3, unchanged 2, no_site 1, build_failed 1, check_failed 1.
    # valid_rate 3/8 = 0.375, unchanged_rate 2/8 = 0.25, match_rate 2/8 = 0.25
    # (matches_real is counted over all sites, whatever the verdict).
    assert got["n"] == 8
    assert got["valid"] == 3
    assert got["unchanged"] == 2
    assert got["no_site"] == 1
    assert got["build_failed"] == 1
    assert got["check_failed"] == 1
    assert got["request_failed"] == 0
    assert got["valid_rate"] == 0.375
    assert got["unchanged_rate"] == 0.25
    assert got["match_rate"] == 0.25


def test_rates_has_all_six_verdict_keys_even_at_zero():
    got = report.rates([result("a", "valid"), result("b", "valid")])

    for verdict in VERDICTS:
        assert verdict in got
    assert got["valid"] == 2
    assert [got[v] for v in VERDICTS if v != "valid"] == [0, 0, 0, 0, 0]
    assert got["valid_rate"] == 1.0
    assert got["unchanged_rate"] == 0.0
    assert got["match_rate"] == 0.0


def test_rates_has_exactly_the_documented_keys():
    got = report.rates([result("a", "valid")])
    assert set(got) == {"n", *VERDICTS, "valid_rate", "unchanged_rate", "match_rate"}


def test_rates_match_rate_counts_every_verdict():
    verdicts = [
        result("a", "request_failed", matches_real=False),
        result("b", "build_failed", matches_real=True),
        result("c", "no_site", matches_real=True),
        result("d", "valid", matches_real=True),
    ]
    # 3 of 4.
    assert report.rates(verdicts)["match_rate"] == 0.75


# --------------------------------------------------------------------------
# paired_difference
# --------------------------------------------------------------------------


def test_difference_is_tuned_minus_base_valid_rate():
    base = arm([1, 0, 0, 0])  # 1/4
    tuned = arm([1, 1, 1, 0])  # 3/4

    got = report.paired_difference(base, tuned, resamples=200)

    assert got["difference"] == 0.5
    assert got["n"] == 4


def test_the_result_has_the_documented_keys():
    got = report.paired_difference(arm([0, 1]), arm([1, 1]), resamples=50)
    assert set(got) == {"difference", "low", "high", "n", "passes"}


def test_when_every_paired_difference_is_equal_the_interval_collapses_to_it():
    base = arm([0, 0, 0, 0, 0])
    tuned = arm([1, 1, 1, 1, 1])

    got = report.paired_difference(base, tuned, resamples=300)

    # Each site has d = 1, so every resample averages to 1.
    assert (got["difference"], got["low"], got["high"]) == (1.0, 1.0, 1.0)
    assert got["passes"] is True
    assert got["n"] == 5


def test_equal_arms_give_a_zero_interval_and_fail():
    flags = [1, 0, 1, 0, 0, 1]
    got = report.paired_difference(arm(flags), arm(flags), resamples=300)

    # Every d_i is 0.
    assert (got["difference"], got["low"], got["high"]) == (0.0, 0.0, 0.0)
    assert got["passes"] is False


def test_a_tuned_arm_worse_than_base_has_a_negative_difference_and_fails():
    got = report.paired_difference(arm([1, 1, 1, 1]), arm([0, 0, 0, 0]), resamples=100)

    assert got["difference"] == -1.0
    assert got["high"] == -1.0 and got["low"] == -1.0
    assert got["passes"] is False


def test_the_interval_uses_nearest_rank_percentiles_of_the_resampled_difference():
    # Two sites; d = [1, 0]. A resample of two site indexes has mean 0, 0.5 or 1.
    # With 40 resamples the 2.5th percentile is the 1st smallest (ceil(0.025 *
    # 40) = 1) and the 97.5th is the 39th smallest (ceil(0.975 * 40) = 39).
    # Both ends are values taken by some resample, never in between. Each
    # all-zero resample has probability 1/4, so the minimum is 0 with
    # overwhelming probability; the 39th smallest is 1.0 unless fewer than two
    # of 40 resamples are all-one, also overwhelmingly unlikely.
    got = report.paired_difference(arm([0, 1]), arm([1, 1]), resamples=40)

    assert got["difference"] == 0.5
    assert got["low"] == 0.0
    assert got["high"] == 1.0
    assert got["low"] in (0.0, 0.5, 1.0) and got["high"] in (0.0, 0.5, 1.0)


def test_the_same_seed_gives_the_same_interval_twice():
    base = arm([0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1])
    tuned = arm([1, 1, 0, 1, 1, 1, 0, 1, 1, 0, 1, 1])

    one = report.paired_difference(base, tuned, resamples=500, seed=7)
    two = report.paired_difference(base, tuned, resamples=500, seed=7)

    assert one == two


def test_the_default_seed_is_zero():
    base = arm([0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1])
    tuned = arm([1, 1, 0, 1, 1, 1, 0, 1, 1, 0, 1, 1])

    assert report.paired_difference(base, tuned, resamples=500) == report.paired_difference(
        base, tuned, resamples=500, seed=0
    )


def test_the_interval_brackets_the_difference_on_a_mixed_case():
    base = arm([0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1])
    tuned = arm([1, 1, 0, 1, 1, 1, 0, 1, 1, 0, 1, 1])

    got = report.paired_difference(base, tuned, resamples=2000, seed=3)

    # base 4/12, tuned 9/12: difference 5/12.
    assert got["difference"] == pytest.approx(5 / 12)
    assert got["low"] <= got["difference"] <= got["high"]
    assert -1.0 <= got["low"] and got["high"] <= 1.0


# --- the pass rule, one condition at a time -------------------------------


def test_difference_at_least_ten_points_but_interval_touching_zero_fails():
    # Ten sites, tuned valid on the first and base valid on none. d = [1, 0 x 9].
    # difference = 1/10 - 0/10 = 0.1, which meets the 0.10 bar.
    # A resample has no copy of site 0 with probability 0.9 ** 10 = 0.349, far
    # above 2.5%, so the 2.5th percentile is 0 and the interval does not exclude zero.
    base = arm([0] * 10)
    tuned = arm([1] + [0] * 9)

    got = report.paired_difference(base, tuned, resamples=1000)

    assert got["difference"] == pytest.approx(0.1)
    assert got["difference"] >= 0.10
    assert got["low"] == 0.0
    assert got["passes"] is False


def test_interval_above_zero_but_difference_under_ten_points_fails():
    # 1000 sites; tuned valid on 50, base on none. d has 50 ones.
    # difference = 0.05 < 0.10. The mean of a resample has standard deviation
    # sqrt(0.05 * 0.95 / 1000) = 0.0069, so the 2.5th percentile is about 0.036,
    # well above zero: the interval excludes zero but the 10 point bar is missed.
    base = arm([0] * 1000)
    tuned = arm([1] * 50 + [0] * 950)

    got = report.paired_difference(base, tuned, resamples=200)

    assert got["difference"] == pytest.approx(0.05)
    assert got["low"] > 0
    assert got["passes"] is False


def test_both_conditions_met_passes():
    # 100 sites; tuned valid on 30, base on none. difference 0.3, standard
    # deviation of a resample mean sqrt(0.3 * 0.7 / 100) = 0.046, so the lower
    # end is about 0.21.
    base = arm([0] * 100)
    tuned = arm([1] * 30 + [0] * 70)

    got = report.paired_difference(base, tuned, resamples=500)

    assert got["difference"] == pytest.approx(0.3)
    assert got["low"] > 0
    assert got["passes"] is True


def test_a_difference_of_exactly_ten_points_meets_the_bar():
    # 100 sites; tuned valid on 10, base on none: difference 10/100 - 0/100 = 0.1.
    # Resample mean sd = sqrt(0.1 * 0.9 / 100) = 0.03; the lower end is about 0.04 > 0.
    base = arm([0] * 100)
    tuned = arm([1] * 10 + [0] * 90)

    got = report.paired_difference(base, tuned, resamples=1000)

    assert got["difference"] >= 0.10
    assert got["low"] > 0
    assert got["passes"] is True


def test_the_pairs_are_formed_by_site_position_not_by_valid_site():
    # Base valid on sites 0..29, tuned valid on sites 70..99: they are disjoint,
    # but the per-site differences are still +1 on 30 sites and -1 on 30 sites.
    # difference = 30/100 - 30/100 = 0.
    base = arm([1] * 30 + [0] * 70)
    tuned = arm([0] * 70 + [1] * 30)

    got = report.paired_difference(base, tuned, resamples=300)

    assert got["difference"] == 0.0
    assert got["passes"] is False


# --- mismatched sites ------------------------------------------------------


def test_different_site_values_raise_value_error():
    base = arm([0, 1], prefix="a")
    tuned = arm([1, 1], prefix="b")

    with pytest.raises(ValueError):
        report.paired_difference(base, tuned, resamples=10)


def test_the_same_sites_in_another_order_raise_value_error():
    base = arm([0, 1, 0])
    tuned = list(reversed(arm([1, 1, 1])))

    with pytest.raises(ValueError):
        report.paired_difference(base, tuned, resamples=10)


def test_different_lengths_raise_value_error():
    with pytest.raises(ValueError):
        report.paired_difference(arm([0, 1, 0]), arm([1, 1]), resamples=10)


# --------------------------------------------------------------------------
# build (the Markdown report)
# --------------------------------------------------------------------------


def result_lines(text):
    return [line for line in text.splitlines() if line.startswith("Result:")]


def test_build_a_passing_comparison_ends_in_result_pass():
    text = report.build(arm([0] * 100), arm([1] * 30 + [0] * 70))

    assert isinstance(text, str)
    assert result_lines(text) == ["Result: PASS"]


def test_build_a_failing_comparison_says_result_fail():
    flags = [1, 0, 1, 0, 0, 1]

    text = report.build(arm(flags), arm(flags))

    assert result_lines(text) == ["Result: FAIL"]


def test_build_is_deterministic():
    base = arm([0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1])
    tuned = arm([1, 1, 0, 1, 1, 1, 0, 1, 1, 0, 1, 1])

    assert report.build(base, tuned) == report.build(base, tuned)


def test_build_with_mismatched_sites_raises_value_error():
    with pytest.raises(ValueError):
        report.build(arm([0, 1], prefix="a"), arm([1, 1], prefix="b"))


# --------------------------------------------------------------------------
# the pass rule at exactly ten points (float edge)
# --------------------------------------------------------------------------


def nested_arms(n, base_valid, extra_tuned):
    """Base valid on the first base_valid sites; tuned valid on those plus the
    next extra_tuned sites. The per-site difference is 0 or +1, never negative."""
    base = [1] * base_valid + [0] * (n - base_valid)
    tuned = [1] * (base_valid + extra_tuned) + [0] * (n - base_valid - extra_tuned)
    return arm(base), arm(tuned)


def test_exactly_ten_points_passes_at_60_sites():
    # 12 vs 18 of 60: difference 0.10 in exact arithmetic (18/60 - 12/60 is
    # 0.09999999999999998 in floats). Six sites have d = +1, the rest 0, none
    # negative, so every resample's difference is >= 0. A resample has no copy
    # of any of the six with probability (54/60) ** 60 = 0.0018, far under 2.5%,
    # so the 2.5th percentile is positive.
    base, tuned = nested_arms(60, 12, 6)

    got = report.paired_difference(base, tuned)

    assert got["difference"] == pytest.approx(0.10, abs=1e-12)
    assert got["low"] > 0
    assert got["passes"] is True


def test_exactly_ten_points_passes_at_50_sites():
    # 10 vs 15 of 50. Five positive sites; P(no copy of any) = 0.9 ** 50 = 0.005.
    base, tuned = nested_arms(50, 10, 5)

    got = report.paired_difference(base, tuned)

    assert got["difference"] == pytest.approx(0.10, abs=1e-12)
    assert got["low"] > 0
    assert got["passes"] is True


def test_exactly_ten_points_passes_at_40_sites():
    # 8 vs 12 of 40. Four positive sites; P(no copy of any) = 0.9 ** 40 = 0.0148,
    # under 2.5%, so the 2.5th percentile is positive (10,000 resamples: the
    # count of all-zero resamples is about 148 with sd about 12, nowhere near 250).
    base, tuned = nested_arms(40, 8, 4)

    got = report.paired_difference(base, tuned)

    assert got["difference"] == pytest.approx(0.10, abs=1e-12)
    assert got["low"] > 0
    assert got["passes"] is True


def test_exactly_ten_points_at_20_sites_has_the_right_difference():
    # 4 vs 6 of 20. Two positive sites; P(no copy of either) = 0.9 ** 20 = 0.12,
    # above 2.5%, so the low bound is 0 and the pass rule fails on its second
    # condition. Only the difference is asserted: it must be 0.10 up to float error.
    base, tuned = nested_arms(20, 4, 2)

    got = report.paired_difference(base, tuned)

    assert got["difference"] == pytest.approx(0.10, abs=1e-12)
    assert got["low"] == 0.0
    assert got["passes"] is False


def test_nine_and_a_third_points_does_not_pass_at_60_sites():
    # 12 vs 17 of 60: five more sites, difference 0.0833 < 0.10, even though
    # the interval low is above 0.
    base, tuned = nested_arms(60, 12, 5)

    got = report.paired_difference(base, tuned)

    assert got["difference"] == pytest.approx(5 / 60, abs=1e-12)
    assert got["low"] > 0
    assert got["passes"] is False


# --------------------------------------------------------------------------
# the interval against an independent reference
# --------------------------------------------------------------------------


def reference_interval(per_site, per_mille_low, per_mille_high, resamples, seed):
    """Independent nearest-rank bootstrap on integer sums.

    The contract names random.Random(seed) and resampling with replacement but
    not the draw call; this pins the shipped one: n calls of rng.randrange(n)
    per resample, in order. Means are compared as integer sums (same n).
    """
    import random

    n = len(per_site)
    rng = random.Random(seed)
    sums = []
    for _ in range(resamples):
        total = 0
        for _ in range(n):
            total += per_site[rng.randrange(n)]
        sums.append(total)
    sums.sort()

    def pick(per_mille):
        rank = (per_mille * resamples + 999) // 1000  # ceil
        return sums[max(1, rank) - 1] / n

    return pick(per_mille_low), pick(per_mille_high)


def interleaved_case():
    """60 sites: 13 tuned-only, 5 base-only, 10 both, 32 neither, interleaved
    by a fixed pattern of kinds (not grouped)."""
    kinds = (
        ["t"] * 13 + ["b"] * 5 + ["both"] * 10 + ["none"] * 32
    )
    order = sorted(range(60), key=lambda i: (i * 37) % 60)  # a fixed permutation of 0..59
    placed = [kinds[i] for i in order]
    base_flags = [1 if k in ("b", "both") else 0 for k in placed]
    tuned_flags = [1 if k in ("t", "both") else 0 for k in placed]
    return base_flags, tuned_flags


def test_the_interleaved_case_is_not_grouped():
    base_flags, tuned_flags = interleaved_case()
    per_site = [t - b for b, t in zip(base_flags, tuned_flags)]
    assert (sum(base_flags), sum(tuned_flags), len(per_site)) == (15, 23, 60)
    assert per_site.count(1) == 13 and per_site.count(-1) == 5
    first_pos = per_site.index(1)
    last_pos = len(per_site) - 1 - per_site[::-1].index(1)
    assert -1 in per_site[first_pos:last_pos]


def test_the_interval_matches_the_independent_reference():
    base_flags, tuned_flags = interleaved_case()
    per_site = [t - b for b, t in zip(base_flags, tuned_flags)]

    got = report.paired_difference(
        arm(base_flags), arm(tuned_flags), resamples=10000, seed=0
    )

    low, high = reference_interval(per_site, 25, 975, 10000, 0)
    assert got["low"] == low
    assert got["high"] == high
    assert got["difference"] == pytest.approx(8 / 60)


def test_a_90_percent_interval_would_differ_from_the_shipped_low():
    base_flags, tuned_flags = interleaved_case()
    per_site = [t - b for b, t in zip(base_flags, tuned_flags)]

    got = report.paired_difference(
        arm(base_flags), arm(tuned_flags), resamples=10000, seed=0
    )

    low90, high90 = reference_interval(per_site, 50, 950, 10000, 0)
    assert low90 != got["low"]
    assert high90 != got["high"]


def test_losing_the_pairing_would_change_the_shipped_low():
    base_flags, tuned_flags = interleaved_case()

    got = report.paired_difference(
        arm(base_flags), arm(tuned_flags), resamples=10000, seed=0
    )

    # Unpaired: sort each arm's 0/1 list, then difference index by index.
    unpaired = [t - b for b, t in zip(sorted(base_flags), sorted(tuned_flags))]
    low_unpaired, high_unpaired = reference_interval(unpaired, 25, 975, 10000, 0)
    assert low_unpaired != got["low"]
    assert high_unpaired != got["high"]
