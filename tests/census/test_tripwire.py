"""C9: the tripwire in tests/conftest.py.

A pytest run exits non-zero when it collected no tests, and when any test was
skipped or xfailed. Each case below copies the real tests/conftest.py into a
throwaway suite in tmp_path and runs pytest on it in a subprocess, so the
conftest under test is the one the repository ships.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"

PASSING = "def test_passes():\n    assert 1 + 1 == 2\n"


def run_suite(tmp_path: Path, files: dict[str, str]) -> subprocess.CompletedProcess:
    suite = tmp_path / "suite"
    suite.mkdir()
    shutil.copy(CONFTEST, suite / "conftest.py")
    (suite / "pytest.ini").write_text("[pytest]\n")
    for name, body in files.items():
        (suite / name).write_text(body)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q"],
        cwd=suite,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def trips(proc: subprocess.CompletedProcess) -> bool:
    return "tripwire" in (proc.stdout + proc.stderr).lower()


# ---- the tripwire stays quiet on a healthy run --------------------------------


def test_a_passing_suite_exits_zero(tmp_path):
    proc = run_suite(tmp_path, {"test_ok.py": PASSING})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "1 passed" in proc.stdout
    assert not trips(proc)


def test_several_passing_tests_exit_zero(tmp_path):
    body = (
        "import pytest\n\n"
        + PASSING
        + "\n\n@pytest.mark.parametrize('n', [1, 2, 3])\n"
        + "def test_many(n):\n    assert n > 0\n"
    )
    proc = run_suite(tmp_path, {"test_ok.py": body})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "4 passed" in proc.stdout
    assert not trips(proc)


# ---- skipped -------------------------------------------------------------------

SKIP_CASES = {
    "marker": (
        "import pytest\n\n"
        "@pytest.mark.skip(reason='not today')\n"
        "def test_skipped():\n    assert False\n"
    ),
    "skipif": (
        "import pytest\n\n"
        "@pytest.mark.skipif(True, reason='always')\n"
        "def test_skipped():\n    assert False\n"
    ),
    "call inside the test": (
        "import pytest\n\n"
        "def test_skipped():\n    pytest.skip('from inside')\n"
    ),
    "call inside a fixture": (
        "import pytest\n\n"
        "@pytest.fixture\n"
        "def needs_thing():\n    pytest.skip('no thing')\n\n"
        "def test_skipped(needs_thing):\n    assert False\n"
    ),
}


@pytest.mark.parametrize("how", list(SKIP_CASES))
def test_a_skipped_test_fails_the_run(tmp_path, how):
    proc = run_suite(tmp_path, {"test_pass.py": PASSING, "test_skip.py": SKIP_CASES[how]})
    assert "1 skipped" in proc.stdout, proc.stdout + proc.stderr
    assert "1 passed" in proc.stdout
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert trips(proc)


def test_a_module_skipped_at_import_fails_the_run(tmp_path):
    skipped_module = "import pytest\n\npytest.importorskip('a_module_that_does_not_exist')\n\ndef test_x():\n    assert True\n"
    proc = run_suite(tmp_path, {"test_pass.py": PASSING, "test_mod.py": skipped_module})
    assert "1 skipped" in proc.stdout, proc.stdout + proc.stderr
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert trips(proc)


def test_only_skipped_tests_fail_the_run(tmp_path):
    proc = run_suite(tmp_path, {"test_skip.py": SKIP_CASES["marker"]})
    assert "1 skipped" in proc.stdout
    assert proc.returncode != 0


# ---- xfailed ---------------------------------------------------------------------

XFAIL_CASES = {
    "marker": (
        "import pytest\n\n"
        "@pytest.mark.xfail(reason='known bug')\n"
        "def test_known_bug():\n    assert False\n"
    ),
    "call inside the test": (
        "import pytest\n\n"
        "def test_known_bug():\n    pytest.xfail('from inside')\n"
    ),
}


@pytest.mark.parametrize("how", list(XFAIL_CASES))
def test_an_xfailed_test_fails_the_run(tmp_path, how):
    proc = run_suite(tmp_path, {"test_pass.py": PASSING, "test_xfail.py": XFAIL_CASES[how]})
    assert "1 xfailed" in proc.stdout, proc.stdout + proc.stderr
    assert "1 passed" in proc.stdout
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert trips(proc)


def test_only_xfailed_tests_fail_the_run(tmp_path):
    proc = run_suite(tmp_path, {"test_xfail.py": XFAIL_CASES["marker"]})
    assert "1 xfailed" in proc.stdout
    assert proc.returncode != 0


# ---- nothing collected -------------------------------------------------------------


def test_a_suite_with_no_test_files_fails_the_run(tmp_path):
    proc = run_suite(tmp_path, {})
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "passed" not in proc.stdout


def test_a_test_file_with_no_tests_fails_the_run(tmp_path):
    proc = run_suite(tmp_path, {"test_nothing.py": "VALUE = 1\n\ndef helper():\n    return VALUE\n"})
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "passed" not in proc.stdout
