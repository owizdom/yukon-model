# Seam contract for spec 0003: nearmiss and verify

Tests are written from this file. Where it and the spec disagree, this file wins and the difference is listed under Amendments.

All functions are pure unless they take a path. No network. Git access only through a callable passed in.

## T1: `nearmiss/`

Input rows are census rows (`data/census/<date>/rows/<benchmark id>.jsonl`). Fields used: `id`, `created_at`, `outcome`, `score`, `frontier_score`, `reason`, `commit`, `parent`, `in_mirror`, `recoverable`, `diff_tokens`, `solver`.

### `nearmiss/select.py`

- `is_near(score, frontier_score, tolerance=0.01) -> bool`. True when both are numbers, `frontier_score != 0`, and `abs(score - frontier_score) / abs(frontier_score) <= tolerance`. None on either side, or a zero frontier, is False. The boundary is inclusive.
- `classify(reason) -> str`. `"improved_but_short"` when the text contains `fell short of the required`. Otherwise `"did_not_improve"` when it contains `did not improve`. Otherwise `"other"`. None is `"other"`. Matching ignores case.
- `select(rows, tolerance=0.01) -> dict` with keys `near`, `kept`, `dropped`.
  - `near`: rows with `outcome == "rejected"` and `is_near`. Input order kept.
  - `kept`: near rows that have a `commit`, a `parent`, `in_mirror is True` and `recoverable is True`.
  - `dropped`: one `{"id": ..., "why": ...}` per near row not kept. `why` is the first that applies of `no_commit`, `not_in_mirror`, `not_recoverable`.
  - `len(near) == len(kept) + len(dropped)` always.

### `nearmiss/extract.py`

- `record(row, diff: bytes) -> dict` with exactly these keys: `id`, `created_at`, `commit`, `parent`, `score`, `frontier_score`, `gap`, `reason`, `reason_class`, `diff_tokens`, `diff_bytes`, `diff_sha256`. `gap` is the relative distance used by `is_near`. `diff_bytes` is `len(diff)`. `diff_sha256` is the hex digest of `diff`. No `solver`, no `model`, no `harness` key: a record names nobody.
- `run(rows, diff_for, out_dir, name, tolerance=0.01) -> dict`. `diff_for(parent, commit) -> bytes`. Writes:
  - `<out_dir>/<name>.jsonl`: one record per kept row, sorted by `(created_at, id)`, compact JSON with sorted keys, one per line, UTF-8, trailing newline.
  - `<out_dir>/diffs/<name>/<id>.diff`: the diff bytes, unchanged.
  - `<out_dir>/<name>.dropped.jsonl`: the dropped list, same encoding. A row whose `diff_for` raises or returns empty bytes moves to dropped with `why` `diff_failed` or `empty_diff` and gets no record and no file.
  - Returns `{"name", "near", "kept", "dropped": {why: count}, "did_not_improve", "improved_but_short", "other"}`. The three class counts are over kept rows and sum to `kept`.
  - Running twice into the same directory gives byte-identical files.

### `nearmiss/table.py`

- `entry(name, rows, tolerance=0.01) -> dict`: `name`, `rejected_scored` (rejected with a numeric score and a non-zero numeric frontier), `near`, `share` (integer percent, round half up, computed with integers; 0 when `rejected_scored` is 0), `improved_but_short` (near rows of that class).
- `render(entries) -> str`: a Markdown table, header `| benchmark | rejected with a score | within 1% | share | improved but fell short |`, one line per entry sorted by `near` descending then `name`, numbers with thousands commas, share as `66%`. Ends with a newline.
- `BEGIN = "<!-- nearmiss:begin -->"`, `END = "<!-- nearmiss:end -->"`.
- `splice(readme, block) -> str`: replaces what lies between the markers with a newline, the block, and nothing else. Raises `ValueError` when either marker is missing, or END comes before BEGIN, or a marker appears twice. Text outside the markers is untouched. `splice(splice(x, b), b) == splice(x, b)`.
- `current(readme, block) -> bool`: `splice(readme, block) == readme`.

### `nearmiss/pack.py`

