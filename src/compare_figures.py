"""Figures for the stake comparison (decisions #50, #55), written to reports/figures/compare/c01–c13.

Called by src.compare.run() with its results; not a pipeline stage of its own.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src import config  # noqa: E402
from src.compare import PROPOSED, RULE_LABEL, RULES  # noqa: E402
from src.history import GRID, OTHER, SERIES, TEXT, TEXT2  # noqa: E402
from src.tier_figures import FLAG_C, ORDER, TIER_C, finish, legend, panel_title, style  # noqa: E402

RULE_C = {"stake": "#5a5a5a", "exclude_low": SERIES[0], "guard_late": "#7fb8ef", "cap": SERIES[3], PROPOSED: SERIES[1],
          "exclude_cap": "#f0a46c", "equal": OTHER}
SHORT = {"stake": "Stake only\n(today)", "exclude_low": "Minus\nLow", "cap": "20%\ncap",
         "guard_late": "Minus\nlate > 2×", PROPOSED: "PROPOSED\nall three", "exclude_cap": "Minus Low\n+ cap",
         "equal": "Equal\nodds"}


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
            a.plot(d["test_first"], d[col] * k, marker="o", ms=4, lw=2.4 if r == PROPOSED else 1.4,
                   color=RULE_C[r], label=RULE_LABEL[r], zorder=3 if r == PROPOSED else 2)
        if col == "largest_metro":
            a.axhline(20, color=SERIES[1], lw=1, ls="--")
        panel_title(a, title)
        style(a, "first epoch of the 20-epoch test window", "")
    p = m.pivot(index="test_first", columns="variant", values="incident_share")
    wins = int((p[PROPOSED] < p["stake"]).sum())
    legend(ax[1], loc="upper left", bbox_to_anchor=(1.0, 1.0))
    save(fig, "c02_backtest_windows.png", f"Out of sample, the proposed rule beats stake weighting in {wins} of {len(p)} windows",
         "Every point is a rule built only from earlier epochs and scored on the next 20. The ranking holds across the window, "
         "so the gain is not one lucky period. The cap keeps the largest metro at or under 20% even as validators move.")


V10 = {"cap cap10%": "Stake, 10% group cap", "exclude_cap low20% cap10%": "Minus Low + 10% cap",
       f"{PROPOSED} cap10%": "Proposal with a 10% cap",
       "either_cap cap10%": "Minus Low on either + 10% cap"}
C10 = {"cap cap10%": "#f2c45a", "exclude_cap low20% cap10%": "#f7a07a", "either_cap cap10%": "#f9c2a8",
       f"{PROPOSED} cap10%": "#f7a07a"}
TIME_C = {"exclude_slow": "#4c9be8", "guard_late": "#7fb8ef", "tilt_time": "#a9cdf3", "slow_cap": "#e8833a",
          "tilt_cap": "#f0a46c", "exclude_either": "#2a6fb5", "either_cap": "#c2571a", "low_guard_cap": "#d96a28",
          "low_tilt_cap": "#f4b98e"}


def lab_of(name):
    from src.compare import RULE_LABEL as L
    return L.get(name, V10.get(name, name))


def col_of(name):
    return RULE_C.get(name, C10.get(name, TIME_C.get(name, OTHER)))


def log_pct_axis(a, axis="x", lo=1e-8):
    ticks = [10.0 ** e for e in range(int(np.log10(lo)), 3)]
    labels = [f"{v:g}%" if v >= 0.01 else f"1e{int(np.log10(v))}%" for v in ticks]
    (a.set_xscale if axis == "x" else a.set_yscale)("log")
    (a.set_xlim if axis == "x" else a.set_ylim)(lo, 100)
    (a.set_xticks if axis == "x" else a.set_yticks)(ticks, labels)


def stress(st):
    """Block failure (64 slices) when a big group is down and other stake fails at random."""
    v = ["stake", "exclude_low", "cap", PROPOSED, "cap cap10%", f"{PROPOSED} cap10%"]
    big = st[st["variant"] == "stake"].sort_values("stake_share", ascending=False)["group"].head(6).tolist()
    fig, ax = plt.subplots(1, 2, figsize=(15, 5.4), gridspec_kw={"width_ratios": [1.3, 1]})
    a = ax[0]
    y = np.arange(len(big))[::-1]
    h = 0.8 / len(v)
    for i, name in enumerate(v):
        d = st[st["variant"] == name].set_index("group").reindex(big)
        a.barh(y + (len(v) / 2 - i - 0.5) * h, (d["block_fail_adv10"] * 100).clip(lower=1e-8), height=h,
               color=col_of(name), label=lab_of(name))
    log_pct_axis(a, "x")
    a.set_yticks(y, big)
    panel_title(a, "Chance a block fails if the group goes down and another 10% of stake fails at random")
    style(a, "blocks failing (log scale; 64 slices per block, each needs 32 of 64 relays)", "", grid="x")
    legend(a, loc="lower right", fontsize=7.5)
    a = ax[1]
    top = big[0]
    xs = [0, 5, 10, 15, 20, 25]
    for name in v:
        d = st[(st["variant"] == name) & (st["group"] == top)].iloc[0]
        a.plot(xs, [max(d[f"block_fail_adv{x}"] * 100, 1e-8) for x in xs], marker="o", color=col_of(name), lw=2,
               label=lab_of(name))
    log_pct_axis(a, "y")
    a.axvline(10, color=TEXT2, lw=0.8, ls=":")
    panel_title(a, f"{top} down: blocks failing as other failures grow")
    style(a, "other stake failing at the same time, at random (% of stake)", "blocks failing (log)")
    fra = st[(st["group"] == top)].set_index("variant")
    save(fig, "c03_stress_test.png",
         f"A Frankfurt outage on a bad day: stake weighting loses {fra.loc['stake', 'block_fail_adv10']:.0%} of blocks, "
         f"the proposed rule {fra.loc[PROPOSED, 'block_fail_adv10']:.2%}",
         "Rotor sends each slice to 64 relays drawn by PS-P and needs 32 of them correct (Alpenglow white paper v1.2). A group "
         "outage alone almost never breaks a block. The danger is the outage plus other failures at the same time: the replay's "
         "worst epochs had about 10% of picks on failing validators. Capping every metro and network at 20% of picks keeps the "
         "rest of the network's margin. Exact PS-P model, averaged over random failure sets; stake at epoch 1023.",
         "Block failure = at least one of 64 slices fails; missing bars are below 1e-8%")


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
    p = probs[PROPOSED]
    fig, ax = plt.subplots(1, 2, figsize=(14, 4.6))
    a = ax[0]
    d = pd.DataFrame({"stake": s.groupby(band, observed=False).sum(), "picks": p.groupby(band, observed=False).sum()}) * 100
    x = np.arange(len(d))
    a.bar(x - 0.2, d["stake"], width=0.4, color=RULE_C["stake"], label="stake share (= picks today)")
    a.bar(x + 0.2, d["picks"], width=0.4, color=RULE_C[PROPOSED], label="picks under the proposed rule")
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
    fra = (sc["location"] == "Frankfurt") & (p > 0)
    tsw = sc["asn_label"].fillna("").str.startswith("TeraSwitch") & ~(sc["location"] == "Frankfurt") & (p > 0)
    rest = ~fra & ~tsw & (p > 0) & ~(sc["location"] == "Frankfurt")
    out = (p == 0)
    save(fig, "c05_who_pays.png", "Who gives up picks: the excluded validators and the two big hubs",
         f"Under the proposed rule, the {int(out.sum())} excluded validators ({s[out].sum():.0%} of stake: Low reliability or "
         f"more than 2× typically late) get no picks; Frankfurt validators get {ratio[fra].median():.2f}× their stake's picks, "
         f"TeraSwitch validators outside Frankfurt {ratio[tsw].median():.2f}×, and everyone else {ratio[rest].median():.2f}×. "
         "By size the change is small. That premium is also what a strategic adversary would collect (c13).")


def sensitivity(bt):
    m = bt.groupby("variant").mean(numeric_only=True)
    fig, ax = plt.subplots(1, 2, figsize=(14, 5))
    for a, ycol, ylab in ((ax[0], "incident_share", "picks on a validator with an incident (%)"),
                          (ax[1], "largest_network", "largest network's share of picks (%)")):
        for name, r in m.iterrows():
            rule = bt.loc[bt["variant"] == name, "rule"].iloc[0]
            if rule not in RULES:          # timeliness rules have their own figure (c10)
                continue
            c = RULE_C.get(rule, OTHER)
            main = name in RULES
            a.scatter(r["picks_moved"] * 100, r[ycol] * 100, s=90 if main else 45, color=c, edgecolor=TEXT if main else "white",
                      zorder=3)
            short = {"stake": "stake only", "exclude_low": "minus Low", "guard_late": "lateness > 2×", "cap": "20% cap",
                     PROPOSED: "PROPOSED", "equal": "equal odds"}
            if main:
                lab = short[name]
            else:
                head, _, tail = name.partition(" ")
                tail = tail.replace("low", "L").replace("cap", "C").replace("late", "G").replace("%", "")
                lab = {"exclude_low": "minus", "guard_late": "guard", "cap": "cap", PROPOSED: "prop."}.get(head, head) + " " + tail
            if main or ycol == "incident_share":
                off = (5, -11) if ("G" in lab and not main) else (5, 3)
                a.annotate(lab, (r["picks_moved"] * 100, r[ycol] * 100), xytext=off, textcoords="offset points",
                           fontsize=8 if main else 7, color=TEXT if main else TEXT2, fontweight="bold" if name == PROPOSED else None)
        if ycol == "largest_network":
            a.axhline(20, color=SERIES[1], lw=1, ls="--")
        style(a, "cost: picks moved away from stake (%)", ylab, grid="both")
        panel_title(a, "Quality vs cost" if ycol == "incident_share" else "Concentration vs cost")
    save(fig, "c06_sensitivity.png", "The result does not hinge on the cutoffs",
         "Sensitivity: the same rules with their settings changed. Each point is a variant, averaged over the rolling windows. "
         "Labels: L = Low-reliability cutoff (bottom 10, 20 or 30%), G = lateness guardrail (1.5, 2 or 3× typical), C = group cap "
         "(10% or 20%). Toward the lower left is better. Every variant of the proposal beats stake weighting on both axes; a 10% "
         "cap roughly doubles the cost (and is rejected for other reasons: see c09, c13).")


def replay(rep):
    d = rep[rep["variant"].isin(["stake", PROPOSED])].pivot(index="epoch", columns="variant", values="incident_share") * 100
    fig, ax = plt.subplots(1, 2, figsize=(15, 4.6), gridspec_kw={"width_ratios": [2.2, 1]})
    a = ax[0]
    a.plot(d.index, d["stake"], color=RULE_C["stake"], lw=1.3, label=RULE_LABEL["stake"])
    a.plot(d.index, d[PROPOSED], color=RULE_C[PROPOSED], lw=1.3, label=RULE_LABEL[PROPOSED])
    worst = d[PROPOSED].nlargest(3)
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
    a.bar(x + 0.2, vals[PROPOSED], width=0.4, color=RULE_C[PROPOSED], label="proposed")
    for xx, (s1, s2) in enumerate(zip(vals["stake"], vals[PROPOSED])):
        a.text(xx - 0.2, s1, f"{s1:.1f}", ha="center", va="bottom", fontsize=8)
        a.text(xx + 0.2, s2, f"{s2:.1f}", ha="center", va="bottom", fontsize=8)
    a.set_xticks(x, ["typical\nepoch", "1 in 10\nepochs", "1 in 100\nepochs", "worst\nepoch"])
    panel_title(a, "Typical and bad epochs")
    style(a, "", "% of picks")
    save(fig, "c07_failure_replay.png", "Replaying real failures: the typical epoch improves, the worst epochs do not",
         "Every epoch of the backtest's test windows, with rules built only from earlier epochs. The proposed rule cuts the typical "
         f"epoch from {vals['stake'].iloc[0]:.1f}% to {vals[PROPOSED].iloc[0]:.1f}%. In the worst epochs it does slightly worse: the cap moves picks into mid-sized groups that "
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


def cap_choice(bt, st, pool):
    """20% vs 10% cap: the hub-outage benefit against the strategic adversary's gain."""
    v = ["stake", PROPOSED, f"{PROPOSED} cap10%"]
    lab = {"stake": "Stake only\n(today)", PROPOSED: "PROPOSED\n20% cap", f"{PROPOSED} cap10%": "Proposal with\na 10% cap"}
    m = bt.groupby("variant").mean(numeric_only=True).reindex(v)
    fra = st[st["group"].str.startswith("Frankfurt")].set_index("variant").reindex(v)
    pl = pool.set_index("variant").reindex(v)
    panels = [(fra["block_fail_adv10"] * 100, "Frankfurt down + 10% other failures", "% of blocks failing", True),
              (m["picks_moved"] * 100, "Cost: picks moved away from stake", "% of picks", False),
              (pl["adv20_strategic_pick_share"] * 100, "A strategic 20% adversary's share of picks", "% of picks", False)]
    fig, ax = plt.subplots(1, 3, figsize=(14, 4.8))
    for a, (vals, title, unit, logy) in zip(ax, panels):
        x = np.arange(len(v))
        a.bar(x, vals.clip(lower=1e-8) if logy else vals, color=[col_of(k) for k in v], width=0.65)
        for xx, val in zip(x, vals):
            a.text(xx, max(val, 1e-8) * (1.3 if logy else 1) + (0 if logy else 0.01 * vals.max()),
                   (f"{val:.2g}%" if logy else f"{val:.1f}"), ha="center", va="bottom", fontsize=9, color=TEXT)
        if logy:
            log_pct_axis(a, "y", 1e-8)
        if "adversary" in title:
            a.axhline(20, color=TEXT2, lw=0.8, ls="--")
            a.axhline(50, color=SERIES[1], lw=0.8, ls=":")
            a.text(-0.45, 50.5, "half of picks", fontsize=7.5, color=SERIES[1], ha="left", va="bottom")
            a.set_ylim(0, 58)
        a.set_xticks(x, [lab[k] for k in v], fontsize=8.5)
        panel_title(a, title)
        style(a, "", unit)
    prem, adv = pl["max_picks_per_stake"], pl["adv20_strategic_pick_share"]
    save(fig, "c09_cap_choice.png", "A 10% cap is not safer: it hands a strategic adversary half of the picks",
         "Both versions exclude Low reliability and validators more than 2× typically late. Capping moves picks from the big "
         "groups to everyone else, so validators outside the capped groups get more picks per unit of stake "
         f"({prem[PROPOSED]:.2f}× under the 20% cap, {prem[PROPOSED + ' cap10%']:.1f}× under 10%). An adversary that keeps its "
         f"validators reliable, timely and outside the big groups collects that premium: with 20% of stake it gets "
         f"{adv[PROPOSED]:.0%} of picks under the 20% cap and {adv[PROPOSED + ' cap10%']:.0%} under 10%, enough to break most "
         "blocks on its own.",
         "Hub outage: exact PS-P, stake at 1023; cost: mean of 12 rolling windows")


