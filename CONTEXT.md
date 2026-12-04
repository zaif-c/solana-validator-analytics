# v3 working context

Full working notes for the project: why v3 exists, what it covers, what has been decided (with alternatives and tradeoffs), what's built, what's planned, and what's still open. It is written to be complete rather than short, so a shorter version can be filtered out of it later. It's shared between Claude Code and Cursor; update it whenever a decision changes.

**Document map**

| File | What it covers |
|---|---|
| `README.md` | Public-facing summary of the branch: scope, status, how to run, credits |
| `CONTEXT.md` (this file) | Everything: history, scope, decisions, plans, open questions |
| `docs/good-relay-definition.md` | The agreed definition of a good relay, its dimensions, eligibility, the proposed percentile scoring and its nuances, stake as the baseline, limits |
| `docs/trillium-data-reference.md` | Trillium API facts, field meanings, which epochs carry which fields, known corrections, the Votor boundary, license and attribution |
| `docs/panel-dictionary.md` | Every column of the analysis table: source field, derivation, units, null meaning, flags; the checks outputs |
| `docs/v3-design-history.md` | How the design got here: each change of direction with what prompted it and why, what v3 should and shouldn't be, how the user likes to work, and the numbers behind each decision |

Last major revision: **2026-12-03**. The scope was redefined: v3 = frozen history from before Votor, v4 = the Votor era plus live collection.

---

## 1. Version lineage

| Version | Branch | Purpose | Data | Status |
|---|---|---|---|---|
| **v1** | `v1` | PSTAT 135 course project. Clustered vote accounts into behavioral archetypes (PCA + K-means, k=6). Includes the final paper. | BigQuery `bigquery-public-data.crypto_solana_mainnet_us.Accounts`, one Colab notebook on GCP | Archived. Cleaning bugs: wrong dedup key, one efficiency denominator across eras, dead accounts left in. Not re-runnable. |
| **v2** | `v2` | v1 ported to a local, cached, staged pipeline with corrected cleaning. 4,159 active validators, silhouette 0.567. No paper. | The same BigQuery table | Archived. Each validator's "latest" row is mostly from 2021–2023, and vote-account credits stopped meaning the same thing after Votor. |
| **v3** | `v3` (this folder) | **A frozen history of validator behavior before Votor, analyzed as the pool of Rotor relay candidates.** First a descriptive history, then relay tiers. | Trillium API, epochs **703–1063** | **In progress.** Scope redefined 2026-12-03. |
| **v4** | not created | **The Votor era (epoch 1064+):** a separate pipeline that collects live data at regular intervals and re-runs the analysis each time. Moves toward composite scoring, then a predictive model. | Trillium (1064+, including the `votor_*` fields), Solana RPC, Stakewiz, possibly more | Planned. The prototype code in this folder is effectively its first draft (§6). |

Branch mechanics:
- v3 is an **orphan branch**: no shared history or code with v1/v2. It reuses v2's *structure* (cached stages, a checks stage, a config module, tests).
- The repo is `github.com/zaif-c/solana-validator-analytics`. `../v2/` is a separate clone on `v2`, and this folder is a clone on `v3`.
- **Main:** eventually the newest version becomes `main`, with older versions kept on their own branches. That needs a force-push of `main`; v1 is preserved on the `v1` branch, but confirm before doing it. Open question: v3 or v4 as `main`? (§12)

---

## 2. Research goal and framing

**Goal:** use validator data to inform relay-selection strategy for Alpenglow's **Rotor**. The user researches Alpenglow and helps develop it.

**Alpenglow in brief:**
- **Votor** (consensus) went live on mainnet at slot 459,653,000, in epoch 1064, on 2026-10-21. Votes became BLS messages exchanged directly between validators instead of on-chain transactions.
- **Rotor** (block propagation) is **not live**. In Rotor the leader sends each erasure-coded slice of a block to a relay, which forwards it to every node. Relays are sampled with probability proportional to stake.
- Rotor is the *motivation* for this project, not something we build or simulate. A Rotor simulator was considered and **cut** as a separate project.

**The key framing:** stake-proportional sampling means **a group's stake share is its expected share of relay picks.** For example, if one country holds 36% of stake, about 36% of an average slot's relays sit there. So stake concentration by country, network, provider or client measures *correlated-failure exposure* in block propagation.

**Standing question for the analysis and final report:** stake weighting is a *security* property, not only a fairness rule. Any non-stake signal used to pick relays (reliability, speed, location) can be gamed, and it can push relays into a few hubs. How much does it gain for the security and decentralization it gives up?

---

## 3. v3 scope (agreed 2026-12-03)

**"Static" means frozen, not a single moment.** v3 analyzes a fixed history of past epochs that does not refresh daily. An earlier build misread "static" as one snapshot of the current state (§6).

