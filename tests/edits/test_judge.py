"""edits/judge.py (contract sections 5 and 6, E-judge).

`build` and `check` are fakes that record their calls and read the file at the
moment they are called. Nothing is compiled and nothing is run.

The file under judgement is lib.py in a workdir in tmp_path:

    l1 \\n l2 \\n l3 \\n l4 \\n

The site's before text is "l2\\nl3" (a run of whole lines, found once).
"""

from __future__ import annotations

import pytest

from edits import judge

ORIGINAL = "l1\nl2\nl3\nl4\n"
BEFORE = "l2\nl3"
REAL_AFTER = "L2\nL3"


def make_site(**overrides):
    site = {
        "site": "s1:0",
        "path": "lib.py",
        "before": BEFORE,
        "real_after": REAL_AFTER,
    }
    site.update(overrides)
    return site


class Recorder:
    """Fake build and check. Each records its calls and the file it saw."""

    def __init__(self, workdir, build_result=(True, 1.5), check_result=(True, 12.5, 4.0),
                 build_raises=None, check_raises=None):
        self.workdir = workdir
        self.build_result = build_result
        self.check_result = check_result
        self.build_raises = build_raises
        self.check_raises = check_raises
        self.build_calls = []
        self.check_calls = []
        self.file_at_build = None
        self.file_at_check = None

    def build(self, workdir):
        self.build_calls.append(workdir)
        self.file_at_build = (self.workdir / "lib.py").read_bytes()
        if self.build_raises:
            raise self.build_raises
        return self.build_result

    def check(self, workdir):
        self.check_calls.append(workdir)
        self.file_at_check = (self.workdir / "lib.py").read_bytes()
        if self.check_raises:
            raise self.check_raises
        return self.check_result


@pytest.fixture
def workdir(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "lib.py").write_bytes(ORIGINAL.encode("utf-8"))
    (work / "other.py").write_text("untouched\n")
    return work


def run(workdir, answer, site=None, **recorder_kwargs):
    rec = Recorder(workdir, **recorder_kwargs)
    result = judge.judge(site or make_site(), answer, workdir, rec.build, rec.check)
    return result, rec


RESULT_KEYS = {"site", "verdict", "build_seconds", "check_seconds", "score", "matches_real"}

# --------------------------------------------------------------------------
# locate
# --------------------------------------------------------------------------


def test_locate_one_whole_line_run_returns_its_offset():
    # a=0 \n=1 b=2 \n=3 c=4 \n=5 d=6
    assert judge.locate("a\nb\nc\nd\n", "b\nc") == 2


def test_locate_a_single_line():
    assert judge.locate("a\nb\nc\n", "b") == 2


def test_locate_at_the_start_of_the_file_is_offset_zero():
    assert judge.locate("a\nb\n", "a") == 0


def test_locate_the_last_line_without_a_trailing_newline():
    # The last line is whole even when the file has no final newline.
    assert judge.locate("a\nb", "b") == 2


def test_locate_zero_occurrences_is_none():
    assert judge.locate("a\nb\nc\n", "x") is None


def test_locate_two_occurrences_is_none():
    assert judge.locate("a\nb\na\nb\n", "a\nb") is None


def test_locate_two_overlapping_occurrences_is_none():
    # "a\na" starts at offset 0 and at offset 2 of "a\na\na\n".
    assert judge.locate("a\na\na\n", "a\na") is None


def test_locate_a_partial_line_is_not_a_match():
    # "b" is inside the line "abc", not a whole line.
    assert judge.locate("abc\n", "b") is None


def test_locate_a_run_that_starts_mid_line_is_not_a_match():
    # "ab\ncd" appears in "xab\ncd\n" but the line is "xab", not "ab".
    assert judge.locate("xab\ncd\n", "ab\ncd") is None


def test_locate_a_run_that_ends_mid_line_is_not_a_match():
    # "ab\nc" appears in "ab\ncd\n" but the second line is "cd", not "c".
    assert judge.locate("ab\ncd\n", "ab\nc") is None


# --------------------------------------------------------------------------
# clean
# --------------------------------------------------------------------------


def test_clean_removes_a_leading_and_a_trailing_fence():
    assert judge.clean("```python\nx = 1\n```") == "x = 1"


def test_clean_leaves_an_unfenced_answer_alone():
    assert judge.clean("x = 1") == "x = 1"


def test_clean_a_fence_with_a_trailing_newline_after_it():
    assert judge.clean("```\nx\n```\n") == "x"


def test_clean_strips_trailing_whitespace_only():
    assert judge.clean("x = 1\n\n  ") == "x = 1"
    assert judge.clean("    x = 1  \n") == "    x = 1"  # leading indentation stays


def test_clean_removes_only_one_fence_line_at_each_end():
    assert judge.clean("```\n```\nx\n```\n```") == "```\nx\n```"


def test_clean_a_leading_fence_alone():
    assert judge.clean("```py\ncode") == "code"


def test_clean_a_trailing_fence_alone():
    assert judge.clean("code\n```") == "code"


def test_clean_leaves_a_fence_in_the_middle():
    assert judge.clean("a\n```\nb") == "a\n```\nb"