PAPER_FIG20 = {"PS-P": {20: 5e-11, 30: 4e-4, 40: 0.5}, "IID": {20: 1.3e-6, 30: 1.2e-2, 40: 0.95}}  # read off the plot


def time_rules(bt, pool):
    """Timeliness rules alone and combined, against the reliability rules (#55)."""
    alone = ["stake", "exclude_low", "exclude_slow", "guard_late", "tilt_time", "exclude_either"]
    capped = ["cap", "exclude_cap", "slow_cap", "tilt_cap", "either_cap", PROPOSED, "low_tilt_cap"]
    names = alone + capped
    m = bt.groupby("variant").mean(numeric_only=True).reindex(names)
    pl = pool.set_index("variant").reindex(names)
    panels = [(m["incident_share"] * 100, "Picks on a validator with an incident", "% of picks per epoch"),
              (m["lateness"], "Vote lateness of picks", "× typical"),
              (m["picks_moved"] * 100, "Cost: picks moved from stake", "% of picks"),
              (pl["adv20_strategic_pick_share"] * 100, "Strategic 20% adversary's picks", "% of picks")]
    fig, ax = plt.subplots(1, 4, figsize=(16, 6.2), sharey=True)
    y = np.arange(len(names))[::-1].astype(float)
    y[len(alone):] -= 0.6
    for a, (vals, title, unit) in zip(ax, panels):
        a.barh(y, vals, color=[col_of(n) for n in names], height=0.75)
        for yy, v in zip(y, vals):
            a.text(v, yy, f" {v:.2f}" if unit.startswith("×") or "incident" in title else f" {v:.1f}",
                   va="center", fontsize=7.5, color=TEXT)
        ref = vals.iloc[0]
        a.axvline(ref, color=RULE_C["stake"], lw=0.8, ls=":")
        a.set_xlim(0, vals.max() * 1.22)
        panel_title(a, title)
        style(a, unit, "", grid="x")
    ax[0].set_yticks(y, [lab_of(n) for n in names], fontsize=8)
    ax[0].text(-0.02, y[len(alone)] + 0.75, "with the 20% cap ↓", transform=ax[0].get_yaxis_transform(), ha="right",
               fontsize=8, color=TEXT2, style="italic")
    g, s_ = m.loc["guard_late"], m.loc["stake"]
    save(fig, "c10_timeliness_rules.png",
         "Timeliness rules beat stake weighting too; a lateness guardrail is the cheapest",
         f"Means over the 12 rolling windows (dotted line = stake only). Excluding Low timeliness, excluding validators more "
         f"than 2× typically late, or tilting picks toward timely validators each beats stake weighting in 12 of 12 windows "
         f"on incidents, skips and lateness. The guardrail cuts lateness {1 - g['lateness'] / s_['lateness']:.0%} and incidents "
         f"{1 - g['incident_share'] / s_['incident_share']:.0%} while moving only {g['picks_moved']:.0%} of picks and barely "
         "raising a strategic adversary's share. The tilt gives an adversary the most (it rewards being in timely places, "
         "which is cheap to copy).")


