"""Run the v3 pipeline: panel -> checks -> history -> features -> tiers -> tier_figures -> compare.

Downloading is a separate, explicit step (`python -m src.fetch`), so the analysis
always runs on the frozen files pinned by data/manifest/trillium.json.

Each stage re-runs on its own when its inputs changed: the stage records a hash of
its input (the manifest, or the previous stage's stamp) and of the code and config
it depends on. So editing config.py or panel.py re-runs panel and everything after
it, without remembering to pass --refresh. --refresh STAGE forces a re-run anyway.

    python -m src.pipeline                   # run whatever is stale
    python -m src.pipeline --refresh panel   # force panel and every later stage
    python -m src.pipeline --fetch           # fetch missing epochs first (network)
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from src import checks, compare, config, features, fetch, history, panel, tier_figures, tiers

STAGES = ["panel", "checks", "history", "features", "tiers", "tier_figures", "compare"]
SRC = Path(__file__).resolve().parent
DEPENDS = {
    "panel": ["panel.py", "config.py"],
    "checks": ["checks.py", "config.py"],
    "history": ["history.py", "metrics.py", "config.py"],
    "features": ["features.py", "config.py"],
    "tiers": ["tiers.py", "features.py", "config.py"],
    "tier_figures": ["tier_figures.py", "tiers.py", "features.py", "config.py"],
    "compare": ["compare.py", "compare_figures.py", "rotor.py", "tier_figures.py", "tiers.py", "features.py", "config.py"],
}


def stamp_path(stage: str) -> Path:
    return config.processed_dir() / "stamps" / f"{stage}.json"


def input_hash(stage: str) -> str:
    h = hashlib.sha256()
    if stage == "panel":
        h.update(config.manifest_path().read_bytes() if config.manifest_path().exists() else b"")
    else:
        prev = STAGES[STAGES.index(stage) - 1]
        p = stamp_path(prev)
        h.update(p.read_bytes() if p.exists() else b"")
    for f in DEPENDS[stage]:
        h.update((SRC / f).read_bytes())
    return h.hexdigest()


def is_fresh(stage: str) -> bool:
    p = stamp_path(stage)
    return p.exists() and json.loads(p.read_text()).get("input_hash") == input_hash(stage)


def write_stamp(stage: str) -> None:
    p = stamp_path(stage)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"stage": stage, "input_hash": input_hash(stage)}) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--refresh", choices=STAGES, help="force this stage and every later one")
    ap.add_argument("--fetch", action="store_true", help="fetch missing epochs first (network)")
    a = ap.parse_args()
    if a.fetch:
        fetch.run()
    run = {"panel": panel.build, "checks": checks.run, "history": history.run,
           "features": features.build, "tiers": tiers.run,
           "tier_figures": tier_figures.run, "compare": compare.run}
    force_from = STAGES.index(a.refresh) if a.refresh else len(STAGES)
    stale = False
    for i, stage in enumerate(STAGES):
        if stale or i >= force_from or not is_fresh(stage):
            print(f"== {stage}")
            run[stage]()
            write_stamp(stage)
            stale = True
        else:
            print(f"== {stage}: up to date")


if __name__ == "__main__":
    main()
