"""Descriptive history before Votor (epochs 703-1023): population-level numbers per epoch.

Reads the panel and the checks, and writes:

    reports/figures/*.png              every figure (each carries "Data: Trillium (trillium.so)"),
                                       used directly by reports/v3-descriptive-history.md
    data/processed/history/tables/     every number behind every figure
    data/processed/history/summary.json  headline numbers, and which flagged epochs each series skipped
    data/processed/history/index.md    list of figures and tables

Population: validators with at least one leader slot in the epoch (decision #24).
Each reliability series is shown equal-weighted and stake-weighted (decision #17).

How flagged data is handled (decisions #23, #29):
- Only the analysis-ready columns are read (participation, credits_per_voted_slot,
  vote_credit_efficiency). The panel has already rescaled, capped or dropped (null)
  problem values there; `<metric>_source` says which. Counts are in summary.json.
- Epoch level: an epoch where > 1% of stake has no usable value for a metric (missing
  or dropped) is left out of that metric's absolute series. It is drawn as a hollow
  marker at the value the remaining rows give, so the gap is visible and not hidden.
- Jump flags only mark points; they may be real events.

    python -m src.history
"""
from __future__ import annotations

import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src import config, metrics, panel as panel_mod  # noqa: E402

# Reference categorical palette (dataviz skill), fixed order, never cycled.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
OTHER = "#b4b4b4"
UNKNOWN = "#e2e2e2"
TEXT = "#191919"
TEXT2 = "#666666"
GRID = "#e6e6e6"
TOP_GROUPS = 6
WIDE_PROBLEM_SHARE = 0.05

RELIABILITY = {
    "participation": "Participation (voted slots ÷ 432,000)",
    "credits_per_voted_slot": "Credits per voted slot (TVC; 16 = always on time)",
    "vote_credit_efficiency": "Vote-credit efficiency (on-chain epoch credits ÷ 6,912,000)",
}
DIM_TITLE = {"country": "Country", "metro": "Metro", "asn": "Network (ASN)", "client_family": "Client family"}


# --- helpers ------------------------------------------------------------------------------
def wquantile(x: np.ndarray, w: np.ndarray, q: float) -> float:
    m = np.isfinite(x) & np.isfinite(w) & (w > 0)
    x, w = x[m], w[m]
    if not len(x):
        return np.nan
    o = np.argsort(x)
    x, w = x[o], w[o]
    c = np.cumsum(w) - 0.5 * w
    return float(np.interp(q * w.sum(), c, x))


def style(ax, ylabel: str = "") -> None:
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bdbdbd")
    ax.tick_params(colors=TEXT2, labelsize=9)
    ax.set_ylabel(ylabel, color=TEXT2, fontsize=9)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))


def epoch_axis(ax, ep: pd.DataFrame) -> None:
    """Secondary x labels: epoch numbers at the top (same axis, so not a dual scale)."""
    top = ax.secondary_xaxis("top", functions=(lambda x: x, lambda x: x))
    marks = [e for e in (703, 800, 900, config.EPOCH_LAST) if e in set(ep["epoch"])]
    pos = [mdates.date2num(ep.set_index("epoch").loc[e, "start_time"]) for e in marks]
    top.set_xticks(pos, [f"epoch {e}" for e in marks])
    top.tick_params(colors=TEXT2, labelsize=8, length=0)
    top.spines["top"].set_visible(False)


def finish(fig, ax, title: str, subtitle: str, path, ep: pd.DataFrame, note: str = "") -> None:
    epoch_axis(ax, ep)
    fig.suptitle(title, x=0.01, y=0.995, ha="left", fontsize=12, color=TEXT, fontweight="bold")
    fig.text(0.01, 0.925, subtitle, ha="left", fontsize=9, color=TEXT2)
    foot = config.CREDIT_LINE + (f"   ·   {note}" if note else "")
    fig.text(0.01, 0.01, foot, ha="left", fontsize=7.5, color=TEXT2)
    fig.tight_layout(rect=(0, 0.035, 1, 0.92))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)


def new_fig(h: float = 4.2):
    fig, ax = plt.subplots(figsize=(10, h))
    return fig, ax


