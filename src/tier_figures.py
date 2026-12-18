"""Figures for the relay scores and tiers (deliverable 2), for the report and presentation.

Writes reports/figures/tiers/*.png and data/processed/tiers/robustness.json.

Layers shown, and why both versions exist:
- raw features (incident rate, skip ratio, lateness): their natural shape;
- scores (the average of rank -> normal scores): the scale the analysis uses; its shape
  is partly set by the rank transform (timeliness is exactly normal by construction);
- percentiles (rank of the score, 0-1): uniform by construction; what the tiers cut.

    python -m src.tier_figures
"""
from __future__ import annotations

import json
import re
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src import config, features as feat, tiers  # noqa: E402
from src.history import GRID, OTHER, SERIES, TEXT, TEXT2  # noqa: E402

TIER_C = {"High": SERIES[0], "Middle": "#c9c9c9", "Low": SERIES[1]}
FLAG_C = {"small": SERIES[0], "medium": "#c9c9c9", "large": SERIES[1]}
ORDER = ["Low", "Middle", "High"]
RNG = np.random.default_rng(0)


# --- helpers -----------------------------------------------------------------------------------

def out_dir():
    return config.figures_dir() / "tiers"


def style(ax, xlabel="", ylabel="", grid="y"):
    if grid:
        ax.grid(axis=grid, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bdbdbd")
    ax.tick_params(colors=TEXT2, labelsize=8.5)
    ax.set_xlabel(xlabel, color=TEXT2, fontsize=9)
    ax.set_ylabel(ylabel, color=TEXT2, fontsize=9)


def panel_title(ax, text):
    ax.set_title(text, loc="left", fontsize=10, color=TEXT, fontweight="bold", pad=8)


def finish(fig, name, title, subtitle, note="", folder=None):
    fig.suptitle(title, x=0.01, y=0.995, ha="left", fontsize=12.5, color=TEXT, fontweight="bold")
    width = int(fig.get_figwidth() * 14)
    fig.text(0.01, 0.94, textwrap.fill(subtitle, width), ha="left", va="top", fontsize=9, color=TEXT2, linespacing=1.4)
    foot = f"Epochs {config.EPOCH_FIRST}-{config.EPOCH_LAST}. " + config.CREDIT_LINE + (f"   ·   {note}" if note else "")
    fig.text(0.01, 0.008, foot, ha="left", fontsize=7.5, color=TEXT2)
    fig.tight_layout(rect=(0, 0.03, 1, 0.9))
    folder = folder or out_dir()
    folder.mkdir(parents=True, exist_ok=True)
    fig.savefig(folder / name, dpi=150, facecolor="white")
    plt.close(fig)


def stacked_hist(ax, values, groups, bins, colors, order, logx=False):
    data = [values[groups == g].dropna() for g in order]
    ax.hist(data, bins=bins, stacked=True, color=[colors[g] for g in order], edgecolor="white",
            linewidth=0.6, label=order)
    if logx:
        ax.set_xscale("log")


def fit_line(ax, x, y, logx=False, logy=False, sizes=None, color=SERIES[0], where="upper left"):
    """Scatter with an OLS line fitted on the plotted scale; Spearman (rank) and Pearson
    (plotted scale) in the corner."""
    m = x.notna() & y.notna()
    x, y = x[m].astype(float), y[m].astype(float)
    if sizes is not None:
        sizes = sizes[m]
    ax.scatter(x, y, s=12 if sizes is None else sizes, color=color, alpha=0.4, edgecolor="white", linewidth=0.4)
    tx = np.log10(x) if logx else x
    ty = np.log10(y) if logy else y
    ok = np.isfinite(tx) & np.isfinite(ty)
    b, a = np.polyfit(tx[ok], ty[ok], 1)
    gx = np.linspace(tx[ok].min(), tx[ok].max(), 100)
    gy = a + b * gx
    keep = (gy >= ty[ok].min()) & (gy <= ty[ok].max())
    gx, gy = gx[keep], gy[keep]
    ax.plot(10 ** gx if logx else gx, 10 ** gy if logy else gy, color=TEXT, lw=1.6)
    if logx:
        ax.set_xscale("log")
        times_axis(ax, "x")
    if logy:
        ax.set_yscale("log")
        times_axis(ax, "y")
    rho = x.corr(y, method="spearman")
    r = np.corrcoef(tx[ok], ty[ok])[0, 1]
    pos = {"upper left": (0.02, 0.97, "left", "top"), "upper right": (0.98, 0.97, "right", "top"),
           "lower right": (0.98, 0.03, "right", "bottom")}[where]
    ax.text(pos[0], pos[1], f"Spearman ρ = {rho:.2f}\nPearson r = {r:.2f}{' (log scale)' if (logx or logy) else ''}\n"
            f"n = {ok.sum()}", transform=ax.transAxes, ha=pos[2], va=pos[3], fontsize=8.5, color=TEXT,
            bbox=dict(boxstyle="round,pad=0.35", facecolor="white", edgecolor=GRID))
    return rho, r


def times_axis(ax, which="x"):
    """Label a log axis as multiples: 0.1×, 1×, 10×."""
    from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter
    axis = ax.xaxis if which == "x" else ax.yaxis
    axis.set_major_locator(LogLocator(base=10, subs=(1, 3)))
    axis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}×"))
    axis.set_minor_formatter(NullFormatter())


def pct(s):
    return s.rank(pct=True)


def legend(ax, **kw):
    kw.setdefault("fontsize", 8.5)
    ax.legend(frameon=False, **kw)


# --- 1. score distributions ---------------------------------------------------------------------

def score_distributions(s):
    for i, (block, raw) in enumerate((("reliability", None), ("timeliness", "lateness")), start=1):
        ncols = 3 if raw else 2
        fig, ax = plt.subplots(1, ncols, figsize=(5.2 * ncols, 4.3))
        t = s[f"{block}_tier"]
        stacked_hist(ax[0], s[f"{block}_pct"], t, np.arange(0, 1.0001, 0.05), TIER_C, ORDER)
        panel_title(ax[0], "Percentile (what the tiers cut)")
        style(ax[0], "percentile among the 670 validators (higher = better)", "validators")
        ax[0].set_ylim(0, 48)
        ax[0].text(0.5, 0.97, "Uniform by construction: each 5% bin holds ~33 validators",
                   transform=ax[0].transAxes, ha="center", va="top", fontsize=8, color=TEXT2)
        sc = s[f"{block}_score"]
        stacked_hist(ax[1], sc, t, np.arange(-3.4, 3.41, 0.2), TIER_C, ORDER)
        ax[1].set_ylim(0, ax[1].get_ylim()[1] * 1.15)
        panel_title(ax[1], "Score (what the analysis uses)")
        style(ax[1], "score (0 = middle; higher = better)", "validators")
        ax[1].text(0.02, 0.97, f"mean {sc.mean():.2f}, sd {sc.std():.2f}\nskew {sc.skew():.2f}\nrange {sc.min():.1f} to {sc.max():.1f}",
                   transform=ax[1].transAxes, ha="left", va="top", fontsize=8.5, color=TEXT)
        legend(ax[1], loc="upper right", title="tier", title_fontsize=8.5)
        if raw:
            bins = np.logspace(np.log10(s[raw].min() * 0.98), np.log10(s[raw].max() * 1.02), 45)
            stacked_hist(ax[2], s[raw], t, bins, TIER_C, ORDER, logx=True)
            ax[2].axvline(1, color=TEXT2, lw=1, ls=":")
            ax[2].set_xticks([0.5, 1, 2, 5, 10], ["0.5×", "1×", "2×", "5×", "10×"])
            ax[2].minorticks_off()
            panel_title(ax[2], "Raw lateness (the natural shape)")
            style(ax[2], "lateness vs the epoch's typical validator (log scale; lower = better)", "validators")
        if block == "reliability":
            sub = ("Reliability = average of incident rate and skip ratio (rank -> normal scores). Its raw inputs are in "
                   "the feature figure (t04). The score is close to a bell, slightly narrower than 1 with a longer bad tail. Orange "
                   "bars inside the Middle range are validators forced to Low by a guardrail.")
            title = "Reliability scores: percentile vs score"
        else:
            sub = ("Timeliness = the normal score of lateness alone, so the score is exactly a bell by construction: "
                   "the raw lateness (right) shows the real shape, a peak at typical with a long late tail.")
            title = "Timeliness scores: percentile, score and raw lateness"
        finish(fig, f"t0{i}_{block}_distribution.png", title, sub,
               "Colours: tier (bottom 20% Low, top 20% High)")


