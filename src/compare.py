"""Stake comparison (deliverable 2, decision #50): how relay-picking rules compare with plain
stake weighting, replayed on the recorded history.

A picking rule turns the validator set into pick probabilities. It changes *who* is picked,
not how validators behave, so a rule can be scored on behavior already recorded:

1. Rolling backtest. At each build epoch the rule is built from the previous COMPARE_LOOKBACK
   epochs only (tiers, stake and usual labels at that time) and scored on the next COMPARE_TEST
   epochs it has not seen. Windows step by COMPARE_TEST and end at the window's last epoch.
2. Replay of real failures: per test epoch, each rule's share of picks on validators that had an
   incident that epoch (worst epochs = correlated failure).
3. Stress test: a full outage of each large metro or network, alone and on top of the 20%
   adversarial stake Alpenglow allows; chance a slice fails (fewer than ROTOR_NEEDED of its
   ROTOR_RELAYS relays correct), with relays drawn by PS-P sampling as in the white paper.

Rules (probabilities over the validators in the population at the build epoch):
    stake        Rotor today: proportional to stake
    exclude_low  stake, with Low-reliability validators removed (bottom share + guardrails)
    cap          stake, with no metro and no network above `cap` of picks (excess spread pro rata)
    exclude_cap  both: the proposed rule
    equal        equal odds (a reference, not a candidate)

Limits: validators do not react to the rule (no gaming), voting and block production stand in
for relaying, and network paths between relays are not modelled.

    python -m src.compare
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.stats import binom

from src import config, features as feat, tiers

RULES = ["stake", "exclude_low", "cap", "exclude_cap", "equal"]
RULE_LABEL = {"stake": "Stake only (Rotor today)", "exclude_low": "Stake, minus Low reliability",
              "cap": "Stake, 20% group cap", "exclude_cap": "Proposed: minus Low + 20% cap",
              "equal": "Equal odds (reference)"}
LATE_CAP = 10.0   # per-epoch lateness ratios are capped here before averaging (a few epochs reach 100×+)


# --- rules -----------------------------------------------------------------------------------------

def cap_groups(p: pd.Series, groups: list[pd.Series], cap: float, tol: float = 1e-9) -> pd.Series:
    """Scale down any group (in any of the groupings) above `cap` of the total to exactly `cap`, and
    spread the excess over validators in no capped group, in proportion to their weight. Repeats until
    no group is above the cap. Unknown labels (NaN) form no group."""
    p = p / p.sum()
    capped = pd.Series(False, index=p.index)
    for _ in range(200):
        over_any = False
        for g in groups:
            share = p.groupby(g).sum()
            over = share[share > cap * (1 + tol)]
            if over.empty:
                continue
            over_any = True
            hit = g.isin(over.index)
            p[hit] *= g[hit].map(cap / over).astype(float)
            capped |= g.isin(share[share >= cap * (1 - tol)].index)
            free = ~capped
            excess = 1 - p.sum()
            p[free] += excess * p[free] / p[free].sum()
        if not over_any:
            break
    return p / p.sum()


def low_mask(sc: pd.DataFrame, cutoff: float) -> pd.Series:
    """Low reliability at a given cutoff: score percentile <= cutoff, or a guardrail. Validators
    without a reliability score (too few epochs) are not excluded."""
    pct = sc["reliability_pct"]
    guard = sc.get("reliability_guardrail", pd.Series("", index=sc.index)).fillna("") != ""
    return ((pct <= cutoff) | (guard & pct.notna())).fillna(False).astype(bool)


def rule_probs(sc: pd.DataFrame, rule: str, low_cutoff: float = 0.20, cap: float = config.COMPARE_CAP) -> pd.Series:
    """Pick probabilities for one rule. sc: one row per validator with stake_sol, location, asn and
    the reliability columns."""
    s = sc["stake_sol"].astype(float).clip(lower=0)
    if rule == "equal":
        p = pd.Series(1.0, index=sc.index)
    elif rule == "stake":
        p = s.copy()
    elif rule in ("exclude_low", "exclude_cap"):
        p = s.where(~low_mask(sc, low_cutoff), 0.0)
    elif rule == "cap":
        p = s.copy()
    else:
        raise ValueError(rule)
    if rule in ("cap", "exclude_cap"):
        p = cap_groups(p, [sc["location"], sc["asn"]], cap)
    return p / p.sum()


def variants() -> list[tuple[str, str, float, float]]:
    """(name, rule, Low cutoff, cap): the five main rules plus the sensitivity variants."""
    cap, low = config.COMPARE_CAP, 0.20
    out = [(r, r, low, cap) for r in RULES]
    for c in config.COMPARE_LOW_CUTOFFS:
        for k in config.COMPARE_CAP_SENSITIVITY:
            name = f"exclude_cap low{c:.0%} cap{k:.0%}"
            if (c, k) != (low, cap):
                out.append((name, "exclude_cap", c, k))
        if c != low:
            out.append((f"exclude_low low{c:.0%}", "exclude_low", c, cap))
    for k in config.COMPARE_CAP_SENSITIVITY:
        if k != cap:
            out.append((f"cap cap{k:.0%}", "cap", low, k))
    return out


# --- snapshots ---------------------------------------------------------------------------------------

def snapshot(panel: pd.DataFrame, first: int, last: int) -> pd.DataFrame:
    """Everything a rule built at the end of `last` may use: validators in the population at `last`,
    their stake then, usual labels over the last epochs, and reliability tiers from first..last."""
    f = feat.node_features(panel, first, last)
    pool = f[f["in_final_pool"]].copy()
    scored = pool[pool["n_epochs"] >= config.TIER_MIN_EPOCHS]
    sc = tiers.assign_tiers(scored.join(tiers.block_scores(scored)))
    cols = ["reliability_score", "reliability_pct", "reliability_tier", "reliability_guardrail",
            "timeliness_score", "timeliness_pct", "timeliness_tier", "exposure"]
    return pool.join(sc[cols])


def group_shares(sc: pd.DataFrame, p: pd.Series) -> dict:
    out = {}
    for name, col in (("metro", "location"), ("network", "asn")):
        q = p.groupby(sc[col]).sum()
        out[f"largest_{name}"] = float(q.max())
        out[f"largest_{name}_group"] = str(q.idxmax())
        out[f"effective_{name}s"] = float(1 / (q / q.sum()).pow(2).sum())
    return out


def large_group_mask(sc: pd.DataFrame) -> pd.Series:
    """Validators whose usual metro or network holds >= 20% of stake at the snapshot."""
    s = sc["stake_sol"] / sc["stake_sol"].sum()
    loc = sc["location"].map(s.groupby(sc["location"]).sum())
    net = sc["asn"].map(s.groupby(sc["asn"]).sum())
    return (loc >= config.EXPOSURE_LINES[1]) | (net >= config.EXPOSURE_LINES[1])


# --- 1 + 2. rolling backtest and failure replay ------------------------------------------------------

def windows() -> list[tuple[int, int, int]]:
    """(build_first, test_first, test_last), stepping back from the window's last epoch."""
    out, t = [], config.EPOCH_LAST - config.COMPARE_TEST + 1
    while t - config.COMPARE_LOOKBACK >= config.EPOCH_FIRST:
        out.append((t - config.COMPARE_LOOKBACK, t, t + config.COMPARE_TEST - 1))
        t -= config.COMPARE_TEST
    return out[::-1]


