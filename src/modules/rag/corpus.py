"""Stage 2 documents: one per complaint, one per recall campaign, one per section of the project's reports."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pandas as pd

from src.modules.extraction.complaints_data import load_complaint_text
from src.modules.service_risk.fetch import RCL_ZIP
from src.modules.service_risk.load import _rows

RECALL_TEXT = {"summary": 19, "consequence": 20, "remedy": 21}      # fields 20 to 22 of NHTSA's RCL.txt


def split_markdown(text: str, source: str, max_chars: int) -> list[dict]:
    """One chunk per heading; long sections are split between lines. The page title and heading are kept in every chunk."""
    title, heading, body, out = source, "", [], []

    def flush():
        content = "\n".join(body).strip()
        if content:
            parts, cur = [], ""
            for line in content.split("\n"):
                if cur and len(cur) + len(line) > max_chars:
                    parts.append(cur)
                    cur = ""
                cur += line + "\n"
            parts.append(cur)
            for p in parts:
                out.append({"title": title, "heading": heading, "text": f"{title} - {heading}\n{p.strip()}" if heading else f"{title}\n{p.strip()}"})
        body.clear()

    for line in text.split("\n"):
        m = re.match(r"(#+)\s+(.*)", line)
        if m:
            flush()
            if len(m.group(1)) == 1:
                title, heading = m.group(2), ""
            else:
                heading = m.group(2)
        else:
            body.append(line)
    flush()
    return out


def build_corpus(root: Path, country: str, bulk: Path, settings: dict) -> pd.DataFrame:
    """Columns: doc_id (used in citations), kind, model, text."""
    clean = root / "data" / "clean" / country
    docs = []
    for rel in settings["reports"]:
        for i, ch in enumerate(split_markdown((root / rel).read_text(encoding="utf-8"), rel, settings["max_chunk_chars"]), 1):
            docs.append({"doc_id": f"{Path(rel).parent.name}/{Path(rel).stem}#{i}", "kind": "report", "model": "", "text": ch["text"]})

    with sqlite3.connect(clean / "service_risk.sqlite") as con:
        rec = pd.read_sql("select campaign, model_key, model_year from recalls", con)
    models = rec.groupby("campaign").agg(model=("model_key", lambda s: ", ".join(sorted(set(s)))), first=("model_year", "min"), last=("model_year", "max"))
    seen: dict[str, dict] = {}
    for f in _rows(bulk / RCL_ZIP):
        if len(f) > 21 and f[1] in models.index and f[1] not in seen:
            seen[f[1]] = {k: " ".join(f[i].split()) for k, i in RECALL_TEXT.items()} | {"component": f[6]}
    for camp, t in sorted(seen.items()):
        m = models.loc[camp]
        years = f"{m['first']}" if m["first"] == m["last"] else f"{m['first']}-{m['last']}"
        docs.append({"doc_id": f"recall/{camp}", "kind": "recall", "model": m["model"],
                     "text": f"Recall {camp} for {m['model']}, model years {years}. Component: {t['component']}. {t['summary']} {t['consequence']} {t['remedy']}"})

    c = load_complaint_text(clean / "service_risk.sqlite", bulk, clean / "complaint_text.parquet")
    docs += [{"doc_id": f"complaint/{r.odi_number}", "kind": "complaint", "model": r.model_key,
              "text": f"Complaint about a {r.model_year} {r.model_key}. {r.text}"} for r in c.itertuples()]
    out = pd.DataFrame(docs)
    if out["doc_id"].duplicated().any():
        raise ValueError("document ids must be unique")
    return out
