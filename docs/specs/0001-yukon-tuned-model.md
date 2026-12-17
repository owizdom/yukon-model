# Spec 0001: a small open model trained for Yukon work

- Status: APPROVED for Q1 only (AT0 to AT5) by Wisdom on 2026-11-20, with the four decisions in section 10. Q2 (AT6) is not approved: it has no dollar cap.
- Owner: architect (Fable 5.2, claude-fable-5-2)
- Date: 2026-11-20
- Builds on: uli (training), bloomcall experiments 1 and 2 (agent work on Darkbloom models)

## 1. Why

JT Rose's letter of 19 Nov 2026 says Yukon improves Darkbloom, and that Darkbloom "can supply affordable compute and inference, for more ambitious research on Yukon". Sreeram Kannan's post the same day says "once smaller models become capable of doing research, Yukon can start driving utilization of Darkbloom".

The first direction exists. The second needs a small open model that is useful inside a Yukon solve loop. This spec trains one and measures it.

The loop this spec closes once:

```mermaid
flowchart TB
  A[Public Yukon history: submissions and outcomes] --> B[uli trains an adapter on a Mac]
  B --> C[The engine Darkbloom runs serves base model plus adapter]
  C --> D[The model works inside a Yukon solve loop]
  D --> A
```

## 2. Facts read from source on 2026-11-20

- Yukon lists 40 open benchmarks: cryptography, cryptanalysis, Lean and Rocq proofs, Rust speed, math, and one agent-harness challenge (`yukon benchmark list`).
- That agent-harness challenge, `arena-fortress-s0`, fixes one small model (z-ai/glm-5.3-flash) and ranks the harness around it. It closes 24 Nov 2026. Eigen is already asking what a small model can do with the right scaffolding.
- Every submission is public with an outcome (promoted, rejected, failed), a model line, a harness line and a note of at least 5 KiB (yukon-cli skill).
- Yukon traces are private to the solver's account and the CLI cannot read them back. Other solvers' traces are not a data source.
- Rejected submissions can be restored locally "when they have a recorded commit". How many have one is unknown.
- ecdsa.fail had 1,181 submissions on 11 Sep 2026 (515 promoted, 442 rejected, 218 failed). It stays open until 1 Jan 2027.
- uli trains a Qwen3.5 9B adapter on labelled rows and serves it on EngineV2. Measured rate on a rented 24 GB Mac mini: about 79,000 training tokens an hour.
- Unknown: whether Darkbloom's live network can load an adapter from outside the team. `/v1/models` needs a key and was not read.

## 3. Objective

One benchmark, one base model (Qwen3.5 9B), one adapter, two questions.

- Q1, offline. A candidate change arrives as a source diff. The model answers one word: promoted, rejected or failed. Trained on the earliest 80% of submissions by date and tested on the latest 20%, is the adapter more accurate than the same base model with no adapter?
- Q2, in the loop, gated on Q1. In one 8-hour solve run where Claude plans and the tuned model screens each candidate before the benchmark runs: what share of tokens did the open model serve, how many benchmark runs did it save, and did any verified improvement land?

Done means one report built from saved run files by one script, holding: the data census, Q1 balanced accuracy for majority guess, base and tuned with 95% intervals, and, if the gate opens, the Q2 counts.

Q1 passes when the tuned model beats the base model by 10 points of balanced accuracy on at least 100 test rows, with an interval that excludes zero. If Q1 fails, the report is published as a negative result and Q2 does not run.

## 4. Non-goals

- The model does not write the changes. It screens them. Writing them is a later spec that needs Q1 to pass first.
- No claim that the model runs on Darkbloom's network. It runs on the engine Darkbloom runs, on a Mac we control.
- No retraining loop. The cycle in section 1 runs once.
- No second benchmark, no second base model, no hyperparameter search.
- No Yukon submission made by the model in Q1.
- No new uli features. If uli cannot train on a row, the row is shortened.

## 5. Design

### Data

- Step 0 is a census of each candidate benchmark: submissions by outcome, how many have a recoverable diff, model-line counts, diff sizes. It costs nothing and decides the benchmark.
- The benchmark needs at least 300 submissions with a recoverable diff and at least 60 in the smallest class. If none qualifies, the spec stops here.
- A row's input is the diff of the editable paths against the frontier it was built on, cut to a fixed token budget, plus the frontier score at that time.
- The submission note is never part of the input. Notes are written after the result and state it.
- The split is by submission time. No test row is older than any training row.

