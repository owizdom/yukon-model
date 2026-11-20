"""Self-tests of the local uli-rules checker used by the rows and CLI tests.

These test tests/edits/helpers.py, not edits/. They pass without any
implementation. They exist so that the dataset checks in test_rows.py and
test_cli.py cannot pass vacuously: each rule is shown to reject a file that
breaks it.
"""

from __future__ import annotations

import json

import pytest

from tests.edits.helpers import check_uli_dataset

GOOD = {
    "messages": [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "u"},
        {"role": "assistant", "content": "a"},
    ]
}


def line(obj) -> bytes:
    return json.dumps(obj).encode("utf-8")


def with_messages(messages) -> dict:
    return {"messages": messages}


def mutated(**changes):
    messages = json.loads(json.dumps(GOOD["messages"]))
    for key, value in changes.items():
        index, field = key.split("_")
        messages[int(index)][field] = value
    return with_messages(messages)


def test_a_good_file_passes(tmp_path):
    path = tmp_path / "d.jsonl"
    path.write_bytes(line(GOOD) + b"\n" + line(GOOD) + b"\n")
    assert check_uli_dataset(path) == []


BAD = {
    "extra top-level key": line({**GOOD, "extra": 1}) + b"\n",
    "missing messages key": line({"msgs": []}) + b"\n",
    "two messages": line(with_messages(GOOD["messages"][:2])) + b"\n",
    "four messages": line(with_messages(GOOD["messages"] + GOOD["messages"][:1])) + b"\n",
    "roles out of order": line(
        with_messages([GOOD["messages"][1], GOOD["messages"][0], GOOD["messages"][2]])
    ) + b"\n",
    "extra message key": line(
        with_messages([{**GOOD["messages"][0], "name": "x"}, *GOOD["messages"][1:]])
    ) + b"\n",
    "missing content key": line(
        with_messages([{"role": "system"}, *GOOD["messages"][1:]])
    ) + b"\n",
    "content not a string": line(mutated(**{"1_content": 5})) + b"\n",
    "empty user": line(mutated(**{"1_content": ""})) + b"\n",
    "empty assistant": line(mutated(**{"2_content": ""})) + b"\n",
    "blank line": line(GOOD) + b"\n\n" + line(GOOD) + b"\n",
    "no trailing newline": line(GOOD),
    "two trailing newlines": line(GOOD) + b"\n\n",
    "not json": b"not json\n",
    "empty file": b"",
}


@pytest.mark.parametrize("name", sorted(BAD))
def test_each_rule_rejects_a_file_that_breaks_it(tmp_path, name):
    path = tmp_path / "d.jsonl"
    path.write_bytes(BAD[name])
    assert check_uli_dataset(path) != []
