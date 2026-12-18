# Solana Validator Analytics

How Solana's validator set looked **before Votor**, read as the pool that Alpenglow's **Rotor** draws block-propagation relays from.

Rotor picks relays with probability proportional to stake, so **a group's share of stake is its expected share of relay picks**. Stake concentrated in one country, network or client is therefore shared failure risk. This project measures that concentration, and validator reliability, across 321 epochs before Votor: **epoch 703 (26 Nov 2024) to epoch 1023 (26 Aug 2026)**.

**Read the results:** [**Solana validators before Votor: a descriptive history**](reports/v3-descriptive-history.md)

![Stake by metro, epochs 703–1023](reports/figures/07_stake_by_metro.png)

## Key findings

- **The validator set halved,** from 1,337 to 681 validators with leader slots. New validators almost stopped arriving.
- **Concentration among the largest validators didn't move:** 18 validators hold a third of stake at both ends of the window.
- **Stake gathered in fewer places:**
  - Germany holds 29.0% of stake and Frankfurt 27.5%;
  - Germany and the Netherlands together hold 50%;
  - one network, TeraSwitch, holds 25.7%, and held more than a third in parts of 2026.
- **Client diversity rose and fell back:** Firedancer-family clients peaked at 29% of stake in November 2025 and were at 13.6% by the end of the window.
- **Reliability is bunched near the maximum,** and stake is barely related to it.
- **What this means for relays:** independence from shared failures is the strongest case for picking relays on more than stake.

## Project versions

Each version has its own branch:

| Branch | Version |
|---|---|
| [`v1`](https://github.com/zaif-c/solana-validator-analytics/tree/v1) | The original PSTAT 135 course project: validator archetypes clustered from BigQuery vote-account data, in one Colab notebook, plus the final paper. Archived. |
| [`v2`](https://github.com/zaif-c/solana-validator-analytics/tree/v2) | v1 ported to a local, staged, re-runnable pipeline with corrected data cleaning. Archived. |
| **[`v3`](https://github.com/zaif-c/solana-validator-analytics/tree/v3)** (also `main`) | **This version:** the history of validators before Votor, as described here. |
| `v4` (planned) | The Votor era (epoch 1064 onward), with data collected live at regular intervals. |

## Scope

- **Data:** one row per validator per epoch from [Trillium](https://trillium.so)'s public API, frozen for epochs 703–1023.
  - 703 is when timely vote credits (TVC) began, so every measure means the same thing across the window.
  - 1023 is the last epoch before Trillium's voted-slots count changes meaning (at 1024 it starts counting every slot in the epoch, not the slots a validator voted on). Votor itself starts at 1064; v4 covers that era.
- **Population:** validators with at least one leader slot in the epoch. These hold all but about 0.025% of stake.
- **Unit:** the validator node, followed across epochs even when it changes keys.
- **Deliverables:**
  1. **Descriptive history:** how the validator set, its stake concentration (by country, metro, network and client) and its reliability changed. **Done:** [the report](reports/v3-descriptive-history.md).
  2. **Relay tiers:** two scores for each validator (reliability and timeliness), each cut into High / Middle / Low tiers, plus a flag for how large a shared-failure group (metro or network) it sits in. Always compared against plain stake-proportional picking. **Built:** scores, tiers and the comparison with stake ([definitions and results](docs/good-relay-definition.md)); the report is next. **Proposed rule:** pick by stake, but exclude Low-reliability validators and validators whose votes are typically more than twice as late as usual, and cap every metro and network at 20% of picks. Replayed on epochs it was not built from, it puts fewer picks on failing and late validators in 11 of 12 test windows, and with Frankfurt down and another 10% of stake failing it loses 0.015% of blocks instead of 15%, for 22% of picks moved away from stake. Its price: an adversary that stays in the rule's favor gets more picks than its stake (20% → 28%). A 10% cap is not safer: that adversary would get half the picks.
  3. **Validator types:** clustering validators on the same features, to describe kinds of validators rather than rank them. **Planned.**
- **The underlying question:** stake weighting is a security property, not only a fairness rule. Any non-stake signal used to pick relays can be gamed, or can pull relays into a few hubs. How much does picking on more than stake gain, for the security and decentralization it gives up?

## What's in this repository

| Path | Contents |
|---|---|
| [`reports/`](reports/) | The descriptive-history report and its 15 figures; figures for the relay scores (`figures/tiers/`) and the stake comparison (`figures/compare/`) |
| [`docs/panel-dictionary.md`](docs/panel-dictionary.md) | Every column of the analysis table: source, derivation, units, what a blank means |
| [`docs/trillium-data-reference.md`](docs/trillium-data-reference.md) | The source data: fields, which epochs have which fields, known data problems, license |
| [`docs/good-relay-definition.md`](docs/good-relay-definition.md) | What makes a good relay, the scores, tiers and exposure flag, and first results |
| [`src/`](src/) | The pipeline, one module per stage: `fetch` → `panel` → `checks` → `history` → `features` → `tiers` (relay scores) → `tier_figures` → `compare` (picking rules vs stake). `pipeline` runs them in order; `config` holds every setting. |
| [`tests/`](tests/) | Tests on synthetic data that reproduce the source's known problems |
| [`data/manifest/`](data/manifest/) | Pins the exact version of the data analyzed (checksums and upstream ETags) |

## About the data

- **Trillium restates history** at the same URLs when it fixes a calculation. The manifest records each file's checksum, ETag and Last-Modified date, so results are tied to one version of the data.
- **Problems are flagged, not hidden.** Some epochs have miscounted or missing vote data (for example 869, 950–962 and 1010).
  - Where a correction is supported, the corrected value is kept next to the original, with a note of what was done.
  - Otherwise the value is dropped from that metric.
  - Details: [`docs/trillium-data-reference.md`](docs/trillium-data-reference.md) and the report's method section.
- **The slot time drops** from 400 ms to 350 ms at epoch 1020, so metrics are compared within each epoch first.
- **The raw history is 2.8 GB of JSON** (330 MB gzipped). It's downloaded by the pipeline, not stored in git.

## Running it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.lock            # pinned versions (or requirements.txt)

python -m src.fetch                         # download epochs 703-1023 from Trillium (~6 min, ~330 MB)
python -m src.fetch --verify                # re-hash saved files against the manifest
python -m src.pipeline                      # panel -> checks -> history -> features -> tiers (offline, ~1 min)
pytest                                      # tests on synthetic data, no network
```

The figures are written to `reports/figures/`. The tables are written to `data/processed/`: the analysis table, the data checks, every number behind each figure in `history/tables/`, and the relay features, scores and tiers in `tiers/`.

## Credits and license

**Data: [Trillium](https://trillium.so),** licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) ([terms](https://legacy.trillium.so/pages/trillium-api-documentation.html#license)). Every figure and report carries this credit, and redistributed data keeps Trillium's attribution fields.