def test_clean_keeps_blank_lines_inside():
    assert judge.clean("```\na\n\nb\n```") == "a\n\nb"


def test_clean_a_closing_line_that_is_not_exactly_three_backticks_stays():
    assert judge.clean("x\n```py") == "x\n```py"


# --------------------------------------------------------------------------
# verdicts
# --------------------------------------------------------------------------


def test_request_failed_when_the_answer_is_none(workdir):
    result, rec = run(workdir, None)

    assert result == {
        "site": "s1:0",
        "verdict": "request_failed",
        "build_seconds": None,
        "check_seconds": None,
        "score": None,
        "matches_real": False,
    }
    assert rec.build_calls == [] and rec.check_calls == []


def test_unchanged_when_the_cleaned_answer_equals_before(workdir):
    result, rec = run(workdir, "l2\nl3")

    assert result["verdict"] == "unchanged"
    assert result["build_seconds"] is None
    assert result["check_seconds"] is None
    assert result["score"] is None
    assert rec.build_calls == [] and rec.check_calls == []


def test_unchanged_after_fences_are_cleaned(workdir):
    result, rec = run(workdir, "```python\nl2\nl3\n```")

    assert result["verdict"] == "unchanged"
    assert rec.build_calls == []


def test_unchanged_ignores_trailing_whitespace_on_every_line_of_both_sides(workdir):
    result, rec = run(workdir, "l2  \nl3\t\n", site=make_site(before="l2 \nl3"))

    assert result["verdict"] == "unchanged"
    assert rec.build_calls == []


def test_leading_whitespace_is_a_real_change_not_unchanged(workdir):
    result, rec = run(workdir, "  l2\nl3")

    assert result["verdict"] != "unchanged"
    assert len(rec.build_calls) == 1


def test_unchanged_is_decided_before_the_site_is_located(workdir):
    # before is nowhere in the file, and the answer equals it: unchanged, not no_site.
    result, rec = run(workdir, "absent", site=make_site(before="absent"))

    assert result["verdict"] == "unchanged"
    assert rec.build_calls == []


def test_no_site_when_before_is_not_in_the_file(workdir):
    result, rec = run(workdir, "X", site=make_site(before="nowhere"))

    assert result["verdict"] == "no_site"
    assert result["build_seconds"] is None and result["check_seconds"] is None
    assert result["score"] is None
    assert rec.build_calls == [] and rec.check_calls == []


def test_no_site_when_before_occurs_twice(workdir):
    (workdir / "lib.py").write_text("l2\nl3\nl2\nl3\n")

    result, rec = run(workdir, "X")

    assert result["verdict"] == "no_site"
    assert rec.build_calls == []


def test_no_site_when_before_is_only_part_of_a_line(workdir):
    result, rec = run(workdir, "X", site=make_site(before="2\nl"))

    assert result["verdict"] == "no_site"
    assert rec.build_calls == []


def test_build_failed_stops_before_check(workdir):
    result, rec = run(workdir, "N2\nN3", build_result=(False, 1.5))

    assert result["verdict"] == "build_failed"
    assert result["build_seconds"] == 1.5
    assert result["check_seconds"] is None
    assert result["score"] is None
    assert len(rec.build_calls) == 1
    assert rec.check_calls == []


def test_build_sees_the_file_with_before_replaced_by_the_cleaned_answer(workdir):
    # before "l2\nl3" becomes "N2\nN3"; the rest of the file is untouched. The
    # answer's fence and trailing whitespace are cleaned first.
    _, rec = run(workdir, "```\nN2\nN3  \n```\n", build_result=(False, 0.1))
    assert rec.build_calls == [workdir]
    assert rec.file_at_build == b"l1\nN2\nN3\nl4\n"


def test_check_failed_stops_after_check(workdir):
    result, rec = run(
        workdir, "N2\nN3", build_result=(True, 2.0), check_result=(False, None, 3.0)
    )

    assert result["verdict"] == "check_failed"
    assert result["build_seconds"] == 2.0
    assert result["check_seconds"] == 3.0
    assert result["score"] is None
    assert len(rec.build_calls) == 1 and len(rec.check_calls) == 1


def test_check_sees_the_modified_file(workdir):
    _, rec = run(workdir, "N2\nN3")

    assert rec.check_calls == [workdir]
    assert rec.file_at_check == b"l1\nN2\nN3\nl4\n"


def test_valid_when_build_and_check_pass(workdir):
    result, rec = run(
        workdir, "N2\nN3", build_result=(True, 2.0), check_result=(True, 12.5, 4.0)
    )

    assert result == {
        "site": "s1:0",
        "verdict": "valid",
        "build_seconds": 2.0,
        "check_seconds": 4.0,
        "score": 12.5,
        "matches_real": False,
    }
    assert len(rec.build_calls) == 1 and len(rec.check_calls) == 1


def test_valid_with_a_check_that_returns_no_score(workdir):
    result, _ = run(workdir, "N2\nN3", check_result=(True, None, 4.0))

    assert result["verdict"] == "valid"
    assert result["score"] is None
    assert result["check_seconds"] == 4.0


