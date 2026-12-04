# Solana Validator Analytics — v3

> **This is the `v3` branch.** Each version of the project has its own branch:
>
> | Branch | Version |
> |---|---|
> | [`v1`](https://github.com/zaif-c/solana-validator-analytics/tree/v1) | The original PSTAT 135 course project: a single Colab notebook run on GCP, plus the final paper. Archived. |
> | [`v2`](https://github.com/zaif-c/solana-validator-analytics/tree/v2) | v1 ported to a local, staged, re-runnable pipeline with corrected data cleaning. Archived. |
> | **`v3`** (this branch) | A frozen history of validator behavior **before Votor** (epochs 703–1063), analyzed as the pool of candidate Rotor relays. **In progress.** |
> | `v4` (planned) | The **Votor era** (epoch 1064 onward): a pipeline that collects live data at regular intervals and re-runs the analysis each time. |

## What v3 is

v3 studies Solana validators as the pool that Alpenglow's **Rotor** will draw block-propagation relays from. Rotor picks relays with probability proportional to stake, so **a group's share of stake is its expected share of relay picks**. Stake concentrated in one country, network, provider or client is therefore shared failure risk.

v3 uses a **frozen history** from Trillium's public API: one row per validator per epoch, for **epochs 703–1063**. That runs from 2024-11-26 to 2026-10-20, the last epoch before Votor went live at epoch 1064. Epoch 703 is when timely vote credits (TVC) activated: the first epoch where every v3 feature, including vote timeliness, exists and means the same thing. **All of v3 (descriptive history and tiers) uses this single window and one fixed feature set.** "Static" means the dataset is frozen, not refreshed daily. It does not mean a single moment.

**Deliverables, in order:**
1. **A descriptive history before Votor.** How the validator set, its stake concentration (by country, metro, network/provider and client) and its reliability changed over epochs 703–1063.
2. **Relay tiers.** Each node gets a tier on each dimension of a good relay: availability, timeliness, consistency and independence. Tiers are compared against plain stake ranking as the baseline.

**Out of scope for v3:**
- Votor-era data and live collection (v4).
- Composite scores and predictive models (later versions).
- Latency modeling (deferred).
- Simulating Rotor (cut).

**Standing question:** stake weighting is a security property, not only a fairness rule. Any non-stake signal used to pick relays can be gamed, and it can concentrate relays in a few hubs. How much does it gain for the security and decentralization it gives up?

## Status (2026-12-03)

| Part | State |
|---|---|
| Scope, a good-relay definition, data-source review | Done; see the docs below |
| v3 pipeline (fetch Trillium history → panel → checks → descriptive history → tiers → report) | **Not built yet** |
| Prototype in `src/` | Works, but it analyzes **one current-state snapshot (epoch 1103) from Solana RPC and Stakewiz**. That's Votor-era data, so it's **not v3's dataset**. It was built on an earlier misreading of "static". Its metrics and concentration code carry over to v3; its snapshot code is a first draft of v4's collector. |

## Documentation

| File | Contents |
|---|---|
| [`CONTEXT.md`](CONTEXT.md) | Full working context: version history, v3/v4 scope, the planned pipeline, decision log with tradeoffs, open questions |
| [`docs/good-relay-definition.md`](docs/good-relay-definition.md) | What a good relay is, how each dimension is measured from pre-Votor data, eligibility, the proposed percentile → tier scoring, stake as the baseline, limits |
| [`docs/trillium-data-reference.md`](docs/trillium-data-reference.md) | Trillium API facts, field meanings, which epochs carry which fields, known corrections, the Votor boundary, license |
| [`docs/v3-design-history.md`](docs/v3-design-history.md) | How the design evolved and why, what v3 should and shouldn't be, and the evidence behind each decision |

## Data

| Source | Role |
|---|---|
| **[Trillium](https://trillium.so)** (`api.trillium.so`) | **Main v3 dataset.** Per-validator, per-epoch data (available from epoch 552; v3 uses 703–1063): stake, skip rate, vote credits, client, location, ASN/provider and more. Free, no key, 10 requests/s. |
| [Stakewiz](https://stakewiz.com) | The prototype snapshot; `sw_*` fields (uptime, vote success) also arrive through Trillium. |
| Solana public RPC | The prototype snapshot; v4 live collection. |

Facts about the data that shape the analysis:
- **Trillium restates history** at the same URLs when it fixes a calculation. v3 records each file's ETag and Last-Modified date, so results are tied to a specific upstream version.
- **The window starts at TVC (epoch 703),** so vote-credit features mean the same thing throughout. The slot target still drops from 400 ms to 250 ms over epochs 1020–1037. Metrics are compared within each epoch (as percentiles) before being compared across epochs.
- **The validator set shrinks** from 1,337 (epoch 703) to 658 (epoch 1063), mostly through a steady decline over Apr–Dec 2025. The larger 2024 exits fall before the window.
- **Problem epochs are flagged** during validation. For example, epoch 951 undercounts voted slots for everyone.
- **Raw history for the window is about 3 GB of JSON** (361 epochs). It's kept out of git; the analysis uses a trimmed parquet.

## Credits and license

**Data: [Trillium](https://trillium.so).** Trillium's data is licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), and attribution is required. The terms are in [Trillium's API documentation](https://legacy.trillium.so/pages/trillium-api-documentation.html#license). How this project complies:
- Every figure carries `Data: Trillium (trillium.so)`.
- Every report credits `Data: Trillium` with a link to https://trillium.so.
- Redistributed copies keep Trillium's `_Trillium_Attribution`, `_Trillium_License` and `_Trillium_License_URL` keys.

Validator metrics in `sw_*` fields come from [Stakewiz](https://stakewiz.com).

## Running the prototype

The prototype uses Votor-era snapshot data and is not the v3 analysis.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python -m src.pipeline                       # analyze the latest frozen snapshot (epoch 1103)
python -m src.pipeline --refresh analysis    # after changing analysis code or config
python -m src.snapshot                       # pull a new current-state snapshot (network)
pytest                                       # unit tests + synthetic end-to-end run
```

Outputs go to `data/processed/`, which is gitignored: `report.md`, `figures/`, `tables/`, `results.json`, `checks.json`.
