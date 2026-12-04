"""Validate the panel and flag problem epochs. Read-only: it never changes the data.

Writes under data/processed/v3/checks/:

    epoch_checks.csv   one row per epoch: counts, reconciliation with /epoch_data,
                       range violations, missing-data stake shares, unknown-group
                       shares, metric medians
    epoch_flags.csv    one row per (epoch, flag) with the reason
    coverage.csv       share of population rows with each field, per epoch
    type_drift.csv     fields whose JSON type changes across epochs
    checks.json        summary, thresholds used, hard-stop results

Hard stops (raise SystemExit): unmapped client stake above the threshold
(decision #27 b); a numeric field arriving as text; duplicate (epoch, node) keys.

    python -m src.checks
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src import config, panel as panel_mod

VOTE_METRICS = ["participation", "credits_per_voted_slot", "vote_credit_efficiency"]
METRICS = [*VOTE_METRICS, "skip_rate"]   # analysis-ready columns (decision #29)
NUMERIC_FIELDS = ["activated_stake", "stake_percentage", "leader_slots", "blocks_produced", "voted_slots",
                  "vote_credits", "avg_credit_per_voted_slot", "epoch_credits", "asn"]


def wmedian(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.median()) if len(x) else np.nan


def per_epoch(pop: pd.DataFrame, listed: pd.DataFrame, ep: pd.DataFrame) -> pd.DataFrame:
    g = pop.groupby("epoch")
    out = pd.DataFrame({
        "n_listed": listed.groupby("epoch").size(),
        "n_population": g.size(),
        "stake_population": g["stake_sol"].sum(),
        "stake_listed": listed.groupby("epoch")["stake_sol"].sum(),
        "n_cpvs_over_16": g["flag_cpvs_over_16"].sum(),
        "n_participation_over_1": g["flag_participation_over_1"].sum(),
        "n_voted_slots_zero_with_credits": g["flag_voted_slots_zero_with_credits"].sum(),
        "n_voted_slots_bad": g["flag_voted_slots_bad"].sum(),
        "n_credits_over_max": g["flag_credits_over_max"].sum(),
        "n_votes_missing": g["flag_votes_missing"].sum(),
        "n_version_family_mismatch": g["flag_version_family_mismatch"].sum(),
        "n_null_identity": listed.groupby("epoch")["flag_null_identity"].sum(),
    }).reset_index()
    # skip-rate consistency: computed vs Trillium's 2-decimal string
    d = (pop["skip_rate"] - pop["skip_rate_trillium"]).abs()
    out = out.merge(pop.assign(_bad=d > 0.0006).groupby("epoch")["_bad"].sum().rename("n_skip_mismatch").reset_index(),
                    on="epoch", how="left")
    # how each vote metric's analysis-ready value was produced (decision #29)
    for m in VOTE_METRICS:
        for src in ["rescaled", "capped", "dropped", "missing"]:
            out = out.merge(pop.assign(_s=pop[f"{m}_source"].eq(src)).groupby("epoch")["_s"].sum()
                            .rename(f"n_{m}_{src}").reset_index(), on="epoch", how="left")
    # share of population stake without a usable (analysis-ready) value, per metric
    for m in METRICS:
        miss = pop[m].isna()
        out = out.merge(
            pop.assign(_m=pop["stake_sol"].where(miss, 0)).groupby("epoch")
            .apply(lambda x: x["_m"].sum() / x["stake_sol"].sum(), include_groups=False)
            .rename(f"missing_stake_share_{m}").reset_index(), on="epoch", how="left")
    # unknown share of stake per grouping (unknown never counts toward a group; decision #14)
    for dim in config.GROUP_DIMENSIONS:
        unk = pop[dim].isna() | pop[dim].isin(["unmapped", "unverified"]) if dim == "client_family" else pop[dim].isna()
        out = out.merge(
            pop.assign(_u=pop["stake_sol"].where(unk, 0)).groupby("epoch")
            .apply(lambda x: x["_u"].sum() / x["stake_sol"].sum(), include_groups=False)
            .rename(f"unknown_stake_share_{dim}").reset_index(), on="epoch", how="left")
    unm = pop["client_family"].eq("unmapped")
    out = out.merge(pop.assign(_u=pop["stake_sol"].where(unm, 0)).groupby("epoch")
                    .apply(lambda x: x["_u"].sum() / x["stake_sol"].sum(), include_groups=False)
                    .rename("unmapped_client_stake_share").reset_index(), on="epoch", how="left")
    # medians (equal-weighted) for the jump detector; skip rate pooled (most nodes sit at 0)
    med = g[["participation", "credits_per_voted_slot", "vote_credit_efficiency"]].median()
    med.columns = [f"median_{c}" for c in med.columns]
    med["pooled_skip_rate"] = g["skipped_slots"].sum() / g["leader_slots"].sum()
    out = out.merge(med.reset_index(), on="epoch", how="left")
    # reconciliation with /epoch_data
    out = out.merge(ep[["epoch", "start_time", "slots_in_epoch", "total_active_validators", "total_active_stake",
                        "voted_slots_rescale_factor"]],
                    on="epoch", how="left", validate="one_to_one")
    out["count_diff_vs_trillium"] = out["n_population"] - out["total_active_validators"]
    out["stake_rel_diff_vs_trillium"] = out["stake_listed"] / out["total_active_stake"] - 1
    return out.sort_values("epoch").reset_index(drop=True)


def jump_flags(ec: pd.DataFrame) -> list[dict]:
    """(d): a median moving > JUMP_FACTOR x its usual neighbor-to-neighbor change, or the
    population count changing > COUNT_JUMP in one epoch."""
    flags = []
    series = ["median_participation", "median_credits_per_voted_slot", "median_vote_credit_efficiency", "pooled_skip_rate"]
    for s in series:
        x = ec[s].astype(float).to_numpy()
        if len(x) < 5:
            continue
        step = np.abs(np.diff(x))
        usual = pd.Series(step).rolling(21, center=True, min_periods=5).median().to_numpy()
        for i in range(1, len(x) - 1):
            if np.isnan([x[i - 1], x[i + 1]]).all() or np.isnan(x[i]):   # dropped epochs: nothing to compare
                continue
            nb = np.nanmedian([x[i - 1], x[i + 1]])
            dev = abs(x[i] - nb)
            base = np.nanmedian([usual[i - 1], usual[min(i, len(usual) - 1)]])
            floor = 1e-6 * max(abs(nb), 1e-9)
            if dev > config.JUMP_FACTOR * max(base, floor) and dev > floor:
                flags.append({"epoch": int(ec["epoch"].iloc[i]), "flag": f"jump_{s}",
                              "detail": f"{s}={x[i]:.6g} vs neighbors {nb:.6g} (usual step {base:.3g})"})
    n = ec["n_population"].astype(float).to_numpy()
    for i in range(1, len(n)):
        ch = n[i] / n[i - 1] - 1
        if abs(ch) > config.COUNT_JUMP:
            flags.append({"epoch": int(ec["epoch"].iloc[i]), "flag": "jump_population_count",
                          "detail": f"population {int(n[i-1])} -> {int(n[i])} ({ch:+.1%})"})
    return flags


def epoch_flags(ec: pd.DataFrame) -> pd.DataFrame:
    flags = []
    for _, r in ec.iterrows():
        e = int(r["epoch"])
        if e in config.KNOWN_PROBLEM_EPOCHS:
            flags.append({"epoch": e, "flag": "known_problem", "detail": config.KNOWN_PROBLEM_EPOCHS[e]})
        if config.STAKE_CORRECTION_PERIOD[0] <= e <= config.STAKE_CORRECTION_PERIOD[1]:
            flags.append({"epoch": e, "flag": "stake_correction_period",
                          "detail": "Trillium: ~510 unconfirmed activated_stake rows in 552-851, not identified"})
        if r["n_cpvs_over_16"]:
            flags.append({"epoch": e, "flag": "cpvs_over_16",
                          "detail": f"{int(r['n_cpvs_over_16'])} population rows have credits per voted slot > 16 (impossible under TVC)"})
        if r["n_participation_over_1"]:
            flags.append({"epoch": e, "flag": "participation_over_1",
                          "detail": f"{int(r['n_participation_over_1'])} population rows have voted_slots > slots in epoch"})
        if r["n_voted_slots_zero_with_credits"]:
            flags.append({"epoch": e, "flag": "voted_slots_zero_with_credits",
                          "detail": f"{int(r['n_voted_slots_zero_with_credits'])} population rows report 0 voted slots but earned vote credits"})
        if r["n_credits_over_max"]:
            flags.append({"epoch": e, "flag": "credits_over_max",
                          "detail": f"{int(r['n_credits_over_max'])} population rows have vote credits > 6,912,000"})
        if pd.notna(r["voted_slots_rescale_factor"]):
            flags.append({"epoch": e, "flag": "voted_slots_rescaled",
                          "detail": f"voted_slots undercounted by x{r['voted_slots_rescale_factor']:.4f} for everyone; "
                                    "participation and credits per voted slot rescaled"})
        for m in VOTE_METRICS:
            if r[f"n_{m}_dropped"]:
                flags.append({"epoch": e, "flag": f"dropped_{m}",
                              "detail": f"{int(r[f'n_{m}_dropped'])} population rows have {m} dropped (decision #29)"})
        for m in METRICS:
            v = r[f"missing_stake_share_{m}"]
            if v > config.MISSING_STAKE_FLAG:
                flags.append({"epoch": e, "flag": f"missing_{m}",
                              "detail": f"{v:.2%} of population stake has no usable {m} (missing or dropped)"})
        if r["slots_in_epoch"] != config.SLOTS_PER_EPOCH:
            flags.append({"epoch": e, "flag": "epoch_length", "detail": f"{r['slots_in_epoch']} slots"})
        if r["n_skip_mismatch"]:
            flags.append({"epoch": e, "flag": "skip_rate_mismatch",
                          "detail": f"{int(r['n_skip_mismatch'])} rows where computed skip rate != Trillium's"})
        if abs(r["count_diff_vs_trillium"]) > 0.01 * r["total_active_validators"]:
            flags.append({"epoch": e, "flag": "population_count_mismatch",
                          "detail": f"population {int(r['n_population'])} vs Trillium's {int(r['total_active_validators'])} "
                                    "(likely rows missing leader-slot data)"})
        if abs(r["stake_rel_diff_vs_trillium"]) > 0.005:
            flags.append({"epoch": e, "flag": "stake_total_mismatch",
                          "detail": f"listed stake vs Trillium total: {r['stake_rel_diff_vs_trillium']:+.2%}"})
    flags += jump_flags(ec)
    return pd.DataFrame(flags, columns=["epoch", "flag", "detail"]).sort_values(["epoch", "flag"]).reset_index(drop=True)


def coverage(pop: pd.DataFrame) -> pd.DataFrame:
    cols = ["stake_sol", "leader_slots", "blocks_produced", "voted_slots", "vote_credits", "credits_per_voted_slot_raw",
            "epoch_credits", "client_name", "version", "country", "metro", "city", "asn", "provider", "identity"]
    return pop.groupby("epoch")[cols].agg(lambda s: s.notna().mean()).reset_index()


def type_drift(ft: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    real = ft[~ft["type"].isin(["NoneType", "absent"])]
    kinds = real.assign(kind=real["type"].replace({"int": "number", "float": "number"}))
    per_field = kinds.groupby("field")["kind"].agg(lambda s: sorted(set(s)))
    drift = per_field[per_field.map(len) > 1]
    stops = [f"{f} arrives as {k}" for f, k in per_field.items() if f in NUMERIC_FIELDS and k != ["number"]]
    absent = ft[ft["type"] == "absent"].groupby("field")["epoch"].agg(lambda s: f"{s.min()}-{s.max()} ({s.nunique()} epochs)")
    table = pd.DataFrame({"kinds": per_field.map(", ".join)})
    table["drifts"] = table.index.isin(drift.index)
    table["absent_in"] = absent.reindex(table.index)
    return table.reset_index(), stops


def run() -> dict:
    df, ep = panel_mod.load()
    pop = df[df["in_population"]]
    if df.duplicated(["epoch", "node_id"]).any():
        raise SystemExit("duplicate (epoch, node_id) rows in the panel")
    ec = per_epoch(pop, df, ep)
    flags = epoch_flags(ec)
    cov = coverage(pop)
    ft = pd.read_csv(config.checks_dir() / "field_types.csv")
    td, type_stops = type_drift(ft)
    links = pd.read_csv(config.checks_dir() / "node_links.csv")
    big_links = links[links["n_keys"] > config.MAX_LINK_KEYS]

    unmapped = pop[pop["client_family"].eq("unmapped")]
    unmapped_share = unmapped["stake_sol"].sum() / pop["stake_sol"].sum()
    unverified_share = pop.loc[pop["client_family"].eq("unverified"), "stake_sol"].sum() / pop["stake_sol"].sum()
    stops = list(type_stops)
    if unmapped_share > config.UNMAPPED_CLIENT_STAKE_STOP:
        names = unmapped.groupby("client_name")["stake_sol"].sum().sort_values(ascending=False)
        stops.append(f"unmapped client stake {unmapped_share:.2%} > {config.UNMAPPED_CLIENT_STAKE_STOP:.1%}: "
                     + ", ".join(f"{k} ({v/pop['stake_sol'].sum():.2%})" for k, v in names.items()))

    cd = config.checks_dir()
    ec.to_csv(cd / "epoch_checks.csv", index=False)
    flags.to_csv(cd / "epoch_flags.csv", index=False)
    cov.to_csv(cd / "coverage.csv", index=False)
    td.to_csv(cd / "type_drift.csv", index=False)

    by_flag = flags[flags["flag"] != "stake_correction_period"].groupby("flag")["epoch"].agg(lambda s: sorted(set(s)))
    summary = {
        "epochs": [int(ec["epoch"].min()), int(ec["epoch"].max())],
        "n_epochs": int(len(ec)),
        "panel_rows": int(len(df)),
        "population_rows": int(len(pop)),
        "nodes_in_population": int(pop["node_id"].nunique()),
        "set_aside_rows": df.loc[~df["in_population"], "population_reason"].value_counts().to_dict(),
        "population_vs_trillium_count": {
            "max_abs_diff": int(ec["count_diff_vs_trillium"].abs().max()),
            "epochs_with_diff": int((ec["count_diff_vs_trillium"] != 0).sum())},
        "stake_vs_trillium_total": {
            "max_abs_rel_diff": float(ec["stake_rel_diff_vs_trillium"].abs().max())},
        "skip_rate_mismatch_rows": int(ec["n_skip_mismatch"].sum()),
        "epoch_length_ok": bool((ec["slots_in_epoch"] == config.SLOTS_PER_EPOCH).all()),
        "unmapped_client_stake_share": float(unmapped_share),
        "unverified_client_stake_share": float(unverified_share),
        "version_family_mismatch_rows": int(pop["flag_version_family_mismatch"].sum()),
        "voted_slots_rescale_factors": {int(k): round(float(v), 5) for k, v in
                                        ep.set_index("epoch")["voted_slots_rescale_factor"].dropna().items()},
        "vote_metric_sources": {m: pop[f"{m}_source"].value_counts().to_dict() for m in VOTE_METRICS},
        "node_links_over_limit": big_links[["node_id", "n_identities", "n_vote_accounts", "n_keys"]].to_dict("records"),
        "fields_with_type_drift": td.loc[td["drifts"], "field"].tolist(),
        "flagged_epochs": {k: v for k, v in by_flag.items()},
        "thresholds": {"missing_stake_flag": config.MISSING_STAKE_FLAG,
                       "unmapped_client_stake_stop": config.UNMAPPED_CLIENT_STAKE_STOP,
                       "max_link_keys": config.MAX_LINK_KEYS, "jump_factor": config.JUMP_FACTOR,
                       "count_jump": config.COUNT_JUMP},
        "hard_stops": stops,
    }
    (cd / "checks.json").write_text(json.dumps(summary, indent=1, default=str) + "\n")
    print(f"checks: {len(ec)} epochs, {len(flags)} flags "
          f"({flags['flag'].ne('stake_correction_period').sum()} excluding the stake-correction tag) -> {cd}")
    for k, v in summary["flagged_epochs"].items():
        print(f"  {k}: {v if len(v) <= 12 else v[:12] + ['...']}")
    if stops:
        raise SystemExit("HARD STOP:\n  " + "\n  ".join(stops))
    return summary


if __name__ == "__main__":
    run()
