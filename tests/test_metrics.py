import numpy as np
import pandas as pd
import pytest

from src import metrics


def test_gini_equal_and_concentrated():
    assert metrics.gini([1, 1, 1, 1]) == pytest.approx(0.0)
    assert metrics.gini([0, 0, 0, 10]) == pytest.approx(0.0)  # zeros are dropped: one holder
    assert metrics.gini([1, 1, 1, 97]) > 0.7


def test_hhi_and_effective_number():
    assert metrics.hhi([1, 1, 1, 1]) == pytest.approx(0.25)
    assert metrics.effective_number([1, 1, 1, 1]) == pytest.approx(4)
    assert metrics.hhi([5]) == pytest.approx(1.0)


def test_nakamoto():
    w = [40, 30, 20, 10]
    assert metrics.nakamoto(w, 0.20) == 1
    assert metrics.nakamoto(w, 0.40) == 1      # exactly reaching the threshold counts
    assert metrics.nakamoto(w, 0.41) == 2
    assert metrics.nakamoto(w, 1 / 3) == 1
    assert metrics.nakamoto(w, 0.71) == 3


def test_top_share_and_lorenz():
    w = [10, 30, 60]
    assert metrics.top_share(w, 1) == pytest.approx(0.6)
    pop, cum = metrics.lorenz(w)
    assert pop[0] == 0 and cum[0] == 0 and cum[-1] == pytest.approx(1)
    assert np.all(np.diff(cum) >= 0)


def test_group_table_missing_and_shares():
    df = pd.DataFrame({"country": ["DE", "DE", "US", None], "stake_sol": [50.0, 20.0, 20.0, 10.0]})
    t = metrics.group_table(df, "country")
    assert list(t["country"]) == ["DE", "US", "(missing)"]
    assert t["stake_share"].sum() == pytest.approx(1)
    assert t.loc[0, "stake_share"] == pytest.approx(0.7)
    assert t.loc[0, "n_validators"] == 2
