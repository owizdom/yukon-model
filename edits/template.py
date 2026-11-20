"""Token count of one chat row under a model's chat template."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

import jinja2

END_OF_TURN = "<|im_end|>"


def _raise_exception(message: str):
    raise jinja2.TemplateError(message)


def load(template_file: str | Path, tokenizer_file: str | Path) -> Callable[[str, str, str], int]:
    """A function counting the tokens of the prompt plus the completion of one row."""
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(tokenizer_file))
    env = jinja2.Environment(extensions=["jinja2.ext.loopcontrols"])
    env.globals["raise_exception"] = _raise_exception
    compiled = env.from_string(Path(template_file).read_text(encoding="utf-8"))

    def tokens(text: str) -> int:
        return len(tokenizer.encode(text, add_special_tokens=False).ids)

    def count(system: str, user: str, assistant: str) -> int:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": user})
        prompt = compiled.render(
            messages=messages, add_generation_prompt=True, enable_thinking=False
        )
        return tokens(prompt) + tokens(assistant + END_OF_TURN)

    return count