- `sums(root) -> str`: one line per regular file under `root`, `<sha256 hex>  <posix path relative to root>`, sorted by path, newline-terminated. A file named `SHA256SUMS` at the root is left out.

### `nearmiss/cli.py` and `nearmiss/__main__.py`

`main(argv) -> int`.

- `extract --rows DIR --census FILE --mirrors DIR --bench NAME [NAME ...] --out DIR [--tolerance 0.01]`. `NAME` is a benchmark name from the census file; an unknown name prints to stderr and returns 2 before anything is written. The output `name` is the benchmark name with every character outside `[A-Za-z0-9._-]` replaced by `-`. Writes `<out>/MANIFEST.json` holding the list of `run` results, indented, sorted keys.
- `table --rows DIR --census FILE --bench NAME [NAME ...] --readme FILE [--check]`. Without `--check` it rewrites the README in place. With `--check` it writes nothing and returns 1 when the README is not current, 0 when it is. Missing markers return 2.

The CLI resolves a benchmark's rows file as `<rows>/<benchmark id>.jsonl` and its mirror through `census.gitio.mirror_dir_name(source_url)`; the diff comes from `census.gitio.diff_text(mirror, parent, commit, paths)` with the benchmark's editable paths. Tests of the CLI may patch `nearmiss.cli.diff_for_benchmark(mirrors_dir, benchmark) -> Callable[[str, str], bytes]`, the one seam to git.

## T2: `edits/split.py`, `edits/verify.py`, the `draw` and `verify` subcommands

A site is a dict from `sites.jsonl`: `site`, `submission`, `commit`, `path`, `before`, `real_after`, `user`. A ledger maps a submission id to its promotion time, an ISO-8601 UTC string; times compare as strings.

### `edits/split.py`

- `class LeakError(ValueError)`.
- `after(sites, ledger, since) -> list[dict]`: sites whose submission's time is strictly later than `since`, input order kept. A site whose submission is absent from the ledger raises `LeakError` naming the site. A time equal to `since` is not later.
- `draw(sites, n, seed) -> list[dict]`: sorts by `site`, then takes `random.Random(seed).sample(sorted_sites, n)`. Fewer than `n` sites raises `ValueError` saying how many were available. The same inputs in any order give the same list.
- `assert_clean(sites, ledger, since) -> None`: raises `LeakError` listing every site at or before `since` or absent from the ledger. Returns None otherwise.

### `edits/verify.py`

- `lower_bound(k: int, n: int) -> float`: the one-sided 95 percent Clopper-Pearson lower bound for `k` successes of `n`. 0.0 when `k == 0` or `n == 0`. `k > n`, a negative, or a non-integer raises `ValueError`. Anchors: `lower_bound(n, n) == 0.05 ** (1 / n)` and `lower_bound(1, n) == 1 - 0.95 ** (1 / n)`, each within 1e-9. Strictly increasing in `k` for fixed `n`. Always below `k / n` when `k > 0`.
- `summarise(verdicts, parent_score=None, direction="-") -> dict`. `verdicts` are judge results (`site`, `verdict`, `score`, `matches_real`). Keys: `n`, `valid`, `improving`, `matches` as integers; `valid_rate`, `improving_rate`, `match_rate` as `count / n`; `valid_low`, `improving_low`, `match_low` from `lower_bound`. `improving` counts valid verdicts with a numeric score strictly better than `parent_score` (`"-"` means lower is better, `"+"` higher). With `parent_score` None, `improving`, `improving_rate` and `improving_low` are None. An unknown direction raises `ValueError`. `n == 0` gives zero counts and 0.0 rates.
- `report(verdicts, sites, ledger, since, n, seed, model, parent_score=None, direction="-") -> dict`. Refuses, with `LeakError`, when `assert_clean` fails on the sites the verdicts name. Refuses, with `ValueError`, when the verdict sites are not exactly `draw(after(sites, ledger, since), n, seed)` as a set, when a site id repeats, or when a verdict names a site absent from `sites`. Returns `{"model", "since", "n", "seed", "sites_sha256", "summary"}`; `sites_sha256` is the hex digest of the drawn site ids, sorted, joined by newlines, UTF-8.

