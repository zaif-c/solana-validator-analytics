"""v3 pipeline tests on synthetic Trillium-style files (no network).

The fixture reproduces the data traps found in real Trillium samples
(docs/trillium-data-reference.md, "Data traps"), so each cleaning rule is tested
against the problem it exists for.
"""
from __future__ import annotations

import gzip
import json

import numpy as np
import pandas as pd
import pytest

from src import checks, config, fetch, history, panel

LIC = {"_Trillium_Attribution": "Fueled By Trillium | Solana", "_Trillium_License": "CC BY 4.0",
       "_Trillium_License_URL": "https://legacy.trillium.so/pages/trillium-api-documentation.html#license"}
EPOCHS = list(range(703, 711))


def row(epoch, vote, ident, stake=1_000_000, leader=100, blocks=99, voted=430_000, cpvs=15.99,
        client="Jito_Labs (1)", version="2.1.0", country="Germany", metro="Frankfurt", asn=20326,
        asn_org="TeraSwitch Networks Inc.", provider="Teraswitch", epoch_credits=None):
    credits = None if voted is None else int(voted * cpvs)
    return {
        "epoch": epoch, "identity_pubkey": ident, "vote_account_pubkey": vote, "name": vote,
        "activated_stake": stake, "stake_percentage": 1.0,
        "leader_slots": leader, "blocks_produced": blocks if leader is not None else None,
        "skip_rate": None if not leader else f"{100 * (1 - blocks / leader):.2f}",
        "voted_slots": voted, "vote_credits": credits,
        "avg_credit_per_voted_slot": None if voted is None else cpvs,
        "epoch_credits": epoch_credits if epoch_credits is not None else credits,
        "client_type": client, "version": version, "continent": "Europe", "country": country,
        "region": "Hesse", "metro": metro, "city": metro, "asn": asn, "asn_org": asn_org,
        "provider": provider, **LIC,
    }


def make_epoch(e: int) -> list[dict]:
    rows = []
    for i in range(30):   # a steady base population
        rows.append(row(e, f"V{i:02d}", f"I{i:02d}", stake=1_000_000 + 10_000 * i,
                        country="Germany" if i % 3 else "United States",
                        client="Jito_Labs (1)" if i % 4 else "Frankendancer (2)",
                        version="2.1.0" if i % 4 else "0.505.20216"))
    # identity rotation: vote account VR uses identity IR1 then IR2
    rows.append(row(e, "VR", "IR1" if e < 706 else "IR2", stake=2_000_000))
    # one identity running two vote accounts in the same epoch
    rows.append(row(e, "VM1", "IM", stake=500_000))
    rows.append(row(e, "VM2", "IM", stake=300_000))
    # two null identities (must NOT merge into one node)
    rows.append(row(e, "VN1", None, stake=1, leader=None))
    rows.append(row(e, "VN2", None, stake=1, leader=None))
    # missing vote data but full epoch credits: must stay null, never 0
    rows.append(row(e, "VX", "IX", stake=5_000_000, voted=None, epoch_credits=6_900_000))
    # set aside: no leader slots; zero stake
    rows.append(row(e, "VS", "IS", stake=50, leader=None))
    rows.append(row(e, "VZ", "IZ", stake=0))
    # sentinels and label variants
    rows.append(row(e, "VU", "IU", client="Unknown (null)", provider="", country="Czech Republic"))
    rows.append(row(e, "VC", "IC", country="Czechia", provider="TERASWITCH", asn_org="TeraSwitch Networks Inc"))
    rows.append(row(e, "VH9", "IH9", client="Harmonic_Firedancer (9)", version="0.708.1"))
    # an impossible value (credits per voted slot > 16)
    rows.append(row(e, "VI", "II", cpvs=16.4 if e == 707 else 15.99))
    return rows


