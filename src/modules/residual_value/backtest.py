"""Module 1, step 4: honest testing. The listings have no listing date, so there is no time-based split.

Two hold-outs are used instead:
  random      20% of listings at random: how well does the model describe vehicles like those it has seen
  unseen_model  20% of vehicle models held out completely: how well does it generalise to a model it has not seen
"""
from __future__ import annotations

import numpy as np
import pandas as pd

AGE_BANDS = [(0, 12, "0-1y"), (12, 24, "1-2y"), (24, 48, "2-4y"), (48, 84, "4-7y"), (84, 144, "7-12y"), (144, 1200, "12y+")]


def random_split(df: pd.DataFrame, share: float, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    test = rng.random(len(df)) < share
    return df[~test], df[test]


def unseen_model_split(df: pd.DataFrame, share: float, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    groups = df.loc[~df["model_group"].str.endswith("| other"), "model_group"].unique()
    held = set(rng.choice(groups, size=max(1, int(len(groups) * share)), replace=False))
    is_test = df["model_group"].isin(held)
    return df[~is_test], df[is_test]


def age_band(age_months: pd.Series) -> pd.Series:
    out = pd.Series("", index=age_months.index, dtype=object)
    for lo, hi, name in AGE_BANDS:
        out[(age_months >= lo) & (age_months < hi)] = name
    return out


def error_metrics(actual_price: pd.Series, pred_log: np.ndarray) -> dict:
    """Errors on the price scale. `bias` is the mean of log(predicted/actual): positive means over-prediction."""
    pred = np.exp(pred_log)
    ape = np.abs(pred - actual_price) / actual_price
    return {"n": int(len(actual_price)), "median_ape": float(np.median(ape)), "mape": float(ape.mean()),
            "bias_log": float(np.mean(pred_log - np.log(actual_price))),
            "rmse_log": float(np.sqrt(np.mean((pred_log - np.log(actual_price)) ** 2)))}


def by_segment(test: pd.DataFrame, pred_log: np.ndarray, top_makes: int = 10) -> pd.DataFrame:
    """Error table by fuel type, age band and the largest makes."""
    t = test.assign(_pred=pred_log, _band=age_band(test["age_months"]))
    top = t["make"].value_counts().head(top_makes).index
    rows = []
    for kind, col, values in (("fuel_type", "fuel_type", None), ("age_band", "_band", None), ("make", "make", top)):
        for key, g in t.groupby(col):
            if values is not None and key not in values:
                continue
            rows.append({"segment_type": kind, "segment": key, **error_metrics(g["price"], g["_pred"].to_numpy())})
    return pd.DataFrame(rows)


TWIN_KEY = ["make", "model", "registration_date", "power_kw", "fuel_type", "transmission_type", "color", "offer_description"]


def twin_share(train: pd.DataFrame, test: pd.DataFrame) -> float:
    """Share of test listings with a same-description twin in the training set (a measure of hold-out leakage)."""
    cols = [c for c in TWIN_KEY if c in train.columns and c in test.columns]
    seen = set(map(tuple, train[cols].astype(str).to_numpy()))
    return float(np.mean([tuple(r) in seen for r in test[cols].astype(str).to_numpy()]))
