"""Times compare as instants, not strings (contract amendment of 2026-12-20).

Covers `split.after`, `split.assert_clean`, `verify.report` and the `draw` and
`verify` subcommands. Site ids (`x09:0`) and submission ids (`sub09`) differ on
purpose, so "names the submission" cannot pass by naming the site.
"""

from __future__ import annotations

import json

import pytest

from edits import split, verify
from tests.edits.helpers import run_edits

SINCE = "2026-12-06T12:00:00Z"
SINCE_FRAC = "2026-12-06T12:00:00.500Z"
DAY = "2026-12-06T"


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


def ids(sites):
    return [s["site"] for s in sites]


def one(when, since):
    """Is a single site with ledger time `when` later than `since`, per `after`?"""
    return bool(split.after([make_site(1)], {"sub01": when}, since))


# --------------------------------------------------------------------------
# after: instants, not strings
# --------------------------------------------------------------------------


def test_after_ms_half_a_second_before_a_fractionless_since_is_not_later():
    assert not one(DAY + "11:59:59.500Z", SINCE)


def test_after_ms_half_a_second_after_a_fractionless_since_is_later():
    # string order puts "00.500Z" before "00Z", so a string compare says not later
    assert one(DAY + "12:00:00.500Z", SINCE)


def test_after_fractionless_ledger_time_before_a_since_with_fraction_is_not_later():
    # string order puts "00Z" after "00.500Z"
    assert not one(DAY + "12:00:00Z", SINCE_FRAC)


def test_after_fractionless_ledger_time_after_a_since_with_fraction_is_later():
    assert one(DAY + "12:00:01Z", SINCE_FRAC)


def test_after_ledger_fraction_after_since_fraction_in_the_same_second_is_later():
    assert one(DAY + "12:00:00.750Z", SINCE_FRAC)


def test_after_ledger_fraction_before_since_fraction_in_the_same_second_is_not_later():
    assert not one(DAY + "12:00:00.250Z", SINCE_FRAC)


@pytest.mark.parametrize("since,when", [
    ("2026-12-06T00:00:00Z", "2026-12-06T00:00:00.000Z"),
    ("2026-12-06T00:00:00.000Z", "2026-12-06T00:00:00Z"),
    ("2026-12-06T12:00:00.5Z", "2026-12-06T12:00:00.500000Z"),
    ("2026-12-06T12:00:00.500Z", "2026-12-06T12:00:00.5Z"),
])
def test_after_equal_instants_written_differently_are_not_later(since, when):
    assert not one(when, since)


@pytest.mark.parametrize("digits", range(1, 7))
def test_after_fractions_of_1_to_6_digits_parse_and_order_correctly(digits):
    smallest = "0" * (digits - 1) + "1"
    zero = "0" * digits

    assert one(f"{DAY}12:00:00.{smallest}Z", SINCE)
    assert not one(f"{DAY}12:00:00.{zero}Z", SINCE)
    assert not one(f"{DAY}11:59:59.{'9' * digits}Z", SINCE)
    # as a since, too
    assert one(DAY + "12:00:01Z", f"{DAY}12:00:00.{'9' * digits}Z")
    assert not one(DAY + "12:00:00Z", f"{DAY}12:00:00.{smallest}Z")


def test_after_mixed_forms_keep_input_order_and_only_the_later_sites():
    sites = [make_site(i) for i in (4, 1, 3, 2)]
    ledger = {
        "sub01": DAY + "12:00:00.500Z",  # later
        "sub02": DAY + "11:59:59.999999Z",  # earlier
        "sub03": DAY + "12:00:00.000Z",  # equal
        "sub04": DAY + "12:00:00.000001Z",  # later
    }

    assert ids(split.after(sites, ledger, SINCE)) == ["x04:0", "x01:0"]


# --------------------------------------------------------------------------
# assert_clean: same instants
# --------------------------------------------------------------------------


def test_assert_clean_accepts_ms_after_a_fractionless_since():
    assert split.assert_clean([make_site(1)], {"sub01": DAY + "12:00:00.500Z"}, SINCE) is None


def test_assert_clean_refuses_ms_before_a_fractionless_since():
    with pytest.raises(split.LeakError) as caught:
        split.assert_clean([make_site(1)], {"sub01": DAY + "11:59:59.500Z"}, SINCE)

    assert "x01:0" in str(caught.value)


def test_assert_clean_refuses_a_fractionless_time_before_a_since_with_fraction():
    with pytest.raises(split.LeakError) as caught:
        split.assert_clean([make_site(1)], {"sub01": DAY + "12:00:00Z"}, SINCE_FRAC)

    assert "x01:0" in str(caught.value)


