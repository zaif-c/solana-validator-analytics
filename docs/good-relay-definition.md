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
- Networks are ASNs. A provider can run several: Cherry Servers holds 12.6% of stake across 7 ASNs, none above 5%. Counting a provider as one group is planned for v4. Exposure to a single datacenter (metro × network) is a possible future area.
- Validators that left before 1023 scored lower than the final pool on both reliability and timeliness.

**What the tiers say.**
- **In raw terms** (medians): High reliability means no incidents (52% never had one) and 1 skip per 1,000 leader slots. Low means an incident in about 9% of epochs (roughly every three weeks), 7 skips per 1,000, and 42 hours of voting lost in incidents over the window.
- **Few validators are good on everything.** 32 are High on both reliability and timeliness; 10 are High on both and in a small group (0.6% of stake). 298 have no Low tier and are not in a large group (44% of stake).
- **Reliability is best used as a filter.** Low reliability is firm (97% of resamples of the epochs keep a node there); High is fuzzier (85%), because many validators tie at zero incidents.
- **Timeliness leans weakly toward stake, and toward hubs.** The relation with stake is weak (Spearman 0.34; stake accounts for about a tenth of the spread) and mostly at the top: 47% of validators above 1M SOL are High, against 10–24% in the smaller bands. It holds within the same metro and network. One possible cause, untested: stake-weighted quality of service gives larger validators priority when their votes reach the leader. Validators in large groups have a median timeliness percentile of 0.63, against 0.42–0.45 elsewhere: being close to most of the stake helps votes land. Europe votes least late, then North America; Asia and South America most.
- **By client:** plain Agave validators (19) are the least reliable; Jito_BAM and Harmonic the most. Firedancer-family validators are more often Low on reliability (24 of 54) and slightly better on timeliness, though they also hold more stake.
- **Robust to settings, not to time.** Changing the incident multiple, floor, skip prior, minimum epochs or guardrails keeps 89–100% of validators in their tier, with no High↔Low swaps. But tiers from the last 80 epochs agree with whole-window tiers for only 64% (reliability) and 57% (timeliness) of validators. Resampling shows each validator's values are measured precisely, so this is real change over time; moving or switching client doesn't explain it.

**Alternatives considered:**
- **A percentile for every feature, then a tier for each.** Replaced by blocks: several features repeat each other, and some don't separate validators at all.
- **Principal components of all features as the metrics.** The components were stable and interpretable, but some describe a *type* of validator (late voters vs slot-missers), not better or worse, and they shift with the feature list.
- **Z-scores.** Too sensitive to the heavy tails.
- **Absolute thresholds only.** Kept for the guardrails and for exposure, where the values have a protocol meaning.
- **An exposure score** (the average of the ranked metro and network shares), and exposure measured at the last epoch only. Replaced by the flag, for the reasons in §3: the share belongs to the group, and a single epoch's geolocation put Amsterdam on the wrong side of the line.

---

## 6. Stake as the baseline, and the proposed picking rule

- Stake is **not** a scoring input. Rotor already weights by stake, so we're looking for what goes beyond stake.
- **How the scores relate to stake** (Spearman, eligible nodes): reliability 0.12 (very weak), timeliness 0.34 (weak; tier × stake band, Kendall τ: 0.08 and 0.24; figures `t25`, `t26` show each relation as raw score vs stake, tier vs band, and percentile vs percentile). Larger validators vote less late, and the large groups hold 46% of stake. By fixed stake band (< 50k, 50k–200k, 200k–1M, > 1M SOL), Low reliability is 32%, 20%, 23% and 10%; High timeliness is 18%, 10%, 24% and 47%. Below 1M SOL, validators in the large groups are much more timely than others of the same size (figure `c08`).

### Terms used in this section

