"""Module 2 analysis: relative complaint and recall rates, complaint timing curves, and the watch list.

All rates are RELATIVE. The data has no sales or fleet size, so raw complaint counts mix defect rate with sales volume.
The defect score therefore uses measures that do not scale with sales volume: the mix of complaints by component,
the share filed early in life, and the number of distinct recall campaigns per model year.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from lifelines import KaplanMeierFitter

from .components import COSTLY_GROUPS

MIN_COMPLAINTS = 100          # models with fewer early-life complaints are not scored
EARLY_SKEW_YEARS = 2


def full_window_years(my_range: list[int], early: int, pull_year: int) -> list[int]:
    """Model years observed for the whole early-life window (a 2020 model year needs data to 2025)."""
    lo, hi = my_range
    return [y for y in range(lo, hi + 1) if y + early <= pull_year]


def early_complaints(c: pd.DataFrame, years: list[int], early: int) -> pd.DataFrame:
    return c[c["model_year"].isin(years) & (c["age_years"] < early)]


def by_model_year_component(c: pd.DataFrame, cc: pd.DataFrame, years: list[int], early: int) -> pd.DataFrame:
    e = early_complaints(c, years, early)
    j = cc.merge(e[["model_key", "model_year"]], left_on="complaint_idx", right_index=True)
    return (j.groupby(["model_key", "model_year", "component_group"]).size().rename("complaints").reset_index())


def model_summary(c: pd.DataFrame, cc: pd.DataFrame, r: pd.DataFrame, models: list[dict], years: list[int], early: int,
                  min_per_year: int = 1) -> pd.DataFrame:
    e = early_complaints(c, years, early)
    costly_idx = set(cc.loc[cc["component_group"].isin(COSTLY_GROUPS), "complaint_idx"])
    e = e.assign(costly=e.index.isin(costly_idx), early_skew=e["age_years"] < EARLY_SKEW_YEARS, crash_fire=e["crash"] | e["fire"])
    rec = r[r["model_year"].isin(years) & (r["age_years"] < early)] if len(r) else r
    top = (cc.merge(e[["model_key"]], left_on="complaint_idx", right_index=True)
             .groupby(["model_key", "component_group"]).size().rename("n").reset_index())
    rows = []
    for m in models:
        key = f"{m['make']} {m['model']}"
        # Only model years in which the model was sold count, both for events and for the denominator.
        per_year = c[(c["model_key"] == key) & c["model_year"].isin(years)].groupby("model_year").size()
        sold = sorted(per_year[per_year >= min_per_year].index)
        n_years = len(sold)
        g = e[(e["model_key"] == key) & e["model_year"].isin(sold)]
        n = len(g)
        # A campaign covering several model years counts once for EACH of those years.
        mine = rec[(rec["model_key"] == key) & rec["model_year"].isin(sold)] if len(rec) else rec
        campaigns = len(mine.drop_duplicates(["model_year", "campaign"])) if len(mine) else 0
        t = top[top["model_key"] == key].sort_values("n", ascending=False)
        rows.append({"model_key": key, "family": m["family"], "powertrain": m["powertrain"], "n_complaints_early": n,
                     "model_years_sold": n_years,
                     "complaints_per_model_year": n / n_years if n_years else np.nan,
                     "recall_campaigns_per_model_year": campaigns / n_years if n_years else np.nan,
                     "costly_component_share": float(g["costly"].mean()) if n else np.nan,
                     "early_share_under_2y": float(g["early_skew"].mean()) if n else np.nan,
                     "crash_or_fire_share": float(g["crash_fire"].mean()) if n else np.nan,
                     "top_component": t["component_group"].iloc[0] if len(t) else None})
    return pd.DataFrame(rows)


def powertrain_composition(c: pd.DataFrame, cc: pd.DataFrame, models: list[dict], years: list[int], early: int) -> pd.DataFrame:
    pt = {f"{m['make']} {m['model']}": m["powertrain"] for m in models}
    e = early_complaints(c, years, early).assign(powertrain=lambda d: d["model_key"].map(pt))
    j = cc.merge(e[["powertrain"]], left_on="complaint_idx", right_index=True)
    tab = j.groupby(["powertrain", "component_group"]).size().rename("n").reset_index()
    tab["share_of_complaints"] = tab["n"] / tab["powertrain"].map(e.groupby("powertrain").size())
    return tab.sort_values(["powertrain", "share_of_complaints"], ascending=[True, False]).reset_index(drop=True)


def timing_curves(c: pd.DataFrame, cc: pd.DataFrame, models: list[dict], years: list[int], early: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Kaplan-Meier curves of the age at which complaints are filed, within the first `early` years of life.

    Every observation is a complaint, so every observation is an event and nothing is censored. The curve shows how a
    group's complaints spread over the vehicle's early life. It is NOT the probability that a vehicle develops a problem,
    because vehicles without complaints are not in the data."""
    pt = {f"{m['make']} {m['model']}": m["powertrain"] for m in models}
    e = early_complaints(c, years, early).assign(powertrain=lambda d: d["model_key"].map(pt))
    j = cc.merge(e[["age_years"]], left_on="complaint_idx", right_index=True)
    sets = [("powertrain", p, e[e["powertrain"] == p]["age_years"]) for p in sorted(e["powertrain"].dropna().unique())]
    sets += [("component_group", g, grp["age_years"]) for g, grp in j.groupby("component_group") if len(grp) >= MIN_COMPLAINTS]
    grid = np.linspace(0, early, 6 * early + 1)
    curves, med = [], []
    for kind, name, ages in sets:
        if len(ages) < MIN_COMPLAINTS:
            continue
        km = KaplanMeierFitter().fit(ages.to_numpy(), event_observed=np.ones(len(ages)))
        share = 1 - km.survival_function_at_times(grid).to_numpy()
        curves += [{"kind": kind, "name": name, "age_years": float(t), "cumulative_share": float(s)} for t, s in zip(grid, share)]
        med.append({"kind": kind, "name": name, "n": int(len(ages)), "median_age_years": float(np.median(ages)),
                    "share_by_age_2": float((ages < 2).mean())})
    return pd.DataFrame(curves), pd.DataFrame(med)