### CLI additions in `edits/cli.py`

- `draw --sites FILE --ledger FILE --since DATE --n N --seed S --out FILE`: writes the drawn sites as JSONL in drawn order. `LeakError` or too few sites returns 2 with the message on stderr and writes nothing.
- `verify --verdicts FILE --sites FILE --ledger FILE --since DATE --n N --seed S --model NAME --out FILE [--parent-score X] [--direction -|+]`: writes the report as indented JSON with sorted keys. Any refusal returns 2 and writes nothing.
- The ledger file is JSON, an object of submission id to time.
- `rows` and `report` keep their behaviour; the existing tests stay green unchanged.

## Amendments to the spec

- A5's single `verify --model DIR` command is split in two. `draw` picks the sites, the live propose and judge loops in `scripts/` produce verdicts on the Mac, and `verify` turns verdicts into the report and refuses leaked or mismatched sites. The refusal the spec asks for is in both commands.
- A1's counts are checked on the live run, not in unit tests. Unit tests use small synthetic rows.

## Rulings after the T2 tests landed (2026-12-20)

The test-writer listed eight points the contract left open. Tests exist for 4, 5 and 7 as ruled here; 1 to 3 are implemented as ruled and get tests in review if a reviewer asks.

1. `lower_bound(k, 0)` with `k > 0` raises `ValueError`: `k > n` wins. `lower_bound(0, 0)` is 0.0.
2. Only `int` is an integer. A `bool` or a `float`, including `1.0`, raises `ValueError`.
3. `since` must be a full UTC timestamp, `YYYY-MM-DDTHH:MM:SS` with optional fraction and a trailing `Z`. Anything else raises `ValueError` in `after`, `assert_clean` and `report`, and returns 2 from the CLI. A date alone would let a same-day promotion through.
4. In `report`, a verdict naming a site absent from `sites` raises a `ValueError` that is not a `LeakError`. The leak check runs before the set-equality check.
5. `matches` counts `matches_real` true whatever the verdict.
6. `--direction -` with a bare `-` must parse.
7. A refusal leaves an existing output file untouched, for `draw` and `verify`.
8. A malformed `--parent-score` is left to argparse.

## Rulings after the T1 tests landed (2026-12-20)

1. The census file is the real `census.json`: `{"benchmarks": [{"id", "name", "source_url", ...}]}`.
2. Editable paths are not in `census.json`. `extract` takes an optional `--snapshot DIR`; when given, the benchmark record with the same `id` in `<DIR>/benchmarks.json` is merged over the census record before `diff_for_benchmark` is called, and the paths are `census.records.repo_paths(benchmark)`. Without it the diff covers the whole tree. The live run passes `--snapshot`.
3. `--rows` is the directory that holds `<benchmark id>.jsonl` directly, in practice `data/census/<date>/rows`.
4. `splice` gives `BEGIN + "\n" + block + END`. The block ends with its own newline.
5. A near row with a commit and no parent is dropped with `why` `no_commit`.
6. The `dropped` counts in the `run` result cover selection drops and diff failures together.
7. `<name>.dropped.jsonl` is always written, empty when nothing is dropped.
8. The dropped file is sorted by `id`.
9. JSON lines use `ensure_ascii=True`.
10. `MANIFEST.json` ends with a newline and lists results in `--bench` order.
11. `pack.sums` leaves out symlinks and directories.
12. `entry.near` does not depend on `commit`, `in_mirror` or `recoverable`.
13. `current` raises `ValueError` when the markers are missing.

## Amendment: times compare as instants, not strings (2026-12-20)

The census `created_at` values carry milliseconds (`2026-09-03T14:20:48.287Z`). Under string comparison `...:48Z` sorts after `...:48.500Z`, so a promotion half a second before the cutoff would count as later. This replaces "times compare as strings" in T2:

