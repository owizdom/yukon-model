"""C8: census/api.py `fetch_snapshot` with fakes (contract section 6).

`fetch_snapshot(out_dir, get_json=..., now=...)` is driven by a fake HTTP
function and a fake clock. Nothing here touches the network.

The contract names the snapshot's files but not their internal layout, so the
checks on saved data and on MANIFEST.json look for the facts, not for a key
name: see the helpers `strings_in` and `hash_pairs`.
"""

from __future__ import annotations

import json

import pytest

from census import api
from tests.census.helpers import (
    API_BASE,
    FIXED_NOW_PREFIX,
    FakeApi,
    files_under,
    fixed_clock,
    hash_pairs,
    make_benchmark,
    make_sub,
    sha256_bytes,
    strings_in,
)

NOTE_ONE = "Model: SECRET-MODEL-ONE\nHarness: SECRET-HARNESS-ONE\nprivate words from the solver"
NOTE_TWO = "Model: SECRET-MODEL-TWO and then some unique prose xq7"

BENCHMARKS = [
    make_benchmark("b-1", "alice/alpha", status="open"),
    make_benchmark("b-2", "bob/beta", status="closed", root_dir="pareto", editable=["cand"]),
    make_benchmark("b-3", "carol/gamma", status="failed"),
]

SUBMISSIONS = {
    "b-1": [
        make_sub("s-1", kind="rejected", note=NOTE_ONE, commit="1" * 40, reason="bad 12"),
        make_sub("s-2", kind="promoted", note=NOTE_TWO, solver="bob"),
    ],
    "b-2": [make_sub("s-3", kind="failed", note=None)],
    "b-3": [],  # a listed benchmark with no submissions
}

SUBMISSION_URLS = {
    f"{API_BASE}/benchmarks/{bid}/submissions" for bid in ("b-1", "b-2", "b-3")
}


@pytest.fixture
def fetched(tmp_path):
    out = tmp_path / "snapshot"
    fake = FakeApi(BENCHMARKS, SUBMISSIONS)
    api.fetch_snapshot(out, get_json=fake, now=fixed_clock())
    return out, fake


def _manifest(out):
    return json.loads((out / "MANIFEST.json").read_text())


# --------------------------------------------------------------------------
# what is requested
# --------------------------------------------------------------------------


def test_requests_the_list_once_then_each_submission_list_once(fetched):
    _, fake = fetched
    assert fake.calls[0] == f"{API_BASE}/benchmarks"
    assert len(fake.calls) == 4
    assert set(fake.calls[1:]) == SUBMISSION_URLS


# --------------------------------------------------------------------------
# what is written
# --------------------------------------------------------------------------


def test_writes_exactly_the_documented_files(fetched):
    out, _ = fetched
    assert set(files_under(out)) == {
        "MANIFEST.json",
        "benchmarks.json",
        "submissions/b-1.json",
        "submissions/b-2.json",
        "submissions/b-3.json",
    }


def test_saved_files_are_json(fetched):
    out, _ = fetched
    for name, data in files_under(out).items():
        json.loads(data)  # raises on anything that is not JSON


def test_benchmarks_file_holds_the_benchmark_records(fetched):
    out, _ = fetched
    saved = set(strings_in(json.loads((out / "benchmarks.json").read_text())))
    for bench in BENCHMARKS:
        assert bench["id"] in saved
        assert bench["name"] in saved
        assert bench["sourceUrl"] in saved


def test_submission_files_hold_the_submission_records_including_notes(fetched):
    out, _ = fetched
    first = set(strings_in(json.loads((out / "submissions/b-1.json").read_text())))
    # The notes are saved: the model and harness tallies are rebuilt from them.
    assert {"s-1", "s-2", NOTE_ONE, NOTE_TWO, "bad 12"} <= first
    second = set(strings_in(json.loads((out / "submissions/b-2.json").read_text())))
    assert "s-3" in second
    assert "s-1" not in second


