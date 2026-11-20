# Census contract (AT0)

- Spec: `~/Desktop/docs/yukon-model/0001-yukon-tuned-model.md`, approved for Q1 on 2026-11-20.
- Scope: the census only. The dataset builder (AT1) gets its own contract after Checkpoint A.
- Owner: architect (Fable 5.2, claude-fable-5-2). Date: 2026-11-20.

## 1. What the census answers

For every Yukon benchmark with a public history, the census reports:

1. submissions by outcome;
2. how many have a diff that can be recovered from the benchmark's public GitHub repo;
3. the Model and Harness lines across submissions;
4. diff sizes in tokens;
5. how much of the outcome is luck;
6. whether the benchmark meets the spec's gate: at least 300 submissions with a recoverable diff and at least 60 in the smallest class.

Every number in the table is rebuilt from saved files by one command. The network is touched by two commands only, `fetch` and `mirror`. Both are read-only.

## 2. Facts the design rests on (read live on 2026-11-20)

- `GET https://api.yukon.org/api/benchmarks` returns `{"benchmarks": [...]}` with no credentials. It listed 73 benchmarks: 40 open, 29 closed, 4 failed.
- `GET https://api.yukon.org/api/benchmarks/<id>/submissions` returns `{"submissions": [...]}` with no credentials.
- A submission record carries `status` (accepted, rejected, failed, cancelled), `promotionStatus` (promoted, failed, null), `submissionCommitSha`, `promotedSourceRef`, `rejectionReason`, `officialScore`, `note`, `solverUsername`, `createdAt`, `promotionFinishedAt`.
- A recorded `submissionCommitSha` is a commit titled "Validate submission <id>" on the branch `submissions/<id>` of the benchmark's GitHub repo. Its single parent is the benchmark branch tip at validation time. Checked on `Layr-Labs/ecdsafail-challenge` for one rejected and one failed submission.
- A benchmark record carries `sourceUrl`, `sourceBranch`, `editablePaths`, `rootDir`, `direction` ("-" means lower is better), `mode` (scalar or pareto).
- When `rootDir` is set, the repo path of an editable path is `<rootDir>/<editablePath>`. Checked on `mooselumph/hashsmash-pareto/poseidon`.
- The note starts with a `Model:` line and a `Harness:` line when the solver gave them.

## 3. Layout

```
census/
  __init__.py
  records.py   pure functions over one API record or one list of records
  api.py       fetch: writes a snapshot directory
  gitio.py     git plumbing on a bare mirror
  tokens.py    token counting with a tokenizer file
  rows.py      one row per submission, from a snapshot and a mirror
  measure.py   pure functions over rows: counts, gate, split, sizes, luck
  render.py    census.json to a Markdown table
  cli.py       python -m census <command>
  __main__.py
tests/census/  one test file per module
```

Python 3.12 run through `uv`. The only third-party runtime package is `tokenizers`. Tests use `pytest`. No test touches the network. Git tests build a small repository inside `tmp_path`.

## 4. Definitions

### D1. Outcome

`records.outcome(sub) -> str`

| Returns | When |
|---|---|
| `promoted` | `status == "accepted"` and `promotionStatus == "promoted"` |
| `rejected` | `status == "rejected"` |
| `failed` | `status == "failed"` |
| `other` | anything else, including cancelled and accepted without promotion |

The three classes are promoted, rejected and failed. Rows with outcome `other` are counted once under `other` and enter no other figure.

### D2. Candidate commit

`records.candidate_commit(sub) -> tuple[str | None, str]`

Returns `(submissionCommitSha, "submission")` when that field is a non-empty string. Otherwise `(promotedSourceRef, "promoted")` when that field is a non-empty string. Otherwise `(None, "none")`.

### D3. Note lines

`records.model_line(note) -> str | None` and `records.harness_line(note) -> str | None`

The first line of the note that matches `Model:` or `Harness:` at the start of the line, followed by text. The value is the text after the colon with surrounding spaces and tabs removed. `None` when the note is `None`, when no line matches, or when the value is empty. Matching is case-sensitive.

Note text is used for these two tallies and for nothing else in this repo.

### D4. Reason

`records.normalize_reason(reason) -> str | None`

`None` stays `None`. Otherwise, in this order: each `http://` or `https://` URL becomes `<url>`; each UUID (8-4-4-4-12 hex) becomes `<id>`; each run of digits, which may contain `,` or `.` between digits, becomes `N`; the result is cut to 80 characters.

### D5. Frontier score

`records.frontier_scores(subs) -> dict[str, float | None]`