def retention_from_listings(listings: pd.DataFrame, models: list[dict], min_n: int) -> pd.DataFrame:
    """Value retained at age 36-47 months vs under 12 months (median asking price), per model, from Module 1's cleaned listings."""
    rows = []
    for m in models:
        key = f"{m['make']} {m['model']}"
        spec = m.get("listing")
        if not spec:
            rows.append({"model_key": key, "n_young": 0, "n_mid": 0, "retention_36m": np.nan})
            continue
        g = listings[(listings["make"] == spec["make"]) & listings["model"].str.contains(spec["pattern"], regex=True, case=False)]
        young, mid = g[g["age_months"] < 12]["price"], g[(g["age_months"] >= 36) & (g["age_months"] < 48)]["price"]
        ok = len(young) >= min_n and len(mid) >= min_n
        rows.append({"model_key": key, "n_young": len(young), "n_mid": len(mid),
                     "retention_36m": float(mid.median() / young.median()) if ok else np.nan})
    return pd.DataFrame(rows)


MEASURES = ["recall_campaigns_per_model_year", "costly_component_share", "early_share_under_2y"]


def watch_stability(summary: pd.DataFrame, retention: pd.DataFrame) -> dict[str, int]:
    """For each watch-list model: in how many of the three 'leave one measure out' scores it stays on the list."""
    base = watch_list(summary, retention)
    counts = {k: 0 for k in base.loc[base["watch"], "model_key"]}
    for drop in MEASURES:
        alt = watch_list(summary, retention, [m for m in MEASURES if m != drop])
        for k in alt.loc[alt["watch"], "model_key"]:
            if k in counts:
                counts[k] += 1
    return counts


def largest_cohort(c: pd.DataFrame, models: list[dict], years: list[int], early: int) -> pd.DataFrame:
    """Per powertrain: the single model and model year with the most complaints, and its share. Flags one-off spikes."""
    pt = {f"{m['make']} {m['model']}": m["powertrain"] for m in models}
    e = early_complaints(c, years, early).assign(powertrain=lambda d: d["model_key"].map(pt))
    rows = []
    for name, g in e.groupby("powertrain"):
        n = g.groupby(["model_key", "model_year"]).size()
        rows.append({"powertrain": name, "model_key": n.idxmax()[0], "model_year": int(n.idxmax()[1]), "share": float(n.max() / len(g))})
    return pd.DataFrame(rows)


def watch_list(summary: pd.DataFrame, retention: pd.DataFrame, measures: list[str] = MEASURES) -> pd.DataFrame:
    """Defect score (average percentile rank of three volume-neutral measures) joined to value loss from Module 1.

    A model is on the watch list when it is at or above the median on BOTH defect score and value loss, among models that have both."""
    s = summary.merge(retention, on="model_key", how="left")
    if "model_years_sold" not in s:
        s["model_years_sold"] = np.nan
    ok = s["n_complaints_early"] >= MIN_COMPLAINTS
    for col in measures:
        s.loc[ok, f"rank_{col}"] = s.loc[ok, col].rank(pct=True)
    s["defect_score"] = s[[f"rank_{c}" for c in measures]].mean(axis=1)
    s["value_loss_36m"] = 1 - s["retention_36m"]
    s["family_rank_defect"] = s.groupby("family")["defect_score"].rank(ascending=False, method="min")
    both = s["defect_score"].notna() & s["value_loss_36m"].notna()
    s["watch"] = False
    if both.any():
        s.loc[both, "watch"] = ((s.loc[both, "defect_score"] >= s.loc[both, "defect_score"].median())
                                & (s.loc[both, "value_loss_36m"] >= s.loc[both, "value_loss_36m"].median()))
    s["note"] = np.where(~ok, "too few complaints to score", np.where(s["retention_36m"].isna(), "no listing value data", ""))
    cols = ["model_key", "family", "powertrain", "model_years_sold", "defect_score", "family_rank_defect", "recall_campaigns_per_model_year",
            "costly_component_share", "early_share_under_2y", "complaints_per_model_year", "n_complaints_early",
            "retention_36m", "value_loss_36m", "n_young", "n_mid", "watch", "note"]
    return s[cols].sort_values(["watch", "defect_score"], ascending=[False, False]).reset_index(drop=True)
