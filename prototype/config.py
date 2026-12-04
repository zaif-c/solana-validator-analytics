"""Paths, data sources and analysis constants for the PROTOTYPE (not v3).

The prototype analyzes one frozen current-state snapshot (Votor era, epoch 1103), kept
for reference and as a first draft of v4's collector. It analyzes one frozen snapshot of the staked Solana validator set. Every stage
reads files on disk; only `prototype.snapshot` touches the network. Everything it reads
and writes lives under prototype/data/ (snapshots tracked, processed/ gitignored).
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent   # the prototype/ folder

# --- Data sources ----------------------------------------------------------
RPC_URL = os.environ.get("SVA_RPC_URL", "https://api.mainnet-beta.solana.com")
STAKEWIZ_URL = "https://api.stakewiz.com/validators"
HTTP_TIMEOUT = 120
USER_AGENT = "solana-validator-analytics/v3 (research)"

# RPC methods pulled into every snapshot, saved as <name>.json.gz
RPC_METHODS = ["getEpochInfo", "getVoteAccounts", "getClusterNodes", "getBlockProduction"]

LAMPORTS_PER_SOL = 1_000_000_000


# --- Paths -------------------------------------------------------------------
def data_dir() -> Path:
    return Path(os.environ.get("SVA_PROTOTYPE_DATA_DIR", ROOT / "data"))


def snapshots_dir() -> Path:
    return data_dir() / "snapshots"


def processed_dir() -> Path:
    return data_dir() / "processed"


def validators_path() -> Path:
    return processed_dir() / "validators.parquet"


def checks_path() -> Path:
    return processed_dir() / "checks.json"


def results_path() -> Path:
    return processed_dir() / "results.json"


def tables_dir() -> Path:
    return processed_dir() / "tables"


def figures_dir() -> Path:
    return processed_dir() / "figures"


def clusters_path() -> Path:
    return processed_dir() / "clusters.parquet"


# --- Analysis constants ------------------------------------------------------
# Stake thresholds for Nakamoto-style coefficients ("how many entities control
# at least this share of stake?").
#   0.20 : Alpenglow's Byzantine-stake bound
#   1/3  : classic BFT / TowerBFT halting threshold
#   0.40 : Alpenglow's combined bound (20% Byzantine + 20% crashed)
STAKE_THRESHOLDS = {"20%": 0.20, "33.3%": 1 / 3, "40%": 0.40}

# Grouping dimensions for concentration / correlated-failure analysis.
# Keys are column names in validators.parquet.
CONCENTRATION_DIMENSIONS = {
    "country": "Country (IP geolocation)",
    "city": "City (IP geolocation)",
    "asn": "Autonomous system (network operator)",
    "ip_org": "Hosting provider (ASN organization)",
    "asn_city": "Data center proxy (ASN + city)",
    "client_id": "Client build (gossip clientId)",
    "client_family": "Client codebase family",
}

# Gossip clientId -> codebase family. Forks share their parent's failure modes.
CLIENT_FAMILY = {
    "Agave": "Agave",
    "JitoLabs": "Agave",
    "AgaveBam": "Agave",
    "HarmonicAgave": "Agave",
    "Rakurai": "Agave",
    "Raiku": "Agave",
    "Firedancer": "Firedancer",
    "HarmonicFiredancer": "Firedancer",
    "FireBAM": "Firedancer",
}
UNKNOWN = "Unknown"

# Number of most recent *complete* epochs used for vote-credit performance.
CREDIT_EPOCHS = 4

# Reliability metrics reported against stake. `rel_credits` (vote credits per SOL
# vs the epoch median) is computed but left out: after Votor its epoch-to-epoch
# rank correlation is weak (~0.2 at epoch 1103), so it is mostly noise. checks.json
# reports that correlation for each snapshot.
RELIABILITY_METRICS = ["skip_rate", "vote_success", "uptime"]

# --- Archetype clustering ----------------------------------------------------
ARCHETYPE_FEATURES = [
    "log_stake",
    "commission",
    "skip_rate",
    "vote_success",
    "age_epochs",
    "is_jito",
]
# Validators left out of clustering because they are not functioning: delinquent, or
# Stakewiz vote success / uptime below this percent. Without this, k=2 just splits
# off the ~40 dead validators. They are reported as their own group.
ARCHETYPE_MIN_ACTIVITY_PCT = 50.0
# "rank": percentile-rank each feature before standardizing, so a few extreme
# values (commission 100, skip rate 0.19) do not define the clusters. "standard":
# plain z-scores, as in v1/v2.
ARCHETYPE_SCALING = "rank"
PCA_VARIANCE = 0.85          # keep the fewest PCs explaining at least this share
K_RANGE = range(2, 11)
N_CLUSTERS = None            # None -> pick k with the best silhouette in K_RANGE
RANDOM_STATE = 42
N_INIT = 10