def line(ax, x, y, color, label, lw=2.0, ls="-", alpha=1.0):
    ax.plot(x, y, color=color, lw=lw, ls=ls, label=label, alpha=alpha, solid_capstyle="round")


def direct_label(ax, x, y, text, color=TEXT):
    s = pd.Series(np.asarray(y, dtype=float), index=x).dropna()
    if len(s):
        ax.annotate(text, (s.index[-1], s.iloc[-1]), xytext=(6, 0), textcoords="offset points",
                    va="center", fontsize=8.5, color=color)


def direct_labels(ax, x, items, min_gap: float = 0.06) -> None:
    """Label several lines at their last point, nudging labels apart so they never overlap.
    items: (y series, text, color). min_gap is a fraction of the y-axis range."""
    lo, hi = ax.get_ylim()
    gap = min_gap * (hi - lo)
    pts = []
    for y, text, color in items:
        s = pd.Series(np.asarray(y, dtype=float), index=x).dropna()
        if len(s):
            pts.append([s.iloc[-1], s.iloc[-1], s.index[-1], text, color])
    pts.sort(key=lambda p: p[0])
    for i in range(1, len(pts)):
        pts[i][1] = max(pts[i][1], pts[i - 1][1] + gap)
    for y0, y, xe, text, color in pts:
        ax.annotate(text, (xe, y), xytext=(6, 0), textcoords="offset points", va="center",
                    fontsize=8.5, color=color, fontweight="bold", annotation_clip=False)


