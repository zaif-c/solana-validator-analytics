# v3 design history, preferences and evidence

This is the record of **how v3 got to its current design**: what changed, what prompted each change and why. It also records how the user wants v3 to look and not look, how the user likes to work, and the numbers behind the decisions.

- **CONTEXT.md** is the *current state*, and wins if the two disagree.
- **This file** is the *reasoning trail*, so nobody has to rebuild a decision from scratch.

Written 2026-12-03, before the conversation that produced it was compacted. Dates are when things were discussed.

---

## 1. Background in one paragraph

The project began as a UCSB PSTAT 135 course project: v1, a Colab notebook clustering Solana vote accounts from BigQuery into archetypes, plus a paper. It continued as a FinTech Labs research thread. v2 ported v1 to a local, staged pipeline with corrected cleaning. Both are archived on their own branches. The user researches **Alpenglow** and helps develop it, and wants validator data to inform **relay selection for Rotor**, Alpenglow's block-propagation layer. Rotor isn't live. Votor (consensus) went live at epoch 1064 (slot 459,653,000, 2026-10-21). v3 was started "from scratch with a new data source" because the BigQuery data was stale, and vote-account credits stopped meaning the same thing after Votor.

---

## 2. Timeline of pivots

### 2.1 The idea: report cards plus network performance (pre 2026-12-02)

- **Trigger:** the user pasted a separate Gemini chat about Alpenglow, why BigQuery no longer works, and candidate sources (Glassnode latency, validators.app/Stakewiz, Yellowstone gRPC, DoubleZero, Allium/Dune). That chat suggested combining validator "report cards" with network performance data.
- **Claude's view:** combining is right. But **don't merge everything into one "relay score"**: the weights would be arbitrary, and you couldn't tell which input matters. Claude also argued:
  1. Stake-weighted sampling is there **for security**. Adding latency or reliability to selection can be gamed and concentrates relays in hubs.
  2. Report-card metrics (skip rate, delinquency) measure *old* jobs.
  3. Glassnode measures its probes to validators, not validators to each other, so latency would need a model.
- Claude also proposed a Rotor simulator, a collector that snapshots every epoch, and a latency model.

### 2.2 The scope cut (2026-12-02)

User's responses:
1. **Rotor simulator:** "a whole separate thing we'd have to build". It expands the scope, so it's **cut**.
2. **Security vs speed:** "keep note of that as a question to keep posed even during the final report". It became the **standing question**.
3. **"Why are we even talking about Rotor if it isn't live yet."** Resolution: Rotor is the *motivation*. v3 describes validators as candidate relays and doesn't build or simulate Rotor.
4. **Latency:** "might be a reason to cut out the latency aspect for now". It's **deferred** as a later feature.

The user also asked a side question ("is any aspect of this time series?"). Claude listed panel data, latency series, epoch 1064 as a break point, Markov reliability states, forecasting and backtesting. **The user later said to ignore the time-series discussion: it was an unrelated side question, not a design input.**

### 2.3 Pivot 1: "static data first", which Claude misread (2026-12-02)

- **Trigger:** "my supervisor first wants to see an analysis of static existing data first. We can do the live scraping and updating stuff later."
- **What Claude did:** interpreted "static" as **one snapshot of the current validator set**, and built a full prototype pipeline on it.
  - Solana RPC `getVoteAccounts` / `getClusterNodes` / `getBlockProduction` / `getEpochInfo`, plus Stakewiz `/validators`.
  - Snapshot from epoch 1103 (2026-12-03 02:39Z), frozen with SHA-256 checksums.
  - Stages: build → checks → analysis (stake, concentration, reliability, archetypes) → report. 12 tests.
- **What was learned there** (still useful, mostly as a preview for v4):
  - Concentration is the striking finding:
    - Germany holds 36.4% of stake and Frankfurt 28.5%.
    - AS20326 (TeraSwitch) holds 26.8%, and its Frankfurt site alone 12.8%.
    - Agave-based clients hold 81%, and AgaveBam alone 38%.
    - 8 validators reach 20% of stake and 18 reach 33.3%.
  - Post-Votor vote credits per SOL are mostly noise: epoch-to-epoch Spearman about 0.26. Claude dropped them.
  - Functioning validators are behaviorally uniform. Clustering found no real structure (silhouette ≤ 0.29 for k ≥ 3). With z-scores, k=2 split off two commission-54 outliers (silhouette 0.88, meaningless), so the clustering switched to percentile-rank scaling.
  - Stake weighting already avoids weak validators: delinquent validators are 4.3% by count but 0.1% by stake.
