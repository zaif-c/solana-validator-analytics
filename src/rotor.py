"""Rotor success under each picking rule, with relays drawn by PS-P partition sampling (decision #55).

Alpenglow white paper v1.2: each slice goes to Γ = 64 relays and needs γ = 32 of them correct
(Table 21, Definition 6); relays are drawn by PS-P (section 6.1, Definition 75). Figure 20 reports the
chance Rotor fails a block (64 slices) when 20%, 30% or 40% of stake has crashed; that is the baseline.

The model is exact for a given set of failed validators F (crashed, down with their group, or
adversarial). For one random partition, PS-P fills floor(ρΓ) bins with each validator above 1/Γ and
draws one validator from each remaining bin, so the number of failed relays is the fixed failed bins
plus a Poisson-binomial count over the remaining bins; its tail is computed exactly (no Monte Carlo
over slices, so probabilities down to 1e-15 resolve). It is averaged over random partitions, then over
random failed sets. Stake-weighted IID sampling is the binomial with the failed sets' pick share.

Also here:
- cap before vs after sampling: the rule caps pick probabilities before PS-P; the alternative samples
  PS-P on stake and replaces a slice's excess relays from an over-cap group afterwards;
- the pool each rule leaves (size, effective number, Nakamoto coefficients of picks) and the
  strategic adversary: one that keeps its validators in good standing and outside capped groups gets
  more than its stake share of picks.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import binom

from src import config

G, NEED = config.ROTOR_RELAYS, config.ROTOR_NEEDED
FAIL_AT = G - NEED + 1          # a slice fails when at least this many of its relays fail (33 of 64)


def block_failure(p_slice):
    """Chance at least one of the block's slices fails, slices independent given the failed set."""
    p = np.clip(np.asarray(p_slice, float), 0, 1)
    return -np.expm1(config.ROTOR_SLICES_PER_BLOCK * np.log1p(-np.minimum(p, 1 - 1e-16)))


