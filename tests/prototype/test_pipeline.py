"""Build and analyze a small synthetic snapshot end to end (no network)."""
import numpy as np
import pandas as pd
import pytest

from src.prototype import analysis, build, checks, config

EPOCH = 1103
SOL = config.LAMPORTS_PER_SOL


def synthetic_snapshot(n: int = 60, seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    countries = ["Germany", "United States", "Netherlands", "Japan"]
    clients = ["AgaveBam", "JitoLabs", "Firedancer", "HarmonicFiredancer", "Unknown(7)"]
    current, delinquent, nodes, sw, bp = [], [], [], [], {}
    for i in range(n):
        stake = float(rng.lognormal(11, 1.5))
        credits, acc = [], 1_000_000
        for e in range(EPOCH - 4, EPOCH + 1):
            gain = int(stake * 145_000 * rng.uniform(0.9, 1.1))
            credits.append([e, acc + gain, acc])
            acc += gain
        acct = {
            "votePubkey": f"vote{i}", "nodePubkey": f"node{i}",
            "activatedStake": int(stake * SOL), "commission": int(rng.choice([0, 5, 10, 100])),
            "epochVoteAccount": True, "lastVote": 1, "rootSlot": 1, "epochCredits": credits,
        }
        (delinquent if i % 15 == 14 else current).append(acct)
        if i % 20 != 19:  # some nodes missing from gossip
            nodes.append({"pubkey": f"node{i}", "clientId": clients[i % len(clients)],
                          "version": "4.4.2", "gossip": f"10.0.0.{i}:8001"})
        leader = int(rng.integers(0, 50)) if i % 10 else 0
        bp[f"node{i}"] = [leader, leader - int(rng.integers(0, 2)) if leader else 0]
        if i % 25 != 24:  # some missing from Stakewiz
            sw.append({
                "vote_identity": f"vote{i}", "name": f"V{i}", "client": clients[i % len(clients)],
                "ip_country": countries[i % len(countries)], "ip_city": f"City{i % 6}",
                "ip_asn": f"AS{100 + i % 7}", "ip_org": f"Org{i % 7}", "ip_latitude": "50.1",
                "ip_longitude": "8.6", "is_jito": bool(i % 3), "vote_success": 99.5 if i % 15 != 14 else 0,
                "uptime": 100, "skip_rate": 0, "wiz_score": 90, "first_epoch_with_stake": 500 + i,
            })
    return {
        "manifest": {"epoch": EPOCH},
        "getVoteAccounts": {"current": current, "delinquent": delinquent},
        "getClusterNodes": nodes,
        "getBlockProduction": {"value": {"byIdentity": bp}},
        "stakewiz_validators": sw,
    }


@pytest.fixture(scope="module")
def validators():
    return build.build_validators(synthetic_snapshot())


def test_build_one_row_per_vote_account(validators):
    assert len(validators) == 60
    assert validators["vote_pubkey"].is_unique
    assert validators["stake_sol"].is_monotonic_decreasing
    assert validators["delinquent"].sum() == 4


def test_build_joins_and_clients(validators):
    assert (~validators["in_stakewiz"]).sum() == 2
    assert (~validators["in_gossip"]).sum() == 3
    assert "Unknown(7)" not in set(validators["client_id"])
    fam = validators.set_index("client_id")["client_family"]
    assert set(fam.loc[["Firedancer", "HarmonicFiredancer"]]) == {"Firedancer"}
    assert set(fam.loc[["AgaveBam", "JitoLabs"]]) == {"Agave"}


def test_skip_rate_only_with_leader_slots(validators):
    no_slots = validators["leader_slots"] == 0
    assert validators.loc[no_slots, "skip_rate"].isna().all()
    assert validators.loc[~no_slots, "skip_rate"].between(0, 1).all()


def test_rel_credits_near_one(validators):
    assert validators["rel_credits"].median() == pytest.approx(1, abs=0.05)
    assert (validators["rel_credits"] <= build.REL_CREDITS_CAP).all()


def test_credit_performance_missing_epoch_counts_zero():
    vas = pd.DataFrame({
        "stake_sol": [1.0, 1.0, 1.0],
        "epoch_credits": [
            [[10, 100, 0], [11, 200, 100], [12, 300, 200]],
            [[10, 100, 0], [11, 200, 100], [12, 300, 200]],
            [[10, 100, 0], [12, 200, 100]],  # no record for epoch 11
        ],
    })
    perf = build.credit_performance(vas, epoch=13, n_epochs=3)
    assert perf.loc[0, "rel_credits"] == pytest.approx(1)
    assert perf.loc[2, "min_rel_credits"] == 0


def test_checks_run(validators):
    rep = checks.run_checks(validators)
    assert rep["rows"]["vote_accounts"] == 60
    assert rep["joins"]["missing_stakewiz"] == 2


def test_analysis_end_to_end(validators):
    results, tables, labeled = analysis.analyze(validators)
    conc = results["concentration"]
    assert set(conc) == set(config.CONCENTRATION_DIMENSIONS)
    for dim, d in conc.items():
        t = tables[f"concentration_{dim}"]
        assert t["stake_share"].sum() == pytest.approx(1)
        assert 0 <= d["unassigned_stake_share"] < 1
    assert results["stake"]["vote_accounts"]["n"] == 60
    rel = results["reliability"]
    assert 0 <= rel["delinquent"]["stake_share"] <= 1
    arch = results["archetypes"]
    assert arch["excluded_not_functioning"]["n"] >= 4  # the delinquent ones
    assert len(labeled) == arch["n"]
    assert arch["k"] in config.K_RANGE
