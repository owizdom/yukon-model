"""Run flock's benchmark N times on the unchanged base checkout and save the scores.

    PYTHONPATH=. uv run python scripts/noise_live.py N OUT_FILE

Same build and same one-proof check as judge_live.py, no edit applied, so the spread of
these scores is the run-to-run noise a single judged score carries.
"""
import json, subprocess, sys
from judge_live import WORK, build, check

if __name__ == "__main__":
    n, out = int(sys.argv[1]), sys.argv[2]
    assert subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=WORK, capture_output=True).stdout == b"", "base checkout is not clean"
    ok, seconds = build(WORK)
    assert ok, "base build failed"
    print("build", round(seconds), flush=True, file=sys.stderr)
    for i in range(n):
        ok, score, seconds = check(WORK)
        with open(out, "a") as f:
            f.write(json.dumps({"run": i, "ok": ok, "score": score, "seconds": seconds}, sort_keys=True) + "\n")
        print(i, ok, score, round(seconds), flush=True, file=sys.stderr)
