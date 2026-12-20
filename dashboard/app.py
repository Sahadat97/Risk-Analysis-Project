"""Streamlit dashboard:  streamlit run dashboard/app.py   (run `python -m src.run --country XX` first)."""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.deliverables.data import listings, load  # noqa: E402

st.set_page_config(page_title="FleetRisk Lab", layout="wide")


@st.cache_data(show_spinner="Reading module outputs")
def outputs(country: str):
    o = load(country, root=ROOT)
    cols = ["make", "model_group", "fuel_type", "age_months", "age_years", "price", "mileage_km"]
    return o, listings(o)[cols]


countries = sorted(p.parent.name for p in ROOT.glob("reports/*/summary.md"))
if not countries:
    st.error("No results yet. Run: python -m src.run --country <CC>")
    st.stop()

st.title("FleetRisk Lab")
st.caption("Portfolio project on public data. No BMW or Alphabet data. Asking prices, not sale prices.")
country = st.sidebar.selectbox("Country", countries)
o, cars = outputs(country)
cur = o.cfg.currency
makes = st.sidebar.multiselect("Make", sorted(cars["make"].dropna().unique()), placeholder="All makes")
fuels = st.sidebar.multiselect("Fuel type", sorted(cars["fuel_type"].dropna().unique()), placeholder="All fuel types")
top_age = int(cars["age_years"].max()) + 1
ages = st.sidebar.slider("Vehicle age (years)", 0, top_age, (0, min(10, top_age)))
st.sidebar.caption("Make, fuel and age filter the listings. Module results that were not fitted per filter say so.")

view = cars[(cars["age_years"] >= ages[0]) & (cars["age_years"] < ages[1])]
if makes:
    view = view[view["make"].isin(makes)]
if fuels:
    view = view[view["fuel_type"].isin(fuels)]

tab1, tab2, tab3, tab4 = st.tabs(["Residual value", "Service risk", "Insurance", "Electric vs combustion"])

with tab1:
    if view.empty:
        st.info("No listings match these filters.")
    else:
        c1, c2, c3 = st.columns(3)
        c1.metric("Listings", f"{len(view):,}")
        c2.metric(f"Median asking price ({cur})", f"{view['price'].median():,.0f}")
        c3.metric("Median mileage (km)", f"{view['mileage_km'].median():,.0f}")
        by_age = view.assign(age=view["age_years"].astype(int)).groupby(["age", "fuel_type"])["price"].agg(["median", "size"]).reset_index()
        st.subheader("Median asking price by age and fuel type")
        st.caption("Ages with fewer than 30 listings are hidden, as are unlabelled fuel types. Different cars at different ages, not one car over time, so small groups can jump.")
        solid = by_age[(by_age["size"] >= 30) & ~by_age["fuel_type"].isin(["other", "unknown"])]
        if solid.empty:
            st.info("Fewer than 30 listings in every age group.")
        else:
            st.line_chart(solid.pivot(index="age", columns="fuel_type", values="median"), x_label="Age (years)", y_label=cur)
    ranges = o.tables["residual_value/value_range_36m"]
    if makes:
        ranges = ranges[ranges["make"].isin(makes)]
    if fuels:
        ranges = ranges[ranges["fuel_type"].isin(fuels)]
    st.subheader("Value range at 36 months (model forecast)")
    st.caption("Not affected by the age filter. Rows flagged pooled are indicative only.")
    st.dataframe(ranges[["model_group", "fuel_type", "p10", "p50", "p90", "n_listings_near_horizon", "pooled"]].round(0),
                 hide_index=True, width="stretch")

with tab2:
    st.caption("US self-reported complaints and recalls. A rank between models, not a failure rate. Fuel and age filters do not apply.")
    watch = o.tables["service_risk/watch_list"]
    if makes:
        watch = watch[watch["model_key"].str.lower().map(lambda k: any(k.startswith(m.lower()) for m in makes))]
    if watch.empty:
        st.info("None of the selected makes is among the models studied.")
    else:
        st.dataframe(watch[["model_key", "powertrain", "defect_score", "retention_36m", "watch", "note"]], hide_index=True, width="stretch")
        st.bar_chart(watch.dropna(subset=["defect_score"]).set_index("model_key")["defect_score"], horizontal=True)

with tab3:
    st.caption(o.cfg.modules["insurance"].get("data_note", "") + " The sidebar filters do not apply.")
    sim = o.tables["insurance/simulation_summary"]
    st.dataframe(sim[["scenario", "expected_loss", "p95", "p99", "reserve_above_expected_p99"]].round(0), hide_index=True, width="stretch")
    image = o.dir / "insurance" / "loss_distribution.png"
    if image.exists():
        st.image(str(image))

with tab4:
    v = o.tables["powertrain/value_retention_by_fuel"].dropna(subset=["retention"])
    if fuels:
        v = v[v["fuel_type"].isin(fuels)]
    st.caption("Value kept over a 36-month lease, same model and power. Make and age filters do not apply.")
    if v.empty:
        st.info("No estimate for the selected fuel types.")
    else:
        st.bar_chart(v.set_index("fuel_type")["retention"] * 100, y_label="Value kept (%)")
        st.dataframe(v[["fuel_type", "n", "retention", "low", "high"]].round(3), hide_index=True, width="stretch")
