# Solana validators before Votor: a descriptive history (epochs 703–1023)

*v3 report, first published 2026-12-03, window revised 2026-12-04. Data: Trillium (trillium.so), CC BY 4.0.*

This report describes how Solana's validator set changed over 321 epochs before Votor: epoch 703 (26 Nov 2024) to epoch 1023 (26 Aug 2026). It treats validators as the pool from which Alpenglow's Rotor will pick block-propagation relays. Rotor picks relays in proportion to stake, so throughout:

> **A group's share of stake is its expected share of relay picks.**

The report answers four questions:
1. Who are the validators, and how stable is the set?
2. How concentrated is stake?
3. How exposed is the relay pool to failures that hit many validators at once: one country, city, network or client?
4. How reliable are validators, and does stake already favor the reliable ones?

The next deliverable, relay tiers, builds on these answers.

---

## Key findings

1. **The validator set halved:** 1,337 → 681. New validators almost stopped arriving: joins fell from about 34 per epoch at the start to about 4 in the last 60 epochs.
2. **Concentration at the top didn't move.** 18 validators hold a third of stake at both ends of the window, and the effective number of validators is about 100 at both ends. The Gini coefficient fell (0.82 → 0.72) mainly because about 660 small validators left, not because stake spread out.
3. **Stake gathered in fewer places.**
   - Germany went from 20.5% to 29.0% of stake, and Germany plus the Netherlands from 40% to 50%.
   - Frankfurt went from 18.6% to 27.5%.
   - One network, TeraSwitch (ASN 20326), holds 25.7%, and held more than a third in parts of 2026.
   - Each of these is above Alpenglow's 20% bound for malicious stake.
4. **Client diversity rose, then fell back.** The Firedancer family peaked at 29% of stake in November 2025 and is at 13.6% by the end. Agave-based clients hold 86.3%.
5. **Reliability is bunched at the ceiling.** Median vote-credit efficiency is about 0.997 over the window and 0.999 at the end. Differences between validators show up mostly in the bottom 10% and in a few network-wide incidents.
6. **Stake says little about reliability.** The rank correlation between stake and vote-credit efficiency is about 0 (median across epochs 0.01). The weakest 10% of validators hold a median 9.1% of stake. In mid-to-late 2025 they held more than their 10% share.

**What this means for relays:** the case for considering more than stake rests mainly on **independence**: location, network and client concentration. The case from **reliability** is weaker than expected, because almost every validator sits near the top. Section 7 expands on both.

---

## 1. Scope and method

| | |
|---|---|
| **Window** | Epochs 703–1023 (26 Nov 2024 – 28 Aug 2026). 703 is the first epoch with timely vote credits (TVC). 1023 is the last epoch before Trillium's voted-slots count changes meaning (see below), 40 epochs before Votor (Alpenglow) starts at 1064. Ending there keeps every measure meaning the same thing in every epoch. |
| **Unit** | The validator *node*. A node is followed across epochs even when it changes its identity key. Several vote accounts run by one node in the same epoch are merged. |
| **Population** | Validators with at least one leader slot and stake > 0 in the epoch. This matches Trillium's own validator count. Excluded validators hold ≤ 0.025% of stake. |
| **Source** | Trillium's per-validator, per-epoch history (`api.trillium.so`). It is downloaded once and pinned, so the analysis is reproducible. |
| **Weighting** | Reliability is shown both equal-weighted (per validator) and stake-weighted (per expected relay pick). |

**Metrics**
- **Nakamoto coefficient:** the fewest validators whose combined stake reaches 20%, 33.3% or 40%.
- **Effective number:** 1 ÷ the sum of squared stake shares. It's the number of equal-sized validators that would give the same concentration.
- **Vote-credit efficiency:** on-chain epoch credits ÷ the maximum possible (6,912,000). Measures availability and timeliness of voting.
- **Credits per voted slot:** timeliness. 16 means every vote landed on time.
- **Participation:** slots voted on ÷ 432,000.
- **Skip rate:** leader slots in which the validator didn't produce a block.

**Data quality.** Trillium's data has problems in specific epochs, all found and documented in the pipeline's checks. Most affect the voted-slots count, so most hit participation and credits per voted slot:

| Epochs | Problem | Handling |
|---|---|---|
| 869, 949 | Voted slots undercounted by one factor for every validator | Rescaled by that factor |
| 950–962 | Zeroed or unevenly undercounted | Dropped |
| 889, 987 | Most vote data missing | Dropped |
| 1010 | On-chain credits cut short for 84 validators (9.2% of stake) | Efficiency dropped for those rows |

