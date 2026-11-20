"""Git plumbing on a bare mirror.

`ensure_mirror` and `fetch_missing` fetch from a remote. Every other function
reads the local mirror only.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

CHUNK = 50
BINARY_LINES = 1_000_000
_FULL_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_DIFF_FLAGS = ("--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "-U3", "--abbrev=7")


class GitError(RuntimeError):
    """A git command exited with a failure status."""


def _local_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    return env


def _remote_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    return env


def _run(mirror, args: list[str], *, stdin: bytes | None = None, env=None) -> bytes:
    cmd = ["git", "-C", str(mirror), *args]
    proc = subprocess.run(
        cmd, input=stdin, capture_output=True, env=env or _local_env()
    )
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise GitError(f"git {' '.join(args[:3])} failed ({proc.returncode}): {detail}")
    return proc.stdout


def mirror_dir_name(url: str) -> str:
    """A directory name for the mirror of one source URL."""
    key = url.strip().rstrip("/").lower()
    if key.endswith(".git"):
        key = key[: -len(".git")]
    slug = re.sub(r"[^a-z0-9._-]+", "_", key).strip("_")[-60:]
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:10]
    return f"{slug}-{digest}.git"


def is_mirror(path: str | Path) -> bool:
    path = Path(path)
    return (path / "HEAD").is_file() and (path / "objects").is_dir()


def ensure_mirror(url: str, mirror_dir: str | Path) -> Path:
    """Create the bare mirror if needed and fetch every branch head into it."""
    mirror = Path(mirror_dir)
    if not is_mirror(mirror):
        mirror.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "init", "--bare", "-q", str(mirror)],
            check=True,
            capture_output=True,
            env=_local_env(),
        )
        _run(mirror, ["config", "gc.auto", "0"])
        _run(mirror, ["config", "gc.pruneExpire", "never"])
    _run(
        mirror,
        [
            "-c", "gc.auto=0",
            "fetch", "-q", "--no-tags", "--prune", "--no-recurse-submodules",
            url, "+refs/heads/*:refs/heads/*",
        ],
        env=_remote_env(),
    )
    return mirror


def _batch_check(mirror, lines: list[str]) -> list[bool | tuple[str, str]]:
    """`cat-file --batch-check` over the lines: (object id, type) or False if missing."""
    if not lines:
        return []
    for line in lines:
        if "\n" in line:
            raise ValueError(f"not usable as a git revision: {line!r}")
    data = ("\n".join(lines) + "\n").encode("utf-8")
    out = _run(mirror, ["cat-file", "--batch-check"], stdin=data).decode("utf-8", "replace")
    results = out.split("\n")
    if results and results[-1] == "":
        results.pop()
    if len(results) != len(lines):
        raise GitError("cat-file --batch-check answered a different number of lines")
    parsed: list[bool | tuple[str, str]] = []
    for line in results:
        parts = line.rsplit(" ", 3)
        if line.endswith(" missing") or line.endswith(" ambiguous") or len(parts) < 3:
            parsed.append(False)
        else:
            parsed.append((parts[-3], parts[-2]))
    return parsed


def present(mirror, shas) -> set[str]:
    """The given full commit ids that exist in the mirror."""
    candidates = sorted({s for s in shas if isinstance(s, str) and _FULL_SHA.fullmatch(s)})
    answers = _batch_check(mirror, [f"{sha}^{{commit}}" for sha in candidates])
    return {sha for sha, answer in zip(candidates, answers) if answer}


def parents(mirror, shas) -> dict[str, list[str]]:
    """The parent ids of each given commit that exists in the mirror."""
    wanted = sorted(present(mirror, shas))
    if not wanted:
        return {}
    data = ("\n".join(wanted) + "\n").encode()
    out = _run(
        mirror, ["rev-list", "--parents", "--no-walk=unsorted", "--stdin"], stdin=data
    ).decode()
    result: dict[str, list[str]] = {}
    for line in out.splitlines():
        ids = line.split()
        if ids:
            result[ids[0]] = ids[1:]
    return result


def tree_ids(mirror, shas, paths: list[str]) -> dict[str, str]:
    """Tree identity (D8) of each commit under the paths, in one git process."""
    unique = sorted(set(shas))
    paths = list(paths)
    if not paths:
        empty = hashlib.sha256(b"").hexdigest()
        return {sha: empty for sha in unique}
    lines = [f"{sha}:{path}" for sha in unique for path in paths]
    answers = _batch_check(mirror, lines)
    result: dict[str, str] = {}
    for index, sha in enumerate(unique):
        digest = hashlib.sha256()
        for offset, path in enumerate(paths):
            answer = answers[index * len(paths) + offset]
            oid = answer[0] if answer else "absent"
            digest.update(f"{path}\t{oid}\n".encode("utf-8"))
        result[sha] = digest.hexdigest()
    return result


def tree_id(mirror, sha: str, paths: list[str]) -> str:
    return tree_ids(mirror, [sha], paths)[sha]


def _diff_args(base: str, cand: str, paths: list[str]) -> list[str]:
    return ["--literal-pathspecs", "diff", *_DIFF_FLAGS, base, cand, "--", *paths]


def diff_text(mirror, base: str, cand: str, paths: list[str]) -> bytes:
    if not paths:
        return b""
    return _run(mirror, _diff_args(base, cand, paths))


def diff_summary(
    mirror, base: str, cand: str, paths: list[str], cap_bytes: int
) -> tuple[int, int, bytes | None]:
    """Stream the diff and return (length in bytes, files changed, text).

    The text is None when the length exceeds cap_bytes. At most one line of an
    over-cap diff and at most cap_bytes of any diff are held at once.
    """
    if not paths:
        return 0, 0, b""
    cmd = ["git", "-C", str(mirror), *_diff_args(base, cand, paths)]
    total = 0
    files = 0
    kept: list[bytes] | None = []
    with tempfile.TemporaryFile() as errors:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=errors, env=_local_env()
        )
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                total += len(line)
                if line.startswith(b"diff --git "):
                    files += 1
                if kept is not None:
                    if total > cap_bytes:
                        kept = None
                    else:
                        kept.append(line)
        finally:
            proc.stdout.close()
            code = proc.wait()
        if code != 0:
            errors.seek(0)
            detail = errors.read().decode("utf-8", "replace").strip()
            raise GitError(f"git diff failed ({code}): {detail}")
    return total, files, (b"".join(kept) if kept is not None else None)


def changed_lines(mirror, a: str, b: str, paths: list[str]) -> int:
    """Added plus deleted lines between two commits under the paths; a binary file adds 1,000,000."""
    if not paths:
        return 0
    out = _run(
        mirror,
        ["--literal-pathspecs", "diff", "--numstat", "--no-renames", "--no-ext-diff",
         "--no-textconv", a, b, "--", *paths],
    ).decode("utf-8", "replace")
    total = 0
    for line in out.splitlines():
        fields = line.split("\t", 2)
        if len(fields) < 3:
            continue
        if fields[0] == "-" or fields[1] == "-":
            total += BINARY_LINES
        else:
            total += int(fields[0]) + int(fields[1])
    return total


def _fetch_chunk(mirror, url: str, shas: list[str]) -> None:
    _run(
        mirror,
        ["-c", "gc.auto=0", "fetch", "-q", "--no-tags", "--no-recurse-submodules", url, *shas],
        env=_remote_env(),
    )


_NOT_THERE = (
    "not our ref",
    "no such remote ref",
    "couldn't find remote ref",
    "unadvertised object",
)


def _source_reachable(mirror, url: str) -> None:
    """Raise GitError unless the source answers `git ls-remote`."""
    _run(mirror, ["ls-remote", url, "HEAD"], env=_remote_env())


def _fetch_bisecting(mirror, url: str, shas: list[str]) -> None:
    if not shas:
        return
    try:
        _fetch_chunk(mirror, url, shas)
    except GitError as err:
        if len(shas) > 1:
            half = len(shas) // 2
            _fetch_bisecting(mirror, url, shas[:half])
            _fetch_bisecting(mirror, url, shas[half:])
        elif not any(text in str(err).lower() for text in _NOT_THERE):
            raise


def fetch_missing(mirror, url: str, shas) -> set[str]:
    """Fetch the given commits by id; return those the source does not have.

    A commit the source lacks stays in the result. Any other git failure,
    including an unreachable source, raises GitError.
    """
    wanted = {s for s in shas}
    missing = sorted(wanted - present(mirror, wanted))
    fetchable = [s for s in missing if _FULL_SHA.fullmatch(s)]
    if fetchable:
        _source_reachable(mirror, url)
    for start in range(0, len(fetchable), CHUNK):
        _fetch_bisecting(mirror, url, fetchable[start : start + CHUNK])
    return wanted - present(mirror, wanted)
