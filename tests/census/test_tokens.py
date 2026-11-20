"""census/tokens.py: token counting with a tokenizer file (contract section 3, D9).

The contract names no functions for this module, so the seam is defined here:

    tokens.load(path) -> Callable[[str], int]
        counts tokens with no special tokens added
    tokens.file_sha256(path) -> str
        the SHA-256 hex digest of the file's bytes

The tokenizer under test is built in tmp_path (tests/census/helpers.py):
word-level, whitespace pre-tokenizer, unknown pieces become [UNK], and a
post-processor that wraps every encoding in [CLS] .. [SEP] when special tokens
are requested. The pieces of a text are its runs of word characters and its
runs of punctuation.
"""

from __future__ import annotations

import hashlib

import pytest
from tokenizers import Tokenizer

from census import tokens
from tests.census.helpers import build_tokenizer


@pytest.fixture
def tokenizer_file(tmp_path):
    path = build_tokenizer(tmp_path / "tokenizer.json")
    # Precondition for the "no special tokens" tests below: asked for special
    # tokens, this tokenizer would wrap "hello" as [CLS] hello [SEP].
    assert len(Tokenizer.from_file(str(path)).encode("hello").ids) == 3
    return path


@pytest.mark.parametrize(
    "text, expected",
    [
        ("", 0),
        ("   ", 0),
        ("hello", 1),
        ("hello world", 2),
        ("hello\nworld", 2),
        ("a\tb  c", 3),
        # a run of punctuation is one piece, and an unknown piece still counts
        ("hello, world!", 4),
        ("+foo hello", 3),
        ("unknown words here", 3),
        ("héllo wörld", 2),
    ],
)
def test_load_counts_tokens_without_special_tokens(tokenizer_file, text, expected):
    count = tokens.load(tokenizer_file)
    assert count(text) == expected


def test_load_returns_a_callable_giving_ints(tokenizer_file):
    count = tokens.load(tokenizer_file)
    assert callable(count)
    assert type(count("hello world")) is int


def test_counter_is_reusable_and_stateless(tokenizer_file):
    count = tokens.load(tokenizer_file)
    assert [count("hello world"), count("hello"), count("hello world")] == [2, 1, 2]


def test_counts_a_unified_diff(tokenizer_file):
    # The pieces, line by line: 13 + 5 + 6 + 6 + 10 + 1 + 2 + 2 + 1 + 1 = 47.
    diff = (
        "diff --git a/solve.py b/solve.py\n"
        "index d68dd40..9a1b2c3 100644\n"
        "--- a/solve.py\n"
        "+++ b/solve.py\n"
        "@@ -1,4 +1,4 @@\n"
        " a\n"
        "-b\n"
        "+B\n"
        " c\n"
        " d\n"
    )
    assert tokens.load(tokenizer_file)(diff) == 47


def test_text_with_replacement_characters_is_counted(tokenizer_file):
    # Row diffs are decoded as UTF-8 with replacement before counting.
    count = tokens.load(tokenizer_file)
    assert count("hello � world") == 3


def test_file_sha256_known_vectors(tmp_path):
    abc = tmp_path / "abc.bin"
    abc.write_bytes(b"abc")
    empty = tmp_path / "empty.bin"
    empty.write_bytes(b"")
    assert (
        tokens.file_sha256(abc)
        == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    assert (
        tokens.file_sha256(empty)
        == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    )


def test_file_sha256_of_a_large_file_matches_hashlib(tmp_path):
    big = tmp_path / "big.bin"
    data = bytes(range(256)) * 20_000  # 5 MB, many read chunks
    big.write_bytes(data)
    assert tokens.file_sha256(big) == hashlib.sha256(data).hexdigest()


def test_file_sha256_of_the_tokenizer_file_is_hex(tokenizer_file):
    digest = tokens.file_sha256(tokenizer_file)
    assert len(digest) == 64 and set(digest) <= set("0123456789abcdef")
    assert digest == hashlib.sha256(tokenizer_file.read_bytes()).hexdigest()
