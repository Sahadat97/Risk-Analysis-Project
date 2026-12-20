"""Config-driven cleaning. Raw files are never modified; every rule goes through DataQualityLog.

Rules (all optional, set per dataset under `cleaning:` in the country config):
  valid_fuel_labels: true         drop rows whose fuel_type is not a key of `fuel_labels` (shifted/corrupt rows)
  numeric: [cols]                 convert to numbers; unparseable values become missing
  drop_outside: {col: [lo, hi]}   drop rows with a value outside the range (missing values are kept)
  cap: {col: max}                 cap values above max (rows are kept)
  standardise_fuel: true          map raw fuel labels to the standard labels
"""
from __future__ import annotations

import pandas as pd

from .config import DatasetConfig
from .dq_log import DataQualityLog


def clean_dataset(df: pd.DataFrame, ds: DatasetConfig, fuel_labels: dict[str, str], log: DataQualityLog) -> pd.DataFrame:
    rules = ds.cleaning
    if not rules:
        return df
    name = ds.name

    if rules.get("valid_fuel_labels") and "fuel_type" in df.columns and fuel_labels:
        label = df["fuel_type"].astype(str).str.lower().str.strip()
        df = log.filter(df, label.isin(fuel_labels), name, "drop rows with unrecognised fuel_type",
                        "corrupt rows where fields are shifted by one or more columns")

    for col in rules.get("numeric", []):
        if col in df.columns:
            before_na = int(df[col].isna().sum())
            df = df.assign(**{col: pd.to_numeric(df[col], errors="coerce")})
            new_na = int(df[col].isna().sum()) - before_na
            log.record(name, f"convert {col} to numeric", len(df), 0, f"{new_na} unparseable values set to missing")

    for col, (lo, hi) in (rules.get("drop_outside") or {}).items():
        if col in df.columns:
            s = pd.to_numeric(df[col], errors="coerce")
            df = log.filter(df, s.isna() | s.between(lo, hi), name, f"drop {col} outside [{lo}, {hi}]",
                            "implausible values; missing values are kept")

    for col, cap in (rules.get("cap") or {}).items():
        if col in df.columns:
            n = int((df[col] > cap).sum())
            df = df.assign(**{col: df[col].clip(upper=cap)})
            log.record(name, f"cap {col} at {cap}", len(df), 0, f"{n} values capped (rows kept)")

    if rules.get("standardise_fuel") and "fuel_type" in df.columns:
        mapped = df["fuel_type"].astype(str).str.lower().str.strip().map(fuel_labels)
        log.record(name, "map fuel_type to standard labels", len(df), 0, f"{int(mapped.isna().sum())} unmapped")
        df = df.assign(fuel_type=mapped)
    return df
