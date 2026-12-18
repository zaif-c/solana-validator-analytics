"""Stake comparison (decision #50): picking rules, PS-P sampling and the slice-failure model."""
import numpy as np
import pandas as pd

from src import compare, config


def nodes():
    return pd.DataFrame({
        "stake_sol": [400.0, 300.0, 100.0, 100.0, 50.0, 50.0],
        "location": ["FRA", "FRA", "AMS", "NYC", "NYC", None],
        "asn": [1, 2, 2, 3, 3, 4],
        "reliability_pct": [0.9, 0.1, 0.5, np.nan, 0.6, 0.3],
        "reliability_guardrail": ["", "", "", "", "skips > 3x expected", ""],
    }, index=list("abcdef"))


def test_cap_keeps_every_group_at_or_under_the_cap():
    sc = nodes()
    p = compare.rule_probs(sc, "cap", cap=0.40)
    assert abs(p.sum() - 1) < 1e-12
    for col in ("location", "asn"):
        assert p.groupby(sc[col]).sum().max() <= 0.40 + 1e-9
    # validators in no capped group keep their relative weights
    free = ["d", "e", "f"]
    s = sc.loc[free, "stake_sol"]
    assert np.allclose(p[free] / p[free].sum(), s / s.sum())


def test_low_mask_uses_cutoff_and_guardrails_but_spares_unscored():
    sc = nodes()
    low = compare.low_mask(sc, 0.20)
    assert list(low[low].index) == ["b", "e"]          # 0.1 <= 0.2; e by guardrail; d unscored stays
    assert compare.low_mask(sc, 0.30)["f"]
    p = compare.rule_probs(sc, "exclude_low")
    assert (p[["b", "e"]] == 0).all() and abs(p.sum() - 1) < 1e-12


def test_psp_gives_big_validators_their_fixed_bins_and_unbiased_counts():
    rng = np.random.default_rng(1)
    p = np.array([0.30, 0.20, 0.10] + [0.4 / 40] * 40)
    member = np.array([[1, 0, 0] + [0] * 40, [0, 0, 0] + [1] * 20 + [0] * 20], dtype=float)
    counts = compare.psp_counts(p, member, 4000, rng)
    assert counts[:, 0].min() == np.floor(0.30 * config.ROTOR_RELAYS)   # 19 fixed bins, never fewer
    assert abs(counts[:, 0].mean() - 0.30 * config.ROTOR_RELAYS) < 0.1
    assert abs(counts[:, 1].mean() - 0.20 * config.ROTOR_RELAYS) < 0.2


def test_slice_failure_model():
    G, need = config.ROTOR_RELAYS, config.ROTOR_NEEDED
    assert compare.slice_failure(np.array([10, 20]), 0.2, 0.0) == 0.0          # outage alone, too few relays down
    assert compare.slice_failure(np.array([G - need + 1]), 0.5, 0.0) == 1.0    # 33 of 64 down: fails
    lo = compare.slice_failure(np.array([12] * 10), 0.2, 0.2)
    hi = compare.slice_failure(np.array([18] * 10), 0.28, 0.2)
    assert 0 < lo < hi < 1


def test_windows_tile_the_end_of_the_window():
    w = compare.windows()
    assert w[-1][2] == config.EPOCH_LAST
    assert all(b[1] - a[1] == config.COMPARE_TEST for a, b in zip(w, w[1:]))
    assert all(tf - bf == config.COMPARE_LOOKBACK and bf >= config.EPOCH_FIRST for bf, tf, _ in w)
