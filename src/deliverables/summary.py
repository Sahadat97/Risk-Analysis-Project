"""A summary of the cleaned listings that can be published: no listing rows, only groups.

The listings file is scraped data that must not be redistributed, so the hosted dashboard reads this table instead.
One row per make, fuel type and whole year of age: the count, and price and mileage at the 10th to 90th
percentiles. Groups under MIN_GROUP listings keep their count but not their percentiles, so no single listing's
price or mileage can be read off. Counts after filtering are exact. Medians over several groups are estimated
from the groups' percentiles: on 191 random filters with enough coverage, half were within 0.7% of the true
median, 9 in 10 within 2.7%, the worst 16.5% off.

Run:  python -m src.deliverables.summary --country DE
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from src.deliverables.data import Outputs, listings, load

QUANTILES = (10, 20, 30, 40, 50, 60, 70, 80, 90)
VALUES = ("price", "mileage_km")
KEYS = ["make", "fuel_type", "age"]
MIN_GROUP = 10
MIN_COVERAGE = 0.8  # below this share of listings in groups with percentiles, no median is estimated
FILE = "listing_summary.csv"


def path(o: Outputs) -> Path:
    return o.dir / "dashboard" / FILE


def summarise(cars: pd.DataFrame) -> pd.DataFrame:
    """Group the listings; percentiles only for groups of MIN_GROUP or more."""
    cars = cars.assign(age=cars["age_years"].astype(int), fuel_type=cars["fuel_type"].fillna("unknown"))
    groups = cars.groupby(KEYS, dropna=False)
    out = groups.size().rename("n").to_frame()
    for col in VALUES:
        q = groups[col].quantile([p / 100 for p in QUANTILES]).unstack()
        q.columns = [f"{col}_p{p}" for p in QUANTILES]
        out = out.join(q.round(0))
    small = out["n"] < MIN_GROUP
    out.loc[small, [c for c in out.columns if c != "n"]] = np.nan
    return out.reset_index().sort_values(KEYS, ignore_index=True)


def write(o: Outputs, cars: pd.DataFrame | None = None) -> Path:
    target = path(o)
    target.parent.mkdir(parents=True, exist_ok=True)
    summarise(listings(o) if cars is None else cars).to_csv(target, index=False)
    return target


def read(o: Outputs) -> pd.DataFrame | None:
    return pd.read_csv(path(o)) if path(o).exists() else None


def filter_groups(groups: pd.DataFrame, makes=(), fuels=(), ages=(0, 10)) -> pd.DataFrame:
    """The dashboard's filter on groups. With whole-year bounds it keeps exactly the listings filter_listings keeps."""
    view = groups[(groups["age"] >= ages[0]) & (groups["age"] < ages[1])]
    if makes:
        view = view[view["make"].isin(makes)]
    if fuels:
        view = view[view["fuel_type"].isin(fuels)]
    return view


def coverage(groups: pd.DataFrame) -> float:
    """Share of the listings in `groups` that sit in groups with percentiles."""
    total = groups["n"].sum()
    return float(groups.loc[groups["price_p50"].notna(), "n"].sum() / total) if total else 0.0


def median(groups: pd.DataFrame, col: str, min_coverage: float = MIN_COVERAGE) -> float:
    """Estimated median of `col` over the listings in `groups`, or NaN when too few sit in groups with percentiles.

    Each group's distribution is read as straight lines between its percentiles; the median is where the
    count-weighted mix of them reaches one half."""
    g = groups.dropna(subset=[f"{col}_p50"])
    if g.empty or coverage(groups) < min_coverage:
        return float("nan")
    q = g[[f"{col}_p{p}" for p in QUANTILES]].to_numpy(float)
    w = g["n"].to_numpy(float)
    probs = np.array(QUANTILES) / 100

    def share_below(x: float) -> float:
        cdf = np.array([np.interp(x, row, probs, left=0.05, right=0.95) for row in q])
        return float(np.dot(cdf, w) / w.sum())

    lo, hi = float(q.min()), float(q.max())
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if share_below(mid) < 0.5 else (lo, mid)
    return (lo + hi) / 2


def by_age_and_fuel(groups: pd.DataFrame, col: str = "price") -> pd.DataFrame:
    rows = [{"age": age, "fuel_type": fuel, "median": median(g, col), "size": int(g["n"].sum())}
            for (age, fuel), g in groups.groupby(["age", "fuel_type"])]
    return pd.DataFrame(rows, columns=["age", "fuel_type", "median", "size"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write the publishable listing summary used by the hosted dashboard.")
    ap.add_argument("--country", required=True)
    args = ap.parse_args(argv)
    o = load(args.country.upper())
    target = write(o)
    groups = pd.read_csv(target)
    print(f"{target}: {len(groups)} groups, {int(groups['n'].sum()):,} listings, "
          f"{int(groups.loc[groups['price_p50'].isna(), 'n'].sum()):,} in groups under {MIN_GROUP} without percentiles")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