def test_assert_clean_accepts_a_fractionless_time_after_a_since_with_fraction():
    assert split.assert_clean([make_site(1)], {"sub01": DAY + "12:00:01Z"}, SINCE_FRAC) is None


@pytest.mark.parametrize("when", [DAY + "12:00:00.000Z", DAY + "12:00:00Z"])
def test_assert_clean_refuses_the_same_instant_in_either_spelling(when):
    since = DAY + "12:00:00Z" if when.endswith(".000Z") else DAY + "12:00:00.000Z"

    with pytest.raises(split.LeakError):
        split.assert_clean([make_site(1)], {"sub01": when}, since)


# --------------------------------------------------------------------------
# unparseable ledger times
# --------------------------------------------------------------------------

BAD_TIMES = [
    "2026-12-09",  # date only
    "2026-12-09T12:00:00",  # missing Z
    "2026-12-09T12:00:00+00:00",  # offset
    "",
    None,
    "2026-12-09T12:00:00.Z",  # empty fraction
    "2026-12-09T12:00:00.1234567Z",  # 7 digits
]


@pytest.fixture(params=BAD_TIMES, ids=lambda v: repr(v))
def bad_time(request):
    return request.param


def test_after_raises_value_error_naming_the_submission_for_an_unparseable_time(bad_time):
    sites = [make_site(8), make_site(9)]
    ledger = {"sub08": DAY + "13:00:00Z", "sub09": bad_time}

    with pytest.raises(ValueError, match="sub09"):
        split.after(sites, ledger, SINCE)


def test_assert_clean_raises_value_error_naming_the_submission_for_an_unparseable_time(bad_time):
    sites = [make_site(8), make_site(9)]
    ledger = {"sub08": DAY + "13:00:00Z", "sub09": bad_time}

    with pytest.raises(ValueError, match="sub09"):
        split.assert_clean(sites, ledger, SINCE)


def test_after_an_unparseable_time_on_an_otherwise_early_site_still_raises(bad_time):
    with pytest.raises(ValueError, match="sub01"):
        split.after([make_site(1)], {"sub01": bad_time}, SINCE)


# --------------------------------------------------------------------------
# verify.report
# --------------------------------------------------------------------------


def verdict(site):
    return {"site": site, "verdict": "valid", "score": 1.0, "matches_real": False}


def report(ledger, since, site_numbers=(1, 2, 3), verdict_numbers=None, n=None):
    sites = [make_site(i) for i in site_numbers]
    named = verdict_numbers if verdict_numbers is not None else site_numbers
    return verify.report(
        [verdict(f"x{i:02d}:0") for i in named],
        sites, ledger, since, n if n is not None else len(named), 0, "m",
    )


def test_report_accepts_ms_after_a_fractionless_since():
    ledger = {
        "sub01": DAY + "12:00:00.500Z",
        "sub02": DAY + "12:00:00.250Z",
        "sub03": DAY + "12:00:01Z",
    }

    out = report(ledger, SINCE)

    assert out["since"] == SINCE
    assert out["summary"]["n"] == 3


def test_report_refuses_a_fractionless_time_before_a_since_with_fraction():
    ledger = {
        "sub01": DAY + "12:00:00Z",  # half a second before the cutoff
        "sub02": DAY + "12:00:01Z",
        "sub03": DAY + "12:00:02Z",
    }

    with pytest.raises(split.LeakError) as caught:
        report(ledger, SINCE_FRAC)

    assert "x01:0" in str(caught.value)


def test_report_refuses_ms_before_a_fractionless_since():
    ledger = {
        "sub01": DAY + "11:59:59.500Z",
        "sub02": DAY + "12:00:01Z",
        "sub03": DAY + "12:00:02Z",
    }

    with pytest.raises(split.LeakError) as caught:
        report(ledger, SINCE)

    assert "x01:0" in str(caught.value)


def test_report_treats_equal_instants_as_a_leak():
    ledger = {
        "sub01": DAY + "12:00:00.000Z",
        "sub02": DAY + "12:00:01Z",
        "sub03": DAY + "12:00:02Z",
    }

    with pytest.raises(split.LeakError):
        report(ledger, SINCE)


def test_report_raises_value_error_naming_the_submission_for_an_unparseable_time(bad_time):
    ledger = {
        "sub01": DAY + "13:00:00Z",
        "sub02": DAY + "14:00:00Z",
        "sub03": bad_time,
    }

    with pytest.raises(ValueError, match="sub03"):
        report(ledger, SINCE)


