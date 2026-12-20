"""Pick test sites that post-date a cutoff, and refuse any that do not."""

from __future__ import annotations

import random
import re
from datetime import datetime

_TIME = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]{1,6}))?Z")


class LeakError(ValueError):
    pass


def parse_time(value: object) -> datetime:
    """Parse a UTC instant; raise ValueError when the value is not one."""
    match = _TIME.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError(f"not a UTC timestamp like 2026-12-06T12:00:00Z: {value!r}")
    *head, frac = match.groups()
    micro = int((frac or "").ljust(6, "0"))
    try:
        return datetime(*(int(x) for x in head), micro)
    except ValueError:
        raise ValueError(f"not a UTC timestamp like 2026-12-06T12:00:00Z: {value!r}") from None


def check_since(since: object) -> datetime:
    try:
        return parse_time(since)
    except ValueError:
        raise ValueError(
            f"since must be a UTC timestamp like 2026-12-06T12:00:00Z, got {since!r}"
        ) from None


def _ledger_time(site: dict, ledger: dict) -> datetime | None:
    """The submission's parsed time, None when absent; ValueError naming it when bad."""
    sub = site["submission"]
    if sub not in ledger:
        return None
    try:
        return parse_time(ledger[sub])
    except ValueError as err:
        raise ValueError(f"ledger time for submission {sub}: {err}") from None


def check_ledger(sites: list[dict], ledger: dict) -> None:
    for site in sites:
        _ledger_time(site, ledger)


def check_sites(sites: list[dict]) -> None:
    """Refuse malformed records and repeated site ids, naming what is wrong."""
    seen: dict[str, int] = {}
    for pos, rec in enumerate(sites):
        if not isinstance(rec, dict):
            raise ValueError(f"site record at position {pos} is not an object")
        for key in ("site", "submission"):
            val = rec.get(key)
            if not isinstance(val, str) or not val:
                raise ValueError(
                    f"site record at position {pos} has no non-empty string {key!r}"
                )
        ident = rec["site"]
        if ident in seen:
            raise ValueError(
                f"site id {ident} appears twice (positions {seen[ident]} and {pos})"
            )
        seen[ident] = pos


def after(sites: list[dict], ledger: dict, since: str) -> list[dict]:
    check_sites(sites)
    cutoff = check_since(since)
    out = []
    for site in sites:
        when = _ledger_time(site, ledger)
        if when is None:
            raise LeakError(f"site {site['site']} has no promotion time in the ledger")
        if when > cutoff:
            out.append(site)
    return out


def draw(sites: list[dict], n: int, seed: int) -> list[dict]:
    check_sites(sites)
    ordered = sorted(sites, key=lambda s: s["site"])
    if len(ordered) < n:
        raise ValueError(f"asked for {n} sites but only {len(ordered)} were available")
    return random.Random(seed).sample(ordered, n)


def assert_clean(sites: list[dict], ledger: dict, since: str) -> None:
    check_sites(sites)
    cutoff = check_since(since)
    check_ledger(sites, ledger)
    bad = []
    for site in sites:
        when = _ledger_time(site, ledger)
        if when is None or not when > cutoff:
            bad.append(site["site"])
    if bad:
        raise LeakError(
            "sites at or before the cutoff, or missing from the ledger: " + ", ".join(bad)
        )
