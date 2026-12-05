# What makes a good relay (v3 working definition)

Status (2026-12-03):
- The definition and the window (epochs 703–1023, one fixed feature set) are **agreed**.
- **Being revised (2026-12-04):** the scoring. Phase 2 moves from a percentile per feature to three scores (reliability, timeliness, exposure), each built from a block of features. Sections 3–5 still describe the earlier per-feature approach and will be rewritten with the tiers.
- Tier cutoffs are **to be decided after looking at the data's distributions**.
- The minimum-history N is open.

---

## 1. Why this definition exists

v3 ranks validators as candidate relays for Alpenglow's **Rotor**. In Rotor, the leader splits each block into erasure-coded slices (shreds) and sends each one to a **relay**. The relay forwards it to every other node. Relays are sampled with probability proportional to stake, and the erasure coding lets nodes rebuild the block as long as enough relays deliver.

Rotor isn't live, so no relay performance has ever been measured, and **there is no ground truth for "good relay"**. v3 therefore builds the ranking from *evidence before Votor* (epochs 703–1023) and is explicit that it is a proxy.

Why behavior before Votor is a reasonable proxy:
- Turbine, the propagation layer Rotor replaces, also sent shreds through relays sampled by stake.
- Voting under TowerBFT was a time-sensitive network task that depended on receiving blocks quickly.
- Uptime, block production and infrastructure reflect the operator, and are largely independent of the consensus protocol.

The assumption still has to be tested: v4 can check whether tiers from before Votor predict Votor-era behavior (§7).

---

## 2. Definition

> **A good relay is a node that, when sampled, is reliably online, receives and acts on blocks quickly, does so consistently over time, and does not fail together with the other relays.**
>
> **Stake is not part of the definition.** It is the security baseline that Rotor's sampling already uses, and every ranking is reported against it (§6).

---

## 3. Dimensions and the fixed v3 feature set (epochs 703–1023)

**One window, one fixed feature set** (decided 2026-12-03). Every feature below exists and means the same thing across all of epochs 703–1023, and both the descriptive history and the tiers use exactly this set. Features that only start later are left out instead of being used over shorter windows.

| Dimension | What it means for a relay | v3 feature(s) | How it's scored | Caveats |
|---|---|---|---|---|
| **Availability** | Online and participating whenever sampled | - **Participation** = `voted_slots` ÷ 432,000<br>- **Skip rate** = skipped ÷ `leader_slots`<br>- **Presence**: in the set each epoch; gaps count against it | Participation: percentile within each epoch. Skip rate: **pooled over the window** (total skipped ÷ total leader slots), then a percentile. Presence: share of window epochs present after the node's first epoch. | Skip rate: 86–95% of validators sit at 0 in any single epoch, so per-epoch percentiles would be mostly ties; pooling gives it signal. Small validators have few leader slots, so their pooled skip rate is still noisy, and a minimum number of leader slots applies. Participation was undercounted for everyone in epoch 951 (flagged), which within-epoch percentiles cancel. |
| **Timeliness** | Receives blocks and responds quickly | **Credits per voted slot** (`avg_credit_per_voted_slot`). Under TVC a vote earns 16 credits if it lands promptly and one fewer per slot of delay. | Percentile within each epoch | It already encodes vote latency (Spearman −0.66 with mean vote latency at epoch 1000), so latency isn't needed separately. It's a proxy: vote landing time includes transaction landing, not only block arrival. The spread is tiny in absolute terms (about 15.93–15.998), so show raw values next to percentiles. |
| **Availability + timeliness (combined check)** | — | **Vote-credit efficiency** = `vote_credits` ÷ 6,912,000 | Percentile within each epoch | A robustness check: it should broadly agree with participation × timeliness |
| **Consistency** | Behaves the same epoch after epoch | Derived from the per-epoch percentiles above: their spread (interquartile range), the share of epochs below the 20th percentile, the longest bad-epoch streak | Percentile of the derived values | Needs a minimum history; nodes with short histories are "insufficient history" |
| **Independence** | Its failures aren't correlated with other relays' | Stake share of the node's `country`, `metro`, `asn`/`provider` and client family (from `client_type`) in each epoch | Inverse percentile (lower group share is better), median over the window | A property of the group, not the node: all nodes in an ASN score the same. Geolocation source undocumented; client self-reported. |
| **Capacity** | Enough upload bandwidth to send to everyone | — | — | **Not observable before Votor.** A stated gap; DoubleZero bandwidth is Votor-era, so v4. |

**Left out because they start after 703:**

| Feature | Starts | Why it's not worth a shorter window |
|---|---|---|
| Vote latency (`mean/median_vote_latency`) | 951 | Largely redundant with credits per voted slot (TVC turns latency into credits). 44–59% of validators tie at the best value. Its basis changes at 1038. |
| xShin latency, CV, LLV, vote inclusion | 904 | Built from the same vote data (xShin latency vs vote latency 0.73; CV vs xShin latency −0.90). Only briefly documented; vote-inclusion units unclear. |
| Slot duration | 904 | Measures the node as *leader* (block pace), not as relay. Its attribution and grading basis change several times. |
| Votes cast | 904 | Redundant with voted slots |
| Stakewiz uptime | 813 | Undocumented; 64–69% of validators sit at exactly 100% |
| Stakewiz vote success | 813 | Undocumented, and broken at epoch 1000 (90th percentile 5,379,289 for a percent field) |

What isn't on the list for other reasons:
- **Commission, APY, MEV and fees:** economics, not relay behavior.
- **Raw vote credits:** the efficiency ratio covers them.
- **Honesty and trustworthiness:** not observable from this data. Stake-weighted sampling is the existing defense.

