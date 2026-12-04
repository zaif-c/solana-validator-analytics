"""Run the v3 pipeline on a frozen snapshot.

Stages (each skips itself if its output exists; --refresh STAGE re-runs it and
everything after it):

    build     snapshot -> data/processed/validators.parquet
    checks    data-quality report -> checks.json
    analysis  stake, concentration, reliability, archetypes -> results.json + tables/
    report    figures/ + report.md

Pulling a new snapshot is a separate, explicit step: `python -m src.prototype.snapshot`.

    python -m src.prototype.pipeline                         # latest frozen snapshot
    python -m src.prototype.pipeline --snapshot data/snapshots/epoch_1103_...
    python -m src.prototype.pipeline --refresh analysis
"""
from __future__ import annotations

import argparse
from pathlib import Path

from src.prototype import analysis, build, checks, config, report

STAGES = ["build", "checks", "analysis", "report"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--snapshot", type=Path, help="snapshot folder (default: latest)")
    ap.add_argument("--refresh", choices=STAGES, help="re-run this stage and all later ones")
    a = ap.parse_args()

    if a.snapshot and not a.refresh:
        prev = config.processed_dir() / "snapshot_used.txt"
        if prev.exists() and prev.read_text().strip() != a.snapshot.name:
            a.refresh = "build"
    start = STAGES.index(a.refresh) if a.refresh else len(STAGES)
    fresh = lambda s: STAGES.index(s) >= start  # noqa: E731

    print(f"data_dir: {config.data_dir()}")
    df = build.run(a.snapshot, refresh=fresh("build"))
    checks.run(df, refresh=fresh("checks"))
    analysis.run(df, refresh=fresh("analysis"))
    report.run()


if __name__ == "__main__":
    main()
