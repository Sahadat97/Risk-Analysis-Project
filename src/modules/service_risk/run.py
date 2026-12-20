"""Module 2: python -m src.modules.service_risk.run --country DE

Needs the raw NHTSA files (python -m src.modules.service_risk.fetch) and, for the watch list,
the listings saved by Module 1. Writes to <output_dir>/service_risk/ and a SQLite database to data/clean/<country>/.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from src.pipeline.config import ConfigError, load_config
from src.pipeline.dq_log import DataQualityLog

from . import analysis as an
from .components import COSTLY_GROUPS, GROUP_KEYWORDS
from .fetch import CMPL_ZIP, RCL_ZIP, bulk_dir
from .load import read_raw, standardise, write_sqlite


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def _md(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    rows = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    rows += ["| " + " | ".join(str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(rows)


def run(country: str, root: Path | None = None) -> int:
    cfg = load_config(country, root=root)
    if "service_risk" not in cfg.modules:
        raise ConfigError(f"{country}.yaml has no modules.service_risk block")
    p = cfg.modules["service_risk"]
    early, models = p["early_life_years"], p["models"]
    raw = bulk_dir(cfg.root)
    if not (raw / CMPL_ZIP).exists() or not (raw / RCL_ZIP).exists():
        raise FileNotFoundError(f"NHTSA files not found in {raw}. Run `python -m src.modules.service_risk.fetch` first.")
    out = cfg.output_dir / "service_risk"
    out.mkdir(parents=True, exist_ok=True)

    log = DataQualityLog()
    c0, r0 = read_raw(raw, models, list(range(p["model_years"][0], p["model_years"][1] + 1)))
    c, cc, r = standardise(c0, r0, log)
    write_sqlite(cfg.root / "data" / "clean" / cfg.country / "service_risk.sqlite",
                 {"complaints": c, "complaint_components": cc, "recalls": r})

    pull_year = int(c["filed_year"].max())
    years = an.full_window_years(p["model_years"], early, pull_year)
    summary = an.model_summary(c, cc, r, models, years, early, p["min_complaints_per_model_year"])
    by_mc = an.by_model_year_component(c, cc, years, early)
    comp = an.powertrain_composition(c, cc, models, years, early)
    curves, medians = an.timing_curves(c, cc, models, years, early)

    lpath = cfg.root / "data" / "clean" / cfg.country / "residual_value_listings.parquet"
    if lpath.exists():
        retention = an.retention_from_listings(pd.read_parquet(lpath), models, p["min_listings_for_retention"])
    else:
        print(f"Note: {lpath.name} not found (run Module 1 first); the watch list has no value data.")
        retention = pd.DataFrame({"model_key": summary["model_key"], "n_young": 0, "n_mid": 0, "retention_36m": np.nan})
    watch = an.watch_list(summary, retention)
    stability = an.watch_stability(summary, retention)
    spikes = an.largest_cohort(c, models, years, early)

    log.save(out)
    by_mc.to_csv(out / "complaints_by_model_year_component.csv", index=False)
    summary.to_csv(out / "model_summary.csv", index=False)
    comp.to_csv(out / "powertrain_component_mix.csv", index=False)
    curves.to_csv(out / "timing_curves.csv", index=False)
    medians.to_csv(out / "timing_medians.csv", index=False)
    watch.to_csv(out / "watch_list.csv", index=False)
    plot_timing(curves, out / "timing_curves.png")
    plot_heatmap(by_mc, summary, out / "component_heatmap.png")
    metrics = {"complaints": len(c), "recalls": len(r), "pull_year": pull_year, "model_years_used": years, "early_life_years": early,
               "source_files_dated": {n: datetime.fromtimestamp((raw / n).stat().st_mtime).date().isoformat() for n in (CMPL_ZIP, RCL_ZIP)},
               "models_without_recalls": sorted(set(summary.model_key) - set(r.model_key))}
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    write_results(out, cfg.market_name, metrics, summary, comp, medians, watch, stability, spikes, log)
    print(f"Results: {out / 'results.md'}")
    return 0


def plot_timing(curves: pd.DataFrame, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6.5, 4))
    for name, g in curves[curves["kind"] == "powertrain"].groupby("name"):
        ax.plot(g["age_years"], g["cumulative_share"] * 100, label=name)
    ax.set_xlabel("Vehicle age at complaint (years since 1 Jan of model year)")
    ax.set_ylabel("% of the group's first-5-year complaints filed by this age")
    ax.set_title("When complaints are filed, by powertrain", fontsize=10)
    ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)


def plot_heatmap(by_mc: pd.DataFrame, summary: pd.DataFrame, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    tab = by_mc.groupby(["model_key", "component_group"])["complaints"].sum().unstack(fill_value=0)
    n = summary.set_index("model_key")["n_complaints_early"].reindex(tab.index)
    share = tab.div(n, axis=0)
    share = share[share.sum().sort_values(ascending=False).index]
    order = summary.set_index("model_key").loc[share.index].sort_values(["family", "model_key"]).index
    share = share.loc[order]
    fig, ax = plt.subplots(figsize=(11, 7))
    im = ax.imshow(share.to_numpy(), cmap="Reds", aspect="auto")
    ax.set_xticks(range(share.shape[1]), share.columns, rotation=45, ha="right", fontsize=8)
    ax.set_yticks(range(share.shape[0]), share.index, fontsize=8)
    for i in range(share.shape[0]):
        for j in range(share.shape[1]):
            v = share.iat[i, j]
            if v >= 0.02:
                ax.text(j, i, f"{v * 100:.0f}", ha="center", va="center", fontsize=6, color="white" if v > 0.35 else "black")
    ax.set_title("Share of each model's first-5-year complaints touching each component group (%, rows sorted by body family)", fontsize=9)
    fig.colorbar(im, ax=ax, fraction=0.03); fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)


def write_results(out: Path, market: str, m: dict, summary: pd.DataFrame, comp: pd.DataFrame, med: pd.DataFrame, watch: pd.DataFrame,
                  stability: dict[str, int], spikes: pd.DataFrame, log: DataQualityLog) -> None:
    scored = watch[watch["defect_score"].notna()]
    # Complaint-level shares (each complaint counted once), weighted over the models of each powertrain.
    sm = summary[summary["n_complaints_early"] > 0]
    pt_costly = {pt: float((g["costly_component_share"] * g["n_complaints_early"]).sum() / g["n_complaints_early"].sum())
                 for pt, g in sm.groupby("powertrain")}
    hev = comp[(comp["component_group"] == "hybrid_ev_propulsion") & (comp["powertrain"] != "combustion")].set_index("powertrain")["share_of_complaints"]
    spike = spikes.set_index("powertrain")
    med_pt = med[med["kind"] == "powertrain"].set_index("name")
    top, bottom = scored.head(0), scored
    ranked = scored.sort_values("defect_score", ascending=False)
    w = watch[watch["watch"]]
    lines = [
        "# Module 2: service and maintenance risk (NHTSA complaints and recalls)", "",
        f"US owner complaints and recall campaigns for {len(summary)} models that are also sold in Europe. Self-reported, US only, no sales or fleet size, no repair cost.", "",
        "## Findings (finding, number, caveat)", "",
        f"1. **Coverage.** {m['complaints']:,} complaints and {m['recalls']:,} recall records after cleaning, for model years "
        f"{m['model_years_used'][0]} to {m['model_years_used'][-1]}, each followed over its first {m['early_life_years']} years of life "
        f"(NHTSA bulk files downloaded {m['source_files_dated'][CMPL_ZIP]}; only model years with enough complaints to show the model was sold are counted). *Caveat:* only complaints filed by owners, not all defects; "
        f"older model years have had longer to attract complaints, which is why the window is fixed at {m['early_life_years']} years.",
        f"2. **Where the problems cluster.** Complaints touching a propulsion or electrical group (engine, power train, electrical, fuel, hybrid/EV): "
        + ", ".join(f"{k} {_pct(v)}" for k, v in sorted(pt_costly.items())) + " (share of complaints, each counted once). "
        + (f"Hybrid or EV propulsion alone: {', '.join(f'{k} {_pct(v)}' for k, v in hev.items())} of those models' complaints. " if len(hev) else "")
        + "*Caveat:* complaints show where problems cluster, not what a repair costs, and events such as the VW diesel emissions case may inflate some engine counts (not separated here).",
        f"3. **When complaints are filed.** Share of first-5-year complaints filed by age 2: "
        + ", ".join(f"{k} {_pct(r['share_by_age_2'])} (median age {r['median_age_years']:.1f} years, n={int(r['n']):,})" for k, r in med_pt.iterrows())
        + ". *Caveat:* this is the timing of complaints among complained-about vehicles, not the chance that a vehicle fails; the electric group has only two models, and single cohorts can dominate: "
        + "; ".join(f"{_pct(r['share'])} of {k} complaints are {r['model_key']} model year {r['model_year']}" for k, r in spike.iterrows()) + ".",
        f"4. **Defect score (relative).** Across {len(scored)} scored models, highest: "
        + ", ".join(f"{r.model_key} ({r.defect_score:.2f})" for r in ranked.head(3).itertuples())
        + "; lowest: " + ", ".join(f"{r.model_key} ({r.defect_score:.2f})" for r in ranked.tail(3).itertuples())
        + ". The score averages percentile ranks of recall campaigns per model year, the costly-component share and the share of complaints filed within 2 years "
        "(equal weights, a judgement). *Caveat:* a rank, not a rate: without sales figures, raw complaint counts are driven by US sales volume, so they are shown but not scored.",
        f"5. **Watch list.** Models at or above the median on both defect score and value loss at 36 months (Module 1 listings): "
        + (", ".join(f"{r.model_key} (score {r.defect_score:.2f}, value retained {_pct(r.retention_36m)})" for r in w.itertuples()) or "none")
        + f". Models without {market} value data: " + (", ".join(watch[watch["retention_36m"].isna()]["model_key"]) or "none") + ". "
        f"*Caveat:* US complaints are matched to {market} listings by model name only; generations, engines and trims differ between the markets. "
        + "Stability: leaving out one of the three defect measures at a time, "
        + (", ".join(f"{k} stays on the list in {v} of 3" for k, v in stability.items()) or "no model is listed") + ".", "",
        "## Watch list table", "",
        _md(watch.assign(defect_score=watch.defect_score.round(2), retention_36m=watch.retention_36m.round(2),
                         value_loss_36m=watch.value_loss_36m.round(2), recall_campaigns_per_model_year=watch.recall_campaigns_per_model_year.round(2),
                         costly_component_share=watch.costly_component_share.round(2), early_share_under_2y=watch.early_share_under_2y.round(2),
                         complaints_per_model_year=watch.complaints_per_model_year.round(0))
            [["model_key", "family", "defect_score", "family_rank_defect", "retention_36m", "watch", "note"]]), "",
        "## Data cleaning (full log in `dq_log.csv`)", "", _md(log.to_frame()[["dataset", "rule", "rows_before", "rows_removed"]]), "",
        "## Limits", "",
        "- US market, self-reported complaints: they show where problems cluster, not what a repair costs.",
        "- No sales or fleet figures, so all rates are relative; ranks within a body family (`family_rank_defect`) are the safest comparison.",
        "- Vehicle age is measured from 1 January of the model year (about plus or minus one year).",
        "- The component groups are keyword groups over NHTSA's component text; one complaint can fall in several groups.", ""]
    (out / "results.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Module 2: service and maintenance risk.")
    ap.add_argument("--country", required=True)
    args = ap.parse_args(argv)
    try:
        return run(args.country.upper())
    except (ConfigError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
