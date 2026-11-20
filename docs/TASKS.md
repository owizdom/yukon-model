# TASKS: spec 0001, a small open model trained for Yukon work

Spec: `~/Desktop/docs/yukon-model/0001-yukon-tuned-model.md`. Approved for Q1 only (AT0 to AT5) on 2026-11-20.

Every track owns a disjoint file list. An agent writes only inside its own list; anything else is a stop-and-report. Implementers never run git; the orchestrator commits, and only after Wisdom says so.

| Track | Branch | Worktree | Owns | AT |
|---|---|---|---|---|
| Census tests | none yet (no commits made) | main checkout | `tests/conftest.py`, `tests/census/**` | AT0 (C1 to C9) |
| Census | none yet (no commits made) | main checkout | `census/**` | AT0 |
| Dataset | not opened | not opened | `dataset/**`, `tests/dataset/**` | AT1 |
| Train and eval | not opened | not opened | `evals/**`, `report/**`, `tests/evals/**`, `tests/report/**` | AT2 to AT5 |
| Loop | closed until Q1 passes and a dollar cap is set | n/a | n/a | AT6 |

Orchestrator-owned: `docs/**`, `pyproject.toml`, `uv.lock`, `AGENTS.md`, `CLAUDE.md`, `.groundtruth.json`, `.gitignore`.

Never written by anyone here: `~/Desktop/code/uli` (read-only, used as a tool), `~/Desktop/code/pollen` (read-only reference), any existing Yukon checkout.

## Status

- [x] Spec approved for Q1, four decisions recorded (2026-11-20)
- [x] Census contract landed: `docs/specs/census-contract.md`
- [x] Failing census tests landed (C1 to C9), 346 tests, then 12 regression tests
- [x] Census implementation passes its tests, no test edits by the implementer (358 executed, 0 skipped)
- [x] Live run: fetch, mirror, rows, table (`docs/reports/census-2026-11-20.md`)
- [x] Review: reviewer on the census code (round 1, 4 in-scope findings fixed), verifier on the headline counts
- [ ] Checkpoint A: reopened by Wisdom on 2026-11-20. The job itself is not settled. Map shown (`docs/reports/yukon-map-2026-11-20.html`); waiting for his choice of job before any dataset work
- [ ] Dataset contract and failing tests (AT1)
- [ ] Dataset builder passes
- [ ] Base model eval on the test rows (AT2)
- [ ] Checkpoint B: row count, token total and time estimate shown, yes received before any training run
- [ ] One uli training run inside 400,000 tokens (AT3)
- [ ] Tuned eval on the same rows (AT4)
- [ ] Report script (AT5)
- [ ] Checkpoint C: Q1 result with three numbers and intervals
