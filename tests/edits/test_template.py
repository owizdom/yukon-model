"""edits/template.py (contract section 3, E-template).

A small Jinja template and a small word-level tokenizer are built in tmp_path
(see helpers.CHAT_TEMPLATE and helpers.build_chat_tokenizer). Counts are worked
by hand in the comments below.

Tokenizer pieces: a word (letters, digits, underscore) is one token and a run
of punctuation is one token. <|im_start|> and <|im_end|> are one token each.
A post-processor would add [CLS] and [SEP] around every encoding if special
tokens were requested, so a count that is too high by two per encoding means
add_special_tokens was left on.
"""

from __future__ import annotations

from edits import template
from tests.edits.helpers import (
    CHAT_TEMPLATE,
    build_chat_tokenizer,
    write_template,
)


def _load(tmp_path, template_text=CHAT_TEMPLATE):
    return template.load(
        write_template(tmp_path / "chat.jinja", template_text),
        build_chat_tokenizer(tmp_path / "tokenizer.json"),
    )


def test_full_row_count(tmp_path):
    count = _load(tmp_path)
    # Rendered prompt, with the pieces of each part:
    #   system message  <|im_start|> system "Sys words" <|im_end|>   1+1+2+1 = 5
    #   user message    <|im_start|> user "hello world foo" <|im_end|> 1+1+3+1 = 6
    #   generation      <|im_start|> assistant NOTHINK               1+1+1 = 3
    #   prompt = 14
    # Completion "foo bar" + "<|im_end|>": 2 + 1 = 3.   Total 17.
    assert count("Sys words", "hello world foo", "foo bar") == 17


def test_empty_system_leaves_the_system_message_out(tmp_path):
    count = _load(tmp_path)
    # user message 6 + generation prompt 3 = 9, completion 3.   Total 12.
    assert count("", "hello world foo", "foo bar") == 12


def test_the_count_is_an_int(tmp_path):
    count = _load(tmp_path)
    assert type(count("Sys", "u", "a")) is int


def test_add_generation_prompt_reaches_the_template(tmp_path):
    # With no generation prompt the template prints only the messages. A
    # template that prints GEN only when add_generation_prompt is true:
    text = (
        "{%- for m in messages -%}{{ m['content'] }}{{ ' ' }}{%- endfor -%}"
        "{%- if add_generation_prompt -%}{{ 'GEN' }}{%- endif -%}"
    )
    count = _load(tmp_path, text)
    # prompt: user content "hello" (1) + GEN (1) = 2.  completion "x" + <|im_end|> = 2.
    assert count("", "hello", "x") == 4


def test_enable_thinking_false_reaches_the_template(tmp_path):
    text = (
        "{%- for m in messages -%}{{ m['content'] }}{{ ' ' }}{%- endfor -%}"
        "{%- if enable_thinking is defined and not enable_thinking -%}"
        "{{ 'NOTHINK' }}"
        "{%- endif -%}"
    )
    count = _load(tmp_path, text)
    # prompt: "hello" (1) + NOTHINK (1) = 2.  completion "x" + <|im_end|> = 2.
    assert count("", "hello", "x") == 4


def test_no_special_tokens_are_added_to_either_part(tmp_path):
    count = _load(tmp_path, "{{ messages[-1]['content'] }}")
    # prompt "hello" = 1 piece, completion "world" + <|im_end|> = 2 pieces.
    # With add_special_tokens left on, [CLS] and [SEP] would add 2 per encoding.
    assert count("", "hello", "world") == 3


def test_the_completion_is_assistant_text_plus_im_end(tmp_path):
    count = _load(tmp_path, "{{ messages[-1]['content'] }}")
    # An empty completion still carries <|im_end|>: 1.  prompt "hello" = 1.
    assert count("", "hello", "") == 2


def test_the_two_parts_are_tokenized_separately_and_summed(tmp_path):
    count = _load(tmp_path, "{{ messages[-1]['content'] }}")
    # prompt "a b" = 2 (a, b); completion "c.d" = 3 pieces (c, ., d) + im_end = 4.
    assert count("", "a b", "c.d") == 6


def test_system_message_is_the_first_message(tmp_path):
    # A template that prints only the first message shows which one is first.
    count = _load(tmp_path, "{{ messages[0]['content'] }}")
    # system "one two three" first: 3 pieces. completion "x" + im_end = 2.
    assert count("one two three", "hello", "x") == 5
    # no system: the user message "hello" is first: 1 piece.
    assert count("", "hello", "x") == 3