def test_report_unparseable_time_on_a_site_no_verdict_names_still_raises(bad_time):
    ledger = {
        "sub01": DAY + "13:00:00Z",
        "sub02": DAY + "14:00:00Z",
        "sub03": bad_time,
    }

    with pytest.raises(ValueError, match="sub03"):
        report(ledger, SINCE, site_numbers=(1, 2, 3), verdict_numbers=(1, 2), n=2)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def write_inputs(tmp_path, ledger, numbers=(1, 2, 3, 4)):
    sites = tmp_path / "sites.jsonl"
    sites.write_text("".join(json.dumps(make_site(i)) + "\n" for i in numbers))
    led = tmp_path / "ledger.json"
    led.write_text(json.dumps(ledger))
    return sites, led


def run_draw(tmp_path, ledger, since, n, numbers=(1, 2, 3, 4)):
    sites, led = write_inputs(tmp_path, ledger, numbers)
    out = tmp_path / "drawn.jsonl"
    proc = run_edits(
        "draw", "--sites", sites, "--ledger", led, "--since", since,
        "--n", n, "--seed", 0, "--out", out,
    )
    return proc, out


def run_verify(tmp_path, ledger, since, verdict_ids, n, numbers=(1, 2, 3, 4)):
    sites, led = write_inputs(tmp_path, ledger, numbers)
    verdicts = tmp_path / "verdicts.jsonl"
    verdicts.write_text("".join(json.dumps(verdict(i)) + "\n" for i in verdict_ids))
    out = tmp_path / "report.json"
    proc = run_edits(
        "verify", "--verdicts", verdicts, "--sites", sites, "--ledger", led,
        "--since", since, "--n", n, "--seed", 0, "--model", "m", "--out", out,
    )
    return proc, out


MIXED_LEDGER = {
    "sub01": DAY + "12:00:00.500Z",  # later than a fractionless since
    "sub02": DAY + "11:59:59.500Z",  # earlier
    "sub03": DAY + "12:00:00.000Z",  # equal
    "sub04": DAY + "12:00:01.250Z",  # later
}


def test_cli_draw_picks_exactly_the_later_instants(tmp_path):
    proc, out = run_draw(tmp_path, MIXED_LEDGER, SINCE, 2)

    assert proc.returncode == 0, proc.stderr
    drawn = [json.loads(line)["site"] for line in out.read_text().splitlines()]
    assert sorted(drawn) == ["x01:0", "x04:0"]


def test_cli_draw_with_a_since_with_fraction_against_fractionless_times(tmp_path):
    ledger = {
        "sub01": DAY + "12:00:00Z",  # before
        "sub02": DAY + "12:00:01Z",  # after
        "sub03": DAY + "12:00:00.250Z",  # before
        "sub04": DAY + "12:00:00.750Z",  # after
    }

    proc, out = run_draw(tmp_path, ledger, SINCE_FRAC, 2)

    assert proc.returncode == 0, proc.stderr
    drawn = [json.loads(line)["site"] for line in out.read_text().splitlines()]
    assert sorted(drawn) == ["x02:0", "x04:0"]


def test_cli_draw_returns_2_and_writes_nothing_for_an_unparseable_time(tmp_path, bad_time):
    ledger = dict(MIXED_LEDGER, sub04=bad_time)

    proc, out = run_draw(tmp_path, ledger, SINCE, 1)

    assert proc.returncode == 2
    assert "usage:" not in proc.stderr
    assert "sub04" in proc.stderr
    assert not out.exists()


def test_cli_verify_accepts_ms_after_a_fractionless_since(tmp_path):
    proc, out = run_verify(tmp_path, MIXED_LEDGER, SINCE, ["x01:0", "x04:0"], 2)

    assert proc.returncode == 0, proc.stderr
    assert json.loads(out.read_text())["summary"]["n"] == 2


def test_cli_verify_refuses_a_leak_decided_by_the_fraction(tmp_path):
    ledger = dict(MIXED_LEDGER, sub01=DAY + "12:00:00Z")  # before SINCE_FRAC

    proc, out = run_verify(tmp_path, ledger, SINCE_FRAC, ["x01:0", "x04:0"], 2)

    assert proc.returncode == 2
    assert "usage:" not in proc.stderr
    assert "x01:0" in proc.stderr
    assert not out.exists()


def test_cli_verify_returns_2_and_writes_nothing_for_an_unparseable_time(tmp_path, bad_time):
    ledger = dict(MIXED_LEDGER, sub03=bad_time)

    proc, out = run_verify(tmp_path, ledger, SINCE, ["x01:0", "x04:0"], 2)

    assert proc.returncode == 2
    assert "usage:" not in proc.stderr
    assert "sub03" in proc.stderr
    assert not out.exists()
