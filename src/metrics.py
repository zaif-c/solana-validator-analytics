"""Concentration metrics. Pure functions on arrays of weights (stake)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def _weights(x) -> np.ndarray:
    w = np.asarray(x, dtype=float)
    w = w[np.isfinite(w) & (w > 0)]
    return w


def shares(x) -> np.ndarray:
    w = _weights(x)
    return w / w.sum() if w.size else w


def gini(x) -> float:
    """Gini coefficient of a weight vector (0 = equal, ->1 = one holder)."""
    w = np.sort(_weights(x))
    n = w.size
    if n == 0:
        return float("nan")
    cum = np.cumsum(w)
    return float((n + 1 - 2 * (cum / cum[-1]).sum()) / n)


def hhi(x) -> float:
    """Herfindahl-Hirschman index on shares (1/n .. 1)."""
    s = shares(x)
    return float((s ** 2).sum()) if s.size else float("nan")


def effective_number(x) -> float:
    """Inverse HHI: the number of equal-sized holders with the same concentration."""
    h = hhi(x)
    return 1 / h if h and np.isfinite(h) else float("nan")


def nakamoto(x, threshold: float) -> int:
    """Fewest holders whose combined share is >= threshold (strictly: reaches it)."""
    s = np.sort(shares(x))[::-1]
    if not s.size:
        return 0
    return int(np.searchsorted(np.cumsum(s), threshold - 1e-12) + 1)


def top_share(x, n: int) -> float:
    s = np.sort(shares(x))[::-1]
    return float(s[:n].sum())


def lorenz(x) -> tuple[np.ndarray, np.ndarray]:
    """Lorenz curve points: (cumulative share of holders, cumulative share of weight)."""
    w = np.sort(_weights(x))
    cum = np.concatenate([[0], np.cumsum(w)]) / w.sum()
    pop = np.linspace(0, 1, w.size + 1)
    return pop, cum


def summary(x, thresholds: dict[str, float]) -> dict:
    w = _weights(x)
    out = {
        "n": int(w.size),
        "total": float(w.sum()),
        "gini": gini(w),
        "hhi": hhi(w),
        "effective_n": effective_number(w),
        "top1_share": top_share(w, 1),
        "top10_share": top_share(w, 10),
    }
    for label, t in thresholds.items():
        out[f"nakamoto_{label}"] = nakamoto(w, t)
    return out


def group_table(df: pd.DataFrame, by: str, weight: str = "stake_sol", missing: str = "(missing)") -> pd.DataFrame:
    """Stake and count per group, sorted by stake. Missing keys become their own group."""
    key = df[by].astype("object").where(df[by].notna(), missing)
    g = df.assign(_k=key).groupby("_k", dropna=False).agg(
        n_validators=(weight, "size"), stake_sol=(weight, "sum")
    )
    g["stake_share"] = g["stake_sol"] / g["stake_sol"].sum()
    g["count_share"] = g["n_validators"] / g["n_validators"].sum()
    g = g.sort_values("stake_sol", ascending=False)
    g["cum_stake_share"] = g["stake_share"].cumsum()
    g.index.name = by
    return g.reset_index()
