"""Figures and a Markdown summary from the analysis outputs.

    python -m src.prototype.report
"""
from __future__ import annotations

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src import metrics
from src.prototype import config  # noqa: E402

TOP_N = 12


def _save(fig, name: str) -> str:
    config.figures_dir().mkdir(parents=True, exist_ok=True)
    path = config.figures_dir() / f"{name}.png"
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path.name


def fig_lorenz(df: pd.DataFrame) -> str:
    pop, cum = metrics.lorenz(df["stake_sol"])
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot(pop, cum, label=f"Stake (Gini {metrics.gini(df['stake_sol']):.2f})")
    ax.plot([0, 1], [0, 1], ls="--", c="grey", lw=1, label="Equal stake")
    ax.set_xlabel("Cumulative share of validators (smallest first)")
    ax.set_ylabel("Cumulative share of stake")
    ax.legend()
    ax.set_title("Stake distribution")
    return _save(fig, "stake_lorenz")


def fig_concentration(dim: str, label: str) -> str:
    tab = pd.read_csv(config.tables_dir() / f"concentration_{dim}.csv").head(TOP_N)
    fig, ax = plt.subplots(figsize=(7, 0.35 * len(tab) + 1.2))
    y = np.arange(len(tab))[::-1]
    ax.barh(y + 0.2, tab["stake_share"], height=0.4, label="Share of stake (= share of relay picks)")
    ax.barh(y - 0.2, tab["count_share"], height=0.4, label="Share of validators", alpha=0.6)
    ax.set_yticks(y, [str(v)[:40] for v in tab[dim]])
    for t, lbl in [(0.2, "20%"), (1 / 3, "33%")]:
        if tab["stake_share"].max() > t * 0.6:
            ax.axvline(t, ls=":", c="red", lw=1)
    ax.set_xlabel("Share")
    ax.set_title(f"Top {len(tab)} by stake: {label}")
    ax.legend(fontsize=8, loc="lower right")
    return _save(fig, f"concentration_{dim}")


def fig_reliability_vs_stake(df: pd.DataFrame) -> str:
    ms = [m for m in config.RELIABILITY_METRICS if df[m].notna().any()]
    fig, axes = plt.subplots(1, len(ms), figsize=(4 * len(ms), 3.6))
    for ax, m in zip(np.atleast_1d(axes), ms):
        d = df[df[m].notna()]
        ax.scatter(d["stake_sol"], d[m], s=8, alpha=0.5, c=np.where(d["delinquent"], "red", "C0"))
        ax.set_xscale("log")
        ax.set_xlabel("Stake (SOL, log)")
        ax.set_title(m)
    fig.suptitle("Reliability vs stake (red = delinquent)")
    return _save(fig, "reliability_vs_stake")


def fig_archetypes(results: dict) -> list[str]:
    arch = results["archetypes"]
    sweep = pd.DataFrame(arch["k_sweep"])
    fig, ax = plt.subplots(figsize=(5, 3.5))
    ax.plot(sweep["k"], sweep["silhouette"], marker="o")
    ax.axvline(arch["k"], ls=":", c="grey")
    ax.set_xlabel("k")
    ax.set_ylabel("Silhouette")
    ax.set_title("K-means silhouette by k")
    names = [_save(fig, "archetypes_k_sweep")]

    lab = pd.read_parquet(config.clusters_path())
    if {"pc1", "pc2"} <= set(lab.columns):
        fig, ax = plt.subplots(figsize=(6, 5))
        for c, g in lab.groupby("cluster"):
            ax.scatter(g["pc1"], g["pc2"], s=10, alpha=0.6, label=f"Cluster {c} (n={len(g)})")
        ax.set_xlabel("PC1")
        ax.set_ylabel("PC2")
        ax.legend(fontsize=8)
        ax.set_title("Validator archetypes (first two PCs)")
        names.append(_save(fig, "archetypes_pca"))
    return names


def _pct(x) -> str:
    return "n/a" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{100 * x:.1f}%"


