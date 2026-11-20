"""The only module that talks to the Yukon API: GET requests, saved as a snapshot."""

from __future__ import annotations

import hashlib
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

API_BASE = "https://api.yukon.org/api"
USER_AGENT = "census-script/0.1"
MIN_INTERVAL = 0.25
TIMEOUT_SECONDS = 60
MAX_RETRIES = 5
MAX_THROTTLE_WAITS = 30
DEFAULT_RETRY_AFTER = 5.0

_last_request_at: list[float | None] = [None]


def _pace(sleep, clock) -> None:
    """Hold requests to at most four a second."""
    last = _last_request_at[0]
    if last is not None:
        wait = last + MIN_INTERVAL - clock()
        if wait > 0:
            sleep(wait)
    _last_request_at[0] = clock()


def _retry_after(err: urllib.error.HTTPError) -> float:
    value = err.headers.get("Retry-After") if err.headers else None
    try:
        return max(0.0, min(float(value), 600.0))
    except (TypeError, ValueError):
        return DEFAULT_RETRY_AFTER


def _is_timeout(err: BaseException) -> bool:
    if isinstance(err, TimeoutError):
        return True
    return isinstance(err, urllib.error.URLError) and isinstance(err.reason, TimeoutError)


def get_json(
    url: str,
    *,
    opener: Callable = urllib.request.urlopen,
    sleep: Callable = time.sleep,
    clock: Callable = time.monotonic,
):
    """GET a URL and parse the JSON body.

    Server errors, timeouts and dropped connections are retried with
    exponential backoff, up to five times. A 429 waits for Retry-After.
    """
    retries = 0
    throttles = 0
    while True:
        _pace(sleep, clock)
        request = urllib.request.Request(
            url,
            method="GET",
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        try:
            with opener(request, timeout=TIMEOUT_SECONDS) as response:
                body = response.read()
            return json.loads(body)
        except urllib.error.HTTPError as err:
            if err.code == 429 and throttles < MAX_THROTTLE_WAITS:
                throttles += 1
                sleep(_retry_after(err))
                continue
            if err.code < 500 or retries >= MAX_RETRIES:
                raise
        except (
            urllib.error.URLError,
            http.client.IncompleteRead,
            ConnectionError,
            TimeoutError,
        ) as err:
            retryable = (
                _is_timeout(err)
                or isinstance(err, (http.client.IncompleteRead, ConnectionError))
                or (
                    isinstance(err, urllib.error.URLError)
                    and isinstance(err.reason, ConnectionError)
                )
            )
            if not retryable or retries >= MAX_RETRIES:
                raise
        sleep(2.0**retries)
        retries += 1


def safe_name(identifier: str) -> str:
    """An id usable as a file name, or an error."""
    if not identifier or "/" in identifier or "\\" in identifier or identifier in (".", ".."):
        raise ValueError(f"not usable as a file name: {identifier!r}")
    return identifier


def _dump(value) -> bytes:
    text = json.dumps(value, sort_keys=True, indent=1, ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def fetch_snapshot(
    out_dir: str | Path,
    *,
    get_json: Callable = get_json,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> Path:
    """Write benchmarks.json, one submissions file per benchmark and MANIFEST.json."""
    out = Path(out_dir)
    if (out / "MANIFEST.json").exists():
        raise FileExistsError(f"{out / 'MANIFEST.json'} already exists")

    listing = get_json(f"{API_BASE}/benchmarks")
    benchmarks = listing["benchmarks"]
    files: dict[str, bytes] = {"benchmarks.json": _dump({"benchmarks": benchmarks})}
    for benchmark in benchmarks:
        bench_id = safe_name(benchmark["id"])
        quoted = urllib.parse.quote(bench_id, safe="")
        reply = get_json(f"{API_BASE}/benchmarks/{quoted}/submissions")
        files[f"submissions/{bench_id}.json"] = _dump({"submissions": reply["submissions"]})

    fetched_at = now().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest = {
        "api_base": API_BASE,
        "fetched_at": fetched_at,
        "files": {
            name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())
        },
    }
    out.mkdir(parents=True, exist_ok=True)
    if len(files) > 1:
        (out / "submissions").mkdir(exist_ok=True)
    for name, data in files.items():
        (out / name).write_bytes(data)
    (out / "MANIFEST.json").write_bytes(_dump(manifest))
    return out