- `since` and every ledger time are parsed as UTC instants: `YYYY-MM-DDTHH:MM:SS`, an optional fraction of 1 to 6 digits, a trailing `Z`. Comparison is on the parsed instant.
- A ledger time that does not parse raises `ValueError` naming the submission, in `after`, `assert_clean` and `report`; the CLI returns 2.
- `2026-12-06T00:00:00Z` and `2026-12-06T00:00:00.000Z` are the same instant, so neither is later than the other.

## Rulings after the verifier's first pass (2026-12-20, verdict FALSE on the no-leak claim)

1. A sites list in which two records share a `site` id is refused with `ValueError` naming the id, in `after`, `draw`, `assert_clean` and `report`, before anything else is checked. With duplicates, which record a verdict refers to is undecidable, and the last one silently won: a record promoted before the cutoff could be reported on.
2. A site record that is not an object, or whose `site` or `submission` is missing or not a non-empty string, is refused with `ValueError` naming the record's position. The CLI returns 2 and writes nothing; no input may end in a traceback.
3. `report` also refuses with `ValueError` when `n` differs from the number of verdicts.

## Rulings after review round 1 (2026-12-20, reviewer verdict: fix before merge)

### T2

4. Verdict records are validated like site records: an object with a non-empty string `site`, a string `verdict`, a boolean `matches_real`, and a `score` that is a number or null (a bool is not a number, NaN is refused). Anything else is a `ValueError` naming the record's position. No input may end in a traceback: the CLI also returns 2 when `--out` cannot be written, for instance a missing directory.
5. Baselines are per verdict. A verdict may carry `baseline`, the score of the unedited checkout its edit was applied to, measured by the same harness (a number, not a bool, not NaN; null or absent means none). `summarise(verdicts, parent_score=None, direction=None, margin=0.0)`: a verdict's baseline is its own `baseline`, else `parent_score`. A valid verdict is improving when its score beats its baseline by more than `margin`, a relative step: for `"+"`, `score > baseline * (1 + margin)`; for `"-"`, `score < baseline * (1 - margin)`. A valid verdict with no baseline at all makes the three improving keys None for the whole summary; so does a summary where no verdict has one. `margin` below 0 or not a finite number raises `ValueError`.
6. `direction` has no default. When any baseline is in play and `direction` is None, `summarise` raises `ValueError`. With no baseline in play `direction` is ignored. The CLI flag `--direction` is required whenever `--parent-score` is given or any verdict carries a baseline; `--margin` is optional, default 0. `report` passes `margin` and `direction` through and records both in its output next to `model`.
7. `lower_bound` works for every `0 <= k <= n <= 100000` without overflow, to 1e-9.
8. Tests are added for ruling 2 of the first T2 rulings: `lower_bound(True, 5)` and `lower_bound(1.0, 5)` raise.

### T1

9. `nearmiss check --out DIR`: for every record in every `<name>.jsonl` listed in `<DIR>/MANIFEST.json`, the diff file exists and its length and sha256 equal the record's. Prints one line per mismatch to stderr, returns 1 on any, 0 on none, 2 when the manifest is missing. This is spec A2's check, run on the live output; the mirror re-diff stays a review step.
10. `table` gains `--entries FILE`: it writes the entry list as indented JSON with sorted keys and a trailing newline, in the order `render` uses. With `--check` nothing is written. `nearmiss.table.block(entries) -> str` is `render(entries)`, the one text that goes between the markers.
11. A repository test, `tests/nearmiss/test_readme_current.py`, reads the committed `README.md` and `data/nearmiss/TABLE.json` and asserts `current(readme, block(entries))`. It also asserts the README has a heading `## Kill criteria` followed, before the next heading, by the two dates `2027-01-31` and `2027-03-31`. This is spec A3 and A10. It fails until the orchestrator lands the README change, which is expected.

### Amendments to the spec

- A6's "scored better than its parent" is read as "scored better than the unedited checkout the edit was applied to". The harness applies every edit to one clean checkout, so that checkout is the parent.
- Follow-ups from the review, out of scope and not fixed here: stale diff files on a rerun with fewer rows; path-shaped row ids; a wrong `--mirrors` path exiting 0; the float edge at exactly 1 percent; fifteen surviving mutants on encoding and ordering details.
