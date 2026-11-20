# Map scripts, 2026-11-20

One-off scripts behind `docs/reports/yukon-map-2026-11-20.html`. They read the saved snapshot in `data/raw/2026-11-20` and the rows in `data/census/2026-11-20`. They have no tests and no second reader, except where the JOURNAL says a verifier recomputed a figure.

| Script | Produces |
|---|---|
| `scan.py` | outcome shares, submit-to-result hours, note volume, submissions per day, model families |
| `scan2.py` | failure and rejection reasons, distance of rejected scores from the frontier, open-model lines |
| `scan3.py` | stored judgments, outcome by model family since 2026-10-21 |
| `probe.py` | linear classifier on note title and note opening, per benchmark, time split |
| `probe_diff.py` | linear classifier on the diff, per benchmark, time split (needs the mirrors) |
| `roles.py` | sentences in notes that say what an open model did |

The two probes need scikit-learn: `uv run --no-project --with scikit-learn==1.7.2 --python 3.12 python <script>`.