## 4. Eligibility

Before any scoring, a node needs:
- stake in the epoch in question;
- at least **N** epochs of history in the window being scored (N to be decided; for example 10);
- data present for at least one metric in each dimension being scored.

Nodes that fail are reported as "ineligible" with a reason. They don't get a low score.

---

## 5. Scoring: per-category percentiles, then tiers (approach agreed; cutoffs decided after seeing the distributions)

**Approach (agreed 2026-12-03):** give each node a percentile score (0–100) for each dimension, then derive tiers from the percentiles. The cutoffs, for example top ≥ 80 / middle 20–80 / bottom < 20, will be chosen **after looking at how the data is distributed**.

**Why percentiles:**
- **They make the eras comparable.** Ranking nodes *within each epoch*, then combining epochs, removes the definition and scale changes we know about: TVC at 703, the slot target at 1020, slot-duration attribution at 1005. A raw latency of 1.2 slots means different things in different eras; "better than 85% of validators that epoch" doesn't.
- **Metrics in different units become comparable.** Skip-rate percent, latency in slots and credits per slot all map onto 0–100.
- **They're robust to outliers,** the problem we hit with z-scores in the prototype clustering.
- **They lead naturally to a composite score later:** a weighted combination of the per-dimension percentiles, which is the v4+ direction.

**Nuances the method has to handle:**

1. **Ties at the ceiling.**
   - The problem: many metrics pile up at the best value (skip rate 0%, 16 credits per voted slot). If 60% of validators have a 0% skip rate, plain ranks spread them misleadingly.
   - Fix: use **mid-rank (average rank) percentiles**, so every tied node gets the same score.
   - Fix: report the **share of nodes tied at the ceiling** for each metric. A metric where nearly everyone ties tells us little, and its weight should reflect that.
2. **Percentiles hide magnitude.**
   - The problem: 99.95% vs 99.90% uptime can be 30 percentile points apart while making no practical difference.
   - Fix: always **show the raw value next to the percentile**.
   - Fix: let tiers use **absolute floors as guardrails**, for example "top tier also requires skip rate ≤ X%", so a near-tie can't separate two tiers.
3. **Lower is better for some metrics** (skip rate, latency). Their percentiles are flipped so that 100 always means best.
4. **Combining percentiles across epochs.**
   - Score: the **median** of a node's per-epoch percentiles over the window, which is robust to one bad epoch.
   - Consistency: the **spread** of those percentiles (interquartile range, or the share of epochs below the 20th percentile).
   - Recency: a recency-weighted version is an option, matching Trillium's own advice for current performance.
5. **The population keeps changing.**
   - The problem: within the v3 window the validator set shrinks from 1,337 (epoch 703) to 681 (epoch 1023), mostly in Apr–Dec 2025, and the ones that left were mostly small. The 50th percentile in late 2024 is therefore a weaker bar than in 2026.
   - Why it's acceptable: percentiles describe *relative* standing, which is right for picking relays from the current pool.
   - What we'll do: state the change, and also report results restricted to nodes still present at 1023.
6. **Equal- vs stake-weighted percentiles.** By default each node counts once (where it ranks among *validators*). A stake-weighted percentile (the share of *stake* it beats) answers a different question: where it ranks among *relay picks*. Report both where it matters.
7. **Independence works differently.** It's the inverse percentile of the stake share of the node's group. Two nodes in the same ASN get the same score, which is by design.
8. **Missing data.** If a metric doesn't exist in an epoch (for example a node with no leader slots in an epoch has no skip-rate data for it), that epoch is left out of that metric's score, not counted as 0. The epoch range behind each score is reported.

**Alternatives considered:**
- **Z-scores.** Rejected: very sensitive to the heavy tails we saw in the prototype.
- **Fixed absolute thresholds only.** Rejected as the main method, because definitions change between eras. Kept as guardrails (nuance 2).
- **Clustering into archetypes.** Run on the prototype snapshot; working validators showed no well-separated groups. Not the main method; possibly descriptive.

---

## 6. Stake as the baseline

- Stake is **not** a scoring input (agreed 2026-12-03). Rotor already weights by stake, so we're looking for what goes beyond stake.
- Every result is compared against the **stake ranking**:
  - How well each dimension's percentile correlates with the stake percentile (Spearman).
  - Tier × stake-band cross-tabs: do top-tier relays sit mostly in high-stake bands?
  - The share of stake (that is, of relay picks) going to each tier.
- If a dimension correlates strongly with stake, ranking by it adds little to stake-weighted sampling. That is a direct input to the standing question below.
- Optional, later: score a dimension within stake bands, so a node is compared only with nodes of similar stake.

---

## 7. Standing question and limits

**Standing question for the analysis and final report:** stake weighting is a security property, not only a fairness rule. Any non-stake signal used to pick relays can be gamed (colocate cheaply, look good while being measured), and it can concentrate relays in a few hubs. How much does it gain for the security and decentralization it gives up?

**Limits to state in any write-up:**
- **No ground truth** for relay performance exists. The tiers are evidence-based proxies.
- **Before Votor is a different protocol.** Whether v3 tiers predict Votor-era behavior can be tested in v4 against `votor_block_seen_ms`, `votor_delivery_breadth`, `votor_vote_coverage` and others (these are reported by the validators receiving the votes).
- **Capacity (bandwidth) is unmeasured.**
- **Some inputs are third-party-derived and undocumented:** Stakewiz uptime and vote success, xShin scores, geolocation.
