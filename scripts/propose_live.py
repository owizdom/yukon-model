"""Ask a running hub for one proposal per site and save the answers.

    uv run python scripts/propose_live.py MODEL OUT_FILE [N_SITES]

Sites are the judged 60 first, then the next ones in the seeded order used to draw them.
"""
import json, os, random, sys, urllib.request
from edits import judge, propose

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HUB = os.environ.get("ULI_HUB", "http://127.0.0.1:18080")
KEY = open(os.path.join(ROOT, "work/uli-hub/key")).read().strip()


def post(body):
    req = urllib.request.Request(
        HUB + "/v1/chat/completions", data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.loads(resp.read())


def ordered_sites(n):
    sites = [json.loads(line) for line in open(os.path.join(ROOT, "data/edits/flock/sites.jsonl"))]
    found = []
    for s in sites:
        try:
            text = open(os.path.join(ROOT, "work/flock-base", s["path"]), encoding="utf-8", errors="surrogateescape").read()
        except FileNotFoundError:
            continue
        if judge.locate(text, s["before"]) is not None:
            found.append(s)
    random.Random(0).shuffle(found)
    judged = set(json.load(open(os.path.join(ROOT, "data/edits/flock/judged-sites.json"))))
    assert {s["site"] for s in found[:60]} == judged, "seeded order no longer matches the saved judged sites"
    return found[:n]


if __name__ == "__main__":
    model, out = sys.argv[1], sys.argv[2]
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 200
    results = []
    for i, site in enumerate(ordered_sites(n)):
        results += propose.run([site], model, post)
        propose.write(out, results)
        print(i + 1, results[-1]["error"] or len(results[-1]["answer"]), flush=True, file=sys.stderr)