def reliability_vs_timeliness(s):
    fig, ax = plt.subplots(1, 2, figsize=(11, 5))
    for a, (x, y, lab) in zip(ax, (("timeliness_pct", "reliability_pct", "Percentiles"),
                                   ("timeliness_score", "reliability_score", "Scores"))):
        size = np.clip(np.sqrt(s["stake_sol"] / 1e3) * 1.8, 6, 140)
        fit_line(a, s[x], s[y], sizes=size)
        lo, hi = (0.2, 0.8) if lab == "Percentiles" else (s[y].quantile(0.2), s[y].quantile(0.8))
        xlo, xhi = (0.2, 0.8) if lab == "Percentiles" else (s[x].quantile(0.2), s[x].quantile(0.8))
        for v in (lo, hi):
            a.axhline(v, color="#9e9e9e", lw=0.8, ls="--")
        for v in (xlo, xhi):
            a.axvline(v, color="#9e9e9e", lw=0.8, ls="--")
        panel_title(a, lab)
        style(a, f"timeliness {lab.lower()[:-1]} (higher = sooner)", f"reliability {lab.lower()[:-1]} (higher = better)", grid=None)
        hh = ((s.reliability_tier == "High") & (s.timeliness_tier == "High")).sum()
        ll = ((s.reliability_tier == "Low") & (s.timeliness_tier == "Low")).sum()
        a.text(0.98, 0.03, f"High on both: {hh}\nLow on both: {ll}\ndot size = stake", transform=a.transAxes,
               ha="right", va="bottom", fontsize=8.5, color=TEXT2)
    finish(fig, "t03_reliability_vs_timeliness.png", "Reliability and timeliness are only weakly related",
           "Each dot is a validator; dashed lines are the tier cutoffs (20% / 80%). Validators that vote on time "
           "are a little more reliable (ρ = 0.23), but most of each score is unrelated to the other, so they stay separate.")


# --- 2. features ---------------------------------------------------------------------------------

def feature_distributions(s):
    fig, ax = plt.subplots(2, 3, figsize=(15, 8.2))
    a = ax[0, 0]
    a.hist(s["incident_rate"] * 100, bins=np.arange(0, 36, 1), color=SERIES[0], edgecolor="white")
    a.axvline(config.INCIDENT_GUARDRAIL * 100, color=SERIES[1], lw=1.2, ls="--")
    a.text(config.INCIDENT_GUARDRAIL * 100 + 0.5, a.get_ylim()[1] * 0.9, "guardrail: > 10% of epochs = Low", fontsize=8, color=SERIES[1])
    panel_title(a, "Incident rate (scored: reliability)")
    style(a, "share of the validator's epochs with an incident (%)", "validators")
    z = int((s["n_incidents"] == 0).sum())
    a.text(0.98, 0.6, f"median {s['incident_rate'].median():.1%}\n{z} with no incident", transform=a.transAxes, ha="right", fontsize=8.5, color=TEXT)

    a = ax[0, 1]
    bins = np.logspace(np.log10(0.08), np.log10(18), 45)
    a.hist(s["skip_ratio"], bins=bins, color=SERIES[0], edgecolor="white")
    a.set_xscale("log")
    for v, lab in ((1, "network rate"), (config.SKIP_FLAG_RATIO, "guardrail 3×")):
        a.axvline(v, color=SERIES[1] if v > 1 else TEXT2, lw=1.1, ls="--" if v > 1 else ":")
        a.text(v * 1.05, a.get_ylim()[1] * 0.92, lab, fontsize=8, color=SERIES[1] if v > 1 else TEXT2)
    a.set_xticks([0.1, 0.3, 1, 3, 10], ["0.1×", "0.3×", "1×", "3×", "10×"])
    a.minorticks_off()
    panel_title(a, "Skip ratio (scored: reliability)")
    style(a, "skipped blocks ÷ expected at the network rate (log scale)", "validators")
    a.text(0.98, 0.6, f"median {s['skip_ratio'].median():.2f}×", transform=a.transAxes, ha="right", fontsize=8.5, color=TEXT)

    a = ax[0, 2]
    bins = np.logspace(np.log10(0.37), np.log10(10.5), 45)
    a.hist(s["lateness"], bins=bins, color=SERIES[0], edgecolor="white")
    a.set_xscale("log")
    a.axvline(1, color=TEXT2, lw=1, ls=":")
    a.set_xticks([0.5, 1, 2, 5, 10], ["0.5×", "1×", "2×", "5×", "10×"])
    a.minorticks_off()
    panel_title(a, "Lateness (scored: timeliness)")
    style(a, "vote lateness vs the epoch's typical validator (log scale)", "validators")
    a.text(0.98, 0.6, f"median {s['lateness'].median():.2f}×\np90 {s['lateness'].quantile(0.9):.2f}×\nmax {s['lateness'].max():.1f}×",
           transform=a.transAxes, ha="right", fontsize=8.5, color=TEXT)

    a = ax[1, 0]
    fam = np.where(s["client_name"].isin(["Jito_Labs", "Jito_BAM"]), "Jito family", "other clients")
    stacked_hist(a, s["typical_loss"].clip(upper=2), pd.Series(fam, index=s.index), np.arange(0.3, 2.01, 0.025),
                 {"Jito family": SERIES[2], "other clients": OTHER}, ["Jito family", "other clients"])
    legend(a, loc="upper right")
    panel_title(a, "Typical credit loss (context only, not scored)")
    style(a, "median credit loss vs the epoch's typical validator (capped at 2×)", "validators")
    a.text(0.98, 0.5, "Two humps: a Jito-family cluster at ~0.7×\nand everyone else at ~1×. Only seconds of\nvoting apart, so dropped from the score", transform=a.transAxes, ha="right", fontsize=8.5, color=TEXT)

    a = ax[1, 1]
    rate = (s["skip_rate_pooled"] * 100).replace(0, np.nan)
    a.hist(rate, bins=np.logspace(np.log10(rate.min() * 0.95), np.log10(rate.max() * 1.05), 45), color=OTHER, edgecolor="white")
    a.set_xscale("log")
    panel_title(a, "Raw skip rate (reference, not scored)")
    style(a, "skipped ÷ leader slots over the window (%, log scale)", "validators")
    a.text(0.98, 0.6, f"median {s['skip_rate_pooled'].median():.2%}\n(not era-adjusted)", transform=a.transAxes, ha="right", fontsize=8.5, color=TEXT)

    a = ax[1, 2]
    stacked_hist(a, s["exposure_share"] * 100, s["exposure"], np.arange(0, 30, 0.5), FLAG_C, ["large", "medium", "small"])
    for v in (5, 20):
        a.axvline(v, color=TEXT2, lw=1, ls="--")
    legend(a, loc="upper center", title="exposure flag", title_fontsize=8.5)
    panel_title(a, "Largest group share (exposure flag)")
    style(a, "stake share of the validator's larger group: metro or network (%)", "validators")
    a.text(0.98, 0.6, "Spikes = whole groups\n(Frankfurt, TeraSwitch,\nAmsterdam …)", transform=a.transAxes, ha="right", fontsize=8.5, color=TEXT)
    finish(fig, "t04_feature_distributions.png", "The features behind the scores",
           "Top: the three scored features (raw values). Bottom: context features. All performance features are "
           "measured against each epoch's network first; lower is better for all of them.")