### Training and serving

- uli trains the adapter. Training budget: 400,000 tokens, about 5 hours at the measured rate. One run.
- The same EngineV2 process serves base and tuned for the test set, so the comparison differs only in the adapter.

### The loop (Q2)

- Harness: the bloomcall bridge from experiment 2. Claude proposes a change, the tuned model screens it, the benchmark runs only on changes it passes.
- One run of 8 hours wall time on the chosen benchmark, with a dollar cap set at approval.
- Every screened change is also logged with what the benchmark would have said for a random tenth, so wrong rejections are counted.

## 6. Acceptance tests

T = automated. L = live run.

| # | Test | Type | Passes when |
|---|---|---|---|
| AT0 | Census | L | A table per candidate benchmark exists and one benchmark meets the row minimums |
| AT1 | Dataset build | T | Same inputs give byte-identical rows; no note text in any input; every test row is newer than every training row |
| AT2 | Base eval | L | Base model answers every test row with one of the three words, results saved |
| AT3 | Training | L | uli finishes inside the token budget and the adapter loads |
| AT4 | Tuned eval | L | Same test rows, results saved, intervals from a paired bootstrap |
| AT5 | Report | T | One script rebuilds every number in the report from saved files |
| AT6 | Loop run | L | Gated on Q1. One 8-hour run completes under the cap with token share, runs saved and wrong rejections counted |

The suite fails on zero tests run or any test skipped.

## 7. Pre-mortem: results day and it showed nothing. Why?

| # | Failure | Mitigation in this spec |
|---|---|---|
| 1 | The model read the answer in the note | Notes are excluded from inputs; AT1 checks it |
| 2 | Too few rejected changes have a recoverable diff | AT0 gate, before any training |
| 3 | The outcome is mostly luck, so no diff predicts it. On ecdsa.fail any change re-rolls a random validation draw | The census reports how often an identical idea was both rejected and promoted; a benchmark that is mostly luck is not chosen |
| 4 | Diffs do not fit a 9B context on a 16 GB Mac | Fixed token budget; the report states how many rows were cut |
| 5 | Good offline, useless in the loop | Q2 measures it, and Q1 alone is reported as a screening result only |
| 6 | It reads as "a small model replaces Claude" | The claim is token share at an equal outcome, in the letter's own terms |
| 7 | Darkbloom cannot serve an outside adapter | Wording is fixed in section 4; serving on the network is Eigen's decision |
| 8 | The 8-hour run costs more than it shows | Dollar cap approved before AT6; one run |
| 9 | The spec grows as bloomcall spec 0008 did, seven revisions and no run | One benchmark, one model, one adapter, two questions. New ideas go to a later spec |

## 8. Tracks

| Track | Owns | Depends on | AT |
|---|---|---|---|
| Data | census script, dataset builder | none | AT0, AT1 |
| Train and eval | uli job config, eval runner, report script | Data | AT2 to AT5 |
| Loop | screen step in the bridge, run log | Q1 pass | AT6 |

## 9. Rollout, rollback, removal

- Rollout: results go out as bloomcall experiment 4, after his go on the text. The adapter and dataset builder are published with the report.
- Rollback: nothing is deployed. Deleting the adapter file and the report removes it.
- Removal: the screen step in the bridge is deleted if Q1 fails.

## 10. Decisions

The draft asked four questions. Wisdom answered them on 2026-11-20.

| # | Question in the draft | Decision |
|---|---|---|
| 1 | Screen first, or write changes from day one? | The model screens candidate changes with a one-word answer (promoted, rejected, failed). It does not write the changes in this spec. |
| 2 | Home: bloomcall experiment 4, or a new repository? | Code lives in a new local git repo at `~/Desktop/code/yukon-model`. No remote and no push. If the results are worth publishing they go out later as bloomcall experiment 4, and he decides that. |
| 3 | The dollar cap for the 8-hour run | No cap is set. Q2 (AT6) does not start. When Q1 has passed, work stops and he is asked for a cap. |
| 4 | Whether to ask Kydo about loading an adapter on a Darkbloom provider | Nobody contacts Kydo or anyone at Eigen. That ask is his to make. |

Checkpoints where work stops for his answer: A after the census (AT0), B before any uli training run, C with the Q1 result.
