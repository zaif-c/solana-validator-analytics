"""Pull one snapshot of the validator set and freeze it to disk.

A snapshot is a folder data/snapshots/epoch_<E>_<YYYYMMDDTHHMMZ>/ holding the raw
responses (gzipped JSON) plus manifest.json. Later stages only read snapshots, so
the analysis is reproducible from the frozen files.

    python -m src.prototype.snapshot            # pull a new snapshot
    python -m src.prototype.snapshot --list     # list frozen snapshots
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from src.prototype import config


def _post_rpc(session, method: str, params: list | None = None) -> dict:
    payload = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params:
        payload["params"] = params
    r = session.post(config.RPC_URL, json=payload, timeout=config.HTTP_TIMEOUT)
    r.raise_for_status()
    body = r.json()
    if "error" in body:
        raise RuntimeError(f"{method}: {body['error']}")
    return body["result"]


def _write_gz(path: Path, obj) -> str:
    raw = json.dumps(obj, separators=(",", ":")).encode()
    with open(path, "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", mtime=0) as f:
        f.write(raw)
    return hashlib.sha256(raw).hexdigest()


def read_gz(path: Path):
    with gzip.open(path, "rb") as f:
        return json.loads(f.read())


def pull(out_root: Path | None = None) -> Path:
    import requests

    session = requests.Session()
    session.headers["User-Agent"] = config.USER_AGENT
    pulled: dict[str, object] = {}
    times: dict[str, str] = {}

    for method in config.RPC_METHODS:
        print(f"  RPC {method} ...")
        pulled[method] = _post_rpc(session, method)
        times[method] = datetime.now(timezone.utc).isoformat()

    print("  Stakewiz /validators ...")
    r = session.get(config.STAKEWIZ_URL, timeout=config.HTTP_TIMEOUT)
    r.raise_for_status()
    pulled["stakewiz_validators"] = r.json()
    times["stakewiz_validators"] = datetime.now(timezone.utc).isoformat()

    epoch = pulled["getEpochInfo"]["epoch"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%MZ")
    out = (out_root or config.snapshots_dir()) / f"epoch_{epoch}_{stamp}"
    out.mkdir(parents=True, exist_ok=False)

    files = {}
    for name, obj in pulled.items():
        fname = f"{name}.json.gz"
        files[name] = {"file": fname, "sha256": _write_gz(out / fname, obj), "pulled_at": times[name]}

    info = pulled["getEpochInfo"]
    manifest = {
        "epoch": epoch,
        "slot": info["absoluteSlot"],
        "slot_index": info["slotIndex"],
        "slots_in_epoch": info["slotsInEpoch"],
        "rpc_url": config.RPC_URL,
        "stakewiz_url": config.STAKEWIZ_URL,
        "files": files,
        "counts": {
            "vote_accounts_current": len(pulled["getVoteAccounts"]["current"]),
            "vote_accounts_delinquent": len(pulled["getVoteAccounts"]["delinquent"]),
            "cluster_nodes": len(pulled["getClusterNodes"]),
            "stakewiz_validators": len(pulled["stakewiz_validators"]),
        },
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return out


def list_snapshots() -> list[Path]:
    root = config.snapshots_dir()
    return sorted(p for p in root.glob("epoch_*") if (p / "manifest.json").exists())


def latest_snapshot() -> Path:
    snaps = list_snapshots()
    if not snaps:
        raise FileNotFoundError(
            f"No snapshot in {config.snapshots_dir()}. Run `python -m src.prototype.snapshot` first."
        )
    return snaps[-1]


def load(snapshot: Path) -> dict:
    """Load every file of a snapshot, verifying checksums against the manifest."""
    manifest = json.loads((snapshot / "manifest.json").read_text())
    out = {"manifest": manifest}
    for name, meta in manifest["files"].items():
        path = snapshot / meta["file"]
        with gzip.open(path, "rb") as f:
            raw = f.read()
        if hashlib.sha256(raw).hexdigest() != meta["sha256"]:
            raise ValueError(f"Checksum mismatch for {path}")
        out[name] = json.loads(raw)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="list frozen snapshots and exit")
    args = ap.parse_args()
    if args.list:
        for p in list_snapshots():
            m = json.loads((p / "manifest.json").read_text())
            print(f"{p.name}  epoch={m['epoch']}  counts={m['counts']}")
        return
    out = pull()
    print(f"Snapshot frozen at {out}")


if __name__ == "__main__":
    main()