- **Every corrected value keeps its original beside it,** with a note of what was done.
- **On the charts,** an epoch where more than 1% of stake has no usable value is left out of that line and drawn as a hollow marker.
- **Why the window stops at 1023:** from epoch 1024, Trillium's voted-slots count stops tracking voting. It reaches 432,000 (every slot in the epoch) for nearly every validator, although only about 431,700 blocks were produced, and it no longer follows the number of votes cast. Participation and credits per voted slot both depend on it, so the window ends before the change rather than mixing two definitions.
- **What's left out:**
  - participation and credits per voted slot: 34 epochs;
  - efficiency: 1 epoch;
  - stake, location and client charts: none.

---

## 2. The validator set

![Validator count](figures/01_validator_count.png)

- The number of validators with leader slots fell steadily from 1,337 to 681.
- Total stake grew from 386M to 437M SOL over the same period, so the average validator's stake roughly doubled.
- A small group of listed validators (15 at the end) had no leader slots or zero stake. It is set aside throughout.

![Turnover](figures/02_turnover.png)

- **Early on, the set churned heavily:** dozens of validators joined and left every epoch.
- **Since early 2026, turnover is a few per epoch** (about 4 joins and 5 departures), so departures slightly outnumber arrivals.
- **The counts include flicker:** validators that drop below the leader-slot cutoff for an epoch and come back count as both leaving and joining.

![Survivorship](figures/03_survivorship.png)

- **Most early validators are gone:** only 29% of the validators present at epoch 703 are still present at epoch 1023.
- **The final set is fairly old:** 57% of it was already present at the start.
- **Few validators were always there:** only 16% of the 1,980 validators ever seen were present in every epoch. The median validator was present for 129 of the 321 epochs.

**Meaning for relays:** by the end the pool is smaller and settled. A score built from history has to cope with two things: many validators in the history no longer exist, and some in the final set have short histories.

---

## 3. Stake concentration

![Nakamoto coefficients](figures/04_nakamoto.png)