- **Status:** superseded as v3's data (see 2.6). The code stays in `src/` as a prototype. Its metrics and concentration code carry over to v3; its snapshot code is a first draft of v4's collector.

### 2.4 Stake as a feature (2026-12-03)

- **User:** stake is already Rotor's proxy for relay quality, so "we may eventually want to remove stake as a feature so it doesn't dominate clusters or interact, maybe even eventually normalizing for it".
- **Evidence:** `log_stake` had the largest PC1 loading (0.52). Stakewiz vote success and uptime correlated with stake (+0.26 / +0.34).
- **Later refined (2.7, point 5):** "Let's not get rid of stake completely. We should still keep it as a baseline to compare our results to." **Final position: stake is never a ranking input, always the baseline.**

### 2.5 Pivot 2: "why is each row a vote account if Votor moved off of that?" (2026-12-03)

- **Claude's explanation:** Votor moved *votes* off-chain, not vote accounts. Vote accounts still hold the delegated stake and commission. But a Rotor relay is a **node**, so rows keyed on vote accounts are the wrong unit for relay research. In the epoch-1103 snapshot every node had exactly one vote account, so the numbers came out the same, but the design was wrong.
- **Decision (user agreed to proposal #1):** the **node (identity) is the unit**, with stake summed from its vote accounts.
- **Discussion of #2 (do vote-based metrics still mean anything?) and #3 (signals that don't depend on voting),** in the Votor-era snapshot:
  - **Delinquency still separates working from stalled nodes.** `lastVote` keeps advancing: current validators were 1–8 slots behind the snapshot slot, delinquent ones ≥3,101 behind (median about 2.47M). It can lag real stalls by hours ([agave#15566](https://github.com/anza-xyz/agave/issues/15566)).
  - **Stakewiz vote success, voting success, inclusion success and uptime:** undocumented. Medians were 99.94–99.96%, and voting vs inclusion success had a Spearman of −0.13. Treat as context, not core metrics.
  - **Static snapshots can screen out broken relays but can't rank good ones.**
  - **A BLS key is no signal:** all 667 Stakewiz validators had one.
  - **Gossip TVU address as relay eligibility:** 23 staked nodes weren't in gossip.
  - Skip rate over the last *full* epoch; software currency within each client family.
  - **These became v4 design inputs** once v3 moved to pre-Votor history.

### 2.6 Pivot 3: "static" means a frozen history (2026-12-03)

- **User:** "when i said a static dataset, i didnt mean a single snapshot of right now. I meant a snapshot of the historical data from some point in the past until now. By static, i just meant that it wont update tomorrow… we should have a history of each node's behavior, and should be able to use that to determine how to rank good relays."
- **Claude's search for historical data:**
  - RPC and Stakewiz are current-state only.
  - Stakewiz has no per-epoch validator history endpoint (we tried a few).
  - **Trillium** (`api.trillium.so`) has per-validator, per-epoch data from **epoch 552**, with about 280 fields, free with no key, under **CC BY 4.0**. Chosen as the source.
- **What Claude flagged as missing from the plan at that point:**
  1. A **regime break at 1064**: TowerBFT metrics before, `votor_*` after.
  2. **No ground truth** for relay performance, so a ranking needs some form of validation.
  3. Identity keys rotate, so **link a node's history through its vote account**.
  4. **Survivorship:** the set shrinks a lot.
  5. Field definitions needed to be confirmed.
  6. **Ranking ≠ selection**, which ties back to the security question.

### 2.7 The seven decisions (2026-12-03)

Claude listed seven open decisions. The user's answers:

| # | Question | User's decision |
|---|---|---|
| 0 | Field definitions | User supplied Trillium's docs URL (`…/trillium-api-documentation.md`). Automated fetches got 403. They were read through the app's built-in browser and later Claude in Chrome. |
| 1 | Scope across the two eras | **v3 = the frozen history up to Votor; this is the past-data analysis the supervisor asked for. v4 = a separate pipeline for Votor-era data (1064+) that also scrapes live data at regular intervals and re-runs the analysis.** "Make sure this is reflected in our docs." |
| 2 | Form of the ranking | **Tiers for v3.** "We can move towards composite scoring and eventually a predictive model in later versions." |
| 3–4 | Validation; history weighting | "Splitting the scope into pre-Votor and Votor handles this. v3 will be focused on v3." |
| 5 | Stake | **Keep stake as the baseline**; don't remove it. |
| 6 | Cross-checking and storage | User asked why cross-check and whether it's worth it. Outcome: **no external cross-check** (it would need a paid archive RPC and days of work); internal consistency checks instead. "Be smart with how we store em since its a lot of data." "Make sure we credit them however legally required." |
| 7 | What the supervisor sees first | **The descriptive history before Votor first.** The user had a meeting with the supervisor at the end of 2026-12-03 (later moved to 2026-12-04). The Votor dataset and scraper come after. |

The user also asked to "lock in our understanding before making any changes" and to "formally define what a good relay means" (2.8).

### 2.8 Defining a good relay, and percentiles (2026-12-03)

- **Definition (agreed):** "A node that, when sampled, is reliably online, receives and acts on blocks quickly, does so consistently over time, and does not fail together with the other relays." Stake is the security baseline, not part of the definition.
  - Dimensions: availability, timeliness, consistency, independence.
  - Capacity (bandwidth) is a stated gap.
- **User asked:** "would it be a good idea to give each node a percentile score for each category?"
  - Claude: yes. Score within each epoch to cancel basis changes, then combine across epochs.
  - Five nuances to handle:
    1. Ties at the ceiling: use mid-rank percentiles, and report the share of nodes tied.
    2. Percentiles hide magnitude: show raw values, and put absolute floors on tiers.
    3. Combining across epochs: median of per-epoch percentiles for the score, their spread for consistency.
    4. The population shrinks: also report results for survivors only.
    5. Independence is a group property.
  - **User agreed with all five**, and "was gonna bring up the first 3 myself".
  - **Tier cutoffs will be decided after seeing how the data is distributed.**

### 2.9 Shrinkage and the late-starting fields (2026-12-03)

- **User asked:** is there a single epoch where most of the shrinkage happened? And since many important metrics only appear after epoch ~775, is there enough data to cut the dataset there?
- **Answers:**
  - **No single epoch.** The shrinkage came in phases (§4.3).
  - "775" was wrong: fields start on a ladder (654, 703, 813, 904, 951; see §4.2).
- Claude proposed different windows for the history and the tiers.

### 2.10 Pivot 4: one window, one fixed feature set (2026-12-03)

- **User:** "For v3, i want to make sure were using the same features throughout, so no separate windows. So if we choose an earlier start, we're cutting out any features that are added later. So lets figure out what features we should prioritize and why."
- **Claude evaluated each later feature** (§4.4): vote latency, xShin, slot duration, votes cast and the Stakewiz metrics are each redundant, undocumented, broken, or not about relaying. **Recommended 703**, the TVC activation, when credits per voted slot start measuring timeliness.
- **The user asked for the distinction between "descriptive history" and the tiers.**
  - The *descriptive history* is population numbers per epoch over time.
  - The *tiers* are scores for each node.
  - They share a dataset.
- **Decision:** "**All of v3 from 703.**" Epochs **703–1063**, one fixed feature set, for both the history and the tiers. This drops the sharp 2024 exits (epochs 552–575) from v3.
- **Also decided:** "we should **flag problematic epochs** during data cleaning/validation."

### 2.11 Documentation (2026-12-03)

- **User:** "Update the docs to reflect the changes and all the nuance. None such thing as too much documentation. We can filter to a more readable doc later."
- Produced:
  - `README.md` and `CONTEXT.md`, both rewritten;
  - `docs/trillium-data-reference.md`;
  - `docs/good-relay-definition.md`;
  - this file.

---

### 2.12 Plan review and the build (2026-12-03, evening)

- **User asked** for the build plan before building, then: "look thru ur plan and come up with areas that could go wrong… when we built v1 together, there were several crucial missed steps in data validation and cleaning… duplicate records, blank values that were misread as something else."
- **Claude probed real Trillium samples** and found traps the plan would have missed (now in the data reference, "Data traps"):
  - null identities;
  - large validators with missing vote data (epoch 900, 5.5% of stake);
  - sentinel strings;
  - reused client codes;
  - ASN label variants;
  - rows outside Trillium's own validator count.
- **Decisions that followed:**
  - #24: population = validators with leader slots.
  - #25: prototype moved to `src/prototype/` (later to `prototype/`, #33).
  - #26: one client-family column. The user said: "Keep it simple for now… If we later see overlapping families failing together… we can further distinguish."
  - #27: four validation thresholds that flag or stop but never change data.
- **The user asked for a local commit before building**, with raw data gitignored (`f3495b9`).
- **Build:**
  - Download took 6.6 minutes, not the estimated 20–40.
  - Client lineages were verified from public sources and from the data's version numbers. Harmonic_Major was left unverified at first; the appendix later resolved it (below).
  - The first full run found many more problem epochs than the two known ones (CONTEXT.md §7). Claude's first exclusion rule missed two fake participation collapses (869, 950). It was replaced by one `flag_voted_slots_bad` rule (#28), which also stopped wrongly excluding efficiency. That interim rule was then replaced by analysis-ready columns (#29): rescale 869/949, cap values at the ceiling, drop 889/950–962/987 for the voted-slots metrics. Trillium's key-pairs appendix (shared by the user) defined `epoch_credits` as the on-chain value, so efficiency moved to it (#31). It also showed code 9 was renamed at 1027, which resolved Harmonic_Major (#32) and exposed a version-rule bug: 26.x calendar versions are Firedancer, not Agave.
- **User:** "dont need to do a full run yet… lets talk about how that went." Then: "finish up the build" and asked whether the affected epochs can be corrected, need dropping, or something in between (open question 8).

## 3. What v3 should and shouldn't be

**v3 IS:**
- A **frozen** (not daily-refreshed) analysis of **past, pre-Votor** data, **epochs 703–1063**, from **Trillium**.
- **One window and one fixed feature set** for everything in v3.
- **Descriptive history first:** how the validator set, its concentration and its reliability changed, for the supervisor. Then **relay tiers**.
- **Node-level**: identity, with history linked through the vote account.
- **Percentile-based per dimension, then tiers.** Cutoffs are set after looking at the distributions, with raw values shown next to percentiles.
- **Stake shown as the baseline** in every result.
- **Validated by internal checks, with problem epochs flagged,** not silently fixed.
- **Credited to Trillium** as its license requires (and to Stakewiz where `sw_*` fields appear).
- **Documented exhaustively.** A readable version can be filtered out later.

**v3 is NOT:**
- A Rotor simulator (cut), or a latency model (deferred).
- Live or scheduled collection, or Votor-era data (that's **v4**).
- A composite score or predictive model (later versions).
- Something that uses different windows or feature sets for different outputs.
- Something that uses stake as a ranking feature, or removes stake entirely.
- A single current-state snapshot (that was the misreading in 2.3).
- Built around the time-series side question.
- A single merged "relay score" with arbitrary weights.
- Based on undocumented or broken third-party metrics (Stakewiz vote success and uptime) as core inputs.

---

## 4. Evidence log

### 4.1 Trillium facts (from its docs, read 2026-12-03)

- **Coverage:** epoch 552 to the last completed epoch. No key needed. 10 requests/s, burst 40.
- **Corrections:** published epochs get corrected in place at the same URL. `ETag` and `Last-Modified` support conditional requests.
- **License:** CC BY 4.0. Credit "Data: Trillium" linked to trillium.so; on images, "Data: Trillium (trillium.so)". Keep the `_Trillium_*` keys in redistributed copies.
- **Known errors:** `activated_stake` in 552–851 (about 510 rows unconfirmed and left as they are); epoch 1000 stake (fixed).
- **Votor boundary:** epoch 1064's first 5,000 slots were TowerBFT. TowerBFT vote fields stop at 1064, and the `votor_*` fields start there.
- **Observed quirks:**
  - `activated_stake` is in **SOL**, though the docs say amounts are in lamports.
  - `skip_rate` is a **string percent**.

### 4.2 First epoch each field appears (bisected, 2026-12-03)

| Field(s) | First epoch with values | Note |
|---|---|---|
| Stake, skip rate, leader slots, client, location, ASN/provider, epoch credits | 552 | |
| `vote_credits`, `voted_slots`, `avg_credit_per_voted_slot` | 654 | Before TVC, credits per voted slot ≈ 1 (median 1.0 at 700); about 16 at 750 |
| **TVC: credits per voted slot measures timeliness** | **703** | **v3 start** |
| Stakewiz `sw_*` | 813 | Trillium's docs say 776 |
| xShin, slot duration, `votes_cast` | 904 | Trillium's docs say 774 / 817 |
| Vote latency | 951 | Basis changes at 1038 |

### 4.3 Validator set size (all 512 pre-Votor `/epoch_data` files)

- **Overall:** 1,943 (epoch 552, 2023-12-28) → 658 (epoch 1063, 2026-10-20), down 66%.
- **Phases:**
  - 552–575: −367
  - 575–675: about −250, choppy
  - 700–775: flat
  - **775–900: −443** (Apr–Dec 2025)
  - 900–1063: −123
- **Largest single-epoch drops:** 565 (−191) and 572 (−102), both before the v3 window. Inside the window the largest is 707 (−71).
- **Inside the window:** 1,337 (703, 2024-11-26) → 658.
- **Stake stayed between 370M and 440M SOL**, so the validators leaving were small.
- **Share of epoch-1063 vote accounts already present:** 37% at 552, 55% at 700, 66% at 775, 89% at 904, 92% at 951.
- **Identity rotation:** 225 identities vs 251 vote accounts carried over from 552.
- **Causes of the 2025 decline:** not investigated. A question for the supervisor.

### 4.4 Feature evaluation (sampled epochs 750, 951, 1000, 1063)

**How often validators sit at the best possible value:**
- Skip rate: 86–95% are at 0.
- Mean vote latency: 44–59% at the best value (epochs 951/1000); 4% at 1063.
- Stakewiz uptime: 64–69% at 100%.

**How much the timeliness features overlap (Spearman, epoch 1000):**
- Credits per voted slot vs mean vote latency: **−0.66**.
- xShin latency vs mean latency: 0.73.
- xShin CV vs xShin latency: −0.90.
- Participation vs xShin CV: 0.79.

**Correlation with log stake:** about |0.1–0.37| for every feature.

**Broken data:**
- `sw_vote_success` at epoch 1000: 90th percentile = 5,379,289 for a percent field.
- Epoch 951: participation median 0.961 and credits per voted slot median 16.61, which is above TVC's maximum of 16. `voted_slots` is undercounted for everyone, so the epoch is flagged.

### 4.5 Prototype snapshot (epoch 1103, Votor era; a v4 preview)

- 673 staked vote accounts, 424.5M SOL.
- Stake Gini 0.74; effective number 97.
- Germany 36.4%, Frankfurt 28.5%, AS20326 26.8%.
- Agave family 81%, AgaveBam 38%.
- Delinquent: 4.3% of validators, 0.1% of stake.
- Credits per SOL epoch-to-epoch Spearman 0.26. Trillium later confirmed why: post-Votor credits hold vote-reward lamports that scale with stake.

---

## 5. How the user likes to work

- **Agree on a shared understanding before changing anything.** Recurring phrasing: "dont do anything yet", "lets lock in our understanding before making any changes", "lets discuss". Discuss first, then build.
- **Concise answers when asked** ("answer concisely"). Otherwise thorough, with reasoning and tradeoffs.
- **Recommendations with tradeoffs**, not exhaustive surveys. The user makes the calls.
- **Documentation is never too much.** A readable version gets filtered out later. Keep the docs current whenever a decision changes.
- **Flag problems in the data**; don't silently fix or drop them.
- **Legal and licensing care:** credit sources as required.
- **Works across Claude Code and Cursor.** The repo docs are the shared record. Cursor reviews and runs things.
- **Commits and pushes only when asked.** Nothing in v3 is committed or pushed yet as of 2026-12-03.
- **Version-branch plan:**
  - v1, v2, v3 and v4 each get their own branch and README.
  - The newest version eventually becomes `main` (force-push; confirm first).
  - Which of v3 or v4 becomes `main` is undecided.

---

## 6. Still open (as of 2026-12-03)

1. **Tier cutoffs:** decide after looking at the distributions.
2. **Minimum history N** a node needs to be scored. Also whether to weight recent epochs within 703–1063, or use a plain median.
3. **Where Trillium's geolocation comes from**, and how often it's refreshed.
4. **Where the raw data lives** (local, a bucket, or a release file), and whether to publish the trimmed parquet.
5. **Stakewiz terms:** only relevant if `sw_*` fields appear anywhere. They aren't v3 features.
6. **Which branch becomes `main`.**
7. **The prototype code in `src/`:** move it to `src/prototype/` or set it aside for v4 when the v3 stages are built.
8. **Built (2026-12-03):** fetch, panel, checks, history. Next: decide how to handle the problem epochs (CONTEXT.md §12 question 8), then review the distributions for tiers.
