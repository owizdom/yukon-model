"""edits/split.py (contract T2: after, draw, assert_clean, LeakError).

Synthetic sites and ledgers only. Times are ISO-8601 UTC strings compared as
strings: site i was promoted at 2026-12-<i>T12:00:00Z, so with
SINCE = 2026-12-06T12:00:00Z the sites 7 to 12 are later, site 6 is equal
(not later) and sites 1 to 5 are earlier.
"""

from __future__ import annotations

import random

import pytest

from edits import split

SINCE = "2026-12-06T12:00:00Z"


def make_site(i, submission=None):
    return {
        "site": f"x{i:02d}:0",
        "submission": submission or f"sub{i:02d}",
        "commit": f"c{i:02d}",
        "path": "a.py",
        "before": f"before {i}",
        "real_after": f"after {i}",
        "user": f"@ a.py\nbefore {i}",
    }


def make_ledger(numbers):
    return {f"sub{i:02d}": f"2026-12-{i:02d}T12:00:00Z" for i in numbers}


SITES = [make_site(i) for i in range(1, 13)]
LEDGER = make_ledger(range(1, 13))


def ids(sites):
    return [s["site"] for s in sites]


# --------------------------------------------------------------------------
# LeakError
# --------------------------------------------------------------------------


def test_leak_error_is_a_value_error_subclass():
    assert issubclass(split.LeakError, ValueError)


# --------------------------------------------------------------------------
# after
# --------------------------------------------------------------------------


def test_after_keeps_only_sites_strictly_later_than_since():
    got = split.after(SITES, LEDGER, SINCE)

    assert ids(got) == [f"x{i:02d}:0" for i in range(7, 13)]


def test_after_treats_a_time_equal_to_since_as_not_later():
    got = split.after([make_site(6)], make_ledger([6]), SINCE)

    assert got == []


def test_after_one_second_later_is_later():
    ledger = {"sub06": "2026-12-06T12:00:01Z"}

    assert ids(split.after([make_site(6)], ledger, SINCE)) == ["x06:0"]


def test_after_one_second_earlier_is_not_later():
    ledger = {"sub06": "2026-12-06T11:59:59Z"}

    assert split.after([make_site(6)], ledger, SINCE) == []


def test_after_keeps_input_order():
    shuffled = [SITES[i] for i in (11, 7, 9, 0, 8, 10, 3)]

    got = split.after(shuffled, LEDGER, SINCE)

    assert ids(got) == ["x12:0", "x08:0", "x10:0", "x09:0", "x11:0"]


def test_after_returns_the_site_dicts_unchanged():
    got = split.after(SITES, LEDGER, SINCE)

    assert got == SITES[6:]


def test_after_keeps_every_site_of_a_later_submission():
    sites = [make_site(1, "sub09"), make_site(2, "sub09"), make_site(3, "sub02")]

    got = split.after(sites, make_ledger([9, 2]), SINCE)

    assert ids(got) == ["x01:0", "x02:0"]


def test_after_raises_leak_error_naming_a_site_missing_from_the_ledger():
    ledger = make_ledger(range(1, 13))
    del ledger["sub09"]

    with pytest.raises(split.LeakError) as caught:
        split.after(SITES, ledger, SINCE)

    assert "x09:0" in str(caught.value)


def test_after_raises_even_when_the_missing_site_would_be_early():
    ledger = make_ledger(range(1, 13))
    del ledger["sub02"]

    with pytest.raises(split.LeakError) as caught:
        split.after(SITES, ledger, SINCE)

    assert "x02:0" in str(caught.value)


def test_after_on_no_sites_is_empty():
    assert split.after([], LEDGER, SINCE) == []


# --------------------------------------------------------------------------
# draw
# --------------------------------------------------------------------------


def test_draw_matches_random_sample_of_the_sorted_sites():
    shuffled = [SITES[i] for i in (5, 11, 0, 7, 3, 9, 1, 10, 2, 8, 4, 6)]
    expected = random.Random(7).sample(sorted(SITES, key=lambda s: s["site"]), 5)

    assert split.draw(shuffled, 5, 7) == expected


def test_draw_gives_the_same_list_for_the_inputs_in_any_order():
    a = list(SITES)
    b = list(reversed(SITES))
    c = [SITES[i] for i in (4, 8, 1, 11, 0, 6, 2, 10, 3, 9, 5, 7)]

    one = split.draw(a, 6, 3)

    assert split.draw(b, 6, 3) == one
    assert split.draw(c, 6, 3) == one


def test_draw_is_stable_for_a_seed_and_returns_n_distinct_sites():
    one = split.draw(SITES, 6, 11)
    two = split.draw(SITES, 6, 11)

    assert one == two
    assert len(one) == 6
    assert len(set(ids(one))) == 6
    assert set(ids(one)) <= set(ids(SITES))


def test_draw_depends_on_the_seed():
    by_seed = {seed: ids(split.draw(SITES, 6, seed)) for seed in range(10)}

    assert len({tuple(v) for v in by_seed.values()}) > 1


def test_draw_returns_the_drawn_order_not_the_sorted_order():
    sorted_sites = sorted(SITES, key=lambda s: s["site"])
    expected = random.Random(1).sample(sorted_sites, 12)
    assert expected != sorted_sites  # the seed shuffles, so this tells the orders apart

    assert split.draw(SITES, 12, 1) == expected


def test_draw_does_not_mutate_its_input():
    sites = [SITES[i] for i in (3, 1, 2, 0)]
    before = list(sites)

    split.draw(sites, 2, 0)

    assert sites == before


def test_draw_with_fewer_sites_than_n_raises_value_error_saying_how_many():
    with pytest.raises(ValueError, match=r"\b3\b") as caught:
        split.draw(SITES[:3], 5, 0)

    assert not isinstance(caught.value, split.LeakError)


def test_draw_of_exactly_all_the_sites_is_allowed():
    got = split.draw(SITES[:4], 4, 0)

    assert sorted(ids(got)) == ids(SITES[:4])


# --------------------------------------------------------------------------
# assert_clean
# --------------------------------------------------------------------------


def test_assert_clean_returns_none_when_every_site_is_later():
    assert split.assert_clean(SITES[6:], LEDGER, SINCE) is None


def test_assert_clean_raises_for_a_site_before_since():
    with pytest.raises(split.LeakError) as caught:
        split.assert_clean(SITES[4:8], LEDGER, SINCE)

    assert "x05:0" in str(caught.value)


def test_assert_clean_raises_for_a_site_exactly_at_since():
    with pytest.raises(split.LeakError) as caught:
        split.assert_clean([make_site(6)], LEDGER, SINCE)

    assert "x06:0" in str(caught.value)


def test_assert_clean_raises_for_a_site_absent_from_the_ledger():
    sites = [make_site(8), make_site(99)]

    with pytest.raises(split.LeakError) as caught:
        split.assert_clean(sites, LEDGER, SINCE)

    assert "x99:0" in str(caught.value)


def test_assert_clean_lists_every_offending_site():
    sites = [make_site(1), make_site(6), make_site(8), make_site(50), make_site(51), make_site(12)]

    with pytest.raises(split.LeakError) as caught:
        split.assert_clean(sites, LEDGER, SINCE)

    message = str(caught.value)
    for offender in ("x01:0", "x06:0", "x50:0", "x51:0"):
        assert offender in message
    for fine in ("x08:0", "x12:0"):
        assert fine not in message


def test_assert_clean_accepts_no_sites():
    assert split.assert_clean([], LEDGER, SINCE) is None
