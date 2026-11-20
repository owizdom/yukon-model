"""Builders shared by the census tests.

Nothing here imports `census`: these are fixtures, not the code under test.

Git rules for every repository built here: the author and committer identity,
the commit dates and the isolation from the user's own git configuration all
come from environment variables set in this file, and every invocation passes
`-c commit.gpgsign=false`. A test never reads ~/.gitconfig.
"""

from __future__ import annotations

import copy
import hashlib
import itertools
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]

API_BASE = "https://api.yukon.org/api"
FIXED_NOW = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)
FIXED_NOW_PREFIX = "2026-11-20T12:00:00"


def fixed_clock():
    """The injected clock: always FIXED_NOW."""
    return lambda: FIXED_NOW


# --------------------------------------------------------------------------
# git
# --------------------------------------------------------------------------

IDENTITY = {
    "GIT_AUTHOR_NAME": "Census Test",
    "GIT_AUTHOR_EMAIL": "census-test@example.invalid",
    "GIT_COMMITTER_NAME": "Census Test",
    "GIT_COMMITTER_EMAIL": "census-test@example.invalid",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00 +0000",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00 +0000",
}

# Isolation from the machine: no user or system git config, no prompts, and git
# may only use the local "file" transport, so nothing can reach a remote host.
ISOLATION = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ALLOW_PROTOCOL": "file",
}

DEAD_PROXY = "http://127.0.0.1:9"
PROXY_VARS = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
)


def environment_overrides() -> dict[str, str]:
    """Variables the autouse fixture sets for every census test."""
    env = dict(IDENTITY)
    env.update(ISOLATION)
    for name in PROXY_VARS:
        env[name] = DEAD_PROXY
    env["NO_PROXY"] = ""
    env["no_proxy"] = ""
    return env


def git_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env.update(environment_overrides())
    env.update(extra or {})
    return env


def git(
    repo: Path | str | None,
    *args: str,
    input: bytes | None = None,
    extra_env: Mapping[str, str] | None = None,
    check: bool = True,
) -> bytes:
    cmd = ["git", "-c", "commit.gpgsign=false"]
    if repo is not None:
        cmd += ["-C", str(repo)]
    cmd += list(args)
    proc = subprocess.run(
        cmd, input=input, capture_output=True, env=git_env(extra_env)
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            f"test setup: {' '.join(cmd)} failed ({proc.returncode}): "
            f"{proc.stderr.decode(errors='replace')}"
        )
    return proc.stdout


def has_commit(repo: Path | str, sha: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"{sha}^{{commit}}"],
        capture_output=True,
        env=git_env(),
    )
    return proc.returncode == 0


def heads(repo: Path | str) -> dict[str, str]:
    """Branch heads of a repository, refname -> commit."""
    out = git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads")
    pairs = (line.split(" ") for line in out.decode().splitlines())
    return {name: sha for name, sha in pairs}


def all_refs(repo: Path | str) -> dict[str, str]:
    out = git(repo, "for-each-ref", "--format=%(refname) %(objectname)")
    pairs = (line.split(" ") for line in out.decode().splitlines())
    return {name: sha for name, sha in pairs}


def is_bare(repo: Path | str) -> bool:
    out = git(repo, "rev-parse", "--is-bare-repository")
    return out.decode().strip() == "true"


class Origin:
    """A bare repository built with plumbing. Stands in for a GitHub repo.

    `commit` takes the full content of the commit's tree as a dict of
    path -> text or bytes, so a test states exactly what each commit holds.
    """

    def __init__(self, path: Path):
        self.path = Path(path).absolute()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        git(None, "init", "--bare", "-q", str(self.path))
        git(self.path, "config", "core.abbrev", "7")
        self._serial = itertools.count(1)

    @property
    def url(self) -> str:
        return str(self.path)

    def commit(
        self,
        files: Mapping[str, str | bytes],
        parents: Sequence[str] = (),
        message: str | None = None,
        branch: str | None = None,
        ref: str | None = None,
    ) -> str:
        serial = next(self._serial)
        index = self.path / f"census-test-index-{serial}"
        entries = bytearray()
        for name in sorted(files):
            content = files[name]
            data = content.encode() if isinstance(content, str) else content
            blob = git(self.path, "hash-object", "-w", "--stdin", input=data)
            entries += b"100644 " + blob.strip() + b"\t" + name.encode() + b"\n"
        env = {"GIT_INDEX_FILE": str(index)}
        git(
            self.path,
            "update-index",
            "--add",
            "--index-info",
            input=bytes(entries),
            extra_env=env,
        )
        tree = git(self.path, "write-tree", extra_env=env).decode().strip()
        index.unlink(missing_ok=True)
        args = ["commit-tree", tree, "-m", message or f"commit {serial}"]
        for parent in parents:
            args += ["-p", parent]
        sha = git(self.path, *args).decode().strip()
        if branch:
            git(self.path, "update-ref", f"refs/heads/{branch}", sha)
        if ref:
            git(self.path, "update-ref", ref, sha)
        return sha