def feature_pairs(s):
    specs = [
        ("t05_incident_vs_skip.png", "incident_rate", "skip_ratio", "Incident rate and skip ratio move together",
         "The two reliability features share most of their signal, which is why they form one score; each still catches failures the other misses."),
        ("t06_incident_vs_lateness.png", "incident_rate", "lateness", "Incidents and lateness are only loosely related",
         "Lateness describes a validator's normal epoch; incidents count its worst ones. Some overlap is mechanical: late votes also lose credits."),
        ("t07_skip_vs_lateness.png", "skip_ratio", "lateness", "Skips and lateness are only loosely related",
         "Validators that skip blocks vote a little later, but the link is weak: block production and vote timing are different jobs."),
    ]
    label = {"incident_rate": "incident rate (% of epochs)", "skip_ratio": "skip ratio (× expected, log)",
             "lateness": "lateness (× typical, log)"}
    for name, yv, xv, title, sub in specs:
        fig, ax = plt.subplots(1, 2, figsize=(11, 4.8))
        y = s[yv] * (100 if yv == "incident_rate" else 1)
        x = s[xv]
        fit_line(ax[0], x, y, logx=xv != "incident_rate", logy=yv != "incident_rate", where="upper left")
        panel_title(ax[0], "Raw values")
        style(ax[0], label[xv], label[yv], grid=None)
        fit_line(ax[1], pct(s[xv]), pct(s[yv]), where="upper left")
        panel_title(ax[1], "Percentiles")
        style(ax[1], f"{xv.replace('_', ' ')} percentile (higher = worse)", f"{yv.replace('_', ' ')} percentile (higher = worse)", grid=None)
        finish(fig, name, title, sub, "Line: least-squares fit on the plotted scale")


# --- 3. why epoch-relative -----------------------------------------------------------------------

def network_improvement(panel):
    p = panel[panel["in_population"].astype(bool)]
    g = p.groupby("epoch")
    d = pd.DataFrame({
        "loss": g.apply(lambda x: (1 - x["vote_credit_efficiency"]).median()),
        "skip": g["skipped_slots"].sum() / g["leader_slots"].sum(),
        "late": g.apply(lambda x: (16 - x["credits_per_voted_slot"]).median()),
    })
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.2))
    for a, (c, t, yl) in zip(ax, (("loss", "Median credit loss", "share of credits lost (log)"),
                                 ("skip", "Network skip rate", "skipped ÷ leader slots (log)"),
                                 ("late", "Median vote lateness", "credits short of 16 per vote (log)"))):
        a.plot(d.index, d[c], color=SERIES[0], lw=1.6)
        a.set_yscale("log")
        a.axvline(1020, color=TEXT2, lw=0.8, ls=":")
        first, last = d[c].iloc[:10].median(), d[c].iloc[-10:].median()
        a.text(0.98, 0.95, f"first 10 epochs {first:.3g}\nlast 10 epochs {last:.3g}\n≈ {first / last:.0f}× lower",
               transform=a.transAxes, ha="right", va="top", fontsize=8.5, color=TEXT)
        panel_title(a, t)
        style(a, "epoch", yl)
    finish(fig, "t08_network_improvement.png", "The whole network improved, so every measure is compared within its epoch",
           "Raw values pooled over the window would rank validators on when they ran. Dotted line: slot time 400 → 350 ms at epoch 1020.")


# --- 4. robustness and drift ---------------------------------------------------------------------

def _tiered(f, elig, min_epochs=0):
    f = f[f.index.isin(elig) & (f["n_epochs"] >= min_epochs)]
    sc = f.join(tiers.block_scores(f))
    # Tiers only: the exposure flag does not affect them (and resampled epochs break its group shares).
    sc["location_share"] = sc["network_share"] = 0.0
    return tiers.assign_tiers(sc)


def robustness(panel, s):
    elig, res = s.index, {}

    def same(t):
        out = {}
        for b in config.BLOCKS:
            c = s[f"{b}_tier"].to_frame("a").join(t[f"{b}_tier"].rename("b"), how="inner").dropna()
            out[b] = {"same_tier": round(float((c.a == c.b).mean()), 3),
                      "high_low_swaps": int(((c.a == "High") & (c.b == "Low") | (c.a == "Low") & (c.b == "High")).sum())}
        return out

    variants = [("incident multiple 2×", "INCIDENT_MULTIPLE", 2.0), ("incident multiple 5×", "INCIDENT_MULTIPLE", 5.0),
                ("incident floor 0.1%", "INCIDENT_MIN_LOSS", 0.001), ("incident floor 0.5%", "INCIDENT_MIN_LOSS", 0.005),
                ("skip prior 2", "SKIP_PRIOR_EXPECTED", 2.0), ("skip prior 20", "SKIP_PRIOR_EXPECTED", 20.0),
                ("min epochs 60", "TIER_MIN_EPOCHS", 60), ("incident guardrail 5%", "INCIDENT_GUARDRAIL", 0.05),
                ("skip guardrail 2×", "SKIP_FLAG_RATIO", 2.0)]
    res["settings"] = {}
    for lab, k, v in variants:
        old = getattr(config, k)
        setattr(config, k, v)
        try:
            res["settings"][lab] = same(_tiered(feat.node_features(panel), elig, config.TIER_MIN_EPOCHS))
        finally:
            setattr(config, k, old)
    mid = (config.EPOCH_FIRST + config.EPOCH_LAST) // 2
    h1 = _tiered(feat.node_features(panel, config.EPOCH_FIRST, mid), elig)
    h2 = _tiered(feat.node_features(panel, mid + 1, config.EPOCH_LAST), elig)
    res["halves"] = {"epochs": [[config.EPOCH_FIRST, mid], [mid + 1, config.EPOCH_LAST]]}
    for b in config.BLOCKS:
        res["halves"][b] = pd.crosstab(h1[f"{b}_tier"], h2[f"{b}_tier"]).reindex(index=ORDER, columns=ORDER, fill_value=0).values.tolist()
    res["recent"] = {}
    for first in (944, 984):
        res["recent"][f"{first}-{config.EPOCH_LAST}"] = same(_tiered(feat.node_features(panel, first, config.EPOCH_LAST), elig))
    eps = np.arange(config.EPOCH_FIRST, config.EPOCH_LAST + 1)
    pop = panel[panel["epoch"].between(config.EPOCH_FIRST, config.EPOCH_LAST)]
    by = dict(tuple(pop.groupby("epoch")))
    keep = {b: [] for b in config.BLOCKS}
    for _ in range(20):
        pick = RNG.choice(eps, len(eps), replace=True)
        bp = pd.concat([by[e].assign(epoch=k) for k, e in enumerate(pick) if e in by])
        t = _tiered(feat.node_features(bp, 0, len(pick) - 1), elig)
        for b in config.BLOCKS:
            keep[b].append(t[f"{b}_tier"].reindex(elig).eq(s[f"{b}_tier"]))
    res["bootstrap"] = {"resamples": 20}
    for b in config.BLOCKS:
        k = pd.concat(keep[b], axis=1).mean(axis=1)
        res["bootstrap"][b] = {t: {"median_keep": round(float(k[s[f"{b}_tier"] == t].median()), 3),
                                   "share_keep_80": round(float((k[s[f"{b}_tier"] == t] >= 0.8).mean()), 3)} for t in ORDER}
    (config.tiers_dir() / "robustness.json").write_text(json.dumps(res, indent=1) + "\n")
    return res


