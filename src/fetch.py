"""Download Trillium's per-epoch history for the v3 window and freeze it on disk.

For each epoch in the window (703..1023) it fetches `/epoch_data/<e>` and `/validator_rewards/<e>`
and saves each response **unchanged** (gzipped) under data/raw/trillium/. A manifest
(data/manifest/trillium.json, tracked in git) records, per file: URL, ETag,
Last-Modified, SHA-256 of the response body, size, row count and when it was fetched.
That pins exactly which upstream version of Trillium's data v3 analyzed, since
Trillium corrects published epochs in place at the same URL.

Behavior:
- One request at a time, at most MAX_REQUESTS_PER_SECOND (Trillium allows 10/s).
- Order: a few key epochs, then every 8th epoch, every 4th, every 2nd, then the rest,
  so an evenly spread sample covering every era lands first.
- Each response is checked (HTTP 200, JSON parses, right shape, every row's epoch
  matches, license keys present) before it is saved. Files are written to `.part`
  and renamed only once complete.
- Resumable: a file already on disk whose hash matches the manifest is skipped
  without a request.
- `--recheck` asks Trillium whether each saved file changed (If-None-Match /
  If-Modified-Since). 304 = unchanged; 200 = Trillium restated the epoch, which is
  saved and logged under "restatements".

    python -m src.fetch                     # fetch whatever is missing
    python -m src.fetch --epochs 703 951    # specific epochs
    python -m src.fetch --recheck           # ask Trillium if saved files changed
    python -m src.fetch --verify            # re-hash saved files against the manifest
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from src import config


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_order(epochs: list[int]) -> list[int]:
    """Key epochs first, then strides of 8, 4, 2, 1 from the window start."""
    key = [config.EPOCH_FIRST, config.EPOCH_LAST, *config.KNOWN_PROBLEM_EPOCHS]
    def level(e: int) -> int:
        off = e - config.EPOCH_FIRST
        for i, stride in enumerate((8, 4, 2)):
            if off % stride == 0:
                return i
        return 3
    first = [e for e in key if e in epochs]
    rest = sorted((e for e in epochs if e not in first), key=lambda e: (level(e), e))
    return first + rest


# --- Manifest ----------------------------------------------------------------------
def load_manifest() -> dict:
    p = config.manifest_path()
    if p.exists():
        return json.loads(p.read_text())
    return {
        "source": config.TRILLIUM_BASE,
        "license": "CC BY 4.0 (https://legacy.trillium.so/pages/trillium-api-documentation.html#license)",
        "credit": "Data: Trillium (https://trillium.so)",
        "window": [config.EPOCH_FIRST, config.EPOCH_LAST],
        "runs": [],
        "files": {},
        "restatements": [],
    }


def save_manifest(m: dict) -> None:
    p = config.manifest_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.part")
    m["files"] = dict(sorted(m["files"].items(), key=lambda kv: (kv[0].split("/")[0], int(kv[0].split("/")[1]))))
    tmp.write_text(json.dumps(m, indent=1, sort_keys=False) + "\n")
    os.replace(tmp, p)


# --- Validation of one response ----------------------------------------------------------
class BadResponse(Exception):
    pass


def validate(endpoint: str, epoch: int, body: bytes) -> int:
    """Return the row count, or raise BadResponse. Nothing is saved unless this passes."""
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise BadResponse(f"not JSON ({exc})") from exc
    if endpoint == "validator_rewards":
        if not isinstance(data, list) or not data:
            raise BadResponse(f"expected a non-empty list, got {type(data).__name__} of len {len(data) if hasattr(data, '__len__') else '?'}")
        wrong = [r.get("epoch") for r in data if r.get("epoch") != epoch]
        if wrong:
            raise BadResponse(f"{len(wrong)} rows have epoch != {epoch} (e.g. {wrong[:3]})")
        missing = sum(1 for r in data if not all(k in r for k in config.ATTRIBUTION_KEYS))
        if missing:
            raise BadResponse(f"{missing} rows lack Trillium's license keys")
        return len(data)
    if endpoint == "epoch_data":
        if not isinstance(data, dict) or data.get("epoch") != epoch:
            raise BadResponse(f"expected an object for epoch {epoch}, got epoch={getattr(data, 'get', lambda k: None)('epoch')}")
        if not all(k in data for k in config.ATTRIBUTION_KEYS):
            raise BadResponse("lacks Trillium's license keys")
        return 1
    raise ValueError(endpoint)


# --- HTTP ----------------------------------------------------------------------------------
class Client:
    def __init__(self) -> None:
        self.s = requests.Session()
        self.s.headers["User-Agent"] = config.USER_AGENT
        self.s.headers["Accept-Encoding"] = "gzip"
        self.min_gap = 1.0 / config.MAX_REQUESTS_PER_SECOND
        self.last = 0.0

    def get(self, url: str, headers: dict | None = None) -> requests.Response:
        for attempt in range(config.MAX_RETRIES):
            wait = self.min_gap - (time.monotonic() - self.last)
            if wait > 0:
                time.sleep(wait)
            self.last = time.monotonic()
            try:
                r = self.s.get(url, headers=headers or {}, timeout=config.HTTP_TIMEOUT)
            except requests.RequestException as exc:
                delay = 2 ** attempt
                print(f"    network error ({exc.__class__.__name__}); retry in {delay}s", flush=True)
                time.sleep(delay)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                ra = r.headers.get("Retry-After")
                delay = float(ra) if ra and ra.replace(".", "", 1).isdigit() else 2 ** attempt
                print(f"    HTTP {r.status_code}; retry in {delay:.0f}s", flush=True)
                time.sleep(delay)
                continue
            return r
        raise RuntimeError(f"gave up after {config.MAX_RETRIES} attempts: {url}")


# --- One file ---------------------------------------------------------------------------------
def write_atomic(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with open(part, "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", mtime=0) as gz:
        gz.write(body)
    # read back before committing the file
    with gzip.open(part, "rb") as fh:
        if hashlib.sha256(fh.read()).hexdigest() != hashlib.sha256(body).hexdigest():
            raise BadResponse("gzip round-trip mismatch")
    os.replace(part, path)


def file_ok(entry: dict | None, path: Path) -> bool:
    if not entry or not path.exists():
        return False
    try:
        with gzip.open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest() == entry.get("sha256")
    except (OSError, EOFError):
        return False


def fetch_one(client: Client, m: dict, endpoint: str, epoch: int, recheck: bool, stats: dict) -> None:
    key = f"{endpoint}/{epoch}"
    path = config.raw_path(endpoint, epoch)
    entry = m["files"].get(key)
    have = file_ok(entry, path)
    if have and not recheck:
        stats["skipped"] += 1
        return
    url = config.TRILLIUM_BASE + config.ENDPOINTS[endpoint].format(epoch=epoch)
    headers = {}
    if have:
        if entry.get("etag"):
            headers["If-None-Match"] = entry["etag"]
        if entry.get("last_modified"):
            headers["If-Modified-Since"] = entry["last_modified"]
    r = client.get(url, headers)
    if r.status_code == 304:
        entry["checked_at"] = now()
        stats["unchanged"] += 1
        return
    if r.status_code != 200:
        stats["failed"].append(f"{key}: HTTP {r.status_code}")
        print(f"  {key}: HTTP {r.status_code}", flush=True)
        return
    body = r.content
    try:
        rows = validate(endpoint, epoch, body)
    except BadResponse as exc:
        stats["failed"].append(f"{key}: {exc}")
        print(f"  {key}: REJECTED ({exc})", flush=True)
        return
    sha = hashlib.sha256(body).hexdigest()
    if have and sha == entry.get("sha256"):
        entry["checked_at"] = now()
        stats["unchanged"] += 1
        return
    write_atomic(path, body)
    new = {
        "url": url,
        "etag": r.headers.get("ETag"),
        "last_modified": r.headers.get("Last-Modified"),
        "sha256": sha,
        "bytes": len(body),
        "gz_bytes": path.stat().st_size,
        "rows": rows,
        "fetched_at": now(),
    }
    if have:
        m["restatements"].append({
            "file": key, "detected_at": now(),
            "old": {k: entry.get(k) for k in ("sha256", "etag", "last_modified", "rows", "fetched_at")},
            "new": {k: new[k] for k in ("sha256", "etag", "last_modified", "rows")},
        })
        stats["restated"] += 1
        print(f"  {key}: RESTATED by Trillium (saved new version)", flush=True)
    else:
        stats["fetched"] += 1
    m["files"][key] = new


def verify(m: dict) -> int:
    bad = 0
    for key, entry in m["files"].items():
        endpoint, epoch = key.split("/")
        if not file_ok(entry, config.raw_path(endpoint, int(epoch))):
            print(f"  MISMATCH or missing: {key}")
            bad += 1
    print(f"verified {len(m['files'])} files, {bad} bad")
    return bad


def run(epochs: list[int] | None = None, recheck: bool = False) -> dict:
    epochs = fetch_order(list(epochs or config.EPOCHS))
    m = load_manifest()
    client = Client()
    stats = {"skipped": 0, "fetched": 0, "unchanged": 0, "restated": 0, "failed": []}
    run_rec = {"started_at": now(), "epochs": [min(epochs), max(epochs)], "n_epochs": len(epochs), "recheck": recheck}
    t0 = time.monotonic()
    try:
        for i, e in enumerate(epochs, 1):
            for endpoint in ("epoch_data", "validator_rewards"):
                fetch_one(client, m, endpoint, e, recheck, stats)
            if i % 10 == 0 or i == len(epochs):
                save_manifest(m)
                el = time.monotonic() - t0
                print(f"[{i}/{len(epochs)}] epoch {e}  fetched={stats['fetched']} skipped={stats['skipped']} "
                      f"unchanged={stats['unchanged']} restated={stats['restated']} failed={len(stats['failed'])}  {el/60:.1f} min",
                      flush=True)
    finally:
        run_rec.update(finished_at=now(), **{k: (v if not isinstance(v, list) else v) for k, v in stats.items()})
        if stats["fetched"] or stats["restated"] or stats["unchanged"] or stats["failed"]:
            m["runs"].append(run_rec)
        save_manifest(m)
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--epochs", type=int, nargs="*", help="specific epochs (default: the whole window)")
    ap.add_argument("--recheck", action="store_true", help="ask Trillium whether saved files changed")
    ap.add_argument("--verify", action="store_true", help="re-hash saved files against the manifest; no network")
    a = ap.parse_args()
    if a.verify:
        sys.exit(1 if verify(load_manifest()) else 0)
    stats = run(a.epochs, a.recheck)
    if stats["failed"]:
        print("FAILED:", *stats["failed"], sep="\n  ")
        sys.exit(1)


if __name__ == "__main__":
    main()
