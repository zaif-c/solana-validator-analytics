"""Core static analysis of the staked validator set, as candidate Rotor relays.

Rotor picks relays with probability proportional to stake, so a group's *stake
share* is the share of relay picks it receives on average. Every section below
reports stake-weighted numbers next to equal-weighted (per-validator) numbers to
show what stake weighting does.

Sections:
  stake          how concentrated stake is (vote accounts and node identities)
  concentration  stake by country, city, ASN, provider, data center, client
  reliability    performance metrics, equal- vs stake-weighted, and vs stake size
  archetypes     clustering of validators into behavioral types

    python -m src.prototype.analysis [--refresh]
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

from src import metrics
from src.prototype import config

# Validators flagged as underperforming, per metric: (direction, cutoff).
UNDERPERFORMANCE = {
    "skip_rate": (">", 0.05),     # skipped >5% of leader slots this epoch
    "vote_success": ("<", 99.0),  # Stakewiz vote success, percent
    "uptime": ("<", 99.0),        # Stakewiz uptime, percent
}


def staked(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["stake_sol"] > 0].copy()


# --- Stake -------------------------------------------------------------------
def stake_section(df: pd.DataFrame) -> dict:
    th = config.STAKE_THRESHOLDS
    by_node = df.groupby("node_pubkey")["stake_sol"].sum()
    pop, cum = metrics.lorenz(df["stake_sol"])
    return {
        "vote_accounts": metrics.summary(df["stake_sol"], th),
        "node_identities": metrics.summary(by_node, th),
        "median_stake_sol": float(df["stake_sol"].median()),
        "mean_stake_sol": float(df["stake_sol"].mean()),
        "share_of_validators_holding_half_of_stake": float(
            metrics.nakamoto(df["stake_sol"], 0.5) / len(df)
        ),
        "lorenz_bottom_50pct_share": float(np.interp(0.5, pop, cum)),
    }


# --- Concentration -----------------------------------------------------------
def concentration_section(df: pd.DataFrame) -> tuple[dict, dict[str, pd.DataFrame]]:
    th = config.STAKE_THRESHOLDS
    total = df["stake_sol"].sum()
    out, tables = {}, {}
    for dim, label in config.CONCENTRATION_DIMENSIONS.items():
        tab = metrics.group_table(df, dim)
        tables[dim] = tab
        known = df[df[dim].notna() & (df[dim] != config.UNKNOWN)]
        group_stake = known.groupby(dim)["stake_sol"].sum()
        # Nakamoto over *all* stake: missing/unknown stake is not assigned to any group.
        s = np.sort(group_stake.to_numpy())[::-1] / total
        cum = np.cumsum(s)
        nk = {lbl: (int(np.searchsorted(cum, t - 1e-12) + 1) if cum.size and cum[-1] >= t else None)
              for lbl, t in th.items()}
        top = tab[~tab[dim].isin(["(missing)", config.UNKNOWN])].head(1)
        out[dim] = {
            "label": label,
            "n_groups": int(group_stake.size),
            "unassigned_stake_share": float(1 - group_stake.sum() / total),
            "top_group": None if top.empty else str(top[dim].iat[0]),
            "top_group_stake_share": None if top.empty else float(top["stake_share"].iat[0]),
            "top_group_count_share": None if top.empty else float(top["count_share"].iat[0]),
            "top3_stake_share": float(s[:3].sum()),
            "hhi": metrics.hhi(group_stake),
            "effective_groups": metrics.effective_number(group_stake),
            **{f"groups_to_{k}": v for k, v in nk.items()},
            "largest_group_exceeds": [k for k, t in th.items() if s.size and s[0] >= t],
        }
    return out, tables


# --- Reliability -------------------------------------------------------------
def _flag(df: pd.DataFrame, metric: str) -> pd.Series:
    op, cut = UNDERPERFORMANCE[metric]
    x = df[metric]
    return (x < cut) if op == "<" else (x > cut)


def reliability_section(df: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    w = df["stake_sol"]
    out: dict = {}

    out["delinquent"] = {
        "count_share": float(df["delinquent"].mean()),
        "stake_share": float(w[df["delinquent"]].sum() / w.sum()),
    }

    per_metric = {}
    for m in config.RELIABILITY_METRICS:
        has = df[m].notna()
        x, wx = df.loc[has, m], w[has]
        flag = _flag(df[has], m)
        per_metric[m] = {
            "n": int(has.sum()),
            "median": float(x.median()),
            "equal_weighted_mean": float(x.mean()),
            "stake_weighted_mean": float(np.average(x, weights=wx)),
            "spearman_vs_log_stake": float(df.loc[has, [m, "log_stake"]].corr("spearman").iat[0, 1]),
            "underperformance_rule": " ".join(map(str, UNDERPERFORMANCE[m])),
            "underperforming_count_share": float(flag.mean()),
            "underperforming_stake_share": float(wx[flag].sum() / wx.sum()),
        }
    out["metrics"] = per_metric

    any_flag = pd.concat([_flag(df, m).fillna(False) for m in config.RELIABILITY_METRICS], axis=1).any(axis=1)
    any_flag |= df["delinquent"]
    out["any_issue"] = {
        "count_share": float(any_flag.mean()),
        "stake_share": float(w[any_flag].sum() / w.sum()),
    }

    deciles = pd.qcut(df["stake_sol"].rank(method="first"), 10, labels=[f"D{i}" for i in range(1, 11)])
    by_decile = df.groupby(deciles, observed=True).agg(
        n=("stake_sol", "size"),
        min_stake_sol=("stake_sol", "min"),
        max_stake_sol=("stake_sol", "max"),
        stake_share=("stake_sol", lambda s: s.sum() / w.sum()),
        delinquent_share=("delinquent", "mean"),
        **{f"median_{m}": (m, "median") for m in config.RELIABILITY_METRICS},
    )
    by_decile.index.name = "stake_decile"
    return out, by_decile.reset_index()


# --- Archetypes ----------------------------------------------------------------
def archetype_matrix(df: pd.DataFrame) -> pd.DataFrame:
    X = df[config.ARCHETYPE_FEATURES].copy()
    X["is_jito"] = X["is_jito"].astype("float").fillna(0.0)
    for c in X.columns:
        X[c] = X[c].astype(float).fillna(X[c].astype(float).median())
    return X


def functioning(df: pd.DataFrame) -> pd.Series:
    """Not delinquent and not failing on Stakewiz vote success / uptime (missing counts as OK)."""
    cut = config.ARCHETYPE_MIN_ACTIVITY_PCT
    return ~df["delinquent"] & ~(df["vote_success"] < cut) & ~(df["uptime"] < cut)


def archetypes_section(df_all: pd.DataFrame) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    from sklearn.cluster import KMeans
    from sklearn.decomposition import PCA
    from sklearn.metrics import silhouette_score
    from sklearn.preprocessing import StandardScaler

    ok = functioning(df_all)
    excluded = df_all[~ok]
    df = df_all[ok].copy()
    X = archetype_matrix(df)
    Z = StandardScaler().fit_transform(X.rank(pct=True) if config.ARCHETYPE_SCALING == "rank" else X)
    pca_full = PCA(random_state=config.RANDOM_STATE).fit(Z)
    cumvar = np.cumsum(pca_full.explained_variance_ratio_)
    n_pc = int(np.searchsorted(cumvar, config.PCA_VARIANCE) + 1)
    P = PCA(n_components=n_pc, random_state=config.RANDOM_STATE).fit_transform(Z)

    sweep = []
    for k in config.K_RANGE:
        km = KMeans(n_clusters=k, random_state=config.RANDOM_STATE, n_init=config.N_INIT).fit(P)
        sweep.append({"k": k, "inertia": float(km.inertia_), "silhouette": float(silhouette_score(P, km.labels_))})
    sweep_df = pd.DataFrame(sweep)
    k = config.N_CLUSTERS or int(sweep_df.loc[sweep_df["silhouette"].idxmax(), "k"])
    km = KMeans(n_clusters=k, random_state=config.RANDOM_STATE, n_init=config.N_INIT).fit(P)

    labeled = df[["vote_pubkey", "node_pubkey", "name", "stake_sol", "delinquent", "client_family", "country", "asn"]].copy()
    labeled["cluster"] = km.labels_
    for i in range(min(n_pc, 2)):
        labeled[f"pc{i + 1}"] = P[:, i]

    total = df_all["stake_sol"].sum()
    prof = df.assign(cluster=km.labels_).groupby("cluster").agg(
        n=("stake_sol", "size"),
        stake_share=("stake_sol", lambda s: s.sum() / total),
        delinquent_share=("delinquent", "mean"),
        firedancer_share=("client_family", lambda s: (s == "Firedancer").mean()),
        **{f"median_{f}": (f, "median") for f in config.ARCHETYPE_FEATURES if f != "is_jito"},
        jito_share=("is_jito", lambda s: s.astype("float").mean()),
    ).sort_values("stake_share", ascending=False)

    loadings = pd.DataFrame(
        pca_full.components_[:n_pc].T, index=config.ARCHETYPE_FEATURES,
        columns=[f"PC{i + 1}" for i in range(n_pc)],
    )
    summary = {
        "features": config.ARCHETYPE_FEATURES,
        "scaling": config.ARCHETYPE_SCALING,
        "n": int(len(df)),
        "excluded_not_functioning": {
            "n": int(len(excluded)),
            "stake_share": float(excluded["stake_sol"].sum() / total),
            "rule": f"delinquent, or vote_success/uptime < {config.ARCHETYPE_MIN_ACTIVITY_PCT}%",
        },
        "n_components": n_pc,
        "explained_variance": [float(v) for v in pca_full.explained_variance_ratio_[:n_pc]],
        "cumulative_variance": float(cumvar[n_pc - 1]),
        "k": k,
        "k_chosen_by": "config" if config.N_CLUSTERS else "best silhouette",
        "silhouette": float(sweep_df.loc[sweep_df["k"] == k, "silhouette"].iat[0]),
        "k_sweep": sweep,
        "loadings": loadings.round(4).to_dict(),
        "profiles": prof.round(4).reset_index().to_dict(orient="records"),
    }
    return summary, labeled, prof.reset_index()


# --- Driver --------------------------------------------------------------------
def analyze(validators: pd.DataFrame) -> tuple[dict, dict[str, pd.DataFrame], pd.DataFrame]:
    df = staked(validators)
    results = {
        "snapshot_epoch": int(df["epoch"].iat[0]),
        "population": {"staked_vote_accounts": int(len(df)), "total_stake_sol": float(df["stake_sol"].sum())},
        "stake": stake_section(df),
    }
    conc, conc_tables = concentration_section(df)
    results["concentration"] = conc
    rel, by_decile = reliability_section(df)
    results["reliability"] = rel
    arch, labeled, prof = archetypes_section(df)
    results["archetypes"] = arch

    tables = {f"concentration_{k}": v for k, v in conc_tables.items()}
    tables["reliability_by_stake_decile"] = by_decile
    tables["archetype_profiles"] = prof
    return results, tables, labeled


def run(validators: pd.DataFrame, refresh: bool = False) -> dict:
    out = config.results_path()
    if out.exists() and not refresh:
        print(f"[analysis] cached: {out}")
        return json.loads(out.read_text())
    results, tables, labeled = analyze(validators)
    config.tables_dir().mkdir(parents=True, exist_ok=True)
    for name, t in tables.items():
        t.to_csv(config.tables_dir() / f"{name}.csv", index=False)
    labeled.to_parquet(config.clusters_path(), index=False)
    out.write_text(json.dumps(results, indent=2, default=str))
    print(f"[analysis] results -> {out}; {len(tables)} tables -> {config.tables_dir()}")
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    run(pd.read_parquet(config.validators_path()), a.refresh)


if __name__ == "__main__":
    main()
