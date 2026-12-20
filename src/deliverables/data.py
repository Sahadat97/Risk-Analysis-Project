"""Everything the deliverables show, read from the module outputs so no figure is typed by hand."""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from src.modules.residual_value.features import prepare
from src.pipeline.config import CountryConfig, load_config
from src.pipeline.dq_log import DataQualityLog


@dataclass
class Outputs:
    cfg: CountryConfig
    metrics: dict          # module name -> metrics.json
    tables: dict           # "module/file" -> DataFrame
    findings: dict         # module name -> (intro, [(title, text, caveat)])

    @property
    def dir(self) -> Path:
        return self.cfg.output_dir

    @property
    def out(self) -> Path:
        path = self.cfg.output_dir / "deliverables"
        path.mkdir(parents=True, exist_ok=True)
        return path


MODULES = ("residual_value", "service_risk", "insurance", "powertrain")


def parse_results(text: str) -> tuple[str, list[tuple[str, str, str]]]:
    """Split a results.md into its opening note and (title, finding, caveat) triples."""
    start = text.index("## Findings")
    intro = text[text.index("\n") + 1:start].strip().replace("**", "")
    body = text[text.index("\n", start) + 1:]
    end = body.find("\n## ")
    body = body if end < 0 else body[:end]
    items = []
    for match in re.finditer(r"^\d+\.\s+\*\*(.+?)\*\*(.*)$", body, re.M):
        title, rest = match.group(1).strip().rstrip("."), match.group(2).strip()
        finding, _, caveat = rest.partition("*Caveat:*")
        items.append((title, finding.strip().lstrip(", ").replace("`", ""), caveat.strip().replace("`", "")))
    return intro, items


def load(country: str, root: Path | None = None) -> Outputs:
    cfg = load_config(country, root=root)
    metrics, tables, findings = {}, {}, {}
    for module in MODULES:
        folder = cfg.output_dir / module
        results = folder / "results.md"
        if not results.exists():
            raise FileNotFoundError(f"{results} not found. Run: python -m src.run --country {cfg.country}")
        findings[module] = parse_results(results.read_text(encoding="utf-8"))
        if (folder / "metrics.json").exists():
            metrics[module] = json.loads((folder / "metrics.json").read_text(encoding="utf-8"))
        for csv in folder.glob("*.csv"):
            tables[f"{module}/{csv.stem}"] = pd.read_csv(csv)
    return Outputs(cfg, metrics, tables, findings)


def listings(o: Outputs) -> pd.DataFrame:
    """Module 1's listings with the same cleaning rules applied."""
    params = o.cfg.modules["residual_value"]
    path = o.cfg.root / "data" / "clean" / o.cfg.country / f"{params['dataset']}.parquet"
    return prepare(pd.read_parquet(path), params, DataQualityLog())


def filter_listings(cars: pd.DataFrame, makes=(), fuels=(), ages=(0, 10)) -> pd.DataFrame:
    """The dashboard's filter: ages from ages[0] up to, not including, ages[1] years; empty makes or fuels mean all."""
    view = cars[(cars["age_years"] >= ages[0]) & (cars["age_years"] < ages[1])]
    if makes:
        view = view[view["make"].isin(makes)]
    if fuels:
        view = view[view["fuel_type"].isin(fuels)]
    return view


def complaints_by_model(o: Outputs) -> pd.DataFrame:
    path = o.cfg.root / "data" / "clean" / o.cfg.country / "service_risk.sqlite"
    with sqlite3.connect(path) as con:
        return pd.read_sql("select model_key, model_year, count(*) as complaints from complaints group by 1, 2", con)


def quality_log(o: Outputs) -> pd.DataFrame:
    """Pipeline and module cleaning logs in one table."""
    frames = []
    for step, path in [("pipeline", o.dir / "dq_log.csv")] + [(m, o.dir / m / "dq_log.csv") for m in MODULES]:
        if path.exists():
            frames.append(pd.read_csv(path).assign(step=step))
    cols = ["step", "dataset", "rule", "rows_before", "rows_removed", "note"]
    return pd.concat(frames, ignore_index=True)[cols].fillna("")
