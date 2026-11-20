# Spec <NNNN>: <title>

- **Status:** PROPOSED, awaiting approval
- **Owner:** architect (Fable, falling back to Opus)

## 1. Objective

What "done" means, stated as concrete, checkable outcomes — not intentions.

## 2. Non-goals

What this spec explicitly does not cover, so scope creep has a named boundary to point at.

## 3. Stack

Where this fits: components touched, the branch/PR this stacks on, what depends on it.

```
<repo tree or component list this spec adds/changes>
```

## 4. Seam contract (declared before any implementation)

Interfaces/functions that multiple tracks depend on, declared here so parallel tracks share them instead of each inventing one:

```
<function/signature>   # what it does, who calls it
```

## 5. Acceptance tests

**T** = automated. **L** = live/manual run.

| # | Test | Type | Passes when |
|---|---|---|---|
| AT1 | | | |

## 6. Tracks (parallel, disjoint owned files)

| Track | Owns | Depends on | AT |
|---|---|---|---|

## 7. Pre-mortem: "this shipped and failed; why?"

| # | Failure | Mitigation in this spec |
|---|---|---|
| 1 | | |

## 8. Rollout, rollback, removal

- **Rollout:** how this ships.
- **Rollback:** the exact path back if it needs to come out.
- **Removal:** when any temporary/compatibility code here can be deleted, and the condition that triggers it.