- **Relay, pick:** in Rotor, the leader sends each piece of a block to a small set of validators (*relays*), which forward it to everyone. A *pick* is one relay slot being filled. A validator's **share of picks** is the share of relay slots it can expect to fill.
- **Picking rule:** how a validator's chance of being picked is set. Today it is its share of stake. Every rule here starts from stake and changes it.
- **Slice, Γ = 64, γ = 32:** a block is sent in pieces called slices. Each slice is erasure-coded into 64 shreds, one per relay, and any 32 of them rebuild it, so a slice gets through if at least 32 of its 64 relays work. A **block fails** if any of its slices (64 in the white paper's analysis) does not get through; the slot is then skipped, which costs throughput and latency, not safety.
- **PS-P (partition sampling):** the white paper's way of drawing the 64 relays. A validator with more than 1/64 of the weight gets that many relay slots outright (its *fixed bins*); the rest of the weight is shuffled, cut into equal *bins*, and one relay is drawn from each bin. Compared with 64 independent draws (*IID sampling*), this keeps the number of relays any group gets close to its expected value, which is what makes Rotor robust.
- **Crash, outage, failed validators:** a crashed validator does not forward. A *group outage* is every validator in one metro or network crashing at once. The white paper's baseline is *random crashes*: random validators adding up to 20, 30 or 40% of stake.
- **Adversary:** validators that misbehave on purpose. Alpenglow tolerates an adversary with up to 20% of stake. A **random adversary** is spread over random validators. A **strategic adversary** places its stake where the rule favors it most: it keeps its validators reliable and timely and runs them outside the capped groups, so it gets the most picks per unit of stake.
- **Premium:** picks per unit of stake above 1. Removing or capping some validators moves their picks to the rest, who get more than their stake's share; that premium is what a strategic adversary collects.
- **Backtest, out of sample:** a rule is built only from past epochs and scored on later epochs it has not seen.
- **Sensitivity:** rerunning the comparison with each setting changed (cutoffs, thresholds, cap level) to check the result does not hinge on one arbitrary number.
- **Picks moved:** how far a rule's picks are from stake weighting: half the sum of the absolute differences in pick shares. 20% moved means a fifth of all picks go to different validators than under stake weighting.

### The rule we propose

**Pick relays in proportion to stake, but exclude validators with Low reliability and validators whose votes are typically more than twice as late as the typical validator's, and cap every metro and every network at 20% of picks.** The cap is applied to the pick probabilities (renormalized) before PS-P samples.

### What each rule does on its own: pros and cons

Numbers are means over the 12 out-of-sample windows (incidents, lateness, picks moved) or computed on stake at epoch 1023 (adversary, Rotor failure). Stake weighting: 2.61% of picks on a validator with an incident, lateness 1.54×.

| Rule | What it does | Pros | Cons |
|---|---|---|---|
| **Stake only** (Rotor today) | Picks in proportion to stake | Rotor's security assumption holds exactly (20% of stake = 20% of picks); nothing to game; more resilient to random crashes than any capped rule (2.7e-4 of blocks fail at 30% crashed) | 12% of picks on Low-reliability validators; Frankfurt and TeraSwitch each get about 27% of picks, so a hub outage on a bad day (plus 10% other failures) loses 15% of blocks |
| **Minus Low reliability** | Drops the bottom 20% on reliability and anyone past a guardrail (137 validators, 12% of stake) | Biggest quality gain of any single rule (incidents 2.08%, 12/12 windows); Low is the firmest tier (95% stable when epochs are resampled); slightly better against random crashes (2.0e-4) | Raises Frankfurt's share (Low validators sit mostly outside the hubs), so hub risk gets worse (Frankfurt + 10%: 18% of blocks); smaller pool (533 validators); premium 1.14× (strategic adversary 22.7%); tiers drift over time |
| **Minus Low timeliness** | Drops the bottom 20% on timeliness (134 validators, 10% of stake) | Best lateness of any single rule (1.34×); 12/12 windows; small premium (22.3%) | Always drops a fifth, even modestly late validators (Everstake, 7.8M SOL, at 1.23×); overlaps the reliability exclusion (59 validators Low on both); timeliness tiers drift most (57% same tier recently) |
| **Lateness guardrail** (minus lateness > 2×) | Drops only validators whose votes are typically more than twice as late as the typical validator's (27 validators, 2.8% of stake) | Cheapest rule tested: 7.6% of picks moved, 12/12 windows on incidents and lateness (2.34%, 1.36×); almost no premium (strategic adversary 20.6%); an absolute line, so it only removes genuinely extreme cases and gives nobody a reason to chase rank | Smaller incident gain than the reliability exclusion; 2× is a convention (1.5× and 3× tested); removes one large late validator (Staking Facilities, 6.6M SOL at 8.1×), and does nothing for concentration |
| **Timeliness tilt** | Multiplies stake by (0.5 + timeliness percentile) | No one excluded; 12/12 windows; smooth | Most gameable timeliness rule (strategic adversary 25.1%: timely places are cheap to copy); weakest quality gain (2.41%, 1.40×); concentrates picks (effective validators 99 → 85) |
| **20% cap** | No metro and no network gets more than 20% of picks; the excess goes to everyone else in proportion to stake | The only lever against correlated outages: Frankfurt + 10% other failures goes from 15% to 0.02% of blocks; matches Alpenglow's 20% offline allowance; applied before sampling it keeps PS-P's variance reduction | Alone slightly worse quality (2.64%); premium 1.24× outside the hubs (strategic adversary 24.7%); slightly worse against random crashes (6.4e-4 at 30%); does not see provider-level failures (the worst replayed epochs got worse) |
| **10% cap** | Same at 10% | Hub outages become negligible | Moves 37–44% of picks; premium 2.1–2.6× (a strategic 20% adversary gets 42–51% of picks and breaks most blocks alone); much worse against random crashes (about 1e-2 at 30%). **Rejected.** |
| **Equal odds** | Every validator the same chance | A reference point only | Worse on every quality measure; a strategic adversary could get most picks by running many small validators |

### Why these three, in this combination

1. **Reliability exclusion: the main quality gain.** It cuts picks on failing validators by a fifth, it uses the firmest part of the score (Low), and it is a filter rather than a ranking, which is harder to game. But on its own it pushes picks *into* the hubs.
2. **Lateness guardrail rather than another timeliness rule.** It gets most of the timeliness gain of excluding Low timeliness (1.36× vs 1.34× alone; 1.35× vs 1.33× with the other two parts) while removing a fifth as many validators, and it adds almost no premium. The Low-timeliness exclusion overlaps the reliability one and drops validators that are only mildly late; the tilt rewards something an adversary can copy.
3. **The 20% cap: the only part that protects against correlated failure**, and it is needed *because* the exclusion pushes picks into Frankfurt. 20% is Alpenglow's own offline allowance; 10% gives a strategic adversary half the picks.
4. **Together** (figure `c01`): incidents 2.61% → 2.13%, skips 0.73 → 0.68×, lateness 1.54 → 1.35×, largest metro and network ≤ 20% of picks, Frankfurt down on a bad day 15% → 0.015% of blocks failing, for 22% of picks moved; it beats stake weighting in 11 of 12 windows on each quality measure.
5. **What it costs, stated plainly** (figure `c13`): a strategic 20% adversary gets 28% of picks instead of 20% (premium up to 1.42×). On its own it breaks about 1 in 100,000 blocks (stake weighting: about 1 in 10 billion), and together with a mid-sized group's outage (London) most blocks. Random crashes cost a little more (30% crashed: 6.6e-4 vs 2.7e-4). The pool shrinks from 670 to 524 validators (effective number 99 → 80).

The trade is hub-outage protection and better relays for a bounded adversary premium. Previously proposed: the same rule without the lateness guardrail (incidents 2.16%, lateness 1.44×, 19% moved, adversary 27.8%).

### How rules are compared without running them on mainnet

A rule changes *who* is picked, not how validators behave, so each rule is replayed on the recorded behavior (`src/compare.py`, `src/rotor.py`):
1. **Rolling backtest.** The rule is built from the previous 80 epochs only (tiers, lateness, stake and usual locations at that time) and scored on the next 20 epochs, which it has not seen. Twelve windows step through the history (test epochs 784–1023).
2. **Replay of real failures.** For every test epoch, the share of each rule's picks that landed on a validator having an incident that epoch.
3. **Rotor success.** For a given set of failed validators, the number of failed relays per slice under PS-P is computed exactly for each random partition, then averaged, so very small probabilities resolve. The model reproduces the white paper's Figure 20 (v1.2, section 6.1: block failure under random crashes of 20/30/40% of stake). Scenarios: random crashes; each large metro or network down, alone and with other stake failing at random; a random and a strategic 20% adversary. Stake at epoch 1023.

Rules compared: stake only; minus Low reliability; minus Low timeliness; the lateness guardrail; the timeliness tilt; the 20% cap; their combinations (minus Low on either score; each with the cap); the proposal; equal odds. Sensitivity: Low cutoffs 10/20/30%, lateness guardrail 1.5/2/3×, cap 10/20%.

### Results

| Mean over 12 out-of-sample windows | Stake only | Minus Low | Lateness guardrail | 20% cap | **Proposed** | Equal odds |
|---|---|---|---|---|---|---|
| Picks on a validator with an incident (% per epoch) | 2.61 | 2.08 | 2.34 | 2.64 | **2.13** | 3.78 |
| Skipped blocks among picks (× network rate) | 0.73 | 0.68 | 0.68 | 0.75 | **0.68** | 0.99 |
| Vote lateness of picks (× typical) | 1.54 | 1.42 | 1.36 | 1.58 | **1.35** | 1.78 |
| Largest metro's share of picks (%) | 26.7 | 26.7 | 26.6 | 18.5 | **18.3** | 22.3 |
| Largest network's share of picks (%) | 28.4 | 28.1 | 29.2 | 19.9 | **20.0** | 14.3 |
| Picks moved away from stake (%) | 0 | 11.2 | 7.6 | 13.3 | **22.2** | 60.6 |
| Strategic 20% adversary's share of picks (%) | 20.0 | 22.7 | 20.6 | 24.7 | **28.3** | 78.6 |

- **Out of sample** (figures `c01`, `c02`): the proposal beats stake weighting in 11 of 12 windows on incidents, skips and lateness.
- **Timeliness rules** (figure `c10`): every timeliness rule beats stake weighting in 12 of 12 windows; the guardrail is the cheapest.
- **A hub outage on a bad day** (figure `c03`). A group outage alone almost never breaks a block. With Frankfurt down and another 10% of stake failing at random (the replay's worst epochs had about 10% of picks on failing validators), stake weighting loses 15% of blocks and the proposal 0.015%.
- **Random crashes** (figure `c11`): at 30% crashed stake, block failure is 2.7e-4 under stake weighting, 2.0e-4 without Low reliability, 6.6e-4 under the proposal and about 1.5e-2 with a 10% cap. Flattening the weights removes PS-P's fixed bins for the largest validators, which is where its variance reduction comes from.
- **Cap before vs after sampling** (figure `c12`): capping the probabilities before PS-P keeps its variance reduction; capping after sampling (trimming a slice's excess relays and replacing them) drifts about 6% of picks off the intended weights and widens the spread of an adversary's relays.
- **The strategic adversary** (figure `c13`): see the cons above.
- **Replay of real failures** (figure `c07`): the typical epoch improves (median 2.1% → 1.4% of picks on a failing validator), the worst epochs do not (worst 9.6% → 11.1%). The cap moves picks into mid-sized groups that also failed together: epoch 924 (19 validators on Cherry Servers, about 5.7% of stake, across 5 networks and several metros) and epoch 943 (London). Grouping networks by provider would target this; it is planned for v4.
- **Who gives up picks** (figures `c04`, `c05`): the 146 excluded validators (14% of stake) get none; Frankfurt validators get 0.84× their stake's share; TeraSwitch validators outside Frankfurt 0.99×; everyone else 1.42×. By stake band the change is about one point.
- **A 10% cap is not safer** (figure `c09`): it moves 44% of picks and gives a strategic 20% adversary half of them.
- **Not sensitive to the cutoffs** (figure `c06`): every variant of the proposal (Low cutoff 10/30%, guardrail 1.5/3×) beats stake weighting on incidents and concentration.

**Limits of the comparison:** validators don't react to the rule except in the strategic-adversary scenario (no stake movement is modelled); voting and block production stand in for relaying; network paths between relays are not modelled; the white paper does not say how its crashed nodes are chosen (random validators are assumed). Once Alpenglow is live, v4 can check these proxies against real Rotor behavior.

---

## 7. Standing question and limits

**Standing question for the analysis and final report:** stake weighting is a security property, not only a fairness rule. Any non-stake signal used to pick relays can be gamed (colocate cheaply, look good while being measured), and it can concentrate relays in a few hubs. How much does it gain for the security and decentralization it gives up?

**Limits to state in any write-up:**
- **No ground truth** for relay performance exists. The tiers are evidence-based proxies.
- **Before Votor is a different protocol.** Whether v3 tiers predict Votor-era behavior can be tested in v4 against `votor_block_seen_ms`, `votor_delivery_breadth`, `votor_vote_coverage` and others (these are reported by the validators receiving the votes).
- **Capacity (bandwidth) is unmeasured.**
- **Some inputs are third-party-derived:** geolocation (IP lookups) and self-reported client type.
- **Every score is a voting or block-production proxy for relaying.**