For each submission id: the `officialScore` of the promoted submission (D1) with the latest `promotionFinishedAt` that is strictly earlier than this submission's `createdAt`. `None` when no such promotion exists. Promoted submissions with a null `promotionFinishedAt` or a null `officialScore` are ignored. Timestamps compare as ISO 8601 strings in UTC.

### D6. Repo paths

`records.repo_paths(benchmark) -> list[str]`

The `editablePaths` in sorted order, each prefixed with `<rootDir>/` when `rootDir` is a non-empty string.

### D7. Recoverable diff

A submission has a recoverable diff when all of these hold:

1. it has a candidate commit (D2);
2. the commit is present in the mirror after `mirror` ran;
3. the commit has exactly one parent;
4. the tree under the repo paths (D6) differs between the parent and the commit.

The diff is the candidate against its parent, restricted to the repo paths. For a `submission` commit the parent is the benchmark branch tip at validation time. That is the frontier a screener would see, which is how this repo reads the spec's "the frontier it was built on".

### D8. Tree identity

`gitio.tree_id(mirror, sha, paths) -> str`

The SHA-256 hex digest of the lines `<path>\t<object id>\n` for each path in the given order, with the literal `absent` where the path does not exist at that commit. Two commits with the same identity hold byte-identical content under the paths.

### D9. Diff text and size

`gitio.diff_text(mirror, base, cand, paths) -> bytes` runs `git --literal-pathspecs diff --no-color --no-ext-diff --no-textconv --no-renames --abbrev=7 -U3 <base> <cand> -- <paths>`. The abbreviation length is pinned so `diff_bytes` does not change as a mirror grows.

`diff_bytes` is the length of that output. `diff_files` is the number of files changed. `diff_tokens` is the token count of the output decoded as UTF-8 with replacement, with no special tokens added. When `diff_bytes` exceeds 1,000,000 the text is not tokenized and `diff_tokens` is `None`; the row is "over cap".

### D10. Row

`rows.build_rows(benchmark, subs, mirror, count_tokens, cap_bytes=1_000_000) -> list[dict]`

One row per submission, sorted by `(created_at, id)`. `mirror` may be `None`; then every git field is `None`, `in_mirror` is `False` and `recoverable` is `False`.

| Key | Type | Meaning |
|---|---|---|
| `id` | str | submission id |
| `created_at` | str | `createdAt` |
| `solver` | str or None | `solverUsername` |
| `outcome` | str | D1 |
| `reason` | str or None | D4 on `rejectionReason` |
| `model`, `harness` | str or None | D3 |
| `commit` | str or None | D2 |
| `commit_source` | str | D2 |
| `in_mirror` | bool | D7.2 |
| `parent` | str or None | the single parent, else None |
| `base_tree`, `cand_tree` | str or None | D8 at the parent and at the commit |
| `diff_files`, `diff_bytes`, `diff_tokens` | int or None | D9 |
| `recoverable` | bool | D7 |
| `score` | float or None | `officialScore` |
| `frontier_score` | float or None | D5 |
| `prev_id` | str or None | D11 |
| `prev_changed_lines` | int or None | D11 |

`rows.write_rows(path, rows)` writes JSON Lines with sorted keys, separators `(",", ":")`, `ensure_ascii=False`, one `\n` after each row. The same inputs give a byte-identical file.

### D11. Previous attempt on the same base

For each solver, take that solver's recoverable rows in the three classes, in `(created_at, id)` order. For each consecutive pair `(a, b)` with the same `base_tree` and different `cand_tree`: `b.prev_id = a.id` and `b.prev_changed_lines = gitio.changed_lines(mirror, a.commit, b.commit, paths)`. Otherwise both are `None`.

`gitio.changed_lines` sums added and deleted lines from `git diff --numstat --no-renames`. A binary file adds 1,000,000.

## 5. Measures

All in `measure.py`. All pure. "Graded rows" means rows whose outcome is one of the three classes. "Usable rows" means graded rows with `recoverable == True`.

### M1. Class counts

`measure.class_counts(rows) -> dict`

For each of promoted, rejected, failed: `total`, `with_commit` (commit is not None), `in_mirror`, `recoverable`. Plus `other` (a single integer) and `all` (every row).

### M2. Gate

`measure.gate(rows, min_rows=300, min_class=60) -> dict`

Keys: `usable` (count of usable rows), `by_class` (usable rows per class, all three keys always present), `smallest_class`, `smallest`, `passes`. `passes` is true when `usable >= min_rows` and `smallest >= min_class`. Ties for the smallest class resolve in the order failed, promoted, rejected.

`measure.pre_gate(rows, min_rows=300, min_class=60) -> bool` applies the same rule to graded rows with a commit recorded. It needs no mirror. A benchmark that fails the pre-gate cannot pass the gate, so it is not mirrored.