def markdown(results: dict, checks: dict, figs: dict) -> str:
    s, c, r, a = results["stake"], results["concentration"], results["reliability"], results["archetypes"]
    va, nd = s["vote_accounts"], s["node_identities"]
    lines = [
        f"# Validator set analysis: epoch {results['snapshot_epoch']}",
        "",
        f"Population: {results['population']['staked_vote_accounts']} staked vote accounts, "
        f"{results['population']['total_stake_sol']:,.0f} SOL.",
        "Under stake-weighted relay sampling, a group's share of stake is its expected share of relay picks.",
        "",
        "## Stake",
        "",
        "| | Vote accounts | Node identities |",
        "|---|---|---|",
        f"| Count | {va['n']} | {nd['n']} |",
        f"| Gini | {va['gini']:.3f} | {nd['gini']:.3f} |",
        f"| Effective number (1/HHI) | {va['effective_n']:.1f} | {nd['effective_n']:.1f} |",
        f"| Top-10 share | {_pct(va['top10_share'])} | {_pct(nd['top10_share'])} |",
    ]
    for lbl in config.STAKE_THRESHOLDS:
        lines.append(f"| Fewest to reach {lbl} | {va[f'nakamoto_{lbl}']} | {nd[f'nakamoto_{lbl}']} |")
    lines += ["", f"![]({'figures/' + figs['lorenz']})", "", "## Concentration (correlated-failure exposure)", "",
              "| Dimension | Groups | Largest group | Its stake share | Top-3 share | Effective groups | "
              + " | ".join(f"Groups to {k}" for k in config.STAKE_THRESHOLDS) + " | Unassigned stake |",
              "|---" * (6 + len(config.STAKE_THRESHOLDS) + 1) + "|"]
    for dim, d in c.items():
        lines.append(
            f"| {d['label']} | {d['n_groups']} | {d['top_group']} | {_pct(d['top_group_stake_share'])} | "
            f"{_pct(d['top3_stake_share'])} | {d['effective_groups']:.1f} | "
            + " | ".join(str(d[f"groups_to_{k}"]) for k in config.STAKE_THRESHOLDS)
            + f" | {_pct(d['unassigned_stake_share'])} |"
        )
    lines += [""] + [f"![]({'figures/' + f})" for f in figs["concentration"]]
    lines += ["", "## Reliability", "",
              f"Delinquent: {_pct(r['delinquent']['count_share'])} of validators, "
              f"{_pct(r['delinquent']['stake_share'])} of stake. "
              f"Any issue (delinquent or any underperformance flag): {_pct(r['any_issue']['count_share'])} of validators, "
              f"{_pct(r['any_issue']['stake_share'])} of stake.", "",
              "| Metric | n | Median | Equal-weighted mean | Stake-weighted mean | Spearman vs log stake | Flag | Flagged (validators) | Flagged (stake) |",
              "|---|---|---|---|---|---|---|---|---|"]
    for m, d in r["metrics"].items():
        lines.append(
            f"| {m} | {d['n']} | {d['median']:.4g} | {d['equal_weighted_mean']:.4g} | {d['stake_weighted_mean']:.4g} | "
            f"{d['spearman_vs_log_stake']:+.2f} | {d['underperformance_rule']} | "
            f"{_pct(d['underperforming_count_share'])} | {_pct(d['underperforming_stake_share'])} |"
        )
    lines += ["", f"![]({'figures/' + figs['reliability']})", "", "## Archetypes", "",
              f"Clustered {a['n']} functioning validators; left out {a['excluded_not_functioning']['n']} "
              f"({_pct(a['excluded_not_functioning']['stake_share'])} of stake) that are "
              f"{a['excluded_not_functioning']['rule']}. "
              f"Features: {', '.join(a['features'])}. {a['n_components']} PCs explain "
              f"{_pct(a['cumulative_variance'])}; k={a['k']} ({a['k_chosen_by']}), silhouette {a['silhouette']:.3f}.",
              "Silhouette by k: " + ", ".join(f"{s['k']}: {s['silhouette']:.2f}" for s in a["k_sweep"])
              + ". Values below about 0.3 mean the validators do not form well-separated groups.", ""]
    prof = pd.DataFrame(a["profiles"])
    lines.append(prof.to_markdown(index=False, floatfmt=".3g") if hasattr(prof, "to_markdown") else prof.to_string())
    lines += [""] + [f"![]({'figures/' + f})" for f in figs["archetypes"]]
    j = checks["joins"]
    lines += ["", "## Data notes", "",
              f"- Missing from Stakewiz: {j['missing_stakewiz']} vote accounts ({_pct(j['missing_stakewiz_stake_share'])} of stake).",
              f"- Missing from gossip: {j['missing_gossip']} ({_pct(j['missing_gossip_stake_share'])} of stake).",
              f"- Unknown client: {checks['clients']['unknown_client']}.",
              f"- Nodes running more than one vote account: {checks['identity']['nodes_with_multiple_vote_accounts']}.",
              "- `rel_credits` (vote credits per SOL vs the epoch median, last "
              f"{config.CREDIT_EPOCHS} complete epochs) is not used: its epoch-to-epoch rank correlation is "
              f"{checks['performance']['rel_credits_epoch_to_epoch_spearman']:.2f}, so it is mostly noise after Votor.",
              "- `skip_rate` covers the snapshot's epoch so far; validators with no leader slots have none."]
    return "\n".join(lines) + "\n"


def run() -> str:
    df = pd.read_parquet(config.validators_path())
    df = df[df["stake_sol"] > 0]
    results = json.loads(config.results_path().read_text())
    checks = json.loads(config.checks_path().read_text())
    figs = {
        "lorenz": fig_lorenz(df),
        "concentration": [fig_concentration(d, l) for d, l in config.CONCENTRATION_DIMENSIONS.items()],
        "reliability": fig_reliability_vs_stake(df),
        "archetypes": fig_archetypes(results),
    }
    out = config.processed_dir() / "report.md"
    out.write_text(markdown(results, checks, figs))
    print(f"[report] {out}")
    return str(out)


if __name__ == "__main__":
    run()
