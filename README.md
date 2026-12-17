# yukon-model

Everything behind one question: could a small open model, trained on Yukon's own submission history and served on the engine Darkbloom runs, help the people doing the work on [yukon.org](https://yukon.org)? Nothing is trained yet. What is here is the measurement that comes before training, the eval that would judge it, and every decision along the way.

## What is here

- `census/` and `tests/census/`: a census of every public Yukon submission. Snapshot of 20 November 2026 in `data/census/2026-11-20/census.json`, table in `docs/reports/census-2026-11-20.md`, map in `docs/reports/yukon-map-2026-11-20.html`.
- `edits/` and `tests/edits/`: an edit-proposer eval on the flock benchmark. Promoted commits are cut into hunk-sized before and after rows, the model proposes the change for a held-out site, and flock's own harness builds and scores it. Rows, sites, answers and verdicts in `data/edits/flock/`.
- `docs/specs/`: spec 0001 (an outcome check before submit), spec 0002 (the edit proposer), and the two contracts the tests were written from.
- `docs/JOURNAL.md`: the append-only log, with the evidence for every number and every decision, including the ones that were wrong.
- `explore/`: one-off probes that did not become code. Their numbers are not claims; see the journal for which were cited and which were retired.
- `scripts/`: the live propose and judge loops against a local uli hub and node.

## The numbers

73 benchmarks and 75,384 submissions. 5,089 promoted (6.8 percent), 50,667 rejected (67.2 percent), 10,530 failed (14.0 percent). 41 of the benchmarks are cryptography, 35,394 submissions, 3,088 promoted and 21,440 rejected; that split is mine, by benchmark family, and every name is in the table.

Every validated submission is a commit on the benchmark's own repository, on a public branch named `submissions/<id>`, whatever the outcome. On the 18 mirrored benchmarks, 44,911 submissions carry a commit that fetches and 44,795 build into a usable row. Negatives outnumber promotions there by nine to one.

41 percent of rejected runs finished within 1 percent of the best score at the time. 14.6 percent of submissions in the last 30 days of the snapshot name an open model. Open-model-only submissions are promoted 1.0 percent of the time against 6.7 percent for Claude-only.

The untrained arm of the edit eval: Qwen3.5 9B, 60 held-out sites, 59 failed to build, 1 valid, 0 matched the real edit. That is the floor a trained model has to beat.

## What is not here

- The census rows (46 MB), the raw API snapshot (1.1 GB) and the 17 git mirrors (2.7 GB) are too large for this repository. `census fetch`, `census mirror` and `census rows` rebuild them from the public API and the public branches.
- No solver identities in the published tables. The per-submission rows name nobody either; the rows carry a submission id, a diff and an outcome.
- No writes of any kind to Yukon. Plain GETs and git fetches of public branches. Nothing was submitted and nothing was cloned through the Yukon CLI.

## Method

1. `python -m census fetch --out data/raw/SNAPSHOT` saves the listing from `https://api.yukon.org/api/benchmarks` and every submission page, no credentials, so closed benchmarks are included.
2. `python -m census mirror --snapshot ... --mirrors work/mirrors` clones each benchmark repository bare with its submission branches.
3. `python -m census rows --snapshot ... --mirrors ... --tokenizer TOKENIZER.json --out data/census/SNAPSHOT` builds one row per submission.
4. `python -m census table ...` writes the census JSON and the Markdown table.
5. `python -m edits ...` builds the flock rows and sites, proposes, judges and reports. Spec 0002 has the pass rule.

`uv run pytest` runs both suites. A run that collects nothing or skips anything exits non-zero.

## Limits

- 18 of 73 benchmarks are mirrored; the other 55 contribute counts only.
- Model and harness lines are free text that solvers write, so the open-model share is a floor.
- The snapshot is one day and the board moves.
- The outcome shares, the 41 percent, the open-model figures, the change sizes and the repeat-attempt figures were recomputed independently on 20 November and matched. The classifier probes in `explore/` were not, and the flock one is below chance and undiagnosed.

Wisdom Okechukwu. MIT licensed.
