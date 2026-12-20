"""Module 4: python -m src.modules.powertrain.run --country DE

Needs the pipeline's cleaned listings and Module 2's database. Writes to <output_dir>/powertrain/.
Running cost (FuelEconomy.gov) and registration shares (EAFO) are not included until those files are added.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

import pandas as pd

from src.modules.residual_value.features import prepare
from src.pipeline.config import ConfigError, load_config
from src.pipeline.dq_log import DataQualityLog

from .complaints import theme_shares
from .value_loss import retention_by_fuel

EARLY_YEARS = 5


def _md(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    rows = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    rows += ["| " + " | ".join(str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(rows)


def run(country: str, root: Path | None = None) -> int:
    cfg = load_config(country, root=root)
    try:
        p, rv, sr = cfg.modules["powertrain"], cfg.modules["residual_value"], cfg.modules["service_risk"]
    except KeyError as exc:
        raise ConfigError(f"{country}.yaml has no modules.{exc.args[0]} block") from exc
    clean = cfg.root / "data" / "clean" / cfg.country
    listings_path, db = clean / f"{rv['dataset']}.parquet", clean / "service_risk.sqlite"
    for path, how in ((listings_path, "the pipeline"), (db, "Module 2")):
        if not path.exists():
            raise FileNotFoundError(f"{path} not found. Run {how} first.")
    out = cfg.output_dir / "powertrain"
    out.mkdir(parents=True, exist_ok=True)

    listings = prepare(pd.read_parquet(listings_path), rv, DataQualityLog())
    value = retention_by_fuel(listings, p)
    with sqlite3.connect(db) as con:
        complaints = pd.read_sql("select model_key, model_year, age_years, components from complaints", con)
    lo, hi = sr["model_years"]
    complaints = complaints[complaints["model_year"].between(lo, hi) & (complaints["age_years"] < EARLY_YEARS)]
    themes = theme_shares(complaints, sr["models"])

    value.to_csv(out / "value_retention_by_fuel.csv", index=False)
    themes.to_csv(out / "complaint_themes_by_powertrain.csv", index=False)
    write_results(out, cfg.market_name, p, value, themes)
    print(f"Results: {out / 'results.md'}")
    return 0


def write_results(out: Path, market: str, p: dict, value: pd.DataFrame, themes: pd.DataFrame) -> None:
    pc = lambda x: f"{x * 100:.0f}%"
    v = value.dropna(subset=["retention"]).set_index("fuel_type")
    base = p["baseline_fuel"]
    ret = ", ".join(f"{f} {pc(r.retention)} (95% interval {pc(r.low)} to {pc(r.high)}, n={int(r.n):,})" for f, r in v.iterrows())
    clear = [f for f, r in v.iterrows() if r.get("clear_difference", False)]
    unclear = [f for f in v.index if f != base and f not in clear]
    tab = themes.pivot(index="theme", columns="powertrain", values="share")
    info = themes.drop_duplicates("powertrain").set_index("powertrain")
    who = ", ".join(f"{k}: {int(r.all_complaints):,} complaints from {int(r.models)} model{'s' if r.models > 1 else ''}" for k, r in info.iterrows())
    ev = themes[(themes.powertrain == "electric") & themes.theme.isin(["traction battery", "charging"])]
    s, e = p["start"], p["end"]
    lines = [
        "# Module 4: electric versus combustion vehicles", "",
        f"**Partial:** running cost and CO2 (FuelEconomy.gov) and registration shares (EAFO) are not in yet. Value loss uses {market} asking prices; complaints are US.", "",
        "## Findings (finding, number, caveat)", "",
        f"1. **Value kept** from {s['age_years']} years / {s['mileage_km']:,} km to {e['age_years']} years / {e['mileage_km']:,} km, same model and power: {ret}. "
        + (f"Clearly different from {base}: {', '.join(clear)}. " if clear else "")
        + (f"Not clearly different from {base}: {', '.join(unclear)}. " if unclear else "")
        + "*Caveat:* one snapshot of asking prices, comparing different cars at different ages. Young listings may carry list-price or dealer premiums, and subsidies changed what buyers paid. Hybrids mix plug-in and full hybrids.",
        f"2. **Complaint themes** ({who}). Battery and charging complaints on electric models: "
        + ", ".join(f"{r.theme} {int(r.complaints)} ({r.share * 100:.1f}%)" for r in ev.itertuples())
        + ". *Caveat:* far too few electric and hybrid models to generalise; shares reflect those particular cars, and owners' component coding is rough.", "",
        "## Share of complaints mentioning each theme", "", _md(tab.map(pc).reset_index()), "",
        "## What it means for risk", "",
        ("- Electric cars kept clearly less value than " + base + " in this data: give them their own residual value assumption and buffer."
         if "electric" in clear and v.loc["electric", "retention"] < v.loc[base, "retention"]
         else "- This data does not show electric cars losing clearly more value than " + base + "."),
        "- Battery health and fast model turnover are plausible drivers, but neither is measured in these data.",
        "- The complaint data cannot yet say whether electric cars are more or less reliable.", "",
        "## Limits", "",
        "- Electric listings are few and young, so the curve for them rests on a short age range.",
        f"- US complaints and {market} prices describe different markets.", ""]
    (out / "results.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Module 4: electric versus combustion.")
    ap.add_argument("--country", required=True)
    args = ap.parse_args(argv)
    try:
        return run(args.country.upper())
    except (ConfigError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
