"""Module 1, step 3 and 5: log-price regression (statsmodels) and gradient boosting (also 10/50/90 percentile)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.preprocessing import OrdinalEncoder

from .features import CATEGORICAL, NUMERIC

OLS_FORMULA = ("log_price ~ I(age_years ** 2) + log_mileage + log_power"
               " + C(fuel_type) + C(transmission_type) + C(model_group) + C(make_slope):age_years")
GBM_NUMERIC = NUMERIC + ["mileage_per_year"]
QUANTILES = (0.1, 0.5, 0.9)
MIN_MAKE_FOR_SLOPE = 200


class OlsModel:
    """log(price) on age, age squared, mileage, power, fuel, gearbox, model effects and a make-specific age slope
    (the age term is the make interaction, so there is no separate shared age slope)."""

    def fit(self, train: pd.DataFrame) -> "OlsModel":
        self.levels = {c: set(train[c].astype(str)) for c in CATEGORICAL}
        self.fallback = {c: train[c].astype(str).mode().iloc[0] for c in CATEGORICAL}
        counts = train["make"].astype(str).value_counts()
        self.slope_makes = set(counts[counts >= MIN_MAKE_FOR_SLOPE].index)   # rare makes share one slope (avoids collinearity)
        self.result = smf.ols(OLS_FORMULA, data=self._prep(train)).fit()
        return self

    def _prep(self, df: pd.DataFrame) -> pd.DataFrame:
        """Unseen category levels cannot be predicted by a regression: pool them (model -> '<make> | other')."""
        out = df.copy()
        for c in CATEGORICAL:
            out[c] = out[c].astype(str)
        if hasattr(self, "levels"):
            unseen = ~out["model_group"].isin(self.levels["model_group"])
            pooled = out["make"] + " | other"
            out.loc[unseen, "model_group"] = pooled[unseen].where(pooled[unseen].isin(self.levels["model_group"]),
                                                                  self.fallback["model_group"])
            for c in ("make", "fuel_type", "transmission_type"):
                bad = ~out[c].isin(self.levels[c])
                out.loc[bad, c] = self.fallback[c]
            out["make_slope"] = out["make"].where(out["make"].isin(self.slope_makes), "other makes")
        return out

    def predict_log(self, df: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.result.predict(self._prep(df)))


class GbmModel:
    """Gradient boosting on log(price). loss='quantile' with `quantile` gives the percentile models."""

    def __init__(self, quantile: float | None = None, seed: int = 42, max_iter: int = 300):
        self.quantile, self.seed, self.max_iter = quantile, seed, max_iter

    def _x(self, df: pd.DataFrame) -> pd.DataFrame:
        cat = pd.DataFrame(self.enc.transform(df[CATEGORICAL].astype(str)), columns=CATEGORICAL, index=df.index)
        return pd.concat([df[GBM_NUMERIC], cat], axis=1)

    def fit(self, train: pd.DataFrame) -> "GbmModel":
        self.enc = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=np.nan, encoded_missing_value=np.nan)
        self.enc.fit(train[CATEGORICAL].astype(str))
        kw = dict(loss="quantile", quantile=self.quantile) if self.quantile is not None else {}
        self.est = HistGradientBoostingRegressor(
            max_iter=self.max_iter, learning_rate=0.08, max_leaf_nodes=48, min_samples_leaf=40, l2_regularization=1.0,
            categorical_features=[len(GBM_NUMERIC) + i for i in range(len(CATEGORICAL))],
            early_stopping=True, validation_fraction=0.1, n_iter_no_change=15, random_state=self.seed, **kw)
        self.est.fit(self._x(train), train["log_price"])
        return self

    def predict_log(self, df: pd.DataFrame) -> np.ndarray:
        return self.est.predict(self._x(df))