def score_window(sc: pd.DataFrame, rows: pd.DataFrame, p: pd.Series) -> tuple[dict, pd.DataFrame]:
    """Score pick probabilities p on the test rows (only validators present in each epoch can be
    picked, so p is renormalized per epoch)."""
    r = rows[rows["node_id"].isin(p.index)].copy()
    r["p"] = r["node_id"].map(p)
    r = r[r["p"] > 0]
    r["w"] = r["p"] / r.groupby("epoch")["p"].transform("sum")
    r["late"] = r["rel_late"].clip(upper=LATE_CAP)
    def wmean(v, w):
        ok = v.notna() & (w > 0)
        return float(np.average(v[ok], weights=w[ok])) if ok.any() else np.nan

    per = r.groupby("epoch").apply(lambda x: pd.Series({
        "incident_share": wmean(x["incident"], x["w"]),
        "lateness": wmean(x["late"], x["w"]),
        "skipped_w": (x["w"] * x["skipped_slots"].astype(float)).sum(),
        "expected_w": (x["w"] * x["expected_skips"]).sum(),
    }), include_groups=False)
    s = sc["stake_sol"] / sc["stake_sol"].sum()
    out = {
        "incident_share": float(per["incident_share"].mean()),
        "worst_epoch_incident_share": float(per["incident_share"].max()),
        "skip_ratio": float(per["skipped_w"].sum() / per["expected_w"].sum()),
        "lateness": float(per["lateness"].mean()),          # epochs without lateness data are skipped
        "picks_moved": float(0.5 * (p - s.reindex(p.index).fillna(0)).abs().sum()),
        "low_share": float(p[low_mask(sc, 0.20)].sum()),
        "large_group_share": float(p[large_group_mask(sc)].sum()),
        "excluded_stake": float(s[p.reindex(s.index).fillna(0) == 0].sum()),
        "n_picked": int((p > 0).sum()),
        **group_shares(sc, p),
    }
    return out, per[["incident_share"]]


