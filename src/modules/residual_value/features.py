"""Module 1, steps 1 and 2: clean the listings and build features. Every rule goes to the data quality log."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.pipeline.dq_log import DataQualityLog

DS = "used_cars"
MIN_AGE_YEARS = 0.5      # mileage per year is computed over at least half a year to avoid division blow-ups
DEDUP_COLS = ["make", "model", "registration_date", "price", "power_kw", "fuel_type", "mileage_km"]
NUMERIC = ["age_years", "log_mileage", "log_power"]
CATEGORICAL = ["fuel_type", "transmission_type", "make", "model_group"]


def prepare(df: pd.DataFrame, params: dict, log: DataQualityLog) -> pd.DataFrame:
    """Clean listings and add features. `params` is the module block of the country config."""
    df = df.copy()
    snap = pd.Timestamp(params["snapshot_date"])

    reg = pd.to_datetime(df["registration_date"], format="%m/%Y", errors="coerce")
    df = log.filter(df, reg.notna(), DS, "drop unparseable registration date")
    reg = reg.loc[df.index]
    df["age_months"] = (snap.year - reg.dt.year) * 12 + (snap.month - reg.dt.month)
    df = log.filter(df, df["age_months"] >= 0, DS, "drop registration after snapshot date", f"snapshot {snap:%Y-%m-%d}")

    df = log.filter(df, ~df.duplicated(subset=DEDUP_COLS), DS, "drop duplicate listings",
                    "same make, model, registration month, price, power, fuel and mileage")
    df = log.filter(df, df["price"] >= params["min_price"], DS, f"drop price below {params['min_price']}")
    df = log.filter(df, df["mileage_km"].notna() & df["power_kw"].notna() & (df["power_kw"] > 0), DS,
                    "drop missing mileage or power", "needed as model inputs")

    df["model_group"] = _model_group(df, params["min_model_listings"])
    df["age_years"] = df["age_months"] / 12
    df["log_price"] = np.log(df["price"])
    df["log_mileage"] = np.log1p(df["mileage_km"])
    df["log_power"] = np.log(df["power_kw"])
    df["mileage_per_year"] = df["mileage_km"] / df["age_years"].clip(lower=MIN_AGE_YEARS)

    z = _robust_z(df)
    df = log.filter(df, z.abs() <= params["outlier_robust_z"], DS, "drop extreme price outliers",
                    f"more than {params['outlier_robust_z']} robust SDs from the median of the same model and age year")
    return df.reset_index(drop=True)


def _model_group(df: pd.DataFrame, min_listings: int) -> pd.Series:
    key = df["make"].astype(str) + " | " + df["model"].astype(str)
    counts = key.value_counts()
    keep = set(counts[counts >= min_listings].index)
    return key.where(key.isin(keep), df["make"].astype(str) + " | other")


def _robust_z(df: pd.DataFrame) -> pd.Series:
    """Robust z of log price within model group and age year (median and MAD). Small groups are never flagged."""
    g = df.groupby(["model_group", df["age_months"] // 12])["log_price"]
    med = g.transform("median")
    mad = g.transform(lambda s: (s - s.median()).abs().median())
    size = g.transform("size")
    sd = (1.4826 * mad).clip(lower=0.15)       # floor so tight groups do not flag normal listings
    return ((df["log_price"] - med) / sd).where(size >= 20, 0.0)
