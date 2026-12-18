# What makes a good relay (v3 working definition)

Status (2026-12-04):
- The definition and the window (epochs 703–1023, one fixed feature set) are **agreed**.
- The scoring is **built**: two scores (reliability, timeliness), each from a block of features and cut into tiers, plus an exposure flag for the size of the shared-failure group a validator sits in. Section 5 has the first results and what they say.
- Still to come: the comparison with stake-proportional picking (§6) and the tiers report.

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

## 3. From features to scores

Scoring a percentile and a tier for every feature was the first plan. Checking every feature against the data (how complete it is, whether it repeats another, whether it ranks validators the same way from one half of the window to the other) reduced it to **two scores, each built from a block of features that measure the same quality, and one flag**.

| Measure | Part of the definition | Built from |
|---|---|---|
| **Reliability** (score) | Reliably online; consistent over time | Incident rate, skip ratio |
| **Timeliness** (score) | Receives and acts on blocks quickly | Lateness |
| **Exposure** (flag) | Doesn't fail together with other relays | Stake share of the node's usual metro, and of its usual network |
| *(not measured)* | Capacity | Not observable before Votor |

**Why exposure is a flag and not a score.** Location and network are categories. A share belongs to the *group*: all Frankfurt validators have the same one, and it changes when other validators move, not when this one does. Ranking it like a performance measure gives an order between groups that means little. Shared failure is also a property of the **set of relays picked together**, not of any one validator. So each validator gets a flag for the size of its largest group, and diversity is measured on the picked set in the stake comparison (§6).

**Every performance feature is measured against its own epoch** before epochs are combined. The network got much better over the window (median credit loss fell about 7×, skip rates fell from 2.6% to 0.06%), and the slot time changed at 1020. Comparing raw values across epochs would penalize validators simply for having existed in the early years.

### The features

| Feature | Definition | Why this form |
|---|---|---|
| **Incident rate** | Share of the node's epochs in which it lost more than 3× the epoch's median credit loss **and** more than 0.2% of the maximum credits (about 6 minutes of voting at 400 ms slots) | Credit losses are usually tiny, with rare large failures (the worst 1% of node-epochs lose 18–23× the median). The 0.2% minimum keeps a quiet epoch, whose median loss is tiny, from turning trivial losses into "incidents". |
| **Skip ratio** | Skipped leader slots ÷ the skips the node would have had at each epoch's network skip rate, pulled toward 1 by 5 expected skips | Most validators skip nothing in a given epoch, so per-epoch ranks are mostly ties. Pooling over the window gives signal; comparing with the network rate removes the era effect; the pull toward 1 keeps nodes with few leader slots from being ranked on luck. |
| **Lateness** | Median over epochs of (16 − credits per voted slot) ÷ the epoch's median shortfall | Under timely vote credits a vote earns 16 credits only if it lands promptly, so the shortfall measures how late votes land. |
| **Location share** | Median over epochs 1004–1023 of the stake share of the node's usual metro (its country when the metro is unknown) | A metro outage takes out every relay there. "Usual" = the most common label over those 20 epochs: geolocation flaps between epochs (the median validator changes metro 4 times over the window), so one epoch's label is noisy. |
| **Network share** | The same for the node's usual network (ASN) | A network outage takes out every relay on it |

**Considered and not scored:**

| Feature | Role | Why it isn't scored |
|---|---|---|
| Typical credit loss (efficiency) | Reported as context | In every epoch validators split into two groups: one losing about 0.7× the epoch median, made mostly of Jito-family clients, and everyone else at about 1.0×. The absolute gap is a few seconds of voting per epoch, so the feature mostly sorts validators by client build. |
| Participation | — | Contained in efficiency (efficiency = participation × credits per voted slot ÷ 16 exactly, through epoch 962), and missing in 34 epochs where efficiency is missing in one |
| Client family | Shown next to every tier | Only two groups, so it can't rank validators within Agave. It is still the largest shared-failure risk: Agave-based clients hold 86% of stake. |
| Country | Reported | Mostly repeats metro (Spearman 0.76) |
| Version lag | — | Barely related to credit loss (0.07) |
| Presence | Eligibility rule | The final pool was present for almost the whole window |

**Left out because they start after 703** (one window, one fixed feature set):

