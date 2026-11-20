"""Rates, the paired bootstrap and the report file."""

from __future__ import annotations

import random

VERDICTS = (
    "request_failed",
    "unchanged",
    "no_site",
    "build_failed",
    "check_failed",
    "valid",
)

MIN_DIFFERENCE = 0.10


def rates(verdicts: list[dict]) -> dict:
    n = len(verdicts)
    out: dict = {"n": n}
    for name in VERDICTS:
        out[name] = sum(1 for v in verdicts if v["verdict"] == name)
    matches = sum(1 for v in verdicts if v["matches_real"])
    out["valid_rate"] = out["valid"] / n if n else 0.0
    out["unchanged_rate"] = out["unchanged"] / n if n else 0.0
    out["match_rate"] = matches / n if n else 0.0
    return out


def paired_difference(base: list[dict], tuned: list[dict], resamples: int = 10000, seed: int = 0) -> dict:
    if [r["site"] for r in base] != [r["site"] for r in tuned]:
        raise ValueError("the two arms are not judged on the same sites in the same order")
    n = len(base)
    gained = sum(1 for r in tuned if r["verdict"] == "valid") - sum(
        1 for r in base if r["verdict"] == "valid"
    )
    difference = gained / n if n else 0.0
    if n == 0 or resamples <= 0:
        return {"difference": difference, "low": 0.0, "high": 0.0, "n": n, "passes": False}
    per_site = [
        (t["verdict"] == "valid") - (b["verdict"] == "valid") for b, t in zip(base, tuned)
    ]
    rng = random.Random(seed)
    means = sorted(
        sum(per_site[rng.randrange(n)] for _ in range(n)) / n for _ in range(resamples)
    )

    def rank(per_mille: int) -> float:
        position = max(1, -(-per_mille * resamples // 1000))
        return means[position - 1]

    low, high = rank(25), rank(975)
    return {
        "difference": difference,
        "low": low,
        "high": high,
        "n": n,
        "passes": bool(gained * 10 >= n and low > 0),
    }


def _arm_lines(name: str, arm: dict) -> list[str]:
    return [
        f"| {name} | {arm['n']} | {arm['valid']} | {arm['valid_rate']:.4f} "
        f"| {arm['unchanged_rate']:.4f} | {arm['match_rate']:.4f} |"
    ]


def build(base: list[dict], tuned: list[dict]) -> str:
    paired = paired_difference(base, tuned)
    base_rates, tuned_rates = rates(base), rates(tuned)
    lines = [
        "# Edit proposer report",
        "",
        "## Rates",
        "",
        "| Arm | Sites | Valid | Valid rate | Unchanged rate | Match rate |",
        "|---|---|---|---|---|---|",
        *_arm_lines("base", base_rates),
        *_arm_lines("tuned", tuned_rates),
        "",
        "## Verdicts",
        "",
        "| Verdict | base | tuned |",
        "|---|---|---|",
        *[f"| {v} | {base_rates[v]} | {tuned_rates[v]} |" for v in VERDICTS],
        "",
        "## Paired difference in valid rate (tuned minus base)",
        "",
        f"- Sites: {paired['n']}",
        f"- Difference: {paired['difference']:.4f}",
        f"- 95% interval: {paired['low']:.4f} to {paired['high']:.4f}",
        f"- Bar: difference at least {MIN_DIFFERENCE:.2f} and interval low above 0",
        "",
        f"Result: {'PASS' if paired['passes'] else 'FAIL'}",
        "",
    ]
    return "\n".join(lines)
