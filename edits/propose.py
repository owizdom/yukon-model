"""One proposal per site from an injected model endpoint call."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from edits.rows import SYSTEM


def run(sites: list[dict], model: str, post: Callable[[dict], dict], max_tokens: int = 200) -> list[dict]:
    results = []
    for site in sites:
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": site["user"]},
            ],
            "temperature": 0,
            "stream": False,
            "enable_thinking": False,
            "max_tokens": max_tokens,
        }
        answer: str | None = None
        error: str | None = None
        try:
            reply = post(body)
            try:
                content = reply["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                content = None
            if isinstance(content, str):
                answer = content
            else:
                error = "reply has no choices[0].message.content text"
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        results.append({"site": site["site"], "model": model, "answer": answer, "error": error})
    return results


def write(path: str | Path, results: list[dict]) -> None:
    text = "".join(
        json.dumps(r, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
        for r in results
    )
    Path(path).write_bytes(text.encode("utf-8"))