def backtest(panel: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows_all = feat.epoch_rows(panel, config.EPOCH_FIRST, config.EPOCH_LAST)
    res, rep = [], []
    for bf, tf, tl in windows():
        sc = snapshot(panel, bf, tf - 1)
        rows = rows_all[rows_all["epoch"].between(tf, tl)]
        for name, rule, low, cap in variants():
            p = rule_probs(sc, rule, low, cap)
            m, per = score_window(sc, rows, p)
            res.append({"variant": name, "rule": rule, "low_cutoff": low, "cap": cap,
                        "build_first": bf, "test_first": tf, "test_last": tl, **m})
            rep.append(per.assign(variant=name).reset_index())
    return pd.DataFrame(res), pd.concat(rep, ignore_index=True)


# --- 3. stress test ----------------------------------------------------------------------------------

def psp_counts(p: np.ndarray, member: np.ndarray, slices: int, rng: np.random.Generator) -> np.ndarray:
    """Relays per group in each of `slices` slices, drawn by PS-P (white paper section 3.1) with the
    simple partitioning: validators above 1/Γ of the weight fill floor(ρΓ) bins; the remaining weights,
    in random order, are cut into equal bins and one validator is drawn per bin in proportion to
    weight. member: (groups × validators) 0/1. Returns (slices × groups)."""
    G = config.ROTOR_RELAYS
    fixed = np.floor(p * G + 1e-12)
    resid = p * G - fixed
    k = int(round(G - fixed.sum()))
    base = member @ fixed
    idx = np.flatnonzero(resid > 1e-12)
    rr = resid[idx]
    out = np.empty((slices, member.shape[0]))
    for s in range(slices):
        order = rng.permutation(len(idx))
        cum = np.cumsum(rr[order])
        u = np.arange(k) + rng.random(k)
        pick = idx[order[np.minimum(np.searchsorted(cum, u * cum[-1] / k), len(idx) - 1)]]
        out[s] = base + member[:, pick].sum(axis=1)
    return out


def slice_failure(counts: np.ndarray, q: float, adversary: float) -> float:
    """Chance a slice has fewer than ROTOR_NEEDED correct relays when the group (with counts relays
    per slice and pick share q) is down and an adversary holds `adversary` of all picks outside it."""
    G, need = config.ROTOR_RELAYS, config.ROTOR_NEEDED
    a = min(1.0, adversary / max(1e-12, 1 - q)) if adversary > 0 else 0.0
    n = counts.astype(int)
    fail_needed = G - need + 1 - n          # adversarial relays needed among the rest to break the slice
    prob = np.where(fail_needed <= 0, 1.0, binom.sf(fail_needed - 1, G - n, a))
    return float(prob.mean())


def stress_test(sc: pd.DataFrame, probs: dict[str, pd.Series], rng: np.random.Generator) -> pd.DataFrame:
    s = sc["stake_sol"] / sc["stake_sol"].sum()
    groups = []
    for kind, col in (("metro", "location"), ("network", "asn")):
        share = s.groupby(sc[col]).sum()
        for g, v in share[share >= config.EXPOSURE_LINES[0]].sort_values(ascending=False).items():
            label = g if kind == "metro" else sc.loc[sc["asn"] == g, "asn_label"].dropna().iloc[0]
            groups.append((f"{label} ({kind})", col, g, float(v)))
    member = np.array([(sc[col] == g).to_numpy(float) for _, col, g, _ in groups])
    rows = []
    for name, p in probs.items():
        pv = p.reindex(sc.index).fillna(0).to_numpy()
        counts = psp_counts(pv, member, config.PSP_SLICES, rng)
        for j, (label, _, _, stake_share) in enumerate(groups):
            q = float(member[j] @ pv)
            row = {"variant": name, "group": label, "stake_share": stake_share, "pick_share": q,
                   "mean_relays": float(counts[:, j].mean()), "max_relays": int(counts[:, j].max())}
            for a in (0.0, 0.05, 0.10, 0.15, config.ADVERSARY_SHARE, 0.25):
                row[f"p_fail_adv{int(round(a * 100))}"] = slice_failure(counts[:, j], q, a)
            rows.append(row)
    return pd.DataFrame(rows)


# --- final snapshot (the presented tiers) ---------------------------------------------------------------

def final_snapshot() -> pd.DataFrame:
    """The 670 scored validators at the window's end, with the whole-window tiers the report presents."""
    return pd.read_parquet(config.tiers_dir() / "scores.parquet")


def pick_tables(sc: pd.DataFrame, probs: dict[str, pd.Series]) -> dict:
    s = sc["stake_sol"] / sc["stake_sol"].sum()
    band = pd.cut(sc["stake_sol"], config.STAKE_BANDS_SOL, labels=config.STAKE_BAND_LABELS, right=False)
    out = {}
    for name, p in probs.items():
        out[name] = {
            "reliability_tier": p.groupby(sc["reliability_tier"]).sum().round(4).to_dict(),
            "timeliness_tier": p.groupby(sc["timeliness_tier"]).sum().round(4).to_dict(),
            "exposure": p.groupby(sc["exposure"]).sum().round(4).to_dict(),
            "stake_band": p.groupby(band, observed=False).sum().round(4).to_dict(),
            "picks_moved": round(float(0.5 * (p - s).abs().sum()), 4),
            **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in group_shares(sc, p).items()},
        }
    out["stake_share_by_band"] = s.groupby(band, observed=False).sum().round(4).to_dict()
    out["validators_by_band"] = band.value_counts().reindex(config.STAKE_BAND_LABELS).to_dict()
    return out


