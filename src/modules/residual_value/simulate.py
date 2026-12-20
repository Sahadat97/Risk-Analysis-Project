"""Module 1, step 6: turn the forecast into risk. Simulate a portfolio of leases and measure residual value shortfall.

Contract residual value (RV) = median forecast at the horizon x (1 + uplift). At lease end the value is
forecast x exp(idiosyncratic error + market shock + fuel shock). The idiosyncratic error is drawn from the
out-of-sample errors of the median model on vehicles of lease-end age. The market and fuel shocks are
ASSUMPTIONS (the data has no time dimension), so they are reported as sensitivities, never as estimates.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MIN_RESIDUALS = 50
CHUNK = 250


def build_portfolio(df: pd.DataFrame, q50_model, params: dict, rng: np.random.Generator) -> pd.DataFrame:
    """Sample vehicles a lessor would buy (young listings) and forecast each one's median value at the horizon."""
    h = params["horizon_months"]
    young = df[df["age_months"] <= params["lease_start_max_age_months"]]
    sample = young.sample(n=params["simulation"]["n_vehicles"], replace=True, random_state=int(rng.integers(1 << 31)))
    mature = df[(df["age_months"] >= 12) & (df["age_months"] <= 60)]
    mpy_group = mature.groupby("model_group")["mileage_per_year"].median()
    mpy_make = mature.groupby("make")["mileage_per_year"].median()
    mpy = sample["model_group"].map(mpy_group).fillna(sample["make"].map(mpy_make)).fillna(mature["mileage_per_year"].median())
    p = sample[["make", "model_group", "fuel_type", "transmission_type", "log_power"]].copy()
    p["age_months"], p["age_years"] = h, h / 12
    p["mileage_per_year"] = mpy.to_numpy()
    p["log_mileage"] = np.log1p(p["mileage_per_year"] * h / 12)
    p["forecast"] = np.exp(q50_model.predict_log(p))
    return p.reset_index(drop=True)


def residual_pool(test: pd.DataFrame, pred_log: np.ndarray, horizon_months: int) -> dict[str, np.ndarray]:
    """Out-of-sample log errors of the median model for vehicles near the horizon age, by fuel type ('all' is the fallback)."""
    near = ((test["age_months"] - horizon_months).abs() <= 12).to_numpy()
    eps = np.log(test["price"].to_numpy()) - pred_log
    pool = {"all": eps[near]}
    for fuel, idx in test[near].groupby("fuel_type").groups.items():
        e = eps[near][test[near].index.get_indexer(idx)]
        if len(e) >= MIN_RESIDUALS:
            pool[fuel] = e
    return pool


def simulate(port: pd.DataFrame, pool: dict[str, np.ndarray], n_trials: int, rv_uplift: float, sigma_market: float,
             sigma_fuel: float, seed: int) -> dict:
    """Return per-trial portfolio loss, and per-trial loss by make and by fuel type."""
    rng = np.random.default_rng(seed)
    n = len(port)
    fc = port["forecast"].to_numpy()
    rv = fc * (1 + rv_uplift)
    fuels = sorted(port["fuel_type"].unique())
    makes = sorted(port["make"].unique())
    fuel_i = port["fuel_type"].map({f: i for i, f in enumerate(fuels)}).to_numpy()
    make_i = port["make"].map({m: i for i, m in enumerate(makes)}).to_numpy()
    fuel_oh = np.eye(len(fuels))[fuel_i]
    make_oh = np.eye(len(makes))[make_i]
    total, by_fuel, by_make = [], [], []
    for start in range(0, n_trials, CHUNK):
        k = min(CHUNK, n_trials - start)
        eps = np.empty((k, n))
        for f_idx, f in enumerate(fuels):
            cols = np.where(fuel_i == f_idx)[0]
            eps[:, cols] = rng.choice(pool.get(f, pool["all"]), size=(k, len(cols)))
        shock = rng.normal(0, sigma_market, (k, 1)) + rng.normal(0, sigma_fuel, (k, len(fuels)))[:, fuel_i]
        loss = np.maximum(rv - fc * np.exp(eps + shock), 0.0)
        total.append(loss.sum(axis=1)); by_fuel.append(loss @ fuel_oh); by_make.append(loss @ make_oh)
    return {"total": np.concatenate(total), "by_fuel": np.vstack(by_fuel), "by_make": np.vstack(by_make),
            "fuels": fuels, "makes": makes, "rv_total": float(rv.sum()), "rv_by_fuel": rv @ fuel_oh, "rv_by_make": rv @ make_oh}


def summarise(sim: dict) -> dict:
    t = sim["total"]
    p95, p99 = np.quantile(t, [0.95, 0.99])
    rv = sim["rv_total"]
    return {"rv_total": rv, "expected_loss": float(t.mean()), "expected_loss_pct_rv": float(t.mean() / rv),
            "p95_loss": float(p95), "p95_loss_pct_rv": float(p95 / rv), "p99_loss": float(p99),
            "expected_shortfall_95": float(t[t >= p95].mean()), "expected_shortfall_95_pct_rv": float(t[t >= p95].mean() / rv)}


def tail_drivers(sim: dict, kind: str) -> pd.DataFrame:
    """Share of the loss in the worst 5% of trials by segment, against the segment's share of contract value."""
    t = sim["total"]
    tail = t >= np.quantile(t, 0.95)
    names, loss, rv = sim["fuels" if kind == "fuel" else "makes"], sim["by_" + kind][tail].mean(axis=0), sim["rv_by_" + kind]
    out = pd.DataFrame({"segment": names, "tail_loss": loss, "share_of_tail_loss": loss / loss.sum(),
                        "share_of_rv": rv / rv.sum()})
    out["loss_rate_in_tail"] = out["tail_loss"] / rv
    return out.sort_values("share_of_tail_loss", ascending=False).reset_index(drop=True)


def thin_anchor_share(df: pd.DataFrame, port: pd.DataFrame, horizon_months: int, min_listings: int = 20) -> float:
    """Share of portfolio vehicles whose model has fewer than `min_listings` listings near the horizon age.

    For these (typically new models) the forecast at the horizon is extrapolated, not anchored in older listings."""
    near = df[(df["age_months"] - horizon_months).abs() <= 12].groupby("model_group").size()
    return float((port["model_group"].map(near).fillna(0) < min_listings).mean())