def robustness_figures(res):
    fig, ax = plt.subplots(figsize=(10, 4.6))
    labs = list(res["settings"])
    y = np.arange(len(labs))[::-1]
    for b, c, off in (("reliability", SERIES[0], 0.17), ("timeliness", SERIES[3], -0.17)):
        v = [res["settings"][l][b]["same_tier"] * 100 for l in labs]
        ax.barh(y + off, v, height=0.32, color=c, label=b)
        for yy, vv in zip(y + off, v):
            ax.text(vv + 0.4, yy, f"{vv:.0f}%", va="center", fontsize=8, color=TEXT2)
    swaps = [sum(res["settings"][l][b]["high_low_swaps"] for b in config.BLOCKS) for l in labs]
    ax.set_yticks(y, [f"{l}   (High↔Low swaps: {w})" for l, w in zip(labs, swaps)])
    ax.set_xlim(80, 103)
    style(ax, "validators keeping the same tier as the built version (%)", "", grid="x")
    legend(ax, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncols=2)
    finish(fig, "t09_robustness_settings.png", "Changing the arbitrary settings barely moves the tiers",
           "Each row re-runs the features and tiers with one setting changed. Built version: incident 3× and 0.2% floor, "
           "skip prior 5, min 30 epochs, guardrails 10% / 3×.")

    fig, ax = plt.subplots(1, 3, figsize=(15, 4.6), gridspec_kw={"width_ratios": [1, 1, 1.1]})
    for a, b in zip(ax[:2], config.BLOCKS):
        m = np.array(res["halves"][b])
        a.imshow(m, cmap="Blues")
        for i in range(3):
            for j in range(3):
                a.text(j, i, m[i, j], ha="center", va="center", fontsize=10, color="white" if m[i, j] > m.max() * 0.55 else TEXT)
        a.set_xticks(range(3), ORDER)
        a.set_yticks(range(3), ORDER)
        a.set_xlabel(f"tier in {res['halves']['epochs'][1][0]}–{res['halves']['epochs'][1][1]}", color=TEXT2, fontsize=9)
        a.set_ylabel(f"tier in {res['halves']['epochs'][0][0]}–{res['halves']['epochs'][0][1]}", color=TEXT2, fontsize=9)
        diag = np.trace(m) / m.sum()
        panel_title(a, f"{b.capitalize()}: {diag:.0%} keep their tier")
        a.tick_params(colors=TEXT2, length=0)
        for sp in a.spines.values():
            sp.set_visible(False)
    a = ax[2]
    win = list(res["recent"])
    x = np.arange(len(win) + 1)
    for b, c, off in (("reliability", SERIES[0], -0.18), ("timeliness", SERIES[3], 0.18)):
        v = [100] + [res["recent"][w][b]["same_tier"] * 100 for w in win]
        a.bar(x + off, v, width=0.34, color=c, label=b)
        for xx, vv in zip(x + off, v):
            a.text(xx, vv + 1, f"{vv:.0f}%", ha="center", fontsize=8, color=TEXT2)
    a.set_xticks(x, ["whole window\n703–1023", *[f"last {config.EPOCH_LAST - int(w.split('-')[0]) + 1} epochs\n{w}" for w in win]])
    a.set_ylim(0, 110)
    panel_title(a, "Tiers from recent epochs vs the whole window")
    style(a, "", "same tier as whole-window (%)")
    legend(a, loc="upper right")
    finish(fig, "t10_drift_over_time.png", "Tiers drift over time: behavior changes, not measurement noise",
           "Left: tiers computed on each half of the window separately. Right: how many keep their whole-window tier when only "
           "recent epochs are used. Resampling epochs (t11) shows values are measured precisely.")

    fig, ax = plt.subplots(figsize=(9, 4.3))
    x = np.arange(3)
    for b, c, off in (("reliability", SERIES[0], -0.18), ("timeliness", SERIES[3], 0.18)):
        v = [res["bootstrap"][b][t]["median_keep"] * 100 for t in ORDER]
        ax.bar(x + off, v, width=0.34, color=c, label=b)
        for xx, vv, t in zip(x + off, v, ORDER):
            share = res["bootstrap"][b][t]["share_keep_80"]
            ax.text(xx, vv + 1, f"{vv:.0f}%\n({share:.0%} ≥ 80%)", ha="center", fontsize=8, color=TEXT2)
    ax.set_xticks(x, [f"{t} tier" for t in ORDER])
    ax.set_ylim(0, 118)
    style(ax, "", "median share of resamples keeping the tier (%)")
    legend(ax, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncols=2)
    finish(fig, "t11_tier_stability_bootstrap.png", "Low reliability is firm; High reliability is fuzzier",
           f"Epochs resampled with replacement {res['bootstrap']['resamples']} times; tiers recomputed each time. "
           "Many High-reliability validators tie at zero incidents, so small skip differences decide their order.",
           "In brackets: share of the tier's validators that keep it in at least 80% of resamples")


# --- 5. drivers ----------------------------------------------------------------------------------

def stake_quintiles(s):
    q = pd.qcut(s["stake_sol"], 5, labels=["Q1\nsmallest", "Q2", "Q3", "Q4", "Q5\nlargest"])
    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.5))
    for a, b in zip(ax, ("timeliness", "reliability")):
        ct = pd.crosstab(q, s[f"{b}_tier"], normalize="index")[ORDER] * 100
        bottom = np.zeros(len(ct))
        for t in ORDER:
            a.bar(range(len(ct)), ct[t], bottom=bottom, color=TIER_C[t], edgecolor="white", label=t)
            for i, (v, b0) in enumerate(zip(ct[t], bottom)):
                if v >= 5:
                    a.text(i, b0 + v / 2, f"{v:.0f}%", ha="center", va="center", fontsize=8, color="white" if t != "Middle" else TEXT)
            bottom += ct[t].values
        a.set_xticks(range(len(ct)), ct.index)
        rho = s[f"{b}_score"].corr(s["stake_sol"], method="spearman")
        panel_title(a, f"{b.capitalize()} tier by stake (Spearman with stake {rho:.2f})")
        style(a, "stake quintile (134 validators each)", "share of the quintile (%)")
    legend(ax[1], loc="upper left", bbox_to_anchor=(1, 1))
    finish(fig, "t12_tiers_by_stake.png", "Timeliness is weakly tied to stake, mostly at the top; reliability barely is",
           "The largest validators vote less late, even within the same metro and network; below that the link is weak (Spearman 0.34). Untested guess: stake-weighted QoS "
           "gives their votes priority. Reliability is spread evenly across sizes.")


