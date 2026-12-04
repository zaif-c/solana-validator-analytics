# Solana Validator Analytics — v3

> **This is v3, the current version.** It lives on the `v3` branch, and `main` points to the same work. Each version of the project has its own branch:
>
> | Branch | Version |
> |---|---|
> | [`v1`](https://github.com/zaif-c/solana-validator-analytics/tree/v1) | The original PSTAT 135 course project: a single Colab notebook run on GCP, plus the final paper. Archived. |
> | [`v2`](https://github.com/zaif-c/solana-validator-analytics/tree/v2) | v1 ported to a local, staged, re-runnable pipeline with corrected data cleaning. Archived. |
> | **`v3`** (this version; also `main`) | A frozen history of validator behavior **before Votor** (epochs 703–1063), analyzed as the pool of candidate Rotor relays. **In progress.** |
> | `v4` (planned) | The **Votor era** (epoch 1064 onward): a pipeline that collects live data at regular intervals and re-runs the analysis each time. |

## Where things are

| If you want… | Look in |
|---|---|
| **The results** | [`reports/v3-descriptive-history.md`](reports/v3-descriptive-history.md), with its charts in [`reports/figures/`](reports/figures/) |
| What a column, metric or data field means | [`docs/`](docs/): [`panel-dictionary.md`](docs/panel-dictionary.md) (every column), [`trillium-data-reference.md`](docs/trillium-data-reference.md) (the source data), [`good-relay-definition.md`](docs/good-relay-definition.md) (what a good relay is) |
| Why something was done a certain way | [`docs/decisions.md`](docs/decisions.md) (numbered decisions, cited as "#29" etc.) and [`docs/v3-design-history.md`](docs/v3-design-history.md) |
| Status, plans and open questions | [`CONTEXT.md`](CONTEXT.md) |
| The code | [`src/`](src/): one module per pipeline stage, run in order: `fetch` → `panel` → `checks` → `history` (`pipeline` runs them; `config` holds every setting) |
| The tests | [`tests/`](tests/) |
| The data | `data/raw/` (download, not in git), [`data/manifest/`](data/manifest/) (pins the exact data version), `data/processed/` (generated tables, not in git) |
| The tables behind each chart | `data/processed/history/tables/` (after running the pipeline) |
| The earlier snapshot prototype | [`prototype/`](prototype/): self-contained, not part of v3's analysis |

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
| Download of Trillium history, epochs 703–1063 | **Done**: 722 files, checksums verified, version pinned in `data/manifest/trillium.json` |
| Pipeline: analysis table, checks, problem-epoch handling, history figures and tables | **Built**, tested, run on the full data |
| **Deliverable 1: descriptive history** | **Done**: [`reports/v3-descriptive-history.md`](reports/v3-descriptive-history.md) |
| Deliverable 2: relay tiers | Not started |
| Prototype in `prototype/` | Analyzes **one current-state snapshot (epoch 1103) from Solana RPC and Stakewiz**: Votor-era data, so **not v3's dataset**. Kept for reference and as a first draft of v4's collector. |

## Documentation

| File | Contents |
|---|---|
| [`reports/v3-descriptive-history.md`](reports/v3-descriptive-history.md) | **The descriptive history report** (findings and all 15 charts, epochs 703–1063) |
| [`CONTEXT.md`](CONTEXT.md) | Full working context: version history, v3/v4 scope, the pipeline, status, open questions |
| [`docs/decisions.md`](docs/decisions.md) | The decision log: every decision with alternatives and tradeoffs |
| [`docs/good-relay-definition.md`](docs/good-relay-definition.md) | What a good relay is, how each dimension is measured from pre-Votor data, eligibility, the proposed percentile → tier scoring, stake as the baseline, limits |
| [`docs/trillium-data-reference.md`](docs/trillium-data-reference.md) | Trillium API facts, field meanings, which epochs carry which fields, known corrections, the Votor boundary, license |
| [`docs/panel-dictionary.md`](docs/panel-dictionary.md) | Every column of the analysis table: source, derivation, units, what null means, flags |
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
- **Problem epochs are flagged** during validation, never silently fixed. The first full run found voted-slot counts that are wrong network-wide in 869, 949–962 and 1024–1037, and vote data missing for over 1% of stake in 20 epochs between 877 and 987. Details: CONTEXT.md §7.
- **Raw history for the window is 3.1 GB of JSON** (373 MB gzipped, 361 epochs). It's kept out of git; the analysis uses a trimmed parquet.

## Credits and license

**Data: [Trillium](https://trillium.so).** Trillium's data is licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), and attribution is required. The terms are in [Trillium's API documentation](https://legacy.trillium.so/pages/trillium-api-documentation.html#license). How this project complies:
- Every figure carries `Data: Trillium (trillium.so)`.
- Every report credits `Data: Trillium` with a link to https://trillium.so.
- Redistributed copies keep Trillium's `_Trillium_Attribution`, `_Trillium_License` and `_Trillium_License_URL` keys.

Validator metrics in `sw_*` fields come from [Stakewiz](https://stakewiz.com).

## Running v3

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.lock            # pinned versions (or requirements.txt)

python -m src.fetch                         # download epochs 703-1063 from Trillium (~7 min, ~373 MB)
python -m src.fetch --verify                # re-hash saved files against the manifest
python -m src.pipeline                      # panel -> checks -> history (offline, < 1 min)
python -m src.pipeline --refresh checks     # force a stage and everything after it
pytest                                      # tests on synthetic data, no network
```

Figures go to `reports/figures/` (tracked, used by the report). Tables go to `data/processed/` (gitignored): `panel.parquet`, `checks/`, and `history/` (tables, `summary.json`).

The prototype runs as `python -m prototype.pipeline` (everything under `prototype/`).
