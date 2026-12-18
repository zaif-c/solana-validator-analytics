"""Figures for the stake comparison (decision #50), written to reports/figures/compare/c01–c09.

Called by src.compare.run() with its results; not a pipeline stage of its own.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src import config  # noqa: E402
from src.compare import RULE_LABEL, RULES  # noqa: E402
from src.history import GRID, OTHER, SERIES, TEXT, TEXT2  # noqa: E402
from src.tier_figures import FLAG_C, ORDER, TIER_C, finish, legend, panel_title, style  # noqa: E402

RULE_C = {"stake": "#5a5a5a", "exclude_low": SERIES[0], "cap": SERIES[3], "exclude_cap": SERIES[1], "equal": OTHER}
SHORT = {"stake": "Stake only\n(today)", "exclude_low": "Minus\nLow", "cap": "20%\ncap",
         "exclude_cap": "PROPOSED\nboth", "equal": "Equal\nodds"}


def folder():
    return config.figures_dir() / "compare"


def save(fig, name, title, subtitle, note=""):
    finish(fig, name, title, subtitle, note, folder=folder())


def scorecard(bt):
    m = bt[bt["variant"].isin(RULES)]
    panels = [("incident_share", "Picks on a validator with an incident", "% of picks per epoch", 100, "lower"),
              ("skip_ratio", "Skipped blocks among picks", "× the network's rate", 1, "lower"),
              ("lateness", "Vote lateness of picks", "× the epoch's typical validator", 1, "lower"),
              ("largest_metro", "Largest metro's share of picks", "% of picks", 100, "lower"),
              ("largest_network", "Largest network's share of picks", "% of picks", 100, "lower"),
              ("picks_moved", "Cost: picks moved away from stake", "% of picks", 100, "lower")]
    fig, ax = plt.subplots(2, 3, figsize=(15, 8))
    for a, (col, title, unit, k, _) in zip(ax.flat, panels):
        g = m.groupby("variant")[col]
        mean, lo, hi = g.mean().reindex(RULES) * k, g.min().reindex(RULES) * k, g.max().reindex(RULES) * k
        x = np.arange(len(RULES))
        a.bar(x, mean, color=[RULE_C[r] for r in RULES], width=0.7)
        a.errorbar(x, mean, yerr=[mean - lo, hi - mean], fmt="none", ecolor=TEXT2, elinewidth=1, capsize=3)
        for xx, v in zip(x, mean):
            a.text(xx, v, f"{v:.2f}" if k == 1 else f"{v:.1f}", ha="center", va="bottom", fontsize=8.5, color=TEXT,
                   bbox=dict(facecolor="white", edgecolor="none", pad=0.5, alpha=0.8))
        if col in ("largest_metro", "largest_network"):
            a.axhline(20, color=SERIES[1], lw=1, ls="--")
        a.set_xticks(x, [SHORT[r] for r in RULES], fontsize=8)
        panel_title(a, title)
        style(a, "", unit)
    save(fig, "c01_rule_scorecard.png", "The proposed rule picks more reliable, less concentrated relays for a modest cost",
         f"Each rule is built from the previous {config.COMPARE_LOOKBACK} epochs and scored on the next {config.COMPARE_TEST} it "
         f"has not seen, in {m['test_first'].nunique()} rolling windows. Bars: mean over windows; whiskers: best and worst window. "
         "Lower is better in every panel; dashed line: Alpenglow's 20% offline allowance.")


def backtest_windows(bt):
    m = bt[bt["variant"].isin(RULES)]
    fig, ax = plt.subplots(1, 2, figsize=(14, 4.6))
    for a, col, title, k in ((ax[0], "incident_share", "Picks on a validator with an incident (%)", 100),
                             (ax[1], "largest_metro", "Largest metro's share of picks (%)", 100)):
        for r in RULES:
            d = m[m["variant"] == r].sort_values("test_first")
            a.plot(d["test_first"], d[col] * k, marker="o", ms=4, lw=2.4 if r == "exclude_cap" else 1.4,
                   color=RULE_C[r], label=RULE_LABEL[r], zorder=3 if r == "exclude_cap" else 2)
        if col == "largest_metro":
            a.axhline(20, color=SERIES[1], lw=1, ls="--")
        panel_title(a, title)
        style(a, "first epoch of the 20-epoch test window", "")
    p = m.pivot(index="test_first", columns="variant", values="incident_share")
    wins = int((p["exclude_cap"] < p["stake"]).sum())
    legend(ax[1], loc="upper left", bbox_to_anchor=(1.0, 1.0))
    save(fig, "c02_backtest_windows.png", f"Out of sample, the proposed rule beats stake weighting in {wins} of {len(p)} windows",
         "Every point is a rule built only from earlier epochs and scored on the next 20. The ranking holds across the window, "
         "so the gain is not one lucky period. The cap keeps the largest metro at or under 20% even as validators move.")


def stress(st):
    v = ["stake", "exclude_low", "cap", "exclude_cap", "cap cap10%", "exclude_cap low20% cap10%"]
    lab = {**{r: RULE_LABEL[r] for r in RULES}, "cap cap10%": "Stake, 10% group cap",
           "exclude_cap low20% cap10%": "Minus Low + 10% cap"}
    col = {**RULE_C, "cap cap10%": "#f2c45a", "exclude_cap low20% cap10%": "#f7a07a"}
    big = st[st["variant"] == "stake"].sort_values("stake_share", ascending=False)["group"].head(6).tolist()
    fig, ax = plt.subplots(1, 2, figsize=(15, 5.2), gridspec_kw={"width_ratios": [1.3, 1]})
    a = ax[0]
    y = np.arange(len(big))[::-1]
    h = 0.8 / len(v)
    for i, name in enumerate(v):
        d = st[st["variant"] == name].set_index("group").reindex(big)
        vals = (d["p_fail_adv20"] * 100).clip(lower=1e-4)
        a.barh(y + (len(v) / 2 - i - 0.5) * h, vals, height=h, color=col[name], label=lab[name])
    a.set_xscale("log")
    a.set_xlim(1e-4, 100)
    a.set_xticks([1e-4, 1e-3, 1e-2, 0.1, 1, 10, 100], ["0.0001%", "0.001%", "0.01%", "0.1%", "1%", "10%", "100%"])
    a.set_yticks(y, big)
    panel_title(a, "Chance a slice fails if the group goes down, with 20% adversarial stake")
    style(a, "share of slices with fewer than 32 of 64 relays correct (log scale)", "", grid="x")
    legend(a, loc="lower right", fontsize=7.5)
    a = ax[1]
    top = big[0]
    advs = [0, 5, 10, 15, 20, 25]
    for name in v:
        d = st[(st["variant"] == name) & (st["group"] == top)].iloc[0]
        a.plot(advs, [max(d[f"p_fail_adv{x}"] * 100, 1e-4) for x in advs], marker="o", color=col[name], lw=2, label=lab[name])
    a.set_yscale("log")
    a.set_ylim(1e-4, 100)
    a.axvline(20, color=TEXT2, lw=0.8, ls=":")
    panel_title(a, f"{top} outage: how much adversarial stake it takes")
    style(a, "adversarial stake outside the group (% of picks)", "slices failing (%, log)")
    save(fig, "c03_stress_test.png", "A Frankfurt or TeraSwitch outage plus a 20% adversary breaks ~29% of slices; the 20% cap cuts it about tenfold",
         "Rotor sends each slice to 64 relays drawn by PS-P sampling and needs 32 correct (Alpenglow white paper). A group outage "
         "alone never breaks a slice. On top of the 20% adversarial stake Alpenglow allows, a 27% group leaves too little margin. "
         "A 20% cap brings the worst case to 1.5–3% (exactly Alpenglow's 20+20 envelope); a 10% cap to about 0.01%, at a higher "
         "cost. Stake at epoch 1023.", f"{config.PSP_SLICES:,} simulated slices per rule; bars at the left edge are ≤ 0.0001%")


def pick_shares(sc, probs):
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.8), sharey=True)
    specs = [("reliability_tier", ORDER, TIER_C, "Reliability tier"), ("timeliness_tier", ORDER, TIER_C, "Timeliness tier"),
             ("exposure", ["large", "medium", "small"], FLAG_C, "Exposure flag")]
    for a, (col, order, colors, title) in zip(ax, specs):
        left = np.zeros(len(RULES))
        for k in order:
            v = np.array([probs[r][sc[col] == k].sum() * 100 for r in RULES])
            a.barh(range(len(RULES))[::-1], v, left=left, color=colors[k], edgecolor="white", label=k)
            for i, (vv, l0) in enumerate(zip(v, left)):
                if vv >= 6:
                    a.text(l0 + vv / 2, len(RULES) - 1 - i, f"{vv:.0f}%", ha="center", va="center", fontsize=8,
                           color=TEXT if colors[k] == "#c9c9c9" else "white")
            left += v
        a.set_yticks(range(len(RULES))[::-1], [RULE_LABEL[r] for r in RULES])
        a.set_xlim(0, 100)
        panel_title(a, title)
        style(a, "share of picks (%)", "", grid=None)
        legend(a, loc="lower center", bbox_to_anchor=(0.5, -0.32), ncols=3)
    save(fig, "c04_pick_shares.png", "Where each rule's picks go",
         "Final snapshot: whole-window tiers and stake at epoch 1023. Stake weighting gives 12% of picks to Low-reliability "
         "validators and almost half to the two large groups; the proposed rule removes the first and cuts the second.")


def who_pays(sc, probs):
    s = sc["stake_sol"] / sc["stake_sol"].sum()
    band = pd.cut(sc["stake_sol"], config.STAKE_BANDS_SOL, labels=config.STAKE_BAND_LABELS, right=False)
    p = probs["exclude_cap"]
    fig, ax = plt.subplots(1, 2, figsize=(14, 4.6))
    a = ax[0]
    d = pd.DataFrame({"stake": s.groupby(band, observed=False).sum(), "picks": p.groupby(band, observed=False).sum()}) * 100
    x = np.arange(len(d))
    a.bar(x - 0.2, d["stake"], width=0.4, color=RULE_C["stake"], label="stake share (= picks today)")
    a.bar(x + 0.2, d["picks"], width=0.4, color=RULE_C["exclude_cap"], label="picks under the proposed rule")
    for xx, (sv, pv) in enumerate(zip(d["stake"], d["picks"])):
        a.text(xx + 0.2, pv + 0.6, f"{pv - sv:+.1f}", ha="center", fontsize=8.5, color=TEXT)
    n = band.value_counts().reindex(config.STAKE_BAND_LABELS)
    a.set_xticks(x, [f"{b} SOL\n({k} validators)" for b, k in zip(d.index, n)])
    panel_title(a, "By stake band (change in points above the bar)")
    style(a, "", "% of picks")
    legend(a, loc="upper left")
    a = ax[1]
    ratio = (p / s).replace([np.inf, -np.inf], np.nan)
    groups = sc["exposure_group"].where(sc["exposure"] == "large", "not in a large group")
    for k, (g, c) in enumerate([("not in a large group", SERIES[0])] + [(g, SERIES[1]) for g in groups[groups != "not in a large group"].value_counts().index[:2]]):
        r = ratio[groups == g]
        a.hist(r[s[groups == g] > 0], bins=np.linspace(0, 2, 41), alpha=0.75, color=c if k < 2 else SERIES[4],
               label=f"{g} ({len(r)})")
    a.axvline(1, color=TEXT2, lw=0.8, ls=":")
    panel_title(a, "Picks per unit of stake, proposed rule")
    style(a, "pick share ÷ stake share (1 = same as today; 0 = excluded)", "validators")
    legend(a, loc="upper left")
    save(fig, "c05_who_pays.png", "Who gives up picks: Low-reliability validators and the two big hubs",
         "Under the proposed rule, Low-reliability validators get no picks, Frankfurt validators get 0.79× their stake's picks, "
         "TeraSwitch validators outside Frankfurt stay at 1.0×, and everyone else gets 1.39×. By size the change is small. "
         "Gaming pressure: a validator gains picks by leaving a big hub or avoiding a Low reliability score, which is the behavior "
         "the rule wants.")


def sensitivity(bt):
    m = bt.groupby("variant").mean(numeric_only=True)
    fig, ax = plt.subplots(1, 2, figsize=(14, 5))
    for a, ycol, ylab in ((ax[0], "incident_share", "picks on a validator with an incident (%)"),
                          (ax[1], "largest_network", "largest network's share of picks (%)")):
        for name, r in m.iterrows():
            rule = bt.loc[bt["variant"] == name, "rule"].iloc[0]
            c = RULE_C.get(rule, OTHER)
            main = name in RULES
            a.scatter(r["picks_moved"] * 100, r[ycol] * 100, s=90 if main else 45, color=c, edgecolor=TEXT if main else "white",
                      zorder=3)
            short = {"stake": "stake only", "exclude_low": "minus Low", "cap": "20% cap", "exclude_cap": "PROPOSED",
                     "equal": "equal odds"}
            lab = short[name] if main else (name.replace("exclude_cap ", "both ").replace("exclude_low ", "minus ")
                                            .replace("cap cap", "cap ").replace("low", "L").replace("cap", "C").replace("%", ""))
            if main or ycol == "incident_share":
                a.annotate(lab, (r["picks_moved"] * 100, r[ycol] * 100), xytext=(5, 3), textcoords="offset points",
                           fontsize=8 if main else 7, color=TEXT if main else TEXT2, fontweight="bold" if name == "exclude_cap" else None)
        if ycol == "largest_network":
            a.axhline(20, color=SERIES[1], lw=1, ls="--")
        style(a, "cost: picks moved away from stake (%)", ylab, grid="both")
        panel_title(a, "Quality vs cost" if ycol == "incident_share" else "Concentration vs cost")
    save(fig, "c06_sensitivity.png", "The result does not hinge on the 20% cutoffs",
         "Each point is a rule variant, averaged over the rolling windows. Labels: L = Low cutoff (bottom 10, 20 or 30% of "
         "reliability), C = group cap (10% or 20%). Toward the lower left is better. Every exclusion-plus-cap variant beats stake "
         "weighting on both axes; a 10% cap roughly doubles the cost.")


def replay(rep):
    d = rep[rep["variant"].isin(["stake", "exclude_cap"])].pivot(index="epoch", columns="variant", values="incident_share") * 100
    fig, ax = plt.subplots(1, 2, figsize=(15, 4.6), gridspec_kw={"width_ratios": [2.2, 1]})
    a = ax[0]
    a.plot(d.index, d["stake"], color=RULE_C["stake"], lw=1.3, label=RULE_LABEL["stake"])
    a.plot(d.index, d["exclude_cap"], color=RULE_C["exclude_cap"], lw=1.3, label=RULE_LABEL["exclude_cap"])
    worst = d["exclude_cap"].nlargest(3)
    for e, v in worst.items():
        a.annotate(f"epoch {e}", (e, v), xytext=(0, 6), textcoords="offset points", ha="center", fontsize=7.5, color=TEXT2)
    panel_title(a, "Share of picks on a validator having an incident, each test epoch")
    style(a, "epoch", "% of picks")
    legend(a, loc="upper right")
    a = ax[1]
    q = [0.5, 0.9, 0.99, 1.0]
    vals = d.quantile(q)
    x = np.arange(len(q))
    a.bar(x - 0.2, vals["stake"], width=0.4, color=RULE_C["stake"], label="stake only")
    a.bar(x + 0.2, vals["exclude_cap"], width=0.4, color=RULE_C["exclude_cap"], label="proposed")
    for xx, (s1, s2) in enumerate(zip(vals["stake"], vals["exclude_cap"])):
        a.text(xx - 0.2, s1, f"{s1:.1f}", ha="center", va="bottom", fontsize=8)
        a.text(xx + 0.2, s2, f"{s2:.1f}", ha="center", va="bottom", fontsize=8)
    a.set_xticks(x, ["typical\nepoch", "1 in 10\nepochs", "1 in 100\nepochs", "worst\nepoch"])
    panel_title(a, "Typical and bad epochs")
    style(a, "", "% of picks")
    save(fig, "c07_failure_replay.png", "Replaying real failures: the typical epoch improves, the worst epochs do not",
         "Every epoch of the backtest's test windows, with rules built only from earlier epochs. The proposed rule cuts the typical "
         "epoch by about a quarter. In the worst epochs it does slightly worse: the cap moves picks into mid-sized groups that "
         "also failed together (epoch 924: 19 validators on Cherry Servers, 5.7% of stake, across 5 networks; epoch 943: "
         "London, 3.5%). Grouping by provider (a later area) would target this.")


def stake_bands(sc):
    band = pd.cut(sc["stake_sol"], config.STAKE_BANDS_SOL, labels=config.STAKE_BAND_LABELS, right=False)
    fig, ax = plt.subplots(1, 3, figsize=(16, 4.6))
    for a, col in zip(ax[:2], ("reliability_tier", "timeliness_tier")):
        ct = pd.crosstab(band, sc[col], normalize="index")[ORDER] * 100
        bottom = np.zeros(len(ct))
        for t in ORDER:
            a.bar(range(len(ct)), ct[t], bottom=bottom, color=TIER_C[t], edgecolor="white", label=t)
            for i, (v, b0) in enumerate(zip(ct[t], bottom)):
                if v >= 5:
                    a.text(i, b0 + v / 2, f"{v:.0f}%", ha="center", va="center", fontsize=8, color=TEXT if t == "Middle" else "white")
            bottom += ct[t].values
        n = band.value_counts().reindex(config.STAKE_BAND_LABELS)
        a.set_xticks(range(len(ct)), [f"{b}\n({k})" for b, k in zip(ct.index, n)])
        panel_title(a, f"{col.split('_')[0].capitalize()} tier by stake band")
        style(a, "stake (SOL); validators in brackets", "% of the band")
    legend(ax[1], loc="upper left", bbox_to_anchor=(1, 1))
    a = ax[2]
    large = sc["exposure"] == "large"
    x = np.arange(len(config.STAKE_BAND_LABELS))
    for off, m, c, lab in ((-0.2, large, SERIES[1], "in a large group"), (0.2, ~large, SERIES[0], "elsewhere")):
        v = sc[m].groupby(band[m], observed=False)["timeliness_pct"].median().reindex(config.STAKE_BAND_LABELS) * 100
        a.bar(x + off, v, width=0.4, color=c, label=lab)
        for xx, vv in zip(x + off, v):
            if pd.notna(vv):
                a.text(xx, vv + 1, f"{vv:.0f}", ha="center", fontsize=8, color=TEXT)
    a.axhline(50, color=TEXT2, lw=0.8, ls=":")
    a.set_xticks(x, config.STAKE_BAND_LABELS)
    panel_title(a, "Timeliness within stake bands")
    style(a, "stake (SOL)", "median timeliness percentile")
    legend(a, loc="upper left")
    save(fig, "c08_stake_bands.png", "Stake is weakly tied to timeliness, barely to reliability; below 1M SOL, hubs are more timely",
         "Fixed stake bands. Reliability is spread across sizes (only the smallest band has notably more Low), so stake weighting "
         "does not buy reliability; timeliness is weakly related to stake, mostly through the largest band. Below 1M SOL, validators in the large groups are much more timely "
         "than others of the same size, so part of the timeliness edge is location; among the largest validators it reverses.")


def cap_choice(bt, st):
    """The headline 20% cap vs the safer 10% cap (both with Low excluded), against stake weighting."""
    v = ["stake", "exclude_cap", "exclude_cap low20% cap10%"]
    lab = {"stake": "Stake only\n(today)", "exclude_cap": "PROPOSED\n20% cap", "exclude_cap low20% cap10%": "Safer option\n10% cap"}
    col = {"stake": RULE_C["stake"], "exclude_cap": RULE_C["exclude_cap"], "exclude_cap low20% cap10%": "#f7a07a"}
    m = bt.groupby("variant").mean(numeric_only=True).reindex(v)
    worst = st.groupby("variant")["p_fail_adv20"].max().reindex(v)
    panels = [(worst * 100, "Worst-case slice failure", "% of slices (largest group down + 20% adversary)", True),
              (m["largest_network"] * 100, "Largest network's share of picks", "% of picks", False),
              (m["incident_share"] * 100, "Picks on a validator with an incident", "% of picks per epoch", False),
              (m["picks_moved"] * 100, "Cost: picks moved away from stake", "% of picks", False)]
    fig, ax = plt.subplots(1, 4, figsize=(16, 4.6))
    for a, (vals, title, unit, logy) in zip(ax, panels):
        x = np.arange(len(v))
        a.bar(x, vals.clip(lower=1e-3) if logy else vals, color=[col[k] for k in v], width=0.65)
        for xx, val in zip(x, vals):
            txt = (f"{val:.2f}" if val >= 0.1 else f"{val:.3f}") if logy else f"{val:.1f}"
            a.text(xx, max(val, 1e-3) * (1.15 if logy else 1) + (0 if logy else 0.01 * vals.max()), txt, ha="center", va="bottom",
                   fontsize=9, color=TEXT)
        if logy:
            a.set_yscale("log")
            a.set_ylim(1e-3, 200)
        a.set_xticks(x, [lab[k] for k in v], fontsize=8.5)
        panel_title(a, title)
        style(a, "", unit)
    save(fig, "c09_cap_choice.png", "The 20% cap is the recommendation; a 10% cap is the safer option at about twice the cost",
         "Both exclude Low reliability. The 20% cap matches Alpenglow's own 20 + 20 assumption and moves 19% of picks; in the "
         "worst case (a capped group down plus a 20% adversary) about 3% of slices still fail. A 10% cap leaves almost no tail "
         "(~0.02%) but moves about 42% of picks and gives back a little reliability (2.16% → 2.29%). Means over the 12 rolling windows; "
         "worst case simulated on stake at epoch 1023.")


def from_saved():
    """Redraw the figures from data/processed/compare without re-running the comparison."""
    from src.compare import final_snapshot
    d = config.compare_dir()
    picks = pd.read_parquet(d / "final_picks.parquet").drop(columns="stake_sol")
    run(pd.read_csv(d / "backtest.csv"), pd.read_csv(d / "replay.csv"), pd.read_csv(d / "stress.csv"),
        final_snapshot(), {c: picks[c] for c in picks.columns})


def run(bt, rep, st, sc, probs):
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 9})
    scorecard(bt)
    backtest_windows(bt)
    stress(st)
    pick_shares(sc, probs)
    who_pays(sc, probs)
    sensitivity(bt)
    replay(rep)
    stake_bands(sc)
    cap_choice(bt, st)


if __name__ == "__main__":
    from_saved()
