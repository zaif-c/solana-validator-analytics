"""Relay scores: one score per block of features (phase 2; decisions #37-#45).

Each score is the equal-weight average of its block's features after a rank -> normal
score transform, oriented so that higher is better (#39). Ranks are taken among the
eligible nodes only, each node counting once (#42). A node gets a score only when it has
every feature in the block; otherwise the score is null and the reason is recorded.

Tiers (decision #43, chosen at the score checkpoint):
- reliability and timeliness: by score percentile, top 20% High, bottom 20% Low, the
  rest Middle. Guardrails force Low reliability: incidents in > 10% of epochs, or the
  skip flag (> 3x the expected skips).

Exposure is a flag, not a score (#45): shares belong to groups (every Frankfurt node has
the same one) and change when other validators move, and shared failure is a property
of the relays picked together, which the stake comparison measures. The flag uses the
larger of the node's usual metro and network sizes: large (>= 20%, Alpenglow's crash
budget), small (both < 5%), medium otherwise. It is marked near the line when the
group's share crosses a line within its range: the usual-label min-max, widened by the
as-reported quartiles.

The stage also writes the checks that show whether each block holds together:
- correlations between a block's features (they should move together);
- the share of the block's variance on its first principal direction, and the
  correlation between the equal-weight score and a first-component-weighted score
  (PCA is a check here, never the weights);
- stability: the score computed on each half of the window, compared;
- correlations between scores, and with stake (the baseline);
- scores by exposure flag (does performance lean toward the crowded groups?);
- survivorship: nodes that left, scored on the same features, vs the final pool.

    python -m src.tiers
"""
from __future__ import annotations

import json
from statistics import NormalDist

import numpy as np
import pandas as pd

from src import config, features as feat

_ND = NormalDist()


def normal_scores(s: pd.Series) -> pd.Series:
    """Rank -> standard normal quantile (average ranks for ties), negated so that a
    lower raw value (better) gives a higher score. Nulls stay null."""
    x = s.dropna()
    r = (x.rank(method="average") - 0.5) / len(x)
    z = pd.Series([-_ND.inv_cdf(v) for v in r], index=x.index)
    return z.reindex(s.index)


def block_scores(f: pd.DataFrame) -> pd.DataFrame:
    """Scores for the nodes in f (ranks within f). Columns: z_<feature>, <block>_score,
    <block>_pct, <block>_missing."""
    out = pd.DataFrame(index=f.index)
    for block, cols in config.BLOCKS.items():
        z = pd.DataFrame({c: normal_scores(f[c]) for c in cols})
        for c in cols:
            out[f"z_{c}"] = z[c]
        complete = z.notna().all(axis=1)
        out[f"{block}_score"] = z.mean(axis=1).where(complete)
        out[f"{block}_pct"] = out[f"{block}_score"].rank(pct=True)
        out[f"{block}_missing"] = z.isna().apply(lambda r: ", ".join(r.index[r]), axis=1)
    return out


TIERS = ["High", "Middle", "Low"]


def assign_tiers(sc: pd.DataFrame) -> pd.DataFrame:
    """Add <block>_tier (High / Middle / Low, null without a score) and the reliability
    guardrail reason. sc needs the block scores and the raw features."""
    lo, hi = config.TIER_PCT_CUTOFFS
    out = sc.copy()
    for block in ("reliability", "timeliness"):
        pct = out[f"{block}_pct"]
        tier = np.select([pct > hi, pct <= lo], ["High", "Low"], default="Middle")
        out[f"{block}_tier"] = pd.Series(tier, index=out.index).where(pct.notna())
    reasons = pd.DataFrame({
        f"incidents in > {config.INCIDENT_GUARDRAIL:.0%} of epochs": out["incident_rate"] > config.INCIDENT_GUARDRAIL,
        f"skips > {config.SKIP_FLAG_RATIO:g}x expected": out["skip_flag"].astype(bool),
    })
    out["reliability_guardrail"] = reasons.apply(lambda r: "; ".join(r.index[r]), axis=1)
    hit = (out["reliability_guardrail"] != "") & out["reliability_tier"].notna()
    out.loc[hit, "reliability_tier"] = "Low"
    out = out.join(exposure_flag(out))
    return out


def _flag(share: pd.Series) -> pd.Series:
    small, big = config.EXPOSURE_LINES
    lo, mid, hi = config.EXPOSURE_FLAGS
    return pd.Series(np.select([share >= big, share < small], [hi, lo], default=mid), index=share.index).where(share.notna())