def timeliness_by_place(s, panel):
    fig, ax = plt.subplots(1, 3, figsize=(15, 5.2), gridspec_kw={"width_ratios": [1.5, 1, 1]})
    d = s.groupby("location").agg(n=("lateness", "size"), late=("lateness", "median"), q1=("lateness", lambda x: x.quantile(0.25)),
                                  q3=("lateness", lambda x: x.quantile(0.75)), share=("location_share", "first"), level=("location_level", "first"))
    d["flag"] = np.select([d["share"] >= 0.2, d["share"] < 0.05], ["large", "small"], "medium")
    d = d[d["n"] >= 10].sort_values("late")
    countries = set(s["country"].dropna()) - set(s["metro"].dropna())
    a = ax[0]
    y = np.arange(len(d))[::-1]
    a.hlines(y, d["q1"], d["q3"], color="#d0d0d0", lw=3)
    a.scatter(d["late"], y, s=d["n"] * 1.2 + 10, color=[FLAG_C.get(f, OTHER) for f in d["flag"]], zorder=3, edgecolor="white")
    a.set_yticks(y, [f"{i}{' (country)' if i in countries else ''} ({n})" for i, n in zip(d.index, d["n"])])
    a.axvline(1, color=TEXT2, lw=0.8, ls=":")
    panel_title(a, "Median lateness by metro (validators ≥ 10)")
    style(a, "lateness (× typical); bar = middle half", "", grid="x")
    for f in ("large", "medium", "small"):
        a.scatter([], [], color=FLAG_C[f], label=f"{f} metro")
    legend(a, loc="upper right")
    cont = panel[panel["epoch"] == config.EPOCH_LAST].set_index("node_id")["continent"].reindex(s.index)
    c = s.assign(cont=cont).groupby("cont")["lateness"].agg(["size", "median"]).sort_values("median")
    a = ax[1]
    a.barh(range(len(c))[::-1], c["median"], color=SERIES[0])
    a.set_yticks(range(len(c))[::-1], [f"{i} ({n})" for i, n in zip(c.index, c["size"])])
    a.axvline(1, color=TEXT2, lw=0.8, ls=":")
    panel_title(a, "By continent")
    style(a, "median lateness (× typical)", "", grid="x")
    a = ax[2]
    p = s.groupby("exposure")["timeliness_pct"].median().reindex(["small", "medium", "large"])
    a.bar(range(3), p * 100, color=[FLAG_C[f] for f in p.index])
    for i, v in enumerate(p * 100):
        a.text(i, v + 1, f"{v:.0f}", ha="center", fontsize=9, color=TEXT)
    a.set_xticks(range(3), [f"{f} group" for f in p.index])
    a.axhline(50, color=TEXT2, lw=0.8, ls=":")
    panel_title(a, "Timeliness by exposure flag")
    style(a, "", "median timeliness percentile")
    finish(fig, "t13_timeliness_by_place.png", "Being near most of the stake helps votes land sooner",
           "Europe votes least late; Asia and South America most. Validators in the large groups (Frankfurt, TeraSwitch) are the "
           "most timely, so timeliness pulls against independence. Dot colour: the metro's own stake share "
           "(a validator's flag can still be larger through its network).")


def by_client(s):
    d = s.groupby("client_name").filter(lambda g: len(g) >= 8)
    order = d.groupby("client_name")["reliability_pct"].median().sort_values().index
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.6), sharey=True)
    for a, b in zip(ax, ("reliability", "timeliness")):
        g = d.groupby("client_name")[f"{b}_pct"]
        med, q1, q3, n = g.median()[order], g.quantile(0.25)[order], g.quantile(0.75)[order], g.size()[order]
        y = np.arange(len(order))
        a.hlines(y, q1 * 100, q3 * 100, color="#d0d0d0", lw=3)
        a.scatter(med * 100, y, s=n.clip(upper=200) + 15, color=SERIES[0] if b == "reliability" else SERIES[3], zorder=3, edgecolor="white")
        a.axvline(50, color=TEXT2, lw=0.8, ls=":")
        a.set_yticks(y, [f"{c} ({k})" for c, k in zip(order, n)])
        a.set_xlim(0, 100)
        panel_title(a, f"{b.capitalize()} percentile")
        style(a, "median; bar = middle half; dot size = validators", "", grid="x")
    finish(fig, "t14_scores_by_client.png", "Client software matters, mostly for reliability",
           "Plain Agave is the least reliable; Harmonic and Jito_BAM the most. Firedancer-family clients sit below the "
           "middle on reliability and a little above it on timeliness. Client is chosen by the operator, so this is not a clean "
           "software comparison.", "Clients with at least 8 scored validators")


# --- 6. exposure ---------------------------------------------------------------------------------

def exposure_groups(s, panel):
    rows = []
    for name, col in (("location", "location"), ("network", "asn")):
        g = s.groupby(col).agg(label=("asn_label", "first"), share=(f"{name}_share", "first"),
                               p25=(f"{name}_share_reported_p25", "first"), p75=(f"{name}_share_reported_p75", "first"), n=(col, "size"))
        g = g[g["share"] >= config.EXPOSURE_LINES[0]]
        for k, r in g.iterrows():
            rows.append({"group": (k if name == "location" else str(r["label"]).replace(" Networks Inc.", "").replace(" Inc", "")) +
                         (" (metro)" if name == "location" else " (network)"), **r.to_dict()})
    d = pd.DataFrame(rows).sort_values("share")
    flag = np.select([d["share"] >= 0.2, d["share"] < 0.05], ["large", "small"], "medium")
    fig, ax = plt.subplots(figsize=(10, 4.8))
    y = np.arange(len(d))
    ax.barh(y, d["share"] * 100, color=[FLAG_C[f] for f in flag], height=0.6)
    ax.hlines(y, d["p25"] * 100, d["p75"] * 100, color=TEXT, lw=1.4)
    ax.axvline(20, color=SERIES[1], lw=1.2, ls="--")
    ax.text(20.3, -0.3, "20%: Alpenglow's allowance\nfor offline stake", fontsize=8, color=SERIES[1], va="center")
    ax.set_yticks(y, [f"{g}  ·  {n} validators" for g, n in zip(d["group"], d["n"])])
    for yy, v in zip(y, d["share"] * 100):
        ax.text(1, yy, f"{v:.1f}%", va="center", fontsize=8, color="white")
    style(ax, "stake share, median of epochs 1004–1023 (usual labels); black line = as-reported middle half", "", grid="x")
    finish(fig, "t15_exposure_groups.png", "Two groups exceed Alpenglow's 20% line, and Amsterdam sits on it",
           "Groups holding at least 5% of stake. A metro or network outage takes out every relay in it, so a group at 20% uses "
           "the whole offline allowance by itself.")

    r = panel[panel["in_population"].astype(bool) & (panel["epoch"] > config.EPOCH_LAST - config.EXPOSURE_EPOCHS)].copy()
    r["loc_rep"] = r["metro"].fillna(r["country"])
    f = pd.read_parquet(config.features_path())
    r["loc_usual"] = r["node_id"].map(f["location"])
    r["asn_usual"] = r["node_id"].map(f["asn"])
    tot = r.groupby("epoch")["stake_sol"].sum()
    fig, ax = plt.subplots(figsize=(10, 4.4))
    for lab, rep, usual, val, c in (("Frankfurt", "loc_rep", "loc_usual", "Frankfurt", SERIES[1]),
                                    ("Amsterdam", "loc_rep", "loc_usual", "Amsterdam", SERIES[0]),
                                    ("TeraSwitch", "asn", "asn_usual", 20326, SERIES[4])):
        a = r[r[rep] == val].groupby("epoch")["stake_sol"].sum() / tot * 100
        b = r[r[usual] == val].groupby("epoch")["stake_sol"].sum() / tot * 100
        ax.plot(a.index, a, color=c, lw=1, ls="--", alpha=0.8)
        ax.plot(b.index, b, color=c, lw=2.2, label=lab)
        ax.text(b.index[-1] + 0.3, b.iloc[-1] + {"Frankfurt": 0.5, "TeraSwitch": -0.5}.get(lab, 0), lab, color=c, fontsize=8.5, va="center")
    ax.axhline(20, color=TEXT2, lw=1, ls=":")
    ax.plot([], [], color=TEXT2, ls="--", lw=1, label="as reported each epoch")
    ax.plot([], [], color=TEXT2, lw=2.2, label="each validator's usual label")
    legend(ax, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncols=5)
    ax.set_xlim(r["epoch"].min() - 0.5, r["epoch"].max() + 3)
    ax.set_xticks(range(int(r["epoch"].min()), int(r["epoch"].max()) + 1, 2))
    style(ax, "epoch", "stake share (%)")
    finish(fig, "t16_geolocation_flapping.png", "Geolocation flaps between epochs; usual labels steady the group sizes",
           "Validators 'move' between Frankfurt and Amsterdam without moving (IP lookups). As reported, Amsterdam crosses 20% "
           "back and forth; with usual labels it sits at 18.6–19.0%, just under the line.")


