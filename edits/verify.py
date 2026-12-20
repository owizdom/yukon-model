"""Rates with exact lower bounds, and the refusing report."""

from __future__ import annotations

import hashlib
import math

from edits import split

_ALPHA = 0.05


def _log_tail_terms(k: int, n: int) -> list[float]:
    top = math.lgamma(n + 1)
    return [top - math.lgamma(i + 1) - math.lgamma(n - i + 1) for i in range(k, n + 1)]


def _log_tail(coeffs: list[float], k: int, n: int, p: float) -> float:
    """log P(X >= k) for X ~ Binomial(n, p), summed in log space."""
    lp, lq = math.log(p), math.log1p(-p)
    terms = [c + (k + j) * lp + (n - k - j) * lq for j, c in enumerate(coeffs)]
    peak = max(terms)
    return peak + math.log(sum(math.exp(t - peak) for t in terms))


def lower_bound(k: int, n: int) -> float:
    """One-sided 95 percent Clopper-Pearson lower bound for k successes of n."""
    for value in (k, n):
        if type(value) is not int:
            raise ValueError(f"counts must be integers, got {value!r}")
    if k < 0 or n < 0:
        raise ValueError("counts must not be negative")
    if k > n:
        raise ValueError(f"k = {k} is more than n = {n}")
    if k == 0 or n == 0:
        return 0.0
    if k == n:
        return math.exp(math.log(_ALPHA) / n)
    if k == 1:
        return -math.expm1(math.log1p(-_ALPHA) / n)
    coeffs = _log_tail_terms(k, n)
    target = math.log(_ALPHA)
    low, high = 0.0, k / n
    for _ in range(60):
        mid = (low + high) / 2
        if mid <= 0.0 or mid >= 1.0:
            break
        if _log_tail(coeffs, k, n, mid) < target:
            low = mid
        else:
            high = mid
        if high - low < 1e-13:
            break
    return (low + high) / 2


def _rate(count: int, n: int) -> float:
    return count / n if n else 0.0


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def _baseline_of(verdict: dict, parent_score):
    own = verdict.get("baseline")
    if own is not None and not _is_number(own):
        raise ValueError(f"baseline must be a number or null, got {own!r}")
    return parent_score if own is None else own


def summarise(
    verdicts: list[dict], parent_score=None, direction=None, margin: float = 0.0
) -> dict:
    if not _is_number(margin) or margin < 0 or not math.isfinite(margin):
        raise ValueError(f"margin must be a finite number of at least 0, got {margin!r}")
    if parent_score is not None and not _is_number(parent_score):
        raise ValueError(f"parent_score must be a number, got {parent_score!r}")
    baselines = [_baseline_of(v, parent_score) for v in verdicts]
    in_play = parent_score is not None or any(b is not None for b in baselines)
    if in_play and direction not in ("-", "+"):
        raise ValueError(f"direction must be '-' or '+' when a baseline is given, got {direction!r}")
    n = len(verdicts)
    valid = sum(1 for v in verdicts if v["verdict"] == "valid")
    matches = sum(1 for v in verdicts if v["matches_real"] is True)
    out: dict = {
        "n": n,
        "valid": valid,
        "improving": None,
        "matches": matches,
        "valid_rate": _rate(valid, n),
        "improving_rate": None,
        "match_rate": _rate(matches, n),
        "valid_low": lower_bound(valid, n),
        "improving_low": None,
        "match_low": lower_bound(matches, n),
    }
    if not in_play:
        return out
    improving = 0
    for v, base in zip(verdicts, baselines):
        if v["verdict"] != "valid":
            continue
        if base is None:
            return out
        score = v.get("score")
        if not _is_number(score):
            continue
        if direction == "-":
            better = score < base * (1 - margin)
        else:
            better = score > base * (1 + margin)
        if better:
            improving += 1
    out["improving"] = improving
    out["improving_rate"] = _rate(improving, n)
    out["improving_low"] = lower_bound(improving, n)
    return out


def check_verdicts(verdicts: list[dict]) -> None:
    for pos, v in enumerate(verdicts):
        if not isinstance(v, dict):
            raise ValueError(f"verdict record at position {pos} is not an object")
        if not isinstance(v.get("site"), str) or not v["site"]:
            raise ValueError(f"verdict record at position {pos} has no non-empty string 'site'")
        if not isinstance(v.get("verdict"), str):
            raise ValueError(f"verdict record at position {pos} has no string 'verdict'")
        if not isinstance(v.get("matches_real"), bool):
            raise ValueError(f"verdict record at position {pos} has no boolean 'matches_real'")
        if "score" not in v or not (v["score"] is None or _is_number(v["score"])):
            raise ValueError(f"verdict record at position {pos} has a 'score' that is not a number or null")


def report(
    verdicts: list[dict],
    sites: list[dict],
    ledger: dict,
    since: str,
    n: int,
    seed: int,
    model: str,
    parent_score=None,
    direction=None,
    margin: float = 0.0,
) -> dict:
    split.check_sites(sites)
    check_verdicts(verdicts)
    split.check_since(since)
    split.check_ledger(sites, ledger)
    by_id = {s["site"]: s for s in sites}
    ids = [v["site"] for v in verdicts]
    named = [by_id[i] for i in dict.fromkeys(ids) if i in by_id]
    split.assert_clean(named, ledger, since)
    unknown = sorted(set(ids) - set(by_id))
    if unknown:
        raise ValueError("verdicts name sites absent from the sites file: " + ", ".join(unknown))
    if len(set(ids)) != len(ids):
        raise ValueError("a site id repeats in the verdicts")
    if n != len(verdicts):
        raise ValueError(f"n = {n} but there are {len(verdicts)} verdicts")
    drawn = {s["site"] for s in split.draw(split.after(sites, ledger, since), n, seed)}
    if set(ids) != drawn:
        raise ValueError("the verdict sites are not the drawn sites")
    summary = summarise(verdicts, parent_score=parent_score, direction=direction, margin=margin)
    digest = hashlib.sha256("\n".join(sorted(ids)).encode("utf-8")).hexdigest()
    return {
        "model": model,
        "since": since,
        "n": n,
        "seed": seed,
        "margin": margin,
        "direction": direction,
        "sites_sha256": digest,
        "summary": summary,
    }