def exposure_flag(sc: pd.DataFrame) -> pd.DataFrame:
    """exposure (small / medium / large), the group that sets it, and whether it is near
    a line. Needs the location_ and network_ share columns from features (#45)."""
    shares = sc[["location_share", "network_share"]]
    largest = shares.max(axis=1, skipna=False)
    which = np.where(sc["location_share"] >= sc["network_share"], "location", "network")
    group = np.where(which == "location", sc["location"].astype(str) + " (" + sc["location_level"].astype(str) + ")",
                     sc["asn_label"].astype(str) + " (network)")
    lows = [sc[[f"{g}_share{s}" for g in ("location", "network")]].max(axis=1, skipna=False) for s in ("_min", "_reported_p25")]
    highs = [sc[[f"{g}_share{s}" for g in ("location", "network")]].max(axis=1, skipna=False) for s in ("_max", "_reported_p75")]
    lo, hi = pd.concat(lows, axis=1).min(axis=1), pd.concat(highs, axis=1).max(axis=1)
    near = pd.Series(False, index=sc.index)
    for line in config.EXPOSURE_LINES:
        near |= (lo < line) & (hi >= line)
    return pd.DataFrame({
        "exposure": _flag(largest),
        "exposure_share": largest,
        "exposure_group": pd.Series(group, index=sc.index).where(largest.notna()),
        "exposure_near_line": near.where(largest.notna()),
    })


def _counts(col: pd.Series, stake: pd.Series, levels) -> dict:
    return {k: {"nodes": int((col == k).sum()), "stake_share": round(float(stake[col == k].sum()), 4)} for k in levels}


def tier_table(sc: pd.DataFrame) -> dict:
    """Per score: nodes and share of stake in each tier; and the same for the exposure flag."""
    res = {block: _counts(sc[f"{block}_tier"], sc["stake_share"], TIERS) for block in config.BLOCKS}
    res["exposure_flag"] = _counts(sc["exposure"], sc["stake_share"], reversed(config.EXPOSURE_FLAGS))
    return res


def exposure_groups_table(sc: pd.DataFrame) -> dict:
    """Groups holding >= the small line of stake: size (usual labels) and its ranges."""
    res = {}
    for name, col in (("location", "location"), ("network", "asn")):
        g = sc.groupby(col).agg(label=("asn_label", "first"), nodes=(col, "size"), share=(f"{name}_share", "first"),
                                share_min=(f"{name}_share_min", "first"), share_max=(f"{name}_share_max", "first"),
                                reported_p25=(f"{name}_share_reported_p25", "first"),
                                reported_p75=(f"{name}_share_reported_p75", "first"))
        lo, hi = g[["share_min", "reported_p25"]].min(axis=1), g[["share_max", "reported_p75"]].max(axis=1)
        g["near_line"] = np.logical_or.reduce([(lo < line) & (hi >= line) for line in config.EXPOSURE_LINES])
        g = g[g["share"] >= config.EXPOSURE_LINES[0]].sort_values("share", ascending=False)
        key = (lambda k, row: k) if name == "location" else (lambda k, row: f"{row['label']} (AS{int(k)})")
        res[name] = {key(k, row): {c: (int(v) if c == "nodes" else bool(v) if c == "near_line" else round(float(v), 4)) for c, v in row.items() if c != "label"}
                     for k, row in g.iterrows()}
    return res


def scores_by_exposure(sc: pd.DataFrame) -> dict:
    """Median score percentile per exposure flag (0.5 = the middle of all eligible nodes)."""
    return {b: {k: round(float(sc.loc[sc["exposure"] == k, f"{b}_pct"].median()), 3)
                for k in reversed(config.EXPOSURE_FLAGS)} for b in config.BLOCKS}


def _spearman(a: pd.Series, b: pd.Series) -> float | None:
    m = a.notna() & b.notna()
    return round(float(a[m].corr(b[m], method="spearman")), 3) if m.sum() > 2 else None


def coherence(f: pd.DataFrame, s: pd.DataFrame) -> dict:
    """Per block: feature correlations, first-component share and weights, and how the
    equal-weight score compares with a first-component-weighted one."""
    res = {}
    for block, cols in config.BLOCKS.items():
        z = s[[f"z_{c}" for c in cols]].dropna()
        entry = {"features": cols, "n_nodes": int(len(z))}
        if len(cols) > 1:
            entry["spearman"] = {f"{a} ~ {b}": _spearman(f[a], f[b]) for i, a in enumerate(cols) for b in cols[i + 1:]}
            corr = np.corrcoef(z.values, rowvar=False)
            vals, vecs = np.linalg.eigh(corr)
            v = vecs[:, -1] * np.sign(vecs[:, -1].sum())
            entry["first_component_share"] = round(float(vals[-1] / vals.sum()), 3)
            entry["first_component_weights"] = dict(zip(cols, np.round(v, 3).tolist()))
            pc = pd.Series(z.values @ v, index=z.index)
            entry["equal_weight_vs_first_component"] = _spearman(z.mean(axis=1), pc)
        res[block] = entry
    return res