def test_the_result_has_exactly_the_six_documented_keys_for_every_verdict(workdir):
    cases = [
        run(workdir, None)[0],
        run(workdir, "l2\nl3")[0],
        run(workdir, "X", site=make_site(before="nowhere"))[0],
        run(workdir, "N2\nN3", build_result=(False, 1.0))[0],
        run(workdir, "N2\nN3", check_result=(False, None, 1.0))[0],
        run(workdir, "N2\nN3")[0],
    ]
    assert [c["verdict"] for c in cases] == [
        "request_failed", "unchanged", "no_site", "build_failed", "check_failed", "valid",
    ]
    for result in cases:
        assert set(result) == RESULT_KEYS
        assert result["site"] == "s1:0"


# --------------------------------------------------------------------------
# matches_real
# --------------------------------------------------------------------------


def test_matches_real_when_the_cleaned_answer_equals_real_after(workdir):
    result, _ = run(workdir, "L2\nL3")
    assert result["matches_real"] is True


def test_matches_real_ignores_fences_and_trailing_whitespace_on_every_line(workdir):
    result, _ = run(
        workdir, "```\nL2   \nL3\t\n```", site=make_site(real_after="L2\nL3 ")
    )
    assert result["matches_real"] is True


def test_matches_real_is_false_for_another_answer(workdir):
    result, _ = run(workdir, "L2\nOTHER")
    assert result["matches_real"] is False


def test_matches_real_does_not_ignore_leading_whitespace(workdir):
    result, _ = run(workdir, "  L2\nL3")
    assert result["matches_real"] is False


def test_matches_real_is_reported_whatever_the_verdict(workdir):
    # The answer is the real edit, but the fake build fails it.
    result, _ = run(workdir, "L2\nL3", build_result=(False, 1.0))
    assert result["verdict"] == "build_failed"
    assert result["matches_real"] is True


def test_matches_real_is_false_when_the_request_failed(workdir):
    result, _ = run(workdir, None)
    assert result["matches_real"] is False


# --------------------------------------------------------------------------
# the file is restored in every case
# --------------------------------------------------------------------------

# Bytes with a non-ASCII character and no trailing newline, to catch a restore
# that goes through text or adds a newline.
TRICKY = "héllo\nl2\nl3\nlast".encode("utf-8")

CASES = {
    "request_failed": dict(answer=None),
    "unchanged": dict(answer="l2\nl3"),
    "no_site": dict(answer="X", site=make_site(before="nowhere")),
    "build_failed": dict(answer="N2\nN3", build_result=(False, 1.0)),
    "check_failed": dict(answer="N2\nN3", check_result=(False, None, 1.0)),
    "valid": dict(answer="N2\nN3"),
    "valid_longer_replacement": dict(answer="a\nb\nc\nd\ne\nf"),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_file_bytes_are_identical_after_every_verdict(workdir, name):
    (workdir / "lib.py").write_bytes(TRICKY)
    kwargs = dict(CASES[name])
    answer = kwargs.pop("answer")

    run(workdir, answer, **kwargs)

    assert (workdir / "lib.py").read_bytes() == TRICKY
    assert (workdir / "other.py").read_text() == "untouched\n"


def test_the_expected_verdicts_for_the_restore_cases(workdir):
    # Guards the table above: each case reaches the verdict its name says.
    (workdir / "lib.py").write_bytes(TRICKY)
    for name, case in CASES.items():
        kwargs = dict(case)
        answer = kwargs.pop("answer")
        result, _ = run(workdir, answer, **kwargs)
        assert result["verdict"] == name.removesuffix("_longer_replacement")


def test_file_is_restored_and_the_exception_propagates_when_build_raises(workdir):
    (workdir / "lib.py").write_bytes(TRICKY)
    rec = Recorder(workdir, build_raises=RuntimeError("compiler crashed"))

    with pytest.raises(RuntimeError, match="compiler crashed"):
        judge.judge(make_site(), "N2\nN3", workdir, rec.build, rec.check)

    assert rec.file_at_build is not None and rec.file_at_build != TRICKY  # it was edited
    assert (workdir / "lib.py").read_bytes() == TRICKY
    assert rec.check_calls == []


def test_file_is_restored_and_the_exception_propagates_when_check_raises(workdir):
    (workdir / "lib.py").write_bytes(TRICKY)
    rec = Recorder(workdir, check_raises=ValueError("verifier crashed"))

    with pytest.raises(ValueError, match="verifier crashed"):
        judge.judge(make_site(), "N2\nN3", workdir, rec.build, rec.check)

    assert rec.file_at_check is not None and rec.file_at_check != TRICKY
    assert (workdir / "lib.py").read_bytes() == TRICKY
    assert len(rec.build_calls) == 1


def test_a_second_judge_on_the_same_workdir_sees_the_original_file(workdir):
    first, _ = run(workdir, "N2\nN3")
    second, rec = run(workdir, "M2\nM3")

    assert first["verdict"] == second["verdict"] == "valid"
    assert rec.file_at_build == b"l1\nM2\nM3\nl4\n"
