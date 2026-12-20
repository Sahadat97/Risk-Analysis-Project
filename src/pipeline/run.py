"""Entry point: python -m src.pipeline.run --country DE

Loads every configured dataset, runs the data checks, writes a report and a data quality log.
Models are added in later steps and will start after these checks pass.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from . import validators as v
from .clean import clean_dataset
from .config import ConfigError, CountryConfig, load_config
from .dq_log import DataQualityLog
from .loader import ColumnsMissing, DatasetMissing, load_dataset

N_REFERENCE_POINTS = 200


def _previous_state(out_dir: Path) -> dict:
    p = out_dir / "last_run.json"
    if p.exists():
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def check_dataset(name: str, df: pd.DataFrame, cfg: CountryConfig, prev: dict, log: DataQualityLog):
    """Run the configured checks on one loaded dataset. Returns (results, new_state)."""
    ck = cfg.datasets[name].checks
    prev_ds = prev.get(name, {})
    results: list[v.CheckResult] = []

    results.append(v.check_required_columns(df, ck.get("required", [])))
    if "max_missing_share" in ck:
        results += v.check_missing(df, ck.get("required", []), ck["max_missing_share"])
    for col, (lo, hi) in (ck.get("ranges") or {}).items():
        r = v.check_range(df, col, lo, hi)
        results.append(r)
        log.record(name, f"range check {col} in [{lo}, {hi}]", len(df), 0, f"{r.n_affected} outside range (flagged, not removed)")
    if "duplicates_subset" in ck:
        results.append(v.check_duplicates(df, ck["duplicates_subset"], ck.get("max_duplicate_share", 0.1)))
    if "unique_key" in ck:
        results.append(v.check_unique_key(df, ck["unique_key"]))
    if "fuel_type" in df.columns and cfg.fuel_labels:
        results.append(v.check_unmapped_labels(df["fuel_type"], cfg.fuel_labels, "fuel_type"))

    results.append(v.check_row_count(len(df), prev_ds.get("rows"), ck.get("row_count_tolerance", 0.2)))
    state = {"rows": len(df), "reference": {}}
    series = {col: pd.to_numeric(df[col], errors="coerce") for col in ck.get("shift_columns", []) if col in df.columns}
    for col, spec in (ck.get("dates") or {}).items():
        if col in df.columns:
            results.append(v.check_date_range(df[col], col, spec["format"], spec["min"], spec["max"]))
            series[col] = v.decimal_year(df[col], spec["format"])
    for col, values in series.items():
            s = values.dropna()
            ref = pd.Series(prev_ds.get("reference", {}).get(col)) if prev_ds.get("reference", {}).get(col) else None
            results.append(v.check_distribution_shift(s, ref, col, ck.get("max_psi", 0.25)))
            if len(s):
                state["reference"][col] = [float(x) for x in np.quantile(s, np.linspace(0, 1, N_REFERENCE_POINTS))]
    return results, state


def write_report(out_dir: Path, cfg: CountryConfig, all_results: dict, missing: dict, log: DataQualityLog) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = [f"# Data checks: {cfg.country}", "", f"Run: {datetime.now():%Y-%m-%d %H:%M}", ""]
    for name, results in all_results.items():
        n_fail = sum(not r.passed for r in results)
        lines += [f"## {name}  ({'FAIL: ' + str(n_fail) + ' check(s)' if n_fail else 'pass'})", "",
                  "| Check | Result | Detail |", "| --- | --- | --- |"]
        lines += [f"| {r.name} | {'pass' if r.passed else 'FAIL'} | {r.detail} |" for r in results]
        lines.append("")
    for name, msg in missing.items():
        lines += [f"## {name}  (NOT RUN)", "", msg, ""]
    (out_dir / "data_checks.md").write_text("\n".join(lines), encoding="utf-8")
    log.save(out_dir)


def run(country: str, root: Path | None = None, strict: bool = False) -> int:
    cfg = load_config(country, root=root)
    prev = _previous_state(cfg.output_dir)
    log = DataQualityLog()
    frames: dict[str, pd.DataFrame] = {}
    all_results: dict[str, list[v.CheckResult]] = {}
    missing: dict[str, str] = {}
    new_state = dict(prev)

    for name, ds in cfg.datasets.items():
        try:
            frames[name] = clean_dataset(load_dataset(ds), ds, cfg.fuel_labels, log)
        except (DatasetMissing, ColumnsMissing) as exc:
            missing[name] = str(exc)
            continue
        all_results[name], new_state[name] = check_dataset(name, frames[name], cfg, prev, log)

    for rel in cfg.relations:
        if rel["child"] in frames and rel["parent"] in frames:
            r = v.check_relation(frames[rel["child"]], frames[rel["parent"]], rel["key"], rel["name"])
            all_results.setdefault(rel["child"], []).append(r)
            log.record(rel["child"], rel["name"], len(frames[rel["child"]]), 0, r.detail)

    write_report(cfg.output_dir, cfg, all_results, missing, log)
    failed = sum(not r.passed for rs in all_results.values() for r in rs)
    if not failed:  # only a clean run becomes the reference for the next one
        with open(cfg.output_dir / "last_run.json", "w", encoding="utf-8") as fh:
            json.dump(new_state, fh)
        clean_dir = cfg.root / "data" / "clean" / cfg.country
        clean_dir.mkdir(parents=True, exist_ok=True)
        for name, frame in frames.items():
            frame.to_parquet(clean_dir / f"{name}.parquet", index=False)

    print(f"{cfg.country}: {len(all_results)} dataset(s) checked, {failed} failed check(s), {len(missing)} not run")
    for name, msg in missing.items():
        print(f"  NOT RUN {name}: {msg.splitlines()[0]}")
    print(f"Report: {cfg.output_dir / 'data_checks.md'}")
    return 1 if failed or (strict and missing) else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run data checks for one country.")
    ap.add_argument("--country", required=True, help="Country code, e.g. DE (needs config/<code>.yaml)")
    ap.add_argument("--strict", action="store_true", help="Exit 1 if any configured dataset is missing")
    args = ap.parse_args(argv)
    try:
        return run(args.country.upper(), strict=args.strict)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
