"""Do the extracted fields lower price prediction error? Same rows, same folds, with and without them."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import KFold

from .evaluate import norm
from .extract import FIELDS

NUMERIC = ["age_years", "log_mileage", "log_power"]
BASE_CATS = ["fuel_type", "make", "model_group"]


def _codes(s: pd.Series, top: int = 200) -> pd.Series:
    """Integer codes for the most common values; rarer ones share one code (the boosting limit is 255)."""
    s = s.astype(str).map(norm)
    keep = {v: i for i, v in enumerate(s.value_counts().index[:top])}
    return s.map(keep).fillna(top).astype(int)


def cv_errors(df: pd.DataFrame, extra: pd.DataFrame | None, seed: int) -> np.ndarray:
    """Out-of-fold absolute percentage error for every row (5 folds)."""
    x = df[NUMERIC].copy()
    cats = []
    for c in BASE_CATS:
        x[c] = _codes(df[c])
        cats.append(c)
    if extra is not None:
        for c in FIELDS:
            x[c] = _codes(pd.Series(extra[c].to_numpy(), index=df.index))
            cats.append(c)
    y = df["log_price"].to_numpy()
    pred = np.zeros(len(df))
    for train, test in KFold(5, shuffle=True, random_state=seed).split(x):
        est = HistGradientBoostingRegressor(loss="absolute_error", categorical_features=[x.columns.get_loc(c) for c in cats],
                                            learning_rate=0.05, max_iter=400, random_state=seed)
        pred[test] = est.fit(x.iloc[train], y[train]).predict(x.iloc[test])
    return np.abs(np.exp(pred - y) - 1)


def compare(base: np.ndarray, other: np.ndarray, seed: int, n_boot: int = 2000) -> dict:
    """Change in median percentage error (negative is better) with a 95% bootstrap interval over rows."""
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(base), size=(n_boot, len(base)))
    diff = np.median(other[idx], axis=1) - np.median(base[idx], axis=1)
    return {"median_ape": float(np.median(other)), "change_points": float((np.median(other) - np.median(base)) * 100),
            "low": float(np.quantile(diff, 0.025) * 100), "high": float(np.quantile(diff, 0.975) * 100)}
