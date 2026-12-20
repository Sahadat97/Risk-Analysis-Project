"""Load and validate a country configuration file."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(ValueError):
    """Raised when a country config is missing required parts."""


@dataclass
class DatasetConfig:
    name: str
    path: Path
    columns: dict[str, str]
    checks: dict[str, Any] = field(default_factory=dict)
    cleaning: dict[str, Any] = field(default_factory=dict)


@dataclass
class CountryConfig:
    country: str
    currency: str
    output_dir: Path
    fuel_labels: dict[str, str]
    datasets: dict[str, DatasetConfig]
    relations: list[dict[str, str]]
    root: Path
    modules: dict[str, Any] = field(default_factory=dict)  # per-module settings (country specific)
    market_name: str = ""  # word used for this market in report text


def load_config(country: str, root: Path | None = None, config_dir: str = "config") -> CountryConfig:
    """Read `<root>/<config_dir>/<country>.yaml` and return a validated CountryConfig."""
    root = Path(root) if root else PROJECT_ROOT
    path = root / config_dir / f"{country}.yaml"
    if not path.exists():
        raise ConfigError(f"No config file for country '{country}': expected {path}")
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}

    for key in ("country", "currency", "datasets"):
        if key not in raw:
            raise ConfigError(f"{path.name}: missing required key '{key}'")
    if str(raw["country"]).upper() != country.upper():
        raise ConfigError(f"{path.name}: 'country' is {raw['country']!r} but file is for {country!r}")
    if not raw["datasets"]:
        raise ConfigError(f"{path.name}: 'datasets' is empty")

    datasets: dict[str, DatasetConfig] = {}
    for name, d in raw["datasets"].items():
        for key in ("path", "columns"):
            if key not in d:
                raise ConfigError(f"{path.name}: dataset '{name}' is missing '{key}'")
        checks = d.get("checks", {}) or {}
        missing = [c for c in checks.get("required", []) if c not in d["columns"]]
        if missing:
            raise ConfigError(f"{path.name}: dataset '{name}' requires {missing} but has no column mapping for them")
        datasets[name] = DatasetConfig(name=name, path=root / d["path"], columns=dict(d["columns"]), checks=checks,
                                   cleaning=d.get("cleaning") or {})

    relations = raw.get("relations", []) or []
    for rel in relations:
        for key in ("name", "child", "parent", "key"):
            if key not in rel:
                raise ConfigError(f"{path.name}: relation {rel} is missing '{key}'")
        for side in ("child", "parent"):
            if rel[side] not in datasets:
                raise ConfigError(f"{path.name}: relation '{rel['name']}' refers to unknown dataset '{rel[side]}'")

    fuel = {str(k).lower(): str(v) for k, v in (raw.get("fuel_labels") or {}).items()}
    return CountryConfig(
        country=str(raw["country"]).upper(),
        currency=str(raw["currency"]),
        output_dir=root / raw.get("output_dir", f"reports/{country}"),
        fuel_labels=fuel,
        datasets=datasets,
        relations=relations,
        root=root,
        modules=raw.get("modules") or {},
        market_name=str(raw.get("market_name") or raw["country"]),
    )