def write_raw(e: int, rows: list[dict], epoch_data: dict | None = None) -> None:
    for ep_, body in (("validator_rewards", rows),
                      ("epoch_data", epoch_data or {"epoch": e, "epoch_start_slot": e * 432_000,
                                                    "epoch_end_slot": e * 432_000 + 431_999,
                                                    "min_block_time_calendar": f"2024-11-{e - 700 + 10:02d}T00:00:00",
                                                    "max_block_time_calendar": f"2024-11-{e - 700 + 11:02d}T00:00:00",
                                                    "total_active_validators": 37,
                                                    "total_active_stake": sum(r["activated_stake"] for r in rows),
                                                    **LIC})):
        p = config.raw_path(ep_, e)
        p.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(p, "wb") as fh:
            fh.write(json.dumps(body).encode())


@pytest.fixture(autouse=True)
def isolated_reports(tmp_path, monkeypatch):
    """No test may write figures into the real reports/ folder."""
    monkeypatch.setenv("SVA_REPORTS_DIR", str(tmp_path / "reports"))


@pytest.fixture()
def built(tmp_path, monkeypatch):
    monkeypatch.setenv("SVA_DATA_DIR", str(tmp_path))
    for e in EPOCHS:
        write_raw(e, make_epoch(e))
    df, ep = panel.build()
    return df, ep, tmp_path


def test_population_and_set_aside(built):
    df, _, _ = built
    e = df[df.epoch == 703].set_index("vote_account")
    assert not e.loc["VS", "in_population"] and e.loc["VS", "population_reason"] == "no leader slots"
    assert not e.loc["VZ", "in_population"] and e.loc["VZ", "population_reason"] == "zero stake"
    assert e.loc["V00", "in_population"]


def test_identity_rotation_links_one_node(built):
    df, _, _ = built
    ids = df[df.vote_account == "VR"]
    assert ids["identity"].nunique() == 2 and ids["node_id"].nunique() == 1


def test_null_identities_do_not_merge(built):
    df, _, _ = built
    n = df[(df.epoch == 703) & df.vote_account.isin(["VN1", "VN2"])]
    assert len(n) == 2 and n["node_id"].nunique() == 2
    assert n["flag_null_identity"].all()


def test_multi_vote_identity_collapses_with_summed_stake(built):
    df, _, _ = built
    m = df[(df.epoch == 703) & (df.identity == "IM")]
    assert len(m) == 1
    assert m["stake_sol"].iloc[0] == 800_000 and m["n_vote_accounts"].iloc[0] == 2


def test_missing_votes_stay_null_not_zero(built):
    df, _, _ = built
    x = df[(df.epoch == 703) & (df.vote_account == "VX")].iloc[0]
    assert pd.isna(x["voted_slots"]) and pd.isna(x["participation"]) and x["participation_source"] == "missing"
    assert x["flag_votes_missing_with_epoch_credits"]
    # efficiency comes from on-chain epoch_credits, which is present (decision #29)
    assert x["vote_credit_efficiency"] == pytest.approx(6_900_000 / config.MAX_VOTE_CREDITS)
    assert x["vote_credit_efficiency_source"] == "raw"


def test_sentinels_aliases_and_families(built):
    df, _, _ = built
    e = df[df.epoch == 703].set_index("vote_account")
    assert pd.isna(e.loc["VU", "client_name"]) and pd.isna(e.loc["VU", "provider"])
    assert e.loc["VU", "country"] == "Czechia" and e.loc["VC", "country"] == "Czechia"
    assert e.loc["VC", "provider"] == "Teraswitch"                      # case variant collapsed
    assert e.loc["VC", "asn_label"] == e.loc["V01", "asn_label"]        # grouped by ASN number
    assert e.loc["VH9", "client_family"] == "Firedancer"                 # mapped by name, not code 9
    assert e.loc["V00", "client_family"] == "Firedancer"                 # Frankendancer -> Firedancer
    assert e.loc["V01", "client_family"] == "Agave"


def test_skip_rate_from_counts(built):
    df, _, _ = built
    r = df[(df.epoch == 703) & (df.vote_account == "V01")].iloc[0]
    assert r["skip_rate"] == pytest.approx(0.01)
    assert r["skipped_slots"] == 1