def run() -> dict:
    panel = pd.read_parquet(config.panel_path())
    out = config.compare_dir()
    out.mkdir(parents=True, exist_ok=True)
    bt, rep = backtest(panel)
    bt.to_csv(out / "backtest.csv", index=False)
    rep.to_csv(out / "replay.csv", index=False)

    sc = final_snapshot()
    probs = {name: rule_probs(sc, rule, low, cap) for name, rule, low, cap in variants()}
    pd.DataFrame(probs).assign(stake_sol=sc["stake_sol"]).to_parquet(out / "final_picks.parquet")
    st = stress_test(sc, {k: probs[k] for k in [*RULES, "cap cap10%", "exclude_cap low20% cap10%"]},
                     np.random.default_rng(0))
    st.to_csv(out / "stress.csv", index=False)

    main = bt[bt["variant"].isin(RULES)]
    mean = main.groupby("variant").mean(numeric_only=True)
    wins = (main.pivot(index="test_first", columns="variant", values="incident_share")
            .pipe(lambda d: {r: int((d[r] < d["stake"]).sum()) for r in RULES if r != "stake"}))
    summary = {
        "windows": [list(w) for w in windows()],
        "lookback": config.COMPARE_LOOKBACK, "test": config.COMPARE_TEST,
        "rotor": {"relays": config.ROTOR_RELAYS, "needed": config.ROTOR_NEEDED, "adversary": config.ADVERSARY_SHARE},
        "backtest_mean": mean.round(4).to_dict(orient="index"),
        "windows_better_than_stake_on_incidents": wins,
        "sensitivity_mean": bt.groupby("variant").mean(numeric_only=True)[
            ["incident_share", "skip_ratio", "lateness", "picks_moved", "largest_metro", "largest_network"]].round(4).to_dict(orient="index"),
        "final": pick_tables(sc, {k: probs[k] for k in RULES}),
        "stress_adv20": st.pivot(index="group", columns="variant", values="p_fail_adv20").round(5).to_dict(orient="index"),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str) + "\n")
    from src import compare_figures
    compare_figures.run(bt, rep, st, sc, probs)
    print(f"compare: {len(windows())} rolling windows, {len(variants())} rule variants -> {out}")
    return summary


if __name__ == "__main__":
    run()