def heads_mirror(origin_path: Path | str, mirror_path: Path) -> Path:
    """A bare repo holding the origin's branch heads and nothing else.

    Built by hand so tests of the census's own mirroring code do not depend on
    it. Commits reachable only from other refs (refs/pull/..) stay absent.
    """
    mirror_path = Path(mirror_path).absolute()
    mirror_path.parent.mkdir(parents=True, exist_ok=True)
    git(None, "init", "--bare", "-q", str(mirror_path))
    git(mirror_path, "config", "core.abbrev", "7")
    git(mirror_path, "fetch", "-q", str(origin_path), "+refs/heads/*:refs/heads/*")
    return mirror_path


def find_mirrors(mirrors_dir: Path) -> list[Path]:
    """Every bare repository under a mirrors directory, whatever its name."""
    if not Path(mirrors_dir).exists():
        return []
    found = []
    for head in sorted(Path(mirrors_dir).rglob("HEAD")):
        repo = head.parent
        if (repo / "objects").is_dir() and (repo / "refs").is_dir():
            found.append(repo)
    return found


# --------------------------------------------------------------------------
# API records
# --------------------------------------------------------------------------

_KINDS = {
    "promoted": ("accepted", "promoted"),
    "rejected": ("rejected", None),
    "failed": ("failed", None),
    "cancelled": ("cancelled", None),
    "accepted-unpromoted": ("accepted", None),
}


def make_sub(
    id: str,
    *,
    kind: str | None = None,
    status: str = "rejected",
    promotion: str | None = None,
    created_at: str = "2026-01-01T00:00:00.000Z",
    commit: str | None = None,
    promoted_ref: str | None = None,
    reason: str | None = None,
    score: float | None = None,
    note: str | None = None,
    solver: str | None = "alice",
    promoted_at: str | None = None,
) -> dict:
    """A submission record shaped like the API's (every documented key present)."""
    if kind is not None:
        status, promotion = _KINDS[kind]
    return {
        "id": id,
        "status": status,
        "promotionStatus": promotion,
        "submissionCommitSha": commit,
        "promotedSourceRef": promoted_ref,
        "rejectionReason": reason,
        "officialScore": score,
        "note": note,
        "solverUsername": solver,
        "createdAt": created_at,
        "promotionFinishedAt": promoted_at,
    }


def make_benchmark(
    id: str = "bench-1",
    name: str = "owner/repo",
    *,
    status: str = "open",
    source_url: str = "https://github.com/owner/repo",
    branch: str = "main",
    editable: Sequence[str] = ("solve.py",),
    root_dir: str | None = None,
) -> dict:
    return {
        "id": id,
        "name": name,
        "status": status,
        "sourceUrl": source_url,
        "sourceBranch": branch,
        "editablePaths": list(editable),
        "rootDir": root_dir,
        "direction": "-",
        "mode": "scalar",
    }


class FakeApi:
    """A stand-in for `get_json`. Serves canned data and records every URL."""

    def __init__(
        self,
        benchmarks: Sequence[Mapping],
        submissions: Mapping[str, Sequence[Mapping]],
    ):
        self.benchmarks = copy.deepcopy(list(benchmarks))
        self.submissions = copy.deepcopy(dict(submissions))
        self.calls: list[str] = []

    def __call__(self, url, *args, **kwargs):
        self.calls.append(url)
        sub_match = re.search(r"/benchmarks/([^/?#]+)/submissions", url)
        if sub_match:
            bench_id = sub_match.group(1)
            if bench_id not in self.submissions:
                raise AssertionError(f"fake API: no such benchmark {bench_id!r}")
            return {"submissions": copy.deepcopy(self.submissions[bench_id])}
        if re.search(r"/benchmarks/?(\?[^#]*)?$", url):
            return {"benchmarks": copy.deepcopy(self.benchmarks)}
        raise AssertionError(f"fake API: unexpected URL {url!r}")


def build_snapshot(
    out_dir: Path,
    benchmarks: Sequence[Mapping],
    submissions: Mapping[str, Sequence[Mapping]],
) -> Path:
    """A snapshot directory made by the census's own fetch, fed by fakes."""
    from census import api

    api.fetch_snapshot(
        out_dir, get_json=FakeApi(benchmarks, submissions), now=fixed_clock()
    )
    return Path(out_dir)


# --------------------------------------------------------------------------
# rows
# --------------------------------------------------------------------------

ROW_KEYS = frozenset(
    {
        "id",
        "created_at",
        "solver",
        "outcome",
        "reason",
        "model",
        "harness",
        "commit",
        "commit_source",
        "in_mirror",
        "parent",
        "base_tree",
        "cand_tree",
        "diff_files",
        "diff_bytes",
        "diff_tokens",
        "recoverable",
        "score",
        "frontier_score",
        "prev_id",
        "prev_changed_lines",
    }
)

GRADED = ("promoted", "rejected", "failed")

_serial = itertools.count(1)


