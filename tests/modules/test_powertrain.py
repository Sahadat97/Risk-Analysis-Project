import numpy as np
import pandas as pd

from src.modules.powertrain.complaints import theme_shares
from src.modules.powertrain.value_loss import retention_by_fuel

PARAMS = {"fuel_types": ["petrol", "electric", "diesel"], "baseline_fuel": "petrol", "max_age_months": 96, "min_listings": 500,
          "start": {"age_years": 0.5, "mileage_km": 5000}, "end": {"age_years": 3.0, "mileage_km": 45000}}


def listings(fuel, rate, n=3000, seed=0):
    rng = np.random.default_rng(seed)
    age = rng.uniform(0, 8, n)
    group = rng.choice([f"g{i}" for i in range(20)], n)
    km = age * 15000 + rng.uniform(0, 5000, n)
    power = rng.uniform(4, 5, n)
    return pd.DataFrame({"fuel_type": fuel, "age_years": age, "age_months": age * 12, "model_group": group,
                         "log_mileage": np.log1p(km), "log_power": power,
                         "log_price": 9 - rate * age + 0.5 * power + rng.normal(0, 0.05, n)})


def test_faster_depreciation_is_recovered_and_flagged_and_small_groups_skipped():
    df = pd.concat([listings("petrol", 0.08), listings("electric", 0.16, seed=1), listings("diesel", 0.08, n=100, seed=2)])
    r = retention_by_fuel(df, PARAMS).set_index("fuel_type")
    assert abs(r.loc["petrol", "retention"] - np.exp(-0.08 * 2.5)) < 0.03
    assert abs(r.loc["electric", "retention"] - np.exp(-0.16 * 2.5)) < 0.03
    assert r.loc["electric", "clear_difference"] and r.loc["electric", "points_vs_baseline"] < 0
    assert pd.isna(r.loc["diesel", "retention"])


def test_theme_shares_count_each_complaint_once_per_theme():
    c = pd.DataFrame({"model_key": ["A B", "A B"], "components": ["ELECTRICAL SYSTEM:PROPULSION SYSTEM:TRACTION BATTERY|ELECTRICAL SYSTEM", "ENGINE"]})
    t = theme_shares(c, [{"make": "A", "model": "B", "powertrain": "electric"}]).set_index("theme")
    assert t.loc["traction battery", "share"] == 0.5 and t.loc["electrical system (any)", "complaints"] == 1
