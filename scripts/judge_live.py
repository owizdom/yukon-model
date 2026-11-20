"""Judge saved proposals for the 60 fixed sites against flock at the base commit.

    PYTHONPATH=. uv run python scripts/judge_live.py ANSWERS_FILE OUT_FILE

Build is the cargo command from flock's benchmark.sh. Check is flock's benchmark.sh with one
measured proof and no warm-up, so flock's own verifier decides. Results are appended as they
finish, and a site already in OUT_FILE is not judged again.
"""
import json, os, subprocess, sys, time
from edits import judge

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work/flock-base")
ENV = dict(os.environ, CARGO_INCREMENTAL="0", CARGO_NET_OFFLINE="true", RUSTFLAGS="-C target-cpu=native",
           PATH=os.path.expanduser("~/.cargo/bin") + ":" + os.environ["PATH"])


def build(workdir):
    start = time.monotonic()
    try:
        r = subprocess.run(["cargo", "+1.97.0", "build", "--locked", "--offline", "--profile", "challenge",
                            "--manifest-path", os.path.join(workdir, "Cargo.toml"),
                            "--target-dir", os.path.join(workdir, "target/challenge-candidate"),
                            "-p", "flock-benchmark-worker"], cwd=workdir, env=ENV, capture_output=True, timeout=1200)
        ok = r.returncode == 0
    except subprocess.TimeoutExpired:
        ok = False
    return ok, time.monotonic() - start


def check(workdir):
    start = time.monotonic()
    score_path = os.path.join(workdir, "score.json")
    try:
        r = subprocess.run(["./benchmark.sh"], cwd=workdir, capture_output=True, timeout=1500,
                           env=dict(ENV, BLAKE3_RUNS="1", BLAKE3_WARMUP_RUNS="0", BENCHMARK_OUTPUT_DIR="bench-judge"))
        ok = r.returncode == 0 and os.path.exists(score_path)
    except subprocess.TimeoutExpired:
        ok = False
    score = json.load(open(score_path)).get("score") if ok else None
    return ok, score, time.monotonic() - start


if __name__ == "__main__":
    answers_file, out = sys.argv[1], sys.argv[2]
    sites = {json.loads(l)["site"]: json.loads(l) for l in open(os.path.join(ROOT, "data/edits/flock/sites.jsonl"))}
    wanted = json.load(open(os.path.join(ROOT, "data/edits/flock/judged-sites.json")))
    answers = {json.loads(l)["site"]: json.loads(l) for l in open(answers_file)}
    done = {json.loads(l)["site"] for l in open(out)} if os.path.exists(out) else set()
    for name in wanted:
        if name in done:
            continue
        assert subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=WORK, capture_output=True).stdout == b"", "base checkout is not clean"
        result = judge.judge(sites[name], answers[name]["answer"], WORK, build, check)
        with open(out, "a") as f:
            f.write(json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n")
        print(name, result["verdict"], result["build_seconds"] and round(result["build_seconds"]), flush=True, file=sys.stderr)