# --- 7. other findings ---------------------------------------------------------------------------

def incident_composition(panel):
    p = panel[panel["in_population"].astype(bool)].copy()
    p["loss"] = 1 - p["vote_credit_efficiency"]
    p["late"] = p["participation"] * (16 - p["credits_per_voted_slot"]) / 16
    med = p.groupby("epoch")["loss"].transform("median")
    i = p[(p["loss"] > config.INCIDENT_MULTIPLE * med) & (p["loss"] > config.INCIDENT_MIN_LOSS)].dropna(subset=["late", "loss"])
    i = i.assign(late_share=i["late"] / i["loss"], period=pd.cut(i["epoch"], [702, 800, 900, config.EPOCH_LAST],
                                                                   labels=["703–800", "801–900", f"901–{config.EPOCH_LAST}"]))
    ct = i.groupby("period", observed=True)["late_share"].agg(late=lambda x: (x > 0.5).mean() * 100, n="size")
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    x = np.arange(len(ct))
    ax.bar(x, 100 - ct["late"], color=SERIES[0], label="mostly missed votes")
    ax.bar(x, ct["late"], bottom=100 - ct["late"], color=SERIES[3], label="mostly late votes")
    for xx, v, n in zip(x, ct["late"], ct["n"]):
        ax.text(xx, 100 - v / 2, f"{v:.0f}%", ha="center", va="center", fontsize=9, color=TEXT)
        ax.text(xx, 102, f"{n:,} incidents", ha="center", fontsize=8, color=TEXT2)
    ax.set_xticks(x, ct.index)
    ax.set_ylim(0, 110)
    style(ax, "epochs", "share of incident epochs (%)")
    legend(ax, loc="upper left", bbox_to_anchor=(1, 1))
    finish(fig, "t17_incident_composition.png", "About a third of incidents come mostly from late votes",
           "Credit loss = missed votes + late votes, so incidents partly overlap with lateness. Across validators the two still "
           "correlate only weakly (t06).")


def survivorship(f):
    pool = f[f["n_epochs"] >= config.TIER_MIN_EPOCHS]
    sc = tiers.block_scores(pool)
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    for a, b in zip(ax, config.BLOCKS):
        v = sc[f"{b}_score"]
        bins = np.arange(-3.4, 3.41, 0.2)
        stay, left = v[pool["in_final_pool"]].dropna(), v[~pool["in_final_pool"]].dropna()
        a.hist(left, bins=bins, color=OTHER, alpha=0.9, label=f"left before {config.EPOCH_LAST} ({len(left)})", density=True)
        a.hist(stay, bins=bins, histtype="step", color=SERIES[0], lw=2, label=f"still active at {config.EPOCH_LAST} ({len(stay)})", density=True)
        for vv, c in ((left.median(), TEXT2), (stay.median(), SERIES[0])):
            a.axvline(vv, color=c, lw=1, ls="--")
        panel_title(a, f"{b.capitalize()}: medians {stay.median():+.2f} vs {left.median():+.2f}")
        style(a, "score (scored together, all validators with ≥ 30 epochs)", "density")
        legend(a, loc="upper left")
    finish(fig, "t18_survivorship.png", "Validators that left scored worse than those that stayed",
           "The ranked pool is a survivor set: weaker validators tended to leave during the window.")


def tier_sizes(s):
    fig, ax = plt.subplots(figsize=(10, 3.9))
    rows = [("reliability", "reliability_tier", ORDER, TIER_C), ("timeliness", "timeliness_tier", ORDER, TIER_C),
            ("exposure", "exposure", ["large", "medium", "small"], FLAG_C)]
    y, labels = 0, []
    for name, col, order, colors in rows:
        for kind in ("validators", "stake"):
            left = 0
            for k in order:
                m = s[col] == k
                v = m.mean() * 100 if kind == "validators" else s.loc[m, "stake_share"].sum() / s["stake_share"].sum() * 100
                ax.barh(y, v, left=left, color=colors[k], edgecolor="white", height=0.7)
                if v >= 6:
                    ax.text(left + v / 2, y, f"{k} {v:.0f}%", ha="center", va="center", fontsize=7.8,
                            color=TEXT if colors[k] == "#c9c9c9" else "white")
                left += v
            labels.append((y, f"{name}: {kind}"))
            y -= 0.85
        y -= 0.5
    ax.set_yticks([l[0] for l in labels], [l[1] for l in labels])
    ax.set_xlim(0, 100)
    style(ax, "share (%)", "", grid=None)
    finish(fig, "t19_tier_sizes.png", "Tiers by validator count and by stake",
           "High timeliness holds 42% of stake from 20% of validators; large exposure groups hold 46% of stake.")


