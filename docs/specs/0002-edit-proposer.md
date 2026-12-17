# Spec 0002: a small open model that proposes edits for one Yukon challenge

- Status: APPROVED by Wisdom on 2026-11-20 ("yes write the one-page plan, lets go, after the plan, run it"). Any run that loads the model on his Mac still waits for his yes at Checkpoint B.
- Owner: architect (Fable 5.2, claude-fable-5-2)
- Replaces the job in spec 0001. Spec 0001's census stays as built.

## 1. Why

Yukon decides every submission by running it. Tests on the public record on 2026-11-20 found no way to tell a winning change from a losing one by reading it. So the model stops judging and starts proposing. The challenge's own run stays the judge.

About half of the winning edits on six challenges fit uli's 256-token row when they are cut into small before and after pieces. uli is used as it is. The base model and the row size are settings.

## 2. Objective

One challenge (`eigenlabs/flock-challenge`), one base model (Qwen3.5 9B), one adapter.

Given a small piece of flock's code, does the tuned model propose a valid edit more often than the same model untrained? Valid means the edit changes the code, builds with flock's own command, and every proof passes flock's own verifier.

The pass rule was written on 2026-11-20, before any run. Passes when the tuned model's valid-edit rate beats the untrained model's by 10 points on the same sites, with a paired 95% interval that excludes zero. A fail is reported as a fail.

## 3. Non-goals

- No change to uli. No Yukon submission. No post on any repo. No paid call. No Claude in the loop.
- No claim about official flock scores. Local speed numbers are reported and carry no pass rule.
- No second challenge and no second base model.
- No claim that winning edits teach more than losing ones. A plain-compressor control on 2026-11-20 found past losing edits predict future winning lines nearly as well as past winners do (flock: 10% against 17% smaller). The primary result supports one sentence only: training on the challenge's own edit history raises the valid-edit rate.

## 4. Design

```mermaid
flowchart TB
  A[flock's promoted commits, public git] --> B[cut into before and after pieces that fit 256 tokens]
  B --> C[earliest 80 percent of commits: training rows]
  B --> D[latest 20 percent of commits: test sites]
  C --> E[uli trains one adapter, 400,000 tokens at most]
  D --> F[untrained and tuned model each propose an edit per site]
  E --> F
  F --> G[apply to flock at one fixed base commit, build, run flock's verifier]
  G --> H[valid-edit rate per arm, paired interval]
```

- A row is one hunk of one promoted commit: the code before, then the code after. Rows come from git only. No note text exists anywhere in this pipeline.
- A row is kept only when the whole chat row fits 256 tokens under the model's own chat template.
- Training rows come from the earliest 80% of promoted commits by time. Test sites come from the latest 20%. No test commit is older than any training commit, so every test edit is later than everything the model trained on. A challenge drifts as its code moves, and a test on older edits would hide stale proposals.
- Within the budget, the training rows kept are the latest ones of the training period.
- The base commit is the last promoted commit of the training period. A test site is used only when its before text still appears exactly once in the base commit's file.
- Both arms get the same prompt, temperature 0, at most 200 new tokens. Code fences are stripped from both arms' answers before applying.
- The judge applies one proposal at a time to the base commit, builds with the command in flock's `benchmark.sh`, and runs flock's harness at smoke size so its verifier checks every proof.
- The number of judged sites is fixed from the smoke timing alone, before any arm's answer is seen. Target 60, total judge time at most 6 hours.

## 5. Measures

| Measure | Role |
|---|---|
| Valid-edit rate, tuned minus untrained, paired bootstrap 95% | Primary. Carries the pass rule. |
| Share of proposals identical to the real winning edit, over all test sites | Secondary. Reported. |
| Local speed of each valid edit against the base commit, 5 trials at smoke size | Secondary. Reported with its spread. No pass rule. |
| Share of proposals that do not change the code | Reported for both arms. |

## 5a. Second run, queued by Wisdom on 2026-11-20

A third arm answers whether winners matter. It runs only if the primary passes, and it needs his yes for the Mac like any other run.

- Same base model, same token budget, same epochs, same test sites, same judge.
- Matched to the winners arm: the same challenge, the same training period, and the same number of rows. Losing edits are more plentiful, so the arm takes the latest rows of the period up to the winners arm's row count. An unmatched comparison would measure data volume.
- Training rows come from hunks of rejected submissions that scored 1% or more worse than the best score at the time, in the same training period, cut and filtered by the same rules.
- Reported: its valid-edit rate, and the paired difference between the winners arm and the losing-edits arm with a 95% interval.
- If the interval of that difference includes zero, the report says that any recent submissions train the model about as well as winners do.

## 6. Acceptance tests

T = automated. L = live run.

| # | Test | Type | Passes when |
|---|---|---|---|
| P1 | Rows | T | Same inputs give byte-identical files; every row fits 256 tokens under the chat template; every test commit is newer than every training commit; the training file passes uli's dataset rules |
| P2 | Judge | T | A proposal that does not apply, one identical to the before text, one that fails the build, one that fails the check and one that passes are each classified correctly, with the build and check commands injected |
| P3 | Proposal runner | T | With a fake model endpoint, every site gets one saved answer per arm and a failed request is recorded as failed |
| P4 | Smoke | L | The base commit builds and passes flock's verifier on this Mac; seconds per build and per check are saved |
| P5 | Training | L | uli finishes inside 400,000 tokens and the adapter answers a request |
| P6 | Both arms | L | Every judged site has a verdict for both arms, saved |
| P7 | Report | T | One script rebuilds every reported number from saved files |
| P8 | Losing-edits arm | L | Gated on the primary passing. Trained and judged as in 5a, results saved |

The suite fails on zero tests run or any test skipped.

## 7. Pre-mortem: it showed nothing. Why?

| # | Failure | What this spec does |
|---|---|---|
| 1 | The tuned model only learned the output format, so it wins on formatting alone | Fences are stripped for both arms, the prompt states the format, and the no-change share is reported per arm |
| 2 | Both arms mostly copy the code back unchanged | An unchanged proposal is not valid |
| 3 | A 200-token training step is far slower than a 70-token one | A short timed smoke job comes first; Checkpoint B shows the measured time before the full run |
| 4 | Each build takes many minutes | Site count is set from the smoke timing before answers are seen |
| 5 | Valid edits are valid because they are trivial | The match rate against real winners and the local speed are reported beside the primary |
| 6 | The Mac runs out of memory with the model and a Rust build together | Proposals are generated first and saved; the model is stopped before judging starts |
| 7 | It reads as "the small model wins Yukon" | The claim is the valid-edit rate against the untrained model on one challenge, on this Mac |

## 8. Tracks

| Track | Owns | AT |
|---|---|---|
| Rows | `edits/rows.py`, `edits/template.py`, tests | P1 |
| Judge | `edits/judge.py`, tests | P2, P4 |
| Runner and report | `edits/propose.py`, `edits/report.py`, tests | P3, P5 to P7 |

## 9. Rollout, rollback, removal

- Rollout: nothing leaves this Mac. Publishing is his decision after the result.
- Rollback: delete the adapter file and `data/edits/`.
- Removal: `edits/` and `explore/` can be deleted without touching `census/`.

## 10. Checkpoints

- B, before any run that loads the model: row count, token total, measured seconds per step, time estimate. Wait for his yes.
- C, with the result: both rates, the interval, and a plain pass or fail.
