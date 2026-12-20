"""Module 1 outputs: depreciation curves by segment and a 36-month value range per vehicle model."""
from __future__ import annotations

import numpy as np
import pandas as pd

MIN_CELL = 30


def depreciation_curves(df: pd.DataFrame, top_makes: int = 8, max_years: int = 12) -> pd.DataFrame:
    """Median asking price by whole age year, relative to the youngest listings (age under 12 months) of the segment.

    The data has no new-car list price, so the youngest vehicles are the reference point (value retained = 100%).
    """
    d = df.assign(age_year=(df["age_months"] // 12).clip(upper=max_years))
    segs = [("all", "all", d)]
    segs += [("fuel_type", f, g) for f, g in d.groupby("fuel_type") if len(g) >= 500]
    segs += [("make", m, d[d["make"] == m]) for m in d["make"].value_counts().head(top_makes).index]
    rows = []
    for kind, name, g in segs:
        tab = g.groupby("age_year")["price"].agg(["size", "median"])
        tab = tab[tab["size"] >= MIN_CELL]
        if 0 not in tab.index:
            continue
        ref = tab.loc[0, "median"]
        for age, r in tab.iterrows():
            rows.append({"segment_type": kind, "segment": name, "age_year": int(age), "n": int(r["size"]),
                         "median_price": float(r["median"]), "value_retained": float(r["median"] / ref)})
    return pd.DataFrame(rows)


def reference_vehicles(df: pd.DataFrame, horizon_months: int) -> pd.DataFrame:
    """One typical vehicle per model group, aged `horizon_months`, with a typical mileage for that age."""
    near = df[(df["age_months"] >= horizon_months - 12) & (df["age_months"] <= horizon_months + 12)]
    rows = []
    for mg, g in near.groupby("model_group"):
        if len(g) < 10:
            continue
        around = g[(g["age_months"] - horizon_months).abs() <= 6]
        mileage = float((around if len(around) >= 10 else g)["mileage_km"].median())
        rows.append({"model_group": mg, "make": g["make"].iloc[0], "fuel_type": g["fuel_type"].mode().iloc[0],
                     "transmission_type": g["transmission_type"].mode().iloc[0], "power_kw": float(g["power_kw"].median()),
                     "mileage_km": mileage, "n_listings_near_horizon": int(len(g))})
    ref = pd.DataFrame(rows)
    ref["age_months"] = horizon_months
    ref["age_years"] = horizon_months / 12
    ref["log_mileage"] = np.log1p(ref["mileage_km"])
    ref["log_power"] = np.log(ref["power_kw"])
    ref["mileage_per_year"] = ref["mileage_km"] / ref["age_years"]
    return ref


def value_range(ref: pd.DataFrame, quantile_models: dict[float, object]) -> pd.DataFrame:
    """10th, 50th and 90th percentile asking price at the horizon for each reference vehicle."""
    preds = np.sort(np.column_stack([np.exp(m.predict_log(ref)) for _, m in sorted(quantile_models.items())]), axis=1)
    out = ref[["model_group", "make", "fuel_type", "power_kw", "mileage_km", "n_listings_near_horizon"]].copy()
    # '<make> | other' pools many different models, so its single 'typical vehicle' is not one real car.
    out["pooled"] = out["model_group"].str.endswith("| other")
    out["p10"], out["p50"], out["p90"] = preds[:, 0], preds[:, 1], preds[:, 2]
    out["range_width"] = (out["p90"] - out["p10"]) / out["p50"]
    return out.sort_values("p50", ascending=False).reset_index(drop=True)


def forecast_vs_actual(vr: pd.DataFrame, df: pd.DataFrame, horizon_months: int, min_listings: int = 30) -> dict:
    """Compare the median forecast with the median asking price of real listings aged horizon +/- 6 months, per model."""
    emp = df[(df["age_months"] - horizon_months).abs() <= 6].groupby("model_group")["price"].agg(["median", "size"])
    m = vr.merge(emp, left_on="model_group", right_index=True)
    m = m[m["size"] >= min_listings].assign(ratio=lambda x: x["p50"] / x["median"])
    out = {}
    for name, g in (("single_models", m[~m["pooled"]]), ("pooled_groups", m[m["pooled"]])):
        r = g["ratio"]
        out[name] = {"n": int(len(g)), "median_ratio": float(r.median()) if len(g) else None,
                     "p10_ratio": float(r.quantile(0.1)) if len(g) else None, "p90_ratio": float(r.quantile(0.9)) if len(g) else None}
    return out
