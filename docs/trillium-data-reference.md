# Trillium data reference (v3)

Notes on Trillium, v3's main data source: what the API provides, what each field means, which epochs carry which fields, and the license.

Sources:
- Trillium's API documentation ([markdown](https://legacy.trillium.so/pages/trillium-api-documentation.md), [HTML](https://legacy.trillium.so/pages/trillium-api-documentation.html)) and [leaderboard guide](https://legacy.trillium.so/pages/LeaderboardGuide.html), read 2026-12-03.
- Our own probes of the API on 2026-12-02/03.

**Data: [Trillium](https://trillium.so)**, licensed CC BY 4.0.

---

## 1. API basics

| Item | Value |
|---|---|
| Base URL | `https://api.trillium.so` |
| Auth | None. No key or registration needed. |
| Coverage | Epoch **552** through the most recently completed epoch. The epoch in progress is never published (that is the paid, keyed "Trillium Live API"). |
| Rate limit | 10 requests/s with a burst of 40, per client IP. Going over returns `429 Too Many Requests` (throttled, not banned). The docs say to stay sequential when walking a range of epochs. |
| Format | Raw JSON with no wrapper: an array or a plain object. |
| Supported endpoints | Only the documented ones. Other paths on trillium.so serve their dashboard and are "not a supported or stable target for scripting". |

### Endpoints

The docs say "there are seven" but list eight.

| Endpoint | Returns | v3 use |
|---|---|---|
| `GET /validator_rewards/<epoch>` | Array, one object per validator for that epoch, about 280 fields | **Main dataset** |
| `GET /validator_rewards/<pubkey>` | That validator's last ≤10 completed epochs, newest first. Accepts the identity *or* the vote account. | Spot checks |
| `GET /epoch_data/<epoch>` | Network-wide totals and averages for one epoch | Consistency checks (stake totals, block counts) and network-level context |
| `GET /ten_epoch_validator_rewards[/<pubkey>]` | Per-validator straight averages over the last 10 epochs | Not used: covers only the latest window |
| `GET /recency_weighted_average_validator_rewards[/<pubkey>]` | The same window, weighted toward recent epochs | Not used in v3; possibly in v4 |
| `GET /ten_epoch_aggregate_data` | Network averages over the last 10 epochs | Not used |
| `GET /network_skip_analysis/<epoch>`, `GET /small_block_analysis/<epoch>` | Per-epoch skip-cause and small-block analysis. Here a "datacenter" is the AS name of the provider, not a physical site. | Possible extension: skip causes |
| `GET /stake_pool_apy_benchmarks`, `GET /everstake_orderflow` | Stake pool and order-flow economics | Not relevant |

Errors: `404 {"error": "Epoch not found"}`, `404 {"error": "Validator not found in the last 10 epochs"}`, and `429`.

### Published data changes

The docs state plainly: **closed epochs are not immutable.** When Trillium finds a calculation bug, they restate the whole history at the same URL, and nothing in the payload records the change. Every endpoint sends `ETag` and `Last-Modified` and honors `If-None-Match` / `If-Modified-Since`.

What this means for us:
- The frozen v3 dataset records, for every epoch file, the `ETag`, the `Last-Modified` date and when we downloaded it. The analysis therefore names exactly which version of Trillium's data it used.
- Updating later uses conditional requests: `304` means unchanged, `200` means a corrected version was published.
- "Frozen" means *we* decide when to refresh. It does not mean the upstream data never changes.

### Corrections Trillium has documented

These are the corrections relevant to v3's epoch range, from their docs:
- **Epochs 552–851, `activated_stake`:** stake moving in or out around the epoch was missed. 1,497 rows confirmed by their stake archive were corrected; **about 510 unconfirmed rows were left as they are**. In those rows, SOL amounts and some APYs may be wrong.
- **Epoch 1000:** `activated_stake` of 341 validators held epoch 1001's stake. Corrected.
- **Epoch 959:** a wrong `epochs_per_year` made every APY 73% too high. Corrected. APY is not used in v3.
- **Epochs 900–1067:** 62 rows where a commission change mid-epoch makes the inflation formula differ. This affects inflation fields only, which v3 doesn't use.
- **Inflation fields for 552–1069** come from a 2026-10-26 restatement that mixes several methods. Not used in v3.

---

## 2. The Votor boundary

From Trillium's docs: mainnet moved to Alpenglow (Votor) at **slot 459,653,000, in epoch 1064**. Epoch 1064 starts at slot 1064 × 432,000 = 459,648,000, so its first **5,000 slots ran TowerBFT**. Trillium's epoch-1064 Votor fields cover only the remaining 427,000 slots.

From epoch 1064:
- Votes are BLS messages sent directly between validators, not transactions.
- `votes_cast`, `mean_vote_latency` and the other TowerBFT vote fields stop.
- `epoch_credits`, `vote_credits_rank` and the credit averages are null. The on-chain value now holds vote-reward lamports, which scale with stake. This matches what our v3 prototype saw: post-Votor "credits per SOL" was mostly noise.
- `vote_cost` includes the Validator Admission Ticket (VAT), 0.8 SOL per epoch.
- New `votor_*` fields come from the vote metrics each staked validator reports about the votes it received from its peers. These are v4 material.

**v3 window: epochs 703–1023 inclusive** (decided 2026-12-03, end moved from 1063 to 1023 on 2026-12-04).
- **End:** `voted_slots` changes meaning at epoch 1024 (see "Problem epochs" below), so v3 stops at 1023 and every field means the same thing throughout. Epochs 1024–1063 are TowerBFT but left out. Epoch 1064 is mixed and its TowerBFT part is tiny; it is v4's first epoch.
- **Start:** epoch 703 is when TVC activated, the first epoch where `avg_credit_per_voted_slot` measures vote timeliness. **All of v3 uses one window and one fixed feature set**, so fields that start after 703 are not used in v3 (see §3).

---

## 3. Fields v3 needs, and when they exist

**Coverage below was checked on 2026-12-03.** We sampled 12 epochs (552, 600, 650, 700, 750, 800, 850, 900, 950, 1000, 1040, 1063), then bisected to find the **exact first epoch** of each field that starts late: the first epoch where more than half of rows have a value. Fields marked 552 are present from Trillium's first epoch. The v3 checks stage will recompute this over all epochs.

**Fields v3 uses** (window 703–1023, one fixed feature set):
- `voted_slots`, `skip_rate` / `leader_slots` / `blocks_produced`, `avg_credit_per_voted_slot`, `vote_credits`
- `activated_stake` (baseline and group shares)
- `country`, `metro`, `asn` / `asn_org` / `provider`, `client_type`
- `identity_pubkey` and `vote_account_pubkey`

Every field below that starts after 703 is **not** a v3 feature. The reasons are in `docs/good-relay-definition.md` §3.

| Field | Meaning (per Trillium unless noted) | First seen populated (sampled) | Notes |
|---|---|---|---|
| `identity_pubkey`, `vote_account_pubkey` | The node's identity key and its vote account | 552 | "Validators have two keys … they are different." |
| `name`, `keybase_username`, `website`, `details` | On-chain validator info | 552 | Self-reported |
| `activated_stake` | Delegated stake | 552 | **Observed in SOL, not lamports**, despite the docs' "amounts are in lamports unless `_sol`" convention: 15,812,363 at 3.77% `stake_percentage` in epoch 900. See the correction notes in §1. |
| `stake_percentage` | Percent of total network stake | 552 | |
| `superminority` | In the smallest set of validators holding ≥33% of stake | 552 | |
| `leader_slots`, `blocks_produced` | Leader slots assigned and blocks produced | 552 | Missing for validators with no leader slots (~2–4% per epoch) |
| `skip_rate` | Percent of assigned leader slots that were skipped (lower is better) | 552 | **A string holding a percent** (`"0.13"` = 0.13%). Check it against 1 − blocks/leader_slots. |
| `epoch_credits` | On-chain TVC-weighted vote credits for the epoch (appendix) | 552 (present in all samples) | The maximum per epoch changes at TVC (epoch 703): 432,000 before, 6,912,000 from 703 on. Normalize within each era, as v2 did. |
| `vote_credits`, `voted_slots`, `vote_credits_rank` | Credits for voting, slots voted on, and rank by credits (lower is better) | **654** (exact) | Same TVC caveat |
| `avg_credit_per_voted_slot` | Credits earned per voted slot | **654** (exact); meaningful as timeliness only from **703** | Under TVC the maximum is 16 per slot, and fewer for late votes, so this **measures vote timeliness** (we saw 15.998 in epoch 900). Before TVC the value is about 1 (median 1.0 at epoch 700; about 16 at epoch 750), so it measures timeliness **only from 703**. |
| `votes_cast` | Votes this validator cast on-chain | **904** (exact) | |
| `mean_vote_latency`, `median_vote_latency`, `max_vote_latency`, `avg_latency_per_voted_slot` | "Number of slots between a block being produced and a validator's vote landing on-chain" | **951** (exact) | **Changes definition at 1038:** from then on only successful vote transactions count. Earlier epochs also counted failed and stale retries, "which read slightly higher". |
| `client_type` | `"Name (code)"`, e.g. `Jito_Labs (1)`, `Frankendancer (2)`, `Agave (3)`, `Firedancer (5)`, `Jito_BAM (6)`, `Harmonic (10)` … | 552 | The validator's own on-chain report (StakeNet ValidatorHistory, copied from gossip). It names the running build, not its software lineage. `Jito_Agave (61)` was retired and folded into `Jito_BAM (6)`. Full code list is in Trillium's HTML docs. |
| `version` | Software version | 552 | Agave and Firedancer use different numbering schemes |
| `ip` | Node IP | 552 | |
| `asn`, `asn_org`, `provider` | Network operator and hosting provider | 552 | `provider` is e.g. Latitude or Equinix. A "datacenter" in Trillium's analyses is the AS name, not a site. |
| `continent`, `country`, `region`, `metro`, `city`, `lat`, `lon`, `location` | Location | 552 | **Trillium doesn't document where its geolocation comes from.** For DoubleZero participants it uses DZ's metro/city/country overrides (data.malbeclabs.com). |
| `is_dz`, `dz_*` | DoubleZero participation and bandwidth | `is_dz` 552 | DZ is recent. `dz_in_bps`/`dz_out_bps` mostly Votor-era, so v4. |
| `sw_uptime`, `sw_vote_success`, `sw_skip_rate_score`, other `sw_*` | Stakewiz's metrics, copied in | **813** (exact) | Trillium's chatbot docs say Stakewiz data runs from 776, but in `validator_rewards` it starts at 813. Stakewiz doesn't publish its definitions; we treat these as context, not core metrics. Also credit Stakewiz. |
| `xshin_raw_*`, `xshin_norm_*`, `xshin_total_score` | Shinobi Performance Pool scoring, each part raw plus normalized to 0–100. Parts: skip / prior / subsequent skip rate, CU, latency (vote latency), LLV (last leader vote timeliness), CV (consensus vote quality), vote inclusion, APY, city/country concentration | **904** (exact) | Trillium's chatbot docs say 774+, but in `validator_rewards` it starts at 904. "Only available for validators with leader slots." Components are only briefly defined. |
| `slot_duration_*` | Time from the start of a slot to the start of the next (ms), attributed to the leader | **904** (exact) | Docs say first epoch 817, but in `validator_rewards` it starts at 904; current attribution basis from 1005. Before 1005, gaps were attributed to the *next* leader, which inflates figures by about one handoff in four. The slot target changes: 400 ms ≤1019, 350 ms 1020–1023, 300 ms 1024–1036, 250 ms 1037+. |
| `slot_duration_ex_handoff_*` | Slot duration excluding the leader handoff | 1003+ (docs) | |
| `shred_span_*` | First shred → last shred of one block (ms) | 1040 (absent at 1000) | Docs say 1003+ (1003–1004 partial). It is **not** slot duration. Timed at Trillium's own node: through Jito ShredStream until 2026-09-06, then DoubleZero's shred feed. The leaderboard guide instead says "Firedancer node observers" for slot duration after 2026-09-05. |
| `slot_duration_is_lagging` | Median slot duration above target × 1.025 | — | The grading basis changed at 904, 1005 and 1040, and published flags are never recomputed. Don't compare across those changes. |
| `_Trillium_Attribution`, `_Trillium_License`, `_Trillium_License_URL` | License keys carried in every object | — | **Must be kept** in any copy we redistribute (see §5) |

**Validator set size over time** (from `/epoch_data` `total_active_validators`, all 512 pre-Votor epochs fetched 2026-12-03). It falls from 1,943 (epoch 552, 2023-12-28) to 658 (epoch 1063, 2026-10-20), a drop of 66%. **No single epoch accounts for most of it.**
- The largest one-epoch drops are 565 (−191, 2024-01-25) and 572 (−102, 2024-02-09).
- Phases:
  - 552–575: −367, the sharpest phase.
  - 575–675: down about 250, with entries along the way.
  - 700–775: roughly flat.
  - **775–900: −443**, the largest steady decline (Apr–Dec 2025).
  - 900–1063: −123, a slow drift.
- Total stake holds at about 370–440M SOL throughout, so the validators leaving were small ones.
- Turnover runs in both directions. Of the vote accounts active at 1063, only 37% existed at 552, 55% at 700, 66% at 775, 89% at 904 and 92% at 951.
- Identity and vote-account counts differ (for example 225 identities vs 251 vote accounts carried over from 552), which confirms that identities rotate.

**Rows per `validator_rewards` epoch:** 1,982 at 552, 1,727 at 600, 1,472 at 650, 1,406 at 700, 1,311 at 750, 1,137 at 800, 954 at 850, 795 at 900, 772 at 950, 719 at 1000, 687 at 1040, 678 at 1063. Trillium's docs say "roughly 700–800 validators per epoch", which is only true of recent epochs.

**Fields we leave alone in v3:** APY, rewards, MEV, fees, Jito/BAM/Rakurai, stake pools and IBRL. These are economics, not relay behavior. They might later explain *why* operators behave as they do.

### Data traps found in samples (probed 2026-12-03)

These come from a probe of the sampled `validator_rewards` files at epochs 700, 750, 775, 800, 850, 900, 904, 951, 1000, 1040 and 1063. Every one of them would cause a silent error if handled naively, like v1's cleaning bugs (wrong dedup key, blanks read as values, wrong era denominator, dead accounts left in).

**Row population.** Rows outnumber `/epoch_data` `total_active_validators` in every epoch: 1,406 vs 1,357 at 700, 719 vs 697 at 1000, 678 vs 658 at 1063.
- The extra rows are validators with **no leader slots**, which have tiny stake (median 20–400 SOL; 16,479 SOL in total at 1063).
- So Trillium's validator count, and the 1,337 → 658 figure in our docs, counts **validators with leader slots**. A panel row count will be higher.
- A few rows have `activated_stake` = 0 (1–5 per epoch).
- Summed `activated_stake` matches `total_active_stake` to within about 0.05%. `stake_percentage` sums to 99.95–100.01.

**Keys.**
- `(epoch, vote_account_pubkey)` was unique in every sample.
- Epoch 1000 has **3 rows with a null `identity_pubkey`**, each with 1 SOL of stake. Grouping by identity would merge them into one fake node.
- Across the samples, **84 vote accounts appear under more than one identity** (up to 3), which is identity rotation. One identity appears under 2 vote accounts. Linking identities and vote accounts gives small groups: the largest is 3 identities and 1 vote account, with no runaway merging.

**Missing vote data.**
- **Epoch 900: 30 rows have null `voted_slots` / `vote_credits` / `avg_credit_per_voted_slot` but full `epoch_credits` (about 6.9M) and normal block production.** These include large validators such as "binance staking". The 21 of them with more than 100k SOL hold **5.5% of stake**.
  - This is missing data, not downtime.
  - Reading null as 0 would mark them as offline. Dropping them silently would bias that epoch's stake-weighted reliability.
- Other epochs have 2–11 null-vote rows. Those are mostly tiny validators with no leader slots.
- **`epoch_credits` vs `vote_credits` (corrected after the full run).** The sample gaps above (median −1 at 900) were missing-vs-present noise. Over all population rows the two are **identical in 703–962** and diverge from **963** (up to 2–5% of the maximum; Spearman 0.29–0.62 in 963–1000). The appendix defines `epoch_credits` as the **on-chain TVC-weighted credits**; `vote_credits` has no stated source and pairs with `voted_slots` (`avg_credit_per_voted_slot` = `vote_credits ÷ voted_slots` to 5e-6). v3 uses `epoch_credits` for efficiency and keeps credits per voted slot on `vote_credits`.

**Sentinel values that aren't null.**
- `provider` = `""` (empty string): 4 rows at 951 and 12 at 1000. These are Cherry and ServeTheWorld ASNs that are labeled elsewhere.
- `client_type` = `"Unknown (null)"`, `"Unknown (21)"`, `"Unknown (71)"`, `"Unknown (231)"`.
- `version` = `"[NULL]"` (297 rows in the full run).

**Labels that vary.**
- **Client codes are reused with different names:**
  - `9` = `Harmonic_Major` (954–1026), renamed `Harmonic_Firedancer` from 1027;
  - `11` = `FD_Harmonic` (924–1026), renamed `Harmonic_Frankendancer` from 1027.

  Map client families by name, not by code. The names seen in the samples are:
  - Jito_Labs, Jito_BAM, Agave, Solana_Labs, Paladin, Harmonic, Harmonic_Major, Rakurai, Raiku;
  - Frankendancer, FrankenBAM, Harmonic_Frankendancer;
  - Firedancer, FireBAM, FD_Harmonic, Harmonic_Firedancer;
  - Unknown.
- **Country:** both `Czech Republic` and `Czechia`.
- **Provider:** case variants such as `Decentra` / `DECENTRA` and `DataBank` / `Databank`.
- **`asn_org`:** 49 ASNs carry more than one label.
  - Punctuation variants, such as `TeraSwitch Networks Inc` and `TeraSwitch Networks Inc.`.
  - Regional labels, such as `SERVERS-COM-AMS` and `-LON`.
  - Different companies on one ASN: 396356 is labeled `Latitude.sh`, `Latitude.sh LTDA` and `Aptum Technologies`.
  - So group by ASN number, not by org text.
- **`metro` is null for 33–35 rows at 1040 and 1063** even where `country` is known. Coverage of location fields shifts over time.

**Location is recorded per epoch, not backfilled.** Of the 420 vote accounts present at both 750 and 1063:
- 317 changed IP, 213 changed country and 212 changed ASN.
- Only 7 changed country without an IP change, which is probably a geolocation-database update.
- So location follows the node's IP over time, and the concentration history reflects real moves rather than today's location applied to the past. Where the geolocation comes from is still undocumented.

### Client families (verified 2026-12-03)

`client_type` names are mapped to one family column. Each lineage was checked two ways:
1. **Public sources:**
   - Paladin is a fork of Jito-Solana and is now reported defunct ([Blockworks](https://blockworks.co/news/inside-solanas-expanding-client-stack), [Solana Compass](https://solanacompass.com/projects/paladin)).
   - Rakurai is a Jito-Solana fork with its own scheduler ([Solana Compass](https://solanacompass.com/projects/rakurai_io)).
   - Harmonic ships an Agave fork (Salsa) and a Firedancer fork (Samba) ([harmonic.gg](https://harmonic.gg/validators)).
   - Raiku's later client is undocumented ([Solana Compass](https://solanacompass.com/projects/raiku)).
2. **The version numbers in the data:** Agave-lineage builds report majors 1–4; Firedancer-lineage builds report 0.x, and from 2026 calendar-style majors (26.8.x–26.10.x for Firedancer, FireBAM and Harmonic_Firedancer).

| Name(s) | Family | Evidence |
|---|---|---|
| Solana_Labs, Agave, Jito_Labs, Jito_BAM, Paladin, Rakurai | Agave | Sources + versions (e.g. Paladin 3,587 Agave-scheme rows vs 37) |
| Harmonic | Agave | Versions: 2,097 Agave-scheme rows vs 45. The Firedancer builds have their own names. |
| Raiku | Agave | Versions: all 25 rows Agave-scheme |
| Firedancer, FireBAM, FD_Harmonic, Harmonic_Firedancer | Firedancer | Names + versions (mostly 0.x) |
| Frankendancer, FrankenBAM, Harmonic_Frankendancer | Firedancer | Built by the Firedancer team; versions 0.x |
| Harmonic_Major | Firedancer | Trillium's earlier name for code 9 (epochs 954–1026); renamed `Harmonic_Firedancer` at 1027 (appendix). Versions `0.1.x`, `26.8.2`. |
| `Unknown (null)`, `Unknown (21)` and other `Unknown (…)` | null | Unknown client |

About 1.25% of population rows (counting 26.x calendar versions as Firedancer) report a version from the other codebase than their client name, for example a `Jito_Labs` row with a `0.x` version. The two fields may be collected at different times. These rows are flagged (`flag_version_family_mismatch`); the family follows the name.

### Problem epochs found in the full window (2026-12-03)

How each is handled is in `panel-dictionary.md` ("Analysis-ready vote metrics") and the report's method section. In short:
- `voted_slots` is wrong network-wide in 869 and 949 (uniform undercount), 950 (zero) and 951–962 (non-uniform undercount).
- **`voted_slots` changes meaning at 1024** (outside the v3 window, which ends at 1023 for this reason). Before 1024 it tracks `votes_cast` (Spearman 0.99 at 1023) and stays near the number of blocks produced. From 1024 it no longer tracks `votes_cast` (−0.15 to 0.19): in 1024–1037, 25–67% of validators report more than 432,000 (up to 432,525), and from 1038, 87–98% report exactly 432,000, although only about 431,500–431,850 blocks were produced. It now counts something other than slots voted on. `avg_credit_per_voted_slot` then reduces to `vote_credits ÷ 432,000`.
- `vote_credits` is unaffected in all of them.
- Vote fields are missing for > 1% of stake in 20 epochs in 877–987, with `epoch_credits` present. 987 is missing for 99.99% of stake.
- `epoch_credits` cut short at 1010 for 84 validators (9.2% of stake): all at efficiency 0.774 while `vote_credits` is normal.

**Checked and fine.**
- `skip_rate` matches `100 × (1 − blocks_produced / leader_slots)` to within 0.05 in all 10,173 rows that have leader slots.
- It's rounded to 2 decimals, so `"0.00"` isn't exactly zero. Compute skip rate from the counts.
- `skip_rate`, `leader_slots` and `blocks_produced` are null together, never 0.
- No credits per voted slot are above 16 except in epoch 951, where all 769 rows are.

---

## 4. Our conventions when using Trillium data

- **The node is the unit of analysis; the vote account links its history.** Trillium has both keys on every row. Identities can rotate, so a node's history is followed through the vote account, with identity changes recorded.
- **Normalize within each period.** Many fields change definition or scale partway through the history:
  - TVC at 703;
  - the slot target at 1020, 1024 and 1037;
  - vote latency's basis at 1038;
  - slot-duration attribution at 1005.

  Compare validators *within an epoch*, for example as percentiles, before comparing across epochs.
- **Prefer `*_per_leader_slot` over `*_per_block`**, per Trillium: per-block rates divide by blocks produced and flatter validators that skip a lot.
- **Treat `null` as unknown, never zero.**
- **Convert string fields** (`skip_rate`, `slot_duration_*`) to numbers.

---

## 5. License and attribution (required)

From Trillium's docs ("Policy, not a request", adopted 2026-09-05): every dataset on `api.trillium.so` is **CC BY 4.0**. We may copy, redistribute, transform and build on it, including commercially, on one condition:

- **Any public use must credit Trillium** with the text **`Data: Trillium`** linked to **<https://trillium.so>**, in the page, product, chart, paper or dataset where the data appears.
- Where a link is impossible (print, an image), **`Data: Trillium (trillium.so)`** satisfies the condition.
- The "Fueled by Trillium" badge is optional.
- Every JSON object carries `_Trillium_Attribution`, `_Trillium_License` and `_Trillium_License_URL`. **Removing the keys or the credit breaches the license.**

How v3 complies:
- Every figure carries the footer `Data: Trillium (trillium.so)`.
- Every report, README and paper section that uses the data credits `Data: Trillium` linked to https://trillium.so.
- The raw files are stored unchanged, keys included.
- Any processed dataset we share (for example the parquet) keeps the three keys: as columns, or as file-level metadata plus a README stating the license.
- `sw_*` fields originate from Stakewiz. We also credit Stakewiz ("Validator metrics: Stakewiz") wherever those fields are used. Stakewiz's own terms are not stated on its API.

---

## 6. Open questions about the data

- **Location sourcing:** where does Trillium's geolocation come from (its own IP lookup? a vendor?), and how often is it refreshed? This matters for the independence dimension.
- **Exact first epochs** for each field. The checks stage will compute these.
- **Vote latency before epoch 1000:** do any epochs before ~1000 carry latency under another field name? If not, timeliness before ~1000 rests on `avg_credit_per_voted_slot` (from 703).
- **The ~510 unconfirmed stake rows** (552–851): can they be identified, so they can be flagged? Their docs don't list them.
