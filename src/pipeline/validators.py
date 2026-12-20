"""Automatic data checks that run before any model."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str
    n_affected: int = 0


def check_required_columns(df: pd.DataFrame, required: list[str]) -> CheckResult:
    missing = [c for c in required if c not in df.columns]
    return CheckResult("required_columns", not missing, f"missing: {missing}" if missing else "all present", len(missing))


def check_missing(df: pd.DataFrame, columns: list[str], max_share: float) -> list[CheckResult]:
    out = []
    for c in columns:
        if c not in df.columns:
            continue
        share = float(df[c].isna().mean()) if len(df) else 0.0
        out.append(CheckResult(f"missing[{c}]", share <= max_share,
                               f"{share:.2%} missing (limit {max_share:.2%})", int(df[c].isna().sum())))
    return out


def check_range(df: pd.DataFrame, column: str, lo: float, hi: float) -> CheckResult:
    if column not in df.columns:
        return CheckResult(f"range[{column}]", False, "column not found", 0)
    s = pd.to_numeric(df[column], errors="coerce")
    bad = int(((s < lo) | (s > hi)).sum())
    return CheckResult(f"range[{column}]", bad == 0, f"{bad} values outside [{lo}, {hi}]", bad)


def check_duplicates(df: pd.DataFrame, subset: list[str], max_share: float) -> CheckResult:
    subset = [c for c in subset if c in df.columns]
    n = int(df.duplicated(subset=subset).sum()) if subset else 0
    share = n / len(df) if len(df) else 0.0
    return CheckResult("duplicates", share <= max_share, f"{n} duplicate rows ({share:.2%}, limit {max_share:.2%})", n)


def check_unique_key(df: pd.DataFrame, key: str) -> CheckResult:
    if key not in df.columns:
        return CheckResult(f"unique[{key}]", False, "column not found", 0)
    n = int(df[key].duplicated().sum())
    return CheckResult(f"unique[{key}]", n == 0, f"{n} repeated keys", n)


def check_row_count(n_rows: int, previous: int | None, tolerance: float) -> CheckResult:
    if previous is None:
        return CheckResult("row_count", True, f"{n_rows} rows (no previous run to compare)", 0)
    change = abs(n_rows - previous) / previous if previous else float("inf")
    return CheckResult("row_count", change <= tolerance,
                       f"{n_rows} rows vs {previous} before ({change:.1%} change, limit {tolerance:.0%})", abs(n_rows - previous))


def population_stability_index(current: pd.Series, reference: pd.Series, bins: int = 10) -> float:
    """PSI between two samples, using quantile bins of the reference. Above 0.25 is a large shift."""
    cur = pd.to_numeric(current, errors="coerce").dropna().to_numpy()
    ref = pd.to_numeric(reference, errors="coerce").dropna().to_numpy()
    if len(cur) == 0 or len(ref) == 0:
        return float("nan")
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        return 0.0
    edges[0], edges[-1] = -np.inf, np.inf
    p = np.histogram(ref, edges)[0] / len(ref)
    q = np.histogram(cur, edges)[0] / len(cur)
    p, q = np.clip(p, 1e-6, None), np.clip(q, 1e-6, None)
    return float(np.sum((q - p) * np.log(q / p)))


def check_distribution_shift(current: pd.Series, reference: pd.Series | None, name: str, max_psi: float) -> CheckResult:
    if reference is None:
        return CheckResult(f"shift[{name}]", True, "no previous run to compare", 0)
    psi = population_stability_index(current, reference)
    if np.isnan(psi):
        return CheckResult(f"shift[{name}]", False, "could not compute PSI (no numeric values)", 0)
    return CheckResult(f"shift[{name}]", psi <= max_psi, f"PSI {psi:.3f} (limit {max_psi})", 0)


def check_unmapped_labels(series: pd.Series, mapping: dict[str, str], name: str) -> CheckResult:
    raw = series.dropna().astype(str).str.lower().str.strip()
    unmapped = sorted(set(raw) - set(mapping))
    return CheckResult(f"labels[{name}]", not unmapped,
                       f"unmapped: {unmapped[:10]}" if unmapped else "all labels mapped",
                       int(raw.isin(unmapped).sum()))


def check_relation(child: pd.DataFrame, parent: pd.DataFrame, key: str, name: str) -> CheckResult:
    """Count child rows whose key has no match in the parent. Informational: logged, not failed."""
    if key not in child.columns or key not in parent.columns:
        return CheckResult(name, False, f"key '{key}' not in both tables", 0)
    n = int((~child[key].isin(parent[key])).sum())
    return CheckResult(name, True, f"{n} child rows without a parent (logged, not removed)", n)


def decimal_year(series: pd.Series, fmt: str) -> pd.Series:
    """Dates as numbers (2020.5 = mid-2020), so their distribution can be compared between runs."""
    d = pd.to_datetime(series, format=fmt, errors="coerce")
    return d.dt.year + (d.dt.dayofyear - 1) / 365.25


def check_date_range(series: pd.Series, name: str, fmt: str, lo: str, hi: str) -> CheckResult:
    d = pd.to_datetime(series, format=fmt, errors="coerce")
    bad = int(((d.isna() & series.notna()) | (d < pd.Timestamp(lo)) | (d > pd.Timestamp(hi))).sum())
    return CheckResult(f"dates[{name}]", bad == 0, f"{bad} unreadable or outside {lo} to {hi}", bad)
