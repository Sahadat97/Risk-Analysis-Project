"""Stage 1B input: the free text of the complaints that Module 2 already uses, one row per complaint."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from src.modules.service_risk.fetch import CMPL_ZIP
from src.modules.service_risk.load import _rows

TEXT_FIELD = 19      # CDESCR, the 20th field of the bulk complaint file


def load_complaint_text(sqlite_path: Path, bulk_dir: Path, cache: Path) -> pd.DataFrame:
    """Complaints from Module 2's database plus their text. The bulk file repeats a complaint once per component;
    differing texts are joined so nothing is lost."""
    if cache.exists():
        return pd.read_parquet(cache)
    if not sqlite_path.exists():
        raise FileNotFoundError(f"{sqlite_path} is missing: run Module 2 (service_risk) first")
    with sqlite3.connect(sqlite_path) as con:
        c = pd.read_sql("select * from complaints", con)
    wanted = set(c["odi_number"].astype(str))
    parts: dict[str, list[str]] = {}
    for f in _rows(bulk_dir / CMPL_ZIP):
        if len(f) > TEXT_FIELD and f[1] in wanted:
            text, seen = " ".join(f[TEXT_FIELD].split()), parts.setdefault(f[1], [])
            if text and text not in seen:
                seen.append(text)
    c["text"] = c["odi_number"].astype(str).map(lambda k: " ".join(parts.get(k, [])))
    cache.parent.mkdir(parents=True, exist_ok=True)
    c.to_parquet(cache, index=False)
    return c
