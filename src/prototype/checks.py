"""Data-quality report on the joined validator table. Read-only.

    python -m src.prototype.checks [--refresh]
"""
from __future__ import annotations

import argparse
import json

import pandas as pd

from src.prototype import config


def run_checks(df: pd.DataFrame) -> dict:
    staked = df[df["stake_sol"] > 0]
    total = staked["stake_sol"].sum()

    def stake_share(mask) -> float:
        return float(staked.loc[mask.reindex(staked.index, fill_value=False), "stake_sol"].sum() / total)

    rep: dict = {}
    rep["rows"] = {
        "vote_accounts": int(len(df)),
        "staked": int(len(staked)),
        "zero_stake": int((df["stake_sol"] <= 0).sum()),
        "delinquent": int(df["delinquent"].sum()),
        "delinquent_stake_share": stake_share(df["delinquent"]),
        "duplicate_vote_pubkeys": int(df["vote_pubkey"].duplicated().sum()),
    }
    rep["joins"] = {
        "missing_stakewiz": int((~df["in_stakewiz"]).sum()),
        "missing_stakewiz_stake_share": stake_share(~df["in_stakewiz"]),
        "missing_gossip": int((~df["in_gossip"]).sum()),
        "missing_gossip_stake_share": stake_share(~df["in_gossip"]),
    }
    rep["fields_missing"] = {
        c: {"n": int(df[c].isna().sum()), "stake_share": stake_share(df[c].isna())}
        for c in ["country", "city", "asn", "ip_org", "vote_success", "uptime", "rel_credits", "skip_rate"]
    }
    rep["clients"] = {
        "unknown_client": int((df["client_id"] == config.UNKNOWN).sum()),
        "gossip_vs_stakewiz_disagree": int(
            (df["client_id_gossip"].notna() & df["client_id_stakewiz"].notna()
             & (df["client_id_gossip"] != config.UNKNOWN)
             & (df["client_id_gossip"] != df["client_id_stakewiz"])).sum()
        ),
        "counts": df["client_id"].value_counts().to_dict(),
    }
    rep["identity"] = {
        "nodes_with_multiple_vote_accounts": int(df.loc[df["nodes_vote_accounts"] > 1, "node_pubkey"].nunique()),
        "max_vote_accounts_per_node": int(df["nodes_vote_accounts"].max()),
        "gossip_ips_shared_by_multiple_nodes": int(
            df.dropna(subset=["gossip_ip"]).groupby("gossip_ip")["node_pubkey"].nunique().gt(1).sum()
        ),
    }
    rep["performance"] = {
        "no_leader_slots_this_epoch": int((df["leader_slots"] == 0).sum()),
        "staked_with_zero_credit_epochs": int(((staked["min_rel_credits"] == 0)).sum()),
        "rel_credits_quantiles": staked["rel_credits"].quantile([0, .05, .25, .5, .75, .95, 1]).round(4).to_dict(),
        # Does a validator's credits-per-SOL rank persist from one epoch to the next?
        # Low values mean rel_credits is too noisy to use as a reliability metric.
        "rel_credits_epoch_to_epoch_spearman": float(
            staked[["rel_credits_last", "rel_credits_prev"]].corr("spearman").iat[0, 1]
        ),
    }
    return rep


def print_report(rep: dict) -> None:
    for section, body in rep.items():
        print(f"\n== {section} ==")
        for k, v in body.items():
            if isinstance(v, float):
                v = f"{v:.4f}"
            print(f"  {k}: {v}")


def run(df: pd.DataFrame, refresh: bool = False) -> dict:
    out = config.checks_path()
    if out.exists() and not refresh:
        print(f"[checks] cached: {out}")
        return json.loads(out.read_text())
    rep = run_checks(df)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2, default=str))
    print_report(rep)
    return rep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    run(pd.read_parquet(config.validators_path()), a.refresh)


if __name__ == "__main__":
    main()
