"""Module 1: python -m src.modules.residual_value.run --country DE

Reads the cleaned used-car table written by the pipeline (run `python -m src.pipeline.run --country DE` first).
Writes everything to <output_dir>/residual_value/.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src.pipeline.config import ConfigError, CountryConfig, load_config
from src.pipeline.dq_log import DataQualityLog

from . import backtest as bt
from .curves import depreciation_curves, forecast_vs_actual, reference_vehicles, value_range
from .features import prepare
from .models import GbmModel, OlsModel, QUANTILES
from .simulate import build_portfolio, residual_pool, simulate, summarise, tail_drivers, thin_anchor_share

SENSITIVITY_TRIALS = 2000


def load_clean(cfg: CountryConfig, dataset: str) -> pd.DataFrame:
    path = cfg.root / "data" / "clean" / cfg.country / f"{dataset}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run `python -m src.pipeline.run --country {cfg.country}` first "
                                "(it only writes cleaned tables when all data checks pass).")
    return pd.read_parquet(path)


def evaluate(train: pd.DataFrame, test: pd.DataFrame, seed: int) -> tuple[dict, dict]:
    """Fit regression and boosting on `train`, score both on `test`. Returns (metrics, fitted models)."""
    ols, gbm = OlsModel().fit(train), GbmModel(seed=seed).fit(train)
    p_ols, p_gbm = ols.predict_log(test), gbm.predict_log(test)
    metrics = {"regression": bt.error_metrics(test["price"], p_ols), "boosting": bt.error_metrics(test["price"], p_gbm)}
    segs = pd.concat([bt.by_segment(test, p_ols).assign(model="regression"),
                      bt.by_segment(test, p_gbm).assign(model="boosting")])
    return metrics, {"ols": ols, "gbm": gbm, "segments": segs, "p_gbm": p_gbm}


def run(country: str, root: Path | None = None) -> int:
    cfg = load_config(country, root=root)
    if "residual_value" not in cfg.modules:
        raise ConfigError(f"{country}.yaml has no modules.residual_value block")
    params = cfg.modules["residual_value"]
    out = cfg.output_dir / "residual_value"
    out.mkdir(parents=True, exist_ok=True)
    seed = params["seed"]

    log = DataQualityLog()
    df = prepare(load_clean(cfg, params["dataset"]), params, log)
    print(f"{len(df)} listings after Module 1 cleaning")
    # Cleaned listings are saved so other modules (service risk, EV comparison) can join to them.
    listings_path = cfg.root / "data" / "clean" / cfg.country / "residual_value_listings.parquet"
    df[["make", "model", "model_group", "fuel_type", "age_months", "price", "mileage_km"]].to_parquet(listings_path, index=False)

    # Step 4: back-tests
    train, test = bt.random_split(df, params["holdout_share"], seed)
    m_random, fit_random = evaluate(train, test, seed)
    train_u, test_u = bt.unseen_model_split(df, params["holdout_share"], seed)
    m_unseen, fit_unseen = evaluate(train_u, test_u, seed)
    print("random hold-out:", m_random)
    print("unseen-model hold-out:", m_unseen)

    # Step 5: percentile models on the training split, so test errors stay out-of-sample
    qmodels = {q: GbmModel(quantile=q, seed=seed).fit(train) for q in QUANTILES}
    lo, mid, hi = (qmodels[q].predict_log(test) for q in QUANTILES)
    y = np.log(test["price"].to_numpy())
    coverage = {"below_p10": float((y < lo).mean()), "above_p90": float((y > hi).mean()),
                "inside_p10_p90": float(((y >= lo) & (y <= hi)).mean())}
    ref = reference_vehicles(df, params["horizon_months"])
    vr = value_range(ref, qmodels)
    curves = depreciation_curves(df)

    # Step 6: portfolio simulation
    rng = np.random.default_rng(seed)
    port = build_portfolio(df, qmodels[0.5], params, rng)
    pool = residual_pool(test, mid, params["horizon_months"])
    sim_p = params["simulation"]
    main = simulate(port, pool, sim_p["n_years"], sim_p["rv_uplift"], sim_p["sigma_market"], sim_p["sigma_fuel"], seed)
    main_sum = summarise(main)
    grid = []
    for sm in (0.0, sim_p["sigma_market"], 2 * sim_p["sigma_market"]):
        for up in (0.0, 0.05, 0.10):
            s = summarise(simulate(port, pool, SENSITIVITY_TRIALS, up, sm, 0.0 if sm == 0 else sim_p["sigma_fuel"], seed))
            grid.append({"sigma_market": sm, "sigma_fuel": 0.0 if sm == 0 else sim_p["sigma_fuel"], "rv_uplift": up, **s})
    drivers_fuel, drivers_make = tail_drivers(main, "fuel"), tail_drivers(main, "make")

    # Outputs
    log.save(out)
    curves.to_csv(out / "depreciation_curves.csv", index=False)
    vr.to_csv(out / "value_range_36m.csv", index=False)
    pd.concat([fit_random["segments"].assign(split="random"), fit_unseen["segments"].assign(split="unseen_model")]
              ).to_csv(out / "backtest_by_segment.csv", index=False)
    pd.DataFrame(grid).to_csv(out / "simulation_sensitivity.csv", index=False)
    drivers_fuel.to_csv(out / "tail_drivers_fuel.csv", index=False)
    drivers_make.to_csv(out / "tail_drivers_make.csv", index=False)
    ols_age = fit_random["ols"].result
    metrics = {"forecast_vs_actual_median": forecast_vs_actual(vr, df, params["horizon_months"]),
               "twin_share_random_holdout": bt.twin_share(train, test),
               "portfolio_thin_anchor_share": thin_anchor_share(df, port, params["horizon_months"]),
               "n_pooled_ranges": int(vr["pooled"].sum()), "n_ranges": int(len(vr)),
               "n_listings": len(df), "n_train": len(train), "n_test": len(test), "random": m_random, "unseen_model": m_unseen,
               "percentile_coverage": coverage, "simulation_main": main_sum, "ols_r2_log_price": float(ols_age.rsquared),
               "assumptions": {k: sim_p[k] for k in ("sigma_market", "sigma_fuel", "rv_uplift")}}
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    plot_curves(curves, out / "depreciation_curves.png")
    write_results(out, cfg, params, metrics, curves, vr, drivers_fuel, drivers_make, pd.DataFrame(grid), log)
    print(f"Results: {out / 'results.md'}")
    return 0


def plot_curves(curves: pd.DataFrame, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    # Plot only segments with a solid youngest-age reference (200+ listings) and points with 100+ listings.
    big = curves[(curves["age_year"] == 0) & (curves["n"] >= 200)][["segment_type", "segment"]]
    curves = curves.merge(big, on=["segment_type", "segment"]).query("n >= 100")
    for ax, kind, title in zip(axes, ("fuel_type", "make"), ("By fuel type", "By make (largest)")):
        for name, g in curves[curves["segment_type"] == kind].groupby("segment"):
            ax.plot(g["age_year"], g["value_retained"] * 100, marker="o", ms=3, label=name)
        ax.set_title(title); ax.set_xlabel("Vehicle age (years)"); ax.grid(alpha=0.3); ax.legend(fontsize=7)
    axes[0].set_ylabel("Median asking price, % of youngest listings")
    fig.suptitle("Depreciation curves (asking prices, youngest listings = 100%)", fontsize=10)
    fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def write_results(out, cfg, params, m, curves, vr, d_fuel, d_make, grid, log) -> None:
    r, u, c, s = m["random"], m["unseen_model"], m["percentile_coverage"], m["simulation_main"]
    h = params["horizon_months"]
    cv = curves[curves["segment_type"] == "fuel_type"].set_index(["segment", "age_year"])
    parts = []
    for fuel in sorted(curves[curves["segment_type"] == "fuel_type"]["segment"].unique()):
        if (fuel, 0) in cv.index and (fuel, 3) in cv.index and cv.loc[(fuel, 0), "n"] >= 200 and cv.loc[(fuel, 3), "n"] >= 200:
            parts.append(f"{fuel} {_pct(cv.loc[(fuel, 3), 'value_retained'])} (n={int(cv.loc[(fuel, 3), 'n'])})")
    ret_txt = ", ".join(parts) or "not enough listings in both age groups"
    a = m["assumptions"]
    fv = m["forecast_vs_actual_median"]["single_models"]
    fv_text = (f"for single models with 30+ listings near that age the median forecast is {fv['median_ratio']:.2f}x the actual median of those listings "
               f"(80% of models between {fv['p10_ratio']:.2f}x and {fv['p90_ratio']:.2f}x, n={fv['n']})" if fv["n"] else
               "no single model has 30+ listings near that age to compare with")
    lines = [
        f"# Module 1: residual value ({cfg.country})", "",
        f"Asking prices from one scrape of {cfg.market_name} listings, read as a snapshot dated {params['snapshot_date']} (an assumption). Not sale prices, no new-car list price, no listing date.", "",
        "## Findings (finding, number, caveat)", "",
        f"1. **Prediction accuracy.** Gradient boosting predicts an unseen listing's asking price with a median error of "
        f"{_pct(r['boosting']['median_ape'])} (regression: {_pct(r['regression']['median_ape'])}), tested on {r['boosting']['n']:,} "
        f"random hold-out listings. *Caveat:* {_pct(m['twin_share_random_holdout'])} of hold-out listings have a same-description twin in the training data (the duplicate rule only removes exact copies), so the figure is slightly optimistic.",
        f"2. **New vehicle models are harder.** On vehicle models never seen in training, median error rises to "
        f"{_pct(u['boosting']['median_ape'])} (boosting) and {_pct(u['regression']['median_ape'])} (regression, which pools unseen models by make). "
        f"*Caveat:* no time-based split is possible because the file has no listing date, so drift over time is untested.",
        f"3. **Value retained at age 36 to 47 months** (median asking price vs the youngest listings, under 12 months, of the same fuel type; only fuel types with at least 200 listings in both age groups): {ret_txt}. "
        f"*Caveat:* compares different cars at different ages (a cross-section), not one car over time; the youngest listings are not the new-car price, so retention is relative to a one-year-old market.",
        f"4. **Value range at {h} months.** The 10th to 90th percentile models cover {_pct(c['inside_p10_p90'])} of hold-out listings "
        f"(target 80%; {_pct(c['below_p10'])} fall below the 10th, {_pct(c['above_p90'])} above the 90th). "
        f"Ranges for {len(vr)} vehicle models are in `value_range_36m.csv`; {fv_text}. "
        f"*Caveat:* {m['n_pooled_ranges']} of the {m['n_ranges']} ranges are pooled '<make> | other' groups (flagged `pooled`) "
        f"whose single typical vehicle is not one real car, so treat those as indicative only. The range is the spread of asking prices, not of what cars sell for.",
        f"5. **Portfolio risk** ({sim_p_n(params):,} simulated vehicles, {params['simulation']['n_years']:,} simulated outcomes, contract residual value = median forecast): "
        f"expected loss (mean shortfall of actual value below contract value) {_pct(s['expected_loss_pct_rv'])} of contract value, "
        f"95th percentile loss {_pct(s['p95_loss_pct_rv'])}, expected shortfall at 95% (average of the worst 5% of outcomes) {_pct(s['expected_shortfall_95_pct_rv'])}. "
        f"*Caveat:* even with no shocks the expected loss is positive, because a median residual value is missed about half the time. {_pct(m['portfolio_thin_anchor_share'])} of simulated vehicles are models with under 20 listings near the horizon age (mostly new models), whose forecast is extrapolated. The tail depends on two **assumed** shocks (market {a['sigma_market']}, fuel type {a['sigma_fuel']}, in log-price terms) "
        f"because the data cannot measure market-wide moves. Without them the tail is much smaller, see the sensitivity table.", "",
        "## Segments driving the tail (worst 5% of outcomes)", "",
        "Read with care: the market and fuel shocks are assumed equal for every fuel type, so differences between fuel types here come only from the spread of model errors, not from measured market risk.", "",
        "By fuel type:", "", _md(d_fuel.assign(share_of_tail_loss=d_fuel.share_of_tail_loss.map(_pct), share_of_rv=d_fuel.share_of_rv.map(_pct))
                                 [["segment", "share_of_tail_loss", "share_of_rv"]]), "",
        "Largest makes:", "", _md(d_make.head(8).assign(share_of_tail_loss=d_make.head(8).share_of_tail_loss.map(_pct),
                                                        share_of_rv=d_make.head(8).share_of_rv.map(_pct))[["segment", "share_of_tail_loss", "share_of_rv"]]), "",
        "## Sensitivity (2,000 outcomes each)", "",
        _md(grid.assign(expected_loss_pct_rv=grid.expected_loss_pct_rv.map(_pct), p95_loss_pct_rv=grid.p95_loss_pct_rv.map(_pct))
            [["sigma_market", "sigma_fuel", "rv_uplift", "expected_loss_pct_rv", "p95_loss_pct_rv"]]), "",
        "## Data cleaning (full log in `dq_log.csv`)", "", _md(log.to_frame()[["rule", "rows_before", "rows_removed"]]), "",
        "## Limits", "",
        "- Asking prices, not sale prices; no new-car list price (youngest listings are the reference point).",
        "- One snapshot: no listing date, so no time-based back-test and no measured market-wide price risk.",
        "- The simulated market and fuel shocks and the snapshot date are assumptions set in the country config.",
        "- Mileage and age are as advertised; condition, options and trim are not in the data.",
        "- The outlier rule removes obvious typos but can also remove a few real rarities such as hypercars; these are outside the scope of a lease portfolio.", ""]
    (out / "results.md").write_text("\n".join(lines), encoding="utf-8")


def sim_p_n(params: dict) -> int:
    return params["simulation"]["n_vehicles"]


def _md(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    rows = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    rows += ["| " + " | ".join(str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Module 1: residual value risk.")
    ap.add_argument("--country", required=True)
    args = ap.parse_args(argv)
    try:
        return run(args.country.upper())
    except (ConfigError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
