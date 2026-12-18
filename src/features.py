"""Relay features: one row per node, built from the panel (phase 2; decisions #37-#45).

Every performance feature is **epoch-relative**: a node's value in an epoch is compared
with that epoch's network median (or network rate) before epochs are combined. This
removes changes that hit everyone (the ~7x network-wide improvement in credit loss, the
slot-time change at 1020, network-wide incidents) and the era effect: a node that only
existed in the high-loss early epochs isn't penalized for when it existed.

Features (all "lower is better"):
- typical_loss: median over the node's epochs of (1 - efficiency) / epoch median loss.
  1.0 = a typical node; 0.7 = loses 30% fewer credits than typical.
- incident_rate: share of the node's epochs with loss > INCIDENT_MULTIPLE x the epoch
  median and > INCIDENT_MIN_LOSS.
- skip_ratio: skipped leader slots / the skips expected at each epoch's network skip
  rate, with SKIP_PRIOR_EXPECTED pseudo-counts pulling it toward 1.
- lateness: median over epochs of (1 - credits per voted slot / 16) / epoch median.

Exposure (decision #45; not a score, a property of the node's groups):
- location, asn: the node's usual metro (its country when the metro is unknown) and network,
  the most common label over the window's last EXPOSURE_EPOCHS epochs (ties: the latest).
  Geolocation flaps between epochs, so one epoch's label is noisy.
- location_share, network_share: the median over those epochs of the group's stake share,
  each node counted in its usual group; _min / _max give the range.
- *_reported_p25 / _p75: the quartiles of the group's share as reported (each epoch's own
  labels), which show how far label noise moves it; quartiles so that a one-epoch lookup
  glitch (e.g. 1018) doesn't count.

A node is eligible for a tier when it is in the population at the window's last epoch
and has >= TIER_MIN_EPOCHS epochs in the window. Nodes that left are kept (not eligible)
for the survivorship check. A feature with fewer than TIER_MIN_EPOCHS usable epochs is
left null rather than estimated from a few epochs.

    python -m src.features
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import config


def _relative(values: pd.Series, epochs: pd.Series) -> pd.Series:
    """values / the epoch's median value (over rows with a value). Null where the median is 0."""
    med = values.groupby(epochs).transform("median")
    return values / med.where(med > 0)


def _usual(rows: pd.DataFrame, col: str) -> pd.Series:
    """Per node, its most common non-null value of col; ties go to the value seen latest."""
    r = rows.dropna(subset=[col])
    g = r.groupby(["node_id", col], dropna=True)["epoch"].agg(["size", "max"]).reset_index()
    g = g.sort_values(["node_id", "size", "max"], ascending=[True, False, False])
    return g.drop_duplicates("node_id").set_index("node_id")[col]


def _group_shares(rows: pd.DataFrame, labels: pd.Series) -> pd.DataFrame:
    """Per group: median, min, max and quartiles over epochs of its stake share, where each row is
    counted in the group given by labels (aligned to rows). Groups absent in an epoch
    count as 0 there. Unknown labels never form a group (#14)."""
    share = rows["stake_sol"].astype(float).groupby([rows["epoch"], labels], observed=True).sum().unstack(fill_value=0.0)
    share = share.div(rows.groupby("epoch")["stake_sol"].sum(), axis=0)
    return pd.DataFrame({"median": share.median(), "min": share.min(), "max": share.max(),
                         "p25": share.quantile(0.25), "p75": share.quantile(0.75)})


def exposure_groups(pop: pd.DataFrame, last: int) -> pd.DataFrame:
    """Usual groups and group sizes over the window's last EXPOSURE_EPOCHS epochs (#45)."""
    recent = pop[pop["epoch"] > last - config.EXPOSURE_EPOCHS].copy()
    recent["location"] = recent["metro"].fillna(recent["country"])
    out = pd.DataFrame({"location": _usual(recent, "location"), "metro": _usual(recent, "metro"),
                        "country": _usual(recent, "country"), "asn": _usual(recent, "asn")})
    out["location_level"] = np.where(out["metro"].notna(), "metro", np.where(out["country"].notna(), "country", None))
    labels = recent.dropna(subset=["asn"]).groupby("asn")["asn_label"].agg(
        lambda x: x.mode().iat[0] if x.notna().any() else None)
    out["asn_label"] = out["asn"].map(labels)
    for col, name in (("location", "location"), ("asn", "network"), ("country", "country")):
        usual = _group_shares(recent, recent["node_id"].map(out[col]))
        reported = _group_shares(recent, recent[col])
        out[f"{name}_share"] = out[col].map(usual["median"])
        if name != "country":
            out[f"{name}_share_min"] = out[col].map(usual["min"])
            out[f"{name}_share_max"] = out[col].map(usual["max"])
            out[f"{name}_share_reported_p25"] = out[col].map(reported["p25"])
            out[f"{name}_share_reported_p75"] = out[col].map(reported["p75"])
    return out