| Share of stake | Validators needed (start → end) | Range over the window |
|---|---|---|
| 20% (Alpenglow's bound for malicious stake) | 8 → 8 | 8–10 |
| 33.3% | 18 → 18 | 18–22 (peak in epochs 799–847, Jun–Sep 2025) |
| 40% (20% malicious + 20% crashed) | 25 → 26 | 24–31 |

- Concentration improved slightly through mid-2025, then went back to where it started.
- The largest single validator holds 3.2% at the start and 3.9% at the end.

![Effective number of validators](figures/05_effective_number.png)

- **The effective number tells the same story:** about 100 at both ends, with a peak of 124 at epoch 847 (Sep 2025).
- **Why the Gini fell anyway** (0.82 → 0.72): Gini is sensitive to the many tiny validators at the bottom, and about 660 of them left. The top of the distribution, which is what matters for relay picks, is unchanged.
- **Caveat:** these figures count validators, not operators. One operator can run several validators (names like "Coinbase 05" suggest this), so concentration by operator is higher than shown here.

---

## 4. Correlated-failure exposure

A relay pool is only as independent as its validators. If many relays share a country, city, network provider or client software, one outage or bug can take all of them out at once. Unknown values never count toward a group.

| Grouping | Largest group at the start (703) | Largest group at the end (1023) | Effective number of groups (start → end) |
|---|---|---|---|
| Country | Germany 20.5% | **Germany 29.0%** | 7.5 → 5.7 |
| Metro | Frankfurt 18.6% | **Frankfurt 27.5%** | 11.0 → 6.3 |
| Network (ASN) | TeraSwitch 23.6% | **TeraSwitch 25.7%** | 9.5 → 9.7 |
| Client family | Agave 99.4% | **Agave 86.3%** | 1.0 → 1.3 |

![Stake by country](figures/06_stake_by_country.png)

- **Germany and the Netherlands together** went from 40% to 50% of stake.
- **Germany peaked at about 34%** in Jan–Feb 2026 (34.3% at epoch 922), when it alone held a third of stake.
- **The United States slipped** from 16.8% to 14.4%, and the United Kingdom from 14.0% to 12.8%.
- **Japan briefly reached 10.4%** around epoch 954 (Apr 2026).
- **Fewer countries:** 36 at the start, 31 at the end.

![Stake by metro](figures/07_stake_by_metro.png)

- **Frankfurt and Amsterdam together** hold 47% of all stake.
- **Fewer metros:** 100 distinct metros at the start, 61 at the end. The effective number fell from 11 to 6.3.
- **Missing metros:** from epoch 1006 (Jul 2026), Trillium stops reporting a metro for validators holding about 6% of stake (light grey band). Country is complete throughout.

![Stake by network](figures/08_stake_by_asn.png)

- **TeraSwitch has been the largest network throughout,** from 23.6% to 25.7% with a peak of 36% at epoch 964 (Apr 2026).
- **Latitude.sh fell** from 18.4% to 13.8%. Allnodes rose from under 1% to 6.2%.
- **Unlike location, the network mix didn't narrow overall:** the effective number of networks went from 9.5 to 9.7.
- **Unverified dips:** TeraSwitch's share drops sharply for single epochs (e.g. 17.8% at epoch 1018). These may be one-epoch labeling glitches and haven't been checked yet.

![Stake by client family](figures/09_stake_by_client_family.png)

- **Firedancer's rise:** the Firedancer family (Firedancer and Frankendancer plus their variants) grew from 0.6% to a **peak of 29% at epoch 879 (Nov 2025)**.
- **The fall back to 13.6%:** this is real migration. Frankendancer stake moved to Jito_BAM and Harmonic, which are Agave-based.
- **Clients at the end:** Jito_BAM 33%, Jito_Labs 29%, Harmonic 21%, Frankendancer 8%, Firedancer 3%.
- **Mapping caveat:** this picture depends on Harmonic and Jito_BAM being counted as Agave, which is how their code lineage was verified.

![Effective number of groups](figures/10_effective_groups.png)

The effective number of groups condenses each stacked chart into one line: how many equal-sized groups would give the same concentration. Lower means more exposed.
- **Location narrowed steadily:** metros 11.0 → 6.3 (low 5.6 at epoch 938), countries 7.5 → 5.7 (low 5.0 at epoch 922). Most of the drop happened between mid-2025 and early 2026.
- **Networks narrowed, then recovered:** 9.5 → a low of 6.6 at epoch 964 (Apr 2026) → 9.7 at the end.
- **Client families:** 1.0 → 1.7 at the Firedancer peak (epoch 879) → 1.3.
- **Two sharp network spikes** (around epoch 913 and epoch 1018, the latter reaching 14.4) are a data glitch, not real diversification. In those epochs about 18 validators (about 7.6% of stake) are relabeled from TeraSwitch to Limestone Networks, and their location jumps with them (for example from the Netherlands to Dallas), then flips back. Section 8 has more.
- **Groups needed for a third of stake:** two metros throughout, and usually two countries or two networks. But a single group sometimes held a third alone: TeraSwitch in 55 epochs from late November 2025 (peak 36% at epoch 964), and Germany in January–February 2026 (peak 34.3% at epoch 922). The underlying tables have these counts.

**Meaning for relays:** independence is where stake-proportional picking is weakest.
- An outage in Frankfurt, or at TeraSwitch, would remove more than a quarter of expected relays. Either one is beyond the 20% Alpenglow tolerates as malicious.
- A Germany-and-Netherlands event would remove about half.
- A bug in Agave-based clients would affect about 86%.

---

## 5. Reliability

![Participation](figures/11_participation.png)

- **Participation rose quickly at the start** (median 0.961 at epoch 703, 0.994 by epoch 800) and stayed near 0.998 after that. The bottom 10% ends at 0.992.
- **The window ends before Trillium's voted-slots count changes at 1024** (Section 1), so this line uses one definition throughout.
- **Gaps** are the dropped problem epochs (Section 1). Hollow markers show epochs where some stake lacked data.

![Credits per voted slot](figures/12_credits_per_voted_slot.png)

- **Timeliness:** most validators earn close to the full 16 credits per vote.
- **Early weakness:** the bottom 10% were noticeably slower early on (about 15.5–15.8 in late 2024).
- **By mid-2026** the bottom 10% sits at about 15.99, so timeliness is also bunched near the ceiling.

![Vote-credit efficiency](figures/13_vote_credit_efficiency.png)

- **Efficiency rose from a median of 0.956 at epoch 703 to about 0.999 at the end.** The bottom 10% rose from 0.913 to 0.998.
- **Network-wide incidents** appear as dips shared by every line. The two largest were epoch 909 (11 Jan 2026, median 0.982) and epoch 1003 (16 Jul 2026, median 0.987).

![Skip rate](figures/14_skip_rate.png)

- **Skip rates fell steeply.** The pooled rate (weighted by leader slots, so roughly by stake) went from 2.6% to 0.06%.
- **Most validators skip nothing:** the share that skipped no slots in an epoch rose from 52% to 96%.
- **Small validators skip more:** the per-validator average is consistently above the pooled rate, with a bump around June–July 2026 (up to 2.2% at epoch 995).

**Meaning for relays:** reliability became very uniform. Ranking validators by average reliability would mostly rank noise near the ceiling. Real differences show up in two places:
- the low tail: which validators land in the bottom 10%;
- incidents: who drops out during network-wide events.

---

## 6. Does stake already favor reliable validators?

![Stake vs reliability](figures/15_stake_vs_reliability.png)

Each epoch, the chart takes the weakest 10% of validators by vote-credit efficiency and shows the share of stake they hold. The dashed line at 10% is "no effect": the weak validators would hold exactly their share of validators. The bold line is a 15-epoch rolling median of the faint per-epoch values.

- **Over the whole window,** the weakest decile holds a median **9.1%** of stake: just under their 10% share of validators.
- **This changed over time:**

  | Period | Weakest 10%'s median share of stake | What it means |
  |---|---|---|
  | Nov 2024 – Mar 2025 (703–760) | 5.7% | Stake favored stronger validators: the weak ones were mostly small |
  | Mar 2025 – Jan 2026 (761–905) | 11.4% | **Weak validators held more than their share** |
  | Jan – Aug 2026 (906–1023) | 8.1% | Slightly favored stronger validators |

- **Rank correlation between stake and efficiency:** about 0 over the window (median 0.01, interquartile range −0.06 to 0.10). Only the early period shows a clear positive link (0.25).

**Conclusion:** stake is at best a weak reliability signal. Over most of the window, picking relays by stake hardly steers away from weak validators, and in 2025 it leaned slightly toward them. That leaves room for a reliability-aware tier to add something. Given Section 5, though, the size of that gain is an open question.

---

## 7. Implications for relay tiers

1. **Independence is the strongest argument for looking beyond stake.** Country, metro and network concentration rose, and single groups exceed 20% at the end of the window. A tier scheme or a selection rule that limits picks per group would directly reduce correlated-failure exposure.
2. **Reliability scoring should target the tail and consistency, not averages.**
   - Since almost every validator is near the ceiling, useful measures are things like: how often a validator falls into the bottom decile, and how it behaves during network-wide incidents.
3. **History length matters.** Only 16% of validators appear in every epoch, and the median validator appears in 129 of 321. Eligibility rules (a minimum number of epochs) will decide who can be scored.
4. **Stake remains the baseline.** Every tier result should be compared against plain stake-proportional picking, which this report shows is neutral on reliability and increasingly concentrated on independence.

---

## 8. Caveats

- **Data source:** all values come from one source (Trillium), checked internally but not against an independent source. Jito's on-chain validator history is noted as a later cross-check.
- **Location:** location is Trillium's IP geolocation of each validator's network address. It shows where the server is, not who runs it. It occasionally glitches: in epochs 913–916 and 1018, about 18 validators (7.6% of stake) flip from TeraSwitch to Limestone Networks and change country, then flip back. This produces the single-epoch dips in Figure 8 and the spikes in Figure 10. These values are left as reported and will be revisited before relay tiers, where they matter more.
- **Validators, not operators:** operator-level concentration is not measured.
- **Client families:** the families follow verified code lineage. Counting Frankendancer as Firedancer, and Harmonic and Jito_BAM as Agave, are judgment calls that affect Section 4.
- **The 18 epochs with missing vote data** (877–935) are left out of the participation and timeliness lines, because the missing validators are mostly large ones. They aren't a random sample.

---

## Appendix

**Reproducing this report**
- Code: the `v3` branch.
- Data: pinned by `data/manifest/trillium.json` (SHA-256 starting `7bf249ab5153`).
- `python -m src.fetch` re-downloads and verifies the data; `python -m src.pipeline` rebuilds every table and figure. The pipeline writes the figures straight into `reports/figures/`, so this report always shows the latest run.

**Where the numbers live**
- Every figure has a matching table in `data/processed/history/tables/`. Headline numbers are in `data/processed/history/summary.json`.
- Data checks are in `data/processed/checks/`.
- Column definitions are in `docs/panel-dictionary.md`.

**Chart revisions (2026-12-03):**
- Figure 4: direct labels instead of a legend that covered a line.
- Figure 10: now the effective number of groups (was: groups needed for a third of stake).
- Figure 15: rolling median and a 10% reference line.

**Window revision (2026-12-04):** the window was shortened from 703–1063 to 703–1023, because Trillium's voted-slots count changes meaning at 1024. Every figure and number was regenerated. The earlier version said participation reached 1.0 for nearly every validator from 1024; that came from the changed count, not from validators.

*Data: Trillium (trillium.so), licensed CC BY 4.0.*
