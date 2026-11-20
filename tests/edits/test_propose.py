"""edits/propose.py (contract section 7, E-propose), with a fake `post`."""

from __future__ import annotations

import json

import pytest

from edits import propose, rows
from tests.edits.helpers import SYSTEM


def sites(n):
    return [{"site": f"s{i}:0", "user": f"@ f.py\nbefore{i}"} for i in range(n)]


def reply(text):
    return {"choices": [{"message": {"content": text}}]}


class FakePost:
    def __init__(self, behaviour):
        self.behaviour = behaviour  # callable(body, call_number) -> reply or raises
        self.bodies = []

    def __call__(self, body):
        self.bodies.append(body)
        return self.behaviour(body, len(self.bodies))


def test_each_site_gets_one_post_with_the_documented_body():
    post = FakePost(lambda body, n: reply(f"answer {n}"))

    propose.run(sites(2), "qwen-base", post)

    assert post.bodies == [
        {
            "model": "qwen-base",
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": "@ f.py\nbefore0"},
            ],
            "temperature": 0,
            "stream": False,
            "enable_thinking": False,
            "max_tokens": 200,
        },
        {
            "model": "qwen-base",
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": "@ f.py\nbefore1"},
            ],
            "temperature": 0,
            "stream": False,
            "enable_thinking": False,
            "max_tokens": 200,
        },
    ]


def test_the_system_message_is_rows_system():
    post = FakePost(lambda body, n: reply("x"))
    propose.run(sites(1), "m", post)
    assert post.bodies[0]["messages"][0]["content"] == rows.SYSTEM


def test_max_tokens_is_passed_through():
    post = FakePost(lambda body, n: reply("x"))

    propose.run(sites(1), "m", post, max_tokens=64)

    assert post.bodies[0]["max_tokens"] == 64


def test_one_result_per_site_in_order_with_the_answer_text():
    post = FakePost(lambda body, n: reply(f"answer {n}"))

    results = propose.run(sites(3), "qwen-tuned", post)

    assert results == [
        {"site": "s0:0", "model": "qwen-tuned", "answer": "answer 1", "error": None},
        {"site": "s1:0", "model": "qwen-tuned", "answer": "answer 2", "error": None},
        {"site": "s2:0", "model": "qwen-tuned", "answer": "answer 3", "error": None},
    ]
    assert len(post.bodies) == 3


def test_a_raised_exception_is_recorded_and_the_run_goes_on():
    def behaviour(body, n):
        if n == 2:
            raise ConnectionError("endpoint went away")
        return reply(f"answer {n}")

    post = FakePost(behaviour)

    results = propose.run(sites(3), "m", post)

    assert [r["answer"] for r in results] == ["answer 1", None, "answer 3"]
    assert results[0]["error"] is None and results[2]["error"] is None
    assert isinstance(results[1]["error"], str)
    assert "endpoint went away" in results[1]["error"]
    assert results[1]["site"] == "s1:0" and results[1]["model"] == "m"
    assert len(post.bodies) == 3  # the failed site was not retried


@pytest.mark.parametrize(
    "bad_reply",
    [{}, {"choices": []}, {"choices": [{}]}, {"choices": [{"message": {}}]}, {"error": "x"}],
)
def test_a_reply_without_the_content_field_gives_a_none_answer_and_an_error(bad_reply):
    post = FakePost(lambda body, n: bad_reply)

    [result] = propose.run(sites(1), "m", post)

    assert result["answer"] is None
    assert isinstance(result["error"], str) and result["error"] != ""
    assert set(result) == {"site", "model", "answer", "error"}


def test_no_sites_means_no_posts():
    post = FakePost(lambda body, n: reply("x"))

    assert propose.run([], "m", post) == []
    assert post.bodies == []


def test_write_is_json_lines_with_sorted_keys(tmp_path):
    results = [
        {"site": "s0:0", "model": "m", "answer": "x = 1\n", "error": None},
        {"site": "s1:0", "model": "m", "answer": None, "error": "boom"},
    ]
    path = tmp_path / "proposals.jsonl"

    propose.write(path, results)

    raw = path.read_text(encoding="utf-8")
    assert raw.endswith("\n") and not raw.endswith("\n\n")
    lines = raw.split("\n")[:-1]
    assert len(lines) == 2
    first, second = json.loads(lines[0]), json.loads(lines[1])
    assert first == results[0] and second == results[1]
    assert list(first) == ["answer", "error", "model", "site"]
    assert list(second) == ["answer", "error", "model", "site"]


def test_write_twice_gives_the_same_bytes(tmp_path):
    results = [{"site": "s0:0", "model": "m", "answer": "x", "error": None}]

    propose.write(tmp_path / "a.jsonl", results)
    propose.write(tmp_path / "b.jsonl", results)

    assert (tmp_path / "a.jsonl").read_bytes() == (tmp_path / "b.jsonl").read_bytes()