| Feature | Starts | Why it's not worth a shorter window |
|---|---|---|
| Vote latency (`mean/median_vote_latency`) | 951 | Largely redundant with credits per voted slot (TVC turns latency into credits). 44–59% of validators tie at the best value. |
| xShin latency, CV, LLV, vote inclusion | 904 | Built from the same vote data (xShin latency vs vote latency 0.73; CV vs xShin latency −0.90). Only briefly documented; vote-inclusion units unclear. |
| Slot duration | 904 | Measures the node as *leader* (block pace), not as relay. Its attribution and grading basis change several times. |
| Votes cast | 904 | Redundant with voted slots |
| Stakewiz uptime | 813 | Undocumented; 64–69% of validators sit at exactly 100% |
| Stakewiz vote success | 813 | Undocumented, and broken at epoch 1000 (90th percentile 5,379,289 for a percent field) |

Also left out: commission, APY, MEV and fees (economics, not relay behavior), and honesty (not observable; stake-weighted sampling is the existing defense).

## 4. Eligibility

A node is scored when it is **in the population at epoch 1023** (it had leader slots and stake) and has **at least 30 epochs** in the window: 670 of the 681 validators at 1023. Each feature also needs at least 30 usable epochs; otherwise that score is left blank with the reason, never estimated from a few epochs.

Validators that left before 1023 are scored on the same features as a survivorship check, but get no tier.

---

## 5. Scores and tiers

**Building a score.** Within each block, each feature is converted to ranks among the eligible nodes, then to normal scores, and oriented so that higher is better. The score is the **plain average** of its block's features. Each node counts once; stake plays no part.
- **Why equal weights:** a principal-component analysis of each block gave almost equal weights (the scores matched at Spearman 0.999), and with two features it gives equal weights by construction. Equal weights are simpler to explain and stay the same when the analysis is re-run on new data.
- **Why ranks:** the features have heavy tails; ranks keep a few extreme validators from setting the scale. The raw values are always kept next to the score.

**Do the blocks hold together?** (670 eligible nodes)
- Reliability: incident rate and skip ratio correlate at 0.69; one direction explains 84.5% of the block.
- Stable over time: scores computed separately on each half of the window agree at 0.43 (reliability) and 0.47 (timeliness).

**Tiers.**
- **Reliability and timeliness:** by score percentile. The top 20% are High, the bottom 20% Low, the rest Middle. **Guardrails** put a node in Low reliability whatever its percentile: incidents in more than 10% of its epochs, or more than 3× the expected skips.
- **Exposure flag:** fixed lines on the larger of the node's two group shares. **Large** if either is 20% or more. Alpenglow tolerates 20% adversarial stake plus another 20% that is offline; a metro or network outage is an offline failure, so one group that size uses the whole allowance by itself. **Small** if both are under 5%, **medium** otherwise. A group is marked **near the line** when its share crosses a line within its range (the range with usual labels, widened by the quartiles of the share as reported).

**First results (epoch 1023):**

| Score | High | Middle | Low |
|---|---|---|---|
| Reliability | 134 validators, 17.9% of stake | 397, 69.4% | 137, 11.9% |
| Timeliness | 134, 42.3% | 402, 46.9% | 134, 10.2% |

| Exposure flag | Small | Medium | Large |
|---|---|---|---|
| Validators, stake | 229, 24.2% | 231, 29.3% | 210, 45.9% |

Groups with at least 5% of stake (median share over 1004–1023, usual labels):

| Group | Validators | Share | As reported (quartiles) |
|---|---|---|---|
| Frankfurt | 142 | 27.5% | 25.4–27.6% |
| TeraSwitch (AS20326) | 90 | 27.5% | 26.6–27.7% |
| Amsterdam (near the 20% line) | 98 | 18.7% | 18.6–20.6% |
| London | 32 | 12.0% | 11.5–12.7% |
| Latitude.sh (AS396356) | 94 | 8.9% | 8.9–11.1% |
| Allnodes (AS395201) | 71 | 6.7% | 6.7–6.7% |
| OVH (AS16276) | 30 | 6.1% | 5.1–6.1% |
| Tokyo | 57 | 5.6% | 5.5–5.6% |

- 81 validators hit a reliability guardrail; 77 of them were already in the bottom 20%.
- **Amsterdam sits on the 20% line.** Depending on how the usual location is chosen it measures 18.7–20.7%. A single validator with 2.1% of stake spent exactly half of the 20 epochs in each of Frankfurt and Amsterdam. It is flagged medium and marked near the line (66 validators).
- Networks are ASNs. A provider can run several: Cherry Servers holds 12.6% of stake across 7 ASNs, none above 5%. Counting a provider as one group is a possible future area, like exposure to a single datacenter (metro × network).
- Validators that left before 1023 scored lower than the final pool on both reliability and timeliness.

