"""Streamlit dashboard:  streamlit run dashboard/app.py   (run `python -m src.run --country XX` first).

The assistant needs Ollama running with the model in config/agent/<CC>.yaml; the rest works without it."""
import sys
import urllib.error
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.deliverables.data import filter_listings, listings, load  # noqa: E402

st.set_page_config(page_title="FleetRisk Lab", layout="wide")


@st.cache_data(show_spinner="Reading module outputs")
def outputs(country: str):
    o = load(country, root=ROOT)
    cols = ["make", "model_group", "fuel_type", "age_months", "age_years", "price", "mileage_km"]
    return o, listings(o)[cols]


@st.cache_resource(show_spinner="Loading the document search")
def document_search(country: str):
    from src.modules.rag.run import load_rag
    return load_rag(load_config_cached(country))[0]


def load_config_cached(country: str):
    from src.pipeline.config import load_config
    return load_config(country, root=ROOT)


countries = sorted(p.parent.name for p in ROOT.glob("reports/*/summary.md"))
if not countries:
    st.error("No results yet. Run: python -m src.run --country <CC>")
    st.stop()

st.title("FleetRisk Lab")
st.caption("Portfolio project on public data. No BMW or Alphabet data. Asking prices, not sale prices.")
country = st.sidebar.selectbox("Country", countries)
o, cars = outputs(country)
cur = o.cfg.currency
top_age = int(cars["age_years"].max()) + 1
if "pending_filters" in st.session_state:  # set by Apply on an assistant suggestion; must be applied before the widgets are drawn
    f = st.session_state.pop("pending_filters")
    st.session_state.update(f_makes=f["makes"], f_fuels=f["fuel_types"], f_ages=(f["age_min"], f["age_max"]))
makes = st.sidebar.multiselect("Make", sorted(cars["make"].dropna().unique()), placeholder="All makes", key="f_makes")
fuels = st.sidebar.multiselect("Fuel type", sorted(cars["fuel_type"].dropna().unique()), placeholder="All fuel types", key="f_fuels")
ages = st.sidebar.slider("Vehicle age (years)", 0, top_age, (0, min(10, top_age)), key="f_ages")
st.sidebar.caption("Make, fuel and age filter the listings. Module results that were not fitted per filter say so.")

view = filter_listings(cars, makes, fuels, ages)

with st.expander("Assistant: ask about the results or say which cars to show", expanded=True):
    st.caption("Runs a local language model (qwen3:8b) that uses tools: the filters, listing counts, module results, and the "
               "checked document search from stage 2. It can be wrong; each answer lists the tools it used.")
    chat = st.session_state.setdefault("chat", [])
    for turn in chat[-6:]:
        with st.chat_message(turn["role"]):
            st.write(turn["content"])
            if turn.get("tools"):
                st.caption("Tools: " + "; ".join(turn["tools"]) + f" ({turn['seconds']:.0f} s)")
    proposal = st.session_state.get("proposal")
    if proposal:  # the assistant only suggests filters; nothing changes until Apply
        shown = len(filter_listings(cars, proposal["makes"], proposal["fuel_types"], (proposal["age_min"], proposal["age_max"])))
        st.info(f"Suggested filters: {', '.join(proposal['makes']) or 'all makes'}; {', '.join(proposal['fuel_types']) or 'all fuel types'}; "
                f"age {proposal['age_min']} up to {proposal['age_max']} years ({shown:,} listings).")
        apply_col, dismiss_col, _ = st.columns([1, 1, 5])
        if apply_col.button("Apply filters", type="primary"):
            st.session_state["pending_filters"] = st.session_state.pop("proposal")
            st.rerun()
        if dismiss_col.button("Dismiss"):
            st.session_state.pop("proposal")
            st.rerun()
    question = st.chat_input("For example: show BMW diesel cars under 5 years, or what share of EV complaints are about the battery?")
    if question:
        from src.modules.agent.run import build
        state = {"makes": list(makes), "fuel_types": list(fuels), "age_min": ages[0], "age_max": ages[1]}
        try:
            _, agent = build(country, root=ROOT, state=state, outputs=o, cars=cars, rag=lambda: document_search(country), backend="direct")
            with st.spinner("Thinking"):
                run = agent.run(question, history=[{"role": t["role"], "content": t["content"]} for t in chat[-4:]])
        except (urllib.error.URLError, ConnectionError) as exc:
            st.error(f"The local model is not reachable ({exc}). Start Ollama and try again.")
            st.stop()
        used = [f"{s['tool']}" + (f" failed: {s['error']}" if s["error"] else "") for s in run["steps"] if s["kind"] == "tool"]
        chat += [{"role": "user", "content": question}, {"role": "assistant", "content": run["answer"], "tools": used, "seconds": run["seconds"]}]
        st.session_state.pop("proposal", None)
        if run["proposal"] and run["proposal"] != state:
            st.session_state["proposal"] = run["proposal"]
        st.rerun()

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