def test_impossible_value_dropped_raw_kept(built):
    df, _, _ = built
    r = df[(df.epoch == 707) & (df.vote_account == "VI")].iloc[0]
    assert r["flag_cpvs_over_16"] and r["credits_per_voted_slot_raw"] == pytest.approx(16.4)
    assert pd.isna(r["credits_per_voted_slot"]) and r["credits_per_voted_slot_source"] == "dropped"
    ok = df[(df.epoch == 707) & (df.vote_account == "V01")].iloc[0]
    assert ok["credits_per_voted_slot"] == ok["credits_per_voted_slot_raw"] and ok["credits_per_voted_slot_source"] == "raw"


def test_version_scheme():
    assert panel.version_scheme("2.1.0") == "agave" and panel.version_scheme("4.0.1") == "agave"
    assert panel.version_scheme("0.505.20216") == "firedancer"
    assert panel.version_scheme("26.9.4") == "firedancer"     # Firedancer calendar-style versions
    assert panel.version_scheme("9.0.0") == "other" and panel.version_scheme(None) is None
    assert config.CLIENT_FAMILY["Harmonic_Major"] == "Firedancer"   # earlier name of code 9


def test_problem_epochs_rescaled_capped_dropped(tmp_path, monkeypatch):
    """Decision #29 on a synthetic stretch 940-952: 949 undercounted by one factor (rescaled),
    950-952 unusable (dropped), values just over the ceiling in 945 (capped)."""
    monkeypatch.setenv("SVA_DATA_DIR", str(tmp_path))
    f949 = 0.9229
    for e in range(940, 953):
        rows = make_epoch(e)
        for r in rows:
            if r["voted_slots"] is None:
                continue
            if e == 949:
                r["voted_slots"] = int(430_000 * f949)
                r["avg_credit_per_voted_slot"] = r["vote_credits"] / r["voted_slots"]
            elif e == 950:
                r["voted_slots"], r["avg_credit_per_voted_slot"] = 0, None
        if e == 945:
            by = {r["vote_account_pubkey"]: r for r in rows}
            by["V01"]["avg_credit_per_voted_slot"] = 16.005          # rounding at the ceiling
            by["V02"]["voted_slots"] = 432_300                        # tiny overcount (1.0007)
            by["V03"]["voted_slots"] = 433_000                        # too far over (1.0023)
            by["V04"]["epoch_credits"] = int(by["V04"]["vote_credits"] * 0.774)   # cut short (like 1010)
        day = pd.Timestamp("2025-01-01") + pd.Timedelta(days=e - 940)
        write_raw(e, rows, {"epoch": e, "epoch_start_slot": e * 432_000, "epoch_end_slot": e * 432_000 + 431_999,
                            "min_block_time_calendar": day.isoformat(),
                            "max_block_time_calendar": (day + pd.Timedelta(days=1)).isoformat(),
                            "total_active_validators": 37,
                            "total_active_stake": sum(r["activated_stake"] for r in rows), **LIC})
    df, ep = panel.build()
    pop = df[df.in_population & df.voted_slots.notna()]

    assert ep.set_index("epoch").loc[949, "voted_slots_rescale_factor"] == pytest.approx(f949, rel=1e-3)
    r = pop[(pop.epoch == 949) & (pop.vote_account == "V01")].iloc[0]
    assert r["participation_source"] == "rescaled" and r["participation"] == pytest.approx(430_000 / 432_000, rel=1e-3)
    assert r["credits_per_voted_slot"] == pytest.approx(15.99, rel=1e-3)
    assert r["participation_raw"] == pytest.approx(int(430_000 * f949) / 432_000)     # raw untouched

    for e in (950, 951, 952):
        g = pop[pop.epoch == e]
        assert g["participation"].isna().all() and (g["participation_source"] == "dropped").all()
        assert g["credits_per_voted_slot"].isna().all()
        assert g["vote_credit_efficiency"].notna().all()                              # efficiency stays

    e45 = pop[pop.epoch == 945].set_index("vote_account")
    assert e45.loc["V01", "credits_per_voted_slot"] == 16 and e45.loc["V01", "credits_per_voted_slot_source"] == "capped"
    assert e45.loc["V02", "participation"] == 1.0 and e45.loc["V02", "participation_source"] == "capped"
    assert pd.isna(e45.loc["V03", "participation"]) and e45.loc["V03", "participation_source"] == "dropped"
    assert pd.isna(e45.loc["V04", "vote_credit_efficiency"]) and e45.loc["V04", "flag_epoch_credits_cut_short"]
    assert e45.loc["V04", "participation_source"] == "raw"                    # voted slots unaffected
    # one voted_slots count behind both metrics: impossible in one -> dropped in both
    assert e45.loc["V03", "credits_per_voted_slot_source"] == "dropped"

    s = checks.run()
    assert s["voted_slots_rescale_factors"] == {949: pytest.approx(f949, rel=1e-3)}
    assert {950, 951, 952} <= set(s["flagged_epochs"]["dropped_participation"])


