"""Read the raw NHTSA bulk files, standardise the keys and write a SQLite database. Cleaning rules go to the data quality log."""
from __future__ import annotations

import re
import sqlite3
import zipfile
from pathlib import Path

import pandas as pd

from src.pipeline.dq_log import DataQualityLog

from .components import component_groups
from .fetch import CMPL_ZIP, RCL_ZIP

DS_C, DS_R = "nhtsa_complaints", "nhtsa_recalls"
DAYS_PER_YEAR = 365.25


def _rows(zip_path: Path):
    """Stream the single tab-delimited text file inside a NHTSA zip (no header row)."""
    with zipfile.ZipFile(zip_path) as z, z.open(z.namelist()[0]) as fh:
        for raw in fh:
            yield raw.rstrip(b"\r\n").decode("latin-1").split("\t")


def _matcher(models: list[dict]):
    by_make: dict[str, list[tuple[re.Pattern, dict]]] = {}
    for m in models:
        by_make.setdefault(m["make"], []).append((re.compile(m["nhtsa_pattern"]), m))
    cache: dict[tuple[str, str], dict | None] = {}

    def match(make: str, model: str):
        key = (make, model)
        if key not in cache:
            mk = make.strip().upper().replace("MERCEDES BENZ", "MERCEDES-BENZ")
            name = model.strip().upper()
            cache[key] = next((m for pat, m in by_make.get(mk, []) if pat.match(name)), None)
        return cache[key]
    return match


def read_raw(bulk_dir: Path, models: list[dict], years: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Pick the configured models and model years out of the bulk files. Field numbers follow NHTSA's CMPL.txt and RCL.txt.

    Complaints have one row per component, so rows are combined into one per complaint (ODI number), model and year."""
    match, wanted = _matcher(models), {str(y) for y in years}
    comp: dict[tuple, dict] = {}
    for f in _rows(bulk_dir / CMPL_ZIP):
        if len(f) < 46 or f[5] not in wanted or f[45] != "V":          # field 46 PROD_TYPE: vehicles only
            continue
        m = match(f[3], f[4])
        if not m:
            continue
        key = (f"{m['make']} {m['model']}", int(f[5]), f[1])
        row = comp.get(key)
        if row is None:
            row = comp[key] = {"model_key": key[0], "make": m["make"], "model": m["model"], "model_year": key[1],
                               "odi_number": f[1], "crash": False, "fire": False, "injuries": 0, "deaths": 0,
                               "date_incident": f[7], "date_filed": f[16], "components": set()}
        row["crash"] |= f[6] == "Y"
        row["fire"] |= f[8] == "Y"
        row["injuries"] = max(row["injuries"], int(f[9] or 0))
        row["deaths"] = max(row["deaths"], int(f[10] or 0))
        row["components"].add(f[11])
    for row in comp.values():
        row["components"] = "|".join(sorted(row["components"]))

    rec = []
    for f in _rows(bulk_dir / RCL_ZIP):
        if len(f) < 16 or f[4] not in wanted or f[10] != "V":          # field 11 RCLTYPECD: vehicle recalls only
            continue
        m = match(f[2], f[3])
        if m:
            rec.append({"model_key": f"{m['make']} {m['model']}", "make": m["make"], "model": m["model"],
                        "model_year": int(f[4]), "campaign": f[1], "report_date": f[15], "component": f[6]})
    return pd.DataFrame(list(comp.values())), pd.DataFrame(rec)


def standardise(complaints: pd.DataFrame, recalls: pd.DataFrame, log: DataQualityLog) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Parse dates (YYYYMMDD), compute vehicle age, apply and log the rules."""
    c = complaints.copy()
    c["date_incident"] = pd.to_datetime(c["date_incident"], format="%Y%m%d", errors="coerce")
    c["date_filed"] = pd.to_datetime(c["date_filed"], format="%Y%m%d", errors="coerce")
    c = log.filter(c, ~c.duplicated(subset=["model_key", "model_year", "odi_number"]), DS_C, "drop repeated complaint for the same model year")
    c = log.filter(c, c["date_incident"].notna() & c["date_filed"].notna(), DS_C, "drop complaint with unreadable incident or filing date")
    c = log.filter(c, c["date_incident"] <= c["date_filed"], DS_C, "drop complaint with incident after filing date")
    start = pd.to_datetime(c["model_year"].astype(str) + "-01-01")
    c["age_years"] = (c["date_incident"] - start).dt.days / DAYS_PER_YEAR
    c = log.filter(c, c["age_years"] >= -1, DS_C, "drop incident more than a year before the model year",
                   "model years start in the previous calendar year; earlier is a date error")
    c["age_years"] = c["age_years"].clip(lower=0)      # age is measured from 1 January of the model year (about +/- 1 year)
    c["filed_year"] = c["date_filed"].dt.year
    c = c.reset_index(drop=True)

    groups = c["components"].map(component_groups)
    cc = pd.DataFrame({"complaint_idx": c.index.repeat(groups.map(len)), "component_group": [g for gs in groups for g in gs]})

    r = recalls.copy()
    if len(r):
        r["report_date"] = pd.to_datetime(r["report_date"], format="%Y%m%d", errors="coerce")
        r = log.filter(r, r["report_date"].notna(), DS_R, "drop recall with unreadable report date")
        r = log.filter(r, ~r.duplicated(subset=["model_key", "model_year", "campaign"]), DS_R, "keep one row per campaign, model and model year",
                       "a campaign lists several components")
        start = pd.to_datetime(r["model_year"].astype(str) + "-01-01")
        r["age_years"] = ((r["report_date"] - start).dt.days / DAYS_PER_YEAR).clip(lower=0)
        r = r.reset_index(drop=True)
    return c, cc, r


def write_sqlite(path: Path, tables: dict[str, pd.DataFrame]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    with sqlite3.connect(path) as con:
        for name, df in tables.items():
            df.to_sql(name, con, index=False)
