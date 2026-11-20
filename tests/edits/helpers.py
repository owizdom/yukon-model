"""Builders and the uli-rules checker shared by the edits tests.

Nothing here imports `edits`: these are fixtures, not the code under test.
Git builders and isolation come from tests/census/helpers.py.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from tests.census.helpers import REPO_ROOT, subprocess_env

# The fixed system message of contract section 4, copied by hand.
SYSTEM = (
    "Rewrite this code from the flock prover so it runs faster. "
    "Reply with the new code only."
)

IM_START = "<|im_start|>"
IM_END = "<|im_end|>"

# A chat template whose output depends on add_generation_prompt and on
# enable_thinking, written so that whitespace in the template source never
# reaches the output as a token. Pieces counted by the tokenizer below:
#   per message       <|im_start|> role content <|im_end|>
#   generation prompt <|im_start|> assistant, plus the word NOTHINK when
#                     enable_thinking is defined and false
CHAT_TEMPLATE = (
    "{%- for m in messages -%}"
    "{{ '<|im_start|>' }}{{ m['role'] }}{{ ' ' }}{{ m['content'] }}"
    "{{ '<|im_end|>' }}{{ ' ' }}"
    "{%- endfor -%}"
    "{%- if add_generation_prompt -%}"
    "{{ '<|im_start|>' }}{{ 'assistant' }}{{ ' ' }}"
    "{%- if enable_thinking is defined and not enable_thinking -%}"
    "{{ 'NOTHINK' }}{{ ' ' }}"
    "{%- endif -%}"
    "{%- endif -%}"
)


def write_template(path: Path, text: str = CHAT_TEMPLATE) -> Path:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")
    return Path(path)


def build_chat_tokenizer(path: Path) -> Path:
    """A word-level tokenizer with a whitespace pre-tokenizer.

    The pieces are words (runs of letters, digits and underscore) and runs of
    punctuation; each piece is one token whatever the vocabulary holds
    (unknown pieces map to [UNK]). <|im_start|> and <|im_end|> are added
    tokens, one token each. A post-processor that would wrap every encoding in
    [CLS] .. [SEP] makes any use of add_special_tokens=True visible in a count.
    """
    from tokenizers import Tokenizer, models, pre_tokenizers, processors

    vocab = {"[UNK]": 0, "[CLS]": 1, "[SEP]": 2}
    tokenizer = Tokenizer(models.WordLevel(vocab, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.add_special_tokens([IM_START, IM_END])
    tokenizer.post_processor = processors.TemplateProcessing(
        single="[CLS] $A [SEP]",
        special_tokens=[("[CLS]", 1), ("[SEP]", 2)],
    )
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tokenizer.save(str(path))
    return Path(path)


# --------------------------------------------------------------------------
# uli's dataset rules (edits contract section 10, E-rows)
# --------------------------------------------------------------------------


def check_uli_dataset(path: Path) -> list[str]:
    """Problems with a dataset file under uli's rules. Empty list: it passes.

    Each line is a JSON object with exactly the key `messages`; the messages
    are system, user, assistant in that order; each has exactly the keys
    `role` and `content`; content is a string; user and assistant content is
    non-empty; no blank line; the file ends in a single newline.
    """
    data = Path(path).read_bytes()
    problems: list[str] = []
    if not data:
        return ["file is empty"]
    if not data.endswith(b"\n"):
        problems.append("no trailing newline")
    if data.endswith(b"\n\n"):
        problems.append("more than one trailing newline")
    lines = data.decode("utf-8").split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    for number, line in enumerate(lines, 1):
        if line.strip() == "":
            problems.append(f"line {number}: blank")
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            problems.append(f"line {number}: not JSON")
            continue
        if not isinstance(obj, dict) or set(obj) != {"messages"}:
            problems.append(f"line {number}: keys are not exactly 'messages'")
            continue
        messages = obj["messages"]
        if not isinstance(messages, list) or len(messages) != 3:
            problems.append(f"line {number}: not exactly 3 messages")
            continue
        for message, role in zip(messages, ("system", "user", "assistant")):
            if not isinstance(message, dict) or set(message) != {"role", "content"}:
                problems.append(f"line {number}: message keys are not role and content")
                continue
            if message["role"] != role:
                problems.append(f"line {number}: expected role {role}")
            if not isinstance(message["content"], str):
                problems.append(f"line {number}: content is not a string")
            elif role != "system" and message["content"] == "":
                problems.append(f"line {number}: empty {role} content")
    return problems


# --------------------------------------------------------------------------
# running the command line
# --------------------------------------------------------------------------


def run_edits(*args, timeout: int = 180) -> subprocess.CompletedProcess:
    """`python -m edits <args>` from the repository root, offline."""
    return subprocess.run(
        [sys.executable, "-m", "edits", *[str(a) for a in args]],
        cwd=REPO_ROOT,
        env=subprocess_env(),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def assert_ok(proc: subprocess.CompletedProcess) -> None:
    assert proc.returncode == 0, (
        f"{' '.join(proc.args[2:])} exited {proc.returncode}\n"
        f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    )


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]
