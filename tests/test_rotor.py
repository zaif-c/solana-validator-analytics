"""Exact PS-P Rotor model (decision #55): checked against brute-force sampling on small cases."""
import numpy as np
import pandas as pd
from scipy.stats import binom

from src import compare, config, rotor

G = config.ROTOR_RELAYS


def weights(n=200, seed=0):
    rng = np.random.default_rng(seed)
    w = rng.pareto(1.2, n) + 0.05
    w[:3] = [0.06, 0.04, 0.025]          # a few validators above 1/Γ get fixed bins
    w[3:] *= (1 - 0.125) / w[3:].sum()
    return w / w.sum()


def test_exact_psp_matches_sampling():
    p = weights()
    rng = np.random.default_rng(1)
    failed = np.zeros(len(p))
    failed[np.argsort(-p)[:2]] = 1                         # both big validators down
    failed[rng.choice(np.arange(3, len(p)), 60, replace=False)] = 1
    share = failed @ p
    exact = rotor.psp_slice_failure(p, np.repeat(failed[None], 400, axis=0), rng).mean()
    counts = np.array([failed[rotor.psp_draw(p, rng)].sum() for _ in range(30_000)])
    mc = (counts >= rotor.FAIL_AT).mean()
    assert 0.25 < share < 0.6
    assert abs(exact - mc) < 4 * np.sqrt(mc * (1 - mc) / 30_000) + 2e-3
    # the mean number of failed relays is Γ × the failed pick share under PS-P
    assert abs(counts.mean() - G * share) < 0.1


def test_iid_is_binomial_and_psp_is_never_worse_for_a_spread_set():
    p = weights()
    failed = (np.arange(len(p)) % 3 == 0).astype(float)    # spread over many small validators
    q = failed @ p
    assert np.isclose(rotor.iid_slice_failure(p, failed[None])[0], binom.sf(rotor.FAIL_AT - 1, G, q))
    rng = np.random.default_rng(2)
    psp = rotor.psp_slice_failure(p, np.repeat(failed[None], 200, axis=0), rng).mean()
    assert psp <= rotor.iid_slice_failure(p, failed[None])[0] + 1e-12


def test_block_failure():
    assert np.isclose(rotor.block_failure(0.0), 0.0)
    assert np.isclose(rotor.block_failure(1e-12), 64e-12, rtol=1e-6)
    assert np.isclose(rotor.block_failure(0.5), 1 - 0.5 ** 64)


def test_cap_after_respects_the_limit_and_strategic_set_takes_the_premium():
    rng = np.random.default_rng(3)
    p = weights()
    group = np.where(np.arange(len(p)) < 40, 0, -1)       # one big group holding the first 40 validators
    relays = rotor.cap_after(rotor.psp_draw(p, rng), [group], 0.10, p, rng)
    assert (group[relays] == 0).sum() <= int(0.10 * G)
    s = p.copy()
    q = s.copy()
    q[40:] *= 1.5
    q /= q.sum()
    adv = rotor.strategic_set(s, q, 0.2, rng, np.ones(len(s), bool))
    assert adv[:40].sum() == 0 and adv @ q > 0.2


def test_timeliness_rules():
    sc = pd.DataFrame({"stake_sol": [10.0, 10, 10, 10], "location": ["A", "B", "C", "D"], "asn": [1, 2, 3, 4],
                       "reliability_pct": [0.5] * 4, "reliability_guardrail": [""] * 4,
                       "timeliness_pct": [0.1, 0.5, 0.9, np.nan], "lateness": [2.5, 1.0, 0.6, np.nan]},
                      index=list("abcd"))
    assert compare.rule_probs(sc, "exclude_slow")["a"] == 0
    assert compare.rule_probs(sc, "guard_late")["a"] == 0
    t = compare.rule_probs(sc, "tilt_time")
    assert t["c"] > t["b"] > t["a"] and np.isclose(t["d"], t["b"])   # unscored validators get the middle weight
