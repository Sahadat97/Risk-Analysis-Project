"""Module 4, step 2: the Module 1 depreciation curve fitted separately for each fuel type."""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

FORMULA = "log_price ~ age_years + I(age_years ** 2) + log_mileage + log_power + C(model_group)"


def retention_by_fuel(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    """Value kept between a `start` and an `end` vehicle of the same model and power, with a 95% interval.

    Model effects are held fixed, so a different mix of models between fuel types does not drive the result.
    Standard errors are clustered by model group."""
    start, end = params["start"], params["end"]
    x = {"age_years": end["age_years"] - start["age_years"],
         "I(age_years ** 2)": end["age_years"] ** 2 - start["age_years"] ** 2,
         "log_mileage": np.log1p(end["mileage_km"]) - np.log1p(start["mileage_km"])}
    rows = []
    for fuel in params["fuel_types"]:
        g = df[(df["fuel_type"] == fuel) & (df["age_months"] <= params["max_age_months"])]
        if len(g) < params["min_listings"]:
            rows.append({"fuel_type": fuel, "n": len(g), "n_model_groups": g["model_group"].nunique()})
            continue
        fit = smf.ols(FORMULA, data=g).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(g["model_group"])[0]})
        contrast = np.array([x.get(name, 0.0) for name in fit.params.index])
        est = float(contrast @ fit.params.to_numpy())
        se = float(np.sqrt(contrast @ fit.cov_params().to_numpy() @ contrast))
        rows.append({"fuel_type": fuel, "n": len(g), "n_model_groups": g["model_group"].nunique(), "log_retention": est, "se": se,
                     "retention": float(np.exp(est)), "low": float(np.exp(est - 1.96 * se)), "high": float(np.exp(est + 1.96 * se))})
    out = pd.DataFrame(rows)
    base = out[out["fuel_type"] == params["baseline_fuel"]]
    if len(base) and "log_retention" in out and pd.notna(base["log_retention"].iloc[0]):
        diff = out["log_retention"] - base["log_retention"].iloc[0]
        se = np.sqrt(out["se"] ** 2 + base["se"].iloc[0] ** 2)
        out["points_vs_baseline"] = (out["retention"] - base["retention"].iloc[0]) * 100
        out["clear_difference"] = (diff.abs() > 1.96 * se) & (out["fuel_type"] != params["baseline_fuel"])
    return out