def top_bottom(s):
    def nm(i, r):
        n = str(r["name"]) if pd.notna(r["name"]) and str(r["name"]).strip() else i
        n = n.encode("ascii", "ignore").decode().strip()
        if re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{25,}", n):
            n = n[:5] + "…" + n[-5:]
        return (n[:30] + "…") if len(n) > 31 else n

    def one(a, df, col, title, note):
        top, bot = df.nlargest(10, col), df.nsmallest(10, col).iloc[::-1]
        d = pd.concat([top, bot])
        y = np.arange(len(d))[::-1].astype(float)
        y[10:] -= 1.3
        a.barh(y, d[col], color=[SERIES[0]] * 10 + [SERIES[1]] * 10, height=0.72)
        a.set_yticks(y, [f"{nm(i, r)}  ·  {r.stake_sol / 1e3:,.0f}k SOL  ·  {r.client_name if pd.notna(r.client_name) else 'unknown'}"
                         for i, r in d.iterrows()])
        tr = a.get_yaxis_transform()
        for yy, (_, r) in zip(y, d.iterrows()):
            a.text(1.03, yy, note(r), va="center", ha="left", fontsize=8.5, color=TEXT, transform=tr)
        a.axvline(0, color=TEXT2, lw=0.8)
        a.set_xlim(-3.4, 3.4)
        a.set_ylim(y[-1] - 0.8, y[0] + 1.6)
        panel_title(a, title)
        a.text(-3.35, y[0] + 1.0, "Top 10", color=SERIES[0], fontweight="bold", fontsize=9.5)
        a.text(-3.35, y[10] + 1.0, "Bottom 10", color=SERIES[1], fontweight="bold", fontsize=9.5)
        a.text(1.03, y[0] + 1.0, "raw values behind the score", color=TEXT2, fontsize=8.5, transform=tr)
        style(a, "score (0 = middle of the 670 validators; higher = better)", "", grid="x")
        a.spines["left"].set_visible(False)
        a.tick_params(axis="y", length=0, colors=TEXT)

    fig, ax = plt.subplots(2, 1, figsize=(15, 14))
    one(ax[0], s.dropna(subset=["reliability_score"]), "reliability_score", "Reliability",
        lambda r: f"{int(r.n_incidents)} incidents ({r.incident_rate:.0%} of epochs)  ·  skips {r.skip_ratio:.2f}× expected")
    one(ax[1], s, "timeliness_score", "Timeliness", lambda r: f"lateness {r.lateness:.2f}× typical")
    fig.suptitle("Who ranks highest and lowest", x=0.01, y=0.995, ha="left", fontsize=12.5, color=TEXT, fontweight="bold")
    fig.text(0.01, 0.965, "Names are self-reported (a shortened key where none is set). Stake at epoch 1023.", fontsize=9, color=TEXT2)
    fig.subplots_adjust(left=0.30, right=0.66, top=0.93, bottom=0.05, hspace=0.22)
    out_dir().mkdir(parents=True, exist_ok=True)
    fig.savefig(out_dir() / "t20_top_bottom_10.png", dpi=130, facecolor="white", bbox_inches="tight")
    plt.close(fig)


# --- 8. small explainers -------------------------------------------------------------------------

def worst_overlap(s):
    d = s.dropna(subset=["reliability_score"])
    inc, skp = d["incident_rate"].rank(pct=True) > 0.8, d["skip_ratio"].rank(pct=True) > 0.8
    low = d["reliability_tier"] == "Low"
    groups = {"incidents only": inc & ~skp, "both": inc & skp, "skips only": skp & ~inc}
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.3), gridspec_kw={"width_ratios": [1.2, 1]})
    a = ax[0]
    x = np.arange(3)
    n = [int(g.sum()) for g in groups.values()]
    nl = [int((g & low).sum()) for g in groups.values()]
    a.bar(x, n, color=[SERIES[0], SERIES[4], SERIES[3]])
    for xx, v, l in zip(x, n, nl):
        a.text(xx, v + 1.5, f"{v} validators\n{l} end up Low", ha="center", fontsize=8.5, color=TEXT)
    a.set_xticks(x, list(groups))
    a.set_ylim(0, max(n) * 1.3)
    panel_title(a, "Worst 20% on each reliability feature")
    style(a, "", "validators")
    a = ax[1]
    single = {}
    for c in ("incident_rate", "skip_ratio"):
        alone = pd.Series(np.select([d[c].rank(pct=True, ascending=False) > 0.8, d[c].rank(pct=True, ascending=False) <= 0.2],
                                    ["High", "Low"], "Middle"), index=d.index)
        single[c] = (alone != d["reliability_tier"]).mean() * 100
    a.barh([0, 1], list(single.values()), color=[SERIES[0], SERIES[3]], height=0.5)
    for yy, v in zip([0, 1], single.values()):
        a.text(v + 0.5, yy, f"{v:.0f}%", va="center", fontsize=9, color=TEXT)
    a.set_yticks([0, 1], ["incident rate alone", "skip ratio alone"])
    a.set_xlim(0, max(single.values()) * 1.3)
    panel_title(a, "Tiers that change if only one feature is used")
    style(a, "validators changing tier (%)", "", grid="x")
    finish(fig, "t21_why_both_reliability_features.png", "Each reliability feature catches failures the other misses",
           "Of the validators in the worst fifth on either feature, only about half are worst on both. Dropping either feature "
           "would change a large share of the tiers.", "Tiers here ignore guardrails")


def tier_meaning(s):
    rows = [("Incidents (count)", "n_incidents", "reliability_tier", "{:.0f}"),
            ("Incident rate (% of epochs)", "incident_rate", "reliability_tier", "{:.1%}"),
            ("Skip ratio (× expected)", "skip_ratio", "reliability_tier", "{:.2f}×"),
            ("Lateness (× typical)", "lateness", "timeliness_tier", "{:.2f}×")]
    fig, ax = plt.subplots(1, len(rows), figsize=(14, 3.8))
    for a, (lab, col, tier, fmt) in zip(ax, rows):
        m = s.groupby(tier)[col].median().reindex(ORDER[::-1])
        a.bar(range(3), m, color=[TIER_C[t] for t in m.index])
        for i, v in enumerate(m):
            a.text(i, v, fmt.format(v), ha="center", va="bottom", fontsize=9, color=TEXT)
        a.set_xticks(range(3), m.index)
        a.set_ylim(0, m.max() * 1.2 if m.max() > 0 else 1)
        a.set_yticks([])
        panel_title(a, lab)
        style(a, f"{tier.split('_')[0]} tier", "")
        a.spines["left"].set_visible(False)
    zero = (s.loc[s["reliability_tier"] == "High", "n_incidents"] == 0).mean()
    finish(fig, "t22_what_tiers_mean.png", "What the tiers mean in raw terms (medians)",
           f"High reliability: no incidents ({zero:.0%} never had one). Low: an incident in about one epoch in eleven "
           "(about every three weeks). High timeliness votes well under typical lateness; Low well over.")


def elite_funnel(s):
    both = (s["reliability_tier"] == "High") & (s["timeliness_tier"] == "High")
    steps = [("all scored validators", pd.Series(True, index=s.index)),
             ("High reliability", s["reliability_tier"] == "High"),
             ("… and High timeliness", both),
             ("… and in a small group", both & (s["exposure"] == "small"))]
    nolow = (s["reliability_tier"] != "Low") & (s["timeliness_tier"] != "Low") & (s["exposure"] != "large")
    tot = s["stake_sol"].sum()
    fig, ax = plt.subplots(figsize=(10, 3.9))
    y = np.arange(len(steps))[::-1]
    for yy, (lab, m) in zip(y, steps):
        ax.barh(yy, m.sum(), color=SERIES[0], height=0.6)
        ax.text(m.sum() + 6, yy, f"{int(m.sum())} validators · {s.loc[m, 'stake_sol'].sum() / tot:.1%} of stake", va="center", fontsize=9, color=TEXT)
    ax.set_yticks(y, [l for l, _ in steps])
    ax.set_xlim(0, 900)
    style(ax, "validators", "", grid="x")
    finish(fig, "t23_no_clean_elite.png", "Almost no validator is best on everything",
           f"Only {int(steps[-1][1].sum())} validators are High on both scores and outside the big groups. A looser set, no Low tier and "
           f"not in a large group, has {int(nolow.sum())} validators and {s.loc[nolow, 'stake_sol'].sum() / tot:.0%} of stake. "
           "So any picking rule trades one dimension for another.")


