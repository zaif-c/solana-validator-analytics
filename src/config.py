"""Paths, data sources and analysis constants for v3.

v3 analyzes a frozen history of validator behavior before Votor: Trillium's
per-validator, per-epoch data for epochs 703-1023. Only `src.fetch` touches the
network; every other stage reads files on disk.

Column and data definitions are in docs/. "Decision #N" comments refer to the project's internal decision log.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# --- Window ------------------------------------------------------------------
EPOCH_FIRST = 703   # TVC activation: first epoch where every v3 feature exists (decision #21)
# Last epoch before Trillium's voted_slots changes meaning at 1024 (decision #41). Votor starts at 1064
# (decision #3); 1024-1063 are left out so every field means the same thing in every epoch.
EPOCH_LAST = 1023
EPOCHS = range(EPOCH_FIRST, EPOCH_LAST + 1)

# --- Trillium API ------------------------------------------------------------
TRILLIUM_BASE = "https://api.trillium.so"
ENDPOINTS = {
    "epoch_data": "/epoch_data/{epoch}",
    "validator_rewards": "/validator_rewards/{epoch}",
}
MAX_REQUESTS_PER_SECOND = 5      # Trillium allows 10/s (burst 40); stay at half
HTTP_TIMEOUT = 300               # seconds; validator_rewards files are 7-14 MB
MAX_RETRIES = 6
USER_AGENT = "solana-validator-analytics/v3 (research)"
ATTRIBUTION_KEYS = ("_Trillium_Attribution", "_Trillium_License", "_Trillium_License_URL")
CREDIT_LINE = "Data: Trillium (trillium.so)"   # required on every figure (CC BY 4.0)
CREDIT_MD = "Data: [Trillium](https://trillium.so), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)"

# --- Protocol constants (constant across the whole window) --------------------
SLOTS_PER_EPOCH = 432_000
TVC_MAX_CREDITS_PER_SLOT = 16
MAX_VOTE_CREDITS = SLOTS_PER_EPOCH * TVC_MAX_CREDITS_PER_SLOT   # 6,912,000

# Slot-time target by epoch (basis changes inside the window). (first_epoch, ms)
SLOT_TARGET_MS = [(EPOCH_FIRST, 400), (1020, 350)]   # later: 300 ms at 1024, 250 ms at 1037


def slot_target_ms(epoch: int) -> int:
    ms = SLOT_TARGET_MS[0][1]
    for first, value in SLOT_TARGET_MS:
        if epoch >= first:
            ms = value
    return ms


# --- Concentration -------------------------------------------------------------
STAKE_THRESHOLDS = {"20%": 0.20, "33.3%": 1 / 3, "40%": 0.40}   # decision #13
GROUP_DIMENSIONS = ["country", "metro", "asn", "client_family"]  # independence groupings

# --- Known problems (decision #23) ----------------------------------------------
KNOWN_PROBLEM_EPOCHS = {
    951: "voted_slots undercounted for everyone (participation ~0.96, credits per voted slot > 16)",
    1000: "sw_vote_success broken (not a v3 feature; listed for completeness)",
}
# --- Problem-epoch handling (decision #29) ---------------------------------------
# Each vote metric has an analysis-ready column (plain name), the untouched value
# (`<metric>_raw`) and `<metric>_source`: raw | rescaled | capped | dropped | missing.
# voted_slots undercounted by one factor for everyone: rescale (factor measured from the data).
RESCALE_VOTED_SLOTS_EPOCHS = (869, 949)
# voted_slots unusable (0 for everyone; uneven undercount; most vote data missing):
# participation and credits per voted slot dropped. Efficiency (on-chain epoch_credits) stays.
DROP_VOTED_SLOTS_EPOCHS = (889, *range(950, 963), 987)
# Values just past the ceiling are rounding (840, 891, 919): set to the ceiling. Values past these tolerances are impossible and dropped.
CPVS_TOLERANCE = 16.01
PARTICIPATION_TOLERANCE = 1.002
# epoch_credits far below vote_credits for the same row means epoch_credits was cut short
# (epoch 1010: 84 rows at exactly 0.774 of the maximum while vote_credits was normal).
# Efficiency is dropped for such rows; elsewhere the two never differ by more than 10%.
EPOCH_CREDITS_MIN_RATIO = 0.9
# Fields that are counts and must be whole numbers (checked in preprocessing).
COUNT_FIELDS = ["leader_slots", "blocks_produced", "voted_slots", "vote_credits", "epoch_credits", "asn"]
# Trillium: ~510 unconfirmed activated_stake rows in 552-851, not identified.
STAKE_CORRECTION_PERIOD = (EPOCH_FIRST, 851)

# --- Relay features and scores (phase 2; decisions #37-#45) -------------------------
TIER_MIN_EPOCHS = 30          # a node needs >= 30 epochs in the window (and >= 30 usable ones per feature)
INCIDENT_MULTIPLE = 3.0       # incident: credit loss > 3x the epoch's median loss ...
INCIDENT_MIN_LOSS = 0.002     # ... and > 0.2% of the maximum credits (~6 min of voting at 400 ms)
# Skip rate is epoch-relative: skipped slots / the slots the node would skip at its epochs'
# network rate (observed / expected), pulled toward 1 by this many pseudo expected skips,
# so nodes with few leader slots aren't ranked on luck.
SKIP_PRIOR_EXPECTED = 5.0
SKIP_FLAG_RATIO = 3.0         # guardrail: adjusted skip ratio above this is flagged (provisional)
# Each score is the equal-weight average of its block's features (rank -> normal score,
# oriented so higher = better). Every feature listed is "lower is better".
# typical_loss is computed and reported but not scored (decision #43): it mostly separates
# client builds by a few seconds of voting per epoch.
BLOCKS = {
    "reliability": ["incident_rate", "skip_ratio"],
    "timeliness": ["lateness"],
}
# Exposure is not a score (decision #45): it belongs to the node's groups, not the node.
# Each node gets its usual metro (country if missing) and network: the most common label
# over the window's last EXPOSURE_EPOCHS epochs (geolocation flaps between epochs). A
# group's size is the median of its stake share over those epochs, each node counted in
# its usual group.
EXPOSURE_EPOCHS = 20
# Tiers (decision #43). Reliability and timeliness: by score percentile among eligible
# nodes, top 20% High, bottom 20% Low. Guardrails force Low reliability. Exposure flag
# (decision #45): fixed lines on the larger of the node's two group sizes.
TIER_PCT_CUTOFFS = (0.20, 0.80)
INCIDENT_GUARDRAIL = 0.10     # incident in > 10% of a node's epochs -> Low reliability
# both < 5% -> small; either >= 20% -> large. 20% is Alpenglow's crash budget (it tolerates
# 20% adversarial stake plus another 20% non-responsive): one group's outage uses all of it.
EXPOSURE_LINES = (0.05, 0.20)
EXPOSURE_FLAGS = ("small", "medium", "large")

# --- Stake comparison (decision #50). Picking rules are replayed on the recorded history.
COMPARE_LOOKBACK = 80              # build a rule from the previous 80 epochs (tiers, stake, usual labels)
COMPARE_TEST = 20                  # ...and score it on the next 20 epochs; windows step by COMPARE_TEST
COMPARE_CAP = 0.20                 # proposed cap on any metro's and any network's share of picks
COMPARE_CAP_SENSITIVITY = (0.10, 0.20)
COMPARE_LOW_CUTOFFS = (0.10, 0.20, 0.30)   # "Low reliability" = bottom share of the score (plus guardrails)
COMPARE_SLOW_CUTOFFS = (0.10, 0.20, 0.30)  # "Low timeliness" = bottom share of the timeliness score (#55)
COMPARE_LATE_GUARDS = (1.5, 2.0, 3.0)      # lateness guardrail: exclude lateness above this × typical (#55)
COMPARE_TILT_BASE = 0.5                    # timeliness tilt: weight = stake × (base + timeliness percentile)
ROTOR_SLICES_PER_BLOCK = 64                # white paper Figure 20 assumes 64 slices per block
ROTOR_CRASH_LEVELS = (0.20, 0.30, 0.40)    # random crashed stake, as in the white paper's Figure 20
ROTOR_FAILED_SETS = 400                    # random failed sets per scenario (exact PS-P model)
ROTOR_PARTITIONS = 25                      # random partitions per failed set
STAKE_BANDS_SOL = (0, 50_000, 200_000, 1_000_000, float("inf"))
STAKE_BAND_LABELS = ("< 50k", "50k–200k", "200k–1M", "> 1M")
# Rotor (Alpenglow white paper v1.1, Table 10 and Definition 6): 64 relays per slice, any 32 shreds
# rebuild it, and a slice gets through if at least 32 of its relays are correct. Relays per slice are
# drawn with PS-P partition sampling (section 3.1).
ROTOR_RELAYS = 64
ROTOR_NEEDED = 32
ADVERSARY_SHARE = 0.20             # Alpenglow's "20+20": 20% adversarial stake (+ 20% offline)
PSP_SLICES = 20_000                # Monte Carlo slices per rule in the stress test

# --- Validation thresholds (decision #27). They raise flags or stop; they never change data.
MISSING_STAKE_FLAG = 0.01          # (a) flag epoch if > 1% of population stake lacks a metric
UNMAPPED_CLIENT_STAKE_STOP = 0.005 # (b) stop if > 0.5% of stake runs an unmapped client name
MAX_LINK_KEYS = 5                  # (c) flag a linked node history with > 5 keys
JUMP_FACTOR = 5.0                  # (d) flag median move > 5x the usual neighbor change
COUNT_JUMP = 0.10                  # (d) flag validator count change > 10% in one epoch

# --- Cleaning tables ------------------------------------------------------------------
# Values that mean "unknown" even though they are not null. Converted to null and counted.
EMPTY_STRINGS = {"", "-", "null", "None", "N/A", "n/a", "unknown", "Unknown", "[NULL]"}

# Country names that refer to the same country -> one canonical name.
COUNTRY_ALIASES = {
    "Czech Republic": "Czechia",
}

# Client family, keyed by the client *name* in Trillium's `client_type` ("Name (code)").
# Codes are reused across names (9, 11), so the code is never used for mapping.
# One family column (decision #26); Frankendancer counts as Firedancer.
# Each lineage was checked against public sources and against the version numbers the
# clients report (Agave lineage = majors 1-4; Firedancer lineage = 0.x, and from 2026
# calendar-style majors such as 26.9.x); see docs/trillium-data-reference.md "Client
# families". "unverified" = not confirmed (none at present).
CLIENT_FAMILY = {
    # Agave lineage (Solana Labs -> Agave, and forks of it)
    "Solana_Labs": "Agave",
    "Agave": "Agave",
    "Jito_Labs": "Agave",
    "Jito_Agave": "Agave",
    "Jito_BAM": "Agave",
    "Paladin": "Agave",
    "Rakurai": "Agave",
    "Harmonic": "Agave",
    "Raiku": "Agave",
    # Firedancer lineage (Frankendancer included, decision #26)
    "Firedancer": "Firedancer",
    "Frankendancer": "Firedancer",
    "FireBAM": "Firedancer",
    "FrankenBAM": "Firedancer",
    "FD_Harmonic": "Firedancer",
    "Harmonic_Firedancer": "Firedancer",
    "Harmonic_Frankendancer": "Firedancer",
    # Trillium's earlier name for code 9 (epochs 954-1026), renamed Harmonic_Firedancer at
    # 1027 (Trillium appendix). Versions 0.1.x and 26.8.x are Firedancer-lineage.
    "Harmonic_Major": "Firedancer",
}
UNKNOWN_CLIENT_NAMES = {"Unknown"}


# --- Paths ------------------------------------------------------------------------
def data_dir() -> Path:
    return Path(os.environ.get("SVA_DATA_DIR", ROOT / "data"))


def raw_dir() -> Path:
    """Raw Trillium responses, gzipped, unchanged. Gitignored."""
    return data_dir() / "raw" / "trillium"


def raw_path(endpoint: str, epoch: int) -> Path:
    return raw_dir() / endpoint / f"{epoch}.json.gz"


def manifest_path() -> Path:
    """Pins the exact upstream version analyzed. Tracked in git."""
    return data_dir() / "manifest" / "trillium.json"


def processed_dir() -> Path:
    """Generated tables (panel, checks, history tables). Gitignored; rebuilt by the pipeline."""
    return data_dir() / "processed"


def panel_path() -> Path:
    return processed_dir() / "panel.parquet"


def epochs_path() -> Path:
    return processed_dir() / "epochs.parquet"


def checks_dir() -> Path:
    return processed_dir() / "checks"


def history_dir() -> Path:
    return processed_dir() / "history"


def features_path() -> Path:
    return processed_dir() / "tiers" / "features.parquet"


def tiers_dir() -> Path:
    return processed_dir() / "tiers"


def compare_dir() -> Path:
    return processed_dir() / "compare"


def reports_dir() -> Path:
    """Human-facing results: the written report and its figures. Tracked in git."""
    return Path(os.environ.get("SVA_REPORTS_DIR", ROOT / "reports"))


def figures_dir() -> Path:
    """The history stage writes its figures here, next to the report that uses them."""
    return reports_dir() / "figures"
