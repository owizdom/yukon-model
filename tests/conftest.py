"""Suite-wide pytest configuration for yukon-model.

Two jobs.

1. Put the repository root on sys.path so `import census` works under a plain
   `uv run pytest` (the project is not installed as a package).

2. The tripwire (census contract C9). A pytest run exits non-zero when it
   collected zero tests, or when any test was skipped or xfailed. A green run
   that executed nothing, or that quietly skipped the check it was written for,
   is a failure here. This file imports nothing from the repository so it can be
   copied into a throwaway directory and exercised in a subprocess
   (tests/census/test_tripwire.py does exactly that).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if (_ROOT / "pyproject.toml").is_file() and str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


_TRIPWIRE = {"collected": 0, "skipped": 0, "xfailed": 0}


def _problems() -> list[str]:
    problems = []
    if _TRIPWIRE["collected"] == 0:
        problems.append("zero tests were collected")
    if _TRIPWIRE["skipped"]:
        problems.append(f"{_TRIPWIRE['skipped']} skipped")
    if _TRIPWIRE["xfailed"]:
        problems.append(f"{_TRIPWIRE['xfailed']} xfailed")
    return problems


def pytest_sessionstart(session):
    for key in _TRIPWIRE:
        _TRIPWIRE[key] = 0


def pytest_collection_finish(session):
    _TRIPWIRE["collected"] = len(session.items)


def pytest_collectreport(report):
    # A module-level pytest.skip / importorskip skips the whole module.
    if report.skipped:
        _TRIPWIRE["skipped"] += 1


def pytest_runtest_logreport(report):
    if not report.skipped:
        return
    if hasattr(report, "wasxfail"):
        _TRIPWIRE["xfailed"] += 1
    else:
        _TRIPWIRE["skipped"] += 1


def pytest_terminal_summary(terminalreporter):
    problems = _problems()
    if problems:
        terminalreporter.write_sep(
            "=", "tripwire: " + "; ".join(problems), red=True, bold=True
        )


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    if _problems() and session.exitstatus == 0:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