### M3. Split preview

`measure.split_preview(rows, test_percent=20) -> dict`

Over usable rows sorted by `(created_at, id)`. `n_test = n * test_percent // 100` and the test set is the last `n_test` rows. Then, while the first test row has the same `created_at` as the last training row, that test row moves to training. Every test row is strictly newer than every training row.

Keys: `n_train`, `n_test`, `train_by_class`, `test_by_class` (all three class keys always present), `test_starts_at` (None when the test set is empty).

### M4. Sizes

`measure.size_stats(rows, budgets=(1024, 2048, 4096, 8192)) -> dict`

Over usable rows. Keys: `n`, `over_cap`, `p10`, `p50`, `p90`, `within` (a dict from each budget to the count of rows with `diff_tokens <= budget`). Percentiles are nearest rank: the value at index `ceil(p / 100 * n) - 1` of the tokens sorted ascending, with over-cap rows sorted last. A percentile that lands on an over-cap row is `None`. All three percentiles are `None` when `n == 0`.

### M5. Luck, identical input

`measure.luck_identical(rows) -> dict`

Group usable rows by `(base_tree, cand_tree)`. A group of two or more rows is the same diff against the same frontier, judged more than once.

Keys: `rows` (usable rows), `dup_groups`, `dup_rows`, `mixed_groups` (groups with two or more distinct outcomes), `mixed_rows`, `mixed_by_outcomes` (a dict keyed by the distinct outcomes joined with `+` in sorted order, for example `promoted+rejected`, holding group counts).

### M6. Luck, judge noise

`measure.luck_noise(rows) -> dict`

Group graded rows that have a `score` and a `cand_tree` by `cand_tree`. For each group of two or more rows whose median score is not zero: `spread = (max - min) / abs(median)`.

Keys: `groups` (groups with a spread), `groups_nonzero` (spread greater than zero), `spread_p50`, `spread_p90` (nearest rank, `None` when `groups == 0`), `rejected_scored` (rejected rows with a `score` and a non-zero `frontier_score`), `rejected_within_p90` (those with `abs(score - frontier_score) / abs(frontier_score) <= spread_p90`; `None` when `spread_p90` is `None`).

### M7. Luck, near-identical attempts

`measure.luck_near(rows, max_lines=20) -> dict`

A pair is a usable row with a `prev_id` together with the row that id names. A near pair has `prev_changed_lines <= max_lines`.

Keys: `pairs`, `near_pairs`, `near_mixed` (near pairs whose two outcomes differ), `near_mixed_by_outcomes` (same key format as M5).

### M8. Tallies

`measure.line_tally(rows, key, top=5) -> dict` over all rows, for `key` in `model`, `harness`. Keys: `present` (rows where the value is not None), `distinct`, `top` (a list of `[value, count]`, by count descending then value ascending).

`measure.reason_tally(rows, outcome, top=5) -> list` returns `[reason, count]` pairs for rows of that outcome, same ordering. Rows with a `None` reason are tallied under the string `none`.

### M9. Census

`measure.census(entries) -> dict` where each entry is `{"benchmark": <API record>, "rows": [...], "mirrored": bool}`.

Returns `{"benchmarks": [...]}`, sorted by benchmark name. Each item holds `name`, `id`, `status`, `source_url`, `mirrored`, `first_at` and `last_at` (the earliest and latest `created_at`, `None` with no rows), `solvers` (distinct non-None solvers), and the results of M1 to M8 under the keys `counts`, `gate`, `split`, `sizes`, `luck_identical`, `luck_noise`, `luck_near`, `model`, `harness`, `reasons` (a dict with keys `rejected` and `failed`).

`render.table(census, min_all=300, always=()) -> str` returns a Markdown table with one line per benchmark whose `counts.all >= min_all` or whose name is in `always`, sorted by `gate.usable` descending then name. Columns: benchmark, status, all, promoted, rejected, failed, usable, smallest class with its count, gate (pass or fail), test rows per class, median tokens, share within 2,048 tokens, mixed identical groups over dup groups, near mixed over near pairs. A value that is `None` renders as `n/a`.

## 6. Commands