def rotor_baseline(rot):
    """The white paper's Figure 20 (random crashes, block failure) reproduced on our stake, then per rule."""
    levels = [20, 30, 40]
    d = rot[rot["scenario"].isin([f"crash{c}" for c in levels])]
    fig, ax = plt.subplots(1, 2, figsize=(14, 5))
    a = ax[0]
    x = np.arange(len(levels))
    st = d[d["variant"] == "stake"].set_index("scenario")
    for k, (col, name, c) in enumerate([("psp_block", "PS-P", SERIES[0]), ("iid_block", "IID", "#9e9e9e")]):
        vals = [max(st.loc[f"crash{l}", col], 1e-14) for l in levels]
        a.bar(x + (k - 0.5) * 0.36, vals, width=0.34, color=c, label=f"{name}, our stake at epoch 1023")
        a.scatter(x + (k - 0.5) * 0.36, [PAPER_FIG20[name][l] for l in levels], marker="_", s=500, color=TEXT,
                  zorder=4, label=f"{name}, white paper Figure 20 (read off the plot)" if True else None)
    a.set_yscale("log")
    a.set_ylim(1e-12, 2)
    a.set_xticks(x, [f"{l}% of stake\ncrashed" for l in levels])
    panel_title(a, "Check: the model reproduces the white paper")
    style(a, "", "chance a block fails (log)")
    a.legend(loc="upper left", fontsize=7.5, frameon=False)
    a = ax[1]
    v = ["stake", "exclude_low", "guard_late", "cap", PROPOSED, f"{PROPOSED} cap10%"]
    w = 0.8 / len(v)
    for i, name in enumerate(v):
        s = d[d["variant"] == name].set_index("scenario")
        a.bar(x + (i - len(v) / 2 + 0.5) * w, [max(s.loc[f"crash{l}", "psp_block"], 1e-14) for l in levels], width=w,
              color=col_of(name), label=lab_of(name))
    a.set_yscale("log")
    a.set_ylim(1e-12, 2)
    a.set_xticks(x, [f"{l}% of stake\ncrashed" for l in levels])
    panel_title(a, "Each rule, random crashes, PS-P")
    style(a, "", "chance a block fails (log)")
    legend(a, loc="lower right", fontsize=7.5)
    s30 = d[d["scenario"] == "crash30"].set_index("variant")["psp_block"]
    save(fig, "c11_rotor_baseline.png",
         "Against random crashes, filters help slightly and caps hurt slightly; a 10% cap hurts a lot",
         "Left: the white paper's Figure 20 (v1.2, section 6.1: Γ = 64, γ = 32, 64 slices per block, random crashes by stake) "
         "redone on stake at epoch 1023 with an exact PS-P model; it matches the paper within its plotting precision. Right: "
         f"the same for each rule. At 30% crashed stake, stake weighting fails {s30['stake']:.1e} of blocks, excluding Low "
         f"reliability {s30['exclude_low']:.1e}, the proposal {s30[PROPOSED]:.1e}, the proposal with a 10% cap "
         f"{s30[PROPOSED + ' cap10%']:.1e}. A cap flattens the weights, so fewer relays come from PS-P's fixed bins "
         "for the largest validators, which is where its variance reduction comes from.",
         "Crashed sets: random validators up to the stated share of stake")


