# 0003: near-miss corpus, verifier, challenge proposal

Status: APPROVED 2026-12-20 ("yes, lets get to wrok, approved go"). Q1 to Q4 unanswered: defaults are no paid run, Free Systems Lab, name left open, thread post is his. Supersedes the training plan in 0001 and the single-arm study in 0002: no model is trained under this spec.

## Why this spec exists

His decision on 2026-12-20: "we are done with the model idea, we focus on the dataset, eval and challenge proposal." The reasoning, in his words from the same day: Eigen's old products died building for demand that never came, and uli has a working trainer and no one asking to train. This spec builds the three things that create the ask instead of the thing that answers it.

## Objective

By 2027-01-09, three artifacts exist and are public:

1. A near-miss corpus for flock and flock-multi: every rejected run within 1 percent of the frontier it was built on, with the diff, the score, the frontier score and the rejection reason, and the "improved but fell short of the minimum" rows marked as their own class.
2. The edit eval from 0002 runnable as a verifier: any local open-weights model in, a report out, on sites the model cannot have seen.
3. A challenge proposal written against the five fields of yukon.org/create, ready for him to submit.

## Non-goals

- No training, no uli change, no model download beyond what is already on the Mac.
- No paid model calls unless he approves a capped spend (open question Q1).
- No cryptography benchmarks in v1. Near-miss share there is 5 to 24 percent; on flock-multi it is 90 percent and on flock 66 percent (recompute of 2026-12-20).
- No contact with Yukon or Eigen beyond the form and the thread he already posts in.
- No change to the census code or its numbers.

## Prior art on Yukon, read 2026-12-20

Yukon ran Arena: Fortress season 0 (2026-11-06 to 2026-11-23, category "agent-harness", setter brandon-eigenlabs, source Layr-Labs/arena-fortress). Its shape: one fixed cheap hosted model, solvers submit the harness, scoring on a private seasonal pool with local runs on public seeds unranked, score is a one-sided 95 percent lower bound, attempts per tier, the organiser pays for the model, no cash prizes in season 0 ("you compete for rank and credit"), attribution required. Its stated question: "how much can a harness get out of one fixed model?"

This proposal is that challenge inverted: one fixed harness and one fixed task drawn from real Yukon work, solvers submit the model. The question: how much can a small open model that fits on a provider's Mac do on Yukon's own work? That is the measurement behind Sreeram Kannan's stated condition (Blockworks, 2026-12-17): once smaller models can do research, Yukon starts driving Darkbloom utilisation.

## Acceptance tests

| id | test | pass |
|---|---|---|
| A1 | `python -m nearmiss extract --rows data/census/2026-11-20 --mirrors work/mirrors --bench flock,flock-multi --out data/nearmiss/` writes one JSONL per benchmark | row counts equal the recompute: 3,663 flock, 3,287 flock-multi, minus rows with no fetchable diff, each dropped row listed with its reason |
| A2 | every row carries `score`, `frontier_score`, `reason_class` in {did_not_improve, improved_but_short}, `diff_tokens`, `diff_sha256` and the diff bytes are in the release tar | a test re-reads 50 random rows and matches the diff bytes against the mirror |
| A3 | `python -m nearmiss table` writes the per-benchmark near-miss table into README between two markers | the README numbers are generated, and a test fails if the committed README differs from the generated one |
| A4 | release tar of the diffs under 100 MB, `SHA256SUMS` committed | `shasum -c` passes on a fresh download |
| A5 | `python -m edits verify --model DIR --since DATE --n N --seed S --out report.json` draws N sites only from commits promoted after DATE | a test seeds a fake ledger with commits on both sides of DATE and asserts every drawn site postdates it; a site before DATE is a hard refusal, not a warning |
| A6 | the report carries valid rate, improving rate (built and scored better than its parent) and match rate, each with a one-sided 95 percent lower bound on integer counts | tests pin the interval level and the integer arithmetic (the 0002 float bug cannot recur) |
| A7 | the untrained Qwen3.5 9B rerun on the fixed 60 sites of 0002 reproduces 1 valid of 60 | regression, run once, logged with the command |
| A8 | wall time for N=60 on the 16 GB Mac is under 3 hours, measured, in the journal | timing from a real run, not a projection |
| A9 | `docs/proposal/yukon-create.md` holds the five fields, each under 300 words, passes prose-check, and the Problem field states the metric and the measured floor | file exists, check passes, the floor number matches A7 |
| A10 | README has a Kill criteria section with two dates | 2027-01-31 for corpus use, 2027-03-31 for the proposal |

A full `uv run pytest` with the tripwire passes before each commit. The suite today: 557 tests, 0 skipped.

## Pre-mortem: it is 2027-03-31 and this is parked. Why?

1. Leakage made the verifier worthless: every held-out site comes from a public promoted commit, so any solver can train on the answer. Fix in A5: the verifier only draws sites promoted after the submission's declared training cutoff, and the proposal asks Yukon for a private pool like Arena's. Local runs on public sites are unranked.
2. A frontier API model won the board and nobody trained anything. Fix: open weights only, run by the verifier on the organiser's Mac under a RAM cap. That is the point of the measurement, and it matches Darkbloom's fleet.
3. The model only learned the format. Fix in A6: valid rate and improving rate reported apart, as 0002's pre-mortem already said.
4. Yukon did not shortlist it because nobody sponsors it. Fix: the proposal costs the organiser one Mac and about two hours a submission, needs no prize (Arena season 0 had none), and measures something their CEO said he wants measured.
5. Nobody used the corpus. The Jan 31 kill date says what "nobody" means: fewer than five people who are not us downloaded the tar or opened an issue.
6. The 89 percent of near misses that are "did not improve" are mostly resubmissions of the frontier with small changes. Fix in A1: `reason_class` keeps the 2,357 "improved but short" rows separate; the README reports both.
7. We spent the month on the verifier and never wrote the proposal. Fix: T3 starts on day one and has no code dependency; the proposal cites A7's existing floor.

## Tracks and owned files

| track | owns | who |
|---|---|---|
| T1 corpus | `nearmiss/*.py`, `tests/nearmiss/*`, `data/nearmiss/**`, `SHA256SUMS` | test-writer then implementer (Sonnet) |
| T2 verifier | `edits/verify.py`, `edits/split.py`, `edits/cli.py` (verify subcommand only), `tests/edits/test_verify.py`, `tests/edits/test_split.py` | test-writer then implementer (Sonnet) |
| T3 proposal and README | `docs/proposal/yukon-create.md`, `README.md`, `docs/specs/0003-*.md` | orchestrator, with his words |
| review | fresh contexts, reviewer on Fable, verifier on Opus | after T1 and T2 pass |

T1 and T2 touch no common file. T3 waits for A7's number only.

## Open questions for him

- Q1: one paid run of a frontier model through an API on the same 60 sites, so the proposal shows the ceiling as well as the floor. Estimated $20 to $50. Yes or no.
- Q2: the form's Institution field. Free Systems Lab, as every other application.
- Q3: the challenge name. Three free options to pick from or replace: nearmiss, pilot.fast, flock.pilot.
- Q4: the thread follow-up with the per-benchmark numbers: post today, or after the corpus is up.

## What this spec does not claim

- That near misses contain research ideas. The 2,357 rows improved a score and fell short of a threshold; what they contain is not measured here.
- That Yukon will accept the proposal, or that a private pool will be offered.
- That any model will beat 1 of 60. Nothing is trained under this spec.
