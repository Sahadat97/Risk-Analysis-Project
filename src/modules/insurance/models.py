"""Module 3, steps 2 to 4: Poisson frequency (GLM and boosting), Gamma severity, calibration."""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_poisson_deviance

RHS = "C(driver_band) + C(vehicle_band) + C(power_band) + log_bm + C(area) + log_density"
GBM_FEATURES = ["driver_age", "vehicle_age", "vehicle_power", "bonus_malus", "log_density", "area_code"]


class FrequencyGlm:
    """Poisson regression of claim count with log(exposure) as offset. `predict_rate` gives claims per policy-year."""

    def fit(self, policies: pd.DataFrame, target: str = "claim_count") -> "FrequencyGlm":
        self.result = smf.glm(f"{target} ~ {RHS}", data=policies, family=sm.families.Poisson(),
                              offset=np.log(policies["exposure"])).fit()
        return self

    def predict_rate(self, policies: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.result.predict(policies, offset=np.zeros(len(policies))))


class FrequencyGbm:
    def __init__(self, seed: int = 42):
        self.seed = seed

    @staticmethod
    def _x(df: pd.DataFrame) -> pd.DataFrame:
        return df.assign(area_code=df["area"].map({a: i for i, a in enumerate("ABCDEF")}))[GBM_FEATURES]

    def fit(self, policies: pd.DataFrame, target: str = "claim_count") -> "FrequencyGbm":
        self.est = HistGradientBoostingRegressor(loss="poisson", learning_rate=0.05, max_iter=400, max_leaf_nodes=31,
                                                 min_samples_leaf=500, early_stopping=True, validation_fraction=0.1,
                                                 random_state=self.seed)
        self.est.fit(self._x(policies), policies[target] / policies["exposure"], sample_weight=policies["exposure"])
        return self

    def predict_rate(self, policies: pd.DataFrame) -> np.ndarray:
        return self.est.predict(self._x(policies))


def deviance(policies: pd.DataFrame, rate: np.ndarray, target: str = "claim_count") -> float:
    return float(mean_poisson_deviance(policies[target], np.clip(rate * policies["exposure"].to_numpy(), 1e-12, None)))


class SeverityGlm:
    """Gamma regression (log link) of claim amount. With `cap`, amounts are capped and the excess is a flat load per claim."""

    def __init__(self, cap: float | None = None):
        self.cap = cap

    def fit(self, claims: pd.DataFrame) -> "SeverityGlm":
        y = claims["claim_amount"] if self.cap is None else claims["claim_amount"].clip(upper=self.cap)
        self.load = 0.0 if self.cap is None else float((claims["claim_amount"] - y).sum() / len(claims))
        self.result = smf.glm(f"y ~ {RHS}", data=claims.assign(y=y), family=sm.families.Gamma(sm.families.links.Log())).fit()
        return self

    def predict(self, df: pd.DataFrame, with_load: bool = True) -> np.ndarray:
        return np.asarray(self.result.predict(df)) + (self.load if with_load else 0.0)


def calibration(annual_pred: np.ndarray, actual: np.ndarray, exposure: np.ndarray, bins: int = 10) -> pd.DataFrame:
    """Rank policies by predicted ANNUAL value, cut into deciles of equal exposure, compare predicted and actual per policy-year.

    Ranking by predicted count for the policy's own duration would mostly sort by exposure, not by risk."""
    t = pd.DataFrame({"annual": annual_pred, "actual": actual, "exposure": exposure}).sort_values("annual", kind="stable")
    t["decile"] = np.minimum((t["exposure"].cumsum() / t["exposure"].sum() * bins).astype(int), bins - 1) + 1
    t["predicted"] = t["annual"] * t["exposure"]
    out = t.groupby("decile")[["exposure", "predicted", "actual"]].sum()
    out["predicted_per_year"] = out["predicted"] / out["exposure"]
    out["actual_per_year"] = out["actual"] / out["exposure"]
    out["actual_to_predicted"] = out["actual"] / out["predicted"]
    return out.reset_index()


EXPOSURE_BINS = ([0, 1 / 12, 0.25, 0.5, 0.75, 0.999, 1.0], ["up to 1 month", "1-3 months", "3-6 months", "6-9 months", "9-12 months", "full year"])


def rate_by_exposure(policies: pd.DataFrame) -> pd.DataFrame:
    """Claims per policy-year by policy duration. A Poisson model with an exposure offset assumes this is flat."""
    band = pd.cut(policies["exposure"], EXPOSURE_BINS[0], labels=EXPOSURE_BINS[1])
    out = policies.groupby(band, observed=True).agg(policies=("claim_count", "size"), claims=("claim_count", "sum"),
                                                     exposure=("exposure", "sum"))
    out["claims_per_policy_year"] = out["claims"] / out["exposure"]
    return out.rename_axis("duration").reset_index()