def test_a_benchmark_with_no_submissions_still_gets_a_file(fetched):
    out, _ = fetched
    saved = json.loads((out / "submissions/b-3.json").read_text())
    assert {"s-1", "s-2", "s-3"}.isdisjoint(strings_in(saved))


# --------------------------------------------------------------------------
# MANIFEST.json
# --------------------------------------------------------------------------


def test_manifest_records_the_api_base(fetched):
    out, _ = fetched
    bases = [s for s in strings_in(_manifest(out)) if s.startswith("https://api.yukon.org")]
    assert bases, "MANIFEST.json holds no string starting with the API base"


def test_manifest_records_the_fetch_time_from_the_injected_clock(fetched):
    out, _ = fetched
    times = [s for s in strings_in(_manifest(out)) if s.startswith(FIXED_NOW_PREFIX)]
    assert times, f"MANIFEST.json holds no string starting with {FIXED_NOW_PREFIX}"


def test_manifest_holds_a_matching_sha256_for_each_file(fetched):
    out, _ = fetched
    pairs = hash_pairs(_manifest(out))
    files = {k: v for k, v in files_under(out).items() if k != "MANIFEST.json"}
    assert len(files) == 4
    for rel, data in files.items():
        recorded = pairs.get(rel) or pairs.get(rel.rsplit("/", 1)[-1])
        assert recorded == sha256_bytes(data), f"no matching SHA-256 for {rel}"


def test_manifest_hashes_are_exactly_the_written_files(fetched):
    out, _ = fetched
    recorded = {
        s for s in strings_in(_manifest(out))
        if len(s) == 64 and set(s) <= set("0123456789abcdef")
    }
    written = {
        sha256_bytes(v) for k, v in files_under(out).items() if k != "MANIFEST.json"
    }
    assert recorded == written


def test_manifest_does_not_contain_note_text(fetched):
    out, _ = fetched
    text = (out / "MANIFEST.json").read_text()
    for needle in (
        "SECRET-MODEL-ONE",
        "SECRET-HARNESS-ONE",
        "private words from the solver",
        "SECRET-MODEL-TWO",
        "unique prose xq7",
    ):
        assert needle not in text


# --------------------------------------------------------------------------
# refusing and edge cases
# --------------------------------------------------------------------------


def test_a_second_fetch_into_the_same_directory_is_refused(fetched):
    out, _ = fetched
    before = files_under(out)
    with pytest.raises(FileExistsError):
        api.fetch_snapshot(
            out, get_json=FakeApi(BENCHMARKS, SUBMISSIONS), now=fixed_clock()
        )
    assert files_under(out) == before  # nothing was overwritten or added


def test_fetch_into_an_existing_empty_directory_is_allowed(tmp_path):
    out = tmp_path / "already-here"
    out.mkdir()
    api.fetch_snapshot(out, get_json=FakeApi(BENCHMARKS, SUBMISSIONS), now=fixed_clock())
    assert (out / "MANIFEST.json").is_file()


def test_fetch_creates_a_missing_directory(tmp_path):
    out = tmp_path / "does" / "not" / "exist"
    api.fetch_snapshot(out, get_json=FakeApi(BENCHMARKS, SUBMISSIONS), now=fixed_clock())
    assert (out / "MANIFEST.json").is_file()
    assert (out / "benchmarks.json").is_file()


def test_no_listed_benchmarks_writes_benchmarks_and_manifest_only(tmp_path):
    out = tmp_path / "empty"
    fake = FakeApi([], {})
    api.fetch_snapshot(out, get_json=fake, now=fixed_clock())
    assert fake.calls == [f"{API_BASE}/benchmarks"]
    assert set(files_under(out)) == {"MANIFEST.json", "benchmarks.json"}
    pairs = hash_pairs(_manifest(out))
    data = (out / "benchmarks.json").read_bytes()
    assert (pairs.get("benchmarks.json")) == sha256_bytes(data)