def psp_slice_failure(p: np.ndarray, failed: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """P(slice fails) for each row of `failed` (rows × validators, 0/1), one random partition per row.
    p: pick probabilities (sum 1)."""
    fixed = np.floor(p * G + 1e-12)
    resid = np.clip(p * G - fixed, 0, None)
    k = int(round(G - fixed.sum()))
    f0 = failed @ fixed                                   # failed relays in the fixed bins
    keep = np.flatnonzero(resid > 1e-15)
    r = resid[keep]
    fr = failed[:, keep] * r
    rows = failed.shape[0]
    q = np.empty((rows, k))
    bounds = np.arange(1, k + 1, dtype=float) * (r.sum() / k)
    for i in range(rows):                                 # bin failure probabilities for one random order
        o = rng.permutation(len(r))
        cr = np.concatenate([[0.0], np.cumsum(r[o])])
        cf = np.concatenate([[0.0], np.cumsum(fr[i, o])])
        q[i] = np.diff(np.concatenate([[0.0], np.interp(bounds, cr, cf)])) / (r.sum() / k)
    q = np.clip(q, 0, 1)
    dist = np.zeros((rows, k + 1))
    dist[:, 0] = 1.0
    for j in range(k):                                    # Poisson binomial, exact
        dist[:, 1:] = dist[:, 1:] * (1 - q[:, j:j + 1]) + dist[:, :-1] * q[:, j:j + 1]
        dist[:, 0] *= 1 - q[:, j]
    need = (FAIL_AT - f0).astype(int)
    tail = np.cumsum(dist[:, ::-1], axis=1)[:, ::-1]      # tail[:, t] = P(X >= t)
    out = np.where(need <= 0, 1.0, 0.0)
    ok = (need > 0) & (need <= k)
    out[ok] = tail[ok, need[ok]]
    return out


def iid_slice_failure(p: np.ndarray, failed: np.ndarray) -> np.ndarray:
    return binom.sf(FAIL_AT - 1, G, np.clip(failed @ p, 0, 1))


# --- failed sets -------------------------------------------------------------------------------------

def random_stake_set(s: np.ndarray, target: float, rng, allowed: np.ndarray | None = None) -> np.ndarray:
    """Random validators (uniform order) until their stake is closest to `target` of all stake."""
    idx = np.flatnonzero(allowed) if allowed is not None else np.arange(len(s))
    o = idx[rng.permutation(len(idx))]
    cum = np.cumsum(s[o])
    n = int(np.searchsorted(cum, target))
    if n < len(o) and n > 0 and abs(cum[n] - target) < abs(cum[n - 1] - target):
        n += 1
    elif n == 0:
        n = 1
    out = np.zeros(len(s))
    out[o[:n]] = 1
    return out


def strategic_set(s: np.ndarray, p: np.ndarray, target: float, rng, allowed: np.ndarray) -> np.ndarray:
    """An adversary with `target` of stake placed where the rule gives the most picks per unit of stake
    (validators it keeps in good standing, outside capped groups), ties in random order."""
    idx = np.flatnonzero(allowed & (s > 0))
    ratio = p[idx] / s[idx]
    o = idx[np.lexsort((rng.random(len(idx)), -np.round(ratio, 9)))]
    cum = np.cumsum(s[o])
    n = int(np.searchsorted(cum, target))
    if n == 0 or (n < len(o) and abs(cum[n] - target) < abs(cum[n - 1] - target)):
        n += 1                                            # stop as close to the target stake as possible
    out = np.zeros(len(s))
    out[o[:n]] = 1
    return out


def scenario_failure(p: np.ndarray, make_set, rng, n_sets: int = config.ROTOR_FAILED_SETS,
                     n_parts: int = config.ROTOR_PARTITIONS) -> dict:
    """Mean slice and block failure (PS-P and IID) over random failed sets from make_set(rng)."""
    sets = np.array([make_set(rng) for _ in range(n_sets)])
    rows = np.repeat(sets, n_parts, axis=0)
    ps = psp_slice_failure(p, rows, rng).reshape(n_sets, n_parts).mean(axis=1)
    iid = iid_slice_failure(p, sets)
    return {"psp_slice": float(ps.mean()), "psp_block": float(block_failure(ps).mean()),
            "iid_slice": float(iid.mean()), "iid_block": float(block_failure(iid).mean()),
            "failed_pick_share": float((sets @ p).mean()), "failed_pick_share_max": float((sets @ p).max())}


# --- scenarios ---------------------------------------------------------------------------------------

def big_groups(sc: pd.DataFrame, n: int = 3) -> list[tuple[str, np.ndarray]]:
    s = sc["stake_sol"] / sc["stake_sol"].sum()
    out = []
    for kind, col in (("metro", "location"), ("network", "asn")):
        share = s.groupby(sc[col]).sum().sort_values(ascending=False)
        for g in share.index[: n if kind == "metro" else 2]:
            label = g if kind == "metro" else sc.loc[sc["asn"] == g, "asn_label"].dropna().iloc[0]
            out.append((f"{label} ({kind})", (sc[col] == g).to_numpy(float)))
    return out


def rotor_scenarios(sc: pd.DataFrame, probs: dict[str, pd.Series], seed: int = 0) -> pd.DataFrame:
    """Every rule under: random crashes of 20/30/40% of stake (the white paper's Figure 20); the
    outage of each big metro or network, alone, with a 20% adversary placed at random, and with a
    strategic 20% adversary; and a 20% strategic adversary plus 20% random crashes (20 + 20)."""
    s = (sc["stake_sol"] / sc["stake_sol"].sum()).to_numpy()
    a = config.ADVERSARY_SHARE
    rows = []
    for name, pr in probs.items():
        p = pr.reindex(sc.index).fillna(0).to_numpy()
        rng = np.random.default_rng(seed)
        def add(scen, group, make, **kw):
            rows.append({"variant": name, "scenario": scen, "group": group, **scenario_failure(p, make, rng, **kw)})
        for c in config.ROTOR_CRASH_LEVELS:
            add(f"crash{int(c * 100)}", "", lambda r, c=c: random_stake_set(s, c, r))
        add("adv20 strategic", "", lambda r: strategic_set(s, p, a, r, np.ones(len(s), bool)), n_sets=40)
        add("adv20 strategic + crash20", "",
            lambda r: np.maximum(m := strategic_set(s, p, a, r, np.ones(len(s), bool)),
                                 random_stake_set(s, 0.20, r, allowed=m == 0)))
        for label, g in big_groups(sc):
            out = g.astype(bool)
            add("outage", label, lambda r, g=g: g, n_sets=1, n_parts=400)
            add("outage + adv20 random", label, lambda r, g=g, out=out: np.maximum(g, random_stake_set(s, a, r, allowed=~out)))
            add("outage + adv20 strategic", label,
                lambda r, g=g, out=out: np.maximum(g, strategic_set(s, p, a, r, ~out)), n_sets=40)
    return pd.DataFrame(rows)


# --- cap before vs after sampling ----------------------------------------------------------------------

def psp_draw(p: np.ndarray, rng) -> np.ndarray:
    """One PS-P slice: the indices of its Γ relays (simple random partitioning)."""
    fixed = np.floor(p * G + 1e-12).astype(int)
    resid = np.clip(p * G - fixed, 0, None)
    k = G - fixed.sum()
    keep = np.flatnonzero(resid > 1e-15)
    o = keep[rng.permutation(len(keep))]
    cum = np.cumsum(resid[o])
    u = (np.arange(k) + rng.random(k)) * cum[-1] / k
    picks = o[np.minimum(np.searchsorted(cum, u), len(o) - 1)]
    return np.concatenate([np.repeat(np.arange(len(p)), fixed), picks])


def cap_after(relays: np.ndarray, groups: list[np.ndarray], cap: float, p_stake: np.ndarray, rng) -> np.ndarray:
    """Trim each group to floor(cap·Γ) relays in this slice; replace the excess by stake-weighted draws
    from validators outside the over-limit groups."""
    limit = int(np.floor(cap * G + 1e-9))
    relays = relays.copy()
    banned = np.zeros(len(p_stake), bool)
    drop = []
    for g in groups:                       # g: group code per validator (-1 = none)
        codes = g[relays]
        for c in np.unique(codes[codes >= 0]):
            pos = np.flatnonzero(codes == c)
            if len(pos) > limit:
                drop.extend(rng.choice(pos, len(pos) - limit, replace=False))
                banned |= g == c
    if drop:
        w = np.where(banned, 0, p_stake)
        relays[np.array(drop)] = rng.choice(len(p_stake), len(drop), p=w / w.sum())
    return relays


def cap_mechanics(sc: pd.DataFrame, p_stake: pd.Series, p_capped: pd.Series, slices: int = 20_000,
                  seed: int = 1) -> pd.DataFrame:
    """Cap before sampling (PS-P on capped probabilities) vs after (PS-P on stake, then trim), and IID on
    capped probabilities, under the largest group's outage with a random 20% adversary. Reports each
    method's slice failure (Monte Carlo, same failed sets), the mean and spread of the down group's and
    the adversary's relays per slice, and how far each validator's pick rate drifts from the capped
    probabilities it is meant to follow."""
    rng = np.random.default_rng(seed)
    s = (sc["stake_sol"] / sc["stake_sol"].sum()).to_numpy()
    ps, pc = p_stake.reindex(sc.index).fillna(0).to_numpy(), p_capped.reindex(sc.index).fillna(0).to_numpy()
    codes = [pd.factorize(sc[c])[0] for c in ("location", "asn")]
    label, g = big_groups(sc, 1)[0]
    down = g.astype(bool)
    methods = {"PS-P on stake (no cap)": lambda: psp_draw(ps, rng),
               "cap before sampling (PS-P on capped)": lambda: psp_draw(pc, rng),
               "cap after sampling (PS-P on stake, trim)": lambda: cap_after(psp_draw(ps, rng), codes, config.COMPARE_CAP, ps, rng),
               "IID on capped probabilities": lambda: rng.choice(len(pc), G, p=pc)}
    advs = [random_stake_set(s, config.ADVERSARY_SHARE, rng, allowed=~down).astype(bool) for _ in range(slices)]
    rows = []
    for name, draw in methods.items():
        n_down, n_adv, fails, hits = [], [], 0, np.zeros(len(s))
        for i in range(slices):
            r = draw()
            np.add.at(hits, r, 1)
            nd, na = down[r].sum(), advs[i][r].sum()
            n_down.append(nd)
            n_adv.append(na)
            fails += (nd + na) >= FAIL_AT
        rate = hits / (slices * G)
        rows.append({"method": name, "group": label, "slice_failure": fails / slices,
                     "down_relays_mean": float(np.mean(n_down)), "down_relays_sd": float(np.std(n_down)),
                     "adversary_relays_mean": float(np.mean(n_adv)), "adversary_relays_sd": float(np.std(n_adv)),
                     "pick_rate_drift_vs_capped": float(0.5 * np.abs(rate - pc).sum())})
    return pd.DataFrame(rows)


# --- the pool each rule leaves ---------------------------------------------------------------------------

def pool_metrics(sc: pd.DataFrame, probs: dict[str, pd.Series], seed: int = 2) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    s = (sc["stake_sol"] / sc["stake_sol"].sum()).to_numpy()
    rows = []
    for name, pr in probs.items():
        p = pr.reindex(sc.index).fillna(0).to_numpy()
        srt = np.sort(p)[::-1]
        cum = np.cumsum(srt)
        a = config.ADVERSARY_SHARE                        # picks per unit of stake, scaled to exactly 20% of stake
        strat = np.mean([a * (m @ p) / (m @ s) for m in
                         (strategic_set(s, p, a, rng, np.ones(len(s), bool)) for _ in range(50))])
        rand = np.mean([a * (m @ p) / (m @ s) for m in (random_stake_set(s, a, rng) for _ in range(500))])
        rows.append({"variant": name, "validators_picked": int((p > 0).sum()),
                     "stake_excluded": float(s[p == 0].sum()),
                     "effective_validators": float(1 / (p ** 2).sum()),
                     "effective_validators_stake": float(1 / (s ** 2).sum()),
                     **{f"nakamoto_{int(round(x * 100))}": int(np.searchsorted(cum, x) + 1) for x in (0.20, 1 / 3, 0.40)},
                     "fixed_bins": int(np.floor(p * G + 1e-12).sum()),
                     "max_picks_per_stake": float(np.max(np.where(s > 0, p / np.maximum(s, 1e-18), 0))),
                     "adv20_random_pick_share": float(rand),
                     "adv20_strategic_pick_share": float(strat)})
    return pd.DataFrame(rows)