def ts(n: int) -> str:
    """The timestamp n seconds after 2026-01-01T00:00:00.000Z, in the API's format."""
    hours, rest = divmod(n, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"2026-01-01T{hours:02d}:{minutes:02d}:{seconds:02d}.000Z"


def make_row(**overrides) -> dict:
    """A full census row. By default a usable one: graded and recoverable."""
    n = next(_serial)
    row = {
        "id": f"row-{n:05d}",
        "created_at": "2026-01-01T00:00:00.000Z",
        "solver": "solver-1",
        "outcome": "rejected",
        "reason": None,
        "model": None,
        "harness": None,
        "commit": f"{n:040x}",
        "commit_source": "submission",
        "in_mirror": True,
        "parent": "f" * 40,
        "base_tree": "base-1",
        "cand_tree": f"cand-{n}",
        "diff_files": 1,
        "diff_bytes": 100,
        "diff_tokens": 50,
        "recoverable": True,
        "score": None,
        "frontier_score": None,
        "prev_id": None,
        "prev_changed_lines": None,
    }
    unknown = set(overrides) - ROW_KEYS
    assert not unknown, f"test setup: unknown row keys {unknown}"
    row.update(overrides)
    return row


def rows_in_order(outcomes: Sequence[str], *, start: int = 0, prefix: str = "r", **common):
    """Usable rows with the given outcomes, one second apart, ids ascending."""
    return [
        make_row(
            id=f"{prefix}{i:04d}",
            created_at=ts(start + i),
            outcome=outcome,
            cand_tree=f"cand-{prefix}{i:04d}",
            **common,
        )
        for i, outcome in enumerate(outcomes)
    ]


def usable_counts(promoted: int = 0, rejected: int = 0, failed: int = 0, **common):
    """Usable rows with exactly this many rows per class."""
    outcomes = ["promoted"] * promoted + ["rejected"] * rejected + ["failed"] * failed
    return rows_in_order(outcomes, **common)


# --------------------------------------------------------------------------
# tokenizer
# --------------------------------------------------------------------------


def build_tokenizer(path: Path) -> Path:
    """A tiny word-level tokenizer file.

    Whitespace pre-tokenizer (words, and runs of punctuation, are the pieces),
    unknown pieces map to [UNK], and a post-processor that would wrap every
    encoding in [CLS] .. [SEP] if special tokens were requested. Counting with
    no special tokens therefore gives the number of pieces.
    """
    from tokenizers import Tokenizer, models, pre_tokenizers, processors

    vocab = {"[UNK]": 0, "[CLS]": 1, "[SEP]": 2, "hello": 3, "world": 4, "foo": 5}
    tokenizer = Tokenizer(models.WordLevel(vocab, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.post_processor = processors.TemplateProcessing(
        single="[CLS] $A [SEP]",
        special_tokens=[("[CLS]", 1), ("[SEP]", 2)],
    )
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tokenizer.save(str(path))
    return Path(path)


# --------------------------------------------------------------------------
# JSON walking, for files whose layout the contract leaves open
# --------------------------------------------------------------------------

HEX64 = re.compile(r"[0-9a-f]{64}")


def strings_in(node) -> Iterator[str]:
    """Every string in a JSON value, keys included."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, Mapping):
        for key, value in node.items():
            yield from strings_in(key)
            yield from strings_in(value)
    elif isinstance(node, (list, tuple)):
        for item in node:
            yield from strings_in(item)


def hash_pairs(manifest) -> dict[str, str]:
    """Find path -> sha256 associations in a manifest of unknown layout.

    Understands {path: sha}, {path: {"sha256": sha, ..}} and lists of
    {"path": path, "sha256": sha} records.
    """
    found: dict[str, str] = {}

    def walk(node):
        if isinstance(node, Mapping):
            for key, value in node.items():
                if isinstance(value, str) and HEX64.fullmatch(value):
                    found[key] = value
                elif isinstance(value, Mapping):
                    hashes = [
                        v for v in value.values()
                        if isinstance(v, str) and HEX64.fullmatch(v)
                    ]
                    if len(hashes) == 1:
                        found[key] = hashes[0]
            strs = [v for v in node.values() if isinstance(v, str)]
            hashes = [s for s in strs if HEX64.fullmatch(s)]
            others = [s for s in strs if not HEX64.fullmatch(s)]
            if len(hashes) == 1:
                for other in others:
                    found.setdefault(other, hashes[0])
            for value in node.values():
                walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(manifest)
    return found


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def files_under(root: Path) -> dict[str, bytes]:
    """Every file below root, as posix relative path -> bytes."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(Path(root).rglob("*"))
        if path.is_file()
    }


# --------------------------------------------------------------------------
# running the command line
# --------------------------------------------------------------------------


def subprocess_env() -> dict[str, str]:
    env = git_env()
    inherited = os.environ.get("PYTHONPATH")
    env["PYTHONPATH"] = os.pathsep.join(
        [str(REPO_ROOT)] + ([inherited] if inherited else [])
    )
    return env


def run_census(*args, timeout: int = 180) -> subprocess.CompletedProcess:
    """`python -m census <args>` from the repository root, offline."""
    return subprocess.run(
        [sys.executable, "-m", "census", *[str(a) for a in args]],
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
    return [json.loads(line) for line in Path(path).read_text().splitlines()]