def epoch_rows(panel: pd.DataFrame, first: int, last: int) -> pd.DataFrame:
    """Population rows for epochs first..last with the per-epoch inputs of the features:
    incident (0/1), rel_loss, rel_late and expected_skips, each against that epoch's network."""
    pop = panel[panel["in_population"].astype(bool) & panel["epoch"].between(first, last)].copy()
    ep = pop["epoch"]
    # Credit loss (on-chain efficiency), epoch-relative.
    loss = 1 - pop["vote_credit_efficiency"]
    epoch_median_loss = loss.groupby(ep).transform("median")
    pop["rel_loss"] = _relative(loss, ep)
    incident = (loss > config.INCIDENT_MULTIPLE * epoch_median_loss) & (loss > config.INCIDENT_MIN_LOSS)
    pop["incident"] = incident.astype(float).where(loss.notna())

    # Lateness (credits per voted slot below 16), epoch-relative.
    pop["rel_late"] = _relative(1 - pop["credits_per_voted_slot"] / config.TVC_MAX_CREDITS_PER_SLOT, ep)

    # Skips vs what the network's rate that epoch would predict.
    leader = pop["leader_slots"].astype(float)
    skipped = pop["skipped_slots"].astype(float)
    net_rate = skipped.groupby(ep).transform("sum") / leader.groupby(ep).transform("sum")
    pop["expected_skips"] = leader * net_rate

    return pop


def node_features(panel: pd.DataFrame, first: int | None = None, last: int | None = None) -> pd.DataFrame:
    """One row per node in the population for epochs first..last (default: the whole window)."""
    first = config.EPOCH_FIRST if first is None else first
    last = config.EPOCH_LAST if last is None else last
    pop = epoch_rows(panel, first, last)

    g = pop.groupby("node_id")
    f = pd.DataFrame({
        "n_epochs": g["epoch"].nunique(),
        "first_epoch": g["epoch"].min(),
        "last_epoch": g["epoch"].max(),
        "n_loss_epochs": g["rel_loss"].count(),
        "typical_loss": g["rel_loss"].median(),
        "incident_rate": g["incident"].mean(),
        "n_incidents": g["incident"].sum(),
        "n_lateness_epochs": g["rel_late"].count(),
        "lateness": g["rel_late"].median(),
        "leader_slots": g["leader_slots"].sum().astype(float),
        "skipped_slots": g["skipped_slots"].sum().astype(float),
        "expected_skips": g["expected_skips"].sum(),
    })
    f["skip_rate_pooled"] = f["skipped_slots"] / f["leader_slots"]
    k = config.SKIP_PRIOR_EXPECTED
    f["skip_ratio"] = (f["skipped_slots"] + k) / (f["expected_skips"] + k)
    f["skip_flag"] = f["skip_ratio"] > config.SKIP_FLAG_RATIO

    # Features need enough usable epochs.
    few_loss = f["n_loss_epochs"] < config.TIER_MIN_EPOCHS
    f.loc[few_loss, ["typical_loss", "incident_rate"]] = np.nan
    f.loc[f["n_lateness_epochs"] < config.TIER_MIN_EPOCHS, "lateness"] = np.nan

    # Attributes at the window's last epoch.
    end = pop[pop["epoch"] == last].copy()
    end["stake_share"] = end["stake_sol"] / end["stake_sol"].sum()
    keep = ["node_id", "name", "stake_sol", "stake_share", "client_family", "client_name"]
    f = f.join(end[keep].set_index("node_id"))
    f = f.join(exposure_groups(pop, last))
    f["in_final_pool"] = f.index.isin(end["node_id"])

    f["eligible"] = f["in_final_pool"] & (f["n_epochs"] >= config.TIER_MIN_EPOCHS)
    f["eligibility"] = np.select(
        [f["eligible"], ~f["in_final_pool"]],
        ["eligible", f"not in the population at epoch {last}"],
        default=f"fewer than {config.TIER_MIN_EPOCHS} epochs",
    )
    f.index.name = "node_id"
    return f.sort_values(["eligible", "stake_sol"], ascending=False)


def build() -> pd.DataFrame:
    panel = pd.read_parquet(config.panel_path())
    f = node_features(panel)
    out = config.features_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    f.to_parquet(out)
    n = f["eligible"].sum()
    print(f"features: {len(f):,} nodes, {n:,} eligible (in the population at {config.EPOCH_LAST}, "
          f">= {config.TIER_MIN_EPOCHS} epochs) -> {out}")
    return f


if __name__ == "__main__":
    build()
