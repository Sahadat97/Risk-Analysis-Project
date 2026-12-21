"""Streamlit dashboard:  streamlit run dashboard/app.py   (run `python -m src.run --country XX` first).

The assistant needs Ollama running with the model in config/agent/<CC>.yaml; the rest works without it.
Without the cleaned listings (as on the hosted version, where the scraped data may not be published) the listing
figures come from the published summary in reports/<CC>/dashboard/; FLEETRISK_SUMMARY_ONLY=1 forces that mode."""
import os
import sys
import urllib.error
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.deliverables import agent_demo  # noqa: E402
from src.deliverables import summary as listing_summary  # noqa: E402
from src.deliverables.data import filter_listings, listings, load  # noqa: E402

st.set_page_config(page_title="FleetRisk Lab", layout="wide")


@st.cache_data(show_spinner="Reading module outputs")
def outputs(country: str):
    """Module outputs plus either the listings (local) or the published listing summary (hosted)."""
    o = load(country, root=ROOT)
    raw = o.cfg.root / "data" / "clean" / o.cfg.country / f"{o.cfg.modules['residual_value']['dataset']}.parquet"
    if raw.exists() and not os.environ.get("FLEETRISK_SUMMARY_ONLY"):
        cols = ["make", "model_group", "fuel_type", "age_months", "age_years", "price", "mileage_km"]
        return o, listings(o)[cols], None
    return o, None, listing_summary.read(o)


@st.cache_resource(show_spinner="Loading the document search")
def document_search(country: str):
    from src.modules.rag.run import load_rag
    return load_rag(load_config_cached(country))[0]


def load_config_cached(country: str):
    from src.pipeline.config import load_config
    return load_config(country, root=ROOT)


MARK = {"right": "✅", "partly right": "🟡", "wrong": "❌"}


def recorded_runs(demo: dict | None) -> None:
    """Hosted version: replay saved runs of the local model, every one of a test set, with the verdict read by hand."""
    if demo is None:
        st.info("The assistant runs a local language model through Ollama, so it works only when you run the dashboard "
                "on your own computer with the data (see the README).")
        return
    c = demo["counts"]
    st.caption(f"Recorded runs, not live: the assistant needs a local model ({demo['model']}, prompt {demo['prompt_version']}), "
               f"which the hosted version does not have. These are all {len(demo['runs'])} runs on the '{demo['task_set']}' "
               f"tasks, recorded on {demo['recorded']} and not re-run here. Verdicts were {demo['verdicts_by']}: "
               f"{c.get('right', 0)} right, {c.get('partly right', 0)} partly right, {c.get('wrong', 0)} wrong.")
    runs = demo["runs"]
    pick = st.selectbox("Recorded request", range(len(runs)), key="demo_pick",
                        format_func=lambda i: f"{MARK[runs[i]['verdict']]} {runs[i]['question']}")
    run = runs[pick]
    with st.chat_message("user"):
        st.write(run["question"])
    with st.chat_message("assistant"):
        st.write(run["answer"])
        used = [t["tool"] + (f" failed: {t['error']}" if t["error"] else "") for t in run["tools"]]
        st.caption("Tools: " + ("; ".join(used) or "none") + (" (after being sent back once to look it up)" if run["reminded"] else "")
                   + f" ({run['seconds']:.0f} s)")
    verdict = f"Read by hand: {run['verdict']}." + (f" {run['note']}" if run["note"] else "")
    {"right": st.success, "partly right": st.warning, "wrong": st.error}[run["verdict"]](verdict)
    f = run["suggested_filters"]
    if f:
        shown = int(listing_summary.filter_groups(groups, f["makes"], f["fuel_types"], (f["age_min"], f["age_max"]))["n"].sum())
        st.info(f"Suggested filters: {', '.join(f['makes']) or 'all makes'}; {', '.join(f['fuel_types']) or 'all fuel types'}; "
                f"age {f['age_min']} up to {f['age_max']} years ({shown:,} listings).")
        if st.button("Apply filters", type="primary", key="demo_apply"):
            st.session_state["pending_filters"] = f
            st.rerun()


countries = sorted(p.parent.name for p in ROOT.glob("reports/*/summary.md"))
if not countries:
    st.error("No results yet. Run: python -m src.run --country <CC>")
    st.stop()

st.title("FleetRisk Lab")
st.caption("Portfolio project on public data. No BMW or Alphabet data. Asking prices, not sale prices.")
country = st.sidebar.selectbox("Country", countries)
o, cars, groups = outputs(country)
local = cars is not None
if not local and groups is None:
    st.error("Neither the listings nor the listing summary was found. Run: python -m src.run --country "
             f"{country}, then python -m src.deliverables.summary --country {country}")
    st.stop()
if not local:
    st.info("Hosted version. The listings are scraped data that may not be published, so listing figures come from a "
            "published summary: exact counts, estimated medians. The assistant needs a local model, so here it replays "
            "recorded runs; it runs live only on your own computer.")
source = cars if local else groups
cur = o.cfg.currency
top_age = int(cars["age_years"].max()) + 1 if local else int(groups["age"].max()) + 1
if "pending_filters" in st.session_state:  # set by Apply on an assistant suggestion; must be applied before the widgets are drawn
    f = st.session_state.pop("pending_filters")
    st.session_state.update(f_makes=f["makes"], f_fuels=f["fuel_types"], f_ages=(f["age_min"], f["age_max"]))
makes = st.sidebar.multiselect("Make", sorted(source["make"].dropna().unique()), placeholder="All makes", key="f_makes")
fuels = st.sidebar.multiselect("Fuel type", sorted(source["fuel_type"].dropna().unique()), placeholder="All fuel types", key="f_fuels")
ages = st.sidebar.slider("Vehicle age (years)", 0, top_age, (0, min(10, top_age)), key="f_ages")
st.sidebar.caption("Make, fuel and age filter the listings. Module results that were not fitted per filter say so.")

view = filter_listings(cars, makes, fuels, ages) if local else listing_summary.filter_groups(groups, makes, fuels, ages)
count = len(view) if local else int(view["n"].sum())

with st.expander("Assistant: ask about the results or say which cars to show", expanded=True):
    if not local:
        recorded_runs(agent_demo.read(o))
    else:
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
    if count == 0:
        st.info("No listings match these filters.")
    else:
        c1, c2, c3 = st.columns(3)
        c1.metric("Listings", f"{count:,}")
        if local:
            price, mileage = view["price"].median(), view["mileage_km"].median()
            by_age = view.assign(age=view["age_years"].astype(int)).groupby(["age", "fuel_type"])["price"].agg(["median", "size"]).reset_index()
        else:
            price, mileage = listing_summary.median(view, "price"), listing_summary.median(view, "mileage_km")
            by_age = listing_summary.by_age_and_fuel(view).dropna(subset=["median"])
        shown = (lambda x: "too few" if pd.isna(x) else f"{x:,.0f}") if local else (lambda x: "too few" if pd.isna(x) else f"≈ {x:,.0f}")
        c2.metric(f"Median asking price ({cur})", shown(price))
        c3.metric("Median mileage (km)", shown(mileage))
        if not local:
            st.caption(f"Medians estimated from per-group percentiles (groups of make, fuel and year of age): usually within 1 to 3% "
                       f"of the true value. Groups under {listing_summary.MIN_GROUP} listings publish only their count; when they "
                       f"hold over {100 - 100 * listing_summary.MIN_COVERAGE:.0f}% of the selection, no median is shown.")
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
