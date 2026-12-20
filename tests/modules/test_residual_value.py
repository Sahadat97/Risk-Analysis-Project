import numpy as np
import pandas as pd

from src.modules.residual_value import backtest as bt
from src.modules.residual_value.curves import depreciation_curves
from src.modules.residual_value.features import prepare
from src.modules.residual_value.models import GbmModel, OlsModel
from src.modules.residual_value.simulate import simulate, summarise
from src.pipeline.dq_log import DataQualityLog

PARAMS = {"snapshot_date": "2023-06-30", "min_price": 500, "min_model_listings": 20, "outlier_robust_z": 6.0}


def synthetic(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    age = rng.integers(0, 120, n)
    make = rng.choice(["a", "b"], n)
    model = np.where(make == "a", rng.choice(["a1", "a2"], n), rng.choice(["b1", "b2"], n))
    reg = pd.Timestamp("2023-06-01") - pd.to_timedelta(age * 30.4, unit="D")
    km = age * 1200 + rng.integers(0, 5000, n)
    price = 30000 * np.exp(-0.015 * age) * np.where(make == "a", 1.0, 0.7) * np.exp(rng.normal(0, 0.05, n))
    return pd.DataFrame({"make": make, "model": model, "registration_date": reg.strftime("%m/%Y"), "price": price.round(),
                         "power_kw": rng.integers(60, 150, n).astype(float), "fuel_type": rng.choice(["petrol", "diesel"], n),
                         "transmission_type": "Manual", "mileage_km": km.astype(float)})


def test_prepare_logs_rules_and_adds_features():
    df = synthetic()
    df.loc[0, "registration_date"] = "12/2030"      # after the snapshot
    df.loc[1, "price"] = 100                         # below the price floor
    df.loc[2, "price"] = df.loc[2, "price"] * 40     # extreme outlier
    log = DataQualityLog()
    out = prepare(df, PARAMS, log)
    removed = {e.rule: e.rows_removed for e in log.entries}
    assert removed["drop registration after snapshot date"] == 1
    assert removed["drop price below 500"] == 1
    assert removed["drop extreme price outliers"] >= 1
    assert {"age_months", "age_years", "log_price", "mileage_per_year", "model_group"} <= set(out.columns)
    assert (out["age_months"] >= 0).all()


def test_models_recover_depreciation_and_splits_do_not_leak():
    out = prepare(synthetic(), PARAMS, DataQualityLog())
    train, test = bt.random_split(out, 0.2, seed=1)
    for model in (OlsModel().fit(train), GbmModel().fit(train)):
        assert bt.error_metrics(test["price"], model.predict_log(test))["median_ape"] < 0.10
    tr, te = bt.unseen_model_split(out, 0.5, seed=1)
    assert set(tr["model_group"]).isdisjoint(set(te["model_group"]))
    OlsModel().fit(tr).predict_log(te)               # unseen models are pooled, not a crash


def test_curves_start_at_100_percent():
    out = prepare(synthetic(), PARAMS, DataQualityLog())
    c = depreciation_curves(out)
    youngest = c[(c.segment_type == "all") & (c.age_year == 0)]
    assert youngest["value_retained"].iloc[0] == 1.0
    assert c[(c.segment == "all")].sort_values("age_year")["value_retained"].is_monotonic_decreasing


def test_simulation_shortfall_grows_with_uplift_and_shocks():
    port = pd.DataFrame({"forecast": np.full(200, 10000.0), "fuel_type": ["petrol"] * 100 + ["diesel"] * 100,
                         "make": ["a"] * 200})
    pool = {"all": np.random.default_rng(0).normal(0, 0.1, 2000)}
    base = summarise(simulate(port, pool, 500, 0.0, 0.0, 0.0, seed=1))
    high_rv = summarise(simulate(port, pool, 500, 0.10, 0.0, 0.0, seed=1))
    shocked = summarise(simulate(port, pool, 500, 0.0, 0.10, 0.05, seed=1))
    assert high_rv["expected_loss"] > base["expected_loss"]
    assert shocked["p95_loss"] > base["p95_loss"]
    assert base["p99_loss"] >= base["p95_loss"] >= base["expected_loss"] * 0.9
