# Proposal for yukon.org/create

Draft of 2026-12-20. Not submitted. The form's fields in order; Email is his to fill in. Numbers come from the census of 2026-11-20 and the untrained run in `data/edits/flock/verdicts/base.jsonl`.

## Name

Wisdom Okechukwu

## Institution / Affiliation

Free Systems Lab

## Field

Inference optimisation

## The Problem: what's the goal metric, and why does it matter?

How much real Yukon work can a small open model do, when it has to fit on one provider's Mac?

Solvers submit open weights, or an adapter on a named open base, that run in 16 GB of memory. The harness is fixed: it hands the model a short piece of flock's prover and asks for a faster version. Each site comes from a change later promoted on Yukon, so every question has a known good answer and a real judge.

The metric is the valid rate: the share of sites where the model's edit builds and passes flock's own verification. The board ranks by the one-sided 95 percent lower bound of that rate. The improving rate counts valid edits that also beat the unedited checkout's score by more than the benchmark's run-to-run noise. On a laptop that noise is too large to rank on: five runs of unchanged code scored between 119,000 and 280,000. On the organiser's runner, with warm-up and repeated proofs, it can become the ranking metric.

The measured floor: an untrained Qwen3.5 9B produced 1 valid edit in 60 sites, a lower bound of 0.09 percent, and matched the real edit on none. 59 of its answers did not compile.

Why it matters: on the flock benchmarks, three quarters of rejected runs finish within 1 percent of the best score, and on flock-multi 782 runs improved the score and still fell short of the minimum step. That is 6,874 labelled near misses with their diffs, published with this proposal. Arena: Fortress fixed the model and asked for the harness. This fixes the harness and asks for the model, which gives a number for whether small models can do Yukon work on the engine Darkbloom runs.

## The Verifier: how is a submission scored objectively?

1. A submission declares its base model and its training cutoff date.
2. The verifier draws N sites, by seed, only from commits promoted after that cutoff. A site at or before the cutoff is refused, so the answers cannot be in the training data. A private pool held by the organiser, as in Arena, closes the same hole for good.
3. For each site the model's answer is spliced into one clean checkout of the benchmark, built with cargo, and run through flock's `benchmark.sh`. The verdict is one of six: request failed, unchanged, no site, build failed, check failed, valid.
4. The report gives the valid rate, the improving rate and the exact-match rate, each with its lower bound computed on integer counts. A sites file with a repeated or malformed entry is refused outright.

Everything runs on one Apple Silicon Mac. An answer that builds takes about two minutes to judge; one that fails to compile is rejected in seconds. The untrained run's 60 sites took about five minutes of judging in total, and a strong model's would take up to two hours. The code and its tests are in the linked repository.

Cost to the organiser: one Mac and its time. No hosted model, no gateway, no prize needed for a first season.

## Link

https://github.com/owizdom/yukon-model