# --- 1. the validator set ----------------------------------------------------------------------
def validator_set(df: pd.DataFrame, ep: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    pop = df[df["in_population"]]
    epochs = sorted(ep["epoch"])
    last = epochs[-1]
    present = {e: set(g) for e, g in pop.groupby("epoch")["node_id"]}
    listed = {e: set(g) for e, g in df.groupby("epoch")["node_id"]}
    first_seen = pop.groupby("node_id")["epoch"].min()
    last_seen = pop.groupby("node_id")["epoch"].max()
    survivors = present.get(last, set())
    rows = []
    prev = None
    for e in epochs:
        cur = present.get(e, set())
        r = {"epoch": e, "n_population": len(cur),
             "n_set_aside": len(listed.get(e, set()) - cur),
             "entered_first_time": int(((first_seen == e) & (e != epochs[0])).sum()),
             "left_for_good": int(((last_seen == e) & (e != last)).sum()),
             "share_still_present_at_end": len(cur & survivors) / len(cur) if cur else np.nan,
             "share_of_end_set_present": len(cur & survivors) / len(survivors) if survivors else np.nan}
        if prev is not None:
            r["joined_vs_prev_epoch"] = len(cur - prev)
            r["left_vs_prev_epoch"] = len(prev - cur)
            # of those that left vs the previous epoch, how many are still listed (below the cutoff)
            r["left_but_listed_below_cutoff"] = len((prev - cur) & listed.get(e, set()))
        rows.append(r)
        prev = cur
    t = pd.DataFrame(rows).merge(ep[["epoch", "start_time", "total_active_validators"]], on="epoch")
    epochs_in = pop.groupby("node_id")["epoch"].nunique()
    tenure = {"nodes_ever_in_population": int(len(epochs_in)),
              "median_epochs_in_population": float(epochs_in.median()),
              "share_present_all_epochs": float((epochs_in == len(epochs)).mean()),
              "survivors_at_end": len(survivors),
              "survivors_present_at_start": int(len(survivors & present.get(epochs[0], set())))}
    return t, tenure


def plot_validator_set(t: pd.DataFrame, ep, fd) -> None:
    fig, ax = new_fig()
    x = t["start_time"]
    line(ax, x, t["n_population"], SERIES[0], "Validators with leader slots (v3 population)")
    line(ax, x, t["n_set_aside"], SERIES[1], "Listed but set aside (no leader slots or zero stake)")
    direct_label(ax, x, t["n_population"], f"{int(t['n_population'].iloc[-1])}")
    direct_label(ax, x, t["n_set_aside"], f"{int(t['n_set_aside'].iloc[-1])}")
    ax.set_ylim(0, None)
    style(ax, "validators")
    ax.legend(frameon=False, fontsize=8.5, loc="upper right")
    finish(fig, ax, "The validator set shrank by half before Votor",
           f"Validators per epoch, {t['n_population'].iloc[0]:,} at epoch 703 → {t['n_population'].iloc[-1]:,} at epoch {config.EPOCH_LAST}",
           fd / "01_validator_count.png", ep)

    fig, ax = new_fig()
    w = 1.4
    ax.bar(x, t["joined_vs_prev_epoch"].fillna(0), width=w, color=SERIES[2], label="Joined (vs previous epoch)")
    ax.bar(x, -t["left_vs_prev_epoch"].fillna(0), width=w, color=SERIES[1], label="Left (vs previous epoch)")
    ax.axhline(0, color="#9e9e9e", lw=0.8)
    style(ax, "validators per epoch")
    ax.legend(frameon=False, fontsize=8.5, loc="upper right")
    finish(fig, ax, "Turnover: joins and departures each epoch",
           "Includes validators that drop below the leader-slot cutoff and return; see tables/validator_set.csv",
           fd / "02_turnover.png", ep)

    fig, ax = new_fig()
    line(ax, x, 100 * t["share_of_end_set_present"], SERIES[0], f"Share of the epoch-{config.EPOCH_LAST} set already present")
    line(ax, x, 100 * t["share_still_present_at_end"], SERIES[1], f"Share of this epoch's set still present at {config.EPOCH_LAST}")
    ax.set_ylim(0, 105)
    style(ax, "%")
    ax.legend(frameon=False, fontsize=8.5, loc="lower right")
    finish(fig, ax, "Survivorship: who was there, and who stayed",
           "Node-level, linking identity rotations through the vote account", fd / "03_survivorship.png", ep)


# --- 2. stake concentration ---------------------------------------------------------------------
def stake_concentration(pop: pd.DataFrame, ep: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for e, g in pop.groupby("epoch"):
        s = metrics.summary(g["stake_sol"].to_numpy(), config.STAKE_THRESHOLDS)
        s["epoch"] = e
        rows.append(s)
    return pd.DataFrame(rows).merge(ep[["epoch", "start_time"]], on="epoch")


def plot_stake(t: pd.DataFrame, ep, fd) -> None:
    fig, ax = new_fig()
    x = t["start_time"]
    for i, lab in enumerate(config.STAKE_THRESHOLDS):
        line(ax, x, t[f"nakamoto_{lab}"], SERIES[i], f"Validators needed for {lab} of stake")
    ax.set_ylim(0, t[[f"nakamoto_{lab}" for lab in config.STAKE_THRESHOLDS]].to_numpy().max() * 1.15)
    style(ax, "validators needed")
    direct_labels(ax, x, [(t[f"nakamoto_{lab}"], f"{lab} of stake: {int(t[f'nakamoto_{lab}'].iloc[-1])}", SERIES[i])
                          for i, lab in enumerate(config.STAKE_THRESHOLDS)])
    finish(fig, ax, "How few validators hold 20%, 33.3% and 40% of stake",
           "Nakamoto coefficients per epoch. 20% = Alpenglow's Byzantine bound; 40% = 20% Byzantine + 20% crashed",
           fd / "04_nakamoto.png", ep)

    fig, ax = new_fig()
    line(ax, x, t["effective_n"], SERIES[0], "Effective number of validators (1 / HHI)")
    direct_label(ax, x, t["effective_n"], f"{t['effective_n'].iloc[-1]:.0f}")
    ax.set_ylim(0, None)
    style(ax, "effective validators")
    finish(fig, ax, "Effective number of equal-sized validators",
           f"Gini {t['gini'].iloc[0]:.2f} → {t['gini'].iloc[-1]:.2f}; see tables/stake_concentration.csv",
           fd / "05_effective_number.png", ep)


# --- 3. correlated-failure exposure (groups) --------------------------------------------------------
def group_labels(pop: pd.DataFrame, dim: str) -> pd.Series:
    if dim == "asn":
        lab = pop["asn"].astype("string") + " " + pop["asn_label"].fillna("")
        return lab.str.strip().where(pop["asn"].notna(), None)
    if dim == "client_family":
        return pop[dim].where(~pop[dim].isin(["unmapped", "unverified"]), None)
    return pop[dim]


def group_shares(pop: pd.DataFrame, dim: str) -> pd.DataFrame:
    lab = group_labels(pop, dim).fillna("(unknown)")
    g = pop.assign(_g=lab, _s=pop["stake_sol"].astype(float)).groupby(["epoch", "_g"])["_s"].sum().unstack(fill_value=0.0)
    return g.div(g.sum(axis=1), axis=0)


def group_nakamoto(shares: pd.DataFrame) -> pd.DataFrame:
    """Groups needed to reach each threshold; unknown stake never counts toward a group."""
    known = shares.drop(columns=["(unknown)"], errors="ignore")
    out = {}
    for lab, th in config.STAKE_THRESHOLDS.items():
        def n_for(row):
            c = np.cumsum(np.sort(row.to_numpy())[::-1])
            hit = np.nonzero(c >= th - 1e-12)[0]
            return int(hit[0] + 1) if len(hit) else np.nan
        out[f"groups_for_{lab}"] = known.apply(n_for, axis=1)
    out["top_group"] = known.idxmax(axis=1)
    out["top_group_share"] = known.max(axis=1)
    out["unknown_share"] = shares.get("(unknown)", pd.Series(0.0, index=shares.index))
    out["n_groups"] = (known > 0).sum(axis=1)
    out["effective_groups"] = 1 / (known.div(known.sum(axis=1), axis=0) ** 2).sum(axis=1)
    return pd.DataFrame(out)


def plot_groups(shares: pd.DataFrame, dim: str, ep, fd, idx: int) -> list[str]:
    known = shares.drop(columns=["(unknown)"], errors="ignore")
    top = known.mean().sort_values(ascending=False).head(TOP_GROUPS).index.tolist()
    x = ep.set_index("epoch").loc[shares.index, "start_time"]
    layers = [known[c] for c in top] + [known.drop(columns=top).sum(axis=1),
                                         shares.get("(unknown)", pd.Series(0.0, index=shares.index))]
    labels = top + ["Other", "Unknown"]
    colors = SERIES[:len(top)] + [OTHER, UNKNOWN]
    fig, ax = new_fig(4.8)
    ax.stackplot(x, *[100 * l for l in layers], labels=labels, colors=colors, edgecolor="white", linewidth=0.6)
    ax.set_ylim(0, 100)
    ax.set_xlim(x.iloc[0], x.iloc[-1])
    style(ax, "% of stake")
    ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(1.0, 1.0), reverse=True)
    last = shares.index[-1]
    finish(fig, ax, f"Stake by {DIM_TITLE[dim].lower()}",
           f"Share of stake per epoch; top {len(top)} {DIM_TITLE[dim].lower()} groups over the window. "
           f"At epoch {last}: {top[0]} {100*known.loc[last, top[0]]:.1f}%",
           fd / f"{idx:02d}_stake_by_{dim}.png", ep,
           note="Expected share of Rotor relay picks = share of stake")
    return top


def plot_effective_groups(gn: dict[str, pd.DataFrame], ep, fd, idx: int) -> None:
    """Effective number of groups (1 / sum of squared shares of known stake): how many
    equal-sized groups would give the same concentration. Lower = more concentrated."""
    fig, ax = new_fig()
    items = []
    for i, dim in enumerate(config.GROUP_DIMENSIONS):
        t = gn[dim]
        x = ep.set_index("epoch").loc[t.index, "start_time"]
        line(ax, x, t["effective_groups"], SERIES[i], DIM_TITLE[dim])
        items.append((t["effective_groups"], f"{DIM_TITLE[dim]}: {t['effective_groups'].iloc[-1]:.1f}", SERIES[i]))
    ax.set_ylim(0, max(t["effective_groups"].max() for t in gn.values()) * 1.1)
    style(ax, "effective number of groups")
    direct_labels(ax, x, items)
    finish(fig, ax, "Effective number of countries, metros, networks and client families",
           "How many equal-sized groups would give the same stake concentration (1 ÷ sum of squared shares; "
           "unknown stake excluded). Lower = more exposed",
           fd / f"{idx:02d}_effective_groups.png", ep)


# --- 4. reliability --------------------------------------------------------------------------------
def excluded_epochs(flags: pd.DataFrame) -> dict[str, set[int]]:
    """Epochs where more than 1% of stake has no usable value for a metric (missing, or
    dropped by the panel under decision #29)."""
    out = {m: set(flags.loc[flags["flag"] == f"missing_{m}", "epoch"]) for m in RELIABILITY}
    out["skip_rate"] = set(flags.loc[flags["flag"] == "missing_skip_rate", "epoch"])
    return out


def reliability(pop: pd.DataFrame, ep: pd.DataFrame, excl: dict[str, set[int]], survivors: set[str]) -> tuple[pd.DataFrame, dict]:
    rows = []
    sources = {m: pop[f"{m}_source"].value_counts().to_dict() for m in RELIABILITY}
    for e, g in pop.groupby("epoch"):
        r = {"epoch": e}
        for m in RELIABILITY:
            x, w = g[m].to_numpy(float), g["stake_sol"].to_numpy(float)
            fin = np.isfinite(x)
            r[f"{m}_median"] = float(np.median(x[fin])) if fin.any() else np.nan
            r[f"{m}_p10"] = float(np.quantile(x[fin], 0.10)) if fin.any() else np.nan
            r[f"{m}_median_stakew"] = wquantile(x, w, 0.5)
            r[f"{m}_p10_stakew"] = wquantile(x, w, 0.10)
            sv = g[g["node_id"].isin(survivors)][m].dropna()
            r[f"{m}_median_survivors"] = float(sv.median()) if len(sv) else np.nan
            r[f"{m}_excluded_epoch"] = e in excl[m]
        sk = g["skip_rate"].to_numpy(float)
        r["skip_pooled"] = g["skipped_slots"].sum() / g["leader_slots"].sum()   # leader slots ∝ stake
        r["skip_mean_equal"] = float(np.nanmean(sk))
        r["skip_share_nodes_over_5pct"] = float(np.nanmean(sk > 0.05))
        r["skip_share_stake_over_5pct"] = float(g.loc[g["skip_rate"] > 0.05, "stake_sol"].sum() / g["stake_sol"].sum())
        r["skip_share_nodes_at_zero"] = float(np.nanmean(sk == 0))
        r["skip_rate_excluded_epoch"] = e in excl["skip_rate"]
        rows.append(r)
    t = pd.DataFrame(rows).merge(ep[["epoch", "start_time"]], on="epoch")
    return t, sources


def plot_reliability(t: pd.DataFrame, ep, fd, start_idx: int) -> int:
    idx = start_idx
    x = t["start_time"]
    for m, title in RELIABILITY.items():
        fig, ax = new_fig()
        bad = t[f"{m}_excluded_epoch"].to_numpy()
        series = [("median", "Median, equal-weighted", SERIES[0], "-"),
                  ("p10", "10th percentile, equal-weighted", SERIES[0], ":"),
                  ("median_stakew", "Median, stake-weighted", SERIES[1], "-"),
                  ("p10_stakew", "10th percentile, stake-weighted", SERIES[1], ":")]
        for suf, lab, col, ls in series:
            y = t[f"{m}_{suf}"].to_numpy(float)
            line(ax, x, np.where(bad, np.nan, y), col, lab, ls=ls)
            if bad.any():
                ax.scatter(x[bad], y[bad], s=22, facecolors="none", edgecolors=col, linewidths=1.2, zorder=3)
        inc = np.concatenate([t.loc[~bad, f"{m}_{suf}"].to_numpy(float) for suf, *_ in series])
        if np.isfinite(inc).any():   # every epoch may be excluded (then keep matplotlib's range)
            lo, hi = np.nanmin(inc), np.nanmax(inc)
            pad = 0.08 * (hi - lo or abs(hi) or 1)
            ax.set_ylim(lo - pad, hi + pad)
        style(ax, "")
        ax.legend(frameon=False, fontsize=8.5, loc="lower right")
        excluded = sorted(t.loc[bad, "epoch"].tolist())
        note = (f"Hollow markers: {len(excluded)} flagged epoch{'s' if len(excluded) != 1 else ''} left out of the lines (markers outside the axis range are clipped)"
                if excluded else "")
        finish(fig, ax, title, "Validators with leader slots; analysis-ready values (problem epochs corrected or dropped)",
               fd / f"{idx:02d}_{m}.png", ep, note=note)
        idx += 1

    fig, ax = new_fig()
    line(ax, x, 100 * t["skip_pooled"], SERIES[1], "Pooled (skipped ÷ leader slots; weights ≈ stake)")
    line(ax, x, 100 * t["skip_mean_equal"], SERIES[0], "Mean per validator (equal-weighted)")
    ax.set_ylim(0, None)
    style(ax, "% of leader slots skipped")
    ax.legend(frameon=False, fontsize=8.5, loc="upper right")
    finish(fig, ax, "Skip rate", "Most validators skip nothing in a given epoch; pooled rate is dominated by large validators",
           fd / f"{idx:02d}_skip_rate.png", ep)
    return idx + 1


# --- 5. stake vs reliability ------------------------------------------------------------------------
def stake_vs_reliability(pop: pd.DataFrame, ep: pd.DataFrame, excl: dict[str, set[int]]) -> pd.DataFrame:
    rows = []
    m = "vote_credit_efficiency"
    for e, g in pop.groupby("epoch"):
        g = g[g[m].notna()]
        if len(g) < 20:
            continue
        cut = g[m].quantile(0.10)
        weak = g[m] <= cut
        rows.append({"epoch": e,
                     "share_nodes_bottom_decile": float(weak.mean()),
                     "share_stake_bottom_decile": float(g.loc[weak, "stake_sol"].sum() / g["stake_sol"].sum()),
                     "spearman_stake_efficiency": float(g["stake_sol"].rank().corr(g[m].rank())),
                     "excluded_epoch": e in excl[m]})
    return pd.DataFrame(rows).merge(ep[["epoch", "start_time"]], on="epoch")


def plot_stake_vs_rel(t: pd.DataFrame, ep, fd, idx: int) -> None:
    fig, ax = new_fig()
    x = t["start_time"]
    bad = t["excluded_epoch"].to_numpy()
    y = pd.Series(100 * np.where(bad, np.nan, t["share_stake_bottom_decile"]), index=t.index)
    smooth = y.rolling(15, center=True, min_periods=8).median()
    ax.axhline(10, color=TEXT2, lw=1.2, ls="--")
    ax.annotate("10% = the weakest decile's share of validators", (x.iloc[0], 10), xytext=(0, 5),
                textcoords="offset points", fontsize=8, color=TEXT2)
    line(ax, x, y, SERIES[1], "Each epoch", lw=1.0, alpha=0.3)
    line(ax, x, smooth, SERIES[1], "15-epoch rolling median", lw=2.4)
    ax.set_ylim(0, None)
    style(ax, "% of stake held by the weakest 10%")
    ax.legend(frameon=False, fontsize=8.5, loc="upper right")
    finish(fig, ax, "Does stake weighting avoid weak validators?",
           "Share of stake held by the weakest 10% of validators (by vote-credit efficiency) each epoch",
           fd / f"{idx:02d}_stake_vs_reliability.png", ep,
           note="Below the dashed line = stake-weighted picking favors stronger validators; on it = no effect")


# --- run --------------------------------------------------------------------------------------------
def run() -> dict:
    df, ep = panel_mod.load()
    ec = pd.read_csv(config.checks_dir() / "epoch_checks.csv")
    flags = pd.read_csv(config.checks_dir() / "epoch_flags.csv")
    pop = df[df["in_population"]].copy()
    hd = config.history_dir()
    td, fd = hd / "tables", config.figures_dir()
    td.mkdir(parents=True, exist_ok=True)
    fd.mkdir(parents=True, exist_ok=True)
    for old in fd.glob("*.png"):   # every figure is regenerated; drop renamed or removed ones
        old.unlink()
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 9})

    vs, tenure = validator_set(df, ep)
    vs.to_csv(td / "validator_set.csv", index=False)
    plot_validator_set(vs, ep, fd)
    survivors = set(pop.loc[pop["epoch"] == pop["epoch"].max(), "node_id"])

    sc = stake_concentration(pop, ep)
    sc.to_csv(td / "stake_concentration.csv", index=False)
    plot_stake(sc, ep, fd)

    idx = 6
    gn, tops = {}, {}
    for dim in config.GROUP_DIMENSIONS:
        sh = group_shares(pop, dim)
        sh.to_csv(td / f"stake_share_by_{dim}.csv")
        gn[dim] = group_nakamoto(sh)
        gn[dim].to_csv(td / f"group_concentration_{dim}.csv")
        tops[dim] = plot_groups(sh, dim, ep, fd, idx)
        idx += 1
    plot_effective_groups(gn, ep, fd, idx)
    idx += 1

    excl = excluded_epochs(flags)
    rel, sources = reliability(pop, ep, excl, survivors)
    rel.to_csv(td / "reliability.csv", index=False)
    idx = plot_reliability(rel, ep, fd, idx)

    svr = stake_vs_reliability(pop, ep, excl)
    svr.to_csv(td / "stake_vs_reliability.csv", index=False)
    plot_stake_vs_rel(svr, ep, fd, idx)

    first, last = int(ep["epoch"].min()), int(ep["epoch"].max())
    f, l = sc.iloc[0], sc.iloc[-1]
    summary = {
        "window": [first, last], "n_epochs": int(len(ep)),
        "dates": [str(ep["start_time"].min().date()), str(ep["start_time"].max().date())],
        "population": "validators with >= 1 leader slot and stake > 0 in the epoch (decision #24)",
        "validator_set": {"first": int(vs["n_population"].iloc[0]), "last": int(vs["n_population"].iloc[-1]), **tenure},
        "stake_concentration": {k: {"first": float(f[k]), "last": float(l[k])}
                                for k in ["gini", "effective_n", "top10_share"] + [f"nakamoto_{t}" for t in config.STAKE_THRESHOLDS]},
        "groups_at_last_epoch": {dim: {"top_group": str(gn[dim]["top_group"].iloc[-1]),
                                       "top_group_share": float(gn[dim]["top_group_share"].iloc[-1]),
                                       "groups_for_33.3%": float(gn[dim]["groups_for_33.3%"].iloc[-1]),
                                       "unknown_share": float(gn[dim]["unknown_share"].iloc[-1])}
                                 for dim in config.GROUP_DIMENSIONS},
        "groups_at_first_epoch": {dim: {"top_group": str(gn[dim]["top_group"].iloc[0]),
                                        "top_group_share": float(gn[dim]["top_group_share"].iloc[0]),
                                        "groups_for_33.3%": float(gn[dim]["groups_for_33.3%"].iloc[0])}
                                  for dim in config.GROUP_DIMENSIONS},
        "vote_metric_sources": sources,
        "reliability_epochs_left_out": {m: sorted(int(e) for e in v) for m, v in excl.items()},
        "stake_vs_reliability_median_share_of_stake_in_weakest_decile":
            float(svr.loc[~svr["excluded_epoch"], "share_stake_bottom_decile"].median()),
        "credit": config.CREDIT_MD,
    }
    (hd / "summary.json").write_text(json.dumps(summary, indent=1, default=str) + "\n")
    figs = sorted(p.name for p in fd.glob("*.png"))
    tabs = sorted(p.name for p in td.glob("*.csv"))
    (hd / "index.md").write_text(
        f"# Descriptive history before Votor (epochs {first}–{last})\n\n{config.CREDIT_MD}\n\n"
        "Generated by `python -m src.history`. Numbers: `summary.json` and `tables/`.\n\n## Figures\n\n"
        + "".join(f"- [{n}]({os.path.relpath(fd / n, hd)})\n" for n in figs) + "\n## Tables\n\n"
        + "".join(f"- [{n}](tables/{n})\n" for n in tabs))
    print(f"history: {len(figs)} figures, {len(tabs)} tables -> {hd}")
    return summary


if __name__ == "__main__":
    run()
