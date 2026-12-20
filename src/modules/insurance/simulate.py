"""Module 3, step 5: annual losses of a self-funded fleet.

Each simulated year: claim count ~ Poisson(sum of the vehicles' claim rates), each claim amount drawn from the observed
amounts (so the heavy tail is kept, up to the largest claim seen). `sigma_year` adds an ASSUMED year-to-year swing in
frequency (gamma distributed, mean 1); 0 means none.
"""
from __future__ import annotations

import numpy as np


def simulate_years(rates: np.ndarray, amounts: np.ndarray, n_years: int, seed: int, cap: float | None = None,
                   sigma_year: float = 0.0, share_with_amount: float = 1.0) -> dict:
    """`share_with_amount` thins the claim count (used when only claims with a recorded amount are assumed to cost money)."""
    rng = np.random.default_rng(seed)
    lam = float(rates.sum()) * share_with_amount
    factor = rng.gamma(1 / sigma_year**2, sigma_year**2, n_years) if sigma_year > 0 else np.ones(n_years)
    counts = rng.poisson(lam * factor)
    pool = amounts if cap is None else np.minimum(amounts, cap)
    draws = rng.choice(pool, size=int(counts.sum()))
    totals = np.bincount(np.repeat(np.arange(n_years), counts), weights=draws, minlength=n_years)
    return {"total": totals, "claims": counts}


def summarise(sim: dict) -> dict:
    t = sim["total"]
    p95, p99 = np.quantile(t, [0.95, 0.99])
    return {"expected_loss": float(t.mean()), "expected_claims": float(sim["claims"].mean()), "p95": float(p95),
            "p99": float(p99), "reserve_above_expected_p99": float(p99 - t.mean())}