def half_window_stability(panel: pd.DataFrame, eligible: pd.Index) -> dict:
    """Score each half of the window separately and compare, for eligible nodes with enough epochs in both halves."""
    mid = (config.EPOCH_FIRST + config.EPOCH_LAST) // 2
    halves = [feat.node_features(panel, config.EPOCH_FIRST, mid), feat.node_features(panel, mid + 1, config.EPOCH_LAST)]
    res = {"halves": [[config.EPOCH_FIRST, mid], [mid + 1, config.EPOCH_LAST]]}
    scored = []
    for h in halves:
        h = h[h.index.isin(eligible)]
        scored.append(block_scores(h))
    for block in config.BLOCKS:
        a, b = scored[0][f"{block}_score"], scored[1][f"{block}_score"]
        common = a.dropna().index.intersection(b.dropna().index)
        res[block] = {"spearman": _spearman(a[common], b[common]), "n_nodes": int(len(common))}
        for c in config.BLOCKS[block]:
            res[block][c] = _spearman(halves[0][c].reindex(common), halves[1][c].reindex(common))
    return res


def survivorship(f: pd.DataFrame) -> dict:
    """Nodes with enough history, final pool vs those that left, scored together."""
    pool = f[f["n_epochs"] >= config.TIER_MIN_EPOCHS]
    s = block_scores(pool)
    res = {}
    for block in ("reliability", "timeliness"):
        sc = s[f"{block}_score"]
        res[block] = {
            "median_score_final_pool": round(float(sc[pool["in_final_pool"]].median()), 3),
            "median_score_left": round(float(sc[~pool["in_final_pool"]].median()), 3),
            "n_final_pool": int(sc[pool["in_final_pool"]].notna().sum()),
            "n_left": int(sc[~pool["in_final_pool"]].notna().sum()),
        }
    return res


def run() -> pd.DataFrame:
    panel = pd.read_parquet(config.panel_path())
    f = pd.read_parquet(config.features_path())
    e = f[f["eligible"]]
    s = block_scores(e)
    scores = assign_tiers(e.join(s))
    out = config.tiers_dir()
    out.mkdir(parents=True, exist_ok=True)
    scores.to_parquet(out / "scores.parquet")

    names = [f"{b}_score" for b in config.BLOCKS]
    summary = {
        "window": [config.EPOCH_FIRST, config.EPOCH_LAST],
        "settings": {"min_epochs": config.TIER_MIN_EPOCHS, "incident_multiple": config.INCIDENT_MULTIPLE,
                     "incident_min_loss": config.INCIDENT_MIN_LOSS, "skip_prior_expected": config.SKIP_PRIOR_EXPECTED,
                     "skip_flag_ratio": config.SKIP_FLAG_RATIO, "blocks": config.BLOCKS},
        "eligibility": f["eligibility"].value_counts().to_dict(),
        "scored": {b: int(scores[f"{b}_score"].notna().sum()) for b in config.BLOCKS},
        "missing_feature_nodes": {b: scores.loc[scores[f"{b}_missing"] != "", f"{b}_missing"].value_counts().to_dict()
                                  for b in config.BLOCKS},
        "skip_flagged": int(scores["skip_flag"].sum()),
        "tiers": tier_table(scores),
        "reliability_guardrail": scores.loc[scores["reliability_guardrail"] != "", "reliability_guardrail"].value_counts().to_dict(),
        "settings_tiers": {"pct_cutoffs": config.TIER_PCT_CUTOFFS, "incident_guardrail": config.INCIDENT_GUARDRAIL,
                           "exposure_lines": config.EXPOSURE_LINES, "exposure_epochs": config.EXPOSURE_EPOCHS},
        "exposure": {"unknown": int(scores["exposure"].isna().sum()),
                     "near_line": int(scores["exposure_near_line"].fillna(False).astype(bool).sum()),
                     "groups": exposure_groups_table(scores)},
        "scores_by_exposure": scores_by_exposure(scores),
        "coherence": coherence(e, s),
        "half_window_stability": half_window_stability(panel, e.index),
        "score_correlations": {f"{a} ~ {b}": _spearman(scores[a], scores[b])
                               for i, a in enumerate(names) for b in names[i + 1:]},
        "spearman_with_stake": {n: _spearman(scores[n], scores["stake_sol"]) for n in names},
        "survivorship": survivorship(f),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str) + "\n")
    print(f"tiers: scores for {len(scores):,} eligible nodes "
          f"({', '.join(f'{b} {v}' for b, v in summary['scored'].items())}) -> {out}")
    return scores


if __name__ == "__main__":
    run()