def largest_ten(s):
    d = s.nlargest(10, "stake_sol").iloc[::-1]
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.6), sharey=True)
    names = [((str(n).encode("ascii", "ignore").decode().strip(" |") if pd.notna(n) else i[:5] + "…")[:28]) for i, n in zip(d.index, d["name"])]
    for a, b in zip(ax, ("reliability", "timeliness")):
        a.barh(range(10), d[f"{b}_pct"] * 100, color=[TIER_C[t] for t in d[f"{b}_tier"]], height=0.65)
        for i, (v, t) in enumerate(zip(d[f"{b}_pct"] * 100, d[f"{b}_tier"])):
            a.text(v + 1, i, f"{v:.0f} ({t})", va="center", fontsize=8.5, color=TEXT)
        for v in (20, 80):
            a.axvline(v, color=TEXT2, lw=0.8, ls="--")
        a.set_xlim(0, 112)
        panel_title(a, f"{b.capitalize()} percentile")
        style(a, "percentile (dashed: tier cutoffs)", "", grid=None)
    ax[0].set_yticks(range(10), [f"{n} · {v / 1e6:.1f}M SOL · {g}" for n, v, g in zip(names, d["stake_sol"], d["location"].fillna("?"))])
    finish(fig, "t24_largest_ten.png", "The ten largest validators: never Low on reliability, mostly timely",
           "These hold the most weight under plain stake weighting. Most are timely (consistent with the stake link in t12), "
           "none is Low on reliability, and several share Frankfurt.")


def score_vs_stake(s):
    """Each score against stake, three ways: raw score vs SOL, tier vs stake band, percentile vs percentile."""
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullFormatter
    from scipy.stats import kendalltau, spearmanr

    band = pd.cut(s["stake_sol"], config.STAKE_BANDS_SOL, labels=config.STAKE_BAND_LABELS, right=False)
    out = {}
    for i, block in enumerate(("reliability", "timeliness"), start=25):
        fig, ax = plt.subplots(1, 3, figsize=(16.5, 5), gridspec_kw={"width_ratios": [1.15, 1, 1.15]})
        size = 10
        a = ax[0]
        rho, r = fit_line(a, s["stake_sol"], s[f"{block}_score"], logx=True)
        a.xaxis.set_major_locator(FixedLocator([1e3, 1e4, 1e5, 1e6, 1e7]))
        a.xaxis.set_major_formatter(FuncFormatter(lambda v, _: {1e3: "1k", 1e4: "10k", 1e5: "100k", 1e6: "1M", 1e7: "10M"}.get(v, "")))
        a.xaxis.set_minor_formatter(NullFormatter())
        panel_title(a, "Raw score vs stake")
        style(a, "stake at epoch 1023 (SOL, log scale)", f"{block} score (higher = better)", grid=None)
        out[f"{block}_raw"] = {"spearman": round(float(rho), 3), "pearson_log_stake": round(float(r), 3)}

        a = ax[1]
        d = s[[f"{block}_tier"]].assign(band=band).dropna()
        ct = pd.crosstab(d["band"], d[f"{block}_tier"]).reindex(index=config.STAKE_BAND_LABELS, columns=ORDER, fill_value=0)
        pct_ = ct.div(ct.sum(axis=1), axis=0) * 100
        a.imshow(pct_.values, cmap="Blues", vmin=0, vmax=80, aspect="auto")
        for yy in range(ct.shape[0]):
            for xx in range(ct.shape[1]):
                v = pct_.values[yy, xx]
                a.text(xx, yy, f"{v:.0f}%\n({ct.values[yy, xx]})", ha="center", va="center", fontsize=8.5,
                       color="white" if v > 45 else TEXT)
        a.set_xticks(range(3), ORDER)
        a.set_yticks(range(len(ct)), [f"{b} SOL" for b in ct.index])
        a.tick_params(colors=TEXT2, length=0)
        for sp in a.spines.values():
            sp.set_visible(False)
        codes_t = d[f"{block}_tier"].map({"Low": 0, "Middle": 1, "High": 2})
        codes_b = d["band"].cat.codes
        tau = kendalltau(codes_b, codes_t).statistic
        rho_t = spearmanr(codes_b, codes_t).statistic
        a.set_xlabel(f"{block} tier", color=TEXT2, fontsize=9)
        panel_title(a, f"Tier vs stake band (Kendall τ = {tau:.2f}, Spearman {rho_t:.2f})")
        out[f"{block}_tier_band"] = {"kendall_tau_b": round(float(tau), 3), "spearman": round(float(rho_t), 3),
                                     "row_pct": pct_.round(1).to_dict(orient="index")}

        a = ax[2]
        rho_p, r_p = fit_line(a, pct(s["stake_sol"]), s[f"{block}_pct"])
        a.set_xlim(0, 1)
        a.set_ylim(0, 1)
        for v in (0.2, 0.8):
            a.axhline(v, color="#9e9e9e", lw=0.8, ls="--")
        panel_title(a, "Percentile vs percentile")
        style(a, "stake percentile among the 670", f"{block} percentile (dashed: tier cutoffs)", grid=None)
        out[f"{block}_pct"] = {"spearman": round(float(rho_p), 3), "pearson": round(float(r_p), 3)}

        if block == "reliability":
            title = f"Reliability barely depends on stake (ρ = {rho:.2f})"
            sub = ("The same relation three ways. Bigger validators are only slightly more reliable: Low is 32% of the smallest band, "
                   "20–23% of the middle bands and 10% above 1M SOL, while High is about 20% everywhere but the smallest band. "
                   "Stake weighting alone still gives 12% of picks to Low-reliability validators, which is why the proposed rule "
                   "excludes them directly.")
        else:
            title = f"Timeliness is weakly related to stake (ρ = {rho:.2f}); the effect sits above 1M SOL"
            sub = ("The same relation three ways. Stake accounts for only about a tenth of the spread in timeliness, and the rise is not "
                   "steady: High timeliness is 18% below 50k SOL, 10% at 50k–200k, 24% at 200k–1M and 47% above 1M. Stake "
                   "weighting already leans toward the most timely (largest) validators, so the rule adds no timeliness tilt, "
                   "which would also pull picks into the hubs.")
        finish(fig, f"t{i}_{block}_vs_stake.png", title, sub,
               "Spearman is the same on raw values and percentiles (it uses ranks); Pearson differs")
    (config.tiers_dir() / "score_vs_stake.json").write_text(json.dumps(out, indent=1) + "\n")
    return out


def run():
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 9})
    s = pd.read_parquet(config.tiers_dir() / "scores.parquet")
    f = pd.read_parquet(config.features_path())
    panel = pd.read_parquet(config.panel_path())
    score_distributions(s)
    reliability_vs_timeliness(s)
    feature_distributions(s)
    feature_pairs(s)
    network_improvement(panel)
    robustness_figures(robustness(panel, s))
    stake_quintiles(s)
    timeliness_by_place(s, panel)
    by_client(s)
    exposure_groups(s, panel)
    incident_composition(panel)
    survivorship(f)
    tier_sizes(s)
    top_bottom(s)
    worst_overlap(s)
    tier_meaning(s)
    elite_funnel(s)
    largest_ten(s)
    score_vs_stake(s)
    print(f"tier figures: {len(list(out_dir().glob('*.png')))} written -> {out_dir()}")


if __name__ == "__main__":
    run()
