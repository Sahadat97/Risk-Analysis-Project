"""Star-schema CSV tables for Power BI, plus the step-by-step guide. No .pbix: build it from these files."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .data import Outputs, complaints_by_model, listings


def tables(o: Outputs) -> dict[str, pd.DataFrame]:
    cars = listings(o)
    cars = cars.assign(age_years_whole=cars["age_years"].astype(int))
    summary = (cars.groupby(["make", "model_group", "fuel_type", "age_years_whole"], as_index=False)
               .agg(listings=("price", "size"), price_total=("price", "sum"), median_price=("price", "median"),
                    mileage_total_km=("mileage_km", "sum")))
    summary.insert(0, "country", o.cfg.country)
    ranges = o.tables["residual_value/value_range_36m"][["model_group", "make", "fuel_type", "p10", "p50", "p90", "n_listings_near_horizon", "pooled"]]
    risk = o.tables["service_risk/watch_list"][["model_key", "powertrain", "defect_score", "retention_36m", "value_loss_36m",
                                               "recall_campaigns_per_model_year", "costly_component_share", "watch"]]
    out = {
        "dim_fuel": pd.DataFrame({"fuel_type": sorted(set(summary["fuel_type"]) | set(ranges["fuel_type"]))}),
        "dim_make": pd.DataFrame({"make": sorted(set(summary["make"]) | set(ranges["make"]))}),
        "dim_service_model": risk,
        "fact_listings": summary,
        "fact_value_range": ranges.assign(country=o.cfg.country),
        "fact_complaints": complaints_by_model(o),
        "fact_insurance": o.tables["insurance/simulation_summary"].assign(country=o.cfg.country),
        "fact_powertrain": o.tables["powertrain/value_retention_by_fuel"].dropna(subset=["retention"])
                           [["fuel_type", "n", "retention", "low", "high"]].assign(country=o.cfg.country),
    }
    return out


RELATIONSHIPS = [  # (many side, one side)
    ("fact_listings[fuel_type]", "dim_fuel[fuel_type]"),
    ("fact_listings[make]", "dim_make[make]"),
    ("fact_value_range[fuel_type]", "dim_fuel[fuel_type]"),
    ("fact_value_range[make]", "dim_make[make]"),
    ("fact_powertrain[fuel_type]", "dim_fuel[fuel_type]"),
    ("fact_complaints[model_key]", "dim_service_model[model_key]"),
]

MEASURES = {
    "Listings": "SUM ( fact_listings[listings] )",
    "Average asking price": "DIVIDE ( SUM ( fact_listings[price_total] ), SUM ( fact_listings[listings] ) )",
    "Average mileage km": "DIVIDE ( SUM ( fact_listings[mileage_total_km] ), SUM ( fact_listings[listings] ) )",
    "Median value at 36 months (typical model)": "MEDIAN ( fact_value_range[p50] )",
    "Range width share": "AVERAGEX ( fact_value_range, DIVIDE ( fact_value_range[p90] - fact_value_range[p10], fact_value_range[p50] ) )",
    "Complaints": "SUM ( fact_complaints[complaints] )",
    "Watch list models": "CALCULATE ( COUNTROWS ( dim_service_model ), dim_service_model[watch] = TRUE () )",
    "Expected loss": "SUM ( fact_insurance[expected_loss] )",
    "99th percentile loss": "SUM ( fact_insurance[p99] )",
    "Value kept": "AVERAGE ( fact_powertrain[retention] )",
}


def guide(o: Outputs, data: dict[str, pd.DataFrame]) -> str:
    lines = [
        "# Building the Power BI report", "",
        "Power BI Desktop runs on Windows only. On a Mac, use a Windows PC or virtual machine, or use the Streamlit dashboard.",
        "These steps have not been tried in Power BI, so expect small differences in menu names.", "",
        f"Data market: {o.cfg.country}. Amounts in {o.cfg.currency}. Asking prices, not sale prices.", "",
        "## 1. Load", "",
        "Get data > Text/CSV, once per file in this folder. Check that numbers load as numbers and `watch` as True/False.", "",
        "| File | Rows | Columns |", "| --- | --- | --- |",
    ]
    lines += [f"| {name}.csv | {len(df):,} | {', '.join(df.columns)} |" for name, df in data.items()]
    lines += ["", "## 2. Relationships", "", "Model view. Create each as many-to-one with single filter direction.", "",
              "| Many side | One side |", "| --- | --- |"]
    lines += [f"| {a} | {b} |" for a, b in RELATIONSHIPS]
    lines += ["", "## 3. Measures", "", "Home > New measure, one per block.", ""]
    for name, dax in MEASURES.items():
        lines += ["```dax", f"{name} = {dax}", "```", ""]
    lines += [
        "## 4. Pages", "",
        "| Page | Visuals | Slicers |", "| --- | --- | --- |",
        "| Residual value | Line chart of Average asking price by age_years_whole and fuel_type; table of model_group with p10, p50, p90 | make, fuel_type, age_years_whole |",
        "| Service risk | Bar chart of defect_score by model_key; table with watch and value_loss_36m; Complaints by model_year | model_key, powertrain |",
        "| Insurance | Table of scenario with Expected loss and 99th percentile loss | scenario |",
        "| Electric vs combustion | Column chart of Value kept by fuel_type, with low and high in the tooltip | fuel_type |", "",
        "Rules: keep `scenario` on every insurance visual, because summing scenarios is meaningless. "
        "Put each dataset's limit in a text box on its page.", "",
    ]
    note = o.cfg.modules["insurance"].get("data_note", "")
    return "\n".join(lines + ([f"Insurance data note: {note}", ""] if note else []))


def build(o: Outputs) -> Path:
    folder = o.out / "powerbi"
    folder.mkdir(exist_ok=True)
    data = tables(o)
    for name, df in data.items():
        df.to_csv(folder / f"{name}.csv", index=False)
    (folder / "POWERBI_GUIDE.md").write_text(guide(o, data), encoding="utf-8")
    return folder
