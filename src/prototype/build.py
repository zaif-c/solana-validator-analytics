"""Join a frozen snapshot into one table: one row per vote account.

Sources joined:
  getVoteAccounts     stake, commission, delinquency, recent vote credits   (key: vote pubkey)
  getBlockProduction  leader slots and blocks produced this epoch            (key: node identity)
  getClusterNodes     client build, version, gossip IP                       (key: node identity)
  Stakewiz            geolocation, ASN, hosting org, vote success, uptime    (key: vote pubkey)

    python -m src.prototype.build [--snapshot PATH] [--refresh]
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd

from src.prototype import config, snapshot as snap


# --- Per-source frames ---------------------------------------------------------
def vote_accounts_frame(va: dict) -> pd.DataFrame:
    rows = []
    for status, accounts in (("current", va["current"]), ("delinquent", va["delinquent"])):
        for a in accounts:
            rows.append({
                "vote_pubkey": a["votePubkey"],
                "node_pubkey": a["nodePubkey"],
                "stake_sol": a["activatedStake"] / config.LAMPORTS_PER_SOL,
                "commission": a["commission"],
                "delinquent": status == "delinquent",
                "epoch_vote_account": a.get("epochVoteAccount"),
                "last_vote": a.get("lastVote"),
                "root_slot": a.get("rootSlot"),
                "epoch_credits": a.get("epochCredits") or [],
            })
    return pd.DataFrame(rows)


REL_CREDITS_CAP = 2.0


def credit_performance(vas: pd.DataFrame, epoch: int, first_epoch: pd.Series | None = None,
                       n_epochs: int = config.CREDIT_EPOCHS) -> pd.DataFrame:
    """Vote credits per staked SOL, relative to the cluster median of the same epoch.

    Uses the last `n_epochs` *complete* epochs (the current epoch is partial).
    A value of 1.0 means "earned the median credits per SOL". Within the window, an
    epoch with no credit record counts as 0, unless the validator had not yet started
    (per `first_epoch`, when known). Credits are divided by *current* stake, so
    stake changes inside the window add noise.
    """
    window = list(range(epoch - n_epochs, epoch))
    cps = pd.DataFrame(index=vas.index, columns=window, dtype=float)
    for idx, (records, stake) in enumerate(zip(vas["epoch_credits"], vas["stake_sol"])):
        if stake <= 0:
            continue
        gained = {e: c - p for e, c, p in records}
        for e in window:
            cps.iat[idx, window.index(e)] = gained.get(e, 0) / stake

    staked = vas["stake_sol"] > 0
    medians = cps[staked].replace(0, np.nan).median()
    rel = cps.div(medians, axis=1)

    if first_epoch is not None:
        started = pd.DataFrame({e: first_epoch.fillna(-1) <= e for e in window}, index=vas.index)
        rel = rel.where(started)

    out = pd.DataFrame(index=vas.index)
    # Median across epochs, capped: dividing by current stake makes single epochs
    # explode when stake was recently removed.
    out["rel_credits"] = rel.median(axis=1, skipna=True).clip(upper=REL_CREDITS_CAP)
    out["rel_credits_last"] = rel[window[-1]]
    out["rel_credits_prev"] = rel[window[-2]] if len(window) > 1 else np.nan
    out["n_credit_epochs"] = rel.notna().sum(axis=1)
    out["min_rel_credits"] = rel.min(axis=1, skipna=True)
    return out


def block_production_frame(bp: dict) -> pd.DataFrame:
    by_id = bp["value"]["byIdentity"]
    df = pd.DataFrame(
        [(k, v[0], v[1]) for k, v in by_id.items()],
        columns=["node_pubkey", "leader_slots", "blocks_produced"],
    )
    df["skip_rate"] = np.where(
        df["leader_slots"] > 0, 1 - df["blocks_produced"] / df["leader_slots"].replace(0, np.nan), np.nan
    )
    return df


def _clean_client(client: object) -> str:
    if not isinstance(client, str) or not client or re.match(r"^Unknown", client):
        return config.UNKNOWN
    return client


def cluster_nodes_frame(nodes: list[dict]) -> pd.DataFrame:
    rows = []
    for n in nodes:
        gossip = n.get("gossip") or ""
        rows.append({
            "node_pubkey": n["pubkey"],
            "client_id_gossip": _clean_client(n.get("clientId")),
            "version": n.get("version"),
            "gossip_ip": gossip.rsplit(":", 1)[0] if gossip else None,
        })
    return pd.DataFrame(rows).drop_duplicates("node_pubkey")


def _blank_to_na(s: pd.Series) -> pd.Series:
    return s.replace({"": np.nan, None: np.nan})


def stakewiz_frame(sw: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(sw)
    keep = {
        "vote_identity": "vote_pubkey",
        "name": "name",
        "client": "client_id_stakewiz",
        "ip_country": "country",
        "ip_city": "city",
        "ip_asn": "asn",
        "ip_org": "ip_org",
        "ip_latitude": "lat",
        "ip_longitude": "lon",
        "is_jito": "is_jito",
        "vote_success": "vote_success",
        "uptime": "uptime",
        "skip_rate": "skip_rate_stakewiz",
        "wiz_score": "wiz_score",
        "first_epoch_with_stake": "first_epoch_with_stake",
    }
    df = df[[c for c in keep if c in df.columns]].rename(columns=keep)
    for c in ("country", "city", "asn", "ip_org", "name"):
        if c in df:
            df[c] = _blank_to_na(df[c])
    for c in ("lat", "lon", "vote_success", "uptime", "skip_rate_stakewiz", "wiz_score", "first_epoch_with_stake"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.drop_duplicates("vote_pubkey")


# --- Join ----------------------------------------------------------------------
def build_validators(data: dict) -> pd.DataFrame:
    epoch = data["manifest"]["epoch"]
    vas = vote_accounts_frame(data["getVoteAccounts"])
    sw = stakewiz_frame(data["stakewiz_validators"])
    df = vas.merge(sw, on="vote_pubkey", how="left", indicator="_sw")
    df["in_stakewiz"] = df.pop("_sw").eq("both")

    perf = credit_performance(df, epoch, df.get("first_epoch_with_stake"))
    df = pd.concat([df, perf], axis=1)

    df = df.merge(block_production_frame(data["getBlockProduction"]), on="node_pubkey", how="left")
    df[["leader_slots", "blocks_produced"]] = df[["leader_slots", "blocks_produced"]].fillna(0).astype(int)

    nodes = cluster_nodes_frame(data["getClusterNodes"])
    df = df.merge(nodes, on="node_pubkey", how="left", indicator="_g")
    df["in_gossip"] = df.pop("_g").eq("both")

    df["client_id"] = df["client_id_gossip"].where(
        df["client_id_gossip"].notna() & df["client_id_gossip"].ne(config.UNKNOWN),
        df["client_id_stakewiz"].map(_clean_client) if "client_id_stakewiz" in df else config.UNKNOWN,
    ).fillna(config.UNKNOWN)
    df["client_family"] = df["client_id"].map(config.CLIENT_FAMILY).fillna(config.UNKNOWN)

    df["asn_city"] = np.where(df["asn"].notna() & df["city"].notna(), df["asn"] + " | " + df["city"], np.nan)
    df["log_stake"] = np.log10(df["stake_sol"].clip(lower=1e-9))
    df["age_epochs"] = epoch - df["first_epoch_with_stake"]
    df["is_jito"] = df["is_jito"].astype("boolean")
    df["nodes_vote_accounts"] = df.groupby("node_pubkey")["vote_pubkey"].transform("count")
    df["epoch"] = epoch

    df = df.drop(columns=["epoch_credits"]).sort_values("stake_sol", ascending=False).reset_index(drop=True)
    df["stake_rank"] = np.arange(1, len(df) + 1)
    return df


def run(snapshot_path: Path | None = None, refresh: bool = False) -> pd.DataFrame:
    out = config.validators_path()
    if out.exists() and not refresh:
        print(f"[build] cached: {out}")
        return pd.read_parquet(out)
    snapshot_path = snapshot_path or snap.latest_snapshot()
    print(f"[build] snapshot: {snapshot_path}")
    df = build_validators(snap.load(snapshot_path))
    df.attrs["snapshot"] = snapshot_path.name
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    (out.parent / "snapshot_used.txt").write_text(snapshot_path.name + "\n")
    print(f"[build] {len(df)} vote accounts -> {out}")
    return df


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", type=Path)
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    run(a.snapshot, a.refresh)


if __name__ == "__main__":
    main()