**What the tiers say.**
- **In raw terms** (medians): High reliability means no incidents (52% never had one) and 1 skip per 1,000 leader slots. Low means an incident in about 9% of epochs (roughly every three weeks), 7 skips per 1,000, and 42 hours of voting lost in incidents over the window.
- **Few validators are good on everything.** 32 are High on both reliability and timeliness; 10 are High on both and in a small group (0.6% of stake). 298 have no Low tier and are not in a large group (44% of stake).
- **Reliability is best used as a filter.** Low reliability is firm (97% of resamples of the epochs keep a node there); High is fuzzier (85%), because many validators tie at zero incidents.
- **Timeliness leans toward stake and hubs.** Larger validators vote less late (Spearman 0.34), even within the same metro and network. One possible cause, untested: stake-weighted quality of service gives larger validators priority when their votes reach the leader. Validators in large groups have a median timeliness percentile of 0.63, against 0.42–0.45 elsewhere: being close to most of the stake helps votes land. Europe votes least late, then North America; Asia and South America most.
- **By client:** plain Agave validators (19) are the least reliable; Jito_BAM and Harmonic the most. Firedancer-family validators are more often Low on reliability (24 of 54) and slightly better on timeliness, though they also hold more stake.
- **Robust to settings, not to time.** Changing the incident multiple, floor, skip prior, minimum epochs or guardrails keeps 89–100% of validators in their tier, with no High↔Low swaps. But tiers from the last 80 epochs agree with whole-window tiers for only 64% (reliability) and 57% (timeliness) of validators. Resampling shows each validator's values are measured precisely, so this is real change over time; moving or switching client doesn't explain it.

**Alternatives considered:**
- **A percentile for every feature, then a tier for each.** Replaced by blocks: several features repeat each other, and some don't separate validators at all.
- **Principal components of all features as the metrics.** The components were stable and interpretable, but some describe a *type* of validator (late voters vs slot-missers), not better or worse, and they shift with the feature list.
- **Z-scores.** Too sensitive to the heavy tails.
- **Absolute thresholds only.** Kept for the guardrails and for exposure, where the values have a protocol meaning.
- **An exposure score** (the average of the ranked metro and network shares), and exposure measured at the last epoch only. Replaced by the flag, for the reasons in §3: the share belongs to the group, and a single epoch's geolocation put Amsterdam on the wrong side of the line.

---

## 6. Stake as the baseline

- Stake is **not** a scoring input. Rotor already weights by stake, so we're looking for what goes beyond stake.
- **How the scores relate to stake** (Spearman, eligible nodes): reliability 0.12, timeliness 0.34. Larger validators vote less late, and the large groups hold 46% of stake.
- **Still to come:**
  - tier × stake-band tables, and the share of stake in each tier;
  - the expected share of relay picks by metro, network and client, and the share of picks landing on Low-tier validators, under several picking rules: stake only (Rotor as designed); stake excluding Low reliability; stake with a cap on any metro or network; the exclusion and the cap together; equal odds (a reference point);
  - **diversity of the picked set** under each rule: the expected share of picks in the largest metro and network, and how often a single metro or network outage would remove more than a set share of a slice's relays;
  - timeliness within stake bands, since part of it tracks stake.
  - an **out-of-sample check**: build each rule from tiers on the first half of the window (703–863) and judge the relays it picks on the second half (864–1023).

---

## 7. Standing question and limits

**Standing question for the analysis and final report:** stake weighting is a security property, not only a fairness rule. Any non-stake signal used to pick relays can be gamed (colocate cheaply, look good while being measured), and it can concentrate relays in a few hubs. How much does it gain for the security and decentralization it gives up?

**Limits to state in any write-up:**
- **No ground truth** for relay performance exists. The tiers are evidence-based proxies.
- **Before Votor is a different protocol.** Whether v3 tiers predict Votor-era behavior can be tested in v4 against `votor_block_seen_ms`, `votor_delivery_breadth`, `votor_vote_coverage` and others (these are reported by the validators receiving the votes).
- **Capacity (bandwidth) is unmeasured.**
- **Some inputs are third-party-derived:** geolocation (IP lookups) and self-reported client type.
- **Every score is a voting or block-production proxy for relaying.**
