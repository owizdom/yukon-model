# Edits contract (spec 0002, P1 to P3 and P7)

- Spec: `~/Desktop/docs/yukon-model/0002-edit-proposer.md`, approved 2026-11-20.
- Owner: architect (Fable 5.2). Python 3.12, `uv`. Runtime packages: `tokenizers`, `jinja2`. Tests use `pytest`, touch no network, start no model, and run no Rust build. Git tests build a small repository in `tmp_path`, as `tests/census/helpers.py` does.
- New code lives in `edits/`. It may import `census.gitio`, `census.records` and `census.tokens`. It changes nothing under `census/`.

## 1. Layout

```
edits/
  __init__.py
  hunks.py     git diff to before and after pieces
  template.py  token count of one chat row under the model's chat template
  rows.py      training rows and test sites, split by time
  propose.py   ask a model endpoint for one proposal per site
  judge.py     apply, build, check, classify
  report.py    rates, paired bootstrap, the report file
  cli.py, __main__.py
tests/edits/
```

## 2. Hunks

`hunks.parse(diff_text: str) -> list[dict]`

Input is the text of `git diff -U2` (the flags in E1). Output is one dict per hunk, in order, with keys `path` (the path after `+++ b/`), `before` (the hunk's context lines and removed lines, in order, without the leading marker, joined by `\n`) and `after` (context lines and added lines, same form). A hunk under a `+++ /dev/null` header (a deleted file) is skipped. `\ No newline at end of file` lines are ignored. A binary file produces no hunk.

`hunks.for_commit(mirror, parent, commit, paths) -> list[dict]`

E1. Runs `git --literal-pathspecs diff --no-color --no-ext-diff --no-textconv --no-renames --abbrev=7 -U2 <parent> <commit> -- <paths>` on the bare mirror, decodes as UTF-8 with replacement, and returns `parse` of it.

## 3. Template

`template.load(template_file, tokenizer_file) -> Callable[[str, str, str], int]`

Returns `count(system, user, assistant)`: the number of tokens of the prompt plus the completion. The prompt is the Jinja chat template rendered with `messages=[{"role":"system","content":system},{"role":"user","content":user}]`, `add_generation_prompt=True` and `enable_thinking=False`. An empty `system` leaves the system message out. The completion is `assistant + "<|im_end|>"`. Both are tokenized with no special tokens added and the two counts are summed.

## 4. Rows

`rows.SYSTEM` is the fixed system message: `Rewrite this code from the flock prover so it runs faster. Reply with the new code only.`

`rows.build(promoted, hunks_for, count, window=250, test_percent=20) -> dict`

- `promoted` is a list of dicts with keys `id`, `created_at`, `parent`, `commit`, in any order. `hunks_for(parent, commit)` returns the hunk list of section 2. `count` is the callable of section 3.
- Commits are sorted by `(created_at, id)`. `n_test = n * test_percent // 100`; the test commits are the last `n_test`. While the first test commit has the same `created_at` as the last training commit, it moves to training.
- A candidate row is one hunk: `user = "@ " + path + "\n" + before`, `assistant = after`. It is dropped when `before == after`, when `after` is empty or whitespace only, or when `count(SYSTEM, user, assistant) > window`.
- Within the training set, a row whose `(user, assistant)` pair already appeared is dropped. Within the test set likewise. A test row whose `(user, assistant)` pair appears in the training set is dropped.
- Returns `{"train": [...], "test": [...], "base_commit": <commit of the last training commit>, "dropped": {"unchanged": n, "empty_after": n, "too_long": n, "duplicate": n, "seen_in_training": n}}`. Each row is a dict with keys `submission` (the commit's `id`), `commit`, `path`, `user`, `assistant`, `tokens`, `index` (the hunk's position in its commit). Rows keep commit order, then hunk order.

`rows.select(train_rows, budget_tokens, epochs) -> list[dict]`

Returns the latest rows of `train_rows` (it walks backward from the end) whose `tokens` sum times `epochs` stays at or under `budget_tokens`, in their original order.

`rows.write_dataset(path, rows)` writes uli's dataset format: one JSON object per line, exactly the key `messages`, holding system, user, assistant messages in that order, each with exactly the keys `role` and `content`. Compact separators, `ensure_ascii=False`, sorted keys inside each message, one `\n` per row and no blank line.

`rows.write_sites(path, rows)` writes one JSON line per test row with sorted keys: `site` (`"<submission>:<index>"`), `submission`, `commit`, `path`, `user`, `before` (the hunk's before text), `real_after`.

The same inputs give byte-identical files from both writers.

## 5. Sites on the base commit

`judge.locate(file_text: str, before: str) -> int | None`

Returns the character offset of `before` in `file_text` when it occurs exactly once as a run of whole lines. Otherwise `None`.

`judge.clean(answer: str) -> str`

Removes one leading line that starts with three backticks and one trailing line that is exactly three backticks, when present. Strips trailing whitespace from the result and leaves everything else untouched.

## 6. Judge

`judge.judge(site, answer, workdir, build, check) -> dict`

`workdir` is a checked-out copy of the base commit. `build(workdir) -> tuple[bool, float]` and `check(workdir) -> tuple[bool, float | None, float]` are injected callables: build returns (ok, seconds); check returns (ok, score or None, seconds).

Steps, in order. The first one that fails sets the verdict and stops.

| Verdict | When |
|---|---|
| `request_failed` | `answer` is `None` |
| `unchanged` | `clean(answer)` equals the site's `before` after stripping trailing whitespace on every line of both |
| `no_site` | `locate` on the file at `site["path"]` returns `None` |
| `build_failed` | the file is rewritten with the before text replaced by the cleaned answer, and `build` returns not ok |
| `check_failed` | `check` returns not ok |
| `valid` | otherwise |

The file is restored to its original bytes before `judge` returns, whatever the verdict. Returns `{"site": ..., "verdict": ..., "build_seconds": ..., "check_seconds": ..., "score": ..., "matches_real": bool}`. `matches_real` is true when the cleaned answer equals the site's `real_after` after the same whitespace rule. Fields that were not reached are `None`.

## 7. Proposal runner

`propose.run(sites, model, post, max_tokens=200) -> list[dict]`

For each site, calls `post(body)` once with `body = {"model": model, "messages": [{"role":"system","content":rows.SYSTEM},{"role":"user","content":site["user"]}], "temperature": 0, "stream": False, "enable_thinking": False, "max_tokens": max_tokens}`. `post` returns the parsed JSON reply or raises. The answer is `reply["choices"][0]["message"]["content"]`. Returns one dict per site, in order: `{"site": ..., "model": model, "answer": str | None, "error": str | None}`. A raised exception or a reply without that field gives `answer` `None` and the error text. `propose.write(path, results)` writes JSON lines with sorted keys.

## 8. Report

`report.rates(verdicts) -> dict` returns, for a list of judge results: `n`, a count per verdict (all six keys always present), `valid_rate`, `unchanged_rate`, `match_rate`.

`report.paired_difference(base, tuned, resamples=10000, seed=0) -> dict`

`base` and `tuned` are judge results for the same sites in the same order (it raises `ValueError` when the `site` values differ). `difference = valid_rate(tuned) - valid_rate(base)`. The interval is the 2.5th and 97.5th nearest-rank percentiles of the difference over `resamples` resamples of the site indexes with replacement, drawn from `random.Random(seed)`. Returns `difference`, `low`, `high`, `n`, and `passes`, true when `difference >= 0.10` and `low > 0`.

`report.build(base, tuned) -> str` returns the Markdown report: both arms' rates, the paired difference with its interval, and the line `Result: PASS` or `Result: FAIL`.

## 9. Commands

| Command | Does |
|---|---|
| `python -m edits rows --rows-file F --mirror DIR --paths P [P ...] --template FILE --tokenizer FILE --out DIR [--budget 400000] [--epochs 2]` | Reads promoted recoverable rows from a census rows file, writes `DIR/train.jsonl` (after `select`), `DIR/sites.jsonl` and `DIR/ROWS.json` with counts, the base commit, token totals and the two input files' SHA-256 |
| `python -m edits report --base F1 --tuned F2 --out FILE` | Reads two judge-result files and writes the report |

Live steps (the model endpoint, the Rust build, flock's harness) are driven by the orchestrator with these functions. They have no automated test beyond P2 and P3.

## 10. Tests owed

| # | Covers |
|---|---|
| E-hunks | section 2 on hand-written diffs and on a repository in `tmp_path`: several hunks, two files, a deleted file, a no-newline marker |
| E-template | section 3 with a small Jinja template and a small tokenizer built in `tmp_path` |
| E-rows | section 4: the time split and its tie rule, each drop reason with its count, duplicates, `select` on budget and order, both writers' exact bytes and byte-identity across two builds, and the dataset passing a check that mirrors uli's rules (exactly the key `messages`; system, user, assistant in order; exactly `role` and `content`; non-empty user and assistant) |
| E-judge | sections 5 and 6: every verdict, the stop-at-first-failure order, file restored in every case, fences cleaned, the whitespace rule |
| E-propose | section 7 with a fake `post` |
| E-report | section 8: rates, the paired difference on hand-computed cases, the seed giving the same interval twice, the pass rule on both conditions, mismatched sites raising |
| E-cli | section 9 end to end on a tiny mirror and tiny inputs, twice, with byte-identical outputs |

## 11. Readings settled after the tests landed (2026-11-20)

The tests in `tests/edits/` pin the readings the test-writer listed. Settled here:

- `rows.select` returns a contiguous run from the end: it stops at the first row that would pass the budget.
- `rows.write_sites` uses compact separators and `ensure_ascii=False`, like `write_dataset`.
- `ROWS.json` keys: `base_commit`, `train_rows`, `train_tokens`, `epochs`, `budget_tokens`, `test_sites`, `dropped`, `rows_file_sha256`, `template_sha256`, `tokenizer_sha256`.
- Judge-result files and proposal files are JSON lines with sorted keys.
- Drop checks run in the order unchanged, empty after, too long, duplicate, seen in training.
