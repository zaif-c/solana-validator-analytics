# Panel dictionary

Column definitions for the v3 analysis tables written by `python -m src.panel` under `data/processed/`. Source fields are Trillium's (`/validator_rewards/<epoch>` unless noted).

**Data: [Trillium](https://trillium.so), licensed CC BY 4.0.** The parquet metadata carries Trillium's attribution, license and license URL, the epoch range, and the SHA-256 of the manifest the panel was built from.

General rules:
- **Null means unknown.** Nothing is imputed, and a null is never read as zero.
- **Raw values are never changed.** Problems are recorded in `flag_*` columns. For the three vote metrics, the corrected value the analysis uses sits in its own column beside the raw one (see "Analysis-ready vote metrics" below).
- **One row per (epoch, node).** A node is linked across epochs through shared identities and vote accounts (see `node_id`).
- **Population:** `in_population` marks validators with at least one leader slot and stake > 0 in the epoch. Other rows stay in the file, marked, and are set aside by the analysis.

## `panel.parquet`

### Keys and population

| Column | Type | Source / derivation | Notes |
|---|---|---|---|
| `epoch` | int | `epoch` | 703–1023 |
| `start_time` | datetime (UTC) | `/epoch_data` `min_block_time_calendar` | First block time of the epoch. Used for date axes. |
| `node_id` | str | Derived | The node's earliest-seen vote account (ties broken by pubkey). Identities and vote accounts that ever appear on the same row are linked; a null identity never links anything. Multi-key nodes are listed in `checks/node_links.csv`. |
| `identity` | str | `identity_pubkey` | Null for 23 rows (1-SOL vote accounts), flagged |
| `vote_account` | str | `vote_account_pubkey` | If the node had several vote accounts this epoch, the one with the most stake |
| `n_vote_accounts` | int | Derived | Vote accounts this node had in this epoch |
| `name` | str | `name` | Self-reported validator info |
| `in_population` | bool | Derived | `leader_slots > 0` and `stake_sol > 0` |
| `population_reason` | str | Derived | `in population`, `no leader slots` or `zero stake` |

### Stake (the baseline)

| Column | Type | Source / derivation | Notes |
|---|---|---|---|
| `stake_sol` | int | `activated_stake` | **In SOL** (Trillium's docs say lamports; observed SOL). Summed across the node's vote accounts this epoch. Epochs 703–851 fall in Trillium's stake-correction period (~510 unconfirmed rows, unidentified). |
| `stake_pct_trillium` | float | `stake_percentage` | Percent of network stake, as Trillium computed it (per vote account) |

### Availability: block production

| Column | Type | Source / derivation | Notes |
|---|---|---|---|
| `leader_slots` | Int64 | `leader_slots` | Null (never 0) when the validator had no leader slots |
| `blocks_produced` | Int64 | `blocks_produced` | |
| `skipped_slots` | Int64 | `leader_slots − blocks_produced` | |
| `skip_rate` | float | `1 − blocks_produced / leader_slots` | Fraction (0–1). Computed from counts because Trillium's string is rounded to 2 decimals. |
| `skip_rate_trillium` | float | `skip_rate` (string percent) ÷ 100 | Kept only for the consistency check, which matched in every row |

### Availability and timeliness: voting

| Column | Type | Source / derivation | Notes |
|---|---|---|---|
| `voted_slots` | Int64 | `voted_slots` | Wrong in several epochs (see the flags, and "Problem epochs" in `trillium-data-reference.md`). Raw; the corrected count lives in `participation`. |
| `vote_credits` | Int64 | `vote_credits` | Source not documented by Trillium; differs from `epoch_credits` from epoch 963. Used only through credits per voted slot. |
| `epoch_credits` | Int64 | `epoch_credits` | **On-chain TVC-weighted vote credits** (Trillium appendix). Source of efficiency. |

**Analysis-ready vote metrics.** Each has three columns. Later stages read only the plain name.
- `<metric>`: the value to use, for every row.
- `<metric>_raw`: the value straight from the raw fields.
- `<metric>_source`: what was done to it:
  - `raw`: used as is;
  - `rescaled`: 869 and 949, voted slots divided by the epoch's undercount factor (`epochs.parquet` `voted_slots_rescale_factor`);
  - `capped`: just past the ceiling (≤ 16.01 credits per voted slot, ≤ 1.002 participation), set to the ceiling;
  - `dropped`: impossible, or in an epoch where voted slots are unusable (889, 950–962, 987); value null;
  - `missing`: the raw field is null.

| Metric | Raw value | Ceiling | Dropped epochs |
|---|---|---|---|
| `participation` | `voted_slots ÷ 432,000` | 1 | 889, 950–962, 987, and rows with 0 voted slots but credits |
| `credits_per_voted_slot` | `avg_credit_per_voted_slot` (= `vote_credits ÷ voted_slots`) | 16 (TVC: every vote on time) | 889, 950–962, 987 |
| `vote_credit_efficiency` | `epoch_credits ÷ 6,912,000` | 1 (above it: dropped, never seen) | none; rows where `epoch_credits` < 0.9 × `vote_credits` are dropped (epoch 1010, 84 rows) |

A row whose participation or credits per voted slot is dropped as impossible loses both, since both rest on the same `voted_slots` count.

### Client (independence)

| Column | Type | Source / derivation | Notes |
|---|---|---|---|
| `client_type_raw` | str | `client_type` | `"Name (code)"`, unchanged |
| `client_name` | str | Parsed name | `Unknown (...)` → null |
| `client_code` | str | Parsed code | Not used for mapping: codes are reused across names (9, 11) |
| `client_family` | str | `config.CLIENT_FAMILY[client_name]` | `Agave` or `Firedancer` (Frankendancer and Harmonic_Major count as Firedancer); `unmapped` for any name not in the map (the checks stop the build above 0.5% of stake) |
| `version` | str | `version` | `[NULL]` → null |
| `version_scheme` | str | Derived from `version` | `agave` (majors 1–4), `firedancer` (0.x, or calendar-style majors ≥ 20 such as 26.9.x) or `other`. Used to verify client families. |

### Location and network (independence)

| Column | Type | Source / derivation | Notes |
|---|---|---|---|
| `continent`, `country`, `region`, `metro`, `city` | str | Same names | ip-api Geo-IP of the TPU IP seen that epoch (Trillium appendix); location follows the node's IP over time. `Czech Republic` → `Czechia`. `metro` coverage drops in late epochs. |
| `asn` | Int64 | `asn` | **The network grouping key** |
| `asn_label` | str | Most common `asn_org` for this ASN across the window | Display label only; 57 ASNs carry several org names |
| `asn_org` | str | `asn_org` | As reported |
| `provider` | str | `provider` | Trillium's canonical label, one per ASN. `""` → null; spellings that differ only by case or punctuation collapse to the most common one (`checks/value_map.csv`) |

### Epoch context

| Column | Type | Source / derivation | Notes |
|---|---|---|---|
| `slots_in_epoch` | int | `/epoch_data` end slot − start slot + 1 | 432,000 in every epoch (checked) |
| `slot_target_ms` | int | `config.SLOT_TARGET_MS` | 400 through 1019, 350 for 1020–1023 (the window ends at 1023) |

### Row flags (`bool`; they never change values)

| Column | True when |
|---|---|
| `flag_cpvs_over_16` | Raw credits per voted slot > 16, impossible under TVC. Usually means `voted_slots` is undercounted. |
| `flag_participation_over_1` | `voted_slots` > 432,000 |
| `flag_voted_slots_zero_with_credits` | `voted_slots` = 0 but `vote_credits` > 0 (epoch 950) |
| `flag_voted_slots_bad` | Any of the three above (raw values; the analysis-ready columns already handle them) |
| `flag_credits_over_max` | `epoch_credits` > 6,912,000 (never seen) |
| `flag_epoch_credits_cut_short` | `epoch_credits` < 0.9 × `vote_credits` (epoch 1010 only); efficiency dropped |
| `flag_votes_missing` | `voted_slots`, `vote_credits` or credits per voted slot is null |
| `flag_votes_missing_with_epoch_credits` | Vote fields null but `epoch_credits` present: missing data, not downtime |
| `flag_stake_correction_period` | Epoch in 703–851 |
| `flag_known_problem_epoch` | Epoch in `config.KNOWN_PROBLEM_EPOCHS` |
| `flag_null_identity` | `identity` is null |
| `flag_multi_vote` | The node had more than one vote account this epoch |
| `flag_version_family_mismatch` | `version_scheme` disagrees with `client_family` (about 1.25% of rows after the 26.x fix) |

## `epochs.parquet`

One row per epoch from `/epoch_data`: `epoch`, `start_time`, `end_time`, `epoch_start_slot`, `epoch_end_slot`, `elapsed_minutes`, `total_active_validators` (Trillium's count: validators with leader slots), `total_active_stake` (SOL), `total_blocks_produced`, `slots_in_epoch`, `slot_target_ms`, `voted_slots_rescale_factor` (869 and 949 only).

## Checks outputs (`checks/`)

| File | Contents |
|---|---|
| `cleaning_ledger.csv` | Every conversion, merge, set-aside, flag, whole-number check and rescaled/capped/dropped count, with counts |
| `value_map.csv` | Raw label → cleaned label, with row counts |
| `node_links.csv` | Nodes whose history links more than one identity or vote account |
| `field_types.csv` | JSON type of each used field in each epoch |
| `type_drift.csv` | Fields whose type changes across epochs, and where they're absent |
| `coverage.csv` | Share of population rows with each field, per epoch |
| `epoch_checks.csv` | Per epoch: counts, reconciliation with `/epoch_data`, range violations, rescaled/capped/dropped/missing counts per vote metric, stake share without a usable value, unknown-group stake shares, medians |
| `epoch_flags.csv` | One row per (epoch, flag) with the reason |
| `checks.json` | Summary, thresholds used, hard-stop results |

## Relay features and scores (`tiers/`)

Written by the `features` and `tiers` stages (`python -m src.features`, `python -m src.tiers`, or the pipeline). How the scores are built and why: `good-relay-definition.md`.

### `tiers/features.parquet`

One row per node that was in the population in any epoch of the window (1,980), indexed by `node_id`. Performance features are measured against each epoch's network median or rate before epochs are combined. "Lower is better" for every feature.

| Column | Definition |
|---|---|
| `n_epochs`, `first_epoch`, `last_epoch` | Epochs in the population, and the first and last |
| `n_loss_epochs` | Epochs with a usable `vote_credit_efficiency` |
| `typical_loss` | Median over epochs of (1 − efficiency) ÷ the epoch's median loss. **Context only, not scored.** Null with fewer than 30 usable epochs. |
| `incident_rate`, `n_incidents` | Share and count of usable epochs with loss > 3× the epoch median **and** > 0.2%. Null with fewer than 30 usable epochs. |
| `n_lateness_epochs`, `lateness` | Usable epochs, and the median over them of (1 − credits per voted slot ÷ 16) ÷ the epoch's median. Null with fewer than 30. |
| `leader_slots`, `skipped_slots` | Totals over the window |
| `expected_skips` | Sum over epochs of the node's leader slots × that epoch's network skip rate |
| `skip_rate_pooled` | `skipped_slots ÷ leader_slots` (unadjusted, for reference) |
| `skip_ratio` | `(skipped_slots + 5) ÷ (expected_skips + 5)`: skips relative to the network rate, pulled toward 1 |
| `skip_flag` | `skip_ratio` > 3 (a reliability guardrail) |
| `name`, `stake_sol`, `stake_share`, `client_family`, `client_name` | At epoch 1023 (null for nodes not present then) |
| `metro`, `country`, `asn`, `asn_label` | The node's **usual** value: the most common one over epochs 1004–1023 (the window's last 20), ties going to the latest. Geolocation changes between epochs even when a node hasn't moved, so a single epoch's label is unreliable. |
| `location`, `location_level` | The usual metro, or the usual country when the metro is unknown; which one was used |
| `location_share`, `network_share`, `country_share` | The size of the node's group: the median over 1004–1023 of the stake share of its usual location, network (ASN) and country, each node counted in its usual group. Unknown values never form a group. |
| `location_share_min`, `_max`, `network_share_min`, `_max` | The range of that share over those epochs |
| `location_share_reported_p25`, `_p75`, `network_share_reported_p25`, `_p75` | Quartiles over those epochs of the group's share as reported (each epoch's own labels): how much label noise moves it |
| `in_final_pool` | In the population at epoch 1023 |
| `eligible`, `eligibility` | In the final pool with ≥ 30 epochs; otherwise the reason |

### `tiers/scores.parquet`

The eligible nodes (670): every column of `features.parquet`, plus:

| Column | Definition |
|---|---|
| `z_<feature>` | The feature's normal score among eligible nodes (rank → standard normal quantile; ties share a rank), oriented so higher is better |
| `<score>_score` | `reliability` (incident rate, skip ratio), `timeliness` (lateness): the average of the block's `z_` columns. Null if any is missing. |
| `<score>_pct` | Percentile of the score among eligible nodes (0–1) |
| `<score>_missing` | Features missing for this node, if any |
| `reliability_tier`, `timeliness_tier` | High (top 20% of the score), Low (bottom 20%), Middle |
| `reliability_guardrail` | Why a node was put in Low reliability regardless of percentile: incidents in > 10% of epochs, and/or skips > 3× expected. Empty if none. |
| `exposure` | A flag for the size of the node's largest shared-failure group (not a score): **large** if `location_share` or `network_share` is ≥ 20%, **small** if both are < 5%, else **medium**. Null if either group is unknown. |
| `exposure_share`, `exposure_group` | The larger of the two shares, and the group it belongs to (e.g. "Frankfurt (metro)") |
| `exposure_near_line` | The group's share crosses 5% or 20% within its range (the min–max with usual labels, widened by the as-reported quartiles), so the flag could go either way |

### `tiers/summary.json`

Settings used; eligibility counts; nodes and stake share per tier and per exposure flag; guardrail counts; the groups holding ≥ 5% of stake with their ranges and near-line marks; median score percentile per exposure flag; block checks (feature correlations, share of the block on its first principal direction, equal-weight vs first-component-weighted score); half-window stability; correlations between scores and with stake; survivorship (scores of nodes that left vs the final pool).
