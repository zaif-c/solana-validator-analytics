"""Tests for the relay features and block scores, on a small synthetic panel."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src import config, features, tiers

FIRST, LAST = 1, 6


def panel_rows(node, epochs, eff, cpvs=15.99, leader=1000, skipped=2, stake=100, metro="Frankfurt",
               country="Germany", asn=1, family="Agave"):
    return [{"epoch": e, "node_id": node, "in_population": True, "vote_credit_efficiency": eff(e) if callable(eff) else eff,
             "credits_per_voted_slot": cpvs, "leader_slots": leader, "skipped_slots": skipped, "stake_sol": stake,
             "name": node, "client_family": family, "client_name": family, "country": country, "metro": metro,
             "asn": asn, "asn_label": f"AS{asn}"} for e in epochs]


@pytest.fixture()
def panel(monkeypatch):
    monkeypatch.setattr(config, "TIER_MIN_EPOCHS", 3)
    eps = range(FIRST, LAST + 1)
    # Network loss level: 2% early, 0.2% later, and a very quiet last epoch (0.02%).
    early_loss = lambda e: 0.02 if e <= 3 else 0.0002 if e == LAST else 0.002
    rows = []
    for i in range(9):                                   # a typical crowd: loss = the epoch level
        rows += panel_rows(f"T{i}", eps, lambda e: 1 - early_loss(e), asn=10 + i)
    rows += panel_rows("DOUBLE", eps, lambda e: 1 - 2 * early_loss(e))           # always 2x typical loss
    rows += panel_rows("EARLY", range(1, 4), lambda e: 1 - early_loss(e))        # typical, but only early, then left
    rows += panel_rows("SPIKE", eps, lambda e: 1 - (0.05 if e == 5 else early_loss(e)))
    rows += panel_rows("SMALLSPIKE", eps, lambda e: 1 - (0.0015 if e == LAST else early_loss(e)))  # 7x a tiny median
    rows += panel_rows("SKIPPY", eps, 1 - 0.002, skipped=20)                    # 10x the crowd's skips
    rows += panel_rows("FEWSLOTS", eps, 1 - 0.002, leader=1, skipped=1)         # skips its only slot each epoch
    rows += panel_rows("NOMETRO", eps, 1 - 0.002, metro=None, country="Japan", asn=None)
    rows += panel_rows("SHORT", range(5, 7), 1 - 0.002)                          # too few epochs
    # Geolocation flaps: mostly Amsterdam; and a node tied 3-3 whose latest label is Paris.
    rows += [dict(r, metro="Frankfurt" if r["epoch"] == 2 else "Amsterdam", country="Netherlands", asn=30)
             for r in panel_rows("FLAP", eps, 1 - 0.002)]
    rows += [dict(r, metro="Paris" if r["epoch"] % 2 == 0 else "Lyon", country="France", asn=31)
             for r in panel_rows("TIE", eps, 1 - 0.002)]
    return pd.DataFrame(rows)


def test_losses_are_relative_to_each_epoch(panel):
    f = features.node_features(panel, FIRST, LAST)
    assert f.loc["T0", "typical_loss"] == pytest.approx(1.0)
    assert f.loc["DOUBLE", "typical_loss"] == pytest.approx(2.0)
    # Present only in the high-loss early epochs, but typical for them: not penalized for its era.
    assert f.loc["EARLY", "typical_loss"] == pytest.approx(1.0)


def test_incident_needs_both_multiple_and_floor(panel):
    f = features.node_features(panel, FIRST, LAST)
    assert f.loc["SPIKE", "n_incidents"] == 1                # 0.05 vs a 0.002 median: > 3x and > 0.2%
    assert f.loc["SMALLSPIKE", "n_incidents"] == 0           # 0.15% is 7x the quiet epoch's median, but under the 0.2% floor
    assert f.loc["DOUBLE", "n_incidents"] == 0               # 2x is not an incident


def test_skip_ratio_is_epoch_relative_and_shrunk(panel):
    f = features.node_features(panel, FIRST, LAST)
    assert f.loc["SKIPPY", "skip_ratio"] > 3 * f.loc["T0", "skip_ratio"]
    assert bool(f.loc["SKIPPY", "skip_flag"])
    # 100% skip rate on 6 leader slots: the prior keeps it from being ranked as the worst by luck.
    assert f.loc["FEWSLOTS", "skip_rate_pooled"] == 1.0
    assert f.loc["FEWSLOTS", "skip_ratio"] < f.loc["SKIPPY", "skip_ratio"]


def test_eligibility_and_exposure(panel):
    f = features.node_features(panel, FIRST, LAST)
    assert f.loc["T0", "eligibility"] == "eligible"
    assert f.loc["EARLY", "eligibility"] == f"not in the population at epoch {LAST}" and not f.loc["EARLY", "eligible"]
    assert f.loc["SHORT", "eligibility"] == "fewer than 3 epochs"
    # Unknown metro falls back to country; unknown network never forms a group.
    assert f.loc["NOMETRO", "location"] == "Japan" and f.loc["NOMETRO", "location_level"] == "country"
    assert np.isnan(f.loc["NOMETRO", "network_share"])


def test_exposure_uses_usual_labels_and_group_medians(panel):
    f = features.node_features(panel, FIRST, LAST)
    assert f.loc["FLAP", "location"] == "Amsterdam"       # its most common metro, not one epoch's
    assert f.loc["TIE", "location"] == "Paris"            # a tie goes to the latest label
    # Group size: median over epochs of the group's stake share, each node in its usual group.
    pop = panel[panel.in_population]
    totals = pop.groupby("epoch").stake_sol.sum()
    frankfurt = pop[pop.node_id.isin(f.index[f.location == "Frankfurt"])].groupby("epoch").stake_sol.sum()
    assert f.loc["T0", "location_share"] == pytest.approx((frankfurt / totals).median())
    # As reported, Frankfurt briefly includes FLAP (epoch 2): the reported range is wider.
    assert f.loc["T0", "location_share_reported_p75"] >= f.loc["T0", "location_share_max"] - 1e-12


def test_normal_scores_orientation_ties_and_nulls():
    z = tiers.normal_scores(pd.Series([0.5, 1.0, 1.0, 2.0, np.nan], index=list("abcde")))
    assert z["a"] > z["b"] == z["c"] > z["d"]               # lower raw value = better = higher score
    assert np.isnan(z["e"])


def test_block_score_needs_every_feature(panel):
    f = features.node_features(panel, FIRST, LAST)
    e = f[f["eligible"]]
    s = tiers.block_scores(e)
    assert "exposure_score" not in s                         # exposure is a flag, not a score (#45)
    assert s.loc["SKIPPY", "reliability_score"] < s.loc["T0", "reliability_score"]
    # typical_loss is context only (not scored): 2x the typical loss doesn't lower reliability.
    assert s.loc["DOUBLE", "reliability_score"] == pytest.approx(s.loc["T0", "reliability_score"])
    assert s["reliability_pct"].dropna().between(0, 1).all()


def test_tiers_percentiles_guardrails_and_exposure_lines():
    n = 10
    sc = pd.DataFrame({
        "reliability_pct": np.linspace(0.1, 1.0, n), "timeliness_pct": np.linspace(0.1, 1.0, n),
        "incident_rate": [0.0] * n, "skip_flag": [False] * n,
        "location_share": [0.01] * n, "network_share": [0.01] * n, "stake_share": [0.1] * n,
        "location": ["X"] * n, "location_level": ["metro"] * n, "asn_label": ["AS1"] * n,
    }, index=[f"N{i}" for i in range(n)])
    sc.loc["N9", "incident_rate"] = 0.2            # top score, but incidents in 20% of epochs
    sc.loc["N8", "skip_flag"] = True
    sc.loc["N5", "location_share"] = 0.25           # one group >= 20%
    sc.loc["N4", "network_share"] = 0.07            # between the lines
    sc.loc["N3", "network_share"] = np.nan          # unknown network: no exposure flag
    sc.loc["N2", "location_share"] = 0.19           # under 20%, but its range reaches it
    for g in ("location", "network"):
        for s in ("min", "reported_p25"):
            sc[f"{g}_share_{s}"] = sc[f"{g}_share"]
        for s in ("max", "reported_p75"):
            sc[f"{g}_share_{s}"] = sc[f"{g}_share"]
    sc.loc["N2", "location_share_reported_p75"] = 0.205
    t = tiers.assign_tiers(sc)
    assert t.loc["N0", "timeliness_tier"] == "Low" and t.loc["N1", "timeliness_tier"] == "Low"   # pct <= 0.2
    assert t.loc["N9", "timeliness_tier"] == "High" and t.loc["N5", "timeliness_tier"] == "Middle"
    assert t.loc["N9", "reliability_tier"] == "Low" and "incidents" in t.loc["N9", "reliability_guardrail"]
    assert t.loc["N8", "reliability_tier"] == "Low" and "skips" in t.loc["N8", "reliability_guardrail"]
    assert t.loc["N7", "reliability_tier"] == "Middle" and t.loc["N7", "reliability_guardrail"] == ""
    assert t.loc["N5", "exposure"] == "large" and t.loc["N4", "exposure"] == "medium"
    assert t.loc["N0", "exposure"] == "small" and pd.isna(t.loc["N3", "exposure"])
    assert t.loc["N2", "exposure"] == "medium" and t.loc["N2", "exposure_near_line"]
    assert not t.loc["N5", "exposure_near_line"] and t.loc["N5", "exposure_group"] == "X (metro)"
