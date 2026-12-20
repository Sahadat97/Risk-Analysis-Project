"""Module 3: python -m src.modules.insurance.run --country DE

Reads the cleaned policy and claim tables written by the pipeline. Writes to <output_dir>/insurance/.
If Rscript is installed the frequency model is repeated in R and the coefficients are compared.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src.pipeline.config import ConfigError, load_config
from src.pipeline.dq_log import DataQualityLog

from .data import prepare, split_by_policy
from .models import FrequencyGbm, FrequencyGlm, SeverityGlm, calibration, deviance, rate_by_exposure
from .simulate import simulate_years, summarise

R_COLUMNS = ["claim_count", "exposure", "driver_band", "vehicle_band", "power_band", "log_bm", "area", "log_density"]


def compare_with_r(train: pd.DataFrame, glm: FrequencyGlm, work: Path, out: Path) -> dict:
    """Fit the same model with R's glm and report the largest coefficient difference."""
    rscript = shutil.which("Rscript")
    if not rscript:
        return {"status": "Rscript not found; the R repeat was not run"}
    data, coef = work / "insurance_r_train.csv", out / "glm_coefficients_r.csv"
    train[R_COLUMNS].to_csv(data, index=False)
    proc = subprocess.run([rscript, str(Path(__file__).with_name("frequency_glm.R")), str(data), str(coef)],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        return {"status": "R run failed", "error": proc.stderr.strip()[-500:]}
    r = pd.read_csv(coef).set_index("term")["estimate"]
    py = glm.result.params.copy()
    # statsmodels 'C(area)[T.B]' and 'Intercept' correspond to R's 'areaB' and '(Intercept)'
    py.index = ["(Intercept)" if t == "Intercept" else re.sub(r"^C\((\w+)\)\[T\.(.+)\]$", r"\1\2", t) for t in py.index]
    common = py.index.intersection(r.index)
    return {"status": "ok", "r_version": proc.stdout.strip(), "terms_compared": int(len(common)), "terms_python": int(len(py)),
            "terms_r": int(len(r)), "max_abs_difference": float((py[common] - r[common]).abs().max())}


def run(country: str, root: Path | None = None) -> int:
    cfg = load_config(country, root=root)
    if "insurance" not in cfg.modules:
        raise ConfigError(f"{country}.yaml has no modules.insurance block")
    p = cfg.modules["insurance"]
    seed, cap = p["seed"], p["severity_cap"]
    clean = cfg.root / "data" / "clean" / cfg.country
    paths = [clean / f"{p[k]}.parquet" for k in ("frequency_dataset", "severity_dataset")]
    for path in paths:
        if not path.exists():
            raise FileNotFoundError(f"{path} not found. Run `python -m src.pipeline.run --country {cfg.country}` first.")
    out = cfg.output_dir / "insurance"
    out.mkdir(parents=True, exist_ok=True)

    log = DataQualityLog()
    policies, claims = prepare(pd.read_parquet(paths[0]), pd.read_parquet(paths[1]), p, log)
    tr, te, ctr, cte = split_by_policy(policies, claims, p["holdout_share"], seed)

    # Frequency
    glm, gbm = FrequencyGlm().fit(tr), FrequencyGbm(seed).fit(tr)
    null_rate = np.full(len(te), tr["claim_count"].sum() / tr["exposure"].sum())
    rate_glm, rate_gbm = glm.predict_rate(te), gbm.predict_rate(te)
    freq_metrics = {"no_factors": deviance(te, null_rate), "glm": deviance(te, rate_glm), "boosting": deviance(te, rate_gbm)}
    expo = te["exposure"].to_numpy()
    freq_cal = calibration(rate_glm, te["claim_count"].to_numpy(), expo)
    by_exposure = rate_by_exposure(policies)
    r_check = compare_with_r(tr, glm, clean, out)

    # Severity
    sev_full, sev_cap = SeverityGlm().fit(ctr), SeverityGlm(cap).fit(ctr)
    sev_metrics = {}
    for name, model in (("uncapped", sev_full), ("capped_plus_load", sev_cap)):
        sev_metrics[name] = {"mean_predicted": float(model.predict(cte).mean()), "mean_actual": float(cte["claim_amount"].mean()),
                             "load_per_claim": model.load}

    # Expected loss and calibration, against recorded amounts (so frequency = claims that have an amount)
    glm_rec = FrequencyGlm().fit(tr, "claims_with_amount")
    actual = te["policy_id"].map(cte.groupby("policy_id")["claim_amount"].sum()).fillna(0).to_numpy()
    actual_cap = te["policy_id"].map(cte.assign(a=cte["claim_amount"].clip(upper=cap)).groupby("policy_id")["a"].sum()).fillna(0).to_numpy()
    rate_rec = glm_rec.predict_rate(te)
    loss_cal = calibration(rate_rec * sev_full.predict(te), actual, expo)
    loss_cal_cap = calibration(rate_rec * sev_cap.predict(te, with_load=False), actual_cap, expo)

    # Simulation: a fleet of vehicles drawn from the hold-out policies, one full year each
    s = p["simulation"]
    fleet = te.sample(n=s["n_vehicles"], replace=True, random_state=seed)
    rates = glm.predict_rate(fleet)
    share = float(claims.shape[0] / policies["claim_count"].sum())
    amounts = claims["claim_amount"].to_numpy()
    # Full-year policies claim less per year than the model's all-policy rate; scale to their observed rate as a second basis.
    full = policies[policies["exposure"] >= 0.999]
    full_scale = float(full["claim_count"].sum() / full["exposure"].sum() / glm.predict_rate(full).mean())
    fleet_full = full.sample(n=s["n_vehicles"], replace=True, random_state=seed)
    rates_full = glm.predict_rate(fleet_full) * full_scale
    no_largest = amounts[amounts < amounts.max()]
    scenarios = [("A. model rate, all reported claims cost like recorded ones", rates, amounts, {}),
                 ("B. as A, claims capped per event", rates, amounts, {"cap": cap}),
                 ("C. as A, without the single largest observed claim", rates, no_largest, {}),
                 (f"D. as A, plus assumed year-to-year swing {s['sigma_year']}", rates, amounts, {"sigma_year": s["sigma_year"]}),
                 ("E. as A, only claims with a recorded amount cost money", rates, amounts, {"share_with_amount": share}),
                 ("F. fleet drawn from full-year policies at their claim rate, all reported claims", rates_full, amounts, {}),
                 ("G. as F, claims capped per event", rates_full, amounts, {"cap": cap}),
                 ("H. as F, only claims with a recorded amount cost money", rates_full, amounts, {"share_with_amount": share})]
    sims = {name: simulate_years(r, a, s["n_years"], seed, **kw) for name, r, a, kw in scenarios}
    table = pd.DataFrame([{"scenario": name, **summarise(sim)} for name, sim in sims.items()])
    p_largest = float(1 - np.exp(-sims[scenarios[0][0]]["claims"].mean() * (amounts == amounts.max()).mean()))

    log.save(out)
    pd.DataFrame({"term": glm.result.params.index, "frequency": glm.result.params.values}).to_csv(out / "glm_coefficients.csv", index=False)
    freq_cal.to_csv(out / "calibration_frequency.csv", index=False)
    loss_cal.to_csv(out / "calibration_loss_uncapped.csv", index=False)
    loss_cal_cap.to_csv(out / "calibration_loss_capped.csv", index=False)
    table.to_csv(out / "simulation_summary.csv", index=False)
    by_exposure.to_csv(out / "claim_rate_by_duration.csv", index=False)
    big = claims["claim_amount"] > cap
    metrics = {"policies": len(policies), "claims": len(claims), "reported_claims": int(policies["claim_count"].sum()),
               "share_of_reported_claims_with_amount": share, "claims_above_cap": int(big.sum()),
               "cost_share_above_cap": float((claims["claim_amount"] - cap).clip(lower=0).sum() / claims["claim_amount"].sum()),
               "largest_claim": float(amounts.max()), "frequency_deviance": freq_metrics, "severity": sev_metrics,
               "r_check": r_check, "severity_cap": cap, "full_year_scale": full_scale, "p_year_with_largest_claim": p_largest}
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    plot(freq_cal, loss_cal_cap, sims, out, cfg.currency)
    write_results(out, cfg.currency, p, metrics, freq_cal, loss_cal, loss_cal_cap, table, by_exposure, log)
    print(f"Results: {out / 'results.md'}")
    return 0


def plot(freq_cal, loss_cal, sims, out: Path, currency: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, tab, title in zip(axes, (freq_cal, loss_cal), ("Claims per policy-year", f"Capped loss ({currency}) per policy-year")):
        ax.plot(tab["decile"], tab["predicted_per_year"], marker="o", label="predicted")
        ax.plot(tab["decile"], tab["actual_per_year"], marker="s", label="actual")
        ax.set_title(title + " (hold-out)", fontsize=10); ax.set_xlabel("Risk decile (equal exposure)"); ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(out / "calibration.png", dpi=150); plt.close(fig)
    fig, ax = plt.subplots(figsize=(7, 4))
    names = list(sims)[:2]   # scenarios A and B
    top = np.quantile(sims[names[0]]["total"], 0.995)
    for name in names:
        ax.hist(np.minimum(sims[name]["total"], top) / 1e6, bins=60, alpha=0.6, label=name)
    ax.set_xlabel(f"Annual fleet loss, {currency} million (top 0.5% grouped at the right edge)"); ax.set_ylabel("Simulated years")
    ax.set_title("Loss distribution of the self-funded fleet", fontsize=10); ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(out / "loss_distribution.png", dpi=150); plt.close(fig)


def _md(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    rows = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    rows += ["| " + " | ".join(str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(rows)


def _money(x: float, currency: str) -> str:
    return f"{currency} {x / 1e6:.2f}m"


def write_results(out, currency, p, m, freq_cal, loss_cal, loss_cal_cap, table, by_exposure, log) -> None:
    def _eur(x: float) -> str:          # money in the configured currency
        return _money(x, currency)

    d, t, r = m["frequency_deviance"], table.set_index("scenario"), m["r_check"]
    base, capped, no_big, low, fy, fy_cap = t.iloc[0], t.iloc[1], t.iloc[2], t.iloc[4], t.iloc[5], t.iloc[6]
    gain = lambda x: (d["no_factors"] - x) / d["no_factors"] * 100
    r_text = (f"R's glm gives the same coefficients as Python: largest difference {r['max_abs_difference']:.1e} over {r['terms_compared']} terms ({r['r_version']})."
              if r["status"] == "ok" else f"R repeat: {r['status']}.")
    ratio = lambda tab: float(tab["actual"].sum() / tab["predicted"].sum())
    fmt = table.assign(**{c: table[c].map(_eur) for c in ("expected_loss", "p95", "p99", "reserve_above_expected_p99")},
                       expected_claims=table.expected_claims.round(0))
    lines = [
        "# Module 3: self-funded insurance risk", "",
        p.get("data_note", ""), "",
        "## Findings (finding, number, caveat)", "",
        f"1. **Data.** {m['policies']:,} policies and {m['claims']:,} claim amounts after cleaning. Policies report {m['reported_claims']:,} claims, so only "
        f"{m['share_of_reported_claims_with_amount'] * 100:.0f}% of reported claims have an amount. *Caveat:* what the others cost is unknown, so results are shown both ways.",
        f"2. **Frequency.** Rating factors reduce hold-out Poisson deviance by {gain(d['glm']):.1f}% (GLM) and {gain(d['boosting']):.1f}% (boosting) against a single average rate. "
        f"Ranked into risk deciles of equal exposure, actual to predicted lies between {freq_cal.actual_to_predicted.min():.2f} and {freq_cal.actual_to_predicted.max():.2f}, "
        f"and actual claims per year rise from {freq_cal.actual_per_year.iloc[0]:.3f} to {freq_cal.actual_per_year.iloc[-1]:.3f}. *Caveat:* most of the variation between policies stays unexplained. {r_text}",
        f"3. **The exposure assumption fails.** Policies lasting up to one month claim at {by_exposure.claims_per_policy_year.iloc[0]:.2f} per policy-year, full-year policies at "
        f"{by_exposure.claims_per_policy_year.iloc[-1]:.2f}. The Poisson offset assumes these are equal. *Caveat:* the reason is not in the data (claims ending a policy early is one possibility, not verified). "
        "It changes the fleet result, so both bases are shown below.",
        f"4. **Severity.** {m['claims_above_cap']} claims above {currency} {p['severity_cap']:,} carry {m['cost_share_above_cap'] * 100:.0f}% of all cost "
        f"(largest {currency} {m['largest_claim']:,.0f}). On the hold-out, actual loss is {ratio(loss_cal):.2f}x predicted without the cap and "
        f"{ratio(loss_cal_cap):.2f}x predicted with it. *Caveat:* many claims are fixed standard amounts, which a Gamma model fits poorly, and large claims are too rare to model by rating factor.",
        f"5. **Self-funded fleet of {p['simulation']['n_vehicles']:,} vehicles** ({p['simulation']['n_years']:,} simulated years). Expected annual loss is "
        f"{_eur(fy.expected_loss)} if the fleet behaves like full-year policies (F, {fy.expected_claims / p['simulation']['n_vehicles']:.3f} claims per vehicle) and {_eur(base.expected_loss)} on the all-policy model rate "
        f"(A, {base.expected_claims / p['simulation']['n_vehicles']:.3f}). The 99th percentile is "
        f"{_eur(fy.p99)} to {_eur(base.p99)}, so about {_eur(fy.reserve_above_expected_p99)} to {_eur(base.reserve_above_expected_p99)} above the expected loss to cover a 1-in-100 year. "
        f"*Caveat:* assumes claims without an amount cost like the others; if they cost nothing the figures are lower (E and H).",
        f"6. **The bad year is a few very large claims.** A simulated year contains the single largest observed claim with probability {m['p_year_with_largest_claim'] * 100:.1f}%, "
        f"and removing that one claim moves the 99th percentile from {_eur(base.p99)} to {_eur(no_big.p99)}. "
        f"Capping each claim at {currency} {p['severity_cap']:,} (what excess cover would do) gives a 99th percentile of {_eur(fy_cap.p99)} to {_eur(capped.p99)}. "
        "*Caveat:* the price of that cover is not in the data, and a reserve built on a handful of observed claims is very uncertain.", "",
        "## Claims per policy-year by policy duration", "",
        _md(by_exposure.assign(exposure=by_exposure.exposure.round(0), claims_per_policy_year=by_exposure.claims_per_policy_year.round(3))), "",
        "## Scenarios", "", _md(fmt), "",
        "## Calibration of predicted loss by risk decile, capped (hold-out)", "",
        _md(loss_cal_cap.round({"exposure": 0, "predicted": 0, "actual": 0, "predicted_per_year": 1, "actual_per_year": 1, "actual_to_predicted": 2})), "",
        "## Data cleaning (full log in `dq_log.csv`)", "", _md(log.to_frame()[["dataset", "rule", "rows_removed", "note"]]), "",
        "## Limits", "",
        f"- {p.get('data_limit', '')}",
        "- No claim dates: no trend, inflation or claims still developing; the year-to-year swing is an assumption.",
        "- Claim amounts are resampled from what was observed, so losses larger than the largest claim cannot occur.",
        "- Claims are simulated independently: no single event that damages many vehicles (hail, flood).", ""]
    (out / "results.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Module 3: self-funded insurance risk.")
    ap.add_argument("--country", required=True)
    args = ap.parse_args(argv)
    try:
        return run(args.country.upper())
    except (ConfigError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