def cap_mechanics_fig(capm):
    order = ["PS-P on stake (no cap)", "cap before sampling (PS-P on capped)", "cap after sampling (PS-P on stake, trim)",
             "IID on capped probabilities"]
    d = capm.set_index("method").reindex(order)
    short = ["PS-P on stake\n(no cap)", "cap BEFORE\nsampling (built)", "cap AFTER\nsampling (trim)", "IID on capped\nweights"]
    cols = ["#5a5a5a", SERIES[1], SERIES[3], "#9e9e9e"]
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.8))
    x = np.arange(len(order))
    a = ax[0]
    a.bar(x, d["slice_failure"] * 100, color=cols, width=0.65)
    for xx, v in zip(x, d["slice_failure"] * 100):
        a.text(xx, v, f"{v:.1f}%", ha="center", va="bottom", fontsize=8.5, color=TEXT)
    panel_title(a, f"{d['group'].iloc[0]} down + random 20% adversary")
    style(a, "", "slices failing (%)")
    a = ax[1]
    a.bar(x - 0.18, d["down_relays_sd"], width=0.34, color=cols, alpha=0.55, label="down group's relays")
    a.bar(x + 0.18, d["adversary_relays_sd"], width=0.34, color=cols, label="adversary's relays")
    for xx, v1, v2 in zip(x, d["down_relays_sd"], d["adversary_relays_sd"]):
        a.text(xx - 0.18, v1, f"{v1:.2f}", ha="center", va="bottom", fontsize=7.5, color=TEXT)
        a.text(xx + 0.18, v2, f"{v2:.2f}", ha="center", va="bottom", fontsize=7.5, color=TEXT)
    panel_title(a, "Spread of relays per slice")
    style(a, "", "SD of relays (light = down group, dark = adversary)")
    a = ax[2]
    a.bar(x, d["pick_rate_drift_vs_capped"] * 100, color=cols, width=0.65)
    for xx, v in zip(x, d["pick_rate_drift_vs_capped"] * 100):
        a.text(xx, v, f"{v:.1f}%", ha="center", va="bottom", fontsize=8.5, color=TEXT)
    panel_title(a, "How far pick rates drift from the capped weights")
    style(a, "", "picks out of place (%)")
    for a in ax:
        a.set_xticks(x, short, fontsize=8)
    save(fig, "c12_cap_mechanics.png", "Cap before sampling: it keeps PS-P's variance reduction; capping after sampling breaks it",
         "The cap is applied to the pick probabilities, which are renormalized, and PS-P then samples from them. The alternative, "
         "sampling PS-P on stake and replacing a slice's excess relays from an over-cap group, puts a hard per-slice limit on the "
         "group (fewer failures in this scenario) but drifts 6% of picks away from the intended weights and draws the "
         "replacements independently, which widens the spread of the adversary's relays. Independent draws on the capped weights "
         "lose the variance reduction entirely.", "Monte Carlo, 20,000 slices per method, same adversary sets")