def test_fractional_count_stops_build(tmp_path, monkeypatch):
    monkeypatch.setenv("SVA_DATA_DIR", str(tmp_path))
    rows = make_epoch(703)
    rows[0]["vote_credits"] = 6_875_700.5
    write_raw(703, rows)
    with pytest.raises(SystemExit, match="non-integer"):
        panel.build()


def test_checks_and_history_run(built):
    _, _, tmp = built
    s = checks.run()
    assert s["epoch_length_ok"] and s["skip_rate_mismatch_rows"] == 0
    assert 707 in s["flagged_epochs"]["cpvs_over_16"]
    assert all(e in s["flagged_epochs"]["missing_participation"] for e in EPOCHS)   # VX holds > 1% of stake
    h = history.run()
    assert h["validator_set"]["first"] > 0
    assert len(list((tmp / "reports" / "figures").glob("*.png"))) >= 10


def test_unmapped_client_stops_build(tmp_path, monkeypatch):
    monkeypatch.setenv("SVA_DATA_DIR", str(tmp_path))
    for e in EPOCHS:
        rows = make_epoch(e)
        rows.append(row(e, "VNEW", "INEW", stake=50_000_000, client="BrandNewClient (99)"))
        write_raw(e, rows)
    panel.build()
    with pytest.raises(SystemExit, match="unmapped client stake"):
        checks.run()


def test_duplicate_raw_key_stops(tmp_path, monkeypatch):
    monkeypatch.setenv("SVA_DATA_DIR", str(tmp_path))
    rows = make_epoch(703)
    write_raw(703, rows + [rows[0]])
    with pytest.raises(SystemExit, match="not unique"):
        panel.build()


def test_fetch_validation_and_order(tmp_path, monkeypatch):
    monkeypatch.setenv("SVA_DATA_DIR", str(tmp_path))
    good = json.dumps([row(703, "V", "I")]).encode()
    assert fetch.validate("validator_rewards", 703, good) == 1
    with pytest.raises(fetch.BadResponse, match="epoch"):
        fetch.validate("validator_rewards", 704, good)
    no_lic = json.dumps([{k: v for k, v in row(703, "V", "I").items() if not k.startswith("_")}]).encode()
    with pytest.raises(fetch.BadResponse, match="license"):
        fetch.validate("validator_rewards", 703, no_lic)
    with pytest.raises(fetch.BadResponse, match="non-empty"):
        fetch.validate("validator_rewards", 703, b"[]")
    with pytest.raises(fetch.BadResponse, match="not JSON"):
        fetch.validate("validator_rewards", 703, b"<html>")
    order = fetch.fetch_order(list(config.EPOCHS))
    assert sorted(order) == list(config.EPOCHS) and order[:2] == [config.EPOCH_FIRST, config.EPOCH_LAST]
    p = config.raw_path("validator_rewards", 703)
    fetch.write_atomic(p, good)
    import hashlib
    assert fetch.file_ok({"sha256": hashlib.sha256(good).hexdigest()}, p)
    assert not list(p.parent.glob("*.part"))