**In scope:**
1. **Data:** per-validator, per-epoch history from Trillium for epochs **703–1063** (2024-11-26 to 2026-10-20, 361 epochs). **All of v3 (descriptive history and tiers) uses this single window and one fixed feature set** (decided 2026-12-03; see §5 and decisions #21–22).
   - Epoch 1064 is excluded because it's mixed: its first 5,000 slots ran TowerBFT, the other 427,000 ran Votor.
   - Start: 703 is when TVC activated, the first epoch where vote timeliness (credits per voted slot) can be measured. Trillium's data starts at 552, but before 703 there are no timeliness data, and no vote credits at all before 654.
   - Fields that start after 703 (Stakewiz 813, xShin and slot duration 904, vote latency 951) are excluded rather than used over shorter windows. Each was judged weak, redundant, or not about relaying (§5).
2. **First deliverable, for the supervisor:** a descriptive history before Votor. How did the validator set, its concentration and its reliability change over epochs 703–1063?
   - *Descriptive history* means population-level numbers per epoch plotted over time (validator count, stake Gini, a country's stake share, median skip rate).
   - *Tiers* means per-node scores.
   - Both use the same panel, window and features.
3. **Second deliverable:** **relay tiers** for nodes, using the definition in `docs/good-relay-definition.md`. Scoring is proposed as per-category percentiles turned into tiers (still under discussion).
4. **Stake as the baseline** for comparing every ranking. Stake is not a ranking input.

**Out of scope for v3:**
- Votor-era data and fields (`votor_*`, DoubleZero bandwidth): v4.
- Live or scheduled collection: v4.
- Composite scores and predictive models: later versions, after tiers.
- Latency modeling (Glassnode probes, validator-to-validator latency matrices): deferred, possibly v4+.
- A Rotor simulator: cut.

**Population:** in each epoch, validators with at least one leader slot (decision #24). Other rows are counted and set aside.

**Unit of analysis:** the **node** (identity pubkey), because a relay is a network node. The **vote account** links a node's history across epochs, since identities can rotate. Stake attaches through the vote account. In the epoch-1103 prototype snapshot every node had exactly one vote account; the code must still handle many-to-one and identity changes.

---

## 4. v4 scope (planned)

- A separate pipeline for **epoch 1064 onward**, which also **collects live data at regular intervals** (about once per epoch, ~30 hours at the 250 ms slot target) and **re-runs the analysis each time**.
- Relay-relevant Votor fields, per Trillium reported by staked validators about the votes they received from peers:
  - `votor_block_seen_ms`
  - `votor_delivery_breadth`
  - `votor_vote_coverage`
  - `votor_finalize_ratio`
  - `votor_notar_latency_ms` and `votor_finalize_latency_ms`
  - `votor_fallback_votes`
  - `votor_reporters`

  First look (epoch 1100): unlike Stakewiz's metrics, which sit near 100% for everyone, these vary a lot. Some nodes have about 99.98 coverage and breadth, while one large validator showed coverage 41 and breadth 60. Their exact definitions still need confirming.
- From composite scoring toward a **predictive model**.
- **A test that bridges v3 and v4:** do v3's pre-Votor tiers predict Votor-era behavior? This checks the assumption v3 rests on.
- Carry-overs from the 2026-12-02/03 discussion of the current (Votor-era) snapshot, which become v4 design inputs:
  - **Rows keyed on nodes:** one row per staked node, with stake summed from its vote accounts.
  - **Delinquency still separates working from stalled nodes after Votor.** `lastVote` keeps advancing: current validators were 1–8 slots behind the snapshot slot, while delinquent ones were ≥3,101 slots behind, median about 2.5M. But it can lag real stalls by hours (testnet example: [agave#15566](https://github.com/anza-xyz/agave/issues/15566)).
  - **Stakewiz vote success, voting success, inclusion success and uptime** are undocumented and sit near 100%. Voting vs inclusion success had a rank correlation of −0.13. Keep them as context, not core metrics.
  - **A BLS key is no signal:** every staked validator has one.
  - **Relay eligibility:** in gossip with a TVU address. 23 staked nodes were missing from gossip.
  - Skip rate over the last *complete* epoch, plus software currency within each client family.

---

## 5. What a good relay means (summary)

Full text: `docs/good-relay-definition.md`.

> A good relay is a node that, when sampled, is reliably online, receives and acts on blocks quickly, does so consistently over time, and does not fail together with the other relays. Stake is the security baseline, not part of the definition.

**v3 feature set (fixed, epochs 703–1063, decided 2026-12-03):**

| Dimension | Feature | How it's used |
|---|---|---|
| Availability | Participation = `voted_slots` ÷ 432,000 | Percentile within each epoch |
| Availability | Skip rate = skipped ÷ `leader_slots` | **Pooled across epochs.** 86–95% of validators sit at 0 in any single epoch, so per-epoch percentiles are mostly ties. |
| Availability | Presence: in the set each epoch, with gaps | Count / share of the window |
| Timeliness | `avg_credit_per_voted_slot` (TVC: 16 = fully on time) | Percentile within each epoch. It already reflects vote latency: Spearman −0.66 with mean vote latency at epoch 1000. |
| Availability + timeliness | Vote-credit efficiency = `vote_credits` ÷ 6,912,000 | Percentile; a robustness check against its two components |
| Consistency | Spread of the per-epoch percentiles above; bad-epoch streaks | Derived |
| Independence | Stake share of the node's `country`, `metro`, `asn`/`provider` and client family | Inverse percentile |
| Baseline (not a ranking input) | Stake | Comparison only |

**Excluded because they start after 703** (one window, fixed features):

| Feature | Starts | Why it was judged not worth a shorter window |
|---|---|---|
| Vote latency | 951 | Largely redundant: TVC credits per voted slot already encode latency (Spearman −0.66). 44–59% of validators tie at the best value. |
| xShin latency / CV / LLV / vote inclusion | 904 | Built from the same vote data (xShin latency vs vote latency 0.73; CV vs latency −0.90). Briefly documented; vote-inclusion units are unclear. |
| Slot duration | 904 | Measures the node as *leader* (block pace), not as relay. Its basis changes several times. |
| Votes cast | 904 | Redundant with voted slots |
| Stakewiz uptime | 813 | Undocumented; 64–69% of validators sit at exactly 100% |
| Stakewiz vote success | 813 | Undocumented, and broken at epoch 1000 (90th percentile 5,379,289 for a percent field) |

**Scoring (proposed, under discussion):** per-dimension percentiles, computed within each epoch and then combined across epochs (median for the score, spread for consistency), and cut into tiers, with absolute floors as guardrails. Nuances: ties at the ceiling, hidden magnitude, direction, a population that shrinks from about 1,980 to about 680, equal- vs stake-weighted percentiles, missing data. Alternatives rejected: z-scores, absolute thresholds alone, clustering.

---

## 6. Current state of the code (2026-12-03)

### The v3 pipeline (built 2026-12-03)

```
python -m src.fetch      network → data/raw/trillium/{epoch_data,validator_rewards}/<e>.json.gz (gitignored)
                         + data/manifest/trillium.json (tracked: ETag, Last-Modified, SHA-256, rows per file)
python -m src.pipeline   offline; each stage re-runs when its inputs or code changed:
   panel   → data/processed/v3/panel.parquet, epochs.parquet, checks/{cleaning_ledger,value_map,node_links,field_types}.csv
   checks  → data/processed/v3/checks/{epoch_checks,epoch_flags,coverage,type_drift}.csv, checks.json
   history → data/processed/v3/history/{figures/*.png, tables/*.csv, summary.json, index.md}
pytest                   24 tests (12 v3 on synthetic Trillium files reproducing the data traps, 12 prototype)
```

| File | Role |
|---|---|
| `src/config.py` | Window, Trillium endpoints and rate limit, protocol constants, slot-target eras, stake thresholds, known problem epochs, the stake-correction period, validation thresholds (#27), cleaning tables (sentinels, country aliases, client-family map by name), paths |
| `src/fetch.py` | Download and freeze (§7 "Download and storage"). `--recheck` asks Trillium whether saved files changed; `--verify` re-hashes saved files. |
| `src/panel.py` | Builds the analysis table: sentinel → null, number parsing, client name/family, label cleaning, node linking, one row per (epoch, node), population, derived columns, row flags. Never imputes. Column definitions: `docs/panel-dictionary.md`. |
| `src/checks.py` | Read-only validation and the per-epoch flag table. Hard stops: unmapped client stake > 0.5%, a numeric field arriving as text, duplicate keys. |
| `src/history.py` | The descriptive history: 15 figures, 12 tables (§7). |
| `src/pipeline.py` | Stage runner with input/code hashing (`--refresh STAGE` forces a re-run; `--fetch` downloads first). |
| `src/metrics.py` | Gini, HHI, effective number, Nakamoto, top-N share, Lorenz, `group_table` (shared with the prototype) |
| `requirements.lock` | Pinned package versions (`pip install -r requirements.lock`) |

**First full run (2026-12-03):** 722 files, 0 failures, all checksums verified; 3.08 GB raw, 373 MB gzipped; 6.6 minutes to download. Panel: 346,285 rows, 332,150 in the population, 1,997 nodes in the population. The pipeline runs in under a minute.

### The prototype (moved to `src/prototype/`, decision #25)

The prototype was **built on a misreading of "static"**. It analyzes one current-state snapshot of epoch 1103 from Solana RPC and Stakewiz. That is Votor-era data, so it is **not v3's data**. It's kept for reference and as a first draft of v4's live collector (`snapshot.py`, `build.py`). It runs as `python -m src.prototype.pipeline` and writes to `data/processed/prototype/`.

```
python -m src.prototype.snapshot   network → data/snapshots/epoch_<E>_<UTC>/ (gzipped raw RPC + Stakewiz JSON, manifest with SHA-256)
python -m src.prototype.pipeline   offline, cached stages: build → checks → analysis → report
```

| File | Role |
|---|---|
| `src/prototype/config.py` | Paths and settings for the snapshot analysis |
| `src/prototype/snapshot.py` | Pulls `getEpochInfo`, `getVoteAccounts`, `getClusterNodes`, `getBlockProduction` and Stakewiz `/validators`, with checksums |
| `src/prototype/build.py` | Joins the sources by vote pubkey and node identity |
| `src/prototype/checks.py`, `analysis.py`, `report.py`, `pipeline.py` | Checks, stake/concentration/reliability/archetype analysis, figures, runner |
| `tests/prototype/` | Synthetic 60-validator snapshot run end to end |

### Prototype findings (epoch 1103, 673 staked vote accounts, 424.5M SOL)

These are a preview of the Votor era (v4), not v3 results:
- **Stake:** 8 validators hold 20% of stake and 18 hold 33.3%. Gini 0.74, effective number 97.
- **Location and network:** Germany holds 36.4% of stake and Frankfurt 28.5%. AS20326 (TeraSwitch) holds 26.8%; its Frankfurt site alone holds 12.8%.
- **Client:** Agave-based builds hold 81% of stake, Firedancer-based 19%, and AgaveBam alone 38%.
- **Reliability:** delinquent validators are 4.3% of validators but 0.1% of stake. Validators with any flagged issue are 10.1% but 1.1% of stake. Stake weighting already avoids weak validators.
- **Clustering:** working validators showed no well-separated groups (silhouette ≤ 0.29 for k ≥ 3).
- **Vote credits:** post-Votor credits per SOL were mostly noise (epoch-to-epoch Spearman about 0.26). Trillium later confirmed why: post-Votor credits hold vote-reward lamports that scale with stake.

---

## 7. The v3 pipeline

```
fetch     Trillium /validator_rewards/<e> and /epoch_data/<e> for e = 703..1063
          one request at a time, ≤5 req/s, key epochs then strides of 8/4/2/1; response checks; atomic writes
          → raw/<endpoint>/<e>.json.gz (unchanged, _Trillium_* keys kept) + manifest
panel     → panel.parquet: one row per (epoch, node); epochs.parquet; cleaning ledger
checks    → per-epoch checks and flags; coverage; type drift; hard stops
history   → descriptive history: set, stake concentration, group exposure, reliability, stake vs reliability
tiers     → per-dimension percentiles → tiers, with stake-baseline comparisons (not built; after the distributions)
report    → written report (later; the user deferred it on 2026-12-03)
```

### Download and storage

- **Size (measured):** 722 files, **3.08 GB raw, 373 MB gzipped** on disk.
- **Where things live:**
  - Raw gzipped files stay **outside git**, in local `data/` (gitignored) or a bucket.
  - **Git holds the code and the manifest.** The manifest pins exactly which version of Trillium's data was analyzed.
  - The analysis table is a **trimmed parquet** (about 40 of 280 columns, likely tens of MB). If reproducibility is needed, share it as a GitHub release file with the license keys and credit.
- **Download time (measured):** 6.6 minutes, one request at a time. The order (key epochs 703, 1063, 951, 1000, then every 8th, 4th, 2nd epoch, then the rest) gets an evenly spread sample first, so format problems show up early.
- **Fetch run, 2026-12-04 01:42–01:48 UTC:** this is the frozen version v3 analyzes. Its ETags and hashes are in the manifest.
- **Re-downloads:** Trillium restates history at the same URLs. Re-running fetch uses conditional requests: `304` means unchanged, `200` means a corrected version, which is logged in the manifest.

### Data validation (decided 2026-12-03)

- **No external cross-check of history.**
  - Why: public RPC doesn't serve old epochs. Checking 361 epochs of block production or credits would need a paid archive RPC and days of work, which isn't worth it for a descriptive history.
  - The original reason to want one still holds: everything comes from a single third-party pipeline that restates history, and its docs list known errors such as about 510 unconfirmed stake rows in 552–851.
- **Instead, internal consistency checks** (about an hour of work):
  - `skip_rate` ≈ 1 − `blocks_produced`/`leader_slots`.
  - The per-validator `activated_stake` sum ≈ the `/epoch_data` total for each epoch.
  - Row counts and duplicate keys per epoch.
  - Values within range (credits per voted slot ≤ 16 after TVC, percentages within 0–100).
  - Flag rows in Trillium's documented correction ranges.
  - **Epochs 703–851 are tagged as Trillium's stake-correction period** (agreed 2026-12-03). Trillium's docs say about 510 rows in 552–851 have unconfirmed `activated_stake`, but don't say which rows, so individual rows can't be flagged. Summed stake is checked against `/epoch_data`'s total to catch any large error, and the report states this as a limit.
- **Flag problem epochs during cleaning and validation** (agreed 2026-12-03). The checks stage writes a per-epoch flag table, and every analysis reports which flagged epochs it used or skipped. Known so far:
  - **Epoch 951:** `voted_slots` is undercounted across the set. Participation is about 0.96 for nearly everyone, and credits per voted slot are above 16, which TVC makes impossible. Because every validator shifts together, within-epoch percentiles cancel it out; absolute values from that epoch must not be used.
  - **Epoch 1000:** `sw_vote_success` is broken (90th percentile 5,379,289 for a field meant to be a percent).
  - Checks that catch these generally: credits per voted slot > 16 after TVC; participation > 1; any percent-valued field outside 0–100; an epoch's median shifting sharply from its neighbors; row-count jumps.
- **What the first full run found (2026-12-03).** Many more problem epochs than the two known ones. How each is handled is decision #29 (below).

  | Problem | Epochs | Evidence |
  |---|---|---|
  | `voted_slots` undercounted by one uniform factor | **869** (×0.7239), **949** (×0.9229) | Every validator's voted slots ÷ (credits ÷ 16) is the same to 4 decimals (p5–p95 0.7238–0.7241 at 869), so a truncated counting window is the likely cause. Credits are normal. |
  | `voted_slots` = 0 for everyone | **950** | Credits are normal (median efficiency 0.9986) |
  | `voted_slots` undercounted, not uniformly | **951–962** | Credits per voted slot > 16 in ~740–756 rows per epoch. Validator ratios spread (p5 0.90–0.95, median 0.99), so a single factor can't undo it. |
  | Credits per voted slot just above 16 | **840** (220 rows), 891 and 919 (1 row each) | Ratio 0.9997–0.9999: a rounding or boundary effect at the ceiling, not an undercount |
  | `voted_slots` slightly above 432,000 | **1024–1037** (117–447 rows per epoch) | Participation up to 1.0012. Coincides with the 300 ms slot-target period (1024–1036) plus 1037. 95–98% of validators sit at ≥ 0.999 in those epochs. |
  | Vote fields missing for > 1% of population stake | **20 epochs, 877–987** (877, 879, 880, 883, 889, 890, 892, 893, 900, 907, 911, 914, 916, 919, 920, 924, 926, 933, 935, 987) | Rows keep `epoch_credits`. Within these epochs `epoch_credits` equals `vote_credits` exactly for 62–96% of rows that have both (p95 gap ≤ 26 credits, 0.0004%). Epoch 889: 36.6% of stake missing. **Epoch 987: 99.99% missing.** |
  | Population count below Trillium's by > 1% | 760, 826, 832, 834, 844, 845 | Staked validators with votes but null leader-slot data (0.02–0.19% of stake) |
  | Jump flags | Mostly the epochs above, plus 831–832, 885, 902, 905, 909, 979, 1003, 1015, 1028–1029 | Marked only; may be real events |
  | Unchanged | 1000 | `sw_vote_success` broken, but v3 doesn't use it |
  | `epoch_credits` cut short for a subset | **1010** (84 rows, 9.2% of stake) | Efficiency exactly 0.774 for all of them while `vote_credits` is normal (~0.997). Found after efficiency moved to `epoch_credits`; nowhere else is `epoch_credits` < 0.9 × `vote_credits`. |

- **The two credit fields diverge from epoch 963.** `epoch_credits` and `vote_credits` are identical in 703–962, then from 963 on differ by up to 2–5% of the maximum (95th percentile) and rank validators differently (Spearman 0.29–0.62 in 963–1000, 0.84 at 1063). Trillium's key-pairs appendix settles which is which: `epoch_credits` is the **on-chain TVC-weighted vote credits** (the value rewards are paid on; `vote_credits_rank` ranks by it); `vote_credits` has no stated source. **Efficiency uses `epoch_credits` (decision #31).** Credits per voted slot stays Trillium's `vote_credits ÷ voted_slots` (matches to 5e-6): from 963, `epoch_credits ÷ voted_slots` exceeds 16.01 in 43% of rows, so the two fields come from different pipelines and can't be mixed in one ratio.
- **Problem-epoch handling (decision #29, built).** Each vote metric has an analysis-ready column (plain name), `<metric>_raw` and `<metric>_source` (`raw`, `rescaled`, `capped`, `dropped`, `missing`); every later stage reads only the plain name. 869 and 949 are rescaled by a factor measured from the data; values within 16.01 / 1.002 of the ceiling are set to it; 889, 950–962 and 987 drop participation and credits per voted slot. Efficiency on `epoch_credits` survives every problem epoch (309 null rows in the whole population, never above the maximum). Two rules found on the full run: a row whose two voted-slots metrics disagree (one impossible) loses both (869: 22 validators, 2.1% of stake, undercounted beyond the epoch factor), and efficiency is dropped where `epoch_credits` < 0.9 × `vote_credits` (1010 only). The history leaves an epoch out of a metric's line when > 1% of stake has no usable value. Interim rule #28 is retired.
- **Result of the re-run (2026-12-03):** factors 0.7238 (869) and 0.9228 (949). Participation and credits per voted slot leave out **34 epochs** (was 50): 869, 889, 950–962, 987, and 18 epochs in 877–935 where vote fields are missing for 2.4–40% of stake (mostly large validators, so not random). **Efficiency leaves out 1 epoch** (1010; was 20). Population rows by source, participation: raw 313,528, dropped 10,243, capped 4,141, missing 2,617, rescaled 1,621.

### Descriptive history: what goes to the supervisor first

Built (`src/history.py`): 15 figures and 12 tables answering the questions below. The supervisor meeting moved to 2026-12-04.

Questions, each shown both stake-weighted and equal-weighted where it applies:
1. **The validator set:** how many validators per epoch, entries and exits, how long they stayed, and the survivors at 1063. Within the window the set shrinks from 1,337 (703) to 658 (1063). Most of that is a steady decline over 775–900 (Apr–Dec 2025, −443). The largest single-epoch drop in the window is 707 (−71). The sharper 2024 exits (552–575) fall before the window.
2. **Stake concentration over time:** Gini, effective number, and Nakamoto coefficients at 20%, 33.3% and 40%.
3. **Correlated-failure exposure over time:** stake share and concentration by country, metro, ASN/provider and client family. For example, when did Germany or Frankfurt become dominant, and how did the client mix move (Jito/Agave vs Frankendancer/Firedancer)?
4. **Reliability over time:** skip rate, participation, credits per voted slot (timeliness) and vote-credit efficiency, all available across the full window.
5. **Stake vs reliability over time:** does stake weighting consistently avoid weak validators?

Every figure carries the footer "Data: Trillium (trillium.so)".

---

## 8. Data sources

| Source | Used for | Access | Notes |
|---|---|---|---|
| **Trillium** (`api.trillium.so`) | **v3 main dataset**; v4 too | Free, no key, 10 req/s | CC BY 4.0 with **required attribution**. Restates history. Details in `docs/trillium-data-reference.md`. |
| Stakewiz (`api.stakewiz.com/validators`) | Prototype snapshot; `sw_*` fields arrive through Trillium | Free | Current state only; metric definitions undocumented. Credit where `sw_*` fields are used. |
| Solana public RPC | Prototype snapshot; v4 live collection | Free, rate-limited | Current state only (`getVoteAccounts` keeps the last 5 epochs of credits). No history before the current/previous epoch. |
| BigQuery `crypto_solana_mainnet_us` | v1/v2 only | Paid per scan (~125 GB table) | Not used from v3 on |
| validators.app | Not used | Needs a token | Alternative if needed |
| Dune / Allium | Not used | Account or paid | Historical alternatives |
| Glassnode latency monitor | Not used (latency deferred) | — | Measures QUIC handshakes from probes to about 760 validators, not between validators |
| Jito StakeNet ValidatorHistory (on-chain) | Not used yet; **noted for later** (#30) | On-chain, free via RPC | Up to 512 epochs per validator, including epoch credits; Trillium's `client_type` comes from it. Could arbitrate the credit-field divergence from 963. |

**Attribution, required by license:**
- `Data: Trillium` linked to https://trillium.so wherever the data appears publicly.
- `Data: Trillium (trillium.so)` on images.
- Keep the `_Trillium_*` keys in redistributed copies.
- Also credit Stakewiz for any `sw_*` fields.

---

## 9. Decision log

Dates are when the decision was made or last changed. Superseded decisions are kept, marked.

| # | Date | Decision | Alternative(s) | Tradeoff / reason |
|---|---|---|---|---|
| 1 | 2026-12-02 | v3 is an orphan branch in its own clone folder (`../v3`) | Branch off v2; git worktree | Clean history with no BigQuery code. Cost: no shared history, and two clones of one remote. |
| 2 | 2026-12-03 | **v3 = frozen history before Votor (Trillium 552–1063); v4 = Votor era + live scraper** | One pipeline covering both eras | The eras have different metrics (TowerBFT vs Votor fields) and shouldn't be mixed. Splitting also fixes the comparability problems (#3–4 in the 2026-12-03 discussion). Window narrowed to 703–1063 by #21. |
| 3 | 2026-12-03 | Exclude epoch 1064 from v3 | Include its first 5,000 TowerBFT slots | Too small and mixed to be worth handling. Epoch 1064 is v4's first epoch. |
| 4 | 2026-12-03 | Trillium as the main v3 source | validators.app (token), Dune/Allium (paid), archive RPC (paid, heavy) | Free and per-epoch, with about 280 fields including location, client and skip rate. Cost: dependence on one third party that restates history, and some fields' sources are undocumented. |
| 5 | 2026-12-03 | Freeze raw responses plus a manifest with ETag/Last-Modified; raw data outside git; trimmed parquet for analysis | Commit raw data; re-pull on every run | Reproducible and pinned to an upstream version, without filling git with about 5 GB. Cost: raw data isn't in the repo, so it must be fetched or shared separately. |
| 6 | 2026-12-03 | Internal consistency checks only, no external cross-check | Archive-RPC cross-check | Days of work and paid infrastructure for little gain in a descriptive study. Upstream errors that are internally consistent won't be caught; this is stated as a limit. |
| 7 | 2026-12-03 | The node (identity) is the unit; the vote account links history | Vote account as the unit (prototype) | A relay is a node. Vote accounts are steadier over time, so they serve as the link. Supersedes the prototype's vote-account rows. |
| 8 | 2026-12-03 | Agreed definition of a good relay: availability, timeliness, consistency, independence; capacity is a stated gap | Ad hoc metric lists; one "relay score" | Ties each metric to something a relay actually does, and makes gaps explicit. |
| 9 | 2026-12-03 | **Tiers** for v3; composite scores, then a predictive model, later | Composite now; model now | Tiers are transparent and need no arbitrary weights. A model needs a target we trust. |
| 10 | 2026-12-03 | **Proposed:** per-dimension percentiles within each epoch → tiers, with absolute floors | Z-scores; absolute thresholds; clustering | Makes eras comparable and resists outliers. Risks are ties at the ceiling and hidden magnitude, mitigated as described in the definition doc. *Under discussion.* |
| 11 | 2026-12-03 | Stake is the **baseline**, not a ranking input. Report how the tiers relate to stake. | Remove stake entirely; use stake as a feature | Shows what a ranking adds beyond stake-weighted sampling. Supersedes the 2026-12-03 note to "remove stake from clustering features". |
| 12 | 2026-12-03 | Descriptive history comes first, for the supervisor meeting (planned for 2026-12-03, moved to 2026-12-04) | Tiers first | Lower risk; doesn't depend on the scoring decision. |
| 13 | 2026-12-02 | Stake thresholds 20% / 33.3% / 40% | A single 33% Nakamoto coefficient | Matches Alpenglow's fault model (20% Byzantine; 20% + 20% crash) and classic BFT |
| 14 | 2026-12-02 | Stake with an unknown group counts as "unassigned" and never toward a group's threshold | Treat "(missing)" as its own group | Conservative: unknowns can't make concentration look worse |
| 15 | 2026-12-02 | ASN + city as a stand-in for "data center" | Reverse DNS / clustering IP ranges | Cheap. Can't tell apart two facilities of one provider in a city. Trillium's "datacenter" is the AS name. |
| 16 | 2026-12-02 | Client family groups forks with their parent codebase | Raw builds only | Matches shared-bug risk. Frankendancer (Agave runtime, Firedancer networking) needs care: for relaying, networking matters. |
| 17 | 2026-12-02 | Equal- and stake-weighted results side by side | One weighting only | The gap between them is itself a finding |
| 18 | 2026-12-02 | Stage caching with a cascading `--refresh` | Recompute everything on every run | Fast iteration. Risk of stale outputs if you forget to refresh. |
| 19 | 2026-12-02 | Generated outputs gitignored | Commit reports and figures | No stale generated files in git. Share reports by publishing them. |
| 20 | 2026-12-02 | Tests run on synthetic data with no network | Tests against real data | Fast and stable. Don't catch API format changes; the checks stage covers those. |
| 21 | 2026-12-03 | **All of v3 uses one window, epochs 703–1063, with one fixed feature set** | (a) 552–1063 for the history and 703–1063 for tiers; (b) a later start (813, 904, 951) to get more features | Consistent, simple to explain, and every feature means the same thing throughout. Cost: drops 552–702, including the sharp 2024 exits, and drops features that start later. Gain: 361 epochs (~23 months) of comparable data. |
| 22 | 2026-12-03 | Feature set: participation, pooled skip rate, presence, credits per voted slot, vote-credit efficiency, consistency (derived), independence (location/network/client stake shares); stake as baseline | Add vote latency / xShin / slot duration / Stakewiz (all start after 703) | The later features are redundant with credits per voted slot, undocumented or broken, or not about relaying (§5) |
| 23 | 2026-12-03 | Flag problem epochs during cleaning; every output reports which flagged epochs it used | Silently drop or fix | Known: 951 (`voted_slots` undercount), 1000 (`sw_vote_success` broken). Within-epoch percentiles cancel shifts that hit everyone equally, but absolute values from flagged epochs aren't used. |
| 24 | 2026-12-03 | **Population: validators with leader slots in the epoch** (Trillium's own validator count) for every v3 output. Other rows (no leader slots, zero stake) are counted in a side table and otherwise set aside. A validator that drops below the cutoff in some epochs is reported as "listed but below the cutoff", not as an exit. | Mixed populations per output; all staked rows | One population throughout, like one window and one feature set. Leader slots and Rotor relay picks are both stake-proportional, so a validator too small for a leader slot would almost never be a relay. The excluded rows hold ≤0.025% of stake and include the null-identity rows at 1000 and most rows with missing vote data. Skip rate needs leader slots anyway. Cost: borderline validators move in and out of the population. |
| 25 | 2026-12-03 | Move the prototype to `src/prototype/` for reference; it may move to v4 later | Leave it in `src/`; remove it from v3 | Avoids module-name clashes with the v3 stages and keeps the code runnable. |
| 26 | 2026-12-03 | **One client-family column**, mapped from the client *name* (Trillium reuses codes). Frankendancer goes in the Firedancer family. Clients whose lineage can't be confirmed are labeled "unverified"; unknown codes "unknown". | Two columns (runtime family and networking family) | Keep it simple. Split further only if the data later shows overlapping families failing together or another family-related insight. Frankendancer: built by the Firedancer team, commonly counted as Firedancer in client-diversity figures, and its networking (the relay-relevant part) is Firedancer's. |
| 27 | 2026-12-03 | Validation thresholds (they raise flags or stop the build; they never change the data): (a) flag an epoch when >1% of stake is missing a metric; (b) stop the build when >0.5% of stake runs a client name not in the family map, until it's added; (c) flag a linked node history with >5 keys (identities + vote accounts); (d) flag an epoch whose metric median moves >5× its usual neighbor-to-neighbor change, or whose validator count changes >10% in one epoch | Other cutoffs; no automatic flags | (a) catches epoch 900 (5.5%) but not routine ~0.01% gaps. (b) keeps new clients from silently dropping out of family charts. (c) samples peak at 4 keys, so more suggests a linking bug. (d) catches events like 951. (d) gets tuned once the full series is seen. |
| 28 | 2026-12-03 | **Interim:** one row flag, `flag_voted_slots_bad`, covers every `voted_slots` problem and removes participation and credits per voted slot for that row; efficiency (credits only) is kept. Whole epochs are left out of a metric's absolute series when the problem is network-wide. | Separate flags per symptom (first version) | The first version excluded efficiency for overcounts that don't affect credits, and missed epoch 950 (voted slots 0) and 869 (undercount), which showed fake participation collapses. **Retired by #29.** |
| 29 | 2026-12-03 | **Problem-epoch handling (agreed parts).** Each affected metric gets one analysis-ready column for every row: equal to Trillium's value where it's accurate, corrected where a correction is supported, null where dropped, with the raw value kept beside it and a column saying which applied. Downstream work reads only the analysis-ready column. Corrections: 869 and 949 voted slots rescaled by the epoch's uniform factor. Kept as-is: 1024–1037 overcount (≤0.12%, treated as at the ceiling, no longer excluded); credits per voted slot up to 16.01 (ceiling rounding, e.g. 840); the 6 count-mismatch epochs (population is leader-slot based). Dropped for participation and credits per voted slot: 950, 951–962, 889 and 987. Preprocessing checks that credit and slot counts are whole numbers. | Exclude whole epochs (interim #28); overwrite raw values | One column for analysis avoids raw-then-fallback logic everywhere. Raw stays for audit. Naming and credit field settled in #31. 987 keeps efficiency (on `epoch_credits`). |
| 30 | 2026-12-03 | Jito StakeNet ValidatorHistory (on-chain, last 512 epochs of per-validator epoch credits, stake, version, client) **noted for later**, not used now | Use it now as an independent credits check | User: "we wont do that rn, but keep note of that for later." It is the natural arbiter for the credit-field divergence from epoch 963 (§7). |
| 31 | 2026-12-03 | **Vote-credit efficiency uses `epoch_credits`** (on-chain TVC-weighted credits) ÷ 6,912,000. Credits per voted slot stays on Trillium's `vote_credits ÷ voted_slots`. Analysis-ready columns named `<metric>`, `<metric>_raw`, `<metric>_source`. | `vote_credits` for efficiency; "estimated" column names | Trillium's appendix defines `epoch_credits` as the on-chain value (user: "leaning towards using epoch credits if thats the on-chain calculation"). It's present when the vote fields are missing (877–987), so no fill-in is needed and 987 keeps efficiency. Mixing it with `voted_slots` breaks the 16-credit ceiling from 963, so the timeliness ratio stays within one source. |
| 32 | 2026-12-03 | `Harmonic_Major` → Firedancer family; Firedancer-lineage versions include calendar-style majors (26.x) | Keep "unverified"; treat every major ≥ 1 as Agave | Trillium's appendix: code 9 was `Harmonic_Major` until 1026 and `Harmonic_Firedancer` from 1027 (code 11 likewise `FD_Harmonic` → `Harmonic_Frankendancer`). Firedancer, FireBAM and Harmonic_Firedancer report 26.8–26.10 versions. Version/family mismatch falls to 1.25% of rows (1.2% of stake), mostly Jito_Labs reporting 0.503.x in 703–796 and Frankendancer reporting 2.x before 868. |
| S1 | 2026-12-02 | ~~v3 = static analysis of one current snapshot (RPC + Stakewiz)~~ | — | **Superseded by #2.** It was a misreading of "static". The code is kept as a v4 prototype. |
| S2 | 2026-12-02 | ~~One row per vote account~~ | — | **Superseded by #7** |
| S3 | 2026-12-02 | ~~`rel_credits` computed but excluded~~ | — | Still true for the prototype. In v3 (pre-Votor) credits are valid: use credits per voted slot for timeliness. |
| S4 | 2026-12-02 | ~~Archetype clustering on percentile-ranked features~~ | — | Kept in the prototype. Not the main method in v3 (tiers are, #9). |
| S5 | 2026-12-02 | ~~Snapshot committed to git (~630 KB)~~ | — | Fine for the prototype. v3's history is too big for git (#5). |

---

## 10. Things to keep in mind

**Basis changes inside the v3 window (703–1063).** Normalize within each epoch, or within the period between changes:
- TVC at 703 is the window's *start*, so vote-credit features have one meaning throughout: a maximum of 6,912,000 credits per epoch and 16 per voted slot.
- Slot target: 400 ms through 1019, 350 ms for 1020–1023, 300 ms for 1024–1036, 250 ms from 1037.
- Vote latency (basis change at 1038) and slot duration (attribution change at 1005; laggard grading at 904, 1005 and 1040) are *not v3 features*. They're listed so nobody reintroduces them without these caveats.
- See the data reference for each field's first epoch.

**Other things to keep in mind:**
- **Survivors:** within the window the validator set shrinks by about 51% (1,337 → 658). Report results for all validators and for the survivors at 1063 separately.
- **Self-reported fields:** client type (from gossip via StakeNet) and validator info.
- **Strings and units:** `skip_rate` is a string holding a percent. `activated_stake` is in SOL, despite the docs' lamports convention.
- **Nulls** mean unknown, never zero.

---

## 11. Not done yet

- **Commits:** the first local commit (`f3495b9`, docs and prototype) exists. The pipeline code, tests and manifest since then are **not committed**. Nothing is pushed, so the v1/v2 README links to the `v3` branch return 404.
- **The written report** for the descriptive history (the user deferred it on 2026-12-03). The history stage writes figures, tables, `summary.json` and an index only.
- **Tiers** (after reviewing the distributions).
- The history figures were generated before the last layout fix; the next pipeline run regenerates them.

---

## 12. Open questions

1. **Percentile scoring:** confirm the per-category percentiles → tiers proposal, the tier cutoffs (for example 20/80) and the absolute floors.
2. **Eligibility:** the minimum number of epochs N a node needs in 703–1063 to be scored. *(The window was decided 2026-12-03: 703–1063 for all of v3.)* Background: Exact first epochs: credits/voted slots 654, timeliness via credits 703 (TVC), Stakewiz 813, xShin/slot duration 904, vote latency 951. Share of 1063's validators already present: 55% at 700, 66% at 775, 89% at 904, 92% at 951. The alternative of separate windows (history from 552, tiers from 703) was considered and rejected in favor of one consistent window.
3. ~~Where Trillium's geolocation comes from~~ **Answered:** ip-api Geo-IP lookups of the TPU IP seen in the epoch (Trillium appendix); `provider` is Trillium's one canonical label per ASN. Refresh cadence still unknown.
4. **Exact first epoch per field.** Bisected (see the data reference); in 703–1063 every v3 field is present in every epoch (`checks/type_drift.csv`).
5. Which branch becomes `main`: v3 or v4?
6. Where to keep the raw data (local only, a bucket, or a release file) and whether to publish the trimmed parquet.
7. Is Stakewiz attribution needed beyond a credit line? Its API doesn't state terms.
8. **Problem epochs:** mostly decided (#29). Still open: whether to report the errors to Trillium so they restate them.
9. ~~Which credit field efficiency uses~~ **Settled (#31):** `epoch_credits`.

---

## 13. Working across Claude Code and Cursor

- **Environment:** `.venv` is Python 3.12. Run `source .venv/bin/activate`, or point Cursor's interpreter at `.venv/bin/python`.
- **Install:** `pip install -r requirements.lock` (pinned) or `requirements.txt` (unpinned).
- **Run and test:** `python -m src.fetch` once (network, ~7 minutes), then `python -m src.pipeline` (offline; stages re-run on their own when inputs or code change), then `pytest`. The prototype runs as `python -m src.prototype.pipeline`.
- **Shared files:** both tools work on the same files on disk. Claude Code sees Cursor's edits when it next reads a file. This file and `docs/` are the shared record, so update them when decisions change.
- **Git:** commit from either tool, but only from this `v3/` folder. `../v2/` is a separate clone on `v2`.
- **Memory:** Claude Code also keeps project memory (scope, decisions) outside the repo. The repo docs are authoritative.