def adversary_fig(rot, pool):
    v = ["stake", "guard_late", "exclude_slow", "exclude_low", "exclude_either", "tilt_time", "cap", "exclude_cap",
         PROPOSED, "either_cap", "low_tilt_cap", "cap cap10%", f"{PROPOSED} cap10%"]
    pl = pool.set_index("variant").reindex(v)
    fig, ax = plt.subplots(1, 2, figsize=(15, 5.6), gridspec_kw={"width_ratios": [1, 1.15]})
    a = ax[0]
    y = np.arange(len(v))[::-1]
    a.barh(y, pl["adv20_strategic_pick_share"] * 100, color=[col_of(n) for n in v], height=0.7, label="placed strategically")
    a.scatter(pl["adv20_random_pick_share"] * 100, y, color=TEXT, s=14, zorder=3, label="placed at random")
    for yy, s_, n in zip(y, pl["adv20_strategic_pick_share"] * 100, pl["validators_picked"]):
        a.text(s_, yy, f" {s_:.1f}%  ({n} validators)", va="center", fontsize=7.5, color=TEXT)
    a.axvline(20, color=TEXT2, lw=0.8, ls="--")
    a.set_xlim(0, 75)
    a.set_yticks(y, [lab_of(n) for n in v], fontsize=8)
    panel_title(a, "Picks an adversary with 20% of stake gets")
    style(a, "% of picks", "", grid="x")
    a.legend(loc="center right", fontsize=7.5, frameon=False)
    a = ax[1]
    sc_ = [("adv20 strategic", "", "adversary alone"),
           ("outage + adv20 strategic", "London (metro)", "adversary + London down (12% of stake)"),
           ("outage + adv20 random", "Frankfurt (metro)", "random adversary + Frankfurt down")]
    w = 0.27
    for k, (scen, grp, name) in enumerate(sc_):
        d = rot[(rot["scenario"] == scen) & (rot["group"].fillna("") == grp)].set_index("variant").reindex(v)
        a.barh(y + (1 - k) * w, (d["psp_block"] * 100).clip(lower=1e-8), height=w,
               color=["#3b3b3b", SERIES[1], SERIES[0]][k], label=name)
    log_pct_axis(a, "x")
    a.set_yticks(y, [lab_of(n) for n in v], fontsize=8)
    panel_title(a, "Chance a block fails (strategic 20% adversary unless noted)")
    style(a, "blocks failing (log scale)", "", grid="x")
    a.legend(loc="upper center", bbox_to_anchor=(0.45, -0.12), ncol=3, fontsize=7.5, frameon=False)
    s = pl["adv20_strategic_pick_share"]
    save(fig, "c13_adversary_premium.png",
         f"The price of filtering and capping: a strategic adversary's 20% of stake becomes {s[PROPOSED]:.0%} of picks "
         "under the proposal",
         "Excluding validators and capping groups both move picks onto the validators that remain in favor, so each of them gets "
         "more picks per unit of stake. An adversary can keep its own validators reliable, timely and outside the big groups at "
         "little cost, and collect that premium. Exclusion alone costs little (20% → 22–25%); the 20% cap raises it to 25–28%; "
         "a 10% cap to 42–51%. Under the proposal, an adversary alone still breaks few blocks, but together with a mid-sized "
         "group's outage it breaks most of them. Exact PS-P model; stake at epoch 1023.",
         "Strategic = the adversary occupies the validators with the most picks per unit of stake")


def from_saved():
    """Redraw the figures from data/processed/compare without re-running the comparison."""
    from src.compare import final_snapshot
    d = config.compare_dir()
    picks = pd.read_parquet(d / "final_picks.parquet").drop(columns="stake_sol")
    run(pd.read_csv(d / "backtest.csv"), pd.read_csv(d / "replay.csv"), pd.read_csv(d / "stress.csv"),
        final_snapshot(), {c: picks[c] for c in picks.columns}, pd.read_csv(d / "rotor.csv"),
        pd.read_csv(d / "pool.csv"), pd.read_csv(d / "cap_mechanics.csv"))


def run(bt, rep, st, sc, probs, rot=None, pool=None, capm=None):
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 9})
    scorecard(bt)
    backtest_windows(bt)
    stress(st)
    pick_shares(sc, probs)
    who_pays(sc, probs)
    sensitivity(bt)
    replay(rep)
    stake_bands(sc)
    if pool is not None:
        cap_choice(bt, st, pool)
        time_rules(bt, pool)
        rotor_baseline(rot)
        cap_mechanics_fig(capm)
        adversary_fig(rot, pool)


if __name__ == "__main__":
    from_saved()