| Command | Network | Does |
|---|---|---|
| `python -m census fetch --out DIR` | GET api.yukon.org | Writes `DIR/benchmarks.json`, `DIR/submissions/<id>.json` for every listed benchmark, and `DIR/MANIFEST.json` holding the API base, the UTC fetch time and the SHA-256 of each file. Refuses a `DIR` that already holds a `MANIFEST.json`. |
| `python -m census mirror --snapshot DIR --mirrors DIR2 [--only NAME ...]` | git fetch from github.com | For every benchmark that passes `pre_gate` or is named by `--only`: creates the bare mirror if needed and fetches all branch heads. Then fetches any recorded commit still missing, by SHA. One mirror per `sourceUrl`. |
| `python -m census rows --snapshot DIR --mirrors DIR2 --tokenizer FILE --out DIR3` | none | Writes `DIR3/rows/<id>.jsonl` for every benchmark, and `DIR3/ROWS.json` with the tokenizer file's SHA-256 and the snapshot's fetch time. A benchmark with no mirror gets rows with `mirror=None`. |
| `python -m census table --snapshot DIR --rows DIR3 --json FILE --md FILE2 [--always NAME ...]` | none | Writes the census JSON (M9) and the Markdown table. |

`api.fetch_snapshot(out_dir, get_json=..., now=...)` takes the HTTP function and the clock as arguments, so tests pass fakes. The real `get_json` sends GET requests only, at most 4 a second, with a generic User-Agent that names no person and no project. It retries 5xx responses and timeouts 5 times with backoff and waits out a 429 using `Retry-After`.

`gitio.ensure_mirror(url, mirror_dir) -> Path` and `gitio.fetch_missing(mirror, url, shas) -> set[str]` (returns the SHAs still missing) are the only functions that reach GitHub. No function in this repo pushes, comments, or opens anything on any remote.

## 7. Tests the test-writer owes

| # | Covers | Passes when |
|---|---|---|
| C1 | D1 to D6 | Each rule above holds on hand-written records, including the `other` cases, empty strings, and `rootDir` |
| C2 | D7 to D9, D11 on a repo built in `tmp_path` | A commit with a changed editable path is recoverable; an unchanged one, a two-parent one and a missing one are not; tree identity is equal for equal content and differs otherwise; `changed_lines` counts added plus deleted and 1,000,000 for a binary file |
| C3 | D10 | Rows are sorted, carry every key, and two builds from the same inputs write byte-identical files |
| C4 | M1 to M3 | Counts, the gate on both thresholds, the tie order, the split sizes, and the strict-newer rule on tied timestamps |
| C5 | M4 | Nearest-rank percentiles, over-cap rows sorted last, `None` on an over-cap percentile and on an empty input |
| C6 | M5 to M7 | Each luck measure on small hand-built row sets with known answers, including the empty case |
| C7 | M8, M9, render | Tally ordering, census ordering, the row filter, and `n/a` for `None` |
| C8 | `api.fetch_snapshot` with fakes | Files and manifest hashes are written; a second fetch into the same directory is refused; no note text appears in `MANIFEST.json` |
| C9 | Tripwire | The suite's pytest configuration fails the run on zero collected tests and on any skipped or xfailed test |

## 8. What the census does not do

- It submits nothing and posts nothing. It reads public data.
- It does not run `yukon sync`, `yukon reset` or any command with `--force`.
- It does not read note text for anything except the two tallies in D3.
- It does not choose the benchmark. The table goes to Wisdom at Checkpoint A with a recommendation.

## 9. Readings settled after the tests landed (2026-11-20)

The tests in `tests/census/` pin the readings the test-writer listed. Where this file was silent, the tests are the contract. Three points are settled here:

- M9 `solvers` is an integer, the count of distinct non-None solvers.
- `sizes.within` has integer keys in memory. JSON turns them into strings. `table` handles both when it renders from a reloaded file.
- `python -m census rows` takes `--jobs N` (default 3) and may process benchmarks in parallel. Output bytes do not depend on N.
- The real `get_json` is `api.get_json(url, *, opener=urllib.request.urlopen, sleep=time.sleep, clock=time.monotonic)`. It is exercised by the live run, not by the suite.

## 10. Amendments after review round 1 (2026-11-20)

- D9 names the pinned abbreviation and literal pathspecs (above).
- A mirror counts for a benchmark only when it was completed for that benchmark. `mirror` writes `<mirror dir>/census-complete.json` after the branch fetch and the missing-SHA fetch both finished without a git error for a benchmark. The file holds `{"benchmarks": [<benchmark id>, ...]}`, sorted. `rows` passes `mirror=None` for any benchmark whose id is not listed there, including a benchmark that shares a `sourceUrl` with a mirrored one but was not itself mirrored. Its `mirrored` flag is false.
- `gitio.fetch_missing` tells an unreachable commit from a failed transport. A commit GitHub does not have stays in the returned set. Any other git failure raises `gitio.GitError`.
- `mirror` exits non-zero when any repo failed, after trying all of them.
- The table shows `n/a` in every git-derived cell of a benchmark whose `mirrored` flag is false, and `not mirrored` in its gate cell.
